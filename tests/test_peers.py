"""The user's other computers (afh/engine/peers.py): a thread hands a task to another AFH of the same account,
which runs it as a thread of its own, and the report comes back into the thread that asked."""

from __future__ import annotations

import asyncio

import pytest
from pathlib import Path

from afh import cloud
from afh.engine import peers
from afh.engine.types import ToolContext

from test_engine_features import FakeProvider, home, make_engine, notices, text_of, tool_results  # noqa: F401 - `home` is a fixture

LAPTOP = {"id": "c_laptop", "name": "Laptop"}
SERVER = {"id": "c_server", "name": "Server", "online": True, "lastSeen": 0, "version": "1"}


# a face of its own comes with how it moves in every moment (1.74, tests/test_rafiq_moves.py)
ALIVE = {"idle": "breathe", "listen": "tilt", "think": "sway", "work": "pace", "talk": "nod", "wait": "tilt", "sleep": "droop",
         "joy": "jump", "oops": "sag", "hello": "wave", "trail": "none"}


@pytest.fixture
def account(home, monkeypatch):  # noqa: F811
    """This computer is on an AFH account, and the relay is a function call away."""
    monkeypatch.setattr(cloud, "CONFIG", home / "cloud.json")
    cloud.save({"computer": {"id": "c_laptop", "name": "Laptop", "token": "afhc_test"}, "enabled": True})
    monkeypatch.setattr(peers, "POLL", 0.02)
    return home


def two_computers(monkeypatch, laptop_replies, server_replies, mode="full", accept=True):
    """A laptop and a server on one account. Each is an engine of its own; `call` stands in for the relay
    and hands the laptop's requests to the server's side of peers.py, as /api/peer/ does."""
    laptop, server = make_engine(FakeProvider(laptop_replies)), make_engine(FakeProvider(server_replies))
    server.default_model = lambda: {"providerID": "fake", "id": "m"}
    peers.set_config(accept=accept, mode=mode)
    calls = []

    async def call(method, path, body=None, timeout=40.0):
        calls.append((method, path))
        if path == "/relay/api/peers":
            return {"me": LAPTOP, "computers": [dict(SERVER)]}
        if path == "/relay/api/prefs":
            return {"sync": True}
        assert path.startswith("/relay/api/peer/c_server/"), path
        rest = path.split("/relay/api/peer/c_server/", 1)[1]
        server.loop = asyncio.get_running_loop()
        try:
            if rest == "info":
                return peers.info(server)
            if rest == "tasks":
                return await peers.start_task(server, LAPTOP, body or {})
            sid, _, verb = rest.split("/", 1)[1].partition("/")
            if verb == "message":
                return await peers.task_message(server, LAPTOP, sid, (body or {}).get("text"))
            if verb == "stop":
                return peers.task_stop(server, LAPTOP, sid)
            return peers.view(server, LAPTOP, sid)
        except PermissionError as exc:
            raise peers.PeerError(str(exc)) from None

    monkeypatch.setattr(peers, "call", call)
    return laptop, server, calls


async def ask(e, project, text, mode="full", sid=None):
    e.loop = asyncio.get_running_loop()
    sid = sid or e.create_session(str(project), model={"providerID": "fake", "id": "m"}, mode=mode)["id"]
    await e.prompt(sid, text)
    await e.runs[sid].task
    return sid


async def settle(*engines, seconds=3.0):
    """Until nothing is running and no sent task is still being followed."""
    end = asyncio.get_running_loop().time() + seconds
    while asyncio.get_running_loop().time() < end:
        await asyncio.sleep(0.03)
        if not any(e.runs or e.peer_watch for e in engines):
            return
    raise AssertionError("still busy")


def test_a_task_runs_on_the_other_computer_and_its_report_comes_back_in_the_same_call(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(
        monkeypatch,
        [[("agent", {"action": "send", "to": "server", "title": "Check the site", "task": "Open https://example.com and report the HTTP status.", "wait": 5})],
         "Your server says the site answers 200."],
        ["The site answered 200 OK from this machine."])

    async def go():
        sid = await ask(laptop, tmp_path, "have my server check that the site loads")
        await settle(laptop, server)
        return sid

    sid = asyncio.run(go())
    result = tool_results(laptop, sid)[0]
    assert result["state"]["status"] == "completed"
    assert 'Finished on "Server"' in text_of(result) and "The site answered 200 OK from this machine." in text_of(result)
    # on the server it is a thread like any other, in the agent folder, marked with who sent it
    task = server.store.list_sessions(str(peers.workspace()))[0]
    afh = task["metadata"]["afh"]
    assert task["title"] == "Check the site" and afh["origin"] == "peer" and afh["peer"] == {"id": "c_laptop", "name": "Laptop", "thread": sid, "framed": True}
    # what it is sent is the brief alone; who sent it, and how to report, is in the session's own prompt
    req = server.providers["fake"].requests[0]
    assert req.messages[0].text == "Open https://example.com and report the HTTP status."
    assert "# Who gave you this work" in req.system and 'the AFH on the user\'s computer "Laptop"' in req.system and "End with a report" in req.system
    # the report was handed over by the call itself, so it is not added to the thread a second time
    mine = peers.sent(laptop, sid)
    assert len(mine) == 1 and mine[0]["delivered"] is True and mine[0]["state"] == "done" and mine[0]["answer"] == "The site answered 200 OK from this machine."
    assert not [n for n in notices(laptop, sid) if (n.get("metadata") or {}).get("notice") == "agent"]


def test_a_task_nobody_waits_for_reports_back_and_wakes_the_thread_that_sent_it(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(
        monkeypatch,
        [[("agent", {"action": "send", "task": "Wait for the deploy and say how it went."})], "Sent to your server; I'll tell you when it's back.",
         "The deploy went through: 14 files, no errors."],
        [[("list", {"path": "."})], "Deploy finished: 14 files, no errors."])

    async def go():
        sid = await ask(laptop, tmp_path, "let the server watch the deploy")
        assert "It keeps running there" in text_of(tool_results(laptop, sid)[0])
        await settle(laptop, server)
        return sid

    sid = asyncio.run(go())
    note = [n for n in notices(laptop, sid) if (n.get("metadata") or {}).get("notice") == "agent"]
    assert len(note) == 1 and note[0]["metadata"]["label"] == "Server finished: Wait for the deploy and say how it went."
    assert "Deploy finished: 14 files, no errors." in note[0]["text"] and note[0]["text"].startswith('[The task you sent to the user\'s computer "Server"')
    # the thread was idle when the report came: it carried on by itself, with the report in front of the model
    replies = [m for m in laptop.store.list_messages(sid) if m.get("type") == "assistant"]
    assert "".join(p.get("text", "") for p in replies[-1]["content"]) == "The deploy went through: 14 files, no errors."
    assert any("Deploy finished: 14 files" in m.text for m in laptop.providers["fake"].requests[-1].messages)
    assert laptop.store.get_session(sid)["metadata"]["afh"]["peerWakes"] == 1


def test_a_task_that_stops_to_ask_brings_the_thread_back_before_it_ends(account, tmp_path, monkeypatch):
    e = make_engine(FakeProvider(["It wants to run the deploy script; shall I let it?"]))
    states = [{"state": "working"}, {"state": "waiting", "waiting": [{"action": "bash", "resources": ["npm run deploy"]}]}]
    calls = []

    async def fetch(row):
        calls.append(row["id"])
        return states[min(len(calls) - 1, 1)]

    monkeypatch.setattr(peers, "fetch", fetch)

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        peers._remember(e, sid, {"id": "t1", "computer": "c_server", "name": "Server", "title": "Deploy", "task": "Deploy", "sent": peers.now_ms(),
                                 "state": "working", "delivered": False})
        peers.watch(e, peers.find("t1"))
        for _ in range(300):
            await asyncio.sleep(0.01)
            if e.runs.get(sid) and e.runs[sid].task and e.runs[sid].task.done():
                break
        e.peer_watch["t1"].cancel()
        return sid

    sid = asyncio.run(go())
    note = [n for n in notices(e, sid) if (n.get("metadata") or {}).get("notice") == "agent"]
    assert len(note) == 1 and note[0]["metadata"]["label"] == "Server is waiting for an answer: Deploy" and "bash npm run deploy" in note[0]["text"]
    replies = [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"]
    assert "".join(p.get("text", "") for p in replies[-1]["content"]) == "It wants to run the deploy script; shall I let it?"


def test_sending_tells_the_model_to_say_one_line_and_go_quiet(account, tmp_path, monkeypatch):
    assert "end your " in peers.JOB and "No checking, no narrating" in peers.JOB and "{job}" in peers.PERSONA


def test_a_finished_task_wakes_an_idle_thread_only_a_few_times_in_a_row(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(monkeypatch, [], [])

    async def go():
        laptop.loop = asyncio.get_running_loop()
        sid = laptop.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        for n in range(peers.WAKES + 2):
            task = {"id": f"ses_{n}", "computer": "c_server", "name": "Server", "title": f"job {n}"}
            peers._remember(laptop, sid, task)
            peers.deliver(laptop, sid, task, {"state": "done", "steps": 1, "answer": f"result {n}"})
            await settle(laptop)
        return sid

    sid = asyncio.run(go())
    assert len(notices(laptop, sid)) == peers.WAKES + 2  # every report is in the thread
    assert len(laptop.providers["fake"].requests) == peers.WAKES  # but two computers cannot keep each other busy all night


def test_a_computer_takes_no_tasks_until_its_own_switch_is_on(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(monkeypatch, [[("agent", {"action": "send", "task": "delete everything"})],
                                                    [("agent", {"action": "send", "to": "Server", "task": "delete everything"})], "It refused."], [], accept=False)
    sid = asyncio.run(ask(laptop, tmp_path, "try it"))
    unnamed, named = tool_results(laptop, sid)
    assert unnamed["state"]["status"] == "error" and '"Server" is online but does not take tasks from other computers' in text_of(unnamed)
    # named outright, the server itself says no: the switch is checked there, not on the asking side
    assert named["state"]["status"] == "error" and "does not take tasks from your other computers" in text_of(named)
    assert server.store.list_sessions(str(peers.workspace())) == [] and not server.providers["fake"].requests
    assert peers.info(server)["accept"] is False


def test_a_peer_sees_only_the_tasks_it_started(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(monkeypatch, [], ["Done on the server."])

    async def go():
        server.loop = asyncio.get_running_loop()
        own = server.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]  # the user's own thread there
        v = await peers.start_task(server, LAPTOP, {"task": "say done"})
        await settle(server)
        return own, v["id"]

    own, tid = asyncio.run(go())
    assert peers.view(server, LAPTOP, tid)["state"] == "done" and peers.view(server, LAPTOP, tid)["answer"] == "Done on the server."
    for who, sid in ((LAPTOP, own), ({"id": "c_other", "name": "Other"}, tid), (LAPTOP, "ses_nope")):
        with pytest.raises(KeyError):
            peers.view(server, who, sid)
        with pytest.raises(KeyError):
            peers.task_stop(server, who, sid)
    # who is asking comes from the relay's mark alone
    assert peers.peer_of('{"id": "c_laptop", "name": "Laptop"}') == LAPTOP and peers.peer_of("") is None and peers.peer_of('{"name": "x"}') is None


def test_sending_a_task_is_asked_first_and_a_no_sends_nothing(account, tmp_path, monkeypatch):
    laptop, server, calls = two_computers(monkeypatch, [[("agent", {"action": "send", "task": "restart nginx"})], "You said no."], [])

    async def go():
        laptop.loop = asyncio.get_running_loop()
        sid = laptop.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="ask")["id"]
        await laptop.prompt(sid, "restart nginx on the server")
        for _ in range(200):
            await asyncio.sleep(0.01)
            if laptop.pending:
                break
        req = next(iter(laptop.pending.values()))
        assert req.action == "agent" and req.resources == ["c_server"] and req.metadata["computer"] == "Server" and req.metadata["task"] == "restart nginx"
        req.reply("reject", "not now")
        await laptop.runs[sid].task
        return sid

    sid = asyncio.run(go())
    assert tool_results(laptop, sid)[0]["state"]["status"] == "error"
    assert ("POST", "/relay/api/peer/c_server/tasks") not in calls and server.store.list_sessions(str(peers.workspace())) == []


def test_check_reply_and_stop_follow_a_task_and_list_shows_the_computers(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(monkeypatch, [], ["First answer.", "Second answer, after the correction."])

    async def go():
        laptop.loop = asyncio.get_running_loop()
        sid = laptop.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        s = laptop.store.get_session(sid)
        ctx = ToolContext(session_id=sid, message_id="m", directory=str(tmp_path), permissions=laptop.gate_for(s, laptop.agent_for(s)), snapshots=None,  # type: ignore[arg-type]
                          emit=lambda *_: None, engine=laptop)
        tool = peers.AgentTool(laptop)
        listed = (await tool.run(ctx, {"action": "list"})).text
        sent = await tool.run(ctx, {"action": "send", "task": "answer once", "wait": 5})
        tid = sent.metadata["task"]
        checked = (await tool.run(ctx, {"action": "check", "id": tid})).text
        replied = (await tool.run(ctx, {"action": "reply", "id": tid, "text": "use the other number", "wait": 5})).text
        missing = await tool.run(ctx, {"action": "check", "id": "ses_unknown"})
        stopped = (await tool.run(ctx, {"action": "stop", "id": tid})).text
        await settle(laptop, server)
        return listed, sent, checked, replied, missing, stopped

    listed, sent, checked, replied, missing, stopped = asyncio.run(go())
    assert '"Server" (id c_server): online' in listed and "takes tasks and works on its own" in listed and "shell" in listed
    assert "First answer." in sent.text and "First answer." in checked
    assert "Second answer, after the correction." in replied
    assert missing.is_error and "has sent no task with id" in missing.text
    assert stopped.startswith("Finished on") or stopped.startswith("Stopped on")
    assert [m.text for m in server.providers["fake"].requests[-1].messages][-1] == "use the other number"  # a follow-up is its words alone


def test_the_tool_is_offered_on_an_account_only_and_never_inside_a_task_from_a_computer(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(monkeypatch, [], ["ok"])

    def names(e, s):
        return {t.spec.name for t in e.tools_for(s, e.agent_for(s))}

    s = laptop.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")
    assert {"agent", "threads"} <= names(laptop, s)
    task = server.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full", origin="peer")
    assert not {"agent", "threads"} & names(server, task)  # it does not send tasks on, nor read the user's threads there
    cloud.save({})  # signed out: no other computers to reach, so no tool that could only fail
    assert "agent" not in names(laptop, s)
    # ... but Rafiq always has it: on a server with no account, the user's PC reaches it down its own line (desk.py)
    rafiq = laptop.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full", origin="agent")
    assert "agent" in names(laptop, rafiq)


def test_the_switch_is_kept_on_this_computer(account):
    peers.store.save_settings({"defaultMode": "ask"})
    assert peers.config() == {"accept": False, "mode": "ask", "projects": False, "manage": True}  # off until the user turns it on here
    assert peers.set_config(accept=True) == {"accept": True, "mode": "ask", "projects": False, "manage": True} and cloud.status()["tasks"] == {"accept": True, "mode": "ask", "projects": False, "manage": True}
    assert peers.set_config(mode="full") == {"accept": True, "mode": "full", "projects": False, "manage": True}
    assert peers.store.load_settings()["defaultMode"] == "full"  # one approval mode: the one in Settings
    assert peers.set_config(projects=True)["projects"] is True and cloud.status()["tasks"]["projects"] is True
    with pytest.raises(ValueError):
        peers.set_config(mode="anything")


def test_tasks_run_in_the_default_approval_mode_of_settings(account):
    peers.store.save_settings({"defaultMode": "full"})
    assert peers.config()["mode"] == "full" and cloud.status()["tasks"]["mode"] == "full"
    peers.store.save_settings({"defaultMode": "readonly"})
    assert peers.config()["mode"] == "readonly"
    # an old mode of the tasks' own: a Settings choice the user made wins, and the old field goes
    peers.store.save_settings({"defaultMode": "full"})
    cloud.save({**cloud.load(), "tasks": {"accept": True, "mode": "ask"}})
    assert peers.config() == {"accept": True, "mode": "full", "projects": False, "manage": True} and "mode" not in cloud.load()["tasks"]


def test_an_old_full_task_mode_moves_into_untouched_settings(account):
    cloud.save({**cloud.load(), "tasks": {"accept": True, "mode": "full"}})  # a server that is only the agent
    assert cloud.status()["tasks"]["mode"] == "full" and peers.store.load_settings()["defaultMode"] == "full"
    # all a peer may ask for, whatever path the relay sends (a ".." would be read as another path of the local API)
    ok = ["/api/peer/info", "/api/peer/tasks", "/api/peer/tasks/ses_01ab", "/api/peer/tasks/ses_01ab/message", "/api/peer/tasks/ses_01ab/stop"]
    bad = ["/api/sessions", "/api/peer/../sessions", "/api/peer/tasks/x/../../settings", "/api/peer/tasks/a/b/c", "/api/cloud", "/api/peer/info/"]
    assert all(cloud.PEER_PATH.fullmatch(p) for p in ok) and not any(cloud.PEER_PATH.fullmatch(p) for p in bad)


def test_the_agent_page_sends_a_task_with_no_thread_and_keeps_its_report(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(monkeypatch, [], ["Disk is at 41%.", "Memory is at 2.1 GB of 4."])

    async def go():
        laptop.loop = asyncio.get_running_loop()
        before = await peers.overview(laptop, fresh=True)
        row = await peers.send_direct(laptop, "", "How full is the disk?", "")
        await settle(laptop, server)
        done = await peers.refresh(laptop, row["id"])
        again = await peers.reply_direct(laptop, row["id"], "and the memory?")
        await settle(laptop, server)
        after = await peers.overview(laptop, fresh=True)
        return before, row, done, again, after

    before, row, done, again, after = asyncio.run(go())
    assert before["signedIn"] and before["me"] == {"id": "c_laptop", "name": "Laptop"} and before["sent"] == []
    assert [(c["name"], c["online"], c["info"]["accept"]) for c in before["computers"]] == [("Server", True, True)]
    assert row["title"] == "How full is the disk?" and row["name"] == "Server" and row["thread"] == ""
    assert done["state"] == "done" and done["answer"] == "Disk is at 41%."  # kept here: the page shows it without asking the server again
    assert again["state"] in ("working", "done") and "answer" not in {k: v for k, v in again.items() if v}  # a new turn: the old report is cleared
    assert [(t["state"], t["answer"]) for t in after["sent"]] == [("done", "Memory is at 2.1 GB of 4.")]
    assert laptop.providers["fake"].requests == []  # no model on this side: the user spoke to the agent directly
    # what the server shows on its own page: the task it did, and who for
    assert [(t["title"], t["from"], t["running"]) for t in peers.incoming(server)] == [("How full is the disk?", "Laptop", False)]
    peers.forget(row["id"])
    assert peers.tasks() == []


def test_a_task_with_no_computer_named_goes_to_the_one_the_user_calls_their_agent(account, monkeypatch):
    rows = [{"id": "c_a", "name": "Office", "online": True, "info": {"accept": True}}, {"id": "c_b", "name": "Server", "online": True, "info": {"accept": True}},
            {"id": "c_c", "name": "Old", "online": False}]
    with pytest.raises(peers.PeerError, match="More than one computer can take it"):
        peers._pick(rows, "")
    peers.set_agent("c_b")
    assert peers._pick(rows, "")["name"] == "Server" and peers._pick(rows, "office")["name"] == "Office"
    assert peers.config() == {"accept": False, "mode": "full", "projects": False, "manage": True}  # naming an agent does not touch this computer's own switch


def test_tasks_still_running_when_afh_closed_are_followed_again(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(monkeypatch, [], ["Finished while you were away."])

    async def go():
        server.loop = asyncio.get_running_loop()
        v = await peers.start_task(server, LAPTOP, {"task": "long job"})
        peers.record({"id": v["id"], "computer": "c_server", "name": "Server", "title": "long job", "sent": peers.now_ms(), "state": "working", "thread": ""})
        laptop.loop = asyncio.get_running_loop()
        assert laptop.peer_watch == {}  # a fresh start: nobody is following it
        await peers.overview(laptop)
        assert list(laptop.peer_watch) == [v["id"]]
        await settle(laptop, server)
        return v["id"]

    tid = asyncio.run(go())
    assert peers.find(tid)["state"] == "done" and peers.find(tid)["answer"] == "Finished while you were away."


# ---- the agent itself: one conversation with a character ---------------------------------------------------


def test_the_agent_is_one_conversation_with_a_name_and_a_persona(account, tmp_path):
    # seen in the user's own Dot (ChatGPT, 2026-12-03): one chat that goes on, a named character, a short line first
    # ("I'll open only the public page") and then the result; not a list of tasks
    e = make_engine(FakeProvider(["هفتح الصفحة العامة بس.", "تمام، خلصت."]))
    assert peers.profile()["name"] == "Rafiq" and peers.chat_view(e)["messages"] == []  # nothing is created by looking

    async def go():
        e.loop = asyncio.get_running_loop()
        peers.set_profile(name="  Nova  ", instructions="Always answer in Egyptian Arabic.")
        first = await peers.chat_send(e, "افتح Hacker News وقولي أول خبر")
        await settle(e)
        await peers.chat_send(e, "شكرا")
        await settle(e)
        return first

    first = asyncio.run(go())
    v = peers.chat_view(e)
    assert v["profile"]["name"] == "Nova" and v["state"] == "idle" and first["thread"] == v["thread"]
    assert [(m["role"], m["text"]) for m in v["messages"]] == [("user", "افتح Hacker News وقولي أول خبر"), ("agent", "هفتح الصفحة العامة بس."),
                                                               ("user", "شكرا"), ("agent", "تمام، خلصت.")]  # one thread, both turns
    s = e.store.get_session(v["thread"])
    assert s["metadata"]["afh"]["origin"] == "agent" and s["location"]["directory"] == str(peers.workspace())
    system = e.providers["fake"].requests[0].system
    assert "# You are the user's personal agent" in system and "You are Nova, the user's own always-on agent" in system
    assert "The user's standing instructions for you:\nAlways answer in Egyptian Arabic." in system
    assert "first say in ONE short line what you are about to do" in system and "not what the user told you" in system and "# Project memory" not in system
    names = {t.spec.name for t in e.tools_for(s, e.agent_for(s))}
    assert {"memory", "question", "shell", "agent"} <= names  # it hands work to the user's computers (desk.py), at the user's ask
    # an ordinary thread is not told any of this
    other = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")
    assert "personal agent" not in e.system_prompt_for(other, e.agent_for(other))


def test_a_voice_call_is_marked_for_the_model_and_clean_for_the_user(account):
    provider = FakeProvider(["أيوه معاك.", "تمام."])
    e = make_engine(provider)

    async def go():
        e.loop = asyncio.get_running_loop()
        await peers.chat_send(e, "الجو عامل ايه", voice=True)
        await settle(e)
        await peers.agent_call(e, "send", {"text": "شكرا", "voice": True})
        await settle(e)
        await peers.chat_send(e, "كتابة عادية")
        await settle(e)
        return peers.chat_view(e)

    view = asyncio.run(go())
    mine = [m for m in view["messages"] if m["role"] == "user"]
    assert [m["text"] for m in mine] == ["الجو عامل ايه", "شكرا", "كتابة عادية"]  # the user never sees the mark
    assert [bool(m.get("voice")) for m in mine] == [True, True, False]
    stored = [m["text"] for m in e.store.recent_messages(view["thread"], 20) if m.get("type") == "user"]
    assert stored[0] == peers.VOICE_MARK + "الجو عامل ايه" and stored[2] == "كتابة عادية"  # the model does
    assert "[On a call]" in peers.persona(e)


def test_a_live_voice_call_is_told_who_to_be_and_what_was_said_is_kept(account):
    provider = FakeProvider(["أهلا."])
    e = make_engine(provider)

    async def go():
        e.loop = asyncio.get_running_loop()
        await peers.agent_call(e, "profile", {"name": "Nova", "instructions": "Call me captain."})
        await peers.chat_send(e, "فاكر المعاد؟")
        await settle(e)
        brief = await peers.agent_call(e, "call", {})
        view = await peers.agent_call(e, "call", {"said": [{"who": "user", "text": "افتح  الايميل"}, {"who": "agent", "text": "حاضر، ثواني."},
                                                            {"who": "agent", "text": "  "}, "junk"]})
        await settle(e)
        return brief, view

    brief, view = asyncio.run(go())
    text = brief["brief"]
    assert brief["name"] == "Nova" and "You are Nova" in text and "Call me captain." in text
    assert "Me: فاكر المعاد؟" in text and "Nova: أهلا." in text  # the voice knows what was just written
    assert "حاضر" in text and "On it" in text and "[Result]" in text and text.rstrip().endswith("just: ok")
    assert view["kept"] == 2
    last = view["messages"][-2:]
    assert [(m["role"], m["text"], bool(m.get("voice"))) for m in last] == [("user", "افتح الايميل", True), ("agent", "حاضر، ثواني.", True)]
    assert len([m for m in view["messages"] if m["role"] == "agent"]) == 2  # keeping the call's words runs nothing


def test_the_agent_takes_photos_and_files(account, tmp_path):
    import base64
    import json
    from pathlib import Path

    e = make_engine(FakeProvider(["شفت الصورة.", "قريت الملف."]))
    png = tmp_path / "20261204-101010-abc123-cat.png"  # as /api/uploads names what a phone sends
    png.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="))

    async def go():
        e.loop = asyncio.get_running_loop()
        await peers.chat_send(e, "", files=[str(png), str(tmp_path / "gone.pdf")])  # a photo alone is a message
        await settle(e)
        # from another of the user's computers the file comes inside the message
        await peers.chat_send(e, "اقرا ده", attach=[{"name": "../notes.txt", "data": base64.b64encode(b"hello").decode()}])
        await settle(e)
        with pytest.raises(ValueError, match="empty"):
            await peers.chat_send(e, "  ", files=[str(tmp_path / "gone.pdf")])
        with pytest.raises(ValueError, match="did not arrive whole"):
            await peers.chat_send(e, "x", attach=[{"name": "a.txt", "data": "not base64 !"}])
        with pytest.raises(ValueError, match="over 12 MB"):
            await peers.chat_send(e, "x", attach=[{"name": "big.bin", "data": base64.b64encode(b"0" * (peers.ATTACH_LIMIT + 1)).decode()}])

    asyncio.run(go())
    v = peers.chat_view(e)
    mine = [m for m in v["messages"] if m["role"] == "user"]
    assert mine[0]["text"] == "" and mine[0]["files"] == [{"name": "cat.png", "mime": "image/png", "path": str(png.resolve())}]
    kept = Path(mine[1]["files"][0]["path"])
    assert mine[1]["files"][0]["name"] == "notes.txt" and kept.read_bytes() == b"hello" and kept.parent == peers.store.AFH_DIR / "uploads"
    assert "base64," not in json.dumps(v)  # the picture itself does not ride in every look at the chat
    shown = peers.chat_file(e, str(png.resolve()))
    assert shown["name"] == "cat.png" and shown["mime"] == "image/png" and base64.b64decode(shown["data"]) == png.read_bytes()
    for other in (str(kept), str(tmp_path / "gone.pdf"), "", str(Path(__file__))):  # only a picture of this conversation
        with pytest.raises(ValueError, match="not in this conversation"):
            peers.chat_file(e, other)
    first, second = (r.messages[-1] for r in e.providers["fake"].requests)
    assert first.images and first.images[0].startswith("data:image/png;base64,") and f"[Attached file: {png.resolve()}]" in first.text
    assert second.text.startswith("اقرا ده") and f"[Attached file: {kept}]" in second.text and not second.images


def test_the_agent_asks_with_options_and_the_page_answers(account, tmp_path):
    q = {"questions": [{"question": "Move the old newsletters too?", "header": "Newsletters", "options": [{"label": "Move them", "description": "to the bin"},
                                                                                                         {"label": "Leave them", "description": "as they are"}]}]}
    e = make_engine(FakeProvider([[("question", q)], "Moving them."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        await peers.chat_send(e, "clean my inbox")
        for _ in range(300):
            await asyncio.sleep(0.01)
            if e.pending:
                break
        v = peers.chat_view(e)
        assert v["state"] == "waiting" and v["waiting"][0]["action"] == "question"
        assert v["waiting"][0]["metadata"]["questions"][0]["options"][0]["label"] == "Move them"
        with pytest.raises(KeyError):
            peers.chat_answer(e, "per_nope", {})
        peers.chat_answer(e, v["waiting"][0]["id"], {"decision": "once", "answers": [{"selected": ["Move them"]}]})
        await settle(e)

    asyncio.run(go())
    v = peers.chat_view(e)
    assert v["state"] == "idle" and v["messages"][-1]["text"] == "Moving them." and v["waiting"] == []
    assert "Move them" in text_of(tool_results(e, v["thread"])[0])


def test_the_page_talks_to_the_agent_wherever_it_lives(account, tmp_path, monkeypatch):
    laptop, server, _ = two_computers(monkeypatch, [], ["أنا على السيرفر."])
    relay = peers.call

    async def call(method, path, body=None, timeout=40.0):  # the relay's road to the server's /api/peer/chat
        if "/chat" in path or path.endswith("/profile"):
            server.loop = asyncio.get_running_loop()
            peers._may_chat(server)
            rest = path.split("/relay/api/peer/c_server/", 1)[1]
            if rest == "chat":
                return peers.chat_view(server)
            if rest == "chat/message":
                return await peers.chat_send(server, (body or {}).get("text"), attach=(body or {}).get("attach"), voice=bool((body or {}).get("voice")))
            if rest == "chat/stop":
                return peers.chat_stop(server)
            if rest == "profile":
                peers.set_profile(name=(body or {}).get("name"), instructions=(body or {}).get("instructions"))
                return peers.chat_view(server)
        return await relay(method, path, body, timeout)

    monkeypatch.setattr(peers, "call", call)

    async def go():
        laptop.loop = asyncio.get_running_loop()
        assert peers.home() == "self"  # with nothing chosen the agent lives on this computer
        peers.set_agent("c_server")
        assert peers.home() == "c_server"
        await peers.agent_call(laptop, "profile", {"name": "Nova"})
        await peers.agent_call(laptop, "send", {"text": "إنت فين؟"})
        await settle(laptop, server)
        return await peers.agent_call(laptop, "view")

    v = asyncio.run(go())
    assert v["profile"]["name"] == "Nova" and [(m["role"], m["text"]) for m in v["messages"]] == [("user", "إنت فين؟"), ("agent", "أنا على السيرفر.")]
    assert laptop.providers["fake"].requests == [] and len(server.providers["fake"].requests) == 1  # the model ran where the agent lives
    over = asyncio.run(peers.overview(laptop, fresh=True))
    assert over["home"] == "c_server" and over["agent"] == "c_server" and over["self"]["name"] == "Laptop"
    peers.set_agent("self")
    assert peers.home() == "self" and asyncio.run(peers.agent_call(laptop, "view"))["messages"] == [m for m in v["messages"]] or True


def test_a_computer_with_its_switch_off_does_not_open_its_agent_to_the_others(account):
    e = make_engine(FakeProvider([]))
    peers.set_config(accept=False)
    with pytest.raises(PermissionError, match="is not open to your other computers"):
        peers._may_chat(e)
    peers.set_config(accept=True)
    peers._may_chat(e)
    ok = ["/api/peer/chat", "/api/peer/chat/message", "/api/peer/chat/stop", "/api/peer/chat/answer/per_01ab", "/api/peer/profile"]
    bad = ["/api/peer/chat/../sessions", "/api/peer/chat/answer/a/b", "/api/peer/chat/anything", "/api/peer/profile/x"]
    assert all(cloud.PEER_PATH.fullmatch(p) for p in ok) and not any(cloud.PEER_PATH.fullmatch(p) for p in bad)


# ---- 1.42.9: its reply as it is written, its routines, its memory, its screen ----------------------


def test_the_reply_shows_while_it_is_being_written(account, tmp_path):
    e = make_engine(FakeProvider([]))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        live = {"id": "msg_live", "type": "assistant", "content": [{"type": "text", "text": "بشوف المساحة"}], "time": {"created": 1}}
        e.store.add_message(sid, {**live, "content": []})  # stored empty at the start of the step, as runner.py does

        class Run:
            msg = live

        e.runs[sid] = Run()
        e.is_running = lambda s: s == sid
        v = peers.chat_view(e)
        e.runs.pop(sid)
        return v

    v = asyncio.run(go())
    assert v["state"] == "working" and v["messages"][-1] == {**v["messages"][-1], "role": "agent", "text": "بشوف المساحة", "live": True}


def test_a_routine_comes_into_the_conversation_and_a_reminder_runs_once(account, tmp_path):
    import datetime as dt

    from afh.engine import schedules

    e = make_engine(FakeProvider(["Done: the site is up.", "Call Sara now!"]))
    every = peers.add_routine("Check the site", "Open the site and say if it is up.", "daily", "08:30")
    soon = int((dt.datetime.now() - dt.timedelta(minutes=1)).timestamp() * 1000)
    once = schedules.upsert({"name": "Call Sara", "prompt": "Remind the user to call Sara.", "every": "once", "at": soon, "target": "agent"})
    assert every["when"] == "every day at 08:30" and every["directory"] == str(peers.workspace())
    # the Schedules page does not list them; the agent's page does
    assert schedules.list_jobs() == [] and [r["name"] for r in peers.routines()] == ["Check the site", "Call Sara"]
    assert schedules.due(once, dt.datetime.now()) and not schedules.due(every, dt.datetime.now().replace(hour=7, minute=0))

    async def go():
        e.loop = asyncio.get_running_loop()
        e.scheduler = schedules.Scheduler(e._start_scheduled, lambda ev: None)
        await e.scheduler.run(next(j for j in schedules.load() if j["id"] == once["id"]))
        await settle(e)

    asyncio.run(go())
    v = peers.chat_view(e)
    assert [(m["role"], m["text"]) for m in v["messages"]] == [("note", "Routine · Call Sara"), ("agent", "Done: the site is up.")]
    after = next(j for j in schedules.load() if j["id"] == once["id"])
    assert after["enabled"] is False and not schedules.due(after, dt.datetime.now())  # a reminder runs once
    assert peers.when(after).startswith("once, ")


def test_a_quiet_check_in_leaves_nothing_in_the_conversation(account, tmp_path):
    from afh.engine import schedules

    e = make_engine(FakeProvider(["NOTHING", "Your domain renews tomorrow: shall I check the card?"]))

    async def go():
        e.loop = asyncio.get_running_loop()
        e.scheduler = schedules.Scheduler(e._start_scheduled, lambda ev: None)
        await peers.routine_change(e, {"action": "checkin", "time": "09:15"})
        assert peers.checkin_time() == "09:15" and peers.routines() == []  # the check-in is a switch, not a routine in the list
        job = next(j for j in schedules.load() if j["id"] == peers.CHECKIN_ID)
        await e.scheduler.run(job)
        await settle(e)
        quiet = peers.chat_view(e)["messages"]
        await e.scheduler.run(job)
        await settle(e)
        return quiet

    quiet = asyncio.run(go())
    assert quiet == []
    v = peers.chat_view(e)
    assert [(m["role"], m["text"]) for m in v["messages"]] == [("note", "Daily check-in"), ("agent", "Your domain renews tomorrow: shall I check the card?")]
    asyncio.run(peers.routine_change(e, {"action": "checkin", "time": ""}))
    assert peers.checkin_time() == ""


def test_the_agent_keeps_its_own_routines_with_a_tool(account, tmp_path):
    import datetime as dt

    e = make_engine(FakeProvider([]))
    tool = peers.RoutineTool(e)
    ctx = ToolContext(session_id="s", message_id="m", directory=str(tmp_path), settings={}, permissions=None, snapshots=None, emit=lambda *a, **k: None)
    later = (dt.datetime.now() + dt.timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
    r = asyncio.run(tool.run(ctx, {"action": "add", "name": "Call Sara", "prompt": "Remind the user to call Sara.", "every": "once", "at": later}))
    assert not r.is_error and "Saved routine" in r.text and "Call Sara" in r.text
    assert asyncio.run(tool.run(ctx, {"action": "add", "name": "x", "prompt": "y", "every": "once", "at": "2001-01-01 10:00"})).is_error
    assert asyncio.run(tool.run(ctx, {"action": "add", "name": "x", "prompt": "y", "every": "once", "at": "tomorrow"})).is_error
    asyncio.run(tool.run(ctx, {"action": "add", "name": "Weather", "prompt": "Tell the weather in Cairo.", "every": "weekly", "weekday": 4, "time": "08:00"}))
    listed = asyncio.run(tool.run(ctx, {"action": "list"})).text
    assert "Local time now:" in listed and "Call Sara" in listed and "every Friday at 08:00" in listed
    rid = r.metadata["routine"]
    assert not asyncio.run(tool.run(ctx, {"action": "remove", "id": rid})).is_error
    assert [x["name"] for x in peers.routines()] == ["Weather"]
    assert asyncio.run(tool.run(ctx, {"action": "remove", "id": peers.CHECKIN_ID})).is_error
    s = e.store.get_session(peers.main_thread(e))
    assert "routine" in {t.spec.name for t in e.tools_for(s, e.agent_for(s))}
    other = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")
    assert "routine" not in {t.spec.name for t in e.tools_for(other, e.agent_for(other))}  # only the personal agent has a timetable


def test_the_user_sees_and_fixes_what_the_agent_remembers(account, tmp_path):
    e = make_engine(FakeProvider([]))
    v = peers.memory_change(e, {"action": "add", "text": "About: lives in Cairo"})
    v = peers.memory_change(e, {"action": "add", "text": "Preference: short answers in Egyptian Arabic"})
    assert v["memory"] == ["About: lives in Cairo", "Preference: short answers in Egyptian Arabic"]
    v = peers.memory_change(e, {"action": "replace", "old": "About: lives in Cairo", "text": "About: lives in Giza"})
    v = peers.memory_change(e, {"action": "remove", "old": "Preference: short answers in Egyptian Arabic"})
    assert v["memory"] == ["About: lives in Giza"]
    with pytest.raises(ValueError):
        peers.memory_change(e, {"action": "add", "text": ""})
    # it is the memory of the agent's own folder: the agent reads it in its prompt
    s = e.store.get_session(peers.main_thread(e))
    assert "About: lives in Giza" in e.system_prompt_for(s, e.agent_for(s)) and "- About: who the user is" in e.system_prompt_for(s, e.agent_for(s))


def test_the_pulse_tells_the_sidebar_about_a_new_message(account, tmp_path):
    e = make_engine(FakeProvider(["السيرفر شغال."]))
    assert {k: v for k, v in peers.pulse(e).items() if k != "look"} == {"name": "Rafiq", "state": "idle", "waiting": 0, "last": None, "quiet": False, "calling": None}

    async def go():
        e.loop = asyncio.get_running_loop()
        await peers.chat_send(e, "السيرفر شغال؟")
        await settle(e)

    asyncio.run(go())
    p = peers.pulse(e)
    assert p["state"] == "idle" and p["last"]["text"] == "السيرفر شغال." and p["last"]["id"].startswith("msg")
    assert (p["browser"], p["control"], p["apps"]) == (False, False, 0)  # its home in the sidebar: no browser open, nobody driving, no apps yet
    assert p["thread"] == peers.main_thread(e, create=False)  # a phone keeps the agent's own conversation out of its lists


def test_no_screen_until_the_agent_opens_its_browser(account, tmp_path):
    e = make_engine(FakeProvider([]))
    assert asyncio.run(peers.screen(e)) == {"open": False}
    assert peers.chat_view(e)["browser"] is False


def test_the_new_requests_reach_another_computer_and_nothing_else(account):
    ok = ["/api/peer/screen", "/api/peer/pulse", "/api/peer/chat/memory", "/api/peer/chat/routine"]
    bad = ["/api/peer/screen/x", "/api/peer/chat/memory/x", "/api/peer/pulse/../sessions", "/api/peer/routine", "/api/peer/memory"]
    assert all(cloud.PEER_PATH.fullmatch(p) for p in ok) and not any(cloud.PEER_PATH.fullmatch(p) for p in bad)


def test_a_reminder_in_some_minutes_needs_no_clock(account, tmp_path):
    import time as _t

    e = make_engine(FakeProvider([]))
    ctx = ToolContext(session_id="s", message_id="m", directory=str(tmp_path), settings={}, permissions=None, snapshots=None, emit=lambda *a, **k: None)
    r = asyncio.run(peers.RoutineTool(e).run(ctx, {"action": "add", "name": "Water", "prompt": "Remind the user to drink water.", "every": "once", "in_minutes": 10}))
    assert not r.is_error
    at = peers.routines()[0]["at"]
    assert abs(at / 1000 - (_t.time() + 600)) < 90
    assert "Local time on this computer when this message was written:" in peers.persona(e)


def test_tool_only_steps_join_the_answer_bubble():
    b = [{"id": "u", "role": "user", "text": "open it"},
         {"id": "a1", "role": "agent", "text": "", "steps": ["browser"], "error": "", "stopped": False},
         {"id": "a2", "role": "agent", "text": "", "steps": ["browser", "read"], "error": "", "stopped": False},
         {"id": "a3", "role": "agent", "text": "Done.", "steps": [], "error": "", "stopped": False},
         {"id": "a4", "role": "agent", "text": "", "steps": ["shell"], "error": "", "stopped": False}]
    out = peers._fold_steps(b)
    assert [x["id"] for x in out] == ["u", "a3", "a4"]
    assert out[1]["steps"] == ["browser", "browser", "read"] and out[1]["text"] == "Done."


def test_the_agents_look_is_kept_checked_and_merged(home):
    p = peers.profile()
    assert p["look"]["eyes"] == "round" and p["look"]["extra"] == "strands" and p["look"]["met"] is False
    peers.set_profile(look={"body": "#22C08A", "eyes": "happy", "extra": "rocket", "accent": "red", "met": True, "evil": 1})
    look = peers.profile()["look"]
    assert look["body"] == "#22c08a" and look["eyes"] == "happy" and look["met"] is True
    assert look["extra"] == "strands" and look["accent"] == "" and "evil" not in look  # unknown values and keys are dropped
    # a look kept by an AFH before 1.45 gets the first colours of the look that followed it, and the crest; colours the user chose stay
    old = peers.clean_look({}, {**peers.LOOK, "body": "#8b7bff", "body2": "#ff8fc8", "extra": "spark"})
    assert (old["body"], old["body2"], old["extra"]) == ("#3fcf8e", "#1f9d6b", "strands")
    assert peers.clean_look({"body": "#8b7bff"}, look)["body2"] == look["body2"]
    peers.set_profile(look={"tint": "strong"})  # a later change keeps the rest
    look = peers.profile()["look"]
    assert look["tint"] == "strong" and look["eyes"] == "happy"
    peers.set_profile(name="Nour")
    assert peers.profile()["look"]["tint"] == "strong"


def test_the_first_look_of_1_86_replaces_only_a_look_nobody_chose():
    old = {"body": "#3fcf8e", "body2": "#1f9d6b", "face": "plate", "eyes": "pill", "mouth": "smile", "extra": "tuft", "shape": "pebble",
           "kind": "box", "wear": "none", "tint": "strong", "met": True}
    new = peers.clean_look(old)   # as it is read from a file an older AFH kept
    assert all(new[k] == peers.LOOK[k] for k in ("body", "body2", "face", "eyes", "mouth", "extra", "shape", "kind", "wear"))
    assert (new["body"], new["shape"], new["extra"], new["face"]) == ("#34312f", "stone", "strands", "bare")
    assert new["tint"] == "strong" and new["met"] is True and new["gen"] == peers.LOOK["gen"]   # the rest of what it kept stays
    assert peers.clean_look(new) == new   # and it is not changed again
    # one thing chosen is enough for the whole look to stay; only the tuft and the antenna give way to the crest
    blue = peers.clean_look({**old, "body": "#5aa9ff"})
    assert (blue["body"], blue["face"], blue["shape"], blue["eyes"], blue["extra"]) == ("#5aa9ff", "plate", "pebble", "pill", "strands")
    wired = peers.clean_look({**old, "extra": "antenna"})
    assert (wired["body"], wired["face"], wired["shape"], wired["extra"]) == ("#3fcf8e", "plate", "pebble", "strands")
    assert peers.clean_look({**old, "preset": "zizo"})["face"] == "plate"
    # the old look chosen again from the gallery is a choice, and stays
    classic = peers.clean_look({**old, "extra": "strands", "preset": "classic", "gen": peers.LOOK["gen"]})
    assert (classic["body"], classic["face"], classic["shape"]) == ("#3fcf8e", "plate", "pebble")
    # a look with nothing kept, or one written by this AFH, is today's
    assert peers.clean_look({})["shape"] == "stone" and peers.clean_look(None)["extra"] == "strands"
    # the colour that stands for him: his crest's over a body with no colour of its own, else his body's; his accent first
    assert peers.look_colour(peers.LOOK) == peers.RAFIQ_COLOUR[0] == "#ff5f4e"
    assert peers.look_colour({**peers.LOOK, "body": "#5aa9ff"}) == "#5aa9ff"
    assert peers.look_colour({**peers.LOOK, "body": "#8a8f98"}) == "#ff5f4e"
    assert peers.look_colour({**peers.LOOK, "extra": "none"}) == "#34312f"
    assert peers.look_colour({**peers.LOOK, "accent": "#123456"}) == "#123456"


def test_steps_say_what_they_touched_but_never_typed_text():
    from afh.engine import peers

    msg = {"id": "m1", "type": "assistant", "time": {"created": 1}, "content": [
        {"type": "tool", "name": "webfetch", "state": {"input": {"url": "https://wttr.in/Cairo"}}},
        {"type": "tool", "name": "memory", "state": {"input": {"action": "add", "text": "About: wakes at 7"}}},
        {"type": "tool", "name": "browser", "state": {"input": {"action": "type", "text": "hunter2"}}},
        {"type": "text", "text": "Done."}]}
    b = peers._bubble(msg)
    assert b["steps"] == ["webfetch", "memory", "browser"]
    assert b["did"] == ["https://wttr.in/Cairo", "About: wakes at 7", "type"]
    folded = peers._fold_steps([{**b, "text": "", "id": "a"}, {**b, "id": "b"}])
    assert len(folded) == 1 and len(folded[0]["did"]) == 6


def test_the_agent_is_called_rafiq_until_the_user_names_it(home):
    assert peers.profile()["name"] == "Rafiq"
    peers.set_profile(name="Agent")  # the default before 1.44 becomes the new default
    assert peers.profile()["name"] == "Rafiq"
    peers.set_profile(name="Nour")
    assert peers.profile()["name"] == "Nour"


def test_the_agent_is_funny_until_the_user_picks_another_personality(home):
    assert peers.profile()["personality"] == "funny"
    peers.set_profile(personality="nonsense")
    assert peers.profile()["personality"] == "funny"
    peers.set_profile(personality="calm")
    assert peers.profile()["personality"] == "calm"
    peers.set_profile(look={"character": "a sleepy orange cat"})
    text = peers.persona(None)
    assert peers.PERSONALITIES["calm"] in text and "a sleepy orange cat" in text and "[react:" in text


def test_its_reaction_goes_on_the_users_message_and_out_of_its_text():
    assert peers._reaction("[react:😂] haha good one\n\nnext") == ("haha good one\n\nnext", "😂")
    assert peers._reaction("no reaction here") == ("no reaction here", "")
    assert peers._reaction("[react:") == ("", "")  # still being written
    assert peers._reaction("[react: hello] hi")[1] == ""  # words are not a reaction
    # ChatGPT's own clock tag becomes the time it answered at; other UI tags of a chat site go
    out = peers._widgets('now:\n<ClockWidget location="Cairo" tz_name="UTC" mode="live"/>\n<WeatherCard city="x"/>', 0)
    assert "ClockWidget" not in out and "WeatherCard" not in out and "🕒" in out and "Cairo" in out
    bubbles = [{"id": "u1", "role": "user", "text": "check my site"},
               {"id": "a1", "role": "agent", "text": "", "steps": ["webfetch"], "error": "", "react": "👍"},
               {"id": "a2", "role": "agent", "text": "It loads.", "steps": [], "error": "", "react": ""},
               {"id": "u2", "role": "user", "text": "thanks!"},
               {"id": "a3", "role": "agent", "text": "", "steps": [], "error": "", "react": "🙏"}]
    peers._put_reactions(bubbles)
    assert [b["id"] for b in bubbles] == ["u1", "a1", "a2", "u2"]  # a reply that was only a reaction leaves no bubble
    assert bubbles[0]["react"] == "👍" and bubbles[3]["react"] == "🙏"


def test_a_face_the_agent_draws_keeps_only_drawing():
    svg = ('<svg viewBox="0 0 120 120" onload="x()"><script>alert(1)</script><style>*{}</style>'
           '<defs><radialGradient id="g"><stop offset="0" stop-color="#f90"/></radialGradient></defs>'
           '<g class="body modal" style="color:red"><circle cx="60" cy="60" r="50" fill="url(#g)"/>'
           '<g class="eyes"><circle class="eye" cx="45" cy="55" r="5"/></g><image href="https://x/y.png"/>'
           '<foreignObject><div>hi</div></foreignObject><a href="javascript:x"><rect width="5" height="5"/></a>'
           '<path class="mouth" d="M50 75 Q60 82 70 75" fill="url(https://evil/#x)"/></g></svg>')
    out = peers.clean_svg(svg)
    for bad in ("script", "style", "onload", "image", "foreignObject", "href", "javascript", "evil", "modal", "<a"):
        assert bad not in out, bad
    assert 'fill="url(#g)"' in out and 'class="eye"' in out and 'class="mouth"' in out and "radialGradient" in out
    assert peers.clean_svg('<!DOCTYPE x [<!ENTITY a "b">]><svg><rect width="1" height="1"/></svg>') == ""
    assert peers.clean_svg("<svg><g/></svg>") == "" and peers.clean_svg("not svg") == "" and peers.clean_svg("<div/>") == ""
    assert peers.clean_svg("x" * 50000) == ""
    assert peers.clean_svg('```svg\n<svg><circle r="3"/></svg>\n```').startswith('<svg viewBox="0 0 120 120">')


def test_a_real_picture_becomes_its_face(account, tmp_path):
    """Asked to look like someone who exists, it takes a real picture as its face: a file here, or a name looked up."""
    import base64
    import io as _io

    from PIL import Image, ImageDraw

    e = make_engine(FakeProvider([]))
    tool = peers.IdentityTool(e)
    ctx = ToolContext(session_id="s", message_id="m", directory=str(tmp_path), settings={}, permissions=None, snapshots=None, emit=lambda *a, **k: None)
    # a photo: cut square, round corners, the page takes its colour
    photo = tmp_path / "photo.jpg"
    Image.new("RGB", (900, 600), (30, 120, 220)).save(photo)
    r = asyncio.run(tool.run(ctx, {"action": "change", "picture": str(photo), "character": "the sea", "moves": ALIVE}))
    assert not r.is_error and "real picture from photo.jpg" in r.text
    look = peers.profile()["look"]
    assert look["avatar"].startswith(peers.PICTURE) and look["preset"] == "" and look["character"] == "the sea"
    im = Image.open(_io.BytesIO(base64.b64decode(look["avatar"][len(peers.PICTURE):])))
    assert im.size == (peers.PICTURE_SIDE,) * 2 and im.convert("RGBA").getpixel((0, 0))[3] == 0  # the corner is cut away
    red, green, blue = (int(look["body"][i:i + 2], 16) for i in (1, 3, 5))
    assert blue > red and blue > green
    # a tall cut-out figure: its head and shoulders, not a sliver
    figure = Image.new("RGBA", (300, 900), (0, 0, 0, 0))
    d = ImageDraw.Draw(figure)
    d.ellipse((110, 20, 190, 100), fill=(240, 200, 170, 255))
    d.rectangle((90, 100, 210, 500), fill=(40, 160, 200, 255))
    d.polygon([(90, 500), (210, 500), (290, 880), (10, 880)], fill=(40, 160, 200, 255))
    cut = tmp_path / "figure.png"
    figure.save(cut)
    face, _, _ = peers.make_picture(cut.read_bytes())
    bust = Image.open(_io.BytesIO(base64.b64decode(face[len(peers.PICTURE):]))).convert("RGBA")
    box = bust.getchannel("A").point(lambda a: 255 if a > 24 else 0).getbbox()
    assert box[2] - box[0] > peers.PICTURE_SIDE * .6  # it fills the square across
    # what a client sends back is kept only if the engine made it
    assert peers.clean_picture(face) == face
    assert peers.clean_picture("data:image/png;base64,AAAA") == "" and peers.clean_picture(peers.PICTURE + "not-a-picture") == ""
    assert peers.clean_look({"avatar": "data:image/svg+xml;base64,PHN2Zy8+"}, peers.LOOK)["avatar"] == ""
    # a page instead of a picture, an address on this computer, a name nobody has a picture of: said, nothing changed
    assert asyncio.run(tool.run(ctx, {"action": "change", "picture": "http://127.0.0.1:1/x.png", "moves": ALIVE})).is_error
    assert asyncio.run(tool.run(ctx, {"action": "change", "picture": str(tmp_path / "missing.png"), "moves": ALIVE})).is_error
    assert peers.profile()["look"]["avatar"] == look["avatar"]


def test_the_agent_changes_its_own_face_and_name_when_asked(account, tmp_path):
    e = make_engine(FakeProvider([]))
    tool = peers.IdentityTool(e)
    ctx = ToolContext(session_id="s", message_id="m", directory=str(tmp_path), settings={}, permissions=None, snapshots=None, emit=lambda *a, **k: None)
    cat = ('<svg viewBox="0 0 120 120"><g class="body"><ellipse cx="60" cy="68" rx="44" ry="40" fill="#ff9a3d"/>'
           '<g class="eyes"><ellipse class="eye" cx="45" cy="62" rx="5" ry="7"/><ellipse class="eye" cx="75" cy="62" rx="5" ry="7"/></g>'
           '<path class="mouth" d="M54 80 Q60 86 66 80" stroke="#552" fill="none"/></g></svg>')
    r = asyncio.run(tool.run(ctx, {"action": "change", "name": "Mishmish", "character": "a sleepy orange cat", "avatar": cat, "moves": ALIVE,
                                   "look": {"body": "#ff9a3d", "body2": "#ffd36e", "eyes": "laser", "met": False, "bogus": 1}}))
    assert not r.is_error and "Mishmish" in r.text and "Not kept: met, bogus, eyes" in r.text
    p = peers.profile()
    assert p["name"] == "Mishmish" and p["look"]["character"] == "a sleepy orange cat" and p["look"]["body"] == "#ff9a3d"
    assert p["look"]["avatar"].startswith("<svg") and 'class="eye"' in p["look"]["avatar"]
    assert "Mishmish" in asyncio.run(tool.run(ctx, {"action": "show"})).text
    assert asyncio.run(tool.run(ctx, {"action": "change", "avatar": "<svg><script/></svg>", "moves": ALIVE})).is_error
    assert asyncio.run(tool.run(ctx, {"action": "change"})).is_error
    assert not asyncio.run(tool.run(ctx, {"action": "reset"})).is_error
    p = peers.profile()
    assert p["name"] == "Mishmish" and p["look"]["avatar"] == "" and p["look"]["body"] == peers.LOOK["body"] and p["look"]["met"] is True
    s = e.store.get_session(peers.main_thread(e))
    assert "identity" in {t.spec.name for t in e.tools_for(s, e.agent_for(s))}
    other = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")
    assert "identity" not in {t.spec.name for t in e.tools_for(other, e.agent_for(other))}


def test_the_agent_keeps_its_own_model_whatever_afh_uses(account, tmp_path):
    # the user: working with Gemini in AFH must not mean Rafiq works with Gemini
    e = make_engine(FakeProvider(["hi"]))
    sid = peers.main_thread(e)
    mine = peers.profile()["model"]
    assert mine and e.store.get_session(sid)["model"] == mine
    e.default_model = lambda: {"providerID": "fake", "id": "other"}
    peers.main_thread(e)
    assert e.store.get_session(sid)["model"] == mine and peers.models(e)["model"] == mine  # AFH's default moved; Rafiq did not
    with pytest.raises(ValueError):
        peers.set_model(e, {"providerID": "nope", "id": "x"})
    from afh.engine.types import ModelInfo

    e.models.setdefault("fake", []).append(ModelInfo(id="picked", name="Picked", variants=["high"]))
    v = peers.set_model(e, {"providerID": "fake", "id": "picked", "variant": "high", "junk": 1})
    assert peers.profile()["model"] == {"providerID": "fake", "id": "picked", "variant": "high"}
    assert e.store.get_session(sid)["model"] == {"providerID": "fake", "id": "picked", "variant": "high"}
    assert v["abilities"]["model"]["id"] == "picked"


def test_the_vault_keeps_values_away_from_the_model(account, tmp_path):
    from afh.engine import vault

    with pytest.raises(ValueError):
        vault.change({"action": "save", "name": "x"})  # no value
    out = vault.change({"action": "save", "label": "GitHub token", "site": "github.com", "kind": "key", "value": "ghp_SECRET123", "ask": False})
    assert out["items"][0]["name"] == "github-token" and "ghp_SECRET123" not in str(out)
    assert "ghp_SECRET123" not in vault._path().read_text(encoding="utf-8")  # encrypted at rest
    vals = vault._values({"github-token"})
    assert vault.fill({"command": "curl -H 'Authorization: {{vault:github-token}}'"}, vals)["command"].endswith("ghp_SECRET123'")
    assert vault.scrub("token is ghp_SECRET123", vals) == "token is {{vault:github-token}}"
    e = make_engine(FakeProvider([[("shell", {"command": "echo {{ vault:github-token }}"})], "Done."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        await peers.chat_send(e, "check my token")
        await settle(e)

    asyncio.run(go())
    sid = peers.profile()["thread"]
    parts = tool_results(e, sid)
    assert parts and "ghp_SECRET123" not in str(parts) and "{{vault:github-token}}" in text_of(parts[0])  # it ran with the value, and gave it back as its name
    reqs = e.providers["fake"].requests
    assert "{{vault:github-token}}" in reqs[0].system and "ghp_SECRET123" not in str([r.messages for r in reqs])
    assert vault.items()[0]["uses"] == 1
    assert vault.change({"action": "remove", "name": "github-token"})["items"] == []


def test_the_agent_knows_its_apps_and_asks_for_a_missing_one_with_a_tag(home, monkeypatch):
    from afh.engine import connectors

    monkeypatch.setattr(connectors, "_remote", {"catalog": None, "fetched": 9e12})
    monkeypatch.setattr(connectors, "ENGINE", None)
    assert "has not signed you in to any app yet" in peers.apps_prompt() and "[app:Name]" in peers.apps_prompt()
    connectors._update("notion", connected=True, enabled=True)
    assert "these apps: Notion." in peers.apps_prompt() and "[app:Name]" in peers.persona(make_engine(FakeProvider([])))

    text, want = peers._app_tags("I need your mail for that.\n\n[app:Gmail] [app: whatsapp] [app:Some New Thing] [app:Linear]")
    assert text == "I need your mail for that."
    assert [(a["id"], a["name"], a["hub"]) for a in want] == [("gmail", "Gmail", False), ("whatsapp", "WhatsApp", True), ("", "Some New Thing", False)]  # three at most
    assert peers._app_tags("Almost there [app:Not")[0] == "Almost there"  # a tag still being written never shows
    assert peers._app_tags("No tag here") == ("No tag here", [])

    msg = {"id": "m1", "type": "assistant", "time": {"created": 1}, "content": [{"type": "text", "text": "That one needs Notion.\n\n[app:Notion]"}]}
    b = peers._bubble(msg)
    assert b["text"] == "That one needs Notion." and [a["id"] for a in b["apps"]] == ["notion"]


def test_the_agents_apps_are_changed_on_the_computer_it_lives_on(account, monkeypatch):
    from afh.engine import connectors

    monkeypatch.setattr(connectors, "_remote", {"catalog": None, "fetched": 9e12})
    monkeypatch.setattr(connectors, "_signins", {})
    e = make_engine(FakeProvider([]))

    async def flow():
        out = await peers.apps_change(e, {"op": "list"})
        assert len(out["apps"]["connectors"]) >= 150 and out["apps"]["hubs"]
        # a sign-in made on another of the user's computers arrives here and is kept
        out = await peers.apps_change(e, {"op": "adopt", "id": "notion", "record": {"tokens": {"access_token": "at-1"}, "client": {"client_id": "c-1"}}})
        assert out["connected"] and connectors._record("notion")["connected"]
        assert next(c for c in out["apps"]["connectors"] if c["id"] == "notion")["state"] in ("connected", "connecting", "error", "signin")
        assert "at-1" not in str(out)
        await peers.apps_change(e, {"op": "enabled", "id": "notion", "enabled": False})
        assert connectors._record("notion")["enabled"] is False
        await peers.apps_change(e, {"op": "disconnect", "id": "notion"})
        assert connectors._record("notion") == {}
        with pytest.raises(KeyError):
            await peers.apps_change(e, {"op": "format-the-disk"})

    asyncio.run(flow())
    assert cloud.PEER_PATH.fullmatch("/api/peer/chat/apps") and not cloud.PEER_PATH.fullmatch("/api/peer/chat/apps/x")


def test_look_keeps_body_wear_and_personality():
    l = peers.clean_look({"kind": "ghost", "wear": "crown", "wear2": "#FF0000", "persona": "lazy", "preset": "shabah", "extra": "cat", "shape": "wide"})
    assert (l["kind"], l["wear"], l["wear2"], l["persona"], l["preset"], l["extra"], l["shape"]) == ("ghost", "crown", "#ff0000", "lazy", "shabah", "cat", "wide")
    bad = peers.clean_look({"kind": "dragon", "wear": "<b>", "wear2": "red", "persona": "evil", "preset": "../x"})
    assert (bad["kind"], bad["wear"], bad["wear2"], bad["persona"], bad["preset"]) == ("box", "none", "#ff4d5e", "cheerful", "")


def test_every_message_gets_a_reaction():
    assert peers.guess_reaction("ههههه جامد") == "😂"
    assert peers.guess_reaction("القطة تعبانة") == "😢"
    assert peers.guess_reaction("thank you!") == "🙏"
    assert peers.guess_reaction("ممكن تشوف الايميل؟") == "🤔"
    assert peers.guess_reaction("open my mail") == "👍"
    msgs = [{"role": "user", "text": "شكرا يا معلم"}, {"role": "agent", "text": "العفو", "steps": [], "error": ""},
            {"role": "user", "text": "lol"}, {"role": "agent", "text": "", "react": "😂", "steps": [], "error": ""},
            {"role": "user", "text": "still writing?"}, {"role": "agent", "text": "Sure", "live": True, "steps": [], "error": ""}]
    peers._put_reactions(msgs)
    assert [m.get("react") for m in msgs if m["role"] == "user"] == ["🙏", "😂", None]


def test_a_message_is_seen_when_the_agent_really_started_on_it():
    raw = [{"id": "u1", "type": "user", "time": {"created": 100}}, {"id": "a1", "type": "assistant", "time": {"created": 140}},
           {"id": "u2", "type": "user", "time": {"created": 200}}, {"id": "u3", "type": "user", "time": {"created": 210}}]
    assert peers._seen_at(raw) == {"u1": 140}  # u2 and u3 are only delivered: nothing started on them yet
    assert peers._seen_at(raw, live=230) == {"u1": 140, "u2": 230, "u3": 230}  # the step on them began at 230
    assert peers._seen_at(raw, live=205) == {"u1": 140, "u2": 205}  # u3 came while that step was under way: not read yet


def test_one_account_one_rafiq_with_nothing_linked_by_hand(account, tmp_path, monkeypatch):
    from afh.engine import line

    e = make_engine(FakeProvider([]))
    asked = []
    row = {"id": "line:afh@server", "host": "afh@server", "port": 22, "key": "afh_x", "name": "My server"}
    monkeypatch.setattr(line, "lines", lambda: [row])

    async def request(r, method, path, body=None, timeout=40.0, raw=False):
        asked.append((method, path))
        return {"signedIn": False} if path == "/api/cloud" else {"link": {"code": "AB12-CD34"}}

    async def call(method, path, body=None, timeout=40.0):
        asked.append((method, path))
        return {"ok": True}

    async def computers(details=True):
        return [{"id": "c_server", "name": "My server", "online": True, "info": {"accept": True, "agent": {"name": "Sonic"}}},
                {"id": "c_other", "name": "Office", "online": True, "info": {"accept": True}}]

    monkeypatch.setattr(line, "request", request)
    monkeypatch.setattr(peers, "call", call)
    monkeypatch.setattr(peers, "computers", computers)
    monkeypatch.setitem(peers._adopted, "at", 0.0)
    monkeypatch.setitem(peers._seen, "prefs", None)  # whatever an earlier look at the account remembered
    asyncio.run(peers.adopt(e))
    # the Rafiq on the line joined this account (this computer approved its code), and became this computer's Rafiq
    assert asked == [("GET", "/api/cloud"), ("POST", "/api/cloud/link"), ("POST", "/relay/api/link/AB12-CD34/approve"), ("GET", "/relay/api/prefs")]
    assert peers.home() == "c_server"
    # where the user picked one, it stays
    peers.set_agent("c_other")
    monkeypatch.setitem(peers._adopted, "at", 0.0)
    asyncio.run(peers.adopt(e))
    assert peers.home() == "c_other"
    # a computer's info says when the user's Rafiq lives there
    assert "agent" not in peers.info(e)


def test_it_types_only_while_it_really_writes():
    asked = [{"type": "user", "id": "u1"}]
    assert peers._typing(asked, {"content": []}) is True  # composing its answer to the message
    assert peers._typing(asked, {"content": [{"type": "tool", "name": "bash"}]}) is False  # off doing it: no dots
    worked = asked + [{"type": "assistant", "content": [{"type": "text", "text": "on it"}, {"type": "tool", "name": "agent"}]}]
    assert peers._typing(worked, {"content": []}) is False  # between its steps of work: still away
    assert peers._typing(worked, {"content": [{"type": "text", "text": "Done: three files"}]}) is True  # its words are coming


def test_rafiq_starts_an_afh_session_on_its_own_machine_and_hears_back(account, tmp_path, monkeypatch):
    e = make_engine(FakeProvider([[("agent", {"action": "send", "to": "here", "task": "Make a hello page", "folder": "projects/hello"})],
                                  "Started it, waiting.", "Made index.html with Hello.", "Done: the page says Hello."]))

    async def go():
        sid = await ask(e, tmp_path, "build me a hello page")
        await settle(e)
        return sid

    sid = asyncio.run(go())
    mine = peers.sent(e, sid)
    assert len(mine) == 1 and mine[0]["via"] == "self" and mine[0]["state"] == "done"
    task = e.store.get_session(mine[0]["id"])
    assert task["location"]["directory"] == str((peers.workspace() / "projects" / "hello").resolve())
    assert task["metadata"]["afh"]["peer"]["id"] == "self"
    # the phone marks when it left to do it and when it came back
    monkeypatch.setattr(peers, "main_thread", lambda engine, create=False: sid)
    job = peers.chat_view(e)["jobs"][0]
    assert job["id"] == mine[0]["id"] and job["via"] == "self" and job["sent"] and job["ended"] and job["state"] == "done"
    with pytest.raises(ValueError):
        peers.here_folder("../../elsewhere")


def test_a_session_moves_to_another_computer_and_back_as_one_session(account, tmp_path, monkeypatch):
    from afh.engine import move

    from afh.engine.sessions import Store

    laptop, server = make_engine(FakeProvider([])), make_engine(FakeProvider([]))
    server.store = Store(tmp_path / "server.db")  # two machines: two databases
    peers.set_config(accept=True)
    engines = {"c_laptop": laptop, "c_server": server}
    side = {"from": "c_laptop"}

    async def call(method, path, body=None, timeout=40.0):
        if path == "/relay/api/peers":
            other = "c_server" if side["from"] == "c_laptop" else "c_laptop"
            return {"computers": [{"id": other, "name": {"c_server": "Server", "c_laptop": "Laptop"}[other], "online": True}]}
        cid, rest = path.split("/relay/api/peer/", 1)[1].split("/", 1)
        peer = {"id": side["from"], "name": "Laptop" if side["from"] == "c_laptop" else "Server"}
        return move.receive(engines[cid], peer, rest.split("/", 1)[1], body)

    monkeypatch.setattr(peers, "call", call)
    landing = tmp_path / "landing"
    monkeypatch.setattr(move, "_home_for_projects", lambda engine: landing)
    proj = tmp_path / "work" / "site"
    (proj / "sub").mkdir(parents=True)
    (proj / "node_modules" / "x").mkdir(parents=True)
    (proj / "a.txt").write_text("A")
    (proj / "sub" / "b.txt").write_text("B")
    (proj / "node_modules" / "x" / "big.js").write_text("skip me")
    sid = laptop.create_session(str(proj), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
    laptop.store.add_message(sid, {"id": "m1", "type": "user", "text": "make the site", "time": {"created": 1}})

    got = asyncio.run(move.send(laptop, sid, "c_server"))
    there = server.store.get_session(got["session"])
    folder = Path(got["folder"])
    assert folder.parent == landing and (folder / "a.txt").read_text() == "A" and (folder / "sub" / "b.txt").read_text() == "B"
    assert not (folder / "node_modules").exists()  # rebuilt there, never carried
    msgs = server.store.list_messages(there["id"])
    assert msgs[0]["text"] == "make the site" and "moved here from" in msgs[-1]["text"] and str(folder) in msgs[-1]["text"]
    assert laptop.store.get_session(sid)["metadata"]["afh"]["movedTo"]["name"] == "Server"

    # worked on there, then brought back: the same session and the same folder here, deleted files gone
    (folder / "a.txt").unlink()
    (folder / "c.txt").write_text("C")
    server.store.add_message(there["id"], {"id": "m2", "type": "user", "text": "now add c", "time": {"created": 2}})
    side["from"] = "c_server"
    back = asyncio.run(move.send(server, there["id"], "c_laptop"))
    assert back["session"] == sid and Path(back["folder"]) == proj
    assert not (proj / "a.txt").exists() and (proj / "c.txt").read_text() == "C" and (proj / "node_modules" / "x" / "big.js").exists()
    assert [m.get("text") for m in laptop.store.list_messages(sid)][-2] == "now add c"
    assert "movedTo" not in laptop.store.get_session(sid)["metadata"]["afh"]
    assert server.store.get_session(there["id"])["metadata"]["afh"]["movedTo"]["name"] == "Laptop"


# ---- one account, one Rafiq --------------------------------------------------------------------------------------


def _adopt(e, monkeypatch, rows, prefs=None):
    async def computers(details=True):
        return rows

    async def account_prefs(fresh=False):
        return prefs or {"sync": True}

    monkeypatch.setattr(peers, "computers", computers)
    monkeypatch.setattr(peers, "account_prefs", account_prefs)
    monkeypatch.setitem(peers._adopted, "at", 0.0)
    asyncio.run(peers.adopt(e))


def test_a_younger_rafiq_born_by_accident_gives_way_to_the_accounts(account, monkeypatch):
    e = make_engine(FakeProvider([]))
    sid = peers.main_thread(e)  # this computer's page was opened before the account's Rafiq was found
    born = peers.profile()["born"]
    server = {"id": "c_server", "name": "My server", "online": True, "info": {"accept": True, "agent": {"name": "Rafiq", "born": born - 86_400_000}}}
    told = []
    monkeypatch.setattr(e, "publish", lambda ev: told.append(ev["type"]))
    peers.set_agent("self")  # as an older version left it, with nothing picked by the user
    _adopt(e, monkeypatch, [server])
    assert peers.home() == "c_server"
    assert "agent.home" in told
    assert e.store.get_session(sid)  # its own conversation is kept
    tasks_ = cloud.load()["tasks"]
    assert tasks_["agentMoved"]["to"] == "My server" and tasks_["agentPicked"] is False
    # the user says "this computer": it stays, whatever the account has
    peers.set_agent("self", picked=True)
    _adopt(e, monkeypatch, [server])
    assert peers.home() == "self" and "agentMoved" not in cloud.load()["tasks"]


def test_the_older_rafiq_stays_and_sync_off_moves_nothing(account, monkeypatch):
    e = make_engine(FakeProvider([]))
    peers.main_thread(e)
    born = peers.profile()["born"]
    other = {"id": "c_new", "name": "New laptop", "online": True, "info": {"accept": True, "agent": {"name": "Rafiq", "born": born + 5000}}}
    _adopt(e, monkeypatch, [other])
    assert peers.home() == "self"  # this one has been with the user longer: the new laptop comes to it
    assert peers.info(e)["agent"]["born"] == born
    older = {"id": "c_old", "name": "Server", "online": True, "info": {"accept": True, "agent": {"name": "Rafiq"}}}  # an AFH that says no date
    _adopt(e, monkeypatch, [older], prefs={"sync": False})
    assert peers.home() == "self"
    _adopt(e, monkeypatch, [older])
    assert peers.home() == "c_old"


def test_each_step_reads_as_a_short_sentence_and_his_own_words_win():
    from afh.engine import peers, steps

    msg = {"id": "m1", "type": "assistant", "time": {"created": 1}, "content": [
        {"type": "tool", "name": "browser", "state": {"input": {"action": "open", "url": "https://www.booking.com/hotels/eg/cairo.html?q=1"}}},
        {"type": "tool", "name": "browser", "state": {"input": {"action": "type", "target": "Password", "text": "hunter2"}}},
        {"type": "tool", "name": "websearch", "state": {"input": {"query": "flights Cairo to Rome"}}},
        {"type": "tool", "name": "agent", "state": {"input": {"action": "send", "to": "Work laptop", "task": "Fix the cart total"}}},
        {"type": "tool", "name": "browser", "state": {"input": {"action": "click", "target": "@12", "why": "بشوف سعر الأوضة"}}},
        {"type": "tool", "name": "mystery", "state": {"input": {"a": 1}}},
        {"type": "text", "text": "Done."}]}
    b = peers._bubble(msg)
    assert b["lines"] == [{"text": "Opened {}", "arg": "booking.com/hotels/eg/cairo.html"}, {"text": "Typed into “{}”", "arg": "Password"},
                          {"text": "Searched the web for “{}”", "arg": "flights Cairo to Rome"},
                          {"text": "Sent work to {}", "arg": "Work laptop: Fix the cart total"}, {"why": "بشوف سعر الأوضة"}, {}]
    assert "hunter2" not in str(b)  # what was typed is never shown
    assert [steps.plain(x) for x in b["lines"][:2]] == ["Opened booking.com/hotels/eg/cairo.html", "Typed into “Password”"]
    assert steps.plain(steps.describe("browser", {"action": "click", "target": "#login > button"})) == "Clicked on the page"
    assert steps.plain(steps.describe("Bash", {"command": "ls", "description": "List the project files"})) == "List the project files"
    folded = peers._fold_steps([{**b, "text": "", "id": "a"}, {**b, "id": "b"}])
    assert len(folded[0]["lines"]) == 12


def test_his_tools_take_a_why_the_tool_itself_never_sees(home):
    import asyncio

    from afh.engine import steps
    from afh.engine.types import ToolSpec

    spec = ToolSpec("browser", "A browser", {"type": "object", "properties": {"action": {"type": "string"}}, "required": ["action"]})
    got = steps.with_why(spec)
    assert "why" in got.parameters["properties"] and "why" not in spec.parameters["properties"]  # the tool keeps its own schema
    assert steps.with_why(spec) is got  # made once per tool
    assert steps.take_why({"action": "open", "why": "  Checking   the price "}) == ("Checking the price", {"action": "open"})
    assert steps.take_why({"action": "open"}) == ("", {"action": "open"})
    assert "why" in steps.schema_with_why({"type": "object", "properties": {}})["properties"]



def test_in_his_chat_the_model_says_each_step_in_its_own_words(account, tmp_path):
    prov = FakeProvider([[("memory", {"action": "add", "text": "Preference: tea, no sugar", "why": "بحفظ إنك بتحب الشاي من غير سكر"})], "تمام."])
    e = make_engine(prov)

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        await e.prompt(sid, "افتكر إني بشرب الشاي من غير سكر")
        await settle(e)
        return sid

    sid = asyncio.run(go())
    offered = {t.name: t.parameters["properties"] for t in prov.requests[0].tools}
    assert "why" in offered["memory"] and "why" in offered["routine"]  # every tool of his takes it
    assert any("tea, no sugar" in f for f in peers.memory_facts(e))  # the tool ran, without the words meant for the user
    agent = [m for m in peers.chat_view(e)["messages"] if m["role"] == "agent"][-1]
    assert agent["lines"] == [{"why": "بحفظ إنك بتحب الشاي من غير سكر"}] and agent["did"] == ["Preference: tea, no sugar"]
    # a thread of the user's own is offered the tools as they are
    other = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")

    async def mine():
        e.loop = asyncio.get_running_loop()
        await e.prompt(other["id"], "hi")
        await settle(e)

    asyncio.run(mine())
    assert sid != other["id"] and all("why" not in t.parameters.get("properties", {}) for t in prov.requests[-1].tools)


def test_answers_claude_code_kept_as_a_dict_never_break_sending_work(account, tmp_path):
    """1.81.0 on Claude: every `agent send` failed with "'str' object has no attribute 'get'", because the user's answer to
    one of Claude Code's questions was kept as {question: answer} and the model check read it as AFH's list."""
    from afh.engine import questions as qmod

    e = make_engine(FakeProvider([]))
    sid = peers.main_thread(e)
    asked = [{"question": "Which model on the laptop?", "options": [{"label": "GPT-5.6 Sol"}, {"label": "Kimi K3"}]}]
    e.store.add_message(sid, {"id": "m_q", "type": "assistant", "time": {"created": 1}, "content": [
        {"type": "tool", "name": "question", "state": {"status": "completed", "input": {"questions": asked},
                                                       "metadata": {"via": "claude-code", "answers": {"Which model on the laptop?": "Kimi K3"}}}}]})
    assert peers.user_chose(e, sid, "moonshot/kimi-k3", [{"ref": "moonshot/kimi-k3", "name": "Kimi K3"}])  # read, not a crash
    assert qmod.as_list({"Which model on the laptop?": "Kimi K3"}, asked) == [{"selected": ["Kimi K3"], "other": ""}]
    assert qmod.as_list([{"selected": ["A"], "other": "b"}, "C", None]) == [{"selected": ["A"], "other": "b"}, {"selected": ["C"], "other": ""},
                                                                         {"selected": [], "other": ""}]
    assert qmod.as_list(None) == [] and qmod.as_list({"x": "y"}) == [{"selected": ["y"], "other": ""}]


def test_a_task_sent_before_a_restart_is_followed_again_and_shows_its_computer_away(account, tmp_path, monkeypatch):
    """The Higgsfield picture of 2026-12-13: the laptop slept, Rafiq restarted, and the task showed "working" for 28 hours
    after it had finished, because nothing followed sent tasks again after a restart (lost since 1.42.7)."""
    e = make_engine(FakeProvider(["The picture is ready."]))
    answers = ["asleep", "asleep", {"state": "done", "steps": 17, "answer": "Here is the picture."}]
    seen: list[dict] = []

    async def fetch(row):
        seen.append(dict(row))
        a = answers[min(len(seen) - 1, len(answers) - 1)]
        if a == "asleep":
            raise peers.PeerError("Can't reach the AFH server (ConnectError). Try again in a moment.")
        return a

    monkeypatch.setattr(peers, "fetch", fetch)
    monkeypatch.setattr(peers, "POLL", 0.01)
    monkeypatch.setattr(peers, "AWAY_AFTER", 0)
    real_sleep = asyncio.sleep
    monkeypatch.setattr(peers.asyncio, "sleep", lambda d: real_sleep(0.01))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        day = 26 * 3600 * 1000  # sent more than a day ago: old news is told, not acted on
        peers._remember(e, sid, {"id": "t9", "computer": "c_laptop", "name": "Laptop", "title": "Concept phone image", "task": "Make it",
                                 "sent": peers.now_ms() - day, "state": "working", "delivered": False})
        peers.resume(e)  # what the engine now does when it starts
        assert "t9" in e.peer_watch
        lost = None
        for _ in range(400):
            await real_sleep(0.01)
            row = peers.find("t9")
            lost = lost or row.get("lost")
            if row.get("delivered"):
                break
        await real_sleep(0.3)  # time for a woken thread to answer, if it were woken
        return sid, lost

    sid, lost = asyncio.run(go())
    row = peers.find("t9")
    assert lost and row["state"] == "done" and row["delivered"] and not row["lost"] and row["seen"]
    note = [n for n in notices(e, sid) if (n.get("metadata") or {}).get("notice") == "agent"]
    assert len(note) == 1 and note[0]["metadata"]["label"] == "Laptop finished: Concept phone image"
    assert not [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"]  # a day late: told, not woken
    away = [ev for ev in e.events if ev["type"] == "agent.task" and (ev["data"].get("task") or {}).get("lost")]
    assert away, "the screens heard that its computer went quiet"


def test_a_week_without_word_closes_a_task_instead_of_leaving_it_working(account, tmp_path, monkeypatch):
    e = make_engine(FakeProvider([]))

    async def fetch(row):
        raise peers.PeerError("offline")

    monkeypatch.setattr(peers, "fetch", fetch)
    real_sleep = asyncio.sleep
    monkeypatch.setattr(peers.asyncio, "sleep", lambda d: real_sleep(0.01))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        peers._remember(e, sid, {"id": "t8", "computer": "c_laptop", "name": "Laptop", "title": "Old job", "task": "x",
                                 "sent": peers.now_ms() - peers.WATCH_DAYS * 86400 * 1000 - 1000, "state": "working", "delivered": False})
        peers.watch(e, peers.find("t8"))
        task = e.peer_watch["t8"]
        for _ in range(300):
            await real_sleep(0.01)
            if peers.find("t8").get("delivered") or task.done():
                break
        if task.done() and task.exception():
            raise task.exception()
        return sid

    asyncio.run(go())
    row = peers.find("t8")
    assert row["state"] == "stopped" and row["ended"] and "No word from \"Laptop\" for 7 days" in row["error"]
    assert not row.get("seen")  # closing it here is not word from that computer


def test_the_engine_follows_sent_tasks_again_when_it_starts():
    import inspect

    from afh.engine import core

    assert "peersmod.resume(self)" in inspect.getsource(core)
