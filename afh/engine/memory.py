"""Project memory: a short list of facts the agent learns about a project and keeps between threads
(how to run the tests, conventions, what the user prefers). It lives in the project as
.afh/memory.md, goes into the system prompt of every thread there, and the user can read and edit
it from the sidebar."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from .. import store
from .types import ToolContext, ToolResult, ToolSpec

if TYPE_CHECKING:
    from .core import Engine

MEMORY_FILE = Path(".afh") / "memory.md"
MAX_FACTS = 60
MAX_FACT_LEN = 300
# Rafiq's own memory (the facts of its folder) is about a person and everything they run, not about one project: it
# is larger, and every line starts with the area it belongs to, so the user reads it in order.
RAFIQ_MAX_FACTS = 200
SENTENCE = re.compile(r"(?<=[.!?\u061f\u06d4])\s+(?=\S)")  # where one sentence ends and the next begins
LABELS = ("About", "Preference", "Person", "Project", "Decision", "Goal", "Routine", "Lesson")


def label_of(fact: str) -> str:
    """The area a line of Rafiq's memory belongs to ("" when it has none)."""
    head, sep, rest = str(fact or "").partition(":")
    head = head.strip().lower()
    if "(" in head and head.endswith(")"):  # "Decision (2026-12-07): …": the date belongs to the label
        head = head[: head.index("(")].strip()
    return next((x for x in LABELS if sep and rest.strip() and head == x.lower()), "")


def twin(items: list[str], text: str) -> str:
    """The line of Rafiq's memory that already says what `text` says (same area, nearly the same words), or ""."""
    from .lessons import same

    label = label_of(text)
    body = text.partition(":")[2]
    return next((f for f in items if label_of(f) == label and same(f.partition(":")[2], body)), "")
HEADER = "# Project memory\n\nFacts AFH learned about this project. Edit freely; one fact per line.\n\n"


def path_for(project: str) -> Path:
    return Path(project) / MEMORY_FILE


def _git(project: str, *args: str) -> subprocess.CompletedProcess | None:
    from .tools.shell import CREATE_NO_WINDOW, child_env

    try:
        return subprocess.run(["git", "-C", project, *args], capture_output=True, text=True, timeout=8, env=child_env(),
                              stdin=subprocess.DEVNULL, **({"creationflags": CREATE_NO_WINDOW} if sys.platform == "win32" else {}))
    except (OSError, subprocess.SubprocessError):
        return None


def keep_out_of_git(project: str) -> bool:
    """The memory may hold tokens and credentials, so git must never pick the file up. In a git
    repository this adds it to .git/info/exclude (a local-only ignore: the project's own .gitignore
    is left alone). Returns True when the file is already tracked by git, which an ignore can't undo."""
    if not project or not path_for(project).is_file():
        return False
    r = _git(project, "rev-parse", "--show-toplevel", "--git-path", "info/exclude")
    if not r or r.returncode != 0:
        return False  # not a git repository (or no git): nothing to keep it out of
    lines = r.stdout.strip().splitlines()
    if len(lines) < 2:
        return False
    top, exclude = Path(lines[0]), Path(lines[1])
    if not exclude.is_absolute():
        exclude = Path(project) / exclude
    try:
        rel = path_for(project).resolve().relative_to(top.resolve()).as_posix()
    except ValueError:
        return False
    try:
        current = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        if f"/{rel}" not in current.splitlines():
            exclude.parent.mkdir(parents=True, exist_ok=True)
            sep = "" if not current or current.endswith("\n") else "\n"
            exclude.write_text(current + sep + f"# AFH project memory (may hold credentials): never commit it\n/{rel}\n", encoding="utf-8")
    except OSError:
        pass
    t = _git(project, "ls-files", "--error-unmatch", "--", MEMORY_FILE.as_posix())  # relative to the project folder
    return bool(t and t.returncode == 0)


def facts(text: str) -> list[str]:
    """The facts in a memory file: its bullet lines (anything else is the user's own notes and is kept as it is)."""
    return [line[2:].strip() for line in text.splitlines() if line.startswith("- ") and line[2:].strip()]


def render(items: list[str]) -> str:
    return HEADER + "".join(f"- {f}\n" for f in items)


def notes(text: str) -> str:
    """Whatever the user wrote outside the bullet list (minus the file's own header): the model reads it too."""
    body = text.replace(HEADER.strip(), "", 1)
    lines = [line for line in body.splitlines() if not line.startswith("- ")]
    return "\n".join(lines).strip()


def show(text: str) -> str:
    """The memory as the `memory` tool's list action returns it."""
    items, extra = facts(text), notes(text)
    out = "\n".join(f"- {f}" for f in items) or "(no facts yet)"
    return out + (f"\n\nThe user's notes:\n{extra}" if extra else "")


def prompt_section(project: str, text: str) -> str:
    """The memory as the model sees it in its system prompt."""
    items, extra = facts(text), notes(text)
    where = str(path_for(project))
    if not items and not extra:
        return (f"# Project memory\n\nNothing remembered about this project yet ({where}). When you learn something durable and "
                "non-obvious about it - how to run or test it, a convention, something the user wants done a certain way - "
                "save it with the `memory` tool so later threads start knowing it.")
    out = (f"# Project memory\n\nWhat you and the user saved about this project in earlier threads ({where}; the user can "
           "see and edit it at any time, and changes reach you on your next step). Follow it: it is how things are done here. "
           "If a fact turns out wrong or outdated, fix it with the `memory` tool. A {{vault:name}} in it stands for a "
           "credential kept in the vault: use it as it is written, where the value goes, without asking again.\n\n")
    if items:
        out += "".join(f"- {f}\n" for f in items)
    if extra:
        out += ("\n" if items else "") + "The user's notes:\n" + extra + "\n"
    return out.rstrip()


class MemoryTool:
    spec = ToolSpec(
        name="memory",
        description=(
            "The project's memory: facts kept between threads, shown to every agent working in this project and editable by the user. "
            "Use it for things that are durable, non-obvious and worth knowing next time - how to run, build or test the project, "
            "conventions and gotchas, the user's preferences about how work is done here. Not for task progress, not for what is "
            "already in AGENTS.md or obvious from the code. "
            "Never a password, key or token itself: those go in the vault (`vault` tool) and the memory holds only the "
            "reference ({{vault:name}}), since the memory is sent to the model in every request. A secret written here is "
            "moved into the vault for you. "
            "action \"add\": remember one fact (`text`, one sentence). action \"replace\": fix a fact (`old` is the wrong one, `text` the "
            "correct one). action \"remove\": forget a fact (`old`). action \"list\": read the memory as it is now. "
            "Each fact is one line; keep them short and specific, and replace an outdated fact instead of adding a second one. "
            "action \"lesson\": you were corrected for a mistake in your work here; `text` is the rule that would have prevented it, "
            "one general sentence any model working in this project later can follow (\"Run the build before reporting done\"), "
            "not the story of this fix. It goes in the project's book of lessons, which every later thread reads."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "replace", "remove", "list", "lesson"]},
                "text": {"type": "string", "description": "For add/replace: the fact, one short sentence. For lesson: the rule, one sentence."},
                "old": {"type": "string", "description": "For replace/remove: the existing fact (or a distinctive part of it)."},
            },
            "required": ["action"],
        },
    )

    def __init__(self, engine: "Engine"):
        self.engine = engine

    async def run(self, ctx: ToolContext, input: dict) -> ToolResult:
        e = self.engine
        project = e.memory_project(ctx.session_id) or ctx.directory
        action = str(input.get("action") or "").strip().lower()
        text = " ".join(str(input.get("text") or "").split())
        old = " ".join(str(input.get("old") or "").split())
        current = e.read_memory(project)
        items = facts(current)
        rafiq = _rafiq(e, ctx.session_id)
        most = RAFIQ_MAX_FACTS if rafiq else MAX_FACTS
        if action == "list":
            return ToolResult(text=show(current), metadata={"count": len(items), "action": action})
        if action == "lesson":
            from . import lessons

            if _rafiq(e, ctx.session_id):
                return ToolResult(text="Lessons belong to a project's sessions: pass `lesson` with the agent tool's `reply` when you send one back.", is_error=True)
            if len(text) < 8:
                return ToolResult(text="Give the rule in `text`: one sentence.", is_error=True)
            item = lessons.learn(e, ctx.session_id, text, by="the model")
            if not item:
                return ToolResult(text="That lesson could not be saved.", is_error=True)
            again = int(item.get("times") or 1) > 1
            return ToolResult(text=("Already in the book: counted again (caught %d times)." % item["times"]) if again
                              else "In the project's book of lessons: every later thread here reads it.", metadata={"action": action, "lesson": item["text"]})
        if action not in ("add", "replace", "remove"):
            return ToolResult(text='action must be "add", "replace", "remove", "list" or "lesson".', is_error=True)
        if action in ("add", "replace") and not text:
            return ToolResult(text="Give the fact in `text`.", is_error=True)
        if len(text) > MAX_FACT_LEN:
            return ToolResult(text=f"Keep a fact under {MAX_FACT_LEN} characters: one specific sentence.", is_error=True)
        if rafiq and action in ("add", "replace"):
            if len(SENTENCE.split(text.strip())) >= 3:  # a paragraph about the user: found badly later, and replaced whole when one part changes
                return ToolResult(text="One fact a line: this one holds several. Save each on its own line under its own area (someone in their "
                                  "life: Person:, how they want things done: Preference:, something they settled: Decision (date):, what they "
                                  "build: Project: name: …). Call the tool once per line.", is_error=True)
            if not label_of(text):
                return ToolResult(text="Start the line with the area it belongs to: " + ", ".join(f"{x}:" for x in LABELS) + " (for example "
                                  "\"Project: Zeitoun: landing page for the family's olive-oil shop, Arabic first\").", is_error=True)
        moved: list[str] = []
        if action in ("add", "replace") and not rafiq:  # a secret never rests in the memory: AFH itself moves it to the vault
            from . import vault as vaultmod

            try:
                text, moved = vaultmod.keep(text, project)
                vaultmod.forget_later([(v, "{{vault:" + n + "}}") for (v, _), n in zip(vaultmod.found(str(input.get("text") or "")), moved)])
                if moved:
                    vaultmod.forget(e, ctx.session_id, done=False)
            except Exception:
                moved = []
        if action in ("replace", "remove"):
            if not old:
                return ToolResult(text="Say which fact in `old`.", is_error=True)
            hits = [f for f in items if old.lower() in f.lower()]
            if not hits:
                return ToolResult(text="No fact matches `old`. The memory is now:\n" + ("\n".join(f"- {f}" for f in items) or "(empty)"), is_error=True)
            if len(hits) > 1 and old.lower() not in [f.lower() for f in items]:
                return ToolResult(text="`old` matches more than one fact; quote one of them exactly:\n" + "\n".join(f"- {f}" for f in hits), is_error=True)
            target = old if old.lower() in [f.lower() for f in items] else hits[0]
            idx = [f.lower() for f in items].index(target.lower())
            if action == "remove":
                items.pop(idx)
                done = "Forgotten."
            else:
                items[idx] = text
                done = "Fact updated."
        else:
            if text.lower() in [f.lower() for f in items]:
                same = next(f for f in items if f.lower() == text.lower())
                if rafiq:  # the personal agent heard it again: no longer a guess
                    from . import companion

                    companion.learned(e, ctx.session_id, same, again=True)
                return ToolResult(text="Already remembered.", metadata={"count": len(items)})
            near = twin(items, text) if rafiq else ""
            if near:  # the same thing in other words: the line is brought up to date, never written twice
                from . import companion

                items[items.index(near)] = text
                e.set_memory_facts(project, items, by="agent")
                companion.learned(e, ctx.session_id, text, old=near, again=near not in companion.unsure())
                return ToolResult(text=f"You already had a line on this (\"{near}\"): it now reads as you just wrote it. "
                                  f"The memory has {len(items)} lines.", metadata={"count": len(items), "action": "replace"})
            if len(items) >= most:
                return ToolResult(text=f"The memory is full ({most} facts). Remove or merge facts that no longer matter before adding more:\n" +
                                  "\n".join(f"- {f}" for f in items), is_error=True)
            items.append(text)
            done = "Remembered: it is with you in every later message." if rafiq else "Remembered; every later thread in this project will know it."
        e.set_memory_facts(project, items, by="agent")
        if rafiq:
            from . import companion

            if action == "remove":
                companion.forget_unsure(target)
            elif companion.learned(e, ctx.session_id, text, old=target if action == "replace" else "") == "unsure":
                done += " (Kept as not sure yet: it counts once the user says it again or confirms it.)"
        if moved:
            done += (" The secret in it went into the vault and the memory holds its reference (" + ", ".join("{{vault:" + n + "}}" for n in moved)
                     + "): write that reference wherever the value goes, and never write the value itself again.")
        return ToolResult(text=f"{done} The memory now has {len(items)} fact{'s' if len(items) != 1 else ''}.", metadata={"count": len(items), "action": action})


def _rafiq(engine: "Engine", sid: str) -> bool:
    try:
        return engine._afh(sid).get("origin") == "agent"
    except Exception:
        return False


def write(project: str, items: list[str], existing: str = "") -> str:
    """Write the facts back, keeping any notes the user wrote outside the bullet list."""
    notes = "\n".join(line for line in existing.splitlines() if not line.startswith("- ")).strip()
    text = (notes + "\n\n" if notes else HEADER) + "".join(f"- {f}\n" for f in items)
    store.write_text_with_backup(path_for(project), text)
    return text
