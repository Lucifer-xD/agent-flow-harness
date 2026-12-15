"""What a step did, in one short sentence the user can read: "Opened booking.com", "Searched the web for “cheap
flights to Rome”", "Sent work to Work laptop: fix the cart".

Rafiq's steps come two ways. The model can say in its own words what a step is for: every tool it is given has an
optional `why`, a few words in the language it talks to the user in, taken out before the tool runs and shown live as
the step. When it says nothing, the sentence is made here from the tool and what it was given, never from what was typed
(a browser step may type a password).

A sentence is sent as a pattern and its one argument ({"text": "Opened {}", "arg": "booking.com"}), so the phone can
put the pattern in the user's language; `plain()` is the same sentence in English for anything that shows text as is.
"""

from __future__ import annotations

import dataclasses
import os
import re
from typing import Any
from urllib.parse import urlsplit

WHY = "why"
WHY_SCHEMA = {
    "type": "string",
    "description": (
        "Optional, but fill it on every call: four to ten words for the user, in the language you are speaking with them, "
        "saying what this step does and for what (\"Checking the price on Booking for your dates\", \"بشوف سعر الأوضة على "
        "بوكينج\"). It is shown to them live as the step runs, so make it concrete; never put a password or a secret in it."
    ),
}
_SPECS: dict[int, Any] = {}


def with_why(spec: Any) -> Any:
    """The tool's schema with the optional `why` (a copy: the tool itself keeps its own)."""
    params = getattr(spec, "parameters", None)
    if not isinstance(params, dict) or not isinstance(params.get("properties", {}), dict) or WHY in (params.get("properties") or {}):
        return spec
    got = _SPECS.get(id(spec))
    if got is None or got[0] is not spec:
        out = dataclasses.replace(spec, parameters={**params, "properties": {**(params.get("properties") or {}), WHY: WHY_SCHEMA}})
        got = _SPECS[id(spec)] = (spec, out)
    return got[1]


def schema_with_why(schema: dict | None) -> dict:
    """The same for a plain JSON schema (the tools Claude Code gets from AFH)."""
    schema = schema or {"type": "object", "properties": {}}
    props = schema.get("properties")
    if not isinstance(props, dict) or WHY in props:
        return schema
    return {**schema, "properties": {**props, WHY: WHY_SCHEMA}}


def take_why(inp: Any) -> tuple[str, Any]:
    """(what the model said the step is for, the input the tool gets without it)."""
    if not isinstance(inp, dict) or WHY not in inp:
        return "", inp
    rest = {k: v for k, v in inp.items() if k != WHY}
    return clean(inp.get(WHY)), rest


def clean(v: Any, limit: int = 120) -> str:
    return " ".join(str(v or "").split())[:limit] if isinstance(v, str) else ""


def _short(v: Any, limit: int = 60) -> str:
    s = clean(v, 400)
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _where(url: Any) -> str:
    """A page as people say it: booking.com/hotels, without https:// or www."""
    s = clean(url, 400)
    if not s:
        return ""
    try:
        u = urlsplit(s if "://" in s else "https://" + s)
    except ValueError:
        return _short(s)
    host = (u.hostname or "").removeprefix("www.")
    path = u.path.rstrip("/")
    if not host:
        return _short(s)
    return _short(host + (path if len(path) <= 24 else path[:23] + "…"), 48)


def _file(p: Any) -> str:
    s = clean(p, 400).rstrip("/\\")
    return os.path.basename(s.replace("\\", "/")) or s


def _target(t: Any) -> str:
    """What a click was on, when it says so: a button's words, not "@12" or a CSS selector."""
    s = clean(t, 200)
    if not s or s.startswith("@") or re.search(r"[#\[\]>=]|^\.|^[a-z]+\.[\w-]+$", s):
        return ""
    return _short(s, 40)


def _say(text: str, arg: str = "") -> dict:
    return {"text": text, "arg": arg} if arg or "{}" not in text else {"text": text.replace(" {}", "").replace("“{}”", "").strip(), "arg": ""}


def describe(name: str, inp: Any) -> dict:
    """The step as {"why": the model's own words} or {"text": a pattern, "arg": its argument}; {} when nothing is known."""
    if not isinstance(inp, dict):
        return {}
    why = clean(inp.get(WHY))
    if why:
        return {"why": why}
    tool = str(name or "").split("__")[-1].lower()
    act = str(inp.get("action") or "").lower()
    if tool == "browser":
        tgt = _target(inp.get("target"))
        return {
            "open": lambda: _say("Opened {}", _where(inp.get("url"))),
            "text": lambda: _say("Read the page"),
            "elements": lambda: _say("Looked over the page's buttons and fields"),
            "screenshot": lambda: _say("Looked at the page"),
            "zoom": lambda: _say("Looked closer at part of the page"),
            "click": lambda: _say("Clicked “{}”", tgt) if tgt else _say("Clicked on the page"),
            "double_click": lambda: _say("Clicked “{}”", tgt) if tgt else _say("Clicked on the page"),
            "hover": lambda: _say("Pointed at “{}”", tgt) if tgt else _say("Pointed at something on the page"),
            "drag": lambda: _say("Dragged on the page"),
            "type": lambda: _say("Typed into “{}”", tgt) if tgt else _say("Typed into the page"),
            "press": lambda: _say("Pressed {}", _short(inp.get("key"), 24)),
            "scroll": lambda: _say({"up": "Scrolled up", "left": "Scrolled left", "right": "Scrolled right"}.get(str(inp.get("direction") or ""), "Scrolled down")),
            "back": lambda: _say("Went back a page"),
            "forward": lambda: _say("Went forward a page"),
            "reload": lambda: _say("Reloaded the page"),
            "evaluate": lambda: _say("Checked something in the page"),
            "console": lambda: _say("Read the page's errors"),
            "network": lambda: _say("Looked at what the page loaded"),
            "sources": lambda: _say("Read the page's code"),
            "storage": lambda: _say("Looked at what the page saved"),
            "close": lambda: _say("Closed its browser"),
        }.get(act, lambda: _say("Used its browser"))()
    if tool in ("websearch", "web_search", "search"):
        return _say("Searched the web for “{}”", _short(inp.get("query"), 50))
    if tool in ("webfetch", "web_fetch", "fetch"):
        return _say("Read {}", _where(inp.get("url")))
    if tool in ("bash", "shell", "powershell"):
        d = clean(inp.get("description"))  # Claude Code's own shell says what a command is for
        return {"why": d} if d else _say("Ran {}", _short(inp.get("command"), 48))
    if tool in ("read", "view"):
        return _say("Read {}", _file(inp.get("file_path") or inp.get("filePath") or inp.get("path")))
    if tool == "write":
        return _say("Wrote {}", _file(inp.get("file_path") or inp.get("filePath") or inp.get("path")))
    if tool in ("edit", "multiedit", "patch", "apply_patch"):
        return _say("Edited {}", _file(inp.get("file_path") or inp.get("filePath") or inp.get("path")))
    if tool in ("glob", "grep", "list", "ls"):
        return _say("Looked for {}", _short(inp.get("pattern") or inp.get("path"), 40))
    if tool == "memory":
        return {
            "add": lambda: _say("Remembered: {}", _short(inp.get("text"), 60)),
            "lesson": lambda: _say("Learned: {}", _short(inp.get("text"), 60)),
            "replace": lambda: _say("Updated what it remembers: {}", _short(inp.get("text"), 50)),
            "remove": lambda: _say("Forgot: {}", _short(inp.get("old") or inp.get("text"), 50)),
        }.get(act, lambda: _say("Looked at what it remembers"))()
    if tool == "vault":
        n = _short(inp.get("label") or inp.get("name") or inp.get("site"), 40)
        return {"save": lambda: _say("Saved {} in its vault", n), "remove": lambda: _say("Took {} out of its vault", n)}.get(
            act, lambda: _say("Looked in its vault"))()
    if tool == "routine":
        n = _short(inp.get("name") or inp.get("prompt"), 50)
        return {"add": lambda: _say("Set a routine: {}", n), "remove": lambda: _say("Removed a routine")}.get(act, lambda: _say("Looked at its routines"))()
    if tool == "trigger":
        n = _short(inp.get("name") or inp.get("prompt"), 50)
        return {"add": lambda: _say("Set a trigger: {}", n), "remove": lambda: _say("Removed a trigger"),
                "check": lambda: _say("Checked a trigger")}.get(act, lambda: _say("Looked at its triggers"))()
    if tool == "people":
        to = _short(inp.get("to"), 30)
        return {"send": lambda: _say("Wrote to {}", to), "history": lambda: _say("Read what {} said", to)}.get(act, lambda: _say("Looked at the people it talks to"))()
    if tool == "agent":
        to, task = _short(inp.get("to"), 24), _short(inp.get("task") or inp.get("request"), 50)
        return {
            "send": lambda: _say("Sent work to {}", f"{to}: {task}" if to and task else to or task),
            "check": lambda: _say("Checked on the work it sent"),
            "reply": lambda: _say("Answered the work it sent"),
            "answer": lambda: _say("Answered the work it sent"),
            "stop": lambda: _say("Stopped the work it sent"),
            "pause": lambda: _say("Paused the work it sent"),
            "resume": lambda: _say("Let the work it sent go on"),
            "move": lambda: _say("Moved the work it sent"),
            "projects": lambda: _say("Looked at the projects there"),
            "models": lambda: _say("Looked at the models there"),
        }.get(act, lambda: _say("Looked at your computers"))()
    if tool == "computer":
        r = clean(inp.get("reason"))
        if r:
            return {"why": r}
        return _say("Used {}", _short(inp.get("app") or inp.get("title"), 30)) if inp.get("app") or inp.get("title") else _say("Used the computer")
    if tool in ("todo", "todowrite"):
        return _say("Updated its plan")
    if tool == "question":
        return _say("Asked you")
    if tool == "threads":
        return _say("Read another thread")
    if tool == "afh":
        return _say("Worked in AFH")
    if tool == "me":
        return _say("Changed how it works") if act == "set" else _say("Looked at its settings")
    if tool in ("send_file", "senduserfile"):
        files = inp.get("files")
        first = files[0] if isinstance(files, list) and files else files if isinstance(files, str) else ""
        return _say("Sent you {}", _short(_file(first), 48)) if first else _say("Sent you a file")
    if tool == "identity":
        return _say("Changed its look") if act in ("change", "reset") else _say("Looked at its look")
    return {}


def plain(d: dict) -> str:
    """The sentence in English, as one string."""
    if not d:
        return ""
    if d.get("why"):
        return str(d["why"])
    text, arg = str(d.get("text") or ""), str(d.get("arg") or "")
    return text.replace("{}", arg) if "{}" in text else text
