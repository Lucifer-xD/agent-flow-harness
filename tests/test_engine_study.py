"""The engine pass of 1.71: the goal's independent judge, finished background jobs reaching the model, and the rest
of what the study of other engines turned up. Driven by the scripted fake model of test_engine_features."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from afh import store as appstore
from afh.engine import state as statemod

from tests.test_engine_features import FakeProvider, home, make_engine, notices, run_prompt, text_of, tool_results  # noqa: F401


class Judged(FakeProvider):
    """The scripted model, with the goal judge's calls answered from their own list (and kept apart)."""

    def __init__(self, replies, verdicts):
        super().__init__(replies)
        self.verdicts = list(verdicts)
        self.judged = []

    async def stream(self, req):
        if (req.system or "").startswith("You check whether a goal was really reached"):
            self.judged.append(req)
            yield {"type": "text.delta", "text": "ANSWER: " + (self.verdicts.pop(0) if self.verdicts else "DONE")}
            yield {"type": "finish", "reason": "stop"}
            return
        async for ev in super().stream(req):
            yield ev


@pytest.fixture
def judge_on(home):  # noqa: F811
    appstore.save_settings({"defaultMode": "full", "goals": {"autopilot": True, "maxTurns": 3, "judge": True}})
    return home


# ---- the goal's judge ----------------------------------------------------------------------------------------


def test_judge_verdict_reads_one_line():
    assert statemod.judge_verdict("DONE") == ("done", "")
    assert statemod.judge_verdict("Thinking...\n**CONTINUE: the tests were never run**") == ("continue", "the tests were never run")
    assert statemod.judge_verdict("ask: which database?") == ("ask", "which database?")
    assert statemod.judge_verdict("I think it is fine") is None


def test_achieved_is_sent_back_when_the_record_does_not_show_it(judge_on, tmp_path):
    p = Judged([
        [("goal", {"status": "achieved", "summary": "All tests pass", "evidence": "I ran them"})],  # nothing was run
        [("shell", {"command": "echo 3 passed"})],
        [("goal", {"status": "achieved", "summary": "All tests pass", "evidence": "echo printed 3 passed"})],
        "Final report.",
    ], ["CONTINUE: no test command appears in the record", "DONE"])
    e = make_engine(p)
    sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
    e.set_goal(sid, "make the tests pass", "the test command exits 0", autopilot=False)
    asyncio.run(run_prompt(e, tmp_path, "start", sid=sid))
    parts = tool_results(e, sid)
    assert parts[0]["state"]["status"] == "error" and "no test command appears in the record" in text_of(parts[0])
    g = e.goal(sid)
    assert g["status"] == "achieved" and not g.get("unchecked")
    # the judge saw what really ran, not only the claim
    assert "(nothing was run)" in p.judged[0].messages[0].text
    assert "[shell] echo 3 passed (exit 0)" in p.judged[1].messages[0].text and "3 passed" in p.judged[1].messages[0].text


def test_a_worker_that_insists_is_believed_but_marked_unchecked(judge_on, tmp_path):
    claim = [("goal", {"status": "achieved", "summary": "done"})]
    p = Judged([claim, claim, claim, "Report."], ["CONTINUE: nothing ran", "CONTINUE: nothing ran", "CONTINUE: still nothing ran"])
    e = make_engine(p)
    sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
    e.set_goal(sid, "ship it", autopilot=False)
    asyncio.run(run_prompt(e, tmp_path, "start", sid=sid))
    g = e.goal(sid)
    assert g["status"] == "achieved" and g["unchecked"] == "still nothing ran" and g["refused"] == 2
    assert "on your word only" in text_of(tool_results(e, sid)[2])


def test_autopilot_does_not_push_past_a_question_or_a_dead_end(judge_on, tmp_path):
    p = Judged(["Which database should I use, Postgres or SQLite?"], [])
    e = make_engine(p)
    sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
    e.set_goal(sid, "add storage", max_turns=5)
    asyncio.run(run_prompt(e, tmp_path, "start", sid=sid))
    assert len(p.requests) == 1 and p.judged == [] and e.goal(sid)["turns"] == 0  # a question mark needs no judge
    assert any("waiting for your answer" in (ev["data"].get("label") or "") for ev in e.events if ev["type"] == "session.notice")

    p2 = Judged(["I tried everything."], ["BLOCKED: the API key is missing"])
    e2 = make_engine(p2)
    sid2 = e2.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
    e2.set_goal(sid2, "call the API", max_turns=5)
    asyncio.run(run_prompt(e2, tmp_path, "start", sid=sid2))
    assert len(p2.requests) == 1 and e2.goal(sid2)["exhausted"] is True
    assert any("the API key is missing" in (ev["data"].get("label") or "") for ev in e2.events if ev["type"] == "session.notice")


def test_autopilot_says_what_is_missing_and_confirms_when_done(judge_on, tmp_path):
    p = Judged(["I looked around.", [("shell", {"command": "echo built"})], "Built it.", [("goal", {"status": "achieved", "summary": "ok"})], "Report."],
               ["CONTINUE: the build was not run", "DONE", "DONE"])
    e = make_engine(p)
    sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
    e.set_goal(sid, "make it build", max_turns=5)
    asyncio.run(run_prompt(e, tmp_path, "start", sid=sid))
    sent = [n["text"] for n in notices(e, sid)]
    assert "found this still missing or not verified: the build was not run" in sent[0]
    assert "finds the goal reached" in sent[1]
    assert e.goal(sid)["status"] == "achieved"


# ---- a background job that ends tells the model -----------------------------------------------------------------


def _py(code: str) -> str:
    import sys

    return ("& " if sys.platform == "win32" else "") + f'"{sys.executable}" -c "{code}"'


def test_a_finished_background_job_wakes_the_idle_thread(home, tmp_path):  # noqa: F811
    p = FakeProvider([
        [("shell", {"command": _py("import time; print('starting', flush=True); time.sleep(1.5); print('built ok')"), "background": True})],
        "The build is running; I will look when it is done.",
        "The build finished: built ok.",
    ])
    e = make_engine(p)

    async def go():
        s = await run_prompt(e, tmp_path, "build it in the background")
        sid = s["id"]
        for _ in range(100):  # the job ends, the grace passes, the thread is woken and answers
            await asyncio.sleep(0.1)
            if len(p.requests) >= 3 and sid not in e.runs:
                break
        await e.jobs.stop_all()
        return sid

    sid = asyncio.run(go())
    note = [n for n in notices(e, sid) if (n.get("metadata") or {}).get("notice") == "job"]
    assert len(note) == 1 and "ended on its own" in note[0]["text"] and "exit code 0" in note[0]["text"] and "built ok" in note[0]["text"]
    assert len(p.requests) == 3 and "ended on its own" in p.requests[2].messages[-1].text
    last = [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"][-1]
    assert "The build finished" in "".join(c.get("text", "") for c in last["content"])


def test_a_job_the_model_watched_to_its_end_is_not_announced_twice(home, tmp_path):  # noqa: F811
    p = FakeProvider([
        [("shell", {"command": _py("import time; time.sleep(0.6); print('done')"), "background": True})],
        [("jobs", {"action": "output", "id": "job1", "wait": 20})],
        "It is done.",
    ])
    e = make_engine(p)

    async def go():
        s = await run_prompt(e, tmp_path, "run it and wait")
        await asyncio.sleep(2.2)  # past the grace
        await e.jobs.stop_all()
        return s["id"]

    sid = asyncio.run(go())
    assert [n for n in notices(e, sid) if (n.get("metadata") or {}).get("notice") == "job"] == []
    assert len(p.requests) == 3


def test_finished_jobs_stop_waking_a_thread_after_a_few_times(home, tmp_path):  # noqa: F811
    e = make_engine(FakeProvider([]))
    s = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")
    started = []
    e.start_run = lambda session: started.append(session["id"])  # noqa: E731

    class J:
        session_id, id, command, description, exit_code, started, ended = s["id"], "job9", "npm run dev", "", 1, 0.0, 5.0

        def tail(self, n):
            return "crashed"

    for _ in range(5):
        e.job_ended(J())
    assert len(started) == e.JOB_WAKES == 3
    assert len([n for n in notices(e, s["id"]) if n["metadata"]["notice"] == "job"]) == 5  # every end is still in the thread


# ---- undo puts back what a command changed ---------------------------------------------------------------------


def test_undo_restores_files_a_command_changed(home, tmp_path):  # noqa: F811
    from afh.engine import shadow

    if not shadow.git():
        pytest.skip("git is not installed")
    project = tmp_path / "proj"
    (project / "src").mkdir(parents=True)
    (project / "src" / "a.txt").write_text("one", encoding="utf-8")
    (project / "keep.txt").write_text("mine", encoding="utf-8")
    code = "open('src/a.txt','w').write('two'); open('b.txt','w').write('new'); import os; os.remove('keep.txt')"
    p = FakeProvider([[("shell", {"command": _py(code)})], [("shell", {"command": "git status"})], "Done."])
    e = make_engine(p)
    s = asyncio.run(run_prompt(e, project, "change things"))
    sid = s["id"]
    assert (project / "src" / "a.txt").read_text() == "two" and (project / "b.txt").exists() and not (project / "keep.txt").exists()
    changed = tool_results(e, sid)[0]["state"]["metadata"]["changed"]
    assert sorted((Path(c["file"]).name, c["status"]) for c in changed) == [("a.txt", "modified"), ("b.txt", "added"), ("keep.txt", "deleted")]
    assert not (project / ".git").exists()  # the project's own folder gets no git store of AFH's
    first = next(m for m in e.store.list_messages(sid) if m.get("type") == "user")
    (project / "other.txt").write_text("the user's own, made meanwhile", encoding="utf-8")
    e.revert_stage(sid, first["id"], files=True, messages=False)
    assert (project / "src" / "a.txt").read_text() == "one" and not (project / "b.txt").exists()
    assert (project / "keep.txt").read_text() == "mine"
    assert (project / "other.txt").exists()  # only what the command changed is touched


def test_looking_commands_are_not_photographed():
    from afh.engine import shadow

    for cmd in ("git status", "ls -la | grep x", "Get-ChildItem -Recurse", "git log --oneline -3; git diff", "node --version", "cat a.txt"):
        assert shadow.only_looks(cmd), cmd
    for cmd in ("npm install", "git checkout main", "echo x > a.txt", "python make.py", "prettier --write .", "ls $(x)"):
        assert not shadow.only_looks(cmd), cmd
