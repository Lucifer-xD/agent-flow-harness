"""HTTP + SSE API that the AFH UI talks to. Everything runs on the AFH Engine in this process."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import re
import shlex
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.responses import Response as FastResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, cloud, devapi, remote, skills_store, store, transfer
from .engine import agents as agentmod
from .engine import memory as memmod
from .engine import config as provcfg
from .engine import connectors
from .engine import migrate
from .engine.core import engine
from .engine.plugins import HOST as plugins
from .engine.plugins import installer as plugin_installer
from .engine.providers.catalog import STATIC_MODELS, entries as catalog_entries
from .engine.types import ChatMessage, ChatRequest

log = logging.getLogger("afh.api")
WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = FastAPI(title="Agent Flow Harness API", version=__version__, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json",
              description="The local API of Agent Flow Harness. Authenticate with an API key from Settings → Developer: `Authorization: Bearer afh_…`.")

# The API can run commands (MCP servers, shell) and write files, so only the AFH window may call it:
# a per-launch token blocks other local pages, and the Host check blocks DNS rebinding.
ACCESS = {"token": None, "hosts": set(), "port": None}
PUBLIC_PATHS = {"/api/remote/login", "/api/remote/ping"}
IDENT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


@app.on_event("startup")
async def _startup() -> None:
    if engine.loop is None:  # the remote listener shares the app; only the first loop owns the engine
        asyncio.create_task(engine.start())


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.url.path not in PUBLIC_PATHS:
        token = request.headers.get("x-afh-token") or request.query_params.get("token")
        auth = request.headers.get("authorization") or ""
        if not token and auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        server = request.scope.get("server") or ("", 0)
        via_remote = remote.state["port"] and server[1] == remote.state["port"]
        if via_remote:
            if token not in remote.state["tokens"]:
                return JSONResponse({"error": "unauthorized", "remote": True}, status_code=401)
        else:
            # the host check stops a web page from reaching AFH by a name of its own (DNS rebinding); an API key can't
            # come from such a page, and through an SSH line (a Rafiq on a server) the name is the far end's own
            if ACCESS["hosts"] and request.headers.get("host") not in ACCESS["hosts"] and not devapi.check(token):
                return JSONResponse({"error": "forbidden host"}, status_code=403)
            if ACCESS["token"] and token != ACCESS["token"] and token not in remote.state["tokens"] and not devapi.check(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        response = await call_next(request)
    except Exception as exc:  # every failure becomes a JSON error the UI can show
        return error_response(exc)
    if not request.url.path.startswith("/api/"):
        # The UI files: always revalidate (cheap on localhost), so an update is never hidden by a cached copy.
        response.headers["Cache-Control"] = "no-cache"
    return response


def error_response(exc: Exception) -> JSONResponse:
    if isinstance(exc, skills_store.SkillsError):
        status = exc.status or 502
    elif isinstance(exc, KeyError):
        status = 404
    elif isinstance(exc, ValueError):
        status = 400
    elif not engine.ready.is_set():
        return JSONResponse({"error": "The engine is restarting — try again in a moment"}, status_code=503)
    else:
        status = 500
        log.exception("request failed")
    message = f"Not found: {exc}" if isinstance(exc, KeyError) else str(exc).split("\n")[0][:500]
    return JSONResponse({"error": message}, status_code=status)


def restart_soon() -> dict:
    asyncio.run_coroutine_threadsafe(engine.restart(), engine.loop)
    return {"ok": True, "restarting": True}


def model_ref(m: dict | str | None) -> dict | None:
    if isinstance(m, str):  # "provider/model" (scripts and the SDKs)
        pid, _, mid = m.partition("/")
        m = {"providerID": pid, "id": mid} if mid else None
    if not m or not m.get("id") or not m.get("providerID"):
        return None
    out = {"id": m["id"], "providerID": m["providerID"]}
    if m.get("variant"):
        out["variant"] = m["variant"]
    return out


def session_or_404(sid: str) -> dict:
    s = engine.store.get_session(sid)
    if not s:
        raise KeyError(sid)
    return s


# ---- app state -------------------------------------------------------------


def models_payload() -> dict:
    names = {pid: p.get("name") or pid for pid, p in provcfg.load()["providers"].items()}
    return {"models": engine.list_models(), "defaultModel": engine.default_model(), "providerNames": names}


def agents_payload() -> list[dict]:
    return [a.to_dict() for a in agentmod.all_agents()]


@app.get("/api/bootstrap")
async def bootstrap():
    settings = store.load_settings()
    out: dict[str, Any] = {"version": __version__, "settings": settings, "ready": engine.ready.is_set(), "error": engine.error, "engine": "afh"}
    for _ in range(600):  # the engine starts in the background; wait up to a minute
        if engine.ready.is_set():
            break
        await asyncio.sleep(0.1)
    out.update(models_payload(), agents=agents_payload(), ready=engine.ready.is_set(), error=engine.error)
    out["providersConfigured"] = bool(provcfg.load()["providers"])
    out["plugins"] = plugins.ui()  # what the window loads from the plugins that are on
    out["safeMode"] = plugins_safe()
    out["migration"] = {**migrate.available(), "done": bool(((settings.get("migration") or {}).get("opencode") or {}).get("done"))}
    return out


@app.get("/api/settings")
def get_settings():
    return store.load_settings()


@app.put("/api/settings")
def put_settings(patch: dict = Body(...)):
    saved = store.save_settings(patch)
    if isinstance(patch.get("voice"), dict) and "chatgptOnly" in patch["voice"]:
        engine.publish({"type": "model.updated", "data": {}})  # ChatGPT's models leave or come back to every picker
    return saved


# ---- projects ----------------------------------------------------------------


def projects_root() -> Path:
    """Where a project made by its name alone goes: the folder in Settings, or Projects in the user's home."""
    given = str(store.load_settings().get("projectsRoot") or "").strip()
    return Path(given).expanduser() if given else Path.home() / "Projects"


@app.post("/api/projects")
def add_project(body: dict = Body(...)):
    """Add a folder as a project by its ``path``, or make a new one from a ``name`` alone (from a phone, where a
    whole path is a pain to type): the folder is made in projects_root(), and one that is already there is reused."""
    name = " ".join(str(body.get("name") or "").split())
    if name and not body.get("path"):
        if len(name) > 80 or name.startswith(".") or name.endswith(".") or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
            raise ValueError("Give the project a plain name: no slashes or special marks")
        path = (projects_root() / name).resolve()
        path.mkdir(parents=True, exist_ok=True)
    else:
        path = Path(body["path"]).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"Not a folder: {path}")
    settings = store.load_settings()
    projects = [p for p in settings["projects"] if p != str(path)]
    projects.insert(0, str(path))
    return store.save_settings({"projects": projects, "lastProject": str(path)})


@app.delete("/api/projects")
def remove_project(body: dict = Body(...)):
    settings = store.load_settings()
    projects = [p for p in settings["projects"] if p != body["path"]]
    last = settings["lastProject"] if settings["lastProject"] in projects else (projects[0] if projects else None)
    return store.save_settings({"projects": projects, "lastProject": last})


# ---- models & agents -----------------------------------------------------------


@app.get("/api/models")
def get_models():
    return models_payload()


@app.post("/api/models/visibility")
def model_visibility(body: dict = Body(...)):
    """Hide or show models in the picker. No restart: the engine re-reads its config."""
    provcfg.set_hidden(body.get("changes") or [])
    engine.reload_providers()
    engine.publish({"type": "model.updated", "data": {}})
    return {"ok": True}


@app.post("/api/models/refresh")
async def models_refresh():
    from .engine import modelsdev

    await modelsdev.refresh(force=True)
    await engine.refresh_models()
    return models_payload()


@app.get("/api/agents")
def get_agents():
    return agents_payload()


@app.post("/api/agents")
def save_agent(body: dict = Body(...)):
    agent_id = body["id"].strip().lower()
    if not IDENT.match(agent_id):
        raise ValueError("Agent id must be lowercase letters, numbers, - or _")
    settings = store.load_settings()
    if agent_id in {store.LEADER_ID, "build", "plan", "redteam"} or any(d.get("id") == agent_id for d in settings["delegation"].get("delegates", [])):
        raise ValueError("That id is taken by a built-in mode or a delegate")
    entry: dict[str, Any] = {"mode": body.get("mode", "primary"), "name": body.get("name") or agent_id.title()}
    for key in ("description", "system", "color"):
        if body.get(key):
            entry[key] = body[key]
    if body.get("model"):
        entry["model"] = body["model"]  # "provider/model" or a ref
    if body.get("readonly"):
        entry["readonly"] = True
    agents = dict(settings.get("agents") or {})
    agents[agent_id] = entry
    store.save_settings({"agents": agents})
    engine.publish({"type": "agent.updated", "data": {}})
    return {"ok": True, "agents": agents_payload()}


@app.delete("/api/agents/{agent_id}")
def delete_agent(agent_id: str):
    settings = store.load_settings()
    agents = {k: v for k, v in (settings.get("agents") or {}).items() if k != agent_id}
    store.replace_setting("agents", agents)
    engine.publish({"type": "agent.updated", "data": {}})
    return {"ok": True, "agents": agents_payload()}


# ---- files (for the live view) ---------------------------------------------------------


def _project_path(path: str) -> Path:
    """A path inside one of the user's project folders (or AFH's worktrees), or an error."""
    target = Path(path).expanduser().resolve()
    roots = [Path(p).resolve() for p in store.load_settings().get("projects", [])] + [(store.AFH_DIR / "worktrees").resolve(), plugin_installer.plugins_dir().resolve()]
    if not any(target == r or r in target.parents for r in roots):
        raise ValueError("That file is outside your project folders")
    return target


@app.get("/api/files/read")
def file_read(path: str):
    """Read a file inside one of the user's project folders (for the Live pane)."""
    target = _project_path(path)
    if not target.is_file():
        return {"content": None, "exists": False}
    with target.open("rb") as f:
        data = f.read(2_000_000)
    return {"content": data.decode("utf-8", "replace"), "exists": True, "size": target.stat().st_size, "binary": b"\0" in data[:8000]}


@app.get("/api/files/list")
def file_list(path: str):
    """What is in a folder of a project, folders first (the phone app's file browser)."""
    target = _project_path(path)
    if not target.is_dir():
        raise KeyError(path)
    entries = []
    with os.scandir(target) as it:
        for e in it:
            try:
                folder = e.is_dir()
                st = e.stat()
            except OSError:
                continue
            entries.append({"name": e.name, "path": str(target / e.name), "dir": folder, "size": 0 if folder else st.st_size, "modified": int(st.st_mtime * 1000)})
    entries.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    return {"path": str(target), "entries": entries[:2000]}


@app.get("/api/files/search")
def file_search(directory: str, q: str = "", limit: int = 40):
    """Files in a project whose name or path holds the words typed, best first (the phone app's @)."""
    from .engine.tools.files import SKIP_DIRS

    root = _project_path(directory)
    needle = q.strip().lower().replace("\\", "/")
    found: list[tuple[int, int, str]] = []
    seen = 0
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for n in names:
            seen += 1
            rel = os.path.relpath(os.path.join(base, n), root).replace("\\", "/")
            low = rel.lower()
            at = low.find(needle)
            if at >= 0:
                name = n.lower()
                found.append((0 if name.startswith(needle) else 1 if needle in name else 2, rel.count("/"), rel))
        if seen > 30_000 or (not needle and len(found) > 400):
            break
    found.sort()
    return {"files": [f[2] for f in found[: max(1, min(limit, 200))]]}


@app.get("/api/screen")
def screen(display: int = 0, edge: int = 1600):
    """A picture of this computer's screen, for the phone app's remote view. AFH's window says when it is being viewed."""
    import io

    if os.name != "nt":
        raise ValueError("Viewing the screen works on Windows only")
    from .engine.computer import win

    ds = win.displays()
    rects = [d.rect for d in ds] or [(lambda x, y, w, h: (x, y, x + w, y + h))(*win.virtual_screen())]
    display = display if 0 <= display < len(rects) else 0
    img = win.capture(rects[display])
    k = max(img.size) / max(400, min(edge, 2560))
    if k > 1:
        img = img.resize((max(1, round(img.size[0] / k)), max(1, round(img.size[1] / k))))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=70)
    engine.publish({"type": "screen.viewed", "data": {}})
    return FastResponse(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store", "X-AFH-Displays": str(len(rects))})


# ---- sessions ------------------------------------------------------------------


def with_running(s: dict) -> dict:
    running = engine.is_running(s["id"])
    # "waiting": it is open on your answer (an approval or a question), so a list can say so without opening it
    began = getattr(getattr(engine, "runs", {}).get(s["id"]), "began", None) if running else None
    return {**s, "running": running, "keeps": running and bool(getattr(engine, "keeps_running", lambda sid: False)(s["id"])),
            "since": int(began * 1000) if began else None,  # when this run began, for a clock beside it
            "waiting": running and any(r.session_id == s["id"] for r in engine.pending.values()),
            "paused": running and bool(getattr(engine, "is_paused", lambda sid: False)(s["id"]))}


def rafiqs(s: dict) -> bool:
    """Rafiq's own conversation (his chat, and the older ones he started afresh): it lives in his own screen, never in a
    list of threads."""
    return ((s.get("metadata") or {}).get("afh") or {}).get("origin") == "agent"


@app.get("/api/sessions")
def list_sessions(directory: str = "", archived: bool = False, limit: int = 200, rafiq: bool = False):
    # no directory: the newest threads across every project (the phone app's home list). Rafiq's own conversation is
    # left out unless asked for (rafiq=1: "is anything at work here", before an update restarts AFH).
    return [with_running(s) for s in engine.store.list_sessions(directory or None, archived=archived, limit=max(1, min(limit, 500)))
            if rafiq or not rafiqs(s)]


@app.get("/api/sessions/working")
def working_sessions():
    """The threads at work right now, in every project (the sidebar's "Working now"), the one that started last first.
    The agent's own conversation is left out: it has its own place in the sidebar."""
    out = []
    for sid in list(engine.runs):
        s = engine.store.get_session(sid)
        if not s or s.get("parentID") or s.get("archived") or rafiqs(s):
            continue
        out.append(with_running(s))
    return sorted(out, key=lambda s: s["time"].get("updated") or 0, reverse=True)


@app.post("/api/sessions")
async def create_session(body: dict = Body(...)):
    kw = dict(title=body.get("title") or None, agent=body.get("agent"), model=model_ref(body.get("model")), mode=body.get("mode"))
    if body.get("worktree"):
        from .engine import worktree as wtmod

        try:
            return await engine.create_worktree_session(body["directory"], name=str(body.get("worktreeName") or "")[:60] or None, **kw)
        except wtmod.GitError as err:
            raise ValueError(str(err)) from None
    return engine.create_session(body["directory"], **kw)


@app.get("/api/sessions/{sid}")
def get_session(sid: str):
    return with_running(session_or_404(sid))


@app.patch("/api/sessions/{sid}")
def update_session(sid: str, body: dict = Body(...)):
    session_or_404(sid)
    fields: dict[str, Any] = {}
    if "title" in body:
        fields["title"] = body["title"]
    if "archived" in body:
        fields["archived"] = bool(body["archived"])
    if "mode" in body:
        fields["mode"] = body["mode"]
    if ref := model_ref(body.get("model")):
        fields["model"] = ref
    if body.get("agent"):
        fields["agent"] = body["agent"]
    return engine.update_session(sid, **fields) if fields else session_or_404(sid)


@app.delete("/api/sessions/{sid}")
def delete_session(sid: str):
    return engine.delete_session(sid)


@app.post("/api/sessions/{sid}/fork")
def fork_session(sid: str, body: dict = Body(default={})):
    return engine.fork_session(sid, before=body.get("before"))


@app.get("/api/sessions/{sid}/messages")
def get_messages(sid: str):
    session_or_404(sid)
    # the model's encrypted reasoning (often tens of kB a step) is for the provider, not for the screen
    return [{k: v for k, v in m.items() if k != "replay"} if "replay" in m else m for m in engine.store.list_messages(sid)]


@app.post("/api/sessions/{sid}/prompt")
async def prompt(sid: str, body: dict = Body(...)):
    files = []
    for p in body.get("files", []):
        path = Path(p)
        entry: dict[str, Any] = {"uri": path.resolve().as_uri(), "name": re.sub(r"^\d{8}-\d{6}-[0-9a-f]{6}-", "", path.name)}
        if path.suffix.lower() in IMAGE_TYPES and path.is_file() and path.stat().st_size < 8_000_000:
            import base64

            mime = IMAGE_TYPES[path.suffix.lower()]
            entry["uri"] = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
            entry["mime"] = mime
        files.append(entry)
    out = await engine.prompt(sid, body["text"], files or None, agent=body.get("agent"), model=model_ref(body.get("model")))
    return {"ok": True, **({"command": out["command"]} if isinstance(out, dict) and isinstance(out.get("command"), str) else {})}


IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
UPLOAD_LIMIT = 25_000_000


def _uploads_dir() -> Path:
    d = store.AFH_DIR / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


@app.post("/api/uploads")
async def upload(request: Request):
    """Save a pasted or dropped file (an image from the clipboard has no path) and return its path."""
    import secrets
    import time

    data = await request.body()
    if not data:
        raise ValueError("Empty upload")
    if len(data) > UPLOAD_LIMIT:
        raise ValueError("That file is over 25 MB")
    from urllib.parse import unquote

    name = re.sub(r"[^\w.\- ]+", "_", unquote(request.headers.get("x-filename") or request.query_params.get("name") or "pasted.png")).strip(" .")[:80] or "pasted.png"
    folder = _uploads_dir()
    cutoff = time.time() - 30 * 86400  # uploads only matter while you're writing the message: keep a month
    for old in folder.iterdir():
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass
    path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}-{name}"
    path.write_bytes(data)
    return {"path": str(path), "name": name, "size": len(data)}


MEDIA_TYPES = {**IMAGE_TYPES, ".avif": "image/avif", ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime"}


MEDIA_CACHE_LIMIT = 300_000_000


async def _cached_media(url: str) -> Path:
    """A picture or video a reply links to, kept once it has been seen: links from image and video services often
    stop working after a while (signed for an hour or a day), and the chat should keep showing what was made."""
    import hashlib
    import ipaddress
    import time
    from urllib.parse import urlsplit

    import httpx

    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or host == "localhost" or host.endswith(".local"):
        raise KeyError(url)
    try:
        if not ipaddress.ip_address(host).is_global:
            raise KeyError(url)
    except ValueError:
        pass  # a name, not an address
    ext = (re.search(r"\.(png|jpe?g|gif|webp|avif|mp4|m4v|webm|mov)$", parts.path, re.I) or [None, None])[1]
    if not ext:
        raise KeyError(url)
    folder = store.AFH_DIR / "media-cache"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{hashlib.sha256(url.encode()).hexdigest()[:32]}.{ext.lower()}"
    if f.is_file():
        return f
    cutoff = time.time() - 60 * 86400  # kept two months after it was fetched
    for old in folder.iterdir():
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass
    part = f.with_suffix(f.suffix + ".part")
    got = 0
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(20, read=120)) as client:
            async with client.stream("GET", url) as r:
                kind = r.headers.get("content-type", "").split(";")[0].strip().lower()
                if r.status_code != 200 or not kind.startswith(("image/", "video/")) or kind == "image/svg+xml":
                    raise KeyError(url)
                with open(part, "wb") as out:
                    async for chunk in r.aiter_bytes():
                        got += len(chunk)
                        if got > MEDIA_CACHE_LIMIT:
                            raise KeyError(url)
                        out.write(chunk)
        part.replace(f)
    except httpx.HTTPError:
        raise KeyError(url) from None
    finally:
        part.unlink(missing_ok=True)
    return f


@app.get("/api/media")
async def media(path: str = "", dir: str = "", url: str = ""):
    """A picture or video a reply names by its path (absolute, or inside the thread's folder) or links to, shown in
    the chat."""
    if url:
        f = await _cached_media(url)
        return FileResponse(f, media_type=MEDIA_TYPES.get(f.suffix.lower(), "application/octet-stream"),
                            headers={"Cache-Control": "max-age=86400", "Content-Security-Policy": "default-src 'none'"})
    p = Path(path).expanduser()
    if not p.is_absolute() and dir:
        p = Path(dir) / p
    mime = MEDIA_TYPES.get(p.suffix.lower())
    if not mime or not p.is_file():
        raise KeyError(path)
    return FileResponse(p, media_type=mime, headers={"Cache-Control": "no-cache", "Content-Security-Policy": "default-src 'none'"})


@app.get("/api/image")
def image(path: str):
    """An image file for attachment thumbnails."""
    p = Path(path)
    mime = IMAGE_TYPES.get(p.suffix.lower())
    if not mime or not p.is_file():
        raise KeyError(path)
    return FileResponse(p, media_type=mime)


@app.get("/api/design/file")
def design_file(path: str):
    """A design mockup for the picker card: only HTML under a project's .afh/designs folder."""
    p = Path(path).resolve()
    parts = [x.lower() for x in p.parts]
    inside = any(parts[i] == ".afh" and parts[i + 1] == "designs" for i in range(len(parts) - 2))
    if p.suffix.lower() not in (".html", ".htm") or not inside or not p.is_file() or p.stat().st_size > 3 * 1024 * 1024:
        raise KeyError(path)
    return {"html": p.read_text(encoding="utf-8", errors="replace")}


@app.post("/api/transcribe")
async def transcribe(request: Request):
    """Speech to text for the mic button: ChatGPT's own dictation with your sign-in, or a Whisper-style endpoint (engine/voice.py)."""
    from .engine import voice

    data = await request.body()
    if not data:
        raise ValueError("No audio recorded")
    return {"text": await voice.transcribe(data, request.headers.get("content-type") or "audio/webm", store.load_settings())}


@app.post("/api/sessions/{sid}/pause")
async def pause_run(sid: str, body: dict = Body(default={})):
    """Pause a run between two steps ({"on": true}), or let it go on ({"on": false})."""
    ok = engine.pause(sid) if body.get("on", True) else engine.resume(sid)
    if not ok:
        return JSONResponse({"error": "Nothing is running in this thread"}, status_code=409)
    return {"sessionID": sid, "paused": engine.is_paused(sid)}


@app.post("/api/sessions/{sid}/interrupt")
async def interrupt(sid: str):
    engine.interrupt(sid)
    return {"ok": True}


@app.get("/api/sessions/{sid}/diff")
def session_diff(sid: str):
    session_or_404(sid)
    return engine.diff(sid)


@app.get("/api/sessions/{sid}/usage")
def session_usage(sid: str):
    session_or_404(sid)
    return engine.usage(sid)


@app.get("/api/sessions/{sid}/permissions")
def pending_permissions(sid: str):
    return [r.to_dict() for r in engine.pending.values() if r.session_id == sid]


@app.get("/api/permissions/{rid}")
def permission_here(rid: str):
    """Is request `rid` one this AFH is waiting on? Rafiq's page asks, to answer a session's step right here when
    the session runs on this very computer."""
    req = engine.pending.get(rid)
    if not req:
        raise KeyError(rid)
    return req.to_dict()


@app.post("/api/sessions/{sid}/permissions/{rid}")
async def reply_permission(sid: str, rid: str, body: dict = Body(...)):
    req = engine.pending.get(rid)
    if not req:
        raise KeyError(rid)
    req.reply(body["decision"], body.get("message"), body.get("answers"))
    return {"ok": True}


@app.get("/api/sessions/{sid}/harness")
def harness(sid: str):
    """Exactly what the model is told in this thread."""
    session = session_or_404(sid)
    agent = engine.agent_for(session)
    directory = session["location"]["directory"]
    system_messages = [{"text": m.get("text", ""), "sources": (m.get("metadata") or {}).get("instructionSources", [])}
                       for m in engine.store.list_messages(sid) if m.get("type") in ("system", "synthetic")]
    tools = []
    try:
        tools = [t.spec.name for t in engine.tools_for(session, agent)]
    except Exception as err:
        log.info("tools for harness: %s", err)
    return {
        "agent": agent.id,
        "model": session.get("model"),
        "systemPrompt": engine.system_prompt_for(session, agent),
        "agentPrompt": agent.system,
        "globalInstructions": store.read_text(store.GLOBAL_AGENTS_MD),
        "projectInstructions": store.read_text(Path(directory) / "AGENTS.md"),
        "memory": engine.read_memory(engine.memory_project(sid)),
        "memoryPath": str(memmod.path_for(engine.memory_project(sid))),
        "personalization": store.read_text(store.PERSONALIZATION_PATH),
        "systemMessages": system_messages,
        "permissions": session.get("permissions"),
        "tools": tools,
    }


@app.get("/api/sessions/{sid}/children")
def session_children(sid: str):
    return engine.store.list_sessions(parent_id=sid, limit=50)


# ---- context editing & undo ---------------------------------------------------------------


@app.get("/api/sessions/{sid}/context")
def session_context(sid: str):
    session_or_404(sid)
    return engine.context(sid)


@app.put("/api/sessions/{sid}/messages")
async def replace_messages(sid: str, body: dict = Body(...)):
    """Rewrite the thread's history (the context editor). The session keeps its id."""
    session_or_404(sid)
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("Nothing left in the thread")
    await engine.settle(sid)
    return engine.replace_messages(sid, messages)


@app.post("/api/sessions/{sid}/revert")
async def revert_stage(sid: str, body: dict = Body(...)):
    session_or_404(sid)
    await engine.settle(sid)  # a reply still being written would land after the point gone back to
    return engine.revert_stage(sid, body["messageId"], files=bool(body.get("files", True)), messages=bool(body.get("messages", True)))


@app.post("/api/sessions/{sid}/revert/commit")
async def revert_commit(sid: str):
    engine.revert_commit(sid)
    return {"ok": True}


@app.post("/api/sessions/{sid}/revert/clear")
async def revert_clear(sid: str):
    engine.revert_clear(sid)
    return {"ok": True}


@app.post("/api/sessions/{sid}/shell")
async def shell(sid: str, body: dict = Body(...)):
    session_or_404(sid)
    command = str(body.get("command") or "").strip()
    if not command:
        raise ValueError("Say what to run")
    return await engine.run_shell(sid, command)


@app.post("/api/sessions/{sid}/compact")
async def compact(sid: str):
    session = session_or_404(sid)
    claude = engine.on_claude_code(session)  # then Claude Code compacts its own session, shown in the thread as it goes
    return {"ok": await engine.compact_now(sid), **({"claudeCode": True} if claude else {})}


# ---- to-do list & goal ------------------------------------------------------------------------


@app.get("/api/sessions/{sid}/todos")
def get_todos(sid: str):
    session_or_404(sid)
    return engine.todos(sid)


@app.put("/api/sessions/{sid}/todos")
def put_todos(sid: str, body: dict = Body(...)):
    """The user edited the list: the model is told on its next call."""
    session_or_404(sid)
    todos = body.get("todos")
    if not isinstance(todos, list):
        raise ValueError("todos must be a list")
    return engine.set_todos(sid, todos, by="user")


@app.get("/api/sessions/{sid}/goal")
def get_goal(sid: str):
    session_or_404(sid)
    return engine.goal(sid)


@app.put("/api/sessions/{sid}/goal")
async def put_goal(sid: str, body: dict = Body(...)):
    """Set (or replace) the thread's goal; `start` also sends the first message toward it."""
    session_or_404(sid)
    goal = engine.set_goal(sid, str(body.get("text") or ""), str(body.get("criteria") or ""), bool(body.get("autopilot", True)), body.get("maxTurns"))
    if body.get("start") and not engine.is_running(sid):
        text = str(body.get("message") or "").strip() or f"Work toward the goal of this thread:\n\n{goal['text']}"
        await engine.prompt(sid, text)
    return goal


@app.patch("/api/sessions/{sid}/goal")
def patch_goal(sid: str, body: dict = Body(...)):
    session_or_404(sid)
    if not engine.goal(sid):
        raise KeyError("goal")
    fields: dict[str, Any] = {}
    if "autopilot" in body:
        fields["autopilot"] = bool(body["autopilot"])
        fields["exhausted"] = False
    if "maxTurns" in body:
        fields["maxTurns"] = max(1, min(100, int(body["maxTurns"] or 10)))
    status = body.get("status") if body.get("status") in ("active", "achieved", "blocked", "paused") else None
    if status == "active":
        fields.update(turns=0, exhausted=False)
    return engine.update_goal(sid, status=status, **fields)


@app.delete("/api/sessions/{sid}/goal")
def delete_goal(sid: str):
    session_or_404(sid)
    engine.clear_goal(sid)
    return {"ok": True}


# ---- background jobs ------------------------------------------------------------------------------


@app.get("/api/sessions/{sid}/jobs")
def session_jobs(sid: str):
    return [j.to_dict(tail=300) for j in engine.jobs.for_session(sid)]


@app.get("/api/jobs/{jid}")
def job_output(jid: str, tail: int = 20000):
    job = engine.jobs.jobs.get(jid)
    if not job:
        raise KeyError(jid)
    return job.to_dict(tail=max(100, min(tail, 200_000)))


@app.post("/api/jobs/{jid}/stop")
async def job_stop(jid: str):
    job = engine.jobs.jobs.get(jid)
    if not job:
        raise KeyError(jid)
    await engine.jobs.stop(job)
    return job.to_dict(tail=2000)


@app.delete("/api/jobs/{jid}")
def job_forget(jid: str):
    engine.jobs.remove(jid)
    return {"ok": True}


# ---- worktrees --------------------------------------------------------------------------------------


def _worktree_of(sid: str) -> dict:
    session_or_404(sid)
    wt = engine._afh(sid).get("worktree")
    if not wt:
        raise ValueError("This thread does not use a worktree")
    return wt


@app.get("/api/reports")
def reports_state():
    """Error reports: on, off or not asked yet, and exactly what is waiting to be sent."""
    from . import reports

    waiting = reports.pending()
    return {"enabled": reports.enabled(), "pending": len(waiting), "next": reports._finish(waiting[-1]) if waiting else None,
            "endpoint": reports.URL}


@app.put("/api/reports")
def reports_set(body: dict = Body(...)):
    from . import reports

    on = body.get("enabled")
    if not isinstance(on, bool):
        raise ValueError("enabled must be true or false")
    store.save_settings({"reports": {"errors": on}})
    if not on:
        reports.clear()
    return reports_state()


@app.post("/api/reports/client")
def reports_client(body: dict = Body(...)):
    """An error in the app's own pages; kept only if reports are on."""
    from . import reports

    reports.client_error(body if isinstance(body, dict) else {})
    return {"ok": True}


@app.post("/api/reports/send")
async def reports_send():
    from . import reports

    return {"sent": await reports.send_once()}


@app.get("/api/bugreport")
def bugreport_preview():
    from . import bugreport

    return bugreport.preview()


@app.post("/api/bugreport")
def bugreport_create(body: dict = Body(default={})):
    """Make the zip in Downloads and show it in the file manager."""
    import subprocess
    import sys

    from . import bugreport

    path = bugreport.build(str(body.get("description") or ""), include_log=body.get("includeLog", True) is not False)
    if body.get("reveal", True):
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path.parent)])
    return {"path": str(path), "size": path.stat().st_size}


@app.post("/api/reveal")
def reveal(body: dict = Body(...)):
    """Open a project or worktree folder in the system file manager."""
    import subprocess
    import sys

    target = Path(str(body.get("path") or "")).expanduser().resolve()
    roots = [Path(p).resolve() for p in store.load_settings().get("projects", [])] + [(store.AFH_DIR / "worktrees").resolve(), plugin_installer.plugins_dir().resolve()]
    if not any(target == r or r in target.parents for r in roots):
        raise ValueError("That folder is outside your projects")
    if not target.exists():
        raise ValueError(f"{target} does not exist")
    if sys.platform == "win32":
        subprocess.Popen(["explorer", str(target)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return {"ok": True}


@app.get("/api/git/check")
async def git_check(directory: str):
    from .engine import worktree as wtmod

    root = await wtmod.repo_root(directory)
    return {"repo": bool(root), "root": root}


@app.get("/api/sessions/{sid}/worktree")
async def worktree_status(sid: str):
    from .engine import worktree as wtmod

    wt = _worktree_of(sid)
    return {**wt, **await wtmod.status(wt)}


@app.post("/api/sessions/{sid}/worktree/merge")
async def worktree_merge(sid: str):
    from .engine import worktree as wtmod

    wt = _worktree_of(sid)
    if engine.is_running(sid):
        raise ValueError("Wait for the thread to finish before merging")
    title = (session_or_404(sid).get("title") or "AFH thread").strip()
    try:
        return await wtmod.merge(wt, title)
    except wtmod.GitError as err:
        raise ValueError(str(err)) from None


@app.post("/api/sessions/{sid}/worktree/remove")
async def worktree_remove(sid: str, body: dict = Body(default={})):
    from .engine import worktree as wtmod

    wt = _worktree_of(sid)
    st = await wtmod.status(wt)
    if (st["dirty"] or (st["ahead"] and not st["merged"])) and not body.get("force"):
        raise ValueError(f"The worktree has {len(st['dirty'])} changed file(s) and {st['ahead']} unmerged commit(s). Merge first, or remove anyway.")
    await wtmod.remove(wt, delete_branch=True)
    return {"ok": True}


# ---- slash commands --------------------------------------------------------------------------------


@app.get("/api/commands")
def list_commands(directory: str | None = None):
    return engine.commands(directory)  # with the thread's skills and MCP servers


@app.put("/api/commands")
def save_commands(body: dict = Body(...)):
    from .engine import commands as cmdmod

    out = []
    for c in body.get("commands") or []:
        name = str(c.get("name") or "").strip().lstrip("/").lower()
        if not cmdmod.NAME.match(name):
            raise ValueError(f"Command name '{name}' must be lowercase letters, numbers, - or _")
        if any(b["name"] == name for b in cmdmod.BUILTINS):
            raise ValueError(f"/{name} is built in")
        if not str(c.get("prompt") or "").strip():
            raise ValueError(f"/{name} needs a prompt")
        out.append({"name": name, "description": str(c.get("description") or "").strip(), "prompt": str(c["prompt"]).strip()})
    store.save_settings({"commands": out})
    return engine.commands(body.get("directory"))


# ---- usage & cost ------------------------------------------------------------------------------------


@app.get("/api/usage/summary")
def usage_summary(days: int = 30):
    import datetime as dt

    days = max(1, min(days, 365))
    start = int(dt.datetime.combine(dt.date.today() - dt.timedelta(days=days - 1), dt.time()).timestamp() * 1000)
    by_day: dict[str, dict] = {}
    by_model: dict[str, dict] = {}
    zero = lambda: {"steps": 0, "input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0, "cost": 0.0, "unpriced": 0}  # noqa: E731
    for r in engine.store.usage_rows(start):
        day = dt.date.fromtimestamp(r["created"] / 1000).isoformat()
        key = f"{r['provider']}/{r['model']}"
        for bucket in (by_day.setdefault(day, zero()), by_model.setdefault(key, {**zero(), "providerID": r["provider"], "id": r["model"]})):
            bucket["steps"] += 1
            bucket["input"] += r["input"] or 0
            bucket["output"] += r["output"] or 0
            bucket["cacheRead"] += r["cache_read"] or 0
            bucket["cacheWrite"] += r["cache_write"] or 0
            if r["cost"] is None:
                bucket["unpriced"] += 1
            else:
                bucket["cost"] += r["cost"]
    models = sorted(by_model.values(), key=lambda m: (-m["cost"], -m["steps"]))
    for m in models:
        ref = {"providerID": m["providerID"], "id": m["id"]}
        m["price"] = engine.price_for(ref)
        m["plan"] = pricing_is_plan(m["providerID"])
        found = engine.find_model(ref)
        m["name"] = found.name if found else m["id"]
    total = sum(m["cost"] for m in models)
    return {"days": [{"day": d, **v} for d, v in sorted(by_day.items())], "models": models, "total": total, "since": start,
            "today": engine.store.cost_since(int(dt.datetime.combine(dt.date.today(), dt.time()).timestamp() * 1000)), "budget": store.load_settings().get("budget")}


@app.get("/api/usage/limits")
async def usage_limits(provider: str = "", force: bool = False):
    """Plan limits, balances and rate limits per provider (engine/usage.py): one provider, or all of them."""
    from .engine import usage as usagemod

    ids = [provider] if provider else list(engine.providers)
    if provider and provider not in engine.providers:
        raise KeyError(provider)
    reports = await asyncio.gather(*(usagemod.report(engine.providers[pid].config, engine.store, force) for pid in ids))
    return reports[0] if provider else {"providers": list(reports)}


def pricing_is_plan(pid: str) -> bool:
    from .engine import pricing

    return pricing.is_plan(provcfg.entry(pid or "") or {}, pid or "")


@app.put("/api/providers/{pid}/prices")
def set_price(pid: str, body: dict = Body(...)):
    """Set (or clear, with price=null) the USD-per-1M-token price of one model."""
    from .engine import pricing

    p = provcfg.entry(pid)
    if not p:
        raise KeyError(pid)
    mid = str(body.get("model") or "")
    if not mid:
        raise ValueError("model is required")
    prices = dict(p.get("prices") or {})
    price = pricing.clean_price(body.get("price"))
    if price:
        prices[mid] = price
    else:
        prices.pop(mid, None)
    patch: dict[str, Any] = {"prices": prices}
    if "plan" in body:
        patch["plan"] = bool(body["plan"])
    provcfg.upsert(pid, patch)
    return {"ok": True, "prices": prices}


# ---- prompts ------------------------------------------------------------------------------


@app.get("/api/prompts")
def get_prompts(directory: str | None = None):
    settings = store.load_settings()
    return {
        "system": store.system_prompt(settings),
        "systemIsDefault": not (settings.get("prompts", {}).get("system") or "").strip(),
        "defaultSystem": store.DEFAULT_SYSTEM_PROMPT,
        "planRules": store.PLAN_RULES.strip(),
        "agentOverrides": settings.get("prompts", {}).get("agents", {}),
        "agents": agents_payload(),
        "globalInstructions": store.read_text(store.GLOBAL_AGENTS_MD),
        "globalInstructionsPath": str(store.GLOBAL_AGENTS_MD),
        "projectInstructions": store.read_text(Path(directory) / "AGENTS.md") if directory else "",
        "projectInstructionsPath": str(Path(directory) / "AGENTS.md") if directory else None,
    }


@app.put("/api/prompts/system")
def set_system_prompt(body: dict = Body(...)):
    """The harness prompt every model gets. Empty text restores the built-in default."""
    text = (body.get("text") or "").strip()
    prompts = store.load_settings().get("prompts", {})
    prompts["system"] = "" if text == store.DEFAULT_SYSTEM_PROMPT.strip() else text
    store.save_settings({"prompts": prompts})
    engine.publish({"type": "agent.updated", "data": {}})
    return {"ok": True}


@app.put("/api/prompts/agent/{agent_id}")
def set_agent_prompt(agent_id: str, body: dict = Body(...)):
    """Replace one mode's prompt entirely (empty = back to the harness prompt)."""
    text = (body.get("system") or "").strip()
    prompts = store.load_settings().get("prompts", {})
    agents = dict(prompts.get("agents", {}))
    if text:
        agents[agent_id] = text
    else:
        agents.pop(agent_id, None)
    prompts["agents"] = agents
    store.save_settings({"prompts": prompts})
    engine.publish({"type": "agent.updated", "data": {}})
    return {"ok": True}


@app.put("/api/prompts/global")
def set_global_instructions(body: dict = Body(...)):
    store.write_text_with_backup(store.GLOBAL_AGENTS_MD, body.get("text", ""))
    return {"ok": True}


@app.put("/api/prompts/project")
def set_project_instructions(body: dict = Body(...)):
    directory = Path(body["directory"])
    if not directory.is_dir():
        raise ValueError("Project folder not found")
    store.write_text_with_backup(directory / "AGENTS.md", body.get("text", ""))
    return {"ok": True}


# ---- project memory ---------------------------------------------------------------------------


def memory_payload(directory: str) -> dict:
    text = engine.read_memory(directory)
    return {"text": text, "facts": len(memmod.facts(text)), "items": memmod.facts(text), "notes": memmod.notes(text),
            "path": str(memmod.path_for(directory)), "inGit": memmod.keep_out_of_git(directory)}


@app.get("/api/projects/memory")
def get_memory(directory: str):
    """The facts the agent keeps about a project (<project>/.afh/memory.md)."""
    return memory_payload(directory)


@app.put("/api/projects/memory")
def set_memory(body: dict = Body(...)):
    directory = str(body["directory"])
    if not Path(directory).is_dir():
        raise ValueError("Project folder not found")
    if isinstance(body.get("facts"), list):  # the Memory dialog's list: facts change, the user's notes stay
        items = [" ".join(str(f).split()) for f in body["facts"]]
        engine.set_memory_facts(directory, [f for f in items if f], by="user")
    else:
        engine.save_memory(directory, body.get("text", ""), by="user")
    return memory_payload(directory)


# ---- the project's book of lessons (afh/engine/lessons.py) -------------------------------------


@app.get("/api/projects/lessons")
def get_lessons(directory: str):
    """The mistakes made in a project before, as rules every thread there reads (<project>/.afh/lessons.md)."""
    from .engine import lessons

    return lessons.payload(directory)


@app.put("/api/projects/lessons")
def set_lessons(body: dict = Body(...)):
    """A project's book of mistakes: {directory, add: "one more rule"} or {directory, lessons: [every rule, in order]}."""
    from .engine import lessons
    from .engine.types import event

    directory = str(body["directory"])
    if not Path(directory).is_dir():
        raise ValueError("Project folder not found")
    if isinstance(body.get("add"), str):  # one more, by the user's own hand
        lessons.add(directory, body["add"], by="you")
    elif isinstance(body.get("lessons"), list):
        lessons.set_texts(directory, body["lessons"])
    out = lessons.payload(directory)
    engine.publish(event("project.lessons.updated", None, directory=directory, items=out["items"], by="user"))
    return out


# ---- computer control ----------------------------------------------------------------------


@app.get("/api/computer/apps")
def computer_apps():
    """What the computer tool can see: whether it's supported and on, and the apps open now / already allowed."""
    from .engine.computer import win as cwin
    from .engine.computer.control import controller

    if not cwin.is_supported():
        return {"supported": False, "enabled": False, "running": [], "allowed": []}
    ctrl = controller(engine)
    cfg = engine.settings().get("computer") or {}
    return {
        "supported": True,
        "enabled": cfg.get("enabled", True) is not False,
        "browserControl": bool(cfg.get("browserControl")),
        "running": [a.to_dict() for a in ctrl.running_apps()],
        "allowed": [a.to_dict() for a in ctrl.allowed_apps()],
    }


@app.post("/api/computer/allow")
def computer_allow(body: dict = Body(...)):
    from .engine.computer.apps import App
    from .engine.computer.control import controller

    ctrl = controller(engine)
    if body.get("app"):
        ctrl.allow_app(App.from_dict(body["app"]))
    elif body.get("query"):
        app = ctrl.resolve_app(str(body["query"]))
        if app:
            ctrl.allow_app(app)
    return {"ok": True}


@app.post("/api/computer/forget")
def computer_forget(body: dict = Body(...)):
    from .engine.computer.control import controller

    controller(engine).forget_app(str(body.get("id", "")))
    return {"ok": True}


@app.get("/api/computer/icon")
def computer_icon(path: str = "", size: int = 64):
    """An app's own icon (from its .exe) for the approval cards; 404 when it has none."""
    from .engine.computer import win as cwin

    png = cwin.exe_icon_png(path, max(16, min(256, size))) if cwin.is_supported() and path.lower().endswith(".exe") else None
    if not png:
        raise KeyError("icon")
    return FastResponse(png, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.post("/api/computer/teach")
def computer_teach(body: dict = Body(...)):
    """The user clicked Next or Exit on a lesson tooltip."""
    from .engine.computer.control import controller

    return {"ok": controller(engine).lesson_reply(str(body.get("id", "")), str(body.get("choice", "next")))}


# ---- the user's own browser (the chrome tool) ----------------------------------------------


def _on_engine_loop(coro, timeout: float):
    """The chrome connection lives on the engine's loop, whichever listener the request came in on."""
    return asyncio.run_coroutine_threadsafe(coro, engine.loop).result(timeout)


@app.get("/api/chrome")
def chrome_status():
    """Which of the user's browsers are here and ready, whether AFH is connected, and the allowed / blocked sites."""
    from .engine.tools import chrome

    return chrome.status(engine.settings())


@app.post("/api/chrome/connect")
def chrome_connect():
    """Connect now (the browser asks the user to click Allow), so a task doesn't have to wait for it later."""
    from .engine.tools import chrome
    from .engine.tools.files import ToolError

    try:
        _on_engine_loop(chrome.CHROME.connect(engine.settings()), chrome.APPROVE_TIMEOUT + 15)
    except ToolError as err:
        raise ValueError(str(err)) from None
    return chrome.status(engine.settings())


@app.post("/api/chrome/disconnect")
def chrome_disconnect():
    from .engine.tools import chrome

    _on_engine_loop(chrome.CHROME.shutdown(), 15)
    return chrome.status(engine.settings())


@app.post("/api/chrome/setup")
def chrome_setup():
    """Open the browser's own remote-debugging page, where the user ticks the box that lets apps connect."""
    from .engine.tools import chrome
    from .engine.tools.files import ToolError

    try:
        return {"ok": True, "browser": chrome.open_setup_page(engine.settings())}
    except ToolError as err:
        raise ValueError(str(err)) from None


@app.post("/api/chrome/extension")
def chrome_extension():
    """Set up the AFH extension's link, then help the user add it: a page with the steps opens in their browser
    (browsers don't open their own extensions page for another program) and the extension's folder in Explorer."""
    import subprocess
    import sys
    from pathlib import Path

    from .engine.tools import chrome, extension

    info = extension.register(sure=True)
    if not info["folder"]:
        raise ValueError("The extension isn't part of this AFH build.")
    folder = Path(info["folder"])
    opened = ""
    pick = next((c for c in chrome.candidates(engine.settings()) if c["installed"]), None)
    try:
        if sys.platform == "win32":
            subprocess.Popen(f'explorer /select,"{folder}"')
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(folder)])
    except OSError:
        pass
    exe = chrome._exe(pick["id"], engine.settings()) if pick else ""
    if exe:
        try:
            subprocess.Popen([exe, (folder / "setup.html").as_uri()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            opened = pick["name"]
        except OSError:
            pass
    return {"ok": True, "folder": str(folder), "browser": opened, "page": f"{pick['scheme'] if pick else 'chrome'}://extensions"}


@app.post("/api/chrome/sites")
def chrome_sites(body: dict = Body(...)):
    """{allow: site} / {forget: site} for the always-allowed list; {blocked: [sites]} replaces the blocked list."""
    from .engine.tools import chrome

    if body.get("allow"):
        chrome.allow_site(engine, str(body["allow"]))
    if body.get("forget"):
        chrome.forget_site(engine, str(body["forget"]))
    if isinstance(body.get("blocked"), list):
        cfg = dict(store.load_settings().get("chrome") or {})
        cfg["blocked"] = list(dict.fromkeys(r for r in (chrome._rule(x) for x in body["blocked"]) if r))
        store.replace_setting("chrome", cfg)
        engine.publish({"type": "chrome.sites.changed", "data": {}})
    return chrome.status(engine.settings())


# ---- providers -----------------------------------------------------------------------------


def _provider_view(pid: str, p: dict) -> dict:
    out = provcfg.public(p)
    out["id"] = pid
    out["models"] = sorted((m.to_dict() | {"overridden": m.id in (p.get("overrides") or {})} for m in provcfg.models_of(p, pid)), key=lambda m: (m["hidden"], m["name"].lower()))
    out["connected"] = pid in engine.providers
    cat = catalog_entries().get(p.get("catalog") or "")
    out["catalog"] = p.get("catalog") if cat else None
    out["params"] = p.get("params") or {}
    out["paramFields"] = (cat or {}).get("params", [])
    out["login"] = (cat or {}).get("login")
    out["free"] = bool((cat or {}).get("free"))  # its free models work without a key
    out["notice"] = (cat or {}).get("notice")
    return out


@app.get("/api/providers")
def providers():
    configured = provcfg.load()["providers"]
    catalog = [{"id": pid, "name": k["name"], "kind": k["kind"], "base_url": k["base_url"], "docs": k.get("docs"), "needsKey": k.get("needs_key", True),
                "env": k.get("env", []), "configured": pid in configured, "customUrl": bool(k.get("custom_url")), "params": k.get("params", []),
                "hint": k.get("hint"), "login": k.get("login"), "source": k.get("source"), "models": k.get("models_count") or len(STATIC_MODELS.get(pid, [])),
                "free": bool(k.get("free")), "notice": k.get("notice")}
               for pid, k in catalog_entries().items() if not k.get("shadow") or pid in configured]
    return {"catalog": catalog, "configured": sorted((_provider_view(pid, p) for pid, p in configured.items()), key=lambda p: p["name"].lower())}


def _parse_models(value: Any) -> list[dict]:
    if isinstance(value, str):
        value = [m.strip() for m in re.split(r"[,\n]", value) if m.strip()]
    out = []
    for m in value or []:
        if isinstance(m, str):
            out.append({"id": m, "name": m})
        elif isinstance(m, dict) and m.get("id"):
            out.append({k: v for k, v in m.items() if k in ("id", "name", "context", "output", "tools", "reasoning", "variants", "input")})
    return out


@app.post("/api/providers")
async def save_provider(body: dict = Body(...)):
    """Add or update a provider: a catalog one (just the key) or a custom endpoint."""
    catalog_id = body.get("catalog")
    pid = (body.get("id") or catalog_id or "").strip().lower()
    if not IDENT.match(pid):
        raise ValueError("Provider id must be lowercase letters, numbers, - or _")
    patch: dict[str, Any] = {}
    if catalog_id:
        k = catalog_entries().get(catalog_id)
        if not k:
            raise ValueError(f"Unknown provider {catalog_id}")
        patch.update(name=body.get("name") or k["name"], kind=k["kind"], base_url=(body.get("base_url") or "").strip() or k["base_url"], headers=dict(k.get("headers", {})),
                     extra=dict(k.get("extra", {})), fetch_models=k.get("fetch_models", True), catalog=catalog_id)
        if k.get("params"):  # account details the endpoint URL is built from (resource name, region, ...)
            given = body.get("params") if isinstance(body.get("params"), dict) else {}
            params = {f["name"]: str(given.get(f["name"]) or f.get("default") or "").strip() for f in k["params"]}
            missing = [f["label"] for f in k["params"] if not params[f["name"]] and not os.environ.get(f["name"])]
            if missing:
                raise ValueError("Fill in " + ", ".join(missing))
            patch["params"] = params
    else:
        base = (body.get("base_url") or "").strip()
        if not base.startswith(("http://", "https://")):
            raise ValueError("Base URL must start with http:// or https://")
        kind = body.get("kind") if body.get("kind") in ("openai", "anthropic", "gemini") else "openai"
        patch.update(name=(body.get("name") or pid).strip(), kind=kind, base_url=base.rstrip("/"), fetch_models=bool(body.get("fetch_models", True)))
        if isinstance(body.get("headers"), dict):
            patch["headers"] = {str(k): str(v) for k, v in body["headers"].items()}
    key = (body.get("api_key") or "").strip()
    if key:
        patch["api_key"] = key
    if "models" in body:
        patch["models"] = _parse_models(body["models"])
    patch["enabled"] = True
    entry = provcfg.upsert(pid, patch)
    engine.reload_providers()
    try:
        await engine.refresh_models(pid)
    except Exception as err:
        log.info("refresh after save: %s", err)
    engine.publish({"type": "model.updated", "data": {}})
    return _provider_view(pid, provcfg.entry(pid) or entry)


@app.get("/api/providers/free-models")
async def free_models(catalog: str = "kilo"):
    """What a free gateway gives away right now, asked without a key, so it can be seen before it is connected."""
    from .engine.providers.catalog import config_from_catalog, make_provider

    k = catalog_entries().get(catalog)
    if not k or not k.get("free"):
        raise ValueError(f"{catalog} has no free models to list")
    cfg = config_from_catalog(catalog)
    cfg.api_key, cfg.auth = "", {}
    try:
        models = await make_provider(cfg).list_models()
    except Exception as err:
        return {"models": [], "error": str(err)}
    return {"models": [{"id": m.id, "name": m.name, "context": m.context, "tools": m.tools, "reasoning": m.reasoning, "image": "image" in m.input} for m in models]}


LOCAL_SERVERS = [
    {"catalog": "ollama", "name": "Ollama", "base_url": "http://localhost:11434/v1"},
    {"catalog": "lmstudio", "name": "LM Studio", "base_url": "http://localhost:1234/v1"},
    {"catalog": "vllm", "name": "vLLM", "base_url": "http://localhost:8000/v1"},
    {"catalog": None, "id": "llamacpp", "name": "llama.cpp server", "base_url": "http://localhost:8080/v1"},
    {"catalog": None, "id": "jan", "name": "Jan", "base_url": "http://localhost:1337/v1"},
]


@app.get("/api/providers/detect-local")
async def detect_local():
    """Look for model servers running on this computer and list their models."""
    import httpx

    configured = provcfg.load()["providers"]

    async def probe(client: httpx.AsyncClient, srv: dict) -> dict | None:
        try:
            r = await client.get(srv["base_url"] + "/models")
            if r.status_code >= 300:
                return None
            data = r.json()
        except Exception:
            return None
        items = data.get("data") if isinstance(data, dict) else data
        models = [str(m.get("id") if isinstance(m, dict) else m) for m in items or [] if (m.get("id") if isinstance(m, dict) else m)]
        pid = srv.get("catalog") or srv["id"]
        known = next((k for k, p in configured.items() if (p.get("base_url") or "").rstrip("/") == srv["base_url"]), None)
        return {**srv, "id": pid, "models": models, "configured": bool(known), "providerID": known}

    async with httpx.AsyncClient(timeout=1.5) as client:
        found = await asyncio.gather(*(probe(client, s) for s in LOCAL_SERVERS))
    return [f for f in found if f]


@app.post("/api/providers/{pid}/test")
async def test_provider(pid: str, body: dict = Body(default={})):
    """One tiny completion to confirm the key and endpoint work."""
    p = provcfg.entry(pid)
    if not p:
        raise KeyError(pid)
    provider = engine.providers.get(pid)
    if provider is None:
        raise ValueError("Provider is disabled or misconfigured")
    models = provcfg.models_of(p, pid)
    mid = body.get("model") or (models[0].id if models else None)
    if not mid:
        try:
            fetched = await provider.list_models()
        except Exception as err:
            return {"ok": False, "error": f"Could not list models: {err}"}
        if not fetched:
            return {"ok": False, "error": "The endpoint lists no models"}
        mid = fetched[0].id
    req = ChatRequest(model=mid, system="Reply with the single word OK.", messages=[ChatMessage("user", "ping")], max_tokens=16, reasoning=False)
    text = []
    try:
        async for ev in provider.stream(req):
            if ev["type"] == "text.delta":
                text.append(ev["text"])
            elif ev["type"] == "error":
                return {"ok": False, "error": ev.get("message"), "status": ev.get("status"), "model": mid}
    except Exception as err:
        return {"ok": False, "error": str(err), "model": mid}
    return {"ok": True, "model": mid, "reply": "".join(text)[:80]}


@app.put("/api/providers/{pid}/models/{mid:path}")
def override_model(pid: str, mid: str, body: dict = Body(...)):
    """Correct a model's facts by hand (name, context, output, effort levels, inputs). An empty body resets it."""
    p = provcfg.entry(pid)
    if not p:
        raise KeyError(pid)
    overrides = dict(p.get("overrides") or {})
    clean = {k: body[k] for k in provcfg.OVERRIDABLE if k in body and body[k] not in (None, "", [])}
    if "variants" in body and isinstance(body["variants"], list):
        clean["variants"] = [str(v).strip().lower() for v in body["variants"] if str(v).strip()]
    name = str(clean.pop("name", "") or "").strip()[:80]
    if name and name != mid:  # the id itself is what a model is called when it has no name
        clean["name"] = name
    if clean:
        overrides[mid] = clean
    else:
        overrides.pop(mid, None)
    provcfg.upsert(pid, {"overrides": overrides})
    engine.reload_providers()
    engine.publish({"type": "model.updated", "data": {}})
    return _provider_view(pid, provcfg.entry(pid))


@app.post("/api/providers/{pid}/refresh")
async def refresh_provider(pid: str):
    if not provcfg.entry(pid):
        raise KeyError(pid)
    await engine.refresh_models(pid)
    return _provider_view(pid, provcfg.entry(pid))


@app.post("/api/providers/{pid}/enabled")
def provider_enabled(pid: str, body: dict = Body(...)):
    if not provcfg.entry(pid):
        raise KeyError(pid)
    provcfg.upsert(pid, {"enabled": bool(body.get("enabled", True))})
    engine.reload_providers()
    engine.publish({"type": "model.updated", "data": {}})
    return _provider_view(pid, provcfg.entry(pid))


@app.delete("/api/providers/{pid}")
def delete_provider(pid: str):
    provcfg.remove(pid)
    _forget_default(pid)
    engine.reload_providers()
    engine.publish({"type": "model.updated", "data": {}})
    return {"ok": True}


# ---- several accounts per provider (engine/accounts.py) ----


def _accounts_changed(pid: str) -> None:
    engine.use_account(pid)
    engine.publish({"type": "provider.account.changed", "data": {"providerID": pid}})
    engine.publish({"type": "model.updated", "data": {}})


@app.get("/api/providers/{pid}/accounts")
async def provider_accounts(pid: str, force: bool = False):
    """Every key and sign-in of the provider, with usage and state, and the switching settings."""
    from .engine import accounts as accountsmod

    p = provcfg.entry(pid)
    if not p:
        raise KeyError(pid)
    return {"providerID": pid, "rotation": p.get("rotation", True) is not False, "prefs": accountsmod.prefs(store.load_settings()),
            "accounts": await accountsmod.overview(engine, pid, force)}


@app.post("/api/providers/{pid}/accounts")
def provider_add_key(pid: str, body: dict = Body(...)):
    """Add another API key as a new account."""
    p = provcfg.entry(pid)
    if not p:
        raise KeyError(pid)
    key = str(body.get("apiKey") or body.get("api_key") or "").strip()
    if len(key) < 8:
        raise ValueError("Paste the API key")
    aid = provcfg.add_account(pid, {"api_key": key}, label=str(body.get("label") or "").strip()[:80])
    _accounts_changed(pid)
    return {"ok": True, "id": aid}


@app.patch("/api/providers/{pid}/accounts/{aid}")
def provider_update_account(pid: str, aid: str, body: dict = Body(...)):
    """Rename ({label}), switch on/off ({enabled}), move ({move: -1|1}) or use now ({active: true})."""
    from .engine import accounts as accountsmod

    provcfg.update_account(pid, aid, {k: body[k] for k in ("label", "enabled", "move", "active") if k in body})
    if body.get("active"):
        accountsmod.clear_rest(pid, aid)  # the user chose it: try it, even if it was resting
    _accounts_changed(pid)
    return {"ok": True}


@app.delete("/api/providers/{pid}/accounts/{aid}")
def provider_remove_account(pid: str, aid: str):
    from .engine import accounts as accountsmod

    provcfg.remove_account(pid, aid)
    accountsmod.clear_rest(pid, aid)
    _accounts_changed(pid)
    return {"ok": True}


@app.post("/api/providers/{pid}/key")
def provider_copy_key(pid: str, request: Request, body: dict = Body(default={})):
    """The API key itself, for the Copy key button: the one in use now, or one account's ({account}).
    Only on this computer: never through remote control (the phone app or the website)."""
    from .engine.providers.catalog import env_key

    if _away(request):
        return JSONResponse({"error": "API keys can only be copied on the computer AFH runs on"}, status_code=403)
    p = provcfg.entry(pid)
    if not p:
        raise KeyError(pid)
    aid = str((body or {}).get("account") or p.get("active") or "")
    acc = next((a for a in p.get("accounts") or [] if a.get("id") == aid), None)
    if (body or {}).get("account") and acc is None:
        raise KeyError(aid)
    key = ((acc or p).get("api_key") or "").strip()
    source = "account"
    if not key and not (body or {}).get("account"):
        key, source = (env_key(p.get("catalog")) or "").strip(), "environment"
    if not key:
        name = p.get("name") or pid
        raise ValueError(f"This {name} account is a sign-in, so it has no API key to copy" if (acc or p).get("auth") else f"{name} has no API key to copy")
    return JSONResponse({"key": key, "source": source, "label": provcfg.account_label(acc) if acc else ""}, headers={"Cache-Control": "no-store"})


def _away(request: Request) -> bool:
    """True when the user is not at this computer: the request came through remote control or down the AFH server's line
    (the phone app, the website)."""
    via = request.headers.get("x-afh-via")
    return _through_remote(request) or via == "line" or (via == "relay" and not request.headers.get("x-afh-peer"))


def _through_remote(request: Request) -> bool:
    """True when the request came through remote control (the phone app or the website)."""
    server = request.scope.get("server") or ("", 0)
    return bool(remote.state["port"] and server[1] == remote.state["port"])


@app.post("/api/providers/{pid}/share")
def provider_share(pid: str, request: Request, body: dict = Body(default={})):
    """A share code for the whole provider (engine/share.py): its settings, models, effort levels
    and, with secrets, every account's key or sign-in. Only on this computer, like Copy key."""
    from .engine import share

    accept = body.get("acceptRisk") is True  # a provider with a warning (the Claude subscription) is shared only after the user read it
    try:
        if body.get("to"):
            # for the user's own phone (or another computer of theirs): sealed to the key it sent, so the AFH server
            # in between only passes it on
            out = share.export_sealed(pid, str(body["to"]), include_secrets=bool(body.get("secrets", True)),
                                      default_model=engine.settings().get("defaultModel"), accept_risk=accept)
            return JSONResponse(out, headers={"Cache-Control": "no-store"})
        if _away(request):
            return JSONResponse({"error": "A provider can only be shared on the computer AFH runs on"}, status_code=403)
        out = share.export(pid, include_secrets=bool(body.get("secrets", True)), password=str(body.get("password") or ""),
                           default_model=engine.settings().get("defaultModel"), accept_risk=accept)
    except share.ShareRisk as risk:
        return JSONResponse({"error": risk.warning, "warning": risk.warning, "needsAccept": True}, status_code=409)
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


@app.post("/api/provider-share/offer")
def provider_share_offer():
    """A key for the user's phone to seal a provider to, before it sends it here (see /api/provider-share/apply)."""
    from .engine import share

    return JSONResponse({"key": share.offer()}, headers={"Cache-Control": "no-store"})


@app.post("/api/provider-share/read")
def provider_share_read(request: Request, body: dict = Body(...)):
    """What a share code holds, without applying it (no key or token comes back)."""
    from .engine import share

    if _away(request):
        return JSONResponse({"error": "A shared provider can only be added on the computer AFH runs on"}, status_code=403)
    return share.preview(str(body.get("code") or ""), str(body.get("password") or ""))


@app.post("/api/provider-share/apply")
async def provider_share_apply(request: Request, body: dict = Body(...)):
    """Add the shared provider (mode: replace / accounts / copy when one of that id is here)."""
    from .engine import share

    code, password = str(body.get("code") or ""), str(body.get("password") or "")
    if body.get("key"):  # sealed by the user's phone to the key this AFH offered it
        password = share.unseal(str(body["key"]), str(body.get("from") or ""))
    elif _away(request):
        return JSONResponse({"error": "A shared provider can only be added on the computer AFH runs on"}, status_code=403)
    out = share.apply(code, password, str(body.get("mode") or "replace"))
    pid = out["providerID"]
    engine.reload_providers()
    try:
        await engine.refresh_models(pid)
    except Exception as err:
        log.info("refresh after a shared provider: %s", err)
    if body.get("makeDefault") and out["mode"] != "accounts":
        dm = share.decode(code, password).get("defaultModel") or {}
        if dm.get("id"):
            store.save_settings({"defaultModel": {"providerID": pid, **dm}})
            out["defaultModel"] = dm
    _accounts_changed(pid)
    engine.publish({"type": "model.updated", "data": {}})
    return out


@app.post("/api/providers/{pid}/rotation")
def provider_rotation(pid: str, body: dict = Body(...)):
    if not provcfg.entry(pid):
        raise KeyError(pid)
    provcfg.set_rotation(pid, bool(body.get("enabled", True)))
    return {"ok": True}


# ---- provider sign-in (engine/auth.py) ----


@app.post("/api/auth/login")
async def auth_login(body: dict = Body(...)):
    """Start a sign-in: returns the page to open (or the device code to type), then poll its status."""
    from .engine import auth as provider_auth

    async def done(pid: str) -> None:
        engine.reload_providers()
        try:
            await engine.refresh_models(pid)
        except Exception as err:
            log.info("refresh after sign-in: %s", err)
        engine.publish({"type": "model.updated", "data": {}})

    login = await provider_auth.start(str(body.get("method") or ""), done, another=bool(body.get("another")), port=int(body.get("port") or 0))
    return login.view()


_HOME_LOGINS: dict[str, dict] = {}  # local id -> {"task", "cb", "remote"}


@app.post("/api/agent/home-login")
async def agent_home_login(body: dict = Body(default={})):
    """Sign the machine Rafiq lives on in to the ChatGPT plan, in this computer's browser. On this computer it is the
    plain sign-in; elsewhere that machine makes and keeps its own tokens (one sign-in per machine), and this
    computer only opens the page and passes the answer on."""
    from .engine import auth as provider_auth, peers

    if peers.home() == peers.HOME_SELF:
        return await auth_login({"method": "chatgpt-plan"})
    cb = provider_auth._Callback("/auth/callback")
    await cb.__aenter__()
    try:
        remote = await peers.agent_call(engine, "login", {"op": "start", "port": cb.port})
    except Exception:
        await cb.__aexit__(None, None, None)
        raise
    lid = str(remote.get("id") or "")
    if not lid or not str(remote.get("url") or "").startswith("https://auth.openai.com/"):
        await cb.__aexit__(None, None, None)
        raise ValueError("Rafiq's machine needs AFH 1.55 or newer for this. Update it first.")

    async def pass_on() -> None:
        try:
            query = await asyncio.wait_for(cb.result, 600)
            await peers.agent_call(engine, "login", {"op": "back", "id": lid, "query": query})
        except Exception as err:
            log.info("home plan sign-in: %s", err)
        finally:
            await cb.__aexit__(None, None, None)

    _HOME_LOGINS[lid] = {"task": asyncio.create_task(pass_on()), "cb": cb}
    return remote | {"remote": True}


@app.get("/api/agent/home-login/{lid}")
async def agent_home_login_status(lid: str):
    from .engine import peers

    if lid not in _HOME_LOGINS:
        return auth_login_status(lid)
    return await peers.agent_call(engine, "login", {"op": "status", "id": lid})


@app.delete("/api/agent/home-login/{lid}")
async def agent_home_login_cancel(lid: str):
    from .engine import peers

    kept = _HOME_LOGINS.pop(lid, None)
    if not kept:
        return auth_login_cancel(lid)
    kept["task"].cancel()
    try:
        await peers.agent_call(engine, "login", {"op": "cancel", "id": lid})
    except Exception:
        pass
    return {"ok": True}


@app.post("/api/auth/login/{lid}/callback")
def auth_login_callback(lid: str, body: dict = Body(...)):
    """A sign-in for this machine finished in another device's browser (the phone, or the computer Rafiq is reached from):
    that device passes the page's answer on."""
    from .engine import auth as provider_auth

    if not provider_auth.hand_back(lid, body):
        raise KeyError(lid)
    return {"ok": True}


@app.get("/api/auth/login/{lid}")
def auth_login_status(lid: str):
    from .engine import auth as provider_auth

    login = provider_auth.get(lid)
    if not login:
        raise KeyError(lid)
    return login.view()


@app.delete("/api/auth/login/{lid}")
def auth_login_cancel(lid: str):
    from .engine import auth as provider_auth

    provider_auth.cancel(lid)
    return {"ok": True}


# ---- Claude subscription: the user's own Claude Code (engine/claudecode.py) ----------------------------
# AFH never handles the Claude sign-in: it asks `claude auth status`, and opens Claude Code's own installer and its own
# sign-in in windows of their own.


@app.get("/api/claude-code/status")
async def claude_code_status():
    from .engine import claudecode, config as provcfg

    st = await claudecode.status()
    st["connected"] = claudecode.PROVIDER_ID in (provcfg.load().get("providers") or {})
    st["afhTools"] = claudecode.brings_afh_tools(engine)
    if st["connected"] and st.get("signedIn") and st.get("plan"):
        # the account's name in AFH is the plan (AFH never reads the Claude account's address)
        for acc in provcfg.accounts(claudecode.PROVIDER_ID):
            if not acc.get("label"):
                provcfg.update_account(claudecode.PROVIDER_ID, acc["id"], {"label": claudecode.plan_label(st["plan"])})
    return st


@app.post("/api/claude-code/afh-tools")
def claude_code_afh_tools(body: dict = Body(...)):
    """The switch: hand AFH's tool servers and skills to Claude Code on every run (on), or let it use only its own."""
    from .engine import claudecode, config as provcfg

    cur = provcfg.entry(claudecode.PROVIDER_ID)
    if not cur:
        raise KeyError(claudecode.PROVIDER_ID)
    provcfg.upsert(claudecode.PROVIDER_ID, {"extra": {**(cur.get("extra") or {}), "afhTools": bool(body.get("enabled", True))}})
    return {"ok": True}


@app.post("/api/claude-code/install")
async def claude_code_install():
    from .engine import claudecode

    return await asyncio.to_thread(claudecode.install)


@app.post("/api/claude-code/sign-in")
def claude_code_sign_in():
    from .engine import claudecode

    return claudecode.sign_in()


@app.get("/api/claude-code/sessions")
async def claude_code_sessions():
    """The user's Claude Code sessions on this computer (terminal and the Claude app's Code tab), for the import picker."""
    from .engine import ccimport

    return {"sessions": await asyncio.to_thread(ccimport.list_sessions, engine)}


@app.post("/api/claude-code/import")
async def claude_code_import(body: dict = Body(default={})):
    """The picked Claude Code sessions as AFH threads; each one's next message resumes it in Claude Code."""
    from .engine import ccimport
    from .engine.types import event

    ids = [str(x) for x in (body.get("ids") or []) if isinstance(x, str)][:500]
    if not ids:
        raise ValueError("Pick at least one session")
    out = await asyncio.to_thread(ccimport.import_sessions, engine, ids)
    for x in out["imported"]:
        s = engine.store.get_session(x["thread"]) or {}
        engine.publish(event("session.created", x["thread"], title=s.get("title"), agent=s.get("agent"), model=s.get("model"), location=s.get("location")))
    return out


@app.api_route("/mcp-bridge/{name}", methods=["GET", "POST", "DELETE"])
async def mcp_bridge(name: str, request: Request):
    """One of AFH's tool servers, served to the user's Claude Code (engine/claudecode.py): AFH stays connected and
    signed in to the server, Claude Code only gets this address and a key that opens nothing else. Plain JSON
    answers (the streamable HTTP transport allows them); never through the remote listener."""
    from .engine import claudecode

    auth = request.headers.get("authorization") or ""
    if _through_remote(request) or not hmac.compare_digest(auth, f"Bearer {claudecode.BRIDGE_KEY}"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    if request.method == "GET":
        return FastResponse(status_code=405)
    if request.method == "DELETE":
        return FastResponse(status_code=200)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, status_code=400)
    if isinstance(body, list):  # a batch: answer each request in it
        out = [r for r in [await _bridge_one(name, x) for x in body] if r is not None]
        return JSONResponse(out) if out else FastResponse(status_code=202)
    r = await _bridge_one(name, body)
    return JSONResponse(r) if r is not None else FastResponse(status_code=202)


async def _bridge_one(name: str, msg: dict) -> dict | None:
    mgr = engine.mcp
    if not isinstance(msg, dict) or "id" not in msg:
        return None  # a notification
    rid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}

    def ok(result: dict) -> dict:
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    srv = mgr.server(name) if mgr else None
    if method == "initialize":
        if srv is None:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": f"MCP server '{name}' is not connected in AFH"}}
        info: dict = {"protocolVersion": params.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": name, "version": __version__}}
        if srv.instructions:
            info["instructions"] = srv.instructions
        return ok(info)
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": mgr.raw_tools(name) if mgr else []})
    if method == "tools/call":
        return ok(await mgr.call_raw(name, str(params.get("name") or ""), params.get("arguments") or {}) if mgr else
                  {"content": [{"type": "text", "text": "AFH has no tool servers running"}], "isError": True})
    if method in ("resources/list", "resources/templates/list", "prompts/list"):
        return ok({method.split("/")[0] if method != "resources/templates/list" else "resourceTemplates": []})
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Method not found: {method}"}}


@app.api_route("/mcp-own/{key}", methods=["GET", "POST", "DELETE"])
async def mcp_own(key: str, request: Request):
    """Rafiq's own AFH tools (browser, vault, AFH itself...) for the one Claude Code run whose key this is
    (engine/claudecode.py call_own). Same key and rules as /mcp-bridge; never through the remote listener."""
    from .engine import claudecode

    auth = request.headers.get("authorization") or ""
    if _through_remote(request) or not hmac.compare_digest(auth, f"Bearer {claudecode.BRIDGE_KEY}") or key not in claudecode.OWN_RUNS:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    if request.method == "GET":
        return FastResponse(status_code=405)
    if request.method == "DELETE":
        return FastResponse(status_code=200)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, status_code=400)
    if isinstance(body, list):
        out = [r for r in [await _own_one(key, x) for x in body] if r is not None]
        return JSONResponse(out) if out else FastResponse(status_code=202)
    r = await _own_one(key, body)
    return JSONResponse(r) if r is not None else FastResponse(status_code=202)


async def _own_one(key: str, msg: dict) -> dict | None:
    from .engine import claudecode

    if not isinstance(msg, dict) or "id" not in msg:
        return None  # a notification
    rid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}

    def ok(result: dict) -> dict:
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    if method == "initialize":
        return ok({"protocolVersion": params.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": claudecode.OWN, "version": __version__},
                   "instructions": "Rafiq's own AFH tools: the browser the user watches and takes over, AFH itself, the vault, memory, triggers."})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": claudecode.own_specs(key)})
    if method == "tools/call":
        return ok(await claudecode.call_own(key, str(params.get("name") or ""), params.get("arguments") or {}))
    if method in ("resources/list", "resources/templates/list", "prompts/list"):
        return ok({method.split("/")[0] if method != "resources/templates/list" else "resourceTemplates": []})
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Method not found: {method}"}}


@app.post("/api/claude-code/connect")
async def claude_code_connect():
    """Add the Claude plan's models to AFH once Claude Code is installed and signed in."""
    from .engine import claudecode

    return await claudecode.connect(engine)


@app.post("/api/claude-code/setup")
async def claude_code_setup(body: dict = Body(default={})):
    """The whole set-up from an app, a step at a time (engine/claudecode.py setup): install, sign in by link and
    code where there is no screen, connect."""
    from .engine import claudecode

    return await claudecode.setup(engine, body)


# ---- Google AI plan: the user's own Antigravity app (engine/agapp.py) ----------------------------------
# AFH never handles the Google sign-in: the user signs in inside Antigravity's own window; AFH asks its service.


@app.get("/api/antigravity-app/status")
async def antigravity_app_status():
    from .engine import agapp, config as provcfg

    st = await agapp.status()
    st["connected"] = agapp.PROVIDER_ID in (provcfg.load().get("providers") or {})
    st["quotaLine"] = agapp.quota_line(st.get("quota") or {})
    return st


@app.post("/api/antigravity-app/open")
async def antigravity_app_open():
    """Antigravity's own window: the user signs in there, on Google's own page."""
    from .engine import agapp

    if not agapp.service_command():
        return {"window": False, "download": agapp.DOWNLOAD}
    if not any(isinstance(r, agapp.AntigravityRun) for r in engine.runs.values()):
        agapp.stop_service()  # AFH's own copy is started again after the sign-in, and reads it
    return {"window": agapp.open_app(), "download": agapp.DOWNLOAD}


@app.post("/api/antigravity-app/connect")
async def antigravity_app_connect():
    """Add the plan's models to AFH once Antigravity is installed and signed in. Nothing secret is kept: the provider
    only says "the user's own Antigravity runs these"."""
    from .engine import agapp, config as provcfg
    from .engine.providers.catalog import entries

    st = await agapp.status()
    if not st.get("installed"):
        raise ValueError("Antigravity is not installed on this computer yet")
    if not st.get("signedIn"):
        raise ValueError("Antigravity is not signed in yet. Sign in in its window first")
    cat = entries()[agapp.PROVIDER_ID]
    base = {"name": cat["name"], "kind": cat["kind"], "base_url": "", "headers": {}, "extra": {}, "fetch_models": True,
            "catalog": agapp.PROVIDER_ID, "enabled": True}
    if not provcfg.accounts(agapp.PROVIDER_ID):
        provcfg.add_account(agapp.PROVIDER_ID, {"auth": {"type": "antigravity-app", "via": "antigravity-app"}}, base,
                            label="Google AI plan", activate=True)
    provcfg.upsert(agapp.PROVIDER_ID, {"fetch_models": True})
    engine.reload_providers()
    try:
        await engine.refresh_models(agapp.PROVIDER_ID)
    except Exception as err:
        log.info("antigravity models: %s", err)
    engine.publish({"type": "model.updated", "data": {}})
    return {"ok": True, "id": agapp.PROVIDER_ID, "models": st.get("models") or 0}


@app.post("/api/chatgpt-web/connect")
async def chatgpt_web_connect(body: dict = Body(...)):
    """Connect the ChatGPT normal-chat lane. mode "chrome" imports the session from the browser's
    cookie store; mode "paste" takes {text} (a session token or export). Returns {ok, account, plan,
    source} or {ok:false, reason, error} so the UI can offer paste when auto-import can't work."""
    from .engine import auth as provider_auth
    from .engine import chrome_import

    mode = str(body.get("mode") or "chrome")
    try:
        creds = chrome_import.parse_paste(str(body.get("text") or "")) if mode == "paste" else await _browser_chatgpt_login(body.get("browser"))
        info = await provider_auth.import_chatgpt_web(creds)
    except chrome_import.ImportError_ as exc:
        return {"ok": False, "reason": exc.reason, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "reason": "failed", "error": str(exc)}
    engine.reload_providers()
    warning = ""
    try:
        await engine.refresh_models("chatgpt-chat")
    except Exception as err:
        log.info("refresh after chatgpt-web connect: %s", err)
        warning = f"Connected, but ChatGPT's model list didn't load: {err}"
    engine.publish({"type": "model.updated", "data": {}})
    return {"ok": True, **info, "source": creds.get("source", ""), "warning": warning}


@app.post("/api/muse-web/connect")
async def muse_web_connect(body: dict = Body(...)):
    """Connect the Muse lane (muse.ai). mode "chrome" takes the muse.ai login from the browser (through the AFH
    extension, else the cookie file); mode "paste" takes {text}: the cookies. Returns {ok, account, source} or
    {ok:false, reason, error}, like /api/gemini-web/connect."""
    from .engine import auth as provider_auth
    from .engine import muse_import

    try:
        if str(body.get("mode") or "chrome") == "paste":
            creds = muse_import.parse_paste(str(body.get("text") or ""))
        else:
            creds = await muse_import.browser_login(body.get("browser"))
        info = await provider_auth.import_muse_web(creds)
    except muse_import.ImportError_ as exc:
        return {"ok": False, "reason": exc.reason, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "reason": "failed", "error": str(exc)}
    engine.reload_providers()
    warning = ""
    try:
        await engine.refresh_models("muse-chat")
    except Exception as err:
        log.info("refresh after muse-web connect: %s", err)
        warning = f"Connected, but Muse's model list didn't load: {err}"
    engine.publish({"type": "model.updated", "data": {}})
    return {"ok": True, **info, "source": creds.get("source", ""), "warning": warning}


async def _gemini_creds(body: dict) -> dict:
    from .engine import gemini_import

    if str(body.get("mode") or "chrome") == "paste":
        return gemini_import.parse_paste(str(body.get("text") or ""))
    return await gemini_import.browser_login(body.get("browser"))


@app.post("/api/gemini-web/accounts")
async def gemini_web_accounts(body: dict = Body(...)):
    """The Google accounts the browser is signed in to (/u/0 … /u/7) that open Gemini, so the user can sign in all of
    them or the ones they pick. Same modes as /connect. Returns {ok, accounts: [{index, account}], source}; saves nothing."""
    from .engine import auth as provider_auth
    from .engine import gemini_import

    try:
        creds = await _gemini_creds(body)
        found = await provider_auth.gemini_accounts(creds.get("cookies") or {}, creds.get("ua") or "")
    except gemini_import.ImportError_ as exc:
        return {"ok": False, "reason": exc.reason, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "reason": "failed", "error": str(exc)}
    have = {str((a.get("auth") or {}).get("account") or "").lower() for a in provcfg.accounts("gemini-chat")}
    return {"ok": True, "source": creds.get("source", ""),
            "accounts": [{"index": g["authuser"], "account": g.get("account") or "", "added": (g.get("account") or "").lower() in have}
                         for g in found]}


@app.post("/api/gemini-web/connect")
async def gemini_web_connect(body: dict = Body(...)):
    """Connect the Gemini normal-chat lane (gemini.google.com). mode "chrome" takes the Google login from the
    browser (through the AFH extension, else the cookie file); mode "paste" takes {text}: the cookies. ``accounts``:
    "all", a list of places in the browser's account list (/u/N), or nothing for the first one. Returns
    {ok, account, accounts, source} or {ok:false, reason, error}, like /api/chatgpt-web/connect."""
    from .engine import auth as provider_auth
    from .engine import gemini_import

    pick = body.get("accounts")
    if pick not in (None, "all"):
        pick = [int(n) for n in pick if str(n).isdigit() and 0 <= int(n) < provider_auth.GEMINI_ACCOUNTS] if isinstance(pick, list) else None
    try:
        creds = await _gemini_creds(body)
        info = await provider_auth.import_gemini_web(creds, pick)
    except gemini_import.ImportError_ as exc:
        return {"ok": False, "reason": exc.reason, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "reason": "failed", "error": str(exc)}
    engine.reload_providers()
    warning = ""
    try:
        await engine.refresh_models("gemini-chat")
    except Exception as err:
        log.info("refresh after gemini-web connect: %s", err)
        warning = f"Connected, but Gemini's model list didn't load: {err}"
    engine.publish({"type": "model.updated", "data": {}})
    return {"ok": True, **info, "source": creds.get("source", ""), "warning": warning}


async def _browser_chatgpt_login(browser: str | None) -> dict:
    """The ChatGPT login from the user's browser. Through the AFH extension when it is connected (works
    with the browser open and with app-bound cookies); otherwise from the cookie file, which needs the
    browser closed."""
    from .engine import chrome_import
    from .engine.tools.chrome import EXTENSION

    link = EXTENSION.link if EXTENSION.connected else None
    if link is not None and (not browser or link.name.lower() == str(browser).lower()):
        try:
            return await chrome_import.read_via_extension(link) | {"source": f"{link.name}, through the AFH extension"}
        except chrome_import.ImportError_:
            raise
        except Exception as err:  # the extension is paused, or an older one: try the file
            log.info("chatgpt-web via the extension: %s", err)
    try:
        return await asyncio.to_thread(chrome_import.read_browser_session, browser)
    except chrome_import.ImportError_ as exc:
        if exc.reason in ("locked", "app_bound") and link is None:
            exc.message += (" Or add the AFH extension to your browser (Settings → Agent → Your Chrome), "
                            "and AFH reads the login with the browser open.")
        raise


@app.post("/api/providers/{pid}/logout")
def provider_logout(pid: str):
    """Forget a sign-in. Subscription providers (ChatGPT, Copilot) go away; OpenRouter keeps nothing either."""
    p = provcfg.entry(pid)
    if not p:
        raise KeyError(pid)
    provcfg.remove(pid)
    _forget_default(pid)
    engine.reload_providers()
    engine.publish({"type": "model.updated", "data": {}})
    return {"ok": True}


def _forget_default(pid: str) -> None:
    """A removed provider can't stay the default model; the picker falls back to the first one left."""
    ref = engine.settings().get("defaultModel")
    if isinstance(ref, dict) and ref.get("providerID") == pid:
        store.replace_setting("defaultModel", None)


# ---- MCP servers -----------------------------------------------------------------


def _kv(text: str | dict | None) -> dict[str, str]:
    if isinstance(text, dict):
        return {str(k): str(v) for k, v in text.items()}
    out = {}
    for line in (text or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
        elif ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def _mcp_servers() -> list[dict]:
    return [s for s in (store.load_settings().get("mcp") or {}).get("servers", []) if isinstance(s, dict) and s.get("name")]


def _save_mcp(servers: list[dict]) -> None:
    store.save_settings({"mcp": {"servers": servers}})


@app.get("/api/mcp")
def list_mcp():
    status = {s["name"]: s for s in (engine.mcp.status() if engine.mcp else [])}
    out = []
    mine = _mcp_servers()
    taken = {s["name"] for s in mine}
    for s in [*mine, *(x for x in plugins.mcp_servers() if x["name"] not in taken)]:
        st = status.get(s["name"], {})
        out.append({"name": s["name"], "source": "plugin" if s.get("plugin") else "afh", **({"plugin": s["plugin"]} if s.get("plugin") else {}), "type": s.get("type", "local"), "command": s.get("command"), "url": s.get("url"), "disabled": bool(s.get("disabled")),
                    "environment": {k: "••••" for k in (s.get("environment") or {})}, "headers": {k: "••••" for k in (s.get("headers") or {})},
                    "status": {"status": "disabled" if s.get("disabled") else st.get("status", "pending"), "error": st.get("error"), "tools": st.get("tools", 0)}})
    return out


@app.post("/api/mcp")
def add_mcp(body: dict = Body(...)):
    name = body["name"].strip()
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,60}$", name):
        raise ValueError("Server name may use letters, numbers, - _ .")
    if body.get("type") == "remote":
        if not str(body.get("url", "")).startswith(("http://", "https://")):
            raise ValueError("Remote servers need an http(s) URL")
        entry: dict[str, Any] = {"name": name, "type": "remote", "url": body["url"].strip()}
        if headers := _kv(body.get("headers")):
            entry["headers"] = headers
    else:
        command = body.get("command")
        if isinstance(command, str):
            command = shlex.split(command, posix=False)
        command = [str(part).strip('"') for part in command or [] if str(part).strip()]
        if not command:
            raise ValueError("Local servers need a command")
        entry = {"name": name, "type": "local", "command": command}
        if env := _kv(body.get("environment")):
            entry["environment"] = env
    servers = [s for s in _mcp_servers() if s["name"] != name] + [entry]
    _save_mcp(servers)
    return restart_soon()


@app.post("/api/mcp/{name}/enabled")
def toggle_mcp(name: str, body: dict = Body(...)):
    servers = _mcp_servers()
    for s in servers:
        if s["name"] == name:
            s["disabled"] = not bool(body["enabled"])
            break
    else:
        raise KeyError(name)
    _save_mcp(servers)
    return restart_soon()


@app.delete("/api/mcp/{name}")
def remove_mcp(name: str):
    _save_mcp([s for s in _mcp_servers() if s["name"] != name])
    return restart_soon()


@app.post("/api/mcp/{name}/reconnect")
async def reconnect_mcp(name: str):
    if not engine.mcp:
        raise ValueError("MCP is not running")
    ok = await engine.mcp.reconnect(name)
    engine.publish({"type": "mcp.status.changed", "data": {}})
    return {"ok": ok}


# ---- connectors ---------------------------------------------------------------------------


@app.get("/api/connectors")
async def list_connectors(refresh: bool = False):
    connectors.ENGINE = engine
    if refresh:
        await connectors.refresh_catalog(force=True)
    else:
        asyncio.create_task(connectors.refresh_catalog())
    await connectors.ready()
    return connectors.public()


@app.post("/api/connectors/{cid}/connect")
async def connect_connector(cid: str, body: dict = Body(default={})):
    connectors.ENGINE = engine
    return await connectors.connect(cid, token=str((body or {}).get("token") or ""))


@app.get("/api/connectors/back")
async def connector_came_back(request: Request):
    """Where the AFH server hands over a sign-in that was started on the user's phone (engine/connectors.py)."""
    ok, title, text = await connectors.came_back(request.url.query)
    return HTMLResponse(connectors.back_page(ok, title, text), status_code=200 if ok else 400, headers={"cache-control": "no-store"})


@app.post("/api/connectors/{cid}/cancel")
def cancel_connector(cid: str):
    connectors.cancel(cid)
    return {"ok": True}


@app.post("/api/connectors/{cid}/enabled")
async def toggle_connector(cid: str, body: dict = Body(...)):
    await connectors.set_enabled(cid, bool(body.get("enabled")))
    return connectors.public()


@app.delete("/api/connectors/{cid}")
async def disconnect_connector(cid: str):
    await connectors.disconnect(cid)
    return connectors.public()


@app.post("/api/connectors/custom")
async def add_custom_connector(body: dict = Body(...)):
    """Any app's remote MCP server by its address. ``auth``: oauth, token, none, or auto (ask the address how it signs in)."""
    connectors.ENGINE = engine
    url, auth, token = str(body.get("url") or ""), str(body.get("auth") or "oauth"), str(body.get("token") or "")
    if auth == "auto":
        auth = await connectors.detect(url)
    if auth == "token" and not token.strip():
        return {"needs": "token"}
    had = {k for k, rec in (connectors.load().get("connected") or {}).items() if rec.get("connected")}
    cid = connectors.add_custom(str(body.get("name") or ""), url, auth, str(body.get("header") or ""))
    try:
        result = await connectors.connect(cid, token=token)
    except Exception:
        if cid not in had:
            await connectors.disconnect(cid)
        raise
    return {"id": cid, **result}


@app.get("/api/connectors/registry")
async def search_connector_registry(q: str = ""):
    """Servers from the public MCP registry that match: thousands of apps beyond AFH's own catalog."""
    return {"servers": await connectors.registry(q)}


@app.put("/api/connectors/google")
def set_google_client(body: dict = Body(...)):
    connectors.set_google(str(body.get("clientId") or ""), str(body.get("clientSecret") or ""))
    return connectors.public()


@app.post("/api/restart")
def restart():
    return restart_soon()


# ---- skills store --------------------------------------------------------------------


@app.get("/api/skills/search")
def skills_search(q: str, limit: int = 30):
    return skills_store.search(q, limit=min(max(limit, 1), 100))


@app.get("/api/skills/browse")
def skills_browse(view: str = "trending", page: int = 0):
    return skills_store.browse(view=view, page=max(page, 0), per_page=40)


@app.get("/api/skills/curated")
def skills_curated():
    return skills_store.curated()


@app.get("/api/skills/detail")
def skills_detail(source: str, slug: str):
    detail = skills_store.detail(source, slug)
    try:
        audit = skills_store.audit(source, slug)
    except Exception:
        audit = None
    return {"detail": detail, "audit": audit}


@app.get("/api/skills/installed")
def skills_installed(directory: str | None = None):
    return skills_store.installed(project_dir=directory)


@app.post("/api/skills/install")
def skills_install(body: dict = Body(...)):
    scope = "project" if body.get("scope") == "project" else "global"
    return skills_store.install(body["source"], body["slug"], scope=scope, project_dir=body.get("directory"))


@app.post("/api/skills/install-from")
async def skills_install_from(body: dict = Body(...)):
    """A skill from anywhere: a GitHub/Git link (a repo or one folder of it), owner/repo, a link to a SKILL.md
    or a .zip, or a folder, SKILL.md or .zip on this computer. A source with several skills installs them all."""
    from .engine.install import install_skill

    source = str(body.get("source") or "").strip()
    if not source:
        raise ValueError("Paste a link or a path")
    scope = "project" if body.get("scope") == "project" else "global"
    if scope == "project" and not body.get("directory"):
        raise ValueError("Open a project first to install a skill for it only")
    return await install_skill(source, scope, body.get("directory") or str(Path.home()))


@app.delete("/api/skills")
def skills_uninstall(body: dict = Body(...)):
    scope = "project" if body.get("scope") == "project" else "global"
    return {"ok": skills_store.uninstall(body["slug"], scope=scope, project_dir=body.get("directory"))}


@app.post("/api/skills/check-updates")
def skills_check_updates(body: dict = Body(default={})):
    return skills_store.check_updates(project_dir=body.get("directory"))


# ---- session transfer ----------------------------------------------------------------------


@app.get("/api/sessions/{sid}/export")
def session_export(sid: str):
    payload = engine.export_session(sid)
    title = re.sub(r"[^A-Za-z0-9._-]+", "-", (payload.get("info") or {}).get("title") or sid)[:60].strip("-") or sid
    return JSONResponse(payload, headers={"Content-Disposition": f'attachment; filename="{title}.afh-session.json"'})


@app.post("/api/sessions/import")
def session_import(body: dict = Body(...)):
    """Import an .afh-session.json / OpenCode export, given inline or as a file path."""
    payload = body.get("payload")
    if not payload and body.get("path"):
        payload = json.loads(Path(body["path"]).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Nothing to import")
    if body.get("preview"):
        return transfer.summarize(payload)
    return transfer.import_session(engine, payload, body["directory"])


@app.get("/api/import/zadloop")
def zadloop_list():
    return transfer.list_zadloop_sessions()


@app.post("/api/import/zadloop")
def zadloop_import(body: dict = Body(...)):
    payload = transfer.load_zadloop(body["path"])
    if body.get("preview"):
        return transfer.summarize(payload)
    return transfer.import_session(engine, payload, body["directory"])


@app.post("/api/import/file")
def import_file(body: dict = Body(...)):
    """Import any supported file the user picked: an AFH/OpenCode export (.json), or a Zadloop /
    DeepSeek Harness session (a .zip export, a .jsonl / .jsonl.zstd log, or a session folder)."""
    path = Path(body["path"])
    if not path.exists():
        raise ValueError(f"File not found: {path}")
    if path.suffix.lower() == ".json" and not zipfile_is(path):
        payload = json.loads(path.read_text(encoding="utf-8"))
    else:
        payload = transfer.load_zadloop(str(path))  # zip / jsonl / zstd / folder
    if body.get("preview"):
        return transfer.summarize(payload)
    return transfer.import_session(engine, payload, body["directory"])


def zipfile_is(path: Path) -> bool:
    import zipfile

    try:
        return path.is_file() and zipfile.is_zipfile(str(path))
    except OSError:
        return False


# ---- OpenCode migration ------------------------------------------------------------------------


@app.get("/api/migrate/opencode")
def migrate_status():
    settings = store.load_settings()
    out = {**migrate.available(), "done": bool(((settings.get("migration") or {}).get("opencode") or {}).get("done"))}
    if out["db"]:
        try:
            out["sessions"] = len(migrate.list_sessions())
        except Exception as err:
            out["error"] = str(err)
    return out


@app.post("/api/migrate/opencode")
def migrate_run(body: dict = Body(default={})):
    result = migrate.migrate_all(engine, sessions=bool(body.get("sessions", True)))
    engine.reload_providers()
    restart_soon()
    return result


# ---- delegation --------------------------------------------------------------------


@app.get("/api/delegation")
def get_delegation():
    return store.load_settings()["delegation"]


@app.put("/api/delegation")
def put_delegation(body: dict = Body(...)):
    delegates = []
    seen = set()
    for d in body.get("delegates", []):
        did = str(d.get("id", "")).strip().lower()
        if not IDENT.match(did) or did in {store.LEADER_ID, "build", "plan", "redteam", "general"} or did in seen:
            raise ValueError(f"Delegate id '{did}' is invalid or reserved")
        seen.add(did)
        delegates.append({"id": did, "name": str(d.get("name") or did)[:60], "model": d.get("model") if isinstance(d.get("model"), dict) else None,
                          "job": str(d.get("job", ""))[:4000], "system": str(d.get("system", ""))[:20000], "enabled": bool(d.get("enabled", True)),
                          "readonly": bool(d.get("readonly", False)), "color": d.get("color") or None})
    store.save_settings({"delegation": {"leaderInstructions": str(body.get("leaderInstructions", ""))[:8000], "delegates": delegates,
                                        "builtinHelper": bool(body.get("builtinHelper", True))}})
    engine.publish({"type": "agent.updated", "data": {}})
    return {"ok": True}


# ---- remote control ------------------------------------------------------------------------


@app.get("/api/remote/ping")
def remote_ping():
    return {"app": "agent-flow-harness", "version": __version__, "remote": bool(remote.state["server"])}


@app.post("/api/remote/login")
def remote_login(body: dict = Body(...)):
    try:
        token = remote.login(str(body.get("password", "")))
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=429)
    if not token:
        return JSONResponse({"error": "Wrong password"}, status_code=401)
    return {"token": token}


@app.get("/api/remote")
def remote_status():
    return remote.status()


@app.put("/api/remote")
def remote_update(body: dict = Body(...)):
    current = store.load_settings().get("remote") or {}
    patch: dict[str, Any] = {}
    if "enabled" in body:
        patch["enabled"] = bool(body["enabled"])
    if body.get("password"):
        if len(str(body["password"])) < 6:
            raise ValueError("Use a password of at least 6 characters")
        patch["passwordHash"] = remote.hash_password(str(body["password"]))
    if "tunnel" in body:
        patch["tunnel"] = "cloudflare" if body["tunnel"] == "cloudflare" else "none"
    if body.get("port"):
        patch["port"] = int(body["port"])
    elif not current.get("port"):
        patch["port"] = remote.free_port()
    store.save_settings({"remote": patch})
    s = remote.settings()
    if s["enabled"] and not s["passwordHash"]:
        raise ValueError("Set a password before turning remote control on")
    remote.apply(s)
    return remote.status()


@app.post("/api/remote/disconnect-all")
def remote_disconnect_all():
    remote.state["tokens"].clear()
    return {"ok": True}


# ---- AFH account (remote access from the phone apps, through agentflowharness.com) ----------------


@app.get("/api/sync")
def sync_state():
    """One set with the account's other devices: where it stands (engine/sync.py)."""
    from .engine import sync

    return sync.view()


@app.post("/api/sync/now")
async def sync_now():
    from .engine import sync

    try:
        return await sync.sync_once()
    except Exception as exc:  # noqa: BLE001 - said in the app
        sync.state.update(status="error", error=str(exc)[:200] or type(exc).__name__)
        return sync.view()


@app.get("/api/cloud")
def cloud_status():
    return cloud.status()


@app.post("/api/cloud/link")
def cloud_link(body: dict = Body(default={})):
    # signing in happens on the website; this only starts it and returns the page to open
    return cloud.link_start(str(body.get("name") or ""))


@app.post("/api/cloud/link/cancel")
def cloud_link_cancel():
    return cloud.link_cancel()


@app.post("/api/cloud/signout")
def cloud_signout():
    return cloud.sign_out()


@app.put("/api/cloud")
def cloud_update(body: dict = Body(...)):
    if isinstance(body.get("tasks"), dict):  # whether this computer takes tasks from the account's other computers, and how
        from .engine import peers

        t = body["tasks"]
        peers.set_config(accept=t.get("accept") if "accept" in t else None, mode=t.get("mode") if "mode" in t else None,
                         projects=t.get("projects") if "projects" in t else None, manage=t.get("manage") if "manage" in t else None)
    if "enabled" in body:
        return cloud.set_enabled(bool(body.get("enabled")))
    return cloud.status()


@app.get("/api/computers")
async def computers_list():
    """The account's other computers, for the settings page and the terminal."""
    from .engine import peers

    try:
        return {"computers": await peers.computers(), "tasks": peers.config()}
    except peers.PeerError as exc:
        return {"computers": [], "tasks": peers.config(), "error": str(exc)}


# ---- the Agent page: the account's computers, the tasks sent to them and the ones done here ----------


def _peer_error(exc: Exception) -> JSONResponse:
    return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/agent")
async def agent_overview(fresh: bool = False):
    from .engine import peers

    return await peers.overview(engine, fresh)


@app.put("/api/agent")
async def agent_update(body: dict = Body(...)):
    from .engine import peers

    if "agent" in body:
        peers.set_agent(str(body.get("agent") or ""), picked=True)
    if "sync" in body:  # the account's Sync: needs the account
        try:
            await peers.set_sync(bool(body.get("sync")))
        except peers.PeerError as exc:
            return _peer_error(exc)
    return await peers.overview(engine, fresh="sync" in body)


@app.get("/api/agent/chat")
async def agent_chat():
    """The agent's conversation, wherever the agent lives (this computer, or another one through the AFH server)."""
    from .engine import peers

    try:
        return {**(await peers.agent_call(engine, "view")), "home": peers.home()}
    except peers.PeerError as exc:
        return {"error": str(exc), "home": peers.home(), "messages": [], "waiting": [], "state": "idle", "profile": {"name": peers.DEFAULT_NAME}}


@app.post("/api/vault")
async def vault_do(body: dict = Body(default={})):
    """The user's vault, from the lock in the message box (Windows, terminal, phone): values go in and never come out.
    A secret added from a thread belongs to that thread's project, so its threads use it without asking again."""
    from .engine import vault

    body = dict(body)
    sid, directory = body.pop("sessionID", None), body.pop("directory", None)
    body.pop("project", None)
    project = (engine.memory_project(str(sid)) if sid else "") or str(directory or "")
    if body.get("action") == "save" and not body.get("was"):
        body["by"] = "you"
        if project:
            body["project"] = project
    before = {i["name"] for i in vault.items()}
    out = vault.change(body)
    return {**out, "here": vault.names_of(project), "saved": next((i["name"] for i in out["items"] if i["name"] not in before), vault.slug(body.get("was")) or "")}


@app.post("/api/agent/chat/{what}")
async def agent_chat_do(what: str, request: Request, body: dict = Body(default={})):
    from .engine import peers

    if what not in ("send", "stop", "pause", "desk", "move", "profile", "memory", "routine", "trigger", "channel", "models", "model", "usage", "vault", "people", "apps", "call", *peers.COMPANION):
        raise KeyError(what)
    if what == "apps":
        # from the phone (or the website) an app is connected too: its sign-in page opens there and comes back through
        # the AFH server. What stays on the computer: its own Google client, and taking over another computer's sign-in.
        away = _away(request)
        if away and str(body.get("op") or "list") not in ("list", "enabled", "connect", "cancel", "disconnect", "custom", "rename"):
            return JSONResponse({"error": "That is set up on the computer AFH runs on"}, status_code=403)
        body = {**body, "back": "relay" if away else ""}
    if what == "send":
        # typed on a phone or the website: its answer is told to the phones too, in case the app is closed by then
        from .engine import push

        away = _away(request)
        push.sent_from("away" if away else "here")
        body = {**body, "away": away}
    try:
        return {**(await peers.agent_call(engine, what, body)), "home": peers.home()}
    except peers.PeerError as exc:
        return _peer_error(exc)


@app.get("/api/agent/call")
async def agent_call_ready(lang: str = "en"):
    """Whether a live voice call can be made from this window, and the voices it can be made with."""
    from .engine import livecall

    p = livecall.provider(engine)
    if p is None:
        return {"live": False, "voices": []}
    try:
        return {"live": True, "voices": await livecall.voices(p, lang[:5] or "en")}
    except livecall.CallError as exc:
        return {"live": False, "voices": [], "error": str(exc)}


@app.post("/api/agent/call/{what}")
async def agent_call_do(what: str, request: Request, body: dict = Body(default={})):
    """A live voice call with the agent from this window (engine/livecall.py): ``start`` answers the window's WebRTC
    offer, ``tell`` writes a result into the call's chat, ``end`` hangs up. The microphone and the speaker are this
    computer's, so it is not something the phone or the website can ask for."""
    from .engine import livecall, peers

    if what not in ("start", "tell", "end"):
        raise KeyError(what)
    if _away(request):
        return JSONResponse({"error": "A call from the computer is made at the computer"}, status_code=403)
    try:
        if what == "start":
            if livecall.provider(engine) is None:
                raise livecall.CallError("The live voice needs ChatGPT (chat): sign in to it in Settings → Models & accounts.")
            async def brief() -> str:
                told = await peers.agent_call(engine, "call", {})
                if not told.get("brief"):
                    raise livecall.CallError("The computer your agent lives on needs AFH 1.51 or newer for a call.")
                return told["brief"]

            try:
                offset = int(body.get("offset") or 0)
            except (TypeError, ValueError):
                offset = 0
            return await livecall.start(engine, brief, str(body.get("sdp") or ""), voice=str(body.get("voice") or ""),
                                        locale=str(body.get("locale") or "en-US")[:12], timezone=str(body.get("timezone") or "UTC")[:60],
                                        offset_min=offset, again=str(body.get("again") or ""), chat=str(body.get("chat") or ""),
                                        parent=str(body.get("parent") or ""))
        if what == "tell":
            return await livecall.tell(engine, str(body.get("id") or ""), str(body.get("text") or ""),
                                       chat=str(body.get("chat") or ""), parent=str(body.get("parent") or ""))
        await livecall.end(engine, str(body.get("id") or ""))
        return {"ok": True}
    except livecall.CallError as exc:
        return JSONResponse({"error": str(exc), **({"limit": True} if exc.limit else {})}, status_code=400)
    except peers.PeerError as exc:
        return _peer_error(exc)


@app.get("/api/agent/file")
async def agent_file(path: str, full: bool = False):
    """A picture that was sent to the agent, as its chat shows it, wherever the agent lives."""
    import base64

    from .engine import peers

    try:
        got = await peers.agent_call(engine, "file", {"path": path, "full": full})
        return FastResponse(base64.b64decode(got["data"]), media_type=str(got["mime"]), headers={"cache-control": "private, max-age=604800"})
    except (peers.PeerError, ValueError, KeyError, TypeError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)


@app.post("/api/agent/file/piece")
async def agent_file_piece(body: dict = Body(...)):
    """Part of a file of its conversation, for an AFH that reaches this one down an SSH line."""
    from .engine import peers

    try:
        return await peers.agent_call(engine, "file", {"path": body.get("path"), "at": int(body.get("at") or 0), "most": body.get("most")})
    except (peers.PeerError, ValueError, TypeError, OSError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)


@app.get("/api/agent/file/whole")
async def agent_file_whole(path: str, request: Request, save: bool = False, at: int | None = None):
    """A file of its conversation as it is, wherever the agent lives: to play (the player jumps about in it with ranges),
    open or save. It is carried piece by piece; a phone asks for the pieces itself with `at`."""
    import base64
    from urllib.parse import quote

    from .engine import peers

    async def piece(start: int) -> dict:
        return await peers.agent_call(engine, "file", {"path": path, "at": start})

    ranged = re.match(r"bytes=(\d+)-(\d*)$", request.headers.get("range") or "") if at is None else None
    start = int(ranged.group(1)) if ranged else int(at or 0)
    try:
        first = await piece(start)
        size, mime, data = int(first["size"]), str(first["mime"]), base64.b64decode(first["data"])
    except (peers.PeerError, ValueError, KeyError, TypeError, OSError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    inline = not save and (mime.split("/")[0] in ("audio", "video") or mime in ("image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf"))
    headers = {"accept-ranges": "bytes", "cache-control": "private, max-age=3600", "x-content-type-options": "nosniff", "x-afh-size": str(size),
               "content-disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(str(first.get('name') or 'file'))}"}
    if not inline or mime != "application/pdf":  # (a browser's own PDF page needs its scripts)
        headers["content-security-policy"] = "default-src 'none'"
    if at is not None:
        return FastResponse(data, media_type=mime, headers=headers)
    if start and start >= size:
        return FastResponse(status_code=416, headers={"content-range": f"bytes */{size}"})
    end = min(size, int(ranged.group(2)) + 1) if ranged and ranged.group(2) else size

    async def body():
        pos, buf = start, data
        while buf and pos < end:
            yield buf[:end - pos]
            pos += len(buf)
            if pos < end:
                try:
                    buf = base64.b64decode((await piece(pos))["data"])
                except (peers.PeerError, ValueError, KeyError, TypeError, OSError):
                    return  # the line dropped: the player asks again from where it stopped

    headers["content-length"] = str(end - start)
    if ranged:
        headers["content-range"] = f"bytes {start}-{end - 1}/{size}"
    return StreamingResponse(body(), status_code=206 if ranged else 200, media_type=mime, headers=headers)


@app.get("/api/agent/screen")
async def agent_screen():
    """What the agent's browser shows right now (a small JPEG), wherever the agent lives."""
    from .engine import peers

    try:
        return await peers.agent_call(engine, "screen")
    except peers.PeerError as exc:
        return {"open": False, "error": str(exc)}


@app.get("/api/agent/device/stream")
async def agent_device_stream():
    """The agent's browser, live: pictures as the page changes, where it is, what its pointer is doing (engine/device.py)."""
    from .engine import device, peers

    return StreamingResponse(peers.device_stream(engine), media_type=device.CONTENT_TYPE, headers={"cache-control": "no-store", "x-accel-buffering": "no"})


@app.post("/api/agent/device")
async def agent_device(body: dict = Body(default={})):
    """The user at the wheel of the agent's browser: take control, their mouse and keys, the address bar, hand it back."""
    from .engine import peers

    try:
        return await peers.agent_call(engine, "device", body)
    except peers.PeerError as exc:
        return _peer_error(exc)


@app.post("/api/agent/desk")
async def agent_desk(body: dict = Body(...)):
    """One of the user's computers asking this Rafiq for work, down its SSH line (engine/desk.py). Held up to half a minute."""
    from .engine import desk

    try:
        return await desk.poll(body)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/agent/pulse")
async def agent_pulse():
    """The agent's state and newest message, for the sidebar to tell the user about a new one while the page is closed."""
    from .engine import peers

    try:
        return {**(await peers.agent_call(engine, "pulse")), "home": peers.home()}
    except peers.PeerError as exc:
        return {"error": str(exc), "home": peers.home(), "state": "off", "last": None}


@app.get("/api/agent/install")
def agent_install_state():
    """Putting the agent on a server over SSH, or keeping it awake on this computer (engine/agent_install.py)."""
    from .engine import agent_install

    return agent_install.state()


@app.post("/api/agent/install/{what}")
async def agent_install_do(what: str, request: Request, body: dict = Body(default={})):
    from .engine import agent_install

    if _away(request):
        return JSONResponse({"error": "The agent is installed from the computer AFH runs on"}, status_code=403)
    if what == "key":
        return agent_install.make_key()
    if what == "check":
        return await agent_install.check(str(body.get("host") or ""), int(body.get("port") or 22))
    if what == "start":
        return agent_install.start(engine, body)
    if what == "forget":
        return agent_install.forget(str(body.get("host") or ""))
    if what == "forget-line":  # this computer lets go of its line to a server (Rafiq stays there)
        from .engine import line, peers

        lid = str(body.get("id") or "")
        line.remove(lid)
        if peers.home() == lid:
            peers.set_agent("")
        return agent_install.state()
    raise KeyError(what)


@app.post("/api/agent/chat/answer/{rid}")
async def agent_chat_answer(rid: str, body: dict = Body(default={})):
    from .engine import peers

    try:
        return {**(await peers.agent_call(engine, "answer", body, rid)), "home": peers.home()}
    except peers.PeerError as exc:
        return _peer_error(exc)


@app.post("/api/agent/tasks")
async def agent_send(body: dict = Body(...)):
    from .engine import peers

    try:
        return await peers.send_direct(engine, str(body.get("to") or ""), str(body.get("task") or ""), str(body.get("title") or ""))
    except peers.PeerError as exc:
        return _peer_error(exc)


@app.get("/api/agent/tasks/{tid}")
async def agent_task(tid: str):
    from .engine import peers

    try:
        return await peers.refresh(engine, tid)
    except peers.PeerError as exc:
        return _peer_error(exc)


@app.post("/api/agent/tasks/{tid}/reply")
async def agent_task_reply(tid: str, body: dict = Body(...)):
    from .engine import peers

    try:
        return await peers.reply_direct(engine, tid, str(body.get("text") or ""))
    except peers.PeerError as exc:
        return _peer_error(exc)


@app.post("/api/agent/tasks/{tid}/stop")
async def agent_task_stop(tid: str):
    from .engine import peers

    try:
        return await peers.stop_direct(engine, tid)
    except peers.PeerError as exc:
        return _peer_error(exc)


@app.delete("/api/agent/tasks/{tid}")
def agent_task_forget(tid: str):
    from .engine import peers

    peers.forget(tid)
    return {"ok": True}


@app.api_route("/api/hook/{key}", methods=["GET", "POST"])
async def agent_hook(key: str, request: Request):
    """A hook trigger's link was opened (engine/triggers.py): through the AFH server's /relay/hook/ from anywhere, or
    on this computer itself. The key in the address is the whole of its permission: it wakes the agent, nothing else."""
    from .engine import triggers

    body = (await request.body())[:triggers.HOOK_MOST].decode("utf-8", "replace")
    said = "\n".join(x for x in (request.url.query[:1000], body) if x.strip())
    if not await triggers.hooked(engine, key, said):
        raise KeyError("hook")
    return {"ok": True}


# ---- what another computer of the same account may ask of this one (engine/peers.py) ----------------
#
# Reached only through the relay's /relay/api/peer/ path: afh/cloud.py adds x-afh-peer to a request the relay
# marked as coming from one of the account's computers, and drops that header from everything else.


def _peer(request: Request) -> dict:
    from .engine import peers

    peer = peers.peer_of(request.headers.get("x-afh-peer")) if request.headers.get("x-afh-via") == "relay" else None
    if not peer:
        raise KeyError("peer")
    return peer


@app.post("/api/peer/move/{mid}")
def peer_move(mid: str, request: Request, body: dict = Body(...)):
    """A session coming here from another of the user's computers, in pieces, then landed (engine/move.py)."""
    from .engine import move

    peer = _peer(request)
    try:
        return move.receive(engine, peer, mid, body)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    except move.MoveError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/sessions/{sid}/move")
async def session_move(sid: str, body: dict = Body(...)):
    """Continue this session on another computer of the account: its files, chat and context go there (engine/move.py)."""
    from .engine import move, peers

    try:
        return await move.send(engine, sid, str(body.get("to") or ""))
    except (move.MoveError, peers.PeerError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/peer/info")
def peer_info(request: Request):
    from .engine import peers

    _peer(request)
    return peers.info(engine)


@app.post("/api/peer/tasks")
async def peer_task_start(request: Request, body: dict = Body(...)):
    from .engine import peers

    peer = _peer(request)
    try:
        return await peers.start_task(engine, peer, body)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)


@app.get("/api/peer/chat")
def peer_chat(request: Request):
    from .engine import peers

    _peer(request)
    try:
        peers._may_chat(engine)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    return peers.chat_view(engine)


@app.post("/api/peer/chat/{what}")
async def peer_chat_do(what: str, request: Request, body: dict = Body(default={})):
    from .engine import peers

    _peer(request)
    try:
        peers._may_chat(engine)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    if what == "message":
        from .engine import push

        push.sent_from("away" if body.get("away") else "here")
        return await peers.chat_send(engine, str(body.get("text") or ""), attach=body.get("attach"), voice=bool(body.get("voice")))
    if what == "file":
        if body.get("at") is not None:  # a song, piece by piece
            return await asyncio.to_thread(peers.chat_piece, engine, body.get("path"), body.get("at"), body.get("most"))
        return peers.chat_file(engine, str(body.get("path") or ""), bool(body.get("full")))
    if what == "stop":
        return peers.chat_stop(engine)
    if what == "pause":
        return peers.chat_pause(engine, bool(body.get("on", True)))
    if what == "desk":
        try:
            return await peers.desk_change(engine, body)
        except (KeyError, ValueError) as exc:
            return JSONResponse({"error": str(exc).strip("'") or "Not found"}, status_code=400)
    if what == "call":
        return peers.call_said(engine, body.get("said")) if body.get("said") is not None else peers.call_brief(engine)
    if what == "memory":
        return peers.memory_change(engine, body)
    if what == "routine":
        return await peers.routine_change(engine, body)
    if what == "trigger":
        from .engine import triggers

        return await triggers.change(engine, body)
    if what == "channel":
        from .engine import channels

        return await channels.change(engine, body)
    if what == "models":
        return peers.models(engine)
    if what == "usage":
        return await peers.agent_usage(engine, bool(body.get("force")))
    if what == "model":
        return peers.set_model(engine, body)
    if what == "vault":
        from .engine import vault

        return vault.change(body)
    if what == "people":
        from .engine import people

        return await people.change(engine, body)
    if what == "apps":
        return await peers.apps_change(engine, body)
    if what in peers.COMPANION:
        return await peers.companion_call(engine, what, body)
    raise KeyError(what)


@app.get("/api/peer/screen")
async def peer_screen(request: Request):
    from .engine import peers

    _peer(request)
    try:
        peers._may_chat(engine)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    return await peers.screen(engine)


@app.get("/api/peer/device/stream")
async def peer_device_stream(request: Request):
    from .engine import device, peers

    _peer(request)
    try:
        peers._may_chat(engine)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    return StreamingResponse(device.stream(engine), media_type=device.CONTENT_TYPE, headers={"cache-control": "no-store"})


@app.post("/api/peer/device")
async def peer_device(request: Request, body: dict = Body(default={})):
    from .engine import device, peers

    _peer(request)
    try:
        peers._may_chat(engine)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    return await device.control(engine, body)


@app.get("/api/peer/pulse")
def peer_pulse(request: Request):
    from .engine import peers

    _peer(request)
    try:
        peers._may_chat(engine)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    return peers.pulse(engine)


@app.post("/api/peer/chat/answer/{rid}")
def peer_chat_answer(rid: str, request: Request, body: dict = Body(default={})):
    from .engine import peers

    _peer(request)
    try:
        peers._may_chat(engine)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    return peers.chat_answer(engine, rid, body)


@app.post("/api/peer/profile")
def peer_profile(request: Request, body: dict = Body(default={})):
    from .engine import peers

    _peer(request)
    try:
        peers._may_chat(engine)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    peers.set_profile(name=body.get("name"), instructions=body.get("instructions"), look=body.get("look"), personality=body.get("personality"))
    return peers.chat_view(engine)


@app.get("/api/peer/tasks/{sid}")
def peer_task(sid: str, request: Request):
    from .engine import peers

    return peers.view(engine, _peer(request), sid)


@app.post("/api/peer/tasks/{sid}/message")
async def peer_task_message(sid: str, request: Request, body: dict = Body(...)):
    from .engine import peers

    return await peers.task_message(engine, _peer(request), sid, str(body.get("text") or ""), body.get("model"), body.get("effort"), body.get("lesson"))


@app.post("/api/peer/tasks/{sid}/move")
async def peer_task_move(sid: str, request: Request):
    """The agent that started this task takes its session (files, chat, context) back to its own machine (engine/move.py)."""
    from .engine import move, peers

    peer = _peer(request)
    try:
        peers._owned(engine, peer, sid)
        return await move.send(engine, sid, peer["id"])
    except KeyError:
        return JSONResponse({"error": "No such task"}, status_code=404)
    except (move.MoveError, peers.PeerError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/peer/tasks/{sid}/stop")
def peer_task_stop(sid: str, request: Request):
    from .engine import peers

    return peers.task_stop(engine, _peer(request), sid)


@app.post("/api/peer/tasks/{sid}/answer")
def peer_task_answer(sid: str, request: Request, body: dict = Body(default={})):
    """The user's answer to the question or the design choice this task waits on, brought by the computer that sent it."""
    from .engine import peers

    try:
        return peers.task_answer(engine, _peer(request), sid, str(body.get("rid") or ""), body)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/peer/tasks/{sid}/file")
def peer_task_file(sid: str, path: str, request: Request):
    """A screen of the designs this task is asking about, for the card where its user is talking."""
    from .engine import peers

    return peers.task_file(engine, _peer(request), sid, path)


# ---- events -----------------------------------------------------------------------


# ---- scheduled jobs ----------------------------------------------------------------------------


@app.get("/api/schedules")
def schedules_list():
    from .engine import schedules

    return schedules.list_jobs()


@app.post("/api/schedules")
def schedules_create(body: dict = Body(...)):
    from .engine import schedules

    return schedules.upsert({k: v for k, v in body.items() if k != "id"})


@app.put("/api/schedules/{job_id}")
def schedules_update(job_id: str, body: dict = Body(...)):
    from .engine import schedules

    if not any(j["id"] == job_id for j in schedules.load()):
        raise KeyError(job_id)
    return schedules.upsert({**body, "id": job_id})


@app.delete("/api/schedules/{job_id}")
def schedules_delete(job_id: str):
    from .engine import schedules

    if not schedules.delete(job_id):
        raise KeyError(job_id)
    return {"ok": True}


@app.post("/api/schedules/{job_id}/run")
async def schedules_run(job_id: str):
    from .engine import schedules

    job = next((j for j in schedules.load() if j["id"] == job_id), None)
    if not job:
        raise KeyError(job_id)
    sid = await engine.scheduler.run(job)
    if not sid:
        raise ValueError("This job is already starting")
    return {"sessionID": sid}


# ---- developer API: keys, info and one-call runs ---------------------------------------------------


@app.get("/api/developer")
def developer_info():
    dev = store.load_settings().get("developer") or {}
    return {"version": __version__, "keys": [devapi.public(k) for k in devapi.list_keys()], "port": int(dev.get("port") or 0),
            "discovery": str(store.AFH_DIR / devapi.DISCOVERY_FILE)}


@app.post("/api/cli/install")
def cli_install():
    """Put the afh command on this user's PATH."""
    from . import cli

    return cli.install_shim()


@app.get("/api/races")
def races_list():
    return engine.races.read()


@app.post("/api/races")
async def race_start(body: dict = Body(...)):
    directory = str(body.get("directory") or "")
    if not Path(directory).is_dir():
        raise ValueError("directory must be an existing folder")
    from .engine import worktree as wtmod

    try:
        return await engine.races.start(directory, str(body.get("prompt") or ""), list(body.get("models") or []),
                                        str(body.get("check") or ""), body.get("mode") or "full")
    except wtmod.GitError as err:
        raise ValueError(str(err)) from None


@app.get("/api/races/{rid}")
def race_get(rid: str):
    return engine.races.get(rid)


@app.post("/api/races/{rid}/pick")
async def race_pick(rid: str, body: dict = Body(...)):
    from .engine import worktree as wtmod

    try:
        return await engine.races.pick(rid, str(body.get("session") or ""))
    except wtmod.GitError as err:
        raise ValueError(str(err)) from None


@app.post("/api/races/{rid}/discard")
async def race_discard(rid: str):
    return await engine.races.discard(rid)


@app.get("/api/github")
async def github_status():
    return await engine.github.status()


@app.put("/api/github")
async def github_save(body: dict = Body(...)):
    keep = {k: body[k] for k in ("enabled", "repos", "allowed", "mode", "model", "interval") if k in body}
    for entry in keep.get("repos", []):
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", str(entry.get("repo"))):
            raise ValueError("Write the repository as owner/name")
        if not Path(str(entry.get("path"))).is_dir():
            raise ValueError(f"No such folder: {entry.get('path')}")
    if keep.get("mode", "ask") not in ("ask", "full"):
        raise ValueError("mode is ask or full")
    saved = store.save_settings({"github": {**(store.load_settings().get("github") or {}), **keep}})
    if saved["github"].get("enabled"):
        await engine.github.mark_start()
    return await engine.github.status()


@app.post("/api/developer/keys")
def developer_create_key(body: dict = Body(default={})):
    rec, raw = devapi.create_key(str(body.get("name") or "API key"))
    return {**rec, "key": raw}


@app.delete("/api/developer/keys/{key_id}")
def developer_delete_key(key_id: str):
    if not devapi.delete_key(key_id):
        raise KeyError(key_id)
    return {"ok": True}


def reply_of(sid: str) -> str:
    """The text of the newest assistant reply in a thread."""
    for m in reversed(engine.store.list_messages(sid)):
        if m.get("type") == "assistant":
            text = "".join(p.get("text", "") for p in m.get("content") or [] if p.get("type") == "text").strip()
            if text:
                return text
    return ""


async def wait_idle(sid: str, timeout: float) -> bool:
    """Wait until the thread's run (with any autopilot turns) is over. False on timeout."""
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    await asyncio.sleep(0.3)
    while engine.is_running(sid):
        if loop.time() > end:
            return False
        await asyncio.sleep(0.3)
    return True


@app.post("/api/v1/run")
async def run_task(body: dict = Body(...)):
    """One call for scripts: start a thread (or continue `sessionID`), send the prompt, wait for the
    answer. With `wait: false` it returns right away with the thread id."""
    text = str(body.get("prompt") or "").strip()
    if not text:
        raise ValueError("prompt is required")
    sid = body.get("sessionID")
    if sid:
        session_or_404(sid)
    else:
        directory = str(body.get("directory") or "").strip()
        if not directory or not Path(directory).is_dir():
            raise ValueError("directory must be an existing folder")
        sid = engine.create_session(directory, title=body.get("title") or None, agent=body.get("agent"),
                                    model=model_ref(body.get("model")), mode=body.get("mode") or "full")["id"]
    await engine.prompt(sid, text, None, agent=body.get("agent"), model=model_ref(body.get("model")))
    if body.get("wait") is False:
        return {"sessionID": sid, "done": False}
    done = await wait_idle(sid, float(body.get("timeout") or 1800))
    s = engine.store.get_session(sid) or {}
    afh = (s.get("metadata") or {}).get("afh") or {}
    return {"sessionID": sid, "done": done, "reply": reply_of(sid), "todos": afh.get("todos") or [], "goal": afh.get("goal"),
            "cost": s.get("cost") or 0, "title": s.get("title")}


@app.get("/api/v1/sessions/{sid}/reply")
def last_reply(sid: str):
    session_or_404(sid)
    return {"sessionID": sid, "running": engine.is_running(sid), "reply": reply_of(sid)}


@app.websocket("/api/browser/host")
async def browser_host(ws: WebSocket):
    """The AFH window's browser panel connects here so the agent's browser tool can drive its tabs.
    Only the local window may: its per-launch token, the expected Host, never the remote listener."""
    from afh.engine.tools.browser import PANEL

    server = ws.scope.get("server") or ("", 0)
    via_remote = remote.state["port"] and server[1] == remote.state["port"]
    bad_host = ACCESS["hosts"] and ws.headers.get("host") not in ACCESS["hosts"]
    if via_remote or bad_host or not ACCESS["token"] or ws.query_params.get("token") != ACCESS["token"]:
        await ws.close(code=4401)
        return
    await PANEL.serve(ws)


@app.websocket("/api/extension/host")
async def extension_host(ws: WebSocket):
    """The AFH browser extension, through the native host Chrome starts (afh/nativehost.py). It proves itself
    with the key from ~/.afh/api.json, which only this user can read; never over the remote listener."""
    from afh.engine.tools.chrome import EXTENSION

    server = ws.scope.get("server") or ("", 0)
    via_remote = remote.state["port"] and server[1] == remote.state["port"]
    bad_host = ACCESS["hosts"] and ws.headers.get("host") not in ACCESS["hosts"]
    token = ws.headers.get("x-afh-token") or ""
    if via_remote or bad_host or not (devapi.check(token) or (ACCESS["token"] and token == ACCESS["token"])):
        await ws.close(code=4401)
        return
    await EXTENSION.serve(ws)


@app.get("/api/events")
async def events(request: Request):
    queue = engine.subscribe()

    async def stream():
        try:
            yield "retry: 1500\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"data: {json.dumps(ev, separators=(',', ':'))}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            engine.unsubscribe(queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


# ---- plugins ---------------------------------------------------------------------------


def plugins_safe() -> bool:
    from .engine.plugins import safe_mode

    return safe_mode()


def _plugin_or_404(pid: str):
    plugins.scan()
    p = plugins.plugins.get(pid)
    if p is None:
        raise KeyError(f"No plugin {pid}")
    return p


@app.get("/api/plugins")
def list_plugins():
    return {"plugins": plugins.list(), "safe": plugins_safe(), "dir": str(plugin_installer.plugins_dir()), "indexes": plugin_installer.indexes()}


@app.get("/api/plugins/ui")
def plugins_ui():
    return {"plugins": plugins.ui(), "safe": plugins_safe()}


@app.post("/api/plugins/preview")
async def preview_plugin(body: dict = Body(...)):
    """Download and read a plugin (GitHub/Git link, .zip link or file, folder); nothing is installed or run."""
    source = str(body.get("source") or "").strip()
    if not source:
        raise ValueError("Paste a GitHub link, a .zip, or a folder")
    return await plugin_installer.preview(source)


@app.post("/api/plugins/install")
async def install_plugin(body: dict = Body(...)):
    return {"installed": await plugin_installer.confirm(str(body.get("token") or ""), body.get("ids"), bool(body.get("enable", True)))}


@app.post("/api/plugins/new")
def new_plugin(body: dict = Body(...)):
    return plugin_installer.scaffold(str(body.get("id") or "").strip(), str(body.get("name") or ""), str(body.get("description") or ""),
                                     body.get("folder") or None, backend=body.get("backend", True) is not False, frontend=body.get("frontend", True) is not False)


@app.post("/api/plugins/link")
async def link_plugin(body: dict = Body(...)):
    return await plugin_installer.link(str(body.get("folder") or ""))


@app.get("/api/plugins/browse")
async def browse_plugins(refresh: bool = False):
    return await plugin_installer.browse(refresh)


# ---- the AFH plugin store (relay/store.py is the other side) ----

@app.get("/api/plugins/store")
async def plugin_store(q: str = "", kind: str = "", sort: str = "popular", refresh: bool = False):
    from .engine.plugins import storeclient
    return await storeclient.listing(q, kind, sort, refresh)


@app.get("/api/plugins/store/updates")
async def plugin_store_updates():
    from .engine.plugins import storeclient
    return {"updates": await storeclient.updates()}


@app.get("/api/plugins/store/mine")
async def plugin_store_mine():
    from .engine.plugins import storeclient
    return await storeclient.mine()


@app.get("/api/plugins/store/{pid}")
async def plugin_store_detail(pid: str):
    from .engine.plugins import storeclient
    return await storeclient.detail(pid)


@app.post("/api/plugins/store/{pid}/install")
async def plugin_store_install(pid: str, body: dict = Body(default={})):
    from .engine.plugins import storeclient
    return {"installed": await storeclient.install(pid, str((body or {}).get("version") or ""))}


@app.post("/api/plugins/store/{pid}/report")
async def plugin_store_report(pid: str, body: dict = Body(...)):
    from .engine.plugins import storeclient
    await storeclient.report(pid, str(body.get("reason") or "")[:2000])
    return {"ok": True}


@app.delete("/api/plugins/store/{pid}")
async def plugin_store_unpublish(pid: str):
    from .engine.plugins import storeclient
    await storeclient.unpublish(pid)
    return {"ok": True}


@app.post("/api/plugins/{pid}/publish")
async def plugin_publish(pid: str):
    from .engine.plugins import storeclient
    return await storeclient.publish(pid)


@app.put("/api/plugins/indexes")
def set_plugin_indexes(body: dict = Body(...)):
    urls = [str(u).strip() for u in body.get("indexes") or [] if str(u).strip().startswith(("https://", "http://"))]
    current = dict((store.load_settings().get("plugins") or {}))
    current["indexes"] = urls
    store.replace_setting("plugins", current)
    return {"indexes": urls}


@app.post("/api/plugins/safe")
async def set_plugins_safe(body: dict = Body(...)):
    """Safe mode: every plugin stops now and none starts until it is off again."""
    on = bool(body.get("on"))
    store.save_settings({"plugins": {"safe": on}})
    if on:
        await plugins.stop()
        for p in plugins.plugins.values():
            if plugins.enabled(p.id):
                p.status = "safe"
    else:
        for p in list(plugins.plugins.values()):
            if p.status == "safe":
                p.status = "off"
        for pid in [p.id for p in plugins.plugins.values() if plugins.enabled(p.id)]:
            await plugins.activate(pid)
    plugins._publish("plugin.changed", plugin=None, status="safe" if on else "on")
    return list_plugins()


@app.post("/api/plugins/{pid}/enabled")
async def enable_plugin(pid: str, body: dict = Body(...)):
    _plugin_or_404(pid)
    return plugins.public(await plugins.set_enabled(pid, bool(body.get("enabled"))))


@app.post("/api/plugins/{pid}/reload")
async def reload_plugin(pid: str):
    _plugin_or_404(pid)
    return plugins.public(await plugins.reload(pid))


@app.post("/api/plugins/{pid}/approve")
async def approve_plugin(pid: str):
    _plugin_or_404(pid)
    return plugins.public(await plugins.approve(pid))


@app.put("/api/plugins/{pid}/settings")
async def plugin_settings_put(pid: str, body: dict = Body(...)):
    """Save a plugin's settings; a secret left as •••• keeps its value. The plugin reads them live."""
    p = _plugin_or_404(pid)
    schema = {s["key"]: s for s in (p.manifest or {}).get("settings") or []}
    values = {}
    for k, v in (body.get("values") or {}).items():
        if k not in schema:
            continue
        if schema[k]["type"] == "secret" and v == "••••":
            continue
        values[k] = v
    store.save_settings({"plugins": {"values": {pid: values}}})
    plugins._publish("plugin.settings", plugin=pid)
    return plugins.public(p)


@app.delete("/api/plugins/{pid}")
async def delete_plugin(pid: str):
    await plugin_installer.remove(pid)
    return {"ok": True}


@app.api_route("/api/plugin/{pid}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def plugin_route(pid: str, path: str, request: Request):
    """A plugin's own API (``afh.route``), behind the same sign-in as the rest."""
    reg = plugins.route_for(pid, path, request.method)
    if reg is None:
        return JSONResponse({"error": f"The plugin {pid} has no {request.method} /{path}"}, status_code=404)
    p = plugins.plugins.get(pid)
    try:
        import inspect

        out = reg.value(request)
        if inspect.isawaitable(out):
            out = await out
    except Exception as err:
        if p:
            p.fail(f"route /{path}", err)
        return JSONResponse({"error": f"{type(err).__name__}: {err}"}, status_code=500)
    if isinstance(out, FastResponse):
        return out
    if isinstance(out, tuple) and len(out) == 2 and isinstance(out[0], int):
        status, out = out
    else:
        status = 200
    if isinstance(out, (bytes, bytearray)):
        return FastResponse(bytes(out), status_code=status, media_type="application/octet-stream")
    if isinstance(out, str):
        return FastResponse(out, status_code=status, media_type="text/plain; charset=utf-8")
    return JSONResponse(out, status_code=status)


@app.get("/plugin-icon/{pid}")
def plugin_icon(pid: str):
    """A plugin's picture (icon.svg, .png or .webp at the top of its folder), on or off."""
    from .engine.plugins.host import ICON_FILES

    p = plugins.plugins.get(pid)
    f = next((p.dir / n for n in ICON_FILES if (p.dir / n).is_file()), None) if p else None
    if f is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    media = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp"}[f.suffix]
    return FileResponse(f, media_type=media, headers={"Cache-Control": "no-cache", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


@app.get("/plugins/{pid}/{path:path}")
def plugin_file(pid: str, path: str):
    """A file of a plugin that is on (its frontend, styles, images...), for the AFH window."""
    p = plugins.plugins.get(pid)
    if p is None or p.status != "on":
        return JSONResponse({"error": "not found"}, status_code=404)
    target = (p.dir / path).resolve()
    if p.dir.resolve() not in target.parents or not target.is_file() or ".git" in target.relative_to(p.dir.resolve()).parts:
        return JSONResponse({"error": "not found"}, status_code=404)
    media = "text/javascript" if target.suffix in (".js", ".mjs") else None
    return FileResponse(target, media_type=media, headers={"Cache-Control": "no-cache"})


# ---- static UI -----------------------------------------------------------------------


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})


app.mount("/", StaticFiles(directory=WEB_DIR), name="web")
