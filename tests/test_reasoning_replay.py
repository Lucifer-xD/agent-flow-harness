"""GPT-5.x on the Responses API (ChatGPT sign-in / Codex, OpenAI) keeps its train of thought between steps
only if the client sends its reasoning items back. AFH asked for them (``reasoning.encrypted_content``)
and threw them away, so every step the model started thinking from zero: the same opening words, the
same files read again. These tests pin the round trip."""

from __future__ import annotations

import asyncio
import json

import httpx

from afh.engine.providers.openai_responses import OpenAIResponsesProvider
from afh.engine.types import ChatMessage, ChatRequest, ModelInfo, ProviderConfig, ToolCall

from test_engine_features import home, make_engine  # noqa: F401 - home is a fixture


def _sse(events: list[dict]) -> bytes:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def _reasoning(n: int, thought: str) -> list[dict]:
    rid = f"rs_{n}"
    return [
        {"type": "response.output_item.added", "item": {"type": "reasoning", "id": rid, "summary": []}},
        {"type": "response.reasoning_summary_part.added", "item_id": rid, "summary_index": 0},
        {"type": "response.reasoning_summary_text.delta", "item_id": rid, "delta": thought},
        {"type": "response.output_item.done", "item": {"type": "reasoning", "id": rid, "encrypted_content": f"ENC-{n}",
                                                        "summary": [{"type": "summary_text", "text": thought}]}},
    ]


def _call(n: int, name: str, args: dict) -> list[dict]:
    raw = json.dumps(args)
    item = {"type": "function_call", "id": f"fc_{n}", "call_id": f"call_{n}", "name": name, "arguments": raw}
    return [{"type": "response.output_item.added", "item": item | {"arguments": ""}},
            {"type": "response.function_call_arguments.delta", "item_id": f"fc_{n}", "delta": raw},
            {"type": "response.output_item.done", "item": item}]


DONE = {"type": "response.completed", "response": {"usage": {"input_tokens": 10, "output_tokens": 5}}}


class Server:
    """A scripted Responses endpoint that keeps every request body."""

    def __init__(self, replies: list[list[dict]]):
        self.replies = list(replies)
        self.bodies: list[dict] = []
        self.status: list[int] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        if self.status:
            code = self.status.pop(0)
            if code != 200:
                return httpx.Response(code, json={"error": {"message": "The encrypted content for item rs_1 could not be verified."}})
        events = self.replies.pop(0) if self.replies else [{"type": "response.output_text.delta", "delta": "Done."}, DONE]
        return httpx.Response(200, content=_sse(events), headers={"content-type": "text/event-stream"})


def _provider(server: Server, **cfg) -> OpenAIResponsesProvider:
    config = ProviderConfig(id="fake", name="Codex", kind="responses", base_url="https://api.example.com/v1", api_key="k", **cfg)
    return OpenAIResponsesProvider(config, transport=httpx.MockTransport(server))


def _collect(p, req):
    async def go():
        return [ev async for ev in p.stream(req)]

    return asyncio.run(go())


def test_the_stream_hands_over_each_reasoning_item():
    server = Server([_reasoning(1, "I should read the file.") + _call(1, "read", {"path": "a.py"}) + [DONE]])
    out = _collect(_provider(server), ChatRequest(model="gpt-x", system="", messages=[ChatMessage("user", "go")], variant="high"))
    items = [e for e in out if e["type"] == "reasoning.item"]
    assert len(items) == 1 and items[0]["item"]["encrypted_content"] == "ENC-1"
    # it comes before the call it led to, so the order can be kept
    kinds = [e["type"] for e in out]
    assert kinds.index("reasoning.item") < kinds.index("tool.start")


def test_a_second_summary_part_never_makes_an_empty_thought():
    # "Thought for 0.0s": the separator between two summary parts was sent on its own, after the text,
    # and opened a reasoning block that held only a line break
    rid = "rs_1"
    events = [{"type": "response.output_item.added", "item": {"type": "reasoning", "id": rid}},
              {"type": "response.reasoning_summary_part.added", "item_id": rid, "summary_index": 0},
              {"type": "response.reasoning_summary_text.delta", "item_id": rid, "delta": "First."},
              {"type": "response.output_text.delta", "delta": "Hello"},
              {"type": "response.reasoning_summary_part.added", "item_id": rid, "summary_index": 1},
              {"type": "response.output_text.delta", "delta": " there"}, DONE]
    out = _collect(_provider(Server([events])), ChatRequest(model="gpt-x", system="", messages=[ChatMessage("user", "hi")], variant="high"))
    thoughts = [e["text"] for e in out if e["type"] == "reasoning.delta"]
    assert thoughts == ["First."]
    # two parts in a row still read as two paragraphs
    events2 = [{"type": "response.reasoning_summary_part.added", "item_id": rid, "summary_index": 0},
               {"type": "response.reasoning_summary_text.delta", "item_id": rid, "delta": "One."},
               {"type": "response.reasoning_summary_part.added", "item_id": rid, "summary_index": 1},
               {"type": "response.reasoning_summary_text.delta", "item_id": rid, "delta": "Two."}, DONE]
    out = _collect(_provider(Server([events2])), ChatRequest(model="gpt-x", system="", messages=[ChatMessage("user", "hi")], variant="high"))
    assert "".join(e["text"] for e in out if e["type"] == "reasoning.delta") == "One.\n\nTwo."


def test_reasoning_goes_back_in_place_and_without_ids():
    p = _provider(Server([]))
    enc = lambda n, at: {"provider": "fake", "model": "gpt-x", "account": "", "at": at,  # noqa: E731
                         "item": {"type": "reasoning", "id": f"rs_{n}", "encrypted_content": f"ENC-{n}", "summary": [{"type": "summary_text", "text": "t"}]}}
    req = ChatRequest(model="gpt-x", system="", variant="high", messages=[
        ChatMessage("user", "go"),
        ChatMessage("assistant", "Reading both.", tool_calls=[ToolCall("c1", "read", {"path": "a"}), ToolCall("c2", "read", {"path": "b"})],
                    items=[enc(1, 0), enc(2, 1), enc(3, 2)]),
        ChatMessage("tool", "A", tool_call_id="c1"), ChatMessage("tool", "B", tool_call_id="c2")])
    sent = p.build_body(req)["input"]
    shape = [i.get("type") or i.get("role") for i in sent]
    # the third item followed the last call and led to nothing the server can pair it with: left out
    assert shape == ["user", "reasoning", "message", "function_call", "reasoning", "function_call", "function_call_output", "function_call_output"]
    rs = [i for i in sent if i.get("type") == "reasoning"]
    assert [i["encrypted_content"] for i in rs] == ["ENC-1", "ENC-2"]
    assert all("id" not in i for i in rs)  # store: false, so the server has nothing under that id
    # another model, another provider or another account cannot read it, and it is not sent
    other = ChatRequest(model="gpt-y", system="", variant="high", messages=req.messages)
    assert not [i for i in p.build_body(other)["input"] if i.get("type") == "reasoning"]
    # nor to a model that doesn't reason
    plain = ChatRequest(model="gpt-x", system="", messages=req.messages, reasoning=False)
    assert not [i for i in p.build_body(plain)["input"] if i.get("type") == "reasoning"]
    # with no effort picked the model still reasons (at the server's default), so it is still asked for and sent back
    default = ChatRequest(model="gpt-x", system="", messages=req.messages)
    body = p.build_body(default)
    assert body["include"] == ["reasoning.encrypted_content"] and "effort" not in body["reasoning"]
    assert [i["encrypted_content"] for i in body["input"] if i.get("type") == "reasoning"] == ["ENC-1", "ENC-2"]
    plain = ChatRequest(model="gpt-x", system="", messages=req.messages, reasoning=False)
    assert not [i for i in p.build_body(plain)["input"] if i.get("type") == "reasoning"]


def test_a_run_carries_the_models_thinking_from_step_to_step(home, tmp_path):
    server = Server([
        _reasoning(1, "Plan: read a.py, then fix the bug.") + _call(1, "read", {"path": "a.py"}) + [DONE],
        _reasoning(2, "Now I know the bug.") + [{"type": "response.output_text.delta", "delta": "Fixed."}, DONE],
    ])
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    e = make_engine(_provider(server))
    e.models = {"fake": [ModelInfo(id="gpt-x", name="GPT X", context=200_000, output=8192, reasoning=True, variants=["high"])]}

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "gpt-x", "variant": "high"}, mode="full")["id"]
        await e.prompt(sid, "fix the bug in a.py")
        await e.runs[sid].task
        return sid

    sid = asyncio.run(go())
    assert len(server.bodies) == 2
    second = server.bodies[1]["input"]
    shape = [i.get("type") or i.get("role") for i in second]
    assert shape[-3:] == ["reasoning", "function_call", "function_call_output"], shape
    assert second[-3]["encrypted_content"] == "ENC-1" and "id" not in second[-3]
    # kept in the thread, so it survives a restart of the app
    stored = [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"]
    assert stored[0]["replay"][0]["item"]["encrypted_content"] == "ENC-1"


def test_reasoning_the_server_cannot_read_is_dropped_and_the_step_goes_on():
    # after switching ChatGPT accounts, say: the old account's reasoning cannot be decrypted
    server = Server([[{"type": "response.output_text.delta", "delta": "Fine."}, DONE]])
    server.status = [400]
    p = _provider(server)
    req = ChatRequest(model="gpt-x", system="", variant="high", messages=[
        ChatMessage("user", "go"),
        ChatMessage("assistant", "", tool_calls=[ToolCall("c1", "read", {"path": "a"})],
                    items=[{"provider": "fake", "model": "gpt-x", "account": "", "at": 0, "item": {"type": "reasoning", "encrypted_content": "OLD"}}]),
        ChatMessage("tool", "A", tool_call_id="c1")])
    out = _collect(p, req)
    assert [e["type"] for e in out if e["type"] in ("text.delta", "error")] == ["text.delta"]
    assert len(server.bodies) == 2
    assert [i for i in server.bodies[0]["input"] if i.get("type") == "reasoning"]
    assert not [i for i in server.bodies[1]["input"] if i.get("type") == "reasoning"]


# ---- a run that is compacted half way must not start over ---------------------------------------------


def test_a_compacted_run_keeps_the_request_word_for_word_and_what_was_read(home, tmp_path):
    from test_loop_guard import TalkingProvider

    for i in range(9):
        (tmp_path / f"f{i}.py").write_text(f"v = {i}\n", encoding="utf-8")
    steps = [(f"Reading file {i}.", [("read", {"path": f"f{i}.py"})]) for i in range(9)]
    p = TalkingProvider(steps + [("Finished.", [])])
    e = make_engine(p)
    request = "صلّح حساب الشيفت الشهري في pure_restaurant_pos.py ومتغيرش أي حاجة تانية"

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        await e.prompt(sid, request)
        await e.runs[sid].task
        return sid

    sid = asyncio.run(go())
    asked = {}

    async def complete(ref, system, text, max_tokens=200):
        asked["system"] = system
        return "The user wants the monthly shift fixed. Read f0.py to f3.py."

    e._complete = complete
    assert asyncio.run(e.compact_now(sid)) is True
    comp = next(m for m in e.store.list_messages(sid) if m["type"] == "compaction")
    # the request the model is working on is never left to a paraphrase
    assert request in comp["text"]
    # the summary has to say what was already read and found, or the model reads it all again
    assert "read" in asked["system"] and "done" in asked["system"] and "next step" in asked["system"]
