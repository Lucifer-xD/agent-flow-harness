"""1.62: pause a run, the "not a robot" check that calls the user, Rafiq's desk (work for a computer down its line),
and "show it once" (recording what the user does in the agent's browser)."""

from __future__ import annotations

import asyncio

import pytest

from afh import cloud, store
from afh.engine import desk, device, peers, robotcheck, showme
from afh.engine.tools import browser as br

from test_device import FakeEngine, FakeTab, agent  # noqa: F401 - `agent` is a fixture
from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture


@pytest.fixture(autouse=True)
def clean():
    """What these features keep in memory is put back as it was for the next test file."""
    yield
    for box in (robotcheck.CHECKS, robotcheck._called, showme.RECORDING, desk.DESK, desk.OUTBOX, desk.STATUS, desk._wake, desk._ids, desk._failed):
        box.clear()
    br.LAST_URL.pop("s_agent", None)


# ---- pause -------------------------------------------------------------------------------------


def test_a_paused_run_waits_between_steps_reads_notes_and_goes_on(home, tmp_path):
    e = make_engine(FakeProvider([[("todo", {"todos": [{"content": "a", "status": "in_progress"}]})], "Done."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        assert e.pause(sid) is False  # nothing running
        await e.prompt(sid, "do it")
        assert e.pause(sid) is True and e.is_paused(sid)
        await asyncio.sleep(0.3)
        assert e.is_running(sid)  # held, not ended
        calls = len(e.providers["fake"].requests)
        await e.prompt(sid, "also say hi")  # a note while paused: read when it goes on
        await asyncio.sleep(0.2)
        assert len(e.providers["fake"].requests) == calls
        e.resume(sid)
        await asyncio.wait_for(e.runs[sid].task, 5)
        return sid

    asyncio.run(go())
    types = [ev["type"] for ev in e.events]
    assert "session.execution.paused" in types and "session.execution.resumed" in types and "session.execution.succeeded" in types


def test_stop_ends_a_paused_run(home, tmp_path):
    e = make_engine(FakeProvider(["never"]))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        await e.prompt(sid, "x")
        e.pause(sid)
        await asyncio.sleep(0.1)
        e.interrupt(sid)
        await asyncio.wait_for(e.runs[sid].task, 3)

    asyncio.run(go())
    assert [ev["type"] for ev in e.events][-1] == "session.execution.interrupted"


# ---- the "not a robot" check -------------------------------------------------------------------------


def test_checks_are_told_apart_from_ordinary_pages():
    assert robotcheck.looks_like("Just a moment...", "https://chatgpt.com/") == "Cloudflare's check"
    assert robotcheck.looks_like("", "https://www.google.com/sorry/index?continue=x") == "Google's unusual-traffic check"
    assert robotcheck.looks_like("Sign in", "https://accounts.google.com/", "recaptcha") == "a reCAPTCHA check"
    assert robotcheck.looks_like("Robot Check", "https://www.amazon.com/errors/validateCaptcha") == 'a "not a robot" check'
    for title, url in (("Just a moment of your time: our blog", "https://example.com"), ("Google", "https://www.google.com/search?q=sorry"),
                       ("Security checklist for 2026", "https://example.com/x"), ("", "")):
        assert robotcheck.looks_like(title, url) == ""


def test_the_agent_is_told_to_wait_and_the_user_is_called_once_per_site(monkeypatch):
    robotcheck.CHECKS.clear()
    robotcheck._called.clear()
    calls, told = [], []
    monkeypatch.setattr(device, "tell_check", lambda sid, c: told.append(c))

    async def call_user(engine, site, kind):
        calls.append((site, kind))

    monkeypatch.setattr(robotcheck, "call_user", call_user)

    async def go():
        note = robotcheck.seen(object(), "s1", "Just a moment...", "https://www.chatgpt.com/c/1", agent=True)
        again = robotcheck.seen(object(), "s1", "Just a moment...", "https://chatgpt.com/c/1", agent=True)
        await asyncio.sleep(0)
        assert "Don't try to solve it" in note and "asked the user" in note and "asked the user" in again
        assert robotcheck.view("s1")["site"] == "chatgpt.com"
        assert robotcheck.seen(object(), "s1", "ChatGPT", "https://chatgpt.com/", agent=True) == ""  # moved past it
        assert robotcheck.view("s1") is None
        # an ordinary thread (not the agent): told, nobody called
        assert "the user has to pass it themselves" in robotcheck.seen(None, "s2", "Attention Required! | Cloudflare", "https://x.org/", agent=False)

    asyncio.run(go())
    assert calls == [("chatgpt.com", "Cloudflare's check")]  # once, not for every look at the same page
    assert told[0]["site"] == "chatgpt.com" and told[1] is None


def test_calling_the_user_uses_the_phones_and_telegram(monkeypatch):
    from afh.engine import channels, push

    sent = []

    async def notify(text, kind="message"):
        sent.append(("push", kind, text))
        return 1

    async def say(text, chat=None, buttons=None):
        sent.append(("telegram", text))

    monkeypatch.setattr(push, "on", lambda: True)
    monkeypatch.setattr(push, "notify", notify)
    monkeypatch.setattr(channels, "public", lambda: {"telegram": {"on": True, "paired": True}})
    monkeypatch.setattr(channels.BOT, "say", say)
    monkeypatch.setattr(peers, "profile", lambda: {"name": "Rafiq"})
    out = asyncio.run(robotcheck.call_user(None, "chatgpt.com", "Cloudflare's check"))
    assert out == {"push": 1, "telegram": True}
    assert sent[0][:2] == ("push", "ask") and "Rafiq stopped at Cloudflare's check on chatgpt.com" in sent[0][2]
    assert sent[1][0] == "telegram"


def test_the_live_screen_shows_the_check(agent):
    robotcheck.CHECKS["s_agent"] = {"site": "x.org", "kind": "Cloudflare's check", "url": "https://x.org", "at": 1}
    try:
        st = device._state(FakeEngine(), "s_agent", agent["tab"])
        assert st["check"]["site"] == "x.org" and st["rec"] is None
    finally:
        robotcheck.CHECKS.clear()


# ---- show it once ------------------------------------------------------------------------------------


class PageTab(FakeTab):
    """A tab whose page answers what is under a click."""

    def __init__(self, under):
        super().__init__()
        self.under = under

    async def send(self, method, params=None, timeout=30):
        self.sent.append((method, params or {}))
        if method == "Runtime.evaluate" and "elementFromPoint" in (params or {}).get("expression", ""):
            return {"result": {"value": self.under.pop(0) if self.under else {"d": "", "p": False}}}
        return {}


def test_recording_writes_down_what_the_user_did_and_keeps_passwords_out(agent, monkeypatch):
    tab = PageTab([{"d": "input “Email”", "p": False}, {"d": "input", "p": True}, {"d": "button “Sign in”", "p": False}])
    agent["tab"] = tab
    br.LAST_URL["s_agent"] = "https://shop.example/login"
    said, made = [], []

    async def chat_send(engine, text, files=None, attach=None, voice=False):
        said.append(text)
        return {}

    monkeypatch.setattr(peers, "chat_send", chat_send)
    monkeypatch.setattr(peers, "add_routine", lambda name, prompt, every, time_="", at=0, weekday=0, minutes=60: made.append((name, every, time_, prompt)) or {"id": "r1"})

    async def go():
        st = await device.control(FakeEngine(), {"op": "record", "on": True})
        assert st["control"] is True and st["rec"]["steps"] == 1  # the page it started on
        ev = lambda **k: {"op": "input", "events": [k]}  # noqa: E731
        await device.control(FakeEngine(), ev(k="d", x=10, y=10, btn=0, n=1))
        for ch in "me@x.io":
            await device.control(FakeEngine(), ev(k="kd", key=ch))
        await device.control(FakeEngine(), ev(k="d", x=10, y=40, btn=0, n=1))
        for ch in "hunter2":
            await device.control(FakeEngine(), ev(k="kd", key=ch))
        await device.control(FakeEngine(), ev(k="d", x=50, y=80, btn=0, n=1))
        await device.control(FakeEngine(), ev(k="w", x=1, y=1, dy=300))
        await device.control(FakeEngine(), ev(k="w", x=1, y=1, dy=300))
        await device.control(FakeEngine(), ev(k="kd", key="Enter"))
        with pytest.raises(ValueError, match="name"):
            await device.control(FakeEngine(), {"op": "record", "on": False, "save": True, "name": ""})

    asyncio.run(go())
    # the failed save dropped nothing it shouldn't: record again and save with a name and a time
    async def again():
        await device.control(FakeEngine(), {"op": "record", "on": True})
        await device.control(FakeEngine(), {"op": "nav", "go": "shop.example/orders"})
        out = await device.control(FakeEngine(), {"op": "record", "on": False, "save": True, "name": "Download my invoice", "every": "weekly", "time": "08:30", "weekday": 4})
        assert out["saved"] is True and out["steps"] == 2 and out["rec"] is None

    asyncio.run(again())
    text = said[-1]
    assert "Opened https://shop.example/orders" in text and "“Download my invoice”" in text
    assert made and made[0][:3] == ("Download my invoice", "weekly", "08:30")
    # the first recording, as words: the password is not in it
    lines = showme.describe([{"do": "open", "url": "https://shop.example/login"}, {"do": "click", "x": 10, "y": 10, "what": "input “Email”", "site": "shop.example"},
                             {"do": "type", "text": "me@x.io"}, {"do": "type", "secret": True}])
    assert lines[1] == "Clicked input “Email” at (10, 10) on shop.example" and "Typed something private" in lines[3]


def test_a_recording_keeps_the_password_out_of_the_steps(agent):
    tab = PageTab([{"d": "input", "p": True}])
    agent["tab"] = tab

    async def go():
        await device.control(FakeEngine(), {"op": "record", "on": True})
        await device.control(FakeEngine(), {"op": "input", "events": [{"k": "d", "x": 1, "y": 1, "btn": 0, "n": 1}, {"k": "t", "text": "s3cret!"},
                                                                       {"k": "kd", "key": "Enter"}]})
        r = showme.RECORDING["s_agent"]
        r.flush()
        return list(r.steps)

    steps = asyncio.run(go())
    showme.RECORDING.clear()
    assert {"do": "type", "secret": True} in steps and "s3cret!" not in repr(steps)


def test_handing_the_browser_back_drops_an_unsaved_recording(agent):
    async def go():
        await device.control(FakeEngine(), {"op": "record", "on": True})
        await device.control(FakeEngine(), {"op": "release"})

    asyncio.run(go())
    assert "s_agent" not in showme.RECORDING


# ---- Rafiq's desk ----------------------------------------------------------------------------------


@pytest.fixture
def desk_home(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cloud, "CONFIG", home / "cloud.json")
    for box in (desk.DESK, desk.OUTBOX, desk.STATUS, desk._wake, desk._ids, desk._failed):
        box.clear()
    return home


def test_a_computer_asks_rafiq_and_gets_its_task_at_once(desk_home):
    async def go():
        waiting = asyncio.create_task(desk.poll({"id": "pc_1", "name": "PC", "accept": True, "projectsOn": True,
                                                 "projects": [{"name": "shop", "path": "C:/code/shop"}], "hold": 5}))
        await asyncio.sleep(0.05)
        assert desk.find("pc")["online"] and desk.find("")["id"] == "pc_1"
        tid = desk.order("pc_1", "start", task="fix the cart", title="Cart", folder="shop")
        got = await asyncio.wait_for(waiting, 2)  # answered at once, not at the end of the hold
        assert got["do"][0]["op"] == "start" and got["do"][0]["tid"] == tid and desk.status(tid)["state"] == "sent"
        await desk.poll({"id": "pc_1", "name": "PC", "tasks": {tid: {"state": "working", "steps": 2}, "s_other": {"state": "done"}}, "hold": 0.01})
        assert desk.status(tid)["state"] == "working" and desk.status("s_other") is None  # only the tasks Rafiq gave out

    asyncio.run(go())


def test_the_computer_runs_rafiqs_task_in_a_project_only_when_allowed(desk_home, tmp_path):
    proj = tmp_path / "shop"
    proj.mkdir()
    store.save_settings({"projects": [str(proj)]})
    e = make_engine(FakeProvider(["Fixed it."]))
    e.default_model = lambda: {"providerID": "fake", "id": "m"}
    peers.set_config(accept=True, mode="full")

    async def go():
        e.loop = asyncio.get_running_loop()
        await desk._do(e, {"op": "start", "tid": "dsk_1", "task": "fix", "title": "Fix", "folder": "shop"})
        assert "dsk_1" not in desk._ids and "work in a project" in desk._refused()["dsk_1"]["error"]
        peers.set_config(projects=True)
        await desk._do(e, {"op": "start", "tid": "dsk_2", "task": "fix", "title": "Fix", "folder": "shop"})
        sid = desk._ids["dsk_2"]
        assert e.store.get_session(sid)["location"]["directory"] == str(proj)
        await e.runs[sid].task
        rep = desk._report(e)["dsk_2"]
        assert rep["state"] == "done" and rep["answer"] == "Fixed it." and rep["thread"] == sid
        with pytest.raises(ValueError, match="not one of this computer's projects"):
            desk.folder_for("elsewhere")

    asyncio.run(go())


def test_rafiq_sends_pauses_and_hears_back_through_the_desk(desk_home, monkeypatch, tmp_path):
    """Rafiq's `agent` tool on the server, the PC's desk loop, and one engine each: the line is a function call."""
    from afh.engine.types import ToolContext

    proj = tmp_path / "shop"
    proj.mkdir()
    store.save_settings({"projects": [str(proj)]})
    peers.set_config(accept=True, mode="full", projects=True)
    rafiq = make_engine(FakeProvider([]))
    pc = make_engine(FakeProvider(["Tests pass."]))
    pc.default_model = lambda: {"providerID": "fake", "id": "m"}
    monkeypatch.setattr(peers, "POLL", 0.02)
    monkeypatch.setattr(peers, "profile", lambda: {"name": "Rafiq", "thread": ""})

    async def go():
        rafiq.loop = pc.loop = asyncio.get_running_loop()
        tool = peers.AgentTool(rafiq)

        async def allowed(*a, **k):
            return None

        monkeypatch.setattr(peers, "_allowed", allowed)
        sid = rafiq.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        ctx = ToolContext(session_id=sid, message_id="m1", directory=str(tmp_path), permissions=None, snapshots=None, emit=lambda *a: None, engine=rafiq)

        async def pc_asks():  # one turn of desk._loop, without the line
            body = {"id": "pc_1", "name": "PC", "accept": True, "projectsOn": True, "projects": desk.projects(), "tasks": desk._report(pc), "hold": 0.05}
            for cmd in (await desk.poll(body))["do"]:
                await desk._do(pc, cmd)

        await pc_asks()  # the PC says hello
        listed = (await tool.run(ctx, {"action": "list"})).text
        assert '"PC" (id pc_1, down its line): online' in listed and "may work in 1 of its projects" in listed
        assert "- shop (" in (await tool.run(ctx, {"action": "projects", "to": "PC"})).text
        sending = asyncio.create_task(tool.run(ctx, {"action": "send", "to": "PC", "task": "run the tests", "folder": "shop", "title": "Tests"}))
        await asyncio.sleep(0.1)
        await pc_asks()  # picks it up
        thread = next(iter(desk._ids.values()))
        await pc.runs[thread].task
        await pc_asks()  # reports it
        res = await sending
        assert "Task sent to \"PC\", in its project shop" in res.text
        tid = res.metadata["task"]
        await pc_asks()
        done = await tool.run(ctx, {"action": "check", "id": tid})
        assert "Finished on \"PC\"" in done.text and "Tests pass." in done.text
        assert desk.view()["tasks"][0]["id"] == tid

    asyncio.run(go())


def test_rafiqs_home_from_another_device_finds_this_computers_own_line(monkeypatch):
    """Sync brings the phone's line id (root@server); this computer's own line to that server is afh@server: same Rafiq."""
    from afh.engine import line

    rows = [{"id": "line:afh@203.0.113.9", "host": "afh@203.0.113.9", "port": 22}]
    monkeypatch.setattr(line, "lines", lambda: rows)
    assert line.find("line:afh@203.0.113.9") is rows[0]
    assert line.find("line:root@203.0.113.9") is rows[0]
    assert line.find("line:root@203.0.113.10") is None
    rows.append({"id": "line:bob@203.0.113.9", "host": "bob@203.0.113.9", "port": 22})
    assert line.find("line:root@203.0.113.9") is None  # two lines to it: not a guess


def test_cloud_settings_follow_the_test_home(monkeypatch, tmp_path):
    """cloud.json went to the user's real ~/.afh from tests that moved AFH_DIR (Rafiq's home became a test address)."""
    from afh import cloud, store

    monkeypatch.setattr(store, "AFH_DIR", tmp_path)
    cloud.save({"tasks": {"agent": "line:root@203.0.113.7"}})
    assert (tmp_path / "cloud.json").exists() and cloud.load()["tasks"]["agent"] == "line:root@203.0.113.7"


def test_rafiq_picks_the_model_effort_and_a_folder_inside_a_project(desk_home, monkeypatch, tmp_path):
    """The user names a model and a sub-folder for the work: Rafiq passes both, the PC checks them against its own."""
    from afh.engine.types import ToolContext

    proj = tmp_path / "shop"
    (proj / "src" / "api").mkdir(parents=True)
    store.save_settings({"projects": [str(proj)]})
    peers.set_config(accept=True, mode="full", projects=True)
    rafiq = make_engine(FakeProvider([]))
    pc = make_engine(FakeProvider(["Done."]))
    pc.default_model = lambda: {"providerID": "fake", "id": "m"}
    monkeypatch.setattr(peers, "POLL", 0.02)
    monkeypatch.setattr(peers, "profile", lambda: {"name": "Rafiq", "thread": ""})

    async def allowed(*a, **k):
        return None

    monkeypatch.setattr(peers, "_allowed", allowed)
    # a folder inside a project, never outside it
    assert desk.folder_for("shop/src/api") == str((proj / "src" / "api").resolve())
    with pytest.raises(ValueError, match="outside the project"):
        desk.folder_for("shop/../..")
    with pytest.raises(ValueError, match="no folder"):
        desk.folder_for("shop/nope")
    # the model, checked against this computer's own list
    assert peers.task_model(pc, "fake/m", "high") == {"providerID": "fake", "id": "m", "variant": "high"}
    with pytest.raises(ValueError, match="has no model"):
        peers.task_model(pc, "openai/none")

    async def go():
        rafiq.loop = pc.loop = asyncio.get_running_loop()
        tool = peers.AgentTool(rafiq)
        sid = rafiq.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        ctx = ToolContext(session_id=sid, message_id="m1", directory=str(tmp_path), permissions=None, snapshots=None, emit=lambda *a: None, engine=rafiq)

        async def pc_asks():
            body = {"id": "pc_1", "name": "PC", "accept": True, "projectsOn": True, "projects": desk.projects(), "models": desk.models(pc),
                    "tasks": desk._report(pc), "hold": 0.05}
            for cmd in (await desk.poll(body))["do"]:
                await desk._do(pc, cmd)

        await pc_asks()
        assert "- fake/m (" in (await tool.run(ctx, {"action": "models", "to": "PC"})).text
        assert (await tool.run(ctx, {"action": "send", "to": "PC", "task": "x", "model": "openai/none"})).is_error
        sending = asyncio.create_task(tool.run(ctx, {"action": "send", "to": "PC", "task": "build it", "folder": "shop/src/api",
                                                     "model": "fake/m", "effort": "high", "title": "Build"}))
        await asyncio.sleep(0.1)
        await pc_asks()
        thread = next(iter(desk._ids.values()))
        s = pc.store.get_session(thread)
        assert s["location"]["directory"] == str((proj / "src" / "api").resolve())
        assert s["model"] == {"providerID": "fake", "id": "m", "variant": "high"}
        await pc.runs[thread].task
        await pc_asks()
        assert "on fake/m" in (await sending).text

    asyncio.run(go())
