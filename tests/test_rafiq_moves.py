"""A face of its own is alive (1.74): the character says how it moves in every moment, the identity tool asks for all
of them, and the three places that play the moves (the engine's names, the Windows page, the phone) know the same ones."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from afh.engine import peers
from afh.engine.types import ToolContext
from test_engine_features import FakeProvider, home, make_engine  # noqa: F401  (fixture and helpers)

ROOT = Path(__file__).resolve().parents[1]
SVG = '<svg viewBox="0 0 120 120"><g class="body"><circle cx="60" cy="70" r="40" fill="#f90"/><g class="eyes"><circle class="eye" cx="48" cy="64" r="5"/><circle class="eye" cx="72" cy="64" r="5"/></g><path class="mouth" d="M50 84 q10 8 20 0"/></g></svg>'
MOVES = {"idle": "hover", "listen": "lean", "think": "orbit", "work": "dash", "talk": "nod", "wait": "tilt", "sleep": "droop",
         "joy": "loop", "oops": "sag", "hello": "zoom", "trail": "jet"}


def run(tool, **input):
    ctx = ToolContext(session_id="s", message_id="m", directory=".", settings={}, permissions=None, snapshots=None, emit=lambda *a, **k: None)  # type: ignore[arg-type]
    return asyncio.run(tool.run(ctx, input))


def test_a_new_face_without_its_moves_is_sent_back(home):  # noqa: F811
    e = make_engine(FakeProvider([]))
    tool = peers.IdentityTool(e)
    out = run(tool, action="change", avatar=SVG, character="a flying hero")
    assert out.is_error and "not a still picture" in out.text and "hello" in out.text
    assert peers.profile()["look"]["avatar"] == ""  # nothing changed yet
    # half of them is not enough, and a made-up move is named
    out = run(tool, action="change", avatar=SVG, moves={"idle": "hover", "joy": "moonwalk"})
    assert out.is_error and "joy: moonwalk" in out.text and "listen" in out.text
    out = run(tool, action="change", avatar=SVG, character="a flying hero", moves=MOVES)
    assert not out.is_error, out.text
    look = peers.profile()["look"]
    assert look["avatar"] and look["moves"] == MOVES and look["character"] == "a flying hero"
    # one moment changed later: the others stay
    out = run(tool, action="change", moves={"joy": "burst"})
    assert not out.is_error
    assert peers.profile()["look"]["moves"] == {**MOVES, "joy": "burst"}
    # back to the built-in body: nothing of the character is left
    run(tool, action="reset")
    assert peers.profile()["look"]["moves"] == {} and peers.profile()["look"]["avatar"] == ""


def test_the_tool_tells_it_that_it_is_alive():
    text = peers.IdentityTool.spec.description
    assert "never a still picture" in text
    for moment in peers.MOVE_STATES:
        assert f"`{moment}`" in text
    assert set(peers.IdentityTool.spec.parameters["properties"]["moves"]["properties"]) == set(peers.MOVE_STATES)
    # no real character is named in what ships
    assert not re.search(r"buzz|lightyear|disney|pixar|mario|sonic", text, re.I)


def names(text: str, start: str) -> list[str]:
    block = text[text.index(start):]
    block = block[:block.index("};")]
    return re.findall(r"[{,\s]'?([a-z]+)'?\s*:", block)


def test_the_page_and_the_phone_know_every_move():
    js = (ROOT / "web" / "js" / "agent.js").read_text(encoding="utf-8")
    css = (ROOT / "web" / "agent.css").read_text(encoding="utf-8")
    dart = (ROOT / "app" / "lib" / "ui" / "rafiq_moves.dart").read_text(encoding="utf-8")
    assert names(js, "export const MOVE_LOOPS = {") == list(peers.MOVE_LOOPS)
    assert names(js, "export const MOVE_ONCE = {") == list(peers.MOVE_ONCE)
    assert names(dart, "const moveLoops = <String, double>{") == list(peers.MOVE_LOOPS)
    assert names(dart, "const moveOnce = <String, int>{") == list(peers.MOVE_ONCE)
    for trail in peers.MOVE_TRAILS:
        assert f'"{trail}"' in js[js.index("export const MOVE_TRAILS"):][:200] and f"'{trail}'" in dart[dart.index("const moveTrails"):][:200]
    for m in peers.MOVE_LOOPS:
        if m != "still":
            assert f"@keyframes mv-{m} " in css, m
            assert f"case '{m}':" in dart, m
    for m in peers.MOVE_ONCE:
        assert f"@keyframes mv1-{m} " in css and f".once-{m} > svg" in css, m
        assert f"case '{m}':" in dart, m
    # the air is the same air
    air = re.search(r"const MOVE_AIR = \[([^\]]+)\]", js).group(1)
    assert set(re.findall(r'"([a-z]+)"', air)) == set(re.findall(r"'([a-z]+)'", re.search(r"const moveAir = \{([^}]+)\}", dart).group(1)))
