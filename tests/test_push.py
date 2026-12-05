"""Phone notifications (afh/engine/push.py): what the personal agent says reaches the account's phones through the
AFH server when nobody is watching it on a computer. The server is a function here: nothing leaves the machine."""

from __future__ import annotations

import asyncio

import pytest

from afh.engine import channels, companion, peers, push, triggers

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture
from test_peers import account, settle  # noqa: F401 - `account` is a fixture


@pytest.fixture
def server(account, monkeypatch):
    """The AFH server's push endpoints: `sent` is what the phones were told."""
    sent: list[dict] = []
    state = {"phones": 1}

    async def call(method, path, body=None, timeout=40.0):
        assert path == "/relay/api/push", path
        if method == "GET":
            return {"ready": True, "phones": state["phones"]}
        sent.append(body)
        return {"sent": state["phones"], "phones": state["phones"]}

    monkeypatch.setattr(peers, "call", call)
    monkeypatch.setattr(push, "_origin", ("here", 0.0))
    monkeypatch.setattr(push, "_state", {"phones": None, "ready": None, "error": "", "at": 0.0})
    monkeypatch.setattr(push, "_gate", None)
    sent_state = (sent, state)
    return sent_state


def test_an_answer_to_the_phone_is_told_to_the_phones_and_one_typed_at_the_computer_is_not(server):
    sent, _ = server
    e = make_engine(FakeProvider(["Answered in the window.", "[react:👍] On it.\n\nIt is **21°** in `Cairo`.", "You have a meeting at 5."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        push._set(afterAt=1)  # as when AFH started: only what is said from then on

        push.sent_from("here")
        await peers.chat_send(e, "typed in the window")
        await settle(e)
        assert await push.flush(e, sid) == 0 and sent == []

        push.sent_from("away")
        await peers.chat_send(e, "what's the weather?")
        await settle(e)
        assert await push.flush(e, sid) == 1
        assert sent[-1] == {"title": peers.profile()["name"], "body": "On it. It is 21° in Cairo.", "kind": "message"}  # the answer, as plain words
        assert await push.flush(e, sid) == 0 and len(sent) == 1  # nothing is told twice

        from afh.engine import schedules

        e.scheduler = schedules.Scheduler(e._start_scheduled, lambda ev: None)
        job = peers.add_routine("Agenda", "Tell the user what is on today.", "daily", "08:00")
        push.sent_from("here")
        await e.scheduler.run(next(j for j in schedules.load() if j["id"] == job["id"]))
        await settle(e)
        assert await push.flush(e, sid) == 1 and sent[-1]["body"] == "You have a meeting at 5."  # what it says on its own

    asyncio.run(go())


def test_the_words_can_stay_on_the_computer_and_quiet_hours_hold_back_what_it_says_itself(server, monkeypatch):
    sent, _ = server
    e = make_engine(FakeProvider(["Sara wrote: lunch at two?", "The build is green."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = peers.main_thread(e)
        push._set(afterAt=1, preview=False)
        t = triggers._put(triggers.clean({"kind": "hook", "name": "Mail", "prompt": "Tell me who wrote."}))
        monkeypatch.setattr(companion, "quiet_now", lambda: True)
        await triggers.fire(e, t, "- from: Sara; subject: Lunch")
        await settle(e)
        assert await push.flush(e, sid) == 0 and sent == []  # the night is quiet
        monkeypatch.setattr(companion, "quiet_now", lambda: False)
        assert await push.flush(e, sid) == 1
        name = peers.profile()["name"]
        assert sent[-1]["body"] == f"{name} sent you a message"  # no words left the computer

        push._set(preview=True)
        push.sent_from("away")
        await peers.chat_send(e, "how is the build?")
        await settle(e)
        assert await push.flush(e, sid) == 1 and sent[-1]["body"] == "The build is green."

    asyncio.run(go())


def test_the_page_switches_it_tests_it_and_shows_the_phones(server):
    sent, state = server
    e = make_engine(FakeProvider([]))

    async def go():
        e.loop = asyncio.get_running_loop()
        view = await channels.change(e, {"action": "push-test"})
        assert sent[-1]["kind"] == "test" and view["channels"]["push"] == {"on": True, "preview": True, "account": True, "ready": True, "phones": 1, "error": ""}
        view = await channels.change(e, {"action": "push", "on": False, "preview": False})
        assert view["channels"]["push"]["on"] is False and view["channels"]["push"]["preview"] is False and not push.on()
        state["phones"] = 0
        with pytest.raises(channels.ChannelError, match="No phone"):
            await channels.change(e, {"action": "push-test"})

    asyncio.run(go())


def test_long_words_are_cut_and_marks_are_dropped():
    assert push.plain("# Done\n\n- **one**\n- [two](https://example.com)\n```py\nprint(1)\n```") == "Done - one - two"
    assert len(push.plain("word " * 200)) == push.BODY and push.plain("word " * 200).endswith("…")
