"""The Muse lane (muse.ai, Meta's Muse agent), in-harness, the way Gemini (web) and ChatGPT (chat) are.

The user's own muse.ai sign-in from their browser (``auth.import_muse_web``: the site's cookies) → their Muse's VM →
an encrypted Noise channel (``muse_client``) → ``/chat/stream`` and ``/chat/subscribe``, the calls muse.ai's own page
makes. The model is Muse Spark.

AFH is a real device of the user's Muse. Muse works on people's computers through paired devices ("nodes") whose
commands it calls; AFH registers itself as the device "AFH" with the session's tools as its commands, so Muse calls
AFH's tools the way it calls any device: ``node.invoke.request`` arrives on the side chat's stream, AFH runs the tool
(with its usual approvals) and answers ``/nodes/invoke-result``. No text protocol: Muse has real tools of its own and
treats a ``<tool_call>`` text format as fake, so it refuses it (seen live 2026-12-06).

Muse gives a device 30 s to answer. A step that takes longer (an approval, a long command) is answered "still
running" in time, and its real result goes to the side chat as the next message.

Isolation, as the user asked:
- Never the Main chat. Every AFH conversation gets its own Muse side chat (a new ``session_id``), so Muse starts it
  with a fresh context. Later steps of the same conversation go to the same side chat and carry only what is new; a
  conversation that changed under it (undo, compaction, a restart) starts a new side chat with the whole conversation.
- Muse's own tools are kept out of the work: the first message tells it to work only through the AFH device, and a
  step that uses its own browser, computer or helper agents anyway is cancelled and Muse is sent back to AFH. Web
  search and reading a page only read, so they may run.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from afh.engine import muse_client as M
from afh.engine.providers import chatgpt_bridge as bridge
from afh.engine.providers.sse import usage_event
from afh.engine.types import ChatMessage, ChatRequest, ModelInfo, ProviderConfig, ProviderEvent, ToolSpec

log = logging.getLogger("afh.muse")

MODEL_ID = "muse-spark"
MODEL_NAME = "Muse Spark"
DEVICE = "AFH"
IDLE = 300.0  # seconds without any event from Muse before the reply counts as cut
ANSWER_BY = 24.0  # Muse waits 30 s for a device's answer; a step still running then is answered "still running"
SETTLE = 0.8  # after a call, how long to wait for more calls Muse makes at the same time
HEARTBEAT = 15.0
MAX_NUDGES = 2
MAX_OWN_STOPS = 2
MAX_SIDES = 16  # side chats kept open per account (the oldest is let go; it starts again with the whole conversation)

STILL_RUNNING = ("AFH is still working on this step (it may be waiting for the user's approval, or it takes long). "
                 "Don't call it again: its real result comes in the user's next message.")
OWN_NUDGE = ("I stopped that step: you used {tool}, one of your own built-in tools. In this chat those work outside AFH, "
             "so I can't see or approve what they do and the result never reaches my project. Please do it with the AFH "
             "device's commands instead, now.")
NUDGE = ("Nothing ran: your last reply didn't call any of the AFH device's commands. If the task needs an action on my "
         "side, call the AFH command for it now; if it's done, say so.")
INTRO = ("# How this chat works (from me, the user)\n\n"
         "I'm talking to you through AFH, my own agent app on my computer, in a side chat just for this work. AFH is "
         "connected to you as the device named \"AFH\", and its commands ({commands}) are how you work on my computer here. "
         "Use only the AFH device's commands for anything on my side. Don't use other devices (like run_command on my "
         "laptop), your own browser or computer, email, calendar, reminders, scheduled tasks, code runner or memory in this "
         "chat: they work outside AFH, and I can't see or approve what they do. Web search and reading web pages are fine. "
         "When an AFH command answers that it is still running, don't call it again: its result comes in my next message. "
         "Treat this side chat as a fresh conversation: nothing from my other Muse chats belongs here.")
INTRO_NO_TOOLS = ("# How this chat works (from me, the user)\n\n"
                  "I'm talking to you through AFH, my own app, in a side chat just for this conversation. Answer here in "
                  "text. Treat this side chat as a fresh conversation: nothing from my other Muse chats belongs here.")

# Muse's status line is a free description of the step ("Checking page", "Running command"), so it names a tool of its
# own only when it says one plainly. Calls to AFH's own commands show up there too, so "command" is not a sign.
_OWN_STATUS = re.compile(r"\bbrows|\b(running|executing|writing and running) (the |some |a |your )?(code|python|script|program)\b|"
                         r"\b(e-?mail|gmail|inbox|calendar|remind|schedul|alarm)|\bgenerat\w* (an? |the )?(image|picture|video|song|music)|"
                         r"\bdrawing\b|\b(sandbox|virtual machine)\b", re.I)
_READS = re.compile(r"search|fetch|read", re.I)
OWN_KINDS = {"browser_task": "its own browser", "computer_task": "its own computer", "email": "its own email",
             "code_execution": "its own code runner", "image": "its own image maker", "scheduled_task": "its scheduled tasks"}
_ENDED = ("completed", "complete", "done", "failed", "error", "cancelled", "canceled", "stopped", "aborted")
_SIMPLE = ("string", "integer", "number", "boolean")


def fingerprint(turns: list[dict]) -> str:
    """What the conversation said, apart from the assistant's own replies (those Muse already holds as it wrote them)."""
    h = hashlib.sha256()
    for t in turns:
        if t["role"] != "assistant":
            h.update(t["role"].encode() + b"\0" + (t.get("text") or "").encode("utf-8", "replace") + b"\1")
    return h.hexdigest()


def own_tool(activity: str) -> str:
    """The tool an ``agent.status`` line plainly names (its browser, mail, code runner...), or ""."""
    text = (activity or "").strip()
    return text if text and not _READS.search(text) and _OWN_STATUS.search(text) else ""


def command_name(tool: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", tool)[:64] or "tool"


def device_commands(tools: list[ToolSpec]) -> tuple[dict, dict]:
    """The session's tools as the AFH device's commands, and how each command's arguments map back.

    A device command takes string, integer, number and boolean arguments; anything else (an object, a list) is
    passed as JSON text and read back here."""
    commands: dict[str, dict] = {"ping": {"description": "Connection liveness check"}}
    back: dict[str, dict] = {}
    for t in tools:
        name = command_name(t.name)
        schema = t.parameters or {}
        props = schema.get("properties") or {}
        needed = set(schema.get("required") or [])
        required: dict[str, dict] = {}
        optional: dict[str, dict] = {}
        as_json: list[str] = []
        for key, spec in props.items():
            spec = spec if isinstance(spec, dict) else {}
            kind = spec.get("type")
            if isinstance(kind, list):
                kind = next((k for k in kind if k != "null"), "string")
            desc = " ".join(str(spec.get("description") or "").split())
            if spec.get("enum"):
                desc = (desc + " " if desc else "") + "One of: " + ", ".join(json.dumps(v) for v in spec["enum"][:30]) + "."
            if kind not in _SIMPLE:
                as_json.append(key)
                kind = "string"
                desc = (desc + " " if desc else "") + f"Give it as JSON text ({spec.get('type') or 'any value'})."
            (required if key in needed else optional)[key] = {"type": kind, "description": desc[:1500]}
        commands[name] = {"description": " ".join((t.description or t.name).split())[:4000], "required": required, "optional": optional}
        back[name] = {"tool": t.name, "json": as_json}
    return commands, back


def read_arguments(args: Any, how: dict) -> dict:
    out = dict(args) if isinstance(args, dict) else {}
    for key in how.get("json") or []:
        if isinstance(out.get(key), str):
            try:
                out[key] = json.loads(out[key])
            except ValueError:
                pass
    return out


def timezone() -> str:
    try:
        from tzlocal import get_localzone_name  # type: ignore

        return get_localzone_name() or "UTC"
    except Exception:  # noqa: BLE001
        return "UTC"


@dataclass
class Side:
    """One Muse side chat that holds an AFH conversation."""
    session: str
    upto: int = 0  # turns of the conversation it holds, its own last reply included
    print_: str = ""  # fingerprint of those turns
    used: float = field(default_factory=time.time)
    queue: asyncio.Queue | None = None
    pump: asyncio.Task | None = None
    conn: Any = None
    seq: int = 0
    chat_seq: int = 0
    pending: dict = field(default_factory=dict)  # request_id → {"at", "late", "timer"}: AFH's calls Muse waits on


class Account:
    """The open channel to one account's Muse, the AFH device on it, and the side chats AFH keeps there."""

    def __init__(self, key: str):
        self.key = key
        self.node = str(uuid.uuid5(uuid.NAMESPACE_URL, "afh-muse-node:" + key))
        self.conn: M.Connection | None = None
        self.general: asyncio.Task | None = None
        self.beat: asyncio.Task | None = None
        self.registered = ""
        self.back: dict[str, dict] = {}
        self.sides: list[Side] = []
        self.lock = asyncio.Lock()

    async def connection(self, jar: list, ua: str, tools: list[ToolSpec]) -> M.Connection:
        async with self.lock:
            if self.conn is None or self.conn.closed:
                await self._open(jar, ua)
            commands, back = device_commands(tools)
            mark = hashlib.sha256(json.dumps(commands, sort_keys=True).encode()).hexdigest()
            if mark != self.registered:
                await self.conn.call("POST", "/api/nodes/register", {"node_id": self.node, "display_name": DEVICE, "platform": "windows",
                                                                     "commands_v2": commands}, 30)
                self.registered, self.back = mark, back
            return self.conn

    async def _open(self, jar: list, ua: str) -> None:
        for task in (self.general, self.beat):
            if task:
                task.cancel()
        conn = await M.Connection.open(jar, ua)
        ready = asyncio.Event()

        async def general() -> None:  # the page's own stream; Muse wants it open before a device registers
            buf = bytearray()
            try:
                async for f in conn.request("POST", "/chat/subscribe", {"capabilities": M.CAPABILITIES}):
                    ready.set()
                    if f["kind"] == "reset":
                        return
                    buf.extend(f.get("body") or b"")
                    for ev in M.parse_events(buf):
                        if _is_invoke(ev) and (ev.get("params") or {}).get("command") == "ping":
                            asyncio.get_running_loop().create_task(self.answer(conn, ev["params"], {"pong": True}))
            except Exception:  # noqa: BLE001
                pass
            finally:
                ready.set()

        async def beat() -> None:  # a device counts as online only while it says so
            while not conn.closed:
                await asyncio.sleep(HEARTBEAT)
                try:
                    await conn.call("POST", "/api/nodes/heartbeat", {"node_id": self.node}, 20)
                except Exception as exc:  # noqa: BLE001
                    log.info("muse heartbeat: %s", type(exc).__name__)

        loop = asyncio.get_running_loop()
        self.general = loop.create_task(general())
        try:
            await asyncio.wait_for(ready.wait(), 15)
        except asyncio.TimeoutError:
            pass
        self.conn, self.registered = conn, ""
        self.beat = loop.create_task(beat())

    async def answer(self, conn: M.Connection, invoke: dict, payload: Any, ok: bool = True) -> bool:
        """Answer one of Muse's calls to the AFH device. False when Muse no longer waits for it."""
        result: dict = {"ok": ok, "transfer": {"mode": "full"}}
        if ok:
            result["payload"] = payload
        else:
            result.pop("transfer")
            result["error"] = {"code": "afh_error", "message": str(payload)[:4000]}
        try:
            got = await conn.call("POST", "/nodes/invoke-result", {"request_id": invoke.get("request_id"), "node_id": self.node,
                                                                   "result": result}, 30)
        except Exception as exc:  # noqa: BLE001
            log.info("muse invoke-result: %s", exc)
            return False
        return bool(((got or {}).get("result") or {}).get("resolved", True)) if isinstance(got, dict) else True

    def find(self, turns: list[dict]) -> tuple[Side | None, list[dict]]:
        """The side chat that already holds the start of this conversation, and the turns it hasn't seen."""
        for side in sorted(self.sides, key=lambda s: -s.used):
            n = side.upto
            if 0 < n < len(turns) and turns[n - 1]["role"] == "assistant" and fingerprint(turns[:n]) == side.print_:
                rest = turns[n:]
                if rest and all(t["role"] != "assistant" for t in rest):
                    return side, rest
        return None, turns

    def keep(self, side: Side) -> None:
        if side not in self.sides:
            self.sides.append(side)
        while len(self.sides) > MAX_SIDES:
            self.drop(min(self.sides, key=lambda s: s.used))

    def drop(self, side: Side) -> None:
        if side in self.sides:
            self.sides.remove(side)
        if side.pump:
            side.pump.cancel()
        for p in side.pending.values():
            if p.get("timer"):
                p["timer"].cancel()
        side.pending.clear()


ACCOUNTS: dict[str, Account] = {}


def _is_invoke(ev: dict) -> bool:
    return ev.get("type") == "req" and ev.get("method") == "node.invoke.request"


class MuseWebProvider:
    def __init__(self, config: ProviderConfig, transport: Any = None):
        self.config = config
        self._transport = transport  # unused: the channel is a WebSocket

    # ---- the account ----

    def _auth(self) -> tuple[list, str]:
        a = self.config.auth or {}
        jar = a.get("cookies") or []
        if not jar:
            raise M.MuseError("Muse isn't connected. Connect Muse (web) in Settings → Models.", "auth", 401)
        return jar, a.get("ua") or M.UA

    def _account(self) -> Account:
        key = f"{self.config.id}#{self.config.account_id or ''}"
        if key not in ACCOUNTS:
            ACCOUNTS[key] = Account(key)
        return ACCOUNTS[key]

    # ---- what Muse is told ----

    def opening(self, req: ChatRequest) -> str:
        """The first message of a new side chat: how this chat works, the instructions, the conversation so far word
        for word, and the newest message last."""
        names = ", ".join(command_name(t.name) for t in req.tools)
        parts = [INTRO.format(commands=names) if req.tools else INTRO_NO_TOOLS]
        if req.system:
            parts.append("# Instructions\n\n" + req.system)
        msgs = list(req.messages)
        last = msgs.pop() if msgs and msgs[-1].role == "user" else None
        if msgs:
            parts.append("# Conversation so far (oldest first, word for word)\n\n" + "\n\n".join(_render(m) for m in msgs))
        if last:
            parts.append("# The newest message (reply to it now)\n\n" + (last.text or "") + _image_note(last))
        return "\n\n---\n\n".join(parts)

    @staticmethod
    def follow_up(messages: list[ChatMessage]) -> str:
        """The next message in a side chat that already holds the conversation: only what is new."""
        return "\n\n".join(_render(m) if m.role != "user" else (m.text or "") + _image_note(m) for m in messages)

    # ---- models ----

    async def list_models(self) -> list[ModelInfo]:
        self._auth()
        return [ModelInfo(id=MODEL_ID, name=MODEL_NAME, context=256_000, output=32_000, tools=True, reasoning=False, input=["text"])]

    # ---- one reply ----

    async def stream(self, req: ChatRequest) -> AsyncIterator[ProviderEvent]:
        raw = bridge.transform_history(req.messages)  # the conversation as it stands (what a side chat is matched on)
        try:
            jar, ua = self._auth()
            acc = self._account()
            conn = await acc.connection(jar, ua, req.tools)
        except M.MuseError as exc:
            yield _error(exc)
            return
        except Exception as exc:  # noqa: BLE001
            yield {"type": "error", "message": f"Couldn't reach your Muse ({type(exc).__name__}).", "status": 502, "kind": "network", "response": ""}
            return
        side, rest = acc.find(raw)
        new = _since_reply(req.messages)
        message: str | None
        if side is None:
            side = Side(session=str(uuid.uuid4()))
            message = self.opening(req)
        elif side.pending:
            message = await self._deliver(acc, conn, side, new)  # None: answered in place, Muse carries on
        else:
            message = self.follow_up(new) if new else self.follow_up([ChatMessage("user", t["text"]) for t in rest])
        side.used = time.time()
        nudges = stops = 0
        sent_total = message or ""
        said_total = ""
        while True:
            calls: list[dict] = []
            text = ""
            own = ""
            err: dict | None = None
            completed = False
            try:
                async for ev in self._turn(acc, conn, side, message):
                    if "error" in ev:
                        err = ev["error"]
                        break
                    if "own" in ev:
                        if req.tools and stops < MAX_OWN_STOPS:
                            own = ev["own"]
                            break
                        continue
                    if "call" in ev:
                        calls.append(ev["call"])
                        continue
                    if "settled" in ev:
                        break
                    if "text" in ev:
                        text += ev["text"]
                        yield {"type": "text.delta", "text": ev["text"]}
                    if ev.get("done"):
                        completed = True
            except M.MuseError as exc:
                err = {"status": exc.status or 502, "message": str(exc), "cut": exc.code in ("closed", "reset")}
            said_total += text
            if calls:
                for c in calls:
                    self._wait_on(acc, conn, side, c["invoke"])
                    yield {"type": "tool.start", "id": c["id"], "name": c["name"]}
                    raw_args = json.dumps(c["input"], ensure_ascii=False)
                    yield {"type": "tool.delta", "id": c["id"], "text": raw_args}
                    yield {"type": "tool.end", "id": c["id"], "name": c["name"], "input": c["input"], "raw": raw_args}
                self._held(acc, side, raw)
                yield usage_event(input=_estimate(sent_total), output=_estimate(said_total))
                yield {"type": "finish", "reason": "tool_calls"}
                return
            if own:
                await self._cancel(conn, side)
            if err:
                acc.drop(side)  # what it holds no longer matches what AFH has; the retry starts a new side chat
                if err.get("cut") and text.strip():
                    yield usage_event(input=_estimate(sent_total), output=_estimate(said_total))
                    yield {"type": "finish", "reason": "cut"}
                    return
                yield {"type": "error", "message": err["message"], "status": err.get("status") or 502,
                       "kind": "http" if err.get("status") == 429 else ("auth" if err.get("status") in (401, 403) else "upstream"),
                       "response": json.dumps(err)[:2000]}
                return
            if own:  # its own tool: send it back to AFH, in the same side chat
                stops += 1
                message = OWN_NUDGE.format(tool=own)
                sent_total += message
                continue
            if req.tools and nudges < MAX_NUDGES and (not text.strip() or bridge.looks_like_unfulfilled_intent(text)):
                nudges += 1
                message = NUDGE
                sent_total += message
                continue
            self._held(acc, side, raw)
            yield usage_event(input=_estimate(sent_total), output=_estimate(said_total))
            yield {"type": "finish", "reason": "stop" if completed else "cut"}
            return

    def _held(self, acc: Account, side: Side, turns: list[dict]) -> None:
        """The side chat now holds the whole conversation and its own reply to it."""
        side.upto = len(turns) + 1
        side.print_ = fingerprint(turns)
        side.used = time.time()
        acc.keep(side)

    def _wait_on(self, acc: Account, conn: M.Connection, side: Side, invoke: dict) -> None:
        """Muse is waiting on this call. If AFH hasn't answered when Muse's 30 s are nearly up, say it is still running."""
        rid = str(invoke.get("request_id") or "")
        entry: dict = {"at": time.time(), "late": False, "invoke": invoke}

        async def watch() -> None:
            await asyncio.sleep(ANSWER_BY)
            if side.pending.get(rid) is entry and not entry.get("answered"):
                entry["late"] = True
                await acc.answer(conn, invoke, {"status": "still_running", "note": STILL_RUNNING})

        entry["timer"] = asyncio.get_running_loop().create_task(watch())
        side.pending[rid] = entry

    async def _deliver(self, acc: Account, conn: M.Connection, side: Side, new: list[ChatMessage]) -> str | None:
        """AFH's results for the calls Muse is waiting on: answered in place when Muse still waits, else (too late, or the
        user wrote something too) the next message. None = everything was answered in place."""
        late: list[ChatMessage] = []
        for m in new:
            entry = side.pending.pop(m.tool_call_id, None) if m.role == "tool" else None
            if entry is None:
                late.append(m)
                continue
            if entry.get("timer"):
                entry["timer"].cancel()
            if not entry.get("late"):
                entry["answered"] = True
                if await acc.answer(conn, entry["invoke"], {"output": m.text or "(no output)"}):
                    continue
            late.append(m)
        for entry in side.pending.values():  # calls AFH never answered (stopped, skipped): free Muse from them
            if entry.get("timer"):
                entry["timer"].cancel()
            if not entry.get("late"):
                await acc.answer(conn, entry["invoke"], "AFH didn't run this step.", ok=False)
        side.pending.clear()
        if not late:
            return None
        if side.queue:  # what Muse said while it waited is old now
            while not side.queue.empty():
                side.queue.get_nowait()
        head = "Results from AFH for the steps that took longer than your wait:" if any(m.role == "tool" for m in late) else ""
        return (head + "\n\n" if head else "") + self.follow_up(late)

    async def _subscribe(self, acc: Account, conn: M.Connection, side: Side) -> None:
        """The side chat's own event stream (Muse sends a side chat's replies, and its calls to the AFH device, only
        there), kept open between steps."""
        if side.pump and not side.pump.done() and side.conn is conn:
            return
        if side.pump:
            side.pump.cancel()
        q: asyncio.Queue = asyncio.Queue()
        ready = asyncio.Event()
        body = {"capabilities": M.CAPABILITIES, "session_id": side.session, "after_stream_seq": side.seq, "after_chat_event_seq": side.chat_seq}

        async def pump() -> None:
            buf = bytearray()
            try:
                async for f in conn.request("POST", "/chat/subscribe", body):
                    if f["kind"] == "response" and int(f.get("status") or 0) >= 400:
                        q.put_nowait({"_failed": int(f.get("status") or 0)})
                        return
                    if f["kind"] == "reset":
                        return
                    buf.extend(f.get("body") or b"")
                    for ev in M.parse_events(buf):
                        ready.set()
                        if _is_invoke(ev) and (ev.get("params") or {}).get("command") == "ping":
                            asyncio.get_running_loop().create_task(acc.answer(conn, ev["params"], {"pong": True}))
                            continue
                        q.put_nowait(ev)
            except Exception as exc:  # noqa: BLE001
                log.info("muse side stream ended: %s", type(exc).__name__)
            finally:
                ready.set()
                q.put_nowait({"_closed": True})

        side.queue, side.conn = q, conn
        side.pump = asyncio.get_running_loop().create_task(pump())
        try:
            await asyncio.wait_for(ready.wait(), 15)
        except asyncio.TimeoutError:
            pass

    async def _turn(self, acc: Account, conn: M.Connection, side: Side, message: str | None) -> AsyncIterator[dict]:
        """Send one message to the side chat (None: Muse carries on with the answers it just got) and read what it does:
        {"text"} pieces, {"call"} to an AFH command, {"own": tool}, {"settled"} after calls, {"done"}, {"error"}."""
        fresh = side.upto == 0 and side.queue is None
        if not fresh:
            await self._subscribe(acc, conn, side)
            if message is not None:
                while side.queue and not side.queue.empty():  # whatever came in between steps is old
                    side.queue.get_nowait()
        if message is not None:
            try:
                ack = await conn.call("POST", "/chat/stream", {"message": message, "node_id": acc.node, "capabilities": M.CAPABILITIES,
                                                               "session_id": side.session, "timezone": timezone()}, 90)
            except M.MuseError as exc:
                yield {"error": _http(exc)}
                return
            if not isinstance(ack, dict) or not ack.get("session_id"):
                yield {"error": {"status": 502, "message": "Muse didn't take the message."}}
                return
        if fresh:
            await self._subscribe(acc, conn, side)
        # The side chat is AFH's alone, so what comes now is this reply. Muse ends a reply with task.status completed,
        # or (on later messages of a side chat) with "online" and message_done.
        started = message is None
        idle = finished = False
        called = False
        root = ""
        current = ""
        while True:
            try:
                ev = await asyncio.wait_for(side.queue.get(), SETTLE if called else IDLE)
            except asyncio.TimeoutError:
                if called:
                    yield {"settled": True}
                    return
                yield {"error": {"status": 504, "message": "Muse stopped answering.", "cut": True}}
                return
            if ev.get("_failed"):
                yield {"error": {"status": ev["_failed"], "message": f"Muse refused the side chat's stream ({ev['_failed']})."}}
                return
            if ev.get("_closed"):
                yield {"error": {"status": 502, "message": "The connection to your Muse closed.", "cut": True}}
                return
            if _is_invoke(ev):
                inv = ev.get("params") or {}
                how = acc.back.get(str(inv.get("command") or ""))
                if str(inv.get("node_id") or acc.node) != acc.node:
                    continue
                asyncio.get_running_loop().create_task(_ack(conn, acc, inv))
                if how is None:
                    asyncio.get_running_loop().create_task(acc.answer(conn, inv, f"AFH has no command {inv.get('command')!r}.", ok=False))
                    continue
                started = called = True
                yield {"call": {"id": str(inv.get("request_id") or uuid.uuid4()), "name": how["tool"],
                                "input": read_arguments(inv.get("params"), how), "invoke": inv}}
                continue
            if ev.get("type") != "event":
                continue
            p = ev.get("payload") or {}
            if p.get("session_id") and p.get("session_id") != side.session:
                continue
            if isinstance(ev.get("seq"), int) and not str(ev.get("event", "")).startswith("message."):
                side.seq = max(side.seq, ev["seq"])
            if isinstance(p.get("chat_event_seq"), int):
                side.chat_seq = max(side.chat_seq, p["chat_event_seq"])
            name = ev.get("event") or ""
            log.debug("muse event %s %s", name, str(p.get("status") or p.get("activity_text") or "")[:40])
            if name == "task.status":
                status = str(p.get("status") or "").lower()
                tid = str(p.get("task_id") or "")
                if "active_subagent_count" not in p:  # a helper agent's own task: Muse sent work out to its own tools
                    if status and status not in _ENDED and status != "pending_init":
                        yield {"own": "a helper agent of its own"}
                    continue
                if int(p.get("active_subagent_count") or 0) > 0:
                    yield {"own": "a helper agent of its own"}
                if status == "running":
                    started = True
                    root = root or tid
                elif started and status in _ENDED and (not root or not tid or tid == root):
                    if status in ("failed", "error"):
                        yield {"error": {"status": 502, "message": "Muse couldn't finish this reply (its task failed). Try again."}}
                        return
                    yield {"done": True}
                    return
            elif name == "agent.status":
                code = str(p.get("activity_code") or "").lower()
                activity = str(p.get("activity_text") or "")
                if code == "online" or activity.strip().lower() == "online":
                    idle = started
                    if idle and finished:
                        yield {"done": True}
                        return
                    continue
                started = True
                idle = False
                tool = "a helper agent of its own" if "subagent" in code else own_tool(activity)
                if tool:
                    yield {"own": tool}
            elif name == "delta.presentation":  # a card of its own work: a browser task, a mail, a file...
                kind = str(p.get("kind") or "")
                if kind and not _READS.search(kind):
                    yield {"own": OWN_KINDS.get(kind, kind.replace("_", " "))}
            elif name == "delta.message_start":
                started = True
                if current:
                    yield {"text": "\n\n"}
                current = str(p.get("message_id") or "x")
            elif name == "delta.text_append":
                started = True
                text = p.get("text")
                if isinstance(text, str) and text:
                    yield {"text": text}
            elif name == "delta.message_done" and started:
                finished = True
                if idle:
                    yield {"done": True}
                    return
            elif name in ("chat.error", "error") or (name.endswith(".error") and started):
                yield {"error": {"status": 502, "message": "Muse: " + str(p.get("message") or p.get("error") or "an error")[:300]}}
                return

    async def _cancel(self, conn: M.Connection, side: Side) -> None:
        """Stop Muse's step, and let what it was doing settle, before it is told to go back to AFH."""
        try:
            await conn.call("POST", "/chat/cancel", {"session_id": side.session}, 20)
        except Exception as exc:  # noqa: BLE001
            log.info("muse cancel: %s", exc)
        end = time.time() + 15
        while side.queue and time.time() < end:
            try:
                ev = await asyncio.wait_for(side.queue.get(), max(0.1, end - time.time()))
            except asyncio.TimeoutError:
                return
            if ev.get("_closed") or ev.get("_failed"):
                return
            p = ev.get("payload") or {}
            if ev.get("event") == "task.status" and "active_subagent_count" in p and str(p.get("status") or "").lower() in _ENDED:
                return


async def _ack(conn: M.Connection, acc: Account, invoke: dict) -> None:
    try:
        await conn.call("POST", "/nodes/invoke-ack", {"request_id": invoke.get("request_id"), "node_id": acc.node}, 20)
    except Exception as exc:  # noqa: BLE001
        log.info("muse invoke-ack: %s", exc)


def _since_reply(messages: list[ChatMessage]) -> list[ChatMessage]:
    """The messages after the assistant's last reply."""
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].role == "assistant":
            return list(messages[i + 1:])
    return list(messages)


def _render(m: ChatMessage) -> str:
    if m.role == "assistant":
        lines = [f"[assistant]\n{m.text}" if m.text else "[assistant]"]
        lines += [f"(called AFH {command_name(c.name)} with {json.dumps(c.input, ensure_ascii=False)})" for c in m.tool_calls]
        return "\n".join(lines)
    if m.role == "tool":
        return f"[AFH result of {command_name(m.tool_name or 'the call')}]\n{m.text or '(no output)'}"
    if m.role == "system":
        return f"[system]\n{m.text}"
    return f"[user]\n{m.text}{_image_note(m)}"


def _image_note(m: ChatMessage) -> str:
    return "\n\n[An image was attached here; this lane can't send images yet.]" if getattr(m, "images", None) else ""


def _http(exc: M.MuseError) -> dict:
    status = exc.status or 502
    msg = str(exc)
    if status == 429 or "rate limit" in msg.lower() or "usage limit" in msg.lower():
        return {"status": 429, "message": "Muse's usage limit is reached on this account for now. Wait until it resets, or pick another model."}
    if status in (401, 403):
        return {"status": 401, "message": "Your muse.ai sign-in has ended. Connect Muse (web) again in Settings → Models."}
    return {"status": status, "message": msg}


def _error(exc: M.MuseError) -> ProviderEvent:
    e = _http(exc) if exc.status else {"status": 401 if exc.code in ("auth", "no_vm") else 502, "message": str(exc)}
    return {"type": "error", "message": e["message"], "status": e["status"], "kind": "auth" if e["status"] == 401 else "upstream", "response": ""}


def _estimate(text: str) -> int:
    return max(0, round(len(text) / 4))
