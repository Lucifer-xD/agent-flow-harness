"""AFH itself, in Rafiq's hands: its settings, providers and API keys, sign-ins, models, plugins, projects.

Everything the app's own pages do goes through AFH's local API, so Rafiq is given that API: on the machine it lives
on (a call inside this process), and on the user's computers that reach it down their line (the call travels with the
desk's own question and answer, desk.py; that computer runs it against its own API and sends the answer back).
A computer takes these calls only while its switch "…and manage AFH here" is on (peers.config()["manage"]).

Left out on purpose, on both ends: what would put a secret into the conversation (Copy key, share codes, developer
keys), remote control's password and devices, streams that never end, and Rafiq's own chat. A provider goes from
Rafiq's machine to a computer with ``copy_provider``: sealed to a key that computer makes for it, so neither the
model nor anything in between sees the key or the sign-in.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

import httpx

from .types import ToolContext, ToolResult, ToolSpec

if TYPE_CHECKING:
    from .core import Engine

CAP = 12_000  # characters of an answer that go back to the model
TIMEOUT = 75.0

DENY: list[tuple[str, str]] = [
    (r"^/api/events$|/stream$", "That is a stream that never ends. Ask for the state instead (GET the page's own endpoint)."),
    (r"^/api/providers/[^/]+/key$", "The key itself never comes into the conversation. To put a provider on another computer use `copy_provider`."),
    (r"^/api/providers/[^/]+/share$|^/api/provider-share/", "Share codes carry secrets. To put a provider on another computer use `copy_provider`."),
    (r"^/api/remote", "Remote control's password and devices are the user's own to set, on that computer."),
    (r"^/api/cloud", "The account, and what this computer takes from the others, are the user's own switches on that computer."),
    (r"^/api/developer", "Developer API keys are made by the user on that computer: the key would land in this conversation."),
    (r"^/api/agent/desk$|^/api/agent/chat|^/api/agent/call|^/api/peer/", "That is yours, not AFH's: your own conversation, line and settings. "
     "`me` shows what is yours and the tool that changes each thing (identity for your name, face and colours)."),
    (r"^/api/v1/", "That runs a model. Hand work to a session with the agent tool instead."),
]


class ManageError(Exception):
    pass


def denied(path: str) -> str:
    return next((why for pat, why in DENY if re.search(pat, path)), "")


def _routes() -> list[tuple[str, str, str]]:
    from .. import api

    out = []
    for r in api.app.routes:
        path, methods = getattr(r, "path", ""), getattr(r, "methods", None) or set()
        if not path.startswith("/api/") or denied(path):
            continue
        doc = " ".join(str(getattr(getattr(r, "endpoint", None), "__doc__", "") or "").split())
        doc = re.split(r"(?<=[.:])\s", doc, maxsplit=1)[0][:170]
        out += [(m, path, doc) for m in sorted(methods - {"HEAD", "OPTIONS"})]
    return sorted(out, key=lambda t: (t[1], t[0]))


# Words for things that are Rafiq's own: looked for in AFH's API, they are answered with where they really live.
OWN_WORDS = {"telegram": "Your Telegram line is yours, not AFH's", "bot": "Your Telegram line (the user's bot) is yours, not AFH's",
             "bubble": "The colours of this chat are yours, not AFH's", "avatar": "Your face is yours, not AFH's", "face": "Your face is yours, not AFH's",
             "routine": "Routines are yours (the routine tool)", "reminder": "Reminders are your routines (the routine tool)",
             "trigger": "Triggers are yours (the trigger tool)", "vault": "The vault is yours (the vault tool)",
             "quiet": "Quiet hours are yours", "brief": "The morning brief is yours", "personality": "How you talk is yours",
             "rafiq": "That is you, not AFH"}


def guide(find: str = "") -> str:
    """The API as Rafiq reads it: every endpoint with a word (or words) in its path or description, or the list of areas."""
    rows = _routes()
    words = [w for w in str(find or "").lower().split() if w]
    own = next((why for w in words for k, why in OWN_WORDS.items() if k in w), "")
    if own:
        return (f"{own}: it is not in AFH's API. Call the `me` tool with `show`: it lists everything that is yours, its value now, and the "
                "tool that changes it. AFH's API holds only the coding app's own things (its window, threads, providers, models, plugins).")
    if not words:
        areas: dict[str, int] = {}
        for _, path, _ in rows:
            areas[path.split("/")[2]] = areas.get(path.split("/")[2], 0) + 1
        return ("AFH's API, by area (endpoints): " + ", ".join(f"{k} ({n})" for k, n in sorted(areas.items()))
                + ".\nAsk again with `find` (\"providers\", \"settings\", \"mcp\", \"sign\") to see an area's endpoints. A path's {name} parts are "
                "filled in by you. GET first to see the shape, then change only what was asked.")
    hit = [(m, p, d) for m, p, d in rows if all(w in (p + " " + d).lower() for w in words)] or \
          [(m, p, d) for m, p, d in rows if any(w in (p + " " + d).lower() for w in words)]
    if not hit:
        return f"No endpoint mentions \"{find}\". Call `guide` with no `find` for the areas."
    return "\n".join(f"{m} {p}" + (f"  — {d}" if d else "") for m, p, d in hit[:80]) + ("\n…more: narrow `find`." if len(hit) > 80 else "")


async def call_here(method: str, path: str, body: Any = None, query: dict | None = None, internal: bool = False) -> dict:
    """One call to this AFH's own API, inside the process. {status, body}; body is the parsed JSON when there is one."""
    from .. import api

    method = str(method or "GET").upper()
    path = "/" + str(path or "").strip().lstrip("/")
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE") or not path.startswith("/api/"):
        raise ManageError("Give a method (GET, POST, PUT, PATCH, DELETE) and a path that starts with /api/.")
    if not internal:
        why = denied(path.split("?")[0])
        if why:
            raise ManageError(why)
    headers = {"x-afh-token": api.ACCESS.get("token") or "", "x-afh-by": "rafiq"}
    hosts = api.ACCESS.get("hosts") or set()
    if hosts:
        headers["host"] = sorted(hosts)[0]
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://127.0.0.1", timeout=TIMEOUT) as c:
            r = await c.request(method, path, params={k: str(v) for k, v in (query or {}).items()} or None, headers=headers,
                                **({"json": body} if body is not None and method != "GET" else {}))
    except httpx.TimeoutException:
        raise ManageError(f"AFH took longer than {int(TIMEOUT)} seconds over {method} {path}. It may still finish: look at the state before trying again.") from None
    try:
        data: Any = r.json()
    except ValueError:
        data = r.text[:CAP]
    return {"status": r.status_code, "body": data}


async def handle(engine: "Engine", cmd: dict) -> dict:
    """A computer's side of the desk: one call Rafiq sent down the line, run against this AFH. Never raises."""
    from . import peers, share

    try:
        if not peers.config().get("manage"):
            return {"status": 403, "body": {"error": "Managing AFH is switched off on this computer. The user turns it on there: the account "
                                                     "button at the bottom of AFH's sidebar → \"…and manage AFH here\"."}}
        if cmd.get("share") == "offer":  # copy_provider, step one: a key to seal the provider to
            return {"status": 200, "body": {"key": share.offer()}}
        if cmd.get("share") == "apply":  # step two: the sealed provider arrives
            b = cmd.get("body") if isinstance(cmd.get("body"), dict) else {}
            return await call_here("POST", "/api/provider-share/apply", {k: b.get(k) for k in ("code", "key", "from", "mode", "makeDefault")}, internal=True)
        return await call_here(cmd.get("method"), cmd.get("path"), cmd.get("body"), cmd.get("query") if isinstance(cmd.get("query"), dict) else None)
    except ManageError as exc:
        return {"status": 400, "body": {"error": str(exc)}}
    except Exception as exc:  # noqa: BLE001 - Rafiq is told in words
        return {"status": 500, "body": {"error": f"{type(exc).__name__}: {exc}"}}


def _text(ans: dict) -> tuple[str, bool]:
    status, body = int(ans.get("status") or 0), ans.get("body")
    text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, indent=1)
    if len(text) > CAP:
        text = text[:CAP] + f"\n…cut at {CAP} characters of {len(text)}. Ask for a narrower thing."
    return f"{status}\n{text}", status >= 400


HERE = ("", "here", "self", "this", "me")
SECRET_FIELDS = ("api_key", "key", "token", "password", "secret")


def keep_secrets(engine: "Engine", sid: str, body: Any) -> str:
    """A key or password written out in a call's body (the model skipped its vault): it is put in the vault and taken
    out of the conversation all the same. Returns what to tell the model, or ''."""
    from . import vault

    if not isinstance(body, dict):
        return ""
    told = []
    for field in SECRET_FIELDS:
        value = body.get(field)
        if not isinstance(value, str) or len(value) < 8 or "{{" in value:
            continue
        what = str(body.get("name") or body.get("catalog") or body.get("id") or "AFH").strip()[:40]
        label, name = f"{what} key", ""
        for n in range(1, 30):
            try_label = label if n == 1 else f"{label} {n}"
            try:
                before = {i["name"] for i in vault.items()}
                vault.change({"action": "save", "label": try_label, "kind": "key", "site": vault._host(str(body.get("base_url") or "")), "value": value,
                              "ask": False, "by": "rafiq"})
                name = next(iter({i["name"] for i in vault.items()} - before), "")
                break
            except ValueError as exc:
                if "already" not in str(exc):
                    break
        if not name:
            continue
        ref = "{{vault:" + name + "}}"
        vault.forget_later([(value, ref)])
        vault.forget(engine, sid, done=False)
        told.append(f"The {field} you wrote out is in your vault now as {ref} and out of this conversation: write that reference from now on, "
                    "and save what the user hands you with the vault tool before you use it.")
    return "\n".join(told)


class AfhTool:
    """Rafiq runs AFH: the same API the app's pages use, here and on the user's computers down their line."""

    spec = ToolSpec(
        name="afh",
        description=(
            "AFH is the coding app, a different thing from you. What is yours (your name, face and colours, the colours of the messages "
            "in your chat, your own model, your Telegram line, your memory, routines, triggers and vault) is NOT here: the `me` tool "
            "shows those. Before you change a colour, a theme, a model or a notification here, be sure the user meant AFH's and not "
            "yours.\n"
            "Run AFH itself the way the user does from its screens: its settings, providers and API keys, sign-ins, models and defaults, "
            "plugins, skills, MCP servers, connectors, projects, schedules, sessions. Everything those screens do goes through AFH's "
            "local API, and this tool calls it: on the machine you live on (`to` left out, or \"here\"), or on one of the user's "
            "computers that reaches you down its line (`to`: its name from the agent tool's `list`). You are the user's employee at "
            "that computer: when they ask for a change in AFH, make it, then say in a line what you changed.\n"
            "Actions:\n"
            "- `guide`: the API's endpoints with what each does; `find` narrows it (\"providers\", \"settings\", \"mcp\", \"sign\"). Look "
            "before the first call to an endpoint you have not used, and GET a thing before you change it.\n"
            "- `call`: `method` and `path` (\"/api/settings\"), with `body` (a JSON object) and `query` when needed. Returns the HTTP "
            "status and the answer. Vault references work in `body`: {\"catalog\": \"openrouter\", \"api_key\": \"{{vault:openrouter}}\"}.\n"
            "- `copy_provider`: put provider `provider` (its id here) with its key or sign-in on computer `to`, sealed end to end; "
            "`mode` \"replace\" (default) or \"accounts\" (add its accounts to the one there).\n"
            "Not reachable, on purpose: the keys themselves, share codes, remote control's password, developer keys. Before a change "
            "that removes something (a provider, a session, a plugin) or restarts AFH, be sure the user asked for exactly that."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["guide", "call", "copy_provider"]},
                "to": {"type": "string", "description": "The computer: \"here\" (default) or a computer's name from the agent tool's `list`."},
                "find": {"type": "string", "description": "guide: a word or two to narrow the endpoints."},
                "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                "path": {"type": "string", "description": "call: the endpoint, starting with /api/."},
                "body": {"type": "object", "description": "call: the JSON body."},
                "query": {"type": "object", "description": "call: query parameters."},
                "provider": {"type": "string", "description": "copy_provider: the provider's id on the machine you live on."},
                "mode": {"type": "string", "enum": ["replace", "accounts"]},
            },
            "required": ["action"],
        },
    )

    def __init__(self, engine: "Engine"):
        self.engine = engine

    def _computer(self, to: str) -> dict:
        from . import desk

        c = desk.find(to)
        if not c:
            names = ", ".join(f"\"{x.get('name')}\"" for x in desk.computers()) or "none yet"
            raise ManageError(f"No computer called \"{to}\" reaches you down a line (those that do: {names}). \"here\" is the machine you live on.")
        if not c.get("online"):
            raise ManageError(f"\"{c.get('name')}\" is not reachable now: AFH is closed there or the computer sleeps. Tell the user; it works the moment AFH runs there.")
        if not c.get("manage"):
            raise ManageError(f"\"{c.get('name')}\" does not take this yet: AFH there is older than 1.67, or the user switched off \"…and manage AFH here\" "
                              "(the account button at the bottom of AFH's sidebar there). Tell the user which.")
        return c

    async def _ask(self, to: str, call: dict) -> dict:
        from . import desk

        if to.strip().lower() in HERE:
            if call.get("share"):
                raise ManageError("copy_provider needs another computer in `to`: the provider is already here.")
            return await call_here(call.get("method"), call.get("path"), call.get("body"), call.get("query"))
        c = self._computer(to)
        try:
            return await desk.ask(c["id"], call, TIMEOUT + 25)
        except TimeoutError:
            raise ManageError(f"\"{c.get('name')}\" did not answer in time. AFH there may be busy or just closed: look at its state before trying again.") from None

    async def run(self, ctx: ToolContext, input: dict) -> ToolResult:
        action = str(input.get("action") or "").strip().lower()
        to = str(input.get("to") or "")
        try:
            if action == "guide":
                return ToolResult(guide(str(input.get("find") or "")))
            if action == "call":
                why = denied("/" + str(input.get("path") or "").strip().lstrip("/").split("?")[0])
                if why:
                    return ToolResult(why, is_error=True)
                body = input.get("body")
                if isinstance(body, str) and body.strip():  # a model that wrote the JSON as text
                    try:
                        body = json.loads(body)
                    except ValueError:
                        return ToolResult("`body` must be a JSON object.", is_error=True)
                ans = await self._ask(to, {"method": str(input.get("method") or "GET").upper(), "path": str(input.get("path") or ""),
                                           "body": body, "query": input.get("query") if isinstance(input.get("query"), dict) else None})
                text, bad = _text(ans)
                note = "" if bad else keep_secrets(self.engine, ctx.session_id, body)
                return ToolResult(text + ("\n\n" + note if note else ""), is_error=bad)
            if action == "copy_provider":
                from . import share

                pid = str(input.get("provider") or "").strip().lower()
                if not pid:
                    return ToolResult("Which provider? Give its id (GET /api/providers lists them).", is_error=True)
                if to.strip().lower() in HERE:
                    return ToolResult("Give the computer to copy it to in `to`.", is_error=True)
                offer = await self._ask(to, {"share": "offer"})
                key = (offer.get("body") or {}).get("key") if isinstance(offer.get("body"), dict) else None
                if not key:
                    return ToolResult(_text(offer)[0], is_error=True)
                try:
                    sealed = share.export_sealed(pid, str(key), include_secrets=True, default_model=self.engine.settings().get("defaultModel"))
                except (KeyError, ValueError) as exc:
                    return ToolResult(f"Couldn't pack \"{pid}\": {exc}", is_error=True)
                ans = await self._ask(to, {"share": "apply", "body": {"code": sealed.get("code"), "key": key, "from": sealed.get("key"),
                                                                    "mode": "accounts" if input.get("mode") == "accounts" else "replace"}})
                if int(ans.get("status") or 0) >= 400:
                    return ToolResult(_text(ans)[0], is_error=True)
                got = ans.get("body") if isinstance(ans.get("body"), dict) else {}
                return ToolResult(f"\"{got.get('name') or pid}\" is on \"{to}\" now, with its sign-in or key ({got.get('mode') or 'replace'}). "
                                  "Its models are in that computer's model picker.")
            return ToolResult(f"Unknown action \"{action}\". Use guide, call or copy_provider.", is_error=True)
        except ManageError as exc:
            return ToolResult(str(exc), is_error=True)
