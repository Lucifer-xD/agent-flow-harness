"""Engine fixes learned from comparing with OpenCode's engine: retries that honour the server, a context
overflow on any provider, a summary at the step limit, one output limit for every tool, and tool calls
repaired before they run."""

from __future__ import annotations

import asyncio

import pytest

from afh.engine import runner as runmod
from afh.engine import toolfix
from afh.engine.types import ToolResult, ToolSpec

from test_engine_features import FakeProvider, home, make_engine, notices, run_prompt  # noqa: F401 - home is a fixture


class T:
    def __init__(self, name, params=None):
        self.spec = ToolSpec(name, "", params or {"type": "object", "properties": {}})


def test_a_tool_name_from_another_harness_runs_the_tool_it_means():
    tools = [T("shell"), T("read"), T("webfetch")]
    assert toolfix.resolve("shell", tools) == (tools[0], "")
    tool, note = toolfix.resolve("Bash", tools)
    assert tool is tools[0] and '"Bash"' in note and '"shell"' in note
    assert toolfix.resolve("READ", tools)[0] is tools[1]
    assert toolfix.resolve("web_fetch", tools)[0] is tools[2]
    assert toolfix.resolve("teleport", tools) == (None, "")


def test_arguments_written_as_text_are_repaired_by_the_schema():
    tool = T("read", {"type": "object", "required": ["path"], "properties": {
        "path": {"type": "string"}, "offset": {"type": "integer"}, "limit": {"type": "number"}, "all": {"type": "boolean"},
        "paths": {"type": "array", "items": {"type": "string"}}, "opts": {"type": "object", "properties": {"n": {"type": "integer"}}},
        "mode": {"type": "string", "enum": ["a", "b"]}}})
    fixed = toolfix.repair_input(tool, {"path": "a.py", "offset": "20", "limit": "1.5", "all": "false", "paths": '["x", "y"]',
                                        "opts": '{"n": "3"}', "mode": None})
    assert fixed == {"path": "a.py", "offset": 20, "limit": 1.5, "all": False, "paths": ["x", "y"], "opts": {"n": 3}, "mode": None}
    # an optional plain field sent as null or {} is left out; a wrong value that can't be repaired stays for the tool to refuse
    assert toolfix.repair_input(tool, {"path": "a", "offset": None, "all": {}}) == {"path": "a"}
    assert toolfix.repair_input(tool, {"path": "a", "offset": "ten"}) == {"path": "a", "offset": "ten"}
    assert toolfix.repair_input(tool, {"path": "a", "paths": "one.py"}) == {"path": "a", "paths": ["one.py"]}


def test_a_huge_tool_output_keeps_its_start_and_the_rest_goes_to_a_file(home):
    small = "line\n" * 10
    assert toolfix.cap(small, "c1") == (small, None)
    big = "\n".join(f"row {i}" for i in range(5000))
    shown, path = toolfix.cap(big, "c2")
    assert path and open(path, encoding="utf-8").read() == big
    assert shown.startswith("row 0\nrow 1") and "showing lines 1-2000 of 5000" in shown and path in shown
    assert len(shown) < 20_000


@pytest.mark.parametrize("ev,overflow", [
    ({"status": 400, "message": "prompt is too long: 210000 tokens > 200000 maximum"}, True),
    ({"status": 400, "message": "This model's maximum context length is 128000 tokens.", "response": '{"code":"context_length_exceeded"}'}, True),
    ({"status": 400, "message": "The input token count (1200000) exceeds the maximum number of tokens allowed (1048576)."}, True),
    ({"status": 413, "message": "Payload Too Large"}, True),
    ({"status": 429, "message": "Request too large for gpt-4o on tokens per min (TPM)"}, False),
    ({"status": 400, "message": "Invalid value for 'temperature'"}, False),
    ({"kind": "network", "message": "connection reset"}, False),
])
def test_context_overflow_is_recognised_on_every_api(ev, overflow):
    assert runmod.is_context_overflow(ev) is overflow


def test_an_overloaded_claude_is_retried_not_failed(home, tmp_path, monkeypatch):
    monkeypatch.setattr(runmod.asyncio, "sleep", _no_sleep)
    p = FakeProvider([{"type": "error", "status": 529, "kind": "http", "message": "Overloaded", "response": '{"type":"overloaded_error"}'}, "Done."])
    e = make_engine(p)
    s = asyncio.run(run_prompt(e, tmp_path, "hi"))
    assert len(p.requests) == 2
    last = [m for m in e.store.list_messages(s["id"]) if m.get("type") == "assistant"][-1]
    assert last["content"][0]["text"] == "Done." and last["retries"][0]["error"]["status"] == 529


def test_retry_waits_as_long_as_the_server_asks_and_a_far_limit_fails_at_once(home, tmp_path, monkeypatch):
    waits = []

    async def sleep(d):
        waits.append(d)

    monkeypatch.setattr(runmod.asyncio, "sleep", sleep)
    p = FakeProvider([{"type": "error", "status": 429, "kind": "http", "message": "Rate limit reached", "headers": {"retry-after": "42"}}, "ok"])
    asyncio.run(run_prompt(make_engine(p), tmp_path, "hi"))
    assert len(p.requests) == 2 and 42 <= waits[0] < 60
    # a plan used up (no point in retrying), and a limit that lifts in hours: one try, a clear failure
    for ev in ({"type": "error", "status": 429, "kind": "http", "message": "You exceeded your current quota", "response": '{"code":"insufficient_quota"}'},
               {"type": "error", "status": 429, "kind": "http", "message": "Rate limit", "headers": {"retry-after": str(3 * 3600)}}):
        p = FakeProvider([ev, "never"])
        e = make_engine(p)
        asyncio.run(run_prompt(e, tmp_path, "hi"))
        assert len(p.requests) == 1
        assert any(x["type"] == "session.execution.failed" for x in e.events)


def test_an_api_overflow_compacts_and_runs_the_step_again(home, tmp_path, monkeypatch):
    p = FakeProvider(["one", "two", "three", "four", "five",
                      {"type": "error", "status": 400, "kind": "http", "message": "prompt is too long: 9 tokens > 8 maximum"}, "after"])
    e = make_engine(p)
    compacted = []

    async def compact(session, agent, force=False):
        compacted.append(force)
        return True

    e.maybe_compact = compact
    s = asyncio.run(run_prompt(e, tmp_path, "start"))
    for t in ("a", "b", "c", "d"):
        asyncio.run(run_prompt(e, tmp_path, t, sid=s["id"]))
    asyncio.run(run_prompt(e, tmp_path, "the big one", sid=s["id"]))
    assert True in compacted
    assert any("too long" in (n.get("metadata") or {}).get("label", "") for n in notices(e, s["id"]))
    last = [m for m in e.store.list_messages(s["id"]) if m.get("type") == "assistant"][-1]
    assert last["content"][0]["text"] == "after"


def test_the_last_step_of_a_run_sums_up_with_tools_off(home, tmp_path):
    p = FakeProvider([[("todo", {"todos": []})], [("todo", {"todos": []})], [("list", {})]])
    e = make_engine(p)
    s = asyncio.run(run_prompt(e, tmp_path, "go", agent={"maxSteps": 3}))
    last_req = p.requests[-1]
    assert "step limit" in last_req.messages[-1].text and len(p.requests) == 3
    msgs = e.store.list_messages(s["id"])
    tool = [p for m in msgs if m.get("type") == "assistant" for p in m["content"] if p.get("type") == "tool"][-1]
    assert tool["state"]["status"] == "error" and "step limit" in tool["state"]["error"]["message"]


def test_a_skill_named_tool_call_with_a_wrong_case_runs_and_says_the_right_name(home, tmp_path):
    (tmp_path / "a.txt").write_text("hello\n", encoding="utf-8")
    p = FakeProvider([[("Read", {"path": "a.txt", "offset": "1"})], "ok"])
    e = make_engine(p)
    s = asyncio.run(run_prompt(e, tmp_path, "read it"))
    part = [x for m in e.store.list_messages(s["id"]) if m.get("type") == "assistant" for x in m["content"] if x.get("type") == "tool"][0]
    assert part["state"]["status"] == "completed", part["state"]
    text = part["state"]["content"][0]["text"]
    assert 'Call "read" next time' in text and "hello" in text


async def _no_sleep(_):
    return None


def test_tool_results_over_the_limit_are_capped_in_the_runner(home, tmp_path):
    big = "\n".join(f"line {i}" for i in range(9000))

    class Big:
        spec = ToolSpec("bigtool", "", {"type": "object", "properties": {}})

        async def run(self, ctx, inp):
            return ToolResult(text=big)

    p = FakeProvider([[("bigtool", {})], "ok"])
    e = make_engine(p)
    real = e.tools_for
    e.tools_for = lambda session, agent: real(session, agent) + [Big()]
    s = asyncio.run(run_prompt(e, tmp_path, "go"))
    part = [x for m in e.store.list_messages(s["id"]) if m.get("type") == "assistant" for x in m["content"] if x.get("type") == "tool"][0]
    text = part["state"]["content"][0]["text"]
    assert "showing lines 1-2000 of 9000" in text and part["state"]["metadata"]["outputPath"]
    assert open(part["state"]["metadata"]["outputPath"], encoding="utf-8").read() == big


CF_PAGE = ('<!doctype html>\n<!--[if lt IE 7]> <html class="no-js ie6 oldie" lang="en-US"> <![endif]-->\n<html><head>'
           '<title>Cloudflare Tunnel error | example.test | Cloudflare</title></head><body><h1><span>Error</span> <span>1033</span></h1>'
           '<script>var x = 1;</script></body></html>')


def test_a_proxy_error_page_reads_as_words_and_a_down_tunnel_is_retried(home, tmp_path, monkeypatch):
    # Reported from 1.40.4: "openai HTTP 530: <!doctype html> <!--[if lt IE 7]>…" and the run failed at once.
    from afh.engine.providers import sse

    msg = sse.error_message(CF_PAGE, 530)
    assert msg.startswith("Cloudflare Tunnel error | example.test") and "1033" in msg and "<" not in msg
    monkeypatch.setattr(runmod.asyncio, "sleep", _no_sleep)
    p = FakeProvider([sse.http_error(530, CF_PAGE), "Back."])
    e = make_engine(p)
    s = asyncio.run(run_prompt(e, tmp_path, "hi"))
    assert len(p.requests) == 2
    last = [m for m in e.store.list_messages(s["id"]) if m.get("type") == "assistant"][-1]
    assert last["content"][0]["text"] == "Back."
