"""The ChatGPT web lane: the proof-of-work solver and the emulated-tool-call bridge that lets a
plain chat model drive the harness. (The live transport is exercised by the E2E script.)"""

from __future__ import annotations

import hashlib

from afh.engine.providers import chatgpt_bridge as br
from afh.engine.providers.pow import PoW
from afh.engine.types import ChatMessage, ToolCall, ToolSpec


def tools():
    return [ToolSpec("shell", "Run a command", {"type": "object", "properties": {"command": {"type": "string"}}}),
            ToolSpec("read", "Read a file", {"type": "object", "properties": {"path": {"type": "string"}}})]


# ---- proof of work ----

def test_pow_answer_meets_difficulty():
    p = PoW("UA/1.0")
    for diff in ("0", "0f", "0fffff"):
        base = p.answer("seed-123", diff)
        assert hashlib.sha3_512(("seed-123" + base).encode()).hexdigest()[:len(diff)] <= diff


def test_pow_proof_prefixes_and_cache():
    p = PoW()
    rp = p.requirements_proof()
    assert rp.startswith("gAAAAAC") and p.requirements_proof() == rp  # cached
    cp = p.conversation_proof("0.42", "0fffff")
    assert cp.startswith("gAAAAAB")
    assert hashlib.sha3_512(("0.42" + cp[len("gAAAAAB"):]).encode()).hexdigest()[:6] <= "0fffff"


# ---- preamble + history ----

def test_preamble_lists_tools_and_protocol():
    pre = br.tool_preamble(tools(), "auto")
    assert br.OPEN in pre and "shell" in pre and "read" in pre and "Harness protocol" in pre
    assert "must request at least one action" in br.tool_preamble(tools(), "required")
    assert 'must request the action "read"' in br.tool_preamble(tools(), {"name": "read"})


def test_transform_history_blocks_and_collapses():
    msgs = [
        ChatMessage(role="user", text="hi"),
        ChatMessage(role="assistant", text="Let me look.", tool_calls=[ToolCall("c1", "read", {"path": "a.txt"})]),
        ChatMessage(role="tool", text="line one", tool_call_id="c1", tool_name="read"),
        ChatMessage(role="tool", text="line two", tool_call_id="c2", tool_name="shell"),
    ]
    turns = br.transform_history(msgs)
    assert turns[0] == {"role": "user", "text": "hi", "images": []}
    assert br.OPEN in turns[1]["text"] and '"read"' in turns[1]["text"] and turns[1]["role"] == "assistant"
    # the two tool results collapse into one user turn
    assert len([t for t in turns if t["role"] == "user" and t["text"].startswith("<tool_response")]) == 1
    collapsed = turns[-1]["text"]
    assert "line one" in collapsed and "line two" in collapsed and collapsed.count("<tool_response") == 2


def test_inject_preamble_first_and_reminder_last():
    turns = [{"role": "user", "text": "do a thing", "images": []},
             {"role": "assistant", "text": "ok", "images": []},
             {"role": "user", "text": "<tool_response name=\"read\">x</tool_response>", "images": []}]
    out = br.inject_preamble(turns, "PREAMBLE", ["read", "shell"])
    assert out[0]["text"].startswith("PREAMBLE") and "do a thing" in out[0]["text"]
    assert "Harness reminder" in out[-1]["text"] and "read, shell" in out[-1]["text"]


# ---- parsing replies ----

def test_extract_single_call_and_text():
    text = 'Sure, let me check.\n<tool_call>\n{"name": "read", "arguments": {"path": "a.txt"}}\n</tool_call>'
    clean, calls = br.extract_tool_calls(text)
    assert clean == "Sure, let me check."
    assert len(calls) == 1 and calls[0]["name"] == "read" and calls[0]["input"] == {"path": "a.txt"}


def test_extract_ignores_quoted_protocol():
    text = "Here is how the format looks:\n```\nexplain <tool_call> then a block\n```\nok"
    clean, calls = br.extract_tool_calls(text)
    assert calls == [] and "<tool_call>" in clean


def test_extract_lenient_windows_path_and_unterminated():
    # lone backslashes in a Windows path, and no closing tag at the end of the stream
    text = '<tool_call>{"name":"read","arguments":{"path":"C:\\Users\\a.txt"}}'
    _clean, calls = br.extract_tool_calls(text)
    assert len(calls) == 1 and calls[0]["input"]["path"] == "C:\\Users\\a.txt"


def test_extract_multiple_blocks():
    text = ('<tool_call>{"name":"read","arguments":{"path":"a"}}</tool_call>\n'
            '<tool_call>{"name":"shell","arguments":{"command":"ls"}}</tool_call>')
    clean, calls = br.extract_tool_calls(text)
    assert clean == "" and [c["name"] for c in calls] == ["read", "shell"]


def test_a_stray_closing_brace_after_the_call_never_shows():
    # GPT closed its JSON once too often; the "}" and the closing tag ended up at the end of the visible text
    text = ('I will fix it now.\n<tool_call>\n{"name": "patch", "arguments": {"patch": "--- a/x\\n+++ b/x\\n@@\\n-a\\n+b\\n"}}}\n</tool_call>')
    clean, calls = br.extract_tool_calls(text)
    assert clean == "I will fix it now." and len(calls) == 1 and calls[0]["name"] == "patch"
    text2 = 'Next.\n<tool_call>{"name":"read","arguments":{"path":"a"}}]\n```\n</tool_call>'
    clean, calls = br.extract_tool_calls(text2)
    assert clean == "Next." and len(calls) == 1
    # seen live: a newline written as the two characters \n between the JSON and the closing tag
    text3 = '<tool_call>\n{"name": "write", "arguments": {"path": "t.py", "content": "x = 1\\n"}}\\n</tool_call>\n<tool_call>\n{"name": "shell", "arguments": {"command": "pytest -q"}}\n</tool_call>'
    clean, calls = br.extract_tool_calls(text3)
    assert clean == "" and [c["name"] for c in calls] == ["write", "shell"]


def test_block_wrapped_in_code_fence_is_a_real_call():
    text = '```\n<tool_call>{"name":"read","arguments":{"path":"a"}}</tool_call>\n```'
    _clean, calls = br.extract_tool_calls(text)
    assert len(calls) == 1 and calls[0]["name"] == "read"


# ---- nudging ----

def test_unfulfilled_intent_detection():
    assert br.looks_like_unfulfilled_intent("Let me read the file first.")
    assert br.looks_like_unfulfilled_intent("I can't verify the contents without checking.")
    assert br.looks_like_unfulfilled_intent("")
    assert not br.looks_like_unfulfilled_intent("The file has 42 lines.")
    assert not br.looks_like_unfulfilled_intent("Which file do you mean?")


# ---- streaming splitter ----

def test_splitter_holds_back_partial_opener():
    s = br.ToolCallSplitter()
    out = "".join(s.push(c) for c in 'Hello <tool_call>{"name":"read","arguments":{"path":"a"}}</tool_call>')
    assert out.strip() == "Hello"  # the opener and block never leak
    text, calls, unsent = s.finish()
    assert len(calls) == 1 and calls[0]["name"] == "read" and unsent == ""


def test_splitter_plain_text_passes_through():
    s = br.ToolCallSplitter()
    out = "".join(s.push(c) for c in "Just a normal answer.")
    assert out == "Just a normal answer."
    _text, calls, _unsent = s.finish()
    assert calls == []


# ---- live transport, offline (mock transport) ----

import asyncio
import json
import time

import httpx

from afh.engine.providers.chatgpt_web import ChatGPTWebProvider
from afh.engine.types import ChatRequest, ModelInfo, ProviderConfig


def _sse(*frames: dict) -> bytes:
    """Frames are dicts, serialised with correct JSON escaping (as the backend sends them)."""
    return ("".join(f"data: {json.dumps(f)}\n\n" for f in frames) + "data: [DONE]\n\n").encode()


def _msg(mid, parts, status="in_progress", ct="text", **md):
    return {"message": {"id": mid, "author": {"role": "assistant"}, "content": {"content_type": ct, "parts": parts},
                        "metadata": {"message_type": "next", **md}, "status": status}}


def _append(text):
    return {"p": "/message/content/parts/0", "o": "append", "v": text}


def _status(v):
    return {"p": "/message/status", "o": "replace", "v": v}


def _provider_for(bodies):
    """bodies: a list of SSE byte-bodies, one per conversation call (to exercise the nudge loop)."""
    seen = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sentinel/chat-requirements"):
            return httpx.Response(200, json={"token": "tkn", "proofofwork": {"required": True, "seed": "0.5", "difficulty": "0fffff"}})
        if request.url.path.endswith("/backend-api/conversation"):
            b = bodies[min(seen["n"], len(bodies) - 1)]
            seen["n"] += 1
            return httpx.Response(200, content=b, headers={"content-type": "text/event-stream"})
        return httpx.Response(404)

    cfg = ProviderConfig(id="chatgpt-chat", name="ChatGPT chat", kind="chatgpt-web", base_url="https://chatgpt.com",
                         auth={"type": "chatgpt-web", "access": "tok", "expires": time.time() + 9999, "ua": "UA/1", "device_id": "dev-1"})
    return ChatGPTWebProvider(cfg, transport=httpx.MockTransport(handler)), seen


def _run(provider, req):
    async def go():
        return [ev async for ev in provider.stream(req)]
    return asyncio.run(go())


def _req(tools_on=True):
    return ChatRequest(model="gpt-5-6", system="You are helpful.", messages=[ChatMessage(role="user", text="how many lines in a.txt?")],
                       tools=tools() if tools_on else [])


def test_stream_plain_answer():
    p, _ = _provider_for([_sse(_msg("a1", ["Hello there."]), _status("finished_successfully"))])
    evs = _run(p, _req(tools_on=False))
    text = "".join(e["text"] for e in evs if e["type"] == "text.delta")
    assert text == "Hello there."
    assert evs[-1] == {"type": "finish", "reason": "stop"}
    assert not any(e["type"] == "tool.start" for e in evs)


def test_stream_emits_tool_call_from_text_protocol():
    p, _ = _provider_for([_sse(
        _msg("a1", ["Let me check."]),
        _append('\n<tool_call>\n{"name": "read", "arguments": {"path": "a.txt"}}\n</tool_call>'),
        _status("finished_successfully"),
    )])
    evs = _run(p, _req())
    text = "".join(e["text"] for e in evs if e["type"] == "text.delta")
    assert text.strip() == "Let me check."  # the block never leaks as visible text
    starts = [e for e in evs if e["type"] == "tool.start"]
    ends = [e for e in evs if e["type"] == "tool.end"]
    assert len(starts) == 1 and starts[0]["name"] == "read"
    assert ends[0]["input"] == {"path": "a.txt"}
    assert evs[-1] == {"type": "finish", "reason": "tool_calls"}


def test_stream_reasoning_then_answer():
    p, _ = _provider_for([_sse(
        {"message": {"id": "t1", "author": {"role": "assistant"}, "content": {"content_type": "thoughts", "thoughts": [{"summary": "Thinking", "content": "about it"}]}, "status": "in_progress"}},
        _msg("a1", ["The answer is 42."], status="finished_successfully"),
    )])
    evs = _run(p, _req(tools_on=False))
    reasoning = "".join(e["text"] for e in evs if e["type"] == "reasoning.delta")
    text = "".join(e["text"] for e in evs if e["type"] == "text.delta")
    assert "Thinking" in reasoning and "about it" in reasoning
    assert text == "The answer is 42."


def test_stream_nudges_when_model_announces_without_block():
    bodies = [
        _sse(_msg("a1", ["I will read the file now."], status="finished_successfully")),
        _sse(_msg("a2", ['<tool_call>{"name": "read", "arguments": {"path": "a.txt"}}</tool_call>'], status="finished_successfully")),
    ]
    p, seen = _provider_for(bodies)
    evs = _run(p, _req())
    assert seen["n"] == 2  # it nudged once, then got the block
    assert [e for e in evs if e["type"] == "tool.start"][0]["name"] == "read"
    assert evs[-1]["reason"] == "tool_calls"


INTRO = "فاهم الفكرة مبدئيًا، ومش هعدّل حاجة دلوقتي. هراجع بسرعة منطق الحساب الشهري والشيفت الحالي في الكود."
POS = '<tool_call>\n{"name": "read", "arguments": {"path": "pure_restaurant_pos.py"}}\n</tool_call>'
DB = '<tool_call>\n{"name": "read", "arguments": {"path": "database.py"}}\n</tool_call>'


def _hidden_tool_turn(mid):
    """ChatGPT running one of its own tools inside the reply: hidden from the user, and then a new message follows."""
    return {"message": {"id": mid, "author": {"role": "assistant"}, "recipient": "python", "content": {"content_type": "code", "text": "print(1)"},
                        "metadata": {"message_type": "next"}, "status": "finished_successfully"}}


def test_a_message_repeated_inside_one_reply_is_shown_once():
    # the same paragraph came back as a second message of the same reply, and was shown twice
    p, _ = _provider_for([_sse(_msg("a1", [INTRO], status="finished_successfully"), _hidden_tool_turn("h1"),
                               _msg("a2", [INTRO], status="finished_successfully"))])
    text = "".join(e["text"] for e in _run(p, _req(tools_on=False)) if e["type"] == "text.delta")
    assert text == INTRO
    # a repeat that then goes on: only the new words are added
    p, _ = _provider_for([_sse(_msg("a1", [INTRO], status="finished_successfully"), _hidden_tool_turn("h1"),
                               _msg("a2", [INTRO + "\n\nDone: both files agree."], status="finished_successfully"))])
    text = "".join(e["text"] for e in _run(p, _req(tools_on=False)) if e["type"] == "text.delta")
    assert text == INTRO + "\n\nDone: both files agree."
    # different words are never swallowed, even when they start the same way
    p, _ = _provider_for([_sse(_msg("a1", ["Let me check."], status="finished_successfully"), _hidden_tool_turn("h1"),
                               _msg("a2", ["Let me check the other file."], status="finished_successfully"))])
    text = "".join(e["text"] for e in _run(p, _req(tools_on=False)) if e["type"] == "text.delta")
    assert "Let me check the other file." in text


def test_a_tool_call_repeated_inside_one_reply_runs_once():
    # "Read pos, Read database, Read pos" in one step: the reply's second message repeated the first call
    p, _ = _provider_for([_sse(_msg("a1", [f"{INTRO}\n{POS}\n{DB}"], status="finished_successfully"), _hidden_tool_turn("h1"),
                               _msg("a2", [f"{INTRO}\n{POS}"], status="finished_successfully"))])
    evs = _run(p, _req())
    assert [e["input"]["path"] for e in evs if e["type"] == "tool.end"] == ["pure_restaurant_pos.py", "database.py"]
    assert "".join(e["text"] for e in evs if e["type"] == "text.delta").strip() == INTRO
    # the same call twice in one message also runs once
    p, _ = _provider_for([_sse(_msg("a1", [f"Reading.\n{POS}\n{POS}"], status="finished_successfully"))])
    assert len([e for e in _run(p, _req()) if e["type"] == "tool.end"]) == 1


def _note(mid, text, status="finished_successfully"):
    """A thinking preamble, as ChatGPT's thinking models send them (seen live 2026-11-30)."""
    m = _msg(mid, [text], status=status, is_thinking_preamble_message=True)
    m["message"]["channel"] = "commentary"
    return m


def _final(mid, text, status="finished_successfully"):
    m = _msg(mid, [text], status=status)
    m["message"]["channel"] = "final"
    return m


def test_thinking_preambles_go_to_the_thinking_not_the_answer():
    # The real step: two notes saying the same thing in other words, then the calls; shown as text it read twice.
    a = "الإصلاحات الأساسية اتطبقت. قبل اعتمادها هراجع التستات بعد التغيير."
    b = "هتحقق دلوقتي إن الإصلاحات تعدّي التغطية الجديدة والقديمة معًا."
    p, _ = _provider_for([_sse(_note("n1", a), _note("n2", b), _final("f1", POS))])
    evs = _run(p, _req())
    assert "".join(e["text"] for e in evs if e["type"] == "text.delta").strip() == ""
    thinking = "".join(e["text"] for e in evs if e["type"] == "reasoning.delta")
    assert thinking == f"{a}\n\n{b}"
    assert [e["input"]["path"] for e in evs if e["type"] == "tool.end"] == ["pure_restaurant_pos.py"]
    # a call written inside a note still runs, and the note's words stay in the thinking
    p, _ = _provider_for([_sse(_note("n1", a), _note("n2", f"```json\n{DB}\n```"), _final("f1", ""))])
    evs = _run(p, _req())
    assert [e["input"]["path"] for e in evs if e["type"] == "tool.end"] == ["database.py"]
    assert "".join(e["text"] for e in evs if e["type"] == "reasoning.delta") == a
    assert "".join(e["text"] for e in evs if e["type"] == "text.delta").strip() == ""
    # the answer itself comes in channel "final"
    p, _ = _provider_for([_sse(_note("n1", a), _final("f1", "Done: 7 passed."))])
    evs = _run(p, _req(tools_on=False))
    assert "".join(e["text"] for e in evs if e["type"] == "text.delta") == "Done: 7 passed."


def test_words_in_the_final_message_next_to_calls_are_marked_as_the_answer():
    close = '<tool_call>{"name": "todo", "arguments": {"todos": []}}</tool_call>'
    p, _ = _provider_for([_sse(_note("n1", "Closing the list."), _final("f1", "Fixed; 7 passed.\n" + close))])
    assert _run(p, _req())[-1] == {"type": "finish", "reason": "tool_calls", "answer": True}
    # only calls in the final message, or no channels at all (older replies): not an answer
    p, _ = _provider_for([_sse(_note("n1", "Closing the list."), _final("f1", close))])
    assert _run(p, _req())[-1] == {"type": "finish", "reason": "tool_calls"}
    p, _ = _provider_for([_sse(_msg("a1", ["Fixed.\n" + close], status="finished_successfully"))])
    assert _run(p, _req())[-1] == {"type": "finish", "reason": "tool_calls"}


def test_a_reply_of_notes_only_shows_the_last_note_as_the_answer():
    p, _ = _provider_for([_sse(_note("n1", "Checking the totals."), _note("n2", "All three totals match the spec."), _final("f1", ""))])
    evs = _run(p, _req(tools_on=False))
    assert "".join(e["text"] for e in evs if e["type"] == "text.delta") == "All three totals match the spec."
    assert evs[-1] == {"type": "finish", "reason": "stop"}


def test_a_nudged_reply_does_not_repeat_what_was_already_shown():
    said = "I will read the file now, then compare the monthly totals with the shift report."
    bodies = [
        _sse(_msg("a1", [said], status="finished_successfully")),
        _sse(_msg("a2", [f"{said}\n" + '<tool_call>{"name": "read", "arguments": {"path": "a.txt"}}</tool_call>'], status="finished_successfully")),
    ]
    p, seen = _provider_for(bodies)
    evs = _run(p, _req())
    assert seen["n"] == 2
    assert "".join(e["text"] for e in evs if e["type"] == "text.delta").count(said) == 1
    assert [e["name"] for e in evs if e["type"] == "tool.start"] == ["read"]


# ---- chrome import: paste parsing + cookie decryption ----

import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from afh.engine import chrome_import as ci


def test_parse_paste_bare_token():
    out = ci.parse_paste("  eyJ" + "a" * 50 + "  ")
    assert out == {"session_token": "eyJ" + "a" * 50}


def test_parse_paste_session_export_json():
    out = ci.parse_paste('{"session_token": "' + "t" * 40 + '", "deviceId": "dev-9", "userAgent": "UA/9"}')
    assert out["session_token"] == "t" * 40 and out["device_id"] == "dev-9" and out["ua"] == "UA/9"


def test_parse_paste_auth_session_reply():
    out = ci.parse_paste('{"accessToken": "' + "a" * 60 + '", "expires": "2026-12-01T00:00:00Z", "user": {"email": "x@y.z"}}')
    assert out["access"] == "a" * 60 and out["expires"] == "2026-12-01T00:00:00Z"


def test_parse_paste_rejects_junk():
    import pytest
    for bad in ("", "hello world", "{not json"):
        with pytest.raises(ci.ImportError_):
            ci.parse_paste(bad)


def test_decrypt_v10_roundtrip():
    key = os.urandom(32)
    nonce = os.urandom(12)
    secret = "session-value-é\U0001f600"
    enc = b"v10" + nonce + AESGCM(key).encrypt(nonce, secret.encode(), None)
    assert ci._decrypt(enc, key) == secret


def test_decrypt_v20_is_rejected_cleanly():
    import pytest
    with pytest.raises(ci.ImportError_) as e:
        ci._decrypt(b"v20" + os.urandom(40), os.urandom(32))
    assert e.value.reason == "app_bound"


# ---- the split session cookie (.0 / .1), pasted in its different shapes ----

S0, S1 = "eyJ" + "a" * 60, "b" * 40
SC = ci.SESSION_COOKIE


def test_parse_paste_cookie_header_joins_the_parts():
    line = f"_puid=user-x; {SC}.1={S1}; {SC}.0={S0}; oai-did=dev-1; oai-sc=zz"
    assert ci.parse_paste(line) == {"session_token": S0 + S1, "device_id": "dev-1"}
    assert ci.parse_paste("Cookie: " + line)["session_token"] == S0 + S1


def test_parse_paste_two_values_one_after_the_other():
    for sep in ("\n", " ", "\r\n", ""):
        assert ci.parse_paste(S0 + sep + S1) == {"session_token": S0 + S1}


def test_parse_paste_devtools_rows_and_cookie_export():
    rows = f"{SC}.0\t{S0}\tchatgpt.com\t/\n{SC}.1\t{S1}\tchatgpt.com\t/"
    assert ci.parse_paste(rows)["session_token"] == S0 + S1
    export = json.dumps([{"name": "_puid", "value": "x"}, {"name": f"{SC}.1", "value": S1}, {"name": f"{SC}.0", "value": S0}])
    assert ci.parse_paste(export)["session_token"] == S0 + S1


def test_parse_paste_unsplit_cookie_wins_and_sentences_are_rejected():
    import pytest
    assert ci.parse_paste(f"{SC}={S0}; {SC}.0=old")["session_token"] == S0
    for bad in ("this is just a sentence someone typed", "_puid=abc; oai-sc=def"):
        with pytest.raises(ci.ImportError_):
            ci.parse_paste(bad)


class FakeLink:
    """The AFH extension's DevTools link, answering the few commands the login reader sends."""

    def __init__(self, cookies=None, page=""):
        self.cookies, self.page, self.sent = cookies, page, []

    async def send(self, method, params=None, session=None, timeout=30):
        self.sent.append(method)
        if method == "Target.createTarget":
            assert params["background"] is True
            return {"targetId": "7"}
        if method == "Target.attachToTarget":
            return {"sessionId": "s7"}
        if method == "Network.getCookies":
            if self.cookies is None:
                raise RuntimeError("not allowed")
            return {"cookies": self.cookies}
        if method == "Runtime.evaluate":
            return {"result": {"value": "application/json\n" + self.page}}
        return {}


def test_read_via_extension_from_the_cookie_store():
    link = FakeLink(cookies=[{"name": f"{SC}.0", "value": S0}, {"name": f"{SC}.1", "value": S1}, {"name": "oai-did", "value": "d"}])
    out = asyncio.run(ci.read_via_extension(link))
    assert out == {"session_token": S0 + S1, "device_id": "d"}
    assert link.sent[-2:] == ["Target.detachFromTarget", "Target.closeTarget"]  # the tab is closed again


def test_read_via_extension_falls_back_to_the_session_page(monkeypatch):
    async def quick(_):
        return None
    monkeypatch.setattr(ci.asyncio, "sleep", quick)
    link = FakeLink(cookies=None, page=json.dumps({"accessToken": "a" * 60, "sessionToken": S0, "expires": "2026-12-01T00:00:00Z"}))
    out = asyncio.run(ci.read_via_extension(link))
    assert out["session_token"] == S0 and out["access"] == "a" * 60 and "Page.navigate" in link.sent
    signed_out = FakeLink(cookies=[], page="{}")
    import pytest
    with pytest.raises(ci.ImportError_) as e:
        asyncio.run(ci.read_via_extension(signed_out))
    assert e.value.reason == "not_found" and signed_out.sent[-1] == "Target.closeTarget"


# ---- the model list: plans with and without work mode ----

from afh.engine.providers.chatgpt_web import chatgpt_chat_models  # noqa: E402


def _m(slug, title, **kw):
    return {"slug": slug, "title": title, "tags": kw.pop("tags", []), "max_tokens": 50_000, **kw}


GO_ACCOUNT = {  # the shape a ChatGPT Go account answered with on 2026-11-29 (no work-mode models)
    "default_model_slug": "gpt-6",
    "models": [_m("gpt-5-6-mini", "GPT-5.6 Luna"), _m("gpt-5-6-t-mini", "GPT-5.6 Luna", reasoning_type="reasoning"),
               _m("research", "Deep Research"), _m("gpt-6", "GPT-6", reasoning_type="auto"),
               _m("gpt-6-t-mini", "GPT-6", reasoning_type="reasoning"), _m("gpt-6-mini", "GPT-6"),
               _m("chatgpt_alpha_model_external_access_reserved_gate_13", "x", tags=["hidden"])],
    "categories": [{"human_category_name": "Thinking mini", "default_model": "gpt-6-t-mini"},
                   {"human_category_name": "Instant", "default_model": "gpt-6"}],
    "internal_groups": [{"group": "alpha", "model_ids": ["chatgpt_alpha_model_external_access_reserved_gate_13"]}],
}
GO_ACCOUNT["models"][-1]["thinking_efforts"] = [{"thinking_effort": "standard"}, {"thinking_effort": "extended"}]


def test_models_without_work_mode_follow_the_chatgpt_picker():
    got = [(m.id, m.name, m.reasoning) for m in chatgpt_chat_models(GO_ACCOUNT)]
    # Only what can be told apart: the plan's own picker and the alpha (Sol) models. Luna, GPT-6 mini and
    # Deep Research are listed too, but on Go they answer exactly like a made-up slug.
    assert got == [("gpt-6", "GPT-6 Instant", False), ("gpt-6-t-mini", "GPT-6 Thinking mini", True),
                   ("chatgpt_alpha_model_external_access_reserved_gate_13", "GPT-5.6 Sol (alpha 13)", True)]
    assert chatgpt_chat_models(GO_ACCOUNT)[-1].variants == ["standard", "extended"]


def _preset(i, title, slug, effort=None):
    return {"id": i, "title": title, "model_slug": slug, "preset_type": "available", **({"thinking_effort": effort} if effort else {})}


def _version(vid, name, stem):
    return {"id": vid, "display_text_for_intelligence": name, "enabled": True, "intelligence_presets": [
        _preset(0, "Instant", f"{stem}-instant"), _preset(1, "Medium", f"{stem}-thinking", "standard"), _preset(2, "High", f"{stem}-thinking", "extended")]}


EFFORTS = [{"thinking_effort": "standard"}, {"thinking_effort": "extended"}]
PLUS_ACCOUNT = {  # the shape a ChatGPT Plus account answered with on 2026-12-02
    "default_model_slug": "gpt-6-2",
    "models": [*(_m(f"{v}-wm", t, is_work_mode_model=True, thinking_efforts=EFFORTS) for v, t in (("gpt-6.2-astra", "GPT-6.2 Astra"), ("gpt-6-sol", "GPT-6 Sol"))),
               *(_m(f"{stem}-{lane}", name, max_tokens=262_144 if lane == "thinking" else 52_815, **({"thinking_efforts": EFFORTS} if lane == "thinking" else {}))
                 for stem, name in (("gpt-6-2", "GPT-6.2"), ("gpt-6", "GPT-6"), ("gpt-5-6", "GPT-5.6 Sol")) for lane in ("instant", "thinking")),
               _m("gpt-6-2", "GPT-6.2"), _m("gpt-6-t-mini", "GPT-6"),
               _m("chatgpt_alpha_model_external_access_reserved_gate_13", "x", tags=["hidden"], thinking_efforts=EFFORTS, max_tokens=262_144)],
    "versions": [_version("latest", "GPT-6.2", "gpt-6-2"), _version("6", "GPT-6", "gpt-6"), _version("5.6", "GPT-5.6 Sol", "gpt-5-6")],
    "internal_groups": [{"group": "alpha", "model_ids": ["chatgpt_alpha_model_external_access_reserved_gate_13"]}],
}


WORK_CATALOG = {  # /backend-api/tpp/models on the same Plus account: the work picker's own efforts
    "default_model_slug": "gpt-6.2-sol-wm",
    "models": [_m(slug, title, max_tokens=262_144, thinking_efforts=[{"thinking_effort": e} for e in ("min", "standard", "extended", "xhigh", "max")])
               for slug, title in (("gpt-5.6-luna-wm", "GPT-5.6 Luna"), ("gpt-6-sol-wm", "GPT-6 Sol"), ("gpt-6.2-astra-wm", "GPT-6.2 Astra"))],
}


def test_plus_lists_the_work_family_then_chatgpts_own_picker():
    from afh.engine.providers.chatgpt_web import resolve

    got = chatgpt_chat_models(PLUS_ACCOUNT, "plus", WORK_CATALOG)
    # the real work-mode models first (newest first), then the chat lane, then the alpha gate
    assert [(m.id, m.name) for m in got] == [
        ("gpt-6.2-astra-wm", "GPT-6.2 Astra"), ("gpt-6-sol-wm", "GPT-6 Sol"), ("gpt-5.6-luna-wm", "GPT-5.6 Luna"),
        ("gpt-6-2-thinking", "GPT-6.2 (chat)"), ("gpt-6-thinking", "GPT-6 (chat)"), ("gpt-5-6-thinking", "GPT-5.6 Sol (chat)"),
        ("chatgpt_alpha_model_external_access_reserved_gate_13", "GPT-5.6 Sol (alpha 13)")]
    # Extra High and Heavy never answer in a temporary chat: only Light / Standard / Extended
    assert got[0].variants == ["min", "standard", "extended"]
    assert [resolve("gpt-6.2-astra-wm", v) for v in ("min", "standard", "extended", "xhigh")] == [
        ("gpt-6.2-astra-wm", "min"), ("gpt-6.2-astra-wm", "standard"), ("gpt-6.2-astra-wm", "extended"), ("gpt-6.2-astra-wm", "extended")]
    chat = got[3]
    assert chat.variants == ["instant", "medium", "high"]
    assert [resolve(chat.id, v) for v in chat.variants] == [("gpt-6-2-instant", None), ("gpt-6-2-thinking", "standard"), ("gpt-6-2-thinking", "extended")]
    assert resolve("gpt-6-2-thinking", None) == ("gpt-6-2-thinking", None)
    # the windows measured on Plus: ~44k for these models, ~128k for the alpha gate
    assert got[0].context == 60_000 and got[3].context == 60_000 and got[-1].context == 135_000
    # without the work catalog the -wm rows of /models are used, at their listed efforts
    assert [m.variants for m in chatgpt_chat_models(PLUS_ACCOUNT, "plus")][:2] == [["standard", "extended"]] * 2


def test_the_work_lane_is_sent_as_a_work_conversation():
    p, _ = _provider_for([])
    body = p.build_body([{"role": "user", "text": "hi", "images": []}], "gpt-6.2-astra-wm", "min", True)
    assert body["conversation_origin"] == "tpp" and body["thinking_effort"] == "min" and body["history_and_training_disabled"] is True


def test_a_version_of_another_shape_is_listed_slug_by_slug():
    odd = {**PLUS_ACCOUNT, "versions": [{"id": "x", "display_text_for_intelligence": "GPT-7", "intelligence_presets": [
        _preset(0, "Fast", "gpt-6-2"), _preset(1, "Deep", "gpt-6-thinking", "extended")]}]}
    got = [(m.id, m.name) for m in chatgpt_chat_models(odd, "plus") if not m.id.endswith("-wm")]
    assert got[:2] == [("gpt-6-2", "GPT-7 Instant (chat)"), ("gpt-6-thinking", "GPT-7 Thinking (chat)")]


def test_threads_on_an_old_model_id_move_to_the_new_list():
    from afh.engine.providers.chatgpt_web import regrouped

    listed = ["gpt-6.2-sol-wm", "gpt-6-2-thinking", "gpt-6-thinking"]
    assert regrouped("gpt-6.3-astra-wm", listed) == ("gpt-6.2-sol-wm", "standard")  # a work model the plan lost
    assert regrouped("gpt-6.3-astra-wm", listed[1:]) == ("gpt-6-2-thinking", "medium")  # no work family (Go)
    assert regrouped("gpt-6-instant", listed) == ("gpt-6-thinking", "instant")
    assert regrouped("gpt-6-2-thinking", listed) is None and regrouped("gpt-6.2-astra-wm", []) is None


def test_a_chatgpt_cap_in_the_stream_is_a_plan_limit():
    from afh.engine import limits

    cap = {"type": "error", "status": 429, "message": "You've reached the current usage cap for GPT-6.2 Thinking.",
           "response": '{"code": "model_cap_exceeded", "clears_in": 3600}'}
    kind, until = limits.classify(cap)
    assert kind == "used_up" and 3500 < until - __import__("time").time() <= 3600


def test_session_from_auth_session_is_kept_fresh():
    from afh.engine import auth
    assert auth._fresh_session({"sessionToken": S1}, S0) == S1
    assert auth._fresh_session({}, S0) == S0 and auth._fresh_session({"sessionToken": ""}, S0) == S0


def _thoughts(mid, *pairs):
    return {"message": {"id": mid, "author": {"role": "assistant"}, "status": "finished_successfully", "metadata": {},
                        "content": {"content_type": "thoughts", "thoughts": [{"summary": s, "content": c} for s, c in pairs]}}}


def _recap(mid, text):
    return {"message": {"id": mid, "author": {"role": "assistant"}, "status": "finished_successfully", "metadata": {},
                        "content": {"content_type": "reasoning_recap", "content": text}}}


def test_a_note_repeated_inside_the_thoughts_is_shown_once():
    # Seen live 2026-11-30: the thinking read "note / Checked existing palette file / note".
    note = "I'll build a five-colour palette around `#2E86AB` and save it to `palette.md`."
    for order in ((_note("n1", note), _thoughts("t1", ("Checked existing palette file", note))),
                  (_thoughts("t1", ("Checked existing palette file", note)), _note("n1", note))):
        p, _ = _provider_for([_sse(*order, _final("f1", POS))])
        thinking = "".join(e["text"] for e in _run(p, _req()) if e["type"] == "reasoning.delta")
        assert thinking.count(note) == 1 and "Checked existing palette file" in thinking
    # a note that only begins like the thoughts is still shown whole
    p, _ = _provider_for([_sse(_thoughts("t1", (None, "Reading the file")), _note("n1", "Reading the file, then the tests."), _final("f1", POS))])
    assert "Reading the file, then the tests." in "".join(e["text"] for e in _run(p, _req()) if e["type"] == "reasoning.delta")


def test_a_worked_for_recap_is_not_saved_as_thinking():
    p, _ = _provider_for([_sse(_recap("r1", "Worked for a couple of seconds"), _final("f1", "Done."))])
    assert not [e for e in _run(p, _req(tools_on=False)) if e["type"] == "reasoning.delta"]


def _sandbox(mid, tool="functions.exec"):
    """A work model calling ChatGPT's own container (seen live 2026-12-02: container.exec / functions.exec)."""
    return {"message": {"id": mid, "author": {"role": "assistant"}, "recipient": tool, "channel": "commentary",
                        "content": {"content_type": "text", "parts": [""]}, "metadata": {"message_type": "next"},
                        "status": "finished_successfully"}}


def test_written_calls_run_as_soon_as_it_turns_to_its_own_sandbox():
    # It wrote its AFH calls, then went on in its container for minutes; the calls now run at once.
    late = _final("f2", "Here is your file: [index.html](sandbox:/mnt/data/index.html)")
    p, seen = _provider_for([_sse(_final("f1", "Checking first.\n\n" + POS), _sandbox("x1"), late)])
    evs = _run(p, _req())
    assert seen["n"] == 1
    assert [e["input"] for e in evs if e["type"] == "tool.end"] == [{"path": "pure_restaurant_pos.py"}]
    assert "sandbox:" not in "".join(e["text"] for e in evs if e["type"] == "text.delta")
    assert evs[-1]["reason"] == "tool_calls"


def test_one_look_into_its_sandbox_is_let_through_and_its_call_runs_in_the_same_request():
    # live 2026-12-03: Astra opened nearly every request with one functions.exec and then wrote its AFH call;
    # stopping that look cost two extra requests on every step
    p, seen = _provider_for([_sse(_sandbox("x1"), _final("f1", "Reading it.\n\n" + POS))])
    evs = _run(p, _req())
    assert seen["n"] == 1
    assert [e["name"] for e in evs if e["type"] == "tool.start"] == ["read"] and evs[-1]["reason"] == "tool_calls"
    assert "Reading it." in "".join(e["text"] for e in evs if e["type"] == "text.delta")  # held back until the call came


def test_a_second_step_in_its_sandbox_is_stopped_and_it_is_told_to_use_the_harness():
    from afh.engine.providers.chatgpt_web import SANDBOX_NUDGE
    sent = []
    bodies = [_sse(_final("f1", "I'll build it."), _sandbox("x1", "functions.exec"), _sandbox("x2", "container.exec"),
                   _final("f2", "Done: sandbox:/mnt/data/a.txt")),
              _sse(_final("f3", POS))]
    p, seen = _provider_for(bodies)
    real = p.build_body
    p.build_body = lambda turns, *a: (sent.append(turns), real(turns, *a))[1]
    evs = _run(p, _req())
    assert seen["n"] == 2
    assert sent[1][-1]["text"] == SANDBOX_NUDGE.format(tool="container.exec")
    assert [e["name"] for e in evs if e["type"] == "tool.start"] == ["read"]
    assert "sandbox:" not in "".join(e["text"] for e in evs if e["type"] == "text.delta")


def test_a_reply_after_a_look_with_no_call_is_asked_for_once_more_and_never_shown_first():
    # nothing shows whether it only looked or did the work there ("Done", and the file is on OpenAI's machine)
    from afh.engine.providers.chatgpt_web import PEEK_NUDGE
    sent = []
    bodies = [_sse(_final("f1", "I'll look around."), _sandbox("x1", "container.exec"), _final("f2", "Done: sandbox:/mnt/data/a.txt")),
              _sse(_final("f3", POS))]
    p, seen = _provider_for(bodies)
    real = p.build_body
    p.build_body = lambda turns, *a: (sent.append(turns), real(turns, *a))[1]
    evs = _run(p, _req())
    assert seen["n"] == 2
    assert sent[1][-1]["text"] == PEEK_NUDGE.format(tool="container.exec")
    assert [e["name"] for e in evs if e["type"] == "tool.start"] == ["read"]
    assert "sandbox:" not in "".join(e["text"] for e in evs if e["type"] == "text.delta")


def test_the_same_reply_given_again_is_taken_and_plain_chat_is_left_alone():
    body = _sse(_final("f1", "Working."), _sandbox("x1"), _final("f2", "The answer is forty-two, as the file says."))
    p, seen = _provider_for([body])
    text = "".join(e["text"] for e in _run(p, _req()) if e["type"] == "text.delta")
    assert seen["n"] == 2 and text.count("The answer is forty-two") == 1  # asked once more, then shown once
    # a reply that still points into its sandbox is sent back again, up to the limit
    linked = _sse(_sandbox("x1"), _final("f2", "Here it is: sandbox:/mnt/data/out.csv"))
    p, seen = _provider_for([linked])
    _run(p, _req())
    assert seen["n"] == 3
    p, seen = _provider_for([body])
    text = "".join(e["text"] for e in _run(p, _req(tools_on=False)) if e["type"] == "text.delta")
    assert seen["n"] == 1 and "forty-two" in text  # plain chat: its own tools are its business


def _long_request(lines):
    filler = "\n".join(f"{i}: def handler_{i}(request): return render(request, 'page_{i}.html')" for i in range(lines))
    msgs = [ChatMessage(role="user", text="The launch code is ZEBRA-417. Read the files.")]
    for i in range(6):
        msgs += [ChatMessage(role="assistant", text=f"Reading part {i}.", tool_calls=[ToolCall(f"c{i}", "read", {"path": f"p{i}.py"})]),
                 ChatMessage(role="tool", text=filler, tool_call_id=f"c{i}", tool_name="read")]
    return ChatRequest(model="gpt-6.2-astra-wm", system="You are helpful.", messages=msgs, tools=tools())


def test_a_long_thread_sends_its_older_turns_in_the_system_slot():
    # live, Plus 2026-12-03: of user and assistant messages ChatGPT keeps the newest ~40k tokens and silently drops
    # the rest (AFH's tool guide, in the first one, went first); messages with author role "critic" all came back
    from afh.engine import chatgpt_context as chatctx
    from afh.engine.providers.chatgpt_web import MAX_PART_CHARS
    p, _ = _provider_for([])
    turns = p._turns(_long_request(300))  # ~40k tokens, ~135k characters: inside what the model takes
    roles = [t["role"] for t in turns]
    assert roles[:3] == ["critic", "critic", "critic"] and "critic" not in roles[3:] and roles[3] == "user"
    assert turns[0]["text"] == "You are helpful." and "<tool_call>" in turns[1]["text"]  # the tool guide is kept, ahead of the transcript
    shelf = turns[2]["text"]
    assert shelf.startswith(chatctx.SHELF_LEAD) and "[user]\nThe launch code is ZEBRA-417." in shelf and "[assistant]\nReading part 0." in shelf
    assert not any("attach" in t for t in turns)
    live = turns[3:]
    assert sum(chatctx.count_text(t["text"]) for t in live) <= chatctx.LIVE_TOKENS
    assert live[-1]["text"].startswith("<tool_response") and "Harness reminder" in live[-1]["text"]
    assert not any("ZEBRA-417" in t["text"] for t in live)  # nothing is sent twice
    sent = p.build_body(turns, "gpt-6.2-astra-wm", "min", True)["messages"]
    assert [m["author"]["role"] for m in sent] == roles and all(len(m["content"]["parts"][0]) <= MAX_PART_CHARS for m in sent)
    # a short thread goes out as it always did: the guide folded into the first user message, no transcript
    short = p._turns(_req())
    assert [t["role"] for t in short] == ["critic", "user"] and "how many lines in a.txt?" in short[1]["text"]


def _provider_with_files(fail=False):
    """A provider whose ChatGPT also takes file uploads: create the file, PUT it to storage, mark it uploaded."""
    seen = {"uploads": [], "bodies": []}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/sentinel/chat-requirements"):
            return httpx.Response(200, json={"token": "tkn", "proofofwork": {"required": True, "seed": "0.5", "difficulty": "0fffff"}})
        if path == "/backend-api/files":
            if fail:
                return httpx.Response(500)
            return httpx.Response(200, json={"file_id": f"file-{len(seen['uploads']) + 1}", "upload_url": "https://files.example/put/1"})
        if request.url.host == "files.example":
            seen["uploads"].append(request.content.decode())
            return httpx.Response(201)
        if path.endswith("/uploaded"):
            return httpx.Response(200, json={"status": "success"})
        if path.endswith("/backend-api/conversation"):
            seen["bodies"].append(json.loads(request.content))
            return httpx.Response(200, content=_sse(_msg("a1", ["Done."]), _status("finished_successfully")), headers={"content-type": "text/event-stream"})
        return httpx.Response(404)

    cfg = ProviderConfig(id="chatgpt-chat", name="ChatGPT chat", kind="chatgpt-web", base_url="https://chatgpt.com",
                         auth={"type": "chatgpt-web", "access": "tok", "expires": time.time() + 9999, "ua": "UA/1", "device_id": "dev-1"})
    return ChatGPTWebProvider(cfg, transport=httpx.MockTransport(handler)), seen


def test_a_thread_longer_than_the_messages_take_sends_its_oldest_part_as_a_file():
    # live, Plus 2026-12-03: 170,446 characters in the messages plus an 18k-token attached text file all came back
    # from Astra, with no tool; a second file, or one on another message, shares that one budget
    from afh.engine import chatgpt_context as chatctx
    p, seen = _provider_with_files()
    req = _long_request(700)  # ~315k characters: more than the 180k the messages may hold
    _run(p, req)
    assert len(seen["uploads"]) == 1 and seen["uploads"][0].startswith("[user]\nThe launch code is ZEBRA-417.")
    assert chatctx.count_text(seen["uploads"][0]) <= chatctx.ATTACH_TOKENS + 30
    sent = seen["bodies"][0]["messages"]
    holder = [m for m in sent if (m.get("metadata") or {}).get("attachments")]
    assert len(holder) == 1 and holder[0]["author"]["role"] == "critic"
    assert holder[0]["metadata"]["attachments"] == [{"id": "file-1", "size": len(seen["uploads"][0].encode()), "name": "earlier-conversation.txt", "mime_type": "text/plain"}]
    text = holder[0]["content"]["parts"][0]
    assert text.startswith(chatctx.SHELF_LEAD + " Its beginning is in the attached file earlier-conversation.txt")
    inline = "".join(m["content"]["parts"][0] for m in sent)
    assert "ZEBRA-417" not in inline  # what is in the file is not sent a second time
    # here whole messages would not free enough, so the file ends inside the first tool result and both sides say so
    whole = chatctx.transcript(chatctx.shelve(br.transform_history(req.messages))[0])
    rest = text.split("\n\n", 1)[1]
    assert seen["uploads"][0].endswith(chatctx.SPILL_ENDS) and rest.startswith(chatctx.SPILL_GOES_ON)
    cut_a, cut_b = seen["uploads"][0][: -len(chatctx.SPILL_ENDS)], rest[len(chatctx.SPILL_GOES_ON) + 1:]
    assert whole.startswith(cut_a) and whole.endswith(cut_b) and len(cut_a) + len(cut_b) >= len(whole) - 2  # file and message together are the transcript
    _run(p, req)
    assert len(seen["uploads"]) == 1 and len(seen["bodies"]) == 2  # the next step of the thread uses the same file
    assert [m for m in seen["bodies"][1]["messages"] if (m.get("metadata") or {}).get("attachments")]


def test_when_the_upload_fails_the_whole_thread_goes_in_the_messages():
    p, seen = _provider_with_files(fail=True)
    _run(p, _long_request(700))
    sent = seen["bodies"][0]["messages"]
    assert not any((m.get("metadata") or {}).get("attachments") for m in sent) and not seen["uploads"]
    assert "ZEBRA-417" in "".join(m["content"]["parts"][0] for m in sent) and "attached file" not in sent[2]["content"]["parts"][0]
