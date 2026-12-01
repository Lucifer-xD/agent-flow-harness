"""Connectors (1.42): the catalog, a real OAuth sign-in against a local MCP server (discovery, client
registration, PKCE, the loopback callback, refresh), token and no-auth connectors, custom ones, and the
errors the window shows."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import secrets
import socket
import threading
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import httpx2
import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from afh.engine import connectors as conn
from test_engine_features import home  # noqa: F401 - fixture


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeApp:
    """An app's remote MCP server with its own OAuth server, like Linear's or Notion's."""

    def __init__(self, port: int):
        self.base = f"http://127.0.0.1:{port}"
        self.clients: dict[str, dict] = {}
        self.codes: dict[str, dict] = {}
        self.access: dict[str, float] = {}  # token -> expiry
        self.refresh: set[str] = set()
        self.grants: list[str] = []
        self.public_token = "pat-123"
        routes = [
            Route("/mcp", self.mcp, methods=["POST", "GET"]),
            Route("/open", self.open_mcp, methods=["POST"]),
            Route("/pat", self.pat_mcp, methods=["POST"]),
            Route("/.well-known/oauth-protected-resource/mcp", self.prm),
            Route("/.well-known/oauth-protected-resource", self.prm),
            Route("/.well-known/oauth-authorization-server", self.asm),
            Route("/register", self.register, methods=["POST"]),
            Route("/authorize", self.authorize),
            Route("/token", self.token, methods=["POST"]),
        ]
        self.app = Starlette(routes=routes)

    def ok(self) -> JSONResponse:
        return JSONResponse({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "fake", "version": "1"}}})

    async def mcp(self, req: Request):
        auth = req.headers.get("authorization", "")
        tok = auth[7:] if auth.startswith("Bearer ") else ""
        if tok in self.access and self.access[tok] > time.time():
            return self.ok()
        return Response(status_code=401, headers={"www-authenticate": f'Bearer resource_metadata="{self.base}/.well-known/oauth-protected-resource/mcp"'})

    async def open_mcp(self, req: Request):
        return self.ok()

    async def pat_mcp(self, req: Request):
        return self.ok() if req.headers.get("authorization") == f"Bearer {self.public_token}" else Response(status_code=401)

    async def prm(self, req: Request):
        return JSONResponse({"resource": f"{self.base}/mcp", "authorization_servers": [self.base]})

    async def asm(self, req: Request):
        return JSONResponse({"issuer": self.base, "authorization_endpoint": f"{self.base}/authorize", "token_endpoint": f"{self.base}/token",
                             "registration_endpoint": f"{self.base}/register", "response_types_supported": ["code"],
                             "grant_types_supported": ["authorization_code", "refresh_token"], "code_challenge_methods_supported": ["S256"],
                             "token_endpoint_auth_methods_supported": ["none"]})

    async def register(self, req: Request):
        body = await req.json()
        cid = "client-" + secrets.token_hex(4)
        self.clients[cid] = body
        return JSONResponse({**body, "client_id": cid, "client_id_issued_at": int(time.time())}, status_code=201)

    async def authorize(self, req: Request):
        q = req.query_params
        assert q["client_id"] in self.clients and q["code_challenge_method"] == "S256"
        assert q["redirect_uri"] in self.clients[q["client_id"]]["redirect_uris"]
        code = secrets.token_hex(8)
        self.codes[code] = {"challenge": q["code_challenge"], "client": q["client_id"], "redirect": q["redirect_uri"]}
        return RedirectResponse(f"{q['redirect_uri']}?{urlencode({'code': code, 'state': q['state']})}", status_code=302)

    def issue(self, expires_in: int = 3600) -> JSONResponse:
        access, refresh = "at-" + secrets.token_hex(6), "rt-" + secrets.token_hex(6)
        self.access[access] = time.time() + expires_in
        self.refresh.add(refresh)
        return JSONResponse({"access_token": access, "token_type": "Bearer", "expires_in": expires_in, "refresh_token": refresh})

    async def token(self, req: Request):
        f = dict(await req.form())
        self.grants.append(f["grant_type"])
        if f["grant_type"] == "authorization_code":
            c = self.codes.pop(f["code"], None)
            want = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            if not c or c["challenge"] != want or c["redirect"] != f["redirect_uri"]:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            return self.issue()
        if f["grant_type"] == "refresh_token" and f["refresh_token"] in self.refresh:
            self.refresh.discard(f["refresh_token"])
            return self.issue()
        return JSONResponse({"error": "invalid_grant"}, status_code=400)


@pytest.fixture()
def fake_app():
    port = free_port()
    fake = FakeApp(port)
    server = uvicorn.Server(uvicorn.Config(fake.app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield fake
    server.should_exit = True
    t.join(5)


@pytest.fixture()
def cx(home, monkeypatch):
    """A clean connectors module: its own callback port, no engine, the bundled catalog only."""
    port = free_port()
    monkeypatch.setattr(conn, "CALLBACK_PORT", port)
    monkeypatch.setattr(conn, "REDIRECT", f"http://127.0.0.1:{port}{conn.CALLBACK_PATH}")
    monkeypatch.setattr(conn, "ENGINE", None)
    monkeypatch.setattr(conn, "_remote", {"catalog": None, "fetched": time.time()})
    monkeypatch.setattr(conn, "_signins", {})
    return conn


def test_catalog_is_valid_and_every_entry_is_https():
    cat = conn._bundled()
    cats = {c["id"] for c in cat["categories"]}
    ids = [c["id"] for c in cat["connectors"]]
    assert len(ids) == len(set(ids)) and len(ids) >= 20
    for c in cat["connectors"]:
        assert conn.ID_RE.match(c["id"]), c["id"]
        assert c["url"].startswith("https://"), c["id"]
        assert c["auth"] in ("oauth", "google", "token", "none"), c["id"]
        assert c["category"] in cats, c["id"]
        assert c.get("name") and c.get("description"), c["id"]
    assert {"gmail", "github", "notion", "linear"} <= set(ids)


def test_site_catalog_adds_and_updates_but_cant_inject_bad_entries(cx, monkeypatch):
    monkeypatch.setattr(conn, "_remote", {"fetched": time.time(), "catalog": {"version": 99, "categories": [{"id": "new", "name": "New"}], "connectors": [
        {"id": "fresh", "name": "Fresh", "description": "x", "category": "new", "auth": "oauth", "url": "https://fresh.example/mcp"},
        {"id": "evil", "name": "Evil", "description": "x", "category": "new", "auth": "oauth", "url": "http://evil.example/mcp"},
        {"id": "Bad Id", "name": "Bad", "description": "x", "category": "new", "auth": "oauth", "url": "https://x.example"},
        {"id": "notion", "name": "Notion", "description": "updated", "auth": "oauth", "url": "https://mcp.notion.com/mcp"},
        {"id": "linear", "hidden": True, "auth": "oauth", "url": "https://mcp.linear.app/mcp"},
    ]}})
    cat = conn.catalog()
    by = {c["id"]: c for c in cat["connectors"]}
    assert "fresh" in by and "evil" not in by and "Bad Id" not in by and "linear" not in by
    assert by["notion"]["description"] == "updated" and by["notion"]["category"]  # merged, the category kept
    assert cat["version"] == 99 and "new" in {c["id"] for c in cat["categories"]}


def test_public_never_shows_tokens_or_the_google_secret(cx):
    conn.set_google("123-abc.apps.googleusercontent.com", "GOCSPX-secret")
    conn._update("github", connected=True, enabled=True, token="ghp_secret", tokens={"access_token": "at-secret"})
    text = json.dumps(conn.public())
    assert "ghp_secret" not in text and "at-secret" not in text and "GOCSPX-secret" not in text
    pub = conn.public()
    assert pub["google"]["configured"] and pub["google"]["clientId"].endswith("…")
    with pytest.raises(ValueError, match="Google client ID"):
        conn.set_google("not-a-google-id", "x")


def test_real_oauth_sign_in_round_trip_and_refresh(cx, fake_app):
    cid = conn.add_custom("Fake App", f"{fake_app.base}/mcp")
    assert cid == "fake-app" and conn.find(cid)["custom"]

    async def flow():
        out = await conn.connect(cid)
        auth_url = out["url"]
        q = parse_qs(urlsplit(auth_url).query)
        assert q["code_challenge_method"] == ["S256"] and q["redirect_uri"] == [conn.REDIRECT]
        assert conn.public()["connectors"][-1]["state"] == "signing-in"
        # the browser: the app's sign-in page sends it back to AFH's loopback callback
        async with httpx.AsyncClient(follow_redirects=True) as browser:
            page = await browser.get(auth_url)
        assert page.status_code == 200
        await asyncio.wait_for(conn._signins[cid]["task"], 20)
        assert conn._signins[cid]["error"] == ""

        rec = conn._record(cid)
        assert rec["connected"] and rec["tokens"]["access_token"] in fake_app.access and rec["client"]["client_id"] in fake_app.clients
        assert fake_app.grants == ["authorization_code"]
        assert conn.mcp_servers() == [{"name": cid, "url": f"{fake_app.base}/mcp", "connector": cid}]

        # later: the token ran out; the MCP connection refreshes it on its own, without a browser
        conn._update(cid, expires_at=time.time() - 10)
        old = rec["tokens"]["access_token"]
        async with httpx2.AsyncClient(auth=conn.http_auth(cid)) as client:
            r = await client.post(f"{fake_app.base}/mcp", json=conn.INIT)
        assert r.status_code == 200
        assert fake_app.grants == ["authorization_code", "refresh_token"]
        assert conn._record(cid)["tokens"]["access_token"] != old

        # a sign-in that can't be refreshed asks for a new sign-in instead of opening a browser
        fake_app.refresh.clear()
        fake_app.access.clear()
        conn._update(cid, expires_at=time.time() - 10)
        with pytest.raises(BaseException) as e:
            async with httpx2.AsyncClient(auth=conn.http_auth(cid)) as client:
                await client.post(f"{fake_app.base}/mcp", json=conn.INIT)
        assert "sign in again" in conn._message(e.value).lower()

        await conn.disconnect(cid)
        assert conn._record(cid) == {} and conn.mcp_servers() == []

    asyncio.run(flow())


def test_cancel_a_waiting_sign_in(cx, fake_app):
    cid = conn.add_custom("Fake App", f"{fake_app.base}/mcp")

    async def flow():
        out = await conn.connect(cid)
        assert out["url"]
        conn.cancel(cid)
        with pytest.raises(asyncio.CancelledError):
            await conn._signins[cid]["task"]
        assert conn._signins[cid]["error"] == "Cancelled" and not conn._record(cid).get("connected")

    asyncio.run(flow())


def test_token_and_no_auth_connectors(cx, fake_app, monkeypatch):
    cat = conn._bundled()
    cat["connectors"] += [
        {"id": "pat-app", "name": "PAT App", "description": "x", "category": cat["categories"][0]["id"], "auth": "token", "url": f"{fake_app.base}/pat",
         "token": {"label": "personal access token"}},
        {"id": "open-app", "name": "Open App", "description": "x", "category": cat["categories"][0]["id"], "auth": "none", "url": f"{fake_app.base}/open"},
    ]
    monkeypatch.setattr(conn, "_bundled", lambda: cat)

    async def flow():
        with pytest.raises(ValueError, match="personal access token"):
            await conn.connect("pat-app")
        with pytest.raises(ValueError, match="did not accept"):
            await conn.connect("pat-app", token="wrong")
        assert await conn.connect("pat-app", token="  pat-123 ") == {"connected": True}
        assert await conn.connect("open-app") == {"connected": True}
        servers = {s["name"]: s for s in conn.mcp_servers()}
        assert servers["pat-app"]["headers"] == {"Authorization": "Bearer pat-123"}
        assert "headers" not in servers["open-app"]
        await conn.set_enabled("open-app", False)
        assert "open-app" not in {s["name"] for s in conn.mcp_servers()}
        assert {c["id"]: c["state"] for c in conn.public()["connectors"]}["open-app"] == "paused"
        with pytest.raises(KeyError):
            await conn.set_enabled("gmail", True)

    asyncio.run(flow())


def test_custom_connectors_need_a_safe_address(cx):
    with pytest.raises(ValueError, match="https"):
        conn.add_custom("x", "http://example.com/mcp")
    with pytest.raises(ValueError, match="auth"):
        conn.add_custom("x", "https://example.com/mcp", auth="token")
    a = conn.add_custom("My Server", "https://example.com/mcp")
    b = conn.add_custom("My Server", "https://example.com/other")
    g = conn.add_custom("Gmail", "https://example.com/gmail")
    assert (a, b) == ("my-server", "my-server-2") and g != "gmail"  # never takes a catalog id


def test_google_needs_its_client_first_and_errors_are_400(cx):
    async def flow():
        with pytest.raises(ValueError, match="Set up Google"):
            await conn.connect("gmail")
        with pytest.raises(KeyError):
            await conn.connect("no-such-connector")

    asyncio.run(flow())
    assert issubclass(conn.ConnectorError, ValueError)  # the API answers 400 with the message, not 500


def test_google_sign_in_url_asks_for_offline_access():
    url = conn._google_url("https://accounts.google.com/o/oauth2/v2/auth?client_id=x&scope=a")
    q = parse_qs(urlsplit(url).query)
    assert q["access_type"] == ["offline"] and q["prompt"] == ["consent"] and q["client_id"] == ["x"]
