"""The AFH plugin store, from this computer: browse it, install with one click, check for updates, and publish
the plugins you make (relay/store.py is the other side).

An install downloads the plugin's zip, checks its SHA-256 against the store's listing, and installs it the
same way as any other source (into ~/.afh/plugins, with its files approved). Its source is recorded as
``store:<id>`` with the version, which is how updates are found. Publishing zips the plugin's folder and
sends it with this computer's AFH account token (Settings → Remote control → AFH account).
"""

from __future__ import annotations

import hashlib
import io
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx

from ... import __version__, cloud
from ... import store as appstore
from . import installer
from . import manifest as mf
from .host import HOST, plugin_settings

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".mypy_cache", ".pytest_cache", ".DS_Store"}
_cache: dict[str, tuple[float, Any]] = {}


class StoreError(ValueError):
    """Something the user can act on (the window shows the message as it is)."""


def base() -> str:
    return cloud.relay_url(cloud.load()) + "/relay/api/store"


def _token() -> str:
    return ((cloud.load().get("computer") or {}).get("token")) or ""


def _headers(auth: bool = False) -> dict:
    h = {"user-agent": f"AFH/{__version__}"}
    if auth:
        t = _token()
        if not t:
            raise StoreError("Sign in to your AFH account first: Settings → Remote control → AFH account")
        h["authorization"] = f"Bearer {t}"
    return h


def _error(r: httpx.Response) -> str:
    try:
        return r.json().get("error") or f"HTTP {r.status_code}"
    except ValueError:
        return f"The store answered HTTP {r.status_code}"


async def _call(method: str, path: str, *, auth: bool = False, timeout: float = 20, headers: dict | None = None, **kw) -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as c:
            r = await c.request(method, base() + path, headers={**_headers(auth), **(headers or {})}, **kw)
    except httpx.HTTPError as exc:
        raise StoreError(f"Can't reach the AFH store ({type(exc).__name__})") from None
    if r.status_code != 200:
        raise StoreError(_error(r))
    return r


async def _get(path: str, *, params: dict | None = None, auth: bool = False) -> Any:
    return (await _call("GET", path, params=params, auth=auth)).json()


def installed_from_store() -> dict[str, str]:
    """id -> installed version, for plugins that came from the store."""
    out = {}
    sources = plugin_settings().get("sources") or {}
    for pid, src in sources.items():
        if isinstance(src, dict) and src.get("store"):
            p = HOST.plugins.get(pid)
            out[pid] = ((p.manifest or {}).get("version") if p else None) or src.get("version") or ""
    return out


def _vkey(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split("-")[0].split("+")[0].split("."))
    except ValueError:
        return (0,)


def _mark(rows: list[dict]) -> list[dict]:
    from_store = installed_from_store()
    for r in rows:
        p = HOST.plugins.get(r["id"])
        mine = from_store.get(r["id"])
        r["installed"] = p is not None
        r["installedVersion"] = (p.manifest or {}).get("version") if p else None
        r["fromStore"] = r["id"] in from_store
        r["update"] = bool(p and mine is not None and _vkey(r["version"]) > _vkey(mine))
        r["compatible"] = mf.version_ok(r.get("afh") or "", __version__)
    return rows


async def listing(q: str = "", kind: str = "", sort: str = "popular", refresh: bool = False) -> dict:
    key = f"{q}|{kind}|{sort}"
    hit = _cache.get(key)
    if hit and not refresh and time.time() - hit[0] < 300:
        data = hit[1]
    else:
        data = await _get("", params={"q": q, "kind": kind, "sort": sort})
        _cache[key] = (time.time(), data)
    rows = [dict(r) for r in data.get("plugins") or []]
    return {"plugins": _mark(rows), "store": base(), "signedIn": bool(_token())}


async def detail(pid: str) -> dict:
    d = await _get(f"/{pid}")
    return _mark([d])[0]


async def updates() -> list[dict]:
    """Store plugins with a newer live version than the one installed."""
    if not installed_from_store():
        return []
    data = await listing(refresh=True)
    return [r for r in data["plugins"] if r.get("update")]


async def install(pid: str, version: str = "") -> list[dict]:
    """Download, check and install a store plugin (or update it), and turn it on."""
    info = await detail(pid)
    if version and version != info["version"]:
        info = {**info, "version": version, "sha256": ""}
    r = await _call("GET", f"/{pid}/download", params={"version": version} if version else None, timeout=60)
    raw = r.content
    want = info.get("sha256") or r.headers.get("x-afh-sha256") or ""
    got = hashlib.sha256(raw).hexdigest()
    if want and got != want:
        raise StoreError("The download doesn't match the store's checksum; nothing was installed")
    folder = appstore.AFH_DIR / "plugin-staging"
    folder.mkdir(parents=True, exist_ok=True)
    z = folder / f"store-{pid}-{info['version']}.zip"
    z.write_bytes(raw)
    try:
        pv = await installer.preview(str(z))
        ids = [p["id"] for p in pv["plugins"] if p.get("id") == pid]
        if not ids:
            raise StoreError(f"The store's zip for {pid} has no plugin with that id")
        done = await installer.confirm(pv["token"], ids, enable=True)
    finally:
        z.unlink(missing_ok=True)
    appstore.save_settings({"plugins": {"sources": {pid: {"source": f"store:{pid}", "store": pid, "version": info["version"], "sha256": got,
                                                          "installed": int(time.time())}}}})
    for d in done:
        d["source"] = {"source": f"store:{pid}", "store": pid, "version": info["version"]}
    _cache.clear()
    return done


def zip_folder(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            rel = f.relative_to(folder)
            if any(part in SKIP_DIRS for part in rel.parts) or f.is_dir() or f.suffix in (".pyc", ".pyo") or f.is_symlink():
                continue
            z.write(f, rel.as_posix())
    return buf.getvalue()


async def publish(pid: str) -> dict:
    """Send an installed or linked plugin to the store."""
    p = HOST.plugins.get(pid)
    if p is None:
        HOST.scan()
        p = HOST.plugins.get(pid)
    if p is None:
        raise KeyError(f"No plugin {pid}")
    mf.load(p.dir)  # a broken manifest fails here, with the reason, before anything is sent
    raw = zip_folder(p.dir)
    r = await _call("POST", "/publish", auth=True, timeout=120, content=raw, headers={"content-type": "application/zip"})
    _cache.clear()
    return r.json()


async def mine() -> dict:
    if not _token():
        return {"signedIn": False, "plugins": []}
    data = await _get("/mine", auth=True)
    return {"signedIn": True, **data}


async def unpublish(pid: str) -> None:
    await _call("DELETE", f"/{pid}", auth=True)
    _cache.clear()


async def report(pid: str, reason: str) -> None:
    await _call("POST", f"/{pid}/report", auth=True, json={"reason": reason})
