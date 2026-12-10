"""What a thread has seen of each file, and the instructions that live in the folders it works in.

Two things the file tools lacked:

1. Writing blind. `write` replaced a whole file the model had never read, and `edit` changed a file that had been
   changed since the model read it (by the user in their editor, by a formatter, by an undo). Every read and every
   write by a thread is remembered here with the file's size and time; a whole-file `write` over a file the thread
   has not read is refused, and so is any change to a file that is no longer what the thread last saw. The model
   reads it again and then knows what it is changing.

2. Instructions below the project root. AGENTS.md (or CLAUDE.md) at the root is in the system prompt; one inside
   `packages/api/` was never read at all. The first time a thread reads or changes a file in a folder, the
   instruction files of that folder and of the folders above it (below the root) are handed over with the tool
   result, once per thread.

Both are forgotten when the thread's conversation is compacted: the model no longer holds what it read, so it has to
read again before overwriting, and folder instructions are handed over again when it next works there.
"""

from __future__ import annotations

import os
from pathlib import Path

from ..types import ToolContext

NAMES = ("AGENTS.md", "CLAUDE.md")
ONE_LIMIT = 12_000  # characters of one folder's instructions
ALL_LIMIT = 24_000  # characters handed over with one tool result

_SEEN: dict[str, dict[str, tuple[int, int]]] = {}  # thread -> file -> (time in ns, size) when it last read or wrote it
_TOLD: dict[str, set[str]] = {}  # thread -> instruction files already handed over


def _key(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _stat(path: Path) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def saw(ctx: ToolContext, path: Path) -> None:
    """The thread has just read this file, or written it: what is on disk now is what it knows."""
    st = _stat(path)
    if st is not None:
        _SEEN.setdefault(ctx.session_id, {})[_key(path)] = st


def check(ctx: ToolContext, path: Path, display: str, whole: bool) -> None:
    """Refuse a change the model would make blind. `whole`: the tool replaces the entire file (`write`)."""
    from .files import ToolError

    now = _stat(path)
    if now is None:
        return  # a new file
    known = _SEEN.get(ctx.session_id, {}).get(_key(path))
    if known is None:
        if whole and now[1] > 0:
            raise ToolError(f"{display} already exists and you have not read it in this thread, so writing it would replace content you "
                            "have not seen. Read it first; then use `edit` for a change, or `write` if you mean to replace all of it.")
        return
    if known != now:
        raise ToolError(f"{display} changed after you last read it (edited outside this thread, or by a command, a formatter or an undo), so "
                        "what you have of it is out of date. Read it again, then make the change against what is there now.")


def forget(session_id: str) -> None:
    """The thread's conversation was compacted: what it had read is no longer in front of the model."""
    _SEEN.pop(session_id, None)
    _TOLD.pop(session_id, None)


def folder_instructions(ctx: ToolContext, path: Path, wrote: str = "") -> str:
    """Instruction files of the file's folder and the folders above it, below the project root, that this thread has
    not been handed yet: the text to add to the tool result ("" when there is none)."""
    try:
        root = Path(os.path.normpath(os.path.abspath(ctx.directory)))
        folder = (path if path.is_dir() else path.parent).resolve()
        rel = folder.relative_to(root.resolve())
    except (OSError, ValueError):
        return ""  # outside the project: its instructions are not this thread's business
    told = _TOLD.setdefault(ctx.session_id, set())
    blocks: list[str] = []
    room = ALL_LIMIT
    here = root
    for part in rel.parts:  # from just below the root down to the file's folder: the nearest instructions come last
        here = here / part
        for name in NAMES:
            f = here / name
            key = _key(f)
            if key in told or not f.is_file():
                continue
            told.add(key)
            try:
                text = f.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                break
            if not text or room <= 0:
                break
            cut = text[: min(ONE_LIMIT, room)]
            room -= len(cut)
            where = str(f.relative_to(root)).replace("\\", "/")
            scope = str(here.relative_to(root)).replace("\\", "/")
            more = f"\n[... {len(text) - len(cut):,} more characters: read {where} for the rest]" if len(cut) < len(text) else ""
            blocks.append(f"<folder_instructions file=\"{where}\" applies_to=\"{scope}/\">\n{cut}{more}\n</folder_instructions>")
            break  # AGENTS.md wins over CLAUDE.md in the same folder, as at the root
    if not blocks:
        return ""
    late = (f"\n[AFH: {wrote} was written before you had these. Check it against them now, and correct it if it does not follow them.]"
            if wrote else "")
    return ("\n\n[AFH: this folder has its own instructions, written by the project's owner. They apply to everything you do under the folder "
            "each one names, on top of the project's own; where they disagree, the deeper folder wins.]\n" + "\n".join(blocks) + late)
