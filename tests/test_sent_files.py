"""Files Rafiq sends the user reach his own chat, in both his modes: his `send_file`, and Claude Code's SendUserFile,
which by itself shows only in the Claude app. No network."""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path

from fastapi.testclient import TestClient

from afh.engine import channels, peers, sentfiles, steps

from test_channels import pair, tg  # noqa: F401 - `tg` is a fixture
from test_claude_code import cc, engine_with_claude  # noqa: F401 - `cc` is a fixture
from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture
from test_peers import account, settle  # noqa: F401 - `account` is a fixture

SONG = bytes(range(256)) * 40_000  # 10 MB: more than one piece


def song(tmp_path, name="اغنية جديدة.mp3", data=SONG) -> Path:
    f = tmp_path / name
    f.write_bytes(data)
    return f


def test_his_own_tool_puts_a_song_in_the_chat(account, tmp_path, monkeypatch):
    f = song(tmp_path)
    e = make_engine(FakeProvider([[("send_file", {"files": [str(f)], "caption": "أهي", "why": "ببعتلك الأغنية"})], "وصلت."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        await peers.chat_send(e, "ابعتلي الأغنية")
        await settle(e)
        f.unlink()  # the temporary file is cleaned, and the chat still has it
        return peers.chat_view(e)

    view = asyncio.run(go())
    said = [b for b in view["messages"] if b["role"] == "agent"]
    assert len(said) == 1 and said[0]["text"] == "وصلت."  # the step that sent it and the words are one reply
    got = said[0]["files"]
    assert got[0]["name"] == "اغنية جديدة.mp3" and got[0]["mime"] == "audio/mpeg" and got[0]["size"] == len(SONG) and got[0]["caption"] == "أهي"
    assert Path(got[0]["path"]).read_bytes() == SONG
    assert any(m.get("sent") and m["name"] == "اغنية جديدة.mp3" for m in view["board"]["made"])

    # it plays and saves on any device, with jumps inside it, and nothing outside the conversation is served
    from afh import api

    monkeypatch.setattr(api, "engine", e)
    c = TestClient(api.app, headers={"x-afh-token": api.ACCESS["token"] or ""})
    whole = c.get("/api/agent/file/whole", params={"path": got[0]["path"]})
    assert whole.status_code == 200 and whole.content == SONG and whole.headers["content-type"] == "audio/mpeg"
    assert whole.headers["content-disposition"].startswith("inline") and int(whole.headers["content-length"]) == len(SONG)
    part = c.get("/api/agent/file/whole", params={"path": got[0]["path"]}, headers={"range": "bytes=5000000-"})
    assert part.status_code == 206 and part.content == SONG[5_000_000:] and part.headers["content-range"] == f"bytes 5000000-{len(SONG) - 1}/{len(SONG)}"
    few = c.get("/api/agent/file/whole", params={"path": got[0]["path"]}, headers={"range": "bytes=10-19"})
    assert few.status_code == 206 and few.content == SONG[10:20]
    assert c.get("/api/agent/file/whole", params={"path": got[0]["path"], "save": 1}).headers["content-disposition"].startswith("attachment")
    one = c.get("/api/agent/file/whole", params={"path": got[0]["path"], "at": sentfiles.PIECE})
    assert one.content == SONG[sentfiles.PIECE:2 * sentfiles.PIECE] and one.headers["x-afh-size"] == str(len(SONG))
    other = song(tmp_path, "private.mp3", b"no")
    assert c.get("/api/agent/file/whole", params={"path": str(other)}).status_code == 404
    piece = c.post("/api/agent/file/piece", json={"path": got[0]["path"], "at": 3, "most": 4}).json()
    assert base64.b64decode(piece["data"]) == SONG[3:7] and piece["size"] == len(SONG)
    # the way another of the user's computers asks for it, when he lives on this one
    monkeypatch.setattr(api, "_peer", lambda request: {"id": "c_other"})
    monkeypatch.setattr(peers, "_may_chat", lambda engine: None)
    far = c.post("/api/peer/chat/file", json={"path": got[0]["path"], "at": sentfiles.PIECE, "most": 5}).json()
    assert base64.b64decode(far["data"]) == SONG[sentfiles.PIECE:sentfiles.PIECE + 5] and far["size"] == len(SONG)


def test_a_wrong_path_is_told_to_the_model(account, tmp_path):
    f = song(tmp_path, "ok.txt", b"hi")
    e = make_engine(FakeProvider([[("send_file", {"files": [str(tmp_path / "gone.mp3")]})], [("send_file", {"files": [str(f), str(tmp_path)]})], "Done."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        await peers.chat_send(e, "send it")
        await settle(e)
        return peers.chat_view(e), e.store.list_messages(peers.main_thread(e))

    view, raw = asyncio.run(go())
    parts = [p for m in raw for p in m.get("content") or [] if p.get("type") == "tool"]
    assert parts[0]["state"]["status"] == "error" and "no such file" in parts[0]["state"]["error"]["message"]
    assert parts[1]["state"]["status"] == "completed" and "zip it first" in parts[1]["state"]["content"][0]["text"]
    assert [f["name"] for b in view["messages"] for f in b.get("files") or [] if b["role"] == "agent"] == ["ok.txt"]


def test_what_claude_code_sends_reaches_his_chat(account, cc, tmp_path, monkeypatch):
    f = song(tmp_path, "song.mp3")
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", "send")
    monkeypatch.setenv("FAKE_CLAUDE_SONG", str(f))
    e = engine_with_claude()

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        e.update_session(sid, model={"providerID": "claude-code", "id": "haiku"})
        await e.prompt(sid, "send me the song")
        await asyncio.wait_for(asyncio.shield(e.runs[sid].task), 30)
        f.unlink()
        return peers.chat_view(e)

    view = asyncio.run(go())
    said = [b for b in view["messages"] if b["role"] == "agent"]
    assert said[-1]["text"] == "Here it is." and len(said) == 1
    got = said[0]["files"][0]
    assert got["name"] == "song.mp3" and got["caption"] == "The song you asked for" and Path(got["path"]).read_bytes() == SONG


def test_one_sent_before_afh_kept_them_still_shows_while_the_file_is_there(home, tmp_path):
    f = song(tmp_path, "old.mp3", b"abc")
    part = {"type": "tool", "name": "SendUserFile", "state": {"status": "completed", "input": {"files": [str(f), str(tmp_path / "gone.mp3")], "caption": "c"}, "metadata": {}}}
    assert [(x["name"], x["size"], x["caption"]) for x in sentfiles.of_part(part)] == [("old.mp3", 3, "c")]
    part["state"]["status"] = "error"
    assert sentfiles.of_part(part) == []


def test_his_tool_on_claude_code_is_kept_once(home, tmp_path):
    from types import SimpleNamespace

    from afh.engine import claudecode

    f = song(tmp_path, "a.mp3", b"abc")
    e = make_engine(FakeProvider([]))
    run = SimpleNamespace(engine=e, sid="s1", directory=str(tmp_path), gate=None, session={}, agent=None, last_msg=None, own=[sentfiles.SendFileTool()], own_sent=[])
    e.is_read_only = lambda *a: False
    claudecode.OWN_RUNS["k-send"] = run
    try:
        out = asyncio.run(claudecode.call_own("k-send", "send_file", {"files": [str(f)], "why": "sending"}))
    finally:
        claudecode.OWN_RUNS.pop("k-send")
    assert out["isError"] is False and "a.mp3" in out["content"][0]["text"]
    assert run.own_sent[0][0] == [str(f)] and len(list(sentfiles.folder().iterdir())) == 1


def test_it_reaches_telegram_as_a_song(tg, tmp_path):
    f = song(tmp_path, "t.mp3", b"ID3 song")
    e = make_engine(FakeProvider([[("send_file", {"files": [str(f)], "caption": "for you"})], "There."]))

    async def go():
        from test_channels import message

        e.loop = asyncio.get_running_loop()
        await pair(e)
        sid = peers.main_thread(e)
        await channels.BOT._update(message("send me the song", mid=7))
        await settle(e)
        await channels.BOT.flush(sid)

    asyncio.run(go())
    raw = [b["raw"] for m, b in tg.calls if m == "sendAudio"]
    assert len(raw) == 1 and b"ID3 song" in raw[0] and b"for you" in raw[0] and b't.mp3' in raw[0]


def test_the_step_is_told_in_words():
    assert steps.plain(steps.describe("send_file", {"files": ["C:\\x\\song.mp3"]})) == "Sent you song.mp3"
    assert steps.plain(steps.describe("SendUserFile", {"files": ["/tmp/a b.pdf"]})) == "Sent you a b.pdf"
