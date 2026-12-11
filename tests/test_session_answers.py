"""A session that stops to ask is answered where the user is talking (1.75): a question or a design choice a sent
task waits on travels whole to the one who sent it, shows as a card in Rafiq's chat, and the answer comes back to
the session. A step's yes is never passed along: it stays with the computer the session runs on."""

from __future__ import annotations

import asyncio

import pytest

from afh import cloud
from afh.engine import peers

from test_engine_features import FakeProvider, home, make_engine, tool_results  # noqa: F401 - `home` is a fixture
from test_peers import LAPTOP, account, settle  # noqa: F401 - `account` is a fixture

OTHER = {"id": "c_other", "name": "Other"}
DESIGN = {"title": "Sign-in page", "platform": "web", "options": [
    {"name": "Calm", "summary": "Soft and airy.", "screens": [{"name": "Sign in", "device": "desktop", "file": ".afh/designs/login/a/signin.html"}]},
    {"name": "Bold", "summary": "Dark with one loud colour.", "screens": [{"name": "Sign in", "device": "desktop", "file": ".afh/designs/login/b/signin.html"}]},
]}
QUESTION = {"questions": [{"question": "Which port should it use?", "options": [{"label": "8080", "description": "the usual"}, {"label": "3000"}]}]}


def mockups():
    for letter in "ab":
        d = peers.workspace() / ".afh" / "designs" / "login" / letter
        d.mkdir(parents=True, exist_ok=True)
        (d / "signin.html").write_text(f"<h1>Option {letter}</h1>", encoding="utf-8")
    (peers.workspace() / "notes.html").write_text("<p>not a mockup</p>", encoding="utf-8")


async def waiting(engine):
    for _ in range(300):
        await asyncio.sleep(0.01)
        if engine.pending:
            return next(iter(engine.pending.values()))
    raise AssertionError("it never asked")


def server_with(replies, mode="full"):
    server = make_engine(FakeProvider(replies))
    server.default_model = lambda: {"providerID": "fake", "id": "m"}
    peers.set_config(accept=True, mode=mode)
    return server


def test_a_design_choice_travels_whole_and_the_sender_brings_the_answer(account):
    server = server_with([[("design", DESIGN)], "Building option B."])
    mockups()

    async def go():
        server.loop = asyncio.get_running_loop()
        v = await peers.start_task(server, LAPTOP, {"task": "design the sign-in page"})
        req = await waiting(server)
        seen = peers.view(server, LAPTOP, v["id"])
        assert seen["state"] == "waiting" and len(seen["waiting"]) == 1
        w = seen["waiting"][0]
        assert w["id"] == req.id and w["action"] == "design"
        assert [o["letter"] for o in w["design"]["options"]] == ["A", "B"] and w["design"]["options"][1]["name"] == "Bold"
        path = w["design"]["options"][1]["screens"][0]["path"]
        # its screens can be read by the one who sent the task, and nothing else can
        assert peers.task_file(server, LAPTOP, v["id"], path) == {"html": "<h1>Option b</h1>"}
        for who, what in ((LAPTOP, str(peers.workspace() / "notes.html")), (OTHER, path), (LAPTOP, "")):
            with pytest.raises(KeyError):
                peers.task_file(server, who, v["id"], what)
        # another computer cannot answer it, nor an id that is not this task's
        with pytest.raises(KeyError):
            peers.task_answer(server, OTHER, v["id"], req.id, {"decision": "answer", "answers": [{"choice": "A"}]})
        with pytest.raises(KeyError):
            peers.task_answer(server, LAPTOP, v["id"], "per_nope", {"decision": "answer"})
        assert server.pending
        peers.task_answer(server, LAPTOP, v["id"], req.id, {"decision": "answer", "answers": [{"choice": "B", "notes": "bigger buttons"}]})
        await settle(server)
        return v["id"]

    sid = asyncio.run(go())
    result = tool_results(server, sid)[0]
    assert result["state"]["status"] == "completed" and result["state"]["metadata"]["answer"] == {"choice": "B", "notes": "bigger buttons"}
    assert peers.view(server, LAPTOP, sid)["answer"] == "Building option B." and peers.view(server, LAPTOP, sid)["waiting"] == []
    # what the user chose there travels with the report, so the one who sent the task never asks about the other options
    assert peers.view(server, LAPTOP, sid)["decided"] == ['chose design B (Bold), with this note: "bigger buttons"']
    assert "- The user chose design B (Bold)" in peers.describe(peers.view(server, LAPTOP, sid), "Server")


def test_a_question_is_answered_by_the_sender_but_a_step_is_not(account):
    server = server_with([[("question", QUESTION)], [("shell", {"command": "echo hi"})], "Done."], mode="ask")

    async def go():
        server.loop = asyncio.get_running_loop()
        v = await peers.start_task(server, LAPTOP, {"task": "start the server"})
        req = await waiting(server)
        w = peers.view(server, LAPTOP, v["id"])["waiting"][0]
        assert w["questions"][0]["question"] == "Which port should it use?" and w["id"] == req.id
        peers.task_answer(server, LAPTOP, v["id"], req.id, {"decision": "once", "answers": [{"selected": ["3000"]}]})
        for _ in range(300):
            await asyncio.sleep(0.01)
            step = next((r for r in server.pending.values() if r.action != "question"), None)
            if step:
                break
        assert step is not None, "the step never asked"
        seen = peers.view(server, LAPTOP, v["id"])["waiting"]
        assert seen[0]["id"] == step.id and "questions" not in seen[0] and "design" not in seen[0] and peers.answerable({"waiting": seen}) == []
        for decision in ("once", "always", "answer"):
            with pytest.raises(ValueError):
                peers.task_answer(server, LAPTOP, v["id"], step.id, {"decision": decision})
        assert step.id in server.pending  # still the user's to give, on that computer
        step.reply("reject", "no")
        await settle(server)
        return v["id"]

    sid = asyncio.run(go())
    first = tool_results(server, sid)[0]
    assert first["state"]["metadata"]["answers"] == [{"selected": ["3000"], "other": ""}]


def test_the_answer_tool_fits_what_the_task_asks():
    design = {"id": "per_d", "action": "design", "design": {"title": "Sign-in page", "options": [{"letter": "A", "name": "Calm"}, {"letter": "B", "name": "Bold"}]}}
    ask = {"id": "per_q", "action": "question", "questions": [{"question": "Which port?", "options": [{"label": "8080"}, {"label": "3000"}]},
                                                               {"question": "Which name?", "options": [{"label": "api"}, {"label": "web"}]}]}
    a, said = peers._tool_answer({"waiting": [design]}, {"choice": "b", "notes": "bigger   buttons"})
    assert a == {"rid": "per_d", "decision": "answer", "answers": [{"choice": "B", "notes": "bigger buttons"}]}
    assert said == 'chose design B (Bold), with this note: "bigger buttons"'
    a, said = peers._tool_answer({"waiting": [design]}, {"notes": "all too dark"})
    assert a["answers"] == [{"choice": "", "notes": "all too dark"}] and said.startswith("asked for new design options")
    for bad in ({"choice": "E"}, {}):
        with pytest.raises(ValueError):
            peers._tool_answer({"waiting": [design]}, bad)
    # a label is taken as written, whatever its case; words that are none of the choices go as the user's own answer
    a, said = peers._tool_answer({"waiting": [ask]}, {"choice": ["3000", "gateway"]})
    assert a == {"rid": "per_q", "decision": "once", "answers": [{"selected": ["3000"], "other": ""}, {"selected": [], "other": "gateway"}]}
    assert said == 'answered "Which port?": 3000; "Which name?": gateway'
    one = {"id": "per_1", "action": "question", "questions": [{"question": "Which?", "multiple": True, "options": [{"label": "Red"}, {"label": "Blue"}]}]}
    assert peers._tool_answer({"waiting": [one]}, {"choice": ["red", "blue"]})[0]["answers"] == [{"selected": ["Red", "Blue"], "other": ""}]
    assert peers._tool_answer({"waiting": [one]}, {"choice": "Blue", "notes": "but lighter"})[0]["answers"] == [{"selected": ["Blue"], "other": "but lighter"}]
    # several things waiting: it must say which; nothing answerable: it says so
    with pytest.raises(ValueError, match="request"):
        peers._tool_answer({"waiting": [design, ask]}, {"choice": "A"})
    assert peers._tool_answer({"waiting": [design, ask]}, {"choice": "A", "request": "per_d"})[0]["rid"] == "per_d"
    with pytest.raises(ValueError, match="not waiting"):
        peers._tool_answer({"waiting": [{"id": "per_s", "action": "shell", "resources": ["npm i"]}]}, {"choice": "A"})


def test_the_model_is_told_to_bring_the_choice_to_the_user_not_to_send_them_away():
    design = {"id": "per_d", "action": "design", "design": {"title": "Sign-in page", "options": [{"letter": "A", "name": "Calm", "summary": "Soft."}, {"letter": "B", "name": "Bold"}]}}
    said = peers.describe({"state": "waiting", "waiting": [design]}, "My PC")
    assert "A: Calm (Soft.)" in said and "B: Bold" in said and "`answer`" in said and "Never send them to open the session" in said
    step = peers.describe({"state": "waiting", "waiting": [{"id": "per_s", "action": "shell", "resources": ["npm i"]}]}, "My PC")
    assert "shell npm i" in step and "Only the user can give it" in step and "`answer`" not in step


def test_his_day_carries_what_a_waiting_session_asks(home):  # noqa: F811
    engine = make_engine(FakeProvider([]))
    design = {"id": "per_d", "action": "design", "resources": [], "design": {"title": "Sign-in page", "options": []}}
    job = {"id": "dsk_1", "via": "line", "name": "My PC", "title": "Design the sign-in page", "state": "waiting", "sent": 5, "waiting": [design, {"action": "shell"}]}
    row = peers.board(engine, [], [], [], [job], False)["queue"][0]
    assert row["kind"] == "session" and row["job"] == "dsk_1" and row["asks"] == [design]


def test_both_lists_of_what_one_computer_may_ask_another_know_the_new_paths():
    import importlib.util
    import re
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "relay" / "app.py").read_text(encoding="utf-8")
    relay_path = re.compile(re.search(r'PEER_PATH = re\.compile\(r"(.+)"\)', src).group(1))
    assert importlib.util.find_spec("afh.cloud")
    for p in ("tasks/ses_1/answer", "tasks/ses_1/file"):
        assert cloud.PEER_PATH.fullmatch("/api/peer/" + p) and relay_path.fullmatch(p)
    for p in ("tasks/ses_1/permissions", "tasks/ses_1/answer/x"):
        assert not cloud.PEER_PATH.fullmatch("/api/peer/" + p) and not relay_path.fullmatch(p)


def test_a_report_is_reviewed_as_the_users_own_choice_left_the_brief(home):  # noqa: F811
    engine = make_engine(FakeProvider([]))
    sid = engine.create_session(str(home), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
    task = {"id": "dsk_1", "checks": ["the six mockup files exist", "index.html opens with no console errors"], "decided": ["chose design B (Northern Night)"]}
    assert peers.review(engine, sid, task) == ""  # an ordinary thread is not a manager
    engine._patch_afh(sid, origin="agent")
    said = peers.review(engine, sid, task)
    assert "1. the six mockup files exist" in said and "What the user decided there themself while it worked is listed above" in said
    assert "never send the session back to work on, check or polish an option they did not choose" in said
    assert "is listed above" not in peers.review(engine, sid, {"id": "dsk_2", "checks": ["it builds"]})
    # the session's own rules say the same of its report, and the brief's checks are about the finished result
    assert "the options they did not choose need no further work and no proof" in peers.MANAGED
    spec = peers.AgentTool.spec.parameters["properties"]
    assert "never of a step that is over once the user has chosen" in spec["done_when"]["description"]
    assert "answer" in spec["action"]["enum"] and {"choice", "notes", "request"} <= set(spec)

