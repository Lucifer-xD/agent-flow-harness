"""The AFH plugin store: people publish the plugins they make, everyone installs them with one click.

A plugin is published as a .zip of its folder (the AFH app does this from Settings → Plugins, signed in
with the computer's account token). Each upload is checked here: a valid afh-plugin.json, a safe zip,
a version newer than the last one. Then:

- a plugin with no code (themes, interfaces, styles, prompts) is live at once;
- a plugin with code (a Python or window part, shell hooks, a local MCP server, any script file) waits
  until an admin approves that version; the version before it stays live meanwhile.

Anyone can list, read and download live plugins; signed-in users can report one; admins (AFH_ADMINS)
approve, reject, remove and mark plugins as verified. The plugins AFH itself ships are seeded from
``store_seed/`` as live and verified.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import sqlite3
import time
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Request
from fastapi.responses import FileResponse, JSONResponse, Response

log = logging.getLogger("afh.relay.store")

MAX_ZIP = 10 * 1024 * 1024
MAX_UNPACKED = 40 * 1024 * 1024
MAX_FILES = 600
MAX_README = 60 * 1024
MAX_ICON = 256 * 1024
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
VERSION_RE = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}([-+][0-9A-Za-z.-]{1,30})?$")
CODE_FILES = re.compile(r"\.(py|pyc|pyd|js|mjs|cjs|ts|sh|bash|ps1|psm1|bat|cmd|exe|dll|so|dylib|jar|vbs|wasm|node)$", re.I)
SYSTEM_OWNER = "afh"
SEED_DIR = Path(__file__).parent / "store_seed"
PERMISSIONS = {"shell": "Runs commands", "network": "Uses the internet", "files": "Reads and writes files", "prompt": "Changes what the model is told",
               "tools": "Watches, changes or blocks the agent's tool calls", "ui": "Changes the AFH window", "secrets": "Keeps secrets (keys, tokens)"}

router = APIRouter()
H: dict[str, Any] = {}  # helpers from app.py: db, current_user, digest, err, limited, client_ip, admins, data_dir


def install(app: Any, **helpers: Any) -> None:
    H.update(helpers)
    init_db()
    seed()
    app.include_router(router)


def files_dir() -> Path:
    d = Path(H["data_dir"]) / "store"
    d.mkdir(parents=True, exist_ok=True)
    return d


def init_db() -> None:
    with H["db"]() as con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS store_plugins (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
                removed INTEGER NOT NULL DEFAULT 0, removed_reason TEXT, verified INTEGER NOT NULL DEFAULT 0,
                downloads INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS store_versions (
                plugin TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL,
                name TEXT NOT NULL, description TEXT, author TEXT, homepage TEXT, kind TEXT NOT NULL,
                has_code INTEGER NOT NULL, code_reasons TEXT, permissions TEXT, adds TEXT, tags TEXT, readme TEXT,
                afh TEXT, sha256 TEXT NOT NULL, size INTEGER NOT NULL, files INTEGER NOT NULL, icon TEXT,
                created REAL NOT NULL, reviewed REAL, review_note TEXT,
                PRIMARY KEY (plugin, version));
            CREATE TABLE IF NOT EXISTS store_reports (
                plugin TEXT NOT NULL, user_id TEXT NOT NULL, reason TEXT NOT NULL, created REAL NOT NULL,
                PRIMARY KEY (plugin, user_id));
        """)


# ---- reading an upload ---------------------------------------------------------------------------


class Invalid(ValueError):
    pass


def vkey(v: str) -> tuple:
    core = re.split(r"[-+]", v, maxsplit=1)[0]
    return tuple(int(x) for x in core.split("."))


def read_zip(raw: bytes) -> dict:
    """Check an uploaded plugin zip and read what the store shows about it."""
    if len(raw) > MAX_ZIP:
        raise Invalid(f"The zip is {len(raw) // 1024 // 1024} MB; the store takes up to {MAX_ZIP // 1024 // 1024} MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise Invalid("That isn't a zip file") from None
    infos = [i for i in z.infolist() if not i.is_dir()]
    if not infos:
        raise Invalid("The zip is empty")
    if len(infos) > MAX_FILES:
        raise Invalid(f"The zip has {len(infos)} files; the store takes up to {MAX_FILES}")
    if sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise Invalid("The plugin is too big once unpacked")
    names = []
    for i in infos:
        n = i.filename.replace("\\", "/")
        if n.startswith("/") or re.match(r"^[A-Za-z]:", n) or ".." in n.split("/"):
            raise Invalid(f"Unsafe path in the zip: {n}")
        if (i.external_attr >> 16) & 0o170000 == 0o120000:
            raise Invalid(f"The zip has a symbolic link: {n}")
        names.append(n)
    # the manifest at the root, or inside one top folder
    prefix = ""
    if "afh-plugin.json" not in names:
        tops = {n.split("/", 1)[0] for n in names}
        if len(tops) == 1 and f"{next(iter(tops))}/afh-plugin.json" in names:
            prefix = next(iter(tops)) + "/"
        else:
            raise Invalid("No afh-plugin.json at the top of the zip")
    try:
        m = json.loads(z.read(prefix + "afh-plugin.json").decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise Invalid("afh-plugin.json isn't valid JSON") from None
    if not isinstance(m, dict):
        raise Invalid("afh-plugin.json must be an object")
    pid = str(m.get("id") or "")
    if not ID_RE.match(pid):
        raise Invalid("The plugin id must be 2-40 lowercase letters, numbers or dashes")
    version = str(m.get("version") or "")
    if not VERSION_RE.match(version):
        raise Invalid("The version must look like 1.2.3")
    name = " ".join(str(m.get("name") or "").split())[:60]
    if not name:
        raise Invalid("The plugin needs a name")
    rel = [n[len(prefix):] for n in names if n.startswith(prefix)]
    contributes = m.get("contributes") if isinstance(m.get("contributes"), dict) else {}
    reasons = []
    if m.get("backend"):
        reasons.append("Python code that runs inside AFH")
    if m.get("frontend"):
        reasons.append("code that runs in the AFH window")
    if contributes.get("hooks"):
        reasons.append("shell hooks")
    if any(isinstance(s, dict) and (s.get("command") or s.get("type") == "local") for s in contributes.get("mcp") or []):
        reasons.append("a local MCP server")
    scripts = [n for n in rel if CODE_FILES.search(n)]
    if scripts and not reasons:
        reasons.append(f"script files ({', '.join(scripts[:3])}{'…' if len(scripts) > 3 else ''})")
    adds = []
    for key, label in (("themes", "theme"), ("interfaces", "interface"), ("commands", "command"), ("agents", "mode"), ("skills", "skill"), ("mcp", "MCP server"), ("hooks", "hook")):
        n = len(contributes.get(key) or [])
        if n:
            adds.append(f"{n} {label}{'s' if n > 1 else ''}")
    if m.get("backend"):
        adds.append("Python code")
    if m.get("frontend"):
        adds.append("window code")
    if m.get("styles"):
        adds.append("styles")
    kind = "interface" if contributes.get("interfaces") else "theme" if contributes.get("themes") and not reasons else "plugin"
    perms = [p for p in (m.get("permissions") or []) if p in PERMISSIONS]
    readme = ""
    for cand in ("README.md", "readme.md", "Readme.md"):
        if cand in rel:
            readme = z.read(prefix + cand)[:MAX_README].decode("utf-8", "replace")
            break
    icon = None
    for cand, mime in (("icon.png", "image/png"), ("icon.svg", "image/svg+xml"), ("icon.webp", "image/webp")):
        if cand in rel:
            info = z.getinfo(prefix + cand)
            if info.file_size <= MAX_ICON:
                icon = mime
                break
    tags = [" ".join(str(t).split())[:24].lower() for t in (m.get("tags") or []) if str(t).strip()][:6]
    return {"id": pid, "version": version, "name": name, "description": " ".join(str(m.get("description") or "").split())[:300],
            "author": " ".join(str(m.get("author") or "").split())[:60], "homepage": str(m.get("homepage") or "")[:200] if str(m.get("homepage") or "").startswith("https://") else "",
            "kind": kind, "has_code": bool(reasons), "code_reasons": reasons, "permissions": perms, "adds": adds, "tags": tags, "readme": readme,
            "afh": str(m.get("afh") or "")[:40], "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw), "files": len(rel), "icon": icon, "prefix": prefix}


# ---- helpers ----------------------------------------------------------------------------------------


def who(request: Request) -> Any:
    """The signed-in user: a website/app session, or a computer's own token (how AFH publishes)."""
    user = H["current_user"](request)
    if user:
        return user
    auth = request.headers.get("authorization") or ""
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not token.startswith("afhc_"):
        return None
    with H["db"]() as con:
        return con.execute("SELECT u.* FROM computers c JOIN users u ON u.id = c.user_id WHERE c.token = ?", (H["digest"](token),)).fetchone()


def is_admin(user: Any) -> bool:
    return bool(user and str(user["email"]).lower() in H["admins"])


def view(row: sqlite3.Row, plugin: sqlite3.Row | None = None, full: bool = False) -> dict:
    out = {"id": row["plugin"], "version": row["version"], "name": row["name"], "description": row["description"] or "", "author": row["author"] or "",
           "homepage": row["homepage"] or "", "kind": row["kind"], "hasCode": bool(row["has_code"]), "codeReasons": json.loads(row["code_reasons"] or "[]"),
           "permissions": [{"id": p, "label": PERMISSIONS[p]} for p in json.loads(row["permissions"] or "[]") if p in PERMISSIONS],
           "adds": json.loads(row["adds"] or "[]"), "tags": json.loads(row["tags"] or "[]"), "afh": row["afh"] or "", "sha256": row["sha256"],
           "size": row["size"], "files": row["files"], "icon": bool(row["icon"]), "published": row["created"], "status": row["status"]}
    if plugin is not None:
        out.update(downloads=plugin["downloads"], verified=bool(plugin["verified"]), official=plugin["owner"] == SYSTEM_OWNER, updated=plugin["updated"])
    if full:
        out["readme"] = row["readme"] or ""
        out["reviewNote"] = row["review_note"] or ""
    return out


def live_version(con: sqlite3.Connection, pid: str) -> sqlite3.Row | None:
    rows = con.execute("SELECT * FROM store_versions WHERE plugin = ? AND status = 'live'", (pid,)).fetchall()
    return max(rows, key=lambda r: vkey(r["version"])) if rows else None


def store_file(pid: str, version: str) -> Path:
    return files_dir() / pid / f"{version}.zip"


def save_version(con: sqlite3.Connection, info: dict, raw: bytes, owner: str, status: str) -> None:
    now = time.time()
    p = store_file(info["id"], info["version"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(raw)
    tmp.replace(p)
    if not con.execute("SELECT 1 FROM store_plugins WHERE id = ?", (info["id"],)).fetchone():
        con.execute("INSERT INTO store_plugins (id, owner, created, updated, verified) VALUES (?,?,?,?,?)",
                    (info["id"], owner, now, now, 1 if owner == SYSTEM_OWNER else 0))
    con.execute("""INSERT OR REPLACE INTO store_versions (plugin, version, status, name, description, author, homepage, kind, has_code, code_reasons,
                   permissions, adds, tags, readme, afh, sha256, size, files, icon, created, reviewed, review_note)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (info["id"], info["version"], status, info["name"], info["description"], info["author"], info["homepage"], info["kind"], int(info["has_code"]),
                 json.dumps(info["code_reasons"]), json.dumps(info["permissions"]), json.dumps(info["adds"]), json.dumps(info["tags"]), info["readme"], info["afh"],
                 info["sha256"], info["size"], info["files"], info["icon"], now, now if status == "live" else None, None))
    if status == "live":
        go_live(con, info["id"], info["version"])


def go_live(con: sqlite3.Connection, pid: str, version: str) -> None:
    """One live version per plugin: the newest approved one. Older live versions stay downloadable by version."""
    con.execute("UPDATE store_versions SET status = 'superseded' WHERE plugin = ? AND status = 'live' AND version != ?", (pid, version))
    con.execute("UPDATE store_versions SET status = 'live', reviewed = COALESCE(reviewed, ?) WHERE plugin = ? AND version = ?", (time.time(), pid, version))
    con.execute("UPDATE store_plugins SET updated = ? WHERE id = ?", (time.time(), pid))


def seed() -> None:
    """The plugins AFH ships (store_seed/*.zip): live and verified, owned by AFH."""
    if not SEED_DIR.is_dir():
        return
    with H["db"]() as con:
        for z in sorted(SEED_DIR.glob("*.zip")):
            try:
                raw = z.read_bytes()
                info = read_zip(raw)
                row = con.execute("SELECT owner FROM store_plugins WHERE id = ?", (info["id"],)).fetchone()
                if row and row["owner"] != SYSTEM_OWNER:
                    continue
                if con.execute("SELECT 1 FROM store_versions WHERE plugin = ? AND version = ?", (info["id"], info["version"])).fetchone():
                    continue
                save_version(con, info, raw, SYSTEM_OWNER, "live")
            except Exception:
                log.exception("store: seeding %s failed", z.name)


def err(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


# ---- public ---------------------------------------------------------------------------------------


@router.get("/relay/api/store")
def list_store(q: str = "", kind: str = "", sort: str = "popular"):
    with H["db"]() as con:
        rows = con.execute("SELECT v.*, p.downloads, p.verified, p.owner, p.updated FROM store_versions v JOIN store_plugins p ON p.id = v.plugin "
                           "WHERE v.status = 'live' AND p.removed = 0").fetchall()
    words = [w for w in q.lower().split() if w]
    out = []
    for r in rows:
        if kind and r["kind"] != kind:
            continue
        hay = f"{r['plugin']} {r['name']} {r['description']} {r['author']} {r['tags']}".lower()
        if words and not all(w in hay for w in words):
            continue
        out.append(view(r, r))
    key = {"new": lambda x: -x["published"], "name": lambda x: x["name"].lower()}.get(sort, lambda x: (-x["verified"], -x["downloads"], x["name"].lower()))
    out.sort(key=key)
    return {"plugins": out, "count": len(out)}


@router.get("/relay/api/store/mine")
def mine(request: Request):
    user = who(request)
    if not user:
        return err("Sign in to your AFH account", 401)
    with H["db"]() as con:
        plugs = con.execute("SELECT * FROM store_plugins WHERE owner = ? ORDER BY updated DESC", (user["id"],)).fetchall()
        out = []
        for p in plugs:
            versions = con.execute("SELECT * FROM store_versions WHERE plugin = ?", (p["id"],)).fetchall()
            versions = sorted(versions, key=lambda r: vkey(r["version"]), reverse=True)
            out.append({"id": p["id"], "removed": bool(p["removed"]), "removedReason": p["removed_reason"] or "", "downloads": p["downloads"], "verified": bool(p["verified"]),
                        "versions": [view(v, None, full=True) | {"reviewNote": v["review_note"] or ""} for v in versions]})
    return {"plugins": out}


@router.get("/relay/api/store/{pid}")
def detail(pid: str, request: Request):
    with H["db"]() as con:
        p = con.execute("SELECT * FROM store_plugins WHERE id = ?", (pid,)).fetchone()
        if not p or p["removed"]:
            return err("No such plugin in the store", 404)
        v = live_version(con, pid)
        if not v:
            return err("This plugin isn't live yet", 404)
        out = view(v, p, full=True)
        out["versions"] = [{"version": r["version"], "published": r["created"]} for r in sorted(
            con.execute("SELECT version, created FROM store_versions WHERE plugin = ? AND status IN ('live','superseded')", (pid,)).fetchall(),
            key=lambda r: vkey(r["version"]), reverse=True)]
    user = who(request)
    out["mine"] = bool(user and user["id"] == p["owner"])
    return out


@router.get("/relay/api/store/{pid}/download")
def download(pid: str, request: Request, version: str = ""):
    with H["db"]() as con:
        p = con.execute("SELECT * FROM store_plugins WHERE id = ?", (pid,)).fetchone()
        if not p or p["removed"]:
            return err("No such plugin in the store", 404)
        if version:
            v = con.execute("SELECT * FROM store_versions WHERE plugin = ? AND version = ? AND status IN ('live','superseded')", (pid, version)).fetchone()
        else:
            v = live_version(con, pid)
        if not v:
            return err("No such version", 404)
        if not H["limited"](f"dl:{pid}:{H['client_ip'](request)}", 1, 86400):
            con.execute("UPDATE store_plugins SET downloads = downloads + 1 WHERE id = ?", (pid,))
    f = store_file(pid, v["version"])
    if not f.is_file():
        return err("The file is missing", 410)
    return FileResponse(f, media_type="application/zip", filename=f"{pid}-{v['version']}.zip",
                        headers={"x-afh-sha256": v["sha256"], "cache-control": "public, max-age=3600"})


@router.get("/relay/api/store/{pid}/icon")
def icon(pid: str):
    with H["db"]() as con:
        p = con.execute("SELECT removed FROM store_plugins WHERE id = ?", (pid,)).fetchone()
        v = live_version(con, pid) if p and not p["removed"] else None
    if not v or not v["icon"]:
        return Response(status_code=404)
    name = {"image/png": "icon.png", "image/svg+xml": "icon.svg", "image/webp": "icon.webp"}[v["icon"]]
    z = zipfile.ZipFile(store_file(pid, v["version"]))
    prefix = "" if "afh-plugin.json" in z.namelist() else z.namelist()[0].split("/", 1)[0] + "/"
    return Response(z.read(prefix + name), media_type=v["icon"],
                    headers={"cache-control": "public, max-age=3600", "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'", "x-content-type-options": "nosniff"})


# ---- publishing --------------------------------------------------------------------------------------


@router.post("/relay/api/store/publish")
async def publish(request: Request):
    user = who(request)
    if not user:
        return err("Sign in to your AFH account to publish", 401)
    if H["limited"](f"publish:{user['id']}", 30, 86400):
        return err("That's a lot of uploads today; try again tomorrow", 429)
    raw = await request.body()
    try:
        info = read_zip(raw)
    except Invalid as e:
        return err(str(e))
    with H["db"]() as con:
        p = con.execute("SELECT * FROM store_plugins WHERE id = ?", (info["id"],)).fetchone()
        if p and p["owner"] != user["id"]:
            return err(f"The id \"{info['id']}\" belongs to someone else's plugin; change the id in afh-plugin.json", 409)
        if p and p["removed"]:
            return err(f"This plugin was removed from the store: {p['removed_reason'] or 'ask the AFH team'}", 403)
        versions = con.execute("SELECT version FROM store_versions WHERE plugin = ?", (info["id"],)).fetchall()
        newest = max((r["version"] for r in versions), key=vkey, default="")
        if newest and vkey(info["version"]) <= vkey(newest):
            return err(f"Version {info['version']} is already in the store or older; the last one is {newest}. Raise the version in afh-plugin.json", 409)
        # a new upload replaces this owner's other versions still waiting for review
        for r in con.execute("SELECT version FROM store_versions WHERE plugin = ? AND status = 'pending'", (info["id"],)).fetchall():
            con.execute("UPDATE store_versions SET status = 'withdrawn' WHERE plugin = ? AND version = ?", (info["id"], r["version"]))
        status = "pending" if info["has_code"] and not is_admin(user) else "live"
        save_version(con, info, raw, user["id"], status)
    return {"id": info["id"], "version": info["version"], "status": status, "hasCode": info["has_code"], "codeReasons": info["code_reasons"],
            "message": "It's live in the store." if status == "live" else "It runs code, so the AFH team checks it first. It goes live once it's approved."}


@router.delete("/relay/api/store/{pid}")
def unpublish(pid: str, request: Request):
    user = who(request)
    if not user:
        return err("Not signed in", 401)
    with H["db"]() as con:
        p = con.execute("SELECT * FROM store_plugins WHERE id = ?", (pid,)).fetchone()
        if not p or (p["owner"] != user["id"] and not is_admin(user)):
            return err("No such plugin", 404)
        con.execute("UPDATE store_plugins SET removed = 1, removed_reason = ? WHERE id = ?", ("Removed by its author" if p["owner"] == user["id"] else "Removed", pid))
    return {"ok": True}


@router.post("/relay/api/store/{pid}/report")
def report(pid: str, request: Request, body: dict = Body(...)):
    user = who(request)
    if not user:
        return err("Sign in to report a plugin", 401)
    reason = " ".join(str(body.get("reason") or "").split())[:500]
    if len(reason) < 5:
        return err("Say what's wrong with it")
    with H["db"]() as con:
        if not con.execute("SELECT 1 FROM store_plugins WHERE id = ?", (pid,)).fetchone():
            return err("No such plugin", 404)
        con.execute("INSERT OR REPLACE INTO store_reports VALUES (?,?,?,?)", (pid, user["id"], reason, time.time()))
    return {"ok": True}


# ---- review (admins) ---------------------------------------------------------------------------------


@router.get("/relay/api/admin/store")
def admin_list(request: Request):
    if not is_admin(H["current_user"](request)):
        return err("Not found", 404)
    with H["db"]() as con:
        pending = con.execute("SELECT v.*, p.owner, u.email FROM store_versions v JOIN store_plugins p ON p.id = v.plugin LEFT JOIN users u ON u.id = p.owner "
                              "WHERE v.status = 'pending' ORDER BY v.created").fetchall()
        reports = con.execute("SELECT r.plugin, r.reason, r.created, u.email FROM store_reports r LEFT JOIN users u ON u.id = r.user_id ORDER BY r.created DESC LIMIT 200").fetchall()
        plugins = con.execute("SELECT p.*, u.email FROM store_plugins p LEFT JOIN users u ON u.id = p.owner ORDER BY p.updated DESC").fetchall()
        live = {p["id"]: live_version(con, p["id"]) for p in plugins}
    return {"pending": [view(v, None, full=True) | {"owner": v["email"] or v["owner"], "codeReasons": json.loads(v["code_reasons"] or "[]")} for v in pending],
            "reports": [{"plugin": r["plugin"], "reason": r["reason"], "created": r["created"], "by": r["email"] or "?"} for r in reports],
            "plugins": [{"id": p["id"], "owner": p["email"] or p["owner"], "removed": bool(p["removed"]), "verified": bool(p["verified"]), "downloads": p["downloads"],
                         "live": live[p["id"]]["version"] if live[p["id"]] else None, "name": live[p["id"]]["name"] if live[p["id"]] else p["id"]} for p in plugins]}


@router.get("/relay/api/admin/store/{pid}/{version}/files")
def admin_files(pid: str, version: str, request: Request, path: str = ""):
    """What a reviewer reads: the file list, or one file's text."""
    if not is_admin(H["current_user"](request)):
        return err("Not found", 404)
    f = store_file(pid, version)
    if not f.is_file():
        return err("No such version", 404)
    z = zipfile.ZipFile(f)
    if not path:
        return {"files": [{"path": i.filename, "size": i.file_size} for i in z.infolist() if not i.is_dir()]}
    try:
        data = z.read(path)
    except KeyError:
        return err("No such file", 404)
    return {"path": path, "text": data[:400_000].decode("utf-8", "replace"), "truncated": len(data) > 400_000}


@router.post("/relay/api/admin/store/{pid}/{version}")
def admin_review(pid: str, version: str, request: Request, body: dict = Body(...)):
    if not is_admin(H["current_user"](request)):
        return err("Not found", 404)
    action = body.get("action")
    note = " ".join(str(body.get("note") or "").split())[:500]
    with H["db"]() as con:
        v = con.execute("SELECT * FROM store_versions WHERE plugin = ? AND version = ?", (pid, version)).fetchone()
        if not v:
            return err("No such version", 404)
        if action == "approve":
            go_live(con, pid, version)
            con.execute("UPDATE store_versions SET review_note = ? WHERE plugin = ? AND version = ?", (note or None, pid, version))
        elif action == "reject":
            con.execute("UPDATE store_versions SET status = 'rejected', reviewed = ?, review_note = ? WHERE plugin = ? AND version = ?", (time.time(), note or None, pid, version))
        else:
            return err("action must be approve or reject")
    return {"ok": True}


@router.post("/relay/api/admin/store/{pid}")
def admin_plugin(pid: str, request: Request, body: dict = Body(...)):
    if not is_admin(H["current_user"](request)):
        return err("Not found", 404)
    with H["db"]() as con:
        if not con.execute("SELECT 1 FROM store_plugins WHERE id = ?", (pid,)).fetchone():
            return err("No such plugin", 404)
        if "verified" in body:
            con.execute("UPDATE store_plugins SET verified = ? WHERE id = ?", (int(bool(body["verified"])), pid))
        if "removed" in body:
            con.execute("UPDATE store_plugins SET removed = ?, removed_reason = ? WHERE id = ?",
                        (int(bool(body["removed"])), " ".join(str(body.get("reason") or "").split())[:300] or None, pid))
        if body.get("clearReports"):
            con.execute("DELETE FROM store_reports WHERE plugin = ?", (pid,))
    return {"ok": True}
