"""Connectors: the official remote MCP servers of apps like Gmail, Notion, Linear or Stripe, ready to connect.

A connector is a remote MCP server from a catalog (``data/connectors.json``, refreshed from the AFH site)
with its sign-in done for you:

- ``oauth``: the MCP authorization flow (protected resource metadata, dynamic client registration, PKCE).
  The browser opens the app's own sign-in page; the code comes back to a fixed loopback port.
- ``google``: Google's Workspace servers do not let a client register itself, so the user makes one
  Google OAuth client once (a single link) and every Google connector signs in with it.
- ``token``: a token the user pastes, sent as ``Authorization: Bearer``.
- ``none``: public servers that need no account.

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

ENGINE: Any = None  # set by the API: the engine whose MCP manager runs connected connectors
_remote: dict = {"catalog": None, "fetched": 0.0}
_signins: dict[str, dict] = {}  # id -> {"task", "url", "error", "started"}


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


def _record(cid: str) -> dict:
    return (load().get("connected") or {}).get(cid) or {}


def _update(cid: str, **fields: Any) -> dict:
    data = load()
    rec = {**((data.get("connected") or {}).get(cid) or {}), **fields}
    data.setdefault("connected", {})[cid] = rec
    save(data)
    return rec


# ---- the catalog ----------------------------------------------------------------------------------


def _bundled() -> dict:
    return json.loads(CATALOG_FILE.read_text(encoding="utf-8"))


def catalog() -> dict:
    """The bundled catalog, with entries from the site's newer copy added or updated."""
    base = _bundled()
    remote = _remote["catalog"]
    if not remote:
        return base
    by_id = {c["id"]: c for c in base["connectors"]}
    for c in remote.get("connectors") or []:
        if isinstance(c, dict) and ID_RE.match(str(c.get("id") or "")) and str(c.get("url") or "").startswith("https://") \
                and c.get("auth") in ("oauth", "google", "token", "none"):
            by_id[c["id"]] = {**by_id.get(c["id"], {}), **c}
    cats = {c["id"]: c for c in base["categories"]}
    for c in remote.get("categories") or []:
        if isinstance(c, dict) and c.get("id"):
            cats.setdefault(c["id"], c)
    return {"version": max(base.get("version", 1), remote.get("version", 1)), "categories": list(cats.values()),
            "connectors": [c for c in by_id.values() if not c.get("hidden")]}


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
    if rec.get("custom"):
        return {"id": cid, "name": rec.get("name") or cid, "category": "custom", "auth": rec.get("auth") or "oauth", "url": rec.get("url"),
                "description": rec.get("url") or "", "logo": "", "color": "", "custom": True}
    return next((c for c in catalog()["connectors"] if c["id"] == cid), None)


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
        if pending and not pending["task"].done():
            state = "signing-in"
        elif pending and pending.get("error"):
            entry["error"] = pending["error"]
        entry["state"] = state
        out.append(entry)
    g = data.get("google") or {}
    return {"categories": cat["categories"] + [{"id": "custom", "name": "Your connectors"}], "connectors": out,
            "google": {"configured": bool(g.get("client_id") and g.get("client_secret")), "setupUrl": GOOGLE_SETUP, "redirect": REDIRECT,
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
            cfg["headers"] = {"Authorization": f"Bearer {rec['token']}"}
        out.append(cfg)
    return out


# ---- OAuth ----------------------------------------------------------------------------------------


class _Storage:
    """The SDK's TokenStorage over one connector's record. The token's absolute expiry is kept too,
    so a restarted AFH refreshes an expired token instead of sending it."""

    def __init__(self, cid: str):
        self.cid = cid

    async def get_tokens(self) -> OAuthToken | None:
        t = _record(self.cid).get("tokens")
        return OAuthToken.model_validate(t) if t else None

    async def set_tokens(self, tokens: OAuthToken) -> None:
        old = _record(self.cid).get("tokens") or {}
        t = tokens.model_dump(mode="json", exclude_none=True)
        if not t.get("refresh_token") and old.get("refresh_token"):
            t["refresh_token"] = old["refresh_token"]  # a refresh that doesn't send a new one keeps the old
        _update(self.cid, tokens=t, expires_at=time.time() + float(tokens.expires_in) - 30 if tokens.expires_in else None)

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        c = find(self.cid)
        if c and c["auth"] == "google":
            g = load().get("google") or {}
            if not g.get("client_id"):
                return None
            return OAuthClientInformationFull(client_id=g["client_id"], client_secret=g.get("client_secret") or None, redirect_uris=[REDIRECT],
                                              token_endpoint_auth_method="client_secret_post", grant_types=["authorization_code", "refresh_token"])
        info = _record(self.cid).get("client")
        if not info or REDIRECT not in [str(u) for u in info.get("redirect_uris") or []]:
            return None  # registered for another callback address: register again
        return OAuthClientInformationFull.model_validate(info)

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        c = find(self.cid)
        if c and c["auth"] == "google":
            return
        _update(self.cid, client=client_info.model_dump(mode="json", exclude_none=True))

    def expires_at(self) -> float | None:
        return _record(self.cid).get("expires_at")


class _Provider(OAuthClientProvider):
    async def _initialize(self) -> None:
        await super()._initialize()
        exp = self.context.storage.expires_at()  # type: ignore[attr-defined]
        if exp:
            self.context.token_expiry_time = float(exp)


def _metadata(c: dict) -> OAuthClientMetadata:
    return OAuthClientMetadata(
        client_name="Agent Flow Harness", client_uri="https://agentflowharness.com", logo_uri="https://agentflowharness.com/assets/icon-256.png",
        redirect_uris=[REDIRECT], grant_types=["authorization_code", "refresh_token"], response_types=["code"],
        token_endpoint_auth_method="client_secret_post" if c["auth"] == "google" else "none",
        scope=" ".join(c.get("scopes") or []) or None, software_id="afh", software_version=__version__)


def _google_url(url: str) -> str:
    """Google gives a refresh token only for offline access with a fresh consent."""
    parts = urlsplit(url)
    q = dict(parse_qsl(parts.query))
    q.update(access_type="offline", prompt="consent", include_granted_scopes="true")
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

    return _Provider(server_url=_record(cid).get("url") or c["url"], client_metadata=_metadata(c), storage=_Storage(cid),
                     redirect_handler=no_browser, callback_handler=no_callback)


async def _probe(c: dict, url: str, auth: httpx2.Auth | None, headers: dict | None = None) -> httpx2.Response:
    """One MCP initialize (or a GET for an SSE endpoint): with ``auth`` this runs the whole sign-in."""
    async with httpx2.AsyncClient(auth=auth, timeout=httpx2.Timeout(30, read=60), follow_redirects=True, headers=headers or {}) as client:
        accept = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
        r = await client.post(url, json=INIT, headers=accept)
        if r.status_code in (404, 405) or url.rstrip("/").endswith("/sse"):
            async with client.stream("GET", url, headers={"accept": "text/event-stream"}) as s:
                return s
        return r


async def _oauth(cid: str, c: dict, url: str) -> None:
    from .auth import _Callback

    entry = _signins[cid]
    async with _Callback(CALLBACK_PATH, port=CALLBACK_PORT) as cb:
        async def on_redirect(auth_url: str) -> None:
            entry["url"] = _google_url(auth_url) if c["auth"] == "google" else auth_url
            entry["ready"].set()

        async def on_callback() -> AuthorizationCodeResult:
            q = await asyncio.wait_for(asyncio.shield(cb.result), SIGN_IN_TIMEOUT)
            if q.get("error"):
                raise RuntimeError(q.get("error_description") or q["error"])
            return AuthorizationCodeResult(code=q.get("code") or "", state=q.get("state"), iss=q.get("iss"))

        provider = _Provider(server_url=url, client_metadata=_metadata(c), storage=_Storage(cid), redirect_handler=on_redirect, callback_handler=on_callback)
        r = await _probe(c, url, provider)
    if r.status_code in (401, 403):
        raise RuntimeError(f"{c['name']} did not accept the sign-in (HTTP {r.status_code})")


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


async def connect(cid: str, *, token: str = "") -> dict:
    """Start connecting. Returns ``{"url": ...}`` to open in the browser, or ``{"connected": True}``."""
    c = find(cid)
    if not c:
        raise KeyError(f"No connector named {cid}")
    url = _record(cid).get("url") or c["url"]
    if c["auth"] == "none":
        r = await _probe(c, url, None)
        if r.status_code >= 400:
            raise ConnectorError(f"{c['name']} answered HTTP {r.status_code}")
        await _finish(cid)
        return {"connected": True}
    if c["auth"] == "token":
        token = token.strip()
        if not token:
            raise ValueError(f"Paste your {(c.get('token') or {}).get('label') or 'token'}")
        r = await _probe(c, url, None, headers={"Authorization": f"Bearer {token}"})
        if r.status_code in (401, 403):
            raise ValueError(f"{c['name']} did not accept that token (HTTP {r.status_code})")
        _update(cid, token=token)
        await _finish(cid)
        return {"connected": True}
    if c["auth"] == "google" and not (load().get("google") or {}).get("client_id"):
        raise ValueError("Set up Google once first: make your Google client and paste its ID and secret")
    old = _signins.get(cid)
    if old and not old["task"].done():
        old["task"].cancel()
        await asyncio.sleep(0)
    if any(not s["task"].done() for k, s in _signins.items() if k != cid):
        raise ConnectorError("Another connector is waiting for its sign-in; finish or cancel it first")
    entry: dict = {"url": "", "error": "", "started": time.time(), "ready": asyncio.Event()}
    _signins[cid] = entry

    async def run() -> None:
        try:
            await asyncio.wait_for(_oauth(cid, c, url), SIGN_IN_TIMEOUT)
            await _finish(cid)
        except asyncio.CancelledError:
            entry["error"] = "Cancelled"
            raise
        except BaseException as err:  # noqa: BLE001 - shown on the card
            entry["error"] = _message(err)
            log.info("connectors: %s sign-in failed: %s", cid, entry["error"])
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


def _message(err: BaseException) -> str:
    while isinstance(err, BaseExceptionGroup) and err.exceptions:
        err = err.exceptions[0]
    text = str(err) or type(err).__name__
    return text[:300]


def cancel(cid: str) -> None:
    s = _signins.get(cid)
    if s and not s["task"].done():
        s["task"].cancel()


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


def add_custom(name: str, url: str, auth: str = "oauth") -> str:
    name, url = name.strip(), url.strip()
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1") and not url.startswith("http://localhost"):
        raise ValueError("A connector's address starts with https://")
    if auth not in ("oauth", "none"):
        raise ValueError("auth must be oauth or none")
    base = re.sub(r"[^a-z0-9]+", "-", (name or urlsplit(url).hostname or "connector").lower()).strip("-")[:30] or "connector"
    taken = {c["id"] for c in catalog()["connectors"]} | set((load().get("connected") or {}).keys())
    cid, n = base, 2
    while cid in taken:
        cid, n = f"{base}-{n}", n + 1
    _update(cid, custom=True, name=name or urlsplit(url).hostname, url=url, auth=auth)
    return cid
