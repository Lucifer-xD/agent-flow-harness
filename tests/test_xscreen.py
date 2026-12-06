"""The normal browser (afh/engine/tools/xscreen.py): a plain Chrome on AFH's own screen, used with a real mouse and
keyboard, that sites see as an ordinary browser; and the setting that chooses it (companion.py, tools/browser.py)."""

from __future__ import annotations

import asyncio
import base64
import struct

import pytest

from afh.engine import browser_signin, companion
from afh.engine.tools import browser as br
from afh.engine.tools import xscreen
from afh.engine.tools.files import ToolError


def xwd(width: int, height: int, rgb=(10, 20, 30)) -> bytes:
    """A tiny X screen dump like Xvfb's -fbdir file: big-endian header, 32 bits a pixel, LSB first (B G R X)."""
    name = b"Xvfb main window\x00"
    header = 100 + len(name)
    fields = [header, 7, 2, 24, width, height, 0, 0, 32, 0, 32, 32, width * 4, 4, 0xFF0000, 0xFF00, 0xFF, 8, 256, 0,
              width, height, 0, 0, 0]
    pixel = bytes([rgb[2], rgb[1], rgb[0], 0])
    return struct.pack(">25I", *fields) + name + pixel * (width * height)


class Proc:
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    def terminate(self):
        self.code = 0

    def kill(self):
        self.code = -9


@pytest.fixture
def screen(tmp_path, monkeypatch):
    fb = tmp_path / "Xvfb_screen0"
    fb.write_bytes(xwd(16, 10))
    s = xscreen.Screen(Proc(), ":90", fb, (16, 10))
    done: list[tuple[str, ...]] = []

    async def xdo(*args):
        done.append(args)

    monkeypatch.setattr(s, "_xdo", xdo)
    monkeypatch.setattr(xscreen, "LOAD_WAIT", 0.01)
    s.done = done
    return s


def test_a_screen_dump_becomes_a_picture():
    img = xscreen.read_xwd(xwd(4, 3, (200, 100, 50)))
    assert img.size == (4, 3) and img.getpixel((2, 1)) == (200, 100, 50)


def test_the_mouse_and_keys_become_a_real_pointer_and_key_presses(screen):
    async def go():
        await screen.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 100.4, "y": 50})
        await screen.send("Input.dispatchMouseEvent", {"type": "mousePressed", "x": 100, "y": 50, "button": "left", "clickCount": 1})
        await screen.send("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": 100, "y": 50, "button": "right"})
        await screen.send("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 5, "y": 5, "deltaX": 0, "deltaY": 650})
        await screen.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "a", "text": "a", "modifiers": 0})
        await screen.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "a"})
        await screen.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "a", "modifiers": 2})  # Ctrl+A
        await screen.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter", "text": "\r", "modifiers": 0})
        await screen.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "ArrowDown", "modifiers": 8})
        await screen.send("Input.insertText", {"text": "مرحبا hi"})

    asyncio.run(go())
    assert screen.done == [
        ("mousemove", "100", "50"),
        ("mousemove", "100", "50", "mousedown", "1"),
        ("mousemove", "100", "50", "mouseup", "3"),
        ("mousemove", "5", "5", "click", "--repeat", "11", "5"),
        ("type", "--delay", "4", "--", "a"),
        ("key", "--clearmodifiers", "ctrl+a"),
        ("key", "--clearmodifiers", "Return"),
        ("key", "--clearmodifiers", "shift+Down"),
        ("type", "--delay", "4", "--", "مرحبا hi"),
    ]


def test_an_address_goes_into_the_address_bar_and_the_page_counts_as_loaded(screen):
    async def go():
        loaded = screen.wait_for("Page.loadEventFired")
        await screen.send("Page.navigate", {"url": "https://example.com/"})
        await asyncio.wait_for(loaded, 2)
        href = await screen.send("Runtime.evaluate", {"expression": "location.href"})
        back = await screen.send("Runtime.evaluate", {"expression": "history.back()"})
        return href, back

    href, back = asyncio.run(go())
    assert screen.done[:3] == [("key", "--clearmodifiers", "ctrl+l"), ("type", "--delay", "4", "--", "https://example.com/"), ("key", "Return")]
    assert href["result"]["value"] == "https://example.com/" and screen.done[3] == ("key", "--clearmodifiers", "alt+Left")


def test_screenshots_and_the_live_view_come_from_the_screen(screen):
    async def go():
        shot, w, h = await screen.screenshot()
        clip = await screen.send("Page.captureScreenshot", {"format": "jpeg", "clip": {"x": 2, "y": 2, "width": 4, "height": 4, "scale": 2}})
        frames = []
        screen.taps.append(lambda m, p: frames.append(m))
        await screen.send("Page.startScreencast", {})
        await asyncio.sleep(0.3)
        await screen.send("Page.stopScreencast", {})
        return shot, w, h, clip, frames

    shot, w, h, clip, frames = asyncio.run(go())
    assert base64.b64decode(shot)[:2] == b"\xff\xd8" and (w, h) == (16, 10)
    assert base64.b64decode(clip["data"])[:2] == b"\xff\xd8"
    assert frames == ["Page.screencastFrame"]  # one picture: the screen didn't change after it


def test_what_needs_the_pages_insides_says_to_work_from_the_screenshot(screen):
    for method, params in (("Runtime.evaluate", {"expression": "document.body.innerText"}), ("Network.getCookies", {}),
                           ("Runtime.evaluate", {"expression": "((q) => {})('Sign in')"})):
        with pytest.raises(ToolError, match="normal mode"):
            asyncio.run(screen.send(method, params))
    assert asyncio.run(screen.send("Runtime.evaluate", {"expression": "((x, y) => {})(1, 2)"}))["result"]["value"] == ""


def test_the_browser_tool_works_in_normal_mode_from_the_screenshot(screen):
    tool = br.BrowserTool()

    async def show(*a, **k):
        pass

    res = asyncio.run(tool._act(screen, "click", {"x": 30, "y": 40}, "", show))
    assert ("mousemove", "30", "40", "mousedown", "1") in screen.done and res.images
    assert "Normal browser" in res.text
    with pytest.raises(ToolError, match="normal mode"):
        asyncio.run(tool._act(screen, "text", {}, "", show))


def test_the_setting_picks_the_browser_and_normal_is_the_default_where_it_runs(monkeypatch):
    m = br.BrowserManager()
    monkeypatch.setattr(m, "can_normal", lambda: True)
    assert m.mode({}) == "normal" and m.mode({"browser": {"mode": "devtools"}}) == "devtools"
    m.signing = True
    assert m.mode({"browser": {"mode": "devtools"}}) == "normal"  # a sign-in always uses the normal one
    monkeypatch.setattr(m, "can_normal", lambda: False)
    assert m.mode({"browser": {"mode": "normal"}}) == "devtools"  # Windows, a Mac: only DevTools


def test_the_setting_is_changed_from_the_agents_settings(monkeypatch, tmp_path):
    saved = {}
    monkeypatch.setattr(companion, "_load", lambda: {})
    monkeypatch.setattr(companion, "_save", lambda d: saved.update(d))
    from afh import store

    monkeypatch.setattr(store, "save_settings", lambda patch: saved.setdefault("store", patch))
    monkeypatch.setattr(store, "load_settings", lambda: {"browser": saved.get("store", {}).get("browser", {})})
    monkeypatch.setattr(br.MANAGER, "can_normal", lambda: False)
    with pytest.raises(ValueError, match="server"):
        companion.set_settings(None, {"browser": "normal"})
    monkeypatch.setattr(br.MANAGER, "can_normal", lambda: True)
    out = companion.set_settings(None, {"browser": "devtools"})
    assert saved["store"] == {"browser": {"mode": "devtools"}} and out["browser"] == {"mode": "devtools", "normal": True}
    assert "browser" not in saved["settings"]
    with pytest.raises(ValueError):
        companion.set_settings(None, {"browser": "stealth"})


def test_a_sign_in_in_the_normal_browser_reads_the_login_through_its_profile(screen, monkeypatch):
    monkeypatch.setattr(br.MANAGER, "screen", screen)
    asked = {}

    async def cookies(urls, settings):
        asked["urls"] = urls
        return [{"name": "__Secure-next-auth.session-token", "value": "s" * 40}]

    monkeypatch.setattr(br.MANAGER, "cookies", cookies)
    creds = asyncio.run(browser_signin.read(screen, "chatgpt-chat"))
    assert creds["session_token"] == "s" * 40 and "ua" not in creds and asked["urls"] == ["https://chatgpt.com/"]


def test_closing_lets_chrome_write_its_cookies_first(screen):
    asyncio.run(screen.close())
    assert screen.proc.code == 0 and screen.closed  # asked to quit (TERM), not killed


def test_a_chrome_stopped_by_a_restart_does_not_ask_to_restore_its_pages(tmp_path):
    import json

    prefs = tmp_path / "Default" / "Preferences"
    prefs.parent.mkdir()
    prefs.write_text(json.dumps({"profile": {"exit_type": "Crashed", "exited_cleanly": False, "name": "x"}}), encoding="utf-8")
    br.BrowserManager._clean_exit(tmp_path)
    assert json.loads(prefs.read_text(encoding="utf-8"))["profile"] == {"exit_type": "Normal", "exited_cleanly": True, "name": "x"}
    br.BrowserManager._clean_exit(tmp_path / "none")  # a new profile: nothing to mark
