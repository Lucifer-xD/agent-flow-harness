"""The agent's device (afh/engine/device.py): its browser watched live, and driven by the user when they take over."""

from __future__ import annotations

import asyncio
import base64
import json

import pytest

from afh.engine import device, peers
from afh.engine.tools import browser as br


class FakeTab(br.Tab):
    def __init__(self):
        super().__init__()
        self.sent: list[tuple[str, dict]] = []

    async def send(self, method, params=None, timeout=30):
        self.sent.append((method, params or {}))
        return {}


class FakeEngine:
    running = False

    def is_running(self, sid):
        return self.running


def records(blob: bytes) -> list[tuple[str, object]]:
    out, i = [], 0
    while i < len(blob):
        kind, size = blob[i:i + 1].decode(), int.from_bytes(blob[i + 1:i + 5], "big")
        body = blob[i + 5:i + 5 + size]
        out.append((kind, json.loads(body) if kind == "J" else body))
        i += 5 + size
    return out


@pytest.fixture
def agent(monkeypatch):
    for box in (device.PAUSED, device.HANDED, device.VIEWERS, device.CASTS, device.SEEN):
        box.clear()
    tab = FakeTab()
    home = {"tab": tab}
    monkeypatch.setattr(peers, "main_thread", lambda engine, create=True: "s_agent")
    monkeypatch.setattr(peers, "_browser_tab", lambda sid: home["tab"])
    monkeypatch.setattr(peers, "profile", lambda: {"thread": "s_agent"})
    return home


def test_a_stream_says_where_the_browser_is_then_sends_each_new_picture(agent):
    tab = agent["tab"]

    async def go():
        gen = device.stream(FakeEngine())
        first = records(await gen.__anext__())
        assert first == [("J", {"t": "state", "open": True, "url": "", "working": False, "control": False, "width": 1280, "height": 800, "check": None, "rec": None})]
        assert ("Page.startScreencast", {"format": "jpeg", "quality": device.QUALITY, "maxWidth": 1280, "maxHeight": 800, "everyNthFrame": 1}) in tab.sent
        tab._event("Page.frameNavigated", {"frame": {"url": "https://example.com/a"}})
        tab._event("Page.frameNavigated", {"frame": {"url": "https://ads.example/x", "parentId": "F1"}})  # a frame inside the page: not where it is
        device.activity("s_agent", "Clicking button “Save”", 412.26, 230, "click", count=1)
        tab._event("Page.screencastFrame", {"data": base64.b64encode(b"old").decode(), "sessionId": 7})
        tab._event("Page.screencastFrame", {"data": base64.b64encode(b"\xff\xd8new").decode(), "sessionId": 8})
        got = []
        while len(got) < 4:
            got += records(await gen.__anext__())
        await asyncio.sleep(0.2)
        await gen.aclose()
        return got

    got = asyncio.run(go())
    assert got[0] == ("J", {"t": "url", "url": "https://example.com/a"})
    assert got[1] == ("J", {"t": "act", "what": "Clicking button “Save”", "kind": "click", "x": 412.3, "y": 230.0, "count": 1})
    assert got[2] == ("F", b"\xff\xd8new")  # only the newest picture: a slow reader never gets a queue of old ones
    assert got[3][1]["t"] == "state" and got[3][1]["url"] == "https://example.com/a"  # and the whole state again, with the new address
    assert br.LAST_URL["s_agent"] == "https://example.com/a"
    assert ("Page.screencastFrameAck", {"sessionId": 7}) in tab.sent  # every picture is acknowledged, or the browser stops sending
    assert tab.sent[-1][0] == "Page.stopScreencast" and not device.VIEWERS and not device.CASTS and not tab.taps


def test_the_user_takes_the_wheel_and_their_mouse_and_keys_reach_the_tab(agent):
    tab = agent["tab"]

    async def go():
        with pytest.raises(ValueError, match="Take control first"):
            await device.control(FakeEngine(), {"op": "input", "events": [{"k": "d", "x": 5, "y": 5}]})
        st = await device.control(FakeEngine(), {"op": "take"})
        assert st["control"] is True and "s_agent" in device.PAUSED
        tab.sent.clear()
        await device.control(FakeEngine(), {"op": "input", "events": [
            {"k": "m", "x": 100.5, "y": 50}, {"k": "d", "x": 100, "y": 50, "btn": 0, "n": 1, "b": 1}, {"k": "u", "x": 100, "y": 50, "btn": 0, "n": 1},
            {"k": "w", "x": 9999, "y": -5, "dx": 0, "dy": 240}, {"k": "kd", "key": "a", "code": "KeyA", "vk": 65}, {"k": "ku", "key": "a", "code": "KeyA", "vk": 65},
            {"k": "kd", "key": "a", "code": "KeyA", "vk": 65, "mods": 2}, {"k": "kd", "key": "Enter", "code": "Enter", "vk": 13},
            {"k": "kd", "key": "ArrowDown", "code": "ArrowDown", "vk": 40}, {"k": "t", "text": "pasted"}, {"k": "nonsense"}, "not an event"]})
        await device.control(FakeEngine(), {"op": "nav", "go": "example.com/path"})
        await device.control(FakeEngine(), {"op": "nav", "go": "back"})
        with pytest.raises(ValueError, match="web address"):
            await device.control(FakeEngine(), {"op": "nav", "go": "file:///etc/passwd"})
        st = await device.control(FakeEngine(), {"op": "release"})
        assert st["control"] is False

    asyncio.run(go())
    sent = tab.sent
    assert sent[0] == ("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 100.5, "y": 50.0, "button": "none", "buttons": 0, "modifiers": 0})
    assert sent[1] == ("Input.dispatchMouseEvent", {"type": "mousePressed", "x": 100.0, "y": 50.0, "modifiers": 0, "button": "left", "buttons": 1, "clickCount": 1})
    assert sent[2][1]["type"] == "mouseReleased"
    assert sent[3] == ("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 1280.0, "y": 0.0, "modifiers": 0, "deltaX": 0.0, "deltaY": 240.0})  # kept on the page
    assert sent[4][1]["type"] == "keyDown" and sent[4][1]["text"] == "a" and sent[5][1]["type"] == "keyUp"
    assert sent[6][1]["type"] == "rawKeyDown" and sent[6][1]["commands"] == ["selectAll"] and "text" not in sent[6][1]  # Ctrl+A selects, types nothing
    assert sent[7][1]["text"] == "\r" and sent[8][1]["type"] == "rawKeyDown"
    assert sent[9] == ("Input.insertText", {"text": "pasted"})
    assert sent[10] == ("Page.navigate", {"url": "https://example.com/path"}) and sent[11][1] == {"expression": "history.back()"}
    assert len(sent) == 12
    assert device.handed_back("s_agent").startswith("(The user drove your browser") and device.handed_back("s_agent") == ""  # said once


def test_the_agent_waits_for_its_browser_and_gets_it_back_when_the_user_walks_away(agent, monkeypatch):
    async def go():
        assert await device.wait_turn("s_agent") is True  # nobody has it
        await device.control(FakeEngine(), {"op": "take"})
        me = device.Viewer()
        device.VIEWERS["s_agent"] = {me}  # the user is watching: the agent waits, then gives up
        assert await device.wait_turn("s_agent", limit=0.5) is False and "s_agent" in device.PAUSED
        waiting = asyncio.create_task(device.wait_turn("s_agent", limit=30))
        await asyncio.sleep(0.2)
        await device.control(FakeEngine(), {"op": "release"})  # handed back: the wait ends at once
        assert await asyncio.wait_for(waiting, 2) is True
        assert me.notes[-1] == {"t": "control", "on": False, "away": False}
        await device.control(FakeEngine(), {"op": "take"})
        device.VIEWERS.clear()
        monkeypatch.setattr(device, "AWAY_AFTER", 0.0)  # the window was closed without handing it back
        assert await device.wait_turn("s_agent", limit=30) is True and "s_agent" not in device.PAUSED

    asyncio.run(go())


def test_one_computer_may_ask_another_for_its_device_and_the_relay_lets_it_through():
    from afh import cloud

    assert cloud.PEER_PATH.fullmatch("/api/peer/device") and cloud.PEER_PATH.fullmatch("/api/peer/device/stream")
    assert not cloud.PEER_PATH.fullmatch("/api/peer/device/other")
    assert device.is_agent("") is False
