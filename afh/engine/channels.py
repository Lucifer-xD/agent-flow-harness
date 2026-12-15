"""Channels: the personal agent reaches the user where they already are, with AFH closed.

The agent's conversation lives in AFH (the window, the phone app). A channel carries the same conversation to a
place the user's phone already rings for: a Telegram bot of their own. What the user writes to the bot goes into
the agent's one conversation like any message; what the agent says in answer, and anything it says on its own
(a routine came due, a trigger fired, the daily check-in), is sent there. A question it asks comes with buttons.
Replies to what the user typed in the AFH window stay in the window: the bot does not repeat them.

The bot is the user's: they make it with @BotFather and paste its token once. The token stays in
``~/.afh/channels.json`` on the computer the agent lives on, and is never shown again. Only the one chat that
opened the bot with the pairing link is talked to; anyone else who finds the bot is told it is private.

Nothing here goes through the AFH server: the agent's computer talks to Telegram itself.
"""

from __future__ import annotations

import asyncio
import html as htmllib
import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

from .types import event

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.channels")

TG = "https://api.telegram.org"
TOKEN = re.compile(r"\d{5,14}:[A-Za-z0-9_-]{30,60}")
POLL = 50  # seconds one long poll waits for the user to write
PIECE = 3900  # characters in one Telegram message
BUBBLES = 5  # messages one reply is sent as, at most
FILE_MOST = 12 * 1024 * 1024
SEND_MOST = 50 * 1024 * 1024  # what Telegram takes from a bot
MINE_KEEP = 60
ENDS = ("session.execution.succeeded", "session.execution.failed", "session.execution.interrupted")
# Telegram takes only some emoji as a reaction: the agent's own are mapped to the nearest one
REACTIONS = {"😂": "🤣", "❤️": "❤", "❤": "❤", "👍": "👍", "🔥": "🔥", "😮": "😱", "🙏": "🙏", "😢": "😢", "🤔": "🤔", "🎉": "🎉", "😍": "😍", "👏": "👏", "😁": "😁"}
TRANSPORT: Any = None  # tests put a mock transport here
_lock = threading.Lock()


class ChannelError(ValueError):
    """Something about a channel the user can fix, in words."""


def _file() -> Path:
    from .. import store

    return store.AFH_DIR / "channels.json"


def load() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, p)


def _tg() -> dict:
    t = load().get("telegram")
    return t if isinstance(t, dict) else {}


def _set(**fields: Any) -> dict:
    with _lock:
        data = load()
        t = {**(data.get("telegram") or {}), **fields}
        data["telegram"] = t
        _save(data)
    return t


def public() -> dict:
    """What the agent's page shows of its channels: never the token."""
    t = _tg()
    if not t.get("token"):
        return {"telegram": {"on": False}, "push": _push()}
    out = {"on": True, "bot": t.get("bot") or "", "name": t.get("name") or "", "paired": bool(t.get("chat")), "who": t.get("who") or ""}
    if not t.get("chat") and t.get("bot"):
        out["link"] = f"https://t.me/{t['bot']}?start={t.get('code') or ''}"
    if BOT.error:
        out["error"] = BOT.error
    return {"telegram": out, "push": _push()}


def _push() -> dict:
    from . import push

    return push.public()


# ---- Telegram ----------------------------------------------------------------------------------------


def to_html(text: str) -> str:
    """The agent's simple markdown as Telegram's HTML: bold, code, links. Everything else stays words."""
    out = htmllib.escape(text, quote=False)
    out = re.sub(r"```[a-zA-Z0-9_+-]*\n?(.*?)```", lambda m: "<pre>" + m.group(1).strip("\n") + "</pre>", out, flags=re.S)
    out = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<i>\1</i>", out)
    out = re.sub(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)", lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', out)
    return re.sub(r"^#{1,6}\s+(.+)$", r"<b>\1</b>", out, flags=re.M)


def pieces(text: str) -> list[str]:
    """One reply as the few messages it is sent as: a blank line starts a new one, as in the agent's own chat."""
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if "```" in text:  # a code block keeps its blank lines
        parts = [text.strip()]
    while len(parts) > BUBBLES:
        parts[-2:] = [parts[-2] + "\n\n" + parts[-1]]
    out: list[str] = []
    for p in parts:
        while len(p) > PIECE:
            cut = p.rfind("\n", 0, PIECE)
            cut = cut if cut > PIECE // 2 else PIECE
            out.append(p[:cut])
            p = p[cut:].lstrip("\n")
        if p:
            out.append(p)
    return out


class Telegram:
    """The user's own bot: one long poll for what they write, and the agent's words sent back."""

    def __init__(self) -> None:
        self.engine: "Engine | None" = None
        self.poller: asyncio.Task | None = None
        self.listener: asyncio.Task | None = None
        self.typer: asyncio.Task | None = None
        self.client: httpx.AsyncClient | None = None
        self.error = ""
        self.gate: asyncio.Lock | None = None  # made on the engine's loop (start)
        self.asks: dict[str, dict] = {}  # buttons under a question: short key -> the request it answers
        self.told: set[int] = set()  # strangers who were told the bot is private
        self.last_in = 0  # the user's newest message here: the agent's reaction goes on it

    # -- life --

    def start(self, engine: "Engine") -> None:
        self.engine = engine
        self.gate = asyncio.Lock()
        if not self.listener:
            self.listener = asyncio.create_task(self._listen())
        self.restart()

    def restart(self) -> None:
        if self.poller:
            self.poller.cancel()
            self.poller = None
        self.error = ""
        if self.engine and _tg().get("token"):
            self.poller = asyncio.create_task(self._poll())

    def stop(self) -> None:
        for task in (self.poller, self.listener, self.typer):
            if task:
                task.cancel()
        self.poller = self.listener = self.typer = None

    def _http(self) -> httpx.AsyncClient:
        if self.client is None or self.client.is_closed:
            self.client = httpx.AsyncClient(timeout=httpx.Timeout(POLL + 20, connect=15), transport=TRANSPORT)
        return self.client

    async def api(self, method: str, token: str = "", **params: Any) -> Any:
        token = token or _tg().get("token") or ""
        if not token:
            raise ChannelError("No Telegram bot is connected")
        try:
            r = await self._http().post(f"{TG}/bot{token}/{method}", json=params)
            data = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ChannelError(f"Telegram did not answer ({type(exc).__name__})") from None
        if not isinstance(data, dict) or not data.get("ok"):
            raise ChannelError(str((data or {}).get("description") or f"Telegram answered {r.status_code}")[:200])
        return data.get("result")

    # -- what the user writes --

    async def _poll(self) -> None:
        wait = 2
        while True:
            t = _tg()
            if not t.get("token"):
                return
            try:
                ups = await self.api("getUpdates", offset=int(t.get("offset") or 0), timeout=POLL, allowed_updates=["message", "callback_query"])
                self.error, wait = "", 2
            except ChannelError as exc:
                why = str(exc)
                if "Unauthorized" in why or "Not Found" in why:
                    self.error = "Telegram no longer takes this bot's token. Connect the bot again."
                    return
                self.error = "Another program is reading this bot's messages." if "Conflict" in why else why
                await asyncio.sleep(wait)
                wait = min(wait * 2, 60)
                continue
            for u in ups or []:
                _set(offset=int(u.get("update_id") or 0) + 1)
                try:
                    await self._update(u)
                except Exception as exc:  # noqa: BLE001 - one message's trouble does not stop the line
                    log.warning("telegram update: %s", exc)

    async def _update(self, u: dict) -> None:
        if u.get("callback_query"):
            return await self._pressed(u["callback_query"])
        m = u.get("message")
        if not isinstance(m, dict) or (m.get("chat") or {}).get("type") != "private":
            return
        from . import peers

        engine = self.engine
        chat = int(m["chat"]["id"])
        text = str(m.get("text") or m.get("caption") or "").strip()
        t = _tg()
        name = peers.profile()["name"]
        if chat != t.get("chat"):
            code = str(t.get("code") or "")
            if not t.get("chat") and code and text in (code, f"/start {code}"):
                # from now on: nothing the agent said before the bot was opened is sent late
                _set(chat=chat, who=str((m.get("from") or {}).get("first_name") or "")[:60], code="", after="", afterAt=int(time.time() * 1000))
                await self.say(f"✅ {name} is here.\n\nWrite to me any time, the way you do in AFH. I'll also reach you here when something comes up.", chat)
                engine.publish(event("agent.channel", None, channel="telegram", paired=True))
            elif chat not in self.told:
                self.told.add(chat)
                await self.say("This bot is someone's private agent." if t.get("chat") else
                               "This bot is not connected yet: open the link AFH shows on its page to connect it.", chat)
            return
        self.last_in = int(m.get("message_id") or 0)
        if text == "/start" or text.startswith("/start "):
            return await self.say(f"👋 {name} here. Write to me any time.", chat)
        if text == "/stop":
            peers.chat_stop(engine)
            return await self.say("Stopped.", chat)
        files, skipped = await self._files(m)
        if not text and not files:
            return await self.say(skipped or "Here I read text, photos and files.", chat)
        try:
            from . import push

            push.sent_from("telegram")  # answered there: the phones are not told a second time
            await peers.chat_send(engine, text, files=files)
        except Exception as exc:  # noqa: BLE001 - said to the user where they are
            return await self.say(f"That did not reach me: {exc}", chat)
        sid = peers.main_thread(engine, create=False)
        newest = next((x["id"] for x in reversed(engine.store.recent_messages(sid, 6)) if x.get("type") == "user"), "")
        _set(mine=[*(_tg().get("mine") or []), newest][-MINE_KEEP:])
        self._typing(chat)

    async def _files(self, m: dict) -> tuple[list[str], str]:
        """The photo or file that came with a message, saved with this computer's uploads."""
        from .. import store

        if m.get("voice") or m.get("audio") or m.get("video_note") or m.get("video"):
            return [], "I can't listen or watch here yet: write it to me, or send a photo or a file."
        item = (m.get("photo") or [None])[-1] if m.get("photo") else m.get("document")
        if not isinstance(item, dict):
            return [], ""
        if int(item.get("file_size") or 0) > FILE_MOST:
            return [], "That file is over 12 MB: too big to take here."
        t = _tg()
        try:
            info = await self.api("getFile", file_id=item["file_id"])
            r = await self._http().get(f"{TG}/file/bot{t['token']}/{info['file_path']}")
            r.raise_for_status()
        except (ChannelError, httpx.HTTPError, KeyError) as exc:
            log.warning("telegram file: %s", type(exc).__name__)
            return [], "I could not fetch that file from Telegram."
        name = str(item.get("file_name") or Path(str(info.get("file_path") or "photo.jpg")).name)
        name = re.sub(r"[^\w.\- ]+", "_", name).strip(" .")[:80] or "file"
        folder = store.AFH_DIR / "uploads"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}-{name}"
        path.write_bytes(r.content[:FILE_MOST])
        return [str(path)], ""

    async def _pressed(self, q: dict) -> None:
        """A button under one of the agent's questions."""
        from . import peers

        chat = int(((q.get("message") or {}).get("chat") or {}).get("id") or 0)
        if chat != _tg().get("chat"):
            return
        key, _, pick = str(q.get("data") or "").partition(":")
        ask = self.asks.get(key)
        try:
            await self.api("answerCallbackQuery", callback_query_id=q.get("id"))
        except ChannelError:
            pass
        if not ask or not pick.isdigit() or int(pick) >= len(ask["options"]):
            return
        label = ask["options"][int(pick)]
        self.asks.pop(key, None)
        try:
            if ask["kind"] == "question":
                waiting = ask["answers"]
                waiting[ask["index"]] = {"selected": [label]}
                if any(a is None for a in waiting):
                    return
                peers.chat_answer(self.engine, ask["rid"], {"decision": "once", "answers": waiting})
            else:
                peers.chat_answer(self.engine, ask["rid"], {"decision": "once" if int(pick) == 0 else "reject"})
        except KeyError:
            label = "(already answered)"
        try:
            await self.api("editMessageText", chat_id=chat, message_id=(q.get("message") or {}).get("message_id"),
                           text=f"{ask['text']}\n\n→ {label}")
        except ChannelError:
            pass
        self._typing(chat)

    # -- what the agent says --

    async def say(self, text: str, chat: int | None = None, buttons: list[list[dict]] | None = None) -> None:
        chat = chat or _tg().get("chat")
        if not chat or not text.strip():
            return
        parts = [text] if buttons else pieces(text)
        for i, part in enumerate(parts):
            extra = {"reply_markup": {"inline_keyboard": buttons}} if buttons and i == len(parts) - 1 else {}
            try:
                await self.api("sendMessage", chat_id=chat, text=to_html(part)[:4096], parse_mode="HTML", link_preview_options={"is_disabled": True}, **extra)
            except ChannelError:  # markup Telegram did not take: the words as they are
                await self.api("sendMessage", chat_id=chat, text=part[:4096], **extra)

    async def send_file(self, f: dict, chat: int | None = None) -> bool:
        """One file he sent the user: a song plays in Telegram's own player, a picture and a video show, the rest is a document."""
        t = _tg()
        chat, token = chat or t.get("chat"), t.get("token") or ""
        path, name, mime = Path(str(f.get("path") or "")), str(f.get("name") or "file"), str(f.get("mime") or "")
        if not chat or not token:
            return False
        try:
            size = path.stat().st_size
        except OSError:
            return False
        if size > SEND_MOST:
            await self.say(f"📎 {name}: {size // 1048576} MB. Telegram takes up to 50 MB from a bot, so open it in AFH.", chat)
            return False
        kind = path.suffix.lower()
        how = "audio" if kind in (".mp3", ".m4a") else "video" if kind == ".mp4" else \
            "photo" if kind in (".png", ".jpg", ".jpeg", ".webp") and size < 10_000_000 else "animation" if kind == ".gif" else "document"
        data = await asyncio.to_thread(path.read_bytes)
        for way in dict.fromkeys((how, "document")):  # what Telegram doesn't take one way goes as a plain file
            try:
                r = await self._http().post(f"{TG}/bot{token}/send{way.capitalize()}", data={"chat_id": str(chat), **({"caption": str(f["caption"])[:1000]} if f.get("caption") else {})},
                                            files={way: (name, data, mime or "application/octet-stream")}, timeout=httpx.Timeout(300, connect=15))
                got = r.json()
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("telegram file: %s", type(exc).__name__)
                return False
            if isinstance(got, dict) and got.get("ok"):
                return True
            log.info("telegram %s refused: %s", way, str((got or {}).get("description") or r.status_code)[:200])
        return False

    def _typing(self, chat: int) -> None:
        async def go() -> None:
            from . import peers

            for _ in range(240):  # twenty minutes at most
                sid = peers.main_thread(self.engine, create=False)
                if not sid or not self.engine.is_running(sid):
                    return
                try:
                    await self.api("sendChatAction", chat_id=chat, action="typing")
                except ChannelError:
                    return
                await asyncio.sleep(4.5)

        if self.typer and not self.typer.done():
            return
        self.typer = asyncio.create_task(go())

    async def _listen(self) -> None:
        """The agent's conversation moved: what it said goes out, and so does a question it waits on."""
        from . import peers

        q = self.engine.subscribe()
        try:
            while True:
                ev = await q.get()
                kind = ev.get("type")
                if kind not in ENDS and kind not in ("session.step.started", "permission.asked"):
                    continue
                t = _tg()
                if not t.get("token") or not t.get("chat"):
                    continue
                sid = peers.main_thread(self.engine, create=False)
                if not sid or (ev.get("data") or {}).get("sessionID") != sid:
                    continue
                try:
                    await self.flush(sid)
                    if kind == "permission.asked":
                        await self._ask(str(ev["data"].get("id") or ""))
                except Exception as exc:  # noqa: BLE001 - the line stays open
                    log.warning("telegram send: %s", exc)
        finally:
            self.engine.unsubscribe(q)

    async def flush(self, sid: str) -> int:
        """Send what the agent said since the last time, when the turn is one the user is not watching in AFH: one they
        started here, or one the agent started itself (a routine, a trigger, the check-in). Returns how many went out."""
        from . import peers, triggers

        from . import companion, initiative

        own = (peers.ROUTINE_MARK, triggers.MARK, peers.CHECKIN_MARK, companion.BRIEF_MARK, *initiative.MARKS)
        hush = companion.quiet_now()  # what it says on its own waits for the end of the user's quiet hours
        if self.gate is None:
            self.gate = asyncio.Lock()
        async with self.gate:
            t = _tg()
            msgs = self.engine.store.recent_messages(sid, 120)
            run = self.engine.runs.get(sid)
            live = (getattr(run, "msg", None) or {}).get("id") if run else None
            mine = set(t.get("mine") or [])
            start = next((i + 1 for i, m in enumerate(msgs) if m["id"] == t.get("after")), None)
            if start is None:  # nothing sent yet, or the cursor fell out of the window: what was written since then
                since = int(t.get("afterAt") or 0)
                start = next((i for i, m in enumerate(msgs) if (m.get("time") or {}).get("created", 0) >= since), len(msgs)) if since else len(msgs)
            ours, from_here = False, False
            for m in reversed(msgs[:start]):
                if m.get("type") == "user":
                    from_here = m["id"] in mine
                    ours = from_here or str(m.get("text") or "").startswith(own)
                    break
            sent, last = 0, None
            for m in msgs[start:]:
                if m["id"] == live:
                    break  # still being written
                before, last = last, m
                if m.get("type") == "user":
                    from_here = m["id"] in mine
                    ours = from_here or str(m.get("text") or "").startswith(own)
                    continue
                if m.get("type") != "assistant" or not ours:
                    continue
                if hush and not from_here:
                    last = before  # this one and what follows go out when the quiet hours end
                    break
                b = peers._bubble(m)
                if not b:
                    continue
                if b.get("react") and from_here and self.last_in and REACTIONS.get(b["react"]):
                    try:
                        await self.api("setMessageReaction", chat_id=t["chat"], message_id=self.last_in,
                                       reaction=[{"type": "emoji", "emoji": REACTIONS[b["react"]]}])
                    except ChannelError:
                        pass
                text = b["text"]
                if b.get("error"):
                    text = (text + "\n\n" if text else "") + "⚠️ " + b["error"]
                for app in b.get("apps") or []:
                    text += f"\n\n(Open AFH to connect {app.get('name') or 'that app'}.)"
                if text.strip():
                    await self.say(text)
                    sent += 1
                for f in b.get("files") or []:
                    sent += await self.send_file(f)
            if last is not None:
                _set(after=last["id"], afterAt=int((last.get("time") or {}).get("created") or 0) + 1)
            return sent

    async def _ask(self, rid: str) -> None:
        """What the agent waits on, with a button per choice."""
        req = self.engine.pending.get(rid)
        if not req:
            return
        meta = req.metadata or {}
        questions = meta.get("questions") if req.action == "question" else None
        if questions:
            answers: list = [None] * len(questions)
            for i, qn in enumerate(questions):
                options = [str(o.get("label") or "") for o in qn.get("options") or [] if isinstance(o, dict) and o.get("label")][:8]
                text = str(qn.get("question") or "")
                if not options:
                    await self.say(text)
                    continue
                key = secrets.token_hex(4)
                self.asks[key] = {"kind": "question", "rid": rid, "index": i, "options": options, "answers": answers, "text": text}
                await self.say(text, buttons=[[{"text": o[:60], "callback_data": f"{key}:{n}"}] for n, o in enumerate(options)])
            return
        key = secrets.token_hex(4)
        text = f"May I: {req.action}" + (f"\n{str(req.resources[0])[:300]}" if req.resources else "")
        self.asks[key] = {"kind": "ask", "rid": rid, "options": ["Allow", "No"], "text": text}
        await self.say(text, buttons=[[{"text": "Allow", "callback_data": f"{key}:0"}, {"text": "No", "callback_data": f"{key}:1"}]])


BOT = Telegram()


def start(engine: "Engine") -> None:
    from . import push

    BOT.start(engine)
    push.start(engine)


def stop() -> None:
    from . import push

    BOT.stop()
    push.stop()


async def connect(engine: "Engine", token: str) -> dict:
    """The user's bot, by its token from @BotFather: checked with Telegram, then kept and listened to."""
    token = "".join(str(token or "").split())
    if not TOKEN.fullmatch(token):
        raise ChannelError("That is not a bot token. In Telegram, @BotFather gives one that looks like 123456789:ABC...")
    try:
        me = await BOT.api("getMe", token=token)
    except ChannelError as exc:
        raise ChannelError("Telegram does not know this token. Copy it again from @BotFather." if "Unauthorized" in str(exc) or "Not Found" in str(exc) else str(exc)) from None
    try:
        await BOT.api("deleteWebhook", token=token)  # a bot that had a webhook cannot be listened to
    except ChannelError:
        pass
    with _lock:
        data = load()
        data["telegram"] = {"token": token, "bot": str(me.get("username") or ""), "name": str(me.get("first_name") or "")[:60],
                            "code": secrets.token_hex(4), "chat": None, "who": "", "offset": 0, "mine": []}
        _save(data)
    BOT.told.clear()
    if BOT.engine is None:
        BOT.engine = engine
    if BOT.gate is not None:  # listening is on: this backend does the background work
        BOT.restart()
    engine.publish(event("agent.channel", None, channel="telegram"))
    return public()


def disconnect(engine: "Engine") -> dict:
    with _lock:
        data = load()
        data.pop("telegram", None)
        _save(data)
    BOT.restart()
    BOT.asks.clear()
    engine.publish(event("agent.channel", None, channel="telegram"))
    return public()


async def change(engine: "Engine", body: dict) -> dict:
    """From the agent's page: connect its Telegram bot, send a test there, or take the bot away."""
    from . import peers

    action = str(body.get("action") or "")
    if action == "telegram":
        await connect(engine, str(body.get("token") or ""))
    elif action == "telegram-off":
        disconnect(engine)
    elif action == "telegram-test":
        if not _tg().get("chat"):
            raise ChannelError("Open the bot in Telegram with its link first")
        await BOT.say(f"👋 {peers.profile()['name']} here. This is where I reach you when AFH is closed.")
    elif action in ("push", "push-test"):
        from . import push

        try:
            await push.change(engine, body)
        except peers.PeerError as exc:
            raise ChannelError(str(exc)) from None
    else:
        raise ValueError("Unknown change")
    return peers.chat_view(engine)
