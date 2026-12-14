"""Rafiq on his own (afh/engine/initiative.py, 1.82.0): his own time, do-then-tell, watching what is the user's, dates,
the user's computers, learning when to speak, the night review, calls, and nothing left hanging."""

from __future__ import annotations

import asyncio
import datetime as dt

import pytest

from afh.engine import companion, initiative, peers, schedules
from afh.engine.types import ToolContext

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture


CTX = ToolContext(session_id="s", message_id="m", directory=".", settings={}, permissions=None, snapshots=None, emit=lambda *a, **k: None)  # type: ignore[arg-type]


@pytest.fixture
def quick(home, monkeypatch):  # noqa: F811
    """No waiting: every gap is zero, so one tick does what is due."""
    monkeypatch.setattr(initiative, "IDLE_LEAST", 0)
    monkeypatch.setattr(initiative, "EVERY", {"normal": 0, "high": 0, "max": 0})
    monkeypatch.setattr(initiative, "FOLLOW", {"normal": 0, "high": 0, "max": 0})
    companion.set_settings(None, {"review": ""})  # the night review only where a test asks for it
    return home


async def settle(e, seconds=3.0):
    end = asyncio.get_running_loop().time() + seconds
    while asyncio.get_running_loop().time() < end:
        await asyncio.sleep(0.03)
        if not e.runs:
            return
    raise AssertionError("still busy")


def said(e, sid):
    return [(m["type"], initiative._text(m)) for m in e.store.list_messages(sid)]


def test_his_own_time_comes_with_one_find_and_stays_silent_when_there_is_nothing(quick):
    e = make_engine(FakeProvider(["Hi!", "NOTHING", "Next.js 16 came out today: your site's build may break. I tried it in a new branch: it builds. Merge it?"]))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        await e.prompt(sid, "hi")
        await settle(e)
        initiative._put(followed=initiative._last_user(e, sid)["id"])  # only his own time here
        await initiative.tick(e)
        await settle(e)
        first = peers.chat_view(e)["messages"]
        initiative._put(mine=0)
        await initiative.tick(e)
        await settle(e)
        return sid, first

    sid, first = asyncio.run(go())
    assert [m["role"] for m in first] == ["user", "agent"]  # "NOTHING": not a word on his page after the hello
    texts = [t for kind, t in said(e, sid) if kind == "user"][1:]
    assert texts[0].startswith(initiative.MINE) and "do it now and come back with it done" in texts[0]
    v = peers.chat_view(e)["messages"]
    assert [(m["role"], m.get("kind")) for m in v][-2:] == [("note", "own"), ("agent", None)] and v[-2]["text"] == "On his own"
    assert companion.nudges_today() == 2  # each counts against the day's number


def test_calm_starts_nothing_and_the_dial_moves_the_days_number(quick):
    e = make_engine(FakeProvider(["should not run"]))
    assert companion.settings()["drive"] == "high" and companion.settings()["cap"] == 8  # the default: often
    companion.set_settings(None, {"drive": "calm"})
    assert companion.settings()["cap"] == 1

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        await initiative.tick(e)
        await settle(e)
        return sid

    sid = asyncio.run(go())
    assert e.store.list_messages(sid) == []
    companion.set_settings(None, {"drive": "max"})
    assert companion.settings()["cap"] == 99
    companion.set_settings(None, {"cap": 2})  # a number of the user's own wins over the dial
    companion.set_settings(None, {"quiet": {"on": False}})
    assert companion.settings()["cap"] == 2 and "as much as is useful" in initiative.rules_prompt()
    with pytest.raises(ValueError):
        companion.set_settings(None, {"drive": "wild"})


def test_a_quiet_conversation_with_something_open_gets_one_follow_up(quick, monkeypatch):
    monkeypatch.setattr(initiative, "EVERY", {"normal": 10**12, "high": 10**12, "max": 10**12})  # only the follow-up here
    e = make_engine(FakeProvider(["Sure, which day suits you?", "Did you pick a day for the dentist? I can book Thursday at 5.", "NOTHING"]))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        await e.prompt(sid, "Remind me to book the dentist")
        await settle(e)
        await initiative.tick(e)
        await settle(e)
        await initiative.tick(e)  # once per quiet spell: not again
        await settle(e)
        return sid

    sid = asyncio.run(go())
    users = [t for kind, t in said(e, sid) if kind == "user"]
    assert len(users) == 2 and users[1].startswith(initiative.FOLLOW_MARK) and "quiet for" in users[1]


def test_the_night_review_runs_once_a_day_and_its_plan_reaches_the_morning(quick):
    companion.set_settings(None, {"review": "00:00"})
    e = make_engine(FakeProvider(["Hi", "NOTHING", "Morning! Two things today."]))
    tool = initiative.InitiativeTool(e)

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        await e.prompt(sid, "hello")
        await settle(e)
        await initiative.tick(e)
        await settle(e)
        await initiative.tick(e)
        await settle(e)
        r = await tool.run(CTX, {"action": "plan", "items": ["Offer to renew the domain", "  ", "Ask about the trip"]})
        return sid, r

    sid, r = asyncio.run(go())
    reviews = [t for kind, t in said(e, sid) if kind == "user" and t.startswith(initiative.REVIEW_MARK)]
    assert len(reviews) == 1 and "saved with `initiative` (action plan)" in reviews[0]
    assert "Offer to renew the domain" in r.text
    day = initiative._state()["plan"]["day"]
    initiative._put(plan={"day": dt.date.today().isoformat(), "items": ["Offer to renew the domain"]})
    assert "Offer to renew the domain" in initiative.plan_text() and day >= dt.date.today().isoformat()

    async def brief():
        e.loop = asyncio.get_running_loop()
        await peers.run_routine(e, {"id": companion.BRIEF_ID})
        await settle(e)

    asyncio.run(brief())
    last_user = [t for kind, t in said(e, sid) if kind == "user"][-1]
    assert last_user.startswith(companion.BRIEF_MARK) and "Offer to renew the domain" in last_user


def test_a_site_down_twice_and_a_failed_run_wake_him_to_fix_it(quick, monkeypatch):
    e = make_engine(FakeProvider(["The site is down: the server ran out of disk. I cleared old logs and it is back.", "The test job fails on a typo; fixed in a branch."]))
    tool = initiative.InitiativeTool(e)
    ctx = CTX
    down = {"n": 0}

    async def site(client, url):
        down["n"] += 1
        return f"{url} answers HTTP 502"

    async def repo(client, name):
        return "run:77", f"GitHub: \"tests\" failed in {name} on main (https://github.com/{name}/actions/runs/77)"

    monkeypatch.setattr(initiative, "_check_site", site)
    monkeypatch.setattr(initiative, "_check_repo", repo)

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        assert "https://example.com" in (await tool.run(ctx, {"action": "watch_add", "site": "example.com"})).text
        assert "me/app" in (await tool.run(ctx, {"action": "watch_add", "repo": "https://github.com/me/app.git"})).text
        assert (await tool.run(ctx, {"action": "watch_add", "repo": "not a repo"})).is_error
        await initiative._watch(e)  # the run failed: news at once; the site once: maybe a slow answer
        await settle(e)
        initiative._put(watched=0)
        await initiative._watch(e)  # the site twice: news; the run: already told
        await settle(e)
        initiative._put(watched=0)
        await initiative._watch(e)
        await settle(e)
        return sid

    sid = asyncio.run(go())
    alarms = [t for kind, t in said(e, sid) if kind == "user" and t.startswith(initiative.WATCH_MARK)]
    assert len(alarms) == 2 and "failed in me/app" in alarms[0] and "https://example.com answers HTTP 502" in alarms[1]
    assert "fix what you safely can" in alarms[0]
    assert initiative.watched() == {"sites": ["https://example.com"], "repos": ["me/app"]}
    assert sorted(i["key"] for i in initiative.view(e)["issues"]) == ["run:77", "site:https://example.com"]


def test_what_the_user_lets_pass_slows_him_down(quick):
    e = make_engine(FakeProvider(["Hi!", "Found A", "Found B", "Found C", "Found D"]))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        await e.prompt(sid, "hi")
        await settle(e)
        initiative._put(followed=initiative._last_user(e, sid)["id"])
        for _ in range(4):
            initiative._put(mine=0)
            await initiative.tick(e)
            await settle(e)
        return sid

    sid = asyncio.run(go())
    t = initiative.took(e, sid)
    assert t["spoke"] == 4 and t["answered"] == 0 and t["streak"] == 4 and t["kinds"] == {"own": [4, 0]}
    assert initiative._slower(e) == 3.0
    assert "They let pass: things you found on your own" in initiative._took_text(e)


def test_birthdays_come_back_every_year():
    job = {"every": "yearly", "date": "07-09", "time": "09:00"}
    assert schedules.next_after(job, dt.datetime(2026, 12, 14, 10)) == dt.datetime(2027, 7, 9, 9, 0)
    assert schedules.next_after(job, dt.datetime(2027, 7, 9, 8)) == dt.datetime(2027, 7, 9, 9, 0)
    leap = {"every": "yearly", "date": "02-29", "time": "08:00"}
    assert schedules.next_after(leap, dt.datetime(2026, 3, 1)) == dt.datetime(2027, 2, 28, 8, 0)
    with pytest.raises(ValueError):
        schedules.clean({"every": "yearly", "date": "13-40", "prompt": "x", "target": "agent"})


def test_the_routine_tool_sets_a_yearly_birthday(home):  # noqa: F811
    e = make_engine(FakeProvider([]))
    tool = peers.RoutineTool(e)
    r = asyncio.run(tool.run(CTX, {"action": "add", "name": "Elsa's birthday", "prompt": "Wish Elsa a happy birthday",
                                                              "every": "yearly", "date": "07-09", "time": "09:00"}))
    assert not r.is_error and "every year on July 9 at 09:00" in r.text
    assert "yearly" in peers.RoutineTool.spec.description and "Dates and promises" in initiative.rules_prompt()


def test_a_long_thread_left_alone_on_a_computer_reaches_him(quick, monkeypatch):
    from afh.engine.core import Engine

    e = make_engine(FakeProvider(["done: 12 files changed", "Your laptop finished the refactor (12 files). Shall I open a PR?"]))
    e._title_soon = lambda sid: None
    e.after_run = Engine.after_run.__get__(e)  # the real end of a run (the test engine leaves it out for titles)
    monkeypatch.setattr(initiative, "DEVICE_ALONE", 0)

    async def go():
        e.loop = asyncio.get_running_loop()
        rafiq = peers.main_thread(e)
        work = e.create_session(str(quick), title="Refactor the API", mode="full")
        await e.prompt(work["id"], "refactor the API")
        await settle(e)
        for _ in range(100):  # after_run tells him in the background
            await asyncio.sleep(0.03)
            if e.runs:
                break
        await settle(e)
        return rafiq

    rafiq = asyncio.run(go())
    notes = [t for kind, t in said(e, rafiq) if kind == "user"]
    assert len(notes) == 1 and notes[0].startswith(initiative.DEVICE_MARK) and "\"Refactor the API\" finished" in notes[0]
    assert "done: 12 files changed" in notes[0]
    assert peers.chat_view(e)["messages"][0]["text"] == "Your computers"


def test_a_computer_where_he_does_not_live_tells_him_down_the_line(home, monkeypatch):  # noqa: F811
    e = make_engine(FakeProvider([]))
    sent = []

    async def agent_call(engine, what, body=None, rid=""):
        sent.append((what, body))
        return {"ok": True}

    monkeypatch.setattr(peers, "home", lambda: "c_server")
    monkeypatch.setattr(peers, "agent_call", agent_call)
    asyncio.run(initiative.notice(e, {"computer": "Laptop", "title": "Build", "state": "failed", "minutes": 3}))
    assert sent == [("companion", {"notice": {"computer": "Laptop", "title": "Build", "state": "failed", "minutes": 3}})]


def test_he_calls_rings_everywhere_and_never_more_than_twice_a_day(home, monkeypatch):  # noqa: F811
    from afh.engine import push

    e = make_engine(FakeProvider([]))
    rang = []

    async def notify(text, kind="message"):
        rang.append(text)
        return 1

    monkeypatch.setattr(push, "on", lambda: True)
    monkeypatch.setattr(push, "notify", notify)
    tool = initiative.InitiativeTool(e)
    ctx = CTX

    async def go():
        e.loop = asyncio.get_running_loop()
        peers.main_thread(e)
        first = await tool.run(ctx, {"action": "call", "reason": "Your site is down"})
        ringing = peers.chat_view(e)["initiative"].get("calling")
        await peers.companion_call(e, "companion", {"call": "answer"})
        after = peers.chat_view(e)["initiative"].get("calling")
        second = await tool.run(ctx, {"action": "call", "reason": "Still down"})
        third = await tool.run(ctx, {"action": "call", "reason": "And again"})
        return first, ringing, after, second, third

    first, ringing, after, second, third = asyncio.run(go())
    assert not first.is_error and "the phones" in first.text and rang == ["📞 Your site is down", "📞 Still down"]
    assert ringing["reason"] == "Your site is down" and after is None
    assert not second.is_error and third.is_error and "twice" not in third.text and "2 times" in third.text
    companion.set_settings(None, {"call": False})
    assert "Write it instead" in asyncio.run(tool.run(ctx, {"action": "call", "reason": "x"})).text
    assert "call them" not in initiative.rules_prompt()


def test_quiet_hours_hold_a_call_unless_it_is_urgent(home, monkeypatch):  # noqa: F811
    e = make_engine(FakeProvider([]))
    monkeypatch.setattr(companion, "quiet_now", lambda now=None: True)
    with pytest.raises(ValueError):
        asyncio.run(initiative.call(e, "A reminder"))
    assert "open AFH windows" in asyncio.run(initiative.call(e, "The server is down", urgent=True))


def test_his_own_turns_are_not_the_users_words(home):  # noqa: F811
    for mark in initiative.MARKS:
        assert not companion.by_the_user(f"{mark} look around")
    assert companion.by_the_user("hi")


def test_a_settings_page_stops_a_watch_and_the_pulse_rings(home):  # noqa: F811
    e = make_engine(FakeProvider([]))
    tool = initiative.InitiativeTool(e)

    async def go():
        e.loop = asyncio.get_running_loop()
        peers.main_thread(e)
        await tool.run(CTX, {"action": "watch_add", "site": "https://example.com"})
        await peers.companion_call(e, "companion", {"watch_remove": {"site": "https://example.com"}})
        await initiative.call(e, "Your site is down", urgent=True)
        return peers.pulse(e)

    p = asyncio.run(go())
    assert initiative.watched()["sites"] == [] and p["calling"]["reason"] == "Your site is down"
