"""The Claude subscription: AFH runs the user's own Claude Code and shows what it does as AFH's own thread.

Everything runs against tests/fake_claude.py, a stand-in that speaks Claude Code's print-mode stream. No network, no
real Claude Code, no sign-in."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest

from afh.engine import claudecode
from afh.engine.types import ModelInfo, ProviderConfig

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - home is a fixture

FAKE = str(Path(__file__).with_name("fake_claude.py"))


@pytest.fixture
def cc(monkeypatch, tmp_path):
    log = tmp_path / "claude-log.jsonl"
    monkeypatch.setenv("AFH_CLAUDE_BIN", FAKE)
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", "work")
    return log


def engine_with_claude():
    e = make_engine(FakeProvider([]))
    e.providers["claude-code"] = claudecode.ClaudeCodeProvider(ProviderConfig(id="claude-code", name="Claude subscription", kind="claude-code", base_url=""))
    e.models["claude-code"] = [ModelInfo(id="haiku", name="Claude Haiku", context=200_000, output=64_000, tools=True)]
    return e


def lines(log: Path) -> list[dict]:
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


async def answer_cards(e, picks):
    """Answer every card the run shows: approvals with "once", questions with the next pick."""
    seen = set()
    while True:
        for rid, req in list(e.pending.items()):
            if rid in seen:
                continue
            seen.add(rid)
            if req.action == "question":
                req.reply("answer", None, [{"selected": [picks.pop(0)], "other": ""}])
            else:
                req.reply("once", None)
        await asyncio.sleep(0.01)


async def run(e, project, text, mode="ask", sid=None, picks=("Blue",)):
    e.loop = asyncio.get_running_loop()
    if sid is None:
        sid = e.create_session(str(project), model={"providerID": "claude-code", "id": "haiku"}, mode=mode)["id"]
    helper = asyncio.create_task(answer_cards(e, list(picks)))
    try:
        await e.prompt(sid, text)
        await asyncio.wait_for(e.runs[sid].task, 30)
    finally:
        helper.cancel()
    return sid


def test_a_turn_shows_as_an_afh_thread(home, cc, tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    sid = asyncio.run(run(e, project, "write hello.txt then ask me a colour"))

    # the program got the user's own model and the documented stream flags, in the thread's folder
    args = next(x["data"] for x in lines(cc) if x["kind"] == "args")
    assert args[:1] == ["-p"] and "--model" in args and args[args.index("--model") + 1] == "haiku"
    assert {"--input-format", "--output-format", "--permission-prompt-tool"} <= set(args) and "--resume" not in args
    sent = [x["data"] for x in lines(cc) if x["kind"] == "in"]
    assert sent[0]["request"]["subtype"] == "initialize"
    assert sent[1]["type"] == "user" and sent[1]["message"]["content"][0]["text"] == "write hello.txt then ask me a colour"

    # the file was written after the user allowed it, and the card had the diff
    assert (project / "hello.txt").read_text(encoding="utf-8") == "hello from claude\n"
    asked = [ev for ev in e.events if ev["type"] == "permission.asked"]
    assert asked and asked[0]["data"]["action"] == "edit" and asked[0]["data"]["metadata"]["files"][0]["status"] == "added"

    msgs = [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"]
    assert len(msgs) == 4 and all(m["via"] == "claude-code" for m in msgs)
    first = msgs[0]["content"]
    assert [p["type"] for p in first] == ["reasoning", "text", "tool"]
    assert first[0]["text"] == "Let me plan this." and first[1]["text"] == "I'll write the file."
    write = first[2]
    # Claude Code's Write shows as AFH's write card, with AFH's field names and a diff
    assert write["name"] == "write" and write["state"]["status"] == "completed"
    assert write["state"]["input"]["path"].endswith("hello.txt") and write["state"]["input"]["content"] == "hello from claude\n"
    assert write["state"]["metadata"]["files"][0]["additions"] == 1
    # streamed input was renamed on the fly too
    streamed = "".join(ev["data"]["delta"] for ev in e.events if ev["type"] == "session.tool.input.delta" and ev["data"]["id"] == "tu_write")
    assert json.loads(streamed)["path"].endswith("hello.txt")

    # the question went to an AFH question card and the answer back to Claude Code
    q = msgs[1]["content"][0]
    assert q["name"] == "question" and q["state"]["status"] == "completed"
    reply = next(x for x in sent if x.get("type") == "control_response" and x["response"]["response"].get("updatedInput", {}).get("answers"))
    assert reply["response"]["response"]["updatedInput"]["answers"] == {"Which colour?": "Blue"}
    # kept with the step in AFH's own shape, one per question, the way the pages and Rafiq read answers (1.81.1)
    assert q["state"]["metadata"]["answers"] == [{"selected": ["Blue"], "other": ""}], q["state"]["metadata"]

    # the to-do list is AFH's own list
    todos = e.todos(sid)
    assert [t["content"] for t in todos] == ["Write the file", "Pick a colour"] and todos[1]["status"] == "in_progress"

    # the answer, the usage (no cost: the plan pays), and Claude Code's conversation kept for the next turn
    assert msgs[3]["content"][0]["text"] == "Done. You picked Blue."
    assert msgs[0]["tokens"]["input"] == 100 and msgs[0]["tokens"]["cache"]["read"] == 50 and msgs[0]["tokens"]["output"] == 40
    assert e._afh(sid)["claudeCode"]["session"] == "11111111-2222-3333-4444-555555555555"
    assert any(ev["type"] == "session.execution.succeeded" for ev in e.events)

    # the next message resumes the same Claude Code conversation and sends only the new message
    cc.write_text("", encoding="utf-8")
    asyncio.run(run(e, project, "thanks", sid=sid, picks=("Red",)))
    args = next(x["data"] for x in lines(cc) if x["kind"] == "args")
    assert args[args.index("--resume") + 1] == "11111111-2222-3333-4444-555555555555"
    user = [x["data"] for x in lines(cc) if x["kind"] == "in" and x["data"].get("type") == "user"]
    assert [b["text"] for b in user[0]["message"]["content"]] == ["thanks"]


def test_a_refused_edit_goes_back_as_a_denial(home, cc, tmp_path, monkeypatch):
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(project), model={"providerID": "claude-code", "id": "haiku"}, mode="ask")["id"]

        async def refuse():
            while True:
                for req in list(e.pending.values()):
                    req.reply("reject", "not now")
                await asyncio.sleep(0.01)

        h = asyncio.create_task(refuse())
        await e.prompt(sid, "write it")
        await asyncio.wait_for(e.runs[sid].task, 30)
        h.cancel()
        return sid

    sid = asyncio.run(go())
    assert not (project / "hello.txt").exists()
    deny = next(x["data"] for x in lines(cc) if x["kind"] == "in" and x["data"].get("type") == "control_response")
    assert deny["response"]["response"]["behavior"] == "deny"
    tool = next(p for m in e.store.list_messages(sid) if m.get("type") == "assistant" for p in m["content"] if p.get("type") == "tool")
    assert tool["state"]["status"] == "error"


def test_full_access_needs_no_card(home, cc, tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    asyncio.run(run(e, project, "go", mode="full"))
    assert (project / "hello.txt").exists()
    assert not [ev for ev in e.events if ev["type"] == "permission.asked" and ev["data"]["action"] != "question"]


def test_signed_out_says_how_to_sign_in(home, cc, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", "signed-out")
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    sid = asyncio.run(run(e, project, "hi"))
    failed = [ev for ev in e.events if ev["type"] == "session.execution.failed"]
    assert failed and "not signed in" in failed[0]["data"]["error"]["message"]
    assert e.store.get_session(sid)


def test_status_keeps_no_address(cc):
    st = asyncio.run(claudecode.status())
    assert st["installed"] and st["signedIn"] and st["plan"] == "max" and st["version"] == "9.9.9"
    assert "example.com" not in json.dumps(st)


def test_stream_renaming_waits_for_whole_keys():
    tr = claudecode._Translator("Edit")
    raw = json.dumps({"file_path": "a.py", "old_string": "x", "new_string": "y", "replace_all": True})
    got = "".join(tr.feed(raw[i:i + 3]) for i in range(0, len(raw), 3)) + tr.finish()
    assert json.loads(got) == {"path": "a.py", "oldString": "x", "newString": "y", "replaceAll": True}


def test_titles_cost_no_turn_of_the_plan(home, cc, tmp_path):
    from afh.engine.core import Engine

    e = engine_with_claude()
    e.after_run = Engine.after_run.__get__(e)
    calls = []

    async def no_complete(*a, **k):
        calls.append(a)
        return "should not be used"

    e._complete = no_complete
    project = tmp_path / "proj"
    project.mkdir()

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(project), model={"providerID": "claude-code", "id": "haiku"}, mode="full")["id"]
        await e.make_title(e.store.get_session(sid)) if hasattr(e, "make_title") else None
        return sid

    asyncio.run(go())
    assert not calls


def test_the_subscription_goes_to_every_device_with_its_own_list():
    """It holds no sign-in, so it travels with the set; each device lists the models its own Claude Code offers."""
    from afh.engine import share, sync

    entry = {"id": "claude-code", "kind": "claude-code", "catalog": "claude-code", "auth": {"type": "claude-code"}, "fetched": [{"id": "haiku"}]}
    assert sync._syncs("claude-code", entry) and "fetched" not in sync.shared_entry(entry)
    import afh.engine.config as provcfg

    real = provcfg.entry
    provcfg.entry = lambda pid: {"id": pid, "kind": "claude-code", "catalog": "claude-code", "hidden": ["claude-old-1"],
                                 "accounts": [{"id": "a1", "auth": {"type": "claude-code", "via": "claude-code"}, "label": "max"}], "active": "a1"}
    try:
        # shared only once the user accepted the warning, and then without any account in it
        with pytest.raises(share.ShareRisk) as risk:
            share.bundle("claude-code")
        assert "banned" in risk.value.warning
        b = share.bundle("claude-code", accept_risk=True)
        assert "accounts" not in b["provider"] and "active" not in b["provider"]
        assert b["secrets"] is False  # the code says so too: no sign-in travels
        assert b["provider"]["hidden"] == ["claude-old-1"]
        out = share.decode(share.export("claude-code", accept_risk=True)["code"])
        assert out["provider"]["kind"] == "claude-code" and not out["provider"].get("accounts")
    finally:
        provcfg.entry = real


def test_share_endpoint_asks_first(home, monkeypatch):
    from fastapi.testclient import TestClient

    import afh.engine.config as provcfg
    from afh import api

    monkeypatch.setattr(provcfg, "entry", lambda pid: {"id": pid, "kind": "claude-code", "accounts": []})
    c = TestClient(api.app)
    h = {"authorization": f"Bearer {api.ACCESS['token']}"} if api.ACCESS.get("token") else {}
    r = c.post("/api/providers/claude-code/share", json={"secrets": True}, headers=h)
    assert r.status_code == 409 and r.json()["needsAccept"]
    r = c.post("/api/providers/claude-code/share", json={"secrets": True, "acceptRisk": True}, headers=h)
    assert r.status_code == 200 and r.json()["code"]


def test_rafiq_runs_on_it_with_his_own_tools_and_instructions(home, cc, tmp_path, monkeypatch):
    """Rafiq on Claude keeps his hands: his own AFH tools reach Claude Code as one more tool server for that run only,
    and his instructions (who he is, his memory) go with --append-system-prompt-file."""
    from afh import api

    monkeypatch.setitem(api.ACCESS, "port", 47999)
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    e.loop = None

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(project), model={"providerID": "claude-code", "id": "haiku"}, mode="ask")["id"]
        e._patch_afh(sid, origin="agent")
        seen = {}
        real = claudecode.mcp_config

        def spy(engine, own=None):
            path = real(engine, own)
            seen["own"], seen["cfg"] = own, json.loads(Path(path).read_text(encoding="utf-8")) if path else None
            seen["tools"] = [t["name"] for t in claudecode.own_specs(own)] if own else []
            return path

        monkeypatch.setattr(claudecode, "mcp_config", spy)
        helper = asyncio.create_task(answer_cards(e, ["Blue"]))
        try:
            await e.prompt(sid, "hi")
            await asyncio.wait_for(e.runs[sid].task, 30)
        finally:
            helper.cancel()
        return sid, seen

    sid, seen = asyncio.run(go())
    assert not [ev for ev in e.events if ev["type"] == "session.execution.failed"]
    args = next(x["data"] for x in lines(cc) if x["kind"] == "args")
    prompt = Path(args[args.index("--append-system-prompt-file") + 1])
    assert "You are Rafiq, inside AFH" in prompt.read_text(encoding="utf-8") and "mcp__afh__browser" in prompt.read_text(encoding="utf-8")
    server = seen["cfg"]["mcpServers"][claudecode.OWN]
    assert server["url"] == f"http://127.0.0.1:47999/mcp-own/{seen['own']}" and server["headers"]["Authorization"].endswith(claudecode.BRIDGE_KEY)
    # his own tools are there, the ones Claude Code has its own of are not
    assert {"memory", "trigger", "vault", "afh", "me"} <= set(seen["tools"])
    assert not set(seen["tools"]) & {"read", "write", "edit", "shell", "glob", "grep", "webfetch", "todo", "question"}
    # the key opens nothing once the run is over
    assert seen["own"] not in claudecode.OWN_RUNS and claudecode.own_specs(seen["own"]) == []


def test_an_ordinary_thread_gets_no_rafiq_tools(home, cc, tmp_path, monkeypatch):
    from afh import api

    monkeypatch.setitem(api.ACCESS, "port", 47999)
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    asyncio.run(run(e, project, "write hello.txt then ask me a colour"))
    args = next(x["data"] for x in lines(cc) if x["kind"] == "args")
    assert "--append-system-prompt-file" not in args
    if "--mcp-config" in args:
        assert claudecode.OWN not in json.loads(Path(args[args.index("--mcp-config") + 1]).read_text(encoding="utf-8"))["mcpServers"]


def test_rafiqs_tool_runs_in_afh_with_the_threads_rules(home, tmp_path):
    """A tool call Claude Code makes on Rafiq's tool server runs in AFH: the tool asks the thread's rules itself, a
    screenshot comes back as an MCP image, a refusal as an error Claude Code reads."""
    from types import SimpleNamespace

    from afh.engine.types import PermissionDenied, ToolResult, ToolSpec

    class Snap:
        spec = ToolSpec(name="browser", description="the browser the user watches", parameters={"type": "object", "properties": {"url": {"type": "string"}}})

        async def run(self, ctx, inp):
            await ctx.permissions.require("web", [inp["url"]], {"url": inp["url"]})
            return ToolResult(text=f"opened {inp['url']}", images=["data:image/png;base64,AAAA"])

    asked = []

    class Gate:
        def __init__(self, allow):
            self.allow = allow

        async def require(self, action, resources, metadata=None):
            asked.append((action, resources))
            if not self.allow:
                raise PermissionDenied("Not on that site")

    e = make_engine(FakeProvider([]))
    session = {"id": "ses_x", "location": {"directory": str(tmp_path)}, "permissions": [], "metadata": {}}
    for allow, key in ((True, "k-yes"), (False, "k-no")):
        claudecode.OWN_RUNS[key] = SimpleNamespace(engine=e, own=[Snap()], sid="ses_x", session=session, directory=str(tmp_path),
                                                  gate=Gate(allow), agent=e.agent_for(session) if hasattr(e, "agent_for") else None, last_msg=None)
    try:
        assert claudecode.own_specs("k-yes")[0]["inputSchema"]["properties"]["url"]["type"] == "string"
        ok = asyncio.run(claudecode.call_own("k-yes", "browser", {"url": "https://example.com"}))
        assert ok["isError"] is False and ok["content"][0]["text"] == "opened https://example.com"
        assert ok["content"][1] == {"type": "image", "data": "AAAA", "mimeType": "image/png"}
        no = asyncio.run(claudecode.call_own("k-no", "browser", {"url": "https://example.com"}))
        assert no["isError"] is True and "did not allow" in no["content"][0]["text"]
        assert asked == [("web", ["https://example.com"])] * 2
        gone = asyncio.run(claudecode.call_own("k-gone", "browser", {"url": "x"}))
        assert gone["isError"] is True
    finally:
        claudecode.OWN_RUNS.pop("k-yes", None)
        claudecode.OWN_RUNS.pop("k-no", None)
    assert claudecode.afh_name("mcp__afh__browser") == "browser" and claudecode.afh_name("Bash") == "shell"


def test_sessions_it_starts_do_not_claim_another_app(monkeypatch):
    from afh.engine import claudecode

    for k in list(os.environ):
        if k.startswith(("CLAUDE", "ANTHROPIC_")):
            monkeypatch.delenv(k)  # the suite itself may run inside a Claude Code session
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/mine")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://mine")
    assert claudecode._env()["CLAUDE_CONFIG_DIR"] == "/mine"  # your own settings stay when AFH was started normally
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "claude-desktop")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "the-parents")
    env = claudecode._env()
    assert not [k for k in env if k.startswith(("CLAUDE", "ANTHROPIC_"))] and "PATH" in env


def test_claude_code_keeps_working_while_afh_is_closed(home, cc, tmp_path):
    """1.77.4: AFH closes mid-turn (an update): Claude Code goes on with its keeper, the question it asks meanwhile
    waits, and the AFH that starts next shows what it did, once, and answers it."""
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()

    async def first():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(project), model={"providerID": "claude-code", "id": "haiku"}, mode="ask")["id"]
        await e.prompt(sid, "write hello.txt then ask me a colour")
        run_ = e.runs[sid]
        for _ in range(200):  # the first approval card: Claude Code waits on it
            if e.pending:
                break
            await asyncio.sleep(0.05)
        assert e.pending and run_.keeps()
        # AFH closes now (engine.stop): nothing stopped, nothing answered
        await e.stop()
        await asyncio.wait_for(asyncio.shield(run_.task), 10)
        e.pending.clear()
        return sid, run_.proc.folder

    sid, folder = asyncio.run(first())
    assert sid not in e.runs and folder.exists()
    kept = claudecode.Kept(folder)
    assert kept.alive()  # the keeper, and Claude Code with it, still there
    assert not (project / "hello.txt").exists()  # still waiting on the user's yes

    async def again():  # the next AFH
        e.loop = asyncio.get_running_loop()
        assert claudecode.reattach_all(e) == [sid]
        helper = asyncio.create_task(answer_cards(e, ["Blue"]))
        try:
            await asyncio.wait_for(e.runs[sid].task, 30)
        finally:
            helper.cancel()

    asyncio.run(again())
    assert (project / "hello.txt").read_text(encoding="utf-8") == "hello from claude\n"
    msgs = [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"]
    assert len(msgs) == 4  # every step once: none doubled by showing them again
    assert msgs[0]["content"][2]["state"]["status"] == "completed"
    assert any((m.get("metadata") or {}).get("notice") == "resume" for m in e.store.list_messages(sid))
    assert not folder.exists()  # all shown: the keeper's folder is gone


def test_a_run_whose_keeper_went_down_with_afh_is_picked_up_again(home, cc, tmp_path):
    """1.81.1 on the server: systemd stops every process of the service on a restart, the keeper and Claude Code too.
    The next AFH said "Claude Code kept working", then "Claude Code stopped (exit -1)", and the user's message was never
    answered. Now a keeper that is gone without a word of how it ended is not come back to: the thread is resumed, on
    Claude Code's own conversation."""
    import os
    import signal

    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()

    async def first():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(project), model={"providerID": "claude-code", "id": "haiku"}, mode="ask")["id"]
        await e.prompt(sid, "write hello.txt then ask me a colour")
        run_ = e.runs[sid]
        for _ in range(200):
            if e.pending:
                break
            await asyncio.sleep(0.05)
        assert e.pending and run_.keeps()
        await e.stop()
        await asyncio.wait_for(asyncio.shield(run_.task), 10)
        e.pending.clear()
        return sid, run_.proc.folder

    sid, folder = asyncio.run(first())
    state = claudecode.Kept(folder).state()
    for pid in (state.get("child"), state.get("pid")):  # what systemd does to the whole service on a restart
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (OSError, TypeError, ValueError):
            pass
    for _ in range(100):
        if not claudecode.Kept(folder).alive():
            break
        import time

        time.sleep(0.05)
    (folder / "exit.json").unlink(missing_ok=True)
    assert not claudecode.Kept(folder).alive()

    async def again():
        e.loop = asyncio.get_running_loop()
        resumed = await e.resume_interrupted()
        assert sid in resumed and not folder.exists()  # resumed like any cut-off run, not "came back" to
        helper = asyncio.create_task(answer_cards(e, ["Blue"]))
        try:
            await asyncio.wait_for(e.runs[sid].task, 30)
        finally:
            helper.cancel()

    asyncio.run(again())
    notices = [(m.get("metadata") or {}).get("label", "") for m in e.store.list_messages(sid) if m.get("type") == "synthetic"]
    assert any("picking up where it left off" in n for n in notices)
    assert not any("kept working" in n for n in notices)
    last = [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"][-1]
    assert not last.get("error"), last.get("error")  # no "Claude Code stopped (exit -1)"
    args = next(x["data"] for x in reversed(lines(cc)) if x["kind"] == "args")
    assert "--resume" in args  # on its own conversation


def test_the_whole_set_up_from_an_app_by_link_and_code(home, cc, tmp_path, monkeypatch):
    """A server has no screen: AFH runs Claude Code's own sign-in, the app shows its link, the user gives the code
    back, and the plan's models are there without another step."""
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", "signed-out")
    monkeypatch.setenv("FAKE_CLAUDE_SIGNED", str(tmp_path / "signed"))
    monkeypatch.setattr(claudecode, "LOGIN", None)
    monkeypatch.setattr(claudecode, "SETUP", {"installing": False, "installError": "", "window": 0.0, "connect": False})
    e = make_engine(FakeProvider([]))

    async def until(ok):
        for _ in range(200):
            st = await claudecode.setup(e, {"op": "status"})
            if ok(st):
                return st
            await asyncio.sleep(0.05)
        raise AssertionError(f"never got there: {st.get('login')}")

    async def go():
        st = await claudecode.setup(e, {"op": "status"})
        assert st["installed"] and not st["signedIn"] and not st["connected"] and st["login"] is None
        await claudecode.setup(e, {"op": "start", "link": True})
        st = await until(lambda s: (s["login"] or {}).get("state") == "link")
        assert st["login"]["url"].startswith("https://claude.ai/oauth/authorize")
        await claudecode.setup(e, {"op": "code", "code": "WRONG"})
        st = await until(lambda s: s["login"]["state"] == "link" and s["login"]["error"])
        assert "didn't take that code" in st["login"]["error"] and not st["signedIn"]
        await claudecode.setup(e, {"op": "code", "code": " GOOD#abc \n"})
        st = await until(lambda s: s["login"]["state"] == "done")
        assert st["signedIn"] and st["connected"] and st["plan"] == "max"
        with pytest.raises(ValueError):
            await claudecode.setup(e, {"op": "code", "code": "GOOD#abc"})  # that sign-in is over
        # the sign-in's own task may still be fetching the plan's models: it ends here, not under a closing loop
        await asyncio.gather(*claudecode.LOGIN.tasks, return_exceptions=True)
        return st

    st = asyncio.run(go())
    assert "GOOD" not in json.dumps(st) and "example.com" not in json.dumps(st)
    from afh.engine import config as provcfg

    assert "claude-code" in (provcfg.load().get("providers") or {})


def test_rafiqs_machine_is_set_up_through_his_own_door(home, cc, monkeypatch):
    """From another computer the same steps go through the agent's `login` request, which the relay already lets pass."""
    from afh.engine import peers

    monkeypatch.setattr(claudecode, "LOGIN", None)
    e = make_engine(FakeProvider([]))
    got = asyncio.run(peers.plan_login(e, {"plan": "claude", "op": "status"}))
    assert got["claude"]["installed"] and got["claude"]["signedIn"] and got["claude"]["login"] is None


def test_rafiqs_claude_code_stays_open_in_the_claude_app(home, cc, tmp_path, monkeypatch):
    """1.83: Rafiq's Claude Code turns Remote Control on, under his name, and stays open between his turns (its keeper
    holds it), so the user finds the same conversation in the Claude app. His next message goes to the same Claude Code,
    and what the user types in the Claude app wakes AFH and shows in his chat, as the user's."""
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", "chat")
    monkeypatch.setenv("FAKE_CLAUDE_REMOTE", "1")
    app = tmp_path / "typed-in-the-app.txt"
    monkeypatch.setenv("FAKE_CLAUDE_APP", str(app))
    monkeypatch.setattr(claudecode, "remote_name", lambda engine: "Rafiq")
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    folders = []

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(project), model={"providerID": "claude-code", "id": "haiku"}, mode="full")["id"]
        e._patch_afh(sid, origin="agent")
        await e.prompt(sid, "hi")
        await asyncio.wait_for(e.runs[sid].task, 30)
        meta = e._afh(sid)["claudeCode"]
        folder = claudecode.runs_dir() / meta["standing"]["folder"]
        folders.append(folder)
        assert claudecode.Kept(folder).alive() and sid in claudecode.WATCH and sid not in e.runs  # open, and the thread rests
        assert meta["remote"]["url"] == "https://claude.ai/code/session_fake"
        await e.prompt(sid, "again")
        await asyncio.wait_for(e.runs[sid].task, 30)
        assert e._afh(sid)["claudeCode"]["standing"]["folder"] == folder.name  # the same Claude Code
        app.write_text("from the app", encoding="utf-8")
        for _ in range(200):
            if sid in e.runs:
                break
            await asyncio.sleep(0.05)
        assert sid in e.runs  # it spoke: AFH woke
        await asyncio.wait_for(e.runs[sid].task, 30)
        assert sid in claudecode.WATCH and sid not in e.runs  # and rests again
        return sid

    try:
        sid = asyncio.run(go())
        args = [x["data"] for x in lines(cc) if x["kind"] == "args"]
        assert len(args) == 1 and "--replay-user-messages" in args[0]  # one Claude Code for all three turns
        sent = [x["data"] for x in lines(cc) if x["kind"] == "in"]
        rc = [x["request"] for x in sent if x.get("type") == "control_request" and x["request"]["subtype"] == "remote_control"]
        assert rc == [{"subtype": "remote_control", "enabled": True, "name": "Rafiq"}]
        msgs = e.store.list_messages(sid)
        users = [m for m in msgs if m["type"] == "user"]
        assert [u["text"] for u in users] == ["hi", "again", "from the app"]  # AFH's own are not shown twice
        assert (users[2].get("metadata") or {}).get("from") == "claude-app"
        replies = ["".join(p.get("text", "") for p in m["content"] if p.get("type") == "text") for m in msgs if m["type"] == "assistant"]
        assert replies == ["Hi.", "Hi.", "Hello from the app side."]
        assert not [ev for ev in e.events if ev["type"] == "session.execution.failed"]
    finally:
        for f in folders:
            claudecode.Kept(f).kill()


def test_an_ordinary_thread_never_opens_in_the_claude_app(home, cc, tmp_path, monkeypatch):
    """Remote Control is Rafiq's only: any other thread on the Claude plan never asks for it and closes when done."""
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", "chat")
    monkeypatch.setenv("FAKE_CLAUDE_REMOTE", "1")
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    sid = asyncio.run(run(e, project, "hi", mode="full"))
    sent = [x["data"] for x in lines(cc) if x["kind"] == "in"]
    assert not [x for x in sent if x.get("type") == "control_request" and x["request"]["subtype"] == "remote_control"]
    args = next(x["data"] for x in lines(cc) if x["kind"] == "args")
    assert "--replay-user-messages" not in args
    assert "standing" not in (e._afh(sid).get("claudeCode") or {}) and sid not in claudecode.WATCH


def test_a_standing_claude_code_hears_of_changed_instructions(home, cc, tmp_path, monkeypatch):
    """Rafiq's Claude Code stands with the instructions it started with; when they change (his memory, a rule), his next
    message carries the new ones once, and not again while they stay the same."""
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", "chat")
    monkeypatch.setenv("FAKE_CLAUDE_REMOTE", "1")
    from afh.engine import peers

    said = {"v": "first rules"}
    monkeypatch.setattr(peers, "persona", lambda engine: said["v"])
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_claude()
    folders = []

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(project), model={"providerID": "claude-code", "id": "haiku"}, mode="full")["id"]
        e._patch_afh(sid, origin="agent")
        for text, rules in (("one", "first rules"), ("two", "first rules"), ("three", "NEW RULES"), ("four", "NEW RULES")):
            said["v"] = rules
            await e.prompt(sid, text)
            await asyncio.wait_for(e.runs[sid].task, 30)
            folders.append(claudecode.runs_dir() / e._afh(sid)["claudeCode"]["standing"]["folder"])

    try:
        asyncio.run(go())
        assert len({f.name for f in folders}) == 1  # one Claude Code throughout
        turns = [x["data"] for x in lines(cc) if x["kind"] == "in" and x["data"].get("type") == "user"]
        texts = [" ".join(b.get("text", "") for b in t["message"]["content"]) for t in turns]
        assert [("NEW RULES" in t) for t in texts] == [False, False, True, False]
        assert texts[2].endswith("three")
    finally:
        for f in set(folders):
            claudecode.Kept(f).kill()


def test_a_face_from_a_page_link_takes_the_picture_the_page_shows():
    from afh.engine import peers

    html = '<html><head><meta property="og:image" content="https://i.pinimg.com/736x/aa/olaf.jpg"><title>Olaf</title></head></html>'
    assert peers._page_picture(html, "https://www.pinterest.com/pin/1/") == "https://i.pinimg.com/736x/aa/olaf.jpg"
    assert peers._page_picture('<link rel="image_src" href="/x.png">', "https://example.com/a/") == "https://example.com/x.png"
    assert peers._page_picture("<p>no picture</p>", "https://example.com/") == ""
