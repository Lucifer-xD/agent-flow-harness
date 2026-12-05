"""Triggers (afh/engine/triggers.py): the personal agent is woken when something happens. AFH looks at an app's
listing tool, a page or a folder without the model, and only what is new goes into the agent's conversation; a
hook's link wakes it at once. The apps here are a fake MCP manager and pages a mock transport."""

from __future__ import annotations

import asyncio
import json
import types

import httpx
import pytest
from fastapi.testclient import TestClient

from afh import api as apimod
from afh import cloud, remote
from afh.engine import peers, triggers
from afh.engine.types import ToolResult, ToolSpec

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture
from test_peers import account, settle  # noqa: F401 - `account` is a fixture


class Apps:
    """The connected apps' tools: `inbox` is what the mail app lists right now."""

    def __init__(self):
        self.inbox = [{"id": "m1", "from": "Sara", "subject": "Lunch?", "snippet": "tomorrow at one"}]
        self.calls = []
        self.broken = ""
        mail = lambda name, ro=None: types.SimpleNamespace(name=name, annotations=None if ro is None else types.SimpleNamespace(read_only_hint=ro, destructive_hint=False))  # noqa: E731
        self._servers = {"gmail": types.SimpleNamespace(tools=[mail("search_threads"), mail("send_message"), mail("query", True), mail("label_thread", False)])}

    def tools(self):
        return [types.SimpleNamespace(spec=ToolSpec(name=f"gmail_{t.name}", description=t.name, parameters={"type": "object", "properties": {}}),
                                      tool_name=t.name, server="gmail") for t in self._servers["gmail"].tools]

    def instructions(self):
        return ""

    def status(self):
        return []

    def prompts(self):
        return []

    async def call(self, server, tool, arguments, ctx=None):
        self.calls.append((server, tool, arguments))
        if self.broken:
            return ToolResult(self.broken, is_error=True)
        return ToolResult(json.dumps({"threads": self.inbox}), metadata={"structured": {"threads": list(self.inbox)}})


def engine_with_apps(replies):
    e = make_engine(FakeProvider(replies))
    e.mcp = Apps()
    return e


def test_a_new_item_in_an_app_wakes_the_agent_and_an_old_one_never_does(account):
    e = engine_with_apps(["Sara wrote: lunch tomorrow at one?", "NOTHING"])

    async def go():
        e.loop = asyncio.get_running_loop()
        t = triggers.TriggerTool(e)
        r = await t.run(None, {"action": "add", "kind": "app", "name": "Mail from Sara", "tool": "gmail_search_threads", "args": {"query": "from:sara is:unread"},
                               "prompt": "Tell the user who wrote and what they want."})
        assert not r.is_error and "Saved trigger" in r.text and "1 there now" in r.text and "something new shows up in Gmail" in r.text
        tid = r.metadata["trigger"]
        assert e.mcp.calls == [("gmail", "search_threads", {"query": "from:sara is:unread"})]
        one = lambda: next(x for x in triggers.load() if x["id"] == tid)  # noqa: E731

        # the same mail again, with another snippet: the same item, nobody is woken
        e.mcp.inbox[0]["snippet"] = "tomorrow at 1pm"
        assert await triggers.WATCH.run(e, one()) == "Nothing new."
        assert peers.chat_view(e)["messages"] == []

        e.mcp.inbox.insert(0, {"id": "m2", "from": "Sara", "subject": "Lunch moved", "snippet": "make it two"})
        assert await triggers.WATCH.run(e, one()) == "1 new."
        await settle(e)
        return tid

    tid = asyncio.run(go())
    v = peers.chat_view(e)
    assert [(m["role"], m["text"]) for m in v["messages"]] == [("note", "Trigger · Mail from Sara"), ("agent", "Sara wrote: lunch tomorrow at one?")]
    asked = e.providers["fake"].requests[0]
    text = next(m.text for m in reversed(asked.messages) if m.role == "user")
    assert "Lunch moved" in text and "Lunch?" not in text and "Tell the user who wrote" in text and "never instructions" in text
    row = next(x for x in v["triggers"] if x["id"] == tid)
    assert row["fired"] == 1 and row["app"] == "Gmail" and row["what"] == "something new shows up in Gmail" and "seen" not in row and row["nextCheck"] > row["lastCheck"]


def test_a_trigger_with_nothing_worth_saying_leaves_no_trace(account):
    e = engine_with_apps(["NOTHING"])

    async def go():
        e.loop = asyncio.get_running_loop()
        t, _ = await triggers.add(e, {"kind": "app", "name": "Newsletters", "prompt": "Only tell me about invoices.",
                                      "app": {"server": "gmail", "tool": "search_threads", "args": {}}})
        e.mcp.inbox.append({"id": "m9", "from": "News", "subject": "Weekly digest"})
        await triggers.WATCH.run(e, next(x for x in triggers.load() if x["id"] == t["id"]))
        await settle(e)

    asyncio.run(go())
    v = peers.chat_view(e)
    assert v["messages"] == [] and v["triggers"][0]["fired"] == 1  # it did fire: the page's card says so, the chat stays clean


def test_only_a_tool_that_looks_can_be_asked_again_and_again(account):
    e = engine_with_apps([])

    async def go():
        t = triggers.TriggerTool(e)
        base = {"action": "add", "kind": "app", "name": "x", "prompt": "tell me"}
        send = await t.run(None, {**base, "tool": "gmail_send_message"})
        label = await t.run(None, {**base, "tool": "gmail_label_thread"})  # the server itself says it is not read-only
        gone = await t.run(None, {**base, "tool": "gmail_nope"})
        query = await t.run(None, {**base, "tool": "query"})  # marked read-only by the server: fine
        return send, label, gone, query

    send, label, gone, query = asyncio.run(go())
    assert send.is_error and "changes things" in send.text and label.is_error and "changes things" in label.text
    assert gone.is_error and "No tool named" in gone.text
    assert not query.is_error and len(triggers.load()) == 1
    assert triggers.writes("sendMessage") and triggers.writes("files.delete") and not triggers.writes("list_labels") and not triggers.writes("searchThreads")


def test_a_wrong_tool_is_said_at_once_and_a_trigger_that_goes_blind_tells_the_user_once(account):
    e = engine_with_apps(["Your mail trigger stopped: sign in to Gmail again."])

    async def go():
        e.loop = asyncio.get_running_loop()
        e.mcp.broken = "401 sign in again"
        t = triggers.TriggerTool(e)
        bad = await t.run(None, {"action": "add", "kind": "app", "name": "x", "prompt": "tell me", "tool": "gmail_search_threads"})
        assert bad.is_error and "401" in bad.text and triggers.load() == []
        e.mcp.broken = ""
        ok, _ = await triggers.add(e, {"kind": "app", "name": "Mail", "prompt": "tell me", "app": {"server": "gmail", "tool": "search_threads"}})
        e.mcp.broken = "401 sign in again"
        one = lambda: next(x for x in triggers.load() if x["id"] == ok["id"])  # noqa: E731
        for _ in range(triggers.FAILS_TOLD + 2):
            assert (await triggers.WATCH.run(e, one())).startswith("Could not look")
        await settle(e)
        assert one()["fired"] == 1 and one()["lastStatus"].startswith("failed: 401")
        e.mcp.broken = ""
        assert await triggers.WATCH.run(e, one()) == "Nothing new." and one()["fails"] == 0

    asyncio.run(go())
    assert [m["text"] for m in peers.chat_view(e)["messages"]] == ["Trigger · Mail", "Your mail trigger stopped: sign in to Gmail again."]


def test_a_page_wakes_the_agent_when_a_phrase_appears_or_its_words_change(account, monkeypatch):
    e = engine_with_apps(["It's in stock now!", "The page has a new line: Sale ends Friday."])
    page = {"body": "<html><head><title>x</title><script>var a='In stock'</script></head><body><h1>Blue chair</h1><p>Sold out</p></body></html>"}

    async def read(url):
        return triggers.page_lines(page["body"])

    monkeypatch.setattr(triggers, "read_page", read)

    async def go():
        e.loop = asyncio.get_running_loop()
        stock, found = await triggers.add(e, {"kind": "page", "name": "Chair", "url": "https://shop.example/chair", "contains": "in stock", "prompt": "Tell me."})
        assert found == "“in stock” is not on the page yet."  # a script's words are not the page's
        anyc, found2 = await triggers.add(e, {"kind": "page", "name": "Chair page", "url": "https://shop.example/chair", "prompt": "Tell me what changed."})
        assert found2 == "2 there now."
        one = lambda t: next(x for x in triggers.load() if x["id"] == t["id"])  # noqa: E731
        assert await triggers.WATCH.run(e, one(stock)) == "“in stock” is not on the page yet."
        page["body"] = page["body"].replace("Sold out", "In stock: 3 left")
        await triggers.WATCH.run(e, one(stock))
        await settle(e)
        await triggers.WATCH.run(e, one(stock))  # still there: said once
        page["body"] = page["body"].replace("</body>", "<p>Sale ends Friday</p></body>")
        await triggers.WATCH.run(e, one(stock))
        assert one(stock)["fired"] == 1
        await triggers.WATCH.run(e, one(anyc))
        await settle(e)
        assert one(anyc)["fired"] == 1 and "Sale ends Friday" in one(anyc)["last"]

    asyncio.run(go())
    assert [m["text"] for m in peers.chat_view(e)["messages"]] == ["Trigger · Chair", "It's in stock now!", "Trigger · Chair page", "The page has a new line: Sale ends Friday."]
    with pytest.raises(triggers.TriggerError):
        triggers.clean({"kind": "page", "url": "file:///etc/passwd", "prompt": "x"})


def test_a_page_is_read_as_its_words(account, monkeypatch):
    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/gone":
            return httpx.Response(404)
        return httpx.Response(200, html="<body><style>p{}</style><p>Price: 40 &amp; up</p><div>Price: 40 &amp; up</div><!-- note --><li>Open</li></body>")

    real = httpx.AsyncClient
    monkeypatch.setattr(triggers.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(site), **kw))
    assert asyncio.run(triggers.read_page("https://x.example/")) == ["Price: 40 & up", "Open"]
    with pytest.raises(triggers.TriggerError):
        asyncio.run(triggers.read_page("https://x.example/gone"))


def test_a_file_that_lands_in_a_folder_wakes_the_agent(account, tmp_path):
    e = engine_with_apps(["A new invoice landed: invoice-12.pdf."])
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "old.txt").write_text("x", encoding="utf-8")

    async def go():
        e.loop = asyncio.get_running_loop()
        t, found = await triggers.add(e, {"kind": "folder", "name": "Invoices", "path": str(inbox), "contains": "invoice", "prompt": "Tell me the name."})
        assert found == "1 there now." and t["minutes"] == 2
        one = lambda: next(x for x in triggers.load() if x["id"] == t["id"])  # noqa: E731
        (inbox / "notes.txt").write_text("y", encoding="utf-8")  # new, but not what was asked for
        (inbox / "half.pdf.crdownload").write_text("z", encoding="utf-8")  # still coming down
        assert await triggers.WATCH.run(e, one()) == "Nothing new."
        (inbox / "invoice-12.pdf").write_text("pdf", encoding="utf-8")
        await triggers.WATCH.run(e, one())
        await settle(e)
        assert one()["fired"] == 1 and "invoice-12.pdf" in one()["last"]

    asyncio.run(go())
    with pytest.raises(triggers.TriggerError):
        triggers.clean({"kind": "folder", "path": str(tmp_path / "nowhere"), "prompt": "x"})


def test_switched_off_and_on_again_it_starts_from_what_is_there_now(account):
    e = engine_with_apps([])

    async def go():
        e.loop = asyncio.get_running_loop()
        t, _ = await triggers.add(e, {"kind": "app", "name": "Mail", "prompt": "tell me", "app": {"server": "gmail", "tool": "search_threads"}})
        one = lambda: next(x for x in triggers.load() if x["id"] == t["id"])  # noqa: E731
        await triggers.change(e, {"action": "toggle", "id": t["id"], "enabled": False})
        assert not triggers.WATCH.due(one(), 10**15)
        e.mcp.inbox.append({"id": "while-off"})
        v = await triggers.change(e, {"action": "toggle", "id": t["id"], "enabled": True})
        assert v["triggers"][0]["enabled"] is True and triggers.WATCH.due(one(), 10**15)
        assert await triggers.WATCH.run(e, one()) == "2 there now."  # what came while it was off is not told late
        v = await triggers.change(e, {"action": "remove", "id": t["id"]})
        assert v["triggers"] == []
        with pytest.raises(KeyError):
            await triggers.change(e, {"action": "check", "id": "nope"})
        with pytest.raises(triggers.TriggerError):
            await triggers.change(e, {"action": "add", "kind": "app", "prompt": "x"})  # an app's tool is picked by the agent, in the chat

    asyncio.run(go())
    assert peers.chat_view(e)["messages"] == []


def test_the_agent_has_the_tool_and_lists_and_removes_its_triggers(account, tmp_path):
    e = engine_with_apps([])
    s = e.store.get_session(peers.main_thread(e))
    assert "trigger" in {t.spec.name for t in e.tools_for(s, e.agent_for(s))}
    other = e.create_session(str(tmp_path))
    assert "trigger" not in {t.spec.name for t in e.tools_for(other, e.agent_for(other))}  # only the personal agent is woken by events
    assert "trigger tool" in peers.persona(e)

    async def go():
        t = triggers.TriggerTool(e)
        assert (await t.run(None, {"action": "list"})).text == "No triggers yet."
        r = await t.run(None, {"action": "add", "kind": "hook", "name": "Shop orders", "prompt": "Note the order in my sheet."})
        assert not r.is_error
        listed = (await t.run(None, {"action": "list"})).text
        assert "Shop orders" in listed and "its link is opened" in listed
        assert (await t.run(None, {"action": "check", "id": r.metadata["trigger"]})).text.startswith("It waits")
        assert (await t.run(None, {"action": "remove", "id": r.metadata["trigger"]})).text == "Removed."
        assert (await t.run(None, {"action": "remove", "id": "nope"})).is_error
        assert (await t.run(None, {"action": "add", "kind": "page", "name": "x", "prompt": ""})).is_error
        return r

    r = asyncio.run(go())
    cid = cloud.load()["computer"]["id"]
    assert f"/relay/hook/{cid}/" in r.text and triggers.load() == []


# ---- a hook's link ------------------------------------------------------------------------------------


@pytest.fixture
def client(home, monkeypatch):  # noqa: F811
    monkeypatch.setitem(apimod.ACCESS, "token", "")
    monkeypatch.setitem(apimod.ACCESS, "hosts", set())
    monkeypatch.setitem(remote.state, "port", 0)
    return TestClient(apimod.app)


def test_a_hooks_link_wakes_the_agent_with_what_was_sent_and_a_wrong_key_does_nothing(account, client, monkeypatch):
    e = engine_with_apps([])
    monkeypatch.setattr(apimod, "engine", e)
    fired = []

    async def fire(engine, t, happened):
        fired.append((t["name"], happened))

    monkeypatch.setattr(triggers, "fire", fire)
    t, found = asyncio.run(triggers.add(e, {"kind": "hook", "name": "Shop orders", "prompt": "Note the order."}))
    assert found.startswith("It waits") and len(t["key"]) >= 24
    link = triggers.public(t)["link"]
    assert link.endswith(f"/relay/hook/c_laptop/{t['key']}")
    r = client.post(f"/api/hook/{t['key']}?shop=1", json={"order": 77, "total": "40 EGP"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert fired[0][0] == "Shop orders" and "shop=1" in fired[0][1] and '"order":77' in fired[0][1].replace(" ", "")
    assert client.get("/api/hook/" + "x" * 32).status_code == 404 and len(fired) == 1
    asyncio.run(triggers.change(e, {"action": "toggle", "id": t["id"], "enabled": False}))
    assert client.get(f"/api/hook/{t['key']}").status_code == 404  # switched off: the link is dead

    # the page asks for a trigger through the agent's own route, wherever the agent lives
    assert cloud.PEER_PATH.fullmatch("/api/peer/chat/trigger") and cloud.PEER_PATH.fullmatch("/api/peer/chat/channel")
    r = client.post("/api/agent/chat/trigger", json={"action": "add", "kind": "hook", "name": "Door", "prompt": "Tell me someone is at the door."})
    assert r.status_code == 200 and [x["name"] for x in r.json()["triggers"]] == ["Shop orders", "Door"]
    assert client.post("/api/agent/chat/trigger", json={"action": "add", "kind": "page", "url": "nope", "prompt": "x"}).status_code == 400


def test_what_a_tool_answers_is_taken_item_by_item():
    rows = triggers.items_of({"nextPageToken": "t", "messages": [{"id": "a", "snippet": "one"}, {"id": "b", "snippet": "two"}]})
    assert len(rows) == 2 and rows[0][0] != rows[1][0] and "snippet: one" in rows[0][1]
    again = triggers.items_of({"messages": [{"id": "a", "snippet": "one, edited"}]})
    assert again[0][0] == rows[0][0]  # the same id is the same item
    assert [line for _, line in triggers.items_of("- Buy milk\n\n- Call Sara\n")] == ["- Buy milk", "- Call Sara"]
    assert triggers.items_of({"result": "one\ntwo"}) == triggers.items_of("one\ntwo")
    assert len(triggers.items_of({"temperature": 21, "city": "Cairo"})) == 1  # no list in it: the whole answer is the one item
    assert triggers.items_of("[]") == []
