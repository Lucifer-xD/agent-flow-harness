"""Rafiq's desk: the user's computers that reach their Rafiq down an SSH line take work from it.

A Rafiq on the user's server is often not on an AFH account at all: the user's computer reaches it down its own
SSH line (line.py), and nothing reaches back. So the computer asks instead. While AFH runs on it, and its switch
"Take tasks from my other computers" is on, it keeps one question open to its Rafiq (``client``): "here I am, this
is how my tasks stand; anything for me?". Rafiq answers when it has something (``poll`` holds the question up to
half a minute), so a task starts within a moment of Rafiq sending it.

On the computer a task is a normal thread (peers.start_task), in AFH's own task folder or, when the user allowed
it there ("…and work in my projects"), in one of their project folders. They see it in their sidebar, can open it,
pause it, stop it. Rafiq follows it through what the computer reports with every question, and its ``agent`` tool
starts, checks, writes to, pauses and stops it (peers.AgentTool, ``via: "line"``).

With the computer's switch "…and manage AFH here" (on unless the user turns it off), Rafiq also runs that AFH the way
the user does from its screens: an ``afh`` order is one call to the computer's own local API (manage.py), and its
answer goes back with the computer's next question. That is how Rafiq changes a setting, adds a provider or a key,
or brings a sign-in over, as the user's employee at that computer.
"""

from __future__ import annotations

import asyncio
import logging
import platform
import re
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import __version__, cloud, store

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.desk")

HOLD = 25.0  # seconds Rafiq keeps a computer's question open when it has nothing for it
ONLINE = 45.0  # a computer that asked within this many seconds is online
OPS = ("start", "message", "stop", "pause", "resume", "answer", "afh")

# ---- Rafiq's side ------------------------------------------------------------------------------------

DESK: dict[str, dict] = {}  # computer id -> what it said of itself, and when it last asked
OUTBOX: dict[str, list[dict]] = {}  # computer id -> what waits for it
STATUS: dict[str, dict] = {}  # task id -> how the computer last said it stands (peers.view's shape)
_wake: dict[str, asyncio.Event] = {}
_asked: dict[str, asyncio.Future] = {}  # an afh order's id -> who waits for its answer


def _event(cid: str) -> asyncio.Event:
    if cid not in _wake:
        _wake[cid] = asyncio.Event()
    return _wake[cid]


async def poll(body: dict) -> dict:
    """A computer asking: it says who it is and how its tasks stand, and gets what waits for it."""
    cid = str(body.get("id") or "")[:64]
    if not cid:
        raise ValueError("Who is asking?")
    me = {k: body.get(k) for k in ("name", "os", "version", "mode", "accept", "projectsOn", "manage")}
    me["models"] = [{k: str(m.get(k) or "")[:160] for k in ("ref", "name", "provider")} | {"efforts": [str(e)[:20] for e in (m.get("efforts") or [])[:8]]}
                    for m in (body.get("models") or [])[:400] if isinstance(m, dict) and m.get("ref")]
    me["projects"] = [{"name": str(p.get("name") or "")[:80], "path": str(p.get("path") or "")[:400]}
                      for p in (body.get("projects") or [])[:40] if isinstance(p, dict)]
    DESK[cid] = {**me, "id": cid, "seen": time.time()}
    for tid, v in (body.get("tasks") or {}).items():
        if isinstance(v, dict) and str(tid).startswith("dsk_"):  # only the tasks Rafiq gave out
            STATUS[str(tid)] = {**v, "id": str(tid), "computer": cid}
    for rid, ans in (body.get("answers") or {}).items():
        fut = _asked.pop(str(rid), None)
        if fut is not None and not fut.done() and isinstance(ans, dict):
            fut.set_result(ans)
    ev = _event(cid)
    if not OUTBOX.get(cid):
        ev.clear()
        try:
            await asyncio.wait_for(ev.wait(), min(float(body.get("hold") or HOLD), HOLD))
        except asyncio.TimeoutError:
            pass
    out, OUTBOX[cid] = OUTBOX.get(cid) or [], []
    DESK[cid]["seen"] = time.time()
    return {"do": out}


def computers() -> list[dict]:
    now = time.time()
    return [{**c, "online": now - float(c.get("seen") or 0) < ONLINE} for c in DESK.values()]


def find(to: str) -> dict | None:
    to = (to or "").strip().lower()
    rows = computers()
    if not to:
        able = [c for c in rows if c["online"] and c.get("accept")]
        return able[0] if len(able) == 1 else None
    return next((c for c in rows if c["id"].lower() == to or str(c.get("name") or "").lower() == to), None)


def order(cid: str, op: str, **fields: Any) -> str:
    """Something for computer `cid`: it takes it at its next question (at once when one is open)."""
    if op not in OPS:
        raise ValueError(op)
    tid = str(fields.get("tid") or "") or "dsk_" + uuid.uuid4().hex[:12]
    OUTBOX.setdefault(cid, []).append({"op": op, **fields, "tid": tid})
    if op == "start":
        STATUS[tid] = {"id": tid, "title": fields.get("title") or "", "state": "sent", "steps": 0}
    _event(cid).set()
    return tid


def status(tid: str) -> dict | None:
    v = STATUS.get(tid)
    return dict(v) if v else None


async def ask(cid: str, call: dict, timeout: float = 100.0) -> dict:
    """One call to computer `cid`'s own AFH (manage.handle there), and its answer: {status, body}. TimeoutError when
    the computer does not answer in time."""
    rid = "afh_" + uuid.uuid4().hex[:12]
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    _asked[rid] = fut
    OUTBOX.setdefault(cid, []).append({"op": "afh", "tid": rid, **call})
    _event(cid).set()
    try:
        return await asyncio.wait_for(fut, timeout)
    except asyncio.TimeoutError:
        raise TimeoutError(rid) from None
    finally:
        _asked.pop(rid, None)
        OUTBOX[cid] = [c for c in OUTBOX.get(cid) or [] if c.get("tid") != rid]


def view() -> dict:
    """For Rafiq's pages: the computers and the tasks it gave them."""
    from . import peers

    names = {c["id"]: c.get("name") or "a computer" for c in DESK.values()}
    tasks = [{**peers.public(t), **{k: (STATUS.get(t["id"]) or {}).get(k) for k in ("state", "steps", "doing", "paused")}}
             for t in peers.tasks() if t.get("via") == "line"]
    return {"computers": [{k: c.get(k) for k in ("id", "name", "online", "os", "accept", "projectsOn", "mode", "manage")} | {"projects": len(c.get("projects") or [])}
                          for c in computers()],
            "tasks": [{**t, "computerName": names.get(t.get("computer"), t.get("name"))} for t in tasks][-30:]}


# ---- the computer's side ------------------------------------------------------------------------------

PEER = {"id": "rafiq-line", "name": "Rafiq"}  # who started a task, as peers.start_task keeps it
_client: asyncio.Task | None = None
_ids: dict[str, str] = {}  # Rafiq's task id -> the thread here


def my_id() -> str:
    cfg = cloud.load()
    cid = str(cfg.get("deskId") or "")
    if not cid:
        cid = "pc_" + uuid.uuid4().hex[:12]
        cfg["deskId"] = cid
        cloud.save(cfg)
    return cid


def projects() -> list[dict]:
    """The user's project folders, as their sidebar lists them."""
    out = []
    for p in store.load_settings().get("projects") or []:
        path = Path(p)
        if path.is_dir():
            out.append({"name": path.name or str(path), "path": str(path)})
    return out


def folder_for(want: str) -> str:
    """The folder a task asks for: one of the user's own projects (by name or path), or a folder inside one ("App/src/api",
    or its full path). Never outside them, and only when the user allowed projects here."""
    from . import peers

    if not want:
        return ""
    if not peers.config().get("projects"):
        raise PermissionError("This computer lets tasks work only in AFH's own task folder. To let them work in a project, turn on "
                              "\"…and work in my projects\" on this computer (the account button at the bottom of the sidebar).")
    w = want.strip().replace("\\", "/").rstrip("/")
    for p in projects():
        base = Path(p["path"]).resolve()
        name = p["name"].lower()
        rest = None
        if w.lower() == name or w.lower() == str(base).replace("\\", "/").lower():
            rest = ""
        elif w.lower().startswith(name + "/"):
            rest = w[len(name) + 1:]
        elif w.lower().startswith(str(base).replace("\\", "/").lower() + "/"):
            rest = w[len(str(base)) + 1:]
        if rest is None:
            continue
        target = (base / rest).resolve() if rest else base
        if target != base and base not in target.parents:
            raise ValueError(f"\"{want}\" is outside the project {p['name']}")
        if not target.is_dir():
            raise ValueError(f"There is no folder \"{rest}\" in the project {p['name']}")
        return str(target)
    names = ", ".join(p["name"] for p in projects()) or "none"
    raise ValueError(f"\"{want}\" is not one of this computer's projects or a folder inside one ({names})")


PLACES = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads"}
_CSIDL = {"desktop": 0x10, "documents": 0x05}


def _known(key: str) -> Path:
    """The user's Desktop, Documents or Downloads, where the system really keeps it (OneDrive may hold the Desktop)."""
    home = Path.home()
    if platform.system() == "Windows" and key in _CSIDL:
        try:
            import ctypes

            buf = ctypes.create_unicode_buffer(520)
            if ctypes.windll.shell32.SHGetFolderPathW(None, _CSIDL[key], None, 0, buf) == 0 and buf.value:
                return Path(buf.value)
        except Exception as exc:  # noqa: BLE001 - the plain place under home still works
            log.debug("known folder %s: %s", key, exc)
    for base in (home, home / "OneDrive"):
        if (base / PLACES[key]).is_dir():
            return base / PLACES[key]
    return home / PLACES[key]


def place_for(place: str) -> Path:
    """Where a new project goes: the user's Desktop, Documents or Downloads, a folder under their home, or a folder one of
    their projects already sits in. Nowhere else on the machine."""
    home = Path.home().resolve()
    w = str(place or "").strip().strip("\"'").replace("\\", "/").rstrip("/")
    if w.lower() in ("", "home", "~"):
        raise ValueError("Say where the new project goes: Desktop, Documents, Downloads, or a folder under the user's home")
    head, _, rest = w.partition("/")
    if head.lower() in PLACES:
        if not _known(head.lower()).is_dir():  # a server: the Desktop the user means is on their own computer
            raise ValueError(f"This machine has no {PLACES[head.lower()]} folder. The user's {PLACES[head.lower()]} is on their own computer: "
                             "send this to that computer. If it can't be reached now, tell the user and ask whether to wait for it or to "
                             "make the project on this machine instead (then send without `place`).")
        target = _known(head.lower()) / rest if rest else _known(head.lower())
    else:
        target = Path(w).expanduser()
        if not target.is_absolute():
            target = home / w
    target = target.resolve()
    roots = [home, *(_known(k).resolve() for k in PLACES), *(Path(p["path"]).resolve().parent for p in projects())]
    if not any(target == r or r in target.parents for r in roots):
        raise ValueError(f"\"{place}\" is outside the user's own folders (their home, Desktop, Documents, Downloads, or where their projects are)")
    return target


def project_name(name: str) -> str:
    clean = " ".join(str(name or "").split()).strip(". ")
    if not clean or len(clean) > 80 or re.search(r'[<>:"/\\|?*\x00-\x1f]', clean):
        raise ValueError("A project's name is a plain folder name: up to 80 characters, without / \\ : * ? \" < > |")
    return clean


def new_project(name: str, place: str, existing: bool = False, own: bool = False) -> str:
    """A new project of the user's, made where they said, and listed with their projects in AFH's sidebar. Only when
    they let tasks work in their projects here; [own] is Rafiq on this very machine, which works in its projects anyway."""
    from . import peers

    if not own and not peers.config().get("projects"):
        raise PermissionError("This computer lets tasks work only in AFH's own task folder. To let them make and work in a project, turn on "
                              "\"…and work in my projects\" on this computer (the account button at the bottom of the sidebar).")
    target = place_for(place) / project_name(name)
    if target.exists() and not target.is_dir():
        raise ValueError(f"{target} is a file, not a folder")
    known = {Path(p["path"]).resolve() for p in projects()}
    if target.is_dir() and target.resolve() not in known and not existing and any(target.iterdir()):
        raise ValueError(f"{target} is already there with files in it. Ask the user: work in that folder as it is (send again with "
                         "`existing`: true), or use another name.")
    target.mkdir(parents=True, exist_ok=True)
    path = str(target.resolve())
    rows = [p for p in store.load_settings().get("projects") or [] if p != path]
    store.save_settings({"projects": [path, *rows]})
    return path


def models(engine: "Engine") -> list[dict]:
    """The models this computer's AFH can use, for Rafiq to pick from (names only, never a key)."""
    names = {pid: getattr(getattr(prov, "config", None), "name", "") or pid for pid, prov in engine.providers.items()}
    return [{"ref": f"{m['providerID']}/{m['id']}", "name": m.get("name") or m["id"], "provider": names.get(m["providerID"], m["providerID"]),
             "efforts": [v for v in (m.get("variants") or []) if v != "default"]} for m in engine.list_models()][:400]


def _report(engine: "Engine") -> dict:
    from . import peers

    out = {}
    for tid, sid in list(_ids.items()):
        try:
            v = peers.view(engine, PEER, sid)
        except KeyError:
            _ids.pop(tid, None)
            continue
        out[tid] = {**v, "paused": engine.is_paused(sid), "thread": sid}
    return out


async def _do(engine: "Engine", cmd: dict) -> None:
    from . import peers

    op, tid = cmd.get("op"), str(cmd.get("tid") or "")
    if op == "afh":  # Rafiq running this AFH: one call to its own API, answered with the next question
        from . import manage

        _answers[tid] = await manage.handle(engine, cmd)
        return
    if op == "file":  # a screen of the designs one of Rafiq's tasks is asking about, for the card in his chat
        try:
            _answers[tid] = {"status": 200, "body": peers.task_file(engine, PEER, _ids.get(str(cmd.get("task") or "")) or "", str(cmd.get("path") or ""))}
        except (KeyError, OSError):
            _answers[tid] = {"status": 404, "body": {"error": "No such screen"}}
        return
    try:
        if op == "start":
            v = await peers.start_task(engine, {**PEER, "name": str(cmd.get("from") or "Rafiq")[:40]},
                                       {"task": cmd.get("task"), "title": cmd.get("title"), "thread": tid, "folder": cmd.get("folder"),
                                        "model": cmd.get("model"), "effort": cmd.get("effort"), "newProject": cmd.get("newProject"),
                                        "place": cmd.get("place"), "existing": cmd.get("existing"), "by": cmd.get("by") or cmd.get("from")})
            _ids[tid] = v["id"]
            return
        sid = _ids.get(tid)
        if not sid:
            return
        if op == "message":
            await peers.task_message(engine, PEER, sid, str(cmd.get("text") or ""), cmd.get("model"), cmd.get("effort"), cmd.get("lesson"))
        elif op == "answer":  # what the user chose on the card in Rafiq's chat
            a = cmd.get("answer") if isinstance(cmd.get("answer"), dict) else {}
            peers.task_answer(engine, PEER, sid, str(a.get("rid") or ""), a)
        elif op == "stop":
            peers.task_stop(engine, PEER, sid)
        elif op == "pause":
            engine.pause(sid)
        elif op == "resume":
            engine.resume(sid)
    except Exception as exc:  # noqa: BLE001 - Rafiq is told in words with the next report
        log.info("desk %s: %s", op, exc)
        if op == "start":
            _failed[tid] = str(exc) or type(exc).__name__


_failed: dict[str, str] = {}
_answers: dict[str, dict] = {}  # what this computer's AFH answered to Rafiq's afh orders, until the next question carries it


def _refused() -> dict:
    out = {tid: {"id": tid, "state": "failed", "error": why, "steps": 0} for tid, why in _failed.items()}
    _failed.clear()
    return out


def _known_threads(engine: "Engine") -> None:
    """After a restart: the tasks Rafiq gave this computer are found again by the id each thread keeps."""
    from . import peers

    for s in engine.store.list_sessions(limit=500):
        meta = peers._peer_meta(engine, s["id"])
        if meta and meta.get("id") == PEER["id"] and str(meta.get("thread") or "").startswith("dsk"):
            _ids.setdefault(str(meta["thread"]), s["id"])


async def _loop(engine: "Engine") -> None:
    from . import line, peers

    wait = 2.0
    _known_threads(engine)
    while True:
        try:
            where = peers.home()
            row = line.find(where) if where.startswith(line.PREFIX) else None
            cfg = peers.config()
            if not row or not cfg["accept"]:
                await asyncio.sleep(20)
                continue
            sent = dict(_answers)
            body = {"id": my_id(), "name": peers.info(engine)["name"], "os": f"{platform.system()} {platform.release()}".strip(),
                    "version": __version__, "mode": cfg["mode"], "accept": True, "projectsOn": bool(cfg.get("projects")),
                    "manage": bool(cfg.get("manage")), "answers": sent,
                    "projects": projects() if cfg.get("projects") else [], "models": models(engine),
                    "tasks": {**_report(engine), **_refused()}, "hold": HOLD}
            got = await line.request(row, "POST", "/api/agent/desk", body, timeout=HOLD + 15)
            for rid in sent:
                _answers.pop(rid, None)
            for cmd in (got or {}).get("do") or []:
                if isinstance(cmd, dict):
                    await _do(engine, cmd)
            wait = 2.0
            if (got or {}).get("do") and not _answers:
                await asyncio.sleep(0.3)  # report the new thread at once
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - the line is down, Rafiq is older: try again later
            log.debug("desk: %s", exc)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 60.0)


def start(engine: "Engine") -> None:
    global _client
    if _client is None or _client.done():
        _client = asyncio.get_running_loop().create_task(_loop(engine))


def stop() -> None:
    global _client
    if _client:
        _client.cancel()
        _client = None
