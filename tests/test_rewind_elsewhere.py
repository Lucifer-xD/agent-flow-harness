"""Going back in a thread whose conversation another program keeps: the user's own Claude Code, the Antigravity app.

Cutting AFH's messages is not enough there: the program would still answer from what was taken back, and was sent every
earlier message again as if it were new."""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from afh import transfer
from afh.engine import agapp, claudecode

from test_antigravity_app import ag, calls, engine_with_antigravity  # noqa: F401 - ag is a fixture
from test_antigravity_app import run as ag_run
from test_claude_code import cc, engine_with_claude, lines, run  # noqa: F401 - cc is a fixture
from test_engine_features import FakeProvider, home  # noqa: F401

SID = "11111111-2222-3333-4444-555555555555"  # the session the stand-in says it is


@pytest.fixture
def chat(monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", "chat")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-home"))
    project = tmp_path / "proj"
    project.mkdir()
    return project


def record(project, e, sid):
    """Claude Code's own record of the thread's replies, as the real program writes it."""
    d = project.parent / "claude-home" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(project))
    d.mkdir(parents=True, exist_ok=True)
    rows, uid = [], {}
    for i, m in enumerate(x for x in e.store.list_messages(sid) if x.get("ccMessage")):
        uid[m["id"]] = f"line-{i}"
        rows.append({"type": "assistant", "uuid": f"line-{i}", "message": {"id": m["ccMessage"], "content": [{"type": "text", "text": "Hi."}]}})
    (d / f"{SID}.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return uid


def talk(e, project, *texts, sid=None):
    for t in texts:
        sid = asyncio.run(run(e, project, t, mode="full", sid=sid))
    return sid


def users(e, sid):
    return [m for m in e.store.list_messages(sid) if m["type"] == "user"]


def last_start(log):
    return [x["data"] for x in lines(log) if x["kind"] == "args" and "-p" in x["data"]][-1]


def last_words(log):
    said = [x["data"] for x in lines(log) if x["kind"] == "in" and x["data"].get("type") == "user"][-1]
    return [b["text"] for b in said["message"]["content"]]


def test_claude_code_forgets_what_a_rewind_took_back(home, cc, chat):
    e = engine_with_claude()
    sid = talk(e, chat, "one", "two", "three")
    uid = record(chat, e, sid)
    before = e._afh(sid)["claudeCode"]
    first = next(m for m in e.store.list_messages(sid) if m["type"] == "assistant")
    e.revert_stage(sid, users(e, sid)[1]["id"], files=False)
    # changed your mind: the whole conversation is there again, Claude Code's too
    e.revert_clear(sid)
    assert len(users(e, sid)) == 3 and e._afh(sid)["claudeCode"] == before
    # for good this time
    e.revert_stage(sid, users(e, sid)[1]["id"], files=False)
    e.revert_commit(sid)
    talk(e, chat, "two, better", sid=sid)
    args = last_start(cc)
    assert args[args.index("--resume") + 1] == SID and args[args.index("--resume-session-at") + 1] == uid[first["id"]]
    assert "--fork-session" in args  # a copy: what was taken back stays in Claude Code's own list
    assert last_words(cc) == ["two, better"]  # and only the new message goes, not the earlier ones again
    # the next message goes on from there as usual
    talk(e, chat, "four", sid=sid)
    assert "--resume-session-at" not in last_start(cc) and last_words(cc) == ["four"]
    assert [u["text"] for u in users(e, sid)] == ["one", "two, better", "four"]


def test_going_back_to_the_first_message_starts_afresh(home, cc, chat):
    e = engine_with_claude()
    sid = talk(e, chat, "one", "two")
    record(chat, e, sid)
    e.revert_stage(sid, users(e, sid)[0]["id"], files=False)
    talk(e, chat, "a new start", sid=sid)
    assert "--resume" not in last_start(cc) and last_words(cc) == ["a new start"]


def test_without_its_record_it_is_told_what_was_said(home, cc, chat):
    e = engine_with_claude()
    sid = talk(e, chat, "one", "two")  # no record on disk to cut
    e.revert_stage(sid, users(e, sid)[1]["id"], files=False)
    talk(e, chat, "again", sid=sid)
    said = last_words(cc)
    assert "--resume" not in last_start(cc) and said[-1] == "again"
    assert said[0].startswith("This conversation was going on before") and "[user] one" in said[0] and "two" not in said[0]


def test_a_fork_gets_its_own_copy_and_nothing_twice(home, cc, chat):
    e = engine_with_claude()
    sid = talk(e, chat, "one", "two")
    uid = record(chat, e, sid)
    e._patch_afh(sid, origin="agent")
    copy = e.fork_session(sid, before=users(e, sid)[1]["id"])["id"]
    assert "origin" not in e._afh(copy)  # never a second Rafiq
    talk(e, chat, "another way", sid=copy)
    args = last_start(cc)
    assert "--fork-session" in args and args[args.index("--resume-session-at") + 1] in uid.values()
    assert last_words(cc) == ["another way"]


def test_an_edited_history_replaces_what_it_remembers(home, cc, chat):
    e = engine_with_claude()
    sid = talk(e, chat, "my name is Sam", "ok")
    record(chat, e, sid)
    msgs = e.store.list_messages(sid)
    msgs[0]["text"] = "my name is Nour"
    e.replace_messages(sid, msgs)
    talk(e, chat, "who am I?", sid=sid)
    assert "--resume" not in last_start(cc)
    assert "Nour" in last_words(cc)[0] and "Sam" not in last_words(cc)[0] and last_words(cc)[-1] == "who am I?"


def test_another_models_turns_are_told_to_claude_code(home, cc, chat):
    e = engine_with_claude()
    e.providers["fake"].replies = ["The answer is 42."]
    sid = talk(e, chat, "one")
    e.store.update_session(sid, model={"providerID": "fake", "id": "m"})
    asyncio.run(run(e, chat, "what is the answer?", sid=sid))
    e.store.update_session(sid, model={"providerID": "claude-code", "id": "haiku"})
    talk(e, chat, "thanks", sid=sid)
    said = last_words(cc)
    assert "--resume" in last_start(cc) and said[-1] == "thanks" and len(said) == 2
    assert "what is the answer?" in said[0] and "The answer is 42." in said[0]


def test_rafiqs_open_claude_code_is_closed_and_goes_on_from_there(home, cc, chat, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_REMOTE", "1")
    monkeypatch.setattr(claudecode, "remote_name", lambda engine: "Rafiq")
    e = engine_with_claude()
    folders = []

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(chat), model={"providerID": "claude-code", "id": "haiku"}, mode="full")["id"]
        e._patch_afh(sid, origin="agent")

        async def say(text):
            await e.prompt(sid, text)
            await asyncio.wait_for(e.runs[sid].task, 30)
            folders.append(claudecode.runs_dir() / e._afh(sid)["claudeCode"]["standing"]["folder"])

        await say("one")
        await say("two")
        uid = record(chat, e, sid)
        await e.settle(sid)
        e.revert_stage(sid, users(e, sid)[1]["id"], files=False)
        assert "standing" not in e._afh(sid)["claudeCode"] and sid not in claudecode.WATCH  # the one that remembers "two"
        for _ in range(100):
            if not claudecode.Kept(folders[0]).alive():
                break
            await asyncio.sleep(0.05)
        assert not claudecode.Kept(folders[0]).alive()
        await say("two, better")
        return sid, uid

    try:
        sid, uid = asyncio.run(go())
        args = last_start(cc)
        assert args[args.index("--resume-session-at") + 1] == "line-0" and last_words(cc)[-1] == "two, better"
        assert folders[0] == folders[1] != folders[2]
        assert e._afh(sid)["claudeCode"]["remote"]["url"]  # in the Claude app again
    finally:
        for f in set(folders):
            claudecode.Kept(f).kill()


def test_antigravity_starts_a_conversation_that_never_had_it(home, ag, tmp_path):
    e = engine_with_antigravity()
    sid = asyncio.run(ag_run(e, tmp_path, "hello"))
    asyncio.run(ag_run(e, tmp_path, "hello again", sid=sid))
    e.revert_stage(sid, users(e, sid)[1]["id"], files=False)
    asyncio.run(ag_run(e, tmp_path, "hello", sid=sid))
    assert len(calls(ag, "StartCascade")) == 2
    said = calls(ag, "SendUserCascadeMessage")[-1]["items"][0]["text"]
    assert "[user] hello" in said and "hello again" not in said and said.endswith("hello")
    assert agapp and not e._afh(sid)["antigravity"].get("rewound")


def test_a_thread_from_elsewhere_brings_no_session_of_another_computer(home, cc, chat):
    e = engine_with_claude()
    sid = talk(e, chat, "one")
    out = e.export_session(sid)
    for new in (e.import_session(out, str(chat)), transfer.import_session(e, out, str(chat))):
        assert "claudeCode" not in e._afh(new["id"])


def test_rafiqs_chat_goes_back_tries_again_and_puts_back(home, tmp_path):
    """The other way he thinks: straight on a model. The model is sent exactly what is left."""
    from afh.engine import peers
    from test_engine_features import make_engine

    p = FakeProvider(["Hello.", "Mango, noted.", "Zebra, noted.", "Mango again.", "Fresh answer."])
    e = make_engine(p)

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        e.store.update_session(sid, model={"providerID": "fake", "id": "m"})

        async def say(text):
            await peers.chat_send(e, text)
            await asyncio.wait_for(e.runs[sid].task, 30)

        for t in ("hi", "the fruit is mango", "the animal is zebra"):
            await say(t)
        mine = [b for b in peers.chat_view(e)["messages"] if b["role"] == "user"]
        his = [b for b in peers.chat_view(e)["messages"] if b["role"] == "agent"]
        assert peers.chat_view(e)["rewinds"] is True
        # back, then changed your mind
        out = await peers.agent_call(e, "rewind", {"op": "back", "id": mine[2]["id"]})
        assert out["back"] == {"text": "the animal is zebra", "files": 0} and len([b for b in out["messages"] if b["role"] == "user"]) == 2
        out = await peers.agent_call(e, "rewind", {"op": "undo"})
        assert [b["text"] for b in out["messages"] if b["role"] == "user"][-1] == "the animal is zebra"
        # only your own message can be gone back from; its reply can be tried again
        with pytest.raises(ValueError):
            await peers.agent_call(e, "rewind", {"op": "back", "id": his[1]["id"]})
        await peers.agent_call(e, "rewind", {"op": "again", "id": his[1]["id"]})
        await asyncio.wait_for(e.runs[sid].task, 30)
        sent = json.dumps(p.requests[-1].messages, default=str)
        assert "mango" in sent and "zebra" not in sent.lower() and "Mango, noted." not in sent
        with pytest.raises(ValueError):  # a message was sent since: it stays as it is
            await peers.agent_call(e, "rewind", {"op": "undo"})
        assert [b["text"] for b in peers.chat_view(e)["messages"] if b["role"] == "user"] == ["hi", "the fruit is mango"]

    asyncio.run(go())
