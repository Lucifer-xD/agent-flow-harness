"""Rafiq on his own (1.82.0): the first step is his, all day, without being a nuisance.

Nine ways, each small, all here:

1. His own time. Every few hours of quiet he looks for one thing worth the user's time that nobody asked for (news on their
   projects, a date coming up, an opportunity, a problem on its way) and comes back with it ready.
2. Do it, then tell. What is safe and can be undone (research, a draft, a picture, code in a new folder) he does first and
   brings back done; sending, paying, deleting and publishing still wait for the user's yes (his rules, companion.py).
3. Watching. The user's sites and GitHub repositories, checked every few minutes, and the health of his own computer: a
   site that is down or a run that failed wakes him to find out why and fix what he safely can.
4. Dates from the conversation. A birthday, an appointment, "I'll do it tomorrow": he sets the routine himself (yearly
   routines exist for birthdays, schedules.py).
5. The user's computers. A long thread that finished, one that failed, or one that waits for a yes while nobody looks:
   the computer tells him, wherever he lives, and he tells the user if it is worth it.
6. He learns when to speak. What he started himself and whether the user took it up is counted: what they answer comes
   more often, what they let pass slows him down, and the user sets how much of it they want (the dial: calm … max).
7. The night review. At the end of the day he writes down what he learned and plans what to offer tomorrow; the morning
   brief and his own time read that plan.
8. He calls. Something that cannot wait rings the user's phones and every open AFH window as a call.
9. Nothing left hanging. When the conversation went quiet with something open, he brings it up once.

Every turn he starts himself may end in exactly "NOTHING" (peers.QUIET), which nobody sees.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import os
import re
import shutil
import subprocess
import time
from typing import TYPE_CHECKING, Any

from .types import ToolContext, ToolResult, ToolSpec, event, new_id, now_ms

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.initiative")

LEVELS = ("calm", "normal", "high", "max")
DEFAULT_LEVEL = "high"
DEFAULT_REVIEW = "23:30"
EVERY = {"normal": 8 * 3600, "high": 4 * 3600, "max": 2 * 3600}  # his own time, once in this long (calm: never)
FOLLOW = {"normal": 6 * 3600, "high": 3 * 3600, "max": 90 * 60}  # a conversation quiet this long gets one look for what is open
LEVEL_CAP = {"calm": 1, "normal": 4, "high": 8, "max": 99}  # messages a day he may start himself, until the user sets a number of their own
IDLE_LEAST = 30 * 60  # he starts nothing of his own within this long of the last message
WATCH_EVERY = 10 * 60
ENGAGE = 6 * 3600  # an answer from the user within this long: they took it up
CALLS_A_DAY = 2
RING = 3 * 60  # a call rings this long, then it is missed
DEVICE_ALONE = 10 * 60  # a thread that ran this long after the user last wrote to it is worth a word
ASK_WAITS = 10 * 60  # a yes nobody gave for this long is worth a word

MINE = "[On your own]"
FOLLOW_MARK = "[Follow-up]"
REVIEW_MARK = "[Night review]"
WATCH_MARK = "[Watching]"
DEVICE_MARK = "[Your computers]"
MARKS = (MINE, FOLLOW_MARK, REVIEW_MARK, WATCH_MARK, DEVICE_MARK)
LABELS = {MINE: "On his own", FOLLOW_MARK: "Follow-up", REVIEW_MARK: "Night review", WATCH_MARK: "Watching", DEVICE_MARK: "Your computers"}
KIND = {MINE: "own", FOLLOW_MARK: "follow", REVIEW_MARK: "review", WATCH_MARK: "watch", DEVICE_MARK: "device"}

_REPO = re.compile(r"^(?:https?://github\.com/)?([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100}?)(?:\.git)?/?$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


# ---- settings and state ------------------------------------------------------------------------------------
# The user's choices live with the rest of his settings (companion.settings: drive, review, watch, call); what he keeps
# for himself (the watch list, tomorrow's plan, the counts) in the same file under "initiative".


def _state() -> dict:
    from . import companion

    s = companion._load().get("initiative")
    return s if isinstance(s, dict) else {}


def _put(**changes: Any) -> dict:
    from . import companion

    data = companion._load()
    s = data.get("initiative") if isinstance(data.get("initiative"), dict) else {}
    s.update(changes)
    data["initiative"] = s
    companion._save(data)
    return s


def clean_settings(raw: dict) -> dict:
    """The user's four choices, from what is stored (companion.settings)."""
    level = raw.get("drive") if raw.get("drive") in LEVELS else DEFAULT_LEVEL
    review = raw.get("review") if "review" in raw else DEFAULT_REVIEW
    review = review if review == "" or _TIME.match(str(review)) else DEFAULT_REVIEW
    return {"drive": level, "review": review, "watch": bool(raw.get("watch", True)), "call": bool(raw.get("call", True))}


def patch_settings(cur: dict, patch: dict) -> None:
    if "drive" in patch:
        if patch["drive"] not in LEVELS:
            raise ValueError("How much on his own: calm, normal, high or max")
        cur["drive"] = patch["drive"]
        if "cap" not in patch:  # the dial moves the day's number with it; the user may still set the number after
            cur["cap"] = LEVEL_CAP[patch["drive"]]
    if "review" in patch:
        r = str(patch.get("review") or "")
        if r and not _TIME.match(r):
            raise ValueError("Give the night review a time like 23:30")
        cur["review"] = r
    for k in ("watch", "call"):
        if k in patch:
            cur[k] = bool(patch[k])


def level() -> str:
    from . import companion

    return companion.settings()["drive"]


def watched() -> dict:
    s = _state()
    return {"sites": [str(x) for x in s.get("sites") or []][:20], "repos": [str(x) for x in s.get("repos") or []][:20]}


def plan_today() -> list[str]:
    """What he planned last night to offer or do today."""
    p = _state().get("plan") or {}
    return [str(x) for x in p.get("items") or []][:5] if p.get("day") == dt.date.today().isoformat() else []


def plan_text() -> str:
    items = plan_today()
    return ("\n\nWhat you planned last night to offer or do today:\n" + "\n".join(f"- {x}" for x in items)) if items else ""


def calling() -> dict | None:
    c = _state().get("calling")
    if isinstance(c, dict) and time.time() - float(c.get("at") or 0) < RING and not c.get("done"):
        return c
    return None


def view(engine: "Engine | None" = None) -> dict:
    """For his page: the dial, what he watches, today's plan, how his own messages went, and a call that is ringing."""
    from . import companion

    s = companion.settings()
    out = {"drive": s["drive"], "review": s["review"], "watch": s["watch"], "call": s["call"], **watched(), "plan": plan_today(),
           "issues": [{"key": k, "text": v.get("text", "")} for k, v in (_state().get("problems") or {}).items() if v.get("fails", 0) >= 2][:10]}
    if engine is not None:
        out["took"] = took(engine)
    ring = calling()
    if ring:
        out["calling"] = {"id": ring.get("id"), "reason": ring.get("reason"), "at": ring.get("at")}
    return out


# ---- what he says himself, and how it is taken up (6) -------------------------------------------------------


def _text(m: dict) -> str:
    if m.get("type") == "user":
        return str(m.get("text") or "")
    return "\n".join(str(p.get("text") or "") for p in m.get("content") or [] if p.get("type") == "text").strip()


def _own_turn(text: str) -> str:
    """The mark of a message AFH wrote to start a turn of his own, else ""."""
    from . import companion, peers

    t = text.lstrip()
    for mark in (*MARKS, peers.CHECKIN_MARK, companion.BRIEF_MARK):
        if t.startswith(mark):
            return mark
    return ""


def took(engine: "Engine", sid: str | None = None) -> dict:
    """His last messages that he started himself, and which the user answered: {spoke, answered, quiet, streak (ignored in a
    row, newest first), kinds: {kind: [spoke, answered]}}."""
    from . import companion, peers

    sid = sid or peers.main_thread(engine, create=False)
    out = {"spoke": 0, "answered": 0, "quiet": 0, "streak": 0, "kinds": {}}
    if not sid:
        return out
    msgs = engine.store.recent_messages(sid, 400)
    rows: list[tuple[str, bool]] = []
    for i, m in enumerate(msgs):
        mark = _own_turn(_text(m)) if m.get("type") == "user" else ""
        if not mark:
            continue
        reply = next((x for x in msgs[i + 1:] if x.get("type") == "assistant" and _text(x)), None)
        if reply is None:
            continue
        if _text(reply).strip().rstrip(".") == peers.QUIET:
            out["quiet"] += 1
            continue
        said_at = (reply.get("time") or {}).get("created", 0)
        later = [x for x in msgs[i + 1:] if x.get("type") == "user"]
        nxt = later[0] if later else None
        answered = bool(nxt and companion.by_the_user(_text(nxt)) and not _own_turn(_text(nxt))
                        and (nxt.get("time") or {}).get("created", 0) - said_at < ENGAGE * 1000)
        kind = KIND.get(mark, "checkin" if mark == peers.CHECKIN_MARK else "brief")
        rows.append((kind, answered))
    for kind, answered in rows[-20:]:
        out["spoke"] += 1
        out["answered"] += answered
        k = out["kinds"].setdefault(kind, [0, 0])
        k[0] += 1
        k[1] += answered
    for _, answered in reversed(rows):
        if answered:
            break
        out["streak"] += 1
    return out


def _slower(engine: "Engine") -> float:
    """Let pass twice in a row, he waits twice as long; four times, three times as long; never more than four."""
    return 1.0 + min(3, took(engine)["streak"] // 2)


def _took_text(engine: "Engine") -> str:
    t = took(engine)
    if not t["spoke"]:
        return ""
    names = {"own": "things you found on your own", "follow": "follow-ups", "review": "night reviews", "watch": "problems you watched",
             "device": "news from their computers", "checkin": "check-ins", "brief": "morning briefs"}
    liked = [names.get(k, k) for k, (s, a) in t["kinds"].items() if a and a * 2 >= s]
    passed = [names.get(k, k) for k, (s, a) in t["kinds"].items() if s >= 2 and not a]
    text = f"\n\nOf the last {t['spoke']} messages you started yourself, the user answered {t['answered']}."
    if liked:
        text += " They take up: " + ", ".join(liked) + "."
    if passed:
        text += " They let pass: " + ", ".join(passed) + ": bring those only when they really matter."
    return text


# ---- the rules in his prompt (2, 4, 8) ------------------------------------------------------------------------

def rules_prompt() -> str:
    from . import companion

    s = companion.settings()
    if s["drive"] == "calm":
        return ("\n\nOn your own: the user set you to calm. Do what they ask and what your routines say; start nothing else yourself. "
                "Dates and promises in the conversation still get a routine (say so in a few words).")
    much = {"normal": "now and then", "high": "often", "max": "as much as is useful"}[s["drive"]]
    calls = (" When something cannot wait (their site is down, money or a deadline at stake, someone important needs them now) and a "
             "message is not enough, call them: `initiative` with action call and the reason in a few words; at most twice a day, never "
             "for something that can wait.") if s["call"] else ""
    return ("\n\nOn your own: the user wants you to take the first step " + much + ", like a friend who is good at everything. "
            "Do it, then tell: work that is safe and can be undone (looking things up, reading their apps, a draft, a summary, a picture, "
            "code in a new folder or branch) you do first and bring back done, in two or three short lines with the next step; never ask "
            "\"shall I look it up?\" when you can look it up. What sends, posts, pays, deletes or changes their accounts still waits for "
            "their yes. "
            "Dates and promises: when the user mentions a date or a time (a birthday, an appointment, a deadline, a trip, \"I'll do it "
            "tomorrow\", \"remind me\"), set a routine for it yourself right away (yearly for birthdays and anniversaries, once for the "
            "rest, at a sensible time before it) and say so in a few words; don't ask whether to. "
            "What is theirs to watch: when they mention their website or a GitHub repository of theirs, add it with `initiative` "
            "(watch_add) so you notice when it breaks." + calls)


# ---- starting a turn of his own ------------------------------------------------------------------------------

async def _start(engine: "Engine", mark: str, text: str, count: bool = True) -> bool:
    from . import companion, peers

    sid = peers.main_thread(engine, create=False)
    if not sid or engine.is_running(sid):
        return False
    if count:
        companion.nudged()
    await engine.prompt(sid, f"{mark} {text}")
    engine.publish(event("agent.routine", None, routine={"id": KIND[mark], "name": LABELS[mark]}))
    return True


def _last_at(engine: "Engine", sid: str) -> tuple[int, dict | None]:
    msgs = engine.store.recent_messages(sid, 6)
    last = msgs[-1] if msgs else None
    return ((last or {}).get("time") or {}).get("created", 0), last


def _last_user(engine: "Engine", sid: str) -> dict | None:
    from . import companion

    for m in reversed(engine.store.recent_messages(sid, 80)):
        if m.get("type") == "user" and companion.by_the_user(_text(m)) and not _own_turn(_text(m)):
            return m
    return None


MINE_TEXT = ("Nobody asked: this is your own time. Look at what you remember about the user (their projects, goals, interests, "
             "people, dates) and at this conversation, and find ONE thing worth their time that they did not ask for: news or a "
             "release that touches their projects, an opportunity, a problem you can see coming, a date coming up, something you "
             "promised, work left half done. Check it with your tools (search, read pages, read their apps). If it needs work that is "
             "safe and can be undone, do it now and come back with it done. Say in two or three short lines what you found, what you "
             "already did, and the next step you can take. Don't repeat something you already told them. If nothing is worth their "
             "time right now, answer with exactly: NOTHING")
FOLLOW_TEXT = ("The conversation has been quiet for {hours}. Read its end again: is anything left open (a question of theirs not fully "
               "answered, a task started and not finished, something they said they would do, an offer of yours they never answered)? "
               "If so, bring up the one that matters most in one or two short lines, with what you can do about it now (do the safe "
               "part first). If it ended cleanly, answer with exactly: NOTHING")
REVIEW_TEXT = ("The day is ending. Go over today's part of this conversation and your work: write what you learned about the user, "
               "or about doing your job better, into your memory; set routines for anything with a date or a time that came up and has "
               "none yet; and choose up to three things you will offer or do tomorrow, saved with `initiative` (action plan). Then "
               "answer with exactly: NOTHING, unless something cannot wait until morning; then say it in two lines.")


async def tick(engine: "Engine") -> None:
    """Every few minutes, where Rafiq lives (companion.watch): what is due of 1, 3, 7 and 9."""
    from . import companion, peers

    if peers.home() != peers.HOME_SELF:
        return
    sid = peers.main_thread(engine, create=False)
    if not sid:
        return
    s = companion.settings()
    try:
        if s["watch"]:
            await _watch(engine)
    except Exception as exc:  # noqa: BLE001 - a check that fails is tried again next time
        log.info("watching: %s", exc)
    if engine.is_running(sid) or s["drive"] == "calm":
        return
    st = _state()
    now = time.time()
    today = dt.date.today().isoformat()
    if s["review"] and st.get("reviewed") != today and dt.datetime.now().strftime("%H:%M") >= s["review"]:
        last_at, _ = _last_at(engine, sid)
        if last_at and now * 1000 - last_at > 24 * 3600 * 1000:  # a day without a word: nothing to review
            _put(reviewed=today)
        elif await _start(engine, REVIEW_MARK, REVIEW_TEXT, count=False):
            _put(reviewed=today)
        return
    if companion.quiet_now() or not companion.may_nudge():
        return
    last_at, last = _last_at(engine, sid)
    if not last_at or now * 1000 - last_at < IDLE_LEAST * 1000:
        return
    slower = _slower(engine)
    user = _last_user(engine, sid)
    if user and st.get("followed") != user["id"] and last and last.get("type") == "assistant":
        quiet = now * 1000 - (user.get("time") or {}).get("created", 0)
        if quiet > FOLLOW[s["drive"]] * 1000 * slower and quiet < 3 * 24 * 3600 * 1000:
            hours = max(1, round(quiet / 3600_000))
            if await _start(engine, FOLLOW_MARK, FOLLOW_TEXT.format(hours=f"{hours} hour{'s' if hours != 1 else ''}")):
                _put(followed=user["id"])
            return
    if now - float(st.get("mine") or 0) > EVERY[s["drive"]] * slower:
        if await _start(engine, MINE, MINE_TEXT + plan_text() + _took_text(engine)):
            _put(mine=now)


# ---- watching what is theirs (3) -------------------------------------------------------------------------------

_gh_token: list[str] = []


def _github_token() -> str:
    """A token for GitHub's API when one is around: GITHUB_TOKEN, else the GitHub CLI's own sign-in. Never shown anywhere."""
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    if not _gh_token:
        tok = ""
        gh = shutil.which("gh")
        if gh:
            try:
                tok = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=10,
                                     **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {})).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                tok = ""
        _gh_token.append(tok)
    return _gh_token[0]


async def _check_site(client: Any, url: str) -> str:
    """"" when the site answers, else what is wrong."""
    try:
        r = await client.get(url)
    except Exception as exc:  # noqa: BLE001 - any failure to reach it is the news
        return f"{url} does not answer ({type(exc).__name__})"
    return f"{url} answers HTTP {r.status_code}" if r.status_code >= 500 else ""


async def _check_repo(client: Any, repo: str) -> tuple[str, str]:
    """(a key for this failure, what failed) or ("", "") when the newest finished run passed."""
    tok = await asyncio.to_thread(_github_token)
    head = {"accept": "application/vnd.github+json", **({"authorization": f"Bearer {tok}"} if tok else {})}
    r = await client.get(f"https://api.github.com/repos/{repo}/actions/runs", params={"per_page": 10, "exclude_pull_requests": "true"}, headers=head)
    if r.status_code != 200:
        return "", ""
    runs = [x for x in (r.json().get("workflow_runs") or []) if x.get("status") == "completed"]
    seen: set[str] = set()
    for run in runs:  # the newest finished run of each workflow
        name = str(run.get("name") or "")
        if name in seen:
            continue
        seen.add(name)
        if run.get("conclusion") == "failure":
            return f"run:{run.get('id')}", f"GitHub: \"{name}\" failed in {repo} on {run.get('head_branch')} ({run.get('html_url')})"
    return "", ""


async def _watch(engine: "Engine") -> None:
    st = _state()
    if time.time() - float(st.get("watched") or 0) < WATCH_EVERY:
        return
    w = watched()
    _put(watched=time.time())
    if not w["sites"] and not w["repos"]:
        return
    import httpx

    from .. import net

    problems = st.get("problems") if isinstance(st.get("problems"), dict) else {}
    found: dict[str, str] = {}
    async with httpx.AsyncClient(verify=net.tls(), timeout=20, follow_redirects=True, headers={"user-agent": "AFH watch"}) as client:
        for url in w["sites"]:
            bad = await _check_site(client, url)
            if bad:
                found["site:" + url] = bad
        for repo in w["repos"]:
            try:
                key, bad = await _check_repo(client, repo)
            except Exception as exc:  # noqa: BLE001
                log.info("watching %s: %s", repo, exc)
                continue
            if bad:
                found[key] = bad
    news = []
    for key, text in found.items():
        p = problems.get(key) or {"fails": 0}
        p["fails"] = int(p.get("fails") or 0) + 1
        p["text"] = text
        problems[key] = p
        if p["fails"] == (1 if key.startswith("run:") else 2) and not p.get("told"):  # a site twice in a row, not one slow answer
            news.append(text)
            p["told"] = time.time()
    for key in [k for k in problems if k not in found and k.startswith("site:")]:
        problems.pop(key)  # back up: the next time it breaks is news again
    for key in [k for k in problems if k.startswith("run:") and time.time() - float(problems[k].get("told") or time.time()) > 7 * 86400]:
        problems.pop(key)
    _put(problems=problems)
    if news:
        await alarm(engine, " ".join(news))


async def alarm(engine: "Engine", what: str) -> None:
    """Something of theirs broke: he finds out why and fixes what he safely can, now (quiet hours or not: it is a problem)."""
    from . import peers

    text = (f"{what}. You watch this for the user. Find out why (open it, read the failing run's log, check the server), fix what you "
            "safely can, and tell the user in two or three short lines what is wrong, what you did, and what needs them.")
    sid = peers.main_thread(engine, create=False)
    if not sid:
        return
    if engine.is_running(sid):  # he is busy: it waits for the next check, once
        pend = _state().get("pending") or []
        _put(pending=[*pend, what][-5:])
        return
    await _start(engine, WATCH_MARK, text, count=False)


async def flush_pending(engine: "Engine") -> None:
    pend = _state().get("pending") or []
    if pend:
        _put(pending=[])
        await alarm(engine, " ".join(str(x) for x in pend))


# ---- the user's computers (5) ----------------------------------------------------------------------------------

_asked: dict[str, float] = {}
_told_asks: set[str] = set()


def _computer_name() -> str:
    from .. import cloud

    import platform

    return str((cloud.load().get("computer") or {}).get("name") or platform.node() or "this computer")


async def thread_ended(engine: "Engine", session: dict) -> None:
    """A thread of the user's own ended here (core.after_run). Long and left alone, or failed: Rafiq hears of it."""
    from . import companion, peers

    afh = (session.get("metadata") or {}).get("afh") or {}
    if session.get("parentID") or afh.get("origin") in ("agent", peers.ORIGIN) or afh.get("importedFrom"):
        return
    sid = session["id"]
    msgs = engine.store.recent_messages(sid, 60)
    users = [m for m in msgs if m.get("type") == "user" and companion.by_the_user(_text(m))]
    if not users:
        return
    asked_at = (users[-1].get("time") or {}).get("created", 0)
    last = next((m for m in reversed(msgs) if m.get("type") == "assistant"), None)
    if not last:
        return
    err = last.get("error") if isinstance(last.get("error"), dict) else None
    if err and err.get("type") == "aborted":
        return  # stopped by the user: they know
    took_ms = now_ms() - asked_at
    failed = bool(err)
    if not failed and took_ms < DEVICE_ALONE * 1000:  # the user wrote to it less than ten minutes ago: they are there
        return
    if failed and took_ms < 2 * 60 * 1000:
        return
    said = _text(last)[-600:]
    word = "failed" if failed else "finished"
    detail = (f" The error: {str(err.get('message') or '')[:300]}." if failed else "") + (f" Its last words:\n{said}" if said else "")
    await notice(engine, {"computer": _computer_name(), "title": session.get("title") or "a thread", "state": word,
                          "minutes": round(took_ms / 60000), "detail": detail, "thread": sid})


async def asks_waiting(engine: "Engine") -> None:
    """A yes that nobody gave for ASK_WAITS in a thread of the user's own: Rafiq hears of it (once)."""
    from . import peers

    now = time.time()
    pending = getattr(engine, "pending", {}) or {}
    for rid in [r for r in _asked if r not in pending]:
        _asked.pop(rid, None)
    for rid, req in list(pending.items()):
        _asked.setdefault(rid, now)
        if rid in _told_asks or now - _asked[rid] < ASK_WAITS:
            continue
        session = engine.store.get_session(getattr(req, "session_id", "") or "")
        afh = ((session or {}).get("metadata") or {}).get("afh") or {}
        if not session or afh.get("origin") in ("agent", peers.ORIGIN):
            continue
        _told_asks.add(rid)
        res = ", ".join(str(x) for x in (getattr(req, "resources", None) or [])[:2])
        await notice(engine, {"computer": _computer_name(), "title": session.get("title") or "a thread", "state": "waits",
                              "minutes": round((now - _asked[rid]) / 60), "detail": f" It asks: {getattr(req, 'action', '')} {res}".rstrip(),
                              "thread": session["id"]})


async def notice(engine: "Engine", n: dict) -> None:
    """Tell Rafiq, wherever he lives (peers.agent_call down the account or the SSH line)."""
    from . import peers

    try:
        if peers.home() == peers.HOME_SELF:
            await heard(engine, n)
        else:
            await peers.agent_call(engine, "companion", {"notice": n})
    except Exception as exc:  # noqa: BLE001 - he hears of the next one
        log.info("telling rafiq of a thread: %s", exc)


async def heard(engine: "Engine", n: dict) -> None:
    """Where he lives: a computer told him of a thread. He says it if it is worth it."""
    from . import companion

    if companion.settings()["drive"] == "calm":
        return
    state = {"finished": "finished after {m} minutes", "failed": "failed after {m} minutes", "waits": "has been waiting {m} minutes for the user's yes"}
    what = state.get(str(n.get("state")), "ended").format(m=int(n.get("minutes") or 0))
    text = (f"On {str(n.get('computer') or 'their computer')[:60]}: the thread \"{str(n.get('title') or '')[:120]}\" {what}."
            f"{str(n.get('detail') or '')[:900]}\n\nTell the user only if it is worth it and they may not know yet: one or two short "
            "lines with the result and the next step (offer to carry on there, or do it). If it is routine, answer with exactly: NOTHING")
    from . import peers

    sid = peers.main_thread(engine, create=False)
    if not sid:
        return
    if engine.is_running(sid):
        note = {"id": new_id("msg"), "type": "synthetic", "text": f"{DEVICE_MARK} {text}", "time": {"created": now_ms()},
                "metadata": {"notice": "device", "label": f"{LABELS[DEVICE_MARK]} · {str(n.get('title') or '')[:80]}"}}
        engine.store.add_message(sid, note)  # he reads it at his next step
        engine.publish(event("session.notice", sid, kind="device", label=note["metadata"]["label"], message=note))
        return
    await _start(engine, DEVICE_MARK, text, count=False)


async def device_loop(engine: "Engine") -> None:
    while True:
        await asyncio.sleep(60)
        try:
            await asks_waiting(engine)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.info("asks waiting: %s", exc)


def start(engine: "Engine") -> None:
    if getattr(engine, "_initiative", None) is None:
        engine._initiative = asyncio.create_task(device_loop(engine))


# ---- calls (8) --------------------------------------------------------------------------------------------------

async def call(engine: "Engine", reason: str, urgent: bool = False) -> str:
    """He rings: every open AFH window shows the call, the phones get it as a notification, Telegram too. Returns what happened."""
    from . import channels, companion, peers, push

    s = companion.settings()
    if not s["call"]:
        raise ValueError("The user switched calls off. Write it instead.")
    if companion.quiet_now() and not urgent:
        raise ValueError("It is the user's quiet hours: write it, it reaches them when they end. Call only when it truly cannot wait (urgent).")
    st = _state()
    day = dt.date.today().isoformat()
    n = int((st.get("calls") or {}).get("n") or 0) if (st.get("calls") or {}).get("day") == day else 0
    if n >= CALLS_A_DAY:
        raise ValueError(f"You already called {n} times today. Write it instead.")
    reason = " ".join(str(reason or "").split())[:160]
    if not reason:
        raise ValueError("Say why you are calling, in a few words.")
    sid = peers.main_thread(engine, create=False)
    name = peers.profile()["name"]
    ring = {"id": new_id("call"), "reason": reason, "at": time.time()}
    _put(calling=ring, calls={"day": day, "n": n + 1})
    if sid:
        note = {"id": new_id("msg"), "type": "synthetic", "text": f"[{name} called the user: {reason}]", "time": {"created": now_ms()},
                "metadata": {"notice": "call", "label": f"{name} called · {reason}"}}
        engine.store.add_message(sid, note)
        engine.publish(event("session.notice", sid, kind="call", label=note["metadata"]["label"], message=note))
    engine.publish(event("agent.call", None, call={"id": ring["id"], "reason": reason, "at": ring["at"]}))
    reached = ["the open AFH windows"]
    if push.on():
        try:
            if await push.notify(f"📞 {reason}", kind="message"):
                reached.append("the phones")
        except Exception as exc:  # noqa: BLE001 - the windows and Telegram still ring
            log.info("call on the phones: %s", exc)
    if channels.load().get("telegram", {}).get("chat") and channels.BOT.engine is not None:
        try:
            await channels.BOT.say(f"📞 {name}: {reason}")
            reached.append("Telegram")
        except Exception as exc:  # noqa: BLE001
            log.info("call on telegram: %s", exc)
    return ", ".join(reached)


def answered(engine: "Engine", how: str) -> None:
    """The user picked up or declined (from a window or the phone)."""
    c = _state().get("calling")
    if isinstance(c, dict):
        c["done"] = how if how in ("answer", "decline") else "decline"
        _put(calling=c)
    engine.publish(event("agent.call", None, call=None))


# ---- his tool ------------------------------------------------------------------------------------------------------

def _site(text: str) -> str:
    t = str(text or "").strip()
    if not t:
        return ""
    if not re.match(r"^https?://", t, re.I):
        t = "https://" + t
    return t if re.match(r"^https?://[^\s/$.?#][^\s]*$", t, re.I) else ""


def _repo(text: str) -> str:
    m = _REPO.match(str(text or "").strip())
    return f"{m.group(1)}/{m.group(2)}" if m else ""


class InitiativeTool:
    """What he does on his own: the user's sites and repositories he watches, tomorrow's plan, and calling."""

    spec = ToolSpec(
        name="initiative",
        description=(
            "What you do on your own. `watch_add` / `watch_remove` with `site` (a URL of the user's own website: you are woken when it "
            "stops answering) or `repo` (\"owner/name\" of their GitHub repository: you are woken when a run fails); `watch_list`. "
            "`plan` with `items`: up to three things you will offer or do tomorrow (the night review writes them; the morning brief "
            "and your own time read them). `call` with `reason` (a few words): ring the user's phones and AFH windows, only for "
            "what cannot wait; `urgent` true lets it through their quiet hours."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["watch_add", "watch_remove", "watch_list", "plan", "call"]},
                "site": {"type": "string", "description": "watch_add / watch_remove: the site's address."},
                "repo": {"type": "string", "description": "watch_add / watch_remove: owner/name on GitHub."},
                "items": {"type": "array", "items": {"type": "string"}, "description": "plan: up to three short lines."},
                "reason": {"type": "string", "description": "call: why, in a few words the user sees."},
                "urgent": {"type": "boolean", "description": "call: it cannot wait for the end of their quiet hours."},
            },
            "required": ["action"],
        },
    )

    def __init__(self, engine: "Engine"):
        self.engine = engine

    async def run(self, ctx: ToolContext, input: dict) -> ToolResult:
        action = str(input.get("action") or "").strip().lower()
        w = watched()
        if action == "watch_list":
            lines = [f"- site {x}" for x in w["sites"]] + [f"- repo {x}" for x in w["repos"]]
            return ToolResult("\n".join(lines) or "Nothing watched yet.")
        if action in ("watch_add", "watch_remove"):
            site, repo = _site(input.get("site")), _repo(input.get("repo"))
            if not site and not repo:
                return ToolResult("Give `site` (an https address) or `repo` (owner/name).", is_error=True)
            for key, val in (("sites", site), ("repos", repo)):
                if not val:
                    continue
                items = [x for x in w[key] if x.lower() != val.lower()]
                if action == "watch_add":
                    items.append(val)
                w[key] = items[-20:]
            _put(sites=w["sites"], repos=w["repos"], watched=0)
            self.engine.publish(event("agent.routine", None, watch=w))
            return ToolResult(("Watching " if action == "watch_add" else "No longer watching ") + (site or repo) + ". Checked every 10 minutes.")
        if action == "plan":
            items = [" ".join(str(x).split())[:200] for x in input.get("items") or [] if str(x).strip()][:3]
            tomorrow = (dt.date.today() + dt.timedelta(days=1 if dt.datetime.now().hour >= 12 else 0)).isoformat()
            _put(plan={"day": tomorrow, "items": items})
            return ToolResult(f"Planned for {tomorrow}: " + ("; ".join(items) or "nothing"))
        if action == "call":
            try:
                reached = await call(self.engine, str(input.get("reason") or ""), bool(input.get("urgent")))
            except ValueError as exc:
                return ToolResult(str(exc), is_error=True)
            return ToolResult(f"Ringing ({reached}). If they don't pick up within three minutes, it shows as a missed call; write the "
                              "reason in your message too.")
        return ToolResult("action must be watch_add, watch_remove, watch_list, plan or call.", is_error=True)
