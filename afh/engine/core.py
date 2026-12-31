"""The engine facade the API talks to: providers and models, sessions, runs, permissions,
delegation, undo, compaction, MCP and skills. One instance per process."""

from __future__ import annotations

import asyncio
import difflib
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from .. import cloud, net, reports
from .. import store as appstore
from . import agents as agentmod
from . import chatgpt_context as chatctx
from . import checkpoint as checkpointmod
from . import commands as cmdmod
from . import config as provcfg
from . import hooks as hookmod
from . import memory as memmod
from . import permissions as perm
from . import pricing
from . import prompt as promptmod
from . import state as statemod
from . import worktree as wtmod
from .github import GithubAgent
from .install import HarnessTool
from .plugins import HOST as PLUGINS
from .race import Races
from .design import DesignTool
from .design import prompt_section as design_prompt
from .questions import QuestionTool
from .jobs import JobManager, JobsTool
from .runner import Run, to_chat
from .sessions import Store
from .tools.shell import kill_tree, spawn
from .types import BudgetExceeded, ChatMessage, ChatRequest, FileDiff, ModelInfo, Provider, ToolContext, ToolResult, ToolSpec, event, new_id, now_ms

log = logging.getLogger("afh.engine")


def used_tokens(tokens: dict) -> int:
    """Prompt size of a step: uncached input plus what was read from or written to the cache."""
    cache = tokens.get("cache") or {}
    return int(tokens.get("input", 0) or 0) + int(cache.get("read", 0) or 0) + int(cache.get("write", 0) or 0)


KEPT_ELSEWHERE = ("claudeCode", "antigravity")  # what AFH knows of a conversation another program keeps on this computer


def without_kept(metadata: dict | None) -> dict:
    """A thread's metadata without the conversations other programs hold for it: a thread that comes from another
    computer or a file has none here, and tells them what was said instead."""
    meta = dict(metadata or {})
    if meta.get("afh"):
        meta["afh"] = {k: v for k, v in meta["afh"].items() if k not in KEPT_ELSEWHERE}
    return meta


def transcript_of(messages: list[dict], brief: bool = False) -> str:
    """Stored messages as plain text for the summariser, tool calls included (shortened). `brief`
    keeps the conversation but drops tool output, for histories too long to summarise in full."""
    out = []
    for m in messages:
        t = m.get("type")
        if t == "user":
            out.append(f"[user] {m.get('text', '')[:3000] if brief else m.get('text', '')}")
        elif t == "compaction":
            # The last checkpoint, whole: the next one is that checkpoint brought up to date (it used to be cut to
            # its first 4,000 characters, so each fold lost the end of the one before). The user's messages that
            # follow it in the thread are carried separately, word for word (engine/checkpoint.py).
            if m.get("text"):
                out.append(f"[compaction] {checkpointmod.summary_of(m)}")
        elif t in ("system", "synthetic"):
            if m.get("text"):
                out.append(f"[{t}] {m['text'][:1500 if brief else 4000]}")
        elif t == "assistant":
            for p in m.get("content", []):
                if p.get("type") == "text" and p.get("text"):
                    out.append(f"[assistant] {p['text'][:2000] if brief else p['text']}")
                elif p.get("type") == "tool":
                    st = p.get("state") or {}
                    inp = st.get("input")
                    args = json.dumps(inp, ensure_ascii=False)[:160 if brief else 400] if isinstance(inp, dict) else str(inp or "")[:160]
                    if brief:
                        out.append(f"[tool {p.get('name')}] {args}")
                        continue
                    result = "\n".join(c.get("text", "") for c in st.get("content") or [] if c.get("type") == "text")
                    status = st.get("status", "")
                    out.append(f"[tool {p.get('name')} {status}] {args}\n  → {result[:600]}")
    return "\n\n".join(out)


def split_chunks(text: str, size: int) -> list[str]:
    """Cut a transcript into pieces of at most `size` characters, at line breaks where possible."""
    chunks, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind("\n", start + size // 2, end)
            end = cut if cut > start else end
        chunks.append(text[start:end])
        start = end
    return chunks


# A run can be compacted half way through a task, and then this summary is all the model knows of it: without what was
# read and found, and the step it was on, it starts the task over (the same opening, the same files read again).
PART_PROMPT = ("This is part {n} of {total} of a long coding conversation, in order. Summarise this part for the assistant that will continue "
               "the conversation: what the user asked, what was decided and built (files, paths, commands, results), files read and the facts found in them, problems and how they ended. "
               "Keep exact names and numbers; be compact. Write the summary after the ANSWER: marker, all on following lines.")
AHEAD_AT = 0.9  # share of the fold limit at which the checkpoint is started in the background


def compact_ratio(settings: dict) -> float:
    """How full the context window may get before older messages are summarised (Settings → Agent)."""
    try:
        pct = int((settings.get("agent") or {}).get("compactAt") or 80)
    except (TypeError, ValueError):
        pct = 80
    return max(20, min(95, pct)) / 100

SHELL_LIMIT = 600
SHELL_OUTPUT = 30000


class Engine:
    def __init__(self) -> None:
        self.store = Store(appstore.AFH_DIR / "afh.db")
        self.loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
        self._titling: set[str] = set()
        self._background: set = set()  # small jobs started after a run (kept here so they are not collected half way)
        self.pending: dict[str, perm.Request] = {}
        self.runs: dict[str, Run] = {}
        self.peer_watch: dict[str, asyncio.Task] = {}  # tasks sent to the user's other computers, each followed until it ends (peers.py)
        self.providers: dict[str, Provider] = {}
        self.models: dict[str, list[ModelInfo]] = {}
        self.mcp = None
        self.skills: list = []
        self.ready = threading.Event()
        self.error: str | None = None
        self.stashes: dict[str, dict] = {}  # staged undos per session
        self.jobs = JobManager(self.publish)  # background shell commands
        self.jobs.on_end = self.job_ended
        self._job_wakes: dict[str, int] = {}  # thread -> times a finished job woke it since the user last wrote
        self.compact_failed: dict[str, float] = {}  # session -> time of the last failed automatic compaction
        self.pruned: dict[str, set[str]] = {}  # session -> calls whose old output is sent shortened (runner.prune_history)
        self.outside: dict[str, dict] = {}  # session -> hosts that only outside content brought in (engine/outside.py)
        self.shelf: dict[str, set[str]] = {}  # session -> connected-app tools it has taken off the shelf (toolshelf.py)
        self._ahead: dict[str, dict] = {}  # session -> {"upto": last message it covers, "task"}: a checkpoint being written ahead of time
        self.overhead: dict[str, int] = {}  # ChatGPT (chat) threads: tokens of the system prompt + tool guide each request carries
        self.github = GithubAgent(self)  # /afh on issues and pull requests
        self.races = Races(self)  # one task for several models, each in its own worktree

    # ---- lifecycle ---------------------------------------------------------------------

    owner = threading.Event()  # set once this backend is the one doing the background work

    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        reports.install_logging()  # errors AFH logs with a stack become reports (only if the user turned them on)
        try:
            from .providers import catalog

            reports.learn_provider_ids(e.get("id") if isinstance(e, dict) else getattr(e, "id", "") for e in catalog.entries())
        except Exception:
            pass
        try:
            self.regroup_models()
            self.reload_providers()
            self._refresh_old_chatgpt_lists()
            try:
                from . import ccimport

                ccimport.show_folders_once(self)
                ccimport.finished_once(self)
            except Exception:
                log.exception("claude code folders")
            await self.start_mcp()
            self.error = None
        except Exception as err:
            log.exception("engine start")
            self.error = str(err)
        try:
            await PLUGINS.start(self)  # after MCP: a plugin's MCP servers join the running manager
        except Exception:
            log.exception("plugins start")
        if getattr(self, "_tidy", None) is None:
            self._tidy = self.loop.create_task(net.keep_tidy())  # freed memory goes back to the system (Linux; afh/net.py)
        self.ready.set()
        self.publish(event("afh.ready"))
        asyncio.ensure_future(self._refresh_catalog())
        if os.environ.get("AFH_CLI_BACKEND") == "1":
            return  # a private backend for one afh command: schedules and interrupted runs stay the app's job
        if os.environ.get("AFH_NO_REPORTS") != "1":
            self._reports = asyncio.ensure_future(reports.sender())
        asyncio.ensure_future(self.background_work())

    async def background_work(self) -> None:
        """Interrupted runs, schedules and the GitHub agent, in one backend at a time: the desktop app and
        the terminal app can both be open, and whichever is left takes over when the other closes."""
        while not appstore.claim_engine():
            await asyncio.sleep(30)
        self.owner.set()
        asyncio.ensure_future(self.resume_interrupted())
        from .schedules import Scheduler

        self.scheduler = Scheduler(self._start_scheduled, lambda ev: self.publish(event(ev["type"], None, **ev["data"])))
        self.scheduler.start()
        from . import channels, triggers

        triggers.WATCH.start(self)  # what wakes the personal agent when something happens
        channels.start(self)  # where it reaches the user outside AFH (Telegram)
        from . import companion

        companion.start(self)  # its health, and letting go of what it learned and never had confirmed
        from . import initiative

        initiative.start(self)  # a yes nobody gave in a thread here reaches Rafiq, wherever he lives
        try:
            from . import peers as peersmod

            peersmod.resume(self)  # the tasks sent to other computers before a restart are followed again (lost since 1.42.7)
        except Exception:  # noqa: BLE001
            log.exception("resume sent tasks")
        from . import desk

        desk.start(self)  # a Rafiq down an SSH line gives this computer work by being asked for it
        self.github.start()

    async def _start_scheduled(self, job: dict) -> str:
        """One run of a scheduled job: a new thread in the job's folder, with the job's prompt. A routine of the personal
        agent goes into the agent's own conversation instead (peers.py)."""
        if job.get("target") == "agent":
            from . import peers

            return await peers.run_routine(self, job)
        ref = job.get("model")
        if isinstance(ref, str) and "/" in ref:
            pid, _, mid = ref.partition("/")
            ref = {"providerID": pid, "id": mid}
        when = time.strftime("%b %d %H:%M")
        s = self.create_session(job["directory"], title=f"{job['name']} · {when}", agent=job.get("agent"), model=ref or None, mode=job.get("mode") or "full")
        self._patch_afh(s["id"], scheduled={"id": job["id"], "name": job["name"]})
        await self.prompt(s["id"], job["prompt"])
        return s["id"]

    async def _refresh_catalog(self) -> None:
        """Model facts (context, efforts, inputs, prices) from models.dev, once a day, in the background."""
        from . import modelsdev

        if await modelsdev.refresh():
            self.reload_providers()
            self.publish(event("model.updated"))

    async def resume_interrupted(self) -> list[str]:
        """After AFH quits mid-run (an update, a crash, closing the window), pick those threads up again:
        close the cut-off step, tell the model what happened, and continue. Settings: agent.resumeOnRestart."""
        from .runner import close_interrupted

        resumed: list[str] = []
        try:  # Claude Code runs that went on while AFH was closed: shown again and talked to (engine/claudecode.py)
            from . import claudecode

            back = claudecode.reattach_all(self)
            if back:
                log.info("came back to %d Claude Code run(s)", len(back))
            if claudecode.stand_rafiq(self):  # his Claude Code open again, in the Claude app too
                log.info("rafiq's claude code stands")
        except Exception as err:
            log.warning("claude code runs after restart: %s", err)
        try:  # the same for Antigravity, which went on in its own service (engine/agapp.py)
            from . import agapp

            back = agapp.reattach_all(self)
            if back:
                log.info("came back to %d Antigravity run(s)", len(back))
        except Exception as err:
            log.warning("antigravity runs after restart: %s", err)
        try:
            settings = self.settings()
            resume = (settings.get("agent") or {}).get("resumeOnRestart", True)
            for sid in self.store.unfinished_sessions(now_ms() - 12 * 3600 * 1000):
                if sid in self.runs:
                    continue
                msgs = self.store.list_messages(sid)
                if not msgs:
                    continue
                last = msgs[-1]
                cut = close_interrupted(last)
                if cut:
                    self.store.save_message(sid, last)
                pending = cut or last.get("type") in ("user", "synthetic") or (last.get("type") == "assistant" and last.get("finish") == "tool-calls")
                for child in self.store.list_sessions(parent_id=sid, limit=200):  # delegations die with their lead; it can re-delegate
                    ms = self.store.list_messages(child["id"])
                    if ms and close_interrupted(ms[-1]):
                        self.store.save_message(child["id"], ms[-1])
                    self.store.touch(child["id"], idle=True)
                session = self.store.get_session(sid)
                imported = ((session or {}).get("metadata") or {}).get("afh", {}).get("importedFrom")
                if imported and (last.get("time") or {}).get("created", 0) < ((session or {}).get("time") or {}).get("created", 0):
                    pending = False  # an import that was never run here: its history ends where the other app stopped
                if not pending or not resume or not session:
                    self.store.touch(sid, idle=True)
                    continue
                note = {"id": new_id("msg"), "type": "synthetic", "time": {"created": now_ms()},
                        "metadata": {"notice": "resume", "label": "AFH restarted — picking up where it left off"},
                        "text": ("AFH was closed or restarted while you were working (for example to install an update), so your last step was cut off. "
                                 "Continue the task from where you left off: check the to-do list and the files for what is already done, redo any "
                                 "interrupted tool call that is still needed, and keep going.")}
                self.store.add_message(sid, note)
                self.publish(event("session.notice", sid, kind="resume", label=note["metadata"]["label"], message=note))
                self.start_run(session)
                resumed.append(sid)
        except Exception as err:  # never block startup
            log.warning("resume after restart: %s", err)
        if resumed:
            log.info("resumed %d interrupted thread(s)", len(resumed))
        return resumed

    async def restart(self) -> None:
        """Re-read providers, agents and MCP servers. Nothing to kill: it's all in-process."""
        self.publish(event("afh.restarting"))
        self.ready.clear()
        try:
            self.reload_providers()
            await self.start_mcp()
        finally:
            self.ready.set()
            self.publish(event("afh.ready"))
            self.publish(event("model.updated"))
            self.publish(event("agent.updated"))

    async def stop(self) -> None:
        try:
            await PLUGINS.stop()
        except Exception:
            log.exception("plugins stop")
        if getattr(self, "scheduler", None):
            self.scheduler.stop()
        from . import channels, triggers

        triggers.WATCH.stop()
        channels.stop()
        from . import desk

        desk.stop()
        from . import line

        line.close_all()  # the SSH lines to Rafiq on a server
        tidy = getattr(self, "_tidy", None)
        if tidy is not None:
            tidy.cancel()
            self._tidy = None
        task = getattr(self, "_companion", None)
        if task is not None:
            task.cancel()
            self._companion = None
        self.github.stop()
        from .tools.browser import MANAGER as browser
        from .tools.chrome import CHROME

        await browser.shutdown()
        await CHROME.shutdown()  # disconnects only: the user's browser and its tabs stay as they are
        for run in list(self.runs.values()):
            if getattr(run, "detach", None) and run.detach():
                continue  # Claude Code goes on with its keeper; AFH shows it again on the next start
            run.abort.set()  # not stop(): a thread cut off by closing AFH is resumed on the next start
        try:  # AFH's own Antigravity service stops with AFH unless it is still working on a thread
            from . import agapp

            if not any(isinstance(r, agapp.AntigravityRun) and r.detached for r in self.runs.values()) and not self._antigravity_detached():
                agapp.stop_service()
        except Exception as err:
            log.info("antigravity service: %s", err)
        await self.jobs.stop_all()
        if self.mcp:
            try:
                await self.mcp.stop()
            except Exception:
                pass

    def settings(self) -> dict:
        return appstore.load_settings()

    # ---- events ------------------------------------------------------------------------

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=10_000)
        self._subscribers.append((asyncio.get_running_loop(), q))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers = [s for s in self._subscribers if s[1] is not q]

    def publish(self, ev: dict) -> None:
        """Thread-safe: each subscriber's queue is fed on the loop that created it."""
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        reports.crumb(ev)  # event names only, for the steps that led to an error report
        if running and ev.get("type") == "permission.asked":  # the phone and the sidebar name the thread that is waiting
            self._title_soon((ev.get("data") or {}).get("sessionID") or "")

        def put(q: asyncio.Queue) -> None:
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                pass

        for loop, q in list(self._subscribers):
            if loop is running:
                put(q)
            elif not loop.is_closed():
                loop.call_soon_threadsafe(put, q)
        if PLUGINS.listeners:  # plugins hear every event, on the engine's loop
            if running is not None and running is self.loop:
                PLUGINS.on_event(ev)
            elif self.loop is not None and not self.loop.is_closed():
                self.loop.call_soon_threadsafe(PLUGINS.on_event, ev)

    # ---- providers & models -------------------------------------------------------------

    def reload_providers(self) -> None:
        from .providers.catalog import make_provider

        # Build both maps fresh: a provider that was removed or turned off must lose its models
        # at once, not keep them in the picker until AFH restarts.
        providers: dict = {}
        models: dict[str, list[ModelInfo]] = {}
        for cfg in provcfg.provider_configs():
            try:
                providers[cfg.id] = make_provider(cfg)
                models[cfg.id] = list(cfg.models)
            except Exception as err:
                log.warning("provider %s skipped: %s", cfg.id, err)
        self.providers, self.models = providers, models

    def regroup_models(self) -> None:
        """Models that Google lists once per effort are one model with an effort choice. A list stored by an
        older AFH is regrouped here, and the threads and the default that pointed at one of the old entries
        follow it with the same effort."""
        from .providers.antigravity import regroup_stored, regrouped

        for pid, entry in list((provcfg.load().get("providers") or {}).items()):
            if entry.get("kind") != "antigravity" and pid != "antigravity":
                continue
            try:
                patch = regroup_stored(entry)
                if not patch:
                    continue
                provcfg.upsert(pid, patch)
                extra = patch["extra"]

                def moved(ref):
                    hit = regrouped(extra, str(ref.get("id") or "")) if isinstance(ref, dict) and ref.get("providerID") == pid else None
                    return {**ref, "id": hit[0], "variant": hit[1]} if hit else None

                for row in self.store.db.execute("SELECT id, model, updated FROM session WHERE model IS NOT NULL"):
                    new = moved(json.loads(row["model"]))
                    if new:
                        self.store.update_session(row["id"], model=new, updated=row["updated"])
                new = moved(self.settings().get("defaultModel"))
                if new:
                    appstore.save_settings({"defaultModel": new})
            except Exception as err:
                log.warning("models of %s not regrouped: %s", pid, err)

    def _refresh_old_chatgpt_lists(self) -> None:
        """ChatGPT (chat) lists are fetched again in the background at every start: what a plan offers changes
        (a Go account replaced by Plus, models added or retired), and a list saved by an older AFH is replaced."""
        for pid, p in self.providers.items():
            if getattr(p.config, "kind", "") in ("chatgpt-web", "claude-code", "antigravity-app") and p.config.fetch_models:
                async def again(pid=pid):
                    try:
                        await self.refresh_models(pid)
                    except Exception as err:
                        log.info("models for %s not fetched again: %s", pid, err)

                self.loop.create_task(again())

    def use_account(self, pid: str):
        """Rebuild one provider for the account now in use (engine/accounts.py switched it)."""
        from .providers.catalog import make_provider

        cfg = provcfg.provider_config(pid)
        if cfg is None:
            return self.providers.get(pid)
        try:
            self.providers[pid] = make_provider(cfg)
        except Exception as err:
            log.warning("provider %s not rebuilt: %s", pid, err)
        return self.providers.get(pid)

    async def refresh_models(self, pid: str | None = None) -> None:
        for p_id, provider in self.providers.items():
            if pid and p_id != pid:
                continue
            if not provider.config.fetch_models:
                continue
            try:
                fetched = await provider.list_models()
            except Exception as err:
                log.info("models for %s not fetched: %s", p_id, err)
                continue
            provcfg.upsert(p_id, {"fetched": [m.to_dict() for m in fetched]})
        self.reload_providers()
        self.publish(event("model.updated"))

    def dictation_only(self, pid: str) -> bool:
        """"ChatGPT (chat)" kept only as the ears of the mic button (Settings → Agent → Voice): its models are offered nowhere."""
        c = getattr(self.providers.get(pid), "config", None)
        return c is not None and c.kind == "chatgpt-web" and bool((self.settings().get("voice") or {}).get("chatgptOnly"))

    def list_models(self, include_hidden: bool = False) -> list[dict]:
        out = []
        for pid, models in self.models.items():
            if models and self.dictation_only(pid):
                continue
            for m in models:
                if m.hidden and not include_hidden:
                    continue
                out.append({**m.to_dict(), "providerID": pid, "enabled": not m.hidden})
        return out

    def default_model(self) -> dict | None:
        s = self.settings()
        ref = s.get("defaultModel")
        if ref and self.model_available(ref):
            return {"id": ref["id"], "providerID": ref["providerID"]}
        for m in self.list_models():
            return {"id": m["id"], "providerID": m["providerID"]}
        return None

    def model_available(self, ref: dict | None) -> bool:
        """The provider is set up and the model is in its picker (not hidden, not dropped from its list).
        A provider that lists no models at all gets the benefit of the doubt."""
        if not ref or ref.get("providerID") not in self.providers or self.dictation_only(ref["providerID"]):
            return False
        models = self.models.get(ref["providerID"]) or []
        if not models:
            return True
        m = next((m for m in models if m.id == ref.get("id")), None)
        return m is not None and not m.hidden

    def find_model(self, ref: dict | None) -> ModelInfo | None:
        if not ref:
            return None
        for m in self.models.get(ref.get("providerID", ""), []):
            if m.id == ref.get("id"):
                return m
        return None

    def resolve_model(self, ref: dict | None) -> tuple[Provider, ModelInfo]:
        ref = ref or self.default_model()
        if not ref:
            raise RuntimeError("No model is configured. Add a provider in Settings → Models & accounts.")
        provider = self.providers.get(ref.get("providerID", ""))
        model = self.find_model(ref)
        if provider is None:
            raise RuntimeError(f"Provider '{ref.get('providerID')}' is not configured (Settings → Models & accounts).")
        if model is None:  # unknown id: still try it, the provider decides
            model = ModelInfo(id=ref["id"], name=ref["id"])
        return provider, model

    # ---- agents, prompts, tools ------------------------------------------------------------

    def agent_for(self, session: dict) -> agentmod.AgentConfig:
        return agentmod.get_agent(session.get("agent"), self.settings())

    def model_ref_for(self, session: dict, agent: agentmod.AgentConfig) -> dict:
        ref = session.get("model") or agent.model or self.default_model()
        if ref and not self.model_available(ref):
            # A model that used to be listed once per effort and is one model now: same model, same effort.
            from .providers.antigravity import regrouped

            p = self.providers.get(ref.get("providerID"))
            moved = regrouped(getattr(getattr(p, "config", None), "extra", None) or {}, str(ref.get("id") or ""))
            if not moved and getattr(getattr(p, "config", None), "kind", "") == "chatgpt-web":
                # ChatGPT (chat) lists one model per version now, and no work-mode names (see chatgpt_web.regrouped)
                from .providers.chatgpt_web import regrouped as chat_regrouped

                listed = [m.id for m in self.models.get(ref["providerID"], []) if not m.hidden]
                moved = chat_regrouped(str(ref.get("id") or ""), listed)
            if moved and self.model_available({**ref, "id": moved[0]}):
                ref = {**ref, "id": moved[0], "variant": moved[1]}
                if session.get("model") and session["model"].get("id") != ref["id"] and session.get("id"):
                    session["model"] = ref
                    self.store.update_session(session["id"], model=ref, updated=(session.get("time") or {}).get("updated"))
        if ref and not self.model_available(ref):
            # A removed provider, or a model that was hidden or dropped from its list: the same model
            # through another provider, else the agent's model, else the default.
            from ..transfer import usable_model

            wanted = ref
            ref = (usable_model(self, ref) if ref.get("providerID") not in self.providers else None) \
                or (agent.model if self.model_available(agent.model) else None) or self.default_model()
            if ref:
                log.info("model %s/%s is not available; using %s/%s", wanted.get("providerID"), wanted.get("id"), ref["providerID"], ref["id"])
                m = self.find_model(ref)
                if ref.get("variant") and m and ref["variant"] not in (m.variants or []):
                    ref = {k: v for k, v in ref.items() if k != "variant"}  # that effort level belonged to the old model
        if not ref:
            raise RuntimeError("No model is configured. Add a provider in Settings → Models & accounts.")
        return {"id": ref["id"], "providerID": ref["providerID"], **({"variant": ref["variant"]} if ref.get("variant") else {})}

    def system_prompt_for(self, session: dict, agent: agentmod.AgentConfig) -> str:
        from .skills import catalog_text

        directory = session["location"]["directory"]
        skills = self.skills_for(directory) if self.model_picks_skills() else []
        names = []
        try:
            names = [t.spec.name for t in self.tools_for(session, agent)]
        except Exception as err:
            log.info("tools for prompt: %s", err)
        extra = promptmod.harness_guide(names, agentmod.all_agents(self.settings()), agent)
        goal_text = statemod.goal_prompt(self.goal(session["id"]))
        if goal_text:
            extra += "\n\n" + goal_text
        mem_project = session.get("project") or directory
        if self._afh(session["id"]).get("origin") != "agent":  # Rafiq's own chat reads its memory in its own words (companion.memory_prompt)
            from . import lessons

            extra += "\n\n" + memmod.prompt_section(mem_project, self.memory_without_secrets(mem_project))
            from . import vault as vaultmod

            held = vaultmod.project_lines(mem_project)
            if held:
                extra += "\n\n" + held
            extra += "\n\n" + lessons.prompt_section(mem_project)  # the book of mistakes belongs to projects
        if self._afh(session["id"]).get("origin") == "agent":  # the user's personal agent: one conversation, a character (peers.py)
            from . import peers

            extra += "\n\n" + peers.persona(self)
        elif self._afh(session["id"]).get("origin") == "peer":  # opened by Rafiq or another of the user's computers: who manages it
            from . import peers

            if managed := peers.managed_prompt(self, session["id"]):
                extra += "\n\n" + managed
        design_text = design_prompt(mem_project)
        if design_text:
            extra += "\n\n" + design_text
        wt =self._afh(session["id"]).get("worktree")
        if wt:
            extra = (extra + "\n\n" if extra else "") + (
                f"# Worktree\n\nThis thread works in its own git worktree (a separate copy of the repository) on branch `{wt['branch']}`, "
                f"made from `{wt.get('base')}`. Edit files only here: {directory}. The user merges the branch back from the app; "
                "commit your work with git when a piece is done.")
        return promptmod.build(agent_system=agent.system, directory=directory, skills_text=catalog_text(skills) if skills else "",
                               mcp_instructions=self.mcp.instructions() if self.mcp else "", settings=self.settings(), extra=extra)

    def model_picks_skills(self) -> bool:
        """False (the default): a skill reaches the model only when the user runs it with /name or @name,
        so a hundred installed skills cost nothing until one is used."""
        return bool((self.settings().get("skills") or {}).get("modelPicks", False))

    def skills_for(self, directory: str) -> list:
        from .skills import discover

        try:
            return discover(directory, appstore.AFH_DIR)
        except Exception as err:
            log.warning("skills: %s", err)
            return []

    def tools_for(self, session: dict, agent: agentmod.AgentConfig) -> list:
        from .skills import SkillTool
        from .tools.registry import builtin_tools

        tools = list(builtin_tools(self.settings()))
        tools += [JobsTool(), statemod.TodoTool(self), HarnessTool(self), memmod.MemoryTool(self)]
        if agent.kind not in ("delegate", "role"):  # goals belong to the thread the user talks to
            # Reading other threads is for threads the user writes in: a delegate's "user" is another
            # model, and a GitHub thread's is whoever wrote the issue.
            origin = (session.get("metadata") or {}).get("afh", {}).get("origin")
            if origin not in ("github", "peer"):  # ... and a task from another computer is written by the model there
                from .threads import ThreadsTool

                tools.append(ThreadsTool(self))
            if origin == "agent" or (origin != "peer" and (cloud.load().get("computer") or {}).get("token")):
                # The user's other computers, their always-on agent among them. Only for a computer that is on an AFH
                # account, so no model is offered a tool that can only fail; a task that came from a computer does
                # not send tasks on, so two of them cannot hand one back and forth. Rafiq itself always has it: its
                # desk is the user's computers that reach it down their own line, with no account at all (desk.py).
                from .peers import AgentTool

                tools.append(AgentTool(self))
            if origin == "agent":  # the personal agent keeps its own timetable (reminders, jobs that come back) and its own face
                from .peers import IdentityTool, MeTool, RoutineTool
                from .triggers import TriggerTool

                from .manage import AfhTool
                from .people import PeopleTool
                from .vault import VaultTool

                tools.append(RoutineTool(self))
                tools.append(TriggerTool(self))
                tools.append(IdentityTool(self))
                tools.append(VaultTool(self))  # what the user hands it in the chat goes into its vault, and out of the conversation
                tools.append(AfhTool(self))  # AFH itself is its to run: settings, providers, sign-ins, here and on the user's computers
                tools.append(MeTool(self))  # and what is its own rather than AFH's: one place that shows it all (peers.me_view)
                tools.append(PeopleTool(self))  # other people's agents the user connected it with (people.py)
                from .initiative import InitiativeTool

                tools.append(InitiativeTool(self))  # what he watches, tomorrow's plan, and calling the user (initiative.py)
                from .sentfiles import SendFileTool

                tools.append(SendFileTool())  # a song, a video, a report: into the user's chat on every device (sentfiles.py)
            if origin != "agent":  # every thread keeps secrets in the vault and uses them by reference (Rafiq's is added above)
                from .vault import VaultTool

                tools.append(VaultTool(self))
            tools.append(statemod.GoalTool(self))
            tools.append(QuestionTool())  # delegates report to their lead instead of asking the user
            tools.append(DesignTool())
        skills = self.skills_for(session["location"]["directory"]) if self.model_picks_skills() else []
        if skills:
            tools.append(SkillTool(skills))
        if self.mcp:
            from . import toolshelf

            # many connected apps: only the tools this thread has used stay in the request, the rest are found by `tools`
            tools.extend(toolshelf.arrange(self, session, self.mcp.tools()))
        # Delegate mode: the leader hands work to the models on the Delegation tab. Every other mode the user
        # talks to: subagents on the thread's own model (Explorer, Coder, Reviewer...). Subagents and delegates
        # never start more of their own.
        if agent.kind == "leader":
            if agentmod.delegate_ids(self.settings()):
                tools.append(SubagentTool(self, leader=True))
        elif agent.kind in ("builtin", "custom") and agentmod.subagent_ids(self.settings()):
            tools.append(SubagentTool(self, leader=False))
        return PLUGINS.apply_tools(tools)  # plugin tools, and built-ins a plugin replaces or wraps

    def is_read_only(self, session: dict, agent: agentmod.AgentConfig) -> bool:
        # Read-only = no edits AND no commands (Plan, Read only, Explorer). An agent that only may not edit
        # (Reviewer, Red Team) still runs tests and probes; its edits are refused by the gate's edit rule.
        rules = [*session.get("permissions", []), *agent.permissions]
        return perm.decide(rules, "edit", ["*"]) == "deny" and perm.decide(rules, "shell", ["*"]) == "deny"

    def gate_for(self, session: dict, agent: agentmod.AgentConfig) -> perm.Gate:
        rules = [*session.get("permissions", []), *agent.permissions]
        if agent.kind == "leader":
            allowed = agentmod.delegate_ids(self.settings())
            rules += [{"action": "subagent", "resource": "*", "effect": "deny"}] + [{"action": "subagent", "resource": d, "effect": "allow"} for d in allowed]
        rafiq = self._afh(session["id"]).get("origin") == "agent"
        if rafiq:  # the user's personal agent: their rules for it (allow / ask / never) go last, so they win
            from . import companion

            rules += companion.gate_rules()

        def changed(new_rules: list[dict]) -> None:
            session["permissions"] = [r for r in new_rules if r not in agent.permissions]
            self.store.update_session(session["id"], permissions=session["permissions"])
            self.publish(event("session.permissions", session["id"], permissions=session["permissions"]))

        gate = perm.Gate(session["id"], rules, self.publish, self.pending, changed)
        if rafiq:
            from . import companion

            gate.why_denied = companion.denied_text
        return gate

    def snapshots_for(self, sid: str, mid: str):
        store = self.store

        class _Snap:
            def record(self, path: str) -> None:
                store.record_snapshot(sid, mid, str(Path(path)))

            def record_before(self, path: str, existed: bool, content: bytes | None) -> None:
                """A file a command changed, as it was before the command (shadow.changed)."""
                store.record_snapshot(sid, mid, str(Path(path)), (existed, content))

        return _Snap()

    # ---- MCP -------------------------------------------------------------------------------

    async def start_mcp(self) -> None:
        from .mcp import McpManager

        if self.mcp:
            try:
                await self.mcp.stop()
            except Exception:
                pass
        self.mcp = McpManager()
        servers = (self.settings().get("mcp") or {}).get("servers", [])
        taken = {s.get("name") for s in servers if isinstance(s, dict)}
        servers = [*servers, *(s for s in PLUGINS.mcp_servers() if s["name"] not in taken)]
        from . import connectors

        connectors.ENGINE = self
        taken = {s.get("name") for s in servers if isinstance(s, dict)}
        servers = [*servers, *(s for s in connectors.mcp_servers() if s["name"] not in taken)]
        try:
            await self.mcp.start([s for s in servers if isinstance(s, dict)])
        except Exception as err:
            log.warning("mcp: %s", err)
        self.publish(event("mcp.status.changed"))

    # ---- sessions ----------------------------------------------------------------------------

    def create_session(self, directory: str, *, title: str | None = None, agent: str | None = None, model: dict | None = None, mode: str | None = None,
                       parent_id: str | None = None, permissions: list | None = None, project: str | None = None, worktree: dict | None = None,
                       origin: str | None = None) -> dict:
        mode = mode or self.settings().get("defaultMode", "ask")
        afh: dict[str, Any] = {"mode": mode}
        if origin:  # who writes this thread's prompts when it is not the user ("github")
            afh["origin"] = origin
        if worktree:
            afh["worktree"] = worktree
            directory = worktree["directory"]
        s = self.store.create_session(directory, title=title, agent=agent or self.settings().get("defaultAgent", "build"), model=model,
                                      permissions=permissions if permissions is not None else perm.rules_for_mode(mode), metadata={"afh": afh}, parent_id=parent_id,
                                      project=project)
        self.publish(event("session.created", s["id"], parentID=parent_id, title=title, agent=s["agent"], model=s["model"], location=s["location"]))
        return s

    async def create_worktree_session(self, directory: str, name: str | None = None, **kw: Any) -> dict:
        """A thread in its own git worktree: same repository, its own branch (named after `name`) and folder."""
        project = kw.pop("project", None) or directory
        wt = await wtmod.create(directory, name or kw.get("title") or "thread")
        return self.create_session(wt["directory"], project=project, worktree=wt, **kw)

    def update_session(self, sid: str, **fields: Any) -> dict:
        if "mode" in fields:
            mode = fields.pop("mode")
            fields["permissions"] = perm.rules_for_mode(mode)
            with self.store.lock:
                s = self.store.get_session(sid) or {}
                fields["metadata"] = {**s.get("metadata", {}), "afh": {**s.get("metadata", {}).get("afh", {}), "mode": mode}}
                s = self.store.update_session(sid, **fields)
            self._mode_changed(sid, s)
        else:
            s = self.store.update_session(sid, **fields)
        if "title" in fields:
            self.publish(event("session.renamed", sid, title=fields["title"]))
        if "archived" in fields:
            self.publish(event("session.archived" if fields["archived"] else "session.unarchived", sid))
        return s

    def _mode_changed(self, sid: str, s: dict) -> None:
        """A thread's mode changed while it works. The run kept the rules it started with, so the change only counted
        from the next message, and a card already on the screen went on waiting for an answer the user had just given
        by changing the mode. Now the run takes the new rules at once, and a waiting card they allow is answered."""
        run = self.runs.get(sid)
        gate = getattr(run, "gate", None)
        if gate is None:
            return
        run.session["permissions"] = s.get("permissions", [])
        run.session["metadata"] = s.get("metadata", {})
        gate.rules = self.gate_for(run.session, self.agent_for(run.session)).rules
        for req in list(self.pending.values()):
            if req.session_id != sid or not req.resources or req.future.done():
                continue  # a question (no resources) is not a permission: the user still answers it
            if perm.decide(gate.rules, req.action, req.resources) == "allow" and (gate.bypass or not (req.metadata or {}).get("outside")):
                req.reply("once", None)

    def delete_session(self, sid: str) -> dict:
        """Delete a thread (and its delegations). Its background jobs stop; a worktree with no
        unsaved or unmerged work is removed, one with work in it is kept and reported."""
        out: dict[str, Any] = {"ok": True}
        sessions = [sid] + [c["id"] for c in self.store.list_sessions(parent_id=sid, limit=1000)]
        worktrees = []
        for s_id in sessions:
            run = self.runs.get(s_id)
            if run:
                run.stop()
            self.on_loop(self.jobs.stop_session(s_id, forget=True))
            wt = self._afh(s_id).get("worktree")
            if wt:
                worktrees.append(wt)
        self.store.delete_session(sid)
        self.publish(event("session.deleted", sid))
        if worktrees:
            fut = self.on_loop(self._cleanup_worktrees(worktrees))
            if fut is not None and not isinstance(fut, asyncio.Task):
                try:
                    out["worktrees"] = fut.result(60)
                except Exception as err:
                    out["worktrees"] = [{"path": w["path"], "kept": True, "error": str(err)} for w in worktrees]
        return out

    def on_loop(self, coro):
        """Schedule a coroutine on the engine's loop from any thread. From another thread it
        returns a concurrent Future (wait on it with .result()); on the loop, a Task."""
        if self.loop is None or self.loop.is_closed():
            coro.close()
            return None
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            return asyncio.ensure_future(coro)
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    async def _cleanup_worktrees(self, worktrees: list[dict]) -> list[dict]:
        report = []
        for wt in worktrees:
            try:
                st = await wtmod.status(wt)
                if st["exists"] and (st["dirty"] or (st["ahead"] and not st["merged"])):
                    report.append({"path": wt["path"], "branch": wt["branch"], "kept": True, "dirty": len(st["dirty"]), "ahead": st["ahead"]})
                    continue
                await wtmod.remove(wt)
                report.append({"path": wt["path"], "branch": wt["branch"], "kept": False})
            except Exception as err:
                report.append({"path": wt["path"], "branch": wt.get("branch"), "kept": True, "error": str(err)})
        return report

    def fork_session(self, sid: str, before: str | None = None) -> dict:
        src = self.store.get_session(sid)
        if not src:
            raise KeyError(sid)
        msgs = self.store.list_messages(sid)
        if before:
            seq = self.store.message_seq(sid, before)
            msgs = [m for m in msgs if (self.store.message_seq(sid, m["id"]) or 0) < (seq or 10**9)]
        meta = json.loads(json.dumps(src.get("metadata") or {}))
        afh = meta.get("afh") or {}
        kept_by = {k: afh.pop(k, None) for k in KEPT_ELSEWHERE}
        if afh.get("origin") == "agent":
            afh.pop("origin")  # a copy of Rafiq's conversation is a thread of its own, not a second Rafiq
        new = self.store.create_session(src["location"]["directory"], title=(src.get("title") or "Thread") + " (fork)", agent=src.get("agent"), model=src.get("model"),
                                        permissions=src.get("permissions"), metadata=meta)
        self.store.touch(new["id"], idle=True)  # a copy, not a run that was cut off
        for m in msgs:
            copy_ = json.loads(json.dumps(m))
            copy_["id"] = new_id("msg")
            self.store.add_message(new["id"], copy_)
        if (kept_by.get("claudeCode") or {}).get("session"):
            from . import claudecode

            # a copy of Claude Code's own conversation too, up to the same point: two threads never write in one
            self._patch_afh(new["id"], claudeCode=claudecode.cut_back(kept_by["claudeCode"], self.store.list_messages(new["id"])))
        self.publish(event("session.created", new["id"], title=new["title"]))
        return self.store.get_session(new["id"])

    # ---- prompting ------------------------------------------------------------------------------

    async def prompt(self, sid: str, text: str, files: list[dict] | None = None, *, agent: str | None = None, model: dict | None = None) -> dict:
        session = self.store.get_session(sid)
        if not session:
            raise KeyError(sid)
        if self.stashes.pop(sid, None) is not None:  # sending after an undo keeps the undo
            self.publish(event("session.revert.committed", sid))
        self._job_wakes.pop(sid, None)  # the user is here again: finished jobs may wake the thread afresh
        from .tools.browser import PANEL

        PANEL.paused.discard(sid)  # a new message hands the browser tab you took over back to the agent
        fields: dict[str, Any] = {}
        if agent and agent != session.get("agent"):
            fields["agent"] = agent
        if model:
            fields["model"] = model
        if fields:
            session = self.store.update_session(sid, **fields)
        from .skills import discover, mentioned, supporting_files, to_model_output

        command = None
        loaded: list = []  # skills run with /name: their instructions go in right after the message
        parsed = cmdmod.parse(text) if text.lstrip().startswith("/") else None
        if parsed:
            name, args = parsed
            if name == "goal":
                if not args:
                    raise ValueError("Write the goal after /goal, e.g. /goal all tests pass and the login page works")
                self.set_goal(sid, args, autopilot=self.settings().get("goals", {}).get("autopilot", True))
                text, command = f"Work toward the goal of this thread:\n\n{args}", {"name": "goal", "args": args}
            elif name == "compact":
                if self.on_antigravity_app(session):
                    raise ValueError("Antigravity keeps this conversation and shortens it itself when it needs to")
                if not self.on_claude_code(session):
                    await self.compact_now(sid)
                    return {"command": "compact"}
                command = {"name": "compact", "args": args, "source": "claude-code"}  # it compacts its own session: sent as typed
            else:
                found = next((c for c in self.commands(session["location"]["directory"]) if c["name"] == name), None)
                if found and found.get("prompt"):
                    text, command = cmdmod.expand(found["prompt"], args), {"name": name, "args": args, "source": found.get("source")}
                elif found and found.get("source") == "skill":
                    sk = next((x for x in discover(session["location"]["directory"], appstore.AFH_DIR) if x.id == found["skill"]), None)
                    if sk:
                        loaded.append(sk)
                        text = args or f"Use the {sk.name} skill."
                        command = {"name": name, "args": args, "source": "skill"}
                elif found and found.get("source") == "mcp":
                    if not args:
                        raise ValueError(f"Write what to do after /{name}, e.g. /{name} list what you can do")
                    tools = self.mcp.tool_names(found["server"]) if self.mcp else []
                    shown = ", ".join(tools[:15]) + (f" and {len(tools) - 15} more" if len(tools) > 15 else "")
                    text = f"{args}\n\nUse the tools of the MCP server \"{found['server']}\" for this ({shown})."
                    command = {"name": name, "args": args, "source": "mcp"}
                elif found and found.get("source") == "plugin" and found.get("handler"):
                    reg = PLUGINS.find_command(name)
                    out = await PLUGINS.call(type(reg)(reg.plugin, reg.value["handler"]), f"command /{name}", args,
                                             {"session": session, "directory": session["location"]["directory"], "engine": self}, timeout=None) if reg else None
                    if isinstance(out, dict) and out.get("reply"):
                        reply = {"id": new_id("msg"), "type": "synthetic", "text": "",
                                 "metadata": {"notice": "plugin", "plugin": reg.plugin, "label": str(out["reply"])[:4000]}, "time": {"created": now_ms()}}
                        self.store.add_message(sid, reply)
                        self.publish(event("session.notice", sid, kind="plugin", label=str(out["reply"]), message=reply))
                        return {"command": name, "reply": out["reply"]}
                    if not isinstance(out, str) or not out.strip():
                        return {"command": name}
                    text, command = out, {"name": name, "args": args, "source": "plugin"}
                elif found and found.get("source") == "mcp-prompt":
                    values = cmdmod.prompt_arguments(found.get("arguments") or [], args)
                    text = await self.mcp.get_prompt(found["server"], found["prompt_name"], values)
                    if not text:
                        raise ValueError(f"The MCP server {found['server']} sent an empty prompt for /{name}")
                    command = {"name": name, "args": args, "source": "mcp"}
                elif any(c["name"] == name for c in cmdmod.BUILTINS):
                    raise ValueError(f"/{name} runs in the composer of the AFH window")
        goal = self.goal(sid)
        if goal and (goal.get("turns") or goal.get("exhausted") or goal.get("status") == "blocked") and (command or {}).get("name") != "goal":
            # The user replied: a fresh autopilot budget, and a blocked goal is back in play.
            self.update_goal(sid, status="active" if goal.get("status") == "blocked" else None, turns=0, exhausted=False)

        if PLUGINS.has("message"):
            changed = await PLUGINS.chain("message", text, {"session": session, "directory": session["location"]["directory"], "command": command, "engine": self})
            if isinstance(changed, str):
                text = changed
        text, kept = self.keep_typed_secrets(sid, text)
        msg = {"id": new_id("msg"), "type": "user", "text": text, "time": {"created": now_ms()}}
        if kept:
            msg["metadata"] = {"vault": kept}
        if command:
            msg["command"] = command
        if files:
            msg["files"] = files
        # Sent while the model is working: a note. The run is not stopped; the model reads the note
        # at its next step (see Run.take_notes) and carries on from where it is.
        steer = sid in self.runs
        if steer:
            msg["steer"] = True
        self.store.add_message(sid, msg)
        self.publish(event("session.inbox.enqueued", sid, inboxID=msg["id"], item={"type": "user", "payload": {"text": text, "files": files or [], **({"command": command} if command else {}), **({"vault": kept} if kept else {})},
                                                                                    "delivery": "steer", "steer": steer}))
        self.publish(event("session.inbox.delivered", sid, inboxID=msg["id"]))
        for sk in loaded:
            self.store.add_message(sid, {"id": new_id("msg"), "type": "system", "text": to_model_output(sk, supporting_files(sk)),
                                         "metadata": {"notice": "skill", "instructionSources": [sk.id]}, "time": {"created": now_ms()}})
        for sk in mentioned(text, discover(session["location"]["directory"], appstore.AFH_DIR)):
            if sk in loaded:
                continue
            self.store.add_message(sid, {"id": new_id("msg"), "type": "system", "text": f"Skill {sk.id} ({sk.name}):\n\n{sk.body}", "metadata": {"notice": "skill", "instructionSources": [sk.id]}, "time": {"created": now_ms()}})
        run = self.runs.get(sid)
        if run:
            run.queued.append(msg)
            return msg
        self.start_run(session)
        return msg

    def commands(self, directory: str | None) -> list[dict]:
        """Every slash command a thread in `directory` can run: built-ins, yours, then its skills and MCP servers."""
        from .skills import discover

        extra = cmdmod.skill_commands(discover(directory, appstore.AFH_DIR))
        if self.mcp:
            extra += cmdmod.mcp_commands(self.mcp.status(), self.mcp.prompts())
        extra = PLUGINS.command_list() + extra + [dict(cmdmod.MAKE_PLUGIN)]
        if "claude-code" in self.providers:
            from . import claudecode

            extra += claudecode.slash_commands()  # only on Claude threads do they mean anything: there they go as typed
        return cmdmod.merge(cmdmod.all_commands(directory, self.settings()), extra)

    JOB_WAKES = 3  # finished jobs that may wake an idle thread before the user writes again (a crash loop ends here)

    def job_ended(self, job: Any) -> None:
        """A background command ended on its own and no tool result has said so: tell the model that started it.

        Mid-run it is a line the model reads at its next step. In an idle thread it wakes the model, so "the build is
        running, I will check when it is done" really comes back; a few times at most until the user writes again."""
        sid = job.session_id
        session = self.store.get_session(sid)
        if not session or (self.settings().get("agent") or {}).get("jobNotices", True) is False:
            return
        took = max(0, int((job.ended or time.time()) - job.started))
        took_s = f"{took // 60} min {took % 60} s" if took >= 60 else f"{took} s"
        tail = chr(10).join(job.tail(1600).strip().splitlines()[-24:])
        failed = job.exit_code not in (0, None)
        text = (f"[AFH: background job {job.id} ended on its own after {took_s} with exit code {job.exit_code} "
                f"({'it failed' if failed else 'it finished'}). Command: {job.command[:300]}" + chr(10)
                + (f"Its last lines:{chr(10)}{tail}{chr(10)}" if tail else "It printed nothing." + chr(10))
                + f"The whole output is still there: jobs(action='output', id='{job.id}'). If you were waiting for this, carry on from here. "
                "If it was meant to keep running, find out why it stopped before starting it again. If nothing follows from it, say so in one line.]")
        what = job.description or job.command
        note = {"id": new_id("msg"), "type": "synthetic", "text": text, "time": {"created": now_ms()},
                "metadata": {"notice": "job", "label": f"Background job {'failed' if failed else 'finished'} (exit {job.exit_code}): {what[:80]}", "job": job.id}}
        self.store.add_message(sid, note)
        self.publish(event("session.notice", sid, kind="job", label=note["metadata"]["label"], message=note))
        if sid in self.runs or sid in self.stashes:
            return  # working: it reads the line at its next step. Undone: the user is deciding, nothing runs behind their back
        if self._job_wakes.get(sid, 0) >= self.JOB_WAKES:
            return  # it stays in the thread for the next turn
        self._job_wakes[sid] = self._job_wakes.get(sid, 0) + 1
        try:
            self.start_run(session)
        except Exception:
            log.exception("waking a thread for a finished job")

    def start_run(self, session: dict) -> Run:
        run = Run(self, session)
        try:  # a thread on the Claude plan: the user's own Claude Code does the work (engine/claudecode.py)
            from . import claudecode

            from . import agapp

            provider = self.resolve_model(self.model_ref_for(session, self.agent_for(session)))[0]
            if claudecode.is_claude_code(provider):
                run = claudecode.ClaudeCodeRun(self, session)
            elif agapp.is_antigravity_app(provider):  # the user's own Antigravity does the work (engine/agapp.py)
                run = agapp.AntigravityRun(self, session)
        except Exception:  # no model yet: the ordinary run says so in its own words
            pass
        run.began = time.time()  # for a list of threads: how long this one has been at work
        self.runs[session["id"]] = run
        run.task = asyncio.create_task(run.run())
        run.task.add_done_callback(run.ended)
        return run

    def interrupt(self, sid: str) -> None:
        run = self.runs.get(sid)
        if run:
            run.stop()
            for req in [r for r in self.pending.values() if r.session_id == sid]:
                req.reply("reject", "Interrupted")

    def is_running(self, sid: str) -> bool:
        return sid in self.runs

    def _antigravity_detached(self) -> bool:
        """A thread Antigravity is still working on while AFH closes (its run let go of it a moment ago)."""
        try:
            return any((self._afh(sid).get("antigravity") or {}).get("running") for sid in self.store.unfinished_sessions(now_ms() - 24 * 3600 * 1000))
        except Exception:
            return False

    def keeps_running(self, sid: str) -> bool:
        """A run that closing AFH does not stop (Claude Code with its keeper): an update need not wait for it."""
        run = self.runs.get(sid)
        return bool(run and getattr(run, "keeps", None) and run.keeps())

    def pause(self, sid: str) -> bool:
        """Pause a run between two steps (runner.Run.pause). False when nothing is running."""
        run = self.runs.get(sid)
        if run:
            run.pause()
        return bool(run)

    def resume(self, sid: str) -> bool:
        run = self.runs.get(sid)
        if run:
            run.resume()
        return bool(run)

    def is_paused(self, sid: str) -> bool:
        run = self.runs.get(sid)
        return bool(run and getattr(run, "paused", False))

    def add_usage(self, sid: str, tokens: dict, cost: float | None = None) -> None:
        with self.store.lock:
            s = self.store.get_session(sid)
            if not s:
                return
            t = s.get("tokens") or {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
            t.setdefault("cache", {}).setdefault("read", 0)
            t["cache"].setdefault("write", 0)
            t["input"] += tokens.get("input", 0)
            t["output"] += tokens.get("output", 0)
            t["reasoning"] += tokens.get("reasoning", 0)
            t["cache"]["read"] += tokens.get("cache", {}).get("read", 0)
            t["cache"]["write"] += tokens.get("cache", {}).get("write", 0)
            fields: dict[str, Any] = {"tokens": t}
            if cost:
                fields["cost"] = round((s.get("cost") or 0) + cost, 8)
            self.store.update_session(sid, **fields)

    # ---- cost & spending limits ---------------------------------------------------------------------

    def price_for(self, ref: dict | None) -> dict | None:
        """USD per 1M tokens for a model, or None (unknown price, or a flat-rate plan)."""
        if not ref:
            return None
        entry = provcfg.entry(ref.get("providerID", "")) or {}
        if pricing.is_plan(entry, ref.get("providerID", "")):
            return None
        return pricing.price_for(entry, ref.get("providerID", ""), self.find_model(ref))

    def check_budget(self, session: dict) -> None:
        b = self.settings().get("budget") or {}
        per_thread = float(b.get("perThread") or 0)
        per_day = float(b.get("perDay") or 0)
        if per_thread > 0:
            spent = (self.store.get_session(session["id"]) or {}).get("cost") or 0
            if spent >= per_thread:
                raise BudgetExceeded(f"This thread has spent ${spent:.2f}, over its ${per_thread:.2f} limit. Raise the limit in Settings → Usage & cost to continue.")
        if per_day > 0:
            import datetime as dt

            start = int(dt.datetime.combine(dt.date.today(), dt.time()).timestamp() * 1000)
            spent = self.store.cost_since(start)
            if spent >= per_day:
                raise BudgetExceeded(f"Today's spending is ${spent:.2f}, over the ${per_day:.2f} daily limit. Raise it in Settings → Usage & cost to continue.")

    # ---- thread state: to-do list & goal ------------------------------------------------------------

    def _afh(self, sid: str) -> dict:
        s = self.store.get_session(sid) or {}
        return (s.get("metadata") or {}).get("afh") or {}

    def _patch_afh(self, sid: str, **fields: Any) -> dict:
        with self.store.lock:
            s = self.store.get_session(sid)
            if not s:
                raise KeyError(sid)
            meta = s.get("metadata") or {}
            afh = {**(meta.get("afh") or {}), **fields}
            afh = {k: v for k, v in afh.items() if v is not None}
            self.store.update_session(sid, metadata={**meta, "afh": afh}, updated=s["time"]["updated"])
        return afh

    def todos(self, sid: str) -> list[dict]:
        return list(self._afh(sid).get("todos") or [])

    def set_todos(self, sid: str, todos: list, by: str = "agent") -> list[dict]:
        todos = statemod.normalize_todos(todos, self.todos(sid))
        fields: dict[str, Any] = {"todos": todos}
        c = statemod.todo_counts(todos)
        if c["total"] and not c["open"] and c["completed"]:
            # A finished list goes to the thread's history ("Completed lists" in the Goal menu).
            history = list(self._afh(sid).get("todoHistory") or [])
            sig = [t["content"] for t in todos]
            if not history or [t["content"] for t in history[-1]["todos"]] != sig:
                history.append({"todos": todos, "completed": now_ms()})
                fields["todoHistory"] = history[-30:]
        self._patch_afh(sid, **fields)
        self.publish(event("session.todos.updated", sid, todos=todos, counts=c, by=by, history=fields.get("todoHistory")))
        if by == "user":
            # The model learns about the user's edit the next time it is called.
            self.store.add_message(sid, {"id": new_id("msg"), "type": "system", "metadata": {"notice": "todos"}, "time": {"created": now_ms()},
                                         "text": "The user edited your to-do list. It is now:\n" + statemod.render_todos(todos) + "\n\nFollow this list from now on."})
        return todos

    def goal(self, sid: str) -> dict | None:
        return self._afh(sid).get("goal")

    # ---- project memory: facts kept between threads, in <project>/.afh/memory.md ------------------

    def memory_project(self, sid: str) -> str:
        """The project a thread's memory belongs to: the original folder, also for worktree threads."""
        s = self.store.get_session(sid) or {}
        return s.get("project") or (s.get("location") or {}).get("directory") or ""

    def keep_typed_secrets(self, sid: str, text: str) -> tuple[str, list[str]]:
        """A password or key the user typed goes into the vault before any model reads the message, and the message
        keeps its reference. The model works with the account without seeing it, so there is nothing for it to
        refuse or to tell the user to delete. Rafiq's own chat is left to Rafiq, who files accounts by what they are."""
        if not text or (self.settings().get("agent") or {}).get("vaultCatch", True) is False or self._afh(sid).get("origin") == "agent":
            return text, []
        from . import vault as vaultmod

        try:
            clean, names = vaultmod.keep(text, self.memory_project(sid), by="you", logins=True)
        except Exception as err:  # the vault cannot be written: the message goes as it was typed
            log.info("typed secrets: %s", err)
            return text, []
        return clean, names

    def read_memory(self, project: str) -> str:
        return appstore.read_text(memmod.path_for(project)) if project else ""

    def memory_without_secrets(self, project: str) -> str:
        """The project memory as it goes to a model: a secret someone wrote into it is first moved into the vault,
        and the file is rewritten with its reference. The memory travels in every request, the vault never does."""
        text = self.read_memory(project)
        if not text:
            return text
        from . import vault as vaultmod

        try:
            clean, names = vaultmod.keep(text, project)
        except Exception as err:  # the vault cannot be written: better the memory as it is than no memory
            log.info("memory secrets: %s", err)
            return text
        if names and clean != text:
            self.save_memory(project, clean, by="agent")
            log.info("moved %d secret(s) from the project memory into the vault", len(names))
        return clean

    def save_memory(self, project: str, text: str, by: str = "user") -> str:
        """The whole file, as the user edited it."""
        appstore.write_text_with_backup(memmod.path_for(project), text)
        memmod.keep_out_of_git(project)
        self.publish(event("project.memory.updated", None, directory=project, text=text, facts=len(memmod.facts(text)), by=by))
        return text

    def set_memory_facts(self, project: str, items: list[str], by: str = "agent") -> str:
        text = memmod.write(project, items, self.read_memory(project))
        memmod.keep_out_of_git(project)
        self.publish(event("project.memory.updated", None, directory=project, text=text, facts=len(items), by=by))
        return text

    def set_goal(self, sid: str, text: str, criteria: str = "", autopilot: bool = True, max_turns: int | None = None, by: str = "user") -> dict:
        prev = self.goal(sid)
        goal = statemod.make_goal(text, criteria, autopilot, max_turns or self.settings().get("goals", {}).get("maxTurns", statemod.DEFAULT_GOAL_TURNS), prev)
        goal["by"] = by
        self._patch_afh(sid, goal=goal)
        self.publish(event("session.goal.updated", sid, goal=goal))
        return goal

    def update_goal(self, sid: str, status: str | None = None, note: dict | None = None, **fields: Any) -> dict | None:
        goal = self.goal(sid)
        if not goal:
            return None
        goal = {**goal, **fields, "updated": now_ms()}
        if status:
            goal["status"] = status
            if status == "achieved":
                goal["achieved"] = now_ms()
        if note:
            goal["progress"] = [*(goal.get("progress") or []), note][-20:]
            if note.get("status") in ("achieved", "blocked"):
                goal["summary"] = note.get("summary", "")
        extra: dict[str, Any] = {}
        if status == "achieved":
            # Achieved goals are kept in the thread's history ("Achieved goals" in the Goal menu).
            history = list(self._afh(sid).get("goalHistory") or [])
            history.append({k: goal.get(k) for k in ("text", "criteria", "summary", "achieved", "created", "by")})
            extra["goalHistory"] = history[-30:]
        self._patch_afh(sid, goal=goal, **extra)
        self.publish(event("session.goal.updated", sid, goal=goal, history=extra.get("goalHistory")))
        return goal

    def clear_goal(self, sid: str) -> None:
        with self.store.lock:
            s = self.store.get_session(sid)
            if not s:
                raise KeyError(sid)
            meta = s.get("metadata") or {}
            afh = {k: v for k, v in (meta.get("afh") or {}).items() if k != "goal"}
            self.store.update_session(sid, metadata={**meta, "afh": afh}, updated=s["time"]["updated"])
        self.publish(event("session.goal.updated", sid, goal=None))

    async def judge_goal(self, sid: str, said: str = "") -> tuple[str, str] | None:
        """The goal's independent check (state.JUDGE_SYSTEM): ("done" | "continue" | "ask" | "blocked", reason) from a
        fresh model call over the record of what really ran. None when it is switched off or could not be asked,
        and then the goal works as it did before there was a check."""
        goal = self.goal(sid)
        session = self.store.get_session(sid)
        if not goal or not session or (self.settings().get("goals") or {}).get("judge", True) is False:
            return None
        record = statemod.goal_record(self.store.list_messages(sid), int(goal.get("created") or 0))
        try:
            answer = await asyncio.wait_for(self._complete(session["model"], statemod.JUDGE_SYSTEM,
                                                           statemod.judge_text(goal, record, said, self.todos(sid)), max_tokens=300), 90)
        except Exception as err:
            log.info("goal judge: %s", err)
            return None
        return statemod.judge_verdict(answer)

    async def on_agent_stop(self, run: Run, msg: dict | None = None) -> dict | None:
        """The model ended its turn without tool calls (`msg`: that last reply). Returns {kind, text} to make it continue:
        a stop hook that failed, goal autopilot, or (once per run) a to-do list with work still waiting."""
        sid = run.sid
        settings = self.settings()
        directory = run.session["location"]["directory"]
        if run.stop_rounds < hookmod.STOP_ROUNDS:
            hs = hookmod.hooks_for(settings, "stop")
            if hs:
                results = await hookmod.run_all(hs, {"event": "stop", "sessionID": sid, "project": directory}, directory, settings.get("shell"))
                self.publish(event("session.hooks.ran", sid, hook="stop", results=results))
                blocking = [r for r in results if r["code"] == hookmod.BLOCK_CODE]
                if blocking:
                    run.stop_rounds += 1
                    body = "\n\n".join(f"Hook '{r['name']}':\n{r['output'] or '(no output)'}" for r in blocking)
                    return {"kind": "hook", "text": f"A stop hook did not pass, so the work is not finished yet. Fix this, then finish again:\n\n{body}",
                            "label": f"Stop hook failed: {', '.join(r['name'] for r in blocking)} — continuing"}
        if run.stop_rounds < hookmod.STOP_ROUNDS and PLUGINS.has("stop"):
            last = "".join(p.get("text", "") for p in (msg or {}).get("content", []) if p.get("type") == "text")
            hit = await PLUGINS.stop(last, {"session": run.session, "directory": directory, "engine": self})
            if hit:
                run.stop_rounds += 1
                return {"kind": "hook", "text": hit[1], "label": f"Plugin {hit[0]} sent the agent back to work"}
        goal = self.goal(sid)
        if goal and goal.get("status") == "active" and goal.get("autopilot"):
            if run.goal_nudge_at is not None and run.work_steps == run.goal_nudge_at and not goal.get("exhausted"):
                # Sent back once and it did nothing but talk: more nudges would only loop. Wait for the user.
                self.update_goal(sid, exhausted=True)
                self.publish(event("session.notice", sid, kind="goal", label="Autopilot paused: no progress since the last nudge — reply to keep going"))
                goal = self.goal(sid)
            if not goal.get("exhausted") and goal.get("turns", 0) < goal.get("maxTurns", statemod.DEFAULT_GOAL_TURNS):
                last = "".join(p.get("text") or "" for p in (msg or {}).get("content") or [] if p.get("type") == "text").strip()
                # A question to the user is not a reason to push on: the old autopilot answered it with "continue".
                verdict = ("ask", "") if last.endswith(("?", "\u061f")) else await self.judge_goal(sid, last)
                if verdict and verdict[0] in ("ask", "blocked"):
                    self.update_goal(sid, exhausted=True)
                    self.publish(event("session.notice", sid, kind="goal", label="Autopilot is waiting for your answer" if verdict[0] == "ask"
                                       else f"Autopilot paused: {verdict[1] or 'nothing more can be done without you'}"))
                    return None
                run.goal_nudge_at = run.work_steps
                goal = self.update_goal(sid, turns=goal.get("turns", 0) + 1)
                if verdict and verdict[0] == "done":
                    return {"kind": "goal", "label": "The goal looks reached — confirming",
                            "text": (f"[Goal autopilot {goal['turns']}/{goal['maxTurns']}] AFH's independent check of what really ran finds the goal "
                                     f"reached.\n\nGoal: {goal['text']}\n\nIf you agree, call `goal` with status \"achieved\", a summary and the evidence, "
                                     "then give the user your final report. If something is in fact not done, do it first.")}
                return {"kind": "goal", "text": statemod.continuation_text(goal, self.todos(sid), verdict[1] if verdict else ""),
                        "label": f"Goal not achieved yet — continuing ({goal['turns']}/{goal['maxTurns']})"}
            if not goal.get("exhausted"):
                self.update_goal(sid, exhausted=True)
                self.publish(event("session.notice", sid, kind="goal", label=f"Autopilot paused after {goal.get('maxTurns')} continuations — reply to keep going"))
        todos = self.todos(sid)
        left = statemod.open_todos(todos)
        said = "".join(p.get("text") or "" for p in (msg or {}).get("content") or [] if p.get("type") == "text").strip()
        if left and said and not any(t["status"] == "pending" for t in left) and (settings.get("agent") or {}).get("todoNudge", True):
            # Nothing is waiting: the item still in progress is the one this answer reports on. Sending the model back
            # only to tick it made it write the whole answer a second time. A question leaves the list as it is.
            if not said.endswith(("?", "؟")):
                self.set_todos(sid, [{**t, "status": "completed"} if t["status"] == "in_progress" else t for t in todos], by="agent")
            return None
        if left and not run.todo_nudged and (settings.get("agent") or {}).get("todoNudge", True):
            run.todo_nudged = True
            return {"kind": "todo", "label": f"{len(left)} to-do item{'s' if len(left) != 1 else ''} still open — checking",
                    "text": ("You ended your turn, but your to-do list still has open items:\n" + statemod.render_todos(left) +
                             "\n\nIf they are done, mark them completed (todo tool). If they are no longer needed, mark them cancelled. "
                             "If that is all and your last message already told the user the result, don't write it again: "
                             "update the list and end your turn without more text, and the user keeps seeing your answer. "
                             "Otherwise keep working on them now, and end with your final message after the last step. If you stopped because you need the user's answer, keep the list as it is and end your turn with the question.")}
        return None

    async def after_run(self, session: dict) -> None:
        self._title_soon(session["id"])
        from . import companion

        if companion.is_rafiq(self, session) and not session.get("parentID"):
            task = asyncio.create_task(companion.after_turn(self, session["id"]))  # what the user told it is kept, even when it forgot to
            self._background.add(task)
            task.add_done_callback(self._background.discard)
        elif not session.get("parentID"):
            from . import initiative

            task = asyncio.create_task(initiative.thread_ended(self, session))  # a long thread left alone, or one that failed: Rafiq hears
            self._background.add(task)
            task.add_done_callback(self._background.discard)

    # ---- titles & compaction ----------------------------------------------------------------------

    async def _complete(self, model_ref: dict, system: str, text: str, max_tokens: int = 200) -> str:
        provider, model = self.resolve_model(model_ref)
        # Thinking models may spend the whole budget on reasoning, so give room and ask for a marker line.
        marker = "Put your final answer on a single line starting with ANSWER: ."
        req = ChatRequest(model=model.id, system=f"{system}\n\n{marker}", messages=[ChatMessage("user", text)],
                          max_tokens=max(max_tokens, 400) + 1200, reasoning=False, variant=None)
        out: list[str] = []
        async for ev in provider.stream(req):
            if ev["type"] == "text.delta":
                out.append(ev["text"])
            elif ev["type"] == "error":
                raise RuntimeError(ev.get("message"))
        text_out = "".join(out).strip()
        lines = text_out.splitlines()
        for i in range(len(lines) - 1, -1, -1):
            if lines[i].strip().upper().startswith("ANSWER:"):
                # The answer is the rest of the marker line plus everything after it (summaries span lines).
                rest = lines[i].split(":", 1)[1].strip()
                tail = "\n".join(lines[i + 1:]).strip()
                return "\n".join(x for x in (rest, tail) if x).strip()
        return text_out

    def _title_soon(self, sid: str) -> None:
        """Names a thread that has no name yet, once, in the background."""
        s = self.store.get_session(sid)
        if not s or s.get("title") or s.get("parentID") or sid in self._titling:
            return
        self._titling.add(sid)

        async def go() -> None:
            try:
                await self.make_title(s)
            finally:
                self._titling.discard(sid)

        asyncio.create_task(go())

    async def make_title(self, session: dict) -> None:
        msgs = self.store.list_messages(session["id"])
        first = next((m for m in msgs if m.get("type") == "user"), None)
        if not first:
            return
        try:
            agent = self.agent_for(session)
            from . import claudecode

            from . import agapp

            provider = self.resolve_model(self.model_ref_for(session, agent))[0]
            if claudecode.is_claude_code(provider) or agapp.is_antigravity_app(provider):
                raise RuntimeError("named from the first words: a title is not worth a turn of the user's own plan")
            title = await self._complete(self.model_ref_for(session, agent), "You name conversations. Reply with only a title of 3 to 6 words, plain text, no quotes, no trailing period.",
                                         f"Title this request:\n\n{first.get('text', '')[:1500]}", 40)
            title = title.splitlines()[0].strip().strip('"').strip("'").rstrip(".")[:80] if title else ""
        except Exception as err:
            log.info("title: %s", err)
            title = ""
        if not title:
            title = " ".join(first.get("text", "").split()[:6]) or "New thread"
        if not (self.store.get_session(session["id"]) or {"title": "gone"}).get("title"):  # not renamed meanwhile
            self.update_session(session["id"], title=title)

    async def maybe_compact(self, session: dict, agent: agentmod.AgentConfig, force: bool = False) -> bool:
        """Summarise older messages when the conversation no longer fits comfortably (or on /compact).

        The trigger is the real size of what would be sent (an imported thread can be millions of
        tokens before the model ever answered), not just the last step's token count."""
        from .runner import live_start

        everything = self.store.list_messages(session["id"])
        msgs = everything[live_start(everything):]  # what the model sees now: the last summary onward
        try:
            ref = self.model_ref_for(session, agent)
            provider, model = self.resolve_model(ref)
        except Exception:
            return False
        # ChatGPT (chat) has its own rules: its real window, the system prompt and tool guide counted, the
        # newest messages kept by size, and a summary of the full text (engine/chatgpt_context.py).
        web = chatctx.is_web(provider)
        from . import companion

        rafiq = companion.is_rafiq(self, session)
        if not force:
            if len(msgs) < (3 if web else 8) or time.time() - self.compact_failed.get(session["id"], 0) < 600:
                return False
            if web:
                if session["id"] not in self.overhead:
                    tools = self.tools_for(session, agent)
                    spec = [t.spec for t in tools] if model.tools else []
                    self.overhead[session["id"]] = chatctx.count_text(chatctx.overhead_text(self.system_prompt_for(session, agent), spec))
                if not chatctx.needs_compaction(to_chat(msgs), self.overhead[session["id"]], model.context, compact_ratio(self.settings())):
                    return False
            else:
                last = next((m for m in reversed(msgs) if m.get("type") == "assistant" and m.get("tokens")), None)
                measured = used_tokens(last["tokens"]) if last else 0
                from .runner import estimate_tokens

                estimated = estimate_tokens(to_chat(msgs))
                limit = model.context * compact_ratio(self.settings())
                if rafiq:  # one conversation that never ends: folded at the size the user chose for it (companion.py)
                    limit = companion.fold_budget(model.context, compact_ratio(self.settings()))
                if max(measured, estimated) < limit:
                    if not rafiq and max(measured, estimated) >= limit * AHEAD_AT:
                        self.checkpoint_ahead(session, ref, model, msgs)  # nearly full: written now, so the run need not stop for it
                    return False
        ahead = self._ahead.pop(session["id"], None)
        if web:
            keep_n = chatctx.keep_count(msgs, model.context) if len(msgs) > 1 else 1
        else:
            keep_n = 6 if len(msgs) > 8 else max(1, len(msgs) // 2)
            if rafiq and len(msgs) > companion.KEEP + 4:
                keep_n = companion.KEEP
            elif not rafiq:  # the newest messages stay by size: six messages can be two lines or half the window
                keep_n = checkpointmod.tail_count(self.sizes_of(msgs), model.context, keep_n)
        if force and web:
            # Asked for by name: everything before the latest request is summarised, even when the window would
            # have room to keep it (on a big window the size rule kept all but the first message: nothing to do).
            last_ask = max((i for i, m in enumerate(msgs) if m.get("type") == "user"), default=0)
            if last_ask:
                keep_n = min(keep_n, len(msgs) - last_ask)
        keep = msgs[-keep_n:]
        old = msgs[:-keep_n]
        ready = None  # a checkpoint written ahead of time that still fits what is being folded
        if ahead:
            at = next((i for i, m in enumerate(msgs) if m.get("id") == ahead["upto"]), -1)
            rest = msgs[at + 1:]
            if not web and not rafiq and 0 <= at < len(msgs) - 1 and sum(self.sizes_of(rest)) <= model.context * 0.45:
                ready, old, keep = ahead["task"], msgs[: at + 1], rest
            else:
                ahead["task"].cancel()
        if not old:
            return False
        if not any(m.get("type") == "compaction" or (m.get("type") == "assistant" and m.get("content")) for m in old):
            # Only requests, nothing the model did yet: a summary would add nothing (the request is kept word for
            # word anyway), and a summary model shown a bare request tends to answer it instead.
            if force:
                self.publish(event("session.compaction.ended", session["id"], skipped="nothing to compact yet"))
            return False
        self.publish(event("session.compaction.started", session["id"], messages=len(old)))
        learned = 0
        try:
            if web:
                summary = await chatctx.summarize(self, session["id"], ref, model.context, old)
            elif rafiq:  # a companion's notes on the conversation, not a coding log; what it learned goes to memory as not sure
                summary = chatctx.with_request(await self._complete(ref, companion.SUMMARY, chatctx.framed(companion.SUMMARY, transcript_of(old, brief=True)[-300_000:]), 3000), old)
                learned = companion.take_learned(self, summary)
            else:
                summary = ""
                if ready is not None:
                    try:
                        summary = await ready  # usually finished already; when not, the wait is what is left of it
                    except asyncio.CancelledError:
                        if not ready.cancelled():
                            ready.cancel()
                        raise
                    except Exception as err:
                        log.info("the checkpoint written ahead failed: %s", err)
                if len(summary.strip()) < 10:
                    summary = await self.checkpoint(session["id"], ref, model, old)
        except asyncio.CancelledError:  # stopped mid-summary: the history stays as it was
            self.publish(event("session.compaction.ended", session["id"], skipped="stopped"))
            raise
        except Exception as err:
            log.info("compaction skipped: %s", err)
            self.compact_failed[session["id"]] = time.time()
            self.publish(event("session.compaction.ended", session["id"], skipped=str(err)))
            return False
        if len(summary.strip()) < 10:  # never trade the history for an empty summary
            log.info("compaction skipped: the summary came back empty")
            self.compact_failed[session["id"]] = time.time()
            self.publish(event("session.compaction.ended", session["id"], skipped="the model returned no summary"))
            return False
        extra = []
        todos = self.todos(session["id"])
        if todos:
            extra.append("Your to-do list at this point:\n" + statemod.render_todos(todos))
        goal = self.goal(session["id"])
        if goal and goal.get("status") in ("active", "blocked"):
            extra.append(f"The thread's goal (still {goal['status']}): {goal['text']}")
        carried: dict = {}
        if not web and not rafiq:
            # Everything the user wrote in the folded part follows the checkpoint word for word (newest first up to a
            # budget): a paraphrase of a requirement is how requirements get lost. The next fold carries them on.
            words, left_out = checkpointmod.user_words(old, min(checkpointmod.WORDS_BUDGET, int(model.context * 3.6 * 0.08)))
            if words:
                extra.insert(0, checkpointmod.words_section(words, left_out))
            carried = {"summary": summary.strip(), "userWords": words}
        text = summary.strip() + ("\n\n" + "\n\n".join(extra) if extra else "")
        compacted = sum(1 for m in old if m.get("type") != "compaction")
        compaction = {"id": new_id("msg"), "type": "compaction", "text": text, "time": {"created": now_ms()},
                      "metadata": {"compacted": compacted, "auto": not force, **carried, **({"learned": learned} if rafiq and learned else {})}}
        # Nothing is deleted: the summary goes in where it happened, before the messages it keeps.
        # The model reads from the summary on; the user still sees every message above it.
        self.store.insert_before(session["id"], keep[0]["id"], compaction)
        from .tools import seen

        self.pruned.pop(session["id"], None)
        seen.forget(session["id"])  # what it had read is summarised away: it reads again before overwriting a file
        self.publish(event("session.compaction.ended", session["id"], compacted=compacted))
        return True

    def sizes_of(self, msgs: list[dict]) -> list[int]:
        """Each stored message's size in tokens, as it would be sent."""
        from .runner import estimate_tokens

        return [estimate_tokens(to_chat([m])) for m in msgs]

    def compact_ref(self, ref: dict) -> tuple[dict, ModelInfo | None]:
        """The model that writes checkpoints: the one chosen in Settings when it can be used, else the thread's own."""
        chosen = (self.settings().get("agent") or {}).get("compactModel")
        if isinstance(chosen, dict) and chosen.get("providerID") and chosen.get("id"):
            try:
                picked = {"providerID": chosen["providerID"], "id": chosen["id"]}
                return picked, self.resolve_model(picked)[1]
            except Exception as err:
                log.info("the checkpoint model cannot be used (%s); the thread's own model writes it", err)
        return ref, None

    async def checkpoint(self, sid: str, ref: dict, model: ModelInfo, old: list[dict], quiet: bool = False) -> str:
        """The checkpoint of `old` (engine/checkpoint.py): written by the model chosen for it; when that model fails,
        by the thread's own."""
        cref, cmodel = self.compact_ref(ref)
        if cmodel is not None:
            try:
                out = await self.summarize_history(sid, cref, cmodel, old, quiet)
                if len(out.strip()) >= 10:
                    return out
            except asyncio.CancelledError:
                raise
            except Exception as err:
                log.info("the checkpoint model failed (%s); the thread's own model writes it", err)
        return await self.summarize_history(sid, ref, model, old, quiet)

    def checkpoint_ahead(self, session: dict, ref: dict, model: ModelInfo, msgs: list[dict]) -> None:
        """Starts the checkpoint in the background while the thread still fits, once per fold. When the limit is
        reached it is there already (maybe_compact), and the messages written meanwhile stay as they are."""
        sid = session["id"]
        if sid in self._ahead or (self.settings().get("agent") or {}).get("compactAhead", True) is False:
            return
        keep_n = checkpointmod.tail_count(self.sizes_of(msgs), model.context, 6 if len(msgs) > 8 else max(1, len(msgs) // 2))
        old = msgs[:-keep_n]
        if not old or not any(m.get("type") == "assistant" and m.get("content") for m in old):
            return
        task = asyncio.ensure_future(self.checkpoint(sid, ref, model, old, quiet=True))
        task.add_done_callback(lambda t: t.cancelled() or t.exception())  # a failure is read when the fold happens, never left unread
        self._ahead[sid] = {"upto": old[-1]["id"], "task": task}

    async def summarize_history(self, sid: str, ref: dict, model: ModelInfo, old: list[dict], quiet: bool = False) -> str:
        """One checkpoint of `old`, however long: a single call when it fits, otherwise the history is cut
        into chunks that are summarised (three at a time) and the partial summaries are merged."""
        budget = int(max(40_000, min(model.context * 0.45 * 3.6, 360_000)))  # characters per call
        prompt_one = checkpointmod.prompt_for(old)

        async def shaped(prompt: str, body: str, room: int) -> str:
            out = await self._complete(ref, prompt, chatctx.framed(prompt, body), room)
            if checkpointmod.needs_again(out):  # the headings were ignored: asked once more, and the better of the two is kept
                try:
                    again = await self._complete(ref, prompt + checkpointmod.AGAIN, chatctx.framed(prompt, body), room)
                    if checkpointmod.headings_in(again) > checkpointmod.headings_in(out):
                        return again
                except Exception as err:
                    log.info("the second try at the checkpoint failed: %s", err)
            return out

        text = transcript_of(old)
        if len(text) > budget:
            text = transcript_of(old, brief=True)
        if len(text) <= budget:
            return await shaped(prompt_one, text, 3000)
        chunks = split_chunks(text, budget)
        total = len(chunks)
        done = 0
        publish = (lambda ev: None) if quiet else self.publish
        publish(event("session.compaction.progress", sid, done=0, total=total + 1))
        sem = asyncio.Semaphore(3)

        async def part(i: int, chunk: str) -> str:
            nonlocal done
            async with sem:
                prompt = PART_PROMPT.format(n=i + 1, total=total)
                for attempt in range(2):
                    try:
                        out = await self._complete(ref, prompt, chatctx.framed(prompt, chunk), 1500)
                        if out.strip():
                            break
                    except Exception as err:
                        log.info("summary part %s failed: %s", i + 1, err)
                        out = ""
                done += 1
                publish(event("session.compaction.progress", sid, done=done, total=total + 1))
                return out.strip() or f"(part {i + 1} could not be summarised)"

        parts = await asyncio.gather(*(part(i, c) for i, c in enumerate(chunks)))
        merged = "\n\n".join(f"## Part {i + 1} of {total}\n{p}" for i, p in enumerate(parts))[-budget:]
        final = await shaped(checkpointmod.merge_prompt(), merged, 5000)
        publish(event("session.compaction.progress", sid, done=total + 1, total=total + 1))
        return final if final.strip() else merged

    async def run_shell(self, sid: str, command: str) -> dict:
        """A command you ran yourself (!command in the terminal app): no approval, and the model sees it."""
        session = self.store.get_session(sid)
        if not session:
            raise KeyError(sid)
        proc = await spawn(command, session["location"]["directory"], self.settings().get("shell"))
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), SHELL_LIMIT)
            code: int | None = proc.returncode
        except asyncio.TimeoutError:
            await kill_tree(proc)
            out, code = f"Stopped after {SHELL_LIMIT} seconds.".encode(), None
        text = (out or b"").decode("utf-8", "replace")[-SHELL_OUTPUT:]
        return self.store.add_message(sid, {"type": "shell", "command": command, "output": text, "exitCode": code})

    def on_antigravity_app(self, session: dict) -> bool:
        """The thread runs on the user's own Antigravity app (engine/agapp.py)."""
        from . import agapp

        try:
            return agapp.is_antigravity_app(self.resolve_model(self.model_ref_for(session, self.agent_for(session)))[0])
        except Exception:
            return False

    def on_claude_code(self, session: dict) -> bool:
        """The thread runs on the user's own Claude Code (engine/claudecode.py)."""
        from . import claudecode

        try:
            return claudecode.is_claude_code(self.resolve_model(self.model_ref_for(session, self.agent_for(session)))[0])
        except Exception:
            return False

    async def compact_now(self, sid: str) -> bool:
        session = self.store.get_session(sid)
        if not session:
            raise KeyError(sid)
        if self.is_running(sid):
            raise ValueError("Wait for the thread to finish (or stop it) before compacting")
        if self.on_antigravity_app(session):
            raise ValueError("Antigravity keeps this conversation and shortens it itself when it needs to")
        if self.on_claude_code(session):
            # Claude Code keeps the conversation in its own session and compacts it itself (on its own when it nears the
            # window, or when told with /compact). A summary written here would change nothing it reads, and would
            # spend a turn of the plan on it: the request goes to Claude Code as the user would type it there.
            await self.prompt(sid, "/compact")
            return True
        return await self.maybe_compact(session, self.agent_for(session), force=True)

    # ---- undo (revert) ------------------------------------------------------------------------------

    def revert_stage(self, sid: str, message_id: str, files: bool = True, messages: bool = True) -> dict:
        """Go back to just before a message: set aside the messages from it on, restore the files changed since, or both."""
        seq = self.store.message_seq(sid, message_id)
        if seq is None:
            raise KeyError(message_id)
        self.revert_clear(sid)
        removed = self.store.messages_from(sid, seq) if messages else []
        restored: list[FileDiff] = []
        stash_files: list[dict] = []
        if files:
            latest: dict[str, dict] = {}
            for snap in self.store.snapshots_from(sid, seq):  # oldest first → the first one per path is the original
                latest.setdefault(snap["path"], snap)
            for path, snap in latest.items():
                p = Path(path)
                current = p.read_bytes() if p.is_file() else None
                stash_files.append({"path": path, "existed": current is not None, "content": current})
                if snap["existed"]:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(snap["content"] or b"")
                elif p.exists():
                    p.unlink()
                restored.append(FileDiff(file=path, patch="", status="modified" if snap["existed"] else "deleted"))
        # the saved file versions go with their messages: "Put it back" must bring back the way to undo them too
        afh = self._afh(sid)
        self.stashes[sid] = {"kept": {k: afh.get(k) for k in KEPT_ELSEWHERE}, "seq": seq, "messages": removed, "files": stash_files, "snapshots": self.store.snapshots_from(sid, seq) if messages else []}
        if messages:
            self.store.delete_messages_from(sid, seq)
            self._went_back(sid)
        self.publish(event("session.revert.staged", sid, revert={"messageID": message_id, "files": [f.to_dict() for f in restored], "messages": messages}))
        return {"messageID": message_id, "files": [f.to_dict() for f in restored], "messages": messages}

    def _went_back(self, sid: str, edited: bool = False) -> None:
        """Programs that keep the conversation themselves (Claude Code, the Antigravity app) must forget what the thread
        no longer holds, or they answer from it, and get every earlier message again as if it were new."""
        from . import claudecode
        from .tools import seen

        claudecode.gone_back(self, sid, edited)
        if self._afh(sid).get("antigravity"):  # it has no way back to a point: a new conversation, told what was said
            self._patch_afh(sid, antigravity={"rewound": True} if self.store.list_messages(sid) else None)
        ahead = self._ahead.pop(sid, None)  # a summary being written of messages that may be gone
        if ahead:
            ahead["task"].cancel()
        self.pruned.pop(sid, None)
        seen.forget(sid)

    async def settle(self, sid: str, timeout: float = 15) -> None:
        """Stop a thread's run and wait until it let go, before its history changes under it."""
        run = self.runs.get(sid)
        if not run:
            return
        self.interrupt(sid)
        if run.task:
            await asyncio.wait({run.task}, timeout=timeout)

    def revert_commit(self, sid: str) -> None:
        self.stashes.pop(sid, None)
        self.publish(event("session.revert.committed", sid))

    def revert_clear(self, sid: str) -> None:
        stash = self.stashes.pop(sid, None)
        if not stash:
            return
        for f in stash["files"]:
            p = Path(f["path"])
            if f["existed"]:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(f["content"] or b"")
            elif p.exists():
                p.unlink()
        for m in stash["messages"]:
            self.store.add_message(sid, m)
        self.store.restore_snapshots(sid, stash.get("snapshots") or [])
        if stash["messages"]:
            kept = dict(stash.get("kept") or {})
            if kept.get("claudeCode"):  # its whole conversation was left as it was; the open process was closed
                kept["claudeCode"] = {k: v for k, v in kept["claudeCode"].items() if k != "standing"}
            self._patch_afh(sid, **kept)
        self.publish(event("session.revert.cleared", sid))

    # ---- changes / usage ----------------------------------------------------------------------------

    def diff(self, sid: str) -> list[dict]:
        out = []
        for f in self.store.touched_files(sid):
            p = Path(f["path"])
            # both sides with plain newlines: read_text turns CRLF into LF, so a raw before would differ on every line
            before = (f["content"] or b"").decode("utf-8", "replace").replace("\r\n", "\n") if f["existed"] else ""
            after = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
            if before == after:
                continue
            patch = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile=f["path"], tofile=f["path"]))
            adds = sum(1 for l in patch.splitlines() if l.startswith("+") and not l.startswith("+++"))
            dels = sum(1 for l in patch.splitlines() if l.startswith("-") and not l.startswith("---"))
            status = "added" if not f["existed"] else "deleted" if not p.is_file() else "modified"
            out.append({"file": f["path"], "patch": patch, "status": status, "additions": adds, "deletions": dels})
        return out

    def usage(self, sid: str) -> dict:
        s = self.store.get_session(sid) or {}
        msgs = self.store.list_messages(sid)
        last = next((m for m in reversed(msgs) if m.get("type") == "assistant" and m.get("tokens")), None)
        ref = s.get("model") or self.default_model() or {}
        model = self.find_model(ref)
        tools = sum(1 for m in msgs if m.get("type") == "assistant" for p in m.get("content", []) if p.get("type") == "tool")
        entry = provcfg.entry(ref.get("providerID", "")) or {}
        return {"model": ref, "modelName": model.name if model else None, "contextLimit": model.context if model else None, "outputLimit": model.output if model else None,
                "lastInput": used_tokens((last or {}).get("tokens") or {}),
                "totals": s.get("tokens"), "cost": s.get("cost", 0), "price": self.price_for(ref), "plan": pricing.is_plan(entry, ref.get("providerID", "")),
                "agent": s.get("agent"), "created": (s.get("time") or {}).get("created"),
                "messages": {"user": sum(1 for m in msgs if m.get("type") == "user"), "assistant": sum(1 for m in msgs if m.get("type") == "assistant"),
                             "system": sum(1 for m in msgs if m.get("type") in ("system", "synthetic")), "tools": tools}}

    # ---- export / import ----------------------------------------------------------------------------

    def export_session(self, sid: str) -> dict:
        s = self.store.get_session(sid)
        if not s:
            raise KeyError(sid)
        return {"format": "afh-session", "version": 2, "app": "agent-flow-harness", "exportedAt": now_ms(), "info": s, "messages": self.store.list_messages(sid)}

    def import_session(self, payload: dict, directory: str) -> dict:
        info = payload.get("info") or {}
        messages = payload.get("messages") or []
        s = self.store.create_session(directory, title=info.get("title") or "Imported thread", agent=info.get("agent"), model=info.get("model"),
                                      permissions=info.get("permissions") or perm.rules_for_mode(self.settings().get("defaultMode", "ask")),
                                      metadata=without_kept(info.get("metadata")))
        for m in messages:
            if m.get("type") in ("idle",):
                continue
            m = json.loads(json.dumps(m))
            m["id"] = new_id("msg")
            self.store.add_message(s["id"], m)
        self.publish(event("session.created", s["id"], title=s["title"]))
        return self.store.get_session(s["id"])

    def replace_messages(self, sid: str, messages: list[dict]) -> dict:
        self.store.replace_messages(sid, [json.loads(json.dumps(m)) for m in messages])
        self._went_back(sid, edited=True)
        return self.store.get_session(sid)

    def context(self, sid: str) -> list[dict]:
        return self.store.list_messages(sid)


# ---- subagents and delegation ------------------------------------------------------------------
# Outside Delegate mode the model starts subagents by job (role) on its own model; in Delegate mode the leader
# hands work to the delegate models from the Delegation tab. Both run in a child session the user can watch.

_SHARED_PARAMS = {
    "description": {"type": "string", "description": "A short title for the task (3-8 words), shown on its card"},
    "prompt": {"type": "string", "description": "The full brief: goal, exact files, constraints, how to check the result, what to report"},
    "sessionID": {"type": "string", "description": "Continue this earlier child session instead of starting a new one"},
    "background": {"type": "boolean", "description": "Return immediately; the result arrives later as a message"},
    "worktree": {"type": "boolean", "description": "Work in its own git worktree (a separate copy on a new branch) so parallel ones never clash"},
}


class SubagentTool:
    def __init__(self, engine: Engine, leader: bool = False):
        self.engine = engine
        self.leader = leader
        settings = engine.settings()
        if leader:
            ids = agentmod.delegate_ids(settings)
            self.spec = ToolSpec(
                name="subagent",
                description=("Delegate a task to one of your delegate models (Delegate mode). It runs in its own session on its own model and reports back. "
                             "Give a complete, self-contained brief (goal, exact file paths, constraints, acceptance criteria, what to report). "
                             "Pass sessionID to continue an earlier delegation with the same delegate. Several subagent calls in the same reply run AT THE "
                             "SAME TIME; when parallel delegates would edit files, give each `worktree: true` and merge their branches afterwards."),
                parameters={"type": "object", "properties": {"agent": {"type": "string", "enum": ids, "description": "The delegate's id"}, **_SHARED_PARAMS},
                            "required": ["agent", "description", "prompt"]})
        else:
            agents = {a.id: a for a in agentmod.all_agents(settings)}
            ids = agentmod.subagent_ids(settings)
            jobs = "; ".join(f"{i} ({agents[i].name}): {agents[i].description}" for i in ids)
            self.spec = ToolSpec(
                name="subagent",
                description=("Start a subagent: a fresh copy of your model with a specific job, working in its own thread (the user can watch it) and "
                             "reporting back to you. Pick the role whose job fits: " + jobs + ". It cannot see this conversation, so give it a complete brief. "
                             "Use subagents for self-contained work that would flood your context or that can run in parallel; several subagent calls in "
                             "one reply run AT THE SAME TIME. Parallel subagents that edit files need `worktree: true` (merge their branches afterwards). "
                             "Pass sessionID to continue an earlier subagent. Check what they report before you rely on it."),
                parameters={"type": "object", "properties": {"role": {"type": "string", "enum": ids, "description": "The subagent's job"}, **_SHARED_PARAMS},
                            "required": ["role", "description", "prompt"]})

    def _pick(self, input: dict) -> agentmod.AgentConfig | None:
        settings = self.engine.settings()
        aid = str(input.get("role") or input.get("agent") or "").strip().lower()
        allowed = agentmod.delegate_ids(settings) if self.leader else agentmod.subagent_ids(settings)
        if not self.leader and aid == agentmod.HELPER_ID:  # the old built-in "Helper"
            aid = "coder"
        return next((a for a in agentmod.all_agents(settings) if a.id == aid and a.id in allowed), None)

    async def run(self, ctx: ToolContext, input: dict) -> ToolResult:
        e = self.engine
        agent = self._pick(input)
        word = "delegate" if self.leader else "subagent"
        if agent is None:
            ids = agentmod.delegate_ids(e.settings()) if self.leader else agentmod.subagent_ids(e.settings())
            given = input.get("role") or input.get("agent") or ""
            return ToolResult(text=f"No {word} called '{given}'. Choose one of: {', '.join(ids) or 'none configured'}", is_error=True)
        aid = agent.id
        await ctx.permissions.require("subagent", [aid], {"agent": aid, "description": input.get("description")})
        parent = e.store.get_session(ctx.session_id) or {}
        child = e.store.get_session(str(input.get("sessionID") or "")) if input.get("sessionID") else None
        wt_note = ""
        if child is None:
            title = str(input.get("description") or agent.name)[:80]
            perms = list(parent.get("permissions") or [])
            if ctx.read_only:  # a read-only thread (Plan mode, Read only) never gets write access through a subagent
                perms += agentmod.READONLY_RULES
            else:  # nor does one that may not edit (Red Team, a Reviewer): its subagents may run, never edit
                lead = agentmod.get_agent(parent.get("agent"), e.settings())
                if perm.decide([*perms, *lead.permissions], "edit", ["*"]) == "deny":
                    perms += agentmod.NOEDIT_RULES
            kw = dict(title=title, agent=aid, model=agent.model or parent.get("model"), parent_id=ctx.session_id, permissions=perms)
            if input.get("worktree"):
                try:
                    child = await e.create_worktree_session(ctx.directory, project=parent.get("project") or ctx.directory, **kw)
                    wt = e._afh(child["id"]).get("worktree") or {}
                    wt_note = f"\nWorktree: {wt.get('path')} on branch {wt.get('branch')} (merge it with: git merge {wt.get('branch')})"
                except wtmod.GitError as err:
                    return ToolResult(text=f"Could not create a worktree for the {word}: {err}", is_error=True)
            else:
                child = e.create_session(ctx.directory, **kw)
        msg = {"id": new_id("msg"), "type": "user", "text": str(input.get("prompt", "")), "time": {"created": now_ms()}}
        e.store.add_message(child["id"], msg)
        e.publish(event("session.inbox.enqueued", child["id"], inboxID=msg["id"], item={"type": "user", "payload": {"text": msg["text"]}, "delivery": "steer"}))
        e.publish(event("session.inbox.delivered", child["id"], inboxID=msg["id"]))
        run = e.start_run(child)
        meta = {"sessionID": child["id"], "agent": aid, "name": agent.name, "kind": "delegate" if self.leader else "subagent"}
        if input.get("background"):
            async def notify() -> None:
                try:
                    await run.task
                except BaseException:  # noqa: BLE001 - the report below says what happened
                    pass
                report, failed = self._report(child["id"])
                verb = "failed" if failed else "finished"
                e.store.add_message(ctx.session_id, {"id": new_id("msg"), "type": "synthetic",
                                                     "text": f"The {agent.name} {word} {verb} (sessionID: {child['id']}):\n\n{report}", "time": {"created": now_ms()}})
                if not e.is_running(ctx.session_id):
                    e.start_run(e.store.get_session(ctx.session_id))
            asyncio.create_task(notify())
            return ToolResult(text=f"<subagent sessionID=\"{child['id']}\" state=\"running\">Started in the background. You'll get its report as a new message.{wt_note}</subagent>",
                              metadata={**meta, "status": "running"})
        try:
            await run.task
        except asyncio.CancelledError:
            e.interrupt(child["id"])
            raise
        report, failed = self._report(child["id"])
        state = "failed" if failed else "completed"
        text = f"<subagent sessionID=\"{child['id']}\" state=\"{state}\">\n{report}{wt_note}\n</subagent>"
        if failed:
            text += (f"\nThe {word} stopped before finishing. Continue it with sessionID {child['id']} (it keeps its work so far), "
                     "start a new one, or do the rest yourself.")
        return ToolResult(text=text, is_error=failed, metadata={**meta, "status": state})

    def _report(self, sid: str) -> tuple[str, bool]:
        """Its final words, and whether it stopped on an error."""
        for m in reversed(self.engine.store.list_messages(sid)):
            if m.get("type") == "assistant":
                text = "\n\n".join(p.get("text", "") for p in m.get("content", []) if p.get("type") == "text" and p.get("text"))
                if m.get("error"):
                    return f"Stopped on an error: {m['error'].get('message', '')}\n\n{text}".strip(), True
                if text:
                    return text, False
        return "(it finished without writing a report)", False


engine = Engine()
