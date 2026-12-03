"""The ChatGPT normal-chat lane, in-harness (no middleman).

Drives ChatGPT's own web backend with a browser session (imported from the user's Chrome),
the way shadowgate does: session cookie → access token (``auth.prepare``) → sentinel
requirements + proof-of-work (``pow.py``) → ``POST /backend-api/conversation`` SSE. The bare
chat slugs are the unmetered lane (they do not spend Codex / work credits); ``-wm`` slugs with
``conversation_origin: "tpp"`` are the work lane (unmetered in a temporary chat; see chatgpt_chat_models).

The backend has no native function calling, so ``chatgpt_bridge`` teaches the chat model a text
protocol and this adapter turns ``<tool_call>`` blocks back into ordinary tool events — so AFH's
agent loop drives the whole harness through a model that is "just a chat". When the model
announces an action without emitting a block, it is nudged (a few times) within the same turn.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from typing import AsyncIterator

import httpx

from afh.engine import auth, limits
from afh.engine.providers import catalog, chatgpt_bridge as bridge
from afh.engine.providers.pow import PoW
from afh.engine.providers.sse import (
    NETWORK_ERRORS, ProviderError, decode_body, error_message, http_error, iter_json, join_url,
    make_client, network_error, usage_event,
)
from afh.engine.chatgpt_context import READABLE as OVERFLOW_MESSAGE, is_overflow, window_for
from afh.engine.types import ChatRequest, ModelInfo, ProviderConfig, ProviderEvent

# Every request carries the whole conversation (half a megabyte and more near the limit). With the usual
# 20 s / 30 s, such a request failed as "Timed out connecting" before ChatGPT could even say it was too long.
BIG_REQUEST = httpx.Timeout(connect=60.0, read=180.0, write=180.0, pool=60.0)

MAX_NUDGES = 2
# Work-mode models (Astra, Sol…) carry ChatGPT's own container (container.exec / functions.exec, api_tool.*) and reach
# for it even after writing AFH tool calls. Its work runs hidden on OpenAI's machine for minutes (the run looked stuck,
# then answered with a sandbox:/mnt/data link). Seen live 2026-12-02; no request field turns the container off.
MAX_SANDBOX_STOPS = 2
SANDBOX_NUDGE = ("You just used {tool}, ChatGPT's own container. It is NOT the user's machine: its files, its output and "
                 "any sandbox: link are thrown away and never reach the user, so that step was stopped. Do every step "
                 "through the harness instead: reply now with the <tool_call> block(s) for the next action (write files "
                 "with the write tool, run commands with the bash tool, read with the read tool). Never use container, "
                 "exec, python, api_tool or any other built-in tool of your own here.")
# Astra opens nearly every request with ONE look into that container and then writes its AFH call (live 2026-12-03:
# stopping the look cost two extra requests per step, and no instruction talked it out of it, not even a "system"
# message). So one look per request is let through and what it writes after is held back: calls are run, a second
# container step is stopped as before, and a reply with no call is asked for once more, since nothing shows
# whether it only looked or did the work there.
PEEK_NUDGE = ("You used {tool}, ChatGPT's own container, before that reply. It is NOT the user's machine: nothing you did or "
              "saw there exists for the user, and a sandbox: link opens nothing. If your reply relied on anything you did "
              "there (a file you wrote, a command you ran), do it now on the user's machine with <tool_call> blocks. If it "
              "did not, give your reply again exactly as it was.")
SANDBOX_MARK = re.compile(r"sandbox:|/mnt/data")
FILE_NAME = "earlier-conversation.txt"  # the oldest part of a long thread, attached (see _turns)
FILE_TTL = 15 * 60  # seconds an uploaded file is used again before it is uploaded afresh
REPEAT_MIN = 40  # a later message that starts with an earlier one this long, word for word, repeats it ("Let me check." may not)
MAX_PART_CHARS = 320_000  # a single message above ~330k chars is rejected
_PUA = re.compile("[-]")
_PUA_SPAN = re.compile("[\\s\\S]*?")
_WRITING = re.compile(r":::writing\{[^}\n]*\}\n?")
_WRITING_LINE = re.compile(r"^:::[ \t]*$\n?", re.M)


def _effort(variant: str | None) -> str | None:
    if not variant:
        return None
    return "extended" if variant in ("high", "xhigh", "max", "extended") else "standard"


# ChatGPT's own picker (GET /models ``versions``) shows one entry per model version with "intelligence
# presets": Instant (the version's instant slug, no thinking), Medium (its thinking slug, effort standard)
# and High (thinking, effort extended). AFH lists each version once, under its thinking slug, with those
# presets as its effort levels; ``resolve`` turns the pair back into what ChatGPT is sent.
PRESET_EFFORTS = {"medium": "standard", "high": "extended"}
INSTANT = "instant"


def resolve(model: str, variant: str | None) -> tuple[str, str | None]:
    """(slug, thinking_effort) to send for a model id and the effort level chosen in AFH."""
    v = (variant or "").strip().lower()
    if v in ("", "default", "auto"):
        return model, None
    if v == INSTANT:
        return (model[: -len("-thinking")] + "-instant" if model.endswith("-thinking") else model), None
    if v in ("min", "standard", "extended"):  # the model's own levels, as GET /models and /tpp/models list them
        return model, v
    if v in PRESET_EFFORTS:
        return model, PRESET_EFFORTS[v]
    thinks = model.endswith("-wm") or "thinking" in model or "alpha" in model
    return model, (_effort(v) if thinks else None)


def clean_visible_text(s: str) -> str:
    return _WRITING_LINE.sub("", _WRITING.sub("", _PUA.sub("", _PUA_SPAN.sub("", s))))


def hold_back_partial_markup(s: str) -> str:
    """Drop an unterminated private-use marker or writing fence from the end of streamed text."""
    o = s.rfind("")
    if o != -1 and s.find("", o) == -1:
        s = s[:o]
    m = re.search(r"(?:^|\n)(:{1,3}(?:writing(?:\{[^}\n]*)?|w|wr|wri|writ|writi|writin)?)$", s)
    if m:
        s = s[: len(s) - len(m.group(1))]
    return s


class ChatGPTWebProvider:
    def __init__(self, config: ProviderConfig, transport: httpx.AsyncBaseTransport | None = None):
        self.config = config
        self._transport = transport
        self._pow: PoW | None = None
        self.last_served: dict = {}  # {experience, slug, tool} from the backend's server_ste_metadata
        self._files: dict[tuple[str, str], tuple[dict, float]] = {}  # (account, sha256 of the text) -> (the uploaded file, when)

    def pow(self) -> PoW:
        if self._pow is None:
            self._pow = PoW(user_agent=(self.config.auth or {}).get("ua") or "")
        return self._pow

    # ---- building the request ----

    def _turns(self, req: ChatRequest) -> list[dict]:
        """What goes out, in order: the system prompt, then the conversation. ChatGPT silently drops user and
        assistant messages past ~40k tokens but keeps the system slot whole (engine/chatgpt_context.py), so in a
        long thread the older turns ride there as a transcript, with the tool guide ahead of them. When the
        messages are more characters than the model takes, the start of that transcript is marked to go out
        as an attached file (``_attach``), which ChatGPT reads on top of them."""
        from afh.engine import chatgpt_context as chatctx

        turns = bridge.transform_history(req.messages)
        names = [t.name for t in req.tools]
        preamble = bridge.tool_preamble(req.tools, "auto") if req.tools else ""
        head = [{"role": "critic", "text": req.system, "images": []}] if req.system else []
        window = next((m.context for m in self.config.models if m.id == req.model), 0) or chatctx.window_for(resolve(req.model, req.variant)[0], None)
        extra = len(req.system or "") + len(preamble) + sum(len(t["text"]) for t in turns) - chatctx.char_limit(window)
        over = chatctx.attach_room(window) > 0 and extra > 0
        old, live = chatctx.shelve(turns, chatctx.LIVE_TOKENS - chatctx.count_text(preamble))
        if old and preamble:
            old, live = chatctx.shelve(turns)  # the guide leaves the messages, so they get the whole room
        if not old and over and len(turns) > 1:
            old, live = turns[:-1], turns[-1:]  # few tokens but many characters: all but the newest turn rides
        elif not old:
            return bridge.inject_preamble([*head, *turns], preamble, names) if req.tools else [*head, *turns]
        if preamble:
            head.append({"role": "critic", "text": preamble, "images": []})
        if old:
            text = chatctx.transcript(old)
            shelf = {"role": "critic", "text": chatctx.SHELF_LEAD + "\n\n" + text, "images": []}
            first, rest = chatctx.spill(old, extra) if over else ("", text)
            if first:
                shelf = {**shelf, "whole": shelf["text"], "attach": first,
                         "text": chatctx.SHELF_LEAD + " " + chatctx.SHELF_FILE.format(name=FILE_NAME) + ("\n\n" + rest if rest else "")}
            head.append(shelf)
        return [*head, *(bridge.remind(live, names) if req.tools else live)]

    async def _attach(self, client: httpx.AsyncClient, base: str, turns: list[dict]) -> list[dict]:
        """Upload what a turn wants attached and hang the file on it. If that fails the text goes back into the
        message; ChatGPT may then refuse the request as too long, and AFH summarises and sends it again."""
        out = []
        for t in turns:
            text, whole = t.get("attach"), t.get("whole")
            if text:
                t = {k: v for k, v in t.items() if k not in ("attach", "whole")}
                try:
                    t["attachments"] = [await self._file(client, base, text)]
                except Exception:
                    t["text"] = whole
            out.append(t)
        return out

    async def _file(self, client: httpx.AsyncClient, base: str, text: str) -> dict:
        """A text file on the account, uploaded the way ChatGPT's page does it. The same text is uploaded once:
        the oldest part of a thread does not change, and a file id works in every new conversation."""
        data = text.encode("utf-8")
        key = (self.config.account_id, hashlib.sha256(data).hexdigest())
        hit = self._files.get(key)
        if hit and time.time() - hit[1] < FILE_TTL:
            return hit[0]
        made = await client.post(join_url(base, "/backend-api/files"), json={
            "file_name": FILE_NAME, "file_size": len(data), "use_case": "my_files", "timezone_offset_min": 0, "reset_rate_limits": False})
        made.raise_for_status()
        info = made.json()
        async with httpx.AsyncClient(transport=self._transport, timeout=120) as plain:  # the storage URL takes no ChatGPT headers
            put = await plain.put(info["upload_url"], content=data,
                                  headers={"x-ms-blob-type": "BlockBlob", "content-type": "text/plain", "x-ms-version": "2020-04-08"})
            put.raise_for_status()
        (await client.post(join_url(base, f"/backend-api/files/{info['file_id']}/uploaded"), json={})).raise_for_status()
        file = {"id": info["file_id"], "size": len(data), "name": FILE_NAME, "mime_type": "text/plain"}
        self._files = {k: v for k, v in self._files.items() if time.time() - v[1] < FILE_TTL} | {key: (file, time.time())}
        return file

    def build_body(self, turns: list[dict], slug: str, effort: str | None, work_mode: bool) -> dict:
        messages = []
        for t in turns:
            files = t.get("attachments")
            for part in _split_long(t["text"]):
                messages.append({"id": str(uuid.uuid4()), "author": {"role": t["role"]},
                                 "content": {"content_type": "text", "parts": [part]}})
                if files:
                    messages[-1]["metadata"] = {"attachments": files}
                    files = None
        body: dict = {
            "action": "next", "conversation_mode": {"kind": "primary_assistant"}, "messages": messages,
            "parent_message_id": str(uuid.uuid4()), "model": slug, "history_and_training_disabled": True,
            "websocket_request_id": str(uuid.uuid4()), "force_use_sse": True,
        }
        if effort:
            body["thinking_effort"] = effort
        if work_mode:
            body["conversation_origin"] = "tpp"  # the -wm slug silently falls back to a chat model without this
        return body

    # ---- the stream ----

    async def stream(self, req: ChatRequest) -> AsyncIterator[ProviderEvent]:
        try:
            base, signed = await auth.prepare(self.config, req)
        except Exception as exc:
            yield {"type": "error", "message": str(exc), "status": 401, "kind": "auth", "response": ""}
            return
        slug, effort = resolve(req.model, req.variant)
        work = slug.endswith("-wm")
        turns = self._turns(req)
        nudges = 0
        stops = 0  # times it was sent back from its own sandbox this step
        asked_again = False  # a reply that followed a look into its sandbox was asked for once more
        refreshed = False
        text_out = ""
        said: list[str] = []  # what earlier tries of this step (before a nudge) already showed
        async with make_client(signed, self._transport, BIG_REQUEST) as client:
            turns = await self._attach(client, base, turns)
            while True:
                try:
                    req_tok = await self._requirements(client, base)
                except _AuthExpired:
                    if refreshed:
                        yield {"type": "error", "message": "ChatGPT session expired. Import your Chrome login again.", "status": 401, "kind": "auth", "response": ""}
                        return
                    refreshed = True
                    base, signed = await self._reprepare(req)
                    client.headers.update(signed)
                    continue
                except ProviderError as exc:
                    yield {"type": "error", "message": str(exc), "status": 502, "kind": "upstream", "response": ""}
                    return
                except NETWORK_ERRORS as exc:
                    yield network_error(exc, base)
                    return
                proof = self.pow().conversation_proof(req_tok["seed"], req_tok["difficulty"]) if req_tok["pow"] else ""
                body = self.build_body(turns, slug, effort, work)
                input_ids = {m["id"] for m in body["messages"]}
                headers = {"accept": "text/event-stream", "content-type": "application/json",
                           "openai-sentinel-chat-requirements-token": req_tok["token"]}
                if proof:
                    headers["openai-sentinel-proof-token"] = proof
                splitter = bridge.ToolCallSplitter()
                stream_err: dict | None = None
                reply: dict = {}
                sandboxed = ""  # its own tool it reached for, when that ended this try
                peek = ""  # its own tool it used once in this try (let through)
                held = ""  # what it wrote after that look: not shown until it is clear what the reply is
                shown = ""
                try:
                    async with client.stream("POST", join_url(base, "/backend-api/conversation"), json=body, headers=headers) as resp:
                        if resp.status_code == 401 and not refreshed:
                            await resp.aread()
                            refreshed = True
                            base, signed = await self._reprepare(req)
                            client.headers.update(signed)
                            continue
                        if resp.status_code >= 300:
                            ev = http_error(resp.status_code, decode_body(await resp.aread()), resp.headers)
                            if is_overflow(ev):
                                ev["message"] = OVERFLOW_MESSAGE
                            yield ev
                            return
                        async for ev in self._translate(resp, input_ids, said, reply):
                            if "text" in ev:
                                safe = splitter.push(ev["text"])
                                if safe and peek:
                                    held += safe
                                elif safe:
                                    text_out += safe
                                    shown += safe
                                    yield {"type": "text.delta", "text": safe}
                            elif "reasoning" in ev:
                                yield {"type": "reasoning.delta", "text": ev["reasoning"]}
                            elif "served" in ev:
                                self.last_served = ev["served"]
                                if ev["served"].get("slug"):
                                    yield {"type": "served", "slug": ev["served"].get("slug"), "experience": ev["served"].get("experience")}
                            elif "error" in ev:
                                stream_err = ev["error"]
                                break
                            elif "sandbox" in ev and req.tools:
                                if bridge.CLOSE in splitter.buf and bridge.extract_tool_calls(splitter.buf)[1]:
                                    break  # its AFH calls are written: run them now instead of waiting on the sandbox
                                if stops < MAX_SANDBOX_STOPS:
                                    if peek:  # a second step there: it is working in its container, not looking around
                                        sandboxed = ev["sandbox"]
                                        break
                                    peek = ev["sandbox"]
                except NETWORK_ERRORS as exc:
                    if not text_out:
                        yield network_error(exc, base)
                        return
                    stream_err = {"message": str(exc)}
                full, calls, unsent = splitter.finish()
                calls = _distinct(calls)
                if not calls and not full.strip() and not unsent.strip() and reply.get("notes") and not stream_err:
                    # Only notes and no reply: the last note is what it had to say, so it is the answer.
                    full = reply["notes"][-1]
                    text_out += full
                    yield {"type": "text.delta", "text": full}
                if stream_err and not full and not calls:
                    raw = json.dumps(stream_err)
                    capped = limits.classify({"message": raw, "status": None})[0] == "used_up"  # this plan's cap for the model
                    yield {"type": "error", "message": error_message(raw) or str(stream_err), "status": 429 if capped else 502,
                           "kind": "http" if capped else "upstream", "response": raw[:2000]}
                    return
                if calls:
                    if held:
                        text_out += held
                        yield {"type": "text.delta", "text": held}
                    if unsent:
                        yield {"type": "text.delta", "text": unsent}
                    for c in calls:
                        yield {"type": "tool.start", "id": c["id"], "name": c["name"]}
                        if c["raw"]:
                            yield {"type": "tool.delta", "id": c["id"], "text": c["raw"]}
                        yield {"type": "tool.end", "id": c["id"], "name": c["name"], "input": c["input"], "raw": c["raw"]}
                    yield usage_event(input=_sent(req), output=_estimate(full))
                    # Words in its final message next to the calls are its answer (the engine may end the turn there).
                    yield {"type": "finish", "reason": "tool_calls", **({"answer": True} if reply.get("channels") and full.strip() else {})}
                    return
                again = (not sandboxed and peek and not stream_err and stops < MAX_SANDBOX_STOPS
                         and (not asked_again or bool(SANDBOX_MARK.search(full))))
                if sandboxed or again:  # in its own sandbox with no AFH call: send it back to the harness
                    stops += 1
                    asked_again = asked_again or bool(again)
                    said.append(shown)  # what was held back was never shown, so saying it again is not a repeat
                    turns = [*turns, {"role": "assistant", "text": full, "images": []},
                             {"role": "user", "text": (PEEK_NUDGE if again else SANDBOX_NUDGE).format(tool=sandboxed or peek), "images": []}]
                    continue
                if held:  # a reply after a look, accepted: show it now
                    text_out += held
                    yield {"type": "text.delta", "text": held}
                # no tool call this sub-turn: nudge if the model stalled, else finish
                if req.tools and nudges < MAX_NUDGES and (not full.strip() or bridge.looks_like_unfulfilled_intent(full)):
                    nudges += 1
                    said.append(full)
                    turns = [*turns, {"role": "assistant", "text": full, "images": []},
                             {"role": "user", "text": bridge.NUDGE_EMPTY_MESSAGE if not full.strip() else bridge.NUDGE_MESSAGE, "images": []}]
                    continue
                if unsent:
                    yield {"type": "text.delta", "text": unsent}
                yield usage_event(input=_sent(req), output=_estimate(full))
                yield {"type": "finish", "reason": "cut" if stream_err else "stop"}
                return

    async def _reprepare(self, req: ChatRequest) -> tuple[str, dict]:
        return await auth.prepare(self.config, req, force=True)

    async def _requirements(self, client: httpx.AsyncClient, base: str) -> dict:
        resp = await client.post(join_url(base, "/backend-api/sentinel/chat-requirements"),
                                 json={"p": self.pow().requirements_proof()}, headers={"accept": "*/*", "content-type": "application/json"})
        if resp.status_code == 401:
            raise _AuthExpired()
        if resp.status_code >= 300:
            raise ProviderError(error_message(decode_body(resp.content), resp.status_code), resp.status_code)
        data = resp.json() if resp.content else {}
        if data.get("force_login"):
            raise _AuthExpired()
        po = data.get("proofofwork") or {}
        return {"token": data.get("token") or "", "pow": bool(po.get("required")), "seed": po.get("seed") or "", "difficulty": po.get("difficulty") or ""}

    async def _translate(self, resp: httpx.Response, skip_ids: set[str], said: list[str] = (),
                         reply: dict | None = None) -> AsyncIterator[dict]:
        """Port of shadowgate's parseChatGPTSSE (chat turns): yields {text}/{reasoning}/{error} deltas.
        Handles full frames, wrapped full frames and delta/patch frames; thoughts become reasoning.
        `said`: what this step already showed (before a nudge), so a word-for-word repeat isn't shown again.
        `reply`: filled once the stream ends: "notes" (its thinking preambles, see `preamble`) and "channels" (it
        marked its messages, so what is shown came from its final message)."""
        tracked: dict[str, dict] = {}   # id -> {parts, refs, final, emitted}
        meta: dict[str, dict] = {}       # id -> last full message object (for patches)
        thoughts: dict[str, str] = {}
        state = {"last_id": "", "out_tail": "", "seen_slug": "", "errored": set(), "reasoned": False, "sandbox": set()}

        def preamble(m: dict) -> bool:
            # Thinking models write short progress notes between rounds of thinking (channel "commentary"), often
            # several in one reply, each restating the last; the reply itself comes in channel "final". ChatGPT shows
            # the notes inside its thinking. Shown as the answer, they were the same paragraph twice in a step.
            return m.get("channel") == "commentary" or (m.get("metadata") or {}).get("is_thinking_preamble_message") is True

        def visible(m: dict) -> bool:
            if (m.get("author") or {}).get("role") != "assistant":
                return False
            ct = (m.get("content") or {}).get("content_type")
            if ct not in ("text", "multimodal_text") or not isinstance((m.get("content") or {}).get("parts"), list):
                return False
            if m.get("recipient") and m.get("recipient") != "all":
                return False
            mt = (m.get("metadata") or {}).get("message_type")
            if mt and mt not in ("next", "continue"):
                return False
            if (m.get("metadata") or {}).get("is_visually_hidden_from_conversation") is True:
                return False
            return True

        def emit_text(t: dict):
            raw = hold_back_partial_markup("".join(p for p in t["parts"] if isinstance(p, str)))
            if not t["final"]:
                p = raw.find("")
                if p != -1:
                    raw = raw[:p]
            full = clean_visible_text(raw)
            if t["aside"]:
                # A note's words go to the thinking; a tool call written inside it still has to reach the parser.
                at = re.search(r"(?:`{3,}[\w-]*\s*)?" + re.escape(bridge.OPEN), full)
                note, full = (full, "") if not at else (full[:at.start()], full[at.start():])
                if not at and not t["final"]:
                    note = re.sub(r"`+[\w-]*\s*$", "", note)  # may be the fence of a call still coming
                if note.startswith(t["noted"]) and len(note) > len(t["noted"]):
                    d = note[len(t["noted"]):]
                    if not t["noted"]:
                        d = d.lstrip()
                        d = ("\n\n" + d) if d and state["reasoned"] else d
                    if d:
                        t["noted"] = note
                        # ChatGPT often sends the same note again inside its thoughts: show it once.
                        if any(" ".join(note.split()) in " ".join(x.split()) for x in thoughts.values()):
                            t["hid"] = True
                        else:
                            if t.get("hid"):  # began like the thoughts but says more: show all of it
                                t["hid"] = False
                                d = ("\n\n" if state["reasoned"] else "") + note.lstrip()
                            state["reasoned"] = True
                            yield {"reasoning": d}
            t["full"] = full
            if not full.strip():
                return
            if not t["checked"]:
                # A reply can hold several messages (ChatGPT ran one of its own tools in between, or this is the try
                # after a nudge), and the next one often starts by repeating the last word for word, tool calls
                # included. Shown and parsed again, that was the same paragraph twice and the same file read twice.
                earlier = [*said, *(x["full"] for x in tracked.values() if x is not t and x.get("full"))]
                body = full.lstrip()
                for prev in (e.strip() for e in earlier):
                    if len(prev) < REPEAT_MIN:
                        continue
                    if prev.startswith(body):
                        return  # so far a copy of what is already there: wait (a finished copy is dropped)
                    if body.startswith(prev):
                        t["emitted"] = full[:len(full) - len(body) + len(prev)]  # skip the copy, keep what it adds
                        break
                t["checked"] = True
            if full.startswith(t["emitted"]):
                delta = full[len(t["emitted"]):]
            elif not t["emitted"]:
                delta = full
            else:
                return
            if not delta:
                return
            if not t["emitted"]:
                if not state["out_tail"]:
                    delta = delta.lstrip()
                elif not state["out_tail"][-1:].isspace() and not delta[:1].isspace():
                    delta = "\n\n" + delta
                if not delta:
                    return
            t["emitted"] = full
            state["out_tail"] = delta[-2:]
            yield {"text": delta}

        def handle_message(m: dict):
            if not m or not m.get("id") or m["id"] in skip_ids:
                return
            meta[m["id"]] = m
            md = m.get("metadata") or {}
            em = md.get("error_metadata")
            if isinstance(em, dict) and (em.get("error_code") or em.get("error_message")) and m["id"] not in state["errored"]:
                state["errored"].add(m["id"])
                yield {"error": {"code": em.get("error_code") or "upstream_error", "message": em.get("error_message") or ""}}
            if isinstance(md.get("model_slug"), str) and md["model_slug"] != state["seen_slug"]:
                state["seen_slug"] = md["model_slug"]
            ct = (m.get("content") or {}).get("content_type") or ""
            role = (m.get("author") or {}).get("role")
            if role == "assistant" and m.get("recipient") not in (None, "", "all") and m["id"] not in state["sandbox"]:
                state["sandbox"].add(m["id"])
                yield {"sandbox": str(m["recipient"])}  # a call to ChatGPT's own tools (container.exec, python…)
            if role == "assistant" and ct == "thoughts" and isinstance((m.get("content") or {}).get("thoughts"), list):
                noted_now = {" ".join(x["noted"].split()) for x in tracked.values() if x.get("aside") and x.get("noted")}
                txt = "\n".join("\n".join(x for x in (th.get("summary"), th.get("content"))
                                          if isinstance(x, str) and x and " ".join(x.split()) not in noted_now)
                                for th in m["content"]["thoughts"]).strip()
                prev = thoughts.get(m["id"], "")
                if txt.startswith(prev) and len(txt) > len(prev):
                    chunk = ("" if prev else ("\n" if state["reasoned"] else "")) + txt[len(prev):]
                    thoughts[m["id"]] = txt
                    state["reasoned"] = True
                    yield {"reasoning": chunk}
                elif not prev and txt:
                    thoughts[m["id"]] = txt
                    yield {"reasoning": ("\n" if state["reasoned"] else "") + txt}
                    state["reasoned"] = True
                return
            if role == "assistant" and ct == "reasoning_recap" and isinstance((m.get("content") or {}).get("content"), str) and not state["reasoned"]:
                if re.match(r"\s*(?:worked|thought|reasoned)\s+for\b", m["content"]["content"], re.I):
                    return
                thoughts[m["id"]] = m["content"]["content"]
                state["reasoned"] = True
                yield {"reasoning": m["content"]["content"]}
                return
            if not visible(m):
                return
            t = tracked.get(m["id"])
            if not t:
                t = {"parts": [], "refs": None, "final": False, "emitted": "", "checked": False, "full": "", "aside": preamble(m), "noted": ""}
                tracked[m["id"]] = t
            t["parts"] = m["content"]["parts"]
            if m.get("status") and m["status"] != "in_progress":
                t["final"] = True
            if m.get("end_turn") is True:
                t["final"] = True
            state["last_id"] = m["id"]
            yield from emit_text(t)

        def handle_data(v: dict):
            if v.get("error"):
                yield {"error": v["error"]}
                return
            if v.get("type") == "server_ste_metadata":
                md = v.get("metadata") or {}
                yield {"served": {"experience": md.get("product_experience") or md.get("requested_model_experience"),
                                  "slug": md.get("model_slug"), "tool": md.get("tool_name")}}
                return
            if v.get("message"):
                yield from handle_message(v["message"])
                return
            vv = v.get("v")
            if isinstance(vv, dict) and vv.get("message"):
                yield from handle_message(vv["message"])
                return
            ops = vv if (v.get("o") == "patch" and isinstance(vv, list)) else ([v] if vv is not None else [])
            for op in ops:
                if not isinstance(op, dict):
                    continue
                path = op.get("p") if isinstance(op.get("p"), str) else "/message/content/parts/0"
                base_m = meta.get(state["last_id"])
                if not base_m:
                    continue
                if re.fullmatch(r"/message/content/parts/\d+", path) and isinstance(op.get("v"), str):
                    idx = int(path.rsplit("/", 1)[1])
                    parts = list((base_m.get("content") or {}).get("parts") or [])
                    while len(parts) <= idx:
                        parts.append("")
                    parts[idx] = op["v"] if op.get("o") == "replace" else (parts[idx] if isinstance(parts[idx], str) else "") + op["v"]
                    base_m["content"] = {**(base_m.get("content") or {}), "content_type": (base_m.get("content") or {}).get("content_type") or "text", "parts": parts}
                    yield from handle_message(base_m)
                elif path == "/message/status" and isinstance(op.get("v"), str):
                    base_m["status"] = op["v"]
                elif path == "/message/metadata" and isinstance(op.get("v"), dict):
                    base_m["metadata"] = {**(base_m.get("metadata") or {}), **op["v"]}
                    yield from handle_message(base_m)
                elif path == "/message/end_turn":
                    base_m["end_turn"] = op.get("v")

        async for frame in iter_json(resp):
            for ev in handle_data(frame):
                yield ev
        if reply is not None:
            reply["notes"] = [t["noted"].strip() for t in tracked.values() if t["noted"].strip()]
            reply["channels"] = any(m.get("channel") for m in meta.values())

    async def list_models(self) -> list[ModelInfo]:
        base, signed = await auth.prepare(self.config)
        url = join_url(base, "/backend-api/models?history_and_training_disabled=false")
        async with make_client(signed | {"accept": "application/json"}, self._transport) as client:
            try:
                resp = await client.get(url)
            except NETWORK_ERRORS as exc:
                raise ProviderError(network_error(exc, url)["message"]) from exc
        if resp.status_code >= 300:
            raise ProviderError(error_message(decode_body(resp.content), resp.status_code), resp.status_code, decode_body(resp.content)[:2000])
        work: dict = {}
        try:  # the work picker's own catalog: each work-mode model with its real effort levels
            async with make_client(signed | {"accept": "*/*", "referer": f"{base}/work"}, self._transport) as client:
                r = await client.get(join_url(base, "/backend-api/tpp/models/?supports_model_picker_upgrade_presets=true"))
            if r.status_code < 300:
                work = r.json() or {}
        except Exception:
            work = {}
        out = chatgpt_chat_models(resp.json() or {}, str((self.config.auth or {}).get("plan") or ""), work)
        if not out:
            raise ProviderError("ChatGPT listed no models for this account")
        learned = (self.config.extra or {}).get("windows") or {}  # sizes ChatGPT refused before: they stay smaller
        for m in out:
            if isinstance(learned.get(m.id), int) and 0 < learned[m.id] < m.context:
                m.context = learned[m.id]
        return out


class _AuthExpired(Exception):
    pass


def _distinct(calls: list[dict]) -> list[dict]:
    """One reply asking for the very same action twice (same name, same arguments) gets it once: the second
    was the model repeating itself, and running it again only doubles the work and the context."""
    seen: set[str] = set()
    out = []
    for c in calls:
        key = c["name"] + " " + json.dumps(c["input"], sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_PART_CHARS:
        return [text]
    return [text[i:i + MAX_PART_CHARS] for i in range(0, len(text), MAX_PART_CHARS)]


def _estimate(text: str) -> int:
    return max(0, round(len(text) / 4))


def _sent(req: ChatRequest) -> int:
    """About how many tokens went in: ChatGPT reports none, and counting only the reply showed "1 tokens"
    under a turn that had read a 47 KB file."""
    from afh.engine import chatgpt_context as chatctx

    try:
        return chatctx.load(*chatctx.size(req.messages, chatctx.overhead_text(req.system, req.tools)), chatctx.CHAT_WINDOW)
    except Exception:
        return 0


def chatgpt_chat_models(data: dict, plan: str = "", work: dict | None = None) -> list[ModelInfo]:
    """GET /backend-api/models (and the work picker's /backend-api/tpp/models) → the models to offer.

    1. The work-mode family (Plus and up): GPT-6.2 Astra, GPT-6.2 Sol, GPT-6.1 Terra, GPT-6 Luna… These are
       the real models, sent as their ``-wm`` slug with ``conversation_origin: "tpp"`` in a temporary chat,
       which does not count toward the plan's 5-hour or weekly usage (/wham/usage stayed at 0% through ~70
       Plus requests, 2026-12-02; shadowgate measured the same in October). Each one says "GPT-6" when
       asked: the work harness calls the whole family that; a made-up ``-wm`` slug says GPT-6.2 instead.
       Efforts come from the work catalog: Light (min), Standard, Extended. Extra High and Heavy are handed
       off to a background run that never answers in a temporary chat (tested live), so they are left out.
    2. ChatGPT's own chat picker (``versions``): GPT-6.2, GPT-6 and GPT-5.6 Sol with Instant / Medium / High.
    3. The alpha gates the account is let into (GPT-5.6 Sol).

    Plans without the work family or ``versions`` (Go on 2026-11-29): ChatGPT answers ANY slug there, even a
    made-up one, and echoes it in the reply's metadata, so a listed slug proves nothing. Those plans get
    their picker's categories (one model per category: "GPT-6 Instant", "GPT-6 Thinking mini") plus the
    alpha models, which answer as GPT-5.6 Sol and are the only ones there with Standard / Extended."""
    out = _work_models(data, work or {}, plan)
    items = [i for i in (data.get("models") or []) if isinstance(i, dict) and i.get("slug")]
    by_slug = {str(i["slug"]): i for i in items}
    chat = _picker_models(data, by_slug, plan)
    if out:  # beside the work family, the chat lane is labelled as such
        for m in chat:
            m.name = f"{m.name} (chat)"
    out += chat
    seen: set[str] = {s for m in out for s in _slugs_of(m)}
    if not chat:
        for cat in data.get("categories") or []:
            if not isinstance(cat, dict):
                continue
            slug = str(cat.get("default_model") or "")
            item = by_slug.get(slug)
            if not item or slug in seen or "hidden" in (item.get("tags") or []):
                continue
            seen.add(slug)
            title = str(item.get("title") or catalog.pretty_name(slug))
            lane = str(cat.get("human_category_name") or "").strip()
            name = title if not lane or lane.lower() in title.lower() else f"{title} {lane}"
            out.append(_plain_model(item, name, plan))
    alpha = {s for g in data.get("internal_groups") or [] if isinstance(g, dict) for s in g.get("model_ids") or []}
    for item in sorted(items, key=lambda i: str(i["slug"]), reverse=True):  # the newest gate first
        slug = str(item["slug"])
        if slug in seen or not item.get("thinking_efforts") or not (slug in alpha or "alpha" in slug):
            continue
        seen.add(slug)
        n = slug.rsplit("_", 1)[-1]
        out.append(_plain_model(item, f"GPT-5.6 Sol (alpha {n})" if n.isdigit() else "GPT-5.6 Sol (alpha)", plan))
    first = str(data.get("default_model_slug") or "")
    work_n = sum(1 for m in out if m.id.endswith("-wm"))
    return out[:work_n] + sorted(out[work_n:], key=lambda m: first not in _slugs_of(m))  # the account's default first


WORK_EFFORTS = ("min", "standard", "extended")  # xhigh / max never answer in a temporary chat


def _work_models(data: dict, work: dict, plan: str) -> list[ModelInfo]:
    """The work-mode family, newest first, from the work catalog (else the -wm rows of /models)."""
    rows = [i for i in (work.get("models") or []) if isinstance(i, dict) and str(i.get("slug") or "").endswith("-wm")]
    if not rows:
        rows = [i for i in (data.get("models") or []) if isinstance(i, dict) and i.get("slug")
                and (i.get("is_work_mode_model") or str(i["slug"]).endswith("-wm"))]
    out: list[ModelInfo] = []
    for item in rows:
        slug = str(item["slug"])
        if "hidden" in (item.get("tags") or []) or slug in {m.id for m in out}:
            continue
        listed = [str((e or {}).get("thinking_effort", e)) for e in (item.get("thinking_efforts") or []) if e]
        efforts = [e for e in WORK_EFFORTS if e in listed] or [e for e in listed if e in WORK_EFFORTS]
        out.append(ModelInfo(id=slug, name=str(item.get("title") or catalog.pretty_name(slug)),
                             context=window_for(slug, item.get("max_tokens") or 200_000, plan), output=32_000, tools=True,
                             reasoning=True, variants=efforts if len(efforts) > 1 else [], input=["text", "image"]))
    family = ("astra", "sol", "terra", "luna")

    def rank(m: ModelInfo):
        ver = re.match(r"gpt-(\d+)(?:\.(\d+))?", m.id)
        name = next((i for i, f in enumerate(family) if f in m.id), len(family))
        return (-(int(ver.group(1)) * 100 + int(ver.group(2) or 0)) if ver else 0, name)
    return sorted(out, key=rank)


def _slugs_of(m: ModelInfo) -> set[str]:
    return {resolve(m.id, v)[0] for v in (m.variants or [])} | {m.id}


def _picker_models(data: dict, by_slug: dict, plan: str) -> list[ModelInfo]:
    """One model per version of ChatGPT's picker, its presets as the effort levels (see ``resolve``)."""
    out: list[ModelInfo] = []
    for ver in data.get("versions") or []:
        if not isinstance(ver, dict) or ver.get("enabled") is False:
            continue
        presets = [p for p in ver.get("intelligence_presets") or [] if isinstance(p, dict)
                   and p.get("preset_type", "available") == "available" and str(p.get("model_slug") or "") in by_slug]
        if not presets:
            continue
        name = str(ver.get("display_text_for_intelligence") or ver.get("display_text") or "").strip()
        thinking = next((str(p["model_slug"]) for p in presets if p.get("thinking_effort")), "")
        base = thinking or str(presets[0]["model_slug"])
        variants: list[str] | None = []
        for p in presets:
            v = INSTANT if not p.get("thinking_effort") else str(p.get("title") or "").strip().lower()
            if v not in (INSTANT, *PRESET_EFFORTS):
                v = str(p["thinking_effort"])  # a level AFH has no name for: sent as ChatGPT lists it
            if resolve(base, v) != (str(p["model_slug"]), p.get("thinking_effort") or None) or v in variants:
                variants = None  # this version doesn't follow the usual shape: one model per slug instead
                break
            variants.append(v)
        if variants is None:
            for slug in dict.fromkeys(str(p["model_slug"]) for p in presets):
                if slug not in {m.id for m in out}:
                    item = by_slug[slug]
                    lane = "Thinking" if "thinking" in slug or item.get("thinking_efforts") else "Instant"
                    out.append(_plain_model(item, f"{name or item.get('title') or slug} {lane}".strip(), plan))
            continue
        item = by_slug[base]
        windows = [window_for(resolve(base, v)[0], (by_slug.get(resolve(base, v)[0]) or {}).get("max_tokens"), plan) for v in variants]
        out.append(ModelInfo(id=base, name=name or str(item.get("title") or catalog.pretty_name(base)), context=min(windows),
                             output=16_000, tools=True, reasoning=bool(thinking), variants=variants if len(variants) > 1 else [],
                             input=["text", "image"]))
    return out


def _plain_model(item: dict, name: str, plan: str = "") -> ModelInfo:
    efforts = [str((e or {}).get("thinking_effort", e)) for e in (item.get("thinking_efforts") or []) if e]
    efforts = [e for e in efforts if e and e != "None"]
    # The listed max_tokens is not what the model takes in this lane (see engine/chatgpt_context.py).
    return ModelInfo(id=str(item["slug"]), name=name, context=window_for(str(item["slug"]), item.get("max_tokens") or 32_000, plan), output=16_000,
                     tools=True, reasoning=bool(efforts) or item.get("reasoning_type") == "reasoning",
                     variants=efforts, input=["text", "image"])


def regrouped(model: str, listed: list[str]) -> tuple[str, str] | None:
    """(model, effort) for an id no longer listed, so a thread that used it carries on: a version's own
    instant slug → that version at Instant; a work-mode slug the account lost → its newest work model."""
    if not listed:
        return None
    if model.endswith("-instant") and model[: -len("-instant")] + "-thinking" in listed:
        return model[: -len("-instant")] + "-thinking", INSTANT
    if model.endswith("-wm"):  # a work-mode model this account no longer has: the newest one at Standard
        wm = [m for m in listed if m.endswith("-wm")]
        return (wm[0], "standard") if wm else (listed[0], "medium")
    return None
