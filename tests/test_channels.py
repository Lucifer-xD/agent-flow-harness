"""Channels (afh/engine/channels.py): the personal agent on the user's own Telegram bot. What the user writes there
goes into the agent's conversation, and what it says back, or says on its own, is sent there. Telegram is a mock
transport here: no real bot, no real token."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from afh.engine import channels, peers, triggers

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture
from test_peers import account, settle  # noqa: F401 - `account` is a fixture

TOKEN = "123456789:" + "A" * 35  # shaped like a bot token, and nobody's
CHAT = 4242


class FakeTelegram:
    def __init__(self):
        self.sent: list[dict] = []  # sendMessage bodies
        self.calls: list[tuple[str, dict]] = []
        self.refuse_html = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/file/"):
            return httpx.Response(200, content=b"\x89PNG fake")
        token, method = path.split("/bot", 1)[1].rsplit("/", 1)
        if token != TOKEN:
            return httpx.Response(401, json={"ok": False, "error_code": 401, "description": "Unauthorized"})
        form = "multipart" in request.headers.get("content-type", "")
        body = {"raw": request.content} if form else json.loads(request.content or b"{}")
        self.calls.append((method, body))
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"id": 1, "username": "my_rafiq_bot", "first_name": "Rafiq"}})
        if method == "sendMessage":
            if self.refuse_html and body.get("parse_mode"):
                return httpx.Response(400, json={"ok": False, "description": "Bad Request: can't parse entities"})
            self.sent.append(body)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": len(self.sent)}})
        if method == "getFile":
            return httpx.Response(200, json={"ok": True, "result": {"file_path": "photos/file_7.png"}})
        return httpx.Response(200, json={"ok": True, "result": True})

    def texts(self) -> list[str]:
        return [b["text"] for b in self.sent]


@pytest.fixture
def tg(account, monkeypatch):
    fake = FakeTelegram()
    monkeypatch.setattr(channels, "TRANSPORT", httpx.MockTransport(fake))
    bot = channels.Telegram()
    monkeypatch.setattr(channels, "BOT", bot)
    return fake


def message(text="", mid=1, chat=CHAT, **more):
    return {"update_id": mid, "message": {"message_id": mid, "chat": {"id": chat, "type": "private"}, "from": {"first_name": "Sam"},
                                          **({"text": text} if text else {}), **more}}


async def pair(e):
    channels.BOT.engine = e
    view = await channels.connect(e, TOKEN)
    code = view["telegram"]["link"].rsplit("=", 1)[1]
    await channels.BOT._update(message(f"/start {code}"))
    return view


def test_a_bot_is_connected_by_its_token_and_only_the_one_who_opens_its_link_is_talked_to(tg):
    e = make_engine(FakeProvider([]))

    async def go():
        with pytest.raises(channels.ChannelError):
            await channels.connect(e, "not a token")
        with pytest.raises(channels.ChannelError) as bad:
            await channels.connect(e, "987654321:" + "B" * 35)
        assert "does not know this token" in str(bad.value)
        channels.BOT.engine = e
        view = await channels.connect(e, TOKEN)
        t = view["telegram"]
        assert t["on"] and t["bot"] == "my_rafiq_bot" and not t["paired"] and t["link"].startswith("https://t.me/my_rafiq_bot?start=")
        assert TOKEN not in json.dumps(view)  # the page never gets the token back
        # a stranger who found the bot is told once that it is not theirs, and nothing reaches the agent
        await channels.BOT._update(message("hello", chat=999))
        await channels.BOT._update(message("hello again", mid=2, chat=999))
        assert tg.texts() == ["This bot is not connected yet: open the link AFH shows on its page to connect it."]
        await channels.BOT._update(message("/start " + t["link"].rsplit("=", 1)[1], mid=3))
        after = channels.public()["telegram"]
        assert after["paired"] and after["who"] == "Sam" and "link" not in after and any("Rafiq is here" in x for x in tg.texts())
        await channels.BOT._update(message("let me in", mid=4, chat=999))
        await channels.BOT._update(message("me too", mid=5, chat=555))
        assert tg.texts()[-1] == "This bot is someone's private agent." and not e.runs
        assert peers.chat_view(e)["messages"] == [] and peers.chat_view(e)["channels"]["telegram"]["paired"]

    asyncio.run(go())


def test_what_the_user_writes_there_is_answered_there_and_the_window_is_not_repeated(tg):
    e = make_engine(FakeProvider(["[react:👍] On it.\n\nIt is **21°** in Cairo.", "Answered in the window.", "You have a meeting at 5."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        await pair(e)
        sid = peers.main_thread(e)
        await channels.BOT._update(message("what's the weather?", mid=7))
        await settle(e)
        assert await channels.BOT.flush(sid) == 1
        assert tg.texts()[-2:] == ["On it.", "It is <b>21°</b> in Cairo."]  # one bubble per paragraph, as in its chat
        assert ("setMessageReaction", {"chat_id": CHAT, "message_id": 7, "reaction": [{"type": "emoji", "emoji": "👍"}]}) in tg.calls
        assert await channels.BOT.flush(sid) == 0  # nothing is sent twice

        before = len(tg.sent)
        await peers.chat_send(e, "and tomorrow?")  # typed in the AFH window: answered there
        await settle(e)
        assert await channels.BOT.flush(sid) == 0 and len(tg.sent) == before

        from afh.engine import schedules

        e.scheduler = schedules.Scheduler(e._start_scheduled, lambda ev: None)
        job = peers.add_routine("Agenda", "Tell the user what is on today.", "daily", "08:00")
        await e.scheduler.run(next(j for j in schedules.load() if j["id"] == job["id"]))
        await settle(e)
        assert await channels.BOT.flush(sid) == 1 and tg.texts()[-1] == "You have a meeting at 5."  # what it says on its own reaches the phone

    asyncio.run(go())
    assert [m["text"] for m in peers.chat_view(e)["messages"] if m["role"] == "user"] == ["what's the weather?", "and tomorrow?"]


def test_a_trigger_that_fires_reaches_telegram_and_a_quiet_one_does_not(tg):
    e = make_engine(FakeProvider(["NOTHING", "Sara wrote: lunch at two?"]))

    async def go():
        e.loop = asyncio.get_running_loop()
        await pair(e)
        sid = peers.main_thread(e)
        before = len(tg.sent)
        t = triggers._put(triggers.clean({"kind": "hook", "name": "Mail", "prompt": "Tell me who wrote."}))
        await triggers.fire(e, t, "- from: News; subject: Weekly digest")
        await settle(e)
        assert await channels.BOT.flush(sid) == 0 and len(tg.sent) == before
        await triggers.fire(e, t, "- from: Sara; subject: Lunch")
        await settle(e)
        assert await channels.BOT.flush(sid) == 1 and tg.texts()[-1] == "Sara wrote: lunch at two?"

    asyncio.run(go())


def test_a_question_comes_with_buttons_and_a_press_answers_it(tg):
    q = {"questions": [{"question": "Move the old newsletters too?", "header": "Newsletters", "options": [{"label": "Move them", "description": "to the bin"},
                                                                                                         {"label": "Leave them", "description": "as they are"}]}]}
    e = make_engine(FakeProvider([[("question", q)], "Moving them."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        await pair(e)
        sid = peers.main_thread(e)
        await channels.BOT._update(message("clean my inbox", mid=3))
        for _ in range(300):
            await asyncio.sleep(0.01)
            if e.pending:
                break
        rid = next(iter(e.pending))
        await channels.BOT._ask(rid)
        asked = tg.sent[-1]
        keys = asked["reply_markup"]["inline_keyboard"]
        assert asked["text"] == "Move the old newsletters too?" and [row[0]["text"] for row in keys] == ["Move them", "Leave them"]
        # someone else pressing does nothing
        await channels.BOT._update({"update_id": 9, "callback_query": {"id": "cb0", "data": keys[0][0]["callback_data"], "message": {"message_id": 5, "chat": {"id": 999}}}})
        assert e.pending
        await channels.BOT._update({"update_id": 10, "callback_query": {"id": "cb1", "data": keys[0][0]["callback_data"], "message": {"message_id": 5, "chat": {"id": CHAT}}}})
        await settle(e)
        assert ("editMessageText", {"chat_id": CHAT, "message_id": 5, "text": "Move the old newsletters too?\n\n→ Move them"}) in tg.calls
        assert await channels.BOT.flush(sid) == 1 and tg.texts()[-1] == "Moving them."

    asyncio.run(go())
    assert peers.chat_view(e)["waiting"] == []


def test_a_photo_sent_there_reaches_the_agent_and_a_voice_note_is_refused_kindly(tg):
    e = make_engine(FakeProvider(["Nice cat."]))

    async def go():
        e.loop = asyncio.get_running_loop()
        await pair(e)
        await channels.BOT._update(message(mid=5, voice={"file_id": "v1"}))
        assert "can't listen" in tg.texts()[-1] and not e.runs
        await channels.BOT._update(message(mid=6, caption="who is this?", photo=[{"file_id": "small", "file_size": 10}, {"file_id": "big", "file_size": 900}]))
        await settle(e)
        await channels.BOT._update(message(mid=7, document={"file_id": "huge", "file_name": "film.mkv", "file_size": 50_000_000}))
        assert "over 12 MB" in tg.texts()[-1]

    asyncio.run(go())
    said = [m for m in peers.chat_view(e)["messages"] if m["role"] == "user"]
    assert len(said) == 1 and said[0]["text"] == "who is this?" and said[0]["files"][0]["name"] == "file_7.png" and said[0]["files"][0]["mime"] == "image/png"
    assert ("getFile", {"file_id": "big"}) in tg.calls


def test_markup_telegram_refuses_goes_as_plain_words_and_long_replies_are_cut(tg):
    e = make_engine(FakeProvider([]))

    async def go():
        await pair(e)
        tg.refuse_html = True
        await channels.BOT.say("a **bold** claim")
        assert tg.sent[-1] == {"chat_id": CHAT, "text": "a **bold** claim"}

    asyncio.run(go())
    assert channels.to_html("**hi** `x<y` [site](https://a.example/b) # not a title\n# Title") == \
        '<b>hi</b> <code>x&lt;y</code> <a href="https://a.example/b">site</a> # not a title\n<b>Title</b>'
    assert channels.pieces("one\n\ntwo\n\n\nthree") == ["one", "two", "three"]
    assert len(channels.pieces("\n\n".join(str(i) for i in range(9)))) == channels.BUBBLES
    long = channels.pieces("x" * 9000)
    assert len(long) == 3 and all(len(p) <= channels.PIECE for p in long)
    assert channels.pieces("```\na\n\nb\n```") == ["```\na\n\nb\n```"]


def test_the_page_connects_tests_and_removes_the_bot(tg):
    e = make_engine(FakeProvider([]))

    async def go():
        channels.BOT.engine = e
        with pytest.raises(channels.ChannelError):
            await channels.change(e, {"action": "telegram-test"})
        v = await channels.change(e, {"action": "telegram", "token": f"  {TOKEN}\n"})
        assert v["channels"]["telegram"]["bot"] == "my_rafiq_bot"
        with pytest.raises(channels.ChannelError):
            await channels.change(e, {"action": "telegram-test"})  # nobody opened the bot yet
        await channels.BOT._update(message("/start " + v["channels"]["telegram"]["link"].rsplit("=", 1)[1]))
        await channels.change(e, {"action": "telegram-test"})
        assert "This is where I reach you" in tg.texts()[-1]
        v = await channels.change(e, {"action": "telegram-off"})
        assert v["channels"]["telegram"] == {"on": False} and "token" not in json.dumps(channels.load())

    asyncio.run(go())
