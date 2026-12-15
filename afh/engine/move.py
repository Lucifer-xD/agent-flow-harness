"""Continue a session on another of the user's computers: its project files, its chat and its context go there.

The user works from their phone on the server while out, and from their PC at home. "Continue on <PC>" sends the
session's folder (without what can be rebuilt: node_modules, venvs, build output) and its whole conversation to that
computer through the AFH server, in pieces. There it becomes a normal session in a folder of its own, as if it had
been there from the start, with a note to the model that the files moved. The two copies are twins: moving it back
later updates the same session and the same folder there (files the other side deleted go too), so the user keeps one
session that lives where they are. The side it left shows that it continues elsewhere, with a button to bring it back.

Only between computers of the same account (the relay's peer path), only into a folder of its own (a new one under
"AFH Projects", or the twin's), never over anything else.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import os
import platform
import re
import shutil
import tarfile
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import cloud, store
from .types import event, new_id, now_ms

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.move")

SKIP_DIRS = {"node_modules", ".venv", "venv", "env", "__pycache__", ".next", ".nuxt", "dist", "build", "target", ".gradle", ".dart_tool",
             ".pytest_cache", ".mypy_cache", ".ruff_cache", ".turbo", ".cache", ".parcel-cache", "coverage", ".idea", ".vs"}
MAX_FILE = 50 * 1024 * 1024
MAX_TOTAL = 400 * 1024 * 1024
CHUNK = 4 * 1024 * 1024  # raw bytes per request (base64 on the way: ~5.4 MB, the AFH server takes 25)


class MoveError(Exception):
    pass


def _moves() -> Path:
    d = store.AFH_DIR / "moves"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _afh(s: dict) -> dict:
    return ((s or {}).get("metadata") or {}).get("afh") or {}


def _refuse_folder(folder: Path) -> None:
    home = Path.home().resolve()
    if folder == home or folder.parent == folder or folder == store.AFH_DIR.resolve() or len(folder.parts) <= 2:
        raise MoveError(f"This session works in {folder}, which is too wide to move. Move sessions that work in a project folder.")


def pack(folder: Path) -> tuple[Path, dict[str, str]]:
    """The folder as a .tar.gz in a temporary file, and {relative path: sha256} of what is in it."""
    folder = folder.resolve()
    _refuse_folder(folder)
    if not folder.is_dir():
        raise MoveError(f"The session's folder {folder} is gone")
    fd, name = tempfile.mkstemp(prefix="afh-move-", suffix=".tar.gz")
    os.close(fd)
    out = Path(name)
    manifest: dict[str, str] = {}
    total = 0
    with tarfile.open(out, "w:gz", compresslevel=6) as tar:
        for root, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (Path(root) / d).is_symlink())
            for name in sorted(files):
                p = Path(root) / name
                if p.is_symlink() or not p.is_file():
                    continue
                size = p.stat().st_size
                if size > MAX_FILE:
                    log.info("move: %s left out (%d bytes)", p, size)
                    continue
                total += size
                if total > MAX_TOTAL:
                    out.unlink(missing_ok=True)
                    raise MoveError(f"The project is over {MAX_TOTAL // (1024 * 1024)} MB (without node_modules, venvs and builds). Push it "
                                    "to git and clone it there instead.")
                rel = p.relative_to(folder).as_posix()
                data = p.read_bytes()
                manifest[rel] = hashlib.sha256(data).hexdigest()
                info = tarfile.TarInfo(rel)
                info.size = len(data)
                info.mtime = int(p.stat().st_mtime)
                info.mode = 0o755 if os.access(p, os.X_OK) and platform.system() != "Windows" else 0o644
                tar.addfile(info, io.BytesIO(data))
    return out, manifest


def unpack(blob: Path, folder: Path, manifest: dict[str, str], before: list[str]) -> None:
    """Into `folder`: every file of the bundle, and away with the files the other side had last time and has no more."""
    folder.mkdir(parents=True, exist_ok=True)
    base = folder.resolve()
    with tarfile.open(blob, "r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile():
                continue
            target = (base / m.name).resolve()
            if base not in target.parents:
                raise MoveError(f"Refused a file outside the project: {m.name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tar.extractfile(m)
            if src is None:
                continue
            target.write_bytes(src.read())
            if m.mode & 0o111:
                try:
                    target.chmod(0o755)
                except OSError:
                    pass
    for rel in before:
        if rel not in manifest:
            p = (base / rel).resolve()
            if base in p.parents and p.is_file():
                p.unlink()


def _home_for_projects(engine: "Engine") -> Path:
    from . import peers

    if peers.hosts_agent(engine) or platform.system() == "Linux" and not os.environ.get("DISPLAY"):
        return peers.workspace() / "projects"  # a server: next to Rafiq's own work
    return Path.home() / "AFH Projects"


def _fresh(base: Path, name: str) -> Path:
    name = re.sub(r"[^\w.\- ]+", "-", name).strip(" .-") or "project"
    p = base / name
    n = 2
    while p.exists():
        p = base / f"{name}-{n}"
        n += 1
    return p


def find_twin(engine: "Engine", key: str) -> dict | None:
    for s in engine.store.list_sessions(limit=100000) + engine.store.list_sessions(archived=True, limit=100000):
        if (_afh(s).get("twin") or {}).get("key") == key:
            return s
    return None


# ---- sending ---------------------------------------------------------------------------------------------------

async def send(engine: "Engine", sid: str, to: str, progress=None) -> dict:
    """Continue session `sid` on computer `to` (an id on the account). Returns where it is there: {session, folder, name}."""
    from . import peers

    s = engine.store.get_session(sid)
    if not s:
        raise MoveError("No such session")
    if engine.is_running(sid):
        raise MoveError("It is still working. Wait for it to finish (or stop it), then move it.")
    rows = await peers.computers(details=False)
    target = next((c for c in rows if c["id"] == to or c["name"].casefold() == str(to).casefold()), None)
    if not target:
        raise MoveError(f"No computer \"{to}\" on your account")
    if not target.get("online"):
        raise MoveError(f"\"{target['name']}\" is offline. AFH has to be running there.")
    folder = Path(s["location"]["directory"])
    blob, manifest = pack(folder)
    mid = new_id("mv")
    try:
        size = blob.stat().st_size
        n = max(1, -(-size // CHUNK))
        with blob.open("rb") as f:
            for i in range(n):
                part = f.read(CHUNK)
                await peers.call("POST", f"/relay/api/peer/{target['id']}/move/{mid}", {"n": i, "total": n, "data": base64.b64encode(part).decode()},
                                 timeout=180)
                if progress:
                    progress(i + 1, n)
    finally:
        blob.unlink(missing_ok=True)
    twin = _afh(s).get("twin") or {}
    key = twin.get("key") or new_id("twin")
    me = cloud.load().get("computer") or {}
    payload = engine.export_session(sid)
    got = await peers.call("POST", f"/relay/api/peer/{target['id']}/move/{mid}", {
        "done": True, "key": key, "manifest": manifest, "name": folder.name, "session": payload,
        "from": {"id": me.get("id"), "name": me.get("name") or platform.node(), "session": sid, "folder": str(folder)}}, timeout=300)
    engine._patch_afh(sid, twin={"key": key, "computer": target["id"], "name": target["name"], "session": got.get("session")},
                      movedTo={"computer": target["id"], "name": target["name"], "at": now_ms(), "folder": got.get("folder")})
    engine.publish(event("session.updated", sid))
    return {"session": got.get("session"), "folder": got.get("folder"), "name": target["name"], "computer": target["id"]}


# ---- receiving ---------------------------------------------------------------------------------------------------

def receive(engine: "Engine", peer: dict, mid: str, body: dict) -> dict:
    from . import peers

    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", mid):
        raise MoveError("Bad move id")
    if not peers.config()["accept"]:
        raise PermissionError(f"{peers.info(engine)['name']} doesn't take work from your other computers. Turn it on there: the account "
                              "button at the bottom of the sidebar → Take tasks from my other computers.")
    d = _moves() / mid
    if not body.get("done"):
        d.mkdir(exist_ok=True)
        n, total = int(body["n"]), int(body["total"])
        if not 0 <= n < total <= 400:
            raise MoveError("Bad piece")
        (d / f"{n:05d}").write_bytes(base64.b64decode(body.get("data") or ""))
        return {"ok": True, "got": n}
    try:
        blob = d.with_suffix(".tar.gz")
        with blob.open("wb") as out:
            for part in sorted(d.iterdir()) if d.exists() else []:
                out.write(part.read_bytes())
        return _land(engine, peer, body, blob)
    finally:
        shutil.rmtree(d, ignore_errors=True)
        d.with_suffix(".tar.gz").unlink(missing_ok=True)


def _land(engine: "Engine", peer: dict, body: dict, blob: Path) -> dict:
    key = str(body.get("key") or "")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", key):
        raise MoveError("Bad twin key")
    manifest = {str(k): str(v) for k, v in (body.get("manifest") or {}).items()}
    src = body.get("from") or {}
    payload = body.get("session") or {}
    twin = find_twin(engine, key)
    if twin and engine.is_running(twin["id"]):
        raise MoveError("It is working on this computer right now. Stop it here first.")
    seen_file = _moves() / f"{key}.json"
    try:
        before = json.loads(seen_file.read_text(encoding="utf-8")) if seen_file.exists() else []
    except ValueError:
        before = []
    folder = Path(twin["location"]["directory"]) if twin else _fresh(_home_for_projects(engine), str(body.get("name") or "project"))
    unpack(blob, folder, manifest, before if twin else [])
    seen_file.write_text(json.dumps(sorted(manifest)), encoding="utf-8")
    info = dict(payload.get("info") or {})
    model = info.get("model")
    if model and not engine.model_available(model):
        info["model"] = None  # that model isn't here: this computer's default runs it
    info["permissions"] = None  # this computer's own approval mode
    meta = dict(info.get("metadata") or {})
    afh = {k: v for k, v in (meta.get("afh") or {}).items() if k not in ("movedTo", "twin", "worktree", "origin", "peer")}
    afh["twin"] = {"key": key, "computer": peer["id"], "name": peer.get("name") or src.get("name"), "session": src.get("session")}
    meta["afh"] = afh
    info["metadata"] = meta
    messages = [m for m in payload.get("messages") or [] if isinstance(m, dict)]
    note = {"id": new_id("msg"), "type": "synthetic", "time": {"created": now_ms()},
            "text": (f"[This session moved here from the user's computer \"{src.get('name') or peer.get('name')}\", where its folder was "
                     f"{src.get('folder') or '?'}. The same files are now in {folder} on this computer: paths in earlier messages "
                     "refer to the old place. Carry on from here.]"),
            "metadata": {"notice": "moved", "label": f"Moved here from {src.get('name') or peer.get('name')}"}}
    if twin:
        engine.store.replace_messages(twin["id"], [json.loads(json.dumps(m)) for m in messages] + [note])
        engine._patch_afh(twin["id"], twin=afh["twin"], movedTo=None, claudeCode=None, antigravity=None)
        if info.get("title"):
            engine.store.update_session(twin["id"], title=info["title"])
        sid = twin["id"]
    else:
        s = engine.import_session({"info": info, "messages": messages}, str(folder))  # no permissions: this computer's own mode
        sid = s["id"]
        engine.store.add_message(sid, note)
        engine._patch_afh(sid, twin=afh["twin"])
    engine.publish(event("session.updated", sid))
    log.info("session %s landed from %s in %s", sid, peer.get("name"), folder)
    return {"session": sid, "folder": str(folder)}
