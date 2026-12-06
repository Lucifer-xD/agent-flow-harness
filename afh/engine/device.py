"""The agent's device: its browser, watched live and driven by the user whenever they want the wheel.

The agent's conversation has one browser tab of its own (tools/browser.py, the Chrome or Edge AFH starts with
its own profile). This module is everything the user gets of it:

- **Live**: ``stream()`` is one long answer of small records, a picture of the tab every time it changes
  (the browser's own screencast: nothing is sent while the page stands still), where the page is, and what
  the agent is doing with its pointer ("Clicking button “Save”" at x, y), so the page draws that pointer.
- **Take control**: ``control()`` with ``take`` pauses the agent's use of the browser (its next action waits)
  and from then on the user's own mouse, wheel and keys go to the tab (``input``), with ``nav`` for the address
  bar. ``release`` hands it back; the agent is told the page may have changed. A user who goes away without
  handing it back is not waited for forever.

A record is one byte of kind (``J`` JSON, ``F`` a JPEG picture), four bytes of length, then the payload. The
same stream and the same requests travel through the relay when the agent lives on another computer
(peers.agent_call "device", peers.device_stream).
"""

from __future__ import annotations

import asyncio
import base64
import collections
import json
import logging
import time
from typing import TYPE_CHECKING, Any, AsyncIterator
from urllib.parse import urlsplit

from .. import store

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.device")

CONTENT_TYPE = "application/x-afh-device"
FPS = 12  # pictures a second at most; a still page sends none
QUALITY = 60
AWAY_AFTER = 90.0  # seconds with nobody watching before a taken-over browser goes back to the agent
WAIT_LIMIT = 900.0  # how long one browser action of the agent waits for the user to hand the browser back
PAUSED: set[str] = set()  # threads whose browser the user is driving
HANDED: set[str] = set()  # handed back since the agent's last action: its next result says so
VIEWERS: dict[str, set["Viewer"]] = {}
CASTS: dict[str, "Cast"] = {}
SEEN: dict[str, float] = {}  # when someone last watched or drove a thread's browser
BUTTONS = {0: "left", 1: "middle", 2: "right"}


def rec(kind: bytes, payload: bytes) -> bytes:
    return kind + len(payload).to_bytes(4, "big") + payload


def note(obj: dict) -> bytes:
    return rec(b"J", json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class Viewer:
    """One open stream: the newest picture (older ones are dropped, never queued) and the notes not yet sent."""

    def __init__(self):
        self.frame: bytes | None = None
        self.notes: collections.deque = collections.deque(maxlen=120)
        self.wake = asyncio.Event()

    def picture(self, data: bytes) -> None:
        self.frame = data
        self.wake.set()

    def say(self, obj: dict) -> None:
        self.notes.append(obj)
        self.wake.set()


def _tell(sid: str, obj: dict) -> None:
    for v in VIEWERS.get(sid) or ():
        v.say(obj)


class Cast:
    """The screencast of one tab, shared by everyone watching it."""

    def __init__(self, sid: str, tab):
        self.sid, self.tab = sid, tab
        self.next = 0.0
        self.url = ""

    async def start(self) -> None:
        self.tab.taps.append(self.on_event)
        w, h = getattr(self.tab, "viewport", (1280, 800))
        await self.tab.send("Page.startScreencast", {"format": "jpeg", "quality": QUALITY, "maxWidth": w, "maxHeight": h, "everyNthFrame": 1}, timeout=10)

    async def stop(self) -> None:
        if self.on_event in self.tab.taps:
            self.tab.taps.remove(self.on_event)
        try:
            await self.tab.send("Page.stopScreencast", {}, timeout=5)
        except Exception:
            pass

    def on_event(self, method: str, params: dict) -> None:
        if method == "Page.screencastFrame":
            try:
                data = base64.b64decode(params.get("data") or "")
            except ValueError:
                data = b""
            if data:
                for v in VIEWERS.get(self.sid) or ():
                    v.picture(data)
            asyncio.get_running_loop().create_task(self._ack(params.get("sessionId")))
        elif method in ("Page.frameNavigated", "Page.navigatedWithinDocument"):
            frame = params.get("frame") or {}
            url = frame.get("url") if method == "Page.frameNavigated" else params.get("url")
            top = method == "Page.navigatedWithinDocument" or not frame.get("parentId")
            if top and isinstance(url, str) and url and url != self.url:
                self.url = url
                if urlsplit(url).scheme in ("http", "https"):
                    from .tools import browser as br

                    br.LAST_URL[self.sid] = url
                _tell(self.sid, {"t": "url", "url": url})

    async def _ack(self, session: Any) -> None:
        """The browser sends the next picture only after this one is acknowledged: that is the speed limit."""
        wait = self.next - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        self.next = time.monotonic() + 1 / FPS
        try:
            await self.tab.send("Page.screencastFrameAck", {"sessionId": session}, timeout=5)
        except Exception:
            pass


def tell_check(sid: str, check: dict | None) -> None:
    """A "not a robot" check came up on the page, or the page moved past it (robotcheck.py): the banner on the live screen."""
    _tell(sid, {"t": "check", "check": check})


def is_agent(sid: str) -> bool:
    """Is this thread the agent's own conversation (the one whose browser is its device)?"""
    if not sid:
        return False
    try:
        from . import peers

        return peers.profile().get("thread") == sid
    except Exception:
        return False


def activity(sid: str, what: str, x: float | None = None, y: float | None = None, kind: str = "", **more: Any) -> None:
    """What the agent is doing in its browser right now, for the pointer the watchers see."""
    if not VIEWERS.get(sid):
        return
    obj: dict = {"t": "act", "what": str(what)[:160], "kind": kind}
    if x is not None and y is not None:
        obj.update(x=round(float(x), 1), y=round(float(y), 1))
    for k, v in more.items():
        if isinstance(v, (int, float, str)):
            obj[k] = v
    _tell(sid, obj)


def release(sid: str, away: bool = False) -> None:
    if sid in PAUSED:
        PAUSED.discard(sid)
        HANDED.add(sid)
        _tell(sid, {"t": "control", "on": False, "away": away})


async def wait_turn(sid: str, limit: float = WAIT_LIMIT) -> bool:
    """The agent wants its browser: wait while the user is driving it. False when the user kept it too long."""
    end = time.monotonic() + limit
    while sid in PAUSED:
        if not VIEWERS.get(sid) and time.monotonic() - SEEN.get(sid, 0) > AWAY_AFTER:
            release(sid, away=True)  # the user closed the window without handing it back
            break
        if time.monotonic() > end:
            return False
        await asyncio.sleep(0.4)
    return True


def handed_back(sid: str) -> str:
    """Once after the user gave the browser back: a line for the agent's next browser result."""
    if sid in HANDED:
        HANDED.discard(sid)
        return ("(The user drove your browser themselves for a while and has handed it back. The page may not be where you left it: "
                "look at this result before you go on.)\n")
    return ""


def _state(engine: "Engine", sid: str, tab) -> dict:
    from . import robotcheck, showme
    from .tools import browser as br

    w, h = getattr(tab, "viewport", br.VIEWPORT) if tab is not None else br.VIEWPORT
    cast = CASTS.get(sid)
    return {"t": "state", "open": tab is not None, "url": (cast.url if cast and cast.url else br.LAST_URL.get(sid, "")) if tab is not None else "",
            "working": bool(sid and engine.is_running(sid)), "control": sid in PAUSED, "width": w, "height": h,
            "check": robotcheck.view(sid), "rec": showme.recording(sid)}


async def _watch(sid: str, tab) -> None:
    """Make sure the tab's screencast is running (one per tab, whoever is watching)."""
    cast = CASTS.get(sid)
    if cast and cast.tab is tab:
        return
    if cast:
        await cast.stop()
    cast = CASTS[sid] = Cast(sid, tab)
    try:
        await cast.start()
    except Exception as exc:
        log.info("screencast of %s didn't start: %s", sid, exc)


async def _unwatch(sid: str) -> None:
    cast = CASTS.pop(sid, None)
    if cast:
        await cast.stop()


async def stream(engine: "Engine") -> AsyncIterator[bytes]:
    """The agent's browser, live, until the reader goes away."""
    from . import peers

    me = Viewer()
    sid = peers.main_thread(engine, create=False)
    told: dict | None = None
    quiet = 0
    VIEWERS.setdefault(sid, set()).add(me)
    try:
        while True:
            now = peers.main_thread(engine, create=False)
            if now != sid:  # its conversation began (or was started over) while this was open
                VIEWERS.get(sid, set()).discard(me)
                if not VIEWERS.get(sid):
                    VIEWERS.pop(sid, None)
                    await _unwatch(sid)
                sid = now
                VIEWERS.setdefault(sid, set()).add(me)
            SEEN[sid] = time.monotonic()
            tab = peers._browser_tab(sid) if sid else None
            if tab is not None:
                await _watch(sid, tab)
            elif sid in CASTS:
                await _unwatch(sid)
            state = _state(engine, sid, tab)
            if state != told:
                told = state
                yield note(state)
            try:
                await asyncio.wait_for(me.wake.wait(), 1.0)
                quiet = 0
            except asyncio.TimeoutError:
                quiet += 1
                if quiet >= 10:  # a line now and then, so a dropped connection is noticed on both sides
                    quiet = 0
                    yield note({"t": "ping"})
                continue
            me.wake.clear()
            while me.notes:
                yield note(me.notes.popleft())
            if me.frame is not None:
                data, me.frame = me.frame, None
                yield rec(b"F", data)
    finally:
        watchers = VIEWERS.get(sid)
        if watchers:
            watchers.discard(me)
            if not watchers:
                VIEWERS.pop(sid, None)
                SEEN[sid] = time.monotonic()
                try:
                    await _unwatch(sid)
                except Exception:
                    pass


def _num(v: Any, low: float, high: float) -> float:
    try:
        return max(low, min(high, float(v)))
    except (TypeError, ValueError):
        return low


_MOVES: set = set()  # mouse moves on their way: kept so they are not dropped half-sent


async def _quiet(sending) -> None:
    try:
        await sending
    except Exception:  # noqa: BLE001 - the tab closed under the mouse: the next request says so
        pass


async def _apply(tab, e: dict) -> None:
    """One thing the user did (a mouse move, a click, a key) sent to the tab."""
    from .tools import browser as br

    k = e.get("k")
    w, h = getattr(tab, "viewport", br.VIEWPORT)
    mods = int(_num(e.get("mods"), 0, 15))
    if k in ("m", "d", "u", "w"):
        x, y = _num(e.get("x"), 0, w), _num(e.get("y"), 0, h)
        if k == "w":
            await tab.send("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "modifiers": mods,
                                                        "deltaX": _num(e.get("dx"), -4000, 4000), "deltaY": _num(e.get("dy"), -4000, 4000)})
            return
        held = int(_num(e.get("b"), 0, 7))
        if k == "m":
            button = "left" if held & 1 else "right" if held & 2 else "middle" if held & 4 else "none"
            # Chrome answers a move only once the page has drawn again, a third of a second on a page that is standing
            # still: the move is sent and not waited for (the tab keeps the order, so a click after it still lands after it)
            task = asyncio.create_task(_quiet(tab.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "button": button, "buttons": held, "modifiers": mods})))
            _MOVES.add(task)
            task.add_done_callback(_MOVES.discard)
            await asyncio.sleep(0)  # let it reach the socket before whatever comes next
            return
        await tab.send("Input.dispatchMouseEvent", {"type": "mousePressed" if k == "d" else "mouseReleased", "x": x, "y": y, "modifiers": mods,
                                                    "button": BUTTONS.get(int(_num(e.get("btn"), 0, 2)), "left"), "buttons": held,
                                                    "clickCount": int(_num(e.get("n"), 1, 3))})
    elif k in ("kd", "ku"):
        key, code = str(e.get("key") or "")[:32], str(e.get("code") or "")[:32]
        if not key:
            return
        vk = int(_num(e.get("vk"), 0, 255))
        params: dict = {"key": key, "code": code, "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk, "modifiers": mods}
        if k == "ku":
            await tab.send("Input.dispatchKeyEvent", {"type": "keyUp", **params})
            return
        text = "\r" if key == "Enter" else key if len(key) == 1 and not mods & 6 else ""
        command = br._EDIT_COMMANDS.get(((mods & ~4) | (2 if mods & 4 else 0), key.lower()))
        if command:
            params["commands"] = [command]
        if text:
            params["text"] = text
        await tab.send("Input.dispatchKeyEvent", {"type": "keyDown" if text else "rawKeyDown", **params})
    elif k == "t":
        text = str(e.get("text") or "")[:20000]
        if text:
            await tab.send("Input.insertText", {"text": text})


async def control(engine: "Engine", body: dict) -> dict:
    """The user at the wheel: take, release, input (what their mouse and keys did), nav (back, forward, reload, or an address)."""
    from . import peers, showme
    from .tools import browser as br

    op = str(body.get("op") or "")
    sid = peers.main_thread(engine)
    SEEN[sid] = time.monotonic()
    if op == "release":
        br.MANAGER.signing = False  # a sign-in given up
        showme.cancel(sid)  # a recording not saved before handing back is dropped
        release(sid)
        return _state(engine, sid, peers._browser_tab(sid))
    if op == "signin":  # ChatGPT (chat) / Gemini (web): the user signs in to the site in this browser (engine/browser_signin.py)
        from . import browser_signin

        tab = await browser_signin.start(engine, sid, str(body.get("provider") or ""))
        if sid not in PAUSED:
            PAUSED.add(sid)
            HANDED.discard(sid)
            _tell(sid, {"t": "control", "on": True})
        return _state(engine, sid, tab)
    if op == "signed-in":
        from . import browser_signin

        out = await browser_signin.finish(engine, sid, str(body.get("provider") or ""))
        if out.get("ok"):
            release(sid)
        return out
    if op == "record" and not body.get("on"):  # stop: save it (named, maybe a routine) or drop it
        out = await showme.finish(engine, sid, body)
        _tell(sid, {"t": "rec", "rec": None})
        return {**_state(engine, sid, peers._browser_tab(sid)), **out}
    if op not in ("take", "input", "nav", "record"):
        raise ValueError("Unknown request")
    if op == "record" and sid not in PAUSED:  # recording starts with the user at the wheel
        PAUSED.add(sid)
        HANDED.discard(sid)
        _tell(sid, {"t": "control", "on": True})
    if op != "take" and sid not in PAUSED:
        raise ValueError("Take control first")
    tab = peers._browser_tab(sid)
    if tab is None:  # nothing open yet: the user opens the agent's browser themselves
        tab = await br.MANAGER.tab(sid, store.load_settings())
    if op == "take":
        if sid not in PAUSED:
            PAUSED.add(sid)
            HANDED.discard(sid)
            _tell(sid, {"t": "control", "on": True})
    elif op == "input":
        events = body.get("events")
        rec = showme.RECORDING.get(sid)
        for e in (events if isinstance(events, list) else [])[:300]:
            if isinstance(e, dict):
                await _apply(tab, e)
                if rec is not None:
                    await showme.saw(sid, tab, e, br.LAST_URL.get(sid, ""))
        if rec is not None:
            _tell(sid, {"t": "rec", "rec": showme.recording(sid)})
    elif op == "record":
        cast = CASTS.get(sid)
        showme.start(sid, (cast.url if cast and cast.url else "") or br.LAST_URL.get(sid, ""))
        _tell(sid, {"t": "rec", "rec": showme.recording(sid)})
    else:
        go = str(body.get("go") or "").strip()
        showme.went(sid, go)
        if go == "reload":
            await tab.send("Page.reload", {})
        elif go in ("back", "forward"):
            await tab.send("Runtime.evaluate", {"expression": f"history.{go}()"})
        else:
            url = go if urlsplit(go).scheme else "https://" + go
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https") or not parts.netloc:
                raise ValueError("Write a web address, like example.com")
            res = await tab.send("Page.navigate", {"url": url})
            if res.get("errorText"):
                raise ValueError(f"Couldn't open {url}: {res['errorText']}")
    return _state(engine, sid, tab)
