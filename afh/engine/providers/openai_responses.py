"""OpenAI Responses API adapter (``POST /responses``): ChatGPT sign-in (the Codex backend) and
providers that only speak Responses.

Requests are stateless (``store: false``): the whole history is sent as input items each turn.
Reasoning arrives as summary text; tool calls as ``function_call`` output items whose arguments
stream in ``response.function_call_arguments.delta`` events.

The model's reasoning goes back too. With ``store: false`` the server keeps nothing between requests,
so the only way GPT-5.x keeps its train of thought from one step to the next is the encrypted reasoning
item it hands over (``include: ["reasoning.encrypted_content"]``), sent back in place, without its id
(nothing is stored under it). Without it every step starts thinking from zero, which is how a model
ends up writing the same opening again and reading the same files again. Only the model and account
that wrote it can read it; when the server refuses it anyway, the request goes again without it.

Knobs read from ``config.extra``: ``effort_map`` (rename variants), ``body`` (extra fields).
"""

from __future__ import annotations

import json
import re
from typing import AsyncIterator

import httpx

from afh.engine import auth, usage
from afh.engine.providers import catalog
from afh.engine.providers.sse import (
    NETWORK_ERRORS, ProviderError, decode_body, error_message, http_error, image_data, iter_json, join_url,
    make_client, network_error, parse_tool_input, stream_error, usage_event,
)
from afh.engine.types import ChatMessage, ChatRequest, ModelInfo, ProviderConfig, ProviderEvent

UNREADABLE = re.compile(r"encrypted|reasoning", re.I)  # a 400 about reasoning sent back: send the step without it


class OpenAIResponsesProvider:
    def __init__(self, config: ProviderConfig, transport: httpx.AsyncBaseTransport | None = None):
        self.config = config
        self._transport = transport

    @property
    def chatgpt(self) -> bool:
        return (self.config.auth or {}).get("type") == "chatgpt"

    @property
    def plan(self) -> bool:
        """OpenAI's official plan sharing (auth.py, chatgpt-plan): the public Responses API with the plan paying."""
        return (self.config.auth or {}).get("type") == "chatgpt-plan"

    def headers(self) -> dict[str, str]:
        h = {"content-type": "application/json", "accept": "text/event-stream"}
        if self.config.api_key and not (self.chatgpt or self.plan):
            h["authorization"] = f"Bearer {self.config.api_key}"
        h.update(self.config.headers)
        return h

    def build_body(self, req: ChatRequest, replay: bool = True) -> dict:
        extra = self.config.extra
        # A reasoning model reasons whether or not an effort was picked (the server's default then), so its reasoning is
        # always asked for and sent back; only the effort itself depends on the pick.
        thinks = bool(req.reasoning)
        body: dict = {"model": req.model, "instructions": req.system or "", "input": self.translate_messages(req, reasoning=replay and thinks),
                      "stream": True, "store": False}
        if req.tools:
            body["tools"] = [{"type": "function", "name": t.name, "description": t.description, "parameters": t.parameters, "strict": False} for t in req.tools]
            body["tool_choice"] = "auto"
            body["parallel_tool_calls"] = True
        if thinks:
            body["reasoning"] = {"summary": "auto"}
            if req.variant:
                body["reasoning"]["effort"] = req.variant if (self.chatgpt or self.plan) else extra.get("effort_map", {}).get(req.variant, req.variant)  # ChatGPT lists its own levels
            body["include"] = ["reasoning.encrypted_content"]
        if not (self.chatgpt or self.plan):  # the Codex backend and plan sharing reject both
            if req.max_tokens:
                body["max_output_tokens"] = req.max_tokens
            if req.temperature is not None and not req.variant:
                body["temperature"] = req.temperature
        body.update(extra.get("body", {}))
        return body

    def _reasoning_of(self, m: ChatMessage, model: str) -> list[tuple[int, dict]]:
        """The reasoning items this model wrote for message `m`, as they go back: without the id."""
        out = []
        for r in m.items:
            it = r.get("item") if isinstance(r, dict) else None
            if (isinstance(it, dict) and it.get("type") == "reasoning" and it.get("encrypted_content") and r.get("provider") == self.config.id
                    and r.get("model") == model and (r.get("account") or "") == (self.config.account_id or "")):
                out.append((int(r.get("at") or 0), {"type": "reasoning", "summary": it.get("summary") or [], "encrypted_content": it["encrypted_content"]}))
        return out

    def translate_messages(self, req: ChatRequest, reasoning: bool = False) -> list[dict]:
        out: list[dict] = []
        for m in req.messages:
            if m.role == "system" and self.plan:  # plan sharing rejects system-role items mid-chat
                out.append({"role": "user", "content": [{"type": "input_text", "text": f"[Note from AFH, not the user] {m.text}"}]})
            elif m.role == "system":
                out.append({"role": "developer", "content": [{"type": "input_text", "text": m.text}]})
            elif m.role == "user":
                parts: list[dict] = [{"type": "input_text", "text": m.text}] if m.text else []
                for img in m.images:
                    data = image_data(img)
                    if data:
                        parts.append({"type": "input_image", "image_url": f"data:{data[0]};base64,{data[1]}"})
                out.append({"role": "user", "content": parts or [{"type": "input_text", "text": ""}]})
            elif m.role == "assistant":
                # Each reasoning item goes back where it was: before the message, or before the call it led to
                # (`at` = calls before it). One that came after the last call led to nothing and is left out.
                thoughts = self._reasoning_of(m, req.model) if reasoning else []
                if m.text or m.tool_calls:
                    out.extend(r for at, r in thoughts if at == 0)
                if m.text:
                    out.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": m.text}]})
                for k, c in enumerate(m.tool_calls):
                    if k:
                        out.extend(r for at, r in thoughts if at == k)
                    out.append({"type": "function_call", "call_id": c.id, "name": c.name, "arguments": json.dumps(c.input, ensure_ascii=False)})
            elif m.role == "tool":
                out.append({"type": "function_call_output", "call_id": m.tool_call_id, "output": m.text})
        return out

    async def stream(self, req: ChatRequest) -> AsyncIterator[ProviderEvent]:
        try:
            base, signed = await auth.prepare(self.config, req)
        except Exception as exc:
            yield {"type": "error", "message": str(exc), "status": 401, "kind": "auth", "response": ""}
            return
        url = join_url(base, "/responses")
        body = self.build_body(req)
        replayed = any(i.get("type") == "reasoning" for i in body["input"])
        refreshed = False
        async with make_client(self.headers() | signed, self._transport) as client:
            while True:
                try:
                    async with client.stream("POST", url, json=body) as resp:
                        usage.observe(usage.key(self.config), resp.headers)
                        if resp.status_code == 401 and not refreshed and auth.signed_in(self.config):
                            refreshed = True
                            await resp.aread()  # a revoked token: refresh once and retry
                            try:
                                base, signed = await auth.prepare(self.config, req, force=True)
                            except Exception as exc:
                                yield {"type": "error", "message": str(exc), "status": 401, "kind": "auth", "response": ""}
                                return
                            client.headers.update(signed)
                            continue
                        if resp.status_code >= 300:
                            text = decode_body(await resp.aread())
                            if replayed and resp.status_code == 400 and UNREADABLE.search(text):
                                # reasoning this server can't read (another account wrote it, say): the step goes on without it
                                replayed = False
                                body = self.build_body(req, replay=False)
                                continue
                            yield http_error(resp.status_code, text, resp.headers)
                            return
                        async for ev in self._parse(resp):
                            yield ev
                        return
                except NETWORK_ERRORS as exc:
                    yield network_error(exc, url)
                    return

    async def _parse(self, resp: httpx.Response) -> AsyncIterator[ProviderEvent]:
        calls: dict[str, dict] = {}  # item id -> {call_id, name, raw, ended}
        summary_parts = 0
        last = ""  # what was streamed last: "reasoning", "text" or "tool"
        gap = False  # a new summary part began: a paragraph break before its first words
        finish = "cut"  # until the server says the reply is complete
        async for ev in iter_json(resp):
            t = ev.get("type") or ""
            if t in ("response.refusal.delta", "response.output_text.delta"):
                if ev.get("delta"):
                    last = "text"
                    yield {"type": "text.delta", "text": ev["delta"]}
            elif t in ("response.reasoning_summary_text.delta", "response.reasoning_text.delta"):
                if ev.get("delta"):
                    # The break goes with the words, never on its own: alone, after the answer had begun, it opened
                    # an empty thinking block ("Thought for 0.0s").
                    yield {"type": "reasoning.delta", "text": ("\n\n" if gap else "") + ev["delta"]}
                    last, gap = "reasoning", False
            elif t == "response.reasoning_summary_part.added":
                summary_parts += 1
                gap = summary_parts > 1 and last == "reasoning"
            elif t == "response.output_item.added":
                item = ev.get("item") or {}
                if item.get("type") == "function_call":
                    last = "tool"
                    call = {"call_id": item.get("call_id") or item.get("id"), "name": item.get("name", ""), "raw": item.get("arguments") or "", "ended": False}
                    calls[item.get("id") or call["call_id"]] = call
                    yield {"type": "tool.start", "id": call["call_id"], "name": call["name"]}
                    if call["raw"]:
                        yield {"type": "tool.delta", "id": call["call_id"], "text": call["raw"]}
            elif t == "response.function_call_arguments.delta":
                call = calls.get(ev.get("item_id") or "")
                if call and ev.get("delta"):
                    call["raw"] += ev["delta"]
                    yield {"type": "tool.delta", "id": call["call_id"], "text": ev["delta"]}
            elif t == "response.output_item.done":
                item = ev.get("item") or {}
                if item.get("type") == "reasoning" and item.get("encrypted_content"):
                    yield {"type": "reasoning.item", "item": item}  # sent back next step (see the top of this file)
                    continue
                call = calls.get(item.get("id") or item.get("call_id") or "")
                if item.get("type") == "function_call" and call and not call["ended"]:
                    call["ended"] = True
                    raw = item.get("arguments") if isinstance(item.get("arguments"), str) else call["raw"]
                    yield {"type": "tool.end", "id": call["call_id"], "name": call["name"], "input": parse_tool_input(raw), "raw": raw}
            elif t in ("response.completed", "response.incomplete"):
                r = ev.get("response") or {}
                u = r.get("usage") or {}
                if u:
                    cached = (u.get("input_tokens_details") or {}).get("cached_tokens") or 0
                    yield usage_event(input=(u.get("input_tokens") or 0) - cached, output=u.get("output_tokens") or 0,
                                      reasoning=(u.get("output_tokens_details") or {}).get("reasoning_tokens") or 0, cache_read=cached)
                why = (r.get("incomplete_details") or {}).get("reason") if t == "response.incomplete" else ""
                finish = {"max_output_tokens": "length", "content_filter": "refusal"}.get(why or "", "stop")
                break
            elif t == "response.failed":
                yield stream_error((ev.get("response") or {}).get("error") or ev)
                return
            elif t == "error":
                yield stream_error(ev)
                return
        for call in calls.values():  # a stream that ended without output_item.done
            if not call["ended"]:
                call["ended"] = True
                yield {"type": "tool.end", "id": call["call_id"], "name": call["name"], "input": parse_tool_input(call["raw"]), "raw": call["raw"]}
        if calls and finish != "length":
            finish = "tool_calls"
        yield {"type": "finish", "reason": finish}

    async def list_models(self) -> list[ModelInfo]:
        if self.chatgpt:
            return await self._chatgpt_models()
        if self.plan:
            return await self._plan_models()
        if not self.config.fetch_models:
            return catalog.merge_static(self.config, [])
        base, signed = await auth.prepare(self.config)
        url = join_url(base, "/models")
        async with make_client(self.headers() | signed, self._transport) as client:
            try:
                resp = await client.get(url)
            except NETWORK_ERRORS as exc:
                raise ProviderError(network_error(exc, url)["message"]) from exc
        if resp.status_code >= 300:
            body = decode_body(resp.content)
            raise ProviderError(error_message(body, resp.status_code), resp.status_code, body[:2000])
        items = (resp.json() or {}).get("data") or []
        return catalog.merge_static(self.config, [catalog.guess_model(str(m["id"]), "openai") for m in items if isinstance(m, dict) and m.get("id")])

    async def _chatgpt_models(self) -> list[ModelInfo]:
        """The models this ChatGPT plan may use, from the Codex backend. It hides models whose
        ``minimal_client_version`` is above the version we report, so we report a current one."""
        base, signed = await auth.prepare(self.config)
        url = join_url(base, "/models")
        async with make_client(self.headers() | signed | {"accept": "application/json"}, self._transport) as client:
            try:
                resp = await client.get(url, params={"client_version": CODEX_CLIENT_VERSION})
            except NETWORK_ERRORS as exc:
                raise ProviderError(network_error(exc, url)["message"]) from exc
        if resp.status_code >= 300:
            body = decode_body(resp.content)
            raise ProviderError(error_message(body, resp.status_code), resp.status_code, body[:2000])
        out = [m for m in (chatgpt_model(item) for item in (resp.json() or {}).get("models") or []) if m]
        if not out:
            raise ProviderError("ChatGPT listed no models for this plan")
        return out  # ids typed in by hand under Edit are added on top by config.models_of


    async def _plan_models(self) -> list[ModelInfo]:
        """The models this account's plan may use, from the public /models with the plan's token: the ones marked
        to be listed, in OpenAI's order."""
        base, signed = await auth.prepare(self.config)
        url = join_url(base, "/models")
        async with make_client(self.headers() | signed | {"accept": "application/json"}, self._transport) as client:
            try:
                resp = await client.get(url)
            except NETWORK_ERRORS as exc:
                raise ProviderError(network_error(exc, url)["message"]) from exc
        if resp.status_code >= 300:
            body = decode_body(resp.content)
            raise ProviderError(error_message(body, resp.status_code), resp.status_code, body[:2000])
        data = resp.json() or {}
        items = data.get("data") or data.get("models") or []
        out = []
        for item in items:
            if not isinstance(item, dict) or (item.get("visibility") and item.get("visibility") != "list"):
                continue
            item = {"slug": item.get("slug") or item.get("id")} | {k: v for k, v in item.items() if k not in ("slug", "visibility")}
            m = chatgpt_model(item)
            if m:
                out.append(m)
        if not out:
            raise ProviderError("OpenAI listed no models for this ChatGPT plan")
        return out


CODEX_CLIENT_VERSION = "99.0.0"
_SKIP_EFFORTS = {"ultra"}  # "automatic task delegation" — a Codex app feature, not a plain effort level


def chatgpt_model(item: dict) -> ModelInfo | None:
    """One entry of the Codex ``/models`` list; ``None`` for hidden or unusable ones."""
    if not isinstance(item, dict) or not item.get("slug") or item.get("visibility") == "hide" or item.get("supported_in_api") is False:
        return None
    efforts = [str(lv.get("effort")) for lv in item.get("supported_reasoning_levels") or [] if isinstance(lv, dict) and lv.get("effort") and lv.get("effort") not in _SKIP_EFFORTS]
    inputs = [str(x) for x in item.get("input_modalities") or ["text", "image"]]
    return ModelInfo(id=str(item["slug"]), name=item.get("display_name") or catalog.pretty_name(item["slug"]),
                     context=int(item.get("context_window") or 272_000), output=128_000, tools=True,
                     reasoning=bool(efforts), variants=efforts, input=inputs if "text" in inputs else ["text", *inputs])
