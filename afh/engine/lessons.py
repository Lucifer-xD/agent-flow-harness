"""The book of mistakes: what went wrong in a project before, kept as short rules so it does not go wrong twice.

A lesson is born when work is corrected: Rafiq sends a session back with what to fix and names the rule that would
have prevented it (the agent tool's `reply`, field `lesson`), or a model is corrected by the user in its own thread
and saves the rule itself (the memory tool's `lesson` action). It lives in the project as .afh/lessons.md, goes into
the system prompt of every thread there, whatever model runs it, and the user reads and edits it from the app.

One lesson per line. A line may end in a small comment AFH keeps for itself: how many times the mistake was caught,
when last, and by whom. The user can delete the comment or the line freely."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import TYPE_CHECKING

from .. import store

if TYPE_CHECKING:
    from .core import Engine

LESSONS_FILE = Path(".afh") / "lessons.md"
MAX_LESSONS = 40
MAX_LEN = 280
SAME = 0.72  # two lessons that share this much of their words are one lesson
HEADER = ("# Lessons\n\nMistakes made in this project before, each caught when the work was reviewed. AFH shows them to every model "
          "that works here so none is made twice. Edit freely; one lesson per line.\n\n")
_META = re.compile(r"\s*<!--\s*x(\d+)(?:\s*·\s*([0-9-]{10}))?(?:\s*·\s*([^>]*?))?\s*-->\s*$")
_WORD = re.compile(r"[^\W_]+", re.U)


def path_for(project: str) -> Path:
    return Path(project) / LESSONS_FILE


def _clean(text: object) -> str:
    out = " ".join(str(text or "").replace("<!--", "").replace("-->", "").split()).strip(" -•*")
    return out[:MAX_LEN].rstrip()


def parse(text: str) -> list[dict]:
    """The lessons in a file: its bullet lines. Anything else is the user's own notes and is kept as it is."""
    out = []
    for line in text.splitlines():
        if not line.startswith("- "):
            continue
        body = line[2:]
        m = _META.search(body)
        rule = _clean(body[: m.start()] if m else body)
        if rule:
            out.append({"text": rule, "times": int(m.group(1)) if m else 1, "when": (m.group(2) or "") if m else "",
                        "by": (m.group(3) or "").strip() if m else ""})
    return out


def _line(item: dict) -> str:
    meta = [f"x{max(1, int(item.get('times') or 1))}"] + [x for x in (item.get("when"), _clean(item.get("by"))[:40]) if x]
    return f"- {item['text']} <!-- {' · '.join(meta)} -->\n"


def render(items: list[dict], existing: str = "") -> str:
    notes = "\n".join(line for line in existing.splitlines() if not line.startswith("- ")).strip()
    return (notes + "\n\n" if notes else HEADER) + "".join(_line(i) for i in items)


def read(project: str) -> list[dict]:
    return parse(store.read_text(path_for(project))) if project else []


def _words(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text)}


def same(a: str, b: str) -> bool:
    """True when two lessons say the same thing: equal but for case and punctuation, or nearly all the same words."""
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return a.strip().lower() == b.strip().lower()
    return wa == wb or len(wa & wb) / len(wa | wb) >= SAME


def _keep_out_of_git(project: str) -> None:
    """Like the project's memory, the book is AFH's own file in the user's project: git is told to leave it alone
    (.git/info/exclude, a local ignore; the project's own .gitignore is not touched)."""
    from . import memory

    r = memory._git(project, "rev-parse", "--show-toplevel", "--git-path", "info/exclude")
    if not r or r.returncode != 0:
        return
    lines = r.stdout.strip().splitlines()
    if len(lines) < 2:
        return
    top, exclude = Path(lines[0]), Path(lines[1])
    if not exclude.is_absolute():
        exclude = Path(project) / exclude
    try:
        rel = path_for(project).resolve().relative_to(top.resolve()).as_posix()
        current = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        if f"/{rel}" not in current.splitlines():
            exclude.parent.mkdir(parents=True, exist_ok=True)
            sep = "" if not current or current.endswith("\n") else "\n"
            exclude.write_text(current + sep + f"# AFH's lessons for this project\n/{rel}\n", encoding="utf-8")
    except (OSError, ValueError):
        pass


def write(project: str, items: list[dict]) -> list[dict]:
    path = path_for(project)
    store.write_text_with_backup(path, render(items, store.read_text(path)))
    _keep_out_of_git(project)
    return items


def add(project: str, text: object, by: str = "") -> tuple[dict | None, bool]:
    """Put a lesson in the book. The same mistake caught again is counted on its line, not written twice.
    Returns (the lesson, True when it is new)."""
    rule = _clean(text)
    if not project or len(rule) < 8:
        return None, False
    items = read(project)
    today = dt.date.today().isoformat()
    for i in items:
        if same(i["text"], rule):
            i.update(times=int(i.get("times") or 1) + 1, when=today, by=by or i.get("by") or "")
            write(project, items)
            return i, False
    item = {"text": rule, "times": 1, "when": today, "by": by}
    items.append(item)
    while len(items) > MAX_LESSONS:  # the book is full: the oldest of the least repeated goes
        low = min(int(i.get("times") or 1) for i in items[:-1])
        items.remove(next(i for i in items[:-1] if int(i.get("times") or 1) == low))
    write(project, items)
    return item, True


def set_texts(project: str, texts: list) -> list[dict]:
    """The list as the user edited it: a line they kept keeps its count, a new one starts at one."""
    old = {i["text"]: i for i in read(project)}
    items, seen = [], set()
    for t in texts:
        rule = _clean(t)
        if not rule or rule.lower() in seen:
            continue
        seen.add(rule.lower())
        items.append(old.get(rule) or {"text": rule, "times": 1, "when": dt.date.today().isoformat(), "by": "you"})
    return write(project, items[:MAX_LESSONS])


def prompt_section(project: str) -> str:
    """The book as a model sees it in its system prompt."""
    items = read(project)
    how = ("When you are corrected for a mistake in your work here (by the user, or by whoever manages this session), save the rule "
           "that would have prevented it with the `memory` tool, action \"lesson\": one general sentence, not the story of the fix.")
    if not items:
        return "# Lessons of this project\n\nNo mistakes on record here yet. " + how
    out = ("# Lessons of this project\n\nEach line is a mistake that was really made in this project and sent back in review. Do not "
           "make any of them again: keep them in mind while you work, and check your result against every line before you report.\n\n")
    out += "".join(f"- {i['text']}" + (f" (caught {i['times']} times)" if int(i.get("times") or 1) > 1 else "") + "\n" for i in items)
    return out + "\n" + how


def payload(project: str) -> dict:
    return {"items": read(project), "path": str(path_for(project)), "max": MAX_LESSONS}


def learn(engine: "Engine", sid: str, text: object, by: str = "") -> dict | None:
    """A lesson for the project of session `sid` (the session that was corrected). Tells every open window."""
    from .types import event

    project = engine.memory_project(sid)
    item, new = add(project, text, by)
    if item:
        engine.publish(event("project.lessons.updated", None, directory=project, items=read(project), lesson=item, new=new, by=by))
    return item
