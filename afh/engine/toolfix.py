"""Small repairs between the model and the tools, learned from how models actually call them.

* A tool name from another harness (`bash`, `Read`, `str_replace`) runs the tool it obviously means, and the
  result says what to call next time.
* Arguments a model wrote as text are turned into what the tool's schema asks for, only when the schema is
  unambiguous: "20" for a number, "false" for a boolean, a JSON string for an object or a list, null or {}
  for an optional plain field.
* One limit for every tool's output: a result over it keeps its start, and the whole output is saved to a
  file the model can read or search, instead of a huge result filling the context (or a cut in the middle
  that loses it for good).
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

# Names models carry over from other harnesses, used only when no tool has that exact name.
ALIASES = {
    "bash": "shell", "sh": "shell", "terminal": "shell", "run_command": "shell", "run_shell_command": "shell", "execute_command": "shell",
    "powershell": "shell", "cmd": "shell", "exec": "shell",
    "read_file": "read", "view": "read", "cat": "read", "open_file": "read",
    "write_file": "write", "create_file": "write",
    "edit_file": "edit", "str_replace": "edit", "str_replace_editor": "edit", "replace": "edit", "multiedit": "edit",
    "apply_patch": "patch",
    "search": "grep", "ripgrep": "grep", "rg": "grep", "search_files": "grep",
    "ls": "list", "list_dir": "list", "list_files": "list", "list_directory": "list",
    "find": "glob", "find_files": "glob", "file_search": "glob",
    "fetch": "webfetch", "web_fetch": "webfetch", "fetch_url": "webfetch",
    "web_search": "websearch", "search_web": "websearch",
    "todowrite": "todo", "todo_write": "todo", "update_todos": "todo",
    "task": "subagent", "agent": "subagent",
}

MAX_LINES = 2000
MAX_CHARS = 50_000
UNCAPPED = {"read", "threads"}  # they page themselves; `threads` is shown word for word by the user's rule
KEEP_DAYS = 7


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def resolve(name: str, tools: list) -> tuple[Any, str]:
    """(tool, note) for a called name: exact, then the same name in other case or punctuation, then an alias.
    The note tells the model the right name; empty when the name was right."""
    by_name = {t.spec.name: t for t in tools}
    if name in by_name:
        return by_name[name], ""
    keyed = {_key(n): t for n, t in by_name.items()}
    tool = keyed.get(_key(name))
    if tool is None:
        alias = ALIASES.get((name or "").lower()) or ALIASES.get(_key(name))
        tool = by_name.get(alias) if alias else None
    if tool is None:
        return None, ""
    return tool, f'[There is no "{name}" tool, so this ran as "{tool.spec.name}". Call "{tool.spec.name}" next time.]'


# ---- arguments ---------------------------------------------------------------------------------------


def repair(value: Any, schema: dict, depth: int = 0) -> Any:
    """`value` changed only where `schema` says, without doubt, what it should be."""
    if depth > 6 or not isinstance(schema, dict):
        return value
    kind = schema.get("type")
    if isinstance(kind, list):
        if value is None and "null" in kind:
            return value
        rest = [k for k in kind if k != "null"]
        return repair(value, {**schema, "type": rest[0]}, depth + 1) if len(rest) == 1 and not _is(value, rest[0]) else value
    if kind is None:
        branches = schema.get("anyOf") or schema.get("oneOf")
        if not isinstance(branches, list) or value is None or any(isinstance(b, dict) and _is(value, b.get("type")) for b in branches):
            return value
        typed = [b for b in branches if isinstance(b, dict) and b.get("type") not in (None, "null")]
        return repair(value, typed[0], depth + 1) if len(typed) == 1 else value
    if kind in ("number", "integer"):
        if isinstance(value, str) and value.strip():
            try:
                n = float(value.strip())
            except ValueError:
                return value
            if kind == "integer":
                return int(n) if n.is_integer() else value
            return int(n) if n.is_integer() and re.fullmatch(r"-?\d+", value.strip()) else n
        return value
    if kind == "boolean":
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        return value
    if kind == "object":
        return _object(value, schema, depth)
    if kind == "array":
        return _array(value, schema, depth)
    if kind == "string" and isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return value


def _is(value: Any, kind: Any) -> bool:
    return {"string": isinstance(value, str), "boolean": isinstance(value, bool), "object": isinstance(value, dict),
            "array": isinstance(value, list), "null": value is None,
            "integer": isinstance(value, int) and not isinstance(value, bool),
            "number": isinstance(value, (int, float)) and not isinstance(value, bool)}.get(kind, False)


def _json(value: Any) -> Any:
    if isinstance(value, str) and value.strip()[:1] in ("{", "["):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _object(value: Any, schema: dict, depth: int) -> Any:
    parsed = _json(value)
    if not isinstance(parsed, dict):
        return value
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    required = set(schema.get("required") or [])
    out = dict(parsed)
    for key, current in parsed.items():
        prop = props.get(key)
        if not isinstance(prop, dict):
            continue
        plain = isinstance(prop.get("type"), str) and prop.get("type") != "null" and not any(
            k in prop for k in ("anyOf", "oneOf", "allOf", "enum", "const", "$ref", "nullable"))
        empty = current is None or (isinstance(current, dict) and not current and prop.get("type") != "object")
        if key not in required and plain and empty:
            del out[key]  # a placeholder for an optional field: as if it were left out
            continue
        fixed = repair(current, prop, depth + 1)
        if fixed is not current:
            out[key] = fixed
    return out


def _array(value: Any, schema: dict, depth: int) -> Any:
    parsed = _json(value)
    items = schema.get("items")
    if isinstance(parsed, list):
        return [repair(v, items, depth + 1) for v in parsed] if isinstance(items, dict) else parsed
    if isinstance(items, dict) and _is(value, items.get("type")) and items.get("type") == "string":
        return [value]  # one path where a list of paths is asked for
    return value


def repair_input(tool: Any, args: Any) -> Any:
    schema = getattr(getattr(tool, "spec", None), "parameters", None)
    if not isinstance(schema, dict) or not isinstance(args, dict):
        return args
    fixed = _object(args, {**schema, "type": "object"}, 0)
    return fixed if isinstance(fixed, dict) else args


# ---- output ------------------------------------------------------------------------------------------


def output_dir() -> Path:
    from ..store import AFH_DIR

    return AFH_DIR / "tool-output"


def save_full(text: str, name: str) -> str | None:
    """Keep a whole tool output in a file (a week); its path, or None when it can't be written."""
    folder = output_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        cutoff = time.time() - KEEP_DAYS * 86400
        for old in folder.glob("tool_*.txt"):
            try:
                if old.stat().st_mtime < cutoff:
                    old.unlink()
            except OSError:
                pass
        path = folder / f"tool_{re.sub(r'[^A-Za-z0-9_-]', '', name)[:60] or 'out'}.txt"
        path.write_text(text, encoding="utf-8")
        return str(path)
    except OSError:
        return None


def cap(text: str, name: str, max_chars: int = MAX_CHARS, max_lines: int = MAX_LINES) -> tuple[str, str | None]:
    """(what the model gets, the saved file) for a tool output; the text unchanged when it is within the limit."""
    if len(text) <= max_chars and text.count("\n") < max_lines:
        return text, None
    lines = text.split("\n")
    shown = "\n".join(lines[:max_lines])[:max_chars]
    shown_lines = shown.count("\n") + 1
    last_cut = not text.startswith("\n", len(shown)) and len(shown) < len(text)
    path = save_full(text, name)
    where = (f"the whole output is saved in {path}: read it with the read tool (offset and limit) or search it with grep"
             if path else "the whole output could not be saved")
    return (shown.rstrip("\n") + f"\n\n[showing lines 1-{shown_lines} of {len(lines)}{' (the last one cut)' if last_cut else ''}; {where}]"), path
