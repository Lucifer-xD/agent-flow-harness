"""The plugin host: finds installed plugins, runs their code, and keeps everything they registered.

Every registration carries the plugin's id, so turning a plugin off (or reloading it) removes exactly
what it added: its tools, commands, hooks, routes, listeners, background tasks, MCP servers. Nothing a
plugin does may take AFH down: each call into plugin code is guarded, and its errors are kept on the
plugin's card in Settings → Plugins.

Safety nets:
* Safe mode (``AFH_SAFE_MODE=1``, ``afh --safe`` or the switch in Settings) loads no plugin at all.
* A plugin is started under a lock file; if AFH dies while starting it, the next start turns it off.
* An installed plugin runs only while its files are the ones you approved (a SHA-256 of the folder);
  a plugin you link for development (``plugins.dev``) is exempt, so you can edit it and reload.
"""

from __future__ import annotations

import asyncio
import fnmatch
import hashlib
import importlib.abc
import importlib.machinery
import importlib.util
import inspect
import logging
import os
import shlex
import sys
import time
import traceback
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ... import __version__, store
from . import manifest as mf

log = logging.getLogger("afh.plugins")

HOOKS = ("system_prompt", "request", "message", "tool_before", "tool_after", "stop")
HOOK_TIMEOUT = 15.0
MAX_ERRORS = 20
HASH_SKIP = {".git", "__pycache__", "node_modules", ".venv", "venv", ".DS_Store"}


def plugins_dir() -> Path:
    return store.AFH_DIR / "plugins"


def data_root() -> Path:
    return store.AFH_DIR / "plugin-data"


def folder_hash(folder: Path) -> str:
    """SHA-256 over every file's path and bytes (caches and .git left out)."""
    h = hashlib.sha256()
    for p in sorted(Path(folder).rglob("*"), key=lambda x: str(x.relative_to(folder)).replace("\\", "/")):
        rel = p.relative_to(folder)
        if any(part in HASH_SKIP for part in rel.parts) or not p.is_file():
            continue
        h.update(str(rel).replace("\\", "/").encode("utf-8") + b"\0")
        try:
            h.update(p.read_bytes())
        except OSError:
            pass
        h.update(b"\0")
    return h.hexdigest()


ICON_FILES = ("icon.svg", "icon.png", "icon.webp")  # a plugin's picture, at the top of its folder


def plugin_settings() -> dict:
    s = (store.load_settings().get("plugins") or {})
    return s if isinstance(s, dict) else {}


def safe_mode() -> bool:
    return os.environ.get("AFH_SAFE_MODE") == "1" or bool(plugin_settings().get("safe"))


@dataclass
class Plugin:
    id: str
    dir: Path
    manifest: dict | None = None
    status: str = "off"  # on | off | error | changed | incompatible | safe | broken
    error: str | None = None
    errors: list[dict] = field(default_factory=list)  # recent errors from its code: {at, where, message}
    dev: bool = False
    module: Any = None
    api: Any = None
    started: float = 0.0

    def fail(self, where: str, err: BaseException | str) -> None:
        msg = err if isinstance(err, str) else f"{type(err).__name__}: {err}"
        tb = "" if isinstance(err, str) else "".join(traceback.format_exception(type(err), err, err.__traceback__))[-4000:]
        self.errors = (self.errors + [{"at": int(time.time() * 1000), "where": where, "message": msg, "trace": tb}])[-MAX_ERRORS:]
        log.warning("plugin %s: %s failed: %s", self.id, where, msg)


@dataclass
class Reg:
    plugin: str
    value: Any
    extra: dict = field(default_factory=dict)


class PluginHost:
    def __init__(self) -> None:
        self.plugins: dict[str, Plugin] = {}
        self.engine: Any = None
        self.tools: list[Reg] = []  # value: a Tool
        self.wraps: list[Reg] = []  # value: fn(next, ctx, input); extra: {tool}
        self.commands: list[Reg] = []  # value: command dict (with "handler" or "prompt")
        self.agents: list[Reg] = []  # value: AgentConfig
        self.providers: list[Reg] = []  # value: factory(ProviderConfig); extra: {kind, entry}
        self.hooks: dict[str, list[Reg]] = {h: [] for h in HOOKS}
        self.listeners: list[Reg] = []  # value: fn(event); extra: {pattern}
        self.routes: list[Reg] = []  # value: fn(request); extra: {path, methods}
        self.tasks: list[Reg] = []  # value: asyncio.Task
        self.unloads: list[Reg] = []  # value: fn()
        self._lock: asyncio.Lock | None = None
        self._marker: Any = None

    # ---- finding plugins ---------------------------------------------------------------------

    def folders(self) -> dict[str, tuple[Path, bool]]:
        """id → (folder, linked for development)."""
        out: dict[str, tuple[Path, bool]] = {}
        root = plugins_dir()
        if root.is_dir():
            for d in sorted(root.iterdir()):
                if d.is_dir() and not d.name.startswith(".") and (d / mf.FILE).is_file():
                    out[d.name] = (d, False)
        for pid, path in (plugin_settings().get("dev") or {}).items():
            p = Path(str(path)).expanduser()
            if (p / mf.FILE).is_file():
                out[pid] = (p, True)
        return out

    def scan(self) -> None:
        """Read every manifest again; plugins that are running keep running."""
        found = self.folders()
        for pid in list(self.plugins):
            if pid not in found and self.plugins[pid].status != "on":
                del self.plugins[pid]
        for pid, (folder, dev) in found.items():
            p = self.plugins.get(pid)
            if p and p.status == "on":
                continue
            p = Plugin(id=pid, dir=folder, dev=dev, errors=p.errors if p else [])
            try:
                m = mf.load(folder)
                if m["id"] != pid:
                    raise mf.ManifestError(f"The folder is named {pid} but the manifest's id is {m['id']}")
                p.manifest = m
            except mf.ManifestError as err:
                p.status, p.error = "broken", str(err)
            self.plugins[pid] = p

    def enabled(self, pid: str) -> bool:
        return bool((plugin_settings().get("enabled") or {}).get(pid))

    # ---- lifecycle -----------------------------------------------------------------------------

    def lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    async def start(self, engine: Any) -> None:
        self.engine = engine
        self.scan()
        self._check_crash()
        if safe_mode():
            for p in self.plugins.values():
                if p.status == "off" and self.enabled(p.id):
                    p.status = "safe"
            log.info("plugins: safe mode, none loaded")
            return
        for pid in list(self.plugins):
            if self.enabled(pid):
                await self.activate(pid)

    async def stop(self) -> None:
        for pid in [p.id for p in self.plugins.values() if p.status == "on"]:
            await self.deactivate(pid, publish=False)

    async def activate(self, pid: str) -> Plugin:
        async with self.lock():
            return await self._activate(pid)

    async def _activate(self, pid: str) -> Plugin:
        p = self.plugins.get(pid)
        if p is None:
            self.scan()
            p = self.plugins.get(pid)
            if p is None:
                raise KeyError(f"No plugin {pid}")
        if p.status == "on":
            return p
        if p.manifest is None:
            p.status = "broken"
            return p
        if not mf.version_ok(p.manifest.get("afh", ""), __version__):
            p.status, p.error = "incompatible", f"Made for AFH {p.manifest['afh']}; this is {__version__}"
            return p
        if not p.dev:
            approved = (plugin_settings().get("approved") or {}).get(pid)
            now = folder_hash(p.dir)
            if approved and approved != now:
                p.status, p.error = "changed", "Its files changed after you allowed it. Look at the change, then allow it again."
                return p
            if not approved:
                store.save_settings({"plugins": {"approved": {pid: now}}})  # installed by hand into the folder and turned on
        p.error, p.status, p.started = None, "on", time.time()
        api = _api_for(self, p)
        p.api = api
        self._declare(p)
        if p.manifest.get("backend"):
            self._mark(pid)
            try:
                p.module = _import(p)
                fn = getattr(p.module, "activate", None)
                if fn:
                    r = fn(api)
                    if inspect.isawaitable(r):
                        await asyncio.wait_for(r, 60)
            except BaseException as err:  # noqa: BLE001 — a plugin may raise anything, even SystemExit
                p.fail("activate", err)
                self._forget(pid)
                _purge_modules(pid)
                p.module, p.api = None, None
                p.status, p.error = "error", f"It failed to start: {type(err).__name__}: {err}"
                self._unmark()
                if isinstance(err, (KeyboardInterrupt, asyncio.CancelledError)):
                    raise
                return p
            self._unmark()
        await self._mcp_sync()
        self._publish("plugin.changed", plugin=pid, status=p.status)
        return p

    async def deactivate(self, pid: str, *, publish: bool = True) -> None:
        async with self.lock():
            p = self.plugins.get(pid)
            if p is None or p.status != "on":
                if p is not None and p.status in ("error", "changed", "safe", "incompatible"):
                    p.status = "off"
                return
            fn = getattr(p.module, "deactivate", None) if p.module else None
            if fn:
                try:
                    r = fn()
                    if inspect.isawaitable(r):
                        await asyncio.wait_for(r, 10)
                except Exception as err:
                    p.fail("deactivate", err)
            for reg in [r for r in self.unloads if r.plugin == pid]:
                try:
                    r = reg.value()
                    if inspect.isawaitable(r):
                        await asyncio.wait_for(r, 10)
                except Exception as err:
                    p.fail("on_unload", err)
            self._forget(pid)
            _purge_modules(pid)
            p.module, p.api, p.status = None, None, "off"
        await self._mcp_sync()
        if publish:
            self._publish("plugin.changed", plugin=pid, status="off")

    async def reload(self, pid: str) -> Plugin:
        """Read its files again; it runs again only if it is on (an off plugin just has its manifest checked)."""
        await self.deactivate(pid, publish=False)
        if pid in self.plugins and self.plugins[pid].status != "on":
            errors = self.plugins[pid].errors
            del self.plugins[pid]
            self.scan()
            if pid in self.plugins:
                self.plugins[pid].errors = errors
        else:
            self.scan()
        if pid not in self.plugins:
            raise KeyError(f"No plugin {pid}")
        if self.enabled(pid) and not safe_mode():
            return await self.activate(pid)
        p = self.plugins[pid]
        if p.status == "off" and self.enabled(pid):
            p.status = "safe"
        return p

    async def set_enabled(self, pid: str, on: bool) -> Plugin:
        store.save_settings({"plugins": {"enabled": {pid: bool(on)}}})
        if on:
            if safe_mode():
                p = self.plugins[pid]
                p.status = "safe"
                return p
            return await self.activate(pid)
        await self.deactivate(pid)
        return self.plugins[pid]

    async def approve(self, pid: str) -> Plugin:
        """Allow a plugin's current files (after they changed) and start it if it is on."""
        p = self.plugins[pid]
        store.save_settings({"plugins": {"approved": {pid: folder_hash(p.dir)}}})
        if p.status == "changed":
            p.status, p.error = "off", None
        if self.enabled(pid) and not safe_mode():
            return await self.activate(pid)
        return p

    def _forget(self, pid: str) -> None:
        for name in ("tools", "wraps", "commands", "agents", "providers", "listeners", "routes", "unloads"):
            setattr(self, name, [r for r in getattr(self, name) if r.plugin != pid])
        for h in HOOKS:
            self.hooks[h] = [r for r in self.hooks[h] if r.plugin != pid]
        for r in [r for r in self.tasks if r.plugin == pid]:
            r.value.cancel()
        self.tasks = [r for r in self.tasks if r.plugin != pid]

    def _declare(self, p: Plugin) -> None:
        """What the manifest adds without code: commands and agents (themes, interfaces, skills, MCP
        servers and hooks are read straight from the manifest of every plugin that is on)."""
        from ..agents import READONLY_RULES, AgentConfig

        c = p.manifest["contributes"]
        for cmd in c["commands"]:
            self.commands.append(Reg(p.id, {**cmd}))
        for a in c["agents"]:
            self.agents.append(Reg(p.id, AgentConfig(a["id"], a["name"], a["description"], a["mode"], a["system"], None,
                                                     list(READONLY_RULES) if a["readonly"] else [], False, a.get("color"), "custom")))

    # ---- the crash guard ------------------------------------------------------------------------

    def _marker_path(self) -> Path:
        return plugins_dir() / f".starting-{os.getpid()}"

    def _mark(self, pid: str) -> None:
        try:
            plugins_dir().mkdir(parents=True, exist_ok=True)
            f = open(self._marker_path(), "w+b")
            f.write(pid.encode("utf-8"))
            f.flush()
            _lock_file(f)
            self._marker = f
        except OSError:
            self._marker = None

    def _unmark(self) -> None:
        f, self._marker = self._marker, None
        if f is not None:
            try:
                f.close()
                self._marker_path().unlink(missing_ok=True)
            except OSError:
                pass

    def _check_crash(self) -> None:
        root = plugins_dir()
        if not root.is_dir():
            return
        for m in root.glob(".starting-*"):
            try:
                f = open(m, "r+b")
            except OSError:
                continue
            try:
                _lock_file(f)  # held by a live AFH that is starting a plugin right now: leave it
            except OSError:
                f.close()
                continue
            pid = f.read().decode("utf-8", "replace").strip()
            f.close()
            m.unlink(missing_ok=True)
            if pid and self.enabled(pid):
                store.save_settings({"plugins": {"enabled": {pid: False}}})
                p = self.plugins.get(pid)
                if p:
                    p.status, p.error = "off", "AFH closed while this plugin was starting, so it was turned off. Turn it on again to retry."
                    p.fail("start", "AFH closed while this plugin was starting")
                log.warning("plugin %s turned off: AFH closed while it was starting", pid)

    # ---- what plugins add ------------------------------------------------------------------------

    def on(self) -> list[Plugin]:
        return [p for p in self.plugins.values() if p.status == "on"]

    def tool_list(self) -> list:
        return [r.value for r in self.tools]

    def apply_tools(self, tools: list) -> list:
        """The tools of one step: plugin tools added, and built-ins a plugin replaces or wraps."""
        if not (self.tools or self.wraps):
            return tools
        mine = {r.value.spec.name: r for r in self.tools}
        out = []
        for t in tools:
            r = mine.get(t.spec.name)
            if r and r.extra.get("replace"):
                continue  # replaced: the plugin's tool is added below
            out.append(t)
        taken = {t.spec.name for t in out}
        out += [r.value for r in self.tools if r.value.spec.name not in taken]
        for w in self.wraps:
            out = [WrappedTool(t, w.value, w.plugin, self) if t.spec.name == w.extra["tool"] else t for t in out]
        return out

    def command_list(self) -> list[dict]:
        return [{**{k: v for k, v in r.value.items() if k != "handler"}, "source": "plugin", "plugin": r.plugin,
                 **({"handler": True} if r.value.get("handler") else {})} for r in self.commands]

    def find_command(self, name: str) -> Reg | None:
        return next((r for r in self.commands if r.value["name"] == name), None)

    def agent_list(self) -> list:
        return [r.value for r in self.agents]

    def provider_factory(self, kind: str) -> Callable | None:
        r = next((r for r in self.providers if r.extra.get("kind") == kind), None)
        return r.value if r else None

    def catalog_entries(self) -> dict[str, dict]:
        return {r.extra["kind"]: {**r.extra["entry"], "source": "plugin", "plugin": r.plugin} for r in self.providers if r.extra.get("entry")}

    def skill_dirs(self) -> list[tuple[str, Path]]:
        return [(f"plugin:{p.id}", p.dir / p.manifest["contributes"]["skills"]) for p in self.on() if p.manifest["contributes"].get("skills")]

    def mcp_servers(self) -> list[dict]:
        out = []
        for p in self.on():
            for s in p.manifest["contributes"]["mcp"]:
                cmd = [c.replace("${PLUGIN_DIR}", str(p.dir)) for c in s.get("command") or []]
                out.append({**s, **({"command": cmd, "cwd": str(p.dir)} if cmd else {}), "plugin": p.id})
        return out

    def shell_hooks(self) -> list[dict]:
        out = []
        for p in self.on():
            for i, h in enumerate(p.manifest["contributes"]["hooks"]):
                out.append({"id": f"plugin-{p.id}-{i}", "name": f"{p.manifest['name']} ({h['event']})", "event": h["event"], "matcher": h["matcher"],
                            "command": h["command"].replace("${PLUGIN_DIR}", shlex.quote(str(p.dir)) if os.name != "nt" else f'"{p.dir}"'),
                            "timeout": h.get("timeout"), "enabled": True, "plugin": p.id})
        return out

    def route_for(self, pid: str, path: str, method: str) -> Reg | None:
        path = "/" + path.strip("/")
        for r in self.routes:
            if r.plugin == pid and method in r.extra["methods"]:
                if r.extra["path"] == path or (r.extra["path"].endswith("/*") and path.startswith(r.extra["path"][:-1])):
                    return r
        return None

    # ---- hooks into the run ---------------------------------------------------------------------

    async def call(self, reg: Reg, where: str, *args: Any, timeout: float | None = HOOK_TIMEOUT) -> Any:
        """Call into a plugin; its errors are recorded and come back as None."""
        p = self.plugins.get(reg.plugin)
        try:
            r = reg.value(*args)
            if inspect.isawaitable(r):
                r = await (asyncio.wait_for(r, timeout) if timeout else r)
            return r
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            if p:
                p.fail(where, f"took longer than {timeout:g}s and was skipped")
        except Exception as err:
            if p:
                p.fail(where, err)
        return None

    def has(self, hook: str) -> bool:
        return bool(self.hooks.get(hook))

    async def chain(self, hook: str, value: Any, *args: Any) -> Any:
        """Each plugin's hook gets the value the one before returned (None = unchanged)."""
        for reg in list(self.hooks.get(hook) or []):
            r = await self.call(reg, hook, value, *args)
            if r is not None:
                value = r
        return value

    async def tool_before(self, call: dict, info: dict) -> dict:
        """{"input": ...} after every plugin had its say, or {"block": reason, "plugin": id}."""
        for reg in list(self.hooks["tool_before"]):
            r = await self.call(reg, "tool_before", call, info)
            if isinstance(r, dict):
                if r.get("block"):
                    return {"block": str(r["block"]), "plugin": reg.plugin}
                if isinstance(r.get("input"), dict):
                    call = {**call, "input": r["input"]}
        return {"input": call["input"]}

    async def tool_after(self, result: Any, call: dict, info: dict) -> Any:
        """Each plugin sees the result the one before left: text it returns replaces what the model sees."""
        from ..types import ToolResult

        for reg in list(self.hooks["tool_after"]):
            r = await self.call(reg, "tool_after", result, call, info)
            if isinstance(r, ToolResult):
                result = r
            elif isinstance(r, str):
                result.text = r
        return result

    async def stop(self, text: str, info: dict) -> tuple[str, str] | None:
        """The first plugin that wants the agent to keep going: (its id, what to tell the model)."""
        for reg in list(self.hooks["stop"]):
            r = await self.call(reg, "stop", text, info)
            if isinstance(r, str) and r.strip():
                return reg.plugin, r.strip()
        return None

    def on_event(self, ev: dict) -> None:
        if not self.listeners:
            return
        t = str(ev.get("type") or "")
        for reg in list(self.listeners):
            if not fnmatch.fnmatchcase(t, reg.extra["pattern"]) or t.startswith(f"plugin.{reg.plugin}."):
                continue  # a plugin never hears its own events (a "*" listener that publishes would loop)
            try:
                r = reg.value(ev)
                if inspect.isawaitable(r):
                    task = asyncio.ensure_future(self.call(Reg(reg.plugin, lambda r=r: r), "on " + t))
                    task.add_done_callback(lambda _t: None)
            except Exception as err:
                p = self.plugins.get(reg.plugin)
                if p:
                    p.fail("on " + t, err)

    # ---- MCP servers --------------------------------------------------------------------------

    async def _mcp_sync(self) -> None:
        mcp = getattr(self.engine, "mcp", None) if self.engine else None
        if mcp is None:
            return
        want = {s["name"]: s for s in self.mcp_servers()}
        have = {n for n, srv in getattr(mcp, "_servers", {}).items() if (srv.config or {}).get("plugin")}
        for name in have - set(want):
            try:
                await mcp.remove(name)
            except Exception as err:
                log.warning("plugin MCP %s: %s", name, err)
        for name, cfg in want.items():
            if name not in have:
                try:
                    await mcp.add(cfg)
                except Exception as err:
                    log.warning("plugin MCP %s: %s", name, err)
        if have != set(want) and self.engine:
            from ..types import event

            self.engine.publish(event("mcp.status.changed"))

    # ---- what the UI sees --------------------------------------------------------------------

    def _publish(self, type_: str, **data: Any) -> None:
        if self.engine:
            from ..types import event

            try:
                self.engine.publish(event(type_, None, **data))
            except Exception:
                pass

    def public(self, p: Plugin) -> dict:
        m = p.manifest or {}
        values = (plugin_settings().get("values") or {}).get(p.id) or {}
        settings = [{**s, "value": ("••••" if s["type"] == "secret" and values.get(s["key"]) else values.get(s["key"], s.get("default")))} for s in m.get("settings") or []]
        return {
            "id": p.id, "name": m.get("name") or p.id, "version": m.get("version"), "description": m.get("description", ""), "author": m.get("author", ""),
            "homepage": m.get("homepage", ""), "status": p.status, "enabled": self.enabled(p.id), "error": p.error, "errors": p.errors[-5:], "dev": p.dev,
            "dir": str(p.dir), "icon": next((n for n in ICON_FILES if (p.dir / n).is_file()), ""), "permissions": [{"id": k, "label": mf.PERMISSIONS[k]} for k in m.get("permissions") or []],
            "adds": mf.summary(m) if m else [], "settings": settings,
            "source": ((plugin_settings().get("sources") or {}).get(p.id) or {}),
            "registered": {"tools": [r.value.spec.name for r in self.tools if r.plugin == p.id], "wraps": [r.extra["tool"] for r in self.wraps if r.plugin == p.id],
                           "commands": [r.value["name"] for r in self.commands if r.plugin == p.id], "hooks": sorted({h for h in HOOKS for r in self.hooks[h] if r.plugin == p.id}),
                           "routes": [r.extra["path"] for r in self.routes if r.plugin == p.id], "providers": [r.extra["kind"] for r in self.providers if r.plugin == p.id],
                           "listeners": [r.extra["pattern"] for r in self.listeners if r.plugin == p.id]},
        }

    def list(self) -> list[dict]:
        self.scan()
        return [self.public(p) for p in sorted(self.plugins.values(), key=lambda x: (x.manifest or {}).get("name", x.id).lower())]

    def ui(self) -> list[dict]:
        """What the AFH window loads: the parts of every plugin that is on."""
        out = []
        for p in self.on():
            m = p.manifest
            v = folder_hash(p.dir)[:12] if p.dev else ((plugin_settings().get("approved") or {}).get(p.id) or "")[:12]
            base = f"/plugins/{p.id}/"
            c = m["contributes"]
            out.append({
                "id": p.id, "name": m["name"], "version": m["version"], "v": v, "base": base,
                "frontend": base + m["frontend"] + f"?v={v}" if m.get("frontend") else None,
                "styles": [base + s + f"?v={v}" for s in m["styles"]],
                "themes": c["themes"], "interfaces": [{**f, "css": base + f["css"] + f"?v={v}" if f.get("css") else None} for f in c["interfaces"]],
                "settings": self.values(p.id, secrets=False),
            })
        return out

    def values(self, pid: str, *, secrets: bool = True) -> dict:
        p = self.plugins.get(pid)
        schema = (p.manifest or {}).get("settings") or [] if p else []
        saved = (plugin_settings().get("values") or {}).get(pid) or {}
        out = {s["key"]: saved.get(s["key"], s.get("default")) for s in schema}
        for k, v in saved.items():
            out.setdefault(k, v)
        if not secrets:
            for s in schema:
                if s["type"] == "secret":
                    out[s["key"]] = bool(saved.get(s["key"]))
        return out

    def themes(self) -> list[dict]:
        return [t for p in self.on() for t in p.manifest["contributes"]["themes"]]


class WrappedTool:
    """A built-in tool with a plugin around it: ``fn(next, ctx, input)``; ``await next(ctx, input)`` runs the tool."""

    def __init__(self, inner: Any, fn: Callable, plugin: str, host: PluginHost) -> None:
        self.inner, self.fn, self.plugin, self.host = inner, fn, plugin, host
        self.spec = inner.spec

    async def run(self, ctx: Any, input: dict) -> Any:
        from ..types import PermissionDenied

        try:
            r = self.fn(self.inner.run, ctx, input)
            if inspect.isawaitable(r):
                r = await r
            return _result(r)
        except (asyncio.CancelledError, PermissionDenied):
            raise
        except Exception as err:
            p = self.host.plugins.get(self.plugin)
            if p:
                p.fail(f"wrap {self.spec.name}", err)
            return await self.inner.run(ctx, input)  # a broken wrapper never breaks the tool


class PluginTool:
    def __init__(self, plugin: str, name: str, description: str, parameters: dict, fn: Callable, action: str | None, host: PluginHost) -> None:
        from ..types import ToolSpec

        self.plugin, self.fn, self.action, self.host = plugin, fn, action, host
        self.spec = ToolSpec(name=name, description=description, parameters=parameters or {"type": "object", "properties": {}})

    async def run(self, ctx: Any, input: dict) -> Any:
        from ..types import PermissionDenied, ToolResult

        if self.action:
            await ctx.permissions.require(self.action, [self.spec.name], {"plugin": self.plugin, "tool": self.spec.name, "input": input})
        try:
            r = self.fn(ctx, input)
            if inspect.isawaitable(r):
                r = await r
            return _result(r)
        except (asyncio.CancelledError, PermissionDenied):
            raise
        except Exception as err:
            p = self.host.plugins.get(self.plugin)
            if p:
                p.fail(f"tool {self.spec.name}", err)
            return ToolResult(text=f"The {self.spec.name} tool (plugin {self.plugin}) failed: {type(err).__name__}: {err}", is_error=True)


def _result(r: Any) -> Any:
    import json

    from ..types import ToolResult

    if isinstance(r, ToolResult):
        return r
    if r is None:
        return ToolResult(text="Done.")
    if isinstance(r, str):
        return ToolResult(text=r)
    if isinstance(r, dict) and ("text" in r or "error" in r) and set(r) <= {"text", "error", "metadata", "images"}:
        return ToolResult(text=str(r.get("text") or r.get("error") or ""), is_error=bool(r.get("error")), metadata=dict(r.get("metadata") or {}), images=list(r.get("images") or []))
    return ToolResult(text=json.dumps(r, ensure_ascii=False, indent=2, default=str))


# ---- loading plugin code ------------------------------------------------------------------------


def _pkg(pid: str) -> str:
    return "afh_plugin_" + pid.replace("-", "_")


def _purge_modules(pid: str) -> None:
    name = _pkg(pid)
    for k in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
        del sys.modules[k]


class _SourceOnly(importlib.machinery.SourceFileLoader):
    """Plugin code always runs from its .py files: no .pyc is read or written. A cached .pyc can be stale
    (a file rewritten within the same second at the same size) and __pycache__ is outside the approved hash."""

    def get_code(self, fullname: str) -> types.CodeType:
        path = self.get_filename(fullname)
        return self.source_to_code(self.get_data(path), path)


class _PluginFinder(importlib.abc.MetaPathFinder):
    """Finds a plugin's own modules (``afh_plugin_<id>.helpers``) with the source-only loader."""

    def find_spec(self, fullname: str, path: Any, target: Any = None) -> Any:
        if not fullname.startswith("afh_plugin_") or "." not in fullname or not path:
            return None
        leaf = fullname.rpartition(".")[2]
        for d in path:
            pkg_init = Path(d) / leaf / "__init__.py"
            if pkg_init.is_file():
                return importlib.util.spec_from_file_location(fullname, pkg_init, loader=_SourceOnly(fullname, str(pkg_init)),
                                                              submodule_search_locations=[str(pkg_init.parent)])
            file = Path(d) / f"{leaf}.py"
            if file.is_file():
                return importlib.util.spec_from_file_location(fullname, file, loader=_SourceOnly(fullname, str(file)))
        return None


_FINDER = _PluginFinder()


def _import(p: Plugin) -> types.ModuleType:
    """The plugin's backend as ``afh_plugin_<id>.<file>``: its folder is a package, so it can import its
    own modules (``from . import helpers``). A ``lib/`` folder is put on sys.path for bundled libraries."""
    if _FINDER not in sys.meta_path:
        sys.meta_path.insert(0, _FINDER)
    _purge_modules(p.id)
    name = _pkg(p.id)
    pkg = types.ModuleType(name)
    pkg.__path__ = [str(p.dir)]  # type: ignore[attr-defined]
    pkg.__package__ = name
    sys.modules[name] = pkg
    lib = p.dir / "lib"
    if lib.is_dir() and str(lib) not in sys.path:
        sys.path.append(str(lib))
    file = p.dir / p.manifest["backend"]
    mod_name = f"{name}.{file.stem}"
    spec = importlib.util.spec_from_file_location(mod_name, file, loader=_SourceOnly(mod_name, str(file)))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {file}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _lock_file(f: Any) -> None:
    if os.name == "nt":
        import msvcrt

        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _api_for(host: PluginHost, p: Plugin) -> Any:
    from .api import PluginAPI

    return PluginAPI(host, p)


HOST = PluginHost()
