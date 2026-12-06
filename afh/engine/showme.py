"""Show it once: the user does a task in the agent's browser while it watches, and the agent can do it from then on.

While the user drives the agent's browser (device.py, Take control) they can press Record. From then on what
they do is written down as steps a person would write: opened this address, clicked “Sign in” on this site,
typed this, pressed Enter, scrolled down. When they stop they name the task and may say how often it comes back:

* the steps go into the agent's conversation, so it learns the task (its memory keeps the way to do it);
* with a "when", a routine is made at once (peers.add_routine) that asks the agent to do it, steps included.

What is typed into a password box is never written down (the box is checked where the page can be read; in the
normal browser, where it can't, the user is told not to type secrets while recording, and anything typed right
after a click on a field the window title calls a sign-in is left out too).
"""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from .core import Engine

MAX_STEPS = 200
RECORDING: dict[str, "Recording"] = {}  # thread id -> what is being recorded in its browser

_FIELD_JS = r"""(x, y) => {
  const el = document.elementFromPoint(x, y);
  if (!el) return {d: '', p: false};
  const t = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('alt') || el.placeholder || el.name || '').trim().replace(/\s+/g, ' ').slice(0, 60);
  const p = el.tagName === 'INPUT' && (el.type === 'password' || /pass|pin|otp|code|cvc|cvv|secret/i.test(el.name + ' ' + el.id + ' ' + (el.autocomplete || '')));
  return {d: el.tagName.toLowerCase() + (t && !p ? ' “' + t + '”' : ''), p};
}"""
_SECRET_TITLE = re.compile(r"sign.?in|log.?in|password|verify|two.?step|2fa|otp", re.I)
_KEYS = {"Enter", "Tab", "Escape", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "PageDown", "PageUp", "Home", "End", "Delete"}


class Recording:
    def __init__(self, url: str):
        self.steps: list[dict] = []
        self.typed = ""
        self.secret = False
        self.hid = False  # something typed was left out
        self.started = time.time()
        if url and urlsplit(url).scheme in ("http", "https"):
            self.steps.append({"do": "open", "url": url})

    def add(self, step: dict) -> None:
        if len(self.steps) < MAX_STEPS:
            self.steps.append(step)

    def flush(self) -> None:
        if self.typed:
            if self.secret:
                self.hid = True
                self.add({"do": "type", "secret": True})
            else:
                self.add({"do": "type", "text": self.typed})
            self.typed = ""


def recording(sid: str) -> dict | None:
    r = RECORDING.get(sid)
    return {"steps": len(r.steps) + (1 if r.typed else 0), "since": int(r.started * 1000)} if r else None


def start(sid: str, url: str) -> None:
    RECORDING[sid] = Recording(url)


def cancel(sid: str) -> None:
    RECORDING.pop(sid, None)


async def _what_at(tab, x: float, y: float) -> tuple[str, bool]:
    """What is under the user's click, and whether it is a field for a secret. The normal browser can't say."""
    if getattr(tab, "fb", None) is not None:
        title = ""
        try:
            got = await tab.send("Runtime.evaluate", {"expression": "({t: document.title, u: location.href})", "returnByValue": True}, timeout=5)
            title = str(((got.get("result") or {}).get("value") or {}).get("t") or "")
        except Exception:  # noqa: BLE001
            pass
        return "", bool(_SECRET_TITLE.search(title))
    try:
        got = await tab.send("Runtime.evaluate", {"expression": f"({_FIELD_JS})({x}, {y})", "returnByValue": True}, timeout=5)
        v = (got.get("result") or {}).get("value") or {}
        return str(v.get("d") or ""), bool(v.get("p"))
    except Exception:  # noqa: BLE001 - the page moved on: the step keeps its place on the screen
        return "", False


async def saw(sid: str, tab, e: dict, url: str) -> None:
    """One thing the user did, as the live screen sent it (device._apply's events)."""
    r = RECORDING.get(sid)
    if r is None or not isinstance(e, dict):
        return
    k = e.get("k")
    site = urlsplit(url or "").hostname or ""
    if k == "d" and int(e.get("btn") or 0) == 0:
        r.flush()
        x, y = round(float(e.get("x") or 0)), round(float(e.get("y") or 0))
        what, secret = await _what_at(tab, x, y)
        r.secret = secret
        last = r.steps[-1] if r.steps else {}
        if int(e.get("n") or 1) >= 2 and last.get("do") == "click" and abs(last.get("x", -99) - x) < 6 and abs(last.get("y", -99) - y) < 6:
            last["twice"] = True
            return
        r.add({"do": "click", "x": x, "y": y, "what": what, "site": site})
    elif k == "kd":
        key, mods = str(e.get("key") or ""), int(e.get("mods") or 0)
        if mods & 6:  # Ctrl/Cmd shortcuts: a step of its own
            r.flush()
            r.add({"do": "press", "key": "+".join([*(["Ctrl"] if mods & 2 else []), *(["Cmd"] if mods & 4 else []), key.upper() if len(key) == 1 else key])})
        elif len(key) == 1:
            r.typed += key
        elif key == "Backspace":
            r.typed = r.typed[:-1]
        elif key in _KEYS:
            r.flush()
            r.add({"do": "press", "key": key})
    elif k == "t":
        r.typed += str(e.get("text") or "")[:2000]
    elif k == "w":
        dy = float(e.get("dy") or 0)
        last = r.steps[-1] if r.steps else {}
        if not r.typed and last.get("do") == "scroll":
            last["dy"] = last.get("dy", 0) + dy
        else:
            r.flush()
            r.add({"do": "scroll", "dy": dy})


def went(sid: str, go: str) -> None:
    """The user used the address bar or back / forward / reload."""
    r = RECORDING.get(sid)
    if r is None:
        return
    r.flush()
    r.add({"do": go} if go in ("back", "forward", "reload") else {"do": "open", "url": go if urlsplit(go).scheme else "https://" + go})


def describe(steps: list[dict]) -> list[str]:
    """The steps as lines a person (and the model) reads."""
    out: list[str] = []
    for s in steps:
        d = s.get("do")
        if d == "open":
            out.append(f"Opened {s.get('url')}")
        elif d == "click":
            where = f" on {s['site']}" if s.get("site") else ""
            thing = s.get("what") or "the spot"
            out.append(f"{'Double-clicked' if s.get('twice') else 'Clicked'} {thing} at ({s.get('x')}, {s.get('y')}){where}")
        elif d == "type":
            out.append("Typed something private (not written down: ask me for it, or use your vault)" if s.get("secret") else f"Typed “{s.get('text')}”")
        elif d == "press":
            out.append(f"Pressed {s.get('key')}")
        elif d == "scroll":
            dy = float(s.get("dy") or 0)
            if abs(dy) >= 1:
                out.append(f"Scrolled {'down' if dy > 0 else 'up'} about {max(1, round(abs(dy) / 100))} notch(es)")
        elif d in ("back", "forward", "reload"):
            out.append({"back": "Went back", "forward": "Went forward", "reload": "Reloaded the page"}[d])
    return out


WHEN = ("", "daily", "weekdays", "weekly", "hourly")


def _when_words(every: str, at: str, weekday: int) -> str:
    days = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    return {"daily": f"every day at {at}", "weekdays": f"every weekday at {at}", "weekly": f"every {days[weekday % 7]} at {at}",
            "hourly": "every hour"}.get(every, "")


async def finish(engine: "Engine", sid: str, body: dict) -> dict:
    """Stop recording. With a name the steps go to the agent (and a routine is made when a "when" is given)."""
    from . import peers

    r = RECORDING.get(sid)
    if r is None:
        raise ValueError("Nothing is being recorded")
    r.flush()
    name = " ".join(str(body.get("name") or "").split())[:80]
    lines = describe(r.steps)
    if not body.get("save"):
        RECORDING.pop(sid, None)
        return {"saved": False, "steps": len(lines)}
    if not name:
        raise ValueError("Give the task a name")  # still recording: the user names it and saves again
    if not lines:
        raise ValueError("Nothing was recorded: do the task in the browser while it records")
    every = str(body.get("every") or "")
    if every not in WHEN:
        raise ValueError("Unknown repeat")
    at = str(body.get("time") or "09:00").strip()
    if every in ("daily", "weekdays", "weekly") and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", at):
        raise ValueError("Write the time as HH:MM")
    RECORDING.pop(sid, None)
    weekday = int(body.get("weekday") or 0) % 7
    steps = "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
    routine: dict[str, Any] | None = None
    if every:
        routine = peers.add_routine(name, f"Do “{name}” the way I showed you in your browser:\n{steps}\n\nLook at each page before you act: "
                                          "things may have moved. Tell me what you did and what you found.", every, at, weekday=weekday)
    again = (f"I've also set it to come back {_when_words(every, at, weekday)} (a routine). " if routine
             else f"Do it again whenever I ask for “{name}”. ")
    text = (f"[Watch me] I just showed you, in your own browser, how to do “{name}”. Here is exactly what I did:\n{steps}\n\n"
            f"Remember this as the way to do “{name}” (save it to your memory). {again}"
            "When you do it yourself, follow the same steps but look at each page first: buttons may have moved, so find them by what "
            "they say rather than by the numbers." + (" Ask me for anything I typed that wasn't written down." if r.hid else "")
            + " Reply in one or two short lines that you've got it.")
    await peers.chat_send(engine, text)
    return {"saved": True, "steps": len(lines), "routine": routine}
