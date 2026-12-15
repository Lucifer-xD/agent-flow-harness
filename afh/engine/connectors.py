"""Connectors: the official remote MCP servers of apps like Gmail, Notion, Linear or Stripe, ready to connect.

A connector is a remote MCP server from a catalog (``data/connectors.json``, refreshed from the AFH site)
with its sign-in done for you:

- ``oauth``: the MCP authorization flow (protected resource metadata, dynamic client registration, PKCE).
  The browser opens the app's own sign-in page; the code comes back to a fixed loopback port.
- ``google``: Google's Workspace servers do not let a client register itself. AFH signs in with a client of
  its own (``house``): its public id comes from the AFH server and its secret never leaves that server, so the
  exchange of the sign-in code for tokens, and every refresh, pass through it (it adds the secret and keeps
  nothing). Where the AFH server has no such client, or the user would rather use their own, one Google OAuth
  client made once by the user does the same job.
  An app that refuses a way back that is not https (Calendly's) is asked again with one on the AFH server, a
  page that only sends the browser on to this computer's loopback port; the code it carries is useless to
  anyone without the secret half that never leaves this computer (PKCE).
- ``token``: a token the user pastes, sent as ``Authorization: Bearer``.
- ``none``: public servers that need no account.

The catalog also names the hubs (Zapier, Make, Pipedream, IFTTT: one sign-in, thousands of apps) and, under ``more``,
well-known apps that have no sign-in of their own for an outside agent yet and are reached through a hub.

The user's agent may live on another computer (a server). A browser sign-in can only come back to the computer the
browser is on, so it is done here into a separate box (``carry``) and the finished sign-in is handed to the agent's
computer (``adopt``), which keeps and refreshes it from then on.

Tokens, client registrations and the Google client secret live in ``~/.afh/connectors.json`` (0600) and
never reach the window. A connected connector runs as an MCP server named after it; the SDK refreshes
its access token as it expires, and a sign-in that has run out shows as "Sign in again".
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx2
from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken

from .. import __version__
from .. import store as appstore

log = logging.getLogger("afh.connectors")

CATALOG_FILE = Path(__file__).parent / "data" / "connectors.json"
REMOTE_CATALOG = (os.environ.get("AFH_SITE") or "https://agentflowharness.com").rstrip("/") + "/connectors.json"
CALLBACK_PORT = int(os.environ.get("AFH_CONNECTOR_PORT") or 47615)
CALLBACK_PATH = "/callback"
REDIRECT = f"http://127.0.0.1:{CALLBACK_PORT}{CALLBACK_PATH}"
SIGN_IN_TIMEOUT = 600
GOOGLE_SETUP = "https://console.cloud.google.com/auth/overview/personal?apis=ws,wsmcp,tasksmcp&clientType=web&isAgent=true"
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "Agent Flow Harness", "version": __version__}}}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
REGISTRY = "https://registry.modelcontextprotocol.io/v0/servers"  # the public MCP registry: thousands of servers, searched by name
HEADER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,39}$")

ENGINE: Any = None  # set by the API: the engine whose MCP manager runs connected connectors
_remote: dict = {"catalog": None, "fetched": 0.0}
_signins: dict[str, dict] = {}  # id -> {"task", "url", "error", "started"}


HOUSE_TTL = 3600.0
_house: dict = {"clients": None, "fetched": 0.0}


class ConnectorError(ValueError):
    """A problem the user can act on; the window shows it as it is."""


class NeedsSignIn(Exception):
    """A connector's sign-in ran out and can't be refreshed; the user has to sign in again."""


# ---- storage --------------------------------------------------------------------------------------


def path() -> Path:
    return appstore.AFH_DIR / "connectors.json"


def load() -> dict:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, p)


def _record(cid: str, box: str = "connected") -> dict:
    return (load().get(box) or {}).get(cid) or {}


def _update(cid: str, box: str = "connected", **fields: Any) -> dict:
    data = load()
    rec = {**((data.get(box) or {}).get(cid) or {}), **fields}
    data.setdefault(box, {})[cid] = rec
    save(data)
    return rec


def _drop(cid: str, box: str) -> dict | None:
    data = load()
    rec = (data.get(box) or {}).pop(cid, None)
    if rec is not None:
        save(data)
    return rec


# ---- AFH's own clients ---------------------------------------------------------------------------
#
# An app that does not let a client register itself needs one that was registered by hand. AFH has its own, so
# the user only presses Connect and approves on the app's page, as with any other app.


def _relay() -> str:
    """The AFH server this computer is linked to (the one that knows its sign-ins and pipes a phone's way back to it)."""
    from .. import cloud

    return cloud.relay_url(cloud.load())


def _house_known() -> dict:
    """The AFH clients this computer knows of: the last answer of the AFH server, kept so a restart without a
    network still knows which client its sign-ins belong to."""
    if _house["clients"] is None:
        kept = load().get("house")
        _house["clients"] = kept if isinstance(kept, dict) else {}
    return _house["clients"]


async def house(key: str = "google", fresh: bool = False) -> dict:
    """AFH's own client for an app: ``{"client_id", "token_endpoint"}``, or ``{}`` when there is none. Asked of
    the AFH server at most once an hour."""
    known = _house_known()
    if fresh or time.time() - _house["fetched"] > HOUSE_TTL:
        _house["fetched"] = time.time()
        try:
            async with httpx2.AsyncClient(timeout=httpx2.Timeout(8, connect=4)) as client:
                for attempt in range(3):  # a connection that doesn't open is tried again at once: it is one small request
                    try:
                        r = await client.get(_relay() + "/relay/api/oauth/clients", headers={"accept": "application/json"})
                        break
                    except httpx2.ConnectError:
                        if attempt == 2:
                            raise
                    except httpx2.ConnectTimeout:
                        if attempt == 2:
                            raise
            got = r.json().get("clients") if r.status_code == 200 else None
            if isinstance(got, dict):
                clean = {str(k)[:40]: {"client_id": str(v["client_id"]), "token_endpoint": str(v["token_endpoint"])} for k, v in got.items()
                         if isinstance(v, dict) and v.get("client_id") and str(v.get("token_endpoint") or "").startswith(("https://", "http://127.0.0.1"))}
                if clean != known:
                    data = load()
                    data["house"] = clean
                    save(data)
                _house["clients"] = known = clean
        except Exception as err:  # noqa: BLE001 - no network, an older AFH server: what was known still stands
            log.info("connectors: could not ask for AFH's clients: %s", _message(err))
            _house["fetched"] = time.time() - HOUSE_TTL + 120  # ask again in two minutes
    return known.get(key) or {}


async def ready() -> None:
    """Before the list of apps is shown: know which apps AFH has a client of its own for. The first look waits a
    moment for the AFH server's answer; later ones use what is known and ask again in the background."""
    if not _house["fetched"]:
        try:
            await asyncio.wait_for(asyncio.shield(asyncio.ensure_future(house())), 9)
        except (asyncio.TimeoutError, Exception):  # noqa: BLE001 - the list still shows, with what is known
            pass
    elif time.time() - _house["fetched"] > HOUSE_TTL:
        asyncio.ensure_future(house())


def hosted_redirect() -> str:
    """The way back for apps that only take https: a page on the AFH server that sends the browser on to this computer."""
    return f"{_relay()}/relay/api/oauth/cb/{CALLBACK_PORT}"


def relay_back() -> str:
    """The way back for a sign-in started away from this computer (on the user's phone): the AFH server takes what the
    app sent and hands it to this computer, down its own line."""
    return f"{_relay()}/relay/api/oauth/back"


def _redirect(cid: str, box: str = "connected") -> str:
    return str(_record(cid, box).get("redirect") or REDIRECT)


def _second_try(cid: str, c: dict, box: str, err: BaseException) -> dict:
    """What to change before asking an app once more, after it refused to register AFH as a client: a way back
    that is https, or a client with a secret. Empty when the refusal is about neither (or that was tried already)."""
    if c["auth"] != "oauth":
        return {}
    rec, text = _record(cid, box), _message(err).lower()
    if "registration failed" not in text:
        return {}
    if "token_endpoint_auth_method" in text and not rec.get("method"):
        return {"method": "client_secret_post"}
    if "redirect" in text and not rec.get("redirect"):
        return {"redirect": hosted_redirect()}
    return {}


def _own_google() -> dict:
    g = load().get("google") or {}
    return g if g.get("client_id") else {}


def _uses_house(c: dict | None) -> dict:
    """AFH's client, when this app signs in with it (the user's own client, if they made one, comes first)."""
    if not c or c.get("auth") != "google" or _own_google():
        return {}
    return _house_known().get("google") or {}


def hooks(cid: str) -> dict:
    """For the HTTP client of a connector: with AFH's own client, the request that swaps a sign-in code or a
    refresh token for an access token goes to the AFH server, which adds the client's secret and passes it on."""
    c = find(cid)
    if not c or c.get("auth") != "google":
        return {}

    async def by_way_of_afh(request: httpx2.Request) -> None:
        h = _uses_house(c)
        if h and str(request.url).split("?")[0] == h["token_endpoint"]:
            request.url = httpx2.URL(_relay() + "/relay/api/oauth/google/token")
            request.headers["host"] = request.url.netloc.decode("ascii")

    async def one_spelling(response: httpx2.Response) -> None:
        # What the app says about its sign-in, made usable. Google names its sign-in server with a trailing slash
        # where it is listed and without one where it names itself: the two must be the same word. And it lists
        # every permission it knows (all of the mailbox); AFH asks only for the ones this app is given here.
        if response.status_code != 200 or "/.well-known/oauth-protected-resource" not in response.url.path:
            return
        try:
            await response.aread()
            data = json.loads(response.content)
            if not isinstance(data, dict):
                return
            servers = data.get("authorization_servers")
            if isinstance(servers, list):
                data["authorization_servers"] = [x[:-1] if isinstance(x, str) and x.endswith("/") and urlsplit(x).path == "/" else x for x in servers]
            if c.get("scopes"):
                data["scopes_supported"] = list(c["scopes"])
            response._content = json.dumps(data).encode("utf-8")
        except (ValueError, httpx2.HTTPError):
            pass

    return {"request": [by_way_of_afh], "response": [one_spelling]}


# ---- the catalog ----------------------------------------------------------------------------------


def _bundled() -> dict:
    return json.loads(CATALOG_FILE.read_text(encoding="utf-8"))


def catalog() -> dict:
    """The bundled catalog, with entries from the site's newer copy added or updated."""
    base = _bundled()
    base.setdefault("hubs", [])
    base.setdefault("more", [])
    remote = _remote["catalog"]
    if not remote or int(remote.get("version") or 1) < int(base.get("version") or 1):
        return base  # the site's copy is older than this AFH: its own catalog knows more
    by_id = {c["id"]: c for c in base["connectors"]}
    for c in remote.get("connectors") or []:
        if isinstance(c, dict) and ID_RE.match(str(c.get("id") or "")) and str(c.get("url") or "").startswith("https://") \
                and c.get("auth") in ("oauth", "google", "token", "none"):
            by_id[c["id"]] = {**by_id.get(c["id"], {}), **c}
    cats = {c["id"]: c for c in base["categories"]}
    for c in remote.get("categories") or []:
        if isinstance(c, dict) and c.get("id"):
            cats.setdefault(c["id"], c)
    more = [m for m in remote.get("more") or [] if isinstance(m, dict) and ID_RE.match(str(m.get("id") or "")) and m.get("name")]
    hubs = [h for h in remote.get("hubs") or [] if isinstance(h, str) and h in by_id]
    return {"version": max(base.get("version", 1), remote.get("version", 1)), "categories": list(cats.values()),
            "connectors": [c for c in by_id.values() if not c.get("hidden")], "hubs": hubs or base["hubs"], "more": more or base["more"]}


async def refresh_catalog(force: bool = False) -> None:
    if not force and time.time() - _remote["fetched"] < 6 * 3600:
        return
    _remote["fetched"] = time.time()
    try:
        async with httpx2.AsyncClient(timeout=10, follow_redirects=True) as c:
            r = await c.get(REMOTE_CATALOG, headers={"user-agent": f"AFH/{__version__}"})
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict) and isinstance(data.get("connectors"), list):
                _remote["catalog"] = data
    except Exception as err:  # offline: the bundled catalog is enough
        log.info("connectors: catalog refresh failed: %s", err)


def find(cid: str) -> dict | None:
    rec = _record(cid)
    if not rec.get("custom"):
        known = next((c for c in catalog()["connectors"] if c["id"] == cid), None)
        if known:
            return known
        rec = _record(cid, "carry")  # being signed in here for the agent's computer
    return _custom(cid, rec) if rec.get("custom") else None


def _custom(cid: str, rec: dict) -> dict:
    return {"id": cid, "name": rec.get("name") or cid, "category": rec.get("category") or "custom", "auth": rec.get("auth") or "oauth",
            "url": rec.get("url"), "description": rec.get("description") or rec.get("url") or "", "logo": rec.get("logo") or "",
            "color": rec.get("color") or "", "scopes": rec.get("scopes") or [], "custom": True}


def _carried(cid: str) -> dict | None:
    """An app being signed in here for the agent's computer. This computer may have one of its own by the same id."""
    rec = _record(cid, "carry")
    return _custom(cid, rec) if rec.get("custom") else find(cid)


# ---- what the window sees -------------------------------------------------------------------------


def _mcp_state(cid: str) -> dict:
    mcp = getattr(ENGINE, "mcp", None)
    if not mcp:
        return {}
    for s in mcp.status():
        if s.get("name") == cid:
            return s
    return {}


def public() -> dict:
    data = load()
    connected = data.get("connected") or {}
    cat = catalog()
    items = list(cat["connectors"])
    known = {c["id"] for c in items}
    for cid, rec in connected.items():
        if rec.get("custom") and cid not in known:
            items.append(find(cid))
    out = []
    for c in items:
        rec = connected.get(c["id"]) or {}
        entry = {k: c.get(k) for k in ("id", "name", "description", "category", "auth", "url", "logo", "color", "token", "custom")}
        state = "off"
        if rec.get("connected"):
            st = _mcp_state(c["id"])
            if not rec.get("enabled", True):
                state = "paused"
            elif st.get("status") == "connected":
                state = "connected"
            elif st.get("status") == "failed":
                state = "signin" if "sign in" in str(st.get("error") or "").lower() else "error"
            else:
                state = "connecting"
            entry.update(tools=int(st.get("tools") or 0), error=st.get("error") or "", account=rec.get("account") or "", since=rec.get("since"))
        pending = _signins.get(c["id"])
        if _open(pending):
            state = "signing-in"
        elif pending and pending.get("error"):
            entry["error"] = pending["error"]
        entry["state"] = state
        out.append(entry)
    g = data.get("google") or {}
    own, ours = bool(g.get("client_id") and g.get("client_secret")), bool((_house_known().get("google") or {}).get("client_id"))
    return {"categories": cat["categories"] + [{"id": "custom", "name": "Your connectors"}], "connectors": out,
            "hubs": cat.get("hubs") or [], "more": [m for m in cat.get("more") or [] if m.get("id") not in known],
            # configured: a Google app connects with one click, with AFH's own client (`house`) or the user's (`own`)
            "google": {"configured": own or ours, "own": own, "house": ours, "setupUrl": GOOGLE_SETUP, "redirect": REDIRECT,
                       "clientId": (g.get("client_id") or "")[:12] + "…" if g.get("client_id") else ""},
            "redirect": REDIRECT}


def mcp_servers() -> list[dict]:
    """The MCP server configs of every connected, switched-on connector."""
    out = []
    for cid, rec in (load().get("connected") or {}).items():
        if not rec.get("connected") or not rec.get("enabled", True):
            continue
        c = find(cid)
        if not c:
            continue
        cfg: dict = {"name": cid, "url": rec.get("url") or c["url"], "connector": cid}
        if c["auth"] == "token" and rec.get("token"):
            cfg["headers"] = _token_headers(rec["token"], rec.get("header") or "")
        out.append(cfg)
    return out


def _token_headers(token: str, header: str = "") -> dict:
    """A token goes as ``Authorization: Bearer``, or bare in the header the server names (``X-API-Key``)."""
    if header and header.lower() != "authorization":
        return {header: token}
    return {"Authorization": token if token.lower().startswith(("bearer ", "basic ")) else f"Bearer {token}"}


# ---- OAuth ----------------------------------------------------------------------------------------


class _Storage:
    """The SDK's TokenStorage over one connector's record. The token's absolute expiry is kept too,
    so a restarted AFH refreshes an expired token instead of sending it."""

    def __init__(self, cid: str, box: str = "connected"):
        self.cid, self.box = cid, box

    async def get_tokens(self) -> OAuthToken | None:
        t = _record(self.cid, self.box).get("tokens")
        return OAuthToken.model_validate(t) if t else None

    async def set_tokens(self, tokens: OAuthToken) -> None:
        old = _record(self.cid, self.box).get("tokens") or {}
        t = tokens.model_dump(mode="json", exclude_none=True)
        if not t.get("refresh_token") and old.get("refresh_token"):
            t["refresh_token"] = old["refresh_token"]  # a refresh that doesn't send a new one keeps the old
        _update(self.cid, self.box, tokens=t, expires_at=time.time() + float(tokens.expires_in) - 30 if tokens.expires_in else None)

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        c = find(self.cid)
        if c and c["auth"] == "google":
            g = _own_google()
            if g:
                return OAuthClientInformationFull(client_id=g["client_id"], client_secret=g.get("client_secret") or None, redirect_uris=[REDIRECT],
                                                  token_endpoint_auth_method="client_secret_post", grant_types=["authorization_code", "refresh_token"])
            ours = await house("google")
            if not ours:
                return None
            return OAuthClientInformationFull(client_id=ours["client_id"], redirect_uris=[_redirect(self.cid, self.box)], token_endpoint_auth_method="none",
                                              grant_types=["authorization_code", "refresh_token"])  # the secret is added on the AFH server
        info = _record(self.cid, self.box).get("client")
        if not info or _redirect(self.cid, self.box) not in [str(u) for u in info.get("redirect_uris") or []]:
            return None  # registered for another callback address: register again
        return OAuthClientInformationFull.model_validate(info)

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        c = find(self.cid)
        if c and c["auth"] == "google":
            return
        _update(self.cid, self.box, client=client_info.model_dump(mode="json", exclude_none=True))

    def expires_at(self) -> float | None:
        return _record(self.cid, self.box).get("expires_at")


class _Provider(OAuthClientProvider):
    async def _initialize(self) -> None:
        await super()._initialize()
        exp = self.context.storage.expires_at()  # type: ignore[attr-defined]
        if exp:
            self.context.token_expiry_time = float(exp)


def _metadata(c: dict, redirect: str = "", method: str = "") -> OAuthClientMetadata:
    return OAuthClientMetadata(
        client_name="Agent Flow Harness", client_uri="https://agentflowharness.com", logo_uri="https://agentflowharness.com/assets/icon-256.png",
        redirect_uris=[redirect or REDIRECT], grant_types=["authorization_code", "refresh_token"], response_types=["code"],
        token_endpoint_auth_method="client_secret_post" if c["auth"] == "google" and not _uses_house(c) else method or "none",
        scope=" ".join(c.get("scopes") or []) or None, software_id="afh", software_version=__version__)


def _google_url(url: str) -> str:
    """Google gives a refresh token only for offline access with a fresh consent."""
    parts = urlsplit(url)
    q = dict(parse_qsl(parts.query))
    q.update(access_type="offline", prompt="consent")  # each app keeps a sign-in of its own, with its own permissions
    return urlunsplit(parts._replace(query=urlencode(q)))


def http_auth(cid: str) -> httpx2.Auth | None:
    """The auth for a connected connector's MCP connection: refreshes on its own, never opens a browser."""
    c = find(cid)
    if not c or c["auth"] not in ("oauth", "google"):
        return None

    async def no_browser(url: str) -> None:
        raise NeedsSignIn(f"{c['name']}: sign in again in Settings → Connectors")

    async def no_callback() -> AuthorizationCodeResult:
        raise NeedsSignIn(f"{c['name']}: sign in again in Settings → Connectors")

    return _Provider(server_url=_record(cid).get("url") or c["url"], client_metadata=_metadata(c, _redirect(cid), str(_record(cid).get("method") or "")), storage=_Storage(cid),
                     redirect_handler=no_browser, callback_handler=no_callback)


async def _probe(c: dict, url: str, auth: httpx2.Auth | None, headers: dict | None = None) -> httpx2.Response:
    """One MCP initialize (or a GET for an SSE endpoint): with ``auth`` this runs the whole sign-in."""
    async with httpx2.AsyncClient(auth=auth, timeout=httpx2.Timeout(30, read=60), follow_redirects=True, headers=headers or {},
                                  event_hooks=hooks(str(c.get("id") or ""))) as client:
        accept = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
        r = await client.post(url, json=INIT, headers=accept)
        if r.status_code in (404, 405) or url.rstrip("/").endswith("/sse"):
            async with client.stream("GET", url, headers={"accept": "text/event-stream"}) as s:
                return s
        if auth is not None and r.status_code == 200 and not r.request.headers.get("authorization"):
            # it said hello without asking who is there (Google's servers do): only real work needs the sign-in,
            # so ask for a little of it. That answer is the one that starts the sign-in, or proves it.
            knocked, plain = await _knock(client, url, accept)
            # a refusal after the sign-in means it was not accepted (403 only for a call that asked for nothing:
            # one that had to name a made-up thing can be refused for that thing alone)
            if knocked is not None and (knocked.status_code == 401 or (plain and knocked.status_code == 403)):
                return knocked
        return r


def _rpc(r: httpx2.Response) -> dict:
    text = r.text
    if "text/event-stream" in r.headers.get("content-type", ""):
        text = next((line[5:].strip() for line in text.splitlines() if line.startswith("data:")), "")
    got = json.loads(text)
    return got if isinstance(got, dict) else {}


async def _knock(client: httpx2.AsyncClient, url: str, accept: dict) -> tuple[httpx2.Response | None, bool]:
    """One harmless call that needs the sign-in: a tool that only reads, best one that takes nothing (``plain``),
    else one asked about a thing that does not exist. None when the server has no tool that only reads (or lists
    none): then there is nothing to prove it with, and its hello stands."""
    try:
        listed = await client.post(url, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, headers=accept)
        if listed.status_code in (401, 403):
            return listed, True
        tools = (_rpc(listed).get("result") or {}).get("tools") or []
    except (ValueError, httpx2.HTTPError):
        return None, True
    reads = [t for t in tools if isinstance(t, dict) and (t.get("annotations") or {}).get("readOnlyHint")]
    reads.sort(key=lambda t: len((t.get("inputSchema") or {}).get("required") or []))
    if not reads:
        return None, True
    t = reads[0]
    schema = t.get("inputSchema") or {}
    args = {}
    for name in schema.get("required") or []:
        kind = ((schema.get("properties") or {}).get(name) or {}).get("type")
        args[str(name)] = {"integer": 1, "number": 1, "boolean": False, "array": [], "object": {}}.get(kind, "afh-sign-in-check")
    r = await client.post(url, json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": str(t.get("name")), "arguments": args}}, headers=accept)
    return r, not args


def _server_name(r: httpx2.Response) -> str:
    """The name an MCP server gives itself when it answers initialize ("" when it gives none)."""
    try:
        text = r.text
        if "text/event-stream" in r.headers.get("content-type", ""):
            text = next((line[5:].strip() for line in text.splitlines() if line.startswith("data:")), "")
        info = (json.loads(text).get("result") or {}).get("serverInfo") or {}
        return " ".join(str(info.get("title") or info.get("name") or "").split())[:40]
    except Exception:  # noqa: BLE001 - a stream, or not JSON: it keeps the name it has
        return ""


def _name_it(cid: str, r: httpx2.Response, box: str = "connected") -> None:
    """An app added by its address alone is called by its host until it says its own name."""
    rec = _record(cid, box)
    if rec.get("custom") and rec.get("name") == urlsplit(str(rec.get("url") or "")).hostname:
        name = _server_name(r)
        if name:
            _update(cid, box, name=name)


async def _oauth(cid: str, c: dict, url: str, box: str = "connected") -> None:
    from .auth import _Callback

    entry = _signins[cid]
    async with _Callback(CALLBACK_PATH, port=CALLBACK_PORT) as cb:
        async def on_redirect(auth_url: str) -> None:
            if _redirect(cid, box) == relay_back():  # the browser is not on this computer: tell the AFH server which sign-in is ours
                from . import peers

                state = dict(parse_qsl(urlsplit(auth_url).query)).get("state") or ""
                entry["state"] = state
                if _on_account():
                    await peers.call("POST", "/relay/api/oauth/wait", {"state": state})
                else:  # no AFH account (a Rafiq reached by its own line): this AFH fetches what comes back itself
                    pickup = secrets.token_urlsafe(32)
                    async with httpx2.AsyncClient(timeout=20) as client:
                        r = await client.post(f"{_relay()}/relay/api/oauth/wait", json={"state": state, "pickup": pickup})
                    if r.status_code != 200:
                        raise RuntimeError(f"The AFH server didn't take the sign-in (HTTP {r.status_code})")
                    entry["pickup"] = asyncio.ensure_future(_fetch_back(state, pickup))
            entry["url"] = _google_url(auth_url) if c["auth"] == "google" else auth_url
            entry["ready"].set()

        async def on_callback() -> AuthorizationCodeResult:
            q = await asyncio.wait_for(asyncio.shield(cb.result), SIGN_IN_TIMEOUT)
            if q.get("error"):
                raise RuntimeError(q.get("error_description") or q["error"])
            return AuthorizationCodeResult(code=q.get("code") or "", state=q.get("state"), iss=q.get("iss"))

        provider = _Provider(server_url=url, client_metadata=_metadata(c, _redirect(cid, box), str(_record(cid, box).get("method") or "")), storage=_Storage(cid, box), redirect_handler=on_redirect, callback_handler=on_callback)
        r = await _probe(c, url, provider)
    if r.status_code in (401, 403):
        raise RuntimeError(f"{c['name']} did not accept the sign-in (HTTP {r.status_code})")
    _name_it(cid, r, box)


async def _finish(cid: str) -> None:
    _update(cid, connected=True, enabled=True, since=time.time())
    await restart_server(cid)


async def restart_server(cid: str) -> None:
    mcp = getattr(ENGINE, "mcp", None)
    if not mcp:
        return
    cfg = next((s for s in mcp_servers() if s["name"] == cid), None)
    try:
        if cid in {s.get("name") for s in mcp.status()}:
            await mcp.remove(cid)
        if cfg:
            await mcp.add(cfg)
    finally:
        if ENGINE is not None:
            from .types import event

            ENGINE.publish(event("mcp.status.changed"))
            ENGINE.publish(event("connectors.changed"))


async def connect(cid: str, *, token: str = "", carry: Any = None, back: str = "") -> dict:
    """Start connecting. Returns ``{"url": ...}`` to open in the browser, or ``{"connected": True}``.

    ``back="relay"``: the user is not at this computer (they pressed Connect on their phone), so the sign-in page
    opens there and comes back through the AFH server (``relay_back``).

    With ``carry`` (an async function), the browser sign-in is done here but not kept here: the finished sign-in is
    given to ``carry`` (which hands it to the agent's computer) and forgotten on this one."""
    c = _carried(cid) if carry else find(cid)
    if not c:
        raise KeyError(f"No connector named {cid}")
    box = "carry" if carry else "connected"
    url = _record(cid, box).get("url") or c["url"]
    if c["auth"] == "none":
        r = await _probe(c, url, None)
        if r.status_code >= 400:
            raise ConnectorError(f"{c['name']} answered HTTP {r.status_code}")
        _name_it(cid, r)
        await _finish(cid)
        return {"connected": True}
    if c["auth"] == "token":
        token = token.strip()
        if not token:
            raise ValueError(f"Paste your {(c.get('token') or {}).get('label') or 'token'}")
        r = await _probe(c, url, None, headers=_token_headers(token, _record(cid).get("header") or ""))
        if r.status_code in (401, 403):
            raise ValueError(f"{c['name']} did not accept that token (HTTP {r.status_code})")
        _update(cid, token=token)
        _name_it(cid, r)
        await _finish(cid)
        return {"connected": True}
    if c["auth"] == "google" and not _own_google() and not await house("google"):
        raise ValueError("Set up Google once first: make your Google client and paste its ID and secret")
    if c["auth"] == "google" and back == "relay" and _own_google():
        # a client the user made themself comes back to this computer only; AFH's own knows the AFH server too
        raise ValueError(f"{c['name']} is connected on the computer itself: open AFH there and press Connect")
    # one sign-in waits at a time (they share the way back): starting another lets go of the one before it
    open_ones = [s["task"] for s in _signins.values() if _open(s)]
    for task in open_ones:
        task.cancel()
    if open_ones:
        await asyncio.wait(open_ones, timeout=5)
    entry: dict = {"url": "", "error": "", "started": time.time(), "ready": asyncio.Event(), "signed": asyncio.Event()}
    _signins[cid] = entry
    try:
        return await _start(cid, c, url, box, entry, carry, back)
    except BaseException:
        if _signins.get(cid) is entry and not entry.get("task"):
            _signins.pop(cid, None)  # it never began: nothing may stay behind that looks like a sign-in
        raise


async def _start(cid: str, c: dict, url: str, box: str, entry: dict, carry: Any, back: str) -> dict:
    if carry:  # a fresh sign-in every time: what is carried is never mixed with this computer's own
        _update(cid, "carry", tokens=None, expires_at=None, client=None, redirect=None, method=None)
    elif c["auth"] == "oauth" or (c["auth"] == "google" and not _own_google()):
        # where the browser is decides the way back, and a client is registered for one way back only
        # (AFH's own Google client knows both: this computer's, and the AFH server's for a sign-in on the phone)
        rec = _record(cid)
        if back == "relay":
            # with no AFH account (a Rafiq on its own server, reached by its line) _oauth fetches what comes back
            # from the AFH server itself, with a pickup secret
            if rec.get("redirect") != relay_back():
                _update(cid, tokens=None, expires_at=None, client=None, redirect=relay_back())
        elif rec.get("redirect") == relay_back():
            _update(cid, tokens=None, expires_at=None, client=None, redirect=None)

    async def run() -> None:
        try:
            for _ in range(3):  # an app may refuse the first ask for two reasons, one after the other
                try:
                    await asyncio.wait_for(_oauth(cid, c, url, box), SIGN_IN_TIMEOUT)
                    break
                except Exception as err:  # noqa: BLE001
                    change = _second_try(cid, c, box, err)
                    if not change:
                        raise
                    log.info("connectors: %s refused the first ask; asking again with %s", cid, ", ".join(change))
                    _update(cid, box, client=None, **change)
            entry["signed"].set()  # the sign-in is kept; what is left is starting the app's tools
            if carry:
                await carry(parcel(cid))
                _drop(cid, "carry")
            else:
                await _finish(cid)
        except asyncio.CancelledError:
            entry["error"] = "Cancelled"
            raise
        except BaseException as err:  # noqa: BLE001 - shown on the card
            entry["error"] = _message(err)
            log.info("connectors: %s sign-in failed: %s", cid, entry["error"])
            if carry:
                _drop(cid, "carry")
        finally:
            entry["ready"].set()
            if ENGINE is not None:
                from .types import event

                ENGINE.publish(event("connectors.changed"))

    entry["task"] = asyncio.create_task(run())
    try:
        await asyncio.wait_for(entry["ready"].wait(), 45)
    except asyncio.TimeoutError:
        entry["task"].cancel()
        raise ConnectorError(f"{c['name']} did not start its sign-in in time") from None
    if entry["error"]:
        raise ConnectorError(entry["error"])
    if entry["url"]:
        return {"url": entry["url"]}
    return {"connected": True}  # already signed in: the stored token still worked


BACK_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title><style>
:root{--bg:#f6f7f5;--fg:#101412;--dim:#5b6661;--c:__COLOR__}
@media (prefers-color-scheme:dark){:root{--bg:#07090b;--fg:#f2f5f3;--dim:#93a09a}}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;display:grid;place-items:center;background:radial-gradient(60% 40% at 50% 38%,color-mix(in srgb,var(--c) 22%,transparent),transparent 70%),var(--bg);
color:var(--fg);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:28px;text-align:center}
.m{width:92px;height:92px;border-radius:32px;margin:0 auto 22px;display:grid;place-items:center;background:var(--c);
box-shadow:0 18px 50px color-mix(in srgb,var(--c) 45%,transparent);animation:in .5s cubic-bezier(.2,1.4,.4,1) both}
.m svg{width:44px;height:44px;stroke:#fff;stroke-width:2.6;fill:none;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:40;stroke-dashoffset:40;animation:draw .5s .3s ease-out forwards}
h1{font-size:23px;margin:0 0 8px;letter-spacing:-.01em}p{margin:0;color:var(--dim);max-width:32ch}
@keyframes in{from{transform:scale(.4);opacity:0}}@keyframes draw{to{stroke-dashoffset:0}}
@media (prefers-reduced-motion:reduce){.m,.m svg{animation:none;stroke-dashoffset:0}}
</style></head><body><main><div class="m"><svg viewBox="0 0 24 24"><path d="__MARK__"/></svg></div><h1>__TITLE__</h1><p>__TEXT__</p></main></body></html>"""


def back_page(ok: bool, title: str, text: str) -> str:
    import html

    return (BACK_PAGE.replace("__TITLE__", html.escape(title)).replace("__TEXT__", html.escape(text))
            .replace("__COLOR__", "#2fbf82" if ok else "#e5484d").replace("__MARK__", "M5 12.5l4.500 4.500L19 7.500" if ok else "M7 7l10 10M17 7L7 17"))


def _on_account() -> bool:
    from .. import cloud

    return bool((cloud.load().get("computer") or {}).get("token"))


async def _fetch_back(state: str, pickup: str) -> None:
    """Asks the AFH server every two seconds for what the app sent back to a sign-in named with a pickup secret."""
    end = time.time() + SIGN_IN_TIMEOUT
    async with httpx2.AsyncClient(timeout=20) as client:
        while time.time() < end:
            await asyncio.sleep(2)
            try:
                r = await client.post(f"{_relay()}/relay/api/oauth/pickup", json={"state": state, "pickup": pickup})
            except httpx2.HTTPError:
                continue
            if r.status_code == 200:
                await came_back(str(r.json().get("query") or ""))
                return
            if r.status_code == 404:
                return


async def came_back(query: str) -> tuple[bool, str, str]:
    """A sign-in started on the user's phone came back through the AFH server: hand what the app sent to the sign-in
    waiting here, and say how it went (ok, title, text) for the page the phone's browser shows."""
    q = dict(parse_qsl(query, keep_blank_values=True))
    state = q.get("state") or ""
    cid = next((k for k, s in _signins.items() if state and s.get("state") == state and _open(s)), "")
    if not cid:
        return False, "This sign-in is not waiting any more", "Go back to AFH and press Connect again."
    name = (find(cid) or {}).get("name") or cid
    entry = _signins[cid]
    try:
        async with httpx2.AsyncClient(timeout=15) as client:
            await client.get(f"http://127.0.0.1:{CALLBACK_PORT}{CALLBACK_PATH}", params=q)
    except httpx2.HTTPError as err:
        return False, f"{name} could not be connected", _message(err)
    # the code is traded for the sign-in now, a few seconds; the app's tools start after that and are not waited for
    signed = asyncio.ensure_future(entry["signed"].wait())
    try:
        await asyncio.wait([entry["task"], signed], timeout=25, return_when=asyncio.FIRST_COMPLETED)
    finally:
        signed.cancel()
    name = (find(cid) or {}).get("name") or name  # an app added by its address has said its own name by now
    if entry["signed"].is_set() or (entry["task"].done() and not entry["error"]):
        return True, f"{name} is connected", "You can go back to AFH now."
    if entry["error"]:
        return False, f"{name} could not be connected", str(entry["error"])
    return True, f"{name} is finishing its sign-in", "You can go back to AFH now."


def _message(err: BaseException) -> str:
    while isinstance(err, BaseExceptionGroup) and err.exceptions:
        err = err.exceptions[0]
    text = str(err) or type(err).__name__
    return text[:300]


def _open(s: dict | None) -> bool:
    """A sign-in that is still going (one that failed before it began has no task)."""
    task = (s or {}).get("task")
    return bool(task) and not task.done()


def cancel(cid: str) -> None:
    s = _signins.get(cid)
    if _open(s):
        s["task"].cancel()


def pending(cid: str) -> tuple[str, str]:
    """A sign-in started on this computer: ("signing-in", "") while the browser is open, ("", its error) when it failed."""
    s = _signins.get(cid)
    if not s:
        return "", ""
    if _open(s):
        return "signing-in", ""
    return "", str(s.get("error") or "")


def waiting() -> list[str]:
    return [cid for cid, s in _signins.items() if _open(s)]


# ---- a sign-in made here for the agent on another computer ---------------------------------------


def parcel(cid: str) -> dict:
    """What the agent's computer needs to keep a sign-in made here: the app, the tokens, the client they belong to."""
    c = _carried(cid) or {}
    rec = _record(cid, "carry")
    out: dict = {"id": cid, "entry": {k: c.get(k) for k in ("id", "name", "category", "auth", "url", "logo", "color", "description", "scopes") if c.get(k)},
                 "record": {k: rec[k] for k in ("tokens", "expires_at", "client", "redirect", "method") if rec.get(k)}}
    if c.get("auth") == "google":
        out["google"] = load().get("google") or {}
    return out


async def adopt(cid: str, record: dict, entry: dict | None = None, google: dict | None = None) -> None:
    """Take over a sign-in the user made on another of their computers: keep it here and run it."""
    entry = entry if isinstance(entry, dict) else {}
    if not ID_RE.match(cid) or not isinstance(record, dict) or not isinstance((record.get("tokens") or {}).get("access_token"), str):
        raise ValueError("That sign-in is not complete")
    fields: dict = {k: record[k] for k in ("tokens", "expires_at", "client") if record.get(k) is not None}
    if str(record.get("redirect") or "").startswith(("https://", "http://127.0.0.1")):
        fields["redirect"] = str(record["redirect"])[:300]  # the client was registered with this way back
    if record.get("method") in ("client_secret_post", "client_secret_basic"):
        fields["method"] = record["method"]
    if not any(c["id"] == cid for c in catalog()["connectors"]):  # an app this AFH's catalog does not know: keep its description too
        auth = str(entry.get("auth") or "oauth")
        try:
            url = _check_url(str(entry.get("url") or ""))
        except ValueError:
            url = ""
        if not url or auth not in ("oauth", "google"):
            raise ValueError("That sign-in names no app")
        fields.update(custom=True, url=url, auth=auth, name=str(entry.get("name") or cid)[:60], logo=str(entry.get("logo") or "")[:40],
                      color=str(entry.get("color") or "")[:9], description=str(entry.get("description") or "")[:200],
                      category=str(entry.get("category") or "custom")[:20], scopes=[str(x) for x in (entry.get("scopes") or [])][:12])
    data = load()
    if isinstance(google, dict) and google.get("client_id") and not (data.get("google") or {}).get("client_id"):
        data["google"] = {"client_id": str(google["client_id"]), "client_secret": str(google.get("client_secret") or "")}
    data.setdefault("connected", {})[cid] = fields
    save(data)
    await _finish(cid)


async def disconnect(cid: str) -> None:
    cancel(cid)
    data = load()
    rec = (data.get("connected") or {}).pop(cid, None)
    save(data)
    mcp = getattr(ENGINE, "mcp", None)
    if mcp and cid in {s.get("name") for s in mcp.status()}:
        await mcp.remove(cid)
    if rec and rec.get("tokens", {}).get("access_token"):
        await _revoke(cid, rec)
    if ENGINE is not None:
        from .types import event

        ENGINE.publish(event("mcp.status.changed"))
        ENGINE.publish(event("connectors.changed"))


async def _revoke(cid: str, rec: dict) -> None:
    """Best effort: tell Google the grant is gone (other servers forget it when it expires)."""
    c = find(cid) or {}
    if c.get("auth") != "google":
        return
    try:
        async with httpx2.AsyncClient(timeout=10) as client:
            await client.post("https://oauth2.googleapis.com/revoke", data={"token": rec["tokens"].get("refresh_token") or rec["tokens"]["access_token"]})
    except Exception:
        pass


async def set_enabled(cid: str, on: bool) -> None:
    if not _record(cid).get("connected"):
        raise KeyError(f"{cid} is not connected")
    _update(cid, enabled=bool(on))
    await restart_server(cid)


def set_google(client_id: str, client_secret: str) -> None:
    client_id, client_secret = client_id.strip(), client_secret.strip()
    if client_id and not client_id.endswith(".apps.googleusercontent.com"):
        raise ValueError("That isn't a Google client ID (it ends with .apps.googleusercontent.com)")
    data = load()
    if client_id:
        data["google"] = {"client_id": client_id, "client_secret": client_secret}
    else:
        data.pop("google", None)
    save(data)


def _check_url(url: str) -> str:
    url = url.strip()
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1") and not url.startswith("http://localhost"):
        raise ValueError("A connector's address starts with https://")
    return url


def add_custom(name: str, url: str, auth: str = "oauth", header: str = "", box: str = "connected", there: list[dict] | None = None) -> str:
    """Keeps an app by its address and returns its id. The same address can be there more than once, one for each
    account, told apart by the name the user gives: a new name is another account; the name it already has (or none)
    is the same app, signed in again. ``there``: the apps on the agent's computer, when the sign-in is made here for it."""
    name, url, header = " ".join(name.split())[:60], _check_url(url), header.strip()
    if auth not in ("oauth", "none", "token"):
        raise ValueError("auth must be oauth, token or none")
    if header and not HEADER_RE.match(header):
        raise ValueError("That is not a header name (like X-API-Key)")
    host = urlsplit(url).hostname or ""
    data = load()
    mine = [(k, rec) for k, rec in (data.get(box) or {}).items() if rec.get("custom") and rec.get("url") == url]
    mine += [(str(a["id"]), {"name": a.get("name"), "connected": a.get("state") != "off"}) for a in there or []
             if a.get("custom") and a.get("url") == url and a.get("id")]
    known = [(k, " ".join(str(rec.get("name") or "").split()), rec) for k, rec in mine]
    same = next((x for x in known if not name or x[1].casefold() == name.casefold()), None) or next(
        # one that was never named nor signed in (a first try that was left) takes the name instead of staying behind
        (x for x in known if x[1] == host and not x[2].get("connected") and not x[2].get("tokens")), None)
    fields: dict = {"custom": True, "name": name or (same[1] if same else "") or host, "url": url, "auth": auth}
    if auth == "token" and header:
        fields["header"] = header
    if same:
        _update(same[0], box, **fields)
        return same[0]
    slug = lambda text: re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:30].strip("-")  # noqa: E731
    base = slug(name) or slug(host) or "connector"  # a name in Arabic has no letters an id can hold: its site's are used
    taken = {c["id"] for c in catalog()["connectors"]} | set(data.get("connected") or {}) | set(data.get("carry") or {}) | {str(a.get("id")) for a in there or []}
    cid, n = base, 2
    while cid in taken:
        cid, n = f"{base}-{n}", n + 1
    _update(cid, box, **fields)
    return cid


def rename(cid: str, name: str) -> None:
    """Another name for an app the user added by its address. Its id, and so its tools' names, stay as they are."""
    name = " ".join(str(name or "").split())[:60]
    if not name:
        raise ValueError("Give it a name")
    rec = _record(cid)
    if not rec.get("custom"):
        raise ValueError("Only an app you added by its address can be renamed")
    for k, other in (load().get("connected") or {}).items():
        if k != cid and other.get("custom") and other.get("url") == rec.get("url") and str(other.get("name") or "").casefold() == name.casefold():
            raise ValueError(f"There is already one called {name} at this address")
    _update(cid, name=name)
    if ENGINE is not None:
        from .types import event

        ENGINE.publish(event("connectors.changed"))


async def detect(url: str) -> str:
    """How an MCP address signs in, found out by asking it with no account: ``none``, ``oauth`` or ``token``."""
    url = _check_url(url)
    try:
        r = await _probe({}, url, None)
    except Exception as err:
        raise ConnectorError(f"Can't reach that address ({type(_leaf(err)).__name__})") from None
    if r.status_code < 400:
        return "none"
    if r.status_code not in (401, 403):
        raise ConnectorError(f"That address answered HTTP {r.status_code}: it does not look like an MCP server")
    if "resource_metadata" in r.headers.get("www-authenticate", ""):
        return "oauth"
    p = urlsplit(url)
    origin, path = f"{p.scheme}://{p.netloc}", p.path.rstrip("/")
    try:
        async with httpx2.AsyncClient(timeout=10, follow_redirects=True) as client:
            for probe in (f"{origin}/.well-known/oauth-protected-resource{path}", f"{origin}/.well-known/oauth-protected-resource",
                          f"{origin}/.well-known/oauth-authorization-server"):
                m = await client.get(probe, headers={"accept": "application/json"})
                if m.status_code == 200 and "json" in m.headers.get("content-type", ""):
                    return "oauth"
    except Exception:
        pass
    return "token"


def _leaf(err: BaseException) -> BaseException:
    while isinstance(err, BaseExceptionGroup) and err.exceptions:
        err = err.exceptions[0]
    return err


# ---- the public MCP registry -----------------------------------------------------------------------


async def registry(q: str, limit: int = 24) -> list[dict]:
    """Remote MCP servers from the public registry that match ``q`` and that this AFH can connect by their address."""
    q = q.strip()[:60]
    if len(q) < 2:
        return []
    try:
        async with httpx2.AsyncClient(timeout=12, follow_redirects=True) as client:
            r = await client.get(REGISTRY, params={"search": q, "limit": 60, "version": "latest"}, headers={"user-agent": f"AFH/{__version__}"})
        rows = (r.json() or {}).get("servers") or [] if r.status_code == 200 else []
    except Exception as err:
        raise ConnectorError(f"Can't reach the MCP registry ({type(_leaf(err)).__name__})") from None
    have = {urlsplit(str(c.get("url") or "")).netloc for c in catalog()["connectors"]}
    out: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        s = row.get("server") if isinstance(row, dict) and isinstance(row.get("server"), dict) else row
        if not isinstance(s, dict):
            continue
        for remote in s.get("remotes") or []:
            url = str((remote or {}).get("url") or "")
            if not url.startswith("https://") or "{" in url or url in seen or urlsplit(url).netloc in have:
                continue
            seen.add(url)
            need = [h for h in remote.get("headers") or [] if isinstance(h, dict) and (h.get("isRequired") or h.get("isSecret"))]
            header = str(need[0].get("name") or "") if need else ""
            full = str(s.get("name") or "")
            name = str(s.get("title") or "") or full.rsplit("/", 1)[-1].replace("-", " ").replace("_", " ").strip().title()
            out.append({"name": name[:60], "source": full[:80], "description": str(s.get("description") or "")[:200], "url": url,
                        "auth": "token" if need else "auto", "header": header if HEADER_RE.match(header) else "",
                        "hint": str(need[0].get("description") or "")[:140] if need else "",
                        "site": str(s.get("websiteUrl") or (s.get("repository") or {}).get("url") or "")[:200]})
            break
        if len(out) >= limit:
            break
    return out
