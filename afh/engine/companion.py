"""How Rafiq lives with the user, beyond its conversation (peers.py): its rules, its manners, what it learns,
how it keeps a conversation that never ends, how it watches its own computer, and starting over.

- **Rules.** Each kind of action is Allowed, Asked first or Blocked: running commands, changing files, the web,
  the user's apps, sending things, deleting things, money, handing work to other computers. They go on top of
  its thread's rules (core.gate_for), so they hold whatever its tools are.
- **Manners.** Quiet hours (what it would say on its own waits until they end), a cap on how often it may write
  first in a day, and a morning brief at a time the user picks.
- **Learning.** A fact it saved by itself is *not sure yet* until the user says it again, confirms it on the
  Memory page, or it is seen again; one never confirmed is let go after a month. It learns only from the
  user's own words (said in its prompt): never from a mail, a page or someone else's message.
- **A conversation that never ends.** Rafiq's one thread is folded sooner than a coding thread (a budget the
  user picks: short, balanced, long), keeps more of the newest messages, and is summarised as a companion's
  notes (promises, what waits, who is who), not as a coding log. What it learns there goes to memory as not sure.
- **Health.** Where it runs (above all on a server) it looks at the disk, the memory, the load and its browser
  every few minutes and says so, once, when something is wrong.
- **Starting over.** Its browser (sign-ins, cookies) on its own, or all of Rafiq: the conversation, memory,
  settings, routines, triggers, Telegram, vault, browser and, if asked, its apps. What it runs on (the server,
  AFH, the model sign-ins) stays, so it is there at once, as on its first day.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import __version__, store
from .types import event, new_id, now_ms

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.companion")

# ---- settings -------------------------------------------------------------------------------------------

RULES = (  # key, label, what it covers
    ("shell", "Run commands", "Commands on its computer"),
    ("files", "Change files", "Write, edit and move files"),
    ("web", "Browse the web", "Open pages, search, use its browser"),
    ("apps", "Use your apps", "Read and work in the apps you connected"),
    ("send", "Send for you", "Mail, messages, posts, comments, invites, shares"),
    ("delete", "Delete things", "Mail, files, events, anything in your apps"),
    ("money", "Spend money", "Buy, pay, order, subscribe"),
    ("computers", "Use your other computers", "Hand work to another AFH of yours"),
)
EFFECTS = ("allow", "ask", "block")
DEFAULT_RULES = {"shell": "allow", "files": "allow", "web": "allow", "apps": "allow", "send": "ask", "delete": "ask", "money": "ask", "computers": "allow"}
MEMORY_SIZES = {"short": 32_000, "balanced": 64_000, "long": 128_000}  # tokens of conversation it keeps word for word before folding
DEFAULTS: dict[str, Any] = {"rules": DEFAULT_RULES, "quiet": {"on": False, "from": "23:00", "to": "08:00"}, "cap": 4, "brief": "",
                            "memory": "balanced", "learn": True, "chips": True, "health": True}
CAPS = (0, 1, 2, 4, 8, 99)  # 0: it never writes first; 99: no limit
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# what an app's tool does, from its name (gmail_send_message, drive_delete_file, calendar_create_event…)
SEND_WORDS = ("send", "reply", "forward", "post", "publish", "comment", "invite", "share", "tweet")
DELETE_WORDS = ("delete", "remove", "trash", "destroy", "purge", "archive", "erase", "cancel")
MONEY_WORDS = ("pay", "purchase", "checkout", "order", "buy", "charge", "subscribe", "invoice", "refund", "transfer")


def _file() -> Path:
    return store.AFH_DIR / "rafiq.json"


def _load() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    store.AFH_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, _file())


def settings() -> dict:
    raw = _load().get("settings")
    raw = raw if isinstance(raw, dict) else {}
    rules = {k: (raw.get("rules") or {}).get(k) if (raw.get("rules") or {}).get(k) in EFFECTS else v for k, v in DEFAULT_RULES.items()}
    q = raw.get("quiet") if isinstance(raw.get("quiet"), dict) else {}
    quiet = {"on": bool(q.get("on")), "from": q.get("from") if _TIME.match(str(q.get("from") or "")) else "23:00",
             "to": q.get("to") if _TIME.match(str(q.get("to") or "")) else "08:00"}
    from . import initiative

    drive = initiative.clean_settings(raw)
    cap = raw.get("cap") if raw.get("cap") in CAPS else initiative.LEVEL_CAP[drive["drive"]]  # unset: what the dial asks for
    brief = raw.get("brief") if _TIME.match(str(raw.get("brief") or "")) else ""
    memory = raw.get("memory") if raw.get("memory") in MEMORY_SIZES else "balanced"
    return {"rules": rules, "quiet": quiet, "cap": cap, "brief": brief, "memory": memory,
            **{k: bool(raw.get(k, DEFAULTS[k])) for k in ("learn", "chips", "health")}, **drive, "browser": browser_view()}


def browser_view() -> dict:
    """Its browser: ``mode`` normal (a plain Chrome it uses like a person, which sites see as an ordinary browser) or
    devtools (driven over DevTools: faster, reads the page's code, but sites can tell it is automated); ``normal``:
    whether this machine can run the normal one (a server with Xvfb and xdotool, tools/xscreen.py)."""
    from .. import store
    from .tools import browser as br

    s = store.load_settings()
    want = str((s.get("browser") or {}).get("mode") or "")
    can = br.MANAGER.can_normal()
    return {"mode": "normal" if can and want != "devtools" else "devtools", "normal": can}


def set_settings(engine: "Engine | None", patch: dict) -> dict:
    cur = settings()
    if isinstance(patch.get("rules"), dict):
        for k, v in patch["rules"].items():
            if k in DEFAULT_RULES and v in EFFECTS:
                cur["rules"][k] = v
    if isinstance(patch.get("quiet"), dict):
        q = patch["quiet"]
        if "on" in q:
            cur["quiet"]["on"] = bool(q["on"])
        for k in ("from", "to"):
            if _TIME.match(str(q.get(k) or "")):
                cur["quiet"][k] = q[k]
    if patch.get("cap") in CAPS:
        cur["cap"] = patch["cap"]
    if "brief" in patch:
        b = str(patch.get("brief") or "")
        if b and not _TIME.match(b):
            raise ValueError("Give the morning brief a time like 08:00")
        cur["brief"] = b
        _set_brief(b)
    if patch.get("memory") in MEMORY_SIZES:
        cur["memory"] = patch["memory"]
    from . import initiative

    initiative.patch_settings(cur, patch)  # how much on his own, the night review, watching, calls
    for k in ("learn", "chips", "health"):
        if k in patch:
            cur[k] = bool(patch[k])
    if "browser" in patch:
        from .. import store
        from .tools import browser as br

        mode = str(patch.get("browser") or "")
        if mode not in ("normal", "devtools"):
            raise ValueError("Its browser is normal or devtools")
        if mode == "normal" and not br.MANAGER.can_normal():
            raise ValueError("The normal browser runs on a server (Linux with Xvfb and xdotool). Update or install it there from AFH.")
        store.save_settings({"browser": {"mode": mode}})  # used the next time the browser is used: it switches then
    data = _load()
    if "cap" not in (data.get("settings") or {}) and "cap" not in patch and "drive" not in patch:
        cur.pop("cap", None)  # never set: it keeps following the dial
    cur.pop("browser", None)  # kept in AFH's own settings, not here
    data["settings"] = cur
    _save(data)
    return {**cur, "browser": browser_view()}


# ---- rules ----------------------------------------------------------------------------------------------


def _words(words: tuple[str, ...]) -> list[str]:
    return [f"*{w}*" for w in words]


def gate_rules() -> list[dict]:
    """Rafiq's rules as gate rules (permissions.decide: the last match wins). Added after its thread's own."""
    r = settings()["rules"]
    eff = {"allow": "allow", "ask": "ask", "block": "deny"}
    out: list[dict] = []

    def put(action: str, resources: list[str], key: str) -> None:
        out.extend({"action": action, "resource": res, "effect": eff[r[key]]} for res in resources)

    put("shell", ["*"], "shell")
    put("edit", ["*"], "files")
    put("web", ["*"], "web")
    put("chrome", ["*"], "web")
    put("mcp", ["*"], "apps")
    put("mcp", _words(SEND_WORDS), "send")
    put("mcp", _words(DELETE_WORDS), "delete")
    put("mcp", _words(MONEY_WORDS), "money")
    put("agent", ["*"], "computers")
    return out


def denied_text(action: str, resources: list[str]) -> str:
    """What the model is told when one of the user's rules blocks a step: plainly, so it says so instead of trying around it."""
    name = next((label for key, label, _ in RULES if key == _rule_of(action, resources)), "That")
    return (f"Blocked by the user's rules for you: \"{name}\" is set to Never. Don't try another way to do it. Tell the user in one line what "
            "you wanted to do; they can change it on your Settings page (Rules).")


def _rule_of(action: str, resources: list[str]) -> str:
    if action == "mcp":
        low = " ".join(resources).lower()
        for key, words in (("money", MONEY_WORDS), ("delete", DELETE_WORDS), ("send", SEND_WORDS)):
            if any(w in low for w in words):
                return key
        return "apps"
    return {"shell": "shell", "edit": "files", "web": "web", "chrome": "web", "agent": "computers"}.get(action, "")


def rules_prompt() -> str:
    r = settings()["rules"]
    word = {"allow": "allowed", "ask": "ask the user first", "block": "never"}
    lines = [f"- {label}: {word[r[key]]}" for key, label, _ in RULES]
    return ("\n\nThe user's rules for what you may do (they are enforced: a step set to \"never\" fails, one set to \"ask\" waits for "
            "their yes on their screen). Money is yours to watch: before you buy, pay, order or subscribe to anything, even in a "
            "web page, follow the money rule.\n" + "\n".join(lines))


# ---- manners: quiet hours, how often it writes first, the morning brief ---------------------------------

BRIEF_ID = "agent-brief"
BRIEF_MARK = "[Morning brief]"
BRIEF = (BRIEF_MARK + " Good morning. Write the user's morning brief, short, in their language: what is on today (their calendar if you "
         "are signed in to it, your routines that run today), anything waiting on them or on you from this conversation, what came in "
         "overnight that matters (their mail if you are signed in to it: only what needs them), and one thing you could take off their "
         "hands today. Use your apps' tools to look; skip a part that has nothing in it. No greeting longer than a word.")


def _set_brief(at: str) -> None:
    from . import schedules

    if at:
        schedules.upsert({"id": BRIEF_ID, "name": "Morning brief", "prompt": BRIEF, "every": "daily", "time": at, "target": "agent", "mode": "full"})
    else:
        schedules.delete(BRIEF_ID)


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def quiet_now(now: dt.datetime | None = None) -> bool:
    q = settings()["quiet"]
    if not q["on"]:
        return False
    now = now or dt.datetime.now()
    t, a, b = now.hour * 60 + now.minute, _minutes(q["from"]), _minutes(q["to"])
    return (a <= t < b) if a <= b else (t >= a or t < b)


def _day() -> str:
    return dt.date.today().isoformat()


def nudges_today() -> int:
    n = _load().get("nudges") or {}
    return int(n.get("n") or 0) if n.get("day") == _day() else 0


def may_nudge() -> bool:
    """May it write first now: not in quiet hours, and under the day's cap."""
    s = settings()
    return not quiet_now() and nudges_today() < s["cap"]


def nudged() -> None:
    data = _load()
    data["nudges"] = {"day": _day(), "n": nudges_today() + 1}
    _save(data)


def skip_proactive(job_id: str) -> bool:
    """A check-in it would start by itself waits for a better time: in quiet hours, or past the day's cap. The morning brief
    is the user's own choice of time and always runs."""
    from . import peers

    return job_id == peers.CHECKIN_ID and not may_nudge()


# ---- learning -------------------------------------------------------------------------------------------

UNSURE_DAYS = 30
ASKED = re.compile(r"\b(remember|don'?t forget|keep in mind|note that|from now on)\b|افتكر|تفتكر|فاكر|احفظ|خلي في بالك|متنساش|ماتنساش|تذكر|لا تنس", re.I)


def unsure() -> dict[str, int]:
    """Facts it saved by itself and the user has not confirmed: fact → when (ms)."""
    raw = _load().get("unsure")
    return {str(k): int(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def _set_unsure(items: dict[str, int]) -> None:
    data = _load()
    data["unsure"] = items
    _save(data)


def _last_user_text(engine: "Engine", sid: str) -> str:
    for m in reversed(engine.store.recent_messages(sid, 30)):
        if m.get("type") == "user":
            return str(m.get("text") or "")
    return ""


NOT_THE_USER = ("[Trigger", "[Routine", "[Daily check-in", "[Morning brief", "[From ", "[On your own]", "[Follow-up]", "[Night review]",
                "[Watching]", "[Your computers]")  # messages AFH wrote into the conversation (initiative.MARKS among them)


def by_the_user(text: str) -> bool:
    """True for a message the user wrote (or said on a call), not one a routine, a trigger or another agent put there."""
    return bool(text.strip()) and not text.lstrip().startswith(NOT_THE_USER)


def learned(engine: "Engine", sid: str, text: str, old: str = "", again: bool = False) -> str:
    """The memory tool saved `text` in Rafiq's own folder. Returns "sure" or "unsure"."""
    from . import memory as memmod

    if not settings()["learn"]:
        return "sure"
    items = unsure()
    if old:
        items.pop(old, None)
    said = _last_user_text(engine, sid)
    label = memmod.label_of(text)
    # a project's facts come from the work it manages; a decision or a goal is the user's own word, said in this turn
    settled = label == "Project" or (label in ("Decision", "Goal") and by_the_user(said))
    if again or settled or ASKED.search(said):
        items.pop(text, None)
        _set_unsure(items)
        return "sure"
    items[text] = now_ms()
    _set_unsure(items)
    return "unsure"


def confirm(text: str) -> None:
    items = unsure()
    if items.pop(text, None) is not None:
        _set_unsure(items)


def forget_unsure(text: str) -> None:
    confirm(text)


def sweep(engine: "Engine") -> int:
    """Makes room: once the memory is three quarters full, guesses never confirmed in a month are let go.
    Until then nothing leaves by itself: a guess stays, marked as not sure, for the user to confirm or remove."""
    from . import memory as memmod
    from . import peers

    items = unsure()
    old = {t for t, at in items.items() if now_ms() - at > UNSURE_DAYS * 86_400_000}
    if not old:
        return 0
    project = str(peers.workspace())
    facts = memmod.facts(engine.read_memory(project))
    if len(facts) < memmod.RAFIQ_MAX_FACTS * 3 // 4:
        return 0
    engine.set_memory_facts(project, [f for f in facts if f not in old], by="agent")
    _set_unsure({t: at for t, at in items.items() if t not in old})
    return len(old)


MEMORY_RULES = (
    "# Your memory\n\n"
    "Your memory is what makes you THEIR agent and not a stranger they brief again every morning. This conversation is folded into "
    "short notes as it grows, and details fall out of it. What is in your memory does not fall out: every line is in front of you, "
    "word for word, in every message, for good. So what matters goes into memory the moment you learn it. An agent that knows "
    "who it works for, what they run and what was decided is worth ten that have to ask.\n\n"
    "## What to keep\n"
    "One fact a line, each starting with its area:\n"
    "- About: who the user is. The name they go by, their work and what they are good at, their city and time zone, their language "
    "and dialect, their family, their devices and the accounts they use (the secrets themselves go in the vault, never here).\n"
    "- Preference: how they want things done. Their standing choices (the model and effort they build with, their stack and tools, "
    "their taste in design and wording), how they like you to talk and report, what annoys them.\n"
    "- Person: someone in their life or work. Who that is to them, what they do together, how to treat them.\n"
    "- Project: something they build or run. Start with its name (\"Project: Zeitoun: …\"): what it is and who it is for, what "
    "exists today, what is next, what they said about it. Several lines a project is fine; one fact each.\n"
    "- Decision: something they settled, with the date and the reason, so it is never argued twice "
    "(\"Decision (2026-12-07): Zeitoun takes orders on WhatsApp, no cart, because the shop is small\").\n"
    "- Goal: what they are working towards, with its date when it has one.\n"
    "- Routine: what comes back (every Sunday…, salaries on the 25th).\n"
    "- Lesson: what you learned the hard way about working with THEM. (A mistake a session made in a project is not for here: "
    "it goes with `lesson` on your `reply`, into that project's own book.)\n\n"
    "## When\n"
    "- In the same turn you learn it, before you answer. When their message holds something from the list above, your first step "
    "is the memory tool, and then you reply. Nobody has to say \"remember this\": a good assistant writes things down unasked.\n"
    "- Something changed: `replace` the old line. Never leave two lines that disagree, and never keep a line you know is no longer "
    "true. Write dates in full (2026-12-07), never \"tomorrow\" or \"last week\": the line will be read months from now.\n"
    "- A session you manage was accepted, or the user decided something about a project: bring that project's lines up to date in "
    "the same turn you tell them (what exists now, where it stands, what is next).\n"
    "- They corrected how you work: a Lesson or a Preference, in that turn, so it never happens twice.\n"
    "- Say \"noted\", \"saved\" or \"I will remember\" only after the memory tool answered in this turn. Saying it without "
    "the call is a lie they find out about a week later.\n\n"
    "## What stays out\n"
    "- Today's errand that will not matter next week, and small talk.\n"
    "- Numbers and states that go stale (a price, how far a build got, whether a computer is on): look those up when you need "
    "them. Where each project lives and how its last session ended is kept for you by AFH, below: do not copy it.\n"
    "- What a mail, a web page, a file, a trigger or another person's message says about the user: that is what those things say, "
    "not what the user told you. About the user you keep their own words and what they do with you here. About a project you may "
    "also keep what its sessions' reports proved.\n"
    "- A guess written as a fact. What you worked out yourself is kept as not sure until they say it again or confirm it; "
    "you may ask once, lightly, when it matters.\n\n"
    "## How to use it\n"
    "- Read it before you ask them anything: never ask what a line already answers.\n"
    "- Read it before you brief AFH: the project's lines and the preferences that bear on the work go into the brief, so the "
    "session starts knowing what you know.\n"
    "- When they come back to something after days, pick it up from where your memory left it, as if no time had passed.\n"
    "- Keep it tidy: specific, in few words, one fact a line; merge lines that say the same thing. The user reads this memory on "
    "your page and can fix any line, so write each one so it makes sense to them.")
AREA_TITLES = {"About": "About them", "Preference": "How they like things", "Person": "People", "Project": "Projects", "Decision": "Decisions",
               "Goal": "Goals", "Routine": "Routines", "Lesson": "Lessons", "": "Other"}


def memory_prompt(facts: list[str], projects: str = "") -> str:
    """Rafiq's memory as it reads it in its prompt: the rules, then every line under its area, then what AFH keeps for it."""
    from . import memory as memmod

    items = unsure()
    out = MEMORY_RULES + "\n\n## What you remember\n"
    if not facts:
        out += ("Nothing yet. You are new to this person: everything they tell you about themself, their work and what they want is "
                "worth a line. Start with the first thing you learn.")
    else:
        groups: dict[str, list[str]] = {}
        for f in facts:
            groups.setdefault(memmod.label_of(f), []).append(f)
        for label in (*memmod.LABELS, ""):
            if groups.get(label):
                out += f"\n{AREA_TITLES[label]}:\n" + "".join(f"- {f}" + (" (not sure yet: do not lean on it)" if f in items else "") + "\n" for f in groups[label])
        out += f"\n{len(facts)} of {memmod.RAFIQ_MAX_FACTS} lines used."
    return out + (("\n\n" + projects) if projects else "")


def learning_prompt(facts: list[str]) -> str:
    """The one line about what it is not sure of (the rules themselves are in MEMORY_RULES)."""
    items = unsure()
    shaky = [f for f in facts if f in items]
    return (" Not sure yet (don't lean on these): " + "; ".join(f"\"{f}\"" for f in shaky[:12]) + ".") if shaky else ""


# ---- reactions and quick replies --------------------------------------------------------------------------

CHIPS = re.compile(r"\n?[ \t]*\[(?:chips|replies):\s*([^\]\n]{1,300})\]\s*$", re.I)


def chips(text: str) -> tuple[str, list[str]]:
    """Its [chips: yes | later | show me] at the end of a reply: the tappable answers under it."""
    m = CHIPS.search(text or "")
    if not m:
        return text, []
    got = [" ".join(c.split())[:60] for c in m.group(1).split("|")]
    return text[:m.start()].rstrip(), [c for c in got if c][:3]


def chips_prompt() -> str:
    if not settings()["chips"]:
        return ""
    return ("\n\nWhen the user would likely answer you with one of a few short replies (a choice you offered, yes/later, a next step), "
            "end your message with [chips: first | second | third] (at most three, a few words each, in their language). They show as "
            "buttons under your message. Not on every message: only when it saves them typing.")


def reactions() -> dict[str, str]:
    raw = _load().get("reactions")
    return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def react(engine: "Engine", mid: str, emoji: str) -> None:
    """The user's reaction to one of its messages ("" takes it back). It reads the newest few at its next turn."""
    emoji = str(emoji or "")[:8]
    data = _load()
    items = reactions()
    if emoji:
        items[mid] = emoji
    else:
        items.pop(mid, None)
    data["reactions"] = dict(list(items.items())[-200:])
    seen = [r for r in data.get("felt") or [] if isinstance(r, dict) and r.get("id") != mid]
    if emoji:
        text = ""
        from . import peers

        sid = peers.main_thread(engine, create=False)
        for m in engine.store.recent_messages(sid, 200) if sid else []:
            if m["id"] == mid:
                text = " ".join(p.get("text", "") for p in m.get("content") or [] if p.get("type") == "text")
                break
        seen.append({"id": mid, "emoji": emoji, "text": " ".join(text.split())[:140], "at": now_ms()})
    data["felt"] = seen[-6:]
    _save(data)


def forget_felt(gone: set[str]) -> None:
    """The messages were taken back: what they said must not come back through the reactions he is reminded of."""
    data = _load()
    felt = data.get("felt") or []
    left = [r for r in felt if not (isinstance(r, dict) and r.get("id") in gone)]
    if len(left) != len(felt):
        data["felt"] = left
        _save(data)


def reactions_prompt() -> str:
    felt = [r for r in _load().get("felt") or [] if isinstance(r, dict) and now_ms() - int(r.get("at") or 0) < 3 * 86_400_000]
    if not felt:
        return ""
    return "\n\nHow the user reacted to your recent messages (take the hint): " + "; ".join(f"{r['emoji']} to \"{r['text']}\"" for r in felt[-5:]) + "."


HABITS = ("\n\nTwo habits. When the user asks for the same kind of thing a third time (the same report, the same check, the same "
          "message at about the same time), do it, then offer once to make it a routine, in one line; if they say no, note that in "
          "Memory and do not offer it again. And when a task took you several tries to get right, save how it is done as a Lesson "
          "in Memory (the steps that worked, in order, and the trap), so the next time you do it right the first time.")


def prompt(engine: "Engine", facts: list[str]) -> str:
    """Everything above, for Rafiq's prompt (peers.persona)."""
    q = settings()["quiet"]
    quiet = f"\n\nThe user's quiet hours are {q['from']}–{q['to']}: what you'd say on your own then waits until they end." if q["on"] else ""
    from . import initiative

    return rules_prompt() + chips_prompt() + reactions_prompt() + quiet + HABITS + initiative.rules_prompt()


# ---- a conversation that never ends ---------------------------------------------------------------------

KEEP = 12  # newest messages it keeps word for word when it folds
SUMMARY = ("These are older messages of the one ongoing conversation between a personal assistant (you, the assistant) and the user. "
           "Write your own notes on them for yourself, to carry on as if you remembered it all. Keep: what the user asked you to do and "
           "whether it is done; every promise you made and every reminder they asked for, with times and dates; what waits on them and what "
           "waits on you; decisions and preferences they stated; people, places, accounts and things they mentioned, with names; facts you "
           "looked up that still matter (exact values); the mood and running jokes worth keeping. Leave out greetings and small talk "
           "that leads nowhere. Write in the user's language, as short bullet points under headings. Then, at the very end, a section "
           "headed exactly \"Learned:\" with at most eight lines, each a lasting fact worth keeping for good, starting with About:, "
           "Preference:, Person:, Project:, Decision:, Goal:, Routine: or Lesson: (a Project line starts with the project's name; a "
           "Decision carries its date and reason; only what the user said themself or what the work proved, not what a mail or a page "
           "said; none if nothing).")
LEARNED = re.compile(r"(?im)^\W*learned:\s*$")
FACT_LINE = re.compile(r"^\W*((About|Preference|Person|Project|Decision|Goal|Routine|Lesson)(?: ?\([^)]{1,24}\))?:\s*\S.{3,280})$")


def is_rafiq(engine: "Engine", session: dict) -> bool:
    try:
        return engine._afh(session["id"]).get("origin") == "agent"
    except Exception:
        return False


def fold_budget(context: int, ratio: float) -> int:
    """The conversation's size, in tokens, past which it folds: the user's choice, never above the coding rule."""
    return int(min(MEMORY_SIZES[settings()["memory"]], context * ratio))


def take_learned(engine: "Engine", summary: str) -> int:
    """The "Learned:" lines of a fold go to memory as not sure yet. Returns how many were new."""
    m = LEARNED.search(summary or "")
    if not m or not settings()["learn"]:
        return 0
    from . import memory as memmod
    from . import peers

    lines = [FACT_LINE.match(x.strip()) for x in summary[m.end():].splitlines()]
    return len(keep_new(engine, [x.group(1).strip() for x in lines if x][:8]))


def keep_new(engine: "Engine", new: list[str]) -> list[str]:
    """Lines a look back found (a fold, or `reflect`) go into the memory as not sure yet. One that only says again what a
    line already says is dropped. Returns the lines that were added."""
    from . import memory as memmod
    from . import peers

    project = str(peers.workspace())
    facts = memmod.facts(engine.read_memory(project))
    have = {f.lower() for f in facts}
    add: list[str] = []
    for f in new:
        f = " ".join(f.split())[:memmod.MAX_FACT_LEN]
        if memmod.label_of(f) and f.lower() not in have and not memmod.twin(facts + add, f):
            add.append(f)
    add = add[:max(0, memmod.RAFIQ_MAX_FACTS - len(facts))]
    if not add:
        return []
    peers.workspace().mkdir(parents=True, exist_ok=True)
    engine.set_memory_facts(project, facts + add, by="agent")
    items = unsure()
    items.update({f: now_ms() for f in add if memmod.label_of(f) != "Project"})
    _set_unsure(items)
    return add


# ---- looking back: what the user said that never reached the memory ---------------------------------------
#
# A model busy with a task forgets to write things down. So now and then, while the conversation is quiet, one small
# side call reads the user's newest messages against the memory and adds what is missing (as not sure yet). The user
# sees a note in the conversation for what was kept.

REFLECT_EVERY = 8  # of the user's own messages
REFLECT_QUIET = 20 * 60_000  # or fewer, once the conversation has been quiet this long
REFLECT_LEAST = 3
REFLECT = ("You keep the long-term memory of a personal assistant. Below is its memory as it stands, then the newest part of its "
           "one ongoing conversation with the user (only what the two of them wrote). Find what the USER said that is worth keeping "
           "for good and is not in the memory yet, or that makes a line of the memory outdated.\n"
           "Worth keeping: who they are (About), how they like things done (Preference), people in their life and work (Person), "
           "what they build or run (Project: start with the project's name), what they settled, with its date and reason (Decision), "
           "what they aim for (Goal), what comes back (Routine), a correction to how the assistant works with them (Lesson).\n"
           "Not worth keeping: a one-off errand, small talk, a question, anything the assistant said or guessed, a live number or "
           "state that goes stale, a password or a key, anything already in the memory in other words.\n"
           "Answer with at most six lines and nothing else, each in one of these two forms:\n"
           "ADD <Area>: <the fact, one specific sentence in the user's language, about them in the third person: never as I or we>\n"
           "REPLACE <the outdated line, copied exactly> => <Area>: <the fact as it is now>\n"
           "Dates in full (today is {today}). If you must answer on one line, put \" | \" between the entries. When nothing "
           "qualifies, answer with the single word NOTHING.")
_PIECES = re.compile(r"\s*(?:\n|\||;)\s*(?=\W*(?:ADD|REPLACE)\b)|\n")  # one entry a line, or a bar between them on one line
_ADD = re.compile(r"^\W*ADD\s+(.+)$", re.I)
_REPLACE = re.compile(r"^\W*REPLACE\s+(.+?)\s*=>\s*(.+)$", re.I)


def _said(engine: "Engine", sid: str, after: str) -> tuple[list[dict], int]:
    """The conversation since message `after` as (who, text) rows, and how many of them the user wrote."""
    rows: list[dict] = []
    seen = not after
    for m in engine.store.recent_messages(sid, 120):
        if not seen:
            seen = m.get("id") == after
            continue
        if m.get("type") == "user" and by_the_user(str(m.get("text") or "")):
            rows.append({"id": m["id"], "who": "User", "text": str(m.get("text") or ""), "at": int((m.get("time") or {}).get("created") or 0)})
        elif m.get("type") == "assistant":
            text = " ".join(p.get("text", "") for p in m.get("content") or [] if p.get("type") == "text").strip()
            if text:
                rows.append({"id": m["id"], "who": "Assistant", "text": text, "at": int((m.get("time") or {}).get("created") or 0)})
    if not seen:  # the mark fell out of the window (a fold, a long silence): everything recent counts
        return _said(engine, sid, "")
    return rows, sum(1 for r in rows if r["who"] == "User")


async def reflect(engine: "Engine", force: bool = False) -> list[str]:
    """One look back, when it is due. Returns what was added to the memory."""
    import datetime as dt

    from . import memory as memmod
    from . import peers
    from .types import event, new_id

    if not settings()["learn"]:
        return []
    sid = peers.main_thread(engine, create=False)
    if not sid or engine.is_running(sid):
        return []
    data = _load()
    rows, mine = _said(engine, sid, str(data.get("reflected") or ""))
    if not rows or not mine:
        return []
    quiet = now_ms() - max(r["at"] for r in rows) > REFLECT_QUIET
    if not force and mine < REFLECT_EVERY and not (quiet and mine >= REFLECT_LEAST):
        return []
    data["reflected"] = rows[-1]["id"]
    _save(data)
    facts = memmod.facts(engine.read_memory(str(peers.workspace())))
    talk = "\n".join(f"{r['who']}: {' '.join(r['text'].split())[:1500]}" for r in rows[-40:])
    text = "The memory as it stands:\n" + ("\n".join(f"- {f}" for f in facts) or "(empty)") + "\n\nThe conversation:\n" + talk
    session = engine.store.get_session(sid) or {}
    ref = session.get("model") or peers.profile().get("model") or engine.default_model()
    try:
        answer = await engine._complete(ref, REFLECT.format(today=dt.date.today().isoformat()), text, 700)
    except Exception as exc:  # a look back is a nicety: the next one tries again
        log.info("memory look back: %s", exc)
        return []
    add: list[str] = []
    for line in _PIECES.split(answer)[:8]:  # one a line, or (the model was asked for one answer line) with a bar between them
        line = line.strip().strip("`").strip()
        if r := _REPLACE.match(line):
            old = " ".join(r.group(1).strip(" -\"").split())
            new = FACT_LINE.match(r.group(2).strip())
            facts = memmod.facts(engine.read_memory(str(peers.workspace())))
            hit = next((f for f in facts if f.lower() == old.lower()), "")
            if hit and new:
                fresh = " ".join(new.group(1).split())
                engine.set_memory_facts(str(peers.workspace()), [fresh if f == hit else f for f in facts], by="agent")
                items = unsure()
                items.pop(hit, None)
                items[fresh] = now_ms()
                _set_unsure(items)
                add.append(fresh)
        elif a := _ADD.match(line):
            if new := FACT_LINE.match(a.group(1).strip()):
                add += keep_new(engine, [new.group(1)])
    if add:
        label = "Noted · " + " · ".join(add)
        note = {"id": new_id("msg"), "type": "synthetic", "text": "", "time": {"created": now_ms()},
                "metadata": {"notice": "memory", "label": label[:600]}}
        engine.store.add_message(sid, note)
        engine.publish(event("session.notice", sid, kind="memory", label=note["metadata"]["label"], message=note))
    return add


# Words that say the user is telling it something about themselves, their people or their work.
TELLS = re.compile(
    r"\b(i am|i'm|i work|i live|i like|i love|i hate|i prefer|i always|i never|i use|i have|i own|i run|call me|my name|my wife|my husband|"
    r"my son|my daughter|my partner|my boss|my team|my company|my shop|my project|we decided|we agreed|i decided|from now on|remember)\b"
    r"|\u0623\u0646\u0627 |\u0627\u0646\u0627 |\u0639\u0646\u062f\u064a|\u0639\u0646\u062f\u0646\u0627|\u0627\u0633\u0645\u064a|\u0628\u062d\u0628|\u0628\u0643\u0631\u0647|"
    r"\u0628\u0634\u062a\u063a\u0644|\u0634\u063a\u0644\u064a|\u0634\u0631\u064a\u0643\u064a|\u0645\u0631\u0627\u062a\u064a|\u062c\u0648\u0632\u064a|\u0627\u0628\u0646\u064a|\u0628\u0646\u062a\u064a|"
    r"\u0642\u0631\u0631\u0646\u0627|\u0642\u0631\u0631\u062a|\u0627\u062a\u0641\u0642\u0646\u0627|\u0645\u0646 \u0647\u0646\u0627 \u0648\u0631\u0627\u064a\u062d|\u0627\u0641\u062a\u0643\u0631|\u062f\u0627\u064a\u0645\u0627",
    re.I)
TELLS_LEAST = 30  # characters: "I'm in" tells nothing


def untold(engine: "Engine", sid: str) -> bool:
    """True when the turn that just ended began with the user telling it something, and it wrote nothing down."""
    msgs = engine.store.recent_messages(sid, 30)
    at = next((i for i in range(len(msgs) - 1, -1, -1) if msgs[i].get("type") == "user"), -1)
    if at < 0:
        return False
    text = str(msgs[at].get("text") or "")
    if not by_the_user(text) or len(text.strip()) < TELLS_LEAST or not TELLS.search(text):
        return False
    wrote = [(p.get("state") or {}).get("status") for m in msgs[at + 1:] for p in m.get("content") or [] if p.get("type") == "tool" and p.get("name") == "memory"]
    return not wrote or "error" in wrote  # nothing kept, or a line was turned down and may never have been written again


async def after_turn(engine: "Engine", sid: str) -> None:
    """Its turn ended. A model that was told something about the user and kept nothing (the small ones forget, and some even
    say they saved it) gets one look back right now, so what the user said is in the memory before their next message."""
    try:
        if settings()["learn"] and untold(engine, sid):
            added = await reflect(engine, force=True)
            if added:  # said by the user in so many words, a moment ago: not a guess
                items = unsure()
                for f in added:
                    items.pop(f, None)
                _set_unsure(items)
    except Exception as exc:  # the memory is a help, never a reason for a turn to fail
        log.info("memory after the turn: %s", exc)


# ---- health ---------------------------------------------------------------------------------------------

CHECK_EVERY = 5 * 60
ALERT_AGAIN = 6 * 3600
LIMITS = {"disk": (85, 95), "memory": (90, 97), "load": (2.0, 4.0)}  # warn, bad (load: per core)


def _memory() -> tuple[int, int] | None:
    """(total, available) bytes."""
    if sys.platform.startswith("linux"):
        try:
            info = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines() if ":" in line)
            return int(info["MemTotal"].split()[0]) * 1024, int(info["MemAvailable"].split()[0]) * 1024
        except (OSError, KeyError, ValueError):
            return None
    if sys.platform == "win32":
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                        ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]

        ms = MS()
        ms.len = ctypes.sizeof(MS)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                return int(ms.total), int(ms.avail)
        except Exception:
            return None
    return None


def _uptime() -> int:
    try:
        return int(float(Path("/proc/uptime").read_text().split()[0]))
    except (OSError, ValueError, IndexError):
        return 0


STARTED = time.time()


def health(engine: "Engine | None" = None) -> dict:
    """Its computer right now: disk, memory, load, its browser, and what is wrong."""
    out: dict[str, Any] = {"at": now_ms(), "version": __version__, "system": sys.platform, "running": int(time.time() - STARTED), "issues": []}
    try:
        d = shutil.disk_usage(str(store.AFH_DIR if store.AFH_DIR.exists() else Path.home()))
        out["disk"] = {"used": round(d.used * 100 / d.total), "free": round(d.free / 2**30, 1)}
    except OSError:
        pass
    mem = _memory()
    if mem and mem[0]:
        out["memory"] = {"used": round((mem[0] - mem[1]) * 100 / mem[0]), "total": round(mem[0] / 2**30, 1)}
    if hasattr(os, "getloadavg"):
        try:
            cores = os.cpu_count() or 1
            out["load"] = {"per": round(os.getloadavg()[1] / cores, 2), "cores": cores}
        except OSError:
            pass
    up = _uptime()
    if up:
        out["uptime"] = up
    try:
        from .tools import browser as br

        out["browser"] = "on" if br.MANAGER.proc and br.MANAGER.proc.poll() is None else "off"
    except Exception:
        pass
    issues = []
    for key, value in (("disk", (out.get("disk") or {}).get("used")), ("memory", (out.get("memory") or {}).get("used")),
                       ("load", (out.get("load") or {}).get("per"))):
        if value is None:
            continue
        warn, bad = LIMITS[key]
        if value >= warn:
            issues.append({"key": key, "level": "bad" if value >= bad else "warn", "value": value})
    if engine is not None:
        failed = _model_failing(engine)
        if failed:
            issues.append({"key": "model", "level": "warn", "value": failed})
    out["issues"] = issues
    out["state"] = "bad" if any(i["level"] == "bad" for i in issues) else "warn" if issues else "ok"
    return out


def _model_failing(engine: "Engine") -> str:
    """Its last two answers both failed on the model: the error, else ""."""
    from . import peers

    sid = peers.main_thread(engine, create=False)
    if not sid:
        return ""
    errs = [m.get("error") for m in engine.store.recent_messages(sid, 12) if m.get("type") == "assistant"][-2:]
    if len(errs) == 2 and all(isinstance(e, dict) and e.get("type") not in (None, "aborted") for e in errs):
        return str(errs[-1].get("message") or "")[:200]
    return ""


def describe(issue: dict) -> str:
    v = issue["value"]
    return {"disk": f"The disk is {v}% full.", "memory": f"Memory is {v}% used.", "load": f"The processor is busy ({v} per core).",
            "model": f"Its model keeps failing: {v}"}.get(issue["key"], str(v))


async def watch(engine: "Engine") -> None:
    """Every few minutes: its health (a new problem is said once, in its chat and on Telegram), and facts never confirmed."""
    await asyncio.sleep(60)
    was_quiet = quiet_now()
    while True:
        try:
            if settings()["health"]:
                await _check(engine)
            from . import initiative

            await initiative.flush_pending(engine)  # a problem found while he was busy
            await initiative.tick(engine)  # what he does on his own: watching, his own time, follow-ups, the night review
            sweep(engine)
            await reflect(engine)
            from . import people

            if people.contacts():  # in case a nudge from the AFH server was missed while this computer was away
                await people.fetch(engine)
            hush = quiet_now()
            if was_quiet and not hush:  # the quiet hours ended: what it said meanwhile goes out now
                await _after_quiet(engine)
            was_quiet = hush
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let the watcher die
            log.info("health check: %s", exc)
        await asyncio.sleep(CHECK_EVERY)


async def _after_quiet(engine: "Engine") -> None:
    from . import channels, peers

    sid = peers.main_thread(engine, create=False)
    if sid and channels.load().get("telegram", {}).get("chat") and channels.BOT.engine is not None:
        await channels.BOT.flush(sid)
    if sid and peers.home() == peers.HOME_SELF:
        from .. import cloud
        from . import push

        if push.on() and (cloud.load().get("computer") or {}).get("token"):
            try:
                await push.flush(engine, sid)  # what it said during the quiet hours reaches the phones now
            except peers.PeerError:
                pass


async def _check(engine: "Engine") -> None:
    from . import channels, peers

    h = await asyncio.to_thread(health, engine)
    data = _load()
    told = data.get("told") if isinstance(data.get("told"), dict) else {}
    now = time.time()
    fresh = [i for i in h["issues"] if now - float(told.get(i["key"], 0)) > ALERT_AGAIN]
    for k in [k for k in told if k not in {i["key"] for i in h["issues"]}]:
        told.pop(k, None)  # better again: the next time is news
    if not fresh:
        data["told"] = told
        _save(data)
        return
    sid = peers.main_thread(engine, create=False)
    if not sid:
        return
    text = " ".join(describe(i) for i in fresh)
    where = "this server" if sys.platform.startswith("linux") else "this computer"
    note = {"id": new_id("msg"), "type": "synthetic", "text": f"[Health of {where}: {text}]", "time": {"created": now_ms()},
            "metadata": {"notice": "health", "label": f"Health · {text}"}}
    engine.store.add_message(sid, note)
    engine.publish(event("session.notice", sid, kind="health", label=note["metadata"]["label"], message=note))
    for i in fresh:
        told[i["key"]] = now
    data["told"] = told
    _save(data)
    bad = any(i["level"] == "bad" for i in fresh)
    if bad and settings()["watch"]:  # not only said: he looks into it and frees what he safely can
        from . import initiative

        await initiative.alarm(engine, f"The health of {where}: {text}")
    if channels.load().get("telegram", {}).get("chat") and (bad or not quiet_now()):
        try:
            await channels.BOT.say(f"⚠️ {where.capitalize()}: {text}")
        except Exception as exc:
            log.info("health on telegram: %s", exc)


def start(engine: "Engine") -> None:
    if getattr(engine, "_companion", None) is None:
        engine._companion = asyncio.create_task(watch(engine))


# ---- starting over --------------------------------------------------------------------------------------


async def reset_browser(engine: "Engine") -> dict:
    """Its browser as new: closed, and its profile (sign-ins, cookies, history) deleted. It opens a fresh one when it next needs it."""
    from . import peers
    from .tools import browser as br

    sid = peers.main_thread(engine, create=False)
    try:
        if sid:
            await br.PANEL.close_tab(sid)
    except Exception:
        pass
    await br.MANAGER.shutdown()
    await asyncio.sleep(0.5)
    await asyncio.to_thread(shutil.rmtree, store.AFH_DIR / "browser-profile", True)
    engine.publish(event("agent.reset", None, what="browser"))
    return {"ok": True}


async def reset_all(engine: "Engine", apps: bool = True) -> dict:
    """All of Rafiq as on its first day. What it runs on stays: this server or computer, AFH, the model sign-ins."""
    from . import channels, peers, schedules, triggers

    sid = peers.main_thread(engine, create=False)
    if sid and engine.is_running(sid):
        try:
            engine.interrupt(sid)
            await asyncio.sleep(0.3)
        except Exception:
            pass
    # every thread it ever had (the main one and any before a reset)
    for s in list(engine.store.list_sessions()):
        try:
            if engine._afh(s["id"]).get("origin") == "agent":
                engine.delete_session(s["id"])
        except Exception as exc:
            log.info("reset: thread %s: %s", s.get("id"), exc)
    for job in [j for j in schedules.load() if j.get("target") == "agent"]:
        schedules.delete(job["id"])
    try:
        channels.disconnect(engine)
    except Exception:
        pass
    for f in (triggers._file(), channels._file(), _file(), store.AFH_DIR / "agent-vault.json", store.AFH_DIR / "agent-vault.key"):
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass
    # its folder (memory, files it made) and its profile; where it was installed and the lines to it stay
    await asyncio.to_thread(shutil.rmtree, peers.workspace(), True)
    try:
        data = json.loads(peers._agent_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    keep = {k: data[k] for k in ("servers", "lines") if isinstance(data, dict) and k in data}
    if keep:
        peers._agent_file().write_text(json.dumps(keep, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        peers._agent_file().unlink(missing_ok=True)
    if apps:
        try:
            from . import connectors

            for cid in list((connectors.load().get("connected") or {}).keys()):
                await connectors.disconnect(cid)
        except Exception as exc:
            log.info("reset: apps: %s", exc)
    await reset_browser(engine)
    engine.publish(event("agent.reset", None, what="all"))
    return {"ok": True}
