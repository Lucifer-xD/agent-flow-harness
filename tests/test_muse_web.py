"""The Muse (web) lane: the encrypted channel (Noise XX against a test gateway), the frames inside it, the AFH device
and its commands, side chats (never the Main chat, only what is new), a call answered in place or late, Muse's own
tools kept out of the work, and the muse.ai login import."""

from __future__ import annotations

import asyncio
import hashlib
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

from afh.engine import muse_client as M
from afh.engine import muse_import
from afh.engine.providers import muse_web as W
from afh.engine.types import ChatMessage, ChatRequest, ProviderConfig, ToolCall, ToolSpec


# ---- the channel ----

class Responder:
    """The gateway's side of Noise XX, enough to check the initiator against."""

    def __init__(self) -> None:
        self.hs = M.Handshake()  # the same symmetric state, used from the other end
        self.s = X25519PrivateKey.generate()

    def read1_write2(self, msg1: bytes, attestation: bytes) -> bytes:
        hs = self.hs
        self.re = msg1[:32]
        hs.mix_hash(self.re)
        hs.decrypt_and_hash(msg1[32:])
        self.e = X25519PrivateKey.generate()
        epub = M._pub(self.e)
        hs.mix_hash(epub)
        hs.mix_key(self.e.exchange(X25519PublicKey.from_public_bytes(self.re)))
        enc_s = hs.encrypt_and_hash(M._pub(self.s))
        hs.mix_key(self.s.exchange(X25519PublicKey.from_public_bytes(self.re)))
        return epub + enc_s + hs.encrypt_and_hash(attestation)

    def read3(self, msg3: bytes) -> tuple[M.Cipher, M.Cipher]:
        hs = self.hs
        rs = hs.decrypt_and_hash(msg3[:48])
        hs.mix_key(self.e.exchange(X25519PublicKey.from_public_bytes(rs)))
        assert hs.decrypt_and_hash(msg3[48:]) == b""
        one, two = M._hkdf(hs.ck, b"")
        return M.Cipher(two), M.Cipher(one)  # (send, receive) from the gateway's side


def test_noise_handshake_and_transport_both_ways():
    me, gw = M.Handshake(), Responder()
    msg2 = gw.read1_write2(me.message1(), b"attestation")
    assert me.read2(msg2) == b"attestation"
    gw_send, gw_recv = gw.read3(me.message3())
    send, recv = me.split()
    assert gw_recv.decrypt(b"", send.encrypt(b"", b"hello gateway")) == b"hello gateway"
    assert recv.decrypt(b"", gw_send.encrypt(b"", b"hello AFH")) == b"hello AFH"
    assert recv.decrypt(b"", gw_send.encrypt(b"", b"second")) == b"second"  # the nonce counts up on both ends


def test_request_frame_chunks_and_service_frames():
    frame = M.request_frame(7, "POST", "/chat/stream", [("x-app-id", M.APP_ID)], b'{"a":1}')
    outer = M.pb_read(frame)
    inner = M.pb_read(M._first(outer, 2))
    assert M._first(inner, 1) == 7
    req = M.pb_read(M._first(inner, 2))
    assert M._first(req, 1) == b"POST" and M._first(req, 2) == b"/chat/stream" and M._first(req, 4) == b'{"a":1}'

    big = bytes(range(256)) * 600  # over one chunk
    asm = M.Assembler()
    parts = M.chunks(big)
    assert len(parts) == 3
    assert [asm.push(p) for p in parts[:-1]] == [None, None] and asm.push(parts[-1]) == big

    def resp(field_no: int, body: bytes) -> bytes:
        return M.pb_bytes(1, M.pb_int(1, 3) + M.pb_bytes(field_no, body))

    head = M.read_service_frame(resp(3, M.pb_int(1, 200) + M.pb_bytes(2, M.pb_bytes(1, "Content-Type") + M.pb_bytes(2, "application/json"))
                                     + M.pb_bytes(3, b"{}")))
    assert head == {"stream": 3, "kind": "response", "status": 200, "headers": {"content-type": "application/json"}, "body": b"{}", "end": False}
    assert M.read_service_frame(resp(4, M.pb_bytes(1, b"more") + M.pb_int(2, 1)))["end"] is True
    assert M.read_service_frame(resp(5, M.pb_int(1, 2) + M.pb_bytes(2, "gone")))["reason"] == "gone"


def test_parse_events_keeps_the_unfinished_line():
    buf = bytearray(b'{"type":"event","event":"a"}\n{"type":"ev')
    assert [e["event"] for e in M.parse_events(buf)] == ["a"]
    buf.extend(b'ent","event":"b"}\n')
    assert [e["event"] for e in M.parse_events(buf)] == ["b"]


# ---- the AFH device ----

TOOLS = [
    ToolSpec("read", "Read a file", {"type": "object", "properties": {"path": {"type": "string", "description": "The file"},
                                                                       "limit": {"type": ["integer", "null"]}}, "required": ["path"]}),
    ToolSpec("todo.write", "Keep a list", {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "string"}},
                                                                              "mode": {"type": "string", "enum": ["add", "set"]}}, "required": ["items"]}),
]


def test_tools_become_device_commands_and_arguments_map_back():
    commands, back = W.device_commands(TOOLS)
    assert set(commands) == {"ping", "read", "todo_write"}
    assert commands["read"]["required"] == {"path": {"type": "string", "description": "The file"}}
    assert commands["read"]["optional"]["limit"]["type"] == "integer"
    item = commands["todo_write"]["required"]["items"]
    assert item["type"] == "string" and "JSON text" in item["description"]  # a list travels as JSON text
    assert '"add"' in commands["todo_write"]["optional"]["mode"]["description"]
    assert back["todo_write"] == {"tool": "todo.write", "json": ["items"]}
    assert W.read_arguments({"items": '["a", "b"]', "mode": "set"}, back["todo_write"]) == {"items": ["a", "b"], "mode": "set"}
    assert W.read_arguments({"items": "not json"}, back["todo_write"]) == {"items": "not json"}


def test_own_tool_names_only_its_own_tools():
    for quiet in ("is working", "Checking page", "Running command", "Running read", "Searching web", "Fetching page", "Confirming version"):
        assert W.own_tool(quiet) == "", quiet
    for own in ("Browsing example.com", "Running code", "Checking your inbox", "Setting a reminder", "Opening the browser"):
        assert W.own_tool(own) == own


def test_a_side_chat_is_found_only_for_the_same_conversation():
    acc = W.Account("t")
    first = [{"role": "user", "text": "hi"}]
    side = W.Side(session="s1", upto=2, print_=W.fingerprint(first))
    acc.keep(side)
    later = first + [{"role": "assistant", "text": "anything Muse said"}, {"role": "user", "text": "<tool_response>…"}]
    assert acc.find(later) == (side, later[2:])
    changed = [{"role": "user", "text": "hello"}] + later[1:]  # the start was edited (undo, compaction)
    assert acc.find(changed) == (None, changed)
    assert acc.find(first) == (None, first)  # nothing new to send: a retry starts over


# ---- the conversation, against a fake Muse ----

class FakeMuse:
    """A Muse that answers through the same calls the real one does: /chat/stream starts a reply on the side chat's
    stream, /nodes/invoke-result lets a waiting reply go on. ``script`` says what each message makes it do."""

    def __init__(self, script):
        self.script = list(script)
        self.calls: list[tuple[str, dict]] = []
        self.streams: dict[str, asyncio.Queue] = {}
        self.sessions: set[str] = set()
        self.waiting: dict[str, list] = {}
        self.closed = False
        self.seq = 0

    def _ev(self, session: str, event: str, **payload) -> dict:
        self.seq += 1
        return {"type": "event", "event": event, "seq": self.seq, "payload": {"session_id": session, **payload}}

    def _play(self, session: str, steps: list) -> None:
        q = self.streams.get(session)
        for i, step in enumerate(steps):
            if step[0] == "call":
                rid = f"r{self.seq}-{i}"
                q.put_nowait({"type": "req", "method": "node.invoke.request",
                              "params": {"command": step[1], "params": step[2], "request_id": rid, "node_id": self.node, "timeout_ms": 30000}})
                self.waiting[rid] = (session, steps[i + 1:])
                return
            if step[0] == "text":
                q.put_nowait(self._ev(session, "delta.message_start", message_id=f"m{self.seq}"))
                q.put_nowait(self._ev(session, "delta.text_append", text=step[1]))
                q.put_nowait(self._ev(session, "delta.message_done", status="completed"))
            elif step[0] == "status":
                q.put_nowait(self._ev(session, "agent.status", activity_code="working", activity_text=step[1]))
            elif step[0] == "card":
                q.put_nowait(self._ev(session, "delta.presentation", kind=step[1]))
        q.put_nowait(self._ev(session, "agent.status", activity_code="online", activity_text="online"))
        q.put_nowait(self._ev(session, "task.status", status="completed", task_id="t", active_subagent_count=0))

    async def call(self, verb, path, body=None, timeout=60):
        self.calls.append((path, body))
        if path == "/api/nodes/register":
            self.node = body["node_id"]
            return {"status": "registered"}
        if path == "/chat/stream":
            session = body["session_id"]
            self.sessions.add(session)
            self.streams.setdefault(session, asyncio.Queue())
            steps = self.script.pop(0)
            asyncio.get_running_loop().call_soon(lambda: (
                self.streams[session].put_nowait(self._ev(session, "task.status", status="running", task_id="t", active_subagent_count=0)),
                self._play(session, steps)))
            return {"session_id": session, "message_id": "u1", "is_thread": True, "channel": "main"}
        if path == "/nodes/invoke-result":
            rid = body["request_id"]
            got = self.waiting.pop(rid, None)
            if got is None:
                return {"ok": True, "result": {"resolved": False, "submission_status": "stale_request"}}
            session, rest = got
            if (body["result"].get("payload") or {}).get("status") != "still_running":
                asyncio.get_running_loop().call_soon(self._play, session, rest)
            return {"ok": True, "result": {"resolved": True}}
        return {"ok": True}

    async def request(self, verb, path, body=None):
        assert path == "/chat/subscribe"
        session = (body or {}).get("session_id")
        if not session:
            yield {"kind": "response", "status": 200, "body": b"", "end": False}
            while not self.closed:
                await asyncio.sleep(3600)
            return
        q = self.streams.setdefault(session, asyncio.Queue())
        yield {"kind": "response", "status": 200, "body": b"", "end": False}
        while True:
            ev = await q.get()
            yield {"kind": "body", "body": (json.dumps(ev) + "\n").encode(), "end": False}


@pytest.fixture
def muse(monkeypatch):
    def make(script):
        fake = FakeMuse(script)

        async def open_(jar, ua=M.UA):
            return fake

        monkeypatch.setattr(M.Connection, "open", staticmethod(open_))
        monkeypatch.setattr(W, "ACCOUNTS", {})
        return fake
    return make


def provider() -> W.MuseWebProvider:
    return W.MuseWebProvider(ProviderConfig(id="muse-chat", name="Muse (web)", kind="muse-web", base_url="https://muse.ai",
                                            auth={"type": "muse-web", "cookies": [["hatch_sess", "x" * 30, ".muse.ai"]]}))


async def run(p, messages, tools=TOOLS):
    out = {"text": "", "calls": [], "finish": None, "error": None}
    async for ev in p.stream(ChatRequest(model=W.MODEL_ID, system="Be brief.", messages=messages, tools=tools)):
        if ev["type"] == "text.delta":
            out["text"] += ev["text"]
        elif ev["type"] == "tool.end":
            out["calls"].append(ev)
        elif ev["type"] == "finish":
            out["finish"] = ev["reason"]
        elif ev["type"] == "error":
            out["error"] = ev["message"]
    return out


def test_a_call_to_the_afh_device_is_answered_in_place(muse):
    fake = muse([[("call", "read", {"path": "notes.txt"}), ("text", "The first line is hello.")]])

    async def go():
        p = provider()
        msgs = [ChatMessage("user", "First line of notes.txt?")]
        one = await run(p, msgs)
        assert one["finish"] == "tool_calls" and one["calls"][0]["name"] == "read" and one["calls"][0]["input"] == {"path": "notes.txt"}
        opening = next(b for path, b in fake.calls if path == "/chat/stream")
        assert "device named \"AFH\"" in opening["message"] and "First line of notes.txt?" in opening["message"]
        assert opening["session_id"] in fake.sessions  # a side chat of its own, never the Main chat (no session)
        rid = one["calls"][0]["id"]
        msgs += [ChatMessage("assistant", "", tool_calls=[ToolCall(rid, "read", {"path": "notes.txt"})]),
                 ChatMessage("tool", "hello", tool_call_id=rid, tool_name="read")]
        two = await run(p, msgs)
        assert two == {"text": "The first line is hello.", "calls": [], "finish": "stop", "error": None}
        result = next(b for path, b in fake.calls if path == "/nodes/invoke-result")
        assert result["result"] == {"ok": True, "transfer": {"mode": "full"}, "payload": {"output": "hello"}}
        assert [path for path, _ in fake.calls].count("/chat/stream") == 1  # the result went in place, not as a message
        fake.closed = True

    asyncio.run(go())


def test_a_late_result_goes_to_the_same_side_chat_as_a_message(muse, monkeypatch):
    monkeypatch.setattr(W, "ANSWER_BY", 0.05)
    fake = muse([[("call", "read", {"path": "a"}), ("text", "unused")], [("text", "Got it: slow.")]])

    async def go():
        p = provider()
        msgs = [ChatMessage("user", "Read a")]
        one = await run(p, msgs)
        rid = one["calls"][0]["id"]
        await asyncio.sleep(0.2)  # AFH took longer than Muse waits: it was told the step is still running
        still = next(b for path, b in fake.calls if path == "/nodes/invoke-result")
        assert still["result"]["payload"]["status"] == "still_running"
        msgs += [ChatMessage("assistant", "", tool_calls=[ToolCall(rid, "read", {"path": "a"})]),
                 ChatMessage("tool", "slow", tool_call_id=rid, tool_name="read")]
        two = await run(p, msgs)
        assert two["text"] == "Got it: slow." and two["finish"] == "stop"
        sent = [b for path, b in fake.calls if path == "/chat/stream"]
        assert len(sent) == 2 and sent[0]["session_id"] == sent[1]["session_id"]
        assert "[AFH result of read]\nslow" in sent[1]["message"]
        fake.closed = True

    asyncio.run(go())


def test_its_own_browser_is_stopped_and_it_is_sent_back_to_afh(muse):
    fake = muse([[("card", "browser_task"), ("text", "Opened it myself.")], [("text", "Done through AFH.")]])

    async def go():
        out = await run(provider(), [ChatMessage("user", "Open example.com")])
        assert out["finish"] == "stop" and out["text"].endswith("Done through AFH.")
        paths = [path for path, _ in fake.calls]
        assert "/chat/cancel" in paths
        nudge = [b for path, b in fake.calls if path == "/chat/stream"][1]["message"]
        assert "its own browser" in nudge and "AFH device" in nudge
        fake.closed = True

    asyncio.run(go())


def test_a_new_conversation_gets_a_new_side_chat(muse):
    fake = muse([[("text", "one")], [("text", "two")]])

    async def go():
        p = provider()
        await run(p, [ChatMessage("user", "first chat")], tools=[])
        await run(p, [ChatMessage("user", "another chat")], tools=[])
        sent = [b for path, b in fake.calls if path == "/chat/stream"]
        assert sent[0]["session_id"] != sent[1]["session_id"]
        fake.closed = True

    asyncio.run(go())


# ---- the login ----

def test_paste_takes_a_cookie_line_or_a_bare_session():
    got = muse_import.parse_paste("Cookie: hatch_sess=" + "a" * 40 + "; datr=xyz")
    assert {n for n, _, _ in got["cookies"]} == {"hatch_sess", "datr"} and got["source"] == "pasted"
    assert muse_import.parse_paste("b" * 40)["cookies"] == [["hatch_sess", "b" * 40, ".muse.ai"]]
    with pytest.raises(muse_import.ImportError_):
        muse_import.parse_paste("datr=only")


def test_the_same_muse_is_one_account(monkeypatch, tmp_path):
    from afh.engine import auth

    saved = []
    monkeypatch.setattr(auth, "_save", lambda method, patch: saved.append((method, patch)) or "muse-chat")

    async def vm(client):
        return {"gatewayUrl": "wss://x.metaaivm.com/", "vmName": "vm-1"}

    async def token(client, v):
        return {"token": "t", "notary": ""}

    monkeypatch.setattr(M, "find_vm", vm)
    monkeypatch.setattr(M, "gateway_token", token)
    info = asyncio.run(auth.import_muse_web({"cookies": [["hatch_sess", "s" * 30, ".muse.ai"]]}))
    method, patch = saved[0]
    assert method == "muse-web" and patch["auth"]["type"] == "muse-web"
    assert patch["auth"]["account_id"] == hashlib.sha256(b"vm-1").hexdigest()[:12]
    assert info["account"].startswith("muse.ai")
