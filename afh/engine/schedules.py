"""Scheduled jobs: run a prompt in a project on a timetable (every N minutes, hourly, daily,
on weekdays or weekly) — e.g. "every morning, update dependencies and run the tests".

Each run is a new thread in the job's folder, so you can read what happened. Jobs live in
``~/.afh/schedules.json``. They run while AFH is open; a run that was due while it was closed
happens once, soon after AFH starts.

A job with ``target: "agent"`` is one of the personal agent's routines (engine/peers.py): it is written into
the agent's one conversation instead of a new thread, and ``every: "once"`` runs it a single time at ``at``
(a reminder).
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
import secrets
import threading
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("afh.schedules")
EVERY = ("interval", "hourly", "daily", "weekdays", "weekly", "yearly", "once")
TARGETS = ("thread", "agent")
CHECK_SECONDS = 30
_lock = threading.Lock()


def _file() -> Path:
    from .. import store

    return store.AFH_DIR / "schedules.json"


def load() -> list[dict]:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def _now_ms() -> int:
    return int(dt.datetime.now().timestamp() * 1000)


def _hm(text: str) -> tuple[int, int]:
    try:
        h, m = (int(x) for x in str(text or "09:00").split(":")[:2])
        return max(0, min(23, h)), max(0, min(59, m))
    except ValueError:
        return 9, 0


def _md(text: Any) -> str:
    """A day of the year, "MM-DD" (29 February comes back on the 28th in other years)."""
    try:
        m, d = (int(x) for x in str(text or "").strip().split("-")[-2:])
        dt.date(2024, m, d)
        return "%02d-%02d" % (m, d)
    except (TypeError, ValueError):
        raise ValueError("A yearly job needs its day as MM-DD") from None


def _on_day(year: int, md: str, h: int, m: int) -> dt.datetime:
    mo, d = (int(x) for x in md.split("-"))
    try:
        return dt.datetime(year, mo, d, h, m)
    except ValueError:  # 29 February in a year without one
        return dt.datetime(year, mo, d - 1, h, m)


def clean(job: dict, old: dict | None = None) -> dict:
    """Validate a job from the UI/API, keeping its run history."""
    old = old or {}
    every = job.get("every") if job.get("every") in EVERY else "daily"
    target = job.get("target") if job.get("target") in TARGETS else "thread"
    try:
        at = int(job.get("at") or 0)
    except (TypeError, ValueError):
        at = 0
    out = {
        "id": old.get("id") or job.get("id") or secrets.token_hex(5),
        "name": str(job.get("name") or "").strip()[:80] or "Scheduled job",
        "directory": str(job.get("directory") or "").strip(),
        "prompt": str(job.get("prompt") or "").strip(),
        "every": every,
        "minutes": max(5, min(24 * 60, int(job.get("minutes") or 60))),
        "time": "%02d:%02d" % _hm(job.get("time")),
        "weekday": max(0, min(6, int(job.get("weekday") or 0))),  # Monday = 0
        "date": _md(job.get("date")) if every == "yearly" else "",  # yearly: "MM-DD" (a birthday, an anniversary)
        "model": job.get("model") or None,
        "agent": job.get("agent") or None,
        "mode": job.get("mode") if job.get("mode") in ("full", "bypass", "build", "plan", "readonly", "ask") else "full",
        "enabled": job.get("enabled", True) is not False,
        "target": target,
        "at": at or None,
        "created": old.get("created") or _now_ms(),
        "lastRun": old.get("lastRun"),
        "lastSession": old.get("lastSession"),
        "lastStatus": old.get("lastStatus"),
    }
    if not out["prompt"]:
        raise ValueError("The job needs a prompt")
    if every == "once" and not at:
        raise ValueError("A one-time job needs the time it runs at")
    if target == "agent":
        from . import peers

        out["directory"] = str(peers.workspace())
        peers.workspace().mkdir(parents=True, exist_ok=True)
    elif not out["directory"] or not Path(out["directory"]).is_dir():
        raise ValueError("The job needs an existing project folder")
    return out


def next_after(job: dict, after: dt.datetime) -> dt.datetime:
    """The first time this job is due strictly after `after` (local time)."""
    every = job.get("every", "daily")
    if every == "once":
        at = dt.datetime.fromtimestamp(int(job.get("at") or 0) / 1000)
        return at if at > after else dt.datetime.max
    if every == "interval":
        return after + dt.timedelta(minutes=int(job.get("minutes") or 60))
    h, m = _hm(job.get("time"))
    if every == "yearly":
        t = _on_day(after.year, str(job.get("date") or "01-01"), h, m)
        return t if t > after else _on_day(after.year + 1, str(job.get("date") or "01-01"), h, m)
    if every == "hourly":
        t = after.replace(minute=m, second=0, microsecond=0)
        return t if t > after else t + dt.timedelta(hours=1)
    t = after.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= after:
        t += dt.timedelta(days=1)
    if every == "weekdays":
        while t.weekday() >= 5:
            t += dt.timedelta(days=1)
    elif every == "weekly":
        while t.weekday() != int(job.get("weekday") or 0):
            t += dt.timedelta(days=1)
    return t


def due(job: dict, now: dt.datetime) -> bool:
    if not job.get("enabled", True):
        return False
    if job.get("every") == "once":
        return not job.get("lastRun") and dt.datetime.fromtimestamp(int(job.get("at") or 0) / 1000) <= now
    since = dt.datetime.fromtimestamp((job.get("lastRun") or job.get("created") or _now_ms()) / 1000)
    return next_after(job, since) <= now


def with_next(job: dict) -> dict:
    if job.get("every") == "once":
        return {**job, "nextRun": job.get("at") if job.get("enabled", True) and not job.get("lastRun") else None}
    since = dt.datetime.fromtimestamp((job.get("lastRun") or job.get("created") or _now_ms()) / 1000)
    nxt = next_after(job, since)
    now = dt.datetime.now()
    if nxt < now:
        nxt = now
    return {**job, "nextRun": int(nxt.timestamp() * 1000) if job.get("enabled", True) else None}


# ---- CRUD ----


def list_jobs(target: str = "thread") -> list[dict]:
    """The jobs of the Schedules page (`thread`), or the personal agent's routines (`agent`)."""
    return [with_next(j) for j in load() if (j.get("target") or "thread") == target]


def upsert(job: dict) -> dict:
    with _lock:
        items = load()
        old = next((j for j in items if j["id"] == job.get("id")), None)
        new = clean(job, old)
        items = [new if j["id"] == new["id"] else j for j in items] if old else [*items, new]
        _save(items)
    return with_next(new)


def delete(job_id: str) -> bool:
    with _lock:
        items = load()
        kept = [j for j in items if j["id"] != job_id]
        if len(kept) == len(items):
            return False
        _save(kept)
    return True


def _mark(job_id: str, **fields: Any) -> None:
    with _lock:
        items = load()
        for j in items:
            if j["id"] == job_id:
                j.update(fields)
        _save(items)


# ---- running ----


class Scheduler:
    """Checks the jobs every half minute on the engine's loop and starts the ones that are due."""

    def __init__(self, start_run: Callable[[dict], Any], publish: Callable[[dict], None]):
        self.start_run = start_run  # async (job) -> session id
        self.publish = publish
        self.task: asyncio.Task | None = None
        self.running: set[str] = set()

    def start(self) -> None:
        if not self.task:
            self.task = asyncio.create_task(self._loop())

    def stop(self) -> None:
        if self.task:
            self.task.cancel()
            self.task = None

    async def _loop(self) -> None:
        await asyncio.sleep(20)  # let the app settle (and resumed threads start) first
        while True:
            try:
                now = dt.datetime.now()
                for job in load():
                    if job["id"] not in self.running and due(job, now):
                        asyncio.create_task(self.run(job))
            except Exception:
                log.exception("schedule check failed")
            await asyncio.sleep(CHECK_SECONDS)

    async def run(self, job: dict) -> str | None:
        """Start one run now (also used by "Run now")."""
        if job["id"] in self.running:
            return None
        self.running.add(job["id"])
        _mark(job["id"], lastRun=_now_ms(), lastStatus="running")
        try:
            sid = await self.start_run(job)
            _mark(job["id"], lastSession=sid, lastStatus="started", **({"enabled": False} if job.get("every") == "once" else {}))
            self.publish({"type": "schedule.ran", "data": {"job": with_next({**job, "lastSession": sid}), "sessionID": sid}})
            return sid
        except Exception as err:
            log.warning("scheduled job %s failed to start: %s", job.get("name"), err)
            _mark(job["id"], lastStatus=f"failed: {err}"[:200])
            self.publish({"type": "schedule.failed", "data": {"job": job, "error": str(err)}})
            return None
        finally:
            self.running.discard(job["id"])
