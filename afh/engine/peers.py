"""Your other computers: a thread hands a task to another AFH on the same account and gets its result back.

Every AFH signed in to the user's AFH account is a computer on it (afh/cloud.py keeps one outgoing socket to the
relay). One of them may be the user's always-on agent: an AFH on a server, with its own machine, its own IP and
its own browser. This module is both ends of handing it work:

* the asking side, the ``agent`` tool: list the account's other computers, send one a task, check on it, write
  to it, stop it. The task is a normal thread on the other computer, so the user can open it there or from the
  phone, and when it ends its report is added to the thread that asked (which carries on if it was idle);
* the receiving side, ``/api/peer/*`` (afh/api.py): what another computer may ask of this one. It is reachable
  only through the relay's ``/relay/api/peer/`` path, where the asking computer proves itself with its own token
  and the relay says which computer it is. A peer can start a task here and follow the tasks it started,
  nothing else: no threads of the user's, no files, no settings. And only when this computer's own switch
  says it takes tasks (off until the user turns it on here; it cannot be turned on from afar).

Nothing here talks to a computer directly: requests ride the two sockets the computers already hold to the relay.
"""

from __future__ import annotations

import asyncio
import json
import logging
import platform
import time
from typing import TYPE_CHECKING, Any

import httpx

from .. import __version__, cloud, store
from . import permissions as perm
from .types import PermissionDenied, ToolContext, ToolResult, ToolSpec, event, new_id, now_ms

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.peers")

ACTION = "agent"
ORIGIN = "peer"  # the `origin` of a thread whose prompts another computer writes
MODES = ("ask", "full")  # how a task from another computer runs here: asking this computer's user, or on its own
ANSWER_LIMIT = 24_000  # characters of a report handed back in one go
WAIT_MOST = 600  # seconds one tool call may wait for a task
POLL = 3.0
WATCH_HOURS = 24
WAKES = 3  # idle threads a finished task may wake in a row before the user writes again
ENDED = ("done", "failed", "stopped")


class PeerError(Exception):
    """Something the model (or the asking computer) should be told in words."""


def workspace():
    return store.AFH_DIR / "agent"


# ---- this computer's switch -------------------------------------------------------------------


def config() -> dict:
    cfg = cloud.load().get("tasks") or {}
    return {"accept": bool(cfg.get("accept")), "mode": cfg.get("mode") if cfg.get("mode") in MODES else "ask"}


def set_config(accept: bool | None = None, mode: str | None = None) -> dict:
    cfg = cloud.load()
    tasks = dict(cfg.get("tasks") or {})
    if accept is not None:
        tasks["accept"] = bool(accept)
    if mode is not None:
        if mode not in MODES:
            raise ValueError(f"mode must be one of: {', '.join(MODES)}")
        tasks["mode"] = mode
    cfg["tasks"] = tasks
    cloud.save(cfg)
    return config()


# ---- the receiving side ---------------------------------------------------------------------------

FRAME = ("[This task was sent by the AFH on the user's computer \"{name}\", one of their own computers on the same AFH account. "
         "It was written by the model working there, not typed by the user here. Do it on THIS computer. End with a report of "
         "what you did and what you found, exact values included: the model that asked reads only that report, not your steps.]\n\n")


def peer_of(header: str | None) -> dict | None:
    """Who is asking, from the header afh/cloud.py sets for a request the relay marked as coming from a peer."""
    try:
        peer = json.loads(header or "")
    except ValueError:
        return None
    return {"id": str(peer["id"]), "name": str(peer.get("name") or "another computer")} if isinstance(peer, dict) and peer.get("id") else None


def info(engine: "Engine") -> dict:
    from .tools.registry import builtin_tools

    cfg = config()
    names = [t.spec.name for t in builtin_tools(engine.settings())]
    comp = cloud.load().get("computer") or {}
    return {"name": comp.get("name") or platform.node(), "version": __version__, "os": f"{platform.system()} {platform.release()}".strip(),
            "accept": cfg["accept"], "mode": cfg["mode"], "tools": names, "running": sum(1 for sid in engine.runs if _peer_meta(engine, sid))}


def _peer_meta(engine: "Engine", sid: str) -> dict | None:
    s = engine.store.get_session(sid)
    afh = ((s or {}).get("metadata") or {}).get("afh") or {}
    return afh.get("peer") if afh.get("origin") == ORIGIN and isinstance(afh.get("peer"), dict) else None


def _owned(engine: "Engine", peer: dict, sid: str) -> dict:
    """The task thread `sid`, if it is one this peer started. Every other thread does not exist for a peer."""
    meta = _peer_meta(engine, sid)
    if not meta or meta.get("id") != peer["id"]:
        raise KeyError(sid)
    return engine.store.get_session(sid)


async def start_task(engine: "Engine", peer: dict, body: dict) -> dict:
    cfg = config()
    if not cfg["accept"]:
        raise PermissionError(f"{info(engine)['name']} does not take tasks from your other computers. "
                              "Turn it on there: the account button at the bottom of the sidebar → Take tasks from my other computers.")
    text = str(body.get("task") or "").strip()
    if not text:
        raise ValueError("The task is empty")
    workspace().mkdir(parents=True, exist_ok=True)
    title = " ".join(str(body.get("title") or text.splitlines()[0]).split())[:80]
    s = engine.create_session(str(workspace()), title=title, mode=cfg["mode"], origin=ORIGIN)
    engine._patch_afh(s["id"], peer={"id": peer["id"], "name": peer["name"], "thread": str(body.get("thread") or "")[:80]})
    await engine.prompt(s["id"], FRAME.format(name=peer["name"]) + text)
    return view(engine, peer, s["id"])


def view(engine: "Engine", peer: dict, sid: str) -> dict:
    """Where a task stands, for the computer that sent it: its state, its report, and what it waits on here."""
    s = _owned(engine, peer, sid)
    msgs = engine.store.list_messages(sid)
    last_user = max((i for i, m in enumerate(msgs) if m.get("type") == "user"), default=-1)
    turn = [m for m in msgs[last_user + 1:] if m.get("type") == "assistant"]
    answer, error, steps, doing, stopped = "", "", 0, "", False
    for m in turn:
        text = "".join(p.get("text", "") for p in m.get("content") or [] if p.get("type") == "text").strip()
        if text:
            answer = text
        for p in m.get("content") or []:
            if p.get("type") == "tool":
                steps += 1
                doing = str(p.get("name") or "")
        err = m.get("error") if isinstance(m.get("error"), dict) else None
        stopped = bool(err) and err.get("type") == "aborted"  # stopped by a person or by AFH closing, not a failure of the work
        error = str(err.get("message") or "the step failed") if err and not stopped else ""
    running = engine.is_running(sid)
    waiting = [{"action": r.action, "resources": [str(x)[:200] for x in (r.resources or [])][:3]} for r in engine.pending.values() if r.session_id == sid]
    state = ("waiting" if waiting else "working") if running else "failed" if error else "stopped" if stopped else "done" if turn else "working"
    cut = len(answer) > ANSWER_LIMIT
    return {"id": sid, "title": s.get("title") or "", "state": state, "steps": steps, "doing": doing if running else "",
            "answer": answer[:ANSWER_LIMIT] if not running else "", "answerCut": cut and not running, "error": error if not running else "",
            "waiting": waiting, "updated": (s.get("time") or {}).get("updated")}


async def task_message(engine: "Engine", peer: dict, sid: str, text: str) -> dict:
    _owned(engine, peer, sid)
    if not str(text or "").strip():
        raise ValueError("The message is empty")
    await engine.prompt(sid, f"[From the model on \"{peer['name']}\" that sent this task:]\n\n{text}")
    return view(engine, peer, sid)


def task_stop(engine: "Engine", peer: dict, sid: str) -> dict:
    _owned(engine, peer, sid)
    engine.interrupt(sid)
    return view(engine, peer, sid)


# ---- the asking side: through the relay ------------------------------------------------------------


async def call(method: str, path: str, body: dict | None = None, timeout: float = 40.0) -> dict:
    cfg = cloud.load()
    token = (cfg.get("computer") or {}).get("token")
    if not token:
        raise PeerError("This computer is not signed in to an AFH account, so it has no other computers to reach "
                        "(the user signs in with the account button at the bottom of the sidebar).")
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.request(method, cloud.relay_url(cfg) + path, json=body, headers={"authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc:
        raise PeerError(f"Can't reach the AFH server ({type(exc).__name__}). Try again in a moment.") from None
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code == 404 and (not isinstance(data, dict) or "error" not in data):
        raise PeerError("The AFH server this account is on does not connect computers to each other yet (it needs an update).")
    if r.status_code >= 400:
        raise PeerError(str((data or {}).get("error") or f"The AFH server answered {r.status_code}"))
    return data if isinstance(data, dict) else {}


async def computers(details: bool = True) -> list[dict]:
    """The account's other computers; the ones that are online also say what they are and whether they take tasks."""
    rows = (await call("GET", "/relay/api/peers")).get("computers") or []

    async def describe(c: dict) -> dict:
        if not (details and c.get("online")):
            return c
        try:
            return {**c, "info": await call("GET", f"/relay/api/peer/{c['id']}/info", timeout=12)}
        except PeerError as exc:
            return {**c, "infoError": str(exc)}

    return list(await asyncio.gather(*(describe(c) for c in rows)))


def _pick(rows: list[dict], to: str) -> dict:
    """The computer a model means by an id or a name; with nothing said, the only one that can take a task."""
    to = (to or "").strip().casefold()
    if to:
        hit = [c for c in rows if c["id"].casefold() == to or c["name"].casefold() == to] or [c for c in rows if to in c["name"].casefold()]
        if len(hit) == 1:
            return hit[0]
        names = ", ".join(f'"{c["name"]}"' for c in rows) or "none"
        raise PeerError(f"No single computer matches \"{to}\". The account's other computers: {names}.")
    ready = [c for c in rows if c.get("online") and (c.get("info") or {}).get("accept")]
    agent = str((cloud.load().get("tasks") or {}).get("agent") or "")  # the computer the user calls their agent
    if len(ready) == 1 or any(c["id"] == agent for c in ready):
        return next((c for c in ready if c["id"] == agent), ready[0])
    if not rows:
        raise PeerError("This account has no other computer. The user adds one by installing AFH there and signing in to the same account.")
    if ready:
        raise PeerError("More than one computer can take it: say which with `to` (" + ", ".join(f'"{c["name"]}"' for c in ready) + ").")
    online = [c for c in rows if c.get("online")]
    if not online:
        raise PeerError("None of the user's other computers is online right now (" + ", ".join(f'"{c["name"]}"' for c in rows) + "). A task can only be sent while AFH is running there.")
    raise PeerError(", ".join(f'"{c["name"]}"' for c in online) + " is online but does not take tasks from other computers. The user turns that on there: "
                    "the account button at the bottom of the sidebar → Take tasks from my other computers.")


# ---- every task this computer has sent, and the watcher that brings each result back -----------------
#
# One list, in ~/.afh/agent-tasks.json: the tasks a thread sent with the `agent` tool (they carry the thread's
# id) and the ones the user sent from the Agent page (no thread). The page shows them all.

KEEP = 200


def _registry():
    return store.AFH_DIR / "agent-tasks.json"


def tasks() -> list[dict]:
    """Every sent task that is still remembered, oldest first."""
    try:
        rows = json.loads(_registry().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [t for t in rows if isinstance(t, dict) and t.get("id")] if isinstance(rows, list) else []


def find(tid: str) -> dict | None:
    return next((t for t in tasks() if t["id"] == tid), None)


def record(task: dict) -> dict:
    """Add a sent task, or update the one with this id."""
    rows = tasks()
    row = {**(next((t for t in rows if t["id"] == task["id"]), {})), **task, "updated": now_ms()}
    rows = [t for t in rows if t["id"] != task["id"]] + [row]
    _registry().parent.mkdir(parents=True, exist_ok=True)
    _registry().write_text(json.dumps(rows[-KEEP:], ensure_ascii=False), encoding="utf-8")
    return row


def forget(tid: str) -> None:
    rows = [t for t in tasks() if t["id"] != tid]
    _registry().write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


def sent(engine: "Engine", sid: str) -> list[dict]:
    """The tasks one thread has sent."""
    return [t for t in tasks() if t.get("thread") == sid]


def _remember(engine: "Engine", sid: str, task: dict) -> None:
    record({**task, "thread": sid})


def public(t: dict) -> dict:
    keys = ("id", "computer", "name", "title", "task", "sent", "updated", "ended", "state", "steps", "doing", "waiting", "answer", "answerCut", "error", "thread")
    return {k: t.get(k) for k in keys if t.get(k) is not None}


def absorb(engine: "Engine", task: dict, v: dict, delivered: bool | None = None) -> dict:
    """Keep what the other computer just said about a task, and tell the app when its state changed."""
    before = find(task["id"]) or {}
    fields: dict[str, Any] = {"id": task["id"], "state": v.get("state"), "steps": v.get("steps") or 0, "doing": v.get("doing") or "", "waiting": v.get("waiting") or []}
    if v.get("state") in ENDED:
        fields.update(answer=v.get("answer") or "", error=v.get("error") or "", answerCut=bool(v.get("answerCut")), ended=before.get("ended") or now_ms())
    if delivered is not None:
        fields["delivered"] = delivered
    row = record(fields)
    if before.get("state") != row.get("state"):
        engine.publish(event("agent.task", None, task=public(row)))
    return row


def describe(v: dict, name: str) -> str:
    """One task's state in words, for the model."""
    state = v.get("state")
    if state == "done":
        cut = "\n[The report is longer than this; ask the task for the rest with action `reply`.]" if v.get("answerCut") else ""
        return f"Finished on \"{name}\" after {v.get('steps', 0)} steps. Its report:\n\n{v.get('answer') or '(it ended without a report)'}{cut}"
    if state == "failed":
        return f"Failed on \"{name}\": {v.get('error') or 'no reason given'}" + (f"\n\nWhat it had written:\n{v['answer']}" if v.get("answer") else "")
    if state == "stopped":
        return f"Stopped on \"{name}\" before it finished." + (f" What it had written:\n{v['answer']}" if v.get("answer") else "")
    if state == "waiting":
        what = "; ".join(f"{w.get('action')} {', '.join(w.get('resources') or [])}".strip() for w in v.get("waiting") or [])
        return (f"Waiting on \"{name}\" for its user to allow: {what}. The user answers on that computer or from the phone "
                "(the task is a thread there). Tell the user; it continues by itself once they answer.")
    return f"Still working on \"{name}\" ({v.get('steps', 0)} steps so far" + (f", now: {v['doing']}" if v.get("doing") else "") + ")."


async def _watch(engine: "Engine", tid: str) -> None:
    """Follow one sent task until it ends. A thread's task then goes into that thread; one from the Agent page is
    kept with its report for the page to show."""
    end = time.time() + WATCH_HOURS * 3600
    delay, told_waiting = POLL, False
    try:
        while time.time() < end:
            await asyncio.sleep(delay)
            delay = min(delay * 1.3, 20)
            row = find(tid)
            if not row or row.get("delivered"):
                return
            thread = row.get("thread") or ""
            if thread and not engine.store.get_session(thread):
                thread = ""  # the thread was deleted: the task is still followed, for the page
            try:
                v = await call("GET", f"/relay/api/peer/{row['computer']}/tasks/{tid}", timeout=25)
            except PeerError:
                continue  # offline for a while: keep looking
            if v.get("state") in ENDED:
                if thread:
                    deliver(engine, thread, row, v)
                else:
                    absorb(engine, row, v, delivered=True)
                return
            absorb(engine, row, v)
            if v.get("state") == "waiting" and not told_waiting and thread:
                told_waiting = True
                _note(engine, thread, f"{row['name']} is waiting for your approval: {row['title']}", "")
    finally:
        engine.peer_watch.pop(tid, None)


def _note(engine: "Engine", sid: str, label: str, text: str) -> None:
    note = {"id": new_id("msg"), "type": "synthetic", "text": text, "time": {"created": now_ms()}, "metadata": {"notice": ACTION, "label": label}}
    engine.store.add_message(sid, note)
    engine.publish(event("session.notice", sid, kind=ACTION, label=label, message=note))


def deliver(engine: "Engine", sid: str, task: dict, v: dict) -> None:
    """A sent task ended: the thread that sent it is told, and carries on if it was idle (a few times in a row at
    most without the user writing, so two computers cannot keep each other busy all night)."""
    mine = find(task["id"])
    if not mine or mine.get("delivered"):
        return
    absorb(engine, mine, v, delivered=True)
    word = {"done": "finished", "failed": "failed", "stopped": "was stopped"}.get(v.get("state"), "ended")
    text = f"[The task you sent to the user's computer \"{task['name']}\" (id {task['id']}, \"{task['title']}\") {word}.]\n\n{describe(v, task['name'])}"
    _note(engine, sid, f"{task['name']} {word}: {task['title']}", text)
    session = engine.store.get_session(sid)
    if not session or engine.is_running(sid):
        return  # a running thread reads the note at its next step
    wakes = int((((session.get("metadata") or {}).get("afh") or {}).get("peerWakes")) or 0)
    if wakes >= WAKES:
        return
    engine._patch_afh(sid, peerWakes=wakes + 1)
    engine.start_run(engine.store.get_session(sid))


def watch(engine: "Engine", task: dict) -> None:
    if task["id"] not in engine.peer_watch:
        engine.peer_watch[task["id"]] = asyncio.create_task(_watch(engine, task["id"]))


def resume(engine: "Engine") -> None:
    """After a restart: follow again the tasks that had not ended when AFH closed."""
    cutoff = now_ms() - WATCH_HOURS * 3600 * 1000
    for t in tasks():
        if t.get("state") not in ENDED and not t.get("delivered") and (t.get("sent") or 0) > cutoff:
            watch(engine, t)


# ---- the Agent page: the user's own road to the same thing (afh/api.py /api/agent) ---------------------

_seen: dict[str, Any] = {"at": 0.0, "rows": [], "error": ""}


def incoming(engine: "Engine") -> list[dict]:
    """The tasks this computer is doing, or did, for the account's other computers: threads in the agent folder."""
    out = []
    for s in engine.store.list_sessions(str(workspace()), limit=40):
        afh = (s.get("metadata") or {}).get("afh") or {}
        if afh.get("origin") != ORIGIN:
            continue
        running = engine.is_running(s["id"])
        out.append({"id": s["id"], "title": s.get("title") or "", "from": (afh.get("peer") or {}).get("name") or "", "running": running,
                    "waiting": running and any(r.session_id == s["id"] for r in engine.pending.values()), "updated": (s.get("time") or {}).get("updated")})
    return out


async def overview(engine: "Engine", fresh: bool = False) -> dict:
    cfg = cloud.load()
    comp = cfg.get("computer") or {}
    signed = bool(comp.get("token"))
    if signed and (fresh or time.time() - _seen["at"] > 8):
        try:
            _seen.update(at=time.time(), rows=await computers(), error="")
        except PeerError as exc:
            _seen.update(at=time.time(), rows=[], error=str(exc))
    rows = _seen["rows"] if signed else []
    resume(engine)
    agent = str((cfg.get("tasks") or {}).get("agent") or "")
    return {"signedIn": signed, "me": {"id": comp.get("id"), "name": comp.get("name")} if signed else None, "computers": rows,
            "error": _seen["error"] if signed else "", "tasks": config(), "agent": agent if any(c["id"] == agent for c in rows) else "",
            "sent": [public(t) for t in reversed(tasks()[-80:])], "incoming": incoming(engine), "workspace": str(workspace())}


def set_agent(cid: str) -> None:
    """Which of the account's computers the user calls their agent: where a task goes when none is named."""
    cfg = cloud.load()
    cfg["tasks"] = {**(cfg.get("tasks") or {}), "agent": str(cid or "")}
    cloud.save(cfg)


async def send_direct(engine: "Engine", to: str, task: str, title: str = "") -> dict:
    task = str(task or "").strip()
    if not task:
        raise PeerError("Write what it should do.")
    target = _pick(await computers(), str(to or ""))
    if not target.get("online"):
        raise PeerError(f"\"{target['name']}\" is offline. A task can only be sent while AFH is running there.")
    title = " ".join(str(title or task.splitlines()[0]).split())[:80]
    v = await call("POST", f"/relay/api/peer/{target['id']}/tasks", {"task": task, "title": title, "thread": ""})
    row = record({"id": v["id"], "computer": target["id"], "name": target["name"], "title": title, "task": task[:4000], "sent": now_ms(),
                  "state": v.get("state"), "thread": "", "delivered": False})
    engine.publish(event("agent.task", None, task=public(row)))
    watch(engine, row)
    return public(row)


def _mine(tid: str) -> dict:
    row = find(tid)
    if not row:
        raise KeyError(tid)
    return row


async def refresh(engine: "Engine", tid: str) -> dict:
    row = _mine(tid)
    if row.get("state") in ENDED and row.get("delivered"):
        return public(row)
    v = await call("GET", f"/relay/api/peer/{row['computer']}/tasks/{tid}", timeout=25)
    if v.get("state") in ENDED and row.get("thread") and engine.store.get_session(row["thread"]):
        deliver(engine, row["thread"], row, v)
        return public(find(tid) or row)
    return public(absorb(engine, row, v, delivered=True if v.get("state") in ENDED else None))


async def reply_direct(engine: "Engine", tid: str, text: str) -> dict:
    row = _mine(tid)
    if not str(text or "").strip():
        raise PeerError("Write what to tell it.")
    v = await call("POST", f"/relay/api/peer/{row['computer']}/tasks/{tid}/message", {"text": text})
    row = record({"id": tid, "state": v.get("state"), "delivered": False, "answer": "", "error": "", "ended": None})
    engine.publish(event("agent.task", None, task=public(row)))
    watch(engine, row)
    return public(row)


async def stop_direct(engine: "Engine", tid: str) -> dict:
    row = _mine(tid)
    v = await call("POST", f"/relay/api/peer/{row['computer']}/tasks/{tid}/stop", {})
    return public(absorb(engine, row, v))


async def _allowed(ctx: ToolContext, computer: str, meta: dict) -> None:
    """Sending work to another computer follows what the thread says about running commands, since that is what
    it comes to: a thread that asks before a command asks before this, and a read-only thread cannot. "Always"
    in the question then allows it for the rest of the thread."""
    gate = ctx.permissions
    if not any(r.get("action") == ACTION for r in gate.rules):
        shell = perm.decide(gate.rules, "shell", ["*"])
        if shell == "deny":
            raise PeerError("This thread is read-only: it cannot hand work to another computer. The user can switch the thread's mode.")
        if shell == "ask":
            gate.rules = [*gate.rules, {"action": ACTION, "resource": "*", "effect": "ask"}]
    try:
        await gate.require(ACTION, [computer], meta)
    except PermissionDenied as exc:
        raise PeerError(str(exc)) from None


# ---- the tool -----------------------------------------------------------------------------------------


class AgentTool:
    spec = ToolSpec(
        name="agent",
        description=(
            "Hand a task to another of the user's own computers that runs AFH on the same account, such as their always-on agent "
            "on a server, and read its result. Each of those computers is a separate machine with its own files, its own network "
            "address, its own browser and its own installed tools; it keeps working when this computer sleeps or this thread ends. "
            "Use it when the work belongs there rather than here: something that must keep running or be waited on for a long time "
            "(a deploy, a long scrape or build, watching a page or an issue), something to try from a clean machine or another "
            "address (does the site load from outside, does the installer work on a fresh system), heavy work this computer "
            "should not carry, or when the user says to give it to their agent or their server. Do not use it for work this "
            "computer can simply do itself.\n"
            "The task runs there as a normal AFH thread with that computer's own model and tools. It sees nothing of this thread "
            "or this computer: write the task so it stands alone, with every path, address, value and the exact result you need "
            "back. Files do not travel; put short content in the task, or point it at a URL or a repository both can reach.\n"
            "Actions:\n"
            "- `list`: the account's other computers (name, online or not, system, whether it takes tasks and how) and the tasks "
            "this thread has sent.\n"
            "- `send`: start `task` on computer `to` (a name or id from `list`; may be left out when only one can take it). "
            "Returns at once with the task's id unless `wait` (seconds, up to 600) is given: then it waits that long for the "
            "result. A task you do not wait for keeps running, and its report is added to this thread when it ends, so you "
            "can go on with other work or end your turn.\n"
            "- `check`: where task `id` stands, and its report if it has ended. `wait` works as in `send`.\n"
            "- `reply`: write `text` to task `id`: a correction, an answer to what it asked, or a follow-up once it has ended. "
            "When a report misses something, `reply` to that task (it still has everything it did) instead of sending a new one.\n"
            "- `stop`: stop task `id`.\n"
            "A task may wait there for that computer's user to allow a step; say so to the user rather than waiting in silence."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "send", "check", "reply", "stop"], "description": "What to do."},
                "to": {"type": "string", "description": "send: the computer, by name or id."},
                "task": {"type": "string", "description": "send: the whole task, standing alone."},
                "title": {"type": "string", "description": "send: a few words naming the task (shown to the user on both computers)."},
                "id": {"type": "string", "description": "check/reply/stop: the task's id from `send`."},
                "text": {"type": "string", "description": "reply: what to tell the task."},
                "wait": {"type": "integer", "description": "send/check: seconds to wait for the result (0 to 600; default 0)."},
            },
            "required": ["action"],
        },
    )

    def __init__(self, engine: "Engine"):
        self.engine = engine

    async def run(self, ctx: ToolContext, input: dict) -> ToolResult:
        action = str(input.get("action") or "").strip().lower()
        try:
            if action == "list":
                return await self._list(ctx)
            if action == "send":
                return await self._send(ctx, input)
            if action in ("check", "reply", "stop"):
                return await self._task(ctx, action, input)
            return ToolResult(f"Unknown action \"{action}\". Use list, send, check, reply or stop.", is_error=True)
        except PeerError as exc:
            return ToolResult(str(exc), is_error=True)

    async def _list(self, ctx: ToolContext) -> ToolResult:
        rows = await computers()
        lines = []
        for c in rows:
            i = c.get("info") or {}
            if not c.get("online"):
                seen = time.strftime("%b %d %H:%M", time.localtime(c["lastSeen"])) if c.get("lastSeen") else "never"
                lines.append(f"- \"{c['name']}\" (id {c['id']}): offline, last seen {seen}")
            elif not i:
                lines.append(f"- \"{c['name']}\" (id {c['id']}): online, but it did not describe itself ({c.get('infoError') or 'an older AFH'})")
            else:
                takes = ("takes tasks and works on its own" if i.get("mode") == "full" else "takes tasks; its user is asked before risky steps") \
                    if i.get("accept") else "does NOT take tasks (the user turns that on there, in the AFH account window)"
                lines.append(f"- \"{c['name']}\" (id {c['id']}): online, {i.get('os') or 'unknown system'}, AFH {i.get('version') or '?'}; {takes}; "
                             f"tools: {', '.join(i.get('tools') or []) or 'unknown'}" + (f"; {i['running']} task(s) running" if i.get("running") else ""))
        mine = sent(self.engine, ctx.session_id)
        text = "The user's other computers on this AFH account:\n" + ("\n".join(lines) if lines else "(none: this is the only computer on the account)")
        if mine:
            text += "\n\nTasks this thread has sent:\n" + "\n".join(f"- {t['id']} on \"{t['name']}\": {t.get('state') or 'working'} · {t['title']}" for t in mine)
        return ToolResult(text, metadata={"computers": [{k: c.get(k) for k in ("id", "name", "online")} for c in rows]})

    async def _send(self, ctx: ToolContext, input: dict) -> ToolResult:
        task = str(input.get("task") or "").strip()
        if not task:
            return ToolResult("Write the task in `task`.", is_error=True)
        target = _pick(await computers(), str(input.get("to") or ""))
        if not target.get("online"):
            raise PeerError(f"\"{target['name']}\" is offline. A task can only be sent while AFH is running there.")
        title = " ".join(str(input.get("title") or task.splitlines()[0]).split())[:80]
        await _allowed(ctx, target["id"], {"computer": target["name"], "title": title, "task": task[:2000]})
        v = await call("POST", f"/relay/api/peer/{target['id']}/tasks", {"task": task, "title": title, "thread": ctx.session_id})
        record = {"id": v["id"], "computer": target["id"], "name": target["name"], "title": title, "task": task[:4000], "sent": now_ms(),
                  "state": v.get("state"), "delivered": False}
        _remember(self.engine, ctx.session_id, record)
        self.engine._patch_afh(ctx.session_id, peerWakes=0)
        watch(self.engine, record)
        v = await self._wait(ctx, record, v, input.get("wait"))
        head = f"Task sent to \"{target['name']}\". Its id: {v['id']}\n"
        if v.get("state") not in ENDED:
            head += "It keeps running there. Its report will be added to this thread when it ends; `check` reads it sooner.\n"
        return ToolResult(head + describe(v, target["name"]), metadata={"task": record["id"], "computer": target["name"], "state": v.get("state")})

    async def _wait(self, ctx: ToolContext, record: dict, v: dict, wait: Any) -> dict:
        """Up to `wait` seconds for a task to end. A result handed over here is not delivered a second time."""
        try:
            left = max(0.0, min(float(wait or 0), WAIT_MOST))
        except (TypeError, ValueError):
            left = 0.0
        end = time.time() + left
        while v.get("state") not in ENDED and time.time() < end:
            await asyncio.sleep(min(POLL, max(0.2, end - time.time())))
            try:
                v = await call("GET", f"/relay/api/peer/{record['computer']}/tasks/{record['id']}", timeout=25)
            except PeerError:
                continue
        absorb(self.engine, record, v, delivered=True if v.get("state") in ENDED else None)
        return v

    async def _task(self, ctx: ToolContext, action: str, input: dict) -> ToolResult:
        tid = str(input.get("id") or "").strip()
        record = next((t for t in sent(self.engine, ctx.session_id) if t.get("id") == tid), None)
        if not record:
            known = ", ".join(t["id"] for t in sent(self.engine, ctx.session_id)) or "none yet"
            return ToolResult(f"This thread has sent no task with id \"{tid}\". Its tasks: {known}.", is_error=True)
        base = f"/relay/api/peer/{record['computer']}/tasks/{tid}"
        if action == "reply":
            text = str(input.get("text") or "").strip()
            if not text:
                return ToolResult("Write what to tell the task in `text`.", is_error=True)
            await _allowed(ctx, record["computer"], {"computer": record["name"], "title": record["title"], "task": text[:2000]})
            v = await call("POST", base + "/message", {"text": text})
            _remember(self.engine, ctx.session_id, {**record, "state": v.get("state"), "delivered": False, "answer": "", "error": "", "ended": None})
            self.engine._patch_afh(ctx.session_id, peerWakes=0)
            watch(self.engine, record)
        elif action == "stop":
            v = await call("POST", base + "/stop", {})
        else:
            v = await call("GET", base, timeout=25)
        if action != "stop":
            v = await self._wait(ctx, record, v, input.get("wait"))
        return ToolResult(describe(v, record["name"]), metadata={"task": tid, "computer": record["name"], "state": v.get("state")})
