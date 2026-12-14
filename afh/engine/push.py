"""Phone notifications: what the personal agent says reaches the user's phones with the AFH app closed.

The agent's computer is on the user's AFH account, and so are their phones. When the agent says something the user
is not watching in a window on this computer (an answer to a message sent from a phone, or anything it says on its
own: a routine, a trigger, the check-in, the morning brief), or waits on an approval or an answer, this computer asks
the AFH server to notify the account's phones (relay/push.py, which hands it to Firebase Cloud Messaging). The phone
shows it only while the app is not on screen.

What leaves the computer: the agent's name and the first lines of what it said, unless the user turned the preview
off, in which case only "<name> sent you a message". Nothing is kept on the server. Quiet hours hold back what the
agent says on its own, like its Telegram channel does.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import TYPE_CHECKING, Any

from . import channels

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.push")
BODY = 300  # characters of a message a notification carries
ENDS = channels.ENDS
# where the newest message for the agent was typed: "here" (a window on a computer, where its answer is read),
# "away" (a phone or the website, which may be closed by the time it answers), "telegram" (answered there)
_origin: tuple[str, float] = ("here", 0.0)
_task: asyncio.Task | None = None
_gate: asyncio.Lock | None = None
_state: dict[str, Any] = {"phones": None, "ready": None, "error": "", "at": 0.0}


def sent_from(where: str) -> None:
    global _origin
    _origin = (where, time.time())


def _cfg() -> dict:
    p = channels.load().get("push")
    return p if isinstance(p, dict) else {}


def _set(**fields: Any) -> dict:
    with channels._lock:
        data = channels.load()
        p = {**(data.get("push") or {}), **fields}
        data["push"] = p
        channels._save(data)
    return p


def on() -> bool:
    return _cfg().get("on", True) is not False


def public() -> dict:
    """What the agent's page shows: on or off, whether the words are shown, and how many phones take them."""
    from .. import cloud

    c = _cfg()
    account = bool((cloud.load().get("computer") or {}).get("token"))
    if account and time.time() - _state["at"] >= 60:
        try:
            asyncio.get_running_loop().create_task(look())  # the page shows the count the next time it asks
        except RuntimeError:
            pass
    return {"on": on(), "preview": c.get("preview", True) is not False, "account": account, "ready": _state["ready"], "phones": _state["phones"],
            "error": _state["error"]}


async def look(force: bool = False) -> None:
    """Ask the AFH server how many of the account's phones take notifications (at most once a minute)."""
    from . import peers

    if not force and time.time() - _state["at"] < 60:
        return
    _state["at"] = time.time()
    try:
        got = await peers.call("GET", "/relay/api/push", timeout=12)
        _state.update(ready=bool(got.get("ready")), phones=int(got.get("phones") or 0), error="")
    except peers.PeerError as exc:
        _state.update(error=str(exc))


def plain(text: str) -> str:
    """A message as a notification shows it: no markdown marks, one paragraph."""
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[#*`>_~]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= BODY else text[:BODY - 1].rstrip() + "…"


async def notify(text: str, kind: str = "message") -> int:
    """Notify the account's phones. Returns how many took it; raises PeerError with words for the user."""
    from . import peers

    name = peers.profile()["name"]
    shown = _cfg().get("preview", True) is not False
    body = plain(text) if shown or kind != "message" else ""
    got = await peers.call("POST", "/relay/api/push", {"title": name, "body": body or f"{name} sent you a message", "kind": kind}, timeout=25)
    _state.update(ready=True, phones=int(got.get("phones") or 0), error="", at=time.time())
    return int(got.get("sent") or 0)


async def flush(engine: "Engine", sid: str) -> int:
    """What the agent said since the last time goes to the phones, when it is a turn nobody is watching on a computer."""
    from . import companion, initiative, peers, triggers

    global _gate
    own = (peers.ROUTINE_MARK, triggers.MARK, peers.CHECKIN_MARK, companion.BRIEF_MARK, *initiative.MARKS)
    hush = companion.quiet_now()
    if _gate is None:
        _gate = asyncio.Lock()
    async with _gate:
        c = _cfg()
        msgs = engine.store.recent_messages(sid, 120)
        run = engine.runs.get(sid)
        live = (getattr(run, "msg", None) or {}).get("id") if run else None
        start = next((i + 1 for i, m in enumerate(msgs) if m["id"] == c.get("after")), None)
        if start is None:  # nothing sent yet, or the cursor fell out of the window: what was written since then
            since = int(c.get("afterAt") or 0)
            start = next((i for i, m in enumerate(msgs) if (m.get("time") or {}).get("created", 0) >= since), len(msgs)) if since else len(msgs)

        def wanted(user: dict) -> tuple[bool, bool]:
            """(send its answer, the agent started it itself)"""
            if str(user.get("text") or "").startswith(own):
                return True, True
            at = (user.get("time") or {}).get("created", 0) / 1000
            return _origin[0] == "away" and abs(_origin[1] - at) < 120, False

        ours, self_made = False, False
        for m in reversed(msgs[:start]):
            if m.get("type") == "user":
                ours, self_made = wanted(m)
                break
        said, last = [], None
        for m in msgs[start:]:
            if m["id"] == live:
                break  # still being written
            before, last = last, m
            if m.get("type") == "user":
                ours, self_made = wanted(m)
                continue
            if m.get("type") != "assistant" or not ours:
                continue
            if hush and self_made:
                last = before  # goes out when the quiet hours end
                break
            b = peers._bubble(m)
            text = ((b or {}).get("text") or "").strip() or ((b or {}).get("error") or "").strip()
            if text:
                said.append(text)
        if last is not None:
            _set(after=last["id"], afterAt=int((last.get("time") or {}).get("created") or 0) + 1)
        if not said:
            return 0
        # one turn is one notification: its last words, which is where the answer is
        return await notify(said[-1])


async def _listen(engine: "Engine") -> None:
    from .. import cloud
    from . import peers

    q = engine.subscribe()
    try:
        while True:
            ev = await q.get()
            kind = ev.get("type")
            if kind not in ENDS and kind != "permission.asked":
                continue
            if not on() or not (cloud.load().get("computer") or {}).get("token") or peers.home() != peers.HOME_SELF:
                continue
            sid = peers.main_thread(engine, create=False)
            if not sid or (ev.get("data") or {}).get("sessionID") != sid:
                continue
            try:
                if kind == "permission.asked":
                    await notify(f"{peers.profile()['name']} needs you to go on.", kind="ask")
                else:
                    await flush(engine, sid)
            except peers.PeerError as exc:
                _state.update(error=str(exc))
            except Exception as exc:  # noqa: BLE001 - the line stays open
                log.warning("push: %s", exc)
    finally:
        engine.unsubscribe(q)


def start(engine: "Engine") -> None:
    global _task
    if _task is None or _task.done():
        if not _cfg().get("afterAt") and not _cfg().get("after"):
            _set(afterAt=int(time.time() * 1000))  # only what is said from now on
        _task = asyncio.get_running_loop().create_task(_listen(engine))


def stop() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        _task = None


async def change(engine: "Engine", body: dict) -> None:
    """From the agent's page: phone notifications on or off, the words shown or not, a test."""
    from . import peers

    action = str(body.get("action") or "")
    if action == "push":
        fields = {k: bool(body[k]) for k in ("on", "preview") if k in body}
        if fields:
            _set(**fields)
    elif action == "push-test":
        sent = await notify(f"👋 {peers.profile()['name']} here. This is how I reach your phone when AFH is closed.", kind="test")
        if not sent:
            raise channels.ChannelError("No phone on your account takes notifications yet. Open the AFH app on your Android phone, signed in to this account, then try again."
                                        if not _state["phones"] else "The notification didn't go out. Try again in a moment.")
    await look(force=True)
