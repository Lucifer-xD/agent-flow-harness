"""A live voice call with the agent from this computer's window.

The voice is ChatGPT's own speech-to-speech model, reached with the "ChatGPT (chat)" sign-in of this computer, the
way the phone app does it (app/lib/core/livevoice.dart). The window holds the WebRTC connection (its microphone goes
up, the voice comes down, a data channel carries the words); this module does the parts that need the sign-in:

- the call lives in a SAVED chat that is first told who to be (``peers.call_brief``), because the voice model
  ignores a system message and never answers in a temporary chat;
- the window's offer is posted to ``/realtime/wm`` and the answer goes back to it;
- a result of real work reaches the voice as a written message in that same chat (``tell``);
- the chat leaves the user's ChatGPT history when the call ends (``end``), and one a crash left behind leaves it
  on the next call.

Nothing here keeps a token: every request is signed by ``auth.prepare`` like any other request of that provider.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from typing import TYPE_CHECKING

import httpx

from afh import store
from afh.engine import auth
from afh.engine.providers.sse import NETWORK_ERRORS, decode_body, error_message, join_url, make_client

if TYPE_CHECKING:
    from afh.engine.core import Engine

LEFT = store.AFH_DIR / "live-calls.json"  # chats of calls that have not been hidden yet
_IN_CHAT = re.compile(r'"conversation_id":\s*"([0-9a-f-]{36})"')
_REPLY = re.compile(r'"message":\s*\{"id":\s*"([0-9a-f-]{36})",\s*"author":\s*\{"role":\s*"assistant"')
TIMEOUT = httpx.Timeout(connect=30.0, read=90.0, write=60.0, pool=30.0)

calls: dict[str, dict] = {}  # call id -> {chat, parent, provider, at}


class CallError(Exception):
    """Why a call could not be made, in words for the user. ``limit``: this account's voice time is used up."""

    def __init__(self, message: str, limit: bool = False):
        super().__init__(message)
        self.limit = limit


def provider(engine: "Engine"):
    """The signed-in "ChatGPT (chat)" of this computer, if there is one: the live voice goes through it."""
    for p in engine.providers.values():
        c = getattr(p, "config", None)
        if c is not None and c.kind == "chatgpt-web" and (c.auth or {}).get("type") == "chatgpt-web":
            return p
    return None


def _left() -> list[str]:
    try:
        got = json.loads(LEFT.read_text(encoding="utf-8"))
        return [str(x) for x in got if isinstance(x, str)] if isinstance(got, list) else []
    except (OSError, ValueError):
        return []


def _keep(ids: list[str]) -> None:
    try:
        if ids:
            LEFT.write_text(json.dumps(sorted(set(ids))), encoding="utf-8")
        elif LEFT.exists():
            LEFT.unlink()
    except OSError:
        pass


def _words(status: int, body: str, fallback: str) -> str:
    try:
        j = json.loads(body)
        d = j.get("detail") or j.get("error") or j.get("message") if isinstance(j, dict) else None
        m = (d.get("message") or d.get("code")) if isinstance(d, dict) else d
        if m and str(m).strip():
            return str(m)
    except ValueError:
        pass
    return error_message(body, status) if body.strip() else fallback


def _refused(status: int, body: str, fallback: str) -> CallError:
    limit = status == 429 or bool(re.search(r"limit|quota|exceed", body, re.I))
    if limit:
        return CallError(_words(status, body, "ChatGPT's live voice is used up on this account for now."), limit=True)
    return CallError(_words(status, body, fallback))


async def _signed(p, force: bool = False) -> tuple[str, dict]:
    try:
        return await auth.prepare(p.config, None, force=force)
    except Exception as exc:  # the sign-in is gone or cannot be refreshed
        raise CallError(str(exc) or "Sign in to ChatGPT (chat) again in Settings → Models & accounts.") from exc


async def say(p, text: str, chat: str | None = None, parent: str | None = None) -> dict:
    """One plain message into a SAVED ChatGPT chat (a new one without ``chat``), read to its end.
    Gives back the chat, the reply's id (what the next message hangs under) and nothing of the user's."""
    base, signed = await _signed(p)
    refreshed = False
    try:
        async with make_client(signed, getattr(p, "_transport", None), TIMEOUT) as client:
            while True:
                try:
                    need = await p._requirements(client, base)
                except Exception as exc:
                    if type(exc).__name__ == "_AuthExpired" and not refreshed:
                        refreshed = True
                        base, signed = await _signed(p, force=True)
                        client.headers.update(signed)
                        continue
                    if type(exc).__name__ == "_AuthExpired":
                        raise CallError("The ChatGPT session expired. Sign in to ChatGPT (chat) again in Settings → Models & accounts.") from exc
                    raise
                headers = {"accept": "text/event-stream", "content-type": "application/json",
                           "openai-sentinel-chat-requirements-token": need["token"]}
                if need["pow"]:
                    headers["openai-sentinel-proof-token"] = p.pow().conversation_proof(need["seed"], need["difficulty"])
                mid = str(uuid.uuid4())
                body = {
                    "action": "next", "conversation_mode": {"kind": "primary_assistant"},
                    "messages": [{"id": mid, "author": {"role": "user"}, "content": {"content_type": "text", "parts": [text]}}],
                    "parent_message_id": parent or str(uuid.uuid4()), "model": "auto",
                    "history_and_training_disabled": False,  # the voice never answers in a temporary chat
                    "websocket_request_id": str(uuid.uuid4()), "force_use_sse": True,
                }
                if chat:
                    body["conversation_id"] = chat
                async with client.stream("POST", join_url(base, "/backend-api/conversation"), json=body, headers=headers) as resp:
                    if resp.status_code == 401 and not refreshed:
                        await resp.aread()
                        refreshed = True
                        base, signed = await _signed(p, force=True)
                        client.headers.update(signed)
                        continue
                    if resp.status_code >= 300:
                        raise _refused(resp.status_code, decode_body(await resp.aread()), f"ChatGPT didn't take the message ({resp.status_code}).")
                    cid, last = chat or "", ""
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if not data or data == "[DONE]":
                            continue
                        m = _IN_CHAT.search(data)
                        if m:
                            cid = m.group(1)
                        for r in _REPLY.finditer(data):
                            last = r.group(1)
                if not cid or not last:
                    raise CallError("ChatGPT didn't answer. Try again.")
                return {"chat": cid, "last": last}
    except CallError:
        raise
    except NETWORK_ERRORS as exc:
        raise CallError("Couldn't reach ChatGPT. Check your connection.") from exc


async def hide(p, chat: str) -> None:
    """A chat a call opened leaves the user's ChatGPT history (hidden there, not erased here)."""
    base, signed = await _signed(p)
    async with make_client(signed, getattr(p, "_transport", None), TIMEOUT) as client:
        await client.patch(join_url(base, f"/backend-api/conversation/{chat}"), json={"is_visible": False},
                           headers={"accept": "*/*", "content-type": "application/json"})


async def tidy(p) -> None:
    """Chats an earlier call left behind (the app was closed in the middle) leave the history now."""
    left = _left()
    live = {c["chat"] for c in calls.values()}
    for cid in list(left):
        if cid in live:
            continue
        try:
            await hide(p, cid)
            left.remove(cid)
        except Exception:
            break
    _keep(left)


_voices: dict[str, tuple[list[str], float]] = {}


async def voices(p, language: str = "en") -> list[str]:
    """The voices this account's ChatGPT can speak with."""
    key = f"{p.config.id}#{p.config.account_id}#{language}"
    known = _voices.get(key)
    if known and time.time() - known[1] < 3600:
        return known[0]
    base, signed = await _signed(p)
    out: list[str] = []
    try:
        async with make_client(signed, getattr(p, "_transport", None), TIMEOUT) as client:
            r = await client.get(join_url(base, "/backend-api/settings/voices"), params={"voice_mode": "wingman", "spoken_language": language},
                                 headers={"accept": "*/*"})
            for v in (r.json() or {}).get("voices") or []:
                if isinstance(v, dict) and str(v.get("voice") or "").strip():
                    out.append(str(v["voice"]))
    except (ValueError, *NETWORK_ERRORS):
        return known[0] if known else []
    if out:
        _voices[key] = (out, time.time())
    return out


async def start(engine: "Engine", brief, offer: str, voice: str = "", locale: str = "en-US", timezone: str = "UTC",
                offset_min: int = 0, again: str = "", chat: str = "", parent: str = "") -> dict:
    """Opens a call: the chat is told who to be, then the window's offer is answered by ChatGPT's live voice.
    ``brief``: the words, or a function that gives them (asked for only when a new chat is needed).
    ``again``: a call that is on (its connection dropped, or another voice was picked): the same chat goes on from
    ``chat`` / ``parent``, so nothing said is lost and nothing is told twice.
    Gives ``{id, sdp, chat, parent, voice}``; raises ``CallError`` with the reason."""
    p = provider(engine)
    if p is None:
        raise CallError("The live voice needs ChatGPT (chat): sign in to it in Settings → Models & accounts.")
    old = calls.get(again) if again else None
    if old:
        if chat and chat != old["chat"]:
            _keep([x for x in _left() if x != old["chat"]] + [chat])
            old["chat"] = chat
        old["parent"] = parent or old["parent"]
        seed = {"chat": old["chat"], "last": old["parent"]}
    else:
        await tidy(p)
        seed = await say(p, await brief() if callable(brief) else brief)
        _keep(_left() + [seed["chat"]])
    if not voice:
        voice = next(iter(await voices(p, locale.split("-")[0])), "")
    sid = str(uuid.uuid4())
    session = json.dumps({
        "model_slug": "", "voice": voice, "voice_mode": "wingman", "voice_session_id": sid, "voice_status_request_id": sid,
        "language_code": "auto", "user_locale": locale, "backend_reasoning_effort": "instant",
        "conversation_mode": {"kind": "primary_assistant"}, "history_and_training_disabled": False, "chat_mode": "chat",
        "enable_message_streaming": True, "timezone": timezone, "timezone_offset_min": offset_min,
        "conversation_id": seed["chat"], "parent_message_id": seed["last"],
    })
    answer = ""
    try:
        for attempt in range(2):
            base, signed = await _signed(p, force=attempt > 0)
            async with make_client(signed, getattr(p, "_transport", None), TIMEOUT) as client:
                r = await client.post(base.rstrip("/") + "/realtime/wm", params={"dcid": "0"}, headers={"accept": "*/*"},
                                      files={"sdp": (None, offer), "session": (None, session)})
            if r.status_code != 401:
                break
        if r.status_code >= 300:
            raise _refused(r.status_code, decode_body(r.content), f"ChatGPT didn't open the live voice ({r.status_code}).")
        answer = r.text
    except CallError:
        calls.pop(again, None)
        await _drop(p, seed["chat"])
        raise
    except NETWORK_ERRORS as exc:
        calls.pop(again, None)
        await _drop(p, seed["chat"])
        raise CallError("Couldn't reach ChatGPT. Check your connection.") from exc
    cid = again if old else uuid.uuid4().hex[:12]
    calls[cid] = {"chat": seed["chat"], "parent": seed["last"], "provider": p.config.id, "at": time.time()}
    return {"id": cid, "sdp": answer, "chat": seed["chat"], "parent": seed["last"], "voice": voice}


async def _drop(p, chat: str) -> None:
    try:
        await hide(p, chat)
        _keep([x for x in _left() if x != chat])
    except Exception:
        pass


async def tell(engine: "Engine", cid: str, text: str, chat: str = "", parent: str = "") -> dict:
    """A written message into the call's chat (the result of work it handed over): the voice knows it from its next
    turn on. ``chat`` / ``parent``: where the window's data channel says the conversation is now."""
    call = calls.get(cid)
    p = provider(engine)
    if call is None or p is None:
        raise CallError("That call is over.")
    if chat and chat != call["chat"]:
        _keep([x for x in _left() if x != call["chat"]] + [chat])
        call["chat"] = chat
    got = await say(p, text, chat=call["chat"], parent=parent or call["parent"])
    call["parent"] = got["last"]
    return {"parent": got["last"]}


async def end(engine: "Engine", cid: str) -> None:
    """Hangs up this side: the call's chat leaves the ChatGPT history."""
    call = calls.pop(cid, None)
    p = provider(engine)
    if call is None or p is None:
        return
    await _drop(p, call["chat"])
