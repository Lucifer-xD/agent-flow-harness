"""1.66: Rafiq manages the work and AFH does it. The brief is sent alone and the session is told who manages it, a new
project is made where the user said, the model is the user's choice, a report is reviewed before the user hears of it,
and Rafiq's page shows what is left on its plans."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from afh import cloud, store
from afh.engine import desk, peers
from afh.engine.types import ToolContext

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture


@pytest.fixture
def desk_home(home, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(cloud, "CONFIG", home / "cloud.json")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "user"))
    monkeypatch.setattr(desk, "_known", lambda key: tmp_path / "user" / desk.PLACES[key])
    (tmp_path / "user" / "Desktop").mkdir(parents=True)
    (tmp_path / "user" / "Documents").mkdir()
    for box in (desk.DESK, desk.OUTBOX, desk.STATUS, desk._wake, desk._ids, desk._failed):
        box.clear()
    yield home
    for box in (desk.DESK, desk.OUTBOX, desk.STATUS, desk._wake, desk._ids, desk._failed):
        box.clear()


def ctx_of(engine, sid, tmp_path):
    return ToolContext(session_id=sid, message_id="m1", directory=str(tmp_path), permissions=None, snapshots=None, emit=lambda *a: None, engine=engine)


def test_the_persona_makes_rafiq_the_manager(desk_home, monkeypatch):
    e = make_engine(FakeProvider([]))
    text = peers.persona(e)
    assert "# Your job: you manage the work, AFH does it" in text and "{job}" not in text
    for must in ("`new_project`", "always the user's choice", "## The brief", "`done_when`", "## How the pieces fit", "to that same", "carry on from there", "# Your memory", "In the same turn you learn it",
                 "Keep your own turns short and cheap"):
        assert must in text, must
    assert "Real work (building or fixing code" not in text


def test_a_new_project_is_made_where_the_user_said_and_nowhere_else(desk_home, tmp_path):
    user = tmp_path / "user"
    with pytest.raises(PermissionError, match="work in my projects"):
        desk.new_project("Zeitoun", "Desktop")
    peers.set_config(accept=True, mode="full", projects=True)
    made = desk.new_project("  Zeitoun  Site ", "Desktop")
    assert made == str((user / "Desktop" / "Zeitoun Site").resolve()) and Path(made).is_dir()
    assert store.load_settings()["projects"][0] == made  # it is one of their projects now, in the sidebar
    assert desk.new_project("Zeitoun Site", "desktop") == made  # asked again: the same project
    assert desk.new_project("api", "Documents/work") == str((user / "Documents" / "work" / "api").resolve())
    (user / "Desktop" / "old").mkdir()
    (user / "Desktop" / "old" / "a.txt").write_text("x")
    with pytest.raises(ValueError, match="already there with files"):
        desk.new_project("old", "Desktop")
    assert desk.new_project("old", "Desktop", existing=True).endswith("old")
    for bad in ("../x", "a/b", "con:", ""):
        with pytest.raises(ValueError):
            desk.new_project(bad, "Desktop")
    with pytest.raises(ValueError, match="outside the user's own folders"):
        desk.new_project("x", str(tmp_path / "elsewhere"))
    with pytest.raises(ValueError, match="Say where"):
        desk.new_project("x", "")
    # a server has no Downloads (or Desktop): the user's is on their own computer, and Rafiq is told so
    with pytest.raises(ValueError, match="has no Downloads folder.*on their own computer"):
        desk.new_project("x", "Downloads")


def test_rafiq_asks_for_the_model_and_makes_the_project_through_the_desk(desk_home, monkeypatch, tmp_path):
    peers.set_config(accept=True, mode="full", projects=True)
    rafiq = make_engine(FakeProvider([]))
    pc = make_engine(FakeProvider(["Built. Checked in the browser: no console errors."]))
    pc.default_model = lambda: {"providerID": "fake", "id": "m"}
    monkeypatch.setattr(peers, "POLL", 0.02)
    monkeypatch.setattr(peers, "profile", lambda: {"name": "Rafiq", "thread": "", "model": {"providerID": "fake", "id": "m"}})

    async def allowed(*a, **k):
        return None

    monkeypatch.setattr(peers, "_allowed", allowed)

    async def go():
        rafiq.loop = pc.loop = asyncio.get_running_loop()
        tool = peers.AgentTool(rafiq)
        sid = rafiq.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full", origin="agent")["id"]
        ctx = ctx_of(rafiq, sid, tmp_path)
        models = [{"ref": "fake/m", "name": "M", "provider": "Fake", "efforts": ["low", "high"]}]

        async def pc_asks(version="1.66.0"):
            body = {"id": "pc_1", "name": "PC", "accept": True, "projectsOn": True, "projects": desk.projects(), "models": models,
                    "version": version, "tasks": {**desk._report(pc), **desk._refused()}, "hold": 0.05}
            for cmd in (await desk.poll(body))["do"]:
                await desk._do(pc, cmd)

        await pc_asks()
        brief = "صفحة هبوط لمطعم دار زيتون.\n\n**Details:**\n- وسط القاهرة"
        base = {"action": "send", "to": "PC", "task": brief, "new_project": "Rafiq Test", "place": "Desktop", "title": "Landing page",
                "done_when": ["index.html opens in a browser"]}
        # the model is the user's choice: not named, not sent
        no_model = await tool.run(ctx, base)
        assert no_model.is_error and "no `model`" in no_model.text and "question tool" in no_model.text
        no_effort = await tool.run(ctx, {**base, "model": "fake/m"})
        assert no_effort.is_error and "effort levels (low, high)" in no_effort.text
        assert (await tool.run(ctx, {**base, "model": "fake/m", "effort": "max"})).is_error
        assert (await tool.run(ctx, {**base, "model": "fake/m", "effort": "high", "folder": "shop"})).is_error  # one or the other
        assert not desk.OUTBOX.get("pc_1")
        # an older AFH there can't make the folder: said in words, nothing started
        await pc_asks("1.65.0")
        old = await tool.run(ctx, {**base, "model": "fake/m", "effort": "high"})
        assert old.is_error and "older than 1.66.0" in old.text
        await pc_asks()
        sending = asyncio.create_task(tool.run(ctx, {**base, "model": "fake/m", "effort": "high"}))
        await asyncio.sleep(0.1)
        await pc_asks()
        thread = next(iter(desk._ids.values()))
        s = pc.store.get_session(thread)
        want = str((tmp_path / "user" / "Desktop" / "Rafiq Test").resolve())
        assert s["location"]["directory"] == want and Path(want).is_dir() and store.load_settings()["projects"][0] == want
        assert s["model"] == {"providerID": "fake", "id": "m", "variant": "high"}
        await pc.runs[thread].task
        req = pc.providers["fake"].requests[0]
        assert req.messages[0].text == brief + "\n\n**يعتبر خلص لما**\n1. index.html opens in a browser"  # the brief as laid out, nothing wrapped around it
        assert "This session was opened by Rafiq, the user's personal agent, who manages this work for them" in req.system
        await pc_asks()
        res = await sending
        assert 'in the new project "Rafiq Test"' in res.text and "on fake/m" in res.text
        await pc_asks()
        done = await tool.run(ctx, {"action": "check", "id": res.metadata["task"]})
        assert f"Its folder: {want}." in done.text and "no console errors" in done.text
        # "default" is a choice the user can make
        sending = asyncio.create_task(tool.run(ctx, {"action": "send", "to": "PC", "task": "x", "model": "default", "done_when": ["It opens in a browser."]}))
        await asyncio.sleep(0.1)
        assert desk.OUTBOX["pc_1"][0]["model"] == ""
        sending.cancel()

    asyncio.run(go())


def test_a_session_here_is_told_who_manages_it_and_a_reply_carries_on(desk_home, monkeypatch, tmp_path):
    e = make_engine(FakeProvider(["Half done, then an error.", "Finished the rest."]))
    e.default_model = lambda: {"providerID": "fake", "id": "m"}
    monkeypatch.setattr(peers, "POLL", 0.02)
    monkeypatch.setattr(peers, "profile", lambda: {"name": "Nova", "thread": "", "model": {"providerID": "fake", "id": "m"}})

    async def allowed(*a, **k):
        return None

    monkeypatch.setattr(peers, "_allowed", allowed)

    async def go():
        e.loop = asyncio.get_running_loop()
        tool = peers.AgentTool(e)
        sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full", origin="agent")["id"]
        ctx = ctx_of(e, sid, tmp_path)
        sent = await tool.run(ctx, {"action": "send", "to": "here", "task": "Build the site.", "new_project": "my-site", "model": "default", "wait": 5, "done_when": ["It opens in a browser."]})
        tid = sent.metadata["task"]
        s = e.store.get_session(tid)
        assert s["location"]["directory"] == str((peers.workspace() / "projects" / "my-site").resolve())
        first = e.providers["fake"].requests[0]
        assert first.messages[0].text == "Build the site.\n\n**Done when**\n1. It opens in a browser." and "opened by Nova, the user's personal agent" in first.system
        replied = await tool.run(ctx, {"action": "reply", "id": tid, "text": "Continue from where you stopped: the menu is left.", "wait": 5})
        assert "Finished the rest." in replied.text
        assert [m.text for m in e.providers["fake"].requests[-1].messages][-1] == "Continue from where you stopped: the menu is left."
        assert len(e.store.list_sessions(s["location"]["directory"])) == 1  # the same session, not a new one
        # it lives on the user's own computer and they said where: the project is made there, switch or no switch
        seen = []
        was = e.publish
        e.publish = lambda ev: (seen.append(ev), was(ev))[1]
        there = await tool.run(ctx, {"action": "send", "to": "here", "task": "Build the menu.", "new_project": "Zeitoun", "place": "Desktop", "model": "default", "wait": 5, "done_when": ["It opens in a browser."]})
        made = e.store.get_session(there.metadata["task"])["location"]["directory"]
        assert made == str((tmp_path / "user" / "Desktop" / "Zeitoun").resolve()) and made in there.text
        assert store.load_settings()["projects"][0] == made
        assert any(ev.get("type") == "projects.changed" and ev["data"]["path"] == made and ev["data"]["by"] == "Nova" for ev in seen)
        # no such place on this machine: he is told to send it to the user's computer, and nothing is made
        nope = await tool.run(ctx, {"action": "send", "to": "here", "task": "Build it.", "new_project": "X", "place": "Downloads", "model": "default", "done_when": ["It opens in a browser."]})
        assert nope.is_error and "on their own computer" in nope.text

    asyncio.run(go())


def test_rafiq_is_told_to_review_a_report_before_the_user_hears_of_it(desk_home, monkeypatch, tmp_path):
    e = make_engine(FakeProvider(["ok"]))
    rafiq = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full", origin="agent")["id"]
    plain = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
    monkeypatch.setattr(peers, "_wake", lambda *a: None)
    for n, sid in enumerate((rafiq, plain)):
        task = peers.record({"id": f"t{n}", "computer": "c", "name": "PC", "title": "Site", "thread": sid, "sent": 1, "delivered": False})
        peers.deliver(e, sid, task, {"id": f"t{n}", "state": "done", "steps": 4, "answer": "Built it.", "folder": "C:/x"})
    note = lambda sid: [m["text"] for m in e.store.list_messages(sid) if m.get("type") == "synthetic"][-1]  # noqa: E731
    assert "You manage this session" in note(rafiq) and "`reply` to this same task (id t0)" in note(rafiq) and "Its folder: C:/x." in note(rafiq)
    assert "You manage this session" not in note(plain)
    assert peers.AGENT_WAKES > peers.WAKES


def test_rafiqs_page_gets_what_is_left_on_its_plans(desk_home, monkeypatch, tmp_path):
    from afh.engine import usage

    e = make_engine(FakeProvider([]))
    monkeypatch.setattr(peers, "profile", lambda: {"name": "Rafiq", "thread": "", "model": {"providerID": "fake", "id": "m"}})

    async def report(cfg, st=None, force=False):
        return {"providerID": cfg.id, "name": "Fake", "account": "a@b", "plan": "plus", "source": "live", "updated": 5,
                "windows": [{"id": "5h", "label": "5-hour", "usedPercent": 42.0, "resetsAt": 9}], "rates": [], "apiKey": "never"}

    monkeypatch.setattr(usage, "report", report)
    got = asyncio.run(peers.agent_usage(e))
    row = got["usage"][0]
    assert row["current"] is True and row["windows"][0]["usedPercent"] == 42.0 and row["plan"] == "plus" and "apiKey" not in row
    assert got["model"] == {"providerID": "fake", "id": "m"}
