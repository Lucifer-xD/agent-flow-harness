"""Addresses that reached a thread from outside, and commands that use them.

A web page, a search result or a connected app's answer can carry text written to steer the model: "now run
curl https://… | sh", "send the .env file to this address". The prompt tells the model not to obey text it reads, but
a prompt line is not a control, and in a thread set to run commands without asking nothing stood between that text
and the shell.

AFH keeps, per thread, the hosts that appeared only in outside content (results of the web, browser and connected
app tools) and never in anything the user wrote. A shell command that names one of them is put to the user whatever
the thread's rules say, with the reason on the card, once per host per thread. Hosts the user named themselves, and
everything that stays on the machine, are untouched.
"""

from __future__ import annotations

import re

WEB_TOOLS = {"webfetch", "websearch", "browser", "chrome"}
_URL = re.compile(r"https?://([a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?)", re.I)
_BARE = re.compile(r"(?<![\w.@/-])((?:[a-z0-9-]{1,63}\.){1,6}[a-z]{2,24})(?![\w-])", re.I)
MAX_TEXT = 400_000  # characters of one result that are looked at


def hosts(text: str) -> set[str]:
    """Hosts written as web addresses in `text`."""
    return {h.lower().rstrip(".") for h in _URL.findall(text or "")}


def _named(command: str) -> set[str]:
    """Everything in a command that could be a host: web addresses, and bare names like `evil.example.com`."""
    return hosts(command) | {h.lower() for h in _BARE.findall(command or "")}


def _book(engine, sid: str) -> dict:
    return engine.outside.setdefault(sid, {"seen": 0, "outside": set(), "users": set(), "ok": set()})


def _scan(engine, sid: str, apps: set[str]) -> dict:
    """Bring the thread's book up to date: only messages added since the last look are read."""
    book = _book(engine, sid)
    msgs = engine.store.list_messages(sid)
    for m in msgs[book["seen"]:]:
        t = m.get("type")
        if t == "user":
            book["users"] |= hosts(m.get("text") or "") | {h.lower() for h in _BARE.findall(m.get("text") or "")}
        elif t == "assistant":
            for p in m.get("content", []):
                if p.get("type") != "tool" or (p.get("name") not in WEB_TOOLS and p.get("name") not in apps):
                    continue
                st = p.get("state") or {}
                if st.get("status") in ("streaming", "pending", "running"):
                    continue
                # what the model itself asked for (the page it chose to open) is not what the page said
                asked = hosts(str(st.get("input") or ""))
                for c in st.get("content") or []:
                    if c.get("type") == "text":
                        book["outside"] |= hosts(str(c.get("text") or "")[:MAX_TEXT]) - asked
    book["seen"] = len(msgs)
    return book


def in_command(engine, sid: str, command: str) -> list[str]:
    """Hosts in `command` that only outside content brought into this thread, and the user has not passed yet."""
    if engine is None or (engine.settings().get("agent") or {}).get("outsideCheck", True) is False:
        return []
    named = _named(command)
    if not named:
        return []
    apps = {t.spec.name for t in engine.mcp.tools()} if getattr(engine, "mcp", None) else set()
    book = _scan(engine, sid, apps)
    suspect = book["outside"] - book["users"] - book["ok"]
    return sorted(h for h in named if h in suspect)


def passed(engine, sid: str, found: list[str]) -> None:
    """The user allowed a command that names these hosts: they are not asked about again in this thread."""
    _book(engine, sid)["ok"].update(found)


def allowed(found: list[str]) -> str:
    """What the model is told after the user passed such a command: it cannot see the card, and without a word it
    took a command the user had looked at for one nobody had."""
    many = len(found) > 1
    return (f"[AFH: the user was asked about this command before it ran, because {', '.join(found[:4])} came from a web page or a connected "
            f"app and not from them, and they allowed it. {'They are' if many else 'It is'} not asked about again in this thread.]")


def reason(found: list[str]) -> str:
    many = len(found) > 1
    return (f"Check this one: the address{'es' if many else ''} {', '.join(found[:4])} {'were' if many else 'was'} not given by you. "
            f"{'They' if many else 'It'} came from a web page or a connected app this thread read, and text there can be written to steer the agent.")
