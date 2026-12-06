"""The normal browser: a plain Chrome on AFH's own screen, used the way a person uses it.

On a server the agent's browser can run two ways (Settings → the agent → Its browser):

* **DevTools** (engine/tools/browser.py `CDP`): AFH drives Chrome over its remote-debugging port. Fast, and it can
  read the page's code, network and storage; but Chrome then tells every site it is automated (`navigator.webdriver`),
  and some sites refuse it: Google's and ChatGPT's sign-in, Cloudflare's checks.
* **Normal** (this file): a plain Chrome with no DevTools attached at all, on an Xvfb screen. The agent looks at the
  screen (a picture of it) and uses a real mouse and keyboard on it (xdotool), like a person at a computer. Nothing in
  the browser is changed or hidden: it simply isn't automated, so sites see an ordinary Chrome. Slower, and only what
  is on the screen can be read.

`Screen` speaks the few DevTools calls the browser tool and the live view (engine/device.py) make, and carries them out
on the screen: a mouse event becomes the pointer moving and clicking, a key event a key press, a screenshot a picture
of the screen, `Page.navigate` the address bar. Anything that needs the page's insides (reading its text, running
JavaScript, the network) answers that the normal browser can't, so the agent works from the screenshot instead.
"""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import os
import re
import struct
import subprocess
import time
import zlib
from pathlib import Path

from afh.engine.tools.files import ToolError

log = logging.getLogger("afh.xscreen")

NORMAL_ONLY = ("Your browser is in normal mode (a plain Chrome you use with the mouse and keyboard, like a person; sites see an "
               "ordinary browser): the page's code, text, network and storage can't be read. Work from the screenshot: click, "
               "double_click, hover, drag and type with x,y read off it, press keys, scroll, zoom to read small print. The "
               "address bar is part of the screenshot.")
LOAD_WAIT = 2.5  # seconds after an address is entered before the page counts as loaded (nothing tells AFH here)
FPS = 8

# DevTools key names → X keysyms
_KEYSYMS = {"Enter": "Return", "Backspace": "BackSpace", "Tab": "Tab", "Escape": "Escape", "Delete": "Delete",
            "ArrowLeft": "Left", "ArrowRight": "Right", "ArrowUp": "Up", "ArrowDown": "Down", "Home": "Home", "End": "End",
            "PageUp": "Prior", "PageDown": "Next", " ": "space", "Insert": "Insert",
            ".": "period", ",": "comma", "/": "slash", "-": "minus", "=": "equal", ";": "semicolon", "'": "apostrophe",
            "[": "bracketleft", "]": "bracketright", "\\": "backslash", "`": "grave"}
_BUTTONS = {"left": "1", "middle": "2", "right": "3"}


def keysym(key: str) -> str:
    if key in _KEYSYMS:
        return _KEYSYMS[key]
    if re.fullmatch(r"F([1-9]|1[0-2])", key):
        return key
    return key.lower() if len(key) == 1 and key.isalpha() else key


def combo(key: str, mods: int) -> str:
    """"ctrl+shift+a" for a key with the DevTools modifier bits (Alt 1, Ctrl 2, Meta 4, Shift 8)."""
    parts = [name for bit, name in ((2, "ctrl"), (1, "alt"), (8, "shift"), (4, "super")) if mods & bit]
    return "+".join([*parts, keysym(key)])


def read_xwd(raw: bytes):
    """A Pillow image of an X screen dump (Xvfb's -fbdir file)."""
    from PIL import Image

    if len(raw) < 100:
        raise ValueError("no screen yet")
    order = ">" if struct.unpack(">I", raw[:4])[0] < 65536 else "<"
    f = struct.unpack(order + "25I", raw[:100])
    header, depth, width, height, byte_order, bpp, line, ncolors = f[0], f[3], f[4], f[5], f[7], f[11], f[12], f[19]
    start = header + ncolors * 12
    if bpp != 32 or width * height == 0:
        raise ValueError(f"unexpected screen format ({bpp} bits per pixel)")
    data = raw[start:start + line * height]
    return Image.frombuffer("RGB", (width, height), data, "raw", "BGRX" if byte_order == 0 else "XRGB", line, 1)


class Screen:
    """The plain Chrome on the screen, behaving like a DevTools tab to whoever holds it (browser tool, live view)."""

    def __init__(self, proc: subprocess.Popen, display: str, fb: Path, size: tuple[int, int]):
        from afh.engine.tools.browser import Tab

        self._tab = Tab()  # listeners, taps, console: the same bookkeeping as a DevTools tab
        self.proc, self.display, self.fb, self.viewport = proc, display, fb, size
        self.url = ""
        self.lock = asyncio.Lock()
        self.cast: asyncio.Task | None = None
        self.shot_seq = 0
        self.moves = 0  # the newest pointer move: older ones still waiting are skipped (a dragging finger sends many)
        self.touched = time.monotonic()

    # what a DevTools tab has
    @property
    def listeners(self):
        return self._tab.listeners

    @property
    def taps(self):
        return self._tab.taps

    @property
    def console(self):
        return self._tab.console

    @console.setter
    def console(self, value):
        self._tab.console = value

    @property
    def requests(self):
        return self._tab.requests

    def wait_for(self, method: str) -> asyncio.Future:
        return self._tab.wait_for(method)

    def _event(self, method: str, params: dict) -> None:
        self._tab._event(method, params)

    @property
    def closed(self) -> bool:
        return self.proc.poll() is not None

    async def screenshot(self) -> tuple[str, int, int]:
        data = await asyncio.to_thread(self._jpeg, 70, None)
        return data, self.viewport[0], self.viewport[1]

    # ---- the picture ----

    def _image(self):
        return read_xwd(self.fb.read_bytes())

    def _jpeg(self, quality: int, clip: dict | None) -> str:
        img = self._image()
        if clip:
            x, y, w, h = (float(clip.get(k) or 0) for k in ("x", "y", "width", "height"))
            scale = float(clip.get("scale") or 1)
            img = img.crop((int(x), int(y), int(x + w), int(y + h)))
            if scale != 1:
                img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=quality)
        return base64.b64encode(out.getvalue()).decode()

    async def _casting(self) -> None:
        """The live view: a picture whenever the screen changed, at most FPS a second."""
        last = None
        while not self.closed:
            try:
                raw = await asyncio.to_thread(self.fb.read_bytes)
                sig = zlib.crc32(raw)
                if sig != last:
                    last = sig
                    data = await asyncio.to_thread(self._jpeg, 60, None)
                    self.shot_seq += 1
                    self._event("Page.screencastFrame", {"data": data, "sessionId": self.shot_seq})
            except Exception as err:  # noqa: BLE001 - a screen being redrawn: the next look is fine
                log.debug("screen grab: %s", err)
            await asyncio.sleep(1 / FPS)

    # ---- the mouse and keyboard ----

    async def _xdo(self, *args: str) -> None:
        async with self.lock:
            proc = await asyncio.create_subprocess_exec("xdotool", *args, env={**os.environ, "DISPLAY": self.display},
                                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                await asyncio.wait_for(proc.wait(), 20)
            except asyncio.TimeoutError:
                proc.kill()

    def _loaded_soon(self) -> None:
        asyncio.get_running_loop().call_later(LOAD_WAIT, lambda: self._event("Page.loadEventFired", {}))

    async def _title(self) -> str:
        try:
            proc = await asyncio.create_subprocess_exec("xdotool", "search", "--onlyvisible", "--class", "chrome", "getwindowname",
                                                        env={**os.environ, "DISPLAY": self.display}, stdout=subprocess.PIPE,
                                                        stderr=subprocess.DEVNULL)
            out, _ = await asyncio.wait_for(proc.communicate(), 5)
        except Exception:  # noqa: BLE001
            return ""
        names = [n for n in out.decode(errors="replace").splitlines() if n.strip()]
        return re.sub(r"\s*-\s*(Google Chrome|Chromium)$", "", names[-1]) if names else ""

    async def go(self, url: str) -> None:
        """Type an address into the address bar, like a person does."""
        self.url = url
        self._event("Page.frameNavigated", {"frame": {"url": url}})  # the live view's address bar
        await self._xdo("key", "--clearmodifiers", "ctrl+l")
        await self._xdo("type", "--delay", "4", "--", url)
        await self._xdo("key", "Return")
        self._loaded_soon()

    async def send(self, method: str, params: dict | None = None, timeout: float = 30) -> dict:
        p = params or {}
        self.touched = time.monotonic()
        if self.closed:
            raise ToolError("The browser tab closed")
        if method in ("Page.enable", "Runtime.enable", "Log.enable", "Network.enable", "Emulation.setDeviceMetricsOverride",
                      "Page.screencastFrameAck"):
            return {}
        if method == "Page.captureScreenshot":
            return {"data": await asyncio.to_thread(self._jpeg, int(p.get("quality") or 70), p.get("clip"))}
        if method == "Page.startScreencast":
            if not self.cast or self.cast.done():
                self.cast = asyncio.create_task(self._casting())
            return {}
        if method == "Page.stopScreencast":
            if self.cast:
                self.cast.cancel()
                self.cast = None
            return {}
        if method == "Input.dispatchMouseEvent":
            x, y = str(round(float(p.get("x") or 0))), str(round(float(p.get("y") or 0)))
            kind = p.get("type")
            if kind == "mouseMoved":
                self.moves += 1
                mine = self.moves
                async with self.lock:
                    pass
                if mine == self.moves:
                    await self._xdo("mousemove", x, y)
            elif kind in ("mousePressed", "mouseReleased"):
                await self._xdo("mousemove", x, y, "mousedown" if kind == "mousePressed" else "mouseup", _BUTTONS.get(str(p.get("button")), "1"))
            elif kind == "mouseWheel":
                dx, dy = float(p.get("deltaX") or 0), float(p.get("deltaY") or 0)
                steps = []
                if dy:
                    steps += ["click", "--repeat", str(max(1, min(40, round(abs(dy) / 60)))), "5" if dy > 0 else "4"]
                if dx:
                    steps += ["click", "--repeat", str(max(1, min(40, round(abs(dx) / 60)))), "7" if dx > 0 else "6"]
                if steps:
                    await self._xdo("mousemove", x, y, *steps)
            return {}
        if method == "Input.dispatchKeyEvent":
            if p.get("type") == "keyUp":
                return {}
            key, mods, text = str(p.get("key") or ""), int(p.get("modifiers") or 0), p.get("text")
            if text and text != "\r" and not mods & 7:
                await self._xdo("type", "--delay", "4", "--", str(text))
            elif key:
                await self._xdo("key", "--clearmodifiers", combo(key, mods))
                if key in ("F5",) or (key.lower() == "r" and mods & 2):
                    self._loaded_soon()
            return {}
        if method == "Input.insertText":
            text = str(p.get("text") or "")
            if text:
                await self._xdo("type", "--delay", "4", "--", text)
            return {}
        if method == "Page.navigate":
            await self.go(str(p.get("url") or "about:blank"))
            return {"frameId": "screen"}
        if method == "Page.reload":
            await self._xdo("key", "F5")
            self._loaded_soon()
            return {}
        if method == "Runtime.evaluate":
            return await self._evaluate(str(p.get("expression") or ""))
        raise ToolError(NORMAL_ONLY)

    async def _evaluate(self, expr: str) -> dict:
        """The handful of page questions the tool asks for its own bookkeeping; anything else needs DevTools."""
        e = expr.strip()

        def value(v) -> dict:
            return {"result": {"value": v}}

        if e in ("history.back()", "history.forward()"):
            await self._xdo("key", "--clearmodifiers", "alt+Left" if e.endswith("back()") else "alt+Right")
            self._loaded_soon()
            return value(None)
        if e == "location.href":
            return value(self.url)
        if e == "({t: document.title, u: location.href})":
            return value({"t": await self._title(), "u": self.url})
        if e == "[innerWidth, innerHeight]":
            return value(list(self.viewport))
        if e == "[scrollX, scrollY]":
            return value([0, 0])
        if e == "navigator.userAgent":
            return value("")
        if e.startswith("((x, y) =>"):  # "what is at this point": the screenshot says it
            return value("")
        raise ToolError(NORMAL_ONLY)

    async def close(self) -> None:
        """Quit Chrome the way closing its window does, so it writes its sign-ins and cookies to the profile."""
        if self.cast:
            self.cast.cancel()
        if self.proc.poll() is None:
            self.proc.terminate()
            for _ in range(100):
                if self.proc.poll() is not None:
                    break
                await asyncio.sleep(0.1)
            else:
                self.proc.kill()

