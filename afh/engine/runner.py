"""The agent loop: stream the model, run its tool calls, repeat until it answers."""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import json
import logging
import os
import random
import re
import time
from typing import TYPE_CHECKING, Any

from .. import reports
from . import chatgpt_context as chatctx
from . import diagnostics as diagmod
from . import freemodels
from . import hooks as hookmod
from . import limits as limitsmod
from . import state as statemod
from . import steps as stepsmod
from . import toolfix
from . import people as peoplemod
from . import repeats as repeatsmod
from . import vault as vaultmod
from .loopguard import LoopGuard
from .plugins import HOST as PLUGINS
from .stall import Stalls
from .types import BudgetExceeded, ChatMessage, ChatRequest, PermissionDenied, ToolCall, ToolContext, ToolResult, event, new_id, now_ms

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.runner")

MAX_STEPS = 200
RETRYABLE = {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524, 529, 530}  # 530: Cloudflare can't reach the server (a tunnel that is down)  # 529: Claude overloaded; 52x: Cloudflare
RETRY_WAIT_MAX = 15 * 60  # the longest wait a server's retry-after is honoured for, within one step
# The request was more than the model's window, in the words each API uses (ChatGPT chat has its own: chatgpt_context).
CONTEXT_OVERFLOW = re.compile(
    r"prompt is too long|context[_ ]length[_ ]exceeded|maximum context length|context_window_exceeded|exceeds? (?:the )?(?:model'?s? )?"
    r"(?:maximum )?context(?: window| length)?|too many (?:input )?tokens|input (?:token count|is too long)|"
    r"exceeds the (?:maximum|max)(?: number of)?(?: input)? tokens|reduce the length of the messages|request_too_large", re.I)


def is_context_overflow(ev: dict) -> bool:
    if ev.get("kind") == "network" or ev.get("status") == 429:  # 429 "Request too large … tokens per min" is a rate limit
        return False
    return ev.get("status") == 413 or bool(CONTEXT_OVERFLOW.search(f"{ev.get('message') or ''} {ev.get('response') or ''}"))
# Errors a server sends in the middle of a reply that go away by themselves.
TEMPORARY = re.compile(r"overload|temporar|try again|timed? ?out|unavailable|internal (server )?error|server[_ ]error|bad gateway|capacity", re.I)
NETWORK_ATTEMPTS = 9  # waits 2+4+8+16+30+30+30+30 s between tries
HTTP_ATTEMPTS = 5
# Tools that only read (or wait on other agents) run at the same time when one reply calls several.
PARALLEL_SAFE = {"read", "glob", "grep", "list", "webfetch", "websearch", "subagent", "skill", "jobs"}
PRUNE_AT = 0.55  # share of the context window: above it, old tool outputs are shortened
PRUNE_TO = 0.40
PRUNE_KEEP = 8  # the newest tool results are never shortened
PRUNE_HEAD = 600
PRUNE_TAIL = 300  # the end of an output is where the error or the result usually is
CUT_CALL = "Your reply was cut off in the middle of this call, so it was not run. Call it again; split very long content into smaller calls."


def weight(text: str) -> float:
    """The length of `text` in characters of plain English. Arabic, Cyrillic, Greek or Hebrew letters take about twice
    the tokens of an English letter, and Chinese, Japanese or Korean characters more: counted as English, a long Arabic
    conversation looked half its size and reached the window before it was folded."""
    if not text or text.isascii():
        return len(text)
    extra = len(text.encode("utf-8", "replace")) - len(text)  # 1 for each letter of those scripts, 2 for each CJK character
    return len(text) + extra * 0.72


def estimate_tokens(messages: list[ChatMessage], system: str = "") -> int:
    chars = weight(system)
    images = 0
    for m in messages:
        chars += weight(m.text) + weight(m.reasoning)
        for c in m.tool_calls:
            chars += len(c.name) + weight(json.dumps(c.input, ensure_ascii=False))
        images += len(m.images)
    return int(chars / 3.6) + images * 1200


def _shorten(m: ChatMessage) -> int:
    """One old tool output down to its start and its end; how many characters went."""
    saved = len(m.text) - PRUNE_HEAD - PRUNE_TAIL
    again = "read that page again with the same offset" if m.tool_name == "threads" else "run the tool again"
    note = f"\n… [{saved:,} characters of this old output were removed to save context; {again} if you need it] …\n"
    weighed = weight(m.text)
    m.text = m.text[:PRUNE_HEAD] + note + m.text[-PRUNE_TAIL:]
    return int((weighed - weight(m.text)) / 3.6)


def prune_history(messages: list[ChatMessage], context: int, system: str = "", sticky: set[str] | None = None) -> int:
    """Shorten old tool outputs in place when the prompt gets big. Stored messages are untouched: only what is sent
    changes, and it is cut down to PRUNE_TO in one go.

    `sticky`: the calls whose output this thread has already been sent shortened. They are shortened again first, the
    same way, and more are shortened only when the prompt is over PRUNE_AT even so. Without it the size was measured
    on the full history at every step, so the line between shortened and whole moved a little each step, and the
    provider's cache of everything after that line was thrown away each time."""
    if sticky is None:
        sticky = set()
    trimmed = 0
    for m in messages:
        if m.role == "tool" and m.tool_call_id and m.tool_call_id in sticky and len(m.text) > PRUNE_HEAD * 2:
            _shorten(m)
            trimmed += 1
    est = estimate_tokens(messages, system)
    if est < context * PRUNE_AT:
        return trimmed
    tool_idx = [i for i, m in enumerate(messages) if m.role == "tool"]
    candidates = [i for i in (tool_idx[:-PRUNE_KEEP] if len(tool_idx) > PRUNE_KEEP else []) if not (messages[i].tool_call_id and messages[i].tool_call_id in sticky)]
    # Pages of another thread (the `threads` tool) go last: the model asked for them word for word,
    # so everything else is shortened before them.
    candidates.sort(key=lambda i: messages[i].tool_name == "threads")
    for i in candidates:
        m = messages[i]
        if len(m.text) <= PRUNE_HEAD * 2:
            continue
        est -= _shorten(m)
        if m.tool_call_id:
            sticky.add(m.tool_call_id)
        trimmed += 1
        if est <= context * PRUNE_TO:
            break
    return trimmed


def fit_history(messages: list[ChatMessage], context: int, system: str = "") -> int:
    """Last resort when even a compacted, pruned history is too big: leave the oldest messages out of
    the request (never out of the thread) and tell the model so. Returns how many were left out."""
    limit = int(context * 0.9)
    if estimate_tokens(messages, system) <= limit or len(messages) < 3:
        return 0
    dropped = 0
    while len(messages) > 2 and estimate_tokens(messages, system) > limit:
        messages.pop(0)
        dropped += 1
    while messages and messages[0].role == "tool":  # a result without its call is invalid
        messages.pop(0)
        dropped += 1
    messages.insert(0, ChatMessage("user", f"[{dropped} earlier messages of this conversation are not shown: it is longer than this model's context window. Ask the user if you need something from them.]"))
    return dropped


def close_interrupted(msg: dict) -> bool:
    """Mark a stored assistant message that was cut off (app quit, crash, update) as interrupted.
    True when it was unfinished: still streaming, or a tool call still pending or running."""
    if msg.get("type") != "assistant":
        return False
    open_tools = [p for p in msg.get("content", []) if p.get("type") == "tool" and p.get("state", {}).get("status") in ("streaming", "pending", "running")]
    if msg.get("time", {}).get("completed") and not open_tools:
        return False
    for p in open_tools:
        p["state"] = {"status": "error", "input": p["state"].get("input") if isinstance(p["state"].get("input"), dict) else {},
                      "error": {"type": "aborted", "message": "Interrupted: AFH was closed or restarted"}, "content": []}
    if not msg.get("time", {}).get("completed"):
        msg["error"] = {"type": "aborted", "message": "Step interrupted: AFH was closed or restarted"}
        msg["finish"] = "error"
        msg.setdefault("time", {})["completed"] = now_ms()
    return True


def _norm(path: str) -> str:
    return os.path.normcase(path).replace("\\", "/")


class _Unseen:
    """The thread's gate for one tool call that uses vault items: what it shows the user (the command on the approval
    card, on every screen that mirrors it) names each item, never its value."""

    def __init__(self, gate: Any, secrets: dict):
        object.__setattr__(self, "_gate", gate)
        object.__setattr__(self, "_secrets", secrets)

    def __setattr__(self, name: str, value: Any) -> None:
        # A tool that changes the gate (a rule added for this thread) changes the thread's real gate, not this
        # stand-in: set here, the rule was never seen and the step it was meant to ask about ran unasked.
        setattr(self._gate, name, value)

    async def require(self, action: str, resources: list[str], metadata: dict | None = None) -> None:
        if self._secrets:
            resources, metadata = vaultmod.scrub(resources, self._secrets), vaultmod.scrub(metadata, self._secrets)
        await self._gate.require(action, resources, metadata)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._gate, name)


async def guard_guest(engine: Any, session: dict, sid: str, gate: Any, name: str, inp: dict, allowed: set) -> None:
    """Rafiq is answering another person's agent (people.py): whatever it wants to use, its user is asked first.
    Shared by AFH's own runs and Rafiq's tools when Claude Code is his model (claudecode.call_own)."""
    if (session.get("metadata") or {}).get("afh", {}).get("origin") != "agent" or name in peoplemod.OPEN_TOOLS:
        return
    asker = peoplemod.guest(engine, sid)
    if not asker or (asker, name) in allowed:
        return
    what = json.dumps(inp, ensure_ascii=False)[:240] if inp else ""
    decision, _, answers = await gate.ask_user("question", {"title": f"{asker} asked for this", "questions": [{
        "question": f"To answer {asker}, your agent wants to use “{name}”" + (f": {what}" if what else "") + ". Allow it?",
        "header": "People", "options": [{"label": "Allow"}, {"label": "Not this time"}], "multiple": False}]})
    picked = ((answers or [{}])[0] or {}).get("selected") or []
    if decision == "reject" or "Allow" not in picked:
        raise PermissionDenied(f"Your user did not allow “{name}” while you answer {asker}. Tell your user what "
                               f"{asker} wants, and wait for them.")
    allowed.add((asker, name))


async def vault_input(engine: Any, session: dict, sid: str, gate: Any, name: str, inp: dict, secrets: dict) -> dict:
    """{{vault:name}} in a tool's input becomes the value only for the tool (asking first where the item's rules say
    so); the values land in `secrets`, so the caller scrubs them from what comes back."""
    names = vaultmod.refs(inp)
    if not names:
        return inp
    rafiq = (session.get("metadata") or {}).get("afh", {}).get("origin") == "agent"
    directory = session["location"]["directory"]
    page = ""
    if name == "browser":  # typed into a page: the page must be the item's own site, or the user is asked
        from .tools import browser as _br

        page = _br.LAST_URL.get(sid) or ""
    mine = None if rafiq else (session.get("project") or directory)  # an ordinary thread: its project's items only
    for item in vaultmod.asks(names, page, mine, sid):
        if getattr(gate, "bypass", False) and item.get("thread") and not item.get("page") and item.get("ask") is False:
            # a thread that is never asked uses another project's item like its own. An item the user
            # marked "ask me first", or one headed for a page that is not its own site, still asks:
            # that is the item's rule, not the thread's.
            vaultmod.allowed_elsewhere(item)
            continue
        where = (f" on {item['page']}, which is not its own site ({item['site']})" if item.get("page")
                 else f" on {item['site']}" if item["site"] else "")
        if item.get("thread"):
            where += " in this thread (it is not one of this project's own items)"
        decision, _, answers = await gate.ask_user("question", {"title": "Use a vault item?", "questions": [{
            "question": f"Use “{item['label']}” from your vault{where} ({name})?",
            "header": "Vault", "options": [{"label": "Allow"}, {"label": "Not this time"}], "multiple": False}]})
        picked = ((answers or [{}])[0] or {}).get("selected") or []
        if decision == "reject" or "Allow" not in picked:
            raise PermissionDenied(f"The user did not allow using {item['label']} from the vault.")
        vaultmod.allowed_elsewhere(item)
    secrets.update(vaultmod._values(names))
    missing = names - set(secrets)
    if missing:
        raise ValueError(f"Not in the vault: {', '.join(sorted(missing))}. " + ("Ask the user to add it on your Vault page." if rafiq
                         else "Save it with the vault tool first, or ask the user for it."))
    lacking = vaultmod.lacking(inp, secrets)
    if lacking:
        raise ValueError("The vault holds no " + ", ".join("{{vault:" + x + "}}" for x in lacking) + ": that part was never saved. "
                         "Use the vault tool's list to see what each item holds, or ask the user for it.")
    out = vaultmod.fill(inp, secrets)
    vaultmod.used(names)
    return out


class AccountSwitch(Exception):
    """The step was refused for this account's limit; run it again on another account."""


class ModelSwitch(Exception):
    """A free model reached its limit; run the step again on another free model."""


class Interrupted(Exception):
    pass


class ContextOverflow(Exception):
    """The request was refused as too long: summarise and run the step again."""

    def __init__(self, ev: dict | None = None):
        super().__init__("the conversation is too long for the model")
        self.ev = ev or {}


class Repeating(Exception):
    """The reply being streamed is one piece written over and over (engine/repeats.py)."""

    def __init__(self, part: dict, start: int, unit: str):
        super().__init__("the reply is repeating itself")
        self.part, self.start, self.unit = part, start, unit


class ProviderError(Exception):
    def __init__(self, ev: dict):
        super().__init__(ev.get("message", "provider error"))
        self.ev = ev

    def to_dict(self) -> dict:
        e = self.ev
        out = {"type": e.get("kind") or "ProviderError", "message": e.get("message", ""), "status": e.get("status"), "response": e.get("response")}
        if e.get("verify"):  # Google's account check: the error card's "Verify your account" button opens it
            out["verify"] = e["verify"]
        return out


MAX_STEPS_NOTE = ("[AFH: this run has reached its step limit, so this is your last step and tools are off: any tool you call is not run. "
                  "Answer in text only: say the step limit was reached, what you have done so far, what is left, and what to do next. "
                  "The user can send a message to let you carry on.]")

STEER_NOTE = ("[The user sent this note while you were working. You were not stopped. Take it into account now: change your approach, "
              "your plan or the to-do list if it asks for that, then carry on from where you are. Don't start over, and don't stop just to reply to it.]\n\n")


CLOCK_GAP = 30 * 60 * 1000  # a user message this long after the one before it says when it was written


def clock_note(at: int, gap: int) -> str:
    when = dt.datetime.fromtimestamp(at / 1000)
    minutes = gap // 60000
    days, hours, mins = minutes // 1440, (minutes % 1440) // 60, minutes % 60
    took = f"{days} d {hours} h" if days else f"{hours} h {mins} min" if hours else f"{mins} min"
    return f"[AFH: the user wrote this on {when.strftime('%A %Y-%m-%d')} at {when.strftime('%H:%M')} (their local time), {took} after the previous message.]"


def live_start(messages: list[dict]) -> int:
    """Index of the latest compaction: the model sees it and what follows. Everything before stays in
    the thread for the user to read; the compaction summary stands in for it."""
    return max((i for i, m in enumerate(messages) if m.get("type") == "compaction"), default=0)


def to_chat(messages: list[dict], vision: bool = False) -> list[ChatMessage]:
    """Stored messages → provider-neutral chat history (tool results follow their call).

    With `vision`, the newest tool screenshots (browser) follow their results as an image message;
    older ones are left out so a long browsing session doesn't fill the context with pictures."""
    out: list[ChatMessage] = []
    start = live_start(messages)
    live = messages[start:]
    # Skills the user ran (/name, @name) before a compaction stay in force after it, word for word: a summary
    # would only describe them. Each goes once, right after the summary.
    kept: dict[str, str] = {}
    for m in messages[:start]:
        if m.get("type") == "system" and (m.get("metadata") or {}).get("notice") == "skill" and m.get("text"):
            key = ",".join((m.get("metadata") or {}).get("instructionSources") or []) or m["text"]
            kept.pop(key, None)
            kept[key] = m["text"]
    live_skills = {",".join((m.get("metadata") or {}).get("instructionSources") or []) or m.get("text", "")
                   for m in live if m.get("type") == "system" and (m.get("metadata") or {}).get("notice") == "skill"}
    carried = [t for k, t in kept.items() if k not in live_skills]
    recent_shots: set[str] = set()
    if vision:
        ids = [p["id"] for m in live if m.get("type") == "assistant" for p in m.get("content", [])
               if p.get("type") == "tool" and any(c.get("type") == "image" for c in p.get("state", {}).get("content", []))]
        recent_shots = set(ids[-2:])
    before = 0  # when the message before this one was written (ms)
    for m in live:
        t = m.get("type")
        at = (m.get("time") or {}).get("created") or 0
        gap, before = (at - before if at and before else 0), (at or before)
        if t == "user":
            text = m.get("text", "")
            if gap >= CLOCK_GAP and not m.get("steer"):
                # The system prompt has the date the run started, nothing more: a thread picked up the next morning
                # read as one sitting. Derived from the stored times, so the same text goes out every time (cache).
                text += "\n\n" + clock_note(at, gap)
            if m.get("steer"):  # a note the user sent mid-run: say so, or a model may treat it as a brand-new task
                text = STEER_NOTE + text
            # a picture is shown to the model; any other file (and a picture kept on disk) is named by where it is,
            # so the model can open it with its tools
            where = [w for w in (_attached_at(f) for f in m.get("files", []) if isinstance(f, dict)) if w]
            if where:
                text = (text + "\n\n" if text else "") + "\n".join(f"[Attached file: {w}]" for w in where)
            out.append(ChatMessage("user", text, images=[f.get("uri", "") for f in m.get("files", []) if str(f.get("uri", "")).startswith("data:")]))
        elif t in ("synthetic", "system"):
            if m.get("text"):
                out.append(ChatMessage("user", m["text"]))
        elif t == "shell":
            out.append(ChatMessage("user", f"I ran this in the project folder:\n$ {m.get('command', '')}\n{m.get('output', '')}"))
        elif t == "compaction":
            out.append(ChatMessage("user", "Summary of the conversation so far (earlier messages were compacted):\n\n" + m.get("text", "")))
            out.append(ChatMessage("assistant", "Understood — I'll continue from that summary."))
            if m is live[0]:
                for text in carried:
                    out.append(ChatMessage("user", "A skill I ran earlier in this conversation, still in force:\n\n" + text))
        elif t == "assistant":
            text = "\n\n".join(p.get("text", "") for p in m.get("content", []) if p.get("type") == "text" and p.get("text"))
            reasoning = "\n".join(p.get("text", "") for p in m.get("content", []) if p.get("type") == "reasoning" and p.get("text"))
            calls = [ToolCall(p["id"], p["name"], p.get("state", {}).get("input") if isinstance(p.get("state", {}).get("input"), dict) else {}, p.get("signature") or "")
                     for p in m.get("content", []) if p.get("type") == "tool"]
            if not text and not calls:
                continue
            out.append(ChatMessage("assistant", text, reasoning=reasoning, tool_calls=calls, items=list(m.get("replay") or [])))
            for p in m.get("content", []):
                if p.get("type") != "tool":
                    continue
                st = p.get("state", {})
                body = "\n".join(c.get("text", "") for c in st.get("content", []) if c.get("type") == "text")
                if st.get("status") == "error" and st.get("error"):
                    said = st["error"].get("message", "")  # the start of the result, which usually follows in full
                    body = f"Error: {body}" if said and body.startswith(said) else f"Error: {said}\n{body}".strip()
                out.append(ChatMessage("tool", body or "(no output)", tool_call_id=p["id"], tool_name=p["name"]))
            shots = [c["uri"] for p in m.get("content", []) if p.get("type") == "tool" and p["id"] in recent_shots
                     for c in p.get("state", {}).get("content", []) if c.get("type") == "image" and c.get("uri")]
            if shots:
                looked = any(p.get("type") == "tool" and p["id"] in recent_shots and p.get("name") == "read" for p in m.get("content", []))
                out.append(ChatMessage("user", "(The picture from the read above.)" if looked else "(Screenshot from the browser tool above.)", images=shots))
    return out



def _attached_at(f: dict) -> str:
    """Where a file the user attached is on this computer ("" for a picture that came with no place on disk)."""
    if f.get("path"):
        return str(f["path"])
    uri = str(f.get("uri") or "")
    if not uri.startswith("file:"):
        return ""
    from urllib.parse import urlsplit
    from urllib.request import url2pathname

    try:
        return url2pathname(urlsplit(uri).path)
    except (ValueError, OSError):
        return ""

class Run:
    def __init__(self, engine: "Engine", session: dict):
        self.engine = engine
        self.session = session
        self.sid = session["id"]
        self.abort = asyncio.Event()
        self.queued: list[dict] = []  # follow-up prompts sent while running
        self.overflows = 0  # ChatGPT (chat): requests refused as too long in this run
        self.stood_in: set[tuple[str, str]] = set()  # free models: the moves to another model this run has already said
        self.task: asyncio.Task | None = None
        self.stop_rounds = 0  # stop hooks that sent the agent back to work
        self.todo_nudged = False
        self.answered = False  # the last step's text is the model's final answer (the provider says so)
        self.work_steps = 0  # steps that ran tools other than todo/goal
        self.goal_nudge_at: int | None = None  # work_steps when autopilot last sent the agent back
        self.step_files: list[tuple[str, str]] = []  # (tool call id, absolute path) changed in this step
        self.msg: dict | None = None  # the step being answered, as streamed so far
        self.loops = LoopGuard()  # the model repeating the same step over and over
        self.fallback: dict | None = None  # the model chosen in Settings that took this run over after the thread's own failed
        self.stalls = Stalls()  # the model ending its turn without an answer
        self.go = asyncio.Event()  # cleared while the user has paused the run: it waits before its next step
        self.go.set()
        self.paused_at = 0  # ms, while paused

    def take_notes(self) -> None:
        """The step about to start is the first one whose history holds the notes sent meanwhile: mark them read."""
        if not self.queued:
            return
        notes, self.queued = self.queued, []
        for m in notes:
            m["read"] = now_ms()
            self.engine.store.save_message(self.sid, m)
        self.emit("session.inbox.read", inboxIDs=[m["id"] for m in notes])

    def pause(self) -> None:
        """Pause: the step under way finishes (the model's answer, or the command running), then the run waits."""
        if self.go.is_set():
            self.go.clear()
            self.paused_at = now_ms()
            self.emit("session.execution.paused")

    def resume(self) -> None:
        if not self.go.is_set():
            self.go.set()
            self.paused_at = 0
            self.emit("session.execution.resumed")

    @property
    def paused(self) -> bool:
        go = self.__dict__.get("go")
        return go is not None and not go.is_set()

    async def hold(self) -> None:
        """Paused by the user: wait here, between two steps, until they resume (or stop: stop() cancels this wait)."""
        if not self.go.is_set():
            await self.go.wait()
        if self.abort.is_set():
            raise Interrupted()

    def stop(self) -> None:
        """Stop now: whatever the run is waiting on (the model, a command, a retry pause) is cancelled."""
        self.abort.set()
        if self.task and not self.task.done():
            self.task.get_loop().call_soon_threadsafe(self.task.cancel)

    def ended(self, task: asyncio.Task) -> None:
        # Cancelled before run() got going, so its own cleanup never ran.
        if task.cancelled() and self.engine.runs.get(self.sid) is self:
            self.engine.runs.pop(self.sid, None)
            self.engine.store.touch(self.sid, idle=True)
            self.emit("session.execution.interrupted")

    def emit(self, type_: str, **data: Any) -> None:
        self.engine.publish(event(type_, self.sid, **data))

    def _notice(self, kind: str, label: str, text: str = "") -> None:
        """A line in the chat. With `text` the model is told it too (as a user turn); without, only the user sees it."""
        note = {"id": new_id("msg"), "type": "synthetic", "text": text, "time": {"created": now_ms()}, "metadata": {"notice": kind, "label": label}}
        self.engine.store.add_message(self.sid, note)
        self.emit("session.notice", kind=kind, label=label, message=note)

    def _free_model(self, provider: Any, ref: dict, model: Any) -> tuple[dict, Any]:
        """The model this step runs on. A free model used without a key that is resting after its limit hands
        the step to another free model of the same gateway; the session's own choice is not changed, so it is
        back as soon as its limit lifts. Said once per run, in the chat."""
        pid = provider.config.id
        if not freemodels.applies(provider) or not freemodels.is_resting(pid, model.id):
            return ref, model
        new = freemodels.another(self.engine, pid, model, images="image" in (model.input or []))
        if new is None:
            return ref, model  # every free model is resting: the chosen one says so itself
        if (model.id, new.id) not in self.stood_in:
            self.stood_in.add((model.id, new.id))
            self._notice("model", freemodels.label(pid, model, new))
        return freemodels.ref_for(ref, new), new

    def _fall_back(self, current: dict, why: str) -> bool:
        """The thread's model cannot go on (its provider failed for good, or it declined): the rest of this run goes to
        the fallback model from Settings, once. The thread's own choice is not changed."""
        chosen = (self.engine.settings().get("agent") or {}).get("fallbackModel")
        if self.fallback or self.abort.is_set() or not isinstance(chosen, dict) or not chosen.get("providerID") or not chosen.get("id"):
            return False
        ref = {"providerID": chosen["providerID"], "id": chosen["id"]}
        if (current.get("providerID"), current.get("id")) == (ref["providerID"], ref["id"]):
            return False
        try:
            _, model = self.engine.resolve_model(ref)
        except Exception as err:
            log.info("the fallback model cannot be used: %s", err)
            return False
        self.fallback = ref
        self._notice("model", f"{why}. The rest of this run goes to your fallback model, {model.name}")
        return True

    def _waits_offline(self) -> bool:
        return ((self.engine.settings().get("agent") or {}).get("waitOffline", True)) is not False

    def _check_loop(self, msg: dict, calls: list[ToolCall]) -> bool:
        """After a step: tell a model that keeps repeating itself to change course, and stop it if it still does.
        True = stop the run."""
        text = "\n\n".join(p.get("text", "") for p in msg.get("content", []) if p.get("type") == "text")
        got = {p["id"]: "\n".join(c.get("text", "") for c in (p.get("state") or {}).get("content") or [] if c.get("type") == "text")
               for p in msg.get("content", []) if p.get("type") == "tool"}
        verdict = self.loops.step(text, [(c.name, c.input) for c in calls], [got.get(c.id, "") for c in calls])
        if not verdict:
            return False
        if verdict[0] == "note":
            self._notice("loop", "The model was repeating the same step. AFH told it to try something else.", verdict[1])
            return False
        self._notice("loop", "Stopped: the model kept repeating the same step. Send a message to continue.")
        return True

    # ---- main loop ---------------------------------------------------------------------

    async def run(self) -> None:
        e = self.engine
        store = e.store
        self.emit("session.execution.started")
        store.touch(self.sid)
        failed = False
        self.step_saved = False
        try:
            agent = e.agent_for(self.session)
            gate = e.gate_for(self.session, agent)
            self.gate = gate  # the engine hands it new rules when the thread's mode changes in the middle of the run
            max_steps = int((e.settings().get("agent") or {}).get("maxSteps") or MAX_STEPS)
            for step in range(max_steps):
                if self.abort.is_set():
                    raise Interrupted()
                await self.hold()  # paused: notes sent meanwhile are read when it goes on
                self.step_saved = False
                self.take_notes()
                e.check_budget(self.session)
                await e.maybe_compact(self.session, agent)  # also mid-run: long tool chains can outgrow the window
                model_ref = e.model_ref_for(self.session, agent)
                provider, model = e.resolve_model(model_ref)
                model_ref, model = self._free_model(provider, model_ref, model)  # a free model at its limit: another one stands in
                if self.fallback:
                    model_ref = self.fallback
                    provider, model = e.resolve_model(model_ref)
                from . import accounts as accountsmod

                provider = await accountsmod.before_step(e, self, provider, model.id)  # another account when this one is near its limit
                msg = {"id": new_id("msg"), "type": "assistant", "agent": agent.id, "model": model_ref, "content": [], "time": {"created": now_ms()}}
                if provider.config.account_id and len(accountsmod.pool(provider.config.id)[1]) > 1:
                    msg["account"] = {"id": provider.config.account_id, "label": provider.config.account_label}
                store.add_message(self.sid, msg)
                self.step_saved = True
                self.msg = msg
                self.emit("session.step.started", assistantMessageID=msg["id"], agent=agent.id, model=model_ref, started=msg["time"]["created"])
                tools = e.tools_for(self.session, agent)
                system = e.system_prompt_for(self.session, agent)
                if PLUGINS.has("system_prompt"):
                    changed = await PLUGINS.chain("system_prompt", system, self._plugin_info(agent, model_ref))
                    if isinstance(changed, str):
                        system = changed
                history = to_chat(store.list_messages(self.sid)[:-1], vision="image" in (model.input or []))
                web = chatctx.is_web(provider)
                overhead = ""
                if web:
                    # A new ChatGPT chat per request: no cache to keep, and a request over the real window
                    # silently loses its oldest messages, so it is made to fit here (normally it already does).
                    overhead = chatctx.overhead_text(system, self._specs(tools) if model.tools else [])
                    e.overhead[self.sid] = chatctx.count_text(overhead)
                    fitted = chatctx.fit_request(history, overhead, model.context)
                    if fitted["cut"]:
                        msg["cutOutputs"] = fitted["cut"]
                    if fitted["leftOut"]:
                        msg["leftOut"] = fitted["leftOut"]
                else:
                    pruned = prune_history(history, model.context, system, e.pruned.setdefault(self.sid, set()))
                    if pruned:
                        msg["pruned"] = pruned
                    left_out = fit_history(history, model.context, system)
                    if left_out:
                        msg["leftOut"] = left_out
                final = step == max_steps - 1
                if final:
                    # The last step a run gets: no more work, a summary instead of stopping mid-task in silence.
                    history.append(ChatMessage("user", MAX_STEPS_NOTE))
                req = ChatRequest(model=model.id, system=system, messages=history,
                                  tools=self._specs(tools) if model.tools else [], variant=model_ref.get("variant") or None, max_tokens=min(model.output, self.stalls.max_tokens),
                                  reasoning=model.reasoning)
                if PLUGINS.has("request"):
                    changed = await PLUGINS.chain("request", req, self._plugin_info(agent, model_ref))
                    if isinstance(changed, ChatRequest):
                        req = changed
                try:
                    tool_calls = await self._stream_step(provider, req, msg, model, model_ref)
                except AccountSwitch:
                    continue  # the same step again; before_step picks the next account
                except ModelSwitch:
                    continue  # the same step again; _free_model picks the next free model
                except ContextOverflow as over:
                    if web:
                        # ChatGPT (chat) said too long anyway: its window is smaller than AFH thought. Remember
                        # that, summarise, and send the step again (each request is a new chat, so a shorter
                        # thread is all it takes).
                        sent = chatctx.load(*chatctx.size(history, overhead), model.context)
                        window = chatctx.learn_window(e, model_ref, model, sent)
                        self._notice("overflow", f"The conversation was too long for {model.name} (about {sent:,} tokens; "
                                                 f"it takes about {window:,}). Compacting and trying again")
                    else:
                        # The API refused the request as longer than the model's window (AFH's estimate was low:
                        # code and other scripts take more tokens per character). Summarise and send it again.
                        self._notice("overflow", f"The conversation was too long for {model.name}. Compacting and trying again")
                    if not await e.maybe_compact(self.session, agent, force=True) and not web:
                        # nothing older to summarise (one huge request or tool output): sending it again would only
                        # be refused again, so the run stops with the provider's own words.
                        raise ProviderError(over.ev)
                    continue
                if self.abort.is_set():
                    raise Interrupted()
                if final:
                    for p in msg["content"]:  # it was told tools are off: whatever it called anyway is not run
                        if p.get("type") == "tool" and p.get("state", {}).get("status") == "pending":
                            p["state"] = {"status": "error", "input": p["state"].get("input") or {}, "content": [],
                                          "error": {"type": "ToolError", "message": "Not run: the run reached its step limit"}}
                            self.emit("session.tool.failed", assistantMessageID=msg["id"], id=p["id"], error=p["state"]["error"], content=[], metadata={}, executed=False)
                    store.save_message(self.sid, msg)
                    self.emit("session.notice", kind="limit", label=f"Stopped after {max_steps} steps (the per-run limit) — send a message to continue")
                    break
                if not tool_calls:
                    if self.queued:
                        continue  # a note arrived while answering: go around once more so the model reads it
                    stalled = self.stalls.check(msg, worked=self.work_steps > 0)
                    if stalled and msg.get("ending") == "refusal" and self._fall_back(model_ref, f"{model.name} declined to answer"):
                        continue
                    if stalled:
                        self._notice("stalled", stalled.label, stalled.text)
                        if stalled.text:
                            continue
                        break  # it keeps ending without an answer: say so, rather than just stop
                    nudge = await e.on_agent_stop(self, msg)
                    if nudge and not self.abort.is_set():
                        note = {"id": new_id("msg"), "type": "synthetic", "text": nudge["text"], "time": {"created": now_ms()},
                                "metadata": {"notice": nudge["kind"], "label": nudge.get("label", "")}}
                        store.add_message(self.sid, note)
                        self.emit("session.notice", kind=nudge["kind"], label=nudge.get("label", ""), message=note)
                        continue
                    break
                self.step_files = []
                if any(c.name not in ("todo", "goal") for c in tool_calls):
                    self.work_steps += 1
                self.stalls.progress(msg, tool_calls)
                if self.paused:  # paused while the model was answering: its tools wait too
                    store.save_message(self.sid, msg)
                    await self.hold()
                await self._run_tools(tool_calls, msg, tools, gate, agent)
                await self._diagnose(msg)
                store.save_message(self.sid, msg)
                if self._check_loop(msg, tool_calls):
                    break
                if self.answered and all(c.name in ("todo", "goal") for c in tool_calls) and not statemod.open_todos(e.todos(self.sid)):
                    # The model gave its answer (the provider marks it) and closed the list in the same reply.
                    # Called again, it only wrote that answer a second time.
                    break
            else:
                self.emit("session.notice", kind="limit", label=f"Stopped after {max_steps} steps (the per-run limit) — send a message to continue")
            self.emit("session.execution.succeeded")
        except (Interrupted, asyncio.CancelledError) as err:
            if isinstance(err, asyncio.CancelledError):
                if not self.abort.is_set():
                    raise  # cancelled from outside: AFH is shutting down
                asyncio.current_task().uncancel()
            self._mark_interrupted()
            self.emit("session.execution.interrupted")
        except ProviderError as err:
            failed = True
            self.emit("session.execution.failed", error=err.to_dict())
            self._keep_failure(err.to_dict())
        except BudgetExceeded as err:
            failed = True
            self.emit("session.execution.failed", error={"type": "Spending limit reached", "message": str(err)})
            self._keep_failure({"type": "Spending limit reached", "message": str(err)})
        except Exception as err:  # a bug in the engine: surface it, don't hang the thread
            failed = True
            log.exception("run failed")
            self.emit("session.execution.failed", error={"type": type(err).__name__, "message": str(err)})
            self._keep_failure({"type": type(err).__name__, "message": str(err)})
        finally:
            store.touch(self.sid, idle=True)
            e.runs.pop(self.sid, None)
            if vaultmod._FORGET:  # a secret went into the vault in this run: its value leaves the stored conversation
                try:
                    vaultmod.forget(e, self.sid)
                except Exception:
                    log.exception("vault forget")
            if getattr(e, "_computer", None):
                e._computer.clear(self.sid)  # hide the computer-use overlay the moment the run ends
            from .tools.chrome import CHROME

            CHROME.run_ended(self.sid)  # and the glow in the user's browser
            for req in [r for r in e.pending.values() if r.session_id == self.sid]:
                req.reply("reject", "The run ended")
        if not failed:
            await e.after_run(self.session)

    def _keep_failure(self, error: dict) -> None:
        """A run that failed before its reply was written (no model, a spending limit, a sign-in that ended) leaves that
        failure in the thread, so a reload, the agent's chat and the phone all show why nothing came back."""
        if getattr(self, "step_saved", True):
            return
        try:
            self.engine.store.add_message(self.sid, {"id": new_id("msg"), "type": "assistant", "agent": "", "model": None, "content": [],
                                                     "error": error, "time": {"created": now_ms(), "completed": now_ms()}})
        except Exception:  # the failure itself was already reported live
            log.debug("could not keep the failure", exc_info=True)

    async def _stream_step(self, provider, req: ChatRequest, msg: dict, model, model_ref: dict | None = None) -> list[ToolCall]:
        """One model call with retries. Fills msg.content in place and persists it. Returns tool calls to run."""
        store = self.engine.store
        attempt = 0
        repeated = 0  # times this step's reply was cut for repeating itself
        waited = False  # this step has already waited for the connection to come back
        while True:
            attempt += 1
            parts_by_tool: dict[str, dict] = {}
            text_part = reasoning_part = None
            tokens = {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
            finish = "stop"
            self.answered = False
            tool_calls: list[ToolCall] = []
            ordinal = {"text": 0, "reasoning": 0}
            msg["content"] = []
            msg.pop("replay", None)
            first = True
            began = time.monotonic()
            looked: dict[int, int] = {}  # part -> its length when it was last checked for repetition
            stream = provider.stream(req)
            try:
                async for ev in stream:
                    if self.abort.is_set():
                        raise Interrupted()
                    t = ev["type"]
                    if first and t != "error":
                        first = False
                        msg["time"]["streamed"] = now_ms()
                    if t == "text.delta":
                        if text_part is None or text_part.get("_closed"):
                            if text_part is not None:
                                ordinal["text"] += 1
                            text_part = {"type": "text", "text": "", "ordinal": ordinal["text"]}
                            msg["content"].append(text_part)
                            self.emit("session.text.started", assistantMessageID=msg["id"], ordinal=ordinal["text"])
                        if reasoning_part and not reasoning_part.get("_closed"):
                            self._close(reasoning_part, msg)
                        text_part["text"] += ev["text"]
                        self.emit("session.text.delta", assistantMessageID=msg["id"], ordinal=text_part["ordinal"], delta=ev["text"])
                    elif t == "reasoning.delta":
                        if reasoning_part is None or reasoning_part.get("_closed"):
                            if reasoning_part is not None:
                                ordinal["reasoning"] += 1
                            reasoning_part = {"type": "reasoning", "text": "", "ordinal": ordinal["reasoning"], "time": {"created": now_ms()}}
                            msg["content"].append(reasoning_part)
                            self.emit("session.reasoning.started", assistantMessageID=msg["id"], ordinal=ordinal["reasoning"])
                        reasoning_part["text"] += ev["text"]
                        self.emit("session.reasoning.delta", assistantMessageID=msg["id"], ordinal=reasoning_part["ordinal"], delta=ev["text"])
                    elif t == "reasoning.item":
                        # The model's own reasoning, encrypted, to send back with this message next step: without it a
                        # Responses model (GPT-5.x, Codex) starts every step from zero and repeats itself. Kept in the thread
                        # with who made it, since only the same model and account can read it.
                        msg.setdefault("replay", []).append({"provider": provider.config.id, "model": model.id,
                                                             "account": provider.config.account_id or "", "at": len(tool_calls), "item": ev["item"]})
                    elif t == "tool.start":
                        for p in (text_part, reasoning_part):
                            if p and not p.get("_closed"):
                                self._close(p, msg)
                        part = {"type": "tool", "id": ev["id"], "name": ev["name"], "state": {"status": "streaming", "input": ""}, "time": {"created": now_ms()}}
                        parts_by_tool[ev["id"]] = part
                        msg["content"].append(part)
                        self.emit("session.tool.input.started", assistantMessageID=msg["id"], id=ev["id"], name=ev["name"])
                    elif t == "tool.delta":
                        part = parts_by_tool.get(ev["id"])
                        if part is not None:
                            part["state"]["input"] += ev["text"]
                            self.emit("session.tool.input.delta", assistantMessageID=msg["id"], id=ev["id"], delta=ev["text"])
                    elif t == "tool.end":
                        part = parts_by_tool.get(ev["id"])
                        if part is None:
                            part = {"type": "tool", "id": ev["id"], "name": ev["name"], "state": {}, "time": {"created": now_ms()}}
                            parts_by_tool[ev["id"]] = part
                            msg["content"].append(part)
                            self.emit("session.tool.input.started", assistantMessageID=msg["id"], id=ev["id"], name=ev["name"])
                        raw = ev.get("raw") or (part["state"].get("input") if isinstance(part["state"].get("input"), str) else "")
                        inp = ev.get("input")
                        if inp is None:
                            try:
                                inp = json.loads(raw) if raw.strip() else {}
                            except json.JSONDecodeError:
                                inp = {"_raw": raw}
                        part["state"] = {"status": "pending", "input": inp}
                        if ev.get("signature"):  # the model wants this back with the call; kept in the thread so a restart doesn't lose it
                            part["signature"] = ev["signature"]
                        self.emit("session.tool.input.ended", assistantMessageID=msg["id"], id=ev["id"], text=raw)
                        tool_calls.append(ToolCall(ev["id"], ev["name"], inp))
                    elif t == "usage":
                        tokens = {"input": ev.get("input", 0), "output": ev.get("output", 0), "reasoning": ev.get("reasoning", 0),
                                  "cache": {"read": ev.get("cache_read", 0), "write": ev.get("cache_write", 0)}}
                    elif t == "served":
                        # which model the backend actually served (ChatGPT web lane): proof of the real model
                        msg["served"] = {"slug": ev.get("slug"), "experience": ev.get("experience")}
                        self.emit("session.served", assistantMessageID=msg["id"], slug=ev.get("slug"), experience=ev.get("experience"))
                    elif t == "finish":
                        finish = ev.get("reason", "stop")
                        self.answered = bool(ev.get("answer"))
                    elif t == "error":
                        raise ProviderError(ev)
                    if t in ("text.delta", "reasoning.delta"):
                        part = text_part if t == "text.delta" else reasoning_part
                        if part is not None and not part.get("_closed") and len(part["text"]) - looked.get(id(part), 0) >= repeatsmod.CHECK_EVERY:
                            looked[id(part)] = len(part["text"])
                            hit = repeatsmod.stuck(part["text"])
                            if hit:
                                raise Repeating(part, *hit)
                break
            except Repeating as rep:
                # The reply is stuck on itself (engine/repeats.py): the stream is cut here rather than left to run
                # into the output limit. Once per step the model is told and asked again; a second time, what came
                # before the repetition is kept and the run stops with the reason.
                closer = getattr(stream, "aclose", None)
                if closer:
                    try:
                        await closer()
                    except Exception as err:  # the stream is being thrown away anyway
                        log.info("closing a stuck stream: %s", err)
                what = repeatsmod.shown(rep.unit)
                if repeated == 0:
                    repeated = 1
                    attempt -= 1
                    error = {"type": "repeating", "message": f"The model got stuck repeating itself (\"{what}\"). AFH cut the reply and asked again"}
                    msg.setdefault("retries", []).append({"attempt": attempt + 1, "error": error, "time": now_ms()})
                    msg["content"] = []
                    store.save_message(self.sid, msg)
                    req = dataclasses.replace(req, messages=[*req.messages, ChatMessage("user", repeatsmod.NOTE.format(unit=what))])
                    self.emit("session.retry.scheduled", assistantMessageID=msg["id"], attempt=attempt + 1, error=error, delay=0)
                    continue
                rep.part["text"] = rep.part["text"][: rep.start + len(rep.unit)].rstrip()
                msg["content"] = [p for p in msg["content"] if p.get("type") != "tool"]  # a call it was writing meanwhile is not run
                tool_calls = []
                finish = "repeating"
                break
            except ProviderError as err:
                status = err.ev.get("status")
                from . import accounts as accountsmod

                if not self.abort.is_set() and accountsmod.on_refusal(provider, err.ev):
                    # This account is used up and another one can take over: drop the attempt (it
                    # has nothing the model said) and run the step again on the next account.
                    msg["content"] = []
                    msg["finish"] = "switched"
                    msg["time"]["completed"] = now_ms()
                    store.save_message(self.sid, msg)
                    self.emit("session.step.ended", assistantMessageID=msg["id"], finish="switched", tokens=None, cost=None)
                    raise AccountSwitch() from err
                if not self.abort.is_set() and freemodels.applies(provider) and (until := freemodels.refused(err.ev)):
                    # A free model at its limit (or gone from its gateway for now): it rests, and when another free
                    # model can take over, the attempt is dropped and the step goes out again on that one.
                    pid = provider.config.id
                    freemodels.rest(pid, model.id, until, left=freemodels.is_gone(err.ev))
                    if freemodels.another(self.engine, pid, model, images="image" in (model.input or [])):
                        msg["content"] = []
                        msg["finish"] = "switched"
                        msg["time"]["completed"] = now_ms()
                        store.save_message(self.sid, msg)
                        self.emit("session.step.ended", assistantMessageID=msg["id"], finish="switched", tokens=None, cost=None)
                        raise ModelSwitch() from err
                overflow = chatctx.is_overflow(err.ev) if chatctx.is_web(provider) else is_context_overflow(err.ev)
                if not self.abort.is_set() and overflow and self.overflows < chatctx.OVERFLOW_TRIES:
                    self.overflows += 1
                    msg["content"] = []
                    msg["finish"] = "overflow"
                    msg["time"]["completed"] = now_ms()
                    store.save_message(self.sid, msg)
                    self.emit("session.step.ended", assistantMessageID=msg["id"], finish="overflow", tokens=None, cost=None)
                    raise ContextOverflow(err.ev) from err
                network = err.ev.get("kind") == "network"
                kind, _ = limitsmod.classify(err.ev)
                text = f"{err.ev.get('message') or ''} {err.ev.get('response') or ''}".lower()
                # How long the server asked to wait (retry-after, a reset time in the error). A wait past the cap is a
                # limit that lifts later: say so now instead of retrying in vain.
                asked = 0.0 if network else max(0.0, limitsmod.reset_time(err.ev) - time.time())
                # A used-up plan or quota (no point in retrying), told apart from a per-minute rate limit ("Rate limit
                # reached for … requests per min" is OpenAI's rate limit) and from a limit the server says lifts soon.
                plan = kind == "used_up" and not asked and (status == 402 or (
                    limitsmod._plan_words(text) and not any(w in text for w in limitsmod._RATE)))
                retryable = network or kind == "overloaded" or (status in RETRYABLE and not plan) or bool(
                    err.ev.get("kind") == "stream" and TEMPORARY.search(err.ev.get("message") or ""))
                if asked > RETRY_WAIT_MAX:
                    retryable = False
                # A dropped connection (Wi-Fi, DNS, a VPN reconnecting) usually comes back within a minute or two: keep
                # trying for about 2.5 minutes instead of letting a long task die. Server errors get a shorter window.
                limit = NETWORK_ATTEMPTS if network else HTTP_ATTEMPTS
                if network and attempt >= 2 and not waited and not self.abort.is_set() and self._waits_offline():
                    # The provider cannot be reached at all (the computer is offline, the Wi-Fi is coming back): retrying
                    # every few seconds runs out in two and a half minutes. Wait for the connection itself, once per step.
                    url = getattr(provider.config, "base_url", "") or ""
                    if not await repeatsmod.reachable(url):
                        waited = True
                        msg["content"] = []
                        store.save_message(self.sid, msg)
                        self._notice("offline", f"No connection to {provider.config.name}. AFH is waiting for it to come back "
                                                f"(up to {repeatsmod.OFFLINE_WAIT // 60} minutes) and will carry on by itself")
                        if await repeatsmod.wait_for(url):
                            self._notice("offline", "The connection is back. Carrying on")
                            attempt = 0
                            continue
                will_retry = retryable and attempt < limit and not self.abort.is_set()
                if not self.abort.is_set():  # only if the user turned reports on, and never the usual limits and sign-ins
                    reports.provider_error(provider, model, err.ev, attempt=attempt, final=not will_retry,
                                           elapsed_ms=int((time.monotonic() - began) * 1000), streamed=not first)
                if will_retry:
                    # 2, 4, 8, 10 s (30 s for the network), a little jitter so parallel runs don't retry in step, and
                    # never sooner than the server asked
                    delay = round(max(min(30 if network else 10, 2 ** attempt) * random.uniform(1.0, 1.2), asked), 1)
                    # Kept on the message, so the note stays where it happened (above the retried reply).
                    msg.setdefault("retries", []).append({"attempt": attempt, "error": err.to_dict(), "time": now_ms()})
                    msg["content"] = []
                    store.save_message(self.sid, msg)
                    self.emit("session.retry.scheduled", assistantMessageID=msg["id"], attempt=attempt, error=err.to_dict(), delay=delay)
                    await asyncio.sleep(delay)
                    continue
                if model_ref and self._fall_back(model_ref, f"{model.name} could not answer ({(err.ev.get('message') or 'provider error')[:120]})"):
                    msg["content"] = []
                    msg["finish"] = "switched"
                    msg["time"]["completed"] = now_ms()
                    store.save_message(self.sid, msg)
                    self.emit("session.step.ended", assistantMessageID=msg["id"], finish="switched", tokens=None, cost=None)
                    raise ModelSwitch() from err
                msg["error"] = err.to_dict()
                msg["finish"] = "error"
                msg["time"]["completed"] = now_ms()
                store.save_message(self.sid, msg)
                self.emit("session.step.failed", assistantMessageID=msg["id"], error=err.to_dict())
                raise
        if not msg["content"] and not tool_calls and finish == "stop" and not self.abort.is_set() and not self.stalls.spoke:
            # the call "succeeded" with nothing in it: no text, no thinking, no tool call (after an answer and a
            # to-do update, an empty step is the model ending its turn, not a fault)
            reports.provider_error(provider, model, {"kind": "empty", "status": 200, "message": "The model answered with an empty reply",
                                                     "response": f"finish={finish} output_tokens={tokens.get('output', 0)}"},
                                   attempt=attempt, final=True, elapsed_ms=int((time.monotonic() - began) * 1000), streamed=not first)
        for p in (text_part, reasoning_part):
            if p and not p.get("_closed"):
                self._close(p, msg)
        for p in msg["content"]:
            p.pop("_closed", None)
            if p.get("type") == "tool" and p["state"].get("status") == "streaming":  # the reply ended in the middle of the call
                p["state"] = {"status": "error", "input": {}, "error": {"type": "ToolError", "message": CUT_CALL}, "content": []}
                self.emit("session.tool.failed", assistantMessageID=msg["id"], id=p["id"], error=p["state"]["error"], content=[], metadata={}, executed=False)
        if finish in ("length", "cut", "malformed", "refusal", "repeating"):
            msg["ending"] = finish
        msg["tokens"] = tokens
        msg["finish"] = "tool-calls" if tool_calls else finish
        msg["time"]["completed"] = now_ms()
        cost = None
        try:
            from .pricing import cost_of

            cost = cost_of(tokens, self.engine.price_for(model_ref))
        except Exception as err:  # pricing must never break a run
            log.info("cost: %s", err)
        if cost is not None:
            msg["cost"] = cost
        store.save_message(self.sid, msg)
        self.engine.add_usage(self.sid, tokens, cost)
        self.emit("session.step.ended", assistantMessageID=msg["id"], finish=msg["finish"], tokens=tokens, cost=cost)
        s = self.engine.store.get_session(self.sid) or {}
        self.emit("session.usage.updated", tokens=s.get("tokens"), cost=s.get("cost", 0))
        return tool_calls

    def _close(self, part: dict, msg: dict) -> None:
        part["_closed"] = True
        if part["type"] == "reasoning":
            part.setdefault("time", {})["completed"] = now_ms()
            self.emit("session.reasoning.ended", assistantMessageID=msg["id"], ordinal=part["ordinal"], text=part["text"])
        else:
            self.emit("session.text.ended", assistantMessageID=msg["id"], ordinal=part["ordinal"], text=part["text"])

    async def _run_tools(self, calls: list[ToolCall], msg: dict, tools, gate, agent) -> None:
        """Run a reply's tool calls in order; consecutive read-only calls (and delegations) run together."""
        i = 0
        while i < len(calls):
            if self.abort.is_set():
                raise Interrupted()
            group = [calls[i]]
            if calls[i].name in PARALLEL_SAFE:
                while i + len(group) < len(calls) and calls[i + len(group)].name in PARALLEL_SAFE:
                    group.append(calls[i + len(group)])
            if len(group) == 1:
                await self._run_tool(group[0], msg, tools, gate, agent)
            else:
                results = await asyncio.gather(*(self._run_tool(c, msg, tools, gate, agent) for c in group), return_exceptions=True)
                for r in results:
                    if isinstance(r, asyncio.CancelledError):
                        raise r
                    if isinstance(r, BaseException):
                        log.error("parallel tool failed: %r", r)
            i += len(group)

    async def _run_tool(self, call: ToolCall, msg: dict, tools, gate, agent) -> None:
        part = next((p for p in msg["content"] if p.get("type") == "tool" and p["id"] == call.id), None)
        if part is None:
            return
        tool, renamed = toolfix.resolve(call.name, tools)
        called_as = call.name
        if renamed:  # kept under the real name: the card shows the right tool, and the history names a tool that exists
            call.name = part["name"] = tool.spec.name
        why, call.input = stepsmod.take_why(call.input) if self._rafiq() else ("", call.input)
        if tool is not None and "_raw" not in call.input:
            call.input = toolfix.repair_input(tool, call.input)  # "20" for a number, "false" for a boolean, ...
        # what the step is for, in the model's own words: shown live, and kept with the step (the history shows the model
        # its own examples), but the tool itself never gets it
        shown = {**call.input, stepsmod.WHY: why} if why and isinstance(call.input, dict) else call.input
        part["state"] = {"status": "running", "input": shown, "metadata": {}}
        self.emit("session.tool.called", assistantMessageID=msg["id"], id=call.id, input=call.input, executed=False)
        started = time.time()
        settings = self.engine.settings()
        directory = self.session["location"]["directory"]
        hook_runs: list[dict] = []
        if tool is None:
            result = ToolResult(text=f"Unknown tool '{call.name}'. Available tools: {', '.join(t.spec.name for t in tools)}", is_error=True)
        elif "_raw" in call.input:
            result = ToolResult(text=CUT_CALL if msg.get("ending") in ("length", "cut") else "The tool arguments were not valid JSON. Try again with well-formed arguments.", is_error=True)
        else:
            blocked = None
            if PLUGINS.has("tool_before"):
                verdict = await PLUGINS.tool_before({"tool": call.name, "input": call.input}, self._plugin_info(agent, None, call_id=call.id))
                if verdict.get("block"):
                    blocked = {"name": f"plugin {verdict['plugin']}", "output": verdict["block"]}
                else:
                    call.input = part["state"]["input"] = verdict["input"]
                    shown = {**call.input, stepsmod.WHY: why} if why and isinstance(call.input, dict) else call.input
            pre = hookmod.hooks_for(settings, "pre_tool", call.name) if not blocked else []
            if pre:
                payload = {"event": "pre_tool", "tool": call.name, "input": call.input, "files": hookmod.files_of(call.input), "sessionID": self.sid, "project": directory}
                runs = await hookmod.run_all(pre, payload, directory, settings.get("shell"))
                hook_runs += [{**r, "event": "pre_tool"} for r in runs]
                blocked = next((r for r in runs if r["code"] == hookmod.BLOCK_CODE), None)
            if blocked:
                result = ToolResult(text=f"Blocked by the user's hook '{blocked['name']}': {blocked['output'] or 'no reason given'}", is_error=True, metadata={"blockedBy": blocked["name"]})
            else:
                # Rafiq's vault: {{vault:name}} in the input becomes the value only for the tool, and the value never comes back
                secrets: dict = {}
                names = vaultmod.refs(call.input)
                ctx = ToolContext(session_id=self.sid, message_id=msg["id"], directory=directory, permissions=_Unseen(gate, secrets),
                                  snapshots=self.engine.snapshots_for(self.sid, msg["id"]),
                                  emit=lambda t, d: self.emit(t, assistantMessageID=msg["id"], id=call.id, **(vaultmod.scrub(d, secrets) if secrets else d)),
                                  settings=settings, read_only=self.engine.is_read_only(self.session, agent), jobs=self.engine.jobs, engine=self.engine)
                try:
                    await guard_guest(self.engine, self.session, self.sid, gate, call.name, call.input, self.__dict__.setdefault("_guest_ok", set()))
                    run_input = await vault_input(self.engine, self.session, self.sid, gate, call.name, call.input, secrets) if names else call.input
                    result = await tool.run(ctx, run_input)
                except PermissionDenied as err:
                    result = ToolResult(text=f"The user did not allow this action. {err.message}".strip(), is_error=True, metadata={"rejected": True})
                except asyncio.CancelledError:
                    raise
                except Exception as err:
                    log.exception("tool %s failed", call.name)
                    result = ToolResult(text=f"{type(err).__name__}: {err}", is_error=True)
                if not result.is_error:
                    changed = [self._abs(f.file, directory) for f in result.files if f.status != "deleted"]
                    self.step_files += [(call.id, p) for p in changed]
                    post = hookmod.hooks_for(settings, "post_tool", call.name)
                    if post:
                        payload = {"event": "post_tool", "tool": call.name, "input": call.input, "files": hookmod.files_of(call.input, changed), "sessionID": self.sid,
                                   "project": directory, "output": result.text[:20_000]}
                        runs = await hookmod.run_all(post, payload, directory, settings.get("shell"))
                        hook_runs += [{**r, "event": "post_tool"} for r in runs]
                        notes = [f"[Hook '{r['name']}' exited {r['code']}]\n{r['output']}".rstrip() if r["code"] != 0 else f"[Hook '{r['name']}']\n{r['output']}"
                                 for r in runs if r["output"] or r["code"] != 0]
                        if notes:
                            result.text = result.text + "\n\n" + "\n\n".join(notes)
                if PLUGINS.has("tool_after"):
                    result = await PLUGINS.tool_after(result, {"tool": call.name, "input": call.input}, self._plugin_info(agent, None, call_id=call.id))
                if secrets:
                    result.text = vaultmod.scrub(result.text, secrets)
                    result.metadata = vaultmod.scrub(result.metadata, secrets)
        meta = dict(result.metadata)
        if tool is not None and tool.spec.name not in toolfix.UNCAPPED:
            result.text, saved = toolfix.cap(result.text, call.id)
            if saved:
                meta["outputPath"] = saved
                result.truncated = True
        if renamed:
            result.text = renamed + "\n\n" + result.text
            meta["calledAs"] = called_as
        if hook_runs:
            meta["hooks"] = [{k: r[k] for k in ("name", "event", "code", "output", "ms")} for r in hook_runs]
        if result.files:
            meta["files"] = [f.to_dict() for f in result.files]
        meta["duration_ms"] = int((time.time() - started) * 1000)
        content = [{"type": "text", "text": result.text}] + [{"type": "image", "uri": u} for u in result.images]
        if result.is_error:
            part["state"] = {"status": "error", "input": shown, "error": {"type": "ToolError", "message": result.text[:500]}, "content": content, "metadata": meta}
            self.emit("session.tool.failed", assistantMessageID=msg["id"], id=call.id, error=part["state"]["error"], content=content, metadata=meta, executed=True)
        else:
            part["state"] = {"status": "completed", "input": shown, "content": content, "metadata": meta}
            self.emit("session.tool.success", assistantMessageID=msg["id"], id=call.id, content=content, metadata=meta, executed=True)
        self.engine.store.save_message(self.sid, msg)

    def _rafiq(self) -> bool:
        return ((self.session.get("metadata") or {}).get("afh") or {}).get("origin") == "agent"

    def _specs(self, tools: list) -> list:
        """The tools as the model sees them. Rafiq's each take an optional `why`: the step in his own words, live."""
        return [stepsmod.with_why(t.spec) for t in tools] if self._rafiq() else [t.spec for t in tools]

    def _plugin_info(self, agent: Any, model_ref: dict | None, **more: Any) -> dict:
        """What a plugin hook is told about where it runs."""
        return {"session": self.session, "sessionID": self.sid, "directory": self.session["location"]["directory"], "agent": getattr(agent, "id", None),
                "model": model_ref or (self.msg or {}).get("model"), "engine": self.engine, **more}

    @staticmethod
    def _abs(file: str, directory: str) -> str:
        return file if os.path.isabs(file) else os.path.normpath(os.path.join(directory, file))

    async def _diagnose(self, msg: dict) -> None:
        """After a step that changed files: check them and append any problems to the last edit's result."""
        if not self.step_files or self.abort.is_set():
            return
        settings = self.engine.settings()
        directory = self.session["location"]["directory"]
        paths = list(dict.fromkeys(p for _, p in self.step_files))
        try:
            results = await diagmod.check_files(paths, directory, settings)
        except Exception as err:
            log.warning("diagnostics failed: %s", err)
            return
        if not results:
            return
        parts = {p["id"]: p for p in msg["content"] if p.get("type") == "tool" and p.get("state", {}).get("status") == "completed"}
        last_id = next((cid for cid, _ in reversed(self.step_files) if cid in parts), None)
        if last_id is None:
            return
        # Each edit card shows the checks of its own files; the model gets one report, on the last edit.
        for cid in dict.fromkeys(cid for cid, _ in self.step_files):
            part = parts.get(cid)
            if part is None:
                continue
            mine = {_norm(diagmod._rel(p, directory)) for c, p in self.step_files if c == cid}
            own = [r for r in results if any(_norm(f) in mine for f in r["files"])]
            st = part["state"]
            if own:
                st.setdefault("metadata", {})["diagnostics"] = diagmod.summary(own)
            if cid == last_id and st.get("content"):
                st["content"][0]["text"] = st["content"][0]["text"] + diagmod.report(results)
            if own or cid == last_id:
                self.emit("session.tool.success", assistantMessageID=msg["id"], id=cid, content=st["content"], metadata=st.get("metadata", {}), executed=True)
        self.engine.store.save_message(self.sid, msg)

    def _mark_interrupted(self) -> None:
        m = self.msg  # the step in hand, with what was written before the stop
        if m is None:
            return
        for p in m.get("content", []):
            p.pop("_closed", None)
            if p.get("type") == "tool" and p.get("state", {}).get("status") in ("streaming", "pending", "running"):
                p["state"] = {"status": "error", "input": p["state"].get("input") or {}, "error": {"type": "aborted", "message": "Interrupted"}, "content": []}
                self.emit("session.tool.failed", assistantMessageID=m["id"], id=p["id"], error=p["state"]["error"], content=[], metadata={}, executed=False)
        if not m.get("time", {}).get("completed"):
            m["error"] = {"type": "aborted", "message": "Step interrupted"}
            m["finish"] = "error"
            m["time"]["completed"] = now_ms()
        self.engine.store.save_message(self.sid, m)
