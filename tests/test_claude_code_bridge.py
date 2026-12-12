"""The Claude subscription, second part: Claude Code's own models, windows and plan usage; AFH's tool servers and
skills handed to it; the context meter from its own count; and Claude Code sessions brought into AFH.

All against tests/fake_claude.py and files made here. No network, no real Claude Code, no sign-in."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest

from afh.engine import ccimport, claudecode
from afh.engine.skills import Skill

from test_claude_code import FAKE, cc, engine_with_claude, lines, run  # noqa: F401 - cc is a fixture
from test_engine_features import home  # noqa: F401 - home is a fixture


def test_models_come_from_claude_code_with_their_windows(home, cc):
    got = asyncio.run(claudecode.models(force=True))
    # "Default" is Claude Code's pointer to another model: not a model of its own
    assert [m["value"] for m in got] == ["opus", "claude-old-1"]
    assert {m["value"]: m["context"] for m in got} == {"opus": 1_000_000, "claude-old-1": 200_000}
    infos = [claudecode.model_info(m) for m in got]
    assert infos[0].name == "Claude Opus 9" and infos[0].variants == ["low", "medium", "high", "max"] and infos[0].context == 1_000_000
    assert infos[1].variants == [] and infos[1].context == 200_000
    # no message was sent for any of it, and the account's details were not kept
    assert not any(x["data"].get("type") == "user" for x in lines(cc) if x["kind"] == "in")
    saved = (Path(home) / "claude-code" / "models.json").read_text(encoding="utf-8")
    assert "someone@example.com" not in saved
    # asked again with the same Claude Code version: the saved list, no new process
    cc.write_text("", encoding="utf-8")
    assert [m["value"] for m in asyncio.run(claudecode.models())] == ["opus", "claude-old-1"]
    assert not [x for x in lines(cc) if x["kind"] == "in"]


def test_plan_usage_from_claude_code(home, cc):
    from afh.engine import usage
    from afh.engine.types import ProviderConfig

    cfg = ProviderConfig(id="claude-code", name="Claude subscription", kind="claude-code", base_url="", auth={"type": "claude-code"})
    out = asyncio.run(usage.report(cfg, force=True))
    assert out["source"] == "live" and out["plan"] == "max"
    assert [(w["label"], w["usedPercent"]) for w in out["windows"]] == [("5-hour", 36.0), ("Weekly", 59.0), ("Weekly · Opus", 77.0)]
    assert all(w["resetsAt"] for w in out["windows"])


class FakeMcp:
    """AFH's tool servers as the bridge sees them."""

    class Srv:
        status, instructions = "connected", "Use add for sums."

    def __init__(self):
        self.calls = []

    def status(self):
        return [{"name": "demo tools", "status": "connected", "tools": ["add"]}, {"name": "off", "status": "failed", "tools": []}]

    def server(self, name):
        return self.Srv() if name == "demo tools" else None

    def raw_tools(self, name):
        return [{"name": "add", "description": "Add two numbers", "inputSchema": {"type": "object", "properties": {"a": {}, "b": {}}}}]

    async def call_raw(self, name, tool, args):
        self.calls.append((name, tool, args))
        return {"content": [{"type": "text", "text": str(args["a"] + args["b"])}, {"type": "image", "data": "AAAA", "mimeType": "image/png"}]}


def test_tool_servers_are_served_to_claude_code(home):
    from fastapi.testclient import TestClient

    from afh import api

    mcp = FakeMcp()
    old = api.engine.mcp
    api.engine.mcp = mcp
    try:
        c = TestClient(api.app)
        url = "/mcp-bridge/demo%20tools"
        # only with the bridge's own key
        assert c.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).status_code == 401
        assert c.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={"authorization": "Bearer nope"}).status_code == 401
        h = {"authorization": f"Bearer {claudecode.BRIDGE_KEY}"}
        init = c.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, headers=h).json()
        assert init["result"]["serverInfo"]["name"] == "demo tools" and init["result"]["instructions"] == "Use add for sums."
        assert c.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h).status_code == 202
        tools = c.post(url, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=h).json()["result"]["tools"]
        assert tools[0]["name"] == "add" and tools[0]["inputSchema"]["type"] == "object"
        out = c.post(url, json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "add", "arguments": {"a": 2, "b": 3}}}, headers=h).json()
        # the server's own answer, pictures included
        assert out["result"]["content"][0]["text"] == "5" and out["result"]["content"][1]["type"] == "image"
        assert mcp.calls == [("demo tools", "add", {"a": 2, "b": 3})]
        gone = c.post("/mcp-bridge/off", json={"jsonrpc": "2.0", "id": 4, "method": "initialize", "params": {}}, headers=h).json()
        assert "not connected" in gone["error"]["message"]
    finally:
        api.engine.mcp = old


def test_a_run_gets_afh_tool_servers_and_skills(home, cc, tmp_path, monkeypatch):
    from afh import api

    project = tmp_path / "proj"
    project.mkdir()
    sk_dir = tmp_path / "skills" / "deploy"
    sk_dir.mkdir(parents=True)
    (sk_dir / "SKILL.md").write_text("---\nname: deploy\ndescription: Ship it\n---\nRun the release.\n", encoding="utf-8")
    (sk_dir / "notes.txt").write_text("extra file", encoding="utf-8")
    own = tmp_path / "own"
    own.mkdir()
    e = engine_with_claude()
    e.mcp = FakeMcp()
    monkeypatch.setitem(api.ACCESS, "port", 8899)
    monkeypatch.setattr(e, "skills_for", lambda d: [
        Skill("deploy", "deploy", "Ship it", str(sk_dir / "SKILL.md"), str(sk_dir), "Run the release.", True, "afh"),
        Skill("mine", "mine", "Claude Code has it", str(own / "SKILL.md"), str(own), "", True, "global:claude")])
    asyncio.run(run(e, project, "hello"))
    args = next(x["data"] for x in lines(cc) if x["kind"] == "args")
    cfg = json.loads(Path(args[args.index("--mcp-config") + 1]).read_text(encoding="utf-8"))
    # only connected servers, at AFH's own local address, with the bridge's key
    assert list(cfg["mcpServers"]) == ["demo_tools"]
    srv = cfg["mcpServers"]["demo_tools"]
    assert srv["url"] == "http://127.0.0.1:8899/mcp-bridge/demo%20tools" and srv["headers"]["Authorization"] == f"Bearer {claudecode.BRIDGE_KEY}"
    plugin = Path(args[args.index("--plugin-dir") + 1])
    assert json.loads((plugin / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["name"] == "afh"
    assert (plugin / "skills" / "deploy" / "SKILL.md").exists() and (plugin / "skills" / "deploy" / "notes.txt").exists()
    # skills Claude Code reads itself are not sent twice
    assert not (plugin / "skills" / "mine").exists()


def test_switch_off_sends_none(home, cc, tmp_path, monkeypatch):
    from afh import api
    import afh.engine.config as provcfg

    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    e.mcp = FakeMcp()
    monkeypatch.setitem(api.ACCESS, "port", 8899)
    provcfg.upsert("claude-code", {"kind": "claude-code", "extra": {"afhTools": False}})
    asyncio.run(run(e, project, "hello"))
    args = next(x["data"] for x in lines(cc) if x["kind"] == "args")
    assert "--mcp-config" not in args and "--plugin-dir" not in args


def test_context_meter_uses_claude_codes_own_count(home, cc, tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    sid = asyncio.run(run(e, project, "write hello.txt then ask me a colour"))
    last = [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"][-1]
    assert last["context"] == {"used": 41_234, "max": 400_000}
    assert any(ev["type"] == "session.context" and ev["data"]["used"] == 41_234 for ev in e.events)
    # Claude Code said 1M before the turn; the real window it learned is kept, and the picker shows it from now on
    from afh.engine import claudecode

    assert claudecode._cached_models()["learned"] == {"claude-haiku-test": 400_000}
    assert e.models["claude-code"][0].context == 400_000 and any(ev["type"] == "model.updated" for ev in e.events)
    assert claudecode.model_info({"value": "haiku", "resolvedModel": "claude-haiku-test", "context": 1_000_000}).context == 400_000


def test_compact_on_a_claude_thread_goes_to_claude_code(home, cc, tmp_path):
    """Claude Code keeps the conversation and compacts it itself: Compact now (and /compact) is handed to it, never
    summarised by AFH (a summary here would change nothing Claude Code reads, and would cost a turn of the plan)."""
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    sid = asyncio.run(run(e, project, "write hello.txt then ask me a colour"))
    summaries = []

    async def no_summary(*a, **k):
        summaries.append(a)
        return "a summary"

    e.maybe_compact = no_summary

    async def compact():
        e.loop = asyncio.get_running_loop()
        assert await e.compact_now(sid) is True
        await asyncio.wait_for(e.runs[sid].task, 30)

    asyncio.run(compact())
    assert (project / "compacted.txt").read_text(encoding="utf-8") == "compact\n" and not summaries
    msgs = e.store.list_messages(sid)
    assert any(m.get("metadata", {}).get("notice") == "compaction" for m in msgs if m.get("type") == "synthetic")
    assert not any(m.get("type") == "compaction" for m in msgs)
    # no reply came, and the meter still shows Claude Code's count after it (on the thread's last answer)
    assert sum(1 for x in lines(cc) if x["kind"] == "in" and x["data"].get("request", {}).get("subtype") == "get_context_usage") == 2
    # Claude Code says its default window after a turn with no reply: the real one learned before stays
    assert claudecode._cached_models()["learned"] == {"claude-haiku-test": 400_000}
    last = [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"][-1]
    assert last["context"]["max"] == 400_000


# ---- Claude Code sessions into AFH ---------------------------------------------------------------


def write_session(root: Path, cwd: Path, sid: str = "aaaaaaaa-1111-2222-3333-444444444444") -> Path:
    folder = root / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))  # where Claude Code files it
    folder.mkdir(parents=True, exist_ok=True)
    rows = [
        {"type": "user", "uuid": "u1", "parentUuid": None, "cwd": str(cwd), "entrypoint": "cli", "gitBranch": "main", "sessionId": sid,
         "timestamp": "2030-01-01T10:00:00Z", "message": {"role": "user", "content": "<system-reminder>ignore me</system-reminder>Fix the build please"}},
        {"type": "attachment", "uuid": "a1", "parentUuid": "u1", "attachment": {"type": "x"}},
        {"type": "assistant", "uuid": "m1", "parentUuid": "a1", "timestamp": "2030-01-01T10:00:05Z",
         "message": {"id": "msg_1", "model": "claude-opus-test", "content": [{"type": "thinking", "thinking": "Look first."}],
                     "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100}}},
        {"type": "assistant", "uuid": "m2", "parentUuid": "m1", "timestamp": "2030-01-01T10:00:06Z",
         "message": {"id": "msg_1", "model": "claude-opus-test", "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "make", "description": "Build"}}]}},
        {"type": "user", "uuid": "r1", "parentUuid": "m2", "timestamp": "2030-01-01T10:00:09Z",
         "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok: built"}]}},
        # a branch the user went back from: not on the current path
        {"type": "assistant", "uuid": "old", "parentUuid": "r1", "timestamp": "2030-01-01T10:00:10Z",
         "message": {"id": "msg_old", "model": "claude-opus-test", "content": [{"type": "text", "text": "ABANDONED"}]}},
        {"type": "assistant", "uuid": "m3", "parentUuid": "r1", "timestamp": "2030-01-01T10:00:11Z",
         "message": {"id": "msg_2", "model": "claude-opus-test", "content": [{"type": "text", "text": "The build passes now."}]}},
        {"type": "user", "uuid": "side", "parentUuid": "m3", "isSidechain": True, "message": {"role": "user", "content": "subagent talk"}},
        {"type": "custom-title", "customTitle": "Fix the build", "sessionId": sid},
    ]
    f = folder / f"{sid}.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return f


def test_sessions_are_listed_and_imported_to_go_on(home, cc, tmp_path, monkeypatch):
    root = tmp_path / "claude-home"
    project = tmp_path / "work"
    project.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(root))
    write_session(root, project)
    write_session(root, tmp_path / "gone", "bbbbbbbb-1111-2222-3333-444444444444")
    (write_session(root, project).parent / "empty.jsonl").write_text(json.dumps({"type": "summary"}) + "\n", encoding="utf-8")

    e = engine_with_claude()
    listed = ccimport.list_sessions(e)
    assert {s["id"] for s in listed} == {"aaaaaaaa-1111-2222-3333-444444444444", "bbbbbbbb-1111-2222-3333-444444444444"}
    one = next(s for s in listed if s["id"].startswith("a"))
    assert one["title"] == "Fix the build" and one["first"] == "Fix the build please" and one["exists"] and one["app"] == "terminal"
    assert not next(s for s in listed if s["id"].startswith("b"))["exists"]

    out = ccimport.import_sessions(e, ["aaaaaaaa-1111-2222-3333-444444444444", "bbbbbbbb-1111-2222-3333-444444444444", "nothere1"])
    assert len(out["imported"]) == 2 and out["failed"][0]["id"] == "nothere1"
    tid = out["imported"][0]["thread"]
    s = e.store.get_session(tid)
    assert s["location"]["directory"] == str(project) and s["title"] == "Fix the build"
    msgs = e.store.list_messages(tid)
    assert [m["type"] for m in msgs] == ["user", "assistant", "assistant"]
    assert msgs[0]["text"] == "Fix the build please"
    parts = msgs[1]["content"]
    assert [p["type"] for p in parts] == ["reasoning", "tool"]
    assert parts[1]["name"] == "shell" and parts[1]["state"]["status"] == "completed" and parts[1]["state"]["content"][0]["text"] == "ok: built"
    assert msgs[2]["content"][0]["text"] == "The build passes now."
    assert "ABANDONED" not in json.dumps(msgs) and "subagent talk" not in json.dumps(msgs)
    cc_meta = e._afh(tid)["claudeCode"]
    assert cc_meta["session"] == "aaaaaaaa-1111-2222-3333-444444444444" and cc_meta["upto"] == msgs[-1]["id"]
    # the one whose folder is gone opens in the home folder and does not claim the old session
    gone = e._afh(out["imported"][1]["thread"])["claudeCode"]
    assert "session" not in gone and out["imported"][1]["folderMissing"]

    # imported once: the list says where it is, and importing again opens it instead
    assert next(s for s in ccimport.list_sessions(e) if s["id"].startswith("a"))["thread"] == tid
    assert ccimport.import_sessions(e, ["aaaaaaaa-1111-2222-3333-444444444444"])["existing"][0]["thread"] == tid
    # nothing runs in a brought thread: AFH's next start never takes it for a run its closing cut off
    assert tid not in e.store.unfinished_sessions(0)

    # the next message resumes that very Claude Code session and sends only the new message
    asyncio.run(run(e, project, "and now the tests", sid=tid))
    args = next(x["data"] for x in lines(cc) if x["kind"] == "args")
    assert args[args.index("--resume") + 1] == "aaaaaaaa-1111-2222-3333-444444444444"
    sent = [x["data"] for x in lines(cc) if x["kind"] == "in" and x["data"].get("type") == "user"]
    assert [b["text"] for b in sent[0]["message"]["content"]] == ["and now the tests"]


def test_import_endpoints(home, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from afh import api

    root = tmp_path / "claude-home"
    project = tmp_path / "work"
    project.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(root))
    write_session(root, project)
    c = TestClient(api.app)
    got = c.get("/api/claude-code/sessions").json()["sessions"]
    assert got[0]["title"] == "Fix the build" and "file" not in got[0]
    from afh import store as appstore

    before = appstore.load_settings()["projects"]
    out = c.post("/api/claude-code/import", json={"ids": [got[0]["id"]]}).json()
    assert out["imported"][0]["messages"] == 3
    # its folder was no project, so the sidebar would never list the thread: import makes it one
    assert out["projectsAdded"] == [str(project.resolve())] and out["imported"][0]["directory"] == str(project)
    assert appstore.load_settings()["projects"] == before + [str(project.resolve())]
    assert c.post("/api/claude-code/import", json={"ids": [got[0]["id"]]}).json()["projectsAdded"] == []
    assert c.post("/api/claude-code/import", json={"ids": []}).status_code >= 400


def test_threads_imported_before_get_their_folders_once(home, cc, tmp_path, monkeypatch):
    from afh import store as appstore
    from afh.engine import ccimport

    e = engine_with_claude()
    folder = tmp_path / "old"
    folder.mkdir()
    gone = tmp_path / "gone"
    meta = {"afh": {"claudeCode": {"importedFrom": "x1"}, "importedFrom": "claude-code"}}
    e.store.create_session(str(folder), title="brought by 1.77.0", metadata=meta)
    e.store.create_session(str(gone), title="folder deleted since", metadata=meta)
    e.store.create_session(str(tmp_path), title="an ordinary thread", metadata={"afh": {"claudeCode": {"session": "y"}}})
    ccimport.show_folders_once(e)
    assert appstore.load_settings()["projects"][-1] == str(folder.resolve())
    assert str(tmp_path.resolve()) not in appstore.load_settings()["projects"]
    # once only: a folder you take out of the list afterwards stays out
    appstore.save_settings({"projects": []})
    ccimport.show_folders_once(e)
    assert appstore.load_settings()["projects"] == []


def test_a_session_belongs_to_the_folder_it_began_in(home, cc, tmp_path, monkeypatch):
    from afh import store as appstore
    from afh.engine import ccimport

    root = tmp_path / "claude-home"
    project = tmp_path / "work"
    later = project / "sub"
    later.mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(root))
    f = write_session(root, project)
    # the work moved to a sub folder later on; the session stays filed (and resumable) under the first one
    assert ccimport._started_in(f, str(later), str(project)) == str(project)
    assert ccimport._started_in(f, str(later)) == str(later)
    # a thread 1.77.0 put in the later folder moves back once, keeping its place in the list
    e = engine_with_claude()
    meta = {"afh": {"claudeCode": {"importedFrom": f.stem, "session": f.stem, "directory": str(later)}, "importedFrom": "claude-code"}}
    s = e.store.create_session(str(later), title="moved", metadata=meta)
    e.store.update_session(s["id"], updated=123)
    ccimport.show_folders_once(e)
    got = e.store.get_session(s["id"])
    assert got["location"]["directory"] == str(project) and got["time"]["updated"] == 123
    assert got["metadata"]["afh"]["claudeCode"]["directory"] == str(project)
    assert str(project.resolve()) in appstore.load_settings()["projects"]


def test_one_conversation_in_many_files_is_listed_once(home, cc, tmp_path, monkeypatch):
    """The Claude app goes on in a new file each time it compacts a conversation; the new file names the ones before
    it. The picker lists that conversation once, by its newest file (the one Claude Code goes on with), even when the
    summary at its start is longer than the part of the file read for the list; a session started from inside it
    in another folder stays a conversation of its own."""
    root = tmp_path / "claude-home"
    project = tmp_path / "work"
    project.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(root))
    old = write_session(root, project)
    new_id = "cccccccc-1111-2222-3333-444444444444"
    rows = [
        {"type": "custom-title", "customTitle": "Fix the build", "sessionId": new_id},
        {"type": "derived-from", "v": 1, "sessionId": new_id,
         "sessions": [{"type": "claude_code_session", "id": old.stem, "via": "compact"}, {"type": "unknown", "id": None, "via": "launch"}]},
        {"type": "system", "subtype": "compact_boundary", "uuid": "b1", "parentUuid": None, "logicalParentUuid": "m3", "cwd": str(project),
         "entrypoint": "claude-desktop", "sessionId": new_id, "timestamp": "2030-01-02T10:00:00Z"},
        {"type": "user", "uuid": "s1", "parentUuid": "b1", "isCompactSummary": True, "timestamp": "2030-01-02T10:00:00Z",
         "message": {"role": "user", "content": "SUMMARY of the build work. " + "x" * (ccimport.HEAD_BYTES + 10)}},
        {"type": "user", "uuid": "u2", "parentUuid": "s1", "timestamp": "2030-01-02T10:01:00Z", "message": {"role": "user", "content": "Now ship it"}},
        {"type": "assistant", "uuid": "m4", "parentUuid": "u2", "timestamp": "2030-01-02T10:01:05Z",
         "message": {"id": "msg_9", "model": "claude-opus-test", "content": [{"type": "text", "text": "Shipped."}]}},
    ]
    new = old.parent / f"{new_id}.jsonl"
    new.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    # started from inside it, in another folder: it names the conversation too
    other = write_session(root, tmp_path / "elsewhere", "dddddddd-1111-2222-3333-444444444444")
    lines_ = other.read_text(encoding="utf-8").splitlines()
    lines_.insert(0, json.dumps({"type": "derived-from", "v": 1, "sessionId": other.stem,
                                 "sessions": [{"type": "claude_code_session", "id": new_id, "via": "launch"}]}))
    other.write_text("\n".join(lines_) + "\n", encoding="utf-8")

    e = engine_with_claude()
    listed = {s["id"]: s for s in ccimport.list_sessions(e)}
    assert set(listed) == {new_id, other.stem}
    assert listed[new_id]["title"] == "Fix the build" and listed[new_id]["parts"] == 2 and listed[new_id]["first"] == "Now ship it"
    assert "parts" not in listed[other.stem]

    # brought in, Claude Code's summary of the earlier part shows where it stood, folded like AFH's own
    out = ccimport.import_sessions(e, [new_id])
    msgs = e.store.list_messages(out["imported"][0]["thread"])
    assert [m["type"] for m in msgs][:2] == ["compaction", "user"] and msgs[0]["text"].startswith("SUMMARY")
    assert e._afh(out["imported"][0]["thread"])["claudeCode"]["session"] == new_id
