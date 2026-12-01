"""The plugin manifest, ``afh-plugin.json``: what a plugin is and what it adds, readable before any of its code runs.

    {
      "id": "notes", "name": "Notes", "version": "1.0.0", "description": "...", "author": "...", "homepage": "...",
      "afh": ">=1.41.0",                 # the AFH versions it works with (optional)
      "backend": "backend.py",           # Python run inside AFH: def activate(afh)
      "frontend": "ui.js",               # an ES module run in the AFH window: export function activate(afh)
      "styles": ["style.css"],           # CSS added to the window while the plugin is on
      "permissions": ["shell", "network", "files", "prompt", "ui"],
      "settings": [{"key": "...", "label": "...", "type": "text|number|toggle|select|secret|textarea", "default": ..., "options": [...], "help": "..."}],
      "contributes": {
        "themes":     [{"id", "name", "accent", "dark", "colors": {bg, side, panel, panel2, panel3, border, border2, text, text2, text3, code}, "accent0", "accent2"}],
        "interfaces": [{"id", "name", "sub", "css": "file.css", "mode": "dark|light", "dark": theme id, "light": theme id}],
        "commands":   [{"name", "description", "args", "prompt"}],
        "agents":     [{"id", "name", "description", "system", "readonly", "color", "mode"}],
        "skills":     "skills",          # a folder of skills (each a folder with SKILL.md)
        "mcp":        [{"name", "command": [...], "url", "environment", "headers"}],
        "hooks":      [{"event": "pre_tool|post_tool|stop", "matcher", "command", "timeout"}]
      }
    }

Everything is optional except ``id`` and ``name``. Paths stay inside the plugin's folder.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

FILE = "afh-plugin.json"
ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
THEME_KEYS = ("bg", "side", "panel", "panel2", "panel3", "border", "border2", "text", "text2", "text3", "code")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
PERMISSIONS = {
    "shell": "Runs commands on this computer",
    "network": "Talks to the internet",
    "files": "Reads or writes files outside your projects",
    "prompt": "Changes what the model is told or sent",
    "tools": "Watches, changes or blocks the agent's tool calls",
    "ui": "Changes the AFH window",
    "secrets": "Handles keys or passwords you give it",
}
SETTING_TYPES = ("text", "number", "toggle", "select", "secret", "textarea")
HOOK_EVENTS = ("pre_tool", "post_tool", "stop")


class ManifestError(ValueError):
    pass


def _inside(root: Path, rel: str, what: str) -> str:
    if not isinstance(rel, str) or not rel.strip():
        raise ManifestError(f"{what} must be a path inside the plugin")
    p = (root / rel).resolve()
    if p != root.resolve() and root.resolve() not in p.parents:
        raise ManifestError(f"{what} points outside the plugin: {rel}")
    if not p.exists():
        raise ManifestError(f"{what} not found: {rel}")
    return rel.replace("\\", "/")


def _theme(t: Any, where: str) -> dict:
    if not isinstance(t, dict) or not ID.match(str(t.get("id") or "")):
        raise ManifestError(f"{where}: a theme needs an id of lowercase letters, digits and dashes")
    colors = t.get("colors") or {}
    missing = [k for k in THEME_KEYS if not HEX.match(str(colors.get(k) or ""))]
    if missing:
        raise ManifestError(f"{where}: theme {t['id']} needs #rrggbb colors for {', '.join(missing)}")
    if not HEX.match(str(t.get("accent") or "")):
        raise ManifestError(f"{where}: theme {t['id']} needs an accent color (#rrggbb)")
    out = {"id": t["id"], "name": str(t.get("name") or t["id"]), "accent": t["accent"], "dark": bool(t.get("dark", True)),
           "colors": {k: colors[k] for k in THEME_KEYS}}
    for k in ("accent0", "accent2"):
        if HEX.match(str(t.get(k) or "")):
            out[k] = t[k]
    return out


def validate(data: Any, root: Path) -> dict:
    """The manifest, checked and normalised. Raises ManifestError with a sentence a person can act on."""
    if not isinstance(data, dict):
        raise ManifestError(f"{FILE} must be a JSON object")
    pid = str(data.get("id") or "")
    if not ID.match(pid):
        raise ManifestError("The plugin id must be 2-41 lowercase letters, digits or dashes, starting with a letter or digit")
    if not str(data.get("name") or "").strip():
        raise ManifestError("The plugin needs a name")
    m: dict[str, Any] = {
        "id": pid, "name": str(data["name"]).strip()[:80], "version": str(data.get("version") or "0.0.0")[:40],
        "description": str(data.get("description") or "")[:600], "author": str(data.get("author") or "")[:120],
        "homepage": str(data.get("homepage") or "")[:300], "afh": str(data.get("afh") or "")[:60],
    }
    for key in ("backend", "frontend"):
        if data.get(key):
            m[key] = _inside(root, data[key], key)
    if m.get("backend") and not m["backend"].endswith(".py"):
        raise ManifestError("backend must be a .py file")
    if m.get("frontend") and not m["frontend"].endswith((".js", ".mjs")):
        raise ManifestError("frontend must be a .js file (an ES module)")
    styles = data.get("styles") or []
    if isinstance(styles, str):
        styles = [styles]
    m["styles"] = [_inside(root, s, "styles") for s in styles]
    perms = data.get("permissions") or []
    m["permissions"] = [p for p in perms if isinstance(p, str) and p in PERMISSIONS]
    settings = []
    for i, s in enumerate(data.get("settings") or []):
        if not isinstance(s, dict) or not re.match(r"^[A-Za-z][A-Za-z0-9_]{0,40}$", str(s.get("key") or "")):
            raise ManifestError(f"settings[{i}] needs a key (letters, digits, _)")
        t = s.get("type") or "text"
        if t not in SETTING_TYPES:
            raise ManifestError(f"settings[{i}].type must be one of {', '.join(SETTING_TYPES)}")
        settings.append({"key": s["key"], "label": str(s.get("label") or s["key"]), "type": t, "default": s.get("default"),
                         "options": [o if isinstance(o, (list, dict)) else str(o) for o in (s.get("options") or [])], "help": str(s.get("help") or "")})
    m["settings"] = settings

    c = data.get("contributes") or {}
    if not isinstance(c, dict):
        raise ManifestError("contributes must be an object")
    out: dict[str, Any] = {}
    out["themes"] = [_theme(t, f"themes[{i}]") for i, t in enumerate(c.get("themes") or [])]
    ifaces = []
    for i, f in enumerate(c.get("interfaces") or []):
        if not isinstance(f, dict) or not ID.match(str(f.get("id") or "")):
            raise ManifestError(f"interfaces[{i}] needs an id of lowercase letters, digits and dashes")
        if f["id"] in ("studio", "onyx", "pebble"):
            raise ManifestError(f"interfaces[{i}]: {f['id']} is one of AFH's own interfaces; pick another id")
        ifaces.append({"id": f["id"], "name": str(f.get("name") or f["id"]), "sub": str(f.get("sub") or ""),
                       "css": _inside(root, f["css"], f"interfaces[{i}].css") if f.get("css") else None,
                       "mode": "light" if f.get("mode") == "light" else "dark", "dark": f.get("dark"), "light": f.get("light")})
    out["interfaces"] = ifaces
    cmds = []
    for i, cmd in enumerate(c.get("commands") or []):
        if not isinstance(cmd, dict) or not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,40}$", str(cmd.get("name") or "")) or not str(cmd.get("prompt") or "").strip():
            raise ManifestError(f"commands[{i}] needs a name and a prompt")
        cmds.append({"name": cmd["name"], "description": str(cmd.get("description") or ""), "args": str(cmd.get("args") or ""), "prompt": str(cmd["prompt"])})
    out["commands"] = cmds
    agents = []
    for i, a in enumerate(c.get("agents") or []):
        if not isinstance(a, dict) or not ID.match(str(a.get("id") or "")) or not str(a.get("system") or "").strip():
            raise ManifestError(f"agents[{i}] needs an id and a system prompt")
        agents.append({"id": a["id"], "name": str(a.get("name") or a["id"]), "description": str(a.get("description") or ""), "system": str(a["system"]),
                       "readonly": bool(a.get("readonly")), "color": a.get("color"), "mode": "subagent" if a.get("mode") == "subagent" else "primary"})
    out["agents"] = agents
    out["skills"] = _inside(root, c["skills"], "skills") if c.get("skills") else None
    mcp = []
    for i, s in enumerate(c.get("mcp") or []):
        if not isinstance(s, dict) or not str(s.get("name") or "").strip() or not (s.get("command") or s.get("url")):
            raise ManifestError(f"mcp[{i}] needs a name and a command or url")
        cmd = s.get("command")
        if isinstance(cmd, str):
            cmd = [cmd]
        mcp.append({"name": str(s["name"]).strip(), **({"command": [str(x) for x in cmd], "type": "local"} if cmd else {"url": s["url"], "type": "remote"}),
                    "environment": dict(s.get("environment") or {}), "headers": dict(s.get("headers") or {})})
    out["mcp"] = mcp
    hooks = []
    for i, h in enumerate(c.get("hooks") or []):
        if not isinstance(h, dict) or h.get("event") not in HOOK_EVENTS or not str(h.get("command") or "").strip():
            raise ManifestError(f"hooks[{i}] needs an event ({', '.join(HOOK_EVENTS)}) and a command")
        hooks.append({"event": h["event"], "matcher": str(h.get("matcher") or ""), "command": str(h["command"]), "timeout": h.get("timeout")})
    out["hooks"] = hooks
    m["contributes"] = out
    return m


def load(folder: Path) -> dict:
    path = Path(folder) / FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ManifestError(f"No {FILE} in {folder}") from None
    except ValueError as err:
        raise ManifestError(f"{FILE} is not valid JSON: {err}") from None
    return validate(data, Path(folder))


def summary(m: dict) -> list[str]:
    """What the plugin adds, in plain words, for the install screen and the plugin's card."""
    c = m.get("contributes") or {}
    out = []
    if m.get("backend"):
        out.append("Python code that runs inside AFH")
    if m.get("frontend"):
        out.append("Code that runs in the AFH window")
    if m.get("styles"):
        out.append("Styles for the AFH window")
    for key, one, many in (("themes", "theme", "themes"), ("interfaces", "interface", "interfaces"), ("commands", "command", "commands"),
                           ("agents", "agent mode", "agent modes"), ("mcp", "MCP server", "MCP servers"), ("hooks", "hook", "hooks")):
        n = len(c.get(key) or [])
        if n:
            names = ", ".join(str(x.get("name") or x.get("id") or x.get("event")) for x in c[key][:4])
            out.append(f"{n} {one if n == 1 else many}: {names}" + ("…" if n > 4 else ""))
    if c.get("skills"):
        out.append("Skills")
    return out


def version_ok(spec: str, version: str) -> bool:
    """``>=1.41.0``, ``>=1.41 <2``, ``^1.41``, ``1.41.x``; empty = any."""
    def parts(v: str) -> tuple:
        return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) + (0,) * (3 - len(re.findall(r"\d+", v)[:3]))

    spec = (spec or "").strip()
    if not spec or spec == "*":
        return True
    have = parts(version)
    for term in spec.split():
        m = re.match(r"^(>=|<=|>|<|=|\^|~)?\s*v?([\d.x*]+)$", term)
        if not m:
            continue
        op, raw = m.group(1) or "=", m.group(2)
        if "x" in raw or "*" in raw:
            fixed = [int(x) for x in raw.split(".") if x.isdigit()]
            if list(have[: len(fixed)]) != fixed:
                return False
            continue
        want = parts(raw)
        if op == "^":
            if not (have >= want and have[0] == want[0]):
                return False
        elif op == "~":
            if not (have >= want and have[:2] == want[:2]):
                return False
        elif not {">=": have >= want, "<=": have <= want, ">": have > want, "<": have < want, "=": have == want}[op]:
            return False
    return True
