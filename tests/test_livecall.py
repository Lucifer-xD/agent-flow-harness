"""A live voice call with the agent from the computer's window (afh/engine/livecall.py): the chat that is told who
to be, the window's offer answered by ChatGPT's live voice, results written into the call, and the chat leaving the
ChatGPT history when the call ends. ChatGPT is a mock transport here."""

from __future__ import annotations

import asyncio
import json
import time
import types

import httpx
import pytest
from fastapi.testclient import TestClient

from afh import api as apimod
from afh import remote
from afh.engine import livecall, peers
from afh.engine.providers.chatgpt_web import ChatGPTWebProvider
from afh.engine.types import ProviderConfig
from tests.test_engine_features import home  # noqa: F401  (fixture)

CHAT = "11111111-2222-3333-4444-555555555555"
REPLY = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
REPLY2 = "aaaaaaaa-bbbb-cccc-dddd-ffffffffffff"


def _sse(reply: str) -> bytes:
    frames = [{"conversation_id": CHAT, "message": {"id": reply, "author": {"role": "assistant"},
                                                     "content": {"content_type": "text", "parts": ["ok"]}}}]
    return ("".join(f"data: {json.dumps(f)}\n\n" for f in frames) + "data: [DONE]\n\n").encode()


class ChatGPT:
    """What ChatGPT is asked, and what it says back."""

    def __init__(self, wm: int = 201):
        self.said: list[dict] = []     # bodies of /backend-api/conversation
        self.offers: list[dict] = []   # {sdp, session} of /realtime/wm
        self.hidden: list[str] = []
        self.wm = wm
        self.replies = [REPLY, REPLY2]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/sentinel/chat-requirements"):
            return httpx.Response(200, json={"token": "tkn", "proofofwork": {"required": False}})
        if path.endswith("/backend-api/conversation"):
            self.said.append(json.loads(request.content))
            return httpx.Response(200, content=_sse(self.replies[min(len(self.said) - 1, 1)]), headers={"content-type": "text/event-stream"})
        if path.endswith("/realtime/wm"):
            body = request.content.decode()
            session = json.loads(body.split('name="session"')[1].split("\r\n\r\n", 1)[1].split("\r\n--", 1)[0])
            self.offers.append({"sdp": "v=0 offer" in body, "session": session, "dcid": request.url.params.get("dcid")})
            if self.wm >= 300:
                return httpx.Response(self.wm, json={"detail": {"message": "You've reached your voice limit."}})
            return httpx.Response(201, text="v=0 answer")
        if path.endswith("/backend-api/settings/voices"):
            return httpx.Response(200, json={"voices": [{"voice": "cove"}, {"voice": "juniper"}]})
        if request.method == "PATCH" and "/backend-api/conversation/" in path:
            assert json.loads(request.content) == {"is_visible": False}
            self.hidden.append(path.rsplit("/", 1)[1])
            return httpx.Response(200, json={"success": True})
        return httpx.Response(404)


@pytest.fixture
def line(tmp_path, monkeypatch):
    monkeypatch.setattr(livecall, "LEFT", tmp_path / "live-calls.json")
    monkeypatch.setattr(livecall, "calls", {})
    monkeypatch.setattr(livecall, "_voices", {})

    def make(wm: int = 201):
        gpt = ChatGPT(wm)
        cfg = ProviderConfig(id="chatgpt-chat", name="ChatGPT chat", kind="chatgpt-web", base_url="https://chatgpt.com",
                             auth={"type": "chatgpt-web", "access": "tok", "expires": time.time() + 9999, "ua": "UA/1", "device_id": "dev-1"})
        engine = types.SimpleNamespace(providers={"chatgpt-chat": ChatGPTWebProvider(cfg, transport=httpx.MockTransport(gpt))})
        return engine, gpt

    return make


def test_a_call_seeds_a_saved_chat_and_answers_the_offer(line):
    engine, gpt = line()
    got = asyncio.run(livecall.start(engine, "You are Rafiq.", "v=0 offer", locale="ar-EG", timezone="Africa/Cairo", offset_min=-120))
    assert got["sdp"] == "v=0 answer" and got["chat"] == CHAT and got["parent"] == REPLY and got["voice"] == "cove"
    seed = gpt.said[0]
    assert seed["messages"][0]["content"]["parts"] == ["You are Rafiq."] and "conversation_id" not in seed
    assert seed["history_and_training_disabled"] is False  # the voice never answers in a temporary chat
    offer = gpt.offers[0]
    assert offer["sdp"] and offer["dcid"] == "0"
    s = offer["session"]
    assert s["conversation_id"] == CHAT and s["parent_message_id"] == REPLY and s["voice"] == "cove" and s["voice_mode"] == "wingman"
    assert s["user_locale"] == "ar-EG" and s["timezone"] == "Africa/Cairo" and s["timezone_offset_min"] == -120
    assert json.loads(livecall.LEFT.read_text(encoding="utf-8")) == [CHAT]  # to be hidden even if the app dies now
    assert got["id"] in livecall.calls


def test_the_brief_is_asked_for_only_when_a_new_chat_is_needed(line):
    engine, gpt = line()
    asked = []

    async def brief():
        asked.append(1)
        return "You are Rafiq."

    first = asyncio.run(livecall.start(engine, brief, "v=0 offer", voice="juniper"))
    # another voice, or a dropped connection: the same chat goes on from where the window says it is
    again = asyncio.run(livecall.start(engine, brief, "v=0 offer", voice="cove", again=first["id"], chat=CHAT, parent="p-now"))
    assert asked == [1] and len(gpt.said) == 1 and again["id"] == first["id"]
    assert gpt.offers[1]["session"]["parent_message_id"] == "p-now" and gpt.offers[1]["session"]["voice"] == "cove"
    assert len(livecall.calls) == 1


def test_a_result_is_written_into_the_call_and_the_chat_leaves_at_the_end(line):
    engine, gpt = line()
    call = asyncio.run(livecall.start(engine, "You are Rafiq.", "v=0 offer", voice="cove"))
    told = asyncio.run(livecall.tell(engine, call["id"], "[Result] 144", parent="p-spoken"))
    assert told == {"parent": REPLY2}
    assert gpt.said[1]["conversation_id"] == CHAT and gpt.said[1]["parent_message_id"] == "p-spoken"
    assert gpt.said[1]["messages"][0]["content"]["parts"] == ["[Result] 144"]
    assert livecall.calls[call["id"]]["parent"] == REPLY2

    asyncio.run(livecall.end(engine, call["id"]))
    assert gpt.hidden == [CHAT] and not livecall.LEFT.exists() and not livecall.calls
    asyncio.run(livecall.end(engine, call["id"]))  # twice is nothing
    with pytest.raises(livecall.CallError):
        asyncio.run(livecall.tell(engine, call["id"], "late"))


def test_a_used_up_voice_says_so_and_leaves_no_chat_behind(line):
    engine, gpt = line(wm=429)
    with pytest.raises(livecall.CallError) as err:
        asyncio.run(livecall.start(engine, "You are Rafiq.", "v=0 offer", voice="cove"))
    assert err.value.limit and "voice limit" in str(err.value)
    assert gpt.hidden == [CHAT] and not livecall.LEFT.exists() and not livecall.calls


def test_a_chat_left_by_a_crash_is_hidden_on_the_next_call(line):
    engine, gpt = line()
    old = "99999999-2222-3333-4444-555555555555"
    livecall.LEFT.write_text(json.dumps([old]), encoding="utf-8")
    asyncio.run(livecall.start(engine, "You are Rafiq.", "v=0 offer", voice="cove"))
    assert gpt.hidden == [old] and json.loads(livecall.LEFT.read_text(encoding="utf-8")) == [CHAT]


def test_no_chatgpt_sign_in_no_live_call(line):
    engine = types.SimpleNamespace(providers={})
    with pytest.raises(livecall.CallError) as err:
        asyncio.run(livecall.start(engine, "x", "v=0 offer"))
    assert "ChatGPT (chat)" in str(err.value)


# ---- the routes ----

@pytest.fixture
def client(home, monkeypatch):  # noqa: F811
    monkeypatch.setitem(apimod.ACCESS, "token", "")
    monkeypatch.setitem(apimod.ACCESS, "hosts", set())
    monkeypatch.setitem(remote.state, "port", 0)
    return TestClient(apimod.app)


def test_the_window_asks_for_a_call_and_the_phone_cannot(client, line, monkeypatch):
    engine, gpt = line()
    monkeypatch.setattr(apimod, "engine", engine)

    async def agent(engine, what, body=None, rid=""):
        assert what == "call"
        return {"brief": "You are Rafiq, the user's agent."}

    monkeypatch.setattr(peers, "agent_call", agent)
    ready = client.get("/api/agent/call?lang=en").json()
    assert ready == {"live": True, "voices": ["cove", "juniper"]}

    r = client.post("/api/agent/call/start", json={"sdp": "v=0 offer", "locale": "en-US", "offset": "x"})
    assert r.status_code == 200 and r.json()["sdp"] == "v=0 answer"
    assert gpt.said[0]["messages"][0]["content"]["parts"] == ["You are Rafiq, the user's agent."]
    cid = r.json()["id"]
    assert client.post("/api/agent/call/tell", json={"id": cid, "text": "[Result] done"}).json() == {"parent": REPLY2}
    assert client.post("/api/agent/call/end", json={"id": cid}).json() == {"ok": True}
    assert gpt.hidden == [CHAT]
    # over: a late result has nowhere to go
    r = client.post("/api/agent/call/tell", json={"id": cid, "text": "late"})
    assert r.status_code == 400 and "over" in r.json()["error"]
    # the microphone is this computer's: not from the phone or the website
    r = client.post("/api/agent/call/start", json={"sdp": "v=0 offer"}, headers={"x-afh-via": "relay"})
    assert r.status_code == 403


def test_an_agent_too_old_for_a_call_says_so(client, line, monkeypatch):
    engine, _ = line()
    monkeypatch.setattr(apimod, "engine", engine)

    async def agent(engine, what, body=None, rid=""):
        return {}

    monkeypatch.setattr(peers, "agent_call", agent)
    r = client.post("/api/agent/call/start", json={"sdp": "v=0 offer"})
    assert r.status_code == 400 and "1.51" in r.json()["error"]

    monkeypatch.setattr(apimod, "engine", types.SimpleNamespace(providers={}))
    assert client.get("/api/agent/call").json() == {"live": False, "voices": []}
