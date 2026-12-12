"""Sign in to a provider instead of pasting an API key.

  openrouter  browser (OAuth PKCE); OpenRouter hands back an ordinary API key
  chatgpt     browser (OAuth PKCE, the Codex CLI client); a ChatGPT Plus/Pro/Team plan pays for
              the tokens, requests go to the Codex backend through the Responses API adapter
  chatgpt-device  the same ChatGPT plan with a code typed on any device (for SSH and headless use)
  copilot     GitHub device code; a GitHub token buys short-lived Copilot tokens
  xai         device code (xAI's shared client for coding agents); a SuperGrok or X Premium+
              subscription pays. xAI bills the plan only on its Grok CLI endpoint (api.x.ai bills
              the API team instead), so requests go there and identify as the Grok CLI
  minimax     device code (+ PKCE); a MiniMax Token Plan pays. minimax-cn is the China site
  poe         browser (OAuth PKCE); Poe hands back an API key that may expire
  digitalocean browser (implicit grant); the access token is the key for DigitalOcean's inference API
  antigravity browser (Google OAuth with Antigravity's client); the Google account's Antigravity
              quota pays for Gemini and Claude models through Google's Cloud Code backend. Google
              may suspend Antigravity access for accounts used outside its own app.

A login runs in the background: ``start`` returns at once with the URL to open (or the code to
type), the UI polls ``get``. Tokens live in the provider's ``auth`` entry in providers.json and
``prepare`` refreshes them before a request when they are about to expire.
"""

from __future__ import annotations

import asyncio
import base64
import contextvars
from datetime import datetime
import hashlib
import json
import logging
import re
import secrets
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from . import config as provcfg
from .types import ChatRequest, ProviderConfig

log = logging.getLogger("afh.auth")

LOGIN_TIMEOUT = 10 * 60

# ---- ChatGPT (Codex) ----
CHATGPT_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
CHATGPT_AUTH = "https://auth.openai.com/oauth/authorize"
CHATGPT_TOKEN = "https://auth.openai.com/oauth/token"
CHATGPT_PORT = 1455  # the redirect URI registered for this client
CHATGPT_BASE = "https://chatgpt.com/backend-api/codex"

# ---- ChatGPT (normal chat lane) ----
# The ChatGPT web backend, reached with a browser session cookie instead of the Codex OAuth.
# Gives the normal chat models (unmetered lane) and the work-mode models; the credentials are
# imported from the user's own logged-in browser (see engine/chrome_import.py). Refreshing the
# ~10-day access token is a GET /api/auth/session with the long-lived session cookie.
CHATGPT_WEB_BASE = "https://chatgpt.com"
CHATGPT_SESSION_COOKIE = "__Secure-next-auth.session-token"
GEMINI_WEB_BASE = "https://gemini.google.com"
GEMINI_WEB_TTL = 30 * 60  # the page's request token (SNlM0e) is fetched again after this

# ---- GitHub Copilot ----
# OpenAI's sign-in for open-source agents ("Sign in with ChatGPT", token sharing): no secret, no partner key.
# The first sign-in registers AFH under its own name (dynamic_agent_client) and OpenAI gives back an oaiapp_ id,
# used from then on. Requests go to the public Responses API with the plan paying.
PLAN_AUTH = "https://auth.openai.com/api/accounts/authorize"
PLAN_TOKEN = "https://auth.openai.com/api/accounts/oauth/token"
PLAN_RESOURCE = "https://api.openai.com/v1"
PLAN_SCOPE = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PLAN_NAME = "Agent Flow Harness"
PLAN_USAGE_PAGE = "https://chatgpt.com/settings/usage"

COPILOT_CLIENT_ID = "Iv1.b507a08c87ecfe98"
COPILOT_BASE = "https://api.githubcopilot.com"
COPILOT_HEADERS = {
    "Editor-Version": "vscode/1.99.0", "Editor-Plugin-Version": "copilot-chat/0.26.0",
    "Copilot-Integration-Id": "vscode-chat", "User-Agent": "GitHubCopilotChat/0.26.0",
}

# ---- Google Antigravity ----
ANTIGRAVITY_CLIENT_ID = "1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com"
ANTIGRAVITY_CLIENT_SECRET = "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"  # an installed-app client: the secret is public
ANTIGRAVITY_SCOPES = ["https://www.googleapis.com/auth/cloud-platform", "https://www.googleapis.com/auth/userinfo.email",
                      "https://www.googleapis.com/auth/userinfo.profile", "https://www.googleapis.com/auth/cclog",
                      "https://www.googleapis.com/auth/experimentsandconfigs"]
ANTIGRAVITY_PORT = 51121  # the redirect URI registered for this client
ANTIGRAVITY_BASE = "https://daily-cloudcode-pa.googleapis.com"
ANTIGRAVITY_VERSION = "2.24.0"
ANTIGRAVITY_UA = f"antigravity/hub/{ANTIGRAVITY_VERSION} (aidev_client; os_type=darwin; arch=arm64; cl=1000335682)"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"

DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
AFH_UA = "agent-flow-harness"

# ---- ChatGPT with a code (Codex's device sign-in) ----
CHATGPT_DEVICE = "https://auth.openai.com/api/accounts/deviceauth"
CHATGPT_DEVICE_PAGE = "https://auth.openai.com/codex/device"
CHATGPT_DEVICE_REDIRECT = "https://auth.openai.com/deviceauth/callback"

# ---- xAI (Grok) ----
# xAI opened its subscriptions to coding agents through one shared public client (the consent
# screen may say "Grok Build"). The access token is a normal Bearer token for api.x.ai.
XAI_CLIENT_ID = "b1a00492-073a-47ea-816f-4c329264a828"
XAI_ISSUER = "https://auth.x.ai/oauth2"
XAI_SCOPE = "openid profile email offline_access grok-cli:access api:access"
XAI_BASE = "https://cli-chat-proxy.grok.com/v1"  # the subscription's endpoint; api.x.ai answers 0/0 for it
GROK_CLI_VERSION = "1.0.13"  # the oldest Grok CLI the endpoint accepts; raised from its 426 answer when needed

# ---- MiniMax Token Plan ----
MINIMAX_CLIENT_ID = "78257093-7e40-4613-99e0-527b14b39113"  # a public client; MiniMax's page may name OpenClaw
MINIMAX_SCOPE = "group_id profile model.completion"
MINIMAX_ACCOUNTS = {"minimax": "https://account.minimax.io", "minimax-cn": "https://account.minimaxi.com"}

# ---- Poe ----
POE_CLIENT_ID = "client_728290227fc048cc9262091a1ea197ea"  # a public client; Poe's page may name OpenCode
POE_ISSUER = "https://poe.com"

# ---- DigitalOcean ----
DIGITALOCEAN_CLIENT_ID = "b1a6c5158156caac821fd1b30253ca8acb52454a48fa744420e41889cb589f82"
DIGITALOCEAN_PORT = 1456  # the redirect URI registered for this client

# Which saved provider each sign-in creates.
PROVIDERS = {
    "openrouter": {"id": "openrouter", "catalog": "openrouter"},
    "chatgpt-plan": {"id": "chatgpt-plan", "catalog": "chatgpt-plan"},
    "chatgpt": {"id": "chatgpt", "catalog": "chatgpt"},
    "chatgpt-device": {"id": "chatgpt", "catalog": "chatgpt"},
    "chatgpt-web": {"id": "chatgpt-chat", "catalog": "chatgpt-chat"},
    "gemini-web": {"id": "gemini-chat", "catalog": "gemini-chat"},
    "muse-web": {"id": "muse-chat", "catalog": "muse-chat"},
    "copilot": {"id": "github-copilot", "catalog": "github-copilot"},
    "antigravity": {"id": "antigravity", "catalog": "antigravity"},
    "xai": {"id": "xai", "catalog": "xai"},
    "minimax": {"id": "minimax-coding-plan", "catalog": "minimax-coding-plan"},
    "minimax-cn": {"id": "minimax-cn-coding-plan", "catalog": "minimax-cn-coding-plan"},
    "poe": {"id": "poe", "catalog": "poe"},
    "digitalocean": {"id": "digitalocean", "catalog": "digitalocean"},
}

# Sign-ins that end in an ordinary API key (kept in api_key); the rest keep refreshable tokens.
KEY_LOGINS = {"openrouter": "OpenRouter", "poe": "Poe", "digitalocean": "DigitalOcean"}


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def pkce() -> tuple[str, str]:
    verifier = _b64url(secrets.token_bytes(48))
    return verifier, _b64url(hashlib.sha256(verifier.encode()).digest())


def jwt_claims(token: str) -> dict:
    """The payload of a JWT, unverified (we only read our own account id and email from it)."""
    try:
        part = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (IndexError, ValueError):
        return {}


# ---- login flows -----------------------------------------------------------------------------


@dataclass
class Login:
    method: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: str = "pending"  # pending | done | error | cancelled
    url: str = ""  # browser flows: the page to open
    user_code: str = ""  # device flow: the code to type at ``url``
    error: str = ""
    provider_id: str = ""
    account: str = ""
    started: float = field(default_factory=time.time)
    another: bool = False  # adding a second account: pick the account, don't switch to it
    port: int = 0  # a sign-in for this machine made in another device's browser: the redirect lands on that device's port
    handoff: asyncio.Future | None = None  # ...and that device posts the answer here (POST /api/auth/login/<id>/callback)
    task: asyncio.Task | None = None
    ready: asyncio.Event = field(default_factory=asyncio.Event)  # set once url/user_code are known

    def view(self) -> dict:
        return {"id": self.id, "method": self.method, "status": self.status, "url": self.url, "userCode": self.user_code,
                "error": self.error, "providerID": self.provider_id, "account": self.account}


_logins: dict[str, Login] = {}
OnDone = Callable[[str], Awaitable[None]]
_another: contextvars.ContextVar[bool] = contextvars.ContextVar("afh_login_another", default=False)


async def start(method: str, on_done: OnDone | None = None, another: bool = False, port: int = 0) -> Login:
    if method not in PROVIDERS:
        raise ValueError(f"No sign-in for {method!r}")
    if port and method != "chatgpt-plan":
        raise ValueError("Only the ChatGPT plan signs in from another device's browser")
    for old in list(_logins.values()):  # one login per method at a time (ChatGPT's port is fixed)
        if old.method == method and old.status == "pending":
            cancel(old.id)
    login = Login(method, another=another, port=max(0, min(int(port or 0), 65535)))
    if login.port:
        login.handoff = asyncio.get_running_loop().create_future()
    _logins[login.id] = login
    flow = {"openrouter": _openrouter, "chatgpt-plan": _chatgpt_plan, "chatgpt": _chatgpt, "chatgpt-device": _chatgpt_device, "copilot": _copilot, "antigravity": _antigravity,
            "xai": _xai, "minimax": _minimax, "minimax-cn": _minimax, "poe": _poe, "digitalocean": _digitalocean}[method]
    login.task = asyncio.create_task(_run(login, flow, on_done))
    try:
        await asyncio.wait_for(login.ready.wait(), 20)
    except asyncio.TimeoutError:
        pass
    return login


def get(login_id: str) -> Login | None:
    return _logins.get(login_id)


def hand_back(login_id: str, query: dict) -> bool:
    """The other device's browser came back with the answer to a sign-in for this machine."""
    login = _logins.get(login_id)
    if not login or not login.handoff or login.handoff.done() or login.status != "pending":
        return False
    login.handoff.set_result({str(k): str(v) for k, v in (query or {}).items()})
    return True


def cancel(login_id: str) -> None:
    login = _logins.get(login_id)
    if login and login.status == "pending":
        login.status = "cancelled"
        if login.task:
            login.task.cancel()


async def _run(login: Login, flow: Callable[[Login], Awaitable[None]], on_done: OnDone | None) -> None:
    _another.set(login.another)
    try:
        await asyncio.wait_for(flow(login), LOGIN_TIMEOUT)
        login.status = "done"
        if on_done:
            await on_done(login.provider_id)
    except asyncio.CancelledError:
        login.status = "cancelled"
    except asyncio.TimeoutError:
        login.status, login.error = "error", "The sign-in timed out. Try again."
    except Exception as err:  # shown in the sign-in dialog
        from .providers.sse import tls_advice
        log.info("sign-in %s failed: %s", login.method, err)
        advice = tls_advice(err)
        login.status, login.error = "error", "\n".join(advice) if advice else (str(err) or err.__class__.__name__)
    finally:
        login.ready.set()
        for lid, old in list(_logins.items()):  # forget finished logins after a while
            if old.status != "pending" and time.time() - old.started > 3600:
                _logins.pop(lid, None)


def _save(method: str, patch: dict) -> str:
    from .providers.catalog import entries

    target = PROVIDERS[method]
    cat = entries()[target["catalog"]]
    base = {"name": cat["name"], "kind": cat["kind"], "base_url": cat["base_url"], "headers": dict(cat.get("headers", {})),
            "extra": dict(cat.get("extra", {})), "fetch_models": cat.get("fetch_models", True), "catalog": target["catalog"], "enabled": True}
    # A sign-in adds an account to the provider; the same account again only renews it. A normal
    # sign-in starts using it; "Add another account" keeps the one in use.
    provcfg.add_account(target["id"], patch, base, activate=not _another.get())
    return target["id"]


# ---- one-shot local HTTP server for browser redirects ----


_DONE_PAGE = """<!doctype html><meta charset="utf-8"><title>AFH</title>
<body style="font:15px system-ui;background:#0e0d0d;color:#f2efec;display:grid;place-items:center;height:100vh;margin:0">
<div style="text-align:center"><h2 style="margin:0 0 8px">{title}</h2><p style="opacity:.7">{text}</p></div>"""


_FRAGMENT_PAGE = """<!doctype html><meta charset="utf-8"><title>AFH</title>
<body style="font:15px system-ui;background:#0e0d0d;color:#f2efec;display:grid;place-items:center;height:100vh;margin:0">
<div style="text-align:center"><h2 id="t" style="margin:0 0 8px">Finishing sign-in</h2><p id="p" style="opacity:.7"></p></div>
<script>
const q = Object.fromEntries(new URLSearchParams(location.hash.slice(1) || location.search.slice(1)));
history.replaceState(null, "", location.pathname);
fetch("__POST__", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(q) })
  .then((r) => r.ok, () => false)
  .then((ok) => {
    const good = ok && q.access_token;
    document.getElementById("t").textContent = good ? "Signed in" : "Sign-in failed";
    document.getElementById("p").textContent = good ? "You can close this tab and go back to AFH." : (q.error_description || q.error || "No token was returned.");
  });
</script>"""


class _Callback:
    """Waits for ``GET <path>?code=...`` on localhost and answers the browser with a small page.
    With ``post_path`` the GET serves a page that posts the URL fragment back (implicit grant)."""

    def __init__(self, path: str, port: int = 0, post_path: str = ""):
        self.path, self.port, self.post_path = path, port, post_path
        self.result: asyncio.Future = asyncio.get_running_loop().create_future()
        self.servers: list[asyncio.AbstractServer] = []

    async def __aenter__(self) -> "_Callback":
        try:
            first = await asyncio.start_server(self._handle, "127.0.0.1", self.port)
        except OSError as err:
            raise RuntimeError(f"Port {self.port} is busy (is another sign-in, or the Codex CLI, waiting on it?)") from err
        self.servers.append(first)
        self.port = first.sockets[0].getsockname()[1]
        try:  # browsers may resolve "localhost" to ::1 first
            self.servers.append(await asyncio.start_server(self._handle, "::1", self.port))
        except OSError:
            pass
        return self

    async def __aexit__(self, *exc: Any) -> None:
        for s in self.servers:
            s.close()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            line = (await asyncio.wait_for(reader.readline(), 10)).decode("latin-1")
            length = 0
            while (header := await asyncio.wait_for(reader.readline(), 10)) not in (b"\r\n", b"\n", b""):
                name, _, value = header.decode("latin-1").partition(":")
                if name.strip().lower() == "content-length":
                    length = min(int(value.strip() or 0), 65536)
            verb = line.split(" ")[0]
            target = line.split(" ")[1] if line.count(" ") >= 2 else "/"
            parts = urlsplit(target)
            if self.post_path and verb == "POST" and parts.path == self.post_path:
                raw = await asyncio.wait_for(reader.readexactly(length), 10) if length else b""
                try:
                    posted = json.loads(raw or b"{}")
                except ValueError:
                    posted = {}
                ok = isinstance(posted, dict)
                writer.write(b"HTTP/1.1 " + (b"200 OK" if ok else b"400 Bad Request") + b"\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: 2\r\n\r\n{}")
                if ok and not self.result.done():
                    self.result.set_result({str(k): str(v) for k, v in posted.items()})
                return
            if self.post_path and parts.path == self.path:
                body = _FRAGMENT_PAGE.replace("__POST__", self.post_path).encode()
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nConnection: close\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
                return
            if parts.path != self.path:
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            query = {k: v[0] for k, v in parse_qs(parts.query).items()}
            ok = "code" in query
            page = _DONE_PAGE.format(title="Signed in" if ok else "Sign-in failed",
                                     text="You can close this tab and go back to AFH." if ok else (query.get("error_description") or query.get("error") or "No code was returned."))
            body = page.encode()
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
            if not self.result.done():
                self.result.set_result(query)
        except Exception:
            pass
        finally:
            try:
                await writer.drain()
                writer.close()
            except Exception:
                pass


async def _openrouter(login: Login) -> None:
    verifier, challenge = pkce()
    async with _Callback("/callback") as cb:
        login.url = "https://openrouter.ai/auth?" + urlencode({"callback_url": f"http://localhost:{cb.port}/callback", "code_challenge": challenge, "code_challenge_method": "S256"})
        login.ready.set()
        query = await cb.result
    if not query.get("code"):
        raise RuntimeError(query.get("error_description") or query.get("error") or "OpenRouter returned no code")
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post("https://openrouter.ai/api/v1/auth/keys", json={"code": query["code"], "code_verifier": verifier, "code_challenge_method": "S256"})
    if resp.status_code >= 300:
        raise RuntimeError(f"OpenRouter refused the code ({resp.status_code}): {resp.text[:200]}")
    key = resp.json().get("key")
    if not key:
        raise RuntimeError("OpenRouter returned no key")
    login.account = "OpenRouter account"
    login.provider_id = _save("openrouter", {"api_key": key, "auth": {"type": "openrouter", "account": login.account}})


async def _chatgpt(login: Login) -> None:
    verifier, challenge = pkce()
    state = _b64url(secrets.token_bytes(24))
    redirect = f"http://localhost:{CHATGPT_PORT}/auth/callback"
    async with _Callback("/auth/callback", CHATGPT_PORT) as cb:
        login.url = CHATGPT_AUTH + "?" + urlencode({
            "response_type": "code", "client_id": CHATGPT_CLIENT_ID, "redirect_uri": redirect, "scope": "openid profile email offline_access",
            "code_challenge": challenge, "code_challenge_method": "S256", "id_token_add_organizations": "true",
            "codex_cli_simplified_flow": "true", "state": state, "originator": "codex_cli_rs",
            **({"prompt": "login"} if login.another else {}),
        })
        login.ready.set()
        query = await cb.result
    if query.get("state") != state:
        raise RuntimeError("The sign-in answer did not match this request. Try again.")
    if not query.get("code"):
        raise RuntimeError(query.get("error_description") or "OpenAI returned no code")
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(CHATGPT_TOKEN, data={"grant_type": "authorization_code", "code": query["code"], "redirect_uri": redirect,
                                                      "client_id": CHATGPT_CLIENT_ID, "code_verifier": verifier})
    if resp.status_code >= 300:
        raise RuntimeError(f"OpenAI refused the code ({resp.status_code}): {resp.text[:200]}")
    auth = _chatgpt_auth(resp.json(), {})
    if not auth.get("account_id"):
        raise RuntimeError("This OpenAI account has no ChatGPT plan attached")
    login.account = auth.get("account", "")
    login.provider_id = _save("chatgpt", {"auth": auth})


def plan_host() -> dict:
    """This install's host id for OpenAI's plan sharing (one per computer or server, kept across sign-ins) and the
    oaiapp_ ids OpenAI issued to it. Opaque: no e-mail, no user id."""
    from .. import store

    path = store.AFH_DIR / "openai-host.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not str(data.get("host") or "").startswith("urn:uuid:"):
        data = {"host": f"urn:uuid:{uuid.uuid4()}", "clients": {}}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    return data


def plan_scopes(tokens: dict) -> set[str]:
    raw = tokens.get("scope") or ""
    return set(raw.split() if isinstance(raw, str) else raw)


def _plan_auth(tokens: dict, old: dict, client_id: str) -> dict:
    claims = jwt_claims(tokens.get("id_token") or "") or {}
    return old | {"type": "chatgpt-plan", "client_id": client_id, "access": tokens.get("access_token") or old.get("access", ""),
                  "refresh": tokens.get("refresh_token") or old.get("refresh", ""), "id_token": tokens.get("id_token") or old.get("id_token", ""),
                  "expires": time.time() + int(tokens.get("expires_in") or 3600), "account": claims.get("email") or old.get("account", "")}


async def _chatgpt_plan(login: Login) -> None:
    """OpenAI's official sign-in for open-source agents: the plan pays, nothing is pretended."""
    host = plan_host()
    verifier, challenge = pkce()
    state, nonce = _b64url(secrets.token_bytes(24)), _b64url(secrets.token_bytes(24))

    def page(port: int) -> str:
        return PLAN_AUTH + "?" + urlencode({
            "client_id": "dynamic_agent_client", "agent_name_hint": PLAN_NAME, "ext_agent_host_id": host["host"],
            "response_type": "code", "redirect_uri": f"http://127.0.0.1:{port}/auth/callback", "scope": PLAN_SCOPE, "resource": PLAN_RESOURCE,
            "state": state, "nonce": nonce, "code_challenge_method": "S256", "code_challenge": challenge,
        })

    if login.handoff is not None:  # this machine has no browser of its own (Rafiq on a server): another device's does it
        redirect = f"http://127.0.0.1:{login.port}/auth/callback"
        login.url = page(login.port)
        login.ready.set()
        query = await login.handoff
    else:
        async with _Callback("/auth/callback") as cb:
            redirect = f"http://127.0.0.1:{cb.port}/auth/callback"  # 127.0.0.1, never localhost (OpenAI's rule)
            login.url = page(cb.port)
            login.ready.set()
            query = await cb.result
    if query.get("state") != state:
        raise RuntimeError("The sign-in answer did not match this request. Try again.")
    if query.get("error"):
        raise RuntimeError(query.get("error_description") or ("You said no on OpenAI's page." if query["error"] == "access_denied" else query["error"]))
    client_id = query.get("client_id") or ""
    if not query.get("code") or not client_id.startswith("oaiapp_"):
        raise RuntimeError("OpenAI didn't finish registering AFH. Try again.")
    async with httpx.AsyncClient(timeout=30, headers={"user-agent": AFH_UA}) as client:
        resp = await client.post(PLAN_TOKEN, data={"grant_type": "authorization_code", "client_id": client_id, "code": query["code"],
                                                   "code_verifier": verifier, "redirect_uri": redirect, "resource": PLAN_RESOURCE})
    data = _json(resp)
    if resp.status_code >= 300 or not data.get("access_token"):
        raise RuntimeError(f"OpenAI refused the sign-in ({resp.status_code}): {(data.get('error_description') or data.get('error') or resp.text)[:200]}")
    if "chatgpt.tokens.use.direct" not in plan_scopes(data):
        raise RuntimeError("Signed in, but this account can't share its ChatGPT plan with apps (Go, Plus, Pro or Business needed, "
                           "and a Business admin must allow it).")
    claims = jwt_claims(data.get("id_token") or "")
    if claims.get("nonce") not in (None, nonce):
        raise RuntimeError("The sign-in answer did not match this request. Try again.")
    auth = _plan_auth(data, {}, client_id)
    host.setdefault("clients", {})[auth.get("account") or client_id] = client_id
    from .. import store
    (store.AFH_DIR / "openai-host.json").write_text(json.dumps(host), encoding="utf-8")
    login.account = auth.get("account", "")
    login.provider_id = _save("chatgpt-plan", {"auth": auth})


async def _chatgpt_device(login: Login) -> None:
    """The ChatGPT plan with a code typed on any device: no local port, so it works over SSH."""
    async with httpx.AsyncClient(timeout=30, headers={"accept": "application/json", "user-agent": AFH_UA}) as client:
        resp = await client.post(f"{CHATGPT_DEVICE}/usercode", json={"client_id": CHATGPT_CLIENT_ID})
        if resp.status_code >= 300:
            raise RuntimeError(f"OpenAI refused the sign-in ({resp.status_code}): {resp.text[:200]}")
        dev = resp.json()
        login.url, login.user_code = CHATGPT_DEVICE_PAGE, dev.get("user_code") or dev.get("usercode") or ""
        login.ready.set()
        interval = max(int(dev.get("interval") or 5), 1)
        while True:
            await asyncio.sleep(interval + 1)
            poll = await client.post(f"{CHATGPT_DEVICE}/token", json={"device_auth_id": dev["device_auth_id"], "user_code": login.user_code})
            if poll.status_code < 300:
                grant = poll.json()
                break
            if poll.status_code not in (403, 404):  # 403/404 = not approved yet
                raise RuntimeError(f"OpenAI device sign-in failed ({poll.status_code}): {poll.text[:200]}")
        resp = await client.post(CHATGPT_TOKEN, data={"grant_type": "authorization_code", "code": grant["authorization_code"], "redirect_uri": CHATGPT_DEVICE_REDIRECT,
                                                      "client_id": CHATGPT_CLIENT_ID, "code_verifier": grant["code_verifier"]})
    if resp.status_code >= 300:
        raise RuntimeError(f"OpenAI refused the code ({resp.status_code}): {resp.text[:200]}")
    auth = _chatgpt_auth(resp.json(), {})
    if not auth.get("account_id"):
        raise RuntimeError("This OpenAI account has no ChatGPT plan attached")
    login.account = auth.get("account", "")
    login.provider_id = _save("chatgpt-device", {"auth": auth})


def _json(resp: httpx.Response) -> dict:
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


async def _poll_device(client: httpx.AsyncClient, url: str, form: dict, interval: float, lifetime: float) -> dict:
    """Asks an RFC 8628 token endpoint until the person approves the code (or it runs out)."""
    deadline = time.time() + lifetime
    while time.time() < deadline:
        await asyncio.sleep(interval)
        resp = await client.post(url, data=form)
        data = _json(resp)
        if resp.status_code < 300 and data.get("access_token"):
            return data
        err = data.get("error")
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            interval += 5
            continue
        if err in ("access_denied", "authorization_denied"):
            raise RuntimeError("The sign-in was declined.")
        if err == "expired_token":
            break
        raise RuntimeError(data.get("error_description") or err or f"The sign-in failed ({resp.status_code})")
    raise RuntimeError("The code expired before it was approved. Start the sign-in again.")


def _expiry(tokens: dict, field: str = "expires_in") -> float:
    """Epoch seconds: from a lifetime in seconds, an epoch in seconds or milliseconds, or the JWT's exp."""
    value = tokens.get(field)
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.0
    if number > 1e12:
        return number / 1000
    if number > 1e9:
        return number
    if number > 0:
        return time.time() + number
    exp = jwt_claims(str(tokens.get("access_token") or "")).get("exp")
    return float(exp) if isinstance(exp, (int, float)) and exp > 1e9 else time.time() + 3600


async def _xai(login: Login) -> None:
    async with httpx.AsyncClient(timeout=30, headers={"accept": "application/json", "user-agent": AFH_UA}) as client:
        resp = await client.post(f"{XAI_ISSUER}/device/code", data={"client_id": XAI_CLIENT_ID, "scope": XAI_SCOPE, "referrer": AFH_UA})
        if resp.status_code >= 300:
            raise RuntimeError(f"xAI refused the sign-in ({resp.status_code}): {resp.text[:200]}")
        dev = resp.json()
        login.url = dev.get("verification_uri_complete") or dev.get("verification_uri") or "https://accounts.x.ai/oauth2/device"
        login.user_code = dev.get("user_code", "")
        login.ready.set()
        tokens = await _poll_device(client, f"{XAI_ISSUER}/token", {"grant_type": DEVICE_GRANT, "client_id": XAI_CLIENT_ID, "device_code": dev["device_code"]},
                                    max(float(dev.get("interval") or 5), 1), float(dev.get("expires_in") or 900))
        if not tokens.get("refresh_token"):
            raise RuntimeError("xAI returned no refresh token. Try again.")
        login.account = jwt_claims(tokens.get("id_token") or "").get("email") or ""
        if not login.account:
            info = await client.get(f"{XAI_ISSUER}/userinfo", headers={"authorization": f"Bearer {tokens['access_token']}"})
            login.account = _json(info).get("email", "") if info.status_code < 300 else ""
    login.provider_id = _save("xai", {"auth": _xai_auth(tokens, {"account": login.account})})


def _xai_auth(tokens: dict, old: dict) -> dict:
    return {"type": "xai", "access": tokens.get("access_token") or old.get("access", ""), "refresh": tokens.get("refresh_token") or old.get("refresh", ""),
            "expires": _expiry(tokens), "account": old.get("account", "")}


def _minimax_error(data: dict, resp: httpx.Response) -> str:
    return (data.get("base_resp") or {}).get("status_msg") or data.get("error_description") or data.get("error") or resp.text[:200] or str(resp.status_code)


async def _minimax(login: Login) -> None:
    site = MINIMAX_ACCOUNTS[login.method]
    verifier, challenge = pkce()
    state = _b64url(secrets.token_bytes(16))
    async with httpx.AsyncClient(timeout=30, headers={"accept": "application/json", "user-agent": AFH_UA}) as client:
        resp = await client.post(f"{site}/oauth2/device/code", headers={"x-request-id": str(uuid.uuid4())}, data={
            "response_type": "code", "client_id": MINIMAX_CLIENT_ID, "scope": MINIMAX_SCOPE, "code_challenge": challenge, "code_challenge_method": "S256", "state": state})
        dev = _json(resp)
        if resp.status_code >= 300 or not dev.get("user_code"):
            raise RuntimeError(f"MiniMax refused the sign-in: {_minimax_error(dev, resp)}")
        if dev.get("state") != state:
            raise RuntimeError("The sign-in answer did not match this request. Try again.")
        login.url, login.user_code = dev.get("verification_uri") or "", dev["user_code"]
        login.ready.set()
        deadline = _expiry(dev, "expired_in") if dev.get("expired_in") else time.time() + 600
        interval = max(float(dev.get("interval") or 2000) / 1000, 2)
        while True:
            if time.time() >= deadline:
                raise RuntimeError("The code expired before it was approved. Start the sign-in again.")
            await asyncio.sleep(interval)
            poll = await client.post(f"{site}/oauth2/token", data={"grant_type": "urn:ietf:params:oauth:grant-type:user_code", "client_id": MINIMAX_CLIENT_ID,
                                                                   "user_code": dev["user_code"], "code_verifier": verifier})
            tokens = _json(poll)
            if poll.status_code >= 300 or tokens.get("status") == "error":
                raise RuntimeError(f"MiniMax sign-in failed: {_minimax_error(tokens, poll)}")
            if tokens.get("status") == "success":
                break
    if not tokens.get("access_token") or not tokens.get("refresh_token"):
        raise RuntimeError("MiniMax returned an incomplete sign-in. Try again.")
    login.account = "MiniMax account"
    login.provider_id = _save(login.method, {"auth": _minimax_auth(tokens, {"account": login.account, "token_url": f"{site}/oauth2/token"})})


def _minimax_auth(tokens: dict, old: dict) -> dict:
    return {"type": "minimax", "access": tokens.get("access_token") or old.get("access", ""), "refresh": tokens.get("refresh_token") or old.get("refresh", ""),
            "expires": _expiry(tokens, "expired_in"), "token_url": old.get("token_url", ""), "account": old.get("account", "")}


async def _poe(login: Login) -> None:
    verifier, challenge = pkce()
    state = _b64url(secrets.token_bytes(24))
    async with _Callback("/callback") as cb:
        redirect = f"http://127.0.0.1:{cb.port}/callback"
        login.url = f"{POE_ISSUER}/oauth/authorize?" + urlencode({"response_type": "code", "client_id": POE_CLIENT_ID, "redirect_uri": redirect, "scope": "apikey:create",
                                                                 "code_challenge": challenge, "code_challenge_method": "S256", "state": state})
        login.ready.set()
        query = await cb.result
    if query.get("error") and query.get("state") == state:
        raise RuntimeError(query.get("error_description") or query["error"])
    if query.get("state") != state or ("iss" in query and query["iss"] != POE_ISSUER):
        raise RuntimeError("The sign-in answer did not match this request. Try again.")
    if not query.get("code"):
        raise RuntimeError(query.get("error_description") or query.get("error") or "Poe returned no code")
    async with httpx.AsyncClient(timeout=30, headers={"accept": "application/json"}) as client:
        resp = await client.post("https://api.poe.com/token", data={"grant_type": "authorization_code", "client_id": POE_CLIENT_ID, "code": query["code"],
                                                                     "redirect_uri": redirect, "code_verifier": verifier})
    data = _json(resp)
    key = str(data.get("api_key") or "").strip()
    if resp.status_code >= 300 or not key:
        raise RuntimeError(f"Poe refused the code: {data.get('error_description') or data.get('error') or resp.status_code}")
    lifetime = data.get("api_key_expires_in")
    login.account = "Poe account"
    login.provider_id = _save("poe", {"api_key": key, "auth": {"type": "poe", "account": login.account,
                                                               "expires": time.time() + float(lifetime) if lifetime else 0}})


async def _digitalocean(login: Login) -> None:
    state = _b64url(secrets.token_bytes(24))
    redirect = f"http://localhost:{DIGITALOCEAN_PORT}/auth/callback"
    async with _Callback("/auth/callback", DIGITALOCEAN_PORT, post_path="/auth/token") as cb:
        login.url = "https://cloud.digitalocean.com/v1/oauth/authorize?" + urlencode({"response_type": "token", "client_id": DIGITALOCEAN_CLIENT_ID, "redirect_uri": redirect,
                                                                                    "scope": "genai:read inference:query", "state": state})
        login.ready.set()
        data = await cb.result
    if data.get("error"):
        raise RuntimeError(data.get("error_description") or data["error"])
    if data.get("state") != state:
        raise RuntimeError("The sign-in answer did not match this request. Try again.")
    if not data.get("access_token"):
        raise RuntimeError("DigitalOcean returned no token")
    login.account = "DigitalOcean account"
    login.provider_id = _save("digitalocean", {"api_key": data["access_token"], "auth": {
        "type": "digitalocean", "account": login.account, "expires": time.time() + (float(data.get("expires_in") or 0) or 30 * 86400)}})


async def import_chatgpt_web(creds: dict) -> dict:
    """Validate a ChatGPT web session (from Chrome or a paste) and save it as the chatgpt-chat
    provider. ``creds`` has a ``session_token`` (preferred, refreshable) and/or an ``access`` token,
    plus optional ``device_id``/``ua``. Returns {account, plan}."""
    from .providers.pow import DEFAULT_UA

    device_id = creds.get("device_id") or uuid.uuid4().hex
    ua = creds.get("ua") or DEFAULT_UA
    session_token = creds.get("session_token", "")
    async with httpx.AsyncClient(timeout=30) as client:
        if session_token:
            resp = await client.get(f"{CHATGPT_WEB_BASE}/api/auth/session",
                                    headers={"user-agent": ua, "accept": "*/*", "cookie": f"{CHATGPT_SESSION_COOKIE}={session_token}", "oai-device-id": device_id})
            if resp.status_code != 200:
                raise RuntimeError(f"ChatGPT did not accept that session ({resp.status_code}). Sign in to chatgpt.com again and re-copy the token.")
            data = resp.json() if resp.content else {}
            access = data.get("accessToken") or ""
            if len(access) < 20:
                raise RuntimeError("That session is not signed in to ChatGPT. Sign in at chatgpt.com, then copy the token again.")
            session_token = _fresh_session(data, session_token)
        else:
            access = creds.get("access", "")
            if len(access) < 20:
                raise RuntimeError("No session token or access token found.")
            resp = await client.get(f"{CHATGPT_WEB_BASE}/backend-api/me",
                                    headers={"authorization": f"Bearer {access}", "user-agent": ua, "oai-device-id": device_id, "oai-language": "en-US"})
            if resp.status_code != 200:
                raise RuntimeError(f"ChatGPT did not accept that access token ({resp.status_code}). Paste a fresh one.")
            data = {"user": resp.json() if resp.content else {}, "expires": creds.get("expires")}
    account = data.get("account") or {}
    account_id = account.get("id") if account.get("structure") == "workspace" and account.get("id") else ""
    user = data.get("user") or {}
    auth = {"type": "chatgpt-web", "session_token": session_token, "device_id": device_id, "ua": ua,
            "access": access, "expires": _chatgpt_web_expiry(data.get("expires")), "account_id": account_id,
            "account": user.get("email") or "", "plan": (account.get("planType") or (account.get("plan") or {}).get("type") or "") if isinstance(account, dict) else ""}
    _save("chatgpt-web", {"auth": auth})
    return {"account": auth["account"], "plan": auth.get("plan") or ""}


def gemini_cookie_header(cookies: dict) -> str:
    return "; ".join(f"{k}={v}" for k, v in (cookies or {}).items() if v)


def _wiz(text: str, key: str) -> str:
    found = re.search(r'"%s":\s*"(.*?)"' % key, text)
    return found.group(1) if found else ""


_GEMINI_DOMAINS = ("gemini.google.com", ".gemini.google.com", ".google.com", "google.com")


def _gemini_jar(saved) -> httpx.Cookies:
    """The saved cookies, each on its own domain, so a hop through accounts.google.com sends what the browser would."""
    jar = httpx.Cookies()
    rows = saved.items() if isinstance(saved, dict) else saved or []
    for row in rows:
        name, value, domain = (row[0], row[1], ".google.com") if len(row) == 2 else row[:3]
        if name and value:
            if domain.startswith("accounts.") or domain.startswith(".accounts."):
                domain = "accounts.google.com"
            jar.set(name, value, domain=domain if domain.startswith(".") or domain.count(".") > 1 else "." + domain, path="/")
    return jar


def _for_gemini(jar: httpx.Cookies) -> dict:
    """The cookies a request to gemini.google.com carries (its own ones win over the .google.com ones)."""
    out: dict = {}
    for c in sorted(jar.jar, key=lambda c: c.domain.lstrip(".") == "gemini.google.com"):
        if c.domain in _GEMINI_DOMAINS and c.value:
            out[c.name] = c.value
    return out


GEMINI_ACCOUNTS = 8  # Google keeps up to this many accounts signed in at once in one browser: /u/0 … /u/7


def gemini_path(index) -> str:
    """The address prefix of the Google account at that place in the browser's account list ("" for the first)."""
    try:
        n = int(index or 0)
    except (TypeError, ValueError):
        n = 0
    return f"/u/{n}" if 0 < n < GEMINI_ACCOUNTS else ""


def _gemini_values(resp: httpx.Response, index: int) -> dict | None:
    """The page's own request values when it is Gemini, signed in, for the account asked for; else None. A place in
    the list with no account sends Google back to the first one (or to a sign-in page): that doesn't count."""
    if resp.status_code != 200 or resp.url.host != "gemini.google.com":
        return None
    if index and not resp.url.path.startswith(f"/u/{index}/"):
        return None
    at, bl = _wiz(resp.text, "SNlM0e"), _wiz(resp.text, "cfb2h")
    if not at or not bl.startswith(("boq_assistant", "boq_gemini")):
        return None
    return {"access": at, "bl": bl, "fsid": _wiz(resp.text, "FdrFJe"), "lang": _wiz(resp.text, "TuX5cc") or "en",
            "account": _wiz(resp.text, "oPEP7c"), "authuser": index}


_gemini_transport: httpx.AsyncBaseTransport | None = None  # tests put a mock here


def _gemini_client(saved, ua: str) -> httpx.AsyncClient:
    from .dns_fallback import install as dns_fallback

    dns_fallback()  # some routers don't answer for gemini.google.com; Chrome gets past that with secure DNS
    headers = {"user-agent": ua, "accept": "text/html,application/xhtml+xml", "accept-language": "en-US,en;q=0.9"}
    return httpx.AsyncClient(timeout=30, follow_redirects=True, cookies=_gemini_jar(saved), headers=headers, transport=_gemini_transport)


def _gemini_kept(client: httpx.AsyncClient) -> dict:
    return {"jar": [[c.name, c.value, c.domain] for c in client.cookies.jar if c.value], "cookies": _for_gemini(client.cookies)}


async def _gemini_open(client: httpx.AsyncClient, index: int, rotate: bool) -> dict | None:
    """Open the account's Gemini page. When Gemini's own session (OSID) is missing or old, Gemini sends the request
    through accounts.google.com's passive sign-in, which hands out a fresh one: that hop is followed with each cookie
    on its own domain, and every cookie Google sets on the way is kept. When it still isn't signed in, the
    short-lived __Secure-1PSIDTS is rotated once, the way the browser does, and tried again."""
    for attempt in range(2):
        got = _gemini_values(await client.get(f"{GEMINI_WEB_BASE}{gemini_path(index)}/app"), index)
        if got or attempt or not rotate:
            return got
        rot = await client.post("https://accounts.google.com/RotateCookies", content='[000,"-0000000000000000000"]',
                                headers={"content-type": "application/json", "origin": "https://accounts.google.com"})
        if rot.status_code != 200:
            return None
    return None


GEMINI_SIGNED_OUT = ("Gemini didn't accept that Google sign-in. Open gemini.google.com in your browser, make sure you're "
                     "signed in, then connect Gemini (web) again in Settings → Models.")


async def _gemini_session(saved, ua: str, rotate: bool = True, index: int = 0) -> dict:
    """Open gemini.google.com (the Google account at ``index`` in the browser's list, /u/N) with the browser's Google
    cookies and read the page's own request values: SNlM0e (the "at" token every request carries), cfb2h (build
    label), FdrFJe (session id), the language and the address. Only a page that ends on gemini.google.com counts."""
    async with _gemini_client(saved, ua) as client:
        got = await _gemini_open(client, int(index or 0), rotate)
        if got:
            return _gemini_kept(client) | got
    raise RuntimeError(GEMINI_SIGNED_OUT if not index else
                       f"Gemini didn't accept Google account {index + 1} of this browser (/u/{index}). Check it is still signed in "
                       "at gemini.google.com, then sign it in again in Settings → Models.")


async def gemini_accounts(saved, ua: str) -> list[dict]:
    """Every Google account the browser is signed in to (/u/0 … /u/7) that opens Gemini, in the browser's order:
    [{…the session values, authuser, account}]. The first one is opened first (it renews Gemini's own session for
    all of them), the rest together. The same address twice is kept once."""
    async with _gemini_client(saved, ua) as client:
        first = await _gemini_open(client, 0, True)
        if not first:
            raise RuntimeError(GEMINI_SIGNED_OUT)

        async def one(n: int) -> dict | None:
            try:
                return await _gemini_open(client, n, False)
            except httpx.HTTPError:
                return None

        rest = await asyncio.gather(*(one(n) for n in range(1, GEMINI_ACCOUNTS)))
        kept = _gemini_kept(client)
    out, seen = [], set()
    for got in [first, *rest]:
        key = (got or {}).get("account", "").lower() or f"#{(got or {}).get('authuser')}"
        if got and key not in seen:
            seen.add(key)
            out.append(kept | got)
    return out


async def import_gemini_web(creds: dict, pick=None) -> dict:
    """Validate a Gemini web login (the browser's Google cookies, or a paste) and save it as the gemini-chat
    provider. ``creds`` has ``cookies`` ([[name, value, domain], …] or {name: value}) and an optional ``ua``.
    ``pick``: None for the browser's first Google account, "all" for every account it is signed in to, or a list of
    places in its account list (/u/N). Each Google account becomes its own account of the provider, so AFH moves to
    the next one when one runs out. The first one saved is put in use. Returns {account, accounts: [{index, account}]}."""
    from .providers.pow import DEFAULT_UA

    ua = creds.get("ua") or DEFAULT_UA
    if pick is None:
        found = [await _gemini_session(creds.get("cookies") or {}, ua)]
    else:
        found = await gemini_accounts(creds.get("cookies") or {}, ua)
        if pick != "all":
            want = {int(n) for n in pick}
            found = [g for g in found if g["authuser"] in want]
            if not found:
                raise RuntimeError("None of the chosen Google accounts opened Gemini. Check they are signed in at gemini.google.com.")
    token = _another.set(_another.get())
    try:
        for i, got in enumerate(found):
            _save("gemini-web", {"auth": {"type": "gemini-web", "ua": ua, "expires": time.time() + GEMINI_WEB_TTL, **got}})
            _another.set(True)  # the first one is put in use; the others wait their turn
    finally:
        _another.reset(token)
    return {"account": found[0].get("account") or "", "accounts": [{"index": g["authuser"], "account": g.get("account") or ""} for g in found]}


async def import_muse_web(creds: dict) -> dict:
    """Validate a muse.ai login (the browser's muse.ai cookies, or a paste) and save it as the muse-chat provider.
    ``creds`` has ``cookies`` ([[name, value, domain], …]) and an optional ``ua``. Checks that the account has a Muse
    (its VM) and that muse.ai hands out a connection to it; nothing is sent to Muse itself. Returns {account}."""
    import hashlib

    from . import muse_client

    jar = [list(c)[:3] for c in creds.get("cookies") or [] if isinstance(c, (list, tuple)) and len(c) >= 2]
    ua = creds.get("ua") or muse_client.UA
    async with muse_client.http_client(jar, ua) as client:
        try:
            vm = await muse_client.find_vm(client)
            await muse_client.gateway_token(client, vm)
        except muse_client.MuseError as exc:
            raise RuntimeError(str(exc)) from None
    tag = hashlib.sha256(vm["vmName"].encode()).hexdigest()[:12]  # the same Muse again renews it
    label = f"muse.ai · {tag[:6]}"
    _save("muse-web", {"auth": {"type": "muse-web", "cookies": jar, "ua": ua, "account": label, "account_id": tag}})
    return {"account": label}


def _fresh_session(data: dict, old: str) -> str:
    """/api/auth/session hands back the session cookie with a later expiry; keep that one, so the
    login lasts as long as it does in the browser."""
    new = data.get("sessionToken")
    return new if isinstance(new, str) and len(new) > 20 else old


def _chatgpt_auth(tokens: dict, old: dict) -> dict:
    claims = jwt_claims(tokens.get("id_token") or "") or jwt_claims(tokens.get("access_token") or "")
    info = claims.get("https://api.openai.com/auth") or {}
    return {
        "type": "chatgpt", "access": tokens.get("access_token") or old.get("access", ""), "refresh": tokens.get("refresh_token") or old.get("refresh", ""),
        "id_token": tokens.get("id_token") or old.get("id_token", ""), "expires": time.time() + int(tokens.get("expires_in") or 3600),
        "account_id": info.get("chatgpt_account_id") or old.get("account_id", ""), "plan": info.get("chatgpt_plan_type") or old.get("plan", ""),
        "account": claims.get("email") or old.get("account", ""),
    }


async def _copilot(login: Login) -> None:
    async with httpx.AsyncClient(timeout=30, headers={"accept": "application/json"}) as client:
        resp = await client.post("https://github.com/login/device/code", json={"client_id": COPILOT_CLIENT_ID, "scope": "read:user"})
        if resp.status_code >= 300:
            raise RuntimeError(f"GitHub refused the sign-in ({resp.status_code})")
        dev = resp.json()
        login.url = dev.get("verification_uri") or "https://github.com/login/device"
        login.user_code = dev.get("user_code", "")
        login.ready.set()
        interval = int(dev.get("interval") or 5)
        while True:
            await asyncio.sleep(interval)
            r = await client.post("https://github.com/login/oauth/access_token", json={
                "client_id": COPILOT_CLIENT_ID, "device_code": dev["device_code"], "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
            data = r.json() if r.content else {}
            if data.get("access_token"):
                gh = data["access_token"]
                break
            err = data.get("error")
            if err == "slow_down":
                interval += 5
            elif err != "authorization_pending":
                raise RuntimeError(data.get("error_description") or err or "GitHub sign-in failed")
        user = await client.get("https://api.github.com/user", headers={"authorization": f"token {gh}"})
        login.account = (user.json() or {}).get("login", "") if user.status_code < 300 else ""
    auth = {"type": "copilot", "github": gh, "account": login.account}
    auth = await _copilot_token(auth)  # fails here (not on the first message) when the account has no Copilot
    login.provider_id = _save("copilot", {"auth": auth})


async def _copilot_token(auth: dict) -> dict:
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get("https://api.github.com/copilot_internal/v2/token", headers={"authorization": f"token {auth['github']}", "accept": "application/json", **COPILOT_HEADERS})
    if resp.status_code == 401:
        raise RuntimeError("GitHub sign-in expired. Sign in to Copilot again in Settings → Models.")
    if resp.status_code >= 300:
        raise RuntimeError(f"No Copilot access for this GitHub account ({resp.status_code}): {resp.text[:200]}")
    data = resp.json()
    return auth | {"access": data.get("token", ""), "expires": float(data.get("expires_at") or time.time() + 1500),
                   "api": ((data.get("endpoints") or {}).get("api") or COPILOT_BASE).rstrip("/")}


async def _antigravity(login: Login) -> None:
    verifier, challenge = pkce()
    state = _b64url(secrets.token_bytes(24))
    redirect = f"http://localhost:{ANTIGRAVITY_PORT}/oauth-callback"
    async with _Callback("/oauth-callback", ANTIGRAVITY_PORT) as cb:
        login.url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": ANTIGRAVITY_CLIENT_ID, "response_type": "code", "redirect_uri": redirect, "scope": " ".join(ANTIGRAVITY_SCOPES),
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state, "access_type": "offline", "prompt": "select_account consent",
        })
        login.ready.set()
        query = await cb.result
    if query.get("state") != state:
        raise RuntimeError("The sign-in answer did not match this request. Try again.")
    if not query.get("code"):
        raise RuntimeError(query.get("error_description") or query.get("error") or "Google returned no code")
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(GOOGLE_TOKEN, data={"client_id": ANTIGRAVITY_CLIENT_ID, "client_secret": ANTIGRAVITY_CLIENT_SECRET, "code": query["code"],
                                                     "grant_type": "authorization_code", "redirect_uri": redirect, "code_verifier": verifier})
        if resp.status_code >= 300:
            raise RuntimeError(f"Google refused the code ({resp.status_code}): {resp.text[:200]}")
        tokens = resp.json()
        if not tokens.get("refresh_token"):
            raise RuntimeError("Google returned no refresh token. Try again.")
        access = tokens["access_token"]
        info = await client.get("https://www.googleapis.com/oauth2/v1/userinfo?alt=json", headers={"authorization": f"Bearer {access}"})
        login.account = (info.json() or {}).get("email", "") if info.status_code < 300 else ""
        project = await _antigravity_project(client, access)
    auth = {"type": "antigravity", "access": access, "refresh": tokens["refresh_token"], "expires": time.time() + int(tokens.get("expires_in") or 3600),
            "account": login.account, "project": project}
    login.provider_id = _save("antigravity", {"auth": auth})


async def _antigravity_project(client: httpx.AsyncClient, access: str) -> str:
    """The Cloud Code project the account's quota lives in: from loadCodeAssist, or made by onboardUser
    for an account that never opened Antigravity."""
    h = {"authorization": f"Bearer {access}", "content-type": "application/json", "user-agent": ANTIGRAVITY_UA}
    resp = await client.post(f"{ANTIGRAVITY_BASE}/v1internal:loadCodeAssist", headers=h, json={"metadata": {"ideType": "ANTIGRAVITY"}})
    if resp.status_code == 403:
        raise RuntimeError(f"Google refused Antigravity for this account: {_google_error(resp)}")
    data = resp.json() if resp.status_code < 300 else {}
    project = _project_id(data.get("cloudaicompanionProject"))
    if project:
        return project
    tiers = data.get("allowedTiers") or []
    tier = (next((t.get("id") for t in tiers if t.get("isDefault") and t.get("id")), None) or (tiers[0].get("id") if tiers else None)
            or (data.get("currentTier") or {}).get("id") or "free-tier")
    body = {"tier_id": tier, "metadata": {"ide_type": "ANTIGRAVITY", "ide_version": ANTIGRAVITY_VERSION, "ide_name": "antigravity"}}
    for _ in range(10):
        r = await client.post(f"{ANTIGRAVITY_BASE}/v1internal:onboardUser", headers=h, json=body)
        if r.status_code >= 300:
            raise RuntimeError(f"Google could not set up Antigravity for this account: {_google_error(r)}")
        payload = r.json()
        if payload.get("done"):
            project = _project_id((payload.get("response") or {}).get("cloudaicompanionProject"))
            if project:
                return project
            break
        await asyncio.sleep(3)
    raise RuntimeError("Google did not finish setting up Antigravity for this account. Open Antigravity once, then sign in again.")


def _project_id(value: Any) -> str:
    pid = value.get("id") if isinstance(value, dict) else value
    return pid.strip() if isinstance(pid, str) else ""


def _google_error(resp: httpx.Response) -> str:
    try:
        return (resp.json().get("error") or {}).get("message") or resp.text[:200]
    except ValueError:
        return resp.text[:200] or str(resp.status_code)


# ---- using the credentials -------------------------------------------------------------------

_locks: dict[str, asyncio.Lock] = {}


def _chatgpt_web_expiry(expires: Any) -> float:
    """Epoch seconds for the access token; the session reply gives an ISO date, else assume ~9 days."""
    if isinstance(expires, str) and expires:
        try:
            return datetime.fromisoformat(expires.replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    return time.time() + 9 * 86400


async def _refresh(config: ProviderConfig) -> dict:
    auth = config.auth
    if auth.get("type") == "gemini-web":
        got = await _gemini_session(auth.get("jar") or auth.get("cookies") or {}, auth.get("ua") or "", index=int(auth.get("authuser") or 0))
        return auth | got | {"account": got.get("account") or auth.get("account", ""), "expires": time.time() + GEMINI_WEB_TTL}
    if auth.get("type") == "chatgpt-web":
        base = (config.base_url or CHATGPT_WEB_BASE).split("/backend-api")[0]
        headers = {"user-agent": auth.get("ua") or "", "accept": "*/*",
                   "cookie": f"{CHATGPT_SESSION_COOKIE}={auth.get('session_token', '')}", "oai-device-id": auth.get("device_id", "")}
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(f"{base}/api/auth/session", headers=headers)
        if resp.status_code != 200:
            raise RuntimeError("ChatGPT session expired. Import your ChatGPT login from Chrome again in Settings → Models.")
        data = resp.json() if resp.content else {}
        access = data.get("accessToken") or ""
        if len(access) < 20:
            raise RuntimeError("ChatGPT session expired. Import your ChatGPT login from Chrome again in Settings → Models.")
        account = data.get("account") or {}
        account_id = account.get("id") if account.get("structure") == "workspace" and account.get("id") else auth.get("account_id", "")
        return auth | {"access": access, "expires": _chatgpt_web_expiry(data.get("expires")),
                       "session_token": _fresh_session(data, auth.get("session_token", "")),
                       "account_id": account_id or "", "account": (data.get("user") or {}).get("email") or auth.get("account", "")}
    if auth.get("type") == "chatgpt-plan":
        async with httpx.AsyncClient(timeout=30, headers={"user-agent": AFH_UA}) as client:
            resp = await client.post(PLAN_TOKEN, data={"grant_type": "refresh_token", "client_id": auth.get("client_id", ""),
                                                       "refresh_token": auth.get("refresh", ""), "resource": PLAN_RESOURCE})
        data = _json(resp)
        if resp.status_code >= 300 or not data.get("access_token"):
            if resp.status_code >= 500 or resp.status_code == 429:
                raise RuntimeError("OpenAI's sign-in is busy. Try again in a minute.")  # transient: the sign-in stays
            raise RuntimeError("Your ChatGPT plan sign-in ended (signed out, or AFH was disconnected on chatgpt.com). Sign in again in Settings → Models.")
        return _plan_auth(data, auth, auth.get("client_id", ""))
    if auth.get("type") == "chatgpt":
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(CHATGPT_TOKEN, json={"client_id": CHATGPT_CLIENT_ID, "grant_type": "refresh_token",
                                                          "refresh_token": auth.get("refresh", ""), "scope": "openid profile email"})
        if resp.status_code >= 300:
            raise RuntimeError("ChatGPT sign-in expired. Sign in again in Settings → Models.")
        return _chatgpt_auth(resp.json(), auth)
    if auth.get("type") == "xai":
        async with httpx.AsyncClient(timeout=30, headers={"accept": "application/json", "user-agent": AFH_UA}) as client:
            resp = await client.post(f"{XAI_ISSUER}/token", data={"grant_type": "refresh_token", "refresh_token": auth.get("refresh", ""), "client_id": XAI_CLIENT_ID})
        if resp.status_code >= 300:
            raise RuntimeError("xAI sign-in expired. Sign in again in Settings → Models.")
        return _xai_auth(resp.json(), auth)
    if auth.get("type") == "minimax":
        if not auth.get("token_url", "").startswith(tuple(MINIMAX_ACCOUNTS.values())):  # the refresh token only goes back where it came from
            raise RuntimeError("MiniMax sign-in expired. Sign in again in Settings → Models.")
        async with httpx.AsyncClient(timeout=30, headers={"accept": "application/json", "user-agent": AFH_UA}) as client:
            resp = await client.post(auth["token_url"], data={"grant_type": "refresh_token", "client_id": MINIMAX_CLIENT_ID, "refresh_token": auth.get("refresh", "")})
        data = _json(resp)
        if resp.status_code >= 300 or data.get("status") not in (None, "success") or not data.get("access_token"):
            raise RuntimeError("MiniMax sign-in expired. Sign in again in Settings → Models.")
        return _minimax_auth(data, auth)
    if auth.get("type") == "antigravity":
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(GOOGLE_TOKEN, data={"client_id": ANTIGRAVITY_CLIENT_ID, "client_secret": ANTIGRAVITY_CLIENT_SECRET,
                                                         "grant_type": "refresh_token", "refresh_token": auth.get("refresh", "")})
        if resp.status_code >= 300:
            raise RuntimeError("Antigravity sign-in expired. Sign in again in Settings → Models.")
        data = resp.json()
        return auth | {"access": data.get("access_token", ""), "expires": time.time() + int(data.get("expires_in") or 3600),
                       "refresh": data.get("refresh_token") or auth.get("refresh", "")}
    return await _copilot_token(auth)


SIGNED_IN = ("chatgpt-plan", "chatgpt", "copilot", "antigravity", "chatgpt-web", "gemini-web", "xai", "minimax", "claude-code", "antigravity-app")


def outdated_client(config: ProviderConfig, status: int, body: str) -> bool:
    """Grok's endpoint answers 426 "update to version X or later" when it wants a newer Grok CLI:
    remember that version and say so, so the caller retries once."""
    import re

    auth = config.auth or {}
    if status != 426 or auth.get("type") != "xai":
        return False
    found = re.search(r"version\s+v?(\d+(?:\.\d+){1,3})", body or "")
    if not found or found.group(1) == (auth.get("client_version") or GROK_CLI_VERSION):
        return False
    config.auth = auth | {"client_version": found.group(1)}
    provcfg.save_creds(config.id, config.account_id, {"auth": config.auth})
    return True


# Google answers this once it has turned Antigravity off for an account. A second strike can make it permanent,
# so from that moment AFH sends nothing more on that account: no retries, no background turns, no refreshes.
SUSPENDED = re.compile(r"disabled in this account for violation of Terms of Service|submit an appeal to continue", re.I)
BLOCKED_TEXT = ("Google turned Antigravity off for this account, so AFH stopped using it (another try could make it permanent). "
                "Appeal on Google's form if you want it back, then remove this account and sign in again. "
                "For Rafiq and background work, use the ChatGPT plan (official sign-in) or a free model instead.")


def suspended(text: str) -> bool:
    return bool(SUSPENDED.search(text or ""))


def block(config: ProviderConfig, why: str) -> None:
    """Never call this account again until it is signed in afresh."""
    config.auth = (config.auth or {}) | {"blocked": int(time.time()), "blocked_why": (why or "")[:300]}
    try:
        provcfg.save_creds(config.id, config.account_id, {"auth": config.auth})
    except Exception:
        log.exception("could not mark %s as blocked", config.id)


def signed_in(config: ProviderConfig) -> bool:
    return (config.auth or {}).get("type") in SIGNED_IN


async def prepare(config: ProviderConfig, req: ChatRequest | None = None, force: bool = False) -> tuple[str, dict[str, str]]:
    """Base URL and auth headers for one request; refreshes an expiring token first (and saves it).
    ``force`` refreshes anyway: the server just said 401 to a token we thought was fine."""
    auth = config.auth or {}
    kind = auth.get("type")
    if kind in KEY_LOGINS and float(auth.get("expires") or 0) and float(auth["expires"]) < time.time():
        raise RuntimeError(f"Your {KEY_LOGINS[kind]} sign-in expired. Sign in again in Settings → Models.")
    if kind not in SIGNED_IN:
        return config.base_url, {}
    if auth.get("blocked"):
        raise RuntimeError(BLOCKED_TEXT)
    lock =_locks.setdefault(f"{config.id}#{config.account_id}", asyncio.Lock())
    async with lock:
        if force or not auth.get("access") or float(auth.get("expires") or 0) < time.time() + 120:
            fresh = await _refresh(config)
            config.auth = fresh
            provcfg.save_creds(config.id, config.account_id, {"auth": fresh})
            auth = fresh
    if kind == "gemini-web":
        base = GEMINI_WEB_BASE + gemini_path(auth.get("authuser"))  # /u/N: the Google account's place in the browser
        return base, {"cookie": gemini_cookie_header(auth.get("cookies") or {}), "user-agent": auth.get("ua", ""),
                      "origin": GEMINI_WEB_BASE, "referer": f"{base}/", "x-same-domain": "1"}
    if kind == "chatgpt-web":
        base = (config.base_url or CHATGPT_WEB_BASE).split("/backend-api")[0]
        h = {"authorization": f"Bearer {auth['access']}", "oai-device-id": auth.get("device_id", ""), "user-agent": auth.get("ua", ""),
             "oai-language": "en-US", "origin": base, "referer": f"{base}/"}
        if auth.get("account_id"):
            h["chatgpt-account-id"] = auth["account_id"]
        return base, h
    if kind == "chatgpt-plan":
        return config.base_url or PLAN_RESOURCE, {"authorization": f"Bearer {auth['access']}"}
    if kind == "chatgpt":
        return config.base_url or CHATGPT_BASE, {"authorization": f"Bearer {auth['access']}", "chatgpt-account-id": auth.get("account_id", ""),
                                                 "OpenAI-Beta": "responses=experimental", "originator": "codex_cli_rs"}
    if kind == "antigravity":
        return config.base_url or ANTIGRAVITY_BASE, {"authorization": f"Bearer {auth['access']}", "user-agent": ANTIGRAVITY_UA}
    if kind == "xai":
        return XAI_BASE, {"authorization": f"Bearer {auth['access']}", "x-grok-client-version": auth.get("client_version") or GROK_CLI_VERSION,
                          "x-grok-req-id": str(uuid.uuid4())}
    if kind == "minimax":  # Bearer on MiniMax's Anthropic-style endpoint, in place of x-api-key
        return config.base_url, {"authorization": f"Bearer {auth['access']}"}
    h = {"authorization": f"Bearer {auth['access']}", "Openai-Intent": "conversation-edits", **COPILOT_HEADERS}
    if req is not None:
        last = req.messages[-1] if req.messages else None
        h["X-Initiator"] = "user" if last is not None and last.role == "user" else "agent"  # agent turns don't use premium requests
        if any(m.images for m in req.messages):
            h["Copilot-Vision-Request"] = "true"
    return auth.get("api") or COPILOT_BASE, h
