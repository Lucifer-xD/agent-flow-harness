"""Back to the original, one part at a time: the user made Rafiq someone else (a name, a face, colours, a way of talking)
and wants one part of that undone without starting him over. Each part goes back on its own, from his page and from his
own tool; what he kept about being that someone goes too, and a note in his conversation tells him it is gone."""

from __future__ import annotations

import asyncio

import pytest

from afh import cloud
from afh.engine import peers
from afh.engine.types import ToolContext

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture


@pytest.fixture
def box(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cloud, "CONFIG", home / "cloud.json")
    return home


def ctx_of(tmp_path):
    return ToolContext(session_id="s", message_id="m", directory=str(tmp_path), settings={}, permissions=None, snapshots=None, emit=lambda *a, **k: None)


def become_echo():
    """Someone else in every part: a name, a body, colours, a page, a way of talking, and the words under his name."""
    return peers.set_profile(name="Echo", personality="pro", look={
        "kind": "robot", "shape": "tall", "eyes": "pill", "body": "#b87333", "body2": "#7a4a1f", "accent": "#b87333", "mine": "#332211",
        "character": "a copper robot", "moves": {"idle": "hover", "trail": "jet"}, "persona": "robot", "text": "l", "talk": "cards", "met": True})


LINES = ["About: Omar runs a koshary shop in Giza", "Preference: wants me to be called Echo and to answer in short lines",
         "Decision (2026-12-20): my look is a copper robot with a jet trail", "Person: Mona calls me at night when the site is down",
         "Project: Zeitoun: landing page for the olive-oil shop", "Preference: \u0627\u0633\u0645\u064a \u0625\u064a\u0643\u0648 \u0639\u0646\u062f\u0647"]


def remember(e, lines=LINES):
    peers.workspace().mkdir(parents=True, exist_ok=True)
    e.set_memory_facts(str(peers.workspace()), list(lines), by="user")


def test_a_new_rafiq_has_nothing_to_put_back(box):
    e = make_engine(FakeProvider([]))
    st = peers.original_state(e)
    assert st == {"changed": [], "lines": [], "name": "Rafiq", "voice": "funny"}
    assert peers.chat_view(e)["original"] == st  # his page reads it from the same place it reads his look
    with pytest.raises(ValueError, match="which part"):
        peers.back_to_original(e, [])
    with pytest.raises(ValueError, match="which part"):
        peers.back_to_original(e, ["everything"])


def test_every_part_goes_back_on_its_own(box):
    e = make_engine(FakeProvider([]))
    become_echo()
    assert peers.original_state(e)["changed"] == ["face", "colours", "name", "page", "voice", "memory"]

    assert peers.back_to_original(e, ["name"]) == {"done": ["name"], "forgotten": []}
    p = peers.profile()
    assert p["name"] == "Rafiq" and p["look"]["kind"] == "robot" and p["look"]["accent"] == "#b87333" and p["personality"] == "pro"

    assert peers.back_to_original(e, ["page"])["done"] == ["page"]
    look = peers.profile()["look"]
    assert (look["text"], look["talk"]) == ("m", "bubbles") and look["kind"] == "robot" and look["met"] is True  # the Meet card stays done

    assert peers.back_to_original(e, ["voice"])["done"] == ["voice"] and peers.profile()["personality"] == "funny"

    # the colours alone: his body keeps its shape
    assert peers.back_to_original(e, ["colours"])["done"] == ["colours"]
    look = peers.profile()["look"]
    assert (look["body"], look["body2"], look["accent"], look["mine"]) == (peers.LOOK["body"], peers.LOOK["body2"], "", "")
    assert look["kind"] == "robot" and look["character"] == "a copper robot" and look["moves"] == {"idle": "hover", "trail": "jet"}

    assert peers.back_to_original(e, ["face"])["done"] == ["face"]
    look = peers.profile()["look"]
    assert all(look[k] == peers.LOOK[k] for k in peers._FACE_KEYS) and look["character"] == "" and look["moves"] == {} and look["persona"] == "cheerful"
    assert peers.original_state(e)["changed"] == []
    assert peers.back_to_original(e, ["face", "name"]) == {"done": [], "forgotten": []}  # already as he came: nothing to say


def test_the_lines_he_kept_about_himself_are_offered_and_only_those_go(box):
    e = make_engine(FakeProvider([]))
    become_echo()
    remember(e)
    offered = peers.original_state(e)["lines"]
    assert offered == [LINES[1], LINES[2], LINES[5]]  # his name, his look, his name in Arabic; never Mona's calls or a project
    # the user unticked one, and asked for a line that was never offered
    r = peers.back_to_original(e, ["memory"], forget=[LINES[1], LINES[0]])
    assert r == {"done": ["memory"], "forgotten": [LINES[1]]}
    left = peers.memory_facts(e)
    assert LINES[0] in left and LINES[1] not in left and LINES[2] in left and peers.profile()["look"]["character"] == ""
    assert peers.profile()["name"] == "Echo" and peers.profile()["look"]["kind"] == "robot"  # the rest of him stays
    # with no list, every offered line goes
    assert peers.back_to_original(e, ["memory"])["forgotten"] == [LINES[2], LINES[5]]
    assert peers.memory_facts(e) == [LINES[0], LINES[3], LINES[4]]
    # his name back: a line that said "Echo" is no longer about him, so nothing more is offered
    peers.back_to_original(e, ["name"])
    assert peers.original_state(e)["lines"] == [] and "memory" not in peers.original_state(e)["changed"]


def test_he_is_told_in_his_conversation_and_stops_being_the_character(box):
    e = make_engine(FakeProvider([]))
    sid = peers.main_thread(e)
    become_echo()
    assert 'Right now you are a copper robot' in peers.persona(e)
    peers.back_to_original(e, ["colours", "page"])
    assert not [m for m in e.store.list_messages(sid) if m.get("type") == "synthetic"]  # colours and the page need no word
    peers.back_to_original(e, ["face", "name", "voice"])
    notes = [m for m in e.store.list_messages(sid) if m.get("type") == "synthetic"]
    assert len(notes) == 1 and notes[0]["metadata"]["label"] == "Back to the original · face and body, name, way of talking"
    text = notes[0]["text"]
    assert 'no longer "Echo"' in text and 'the character "a copper robot" is gone' in text and "do not speak, sign or act as that character" in text
    assert "Right now you are" not in peers.persona(e)
    row = [m for m in peers.chat_view(e)["messages"] if m.get("role") == "note"]
    # the user sees one short line in the chat, and each app names its parts in its own language
    assert row and row[-1]["text"].startswith("Back to the original") and row[-1]["kind"] == "original" and row[-1]["parts"] == ["face", "name", "voice"]


def test_his_page_asks_down_the_same_road_as_start_over(box):
    e = make_engine(FakeProvider([]))
    become_echo()
    remember(e)
    view = asyncio.run(peers.companion_call(e, "reset", {"what": "original", "parts": ["name", "memory"], "forget": [LINES[2]]}))
    assert view["profile"]["name"] == "Rafiq" and view["profile"]["look"]["kind"] == "robot"
    assert LINES[2] not in view["memory"] and view["original"]["lines"] == [LINES[1], LINES[5]]  # the lines left unticked are still offered
    assert view["original"]["changed"] == ["face", "colours", "page", "voice", "memory"]
    with pytest.raises(ValueError, match="browser, original or all"):
        asyncio.run(peers.companion_call(e, "reset", {"what": "face"}))
    with pytest.raises(ValueError, match="which part"):
        asyncio.run(peers.companion_call(e, "reset", {"what": "original"}))


def test_he_puts_one_part_back_himself_when_asked(box, tmp_path):
    e = make_engine(FakeProvider([]))
    sid = peers.main_thread(e)
    become_echo()
    remember(e)
    tool, ctx = peers.IdentityTool(e), ctx_of(tmp_path)
    r = asyncio.run(tool.run(ctx, {"action": "reset", "parts": ["name"]}))
    assert not r.is_error and "Back to how you came: name" in r.text
    assert peers.profile()["name"] == "Rafiq" and peers.profile()["look"]["kind"] == "robot"
    # his own tool never takes lines out of the memory by itself: it shows them, and he judges each one
    r = asyncio.run(tool.run(ctx, {"action": "reset", "parts": ["memory", "voice"]}))
    assert "what he kept about it" in r.text and "way of talking" in r.text and LINES[2] in r.text and "memory tool" in r.text
    assert LINES[2] in peers.memory_facts(e) and peers.profile()["look"]["character"] == "" and peers.profile()["personality"] == "funny"
    assert not [m for m in e.store.list_messages(sid) if m.get("type") == "synthetic"]  # he did it himself: no note to himself
    assert asyncio.run(tool.run(ctx, {"action": "reset", "parts": ["name"]})).text.startswith("Those were already as you came")
    assert asyncio.run(tool.run(ctx, {"action": "reset", "parts": ["hat"]})).is_error
    # with no parts it is what it always was: the whole look, the name kept
    peers.set_profile(name="Echo")
    r = asyncio.run(tool.run(ctx, {"action": "reset"}))
    assert not r.is_error and peers.profile()["name"] == "Echo" and peers.profile()["look"]["kind"] == "box"
    text = peers.IdentityTool.spec.description
    assert "with `parts`, only those go back" in text and "face, colours, name, page, voice, memory" in text
    assert peers.IdentityTool.spec.parameters["properties"]["parts"]["items"]["enum"] == list(peers.ORIGINAL_PARTS)
