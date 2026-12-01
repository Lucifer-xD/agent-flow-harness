"""The plugin store (1.42): the relay's side (publish, review, reports, removal, downloads) and this computer's
side (one-click install checked by SHA-256, updates, publishing a folder)."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from test_plugins import plugs  # noqa: F401 - fixture
from test_engine_features import home  # noqa: F401 - fixture

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def relay(tmp_path, monkeypatch):
    monkeypatch.setenv("AFH_RELAY_DB", str(tmp_path / "relay" / "relay.db"))
    monkeypatch.setenv("AFH_RELAY_DEV", "1")
    monkeypatch.setenv("AFH_ANALYTICS_DB", str(tmp_path / "relay" / "analytics.db"))
    monkeypatch.setenv("AFH_ERRORS_DB", str(tmp_path / "relay" / "errors.db"))
    monkeypatch.setenv("AFH_ACCESS_LOG", str(tmp_path / "relay" / "access.log"))
    monkeypatch.setenv("AFH_ADMINS", "owner@example.com")
    (tmp_path / "relay").mkdir()
    monkeypatch.syspath_prepend(str(ROOT / "relay"))
    for name in ("analytics", "errors", "agents", "store"):
        sys.modules.pop(name, None)
    # one seed plugin, built the way scripts/make-store-seed.py builds them
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "seeded-1.0.0.zip").write_bytes(make_zip("seeded", "1.0.0", files={"theme.css": ":root{--x:1}"}))
    import store as storemod
    monkeypatch.setattr(storemod, "SEED_DIR", seed)
    spec = importlib.util.spec_from_file_location("afh_relay_app", ROOT / "relay" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["afh_relay_app"] = mod
    spec.loader.exec_module(mod)
    yield mod
    for name in ("afh_relay_app", "analytics", "store"):
        sys.modules.pop(name, None)


def make_zip(pid: str, version: str, files: dict | None = None, **manifest) -> bytes:
    buf = io.BytesIO()
    m = {"id": pid, "name": pid.replace("-", " ").title(), "version": version, "description": f"The {pid} plugin", **manifest}
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("afh-plugin.json", json.dumps(m))
        for name, text in (files or {}).items():
            z.writestr(name, text)
    return buf.getvalue()


def account(client: TestClient, email: str) -> dict:
    """Sign up; returns the bearer headers of a session and of a computer (how AFH publishes)."""
    client.post("/relay/api/signup", json={"email": email, "password": "correct horse"})
    session = client.post("/relay/api/signin", json={"email": email, "password": "correct horse", "kind": "desktop"}).json()["token"]
    comp = client.post("/relay/api/computers", json={"name": "PC"}, headers={"authorization": f"Bearer {session}"}).json()
    client.cookies.clear()  # every call says who it is with its own header
    return {"session": {"authorization": f"Bearer {session}"}, "computer": {"authorization": f"Bearer {comp['token']}"}}


def publish(client: TestClient, headers: dict, raw: bytes):
    return client.post("/relay/api/store/publish", content=raw, headers={**headers, "content-type": "application/zip"})


def test_seeded_plugins_are_live_and_verified(relay):
    c = TestClient(relay.app)
    rows = c.get("/relay/api/store").json()["plugins"]
    assert [(r["id"], r["verified"], r["official"], r["hasCode"]) for r in rows] == [("seeded", True, True, False)]
    d = c.get("/relay/api/store/seeded")
    assert d.status_code == 200 and d.json()["versions"][0]["version"] == "1.0.0"


def test_no_code_goes_live_code_waits_for_review(relay):
    c = TestClient(relay.app)
    dev = account(c, "dev@example.com")
    assert publish(c, {}, make_zip("nope", "1.0.0")).status_code == 401

    r = publish(c, dev["computer"], make_zip("calm-theme", "1.0.0", files={"theme.css": "body{}"}, themes=[]))
    assert r.status_code == 200 and r.json()["status"] == "live" and not r.json()["hasCode"]

    r = publish(c, dev["computer"], make_zip("hello-dev", "0.1.0", files={"backend.py": "def activate(api):\n    pass\n"}, backend="backend.py"))
    body = r.json()
    assert body["status"] == "pending" and body["hasCode"] and body["codeReasons"]
    ids = {x["id"] for x in c.get("/relay/api/store").json()["plugins"]}
    assert "calm-theme" in ids and "hello-dev" not in ids
    assert c.get("/relay/api/store/hello-dev").status_code == 404

    mine = {p["id"]: p["versions"][0]["status"] for p in c.get("/relay/api/store/mine", headers=dev["computer"]).json()["plugins"]}
    assert mine == {"calm-theme": "live", "hello-dev": "pending"}

    # the same or an older version is refused; another account can't take the id
    assert publish(c, dev["computer"], make_zip("calm-theme", "1.0.0")).status_code == 409
    other = account(TestClient(relay.app), "other@example.com")
    r = publish(c, other["computer"], make_zip("calm-theme", "2.0.0"))
    assert r.status_code == 409 and "someone else" in r.json()["error"]


def test_unsafe_or_broken_zips_are_refused(relay):
    c = TestClient(relay.app)
    dev = account(c, "dev@example.com")
    assert "zip" in publish(c, dev["computer"], b"not a zip").json()["error"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../evil.py", "x")
        z.writestr("afh-plugin.json", json.dumps({"id": "evil", "name": "Evil", "version": "1.0.0"}))
    assert "Unsafe path" in publish(c, dev["computer"], buf.getvalue()).json()["error"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.md", "hi")
    assert "afh-plugin.json" in publish(c, dev["computer"], buf.getvalue()).json()["error"]


def test_admin_reviews_approves_rejects_and_removes(relay):
    c = TestClient(relay.app)
    dev = account(c, "dev@example.com")
    admin = account(TestClient(relay.app), "owner@example.com")
    publish(c, dev["computer"], make_zip("hello-dev", "0.1.0", files={"backend.py": "print('hi')\n"}, backend="backend.py"))

    # only an admin's website session can review: not a computer token, not another account
    assert c.get("/relay/api/admin/store", headers=dev["session"]).status_code == 404
    assert c.get("/relay/api/admin/store", headers=admin["computer"]).status_code == 404
    queue = c.get("/relay/api/admin/store", headers=admin["session"]).json()
    assert [(p["id"], p["owner"]) for p in queue["pending"]] == [("hello-dev", "dev@example.com")]

    files = c.get("/relay/api/admin/store/hello-dev/0.1.0/files", headers=admin["session"]).json()["files"]
    assert {f["path"] for f in files} == {"afh-plugin.json", "backend.py"}
    text = c.get("/relay/api/admin/store/hello-dev/0.1.0/files", params={"path": "backend.py"}, headers=admin["session"]).json()["text"]
    assert "print('hi')" in text

    assert c.post("/relay/api/admin/store/hello-dev/0.1.0", json={"action": "approve", "note": "Looks fine"}, headers=admin["session"]).json() == {"ok": True}
    assert c.get("/relay/api/store/hello-dev").json()["version"] == "0.1.0"

    # a new version waits again; a rejection keeps the old one live and tells the author why
    publish(c, dev["computer"], make_zip("hello-dev", "0.2.0", files={"backend.py": "import os\n"}, backend="backend.py"))
    c.post("/relay/api/admin/store/hello-dev/0.2.0", json={"action": "reject", "note": "Reads files it doesn't need"}, headers=admin["session"])
    assert c.get("/relay/api/store/hello-dev").json()["version"] == "0.1.0"
    versions = c.get("/relay/api/store/mine", headers=dev["computer"]).json()["plugins"][0]["versions"]
    assert [(v["version"], v["status"], v["reviewNote"]) for v in versions] == [("0.2.0", "rejected", "Reads files it doesn't need"), ("0.1.0", "live", "Looks fine")]

    # take it down: gone from the list, the page and downloads, and the author can't re-publish over it
    c.post("/relay/api/admin/store/hello-dev", json={"removed": True, "reason": "Broke the rules"}, headers=admin["session"])
    assert "hello-dev" not in {p["id"] for p in c.get("/relay/api/store").json()["plugins"]}
    assert c.get("/relay/api/store/hello-dev/download").status_code == 404
    r = publish(c, dev["computer"], make_zip("hello-dev", "0.3.0", files={"backend.py": "x=1\n"}, backend="backend.py"))
    assert r.status_code == 403 and "Broke the rules" in r.json()["error"]


def test_reports_unpublish_and_downloads(relay):
    c = TestClient(relay.app)
    dev = account(c, "dev@example.com")
    other = account(TestClient(relay.app), "other@example.com")
    admin = account(TestClient(relay.app), "owner@example.com")
    raw = make_zip("calm-theme", "1.0.0", files={"theme.css": "body{}"})
    publish(c, dev["computer"], raw)

    d = c.get("/relay/api/store/calm-theme/download")
    assert d.status_code == 200 and d.content == raw
    assert d.headers["x-afh-sha256"] == hashlib.sha256(raw).hexdigest()
    c.get("/relay/api/store/calm-theme/download")  # the same address counts once a day
    assert c.get("/relay/api/store/calm-theme").json()["downloads"] == 1

    assert c.post("/relay/api/store/calm-theme/report", json={"reason": "spam spam spam"}).status_code == 401
    assert c.post("/relay/api/store/calm-theme/report", json={"reason": "x"}, headers=other["computer"]).status_code == 400
    assert c.post("/relay/api/store/calm-theme/report", json={"reason": "It hides the send button"}, headers=other["computer"]).json() == {"ok": True}
    reports = c.get("/relay/api/admin/store", headers=admin["session"]).json()["reports"]
    assert [(r["plugin"], r["by"]) for r in reports] == [("calm-theme", "other@example.com")]
    c.post("/relay/api/admin/store/calm-theme", json={"clearReports": True}, headers=admin["session"])
    assert c.get("/relay/api/admin/store", headers=admin["session"]).json()["reports"] == []

    # only its author (or an admin) can take it down
    assert c.delete("/relay/api/store/calm-theme", headers=other["computer"]).status_code == 404
    assert c.delete("/relay/api/store/calm-theme", headers=dev["computer"]).json() == {"ok": True}
    assert c.get("/relay/api/store/calm-theme").status_code == 404


# ---- this computer's side -------------------------------------------------------------------------------


@pytest.fixture()
def client_store(relay, plugs, monkeypatch):
    """storeclient pointed at the in-process relay, signed in as dev@example.com."""
    from afh.engine.plugins import storeclient as sc
    c = TestClient(relay.app)
    dev = account(c, "dev@example.com")
    token = dev["computer"]["authorization"][7:]
    real = httpx.AsyncClient
    monkeypatch.setattr(sc.httpx, "AsyncClient", lambda **kw: real(transport=httpx.ASGITransport(app=relay.app), **kw))
    monkeypatch.setattr(sc, "base", lambda: "http://relay.test/relay/api/store")
    monkeypatch.setattr(sc, "_token", lambda: token)
    sc._cache.clear()
    yield sc, c, dev
    sc._cache.clear()


def test_one_click_install_and_update(client_store, plugs):
    from afh.engine.plugins import HOST
    from afh.engine.plugins.host import plugin_settings
    sc, c, dev = client_store
    publish(c, dev["computer"], make_zip("calm-theme", "1.0.0", files={"theme.css": "body{}"}))

    rows = {r["id"]: r for r in asyncio.run(sc.listing())["plugins"]}
    assert rows["calm-theme"]["installed"] is False and rows["calm-theme"]["compatible"]

    asyncio.run(sc.install("calm-theme"))
    assert HOST.plugins["calm-theme"].manifest["version"] == "1.0.0"
    src = plugin_settings()["sources"]["calm-theme"]
    assert src["source"] == "store:calm-theme" and src["version"] == "1.0.0"
    assert asyncio.run(sc.updates()) == []

    publish(c, dev["computer"], make_zip("calm-theme", "1.1.0", files={"theme.css": "body{color:red}"}))
    ups = asyncio.run(sc.updates())
    assert [(u["id"], u["version"], u["installedVersion"]) for u in ups] == [("calm-theme", "1.1.0", "1.0.0")]
    asyncio.run(sc.install("calm-theme"))
    assert HOST.plugins["calm-theme"].manifest["version"] == "1.1.0"
    assert (HOST.plugins["calm-theme"].dir / "theme.css").read_text() == "body{color:red}"
    assert asyncio.run(sc.updates()) == []


def test_a_download_that_doesnt_match_is_not_installed(client_store, monkeypatch, plugs):
    from afh.engine.plugins import HOST
    sc, c, dev = client_store
    publish(c, dev["computer"], make_zip("calm-theme", "1.0.0", files={"theme.css": "body{}"}))
    real = sc.detail

    async def lying(pid):
        return {**(await real(pid)), "sha256": "0" * 64}

    monkeypatch.setattr(sc, "detail", lying)
    with pytest.raises(sc.StoreError, match="checksum"):
        asyncio.run(sc.install("calm-theme"))
    assert "calm-theme" not in HOST.plugins


def test_publish_a_local_folder(client_store, plugs, tmp_path):
    from afh.engine.plugins import HOST
    sc, c, dev = client_store
    d = plugs / "my-theme"
    d.mkdir(parents=True)
    (d / "afh-plugin.json").write_text(json.dumps({"id": "my-theme", "name": "My Theme", "version": "1.0.0"}), encoding="utf-8")
    (d / "theme.css").write_text("body{}", encoding="utf-8")
    (d / "__pycache__").mkdir()
    (d / "__pycache__" / "x.cpython-312.pyc").write_bytes(b"\0")
    (d / ".git").mkdir()
    (d / ".git" / "HEAD").write_text("ref", encoding="utf-8")
    (d / "data").mkdir()
    (d / "data" / "words.txt").write_text("kept", encoding="utf-8")

    names = set(zipfile.ZipFile(io.BytesIO(sc.zip_folder(d))).namelist())
    assert names == {"afh-plugin.json", "theme.css", "data/words.txt"}

    HOST.scan()
    out = asyncio.run(sc.publish("my-theme"))
    assert out["status"] == "live"
    assert [p["id"] for p in asyncio.run(sc.mine())["plugins"]] == ["my-theme"]
    asyncio.run(sc.unpublish("my-theme"))
    assert c.get("/relay/api/store/my-theme").status_code == 404


def test_signed_out_publish_says_how_to_sign_in(client_store, monkeypatch):
    sc, _, _ = client_store
    monkeypatch.setattr(sc, "_token", lambda: "")
    with pytest.raises(sc.StoreError, match="Sign in"):
        asyncio.run(sc.unpublish("x"))
    assert asyncio.run(sc.mine()) == {"signedIn": False, "plugins": []}


def test_the_window_api_installs_from_the_store_and_serves_icons(client_store, plugs):
    from afh import api
    sc, c, dev = client_store
    publish(c, dev["computer"], make_zip("calm-theme", "1.0.0", files={"theme.css": "body{}", "icon.svg": "<svg xmlns='http://www.w3.org/2000/svg'/>"}))
    w = TestClient(api.app)
    rows = w.get("/api/plugins/store").json()["plugins"]
    assert any(r["id"] == "calm-theme" and r["icon"] and not r["installed"] for r in rows)
    assert w.get("/api/plugins/store/nobody").status_code == 400  # the store's own message, not a crash
    assert w.post("/api/plugins/store/calm-theme/install").status_code == 200
    assert w.get("/api/plugins/store/calm-theme").json()["installed"] is True
    icon = w.get("/plugin-icon/calm-theme")
    assert icon.status_code == 200 and icon.headers["content-type"].startswith("image/svg") and "default-src 'none'" in icon.headers["content-security-policy"]
    assert w.get("/plugin-icon/nobody").status_code == 404
    assert w.get("/plugin-icon/..%2F..%2Fetc").status_code == 404


def test_cli_plugin_actions():
    from afh import cli
    p = cli.parser()
    for action in ("store", "publish", "add"):
        assert p.parse_args(["plugin", action, "x"]).action == action
