"""The relay (relay/app.py): accounts, computers, and a request carried from a phone to a computer."""

import base64
import importlib.util
import json
import sys
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def relay(tmp_path, monkeypatch):
    monkeypatch.setenv("AFH_RELAY_DB", str(tmp_path / "relay.db"))
    monkeypatch.setenv("AFH_RELAY_DEV", "1")  # the test client speaks plain http
    monkeypatch.setenv("AFH_ANALYTICS_DB", str(tmp_path / "analytics.db"))
    monkeypatch.setenv("AFH_ERRORS_DB", str(tmp_path / "errors.db"))
    monkeypatch.setenv("AFH_ACCESS_LOG", str(tmp_path / "access.log"))
    monkeypatch.setenv("AFH_ADMINS", "owner@example.com")
    monkeypatch.syspath_prepend(str(ROOT / "relay"))
    for name in ("analytics", "errors", "agents"):  # they read their paths when imported
        sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location("afh_relay_app", ROOT / "relay" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["afh_relay_app"] = mod
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop("afh_relay_app", None)
    sys.modules.pop("analytics", None)


def test_accounts_and_computers(relay):
    phone = TestClient(relay.app)
    assert phone.get("/relay/api/me").status_code == 401
    assert phone.post("/relay/api/signup", json={"email": "not-an-email", "password": "longenough"}).status_code == 400
    assert phone.post("/relay/api/signup", json={"email": "a@example.com", "password": "short"}).status_code == 400
    r = phone.post("/relay/api/signup", json={"email": "A@Example.com", "password": "correct horse"})
    assert r.status_code == 200 and "token" not in r.json()  # the browser keeps an HttpOnly cookie instead
    assert phone.post("/relay/api/signup", json={"email": "a@example.com", "password": "correct horse"}).status_code == 409
    assert phone.get("/relay/api/me").json()["user"]["email"] == "a@example.com"

    desktop = TestClient(relay.app)
    assert desktop.post("/relay/api/signin", json={"email": "a@example.com", "password": "wrong one"}).status_code == 401
    session = desktop.post("/relay/api/signin", json={"email": "a@example.com", "password": "correct horse", "kind": "desktop"}).json()["token"]
    comp = desktop.post("/relay/api/computers", json={"name": "Work PC"}, headers={"authorization": f"Bearer {session}"}).json()
    assert comp["token"].startswith("afhc_")
    listed = phone.get("/relay/api/me").json()["computers"]
    assert [(c["name"], c["online"]) for c in listed] == [("Work PC", False)]

    # nothing stored can sign anyone in: passwords and tokens are hashed
    db = relay.db().execute("SELECT pw FROM users").fetchone()["pw"]
    assert db.startswith("scrypt$") and "correct horse" not in db
    assert relay.db().execute("SELECT token FROM computers").fetchone()["token"] != comp["token"]

    # another account can't see or reach it
    other = TestClient(relay.app)
    other.post("/relay/api/signup", json={"email": "b@example.com", "password": "another one"})
    assert other.get(f"/r/{comp['id']}/api/bootstrap").status_code == 404
    assert phone.get(f"/r/{comp['id']}/api/bootstrap").status_code == 503  # offline

    assert desktop.post("/relay/api/computer/forget", headers={"authorization": f"Bearer {comp['token']}"}).json() == {"ok": True}
    assert phone.get("/relay/api/me").json()["computers"] == []


def test_afhs_own_oauth_client_gives_out_its_id_and_never_its_secret(relay, monkeypatch):
    c = TestClient(relay.app)
    assert c.get("/relay/api/oauth/clients").json() == {"clients": {}}  # none set up: AFH asks the user for their own
    assert c.post("/relay/api/oauth/google/token", content="grant_type=refresh_token&refresh_token=x").status_code == 404
    monkeypatch.setenv("AFH_GOOGLE_CLIENT_ID", "afh.apps.googleusercontent.com")
    monkeypatch.setenv("AFH_GOOGLE_CLIENT_SECRET", "GOCSPX-server-only")
    monkeypatch.setenv("AFH_OAUTH_CLIENTS", json.dumps({"other": {"client_id": "o", "client_secret": "s", "token_endpoint": "http://plain.example/token"}, "Bad Key": {}}))
    monkeypatch.setattr(relay, "OAUTH_CLIENTS", relay._oauth_clients())
    listed = c.get("/relay/api/oauth/clients")
    assert listed.json() == {"clients": {"google": {"client_id": "afh.apps.googleusercontent.com", "token_endpoint": "https://oauth2.googleapis.com/token"}}}
    assert "GOCSPX" not in listed.text
    head = {"content-type": "application/x-www-form-urlencoded"}
    assert c.post("/relay/api/oauth/google/token", content="grant_type=client_credentials", headers=head).json()["error"] == "unsupported_grant_type"
    back = c.get("/relay/api/oauth/cb/47615?code=abc&state=xyz", follow_redirects=False)  # the https way back only ever leads to the user's own computer
    assert back.status_code == 302 and back.headers["location"] == "http://127.0.0.1:47615/callback?code=abc&state=xyz"
    assert c.get("/relay/api/oauth/cb/80", follow_redirects=False).status_code == 404
    # a sign-in code may only go back to the user's own computer
    away = c.post("/relay/api/oauth/google/token", content="grant_type=authorization_code&code=c&code_verifier=v&redirect_uri=https%3A%2F%2Fevil.example%2Fcb", headers=head)
    assert away.status_code == 400 and away.json()["error"] == "invalid_request"
    # the relay's own ways back are fine: a sign-in started on the phone comes back through /oauth/back (it reached
    # Google before and failed here with "must come back to the user's own computer")
    sent = []

    class Fake:
        async def post(self, url, data=None, headers=None):
            sent.append(data)
            return httpx.Response(200, json={"access_token": "t"})

    monkeypatch.setattr(relay, "fwd_client", lambda: Fake())
    for uri in ("https%3A%2F%2Fagentflowharness.com%2Frelay%2Fapi%2Foauth%2Fback", "https%3A%2F%2Fagentflowharness.com%2Frelay%2Fapi%2Foauth%2Fcb%2F47615",
                "http%3A%2F%2F127.0.0.1%3A47615%2Fcallback"):
        ok = c.post("/relay/api/oauth/google/token", content=f"grant_type=authorization_code&code=c&code_verifier=v&redirect_uri={uri}", headers=head)
        assert ok.status_code == 200, (uri, ok.text)
    assert len(sent) == 3 and sent[0]["client_secret"]
    for uri in ("https%3A%2F%2Fagentflowharness.com.evil.example%2Frelay%2Fapi%2Foauth%2Fback", "https%3A%2F%2Fagentflowharness.com%2Frelay%2Fapi%2Foauth%2Fback%2Fx",
                "http%3A%2F%2Fagentflowharness.com%2Frelay%2Fapi%2Foauth%2Fback"):
        assert c.post("/relay/api/oauth/google/token", content=f"grant_type=authorization_code&code=c&code_verifier=v&redirect_uri={uri}", headers=head).status_code == 400


def test_a_sign_in_started_on_the_phone_comes_back_to_the_computer_that_waits_for_it(relay):
    with TestClient(relay.app) as phone:
        phone.post("/relay/api/signup", json={"email": "o@example.com", "password": "correct horse"})
        session = phone.post("/relay/api/signin", json={"email": "o@example.com", "password": "correct horse", "kind": "desktop"}).json()["token"]
        comp = phone.post("/relay/api/computers", json={"name": "Home server"}, headers={"authorization": f"Bearer {session}"}).json()
        mine = {"authorization": f"Bearer {comp['token']}"}
        browser = TestClient(relay.app)  # the phone's browser, coming back from the app: no AFH sign-in on it

        assert phone.post("/relay/api/oauth/wait", json={"state": "s" * 20}, headers={"authorization": f"Bearer {session}"}).status_code == 401  # a computer says it, nobody else
        assert phone.post("/relay/api/oauth/wait", json={"state": "x"}, headers=mine).status_code == 400
        assert phone.post("/relay/api/oauth/wait", json={"state": "state-" + "a" * 20}, headers=mine).json() == {"ok": True}
        assert browser.get("/relay/api/oauth/back?code=abc&state=nobody-waits-for-this").status_code == 404
        assert browser.get("/relay/api/oauth/back?code=abc&state=state-" + "a" * 20).status_code == 503  # the computer is not connected

        with phone.websocket_connect("/relay/agent", headers=mine) as ws:
            seen = []

            def answer():
                req = json.loads(ws.receive_text())
                seen.append(req)
                body = base64.b64encode(b"<h1>Gmail is connected</h1>").decode()
                ws.send_text(json.dumps({"t": "res", "id": req["id"], "status": 200, "headers": {"content-type": "text/html; charset=utf-8"}, "body": body, "end": True}))

            t = threading.Thread(target=answer)
            t.start()
            r = phone.get("/relay/api/oauth/back?code=abc&state=state-" + "a" * 20, headers={"authorization": ""})
            t.join(timeout=5)
            assert r.status_code == 200 and "Gmail is connected" in r.text and r.headers["cache-control"] == "no-store"
            assert seen[0]["path"] == "/api/connectors/back" and seen[0]["method"] == "GET" and seen[0]["query"] == "code=abc&state=state-" + "a" * 20
            assert "peer" not in seen[0]
            assert phone.get("/relay/api/oauth/back?code=abc&state=state-" + "a" * 20).status_code == 404  # a code is handed over once


def test_a_phone_request_reaches_the_computer(relay):
    with TestClient(relay.app) as phone:  # one event loop for both ends, as on the server
        phone_meets_computer(phone)


def phone_meets_computer(phone):
    phone.post("/relay/api/signup", json={"email": "c@example.com", "password": "correct horse"})
    session = phone.post("/relay/api/signin", json={"email": "c@example.com", "password": "correct horse", "kind": "desktop"}).json()["token"]
    comp = phone.post("/relay/api/computers", json={"name": "PC"}, headers={"authorization": f"Bearer {session}"}).json()

    with phone.websocket_connect("/relay/agent", headers={"authorization": f"Bearer {comp['token']}"}) as ws:
        seen = []

        def answer():  # the computer's side: one small answer, one streamed in pieces
            for _ in range(2):
                req = json.loads(ws.receive_text())
                seen.append(req)
                if req["path"] == "/api/small":
                    body = base64.b64encode(json.dumps({"echo": base64.b64decode(req["body"]).decode()}).encode()).decode()
                    ws.send_text(json.dumps({"t": "res", "id": req["id"], "status": 200, "headers": {"content-type": "application/json", "set-cookie": "x=1"}, "body": body, "end": True}))
                else:
                    ws.send_text(json.dumps({"t": "res", "id": req["id"], "status": 200, "headers": {"content-type": "text/plain"}}))
                    for part in (b"one ", b"two"):
                        ws.send_text(json.dumps({"t": "chunk", "id": req["id"], "data": base64.b64encode(part).decode()}))
                    ws.send_text(json.dumps({"t": "end", "id": req["id"]}))

        t = threading.Thread(target=answer)
        t.start()
        assert phone.get("/relay/api/me").json()["computers"][0]["online"] is True
        r = phone.post(f"/r/{comp['id']}/api/small?x=1", json={"hi": 1})
        assert r.status_code == 200 and r.json() == {"echo": '{"hi":1}'}
        assert "x=1" not in r.headers.get("set-cookie", "")  # the computer can't set cookies on the site
        r = phone.get(f"/r/{comp['id']}/api/stream")
        assert r.text == "one two"
        t.join(timeout=5)
        assert seen[0]["query"] == "x=1" and "cookie" not in seen[0]["headers"]  # the relay's own cookie never reaches the computer

        # who can reach the computer is decided on the computer
        assert phone.put(f"/r/{comp['id']}/api/cloud", json={"enabled": False}).status_code == 403
        assert phone.post(f"/r/{comp['id']}/api/remote/disconnect-all").status_code == 403


def test_one_computer_of_an_account_reaches_another_but_only_its_peer_api(relay):
    with TestClient(relay.app) as c:
        c.post("/relay/api/signup", json={"email": "p@example.com", "password": "correct horse"})
        session = c.post("/relay/api/signin", json={"email": "p@example.com", "password": "correct horse", "kind": "desktop"}).json()["token"]
        user = {"authorization": f"Bearer {session}"}
        laptop = c.post("/relay/api/computers", json={"name": "Laptop"}, headers=user).json()
        server = c.post("/relay/api/computers", json={"name": "Server"}, headers=user).json()
        me = {"authorization": f"Bearer {laptop['token']}"}

        listed = c.get("/relay/api/peers", headers=me).json()
        assert listed["me"] == {"id": laptop["id"], "name": "Laptop"}
        assert [(x["id"], x["name"], x["online"]) for x in listed["computers"]] == [(server["id"], "Server", False)]
        assert c.get(f"/relay/api/peer/{server['id']}/info", headers=me).status_code == 503  # offline

        with c.websocket_connect("/relay/agent", headers={"authorization": f"Bearer {server['token']}"}) as ws:
            seen = []

            def answer():
                req = json.loads(ws.receive_text())
                seen.append(req)
                body = base64.b64encode(json.dumps({"id": "ses_1", "state": "working"}).encode()).decode()
                ws.send_text(json.dumps({"t": "res", "id": req["id"], "status": 200, "headers": {"content-type": "application/json"}, "body": body, "end": True}))

            t = threading.Thread(target=answer)
            t.start()
            r = c.post(f"/relay/api/peer/{server['id']}/tasks", json={"task": "check the site"}, headers=me)
            t.join(timeout=5)
            assert r.status_code == 200 and r.json() == {"id": "ses_1", "state": "working"}
            # the server's AFH is told the path under /api/peer/ and WHICH computer asked: the relay's word, not the caller's
            assert seen[0]["path"] == "/api/peer/tasks" and seen[0]["peer"] == {"id": laptop["id"], "name": "Laptop"}
            assert json.loads(base64.b64decode(seen[0]["body"])) == {"task": "check the site"}

            # nothing but the peer API, however the path is written
            for path in ("sessions", "../sessions", "tasks/x/../../settings", "tasks/a/b/c", "cloud", "info/extra"):
                assert c.get(f"/relay/api/peer/{server['id']}/{path}", headers=me).status_code == 404, path
            assert c.put(f"/relay/api/peer/{server['id']}/tasks", json={}, headers=me).status_code == 405
            # a computer cannot use the phone's road to the whole app, and the phone's session is not a computer
            assert c.get(f"/r/{server['id']}/api/sessions", headers=me).status_code == 401
            assert c.get("/relay/api/peers", headers=user).status_code == 401
            assert c.get(f"/relay/api/peer/{server['id']}/info", headers=user).status_code == 401
            assert c.get(f"/relay/api/peer/{laptop['id']}/info", headers=me).status_code == 404  # not itself

            # another account's computer sees neither of them
            c.post("/relay/api/signup", json={"email": "q@example.com", "password": "correct horse"})
            other = c.post("/relay/api/signin", json={"email": "q@example.com", "password": "correct horse", "kind": "desktop"}).json()["token"]
            stranger = c.post("/relay/api/computers", json={"name": "Stranger"}, headers={"authorization": f"Bearer {other}"}).json()
            them = {"authorization": f"Bearer {stranger['token']}"}
            assert c.get("/relay/api/peers", headers=them).json()["computers"] == []
            assert c.get(f"/relay/api/peer/{server['id']}/info", headers=them).status_code == 404


def test_a_removed_computer_is_refused(relay):
    computer = TestClient(relay.app)
    with pytest.raises(Exception):
        with computer.websocket_connect("/relay/agent", headers={"authorization": "Bearer afhc_nope"}):
            pass


def test_a_computer_is_linked_from_the_website(relay):
    computer = TestClient(relay.app)
    start = computer.post("/relay/api/link/start", json={"name": "  Work   PC "}).json()
    assert start["url"].endswith("/account?link=" + start["code"]) and len(start["code"]) == 9
    assert computer.get("/relay/api/link/poll", params={"poll": start["poll"]}).status_code == 202

    site = TestClient(relay.app)
    assert site.get(f"/relay/api/link/{start['code'].lower()}").json()["name"] == "Work PC"
    assert site.post(f"/relay/api/link/{start['code']}/approve").status_code == 401  # signed in first
    site.post("/relay/api/signup", json={"email": "d@example.com", "password": "correct horse"})
    assert site.post(f"/relay/api/link/{start['code']}/approve").json()["computer"]["name"] == "Work PC"
    assert site.post(f"/relay/api/link/{start['code']}/approve").status_code == 410  # only once

    got = computer.get("/relay/api/link/poll", params={"poll": start["poll"]}).json()
    assert got["email"] == "d@example.com" and got["computer"]["token"].startswith("afhc_")
    assert computer.get("/relay/api/link/poll", params={"poll": start["poll"]}).status_code == 410  # handed out once
    assert [c["name"] for c in site.get("/relay/api/me").json()["computers"]] == ["Work PC"]

    # cancelling in the browser tells the computer
    again = computer.post("/relay/api/link/start", json={}).json()
    site.post(f"/relay/api/link/{again['code']}/deny")
    assert computer.get("/relay/api/link/poll", params={"poll": again["poll"]}).status_code == 410


def test_the_phone_app_signs_in_with_a_token(relay):
    app = TestClient(relay.app)
    app.post("/relay/api/signup", json={"email": "e@example.com", "password": "correct horse"})
    app.cookies.clear()
    r = app.post("/relay/api/signin", json={"email": "e@example.com", "password": "correct horse", "kind": "app"},
                 headers={"origin": "https://localhost"})
    assert r.headers["access-control-allow-origin"] == "https://localhost" and "set-cookie" not in r.headers
    token = r.json()["token"]
    assert app.get("/relay/api/me").status_code == 401
    assert app.get("/relay/api/me", headers={"authorization": f"Bearer {token}"}).json()["user"]["email"] == "e@example.com"
    # other sites get no CORS grant
    r = app.get("/relay/api/health", headers={"origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_the_web_chat_forwards_to_public_https_only(relay, monkeypatch):
    web = TestClient(relay.app)
    assert web.post("/relay/api/fwd", headers={"x-afh-target": "https://example.com/"}).status_code == 401
    assert web.post("/relay/api/signup", json={"email": "fwd@example.com", "password": "correct horse 1"}).status_code == 200
    # not https, a private address, this server itself: refused before anything is sent
    for target in ("http://example.com/", "https://127.0.0.1/", "https://localhost:8840/relay/api/me", "https://10.0.0.5/", "https://user:pw@example.com/"):
        assert web.get("/relay/api/fwd", headers={"x-afh-target": target}).status_code == 400, target

    seen = {}

    class Upstream:
        status_code = 200
        headers = {"content-type": "text/event-stream", "set-cookie": "x=1"}

        async def aiter_raw(self):
            yield b"data: one\n\n"
            yield b"data: two\n\n"

        async def aclose(self):
            pass

    class Client:
        def build_request(self, method, url, headers, content):
            seen.update(method=method, url=url, headers=headers, content=content)
            return object()

        async def send(self, req, stream):
            return Upstream()

    async def public(host, port):
        return True

    monkeypatch.setattr(relay, "fwd_client", lambda: Client())
    monkeypatch.setattr(relay, "public_host", public)
    res = web.post("/relay/api/fwd", content=b'{"model":"m"}', headers={
        "x-afh-target": "https://api.example.com/v1/chat/completions", "authorization": "Bearer sk-test",
        "content-type": "application/json", "x-afh-ua": "Tester/1"})
    assert res.status_code == 200
    assert res.text == "data: one\n\ndata: two\n\n"
    assert "set-cookie" not in res.headers  # the provider's cookies stay out of agentflowharness.com
    assert seen["url"] == "https://api.example.com/v1/chat/completions" and seen["content"] == b'{"model":"m"}'
    sent = {k.lower(): v for k, v in seen["headers"].items()}
    assert sent["authorization"] == "Bearer sk-test" and sent["user-agent"] == "Tester/1"
    assert "cookie" not in sent and "x-afh-target" not in sent  # the AFH session never leaves


def test_owner_analytics_from_the_access_log(relay, tmp_path):
    chrome = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0 Safari/537.36"
    iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Safari/604.1"
    bot = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"

    def hit(ip, path, agent, status=200, referer="-", day="02/Nov/2026"):
        return f'{ip} - - [{day}:10:00:00 +0000] "GET {path} HTTP/2.0" {status} 100 "{referer}" "{agent}"\n'

    rotated = hit("1.1.1.1", "/", chrome, day="01/Nov/2026") + hit("1.1.1.1", "/relay/api/me", chrome, status=401, day="01/Nov/2026")
    (tmp_path / "access.log.1").write_text(rotated)
    (tmp_path / "access.log").write_text("".join([
        hit("1.1.1.1", "/", chrome, referer="https://www.google.com/"),
        hit("1.1.1.1", "/download", chrome, referer="https://agentflowharness.com/"),
        hit("1.1.1.1", "/downloads/AFH-Setup-1.10.0.exe", chrome),
        hit("1.1.1.1", "/downloads/AFH-Setup-1.10.0.exe", chrome, status=206),  # a resumed download is the same one
        hit("2.2.2.2", "/features", iphone),
        hit("2.2.2.2", "/v/20261101/styles.css", iphone, status=304),
        hit("8.8.8.8", "/", "Mozilla/5.0 (iPhone; CPU iPhone OS 13_2_3 like Mac OS X) Mobile/15E148"),  # a scanner: never runs the page
        hit("2.2.2.2", "/downloads/AFH-Remote-1.11.0.ipa", iphone),
        hit("3.3.3.3", "/downloads/AFH-Remote-1.11.0.apk", "Mozilla/5.0 (Linux; Android 15) Chrome/150.0 Mobile Safari/537.36"),
        hit("4.4.4.4", "/", bot),
        hit("4.4.4.4", "/styles.css", bot),
        hit("1.1.1.1", "/relay/api/me", chrome, status=401),
        hit("5.5.5.5", "/downloads/latest.yml?noCache=1", "electron-builder"),
        hit("5.5.5.5", "/downloads/latest.yml?noCache=2", "electron-builder"),
        hit("6.6.6.6", "/relay/api/me", "Dart/3.5 (dart:io)"),
        hit("1.1.1.1", "/styles.css", chrome),
        hit("1.1.1.1", "/nope", chrome, status=404),
    ]))

    owner, stranger = TestClient(relay.app), TestClient(relay.app)
    owner.post("/relay/api/signup", json={"email": "owner@example.com", "password": "correct horse"})
    stranger.post("/relay/api/signup", json={"email": "someone@example.com", "password": "correct horse"})
    assert stranger.get("/relay/api/admin/stats").status_code == 404  # not even a hint that it exists
    assert TestClient(relay.app).get("/relay/api/admin/stats").status_code == 404

    s = owner.get("/relay/api/admin/stats?days=365").json()
    assert s["downloads"]["total"] == {"windows": 1, "android": 1, "ios": 1}
    assert {v["key"] for v in s["downloads"]["versions"]} == {"windows 1.10.0", "ios 1.11.0", "android 1.11.0"}
    assert s["desktop"]["range"] == 1 and s["phone"]["range"] == 1
    assert s["site"]["range"] == 2  # bots and scanners are left out, the same browser on two days is one visitor
    assert {d["day"]: d["visitors"] for d in s["site"]["daily"]}["2026-11-01"] == 1
    assert {p["key"]: p["n"] for p in s["site"]["pages"]} == {"/": 2, "/download": 1, "/features": 1}
    assert s["site"]["referrers"] == [{"key": "google.com", "n": 1}]
    assert s["accounts"]["users"] == 2

    # later lines are read once, from where the last read stopped
    with open(tmp_path / "access.log", "a") as f:
        f.write(hit("7.7.7.7", "/docs", chrome) + hit("7.7.7.7", "/js/layout.js", chrome))
    s = owner.get("/relay/api/admin/stats?days=365").json()
    assert s["site"]["range"] == 3 and s["site"]["views"] == 5  # page views: each page once per visitor and day


def _report(n=0, version="1.39.2", fp="ab" * 8, kind="provider", install="1" * 32, **extra):
    return {"id": f"{n:032x}", "time": 1_795_000_000_000, "install": install, "kind": kind, "title": "openai HTTP 500: boom",
            "fingerprint": fp, "count": 1, "app": {"version": version, "os": "Windows 11 (10.0.26300)"},
            "provider": {"kind": "openai", "status": 500, "response": "{}"}, **extra}


def test_error_reports_group_into_issues(relay):
    app = TestClient(relay.app)
    bad = [{"kind": "nope"}, _report(1, fp="not-hex"), "x", _report(2, install="short")]
    assert app.post("/relay/api/reports", json={"reports": bad}).json()["accepted"] == 0
    sent = [_report(10), _report(11, install="2" * 32), _report(12, fp="cd" * 8, kind="exception", exception={"type": "KeyError"})]
    assert app.post("/relay/api/reports", json={"reports": sent}).json()["accepted"] == 3
    assert app.post("/relay/api/reports", json={"reports": sent[:1]}).json()["accepted"] == 0  # a resend is counted once

    owner, stranger = TestClient(relay.app), TestClient(relay.app)
    owner.post("/relay/api/signup", json={"email": "owner@example.com", "password": "correct horse"})
    stranger.post("/relay/api/signup", json={"email": "someone@example.com", "password": "correct horse"})
    for client in (stranger, TestClient(relay.app)):
        assert client.get("/relay/api/admin/errors").status_code == 404
        assert client.get(f"/relay/api/admin/errors/{'ab' * 8}").status_code == 404
        assert client.patch(f"/relay/api/admin/errors/{'ab' * 8}", json={"status": "resolved"}).status_code == 404
        assert client.delete(f"/relay/api/admin/errors/{'ab' * 8}").status_code == 404

    o = owner.get("/relay/api/admin/errors?status=").json()
    assert o["summary"]["open"] == 2 and o["summary"]["eventsToday"] == 3 and o["summary"]["installs"] == 2
    top = next(i for i in o["issues"] if i["fp"] == "ab" * 8)
    assert top["period"] == 2 and top["installs"] == 2 and top["statusCode"] == 500 and top["provider"] == "openai"
    assert o["providers"] == [{"name": "openai", "n": 2, "issues": 1}]
    assert owner.get("/relay/api/admin/errors?kind=exception").json()["issues"][0]["fp"] == "cd" * 8
    assert owner.get("/relay/api/admin/errors?q=HTTP%20500").json()["issues"][0]["fp"] == "ab" * 8

    one = owner.get(f"/relay/api/admin/errors/{'ab' * 8}").json()
    assert len(one["reports"]) == 2 and one["reports"][0]["provider"]["status"] == 500 and one["installs"] == 2

    # resolved, then the same version again: still resolved; a newer version: it came back
    assert owner.patch(f"/relay/api/admin/errors/{'ab' * 8}", json={"status": "resolved", "note": "fixed in abc123"}).json()["status"] == "resolved"
    assert owner.get("/relay/api/admin/errors").json()["summary"]["open"] == 1
    app.post("/relay/api/reports", json={"reports": [_report(13)]})
    assert owner.get(f"/relay/api/admin/errors/{'ab' * 8}").json()["status"] == "resolved"
    app.post("/relay/api/reports", json={"reports": [_report(14, version="1.39.3")]})
    back = owner.get(f"/relay/api/admin/errors/{'ab' * 8}").json()
    assert back["status"] == "open" and back["regressed"] and back["note"] == "fixed in abc123" and back["lastVersion"] == "1.39.3"
    assert owner.get("/relay/api/admin/errors").json()["summary"]["regressions"] == 1

    assert owner.delete(f"/relay/api/admin/errors/{'ab' * 8}").json() == {"deleted": True}
    assert owner.get(f"/relay/api/admin/errors/{'ab' * 8}").status_code == 404


def test_the_mcp_server_and_the_site_search(relay, tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("site_agent_files", ROOT / "scripts" / "site_agent_files.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    site = tmp_path / "site"
    monkeypatch.setenv("AFH_HOME", str(tmp_path / "home"))
    gen.build(ROOT / "website", site)
    (site / "downloads").mkdir()
    (site / "downloads" / "latest.yml").write_text("version: 9.8.7\n", encoding="utf-8")
    (site / "data").mkdir()
    (site / "data" / "providers.json").write_bytes((ROOT / "website" / "data" / "providers.json").read_bytes())
    monkeypatch.setenv("AFH_SITE_DIR", str(site))
    app = TestClient(relay.app)

    init = app.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}).json()
    assert init["result"]["serverInfo"]["version"] == "9.8.7" and init["result"]["protocolVersion"] == "2025-06-18"
    assert app.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    tools = app.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()["result"]["tools"]
    assert len(tools) == 4 and all(t["annotations"]["readOnlyHint"] for t in tools)
    found = app.post("/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                   "params": {"name": "afh_search_site", "arguments": {"query": "install windows"}}}).json()["result"]
    assert not found["isError"] and found["content"][0]["text"].startswith("# Search results for: install windows")
    page = app.post("/mcp", json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "afh_read_page", "arguments": {"page": "nope"}}}).json()
    assert page["result"]["isError"]
    assert app.post("/mcp", json={"jsonrpc": "2.0", "id": 5, "method": "nope"}).json()["error"]["code"] == -32601
    assert app.post("/mcp", content=b"{not json").status_code == 400
    assert app.get("/mcp").status_code == 405

    r = app.get("/.well-known/search?q=local%20API")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown") and "Accept-Query" in r.headers
    assert r.text.startswith("# Search results for: local API") and "https://agentflowharness.com/api" in r.text
    assert app.get("/.well-known/search").status_code == 400


def test_a_computer_of_the_account_approves_the_link_of_the_server_it_installed_the_agent_on(relay):
    with TestClient(relay.app) as c:
        c.post("/relay/api/signup", json={"email": "a@example.com", "password": "correct horse"})
        session = c.post("/relay/api/signin", json={"email": "a@example.com", "password": "correct horse", "kind": "desktop"}).json()["token"]
        laptop = c.post("/relay/api/computers", json={"name": "Laptop"}, headers={"authorization": f"Bearer {session}"}).json()
        start = c.post("/relay/api/link/start", json={"name": "Server agent"}).json()
        assert c.post(f"/relay/api/link/{start['code']}/approve", headers={"authorization": "Bearer afhc_nope"}).status_code == 401
        r = c.post(f"/relay/api/link/{start['code']}/approve", headers={"authorization": f"Bearer {laptop['token']}"})
        assert r.status_code == 200 and r.json()["computer"]["name"] == "Server agent"
        got = c.get("/relay/api/link/poll", params={"poll": start["poll"]}).json()
        assert got["email"] == "a@example.com" and got["computer"]["token"].startswith("afhc_")
        listed = c.get("/relay/api/peers", headers={"authorization": f"Bearer {laptop['token']}"}).json()["computers"]
        assert [x["name"] for x in listed] == ["Server agent"]  # on the same account as the computer that approved it
        for path in ("screen", "pulse", "chat/memory", "chat/routine"):
            assert c.get(f"/relay/api/peer/{listed[0]['id']}/{path}", headers={"authorization": f"Bearer {laptop['token']}"}).status_code == 503, path  # allowed, offline
        assert c.get(f"/relay/api/peer/{listed[0]['id']}/memory", headers={"authorization": f"Bearer {laptop['token']}"}).status_code == 404


def test_the_relay_lets_through_every_request_one_afh_answers_another(relay):
    """The relay and the desktop each check a peer path; a request the desktop answers must not die at the relay
    (the model page and the vault of an agent on another computer did, until 1.47)."""
    from afh import cloud

    for p in ("info", "profile", "screen", "pulse", "chat", "chat/message", "chat/file", "chat/stop", "chat/memory", "chat/routine", "chat/models", "chat/model",
              "chat/vault", "chat/apps", "chat/call", "chat/answer/q_1", "tasks", "tasks/ses_1", "tasks/ses_1/message", "tasks/ses_1/stop"):
        assert cloud.PEER_PATH.fullmatch("/api/peer/" + p), p
        assert relay.PEER_PATH.fullmatch(p), p
    for p in ("sessions", "chat/apps/x", "chat/../sessions", "settings"):
        assert not relay.PEER_PATH.fullmatch(p) and not cloud.PEER_PATH.fullmatch("/api/peer/" + p), p


def test_a_triggers_link_reaches_that_computers_hook_and_nothing_else(relay):
    """Anything may open /relay/hook/<computer>/<key>: no account. It reaches /api/hook/<key> on that computer only."""
    key = "k" * 32
    with TestClient(relay.app) as c:
        c.post("/relay/api/signup", json={"email": "h@example.com", "password": "correct horse"})
        session = c.post("/relay/api/signin", json={"email": "h@example.com", "password": "correct horse", "kind": "desktop"}).json()["token"]
        comp = c.post("/relay/api/computers", json={"name": "PC"}, headers={"authorization": f"Bearer {session}"}).json()
        outside = TestClient(relay.app)  # a service on the internet: no sign-in at all
        assert outside.post(f"/relay/hook/{comp['id']}/{key}", json={"x": 1}).status_code == 503  # the computer is off
        assert outside.get(f"/relay/hook/c_nobody/{key}").status_code == 404
        assert outside.get(f"/relay/hook/{comp['id']}/short").status_code == 404
        assert outside.post(f"/relay/hook/{comp['id']}/{key}", content=b"x" * 70_000).status_code == 413
        with c.websocket_connect("/relay/agent", headers={"authorization": f"Bearer {comp['token']}"}) as ws:
            seen = []

            def answer():
                req = json.loads(ws.receive_text())
                seen.append(req)
                body = base64.b64encode(b'{"ok":true}').decode()
                ws.send_text(json.dumps({"t": "res", "id": req["id"], "status": 200, "headers": {"content-type": "application/json"}, "body": body, "end": True}))

            t = threading.Thread(target=answer)
            t.start()
            r = c.post(f"/relay/hook/{comp['id']}/{key}?shop=1", json={"order": 7}, cookies={})
            t.join(timeout=5)
            assert r.status_code == 200 and r.json() == {"ok": True}
            assert seen[0]["path"] == f"/api/hook/{key}" and seen[0]["query"] == "shop=1" and "peer" not in seen[0]
            assert json.loads(base64.b64decode(seen[0]["body"])) == {"order": 7}


def test_every_database_connection_is_closed_after_use(relay):
    """The relay ran out of files on the server (1024 open, almost all relay.db): a `with` block on a plain
    sqlite3 connection only commits. Every connection must be closed when its block ends."""
    import sqlite3

    import analytics
    import errors

    for mod in (relay, analytics, errors):
        with mod.db() as con:
            con.execute("SELECT 1")
        with pytest.raises(sqlite3.ProgrammingError):
            con.execute("SELECT 1")
    with pytest.raises(ZeroDivisionError):  # closed after an error too
        with relay.db() as con:
            1 / 0
    with pytest.raises(sqlite3.ProgrammingError):
        con.execute("SELECT 1")
    phone = TestClient(relay.app)
    for _ in range(30):
        phone.get("/relay/api/me")


def test_an_afh_with_no_account_fetches_its_own_sign_in_once(relay):
    with TestClient(relay.app) as server:
        browser = TestClient(relay.app)
        state, pickup = "state-" + "b" * 20, "p" * 32
        assert server.post("/relay/api/oauth/wait", json={"state": state}).status_code == 401  # no account and no pickup secret
        assert server.post("/relay/api/oauth/wait", json={"state": state, "pickup": pickup}).json() == {"ok": True, "pickup": True}
        assert server.post("/relay/api/oauth/pickup", json={"state": state, "pickup": pickup}).status_code == 202  # still waiting
        assert server.post("/relay/api/oauth/pickup", json={"state": state, "pickup": "x" * 32}).status_code == 404  # someone else
        back = browser.get(f"/relay/api/oauth/back?code=abc&state={state}")
        assert back.status_code == 200 and "go back to AFH" in back.text
        assert server.post("/relay/api/oauth/pickup", json={"state": state, "pickup": "x" * 32}).status_code == 404
        got = server.post("/relay/api/oauth/pickup", json={"state": state, "pickup": pickup})
        assert got.json() == {"query": f"code=abc&state={state}"}
        assert server.post("/relay/api/oauth/pickup", json={"state": state, "pickup": pickup}).status_code == 404  # once


def test_sync_off_keeps_a_computers_rafiq_off_the_phone(relay):
    with TestClient(relay.app) as phone:
        phone.post("/relay/api/signup", json={"email": "s@example.com", "password": "correct horse"})
        session = phone.post("/relay/api/signin", json={"email": "s@example.com", "password": "correct horse", "kind": "app"}).json()["token"]
        me = {"authorization": f"Bearer {session}"}
        comp = phone.post("/relay/api/computers", json={"name": "PC"}, headers=me).json()
        assert phone.get("/relay/api/me", headers=me).json()["prefs"] == {"sync": True}  # on, as it always was
        assert TestClient(relay.app).get("/relay/api/prefs").status_code == 401
        # the computer reads and sets it with its own token too
        pc = {"authorization": f"Bearer {comp['token']}"}
        assert phone.put("/relay/api/prefs", json={"sync": False, "nonsense": 1}, headers=pc).json() == {"sync": False}
        assert phone.get("/relay/api/prefs", headers=me).json() == {"sync": False}
        r = phone.get(f"/r/{comp['id']}/api/agent/chat", headers=me)
        assert r.status_code == 403 and "Sync is off" in r.json()["error"]
        assert phone.get(f"/r/{comp['id']}/api/sessions", headers=me).status_code == 503  # the rest of the computer is not Sync's: offline here
        phone.put("/relay/api/prefs", json={"sync": True}, headers=me)
        assert phone.get(f"/r/{comp['id']}/api/agent/chat", headers=me).status_code == 503


def test_a_computer_notifies_the_accounts_phones_and_only_those(relay, monkeypatch):
    phone = TestClient(relay.app)
    app_token = phone.post("/relay/api/signup", json={"email": "p@example.com", "password": "correct horse", "kind": "app"}).json()["token"]
    mine = {"authorization": f"Bearer {app_token}"}
    comp = phone.post("/relay/api/computers", json={"name": "Home"}, headers=mine).json()
    pc = {"authorization": f"Bearer {comp['token']}"}
    other = TestClient(relay.app).post("/relay/api/signup", json={"email": "q@example.com", "password": "correct horse", "kind": "app"}).json()["token"]

    # a phone hands over its token (twice is once), someone else's phone its own
    assert phone.post("/relay/api/push/token", json={"token": "t" * 40}).status_code == 401
    assert phone.post("/relay/api/push/token", json={"token": "short"}, headers=mine).status_code == 400
    for _ in range(2):
        assert phone.post("/relay/api/push/token", json={"token": "a" * 40, "platform": "android"}, headers=mine).json()["ok"]
    phone.post("/relay/api/push/token", json={"token": "b" * 40, "platform": "ios"}, headers=mine)
    phone.post("/relay/api/push/token", json={"token": "z" * 40}, headers={"authorization": f"Bearer {other}"})
    assert phone.get("/relay/api/push", headers=pc).json() == {"ready": False, "phones": 2}
    assert phone.get("/relay/api/push", headers=mine).status_code == 401  # a computer's question

    # no key on the server: it says so
    assert phone.post("/relay/api/push", json={"title": "Rafiq", "body": "Done."}, headers=pc).status_code == 503

    took = []

    async def fake(rows, title, body, data=None):
        took.append((sorted(r["token"][0] + ":" + r["platform"] for r in rows), title, body, data))
        return 1, ["b" * 40]  # the iPhone's token is no longer known

    monkeypatch.setattr(relay.push, "ready", lambda: True)
    monkeypatch.setattr(relay.push, "send", fake)
    assert phone.post("/relay/api/push", json={"title": "Rafiq", "body": "  "}, headers=pc).status_code == 400
    assert phone.post("/relay/api/push", json={"title": "Rafiq", "body": "Done.", "kind": "nonsense"}, headers=mine).status_code == 401
    r = phone.post("/relay/api/push", json={"title": "Rafiq", "body": "Done.", "kind": "nonsense"}, headers=pc)
    assert r.json() == {"sent": 1, "phones": 1}
    assert took == [(["a:android", "b:ios"], "Rafiq", "Done.", {"kind": "message", "computer": comp["id"]})]
    assert phone.get("/relay/api/push", headers=pc).json()["phones"] == 1  # the dead token is forgotten

    # signing the phone's notifications off
    assert phone.post("/relay/api/push/forget", json={"token": "a" * 40}, headers=mine).json()["ok"]
    assert phone.get("/relay/api/push", headers=pc).json()["phones"] == 0


def test_a_push_message_is_shaped_for_each_phone(relay):
    a = relay.push.message("tok", "android", "Rafiq", "x" * 900, {"kind": "message", "none": None})["message"]
    assert a["android"]["priority"] == "HIGH" and "notification" not in a  # the app decides whether to show it
    assert a["data"]["kind"] == "message" and len(a["data"]["body"]) == 500 and "none" not in a["data"]
    i = relay.push.message("tok", "ios", "Rafiq", "Hi")["message"]
    assert i["notification"] == {"title": "Rafiq", "body": "Hi"} and "android" not in i
