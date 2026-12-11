"""1.75: Rafiq tells what is his own from what is AFH's. His prompt has the map, one tool (`me`) shows everything that is
his and where each thing is changed, AFH's API answers a question about one of his things with where it really lives,
and any colour goes in by its code: his own, and the messages' in his chat."""

from __future__ import annotations

import asyncio

import pytest

from afh import cloud
from afh.engine import channels, companion, manage, peers
from afh.engine.types import ToolContext

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture


@pytest.fixture
def box(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cloud, "CONFIG", home / "cloud.json")
    return home


def ctx_of(tmp_path):
    return ToolContext(session_id="s", message_id="m", directory=str(tmp_path), settings={}, permissions=None, snapshots=None, emit=lambda *a, **k: None)


def test_a_colour_is_taken_as_people_write_it(box):
    assert peers.colour("#D97757") == "#d97757" and peers.colour("d97757") == "#d97757" and peers.colour(" #FA0 ") == "#ffaa00"
    assert peers.colour("orange") == "" and peers.colour("#12345") == "" and peers.colour(None) == ""
    look = peers.clean_look({"mine": "D97757", "reply": "#102030", "accent": "#ABC", "body": "FF8800"})
    assert (look["mine"], look["reply"], look["accent"], look["body"]) == ("#d97757", "#102030", "#aabbcc", "#ff8800")
    assert peers.clean_look({"mine": ""}, base=look)["mine"] == ""  # back to following his colour
    assert peers.clean_look({"mine": "orange"}, base=look)["mine"] == "#d97757"  # what is not a colour changes nothing
    assert peers.LOOK["mine"] == "" and peers.LOOK["reply"] == ""


def test_he_colours_the_messages_of_his_own_chat(box, tmp_path):
    e = make_engine(FakeProvider([]))
    tool, ctx = peers.IdentityTool(e), ctx_of(tmp_path)
    r = asyncio.run(tool.run(ctx, {"action": "change", "look": {"mine": "#D97757"}}))
    assert not r.is_error and peers.profile()["look"]["mine"] == "#d97757"
    assert "the user's messages in this chat is #d97757" in r.text and "not AFH's" in r.text
    # a colour's name is sent back to be turned into a code, and nothing changes meanwhile
    r = asyncio.run(tool.run(ctx, {"action": "change", "look": {"mine": "orange", "text": "l"}}))
    assert r.is_error and "mine: orange" in r.text and "#d97757" in r.text
    assert peers.profile()["look"]["mine"] == "#d97757" and peers.profile()["look"]["text"] == "m"
    r = asyncio.run(tool.run(ctx, {"action": "change", "look": {"mine": "", "reply": "1f2a44"}}))
    assert not r.is_error and peers.profile()["look"]["mine"] == "" and peers.profile()["look"]["reply"] == "#1f2a44"
    text = peers.IdentityTool.spec.description
    assert "`mine` the user's message bubbles" in text and "never AFH's own window" in text and "#d97757" in text


def test_his_prompt_tells_him_from_afh(box, monkeypatch):
    e = make_engine(FakeProvider([]))
    text = peers.persona(e)
    assert "# Two things: you, and AFH" in text and "Never look for one inside the other" in text
    assert "your Telegram line is not among AFH's connectors" in text and "ask in one line with the two as the options" in text
    assert text.index("# Two things: you, and AFH") < text.index("# Your job")
    assert "Your Telegram line is not connected" in text
    monkeypatch.setattr(channels, "public", lambda: {"telegram": {"on": True, "bot": "my_bot", "paired": True, "who": "Sam"}})
    assert "connected right now (the user's bot @my_bot)" in peers.persona(e)
    monkeypatch.setattr(channels, "public", lambda: {"telegram": {"on": True, "bot": "my_bot", "paired": False}})
    assert "has not met the user yet" in peers.persona(e)


def test_me_shows_what_is_his_and_sets_how_he_works(box, tmp_path, monkeypatch):
    e = make_engine(FakeProvider([]))
    tool, ctx = peers.MeTool(e), ctx_of(tmp_path)
    shown = asyncio.run(tool.run(ctx, {"action": "show"})).text
    for word in ("Yours, not AFH's", "mine (the user's messages in this chat): follows your colour", "How you talk: funny", "Quiet hours: off",
                 "Your Telegram line: not connected", "You cannot change them", "AFH's, not yours (the afh tool)"):
        assert word in shown, word
    r = asyncio.run(tool.run(ctx, {"action": "set", "personality": "calm", "quiet": {"on": True, "from": "22:00", "to": "07:30"}, "cap": 2, "brief": "08:15"}))
    assert not r.is_error and "Saved, yours (not AFH's)" in r.text
    s = companion.settings()
    assert peers.profile()["personality"] == "calm" and s["quiet"] == {"on": True, "from": "22:00", "to": "07:30"} and s["cap"] == 2 and s["brief"] == "08:15"
    shown = asyncio.run(tool.run(ctx, {"action": "show"})).text
    assert "How you talk: calm" in shown and "Quiet hours: on, 22:00 to 07:30" in shown and "up to 2 a day" in shown
    # what he may do without asking is the user's own to set: it is not among what `set` takes
    before = companion.settings()["rules"]
    r = asyncio.run(tool.run(ctx, {"action": "set", "rules": {"send": "allow"}}))
    assert r.is_error and companion.settings()["rules"] == before
    r = asyncio.run(tool.run(ctx, {"action": "set", "cap": 3, "model": "nope/none"}))
    assert r.is_error and "cap is one of" in r.text and "model:" in r.text and companion.settings()["cap"] == 2
    assert "rules" not in peers.MeTool.spec.parameters["properties"]


def test_me_writes_on_his_telegram_line(box, tmp_path, monkeypatch):
    e = make_engine(FakeProvider([]))
    tool, ctx = peers.MeTool(e), ctx_of(tmp_path)
    r = asyncio.run(tool.run(ctx, {"action": "telegram", "text": "hi"}))
    assert r.is_error and "not connected" in r.text and "not something in AFH's settings" in r.text
    monkeypatch.setattr(channels, "public", lambda: {"telegram": {"on": True, "bot": "my_bot", "paired": False}})
    r = asyncio.run(tool.run(ctx, {"action": "telegram", "text": "hi"}))
    assert r.is_error and "press Start" in r.text
    sent = []

    async def say(text, chat=None, buttons=None):
        sent.append(text)

    monkeypatch.setattr(channels, "public", lambda: {"telegram": {"on": True, "bot": "my_bot", "paired": True, "who": "Sam"}})
    monkeypatch.setattr(channels.BOT, "say", say)
    assert asyncio.run(tool.run(ctx, {"action": "telegram"})).is_error and not sent
    r = asyncio.run(tool.run(ctx, {"action": "telegram", "text": "Testing: do you see me here?"}))
    assert not r.is_error and sent == ["Testing: do you see me here?"] and "@my_bot" in r.text
    assert "connected: the user's bot @my_bot" in asyncio.run(tool.run(ctx, {"action": "show"})).text


def test_afh_says_where_his_own_things_live(box):
    for word in ("telegram", "Telegram bot", "routine", "reminders", "avatar", "quiet hours", "bubble colour"):
        text = manage.guide(word)
        assert "not in AFH's API" in text and "`me` tool" in text, word
    assert "not in AFH's API" not in manage.guide("providers") and "/api/providers" in manage.guide("providers")
    for path in ("/api/agent/chat/companion", "/api/agent/chat/channel", "/api/agent/chat/model", "/api/agent/chat", "/api/agent/call"):
        assert "yours, not AFH's" in manage.denied(path), path
    assert not manage.denied("/api/agent/device") and not manage.denied("/api/settings")
    assert all("/api/agent/chat" not in path for _, path, _ in manage._routes())
    text = manage.AfhTool.spec.description
    assert text.startswith("AFH is the coding app, a different thing from you") and "the `me` tool" in text


def test_rafiq_has_the_tool_and_a_thread_does_not(box):
    e = make_engine(FakeProvider([]))
    s = e.store.get_session(peers.main_thread(e))
    assert "me" in {t.spec.name for t in e.tools_for(s, e.agent_for(s))}
    other = e.create_session(directory=str(box))
    assert "me" not in {t.spec.name for t in e.tools_for(other, e.agent_for(other))}
