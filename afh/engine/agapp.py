"""Your Google AI plan in AFH, through the official Antigravity app on this computer.

The same shape as the Claude subscription (engine/claudecode.py):

* the program is the user's own Antigravity, installed from Google, never changed;
* the user signs in inside Antigravity's own window, on Google's own page. AFH never sees, reads, copies or stores the
  sign-in: it only asks Antigravity's service whether someone is signed in;
* AFH talks to Antigravity's own local service (the one its window and its ``agentapi`` use), on this computer only,
  for the user's own threads: it starts a conversation in the thread's folder, sends the user's messages, reads every
  step back, and answers Antigravity's permission questions from the thread's own rules.

When the Antigravity window is not open, AFH starts the same service on its own (no window), exactly as the app starts
it. That service is a program of its own: closing AFH does not stop work that is under way, and AFH shows what was done
when it comes back.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, AsyncIterator
from urllib.parse import quote

import httpx

from .runner import Interrupted, ProviderError, Run, _attached_at
from .types import ChatRequest, ModelInfo, PermissionDenied, ProviderConfig, event, new_id, now_ms

log = logging.getLogger("afh.agapp")

PROVIDER_ID = "antigravity-app"
KIND = "antigravity-app"
DOWNLOAD = "https://antigravity.google/download"
LS = "exa.language_server_pb.LanguageServerService"
CS = "product.v1.ConversationService"
SOURCE = "CORTEX_TRAJECTORY_SOURCE_AGENT_API"
ASK_FIRST = "AGENT_PERMISSION_PRESET_REQUEST_REVIEW"  # every action comes to AFH, whose rules answer it
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
_EFFORT_ID = re.compile(r"^(.+)-(none|minimal|low|medium|high|xhigh|max)$")
_EFFORT_NAME = re.compile(r"\s*\((none|minimal|low|medium|high|x-?high|max)\)\s*$", re.IGNORECASE)
POLL = 0.6
IDLE_STOP = 15 * 60  # AFH's own Antigravity service rests after this long with nothing to do


class AgError(RuntimeError):
    pass


# ---- the program ---------------------------------------------------------------------------------


def _home_dir() -> Path:
    from .. import store as appstore

    d = Path(appstore.AFH_DIR) / "antigravity"
    d.mkdir(parents=True, exist_ok=True)
    return d


def data_dir() -> Path:
    """Antigravity's own data folder (conversations, the discovery files of its running service)."""
    return Path(os.environ.get("AFH_ANTIGRAVITY_DATA") or Path.home() / ".gemini" / "antigravity")


def install_dir() -> Path | None:
    given = os.environ.get("AFH_ANTIGRAVITY_DIR")
    if given:
        return Path(given)
    home = Path.home()
    if sys.platform == "win32":
        places = [Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "Programs" / "antigravity",
                  Path(os.environ.get("ProgramFiles") or "C:/Program Files") / "Antigravity"]
    elif sys.platform == "darwin":
        places = [Path("/Applications/Antigravity.app/Contents"), home / "Applications" / "Antigravity.app" / "Contents"]
    else:
        places = [Path("/usr/share/antigravity"), Path("/opt/antigravity"), Path("/opt/Antigravity"), home / ".local" / "share" / "antigravity"]
    return next((p for p in places if (p / "resources" / "bin").is_dir() or (p / "Resources" / "bin").is_dir()), None)


def service_command() -> list[str] | None:
    """Antigravity's own service program, or None when Antigravity is not installed. AFH_ANTIGRAVITY_LS points tests at
    a stand-in (a .py file runs with this Python)."""
    given = os.environ.get("AFH_ANTIGRAVITY_LS")
    if given:
        return [sys.executable, given] if given.endswith(".py") else [given]
    base = install_dir()
    if not base:
        return None
    for bin_dir in (base / "resources" / "bin", base / "Resources" / "bin"):
        if bin_dir.is_dir():
            found = sorted(p for p in bin_dir.iterdir() if p.name.startswith("language_server") and p.is_file())
            if found:
                return [str(found[0])]
    return None


def app_version() -> str:
    base = install_dir()
    for f in ((base / "version") if base else None, (base / "resources" / "app" / "package.json") if base else None):
        try:
            if f and f.exists():
                text = f.read_text(encoding="utf-8").strip()
                if text.startswith("{"):
                    return str(json.loads(text).get("version") or "")
                return text.splitlines()[0].strip()
        except (OSError, ValueError):
            continue
    return ""


def open_app() -> bool:
    """Antigravity's own window, where the user signs in with Google (AFH never sees that page)."""
    base = install_dir()
    try:
        if sys.platform == "win32":
            exe = base / "Antigravity.exe" if base else None
            if exe and exe.exists():
                subprocess.Popen([str(exe)], close_fds=True, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
                return True
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-a", "Antigravity"])
            return True
        else:
            found = shutil.which("antigravity")
            if found and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
                subprocess.Popen([found], start_new_session=True)
                return True
    except OSError as err:
        log.info("antigravity window: %s", err)
    return False


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# ---- the service ---------------------------------------------------------------------------------


class Service:
    """Antigravity's local service: the one its window runs, or AFH's own windowless copy of it."""

    def __init__(self, port: int, token: str, pid: int = 0, own: bool = False):
        self.port, self.token, self.pid, self.own = port, token, pid, own

    async def call(self, svc: str, method: str, body: dict | None = None, timeout: float = 30) -> dict:
        url = f"http://127.0.0.1:{self.port}/{svc}/{method}"
        headers = {"Content-Type": "application/json", "Connect-Protocol-Version": "1", "x-antigravity-csrf-token": self.token}
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as c:
                r = await c.post(url, content=json.dumps(body or {}), headers=headers)
        except httpx.HTTPError as err:
            raise AgError(f"Antigravity is not answering ({type(err).__name__})") from err
        if r.status_code != 200:
            try:
                said = str(r.json().get("message") or r.text)
            except ValueError:
                said = r.text
            raise AgError(said.split(" (error ID")[0][:400] or f"Antigravity said {r.status_code}")
        try:
            return r.json() if r.content else {}
        except ValueError:
            return {}

    async def alive(self) -> bool:
        try:
            await self.call(LS, "GetAuthStatus", timeout=4)
            return True
        except AgError:
            return False

    async def signed_in(self) -> bool:
        r = await self.call(LS, "GetAuthStatus", timeout=10)
        return bool((r.get("authResult") or {}).get("hasValidAuth"))


_lock: asyncio.Lock | None = None
_current: Service | None = None


def _state_file() -> Path:
    return _home_dir() / "service.json"


def _mine() -> Service | None:
    try:
        mine = json.loads(_state_file().read_text(encoding="utf-8"))
        if _pid_alive(int(mine.get("pid") or 0)):
            return Service(int(mine["port"]), str(mine["token"]), int(mine["pid"]), own=True)
    except (OSError, ValueError, KeyError):
        pass
    return None


def _found_services() -> list[Service]:
    """Services that are running: the Antigravity window's first (with its window open, Antigravity asks before it
    acts, and the question comes to AFH), then the one AFH started itself."""
    out: list[Service] = []
    mine = _mine()
    d = data_dir() / "daemon"
    files = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if d.is_dir() else []
    for f in files[:12]:
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
            pid, port, token = int(info.get("pid") or 0), int(info.get("httpPort") or 0), str(info.get("csrfToken") or "")
        except (OSError, ValueError, TypeError):
            continue
        if port and token and _pid_alive(pid) and not any(s.pid == pid for s in out) and not (mine and mine.pid == pid):
            out.append(Service(port, token, pid))
    if mine:
        out.append(mine)
    return out


def _spawn(cmd: list[str]) -> int:
    """Start the service as a program of its own (closing AFH does not stop it), its output into a log of AFH's."""
    log_file = open(_home_dir() / "service.log", "ab")
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": log_file, "stderr": log_file, "close_fds": True}
    try:
        if sys.platform == "win32":
            from ..cckeeper import _flags

            try:
                p = subprocess.Popen(cmd, creationflags=_flags(), **kw)
            except OSError:
                p = subprocess.Popen(cmd, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP, **kw)
        else:
            p = subprocess.Popen(cmd, start_new_session=True, **kw)
    finally:
        log_file.close()
    return p.pid


async def _start_own() -> Service:
    cmd = service_command()
    if not cmd:
        raise AgError("Antigravity is not installed on this computer")
    port, token = _free_port(), secrets.token_hex(16)
    version = app_version() or "1.0.0"
    args = [*cmd, "--standalone", "--override_ide_name", "antigravity", "--subclient_type", "hub", "--override_ide_version", version,
            "--override_user_agent_name", "antigravity", "--https_server_port", "0", "--http_server_port", str(port),
            "--csrf_token", token, "--app_data_dir", "antigravity",
            "--api_server_url", "https://generativelanguage.googleapis.com", "--cloud_code_endpoint", "https://daily-cloudcode-pa.googleapis.com",
            "--persistent_mode"]
    pid = _spawn(args)
    svc = Service(port, token, pid, own=True)
    for _ in range(80):
        await asyncio.sleep(0.25)
        if await svc.alive():
            tmp = _state_file().with_suffix(".tmp")
            tmp.write_text(json.dumps({"pid": pid, "port": port, "token": token, "at": time.time()}), encoding="utf-8")
            os.replace(tmp, _state_file())
            return svc
        if not _pid_alive(pid):
            break
    stop_service(svc)
    raise AgError("Antigravity's service did not start")


async def service(start: bool = True) -> Service | None:
    """A running Antigravity service to talk to: the window's when it is open, otherwise AFH's own (started when
    `start`). Starting it spends nothing: no message is sent."""
    global _lock, _current
    if _lock is None:
        _lock = asyncio.Lock()
    async with _lock:
        if _current and _pid_alive(_current.pid) and not _current.own and await _current.alive():
            return _current
        for svc in _found_services():
            if await svc.alive():
                _current = svc
                return svc
        if not start:
            return None
        _current = await _start_own()
        return _current


def stop_service(svc: Service | None = None) -> bool:
    """Stop AFH's own service (never the window's). Its discovery file goes too."""
    global _current
    svc = svc or _current
    if not svc or not svc.own:
        return False
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(svc.pid), "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            os.kill(svc.pid, 15)
    except OSError:
        pass
    try:
        _state_file().unlink()
    except OSError:
        pass
    d = data_dir() / "daemon"
    for f in d.glob("ls_*.json") if d.is_dir() else []:
        try:
            if int(json.loads(f.read_text(encoding="utf-8")).get("pid") or 0) == svc.pid:
                f.unlink()
        except (OSError, ValueError):
            pass
    if _current is svc:
        _current = None
    return True


def rest_if_idle(engine: Any) -> bool:
    """Nothing runs on Antigravity: AFH's own service is stopped (the window's is never touched)."""
    if any(isinstance(r, AntigravityRun) for r in engine.runs.values()):
        return False
    return stop_service()


# ---- status, models and the plan's quota ----------------------------------------------------------


async def status() -> dict:
    cmd = service_command()
    if not cmd:
        return {"installed": False, "signedIn": False, "download": DOWNLOAD}
    out: dict = {"installed": True, "version": app_version(), "signedIn": False, "download": DOWNLOAD}
    try:
        svc = await service(start=True)
        signed = await svc.signed_in()
        if not signed and svc.own:
            # started before the user signed in in Antigravity's window: a fresh one reads the new sign-in
            stop_service(svc)
            svc = await service(start=True)
            signed = await svc.signed_in()
        out["signedIn"] = signed
        out["window"] = not svc.own
        if signed:
            got = await models(force=True, svc=svc)
            out["quota"] = _cached().get("quota") or {}
            out["models"] = len(got)
    except AgError as err:
        out["error"] = str(err)
    return out


def _cached() -> dict:
    try:
        return json.loads((_home_dir() / "models.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def group_models(resp: dict) -> tuple[list[dict], dict]:
    """Antigravity's agent models, one per model with its effort levels (``gemini-4-hydrogen-low``/``-high`` are one
    model, Hydrogen, at two efforts), and the plan's quota."""
    r = resp.get("response") or resp
    table = r.get("models") or {}
    order: list[str] = []
    for sort in r.get("agentModelSorts") or []:
        for g in sort.get("groups") or []:
            order += [str(x) for x in g.get("modelIds") or []]
    if not order:
        order = [k for k, m in table.items() if (m or {}).get("recommended")]
    default = str(r.get("defaultAgentModelId") or "")
    grouped: dict[str, dict] = {}
    quota: dict = {}
    for mid in order:
        m = table.get(mid) or {}
        if not m or m.get("disabled") or mid.endswith("-disabled"):
            continue
        hit = _EFFORT_ID.match(mid)
        base, effort = (hit.group(1), hit.group(2)) if hit else (mid, "")
        name = _EFFORT_NAME.sub("", str(m.get("displayName") or base)).strip()
        g = grouped.setdefault(base, {"id": base, "name": name, "ids": {}, "enums": {}, "context": int(m.get("maxTokens") or 1_000_000),
                                      "output": int(m.get("maxOutputTokens") or 65_536), "images": bool(m.get("supportsImages")),
                                      "provider": str(m.get("modelProvider") or "")})
        g["ids"][effort] = mid
        g["enums"][mid] = str(m.get("model") or "")
        if mid == default and effort:
            g["default"] = effort
        q = m.get("quotaInfo") or {}
        if q.get("remainingFraction") is not None:
            quota[base] = {"left": float(q["remainingFraction"]), "resets": str(q.get("resetTime") or "")}
    out = []
    for g in grouped.values():
        efforts = [e for e in EFFORTS if e in g["ids"]]
        g["efforts"] = efforts
        if efforts and not g.get("default"):
            g["default"] = "high" if "high" in efforts else efforts[-1]
        out.append(g)
    return out, quota


async def models(force: bool = False, svc: Service | None = None) -> list[dict]:
    have = _cached()
    if not force and have.get("models") and time.time() - float(have.get("at") or 0) < 6 * 3600:
        return have["models"]
    svc = svc or await service(start=True)
    got, quota = group_models(await svc.call(LS, "GetAvailableModels", timeout=30))
    if got:
        (_home_dir() / "models.json").write_text(json.dumps({"at": time.time(), "models": got, "quota": quota}, ensure_ascii=False), encoding="utf-8")
    return got or have.get("models") or []


def model_info(m: dict) -> ModelInfo:
    efforts = [e for e in m.get("efforts") or [] if e]
    return ModelInfo(id=str(m["id"]), name=str(m.get("name") or m["id"]), context=int(m.get("context") or 1_000_000),
                     output=int(m.get("output") or 65_536), tools=True, reasoning=True, variants=efforts,
                     input=["text", "image"] if m.get("images") else ["text"])


def pick(model_id: str, variant: str | None) -> tuple[str, str]:
    """(Antigravity's model id, its model code) for an AFH model and effort."""
    for m in _cached().get("models") or []:
        if m["id"] != model_id and model_id not in (m.get("ids") or {}).values():
            continue
        ids = m.get("ids") or {}
        if model_id in ids.values() and model_id != m["id"]:
            real = model_id
        else:
            effort = variant if variant in ids else (m.get("default") or "")
            real = ids.get(effort) or next(iter(ids.values()))
        return real, str((m.get("enums") or {}).get(real) or "")
    raise AgError(f"Antigravity has no model {model_id}")


def quota_line(q: dict) -> str:
    if not q:
        return ""
    left = min(float(v.get("left") or 0) for v in q.values())
    return f"{round(left * 100)}% left"


def folder_uri(path: str) -> str:
    p = str(Path(path).resolve()).replace("\\", "/")
    if re.match(r"^[A-Za-z]:", p):
        return "file:///" + p[0].lower() + "%3A" + quote(p[2:])
    return "file://" + quote(p)


def is_antigravity_app(provider: Any) -> bool:
    return getattr(getattr(provider, "config", None), "kind", "") == KIND


# ---- the provider ----------------------------------------------------------------------------------


class AntigravityAppProvider:
    """The models of the user's Google AI plan, as Antigravity lists them. A thread on one of them runs as
    AntigravityRun; `stream` is a plain answer for AFH's small helpers (one short conversation, deleted after)."""

    def __init__(self, config: ProviderConfig):
        self.config = config

    async def list_models(self) -> list[ModelInfo]:
        return [model_info(m) for m in await models(force=True)]

    async def stream(self, req: ChatRequest) -> AsyncIterator[dict]:
        try:
            svc = await service(start=True)
            real, code = pick(req.model, getattr(req, "variant", None))
            text = "\n\n".join(f"{'User' if m.role in ('user', 'tool') else 'Assistant'}: {m.text}" for m in req.messages if m.text)
            if req.system:
                text = f"{req.system}\n\n{text}"
            r = await svc.call(CS, "CreateConversation", {"title": "AFH", "model": real, "prompt": [{"text": text}]})
            cid = (r.get("conversation") or {}).get("id")
            try:
                for _ in range(600):
                    await asyncio.sleep(0.5)
                    st = ((await svc.call(CS, "GetConversation", {"conversationId": cid})).get("state") or {}).get("runState")
                    if st == "RUN_STATE_IDLE":
                        break
                steps = (await svc.call(LS, "GetCascadeTrajectorySteps", {"cascadeId": cid, "stepOffset": 0})).get("steps") or []
                said = [((s.get("plannerResponse") or {}).get("response") or "") for s in steps if str(s.get("type", "")).endswith("PLANNER_RESPONSE")]
                if said and said[-1]:
                    yield {"type": "text.delta", "text": said[-1]}
                yield {"type": "finish", "reason": "stop"}
            finally:
                try:
                    await svc.call(CS, "DeleteConversation", {"conversationId": cid})
                except AgError:
                    pass
        except AgError as err:
            yield {"type": "error", "message": str(err), "status": None, "kind": "auth", "response": ""}


# ---- Antigravity's tools as AFH's cards --------------------------------------------------------------

TOOLS: dict[str, tuple[str, dict[str, str]]] = {
    "run_command": ("shell", {"CommandLine": "command", "Cwd": "workdir", "toolSummary": "description"}),
    "view_file": ("read", {"AbsolutePath": "path", "StartLine": "offset", "EndLine": "end"}),
    "read_file": ("read", {"Path": "path", "StartLine": "offset", "EndLine": "end"}),
    "write_to_file": ("write", {"TargetFile": "path", "CodeContent": "content"}),
    "write_file": ("write", {"Path": "path", "Content": "content"}),
    "replace_file_content": ("edit", {"TargetFile": "path", "TargetContent": "oldString", "ReplacementContent": "newString"}),
    "multi_replace_file_content": ("edit", {"TargetFile": "path"}),
    "edit_file": ("edit", {"Path": "path", "Target": "oldString", "Replacement": "newString"}),
    "grep_search": ("grep", {"Query": "pattern", "SearchPath": "path", "Includes": "include"}),
    "list_dir": ("glob", {"DirectoryPath": "path"}),
    "search_web": ("websearch", {"query": "query"}),
    "read_url_content": ("webfetch", {"Url": "url"}),
}
FILE_KEYS = ("TargetFile", "Path", "AbsolutePath", "path", "file_path")
EDIT_TOOLS = {"write_to_file", "write_file", "replace_file_content", "multi_replace_file_content", "edit_file"}
QUIET_STEPS = ("USER_INPUT", "CHECKPOINT", "SYSTEM_MESSAGE", "EPHEMERAL_MESSAGE", "CONVERSATION_HISTORY")


def afh_name(name: str) -> str:
    return TOOLS[name][0] if name in TOOLS else name


def afh_input(name: str, args: dict) -> dict:
    if not isinstance(args, dict):
        return {}
    fields = TOOLS.get(name, ("", {}))[1]
    out = {fields.get(k, k): v for k, v in args.items() if k != "toolAction"}
    if name == "list_dir":
        out.setdefault("pattern", "*")
    return out


def _args(call: dict) -> dict:
    raw = call.get("argumentsJson") or call.get("args") or {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except ValueError:
            raw = {}
    return raw if isinstance(raw, dict) else {}


def _kind(step: dict) -> str:
    return str(step.get("type") or "").replace("CORTEX_STEP_TYPE_", "")


def _status(step: dict) -> str:
    return str(step.get("status") or "").replace("CORTEX_STEP_STATUS_", "")


def _finished(step: dict) -> bool:
    return _status(step) in ("DONE", "ERROR", "CANCELED", "CANCELLED", "INVALID", "HALTED", "SKIPPED")


def _output(step: dict) -> str:
    """What a tool step gave back, as text for the card."""
    kind = _kind(step)
    if kind == "CODE_ACTION":
        edit = ((step.get("codeAction") or {}).get("actionResult") or {}).get("edit") or {}
        stats = (step.get("codeAction") or {}).get("diffStats") or {}
        where = str(edit.get("absoluteUri") or "").rsplit("/", 1)[-1]
        did = "Created" if edit.get("createFile") else "Edited"
        return f"{did} {where}".strip() + (f" (+{stats.get('additions', 0)} -{stats.get('deletions', 0)})" if stats else "")
    if kind == "RUN_COMMAND":
        rc = step.get("runCommand") or {}
        full = str((rc.get("combinedOutput") or {}).get("full") or "")
        if "Command output:" in full:
            full = full.split("Command output:", 1)[1].strip("\r\n")
        return full or f"(exit {rc.get('exitCode')})"
    body = next((v for k, v in step.items() if k not in ("type", "status", "metadata", "requestedInteraction") and isinstance(v, dict)), {})
    for key in ("content", "output", "result", "text", "response", "summary"):
        v = body.get(key)
        if isinstance(v, str) and v:
            return v[:60_000]
    text = json.dumps(body, ensure_ascii=False)
    return text[:20_000] if text not in ("{}", "") else "(done)"


def _told_diff(step: dict) -> tuple[str, str | None, str] | None:
    """The change as Antigravity recorded it (the lines around it): for a file it changed before AFH could look."""
    edit = ((step.get("codeAction") or {}).get("actionResult") or {}).get("edit") or {}
    lines = ((edit.get("diff") or {}).get("unifiedDiff") or {}).get("lines") or []
    uri = str(edit.get("absoluteUri") or "")
    if not lines or not uri:
        return None
    from urllib.parse import unquote

    path = unquote(uri[len("file://"):]) if uri.startswith("file://") else uri
    if re.match(r"^/[A-Za-z]:", path):
        path = path[1:]
    old = [str(x.get("text") or "") for x in lines if not str(x.get("type") or "").endswith("INSERT")]
    new = [str(x.get("text") or "") for x in lines if not str(x.get("type") or "").endswith("DELETE")]
    return path, (None if edit.get("createFile") else "\n".join(old) + "\n"), "\n".join(new) + "\n"


def _error_text(step: dict) -> str:
    e = step.get("errorMessage") or (step.get("metadata") or {}).get("error") or {}
    if isinstance(e, dict):
        inner = e.get("error") if isinstance(e.get("error"), dict) else e
        return str(inner.get("userErrorMessage") or inner.get("shortError") or inner.get("message") or "Antigravity stopped with an error")
    return str(e or "Antigravity stopped with an error")


def classify(res: dict, args: dict) -> tuple[str, list[str], dict]:
    """An Antigravity permission question → the AFH action its rules know."""
    action = str(res.get("action") or "").lower()
    target = str(res.get("target") or "")
    if action in ("command", "run_command", "shell"):
        return "shell", [target], {"command": target}
    if any(w in action for w in ("write", "edit", "delete", "create")):
        return "edit", [target], {}
    if any(w in action for w in ("read", "view", "list")):
        return "read", [target or "*"], {}
    if any(w in action for w in ("url", "web", "browser", "fetch")):
        return "web", [target], {}
    if "mcp" in action:
        return "mcp", [target], {"input": args}
    return "tool", [action or "tool"], {"title": f"Antigravity wants to {action or 'act'}", "input": {"target": target, **args}}


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _rel(path: str, directory: str) -> str:
    try:
        return os.path.relpath(path, directory).replace("\\", "/")
    except ValueError:
        return path.replace("\\", "/")


# ---- the run ---------------------------------------------------------------------------------------


class AntigravityRun(Run):
    """One run of a thread on the Google AI plan: the user's own Antigravity does the work, AFH shows every step."""

    def __init__(self, engine: Any, session: dict):
        super().__init__(engine, session)
        self.svc: Service | None = None
        self.cascade = ""
        self.directory = session["location"]["directory"]
        self.coming_back = False  # AFH restarted while Antigravity worked: read on, send nothing
        self.detached = False
        self.seen = 0  # steps before this index are finished and shown
        self.shown: dict[int, dict] = {}  # step index -> what AFH shows for it {"msg", "text", "think", "status"}
        self.parts: dict[str, tuple[dict, dict]] = {}  # tool call id -> (message, part)
        self.before: dict[str, tuple[str, str | None]] = {}
        self.started_at: dict[str, float] = {}
        self.asked: dict[int, asyncio.Task] = {}
        self.base = 0  # steps there were before this run's message
        self.took = False  # Antigravity took this run's message (its step showed up)
        self.error: dict | None = None
        self.code = ""
        self.real = ""
        self.last_msg: dict | None = None
        self.rejected: set[str] = set()

    def detach(self) -> bool:
        """AFH is closing: Antigravity goes on in its own service; AFH shows the rest when it starts again."""
        if not self.cascade or self.abort.is_set():
            return False
        self.detached = True
        if self.task and not self.task.done():
            self.task.cancel()
        return True

    def keeps(self) -> bool:
        return bool(self.cascade)

    def _meta(self) -> dict:
        return dict(self.engine._afh(self.sid).get("antigravity") or {})

    def _save(self, **fields: Any) -> None:
        self.engine._patch_afh(self.sid, antigravity={**self._meta(), **fields})

    async def _call(self, svc: str, method: str, body: dict, timeout: float = 30) -> dict:
        try:
            return await self.svc.call(svc, method, body, timeout)
        except AgError as err:
            raise ProviderError({"message": str(err), "status": None, "kind": "stream", "response": ""}) from err

    def _opening(self, meta: dict) -> str:
        msgs = self.engine.store.list_messages(self.sid)
        upto = meta.get("upto")
        start = next((i + 1 for i, m in enumerate(msgs) if m["id"] == upto), None) if upto else None
        if start is None:
            start = max((i for i, m in enumerate(msgs) if m.get("type") == "assistant"), default=-1) + 1
        new = [m for m in msgs[start:] if m.get("type") == "user" or (m.get("type") in ("synthetic", "system") and m.get("text"))]
        text = self._words(new)
        earlier = msgs[:start]
        if not meta.get("cascade") and any(m.get("type") in ("user", "assistant") for m in earlier):
            from .core import transcript_of

            told = transcript_of(earlier)
            if told.strip():
                text = (("This conversation was going on before this one. What was said so far:\n\n" if meta.get("rewound")
                         else "This conversation started in AFH on another model. What was said so far:\n\n") + told[-120_000:]
                        + "\n\n(End of the earlier conversation.)\n\n" + text)
        if msgs:
            self._save(upto=msgs[-1]["id"])
        return text

    @staticmethod
    def _words(messages: list[dict]) -> str:
        out = []
        for m in messages:
            text = m.get("text", "")
            where = [w for w in (_attached_at(f) for f in m.get("files", []) or [] if isinstance(f, dict)) if w]
            if where:
                text = (text + "\n\n" if text else "") + "\n".join(f"[Attached file: {w}]" for w in where)
            if text:
                out.append(text)
        return "\n\n".join(out)

    async def _send(self, text: str) -> None:
        await self._ask_first()  # set again before each message: a new, still empty conversation does not keep it
        body = {"cascadeId": self.cascade, "items": [{"text": text}]}
        if self.code:
            body["cascadeConfig"] = {"plannerConfig": {"planModel": self.code, "requestedModel": {"model": self.code}}}
        await self._call(LS, "SendUserCascadeMessage", body)

    async def run(self) -> None:  # noqa: C901 - one loop over one conversation
        e = self.engine
        store = e.store
        self.emit("session.execution.started")
        store.touch(self.sid)
        failed = False
        self.step_saved = False
        try:
            agent = e.agent_for(self.session)
            self.agent = agent
            self.gate = e.gate_for(self.session, agent)
            self.ref = e.model_ref_for(self.session, agent)
            _, model = e.resolve_model(self.ref)
            from . import companion

            if companion.is_rafiq(e, self.session):
                raise ProviderError({"message": "Rafiq can't run on the Antigravity app: it is your own plan, for your own work. Pick another model for Rafiq; "
                                                "threads you open can still use it.", "status": None, "kind": "auth", "response": ""})
            if not service_command():
                raise ProviderError({"message": "Antigravity is not installed on this computer. Get it under Settings → Models → Antigravity app.",
                                     "status": None, "kind": "auth", "response": ""})
            try:
                self.svc = await service(start=True)
                signed = await self.svc.signed_in()
            except AgError as err:
                raise ProviderError({"message": str(err), "status": None, "kind": "stream", "response": ""}) from err
            if not signed:
                raise ProviderError({"message": "Antigravity is not signed in. Open it under Settings → Models → Antigravity app and sign in there.",
                                     "status": None, "kind": "auth", "response": ""})
            meta = self._meta()
            if meta.get("directory") and meta.get("directory") != self.directory:
                meta = {}  # a conversation works in one folder
            try:
                if not _cached().get("models"):
                    await models(force=True, svc=self.svc)
                self.real, self.code = pick(model.id, self.ref.get("variant"))
            except AgError as err:
                raise ProviderError({"message": str(err), "status": None, "kind": "stream", "response": ""}) from err
            self.cascade = str(meta.get("cascade") or "")
            self.seen = int(meta.get("seen") or 0)
            if self.coming_back:
                self._pick_up(meta)
                self._notice("resume", "AFH was closed — Antigravity kept working; here is what it did")
                self.took = True
                msgs = store.list_messages(self.sid)
                upto = meta.get("upto")
                after = next((i + 1 for i, m in enumerate(msgs) if m["id"] == upto), len(msgs)) if upto else len(msgs)
                self.queued.extend(m for m in msgs[after:] if m.get("type") == "user")
            else:
                text = self._opening(meta)
                if not self.cascade:
                    r = await self._call(LS, "StartCascade", {"source": SOURCE, "workspaceUris": [folder_uri(self.directory)]})
                    self.cascade = str(r.get("cascadeId") or "")
                    if not self.cascade:
                        raise ProviderError({"message": "Antigravity did not start a conversation", "status": None, "kind": "stream", "response": ""})
                    self.seen = 0
                    self._save(cascade=self.cascade, directory=self.directory, seen=0, rewound=None)
                pending = (await self._call(LS, "GetCascadeTrajectorySteps", {"cascadeId": self.cascade, "stepOffset": self.seen})).get("steps") or []
                self.base = self.seen + len(pending)
                if not text.strip():
                    text = "Continue."
                await self._send(text)
            self._save(running=True, model=self.real)
            if self.svc.own and not self.gate.bypass and not self._meta().get("toldWindow"):
                self._save(toldWindow=True)
                self._notice("permissions", "Antigravity's window is closed, so Antigravity acts under its own permission setting and AFH "
                                            "shows each action as it happens. Open Antigravity to have it ask you here first.")
            await self._follow()
            if self.abort.is_set():
                raise Interrupted()
            if self.error:
                raise ProviderError(self.error)
            self.emit("session.execution.succeeded")
        except (Interrupted, asyncio.CancelledError) as err:
            if isinstance(err, asyncio.CancelledError):
                if self.detached:  # AFH is closing: Antigravity goes on; this run is picked up on the next start
                    e.runs.pop(self.sid, None)
                    return
                if not self.abort.is_set():
                    raise
                asyncio.current_task().uncancel()
            await self._cancel()
            self._end_step()
            self._mark_interrupted()
            self.emit("session.execution.interrupted")
        except ProviderError as err:
            failed = True
            if self.msg and not self.msg.get("error"):
                self.msg["error"] = err.to_dict()
                self.msg.setdefault("time", {})["completed"] = now_ms()
                store.save_message(self.sid, self.msg)
            self.emit("session.execution.failed", error=err.to_dict())
            self._keep_failure(err.to_dict())
        except Exception as err:
            failed = True
            log.exception("antigravity run failed")
            self.emit("session.execution.failed", error={"type": type(err).__name__, "message": str(err)})
            self._keep_failure({"type": type(err).__name__, "message": str(err)})
        finally:
            for t in list(self.asked.values()):
                t.cancel()
            if not self.detached:
                if self.cascade:
                    self._save(running=False, seen=self.seen)
                store.touch(self.sid, idle=True)
            e.runs.pop(self.sid, None)
            for req in [r for r in e.pending.values() if r.session_id == self.sid]:
                req.reply("reject", "The run ended")
            if not self.detached:
                _rest_later(e)
        if self.queued and not self.abort.is_set() and not failed:
            e.start_run(self.session)
            return
        if not failed:
            await e.after_run(self.session)

    def _pick_up(self, meta: dict) -> None:
        """Back after AFH was closed: steps AFH had only half shown are taken away (they are shown again, whole), and
        tool cards still waiting for their result are found again."""
        store = self.engine.store
        at = int(meta.get("seenAt") or 0)
        for m in store.list_messages(self.sid):
            if m.get("type") != "assistant" or m.get("via") != "antigravity":
                continue
            if at and int((m.get("time") or {}).get("created") or 0) > at:
                store.delete_message(self.sid, m["id"])
                continue
            for p in m.get("content") or []:
                if p.get("type") == "tool" and (p.get("state") or {}).get("status") in ("running", "pending", "streaming"):
                    self.parts[str(p.get("id"))] = (m, p)
                    self.started_at[str(p.get("id"))] = time.time()

    async def _ask_first(self) -> None:
        """Antigravity asks before each action in this conversation (only this one: the user's own settings in
        Antigravity stay as they are), so every action meets the thread's rules in AFH."""
        try:
            await self._call(LS, "UpdateConversationAnnotations", {"cascadeId": self.cascade, "mergeAnnotations": True,
                                                                    "annotations": {"permissionPreset": ASK_FIRST}})
        except ProviderError as err:
            log.info("antigravity: ask-first not set: %s", err)

    async def _cancel(self) -> None:
        if self.svc and self.cascade:
            try:
                await self.svc.call(LS, "CancelCascade", {"cascadeId": self.cascade}, timeout=8)
            except AgError:
                pass

    async def _follow(self) -> None:
        """Read Antigravity's steps as they come, until the conversation is idle with every step finished."""
        quiet_since = time.time()
        idle_since = 0.0
        # what the last step said: after a tool's step Antigravity still owes its reply, and its run can read idle
        # for a moment in between, so the turn ends on a reply (or an error), or after a longer quiet
        tail = ""
        while True:
            if self.abort.is_set():
                raise Interrupted()
            steps = (await self._call(LS, "GetCascadeTrajectorySteps", {"cascadeId": self.cascade, "stepOffset": self.seen})).get("steps") or []
            for i, step in enumerate(steps):
                await self._show(self.seen + i, step)
                kind = _kind(step)
                if self.seen + i >= self.base and kind not in QUIET_STEPS and kind != "USER_INPUT":
                    calls = (step.get("plannerResponse") or {}).get("toolCalls")
                    tail = "error" if kind == "ERROR_MESSAGE" else "reply" if kind == "PLANNER_RESPONSE" and not calls else "tool"
            open_at = next((i for i, s in enumerate(steps) if not _finished(s)), len(steps))
            if open_at:
                self.seen += open_at
                self._save(seen=self.seen, seenAt=now_ms())
                for k in [k for k in self.shown if k < self.seen]:
                    self.shown.pop(k, None)
            if self.queued:
                notes = list(self.queued)
                self.take_notes()
                text = self._words(notes)
                if text:
                    await self._send(text)
                    self._save(upto=notes[-1]["id"])
                    quiet_since = time.time()
            state = ((await self._call(CS, "GetConversation", {"conversationId": self.cascade})).get("state") or {}).get("runState")
            idle = state in ("RUN_STATE_IDLE", None, "")
            if idle and open_at == len(steps) and not self.asked:
                # the light answer can say idle between two steps: the run's own status settles it
                full = await self._call(LS, "GetCascadeTrajectory", {"cascadeId": self.cascade}, timeout=60)
                idle = str(full.get("status") or "").endswith("IDLE") or not full.get("status")
                if not self._meta().get("trajectory") and (full.get("trajectory") or {}).get("trajectoryId"):
                    self._save(trajectory=full["trajectory"]["trajectoryId"])
            idle_since = (idle_since or time.time()) if idle else 0.0
            if idle and open_at == len(steps) and not self.asked and (tail != "tool" or time.time() - idle_since > 10):
                if self.took or time.time() - quiet_since > 45:
                    if not self.took:
                        self.error = {"message": "Antigravity did not take the message. Open Antigravity to check it is signed in, then try again.",
                                      "status": None, "kind": "stream", "response": ""}
                    break
            await asyncio.sleep(POLL)
        self._end_step()
        self._context()

    # ---- showing steps

    async def _show(self, idx: int, step: dict) -> None:
        kind, status = _kind(step), _status(step)
        if kind == "USER_INPUT":
            if idx >= self.base:
                self.took = True
            return
        if kind in QUIET_STEPS:
            return
        if kind == "PLANNER_RESPONSE":
            self._planner(idx, step)
            return
        if kind == "ERROR_MESSAGE":
            if idx >= self.base and idx not in self.shown:
                self.shown[idx] = {"status": status}
                said = _error_text(step)
                self.error = {"message": said, "status": None, "kind": "stream", "response": ""}
                self._notice("error", said)
            return
        tc = (step.get("metadata") or {}).get("toolCall") or {}
        tid = str(tc.get("id") or "")
        seen = self.shown.setdefault(idx, {})
        if tid and tid not in self.parts and tc.get("name"):
            msg = self.msg or self._new_step()
            self._tool_part(msg, tc)
        if status == "WAITING" and step.get("requestedInteraction") and idx not in self.asked and not seen.get("asked"):
            seen["asked"] = True
            self.asked[idx] = asyncio.create_task(self._answer(idx, step, tid))
            return
        if seen.get("status") == status:
            return
        seen["status"] = status
        if tid in self.parts and _finished(step):
            self._done(tid, step)
        elif tid in self.parts and status == "RUNNING" and kind == "RUN_COMMAND":
            msg, part = self.parts[tid]
            self.emit("session.tool.progress", assistantMessageID=msg["id"], id=tid, metadata={"live": _output(step)[-4000:]})

    def _planner(self, idx: int, step: dict) -> None:
        pr = step.get("plannerResponse") or {}
        shown = self.shown.get(idx)
        if shown is None:
            if idx >= self.base:
                self.took = True
            self.error = None  # it went on after an error it had: the error was not the end
            msg = self._new_step()
            shown = self.shown[idx] = {"msg": msg, "text": None, "think": None, "calls": set()}
        msg = shown["msg"]
        think = str(pr.get("thinking") or "")
        if think and shown["think"] is None:
            part = {"type": "reasoning", "text": "", "ordinal": 0, "time": {"created": now_ms()}}
            msg["content"].append(part)
            shown["think"] = part
            self.emit("session.reasoning.started", assistantMessageID=msg["id"], ordinal=0)
        if shown["think"] is not None and len(think) > len(shown["think"]["text"]):
            delta = think[len(shown["think"]["text"]):]
            shown["think"]["text"] = think
            self.emit("session.reasoning.delta", assistantMessageID=msg["id"], ordinal=0, delta=delta)
        said = str(pr.get("response") or pr.get("modifiedResponse") or "")
        if said and shown["text"] is None:
            if shown["think"] is not None and not shown["think"].get("time", {}).get("completed"):
                shown["think"]["time"]["completed"] = now_ms()
                self.emit("session.reasoning.ended", assistantMessageID=msg["id"], ordinal=0, text=shown["think"]["text"])
            part = {"type": "text", "text": "", "ordinal": 0}
            msg["content"].append(part)
            shown["text"] = part
            self.emit("session.text.started", assistantMessageID=msg["id"], ordinal=0)
        if shown["text"] is not None and len(said) > len(shown["text"]["text"]):
            delta = said[len(shown["text"]["text"]):]
            shown["text"]["text"] = said
            self.emit("session.text.delta", assistantMessageID=msg["id"], ordinal=0, delta=delta)
        for call in pr.get("toolCalls") or []:
            tid = str(call.get("id") or "")
            if tid and tid not in shown["calls"] and tid not in self.parts:
                shown["calls"].add(tid)
                self._tool_part(msg, call)
        self._tokens(msg, step)
        if _finished(step) and not shown.get("ended"):
            shown["ended"] = True
            if shown["think"] is not None and not shown["think"].get("time", {}).get("completed"):
                shown["think"]["time"]["completed"] = now_ms()
                self.emit("session.reasoning.ended", assistantMessageID=msg["id"], ordinal=0, text=shown["think"]["text"])
            if shown["text"] is not None:
                self.emit("session.text.ended", assistantMessageID=msg["id"], ordinal=0, text=shown["text"]["text"])
            self.last_msg = msg
            if not pr.get("toolCalls"):
                self._end_step()
        self.engine.store.save_message(self.sid, msg)

    def _tokens(self, msg: dict, step: dict) -> None:
        md = step.get("metadata") or {}
        u = md.get("modelUsage") or md.get("usage") or {}
        if not isinstance(u, dict) or not u:
            return
        def num(*keys: str) -> int:
            for k in keys:
                if u.get(k) is not None:
                    try:
                        return int(u[k])
                    except (TypeError, ValueError):
                        return 0
            return 0
        self.tokens = {"input": num("inputTokens", "promptTokens"), "output": num("outputTokens", "responseTokens"),
                       "reasoning": num("thinkingTokens", "thoughtsTokens"), "cache": {"read": num("cacheReadTokens", "cachedTokens"), "write": 0}}

    def _new_step(self) -> dict:
        self._end_step()
        msg = {"id": new_id("msg"), "type": "assistant", "agent": self.agent.id, "model": self.ref, "content": [],
               "time": {"created": now_ms(), "streamed": now_ms()}, "via": "antigravity"}
        self.engine.store.add_message(self.sid, msg)
        self.step_saved = True
        self.msg = msg
        self.tokens = {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
        self.emit("session.step.started", assistantMessageID=msg["id"], agent=self.agent.id, model=self.ref, started=msg["time"]["created"])
        return msg

    def _end_step(self) -> None:
        msg = self.msg
        if not msg or msg.get("time", {}).get("completed"):
            return
        tools = any(p.get("type") == "tool" for p in msg["content"])
        msg["tokens"] = getattr(self, "tokens", None) or {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
        msg["finish"] = "tool-calls" if tools else "stop"
        msg["time"]["completed"] = now_ms()
        self.engine.store.save_message(self.sid, msg)
        self.engine.add_usage(self.sid, msg["tokens"], None)  # the plan pays: no per-token cost
        self.emit("session.step.ended", assistantMessageID=msg["id"], finish=msg["finish"], tokens=msg["tokens"], cost=None)
        s = self.engine.store.get_session(self.sid) or {}
        self.emit("session.usage.updated", tokens=s.get("tokens"), cost=s.get("cost", 0))
        self.last_msg = msg

    def _tool_part(self, msg: dict, call: dict) -> None:
        name = str(call.get("name") or "tool")
        tid = str(call.get("id") or new_id("call"))
        args = _args(call)
        inp = afh_input(name, args)
        part = {"type": "tool", "id": tid, "name": afh_name(name), "state": {"status": "running", "input": inp, "metadata": {}},
                "time": {"created": now_ms()}, "ag": {"name": name}}
        msg["content"].append(part)
        self.parts[tid] = (msg, part)
        self.started_at[tid] = time.time()
        self.emit("session.tool.input.started", assistantMessageID=msg["id"], id=tid, name=part["name"])
        self.emit("session.tool.input.ended", assistantMessageID=msg["id"], id=tid, text=json.dumps(inp, ensure_ascii=False))
        self.emit("session.tool.called", assistantMessageID=msg["id"], id=tid, input=inp, executed=False)
        if name in EDIT_TOOLS:
            path = next((str(args[k]) for k in FILE_KEYS if args.get(k)), "")
            if path:
                full = path if os.path.isabs(path) else os.path.join(self.directory, path)
                self.before[tid] = (full, _read(full) if os.path.exists(full) else None)
                try:
                    self.engine.snapshots_for(self.sid, msg["id"]).record(full)  # undo puts it back
                except Exception:
                    log.debug("snapshot", exc_info=True)
        self.engine.store.save_message(self.sid, msg)

    def _done(self, tid: str, step: dict) -> None:
        msg, part = self.parts[tid]
        if part["state"].get("status") in ("completed", "error"):
            return
        meta: dict = {"via": "antigravity"}
        if tid in self.started_at:
            meta["duration_ms"] = int((time.time() - self.started_at.pop(tid)) * 1000)
        status = _status(step)
        out = [{"type": "text", "text": _output(step)}]
        from .tools.files import make_diff

        if tid in self.before:
            full, old = self.before.pop(tid)
            new = _read(full) if os.path.exists(full) else None
            if new != old:
                meta["files"] = [make_diff(_rel(full, self.directory), old, new).to_dict()]
        if "files" not in meta and _kind(step) == "CODE_ACTION":
            told = _told_diff(step)
            if told:
                path, old, new = told
                meta["files"] = [make_diff(_rel(path, self.directory), old, new).to_dict()]
        if status == "DONE":
            part["state"] = {"status": "completed", "input": part["state"].get("input") or {}, "content": out, "metadata": meta}
            self.emit("session.tool.success", assistantMessageID=msg["id"], id=tid, content=out, metadata=meta, executed=True)
        else:
            said = _error_text(step) if step.get("errorMessage") else (out[0]["text"] or f"Antigravity: {status.lower()}")
            if tid in self.rejected:
                meta["rejected"] = True
            part["state"] = {"status": "error", "input": part["state"].get("input") or {}, "content": out, "metadata": meta,
                             "error": {"type": "ToolError", "message": said[:500]}}
            self.emit("session.tool.failed", assistantMessageID=msg["id"], id=tid, error=part["state"]["error"], content=out, metadata=meta, executed=True)
        self.engine.store.save_message(self.sid, msg)

    def _context(self) -> None:
        last = self.last_msg
        if not last:
            return
        tk = last.get("tokens") or {}
        used = int(tk.get("input") or 0) + int((tk.get("cache") or {}).get("read") or 0) + int(tk.get("output") or 0)
        if used:
            try:
                _, model = self.engine.resolve_model(self.ref)
                top = int(model.context or 0)
            except Exception:
                top = 0
            last["context"] = {"used": used, "max": top}
            self.engine.store.save_message(self.sid, last)
            self.emit("session.context", assistantMessageID=last["id"], used=used, max=top)

    # ---- Antigravity's questions

    async def _answer(self, idx: int, step: dict, tid: str) -> None:
        ri = step.get("requestedInteraction") or {}
        try:
            if "permission" in ri:
                perm = ri.get("permission") or {}
                args = ((step.get("generic") or {}).get("args")) or _args((step.get("metadata") or {}).get("toolCall") or {})
                action, resources, meta = classify(perm.get("resource") or {}, args if isinstance(args, dict) else {})
                meta = {**meta, "via": "antigravity"}
                if perm.get("actionDescription"):
                    meta.setdefault("description", str(perm["actionDescription"]))
                if tid and tid in self.parts:
                    meta["toolCallID"] = tid
                answer: dict = {"allow": True, "scope": "PERMISSION_SCOPE_ONCE"}
                try:
                    await self.gate.require(action, resources, meta)
                except PermissionDenied as err:
                    answer = {"allow": False, "scope": "PERMISSION_SCOPE_ONCE", "userDenyInstruction": err.message or "The user did not allow this."}
                    self.rejected.add(tid)
                await self._interact(idx, step, {"permission": answer})
            elif "askQuestion" in ri:
                await self._interact(idx, step, {"askQuestion": await self._question(ri.get("askQuestion") or {})})
            else:
                what = next(iter(ri.keys()), "something")
                self._notice("waiting", f"Antigravity is waiting for something AFH can't answer here ({what}). Open Antigravity to answer it.")
        except asyncio.CancelledError:
            return
        except Exception as err:
            log.exception("antigravity question")
            self._notice("error", f"AFH could not answer Antigravity's question: {err}")
        finally:
            self.asked.pop(idx, None)

    async def _interact(self, idx: int, step: dict, what: dict) -> None:
        info = (step.get("metadata") or {}).get("sourceTrajectoryStepInfo") or {}
        trajectory = str(info.get("trajectoryId") or self._meta().get("trajectory") or "")
        if not trajectory:
            t = await self._call(LS, "GetCascadeTrajectory", {"cascadeId": self.cascade}, timeout=60)
            trajectory = str((t.get("trajectory") or {}).get("trajectoryId") or "")
            self._save(trajectory=trajectory)
        await self._call(LS, "HandleCascadeUserInteraction", {"cascadeId": self.cascade, "interaction": {
            "trajectoryId": trajectory, "stepIndex": idx, **what}})

    async def _question(self, spec: dict) -> dict:
        from . import questions as qmod

        entries = next((v for v in spec.values() if isinstance(v, list) and v and isinstance(v[0], dict) and "question" in v[0]), [])
        raw = [{"question": str(q.get("question") or ""), "header": "Antigravity",
                "options": [{"label": str(o.get("text") or o.get("id") or "")} for o in q.get("options") or []],
                "multiple": bool(q.get("isMultiSelect"))} for q in entries]
        qs = qmod.clean(raw)
        decision, _, answers = await self.gate.ask_user("question", {"title": "Antigravity has a question", "questions": qs})
        out = []
        _, norm = qmod.report(qs, answers or []) if answers else (None, [])
        for q, a in zip(entries, norm or [{} for _ in entries]):
            picked = set((a or {}).get("selected") or [])
            ids = [str(o.get("id")) for o in q.get("options") or [] if str(o.get("text") or o.get("id") or "") in picked]
            out.append({**q, "selectedOptionIds": ids, "writeInResponse": str((a or {}).get("other") or ""),
                        "skipped": decision == "reject" or not answers})
        key = next((k for k, v in spec.items() if v is entries), "entries")
        return {key: out}


_resting: asyncio.Task | None = None


def _rest_later(engine: Any) -> None:
    """AFH's own service stops after a while with nothing to do (the window's is never touched)."""
    global _resting
    if _current is None or not _current.own:
        return
    if _resting and not _resting.done():
        _resting.cancel()

    async def later():
        await asyncio.sleep(IDLE_STOP)
        rest_if_idle(engine)

    try:
        _resting = asyncio.get_running_loop().create_task(later())
    except RuntimeError:
        pass


def reattach_all(engine: Any) -> list[str]:
    """After AFH restarts: threads Antigravity was still working on are followed again from where AFH stopped reading."""
    back: list[str] = []
    for sid in engine.store.unfinished_sessions(now_ms() - 24 * 3600 * 1000):
        if sid in engine.runs:
            continue
        session = engine.store.get_session(sid)
        meta = (engine._afh(sid).get("antigravity") or {}) if session else {}
        if not session or not meta.get("running") or not meta.get("cascade"):
            continue
        run = AntigravityRun(engine, session)
        run.coming_back = True
        engine.runs[sid] = run
        run.task = asyncio.ensure_future(run.run())
        run.task.add_done_callback(run.ended)
        back.append(sid)
    return back
