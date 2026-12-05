"""The Gemini normal-chat lane (gemini.google.com), in-harness, the way ChatGPT (chat) is (chatgpt_web.py).

The user's own Google sign-in from their browser (``auth.import_gemini_web``) → the page's request token →
``POST /_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate``, Google's length-prefixed stream.
Every request is a TEMPORARY chat (field 45) that carries the whole conversation, so nothing lands in the user's
Gemini history and no conversation state lives on Google's side.

Gemini's web app has no function calling either, so ``chatgpt_bridge`` teaches it the same ``<tool_call>`` text
protocol and this adapter turns the blocks into ordinary tool events. Its own tools are kept out of the work:
Gemini runs code in its own sandbox (``data_analysis_tool``) and makes images and other files on Google's side.
None of that reaches the user's machine, so such a step is stopped and Gemini is sent back to the harness, the way
ChatGPT is sent back from its container. Everything it does then runs through AFH (and Rafiq).

Request format and model discovery as in the open gemini_webapi client (MIT), checked live 2026-12-05.
"""

from __future__ import annotations

import difflib
import json
import re
import time
import uuid
from typing import Any, AsyncIterator

import httpx

from afh.engine import auth
from afh.engine.providers import chatgpt_bridge as bridge
from afh.engine.providers.sse import (
    NETWORK_ERRORS, ProviderError, decode_body, http_error, make_client, network_error, usage_event,
)
from afh.engine.types import ChatRequest, ModelInfo, ProviderConfig, ProviderEvent

GENERATE = "/_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate"
BATCH = "/_/BardChatUi/data/batchexecute"
MODEL_HEADER = "x-goog-ext-525001261-jspb"
USER_STATUS = "otAQ7b"  # the account's status and the models it is shown
BIG_REQUEST = httpx.Timeout(connect=60.0, read=300.0, write=180.0, pool=60.0)
FORM = "application/x-www-form-urlencoded;charset=utf-8"
MODELS_TTL = 30 * 60

MAX_NUDGES = 2
MAX_SANDBOX_STOPS = 2
SANDBOX_NUDGE = ("You just used {tool}, Gemini's own sandbox on Google's servers. It is NOT the user's machine: whatever "
                 "you ran, made or saved there is thrown away and never reaches the user, so that step was stopped. Do every "
                 "step through the harness instead: reply now with the <tool_call> block(s) for the next action (write files "
                 "with the write tool, run commands with the bash tool, read with the read tool). Never run code, make "
                 "images or files, or use any other built-in tool of your own here.")
GEMINI_RULES = ("You are running inside AFH's harness through the Gemini web app. Gemini's own tools are switched off for "
                "this work: no code execution or Python sandbox, no image, video or music generation, no canvas, no "
                "extensions and no Google Workspace apps of your own. Anything they produce stays on Google's servers and "
                "the user never gets it. Every action happens on the user's side, through <tool_call> blocks only. Write "
                "each block as plain text exactly as shown (no code fence around it, no escaping inside the tags).")

# Errors the stream reports (part[5][2][0][1][0]).
ERRORS = {
    1037: (429, "Gemini's usage limit for this model is reached on this account (quota). Pick another Gemini model, or wait until it resets."),
    1050: (400, "Gemini says the model doesn't match this conversation. Start the reply again."),
    1052: (400, "Gemini refused the model choice (the web app changed). Pick another Gemini model, or update AFH."),
    1060: (403, "Google blocked requests from this network for now (IP flagged). Wait a while, or try another network."),
    1013: (503, "Gemini had a temporary error (1013). Try again."),
}
_ARTIFACT = re.compile(r"https?://googleusercontent\.com/(?:\w+/)+\d+\n*")
_OWN_TOOL = re.compile(r"https?://googleusercontent\.com/(image_generation_content|video_gen|music_gen|code_execution|immersive_entry_chip|"
                       r"generated_\w+|\w*_content)/\d+")
_FLICKER = re.compile(r"\\+[`*_~].*$")


def clean(s: str, final: bool = False) -> str:
    """The reply text without Google's placeholder links, and (while it streams) without the half-typed end that
    Gemini rewrites a moment later (a closing code fence, an escaped markdown sign)."""
    s = _ARTIFACT.sub("", s or "")
    if final:
        return s
    return _FLICKER.sub("", s.removesuffix("\n```"))


def delta(new: str, sent: str) -> str:
    """What is new in the reply since ``sent``. Gemini sends the whole reply so far each time and now and then
    rewrites its last characters; the new part is what follows the last stretch both have in common."""
    if new.startswith(sent):
        return new[len(sent):]
    n = min(3000, len(sent), len(new))
    if n == 0:
        return new
    blocks = [b for b in difflib.SequenceMatcher(None, sent[-n:], new[-n:]).get_matching_blocks() if b.size]
    if blocks:
        return new[-n:][blocks[-1].b + blocks[-1].size:]
    return ""


def frames(text: str) -> tuple[list[Any], str]:
    """Complete frames of Google's ``rt=c`` stream (``<length>\\n<json>``, lengths in UTF-16 units) and what is left."""
    out: list[Any] = []
    buf = text
    if buf.startswith(")]}'"):
        buf = buf[4:]
    while True:
        stripped = buf.lstrip()
        m = re.match(r"(\d+)\n", stripped)
        if not m:
            return out, buf
        want = int(m.group(1))
        start = m.end() - 1  # the length counts the newline after the number
        units = i = 0
        body_from = start
        while units < want and body_from + i < len(stripped):
            units += 2 if ord(stripped[body_from + i]) > 0xFFFF else 1
            i += 1
        if units < want:
            return out, buf
        chunk = stripped[body_from:body_from + i]
        buf = stripped[body_from + i:]
        try:
            parsed = json.loads(chunk)
        except ValueError:
            continue
        out.extend(parsed if isinstance(parsed, list) else [parsed])


def nested(data: Any, path: list[int], default: Any = None) -> Any:
    cur = data
    for k in path:
        if isinstance(cur, list) and -len(cur) <= k < len(cur):
            cur = cur[k]
        else:
            return default
    return default if cur is None else cur


def capacity(tier: list, caps: list) -> tuple[int, int]:
    """(capacity, its field) the model header carries for the account's tier."""
    if 21 in tier:
        return 1, 13
    if 22 in tier:
        return 2, 13
    if 115 in caps:
        return 4, 12
    if 16 in tier or 106 in caps:
        return 3, 12
    return (2, 12) if 8 in tier or 19 in caps else (1, 12)


# Every Google account gives the same model its own id: the real name of each id seen, so a run that moves to another
# account keeps the model it was on (found there by name).
NAMES: dict[str, str] = {}


def display_name(m: dict) -> str:
    """ "Gemini 4 Neon (Deeper analysis)": the real model name, with what Gemini's menu calls it beside it."""
    name = m["name"] if m["name"].lower().startswith("gemini") else f"Gemini {m['name']}"
    return f"{name} ({m['label']})" if m.get("label") else name


def pick_model(models: list[dict], wanted: str) -> dict | None:
    """The account's model for ``wanted``: the same id, else the model with the same real name."""
    found = next((m for m in models if m["id"] == wanted), None)
    if found is None and NAMES.get(wanted):
        found = next((m for m in models if m["name"].lower() == NAMES[wanted].lower()), None)
    return found


def parse_models(body: str) -> tuple[list[dict], int | None]:
    """The models an account is shown, from the GET_USER_STATUS reply: [{id, name, description, number, cap, field}],
    and the account status (1000 = fine; 1016 = signed out; 1060 = not available where the user is)."""
    status = None
    for part in frames(body)[0]:
        if not isinstance(part, list) or len(part) < 3 or nested(part, [1]) != USER_STATUS:
            continue
        raw = nested(part, [2])
        try:
            data = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            continue
        if not isinstance(data, list):
            continue
        status = nested(data, [14]) if isinstance(nested(data, [14]), int) else status
        listed = nested(data, [15])
        if not isinstance(listed, list):
            continue
        tier = nested(data, [16], [])
        caps = nested(data, [17], [])
        cap, fld = capacity(tier if isinstance(tier, list) else [], caps if isinstance(caps, list) else [])
        out = []
        for m in listed:
            mid = nested(m, [0])
            if not isinstance(mid, str) or not mid:
                continue
            # [19] (also [12]) is the model's real name ("4 Neon", "Auto"); [11] is what Gemini's menu says it is for
            # ("Deeper analysis", "Code and complex work"); [1]/[10] a short form ("Neon")
            real = str(nested(m, [19], "") or nested(m, [12], "") or nested(m, [1], "") or mid)
            label = str(nested(m, [11], "") or "")
            number = nested(m, [17])
            number = number if isinstance(number, int) else (nested(m, [9]) if isinstance(nested(m, [9]), int) else 1)
            NAMES[mid] = real
            out.append({"id": mid, "name": real, "label": label if label.lower() != real.lower() else "",
                        "number": number, "cap": cap, "field": fld})
        return out, status
    return [], status


def model_header(m: dict, extended: bool, session: str) -> str:
    tail = f"null,{m['cap']}" if m.get("field") == 13 else str(m.get("cap", 1))
    head = json.loads(f'[1,null,null,null,"{m["id"]}",null,null,0,[4,5,6,8],null,null,{tail},null,null,{m.get("number", 1)}]')
    return json.dumps([*head, 2 if extended else 1, session], separators=(",", ":"))


def build_inner(prompt: str, lang: str, number: int, extended: bool, turn_id: str) -> list:
    inner: list[Any] = [None] * 81
    inner[0] = [prompt, 0, None, None, None, None, 0]
    inner[1] = [lang or "en"]
    inner[2] = ["", "", "", None, None, None, None, None, None, ""]
    inner[6] = [1]
    inner[7] = 1  # streaming
    inner[10] = 1
    inner[11] = 0
    inner[17] = [[0]]
    inner[18] = 0
    inner[27] = 1
    inner[30] = [4]
    inner[41] = [1]
    inner[45] = 1  # temporary chat: nothing is kept in the user's Gemini history
    inner[53] = 0
    inner[59] = turn_id
    inner[61] = []
    inner[68] = 1
    inner[79] = number
    inner[80] = 2 if extended else 1
    return inner


def extended_of(variant: str | None) -> bool:
    return (variant or "").strip().lower() in ("extended", "high", "xhigh", "max", "thinking")


class GeminiWebProvider:
    def __init__(self, config: ProviderConfig, transport: httpx.AsyncBaseTransport | None = None):
        from afh.engine.dns_fallback import install as dns_fallback

        dns_fallback()  # some routers don't answer for gemini.google.com (see dns_fallback.py)
        self.config = config
        self._transport = transport
        self._session = str(uuid.uuid4()).upper()
        self._reqid = int(time.time()) % 10000 * 100 + 10000
        self._models: list[dict] = []
        self._models_at = 0.0

    # ---- the prompt ----

    def prompt(self, req: ChatRequest) -> str:
        """One message, as the web app takes it: the instructions, the harness protocol, the conversation so far
        word for word, and the newest message last."""
        turns = bridge.transform_history(req.messages)
        names = [t.name for t in req.tools]
        if req.tools:
            turns = bridge.remind(turns, names)
        parts = []
        if req.system:
            parts.append("# Instructions\n\n" + req.system)
        if req.tools:
            preamble = bridge.tool_preamble(req.tools, "auto").replace("native ChatGPT tool", "native Gemini tool")
            parts.append(preamble + "\n\n" + GEMINI_RULES)
        last = turns[-1] if turns and turns[-1]["role"] == "user" else None
        earlier = turns[:-1] if last else turns
        if earlier:
            roles = {"critic": "system"}
            parts.append("# Conversation so far (oldest first, word for word)\n\n" + "\n\n".join(
                f"[{roles.get(t['role'], t['role'])}]\n{t['text']}" for t in earlier))
        if last:
            note = "\n\n[An image was attached here; this lane can't send images yet.]" if last.get("images") else ""
            parts.append(("# The newest message (reply to it now, as the assistant)\n\n" if earlier or parts else "") + last["text"] + note)
        return "\n\n---\n\n".join(parts)

    # ---- models ----

    async def _account_models(self, client: httpx.AsyncClient, base: str = "") -> list[dict]:
        if self._models and time.time() - self._models_at < MODELS_TTL:
            return self._models
        a = self.config.auth or {}
        self._reqid += 100000
        params = {"rpcids": USER_STATUS, "hl": a.get("lang") or "en", "_reqid": str(self._reqid), "rt": "c",
                  "source-path": auth.gemini_path(a.get("authuser")) + "/app"}
        if a.get("bl"):
            params["bl"] = a["bl"]
        if a.get("fsid"):
            params["f.sid"] = a["fsid"]
        head = json.dumps([1, None, None, None, None, None, None, None, [4, 5, 6, 8], None, None, None, None, None, None, None, self._session],
                          separators=(",", ":"))
        data = {"at": a.get("access", ""), "f.req": json.dumps([[[USER_STATUS, "[]", None, "generic"]]], separators=(",", ":"))}
        resp = await client.post((base or auth.GEMINI_WEB_BASE) + BATCH, params=params, data=data,
                                 headers={"content-type": FORM, MODEL_HEADER: head, "x-goog-ext-73010989-jspb": "[0]"})
        if resp.status_code != 200:
            raise ProviderError(f"Gemini didn't list its models ({resp.status_code})", resp.status_code, decode_body(resp.content)[:2000])
        found, status = parse_models(decode_body(resp.content))
        if status == 1016:
            raise ProviderError("Gemini says this Google account is signed out. Connect Gemini (web) again in Settings → Models.", 401)
        if status == 1060:
            raise ProviderError("Gemini isn't available for this account where you are.", 403)
        if found:
            self._models, self._models_at = found, time.time()
        return found

    async def list_models(self) -> list[ModelInfo]:
        base, signed = await auth.prepare(self.config)
        async with make_client(signed, self._transport) as client:
            try:
                found = await self._account_models(client, base)
            except NETWORK_ERRORS as exc:
                raise ProviderError(network_error(exc, base)["message"]) from exc
        if not found:
            raise ProviderError("Gemini listed no models for this account")
        return [ModelInfo(id=m["id"], name=display_name(m),
                          context=200_000, output=32_000, tools=True, reasoning=True, variants=["standard", "extended"],
                          input=["text"]) for m in found]

    # ---- one reply ----

    async def stream(self, req: ChatRequest) -> AsyncIterator[ProviderEvent]:
        try:
            base, signed = await auth.prepare(self.config, req)
        except Exception as exc:
            yield {"type": "error", "message": str(exc), "status": 401, "kind": "auth", "response": ""}
            return
        extended = extended_of(req.variant)
        prompt = self.prompt(req)
        follow: list[tuple[str, str]] = []  # (what it said, what it was told) after a stall or a sandbox step
        nudges = stops = 0
        refreshed = False
        async with make_client(signed, self._transport, BIG_REQUEST) as client:
            try:
                models = await self._account_models(client, base)
            except ProviderError as exc:
                if exc.status in (401, 403) or refreshed:
                    yield {"type": "error", "message": exc.message, "status": exc.status or 502, "kind": "auth" if exc.status == 401 else "upstream", "response": ""}
                    return
                models = []
            except NETWORK_ERRORS as exc:
                yield network_error(exc, base)
                return
            model = pick_model(models, req.model) or {"id": req.model, "number": 1, "cap": 1, "field": 12}
            while True:
                text = prompt
                for said, told in follow:
                    text += f"\n\n---\n\n[assistant]\n{said}\n\n[user]\n{told}"
                splitter = bridge.ToolCallSplitter()
                sandbox = ""
                err: dict | None = None
                shown = ""
                sent_thought = ""
                completed = False
                a = self.config.auth or {}
                turn_id = str(uuid.uuid4()).upper()
                self._reqid += 100000
                params = {"hl": a.get("lang") or "en", "_reqid": str(self._reqid), "rt": "c"}
                if a.get("bl"):
                    params["bl"] = a["bl"]
                if a.get("fsid"):
                    params["f.sid"] = a["fsid"]
                headers = {"content-type": FORM, MODEL_HEADER: model_header(model, extended, self._session),
                           "x-goog-ext-73010989-jspb": "[0]", "x-goog-ext-73010990-jspb": "[0,0,0]",
                           "x-goog-ext-525005358-jspb": f'["{turn_id}",1]'}
                inner = build_inner(text, a.get("lang") or "en", int(model.get("number") or 1), extended, turn_id)
                form = {"at": a.get("access", ""), "f.req": json.dumps([None, json.dumps(inner, ensure_ascii=False)], ensure_ascii=False)}
                try:
                    async with client.stream("POST", base + GENERATE, params=params, data=form, headers=headers) as resp:
                        if resp.status_code in (400, 401) and not refreshed:
                            await resp.aread()
                            refreshed = True
                            try:
                                base, signed = await auth.prepare(self.config, req, force=True)
                            except Exception as exc:
                                yield {"type": "error", "message": str(exc), "status": 401, "kind": "auth", "response": ""}
                                return
                            client.headers.update(signed)
                            continue
                        if resp.status_code != 200:
                            yield http_error(resp.status_code, decode_body(await resp.aread()), resp.headers)
                            return
                        buf = ""
                        async for piece in resp.aiter_text():
                            buf += piece
                            parts, buf = frames(buf)
                            for ev in self._read(parts):
                                if "error" in ev:
                                    err = ev["error"]
                                    break
                                if "sandbox" in ev:
                                    if req.tools and stops < MAX_SANDBOX_STOPS:
                                        sandbox = ev["sandbox"]
                                        break
                                    continue
                                if "thought" in ev:
                                    d = delta(ev["thought"], sent_thought)
                                    sent_thought = ev["thought"]
                                    if d:
                                        yield {"type": "reasoning.delta", "text": d}
                                if "text" in ev:
                                    full = clean(ev["text"], ev.get("done", False))
                                    d = delta(full, shown)
                                    shown = full if full.startswith(shown) else shown + d
                                    safe = splitter.push(d) if d else ""
                                    if safe:
                                        yield {"type": "text.delta", "text": safe}
                                    completed = completed or ev.get("done", False)
                            if err or sandbox:
                                break
                except NETWORK_ERRORS as exc:
                    if not shown:
                        yield network_error(exc, base)
                        return
                    err = {"status": None, "message": str(exc), "cut": True}
                full, calls, unsent = splitter.finish()
                calls = _distinct(calls)
                if err and not err.get("cut") and not calls:
                    yield {"type": "error", "message": err["message"], "status": err["status"], "kind": "http" if err["status"] == 429 else "upstream",
                           "response": json.dumps(err)[:2000]}
                    return
                if calls:
                    if unsent:
                        yield {"type": "text.delta", "text": unsent}
                    for c in calls:
                        yield {"type": "tool.start", "id": c["id"], "name": c["name"]}
                        if c["raw"]:
                            yield {"type": "tool.delta", "id": c["id"], "text": c["raw"]}
                        yield {"type": "tool.end", "id": c["id"], "name": c["name"], "input": c["input"], "raw": c["raw"]}
                    yield usage_event(input=_estimate(text), output=_estimate(full))
                    yield {"type": "finish", "reason": "tool_calls"}
                    return
                if sandbox:  # in its own sandbox with no AFH call: send it back to the harness
                    stops += 1
                    follow.append((full or "(used its own tool)", SANDBOX_NUDGE.format(tool=sandbox)))
                    continue
                if req.tools and nudges < MAX_NUDGES and (not full.strip() or bridge.looks_like_unfulfilled_intent(full)):
                    nudges += 1
                    follow.append((full, bridge.NUDGE_EMPTY_MESSAGE if not full.strip() else bridge.NUDGE_MESSAGE))
                    continue
                if unsent:
                    yield {"type": "text.delta", "text": unsent}
                yield usage_event(input=_estimate(text), output=_estimate(full))
                yield {"type": "finish", "reason": "cut" if err or not completed else "stop"}
                return

    def _read(self, parts: list[Any]):
        """Stream frames → {"error"} / {"sandbox": tool} / {"text", "thought", "done"} events (whole text so far)."""
        for part in parts:
            if not isinstance(part, list):
                continue
            code = nested(part, [5, 2, 0, 1, 0])
            if code:
                status, message = ERRORS.get(code, (502, f"Gemini answered with error {code}. Try again in a moment."))
                yield {"error": {"status": status, "message": message, "code": code}}
                return
            raw = nested(part, [2])
            if not isinstance(raw, str) or not raw:
                continue
            try:
                body = json.loads(raw)
            except ValueError:
                continue
            tool = nested(body, [6, 1, 0])
            if isinstance(tool, str) and tool and "search" not in tool.lower():  # a web search only reads: it may
                yield {"sandbox": tool}
                return
            for cand in nested(body, [4], []) or []:
                if not nested(cand, [0]):
                    continue
                text = nested(cand, [1, 0], "") or ""
                if re.match(r"^https?://googleusercontent\.com/card_content/\d+", text):
                    text = nested(cand, [22, 0]) or text
                own = _OWN_TOOL.search(text)
                if own and "card_content" not in own.group(0):
                    yield {"sandbox": own.group(1).replace("_", " ")}
                    return
                ev: dict = {"text": text, "done": nested(cand, [8, 0]) == 2}
                thought = nested(cand, [37, 0, 0])
                if isinstance(thought, str) and thought:
                    ev["thought"] = thought
                yield ev
                break  # the first candidate is the reply


def _distinct(calls: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out = []
    for c in calls:
        key = c["name"] + " " + json.dumps(c["input"], sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def _estimate(text: str) -> int:
    return max(0, round(len(text) / 4))
