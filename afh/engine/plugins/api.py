"""``afh``: what a plugin's ``activate(afh)`` gets. Everything it registers goes away when the plugin is
turned off or reloaded. The full reference is the plugin guide (afh/engine/data/plugins.md)."""

from __future__ import annotations

import asyncio
import inspect
import logging
from pathlib import Path
from typing import Any, Callable

from ... import __version__, store
from .host import HOOKS, PluginTool, Reg, data_root

PERMISSION_ACTIONS = ("edit", "shell", "read", "web", "mcp")
BUILTIN_KINDS = ("openai", "anthropic", "gemini", "responses", "antigravity", "chatgpt-web", "gemini-web", "muse-web")


class PluginAPI:
    def __init__(self, host: Any, plugin: Any) -> None:
        self._host, self._p = host, plugin
        self.id: str = plugin.id
        self.dir: Path = plugin.dir
        self.manifest: dict = plugin.manifest
        self.version: str = __version__
        self.log = logging.getLogger(f"afh.plugin.{plugin.id}")

    # ---- about AFH ---------------------------------------------------------------------------

    @property
    def engine(self) -> Any:
        """The AFH engine itself (sessions, providers, models, MCP, publish...). Use with care: it is not a stable API."""
        return self._host.engine

    @property
    def data_dir(self) -> Path:
        """A folder for this plugin's own files; it survives updates and is removed with the plugin."""
        d = data_root() / self.id
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def settings(self) -> dict:
        """This plugin's settings (from its manifest's "settings"), as the user set them in Settings → Plugins."""
        return self._host.values(self.id)

    def setting(self, key: str, default: Any = None) -> Any:
        v = self.settings.get(key)
        return default if v is None else v

    def save_settings(self, values: dict) -> None:
        store.save_settings({"plugins": {"values": {self.id: dict(values)}}})

    # ---- tools ---------------------------------------------------------------------------------

    def tool(self, name: str, description: str, parameters: dict | None = None, *, permission: str | None = None, replace: bool = False) -> Callable:
        """A tool the model can call. ``@afh.tool("word_count", "Count words", {...json schema...})`` on
        ``async def fn(ctx, input)`` returning a str, a dict (shown as JSON) or a ToolResult.
        ``permission``: ask like edit/shell/read/web/mcp do in the thread's mode. ``replace=True`` takes the
        place of a built-in tool with the same name."""
        if permission is not None and permission not in PERMISSION_ACTIONS:
            raise ValueError(f"permission must be one of {', '.join(PERMISSION_ACTIONS)}")

        def deco(fn: Callable) -> Callable:
            tool = PluginTool(self.id, name, description, parameters or {"type": "object", "properties": {}}, fn, permission, self._host)
            self._host.tools = [r for r in self._host.tools if r.value.spec.name != name] + [Reg(self.id, tool, {"replace": replace})]
            return fn

        return deco

    def wrap_tool(self, name: str) -> Callable:
        """Run your code around a tool (built-in or not): ``async def fn(next, ctx, input)``. Call
        ``await next(ctx, input)`` to run the tool, change its input or result, or return your own result."""

        def deco(fn: Callable) -> Callable:
            self._host.wraps.append(Reg(self.id, fn, {"tool": name}))
            return fn

        return deco

    # ---- commands, agents, providers -------------------------------------------------------------

    def command(self, name: str, description: str = "", *, args: str = "", prompt: str | None = None) -> Callable:
        """A slash command. With ``prompt``: a prompt template ($ARGUMENTS, $1..$9). As a decorator on
        ``async def fn(args, info)``: return text to send to the model, None to send nothing, or
        {"reply": "..."} to show a message in the thread without the model."""
        entry = {"name": name, "description": description, "args": args}
        if prompt is not None:
            self._host.commands.append(Reg(self.id, {**entry, "prompt": prompt}))
            return lambda fn: fn

        def deco(fn: Callable) -> Callable:
            self._host.commands.append(Reg(self.id, {**entry, "handler": fn}))
            return fn

        return deco

    def agent(self, id: str, name: str, system: str, *, description: str = "", readonly: bool = False, color: str | None = None,
              mode: str = "primary", model: dict | None = None) -> None:
        """A mode in the agent picker (``mode="primary"``) or a subagent (``"subagent"``)."""
        from ..agents import READONLY_RULES, AgentConfig

        self._host.agents.append(Reg(self.id, AgentConfig(id, name, description, mode, system, model, list(READONLY_RULES) if readonly else [], False, color, "custom")))

    def provider(self, kind: str, factory: Callable, *, name: str | None = None, base_url: str = "", env: list[str] | None = None,
                 docs: str = "", extra: dict | None = None, models: list[dict] | None = None, replace: bool = False) -> None:
        """A model provider. ``factory(config: ProviderConfig)`` returns an object with ``stream(req)`` (async
        generator of provider events) and ``async list_models()``. With ``name`` it is also listed under
        Settings → Models → Connect a provider. ``replace=True`` takes over one of AFH's own wire protocols
        (openai, anthropic, gemini, responses, antigravity, chatgpt-web) for every provider that uses it."""
        if kind in BUILTIN_KINDS and not replace:
            raise ValueError(f"{kind} is one of AFH's own provider kinds; pick another, or pass replace=True to take it over")
        entry = {"name": name, "kind": kind, "base_url": base_url, "env": env or [], "docs": docs, "extra": extra or {}, "params": [],
                 **({"models": models} if models else {})} if name else None
        self._host.providers.append(Reg(self.id, factory, {"kind": kind, "entry": entry}))

    # ---- hooks and events --------------------------------------------------------------------------

    def hook(self, name: str) -> Callable:
        """Code at a fixed point of every run:

        * ``system_prompt(text, info)`` → the new system prompt (or None)
        * ``request(req, info)`` → the ChatRequest sent to the model (change it in place or return a new one)
        * ``message(text, info)`` → the user's message before it is saved and sent
        * ``tool_before(call, info)`` → {"block": "why"} or {"input": {...}}; ``call`` is {"tool", "input"}
        * ``tool_after(result, call, info)`` → a ToolResult, or text to replace what the model sees
        * ``stop(text, info)`` → text to make the agent keep working instead of finishing
        """
        if name not in HOOKS:
            raise ValueError(f"Unknown hook {name}; use one of {', '.join(HOOKS)}")

        def deco(fn: Callable) -> Callable:
            self._host.hooks[name].append(Reg(self.id, fn))
            return fn

        return deco

    def on(self, pattern: str = "*") -> Callable:
        """Every AFH event whose type matches (``"session.tool.*"``, ``"permission.asked"``, ``"*"``)."""

        def deco(fn: Callable) -> Callable:
            self._host.listeners.append(Reg(self.id, fn, {"pattern": pattern}))
            return fn

        return deco

    def publish(self, type: str, **data: Any) -> None:
        """Send an event to the AFH window (and to other plugins): its type becomes ``plugin.<id>.<type>``."""
        self._host._publish(f"plugin.{self.id}.{type}", **data)

    # ---- HTTP routes -----------------------------------------------------------------------------

    def route(self, path: str, methods: list[str] | tuple[str, ...] = ("GET",)) -> Callable:
        """An API route at ``/api/plugin/<id><path>`` (same sign-in as the rest of the API; ``/x/*`` matches
        below /x). ``async def fn(request)`` gets a Starlette Request and returns a dict/list (JSON), str,
        bytes or a Response."""
        path = "/" + path.strip("/")

        def deco(fn: Callable) -> Callable:
            self._host.routes.append(Reg(self.id, fn, {"path": path, "methods": [m.upper() for m in methods]}))
            return fn

        return deco

    # ---- running things --------------------------------------------------------------------------

    def task(self, coro_or_fn: Any) -> asyncio.Task:
        """Run a coroutine in the background; it is cancelled when the plugin is turned off."""
        coro = coro_or_fn() if callable(coro_or_fn) else coro_or_fn
        if not inspect.isawaitable(coro):
            raise TypeError("afh.task needs a coroutine or an async function")
        p = self._p

        async def guarded() -> None:
            try:
                await coro
            except asyncio.CancelledError:
                raise
            except Exception as err:
                p.fail("task", err)

        t = asyncio.ensure_future(guarded())
        self._host.tasks.append(Reg(self.id, t))
        return t

    def on_unload(self, fn: Callable) -> Callable:
        """Called when the plugin is turned off or reloaded (as well as its module's ``deactivate()``)."""
        self._host.unloads.append(Reg(self.id, fn))
        return fn

    async def ask_model(self, prompt: str, *, system: str = "", model: dict | None = None) -> str:
        """One answer from a model, outside any thread (the default model unless ``model`` names one:
        {"providerID", "id"})."""
        from ..types import ChatMessage, ChatRequest

        e = self.engine
        ref = model or e.settings().get("defaultModel")
        if not ref:
            raise RuntimeError("No default model is set")
        provider = e.providers.get(ref["providerID"])
        if provider is None:
            raise RuntimeError(f"Provider {ref['providerID']} is not connected")
        req = ChatRequest(model=ref["id"], system=system, messages=[ChatMessage("user", prompt)], tools=[], variant=ref.get("variant"))
        out = []
        async for ev in provider.stream(req):
            if ev.get("type") == "text.delta":
                out.append(ev.get("text") or "")
            elif ev.get("type") == "error":
                raise RuntimeError(ev.get("message") or "the model failed")
        return "".join(out)
