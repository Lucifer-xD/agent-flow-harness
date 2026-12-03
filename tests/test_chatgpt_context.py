"""ChatGPT (chat) threads stay inside the model's real window: measured windows, a token count that
holds up on code and Arabic, the system prompt and tool guide counted, summaries of the full text
(in order, part by part, when it is bigger than the window), and a refused request summarised and
sent again. Other providers keep AFH's usual behaviour."""

from __future__ import annotations

import asyncio

from afh.engine import chatgpt_context as chatctx
from afh.engine.providers.chatgpt_web import chatgpt_chat_models
from afh.engine.types import ChatMessage, ModelInfo, ProviderConfig, ToolCall

from test_chatgpt_web import GO_ACCOUNT
from test_engine_features import FakeProvider, home, make_engine, run_prompt  # noqa: F401 - home is a fixture

SOL = "chatgpt_alpha_model_external_access_reserved_gate_13"
TOO_LONG = {"type": "error", "status": 413, "kind": "http", "message": chatctx.READABLE,
            "response": '{"detail":{"message":"The messages you submitted were too long, please edit them and resubmit.","code":"message_length_exceeds_limit"}}'}


class WebProvider(FakeProvider):
    def __init__(self, replies):
        super().__init__(replies)
        self.config = ProviderConfig(id="fake", name="ChatGPT (chat)", kind="chatgpt-web", base_url="http://fake")


def engine_with(provider, context):
    e = make_engine(provider)
    e.models = {"fake": [ModelInfo(id="m", name="M", context=context, output=4096)]}
    return e


def big(tag: str, tokens: int) -> str:
    """Code-like lines of about `tokens`, with one fact in the middle."""
    lines = [f"{i}: def handler_{i}(request): return render(request, 'page_{i}.html', status=200)" for i in range(tokens // 22)]
    lines.insert(len(lines) // 2, f"# NOTE: {tag}")
    return "\n".join(lines)


def test_windows_are_the_measured_ones_not_the_listed_ones():
    # the window is what the model takes stated in tokens: its characters (480k on the alpha gates, 180k on the
    # rest) and the 15k tokens ChatGPT reads from an attached file
    assert chatctx.window_for(SOL, 262_144) == 135_000 and chatctx.char_limit(135_000) == 480_000
    assert chatctx.window_for("gpt-6", 52_815) == 38_000
    assert chatctx.window_for("gpt-6-t-mini", 262_144) == 40_000
    assert chatctx.window_for("gpt-6.2-astra-wm", 262_144) == 60_000 and chatctx.char_limit(60_000) == 180_000
    assert chatctx.window_for("small", 30_000) == 30_000
    # measured on Go (2026-11-29) and Plus (2026-12-03): the limits go with the model, not with the plan
    assert chatctx.window_for(SOL, 262_144, "go") == chatctx.window_for(SOL, 262_144, "plus") == 135_000
    assert chatctx.window_for("gpt-6-2-thinking", 262_144, "plus") == 60_000
    assert chatctx.window_for("gpt-6-2-instant", 52_815, "plus") == 60_000  # it lists 52,815 and read back 150k tokens
    # not measured (Pro, business): the same, since too small is only an early summary
    assert chatctx.window_for("gpt-6-1-sol-wm", 400_000, "pro") == 60_000
    assert chatctx.window_for("gpt-6", 52_815, "team") == 38_000
    got = {m.id: m.context for m in chatgpt_chat_models(GO_ACCOUNT)}
    assert got["gpt-6"] == 38_000 and got[SOL.replace("13", "13")] <= 135_000


def test_characters_are_the_limit_and_a_file_and_dense_text_hold_more():
    # English and code, ~4 characters a token: 180k characters in the messages and 60k more in the file
    assert chatctx.capacity(50_000, 200_000, 60_000) == 240_000
    assert chatctx.fits(40_000, 160_000, 60_000, chatctx.FIT_SHARE) and chatctx.fits(55_000, 220_000, 60_000, chatctx.FIT_SHARE)
    assert not chatctx.fits(56_000, 225_000, 60_000, chatctx.FIT_SHARE)
    # the file is counted in tokens, so text with few characters a token gains fewer characters from it
    assert chatctx.capacity(100_000, 120_000, 60_000) == 198_000
    # Arabic or Chinese: read back whole up to 178k tokens (live, Plus 2026-12-03)
    assert chatctx.token_ceiling(60_000) == 135_000 and chatctx.token_ceiling(135_000) == 200_000
    assert chatctx.fits(100_000, 120_000, 60_000, chatctx.FIT_SHARE) and not chatctx.fits(130_000, 140_000, 60_000, chatctx.FIT_SHARE)
    # Go's chat models: only measured up to their own windows, and no file was tried there
    assert chatctx.token_ceiling(38_000) == 49_400 and chatctx.attach_room(38_000) == 0 and chatctx.capacity(1_000, 4_000, 38_000) == 152_000
    # how full a request is, in the window's own units: what the context meter shows
    assert chatctx.load(60_000, 240_000, 60_000) == 60_000 and chatctx.load(135_000, 140_000, 60_000) == 60_000
    msgs = [ChatMessage("user", "x" * 150_000)]
    assert not chatctx.needs_compaction(msgs, 5_000, 60_000, 0.8)  # 150k + 18k of system prompt and tool guide
    assert chatctx.needs_compaction(msgs, 13_000, 60_000, 0.8)  # 150k + 47k is over 80% of 240k


def test_the_file_takes_whole_messages_and_ends_inside_one_only_when_it_must():
    def turn(role, text):
        return {"role": role, "text": text, "images": []}
    turns = [turn("user", "The launch code is ZEBRA-417."), turn("assistant", "Reading."), turn("user", big("a", 6_000)),
             turn("assistant", "Next."), turn("user", big("b", 6_000)), turn("assistant", "And the last."), turn("user", big("c", 6_000))]
    whole = chatctx.transcript(turns)
    # live 2026-12-03: with a file that stopped halfway through a tool result, Astra said the value in it was "not available"
    first, rest = chatctx.spill(turns, 20_000)
    assert first + "\n\n" + rest == whole and first.endswith("[assistant]\nAnd the last.") and rest.startswith("[user]\n")
    assert chatctx.count_text(first) <= chatctx.ATTACH_TOKENS
    more = [*turns, turn("assistant", "One more."), turn("user", big("d", 6_000))]
    assert chatctx.spill(more, 20_000)[0] == first  # the thread grew at its end: the same file serves the next request
    # whole messages would not free enough: the file takes all it can and says where it goes on
    first, rest = chatctx.spill(turns, 60_000)
    assert first.endswith("\n" + chatctx.SPILL_ENDS) and rest.startswith(chatctx.SPILL_GOES_ON + "\n")
    assert chatctx.ATTACH_TOKENS * 0.85 < chatctx.count_text(first) <= chatctx.ATTACH_TOKENS + 30
    cut_a, cut_b = first[: -len(chatctx.SPILL_ENDS)], rest[len(chatctx.SPILL_GOES_ON) + 1:]
    assert whole.startswith(cut_a) and whole.endswith(cut_b) and len(cut_a) + len(cut_b) >= len(whole) - 2  # nothing is lost
    assert chatctx.spill(more, 60_000)[0] == first
    # one message bigger than the file on its own, and a thread that fits it whole
    first, rest = chatctx.spill([turn("user", big("x", 40_000))], 10)
    assert first.endswith(chatctx.SPILL_ENDS) and rest.startswith(chatctx.SPILL_GOES_ON)
    assert chatctx.spill(turns[:2], 10) == ("[user]\nThe launch code is ZEBRA-417.\n\n[assistant]\nReading.", "")


def _turn(role, text):
    return {"role": role, "text": text, "images": []}


def test_older_turns_ride_in_the_system_slot_and_the_newest_stay_messages():
    # live, Plus 2026-12-03: ChatGPT kept only the newest ~40k tokens of user and assistant messages, in a new
    # conversation and in one grown in place; the same blocks sent with author role "critic" all came back (178k)
    short = [_turn("user", "hi"), _turn("assistant", "hello"), _turn("user", "and now?")]
    assert chatctx.shelve(short) == ([], short)
    turns = []
    for i in range(12):
        turns += [_turn("user", big(f"q{i}", 5_000)), _turn("assistant", f"answer {i}")]
    turns.append(_turn("user", "what was q0?"))
    old, live = chatctx.shelve(turns)
    assert old and old + live == turns and live[0]["role"] == "user" and live[-1]["text"] == "what was q0?"
    assert sum(chatctx.count_text(t["text"]) for t in live) <= chatctx.LIVE_TOKENS
    assert sum(chatctx.count_text(t["text"]) for t in live) > chatctx.LIVE_TOKENS - 12_000  # as many as fit
    text = chatctx.transcript(old)
    assert text.startswith("[user]\n") and "# NOTE: q0" in text and "\n\n[assistant]\nanswer 0" in text
    # a newest message bigger than ChatGPT keeps on its own: the whole thread rides, and a short message points at it
    huge = [_turn("user", "read it"), _turn("assistant", "reading"), _turn("user", big("RESULT", 40_000))]
    old, live = chatctx.shelve(huge)
    assert old == huge and live == [_turn("user", chatctx.SHELF_POINTER)]


def test_the_count_is_close_on_prose_code_and_arabic():
    prose = "The billing service listens on port 48213 and retries a webhook seven times before it gives up. " * 50
    code = "def handler(request):\n    return render(request, 'index.html', {'items': items[:20]})\n" * 50
    arabic = "المحادثة أطول مما يقبله هذا النموذج، جارٍ ضغطها والمحاولة مرة أخرى. " * 50
    # o200k (tiktoken) says 1,001 / 1,050 / 1,101 tokens for these. Never much under it, at worst a bit over.
    for text, real in ((prose, 1_001), (code, 1_050), (arabic, 1_101)):
        assert real * 0.9 <= chatctx.count_text(text) <= real * 1.4
    assert len(arabic) / 3.6 < 1_101  # the generic estimate would say it is smaller than it is


def test_a_huge_tool_output_is_cut_and_old_messages_left_out_only_when_needed():
    small = [ChatMessage("user", "hi"), ChatMessage("assistant", "hello")]
    assert chatctx.fit_request(small, "system", 10_000) == {"cut": 0, "leftOut": 0}
    msgs = [ChatMessage("user", "read it"), ChatMessage("assistant", "", tool_calls=[ToolCall("c1", "read", {"path": "x"})]),
            ChatMessage("tool", big("FACT", 60_000), tool_call_id="c1", tool_name="read")]
    done = chatctx.fit_request(msgs, "system", 10_000)
    assert done["cut"] == 1 and "were left out" in msgs[-1].text
    assert chatctx.count_text(msgs[-1].text) <= chatctx.token_ceiling(10_000) * chatctx.TOOL_SHARE * 1.05
    assert len(msgs[-1].text) <= chatctx.char_limit(10_000) * chatctx.TOOL_SHARE + 300
    many = [ChatMessage("user" if i % 2 == 0 else "assistant", big(f"m{i}", 2_000)) for i in range(20)]
    done = chatctx.fit_request(many, "system", 10_000)
    assert done["leftOut"] > 0 and "not shown" in many[0].text
    assert chatctx.fits(*chatctx.size(many, "system"), 10_000, chatctx.FIT_SHARE)


def test_one_step_that_read_too_much_is_shared_out_and_the_summary_stays():
    # Sol, asked to read a 146k-token file in parts, asked for all eight parts in one step (live, 2026-11-29)
    msgs = [ChatMessage("user", "Summary of the conversation so far (earlier messages were compacted):\n\nThe user wants the launch code in big.txt."),
            ChatMessage("assistant", "Understood — I'll continue from that summary."),
            ChatMessage("assistant", "Paging through big.txt.", tool_calls=[ToolCall(f"r{i}", "read", {"path": "big.txt", "offset": 1 + 250 * i}) for i in range(8)])]
    msgs += [ChatMessage("tool", big(f"row {250 * i}", 18_000), tool_call_id=f"r{i}", tool_name="read") for i in range(8)]
    done = chatctx.fit_request(msgs, "system prompt and tool guide " * 800, 115_000)
    assert done["leftOut"] == 0 and done["cut"] == 8
    assert msgs[0].text.startswith("Summary of the conversation so far") and len([m for m in msgs if m.role == "tool"]) == 8
    assert chatctx.fits(*chatctx.size(msgs, "system prompt and tool guide " * 800), 115_000, chatctx.FIT_SHARE)


def test_the_latest_request_follows_the_summary_word_for_word():
    old = [{"type": "user", "text": "Find the launch code in big.txt."}, {"type": "assistant", "content": []}]
    assert chatctx.with_request("It is in row 1500.", old).endswith("word for word:\nFind the launch code in big.txt.")
    assert chatctx.with_request("", old) == ""


def _thread(e, project, outputs: int, tokens: int):
    sid = e.create_session(str(project), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
    e.store.add_message(sid, {"type": "user", "text": "Read the four files; the NOTE lines hold the settings we need."})
    for i in range(outputs):
        e.store.add_message(sid, {"type": "assistant", "content": [
            {"type": "text", "text": f"Reading part {i}."},
            {"type": "tool", "id": f"c{i}", "name": "read", "state": {"status": "completed", "input": {"path": f"part{i}.py"},
                                                                     "content": [{"type": "text", "text": big(f"value-{i}=4821{i}", tokens)}]}}]})
    e.store.add_message(sid, {"type": "user", "text": "Now write deploy.yaml."})
    return sid


def test_chatgpt_compaction_counts_the_overhead_and_reads_every_output_in_full(home, tmp_path):
    e = engine_with(WebProvider([]), 20_000)
    sid = _thread(e, tmp_path, outputs=3, tokens=3_500)  # ~11k tokens, ~38k characters of messages: under 80% by itself
    sent = []

    async def complete(ref, system, text, max_tokens=200):
        sent.append((system, text))
        return "Summary: value-0=48210, value-1=48211, value-2=48212"

    e._complete = complete
    session = e.store.get_session(sid)
    e.overhead[sid] = 1_000
    assert asyncio.run(e.maybe_compact(session, e.agent_for(session))) is False
    e.overhead[sid] = 8_000  # the system prompt and tool guide push it over (80% of the window's 80k characters)
    assert asyncio.run(e.maybe_compact(session, e.agent_for(session))) is True
    text = "".join(t for _, t in sent)
    assert "value-0=48210" in text  # from the middle of an old output: read in full, not its first 600 characters
    comp = [m for m in e.store.list_messages(sid) if m.get("type") == "compaction"]
    assert comp and "48212" in comp[0]["text"]
    assert e.store.list_messages(sid)[-1]["text"] == "Now write deploy.yaml."  # the newest messages stay word for word


def test_a_history_bigger_than_the_window_is_summarised_in_order_part_by_part(home, tmp_path):
    e = engine_with(WebProvider([]), 20_000)
    sid = _thread(e, tmp_path, outputs=6, tokens=6_000)  # ~36k: bigger than the whole window
    sent = []

    async def complete(ref, system, text, max_tokens=200):
        sent.append(text)
        return f"summary after call {len(sent)}"

    e._complete = complete
    session = e.store.get_session(sid)
    assert asyncio.run(e.compact_now(sid)) is True
    assert len(sent) >= 3
    assert all(chatctx.count_text(t) <= 20_000 - chatctx.SUMMARY_ROOM for t in sent)  # no request over the window
    assert "summary after call 1" in sent[1] and "summary after call 2" in sent[2]  # each part carries what came before
    joined = "".join(sent)
    for i in range(5):  # every old output was read, in full, somewhere
        assert f"value-{i}=4821{i}" in joined
    comp = [m for m in e.store.list_messages(sid) if m.get("type") == "compaction"]
    assert comp[0]["text"].startswith(f"summary after call {len(sent)}")


def test_other_providers_keep_the_usual_compaction(home, tmp_path):
    e = engine_with(FakeProvider([]), 20_000)
    sid = _thread(e, tmp_path, outputs=6, tokens=3_000)
    sent = []

    async def complete(ref, system, text, max_tokens=200):
        sent.append(text)
        return "a summary of the work so far"

    e._complete = complete
    assert asyncio.run(e.compact_now(sid)) is True
    assert "value-1=48211" not in "".join(sent)  # the usual transcript: tool outputs shortened, as before
    assert e.overhead == {}


def test_a_refused_request_is_summarised_and_sent_again_on_chatgpt(home, tmp_path):
    p = WebProvider(["Reading.", "Reading more.", "Reading again.", "Nearly.", TOO_LONG, "Done after the summary."])
    e = engine_with(p, 60_000)

    async def complete(ref, system, text, max_tokens=200):
        return "the summary of the earlier work"

    e._complete = complete
    s = None
    for text in ("one", "two", "three", "four"):
        s = asyncio.run(run_prompt(e, tmp_path, text, sid=s["id"] if s else None))
    s = asyncio.run(run_prompt(e, tmp_path, "five", sid=s["id"]))
    msgs = e.store.list_messages(s["id"])
    last = [m for m in msgs if m.get("type") == "assistant"][-1]
    assert "".join(p.get("text", "") for p in last["content"]) == "Done after the summary."
    assert any(m.get("type") == "compaction" for m in msgs)
    assert any(m.get("metadata", {}).get("notice") == "overflow" for m in msgs if m.get("type") == "synthetic")
    assert e.find_model({"providerID": "fake", "id": "m"}).context < 60_000  # learned: it takes less than listed
    assert not any(ev["type"] == "session.execution.failed" for ev in e.events)


def test_other_providers_still_fail_on_a_refused_request(home, tmp_path):
    e = engine_with(FakeProvider([TOO_LONG]), 60_000)
    asyncio.run(run_prompt(e, tmp_path, "go"))
    assert any(ev["type"] == "session.execution.failed" for ev in e.events)
    assert e.find_model({"providerID": "fake", "id": "m"}).context == 60_000


def test_compact_by_name_summarises_everything_before_the_latest_request_even_on_a_big_window(home, tmp_path):
    # Live 2026-11-30: on a 115k window /compact kept all but the first message and said "Nothing to compact yet".
    e = engine_with(WebProvider([]), 115_000)
    sid = _thread(e, tmp_path, outputs=2, tokens=500)
    sent = []

    async def complete(ref, system, text, max_tokens=200):
        sent.append(text)
        return "Summary: value-0=48210 and value-1=48211 were read."

    e._complete = complete
    assert asyncio.run(e.compact_now(sid)) is True
    msgs = e.store.list_messages(sid)
    assert [m["type"] for m in msgs[-2:]] == ["compaction", "user"] and msgs[-1]["text"] == "Now write deploy.yaml."
    assert "value-1=48211" in "".join(sent) and "<transcript>" in sent[0]
