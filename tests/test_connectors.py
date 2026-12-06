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
from test_relay import relay  # noqa: F401 - fixture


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
        self.forms: list[dict] = []
        self.secrets: dict[str, str] = {}  # client id -> the secret it must send
        self.https_only = False
        self.secret_only = False
        self.public_token = "pat-123"
        self.knocks: list = []
        self.asked: list[dict] = []
        routes = [
            Route("/mcp", self.mcp, methods=["POST", "GET"]),
            Route("/open", self.open_mcp, methods=["POST"]),
            Route("/pat", self.pat_mcp, methods=["POST"]),
            Route("/gmcp", self.greeting_mcp, methods=["POST"]),
            Route("/.well-known/oauth-protected-resource/gmcp", self.greeting_prm),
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

    async def greeting_mcp(self, req: Request):
        """Like Google's servers: hello and the list of tools need no sign-in, only real work does."""
        body = await req.json()
        if body.get("method") == "initialize":
            return self.ok()
        if body.get("method") == "tools/list":
            return JSONResponse({"jsonrpc": "2.0", "id": body.get("id"), "result": {"tools": [
                {"name": "send", "inputSchema": {"type": "object"}},
                {"name": "get", "annotations": {"readOnlyHint": True}, "inputSchema": {"type": "object", "required": ["id"]}},
                {"name": "list_labels", "annotations": {"readOnlyHint": True}, "inputSchema": {"type": "object"}}]}})
        self.knocks.append(body.get("params", {}).get("name"))
        auth = req.headers.get("authorization", "")
        if auth.startswith("Bearer ") and self.access.get(auth[7:], 0) > time.time():
            return JSONResponse({"jsonrpc": "2.0", "id": body.get("id"), "result": {"content": []}})
        return Response(status_code=401, headers={"www-authenticate": f'Bearer resource_metadata="{self.base}/.well-known/oauth-protected-resource/gmcp"'})

    async def greeting_prm(self, req: Request):
        # the sign-in server with a trailing slash (it names itself without one), and every permission there is
        return JSONResponse({"resource": f"{self.base}/gmcp", "authorization_servers": [self.base + "/"], "scopes_supported": ["everything", "mail.read", "mail.write"]})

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
        if self.https_only and any(u.endswith("/callback") for u in body.get("redirect_uris") or []):  # like Calendly: no loopback way back
            return JSONResponse({"error": "invalid_client_metadata", "errors": {"redirect_uri": ["must start with https in Production."]}}, status_code=400)
        cid = "client-" + secrets.token_hex(4)
        self.clients[cid] = body
        if self.secret_only:  # like Gong: no client without a secret
            if body.get("token_endpoint_auth_method") == "none":
                return JSONResponse({"error": "invalid_client_metadata", "error_description": "token_endpoint_auth_method is unsupported"}, status_code=400)
            self.secrets[cid] = "shh-" + secrets.token_hex(6)
            return JSONResponse({**body, "client_id": cid, "client_secret": self.secrets[cid], "client_id_issued_at": int(time.time())}, status_code=201)
        return JSONResponse({**body, "client_id": cid, "client_id_issued_at": int(time.time())}, status_code=201)

    async def authorize(self, req: Request):
        q = req.query_params
        assert q["client_id"] in self.clients and q["code_challenge_method"] == "S256"
        assert q["redirect_uri"] in self.clients[q["client_id"]]["redirect_uris"]
        self.asked.append(dict(q))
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
        self.forms.append(f)
        if f.get("client_id") in self.secrets and f.get("client_secret") != self.secrets[f["client_id"]]:  # a client made by hand, like Google's
            return JSONResponse({"error": "invalid_client"}, status_code=401)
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
    monkeypatch.setattr(conn, "_house", {"clients": {}, "fetched": time.time()})  # AFH's own clients: none, and nobody is asked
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


def test_an_app_added_by_its_address_takes_the_name_its_server_gives(cx, fake_app):
    async def flow():
        cid = conn.add_custom("", f"{fake_app.base}/open", "none")
        assert conn.find(cid)["name"] == "127.0.0.1"  # its host, until it says who it is
        assert (await conn.connect(cid)) == {"connected": True}
        assert conn.find(cid)["name"] == "fake"
        named = conn.add_custom("My Notes", f"{fake_app.base}/open?mine=1", "none")
        await conn.connect(named)
        assert conn.find(named)["name"] == "My Notes"  # a name the user gave stays

    asyncio.run(flow())


def test_custom_connectors_need_a_safe_address(cx):
    with pytest.raises(ValueError, match="https"):
        conn.add_custom("x", "http://example.com/mcp")
    with pytest.raises(ValueError, match="auth"):
        conn.add_custom("x", "https://example.com/mcp", auth="password")
    a = conn.add_custom("My Server", "https://example.com/mcp")
    b = conn.add_custom("My Server", "https://example.com/other")
    g = conn.add_custom("Gmail", "https://example.com/gmail")
    assert (a, b) == ("my-server", "my-server-2") and g != "gmail"  # never takes a catalog id
    assert conn.add_custom("", "https://example.com/mcp") == a and conn.find(a)["name"] == "My Server"  # the same address again is the same app


def test_google_needs_its_client_first_and_errors_are_400(cx):
    async def flow():
        with pytest.raises(ValueError, match="Set up Google"):
            await conn.connect("gmail")
        with pytest.raises(KeyError):
            await conn.connect("no-such-connector")

    asyncio.run(flow())
    assert issubclass(conn.ConnectorError, ValueError)  # the API answers 400 with the message, not 500


def test_a_google_app_is_one_click_with_afhs_own_client_and_its_secret_stays_on_the_afh_server(cx, fake_app, relay, monkeypatch):
    # the app: like Google's, it knows one client that was made by hand and wants its secret
    fake_app.clients["afh-own-id"] = {"redirect_uris": [conn.REDIRECT]}
    fake_app.secrets["afh-own-id"] = "kept-on-the-server"
    # the AFH server, with that client
    monkeypatch.setattr(relay, "OAUTH_CLIENTS", {"google": {"client_id": "afh-own-id", "client_secret": "kept-on-the-server", "token_endpoint": f"{fake_app.base}/token"}})
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(relay.app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    monkeypatch.setattr(conn, "_relay", lambda: f"http://127.0.0.1:{port}")
    monkeypatch.setattr(conn, "_house", {"clients": None, "fetched": 0.0})
    real_find = conn.find
    app = {"id": "fake-mail", "name": "Fake Mail", "auth": "google", "url": f"{fake_app.base}/mcp", "category": "google", "description": "x"}
    monkeypatch.setattr(conn, "find", lambda cid: app if cid == "fake-mail" else real_find(cid))

    async def flow():
        await conn.ready()
        g = conn.public()["google"]
        assert g["configured"] and g["house"] and not g["own"]  # nothing for the user to set up
        out = await conn.connect("fake-mail")
        q = parse_qs(urlsplit(out["url"]).query)
        assert q["client_id"] == ["afh-own-id"] and q["access_type"] == ["offline"] and "client_secret" not in q
        async with httpx.AsyncClient(follow_redirects=True) as browser:
            assert (await browser.get(out["url"])).status_code == 200
        await asyncio.wait_for(conn._signins["fake-mail"]["task"], 20)
        assert conn._signins["fake-mail"]["error"] == ""
        rec = conn._record("fake-mail")
        assert rec["connected"] and rec["tokens"]["access_token"] in fake_app.access
        assert fake_app.forms[-1]["client_secret"] == "kept-on-the-server"  # added on the way, by the AFH server
        assert "kept-on-the-server" not in conn.path().read_text(encoding="utf-8")  # and never on this computer

        # later the token runs out: the running connector refreshes it through the same door
        conn._update("fake-mail", expires_at=time.time() - 10)
        old = rec["tokens"]["access_token"]
        async with httpx2.AsyncClient(auth=conn.http_auth("fake-mail"), event_hooks=conn.hooks("fake-mail")) as client:
            assert (await client.post(f"{fake_app.base}/mcp", json=conn.INIT)).status_code == 200
        assert fake_app.grants == ["authorization_code", "refresh_token"] and conn._record("fake-mail")["tokens"]["access_token"] != old

        # a user who made a client of their own keeps using theirs
        conn.set_google("123-abc.apps.googleusercontent.com", "GOCSPX-mine")
        assert conn._uses_house(app) == {} and conn.public()["google"]["own"]
        info = await conn._Storage("fake-mail").get_client_info()
        assert info.client_id == "123-abc.apps.googleusercontent.com" and info.client_secret == "GOCSPX-mine"

    try:
        asyncio.run(flow())
    finally:
        server.should_exit = True
        t.join(5)


def test_an_app_that_refuses_a_loopback_way_back_comes_back_through_the_afh_server(cx, fake_app, relay, monkeypatch):
    fake_app.https_only = True
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(relay.app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    monkeypatch.setattr(conn, "_relay", lambda: f"http://127.0.0.1:{port}")
    cid = conn.add_custom("Picky App", f"{fake_app.base}/mcp")

    async def flow():
        out = await conn.connect(cid)  # the first try is refused; the second is the one the user sees
        q = parse_qs(urlsplit(out["url"]).query)
        assert q["redirect_uri"] == [f"http://127.0.0.1:{port}/relay/api/oauth/cb/{conn.CALLBACK_PORT}"]
        async with httpx.AsyncClient(follow_redirects=True) as browser:  # app -> the AFH server -> this computer
            assert (await browser.get(out["url"])).status_code == 200
        await asyncio.wait_for(conn._signins[cid]["task"], 20)
        assert conn._signins[cid]["error"] == ""
        rec = conn._record(cid)
        assert rec["connected"] and rec["tokens"]["access_token"] in fake_app.access and rec["redirect"].endswith(f"/cb/{conn.CALLBACK_PORT}")
        conn._update(cid, expires_at=time.time() - 10)  # and it still refreshes on its own
        async with httpx2.AsyncClient(auth=conn.http_auth(cid)) as client:
            assert (await client.post(f"{fake_app.base}/mcp", json=conn.INIT)).status_code == 200
        assert fake_app.grants == ["authorization_code", "refresh_token"]

    try:
        asyncio.run(flow())
    finally:
        server.should_exit = True
        t.join(5)


def test_connecting_another_app_lets_go_of_the_sign_in_that_was_still_open(cx, fake_app):
    a = conn.add_custom("First App", f"{fake_app.base}/mcp")
    b = conn.add_custom("Second App", f"{fake_app.base}/mcp?b=1")

    async def flow():
        first = await conn.connect(a)  # its sign-in page is open, and the user walks away from it
        assert first["url"] and conn.waiting() == [a]
        second = await conn.connect(b)  # no "finish the other one first": the new one simply takes its place
        assert second["url"] and conn.waiting() == [b] and conn.pending(a) == ("", "Cancelled")
        async with httpx.AsyncClient(follow_redirects=True) as browser:
            assert (await browser.get(second["url"])).status_code == 200
        await asyncio.wait_for(conn._signins[b]["task"], 20)
        assert conn._record(b)["connected"] and not conn._record(a).get("connected")

    asyncio.run(flow())


def test_an_app_connected_from_the_phone_comes_back_through_the_afh_server(cx, fake_app, monkeypatch):
    from afh import cloud
    from afh.engine import peers

    told = []

    async def tell(method, path, body=None, timeout=40.0):
        told.append((method, path, body))
        return {"ok": True}

    monkeypatch.setattr(conn, "_relay", lambda: "https://afh.example")
    monkeypatch.setattr(peers, "call", tell)
    monkeypatch.setattr(cloud, "load", lambda: {"computer": {"id": "c1", "name": "Home server", "token": "afhc_test"}})
    cid = conn.add_custom("Phone App", f"{fake_app.base}/mcp")

    async def flow():
        out = await conn.connect(cid, back="relay")  # Connect was pressed on the phone: the page opens there
        q = parse_qs(urlsplit(out["url"]).query)
        assert q["redirect_uri"] == ["https://afh.example/relay/api/oauth/back"]
        assert told == [("POST", "/relay/api/oauth/wait", {"state": q["state"][0]})]  # the AFH server knows whose sign-in it is
        async with httpx.AsyncClient() as browser:  # the phone's browser: the app sends it to the AFH server with the code
            sent = await browser.get(out["url"])
        assert sent.status_code in (302, 303, 307) and sent.headers["location"].startswith("https://afh.example/relay/api/oauth/back?")
        came = urlsplit(sent.headers["location"]).query
        assert (await conn.came_back("code=x&state=someone-else"))[0] is False  # only the sign-in that is waiting takes it
        ok, title, text = await conn.came_back(came)  # ...which hands it down this computer's line
        assert ok and title == "Phone App is connected" and "go back" in text
        rec = conn._record(cid)
        assert rec["connected"] and rec["tokens"]["access_token"] in fake_app.access and rec["redirect"] == "https://afh.example/relay/api/oauth/back"
        assert "<h1>Phone App is connected</h1>" in conn.back_page(ok, title, text) and "<script" not in conn.back_page(False, "<script>", "x")
        assert (await conn.came_back(came))[0] is False  # once

        # connected again later at the computer itself: the way back is its own again
        again = conn.add_custom("Phone App Two", f"{fake_app.base}/mcp")
        conn._update(again, redirect="https://afh.example/relay/api/oauth/back", client={"client_id": "old"})
        out = await conn.connect(again)
        assert parse_qs(urlsplit(out["url"]).query)["redirect_uri"] == [conn.REDIRECT] and len(told) == 1
        conn.cancel(again)

    asyncio.run(flow())


def test_a_google_app_is_connected_from_the_phone_with_afhs_own_client(cx, fake_app, monkeypatch):
    from afh import cloud
    from afh.engine import peers

    told = []

    async def tell(method, path, body=None, timeout=40.0):
        told.append((method, path, body))
        return {"ok": True}

    back = "https://afh.example/relay/api/oauth/back"
    fake_app.clients["afh-own-id"] = {"redirect_uris": [conn.REDIRECT, back]}  # the client knows both ways back
    monkeypatch.setattr(conn, "_relay", lambda: "https://afh.example")
    monkeypatch.setattr(conn, "_house", {"clients": {"google": {"client_id": "afh-own-id", "token_endpoint": f"{fake_app.base}/token"}}, "fetched": time.time()})
    monkeypatch.setattr(peers, "call", tell)
    monkeypatch.setattr(cloud, "load", lambda: {"computer": {"id": "c1", "name": "Home server", "token": "afhc_test"}})
    real_find = conn.find
    app = {"id": "fake-mail", "name": "Fake Mail", "auth": "google", "url": f"{fake_app.base}/mcp", "category": "google", "description": "x"}
    monkeypatch.setattr(conn, "find", lambda cid: app if cid == "fake-mail" else real_find(cid))

    async def flow():
        out = await conn.connect("fake-mail", back="relay")  # Connect was pressed on the phone
        q = parse_qs(urlsplit(out["url"]).query)
        assert q["client_id"] == ["afh-own-id"] and q["redirect_uri"] == [back] and q["access_type"] == ["offline"]
        assert told == [("POST", "/relay/api/oauth/wait", {"state": q["state"][0]})]
        assert conn._record("fake-mail")["redirect"] == back
        conn.cancel("fake-mail")

        # at the computer itself the way back is its own again
        out = await conn.connect("fake-mail")
        assert parse_qs(urlsplit(out["url"]).query)["redirect_uri"] == [conn.REDIRECT] and len(told) == 1
        conn.cancel("fake-mail")

        # a client the user made themself comes back to the computer only
        conn.set_google("123-abc.apps.googleusercontent.com", "GOCSPX-mine")
        with pytest.raises(ValueError, match="on the computer itself"):
            await conn.connect("fake-mail", back="relay")

    asyncio.run(flow())


def test_a_rafiq_with_no_account_signs_in_from_the_phone_with_a_pickup(cx, fake_app, monkeypatch):
    """A Rafiq on its own server (reached by its line, no AFH account) is not refused: the sign-in comes back
    through the AFH server and this AFH fetches it with a pickup secret."""
    from afh import cloud

    monkeypatch.setattr(cloud, "load", lambda: {})
    asked: list[dict] = []

    real_post = httpx2.AsyncClient.post

    async def fake_post(self, url, *a, json=None, **kw):
        if "/relay/api/" not in str(url):
            return await real_post(self, url, *a, json=json, **kw)
        asked.append({"url": str(url), **(json or {})})
        return httpx2.Response(200, json={"ok": True, "pickup": True}, request=httpx2.Request("POST", url))

    async def never(state, pickup):
        await asyncio.sleep(3600)

    monkeypatch.setattr(httpx2.AsyncClient, "post", fake_post)
    monkeypatch.setattr(conn, "_fetch_back", never)
    cid = conn.add_custom("Phone App", f"{fake_app.base}/mcp")

    async def flow():
        out = await conn.connect(cid, back="relay")
        assert out["url"] and conn.pending(cid) == ("signing-in", "")
        conn.cancel(cid)

    asyncio.run(flow())
    assert asked and asked[0]["url"].endswith("/relay/api/oauth/wait") and len(asked[0]["pickup"]) >= 20


def test_a_sign_in_that_fails_before_it_begins_leaves_nothing_behind(cx, fake_app, monkeypatch):
    """It used to stay half made, and from then on every list of apps failed with "Not found: 'task'"."""
    cid = conn.add_custom("Broken App", f"{fake_app.base}/mcp")

    async def boom(*a, **k):
        raise conn.ConnectorError("no way back")

    monkeypatch.setattr(conn, "_start", boom)
    with pytest.raises(conn.ConnectorError):
        asyncio.run(conn.connect(cid))
    assert cid not in conn._signins and conn.pending(cid) == ("", "") and cid not in conn.waiting()
    conn._signins["ghost"] = {"error": "old"}  # one left by an older AFH still lists
    assert next(c for c in conn.public()["connectors"] if c["id"] == cid)["state"] == "off"
    assert conn.pending("ghost") == ("", "old")
    conn._signins.pop("ghost")


def test_an_app_that_wants_a_client_with_a_secret_is_asked_again_for_one(cx, fake_app):
    fake_app.secret_only = True
    cid = conn.add_custom("Secretive App", f"{fake_app.base}/mcp")

    async def flow():
        out = await conn.connect(cid)  # the first ask (a client with no secret) is refused; the user never sees it
        async with httpx.AsyncClient(follow_redirects=True) as browser:
            assert (await browser.get(out["url"])).status_code == 200
        await asyncio.wait_for(conn._signins[cid]["task"], 20)
        rec = conn._record(cid)
        assert conn._signins[cid]["error"] == "" and rec["connected"] and rec["method"] == "client_secret_post"
        assert fake_app.forms[-1]["client_secret"] == fake_app.secrets[rec["client"]["client_id"]]
        conn._update(cid, expires_at=time.time() - 10)  # the refresh sends the secret too
        async with httpx2.AsyncClient(auth=conn.http_auth(cid)) as client:
            assert (await client.post(f"{fake_app.base}/mcp", json=conn.INIT)).status_code == 200
        assert fake_app.grants == ["authorization_code", "refresh_token"]

    asyncio.run(flow())


def test_every_app_the_catalog_offers_connects_by_itself_and_the_rest_are_carried_by_hubs():
    cat = conn._bundled()
    ids = {c["id"] for c in cat["connectors"]}
    refused = {"coda", "zoominfo", "similarweb", "instantly", "figma", "pitchbook", "moodys", "indeed", "strava", "semgrep", "mailchimp", "folk", "stytch"}
    assert cat["version"] >= 3 and not ids & refused and refused <= {m["id"] for m in cat["more"]}  # their servers take no sign-in from AFH
    assert next(c for c in cat["connectors"] if c["id"] == "pipedream")["url"] == "https://mcp.pipedream.net"


def test_an_app_that_says_hello_without_a_sign_in_is_still_signed_in(cx, fake_app, monkeypatch):
    """Google's servers answer the first hello with no sign-in at all. That is not "connected": the sign-in starts
    with one harmless call that needs it, asks only for this app's permissions, and survives Google's two spellings
    of its sign-in server."""
    fake_app.clients["afh-own-id"] = {"redirect_uris": [conn.REDIRECT]}
    monkeypatch.setattr(conn, "_house", {"clients": {"google": {"client_id": "afh-own-id", "token_endpoint": f"{fake_app.base}/token"}}, "fetched": time.time()})
    real_find = conn.find
    app = {"id": "fake-mail", "name": "Fake Mail", "auth": "google", "url": f"{fake_app.base}/gmcp", "category": "google", "description": "x",
           "scopes": ["mail.read", "mail.write"]}
    monkeypatch.setattr(conn, "find", lambda cid: app if cid == "fake-mail" else real_find(cid))
    monkeypatch.setattr(conn, "hooks", lambda cid, real=conn.hooks: {"response": real(cid)["response"]})  # no AFH server here

    async def flow():
        out = await conn.connect("fake-mail")
        assert out.get("url"), out  # a page to sign in on, not "connected"
        q = parse_qs(urlsplit(out["url"]).query)
        assert q["scope"] == ["mail.read mail.write"] and "include_granted_scopes" not in q
        async with httpx.AsyncClient(follow_redirects=True) as browser:
            assert (await browser.get(out["url"])).status_code == 200
        await asyncio.wait_for(conn._signins["fake-mail"]["task"], 20)
        assert conn._signins["fake-mail"]["error"] == ""
        rec = conn._record("fake-mail")
        assert rec["connected"] and rec["tokens"]["access_token"] in fake_app.access
        assert fake_app.knocks == ["list_labels", "list_labels"]  # the tool that only reads and takes nothing: refused, then let in

    asyncio.run(flow())


def test_google_sign_in_url_asks_for_offline_access():
    url = conn._google_url("https://accounts.google.com/o/oauth2/v2/auth?client_id=x&scope=a")
    q = parse_qs(urlsplit(url).query)
    assert q["access_type"] == ["offline"] and q["prompt"] == ["consent"] and q["client_id"] == ["x"]


# ---- 1.47: the catalog with hubs, any app by its address, the registry, a sign-in handed to the agent's computer ----


def test_catalog_has_hubs_and_the_apps_a_hub_carries_and_every_mark_is_a_file():
    from pathlib import Path

    cat = conn._bundled()
    ids = {c["id"] for c in cat["connectors"]}
    assert cat["version"] >= 2 and len(ids) >= 150
    assert cat["hubs"] and set(cat["hubs"]) <= ids
    more = [m["id"] for m in cat["more"]]
    assert len(more) == len(set(more)) and not set(more) & ids  # an app is either plugged in directly or carried by a hub
    for m in cat["more"]:
        assert conn.ID_RE.match(m["id"]) and m["name"], m
    marks = Path(conn.__file__).parents[2] / "web" / "img" / "connectors"
    for c in [*cat["connectors"], *cat["more"]]:
        assert not c.get("logo") or (marks / f"{c['logo']}.svg").is_file(), c["id"]
    pub = conn.public()
    assert pub["hubs"] == cat["hubs"] and {m["id"] for m in pub["more"]} == set(more)


def test_a_site_catalog_older_than_this_afh_is_ignored(cx, monkeypatch):
    monkeypatch.setattr(conn, "_remote", {"fetched": time.time(), "catalog": {"version": 1, "categories": [], "connectors": [
        {"id": "fresh", "name": "Fresh", "description": "x", "category": "dev", "auth": "oauth", "url": "https://fresh.example/mcp"}]}})
    cat = conn.catalog()
    assert "fresh" not in {c["id"] for c in cat["connectors"]} and cat["version"] == conn._bundled()["version"] and cat["hubs"]


def test_a_key_goes_as_bearer_or_bare_in_the_header_the_server_names(cx):
    assert conn._token_headers("abc") == {"Authorization": "Bearer abc"}
    assert conn._token_headers("Bearer abc") == {"Authorization": "Bearer abc"}
    assert conn._token_headers("abc", "X-API-Key") == {"X-API-Key": "abc"}
    with pytest.raises(ValueError, match="header name"):
        conn.add_custom("x", "https://example.com/mcp", auth="token", header="bad header")
    cid = conn.add_custom("Keyed", "https://example.com/mcp", auth="token", header="X-API-Key")
    conn._update(cid, connected=True, enabled=True, token="k-1")
    assert conn.mcp_servers() == [{"name": cid, "url": "https://example.com/mcp", "connector": cid, "headers": {"X-API-Key": "k-1"}}]


def test_an_address_says_how_it_signs_in(cx, fake_app):
    closed = Starlette(routes=[Route("/mcp", lambda req: Response(status_code=401), methods=["POST"])])
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(closed, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)

    async def flow():
        assert await conn.detect(f"{fake_app.base}/mcp") == "oauth"
        assert await conn.detect(f"{fake_app.base}/open") == "none"
        assert await conn.detect(f"http://127.0.0.1:{port}/mcp") == "token"  # it wants an account and offers no sign-in: a key
        with pytest.raises(conn.ConnectorError, match="does not look like an MCP server"):
            await conn.detect(f"http://127.0.0.1:{port}/nothing-here")
        with pytest.raises(conn.ConnectorError, match="Can't reach"):
            await conn.detect(f"http://127.0.0.1:{free_port()}/mcp")
        with pytest.raises(ValueError, match="https"):
            await conn.detect("http://example.com/mcp")

    try:
        asyncio.run(flow())
    finally:
        server.should_exit = True
        t.join(5)


def test_a_sign_in_made_here_is_handed_over_and_the_other_computer_keeps_it(cx, fake_app):
    """The agent lives on another computer: the browser sign-in happens here, the finished sign-in goes there."""
    cid = conn.add_custom("Fake App", f"{fake_app.base}/mcp", box="carry")
    got: list[dict] = []

    async def hand_over(parcel: dict) -> None:
        got.append(json.loads(json.dumps(parcel)))  # it travels as JSON

    async def flow():
        out = await conn.connect(cid, carry=hand_over)
        assert conn.waiting() == [cid] and conn.pending(cid) == ("signing-in", "")
        async with httpx.AsyncClient(follow_redirects=True) as browser:
            assert (await browser.get(out["url"])).status_code == 200
        await asyncio.wait_for(conn._signins[cid]["task"], 20)
        assert conn._signins[cid]["error"] == "" and conn.waiting() == []

        # nothing of it stays on this computer
        assert len(got) == 1 and conn._record(cid) == {} and conn._record(cid, "carry") == {} and conn.find(cid) is None
        assert conn.mcp_servers() == []
        parcel = got[0]
        assert parcel["id"] == cid and parcel["entry"]["url"] == f"{fake_app.base}/mcp" and parcel["entry"]["auth"] == "oauth"
        assert parcel["record"]["tokens"]["access_token"] in fake_app.access and parcel["record"]["client"]["client_id"] in fake_app.clients

        # the agent's computer (a clean one here) takes it over, runs it, and refreshes it on its own later
        await conn.adopt(parcel["id"], parcel["record"], parcel["entry"])
        rec = conn._record(cid)
        assert rec["connected"] and rec["custom"] and conn.find(cid)["name"] == "Fake App"
        assert conn.mcp_servers() == [{"name": cid, "url": f"{fake_app.base}/mcp", "connector": cid}]
        conn._update(cid, expires_at=time.time() - 10)
        async with httpx2.AsyncClient(auth=conn.http_auth(cid)) as client:
            r = await client.post(f"{fake_app.base}/mcp", json=conn.INIT)
        assert r.status_code == 200 and fake_app.grants == ["authorization_code", "refresh_token"]

        with pytest.raises(ValueError, match="not complete"):
            await conn.adopt("other", {"tokens": {}}, {"url": "https://x.example/mcp"})
        with pytest.raises(ValueError, match="names no app"):
            await conn.adopt("other", {"tokens": {"access_token": "t"}}, {"url": "ftp://x.example/mcp"})

    asyncio.run(flow())


def test_a_failed_handover_leaves_nothing_behind(cx, fake_app):
    cid = conn.add_custom("Fake App", f"{fake_app.base}/mcp", box="carry")

    async def hand_over(parcel: dict) -> None:
        raise RuntimeError("The other computer is off")

    async def flow():
        out = await conn.connect(cid, carry=hand_over)
        async with httpx.AsyncClient(follow_redirects=True) as browser:
            await browser.get(out["url"])
        await asyncio.wait_for(conn._signins[cid]["task"], 20)
        assert conn.pending(cid) == ("", "The other computer is off")
        assert conn._record(cid, "carry") == {} and conn._record(cid) == {}

    asyncio.run(flow())


def test_the_registry_gives_only_servers_afh_can_plug_in(cx, monkeypatch):
    rows = {"servers": [
        {"server": {"name": "io.example/weather-now", "description": "Forecasts.", "remotes": [{"type": "streamable-http", "url": "https://weather.example/mcp"}],
                    "websiteUrl": "https://weather.example"}},
        {"server": {"name": "io.example/keyed", "title": "Keyed Thing", "remotes": [
            {"type": "streamable-http", "url": "https://keyed.example/mcp", "headers": [{"name": "X-API-Key", "isRequired": True, "isSecret": True, "description": "Your key"}]}]}},
        {"server": {"name": "io.example/local-only", "packages": [{"registryType": "npm"}]}},  # runs on a computer, not at an address
        {"server": {"name": "io.example/templated", "remotes": [{"url": "https://{tenant}.example/mcp"}]}},
        {"server": {"name": "io.example/plain-http", "remotes": [{"url": "http://plain.example/mcp"}]}},
        {"server": {"name": "com.notion/mcp", "remotes": [{"url": "https://mcp.notion.com/mcp"}]}},  # already in the catalog
        {"server": {"name": "io.example/weather-copy", "remotes": [{"url": "https://weather.example/mcp"}]}},
        "junk",
    ]}
    asked: list[dict] = []

    class Client:
        def __init__(self, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            asked.append({"url": url, "params": params})
            return httpx.Response(200, json=rows)

    monkeypatch.setattr(conn.httpx2, "AsyncClient", Client)
    out = asyncio.run(conn.registry("  weather "))
    assert asked == [{"url": conn.REGISTRY, "params": {"search": "weather", "limit": 60, "version": "latest"}}]
    assert [(r["name"], r["url"], r["auth"], r["header"]) for r in out] == [
        ("Weather Now", "https://weather.example/mcp", "auto", ""), ("Keyed Thing", "https://keyed.example/mcp", "token", "X-API-Key")]
    assert out[0]["site"] == "https://weather.example" and out[1]["hint"] == "Your key"
    assert asyncio.run(conn.registry("w")) == [] and len(asked) == 1  # too short to ask about
