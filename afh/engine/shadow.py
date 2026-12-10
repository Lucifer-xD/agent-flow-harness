"""What a command changed, so undo can put it back.

The file tools remember a file before they change it. A shell command changes files AFH never sees (a formatter, a
code generator, `git checkout`, a build that rewrites a lock file), and undo used to leave those as they were.

Before a command that may write, and again when it ends, AFH photographs the project folder into a git store of its
own (under the AFH home, never the project's own .git, which is not touched or even needed). The difference between
the two photographs is exactly what the command changed, and each changed file's earlier content is handed to the same
undo store the file tools use. Only those files are ever restored, so work the user did elsewhere in the folder
meanwhile stays as it is.

It costs a few git calls per command. A folder too large to photograph within the time allowed is marked and left
alone from then on; so are the home folder and a drive's root. The project's .gitignore is honoured, plus the usual
dependency and build folders.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import shutil
import sys
import time
from pathlib import Path

from .. import store
from . import shellrules

log = logging.getLogger("afh.shadow")

FIRST_BUDGET = 25.0  # seconds for a folder's first photograph (everything is read once)
BUDGET = 10.0  # seconds for every later one (only what changed is read)
MAX_FILE = 3_000_000  # bytes: a larger file a command changed is not kept for undo
MAX_PATHS = 300  # files of one command kept for undo
KEEP_DAYS = 21  # a folder's store unused for this long is removed
EXCLUDE = ("node_modules/", ".venv/", "venv/", "env/", "__pycache__/", "*.pyc", ".git/", ".afh/", "target/", ".gradle/", ".dart_tool/", "Pods/",
           ".next/", ".nuxt/", ".cache/", ".parcel-cache/", ".turbo/", ".mypy_cache/", ".pytest_cache/", ".ruff_cache/", ".tox/", "coverage/",
           "*.log", "*.tmp", ".DS_Store", "Thumbs.db", "*.sqlite-wal", "*.sqlite-shm", "*.db-wal", "*.db-shm")
# Commands that only look: nothing to photograph around them.
_LOOKS = {"ls", "dir", "cat", "type", "echo", "pwd", "cd", "which", "where", "whoami", "date", "head", "tail", "wc", "grep", "rg", "findstr", "fd",
          "select-string", "sls", "get-content", "gc", "get-childitem", "gci", "get-location", "gl", "test-path", "get-command", "gcm", "get-process",
          "get-item", "gi", "get-date", "sort", "sort-object", "select-object", "select", "where-object", "measure-object", "uniq", "diff", "cmp", "file",
          "stat", "du", "df", "ps", "hostname", "uname", "printenv", "tree", "less", "more", "write-output", "write-host", "format-table", "ft",
          "format-list", "fl", "out-string", "nvidia-smi", "tasklist", "netstat", "ping", "nslookup", "sleep", "start-sleep", "true", "false", "test"}
_GIT_LOOKS = {"status", "log", "diff", "show", "rev-parse", "ls-files", "blame", "describe", "shortlog", "reflog", "ls-tree", "cat-file", "grep", "remote"}
_VERSION = {"--version", "-v", "-V", "version", "--help", "-h", "help"}

ROOT = lambda: store.AFH_DIR / "shadow"  # noqa: E731 - follows AFH_DIR when a test moves it
_off: set[str] = set()  # folders given up on in this run of AFH (too large, or git failed)
_git: str | None | bool = False  # the git program; False = not looked for yet


def git() -> str | None:
    global _git
    if _git is False:
        _git = shutil.which("git")
    return _git or None


def only_looks(command: str) -> bool:
    """A command line every part of which only reads: nothing to undo, so nothing to photograph."""
    parts = shellrules.parse(command)
    if not parts:
        return False
    for part in parts:
        program = shellrules._name(part.tokens[0])
        rest = part.tokens[1:]
        if part.writes:
            return False
        if program == "git":
            sub = next((w for w in rest if not w.startswith("-")), "")
            if sub not in _GIT_LOOKS:
                return False
        elif len(rest) == 1 and rest[0] in _VERSION:
            continue
        elif program not in _LOOKS:
            return False
    return True


def _key(project: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(project)))


def _dir(project: str) -> Path:
    return ROOT() / hashlib.sha1(_key(project).encode("utf-8", "replace")).hexdigest()[:20]


def usable(project: str) -> bool:
    """Whether this folder is photographed at all."""
    key = _key(project)
    if key in _off or not git():
        return False
    p = Path(key)
    try:
        if not p.is_dir() or p.parent == p or p == Path(_key(str(Path.home()))):
            return False
    except OSError:
        return False
    return not (_dir(project) / "too-big").exists()


async def _run(project: str, args: list[str], budget: float, stdin: bytes | None = None) -> tuple[int, bytes]:
    d = _dir(project)
    env = {**os.environ, "GIT_DIR": str(d), "GIT_WORK_TREE": _key(project), "GIT_INDEX_FILE": str(d / "index"), "GIT_TERMINAL_PROMPT": "0",
           "GIT_OPTIONAL_LOCKS": "0", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "AFH", "GIT_AUTHOR_EMAIL": "afh@localhost",
           "GIT_COMMITTER_NAME": "AFH", "GIT_COMMITTER_EMAIL": "afh@localhost"}
    for name in ("GIT_NAMESPACE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR"):
        env.pop(name, None)
    base = [git() or "git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "-c", "core.fileMode=false", "-c", "core.longpaths=true",
            "-c", "core.quotepath=false", "-c", "core.symlinks=false", "-c", "gc.auto=0", "-c", "advice.addEmbeddedRepo=false"]
    proc = await asyncio.create_subprocess_exec(
        *base, *args, cwd=_key(project), env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        **({"creationflags": 0x08000000} if sys.platform == "win32" else {}))
    try:
        out, _ = await asyncio.wait_for(proc.communicate(stdin), budget)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        raise
    return proc.returncode or 0, out or b""


async def _ready(project: str) -> bool:
    d = _dir(project)
    if (d / "HEAD").exists():
        return True
    _sweep()
    d.mkdir(parents=True, exist_ok=True)
    code, _ = await _run(project, ["init", "-q"], 20)
    if code != 0:
        return False
    (d / "info").mkdir(exist_ok=True)
    own: list[str] = []
    try:
        # AFH's own folder inside the project (a portable setup, a test): never photographed. Its stores change all
        # the time, and this very store would be photographed into itself.
        inside = os.path.relpath(os.path.abspath(str(store.AFH_DIR)), os.path.abspath(project)).replace("\\", "/")
        if not inside.startswith(".."):
            own = ["/" + inside.strip("/") + "/"] if inside != "." else ["/shadow/"]
    except ValueError:  # another drive
        pass
    (d / "info" / "exclude").write_text("\n".join([*EXCLUDE, *own]) + "\n", encoding="utf-8")
    (d / "project.txt").write_text(_key(project), encoding="utf-8")
    return True


def _sweep() -> None:
    """Stores of folders nobody has worked in for weeks are removed."""
    try:
        old = time.time() - KEEP_DAYS * 86400
        for d in ROOT().iterdir():
            index = d / "index"
            if d.is_dir() and (index.stat().st_mtime if index.exists() else d.stat().st_mtime) < old:
                shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass


async def photograph(project: str) -> str | None:
    """The folder as it is now, as a tree id in AFH's own store; None when it is not photographed."""
    if not usable(project):
        return None
    d = _dir(project)
    try:
        first = not (d / "index").exists()
        if not await _ready(project):
            _off.add(_key(project))
            return None
        code, _ = await _run(project, ["add", "-A", "--ignore-errors", "."], FIRST_BUDGET if first else BUDGET)
        code, out = await _run(project, ["write-tree"], BUDGET)
        tree = out.decode("ascii", "replace").strip()
        return tree if code == 0 and len(tree) >= 40 else None
    except asyncio.TimeoutError:
        log.info("folder too large to photograph around commands: undo of command changes is off for it")
        _off.add(_key(project))
        try:
            d.mkdir(parents=True, exist_ok=True)
            (d / "too-big").write_text(str(int(time.time())), encoding="utf-8")
            (d / "index").unlink(missing_ok=True)
        except OSError:
            pass
        return None
    except (OSError, ValueError) as err:
        log.info("photograph: %s", err)
        _off.add(_key(project))
        return None


async def changed(project: str, before: str, after: str) -> list[tuple[str, str, bytes | None]]:
    """What differs between two photographs: [(absolute path, "added" | "modified" | "deleted", the content before)].
    The content is None for a file that did not exist before, and for one too large to keep (it is then left out)."""
    if not before or not after or before == after:
        return []
    try:
        code, out = await _run(project, ["diff-tree", "-r", "--no-renames", "--name-status", "-z", before, after], BUDGET)
        if code != 0:
            return []
        fields = out.decode("utf-8", "surrogateescape").split("\0")
        pairs = [(fields[i], fields[i + 1]) for i in range(0, len(fields) - 1, 2) if fields[i]]
        result: list[tuple[str, str, bytes | None]] = []
        for status, rel in pairs[:MAX_PATHS]:
            path = os.path.normpath(os.path.join(os.path.abspath(project), rel))
            if status.startswith("A"):
                result.append((path, "added", None))
                continue
            code, size = await _run(project, ["cat-file", "-s", f"{before}:{rel}"], BUDGET)
            if code != 0 or int(size.strip() or b"0") > MAX_FILE:
                continue
            code, blob = await _run(project, ["cat-file", "blob", f"{before}:{rel}"], BUDGET)
            if code == 0:
                result.append((path, "deleted" if status.startswith("D") else "modified", blob))
        return result
    except (asyncio.TimeoutError, OSError, ValueError) as err:
        log.info("changed: %s", err)
        return []
