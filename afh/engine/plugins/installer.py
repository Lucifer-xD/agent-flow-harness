"""Installing plugins: from a GitHub/Git link, a .zip (link or file) or a folder; plugin lists (indexes);
removing; and a new plugin's starting files.

An install is two steps, so nothing runs before the user has seen it: ``preview`` downloads into a staging
folder and reads the manifests; ``confirm`` moves the chosen plugins into ~/.afh/plugins and records
their SHA-256 as approved (and the source and commit they came from).
"""

from __future__ import annotations

import asyncio
import json
import secrets
import shutil
import time
from pathlib import Path
from typing import Any

import httpx

from ... import store
from .. import install as inst
from . import manifest as mf
from .host import HOST, data_root, folder_hash, plugin_settings, plugins_dir

DEFAULT_INDEX = "https://raw.githubusercontent.com/Lucifer-xD/afh-plugins/main/index.json"
STAGING_TTL = 3600
_index_cache: dict[str, tuple[float, Any]] = {}


def _staging() -> Path:
    return plugins_dir() / ".staging"


def _clean_staging() -> None:
    root = _staging()
    if not root.is_dir():
        return
    for d in root.iterdir():
        try:
            if time.time() - d.stat().st_mtime > STAGING_TTL:
                inst.rmtree(d)
        except OSError:
            pass


def find_plugins(root: Path) -> list[Path]:
    """Folders under ``root`` (itself included) with an afh-plugin.json, outermost first; none inside another."""
    found: list[Path] = []
    for path in sorted(root.rglob(mf.FILE), key=lambda p: (len(p.parts), str(p))):
        rel = path.relative_to(root).parts
        if any(part in inst.IGNORED_DIRS or part == ".git" for part in rel):
            continue
        folder = path.parent
        if not any(f in folder.parents for f in found):
            found.append(folder)
    return found


def _source(source: str) -> dict:
    raw = source.strip().strip('"').strip("'")
    p = Path(raw).expanduser()
    if raw and p.is_file() and p.name == mf.FILE:
        return {"local": p.parent}
    if raw and p.is_file() and p.suffix.lower() != ".zip":
        raise ValueError(f"{p.name} is not a plugin: give a folder with an {mf.FILE}, that file, or a .zip")
    if raw.startswith("github:"):  # github:owner/repo#ref
        repo, _, ref = raw[7:].partition("#")
        return {"url": f"https://github.com/{repo}.git", "ref": ref, "path": "", "github": repo}
    src = inst.parse_source(raw)
    if "mdurl" in src:
        raise ValueError("That is a link to a Markdown file, not a plugin")
    return src


async def _commit(folder: Path) -> str:
    if not (folder / ".git").exists() or not shutil.which("git"):
        return ""
    code, out = await inst._git("rev-parse", "HEAD", cwd=str(folder))
    return out.strip() if code == 0 else ""


async def preview(source: str) -> dict:
    """Download and read; nothing is installed or run. Returns {token, source, commit, plugins: [...]}."""
    _clean_staging()
    src = _source(source)
    token = secrets.token_hex(8)
    stage = _staging() / token
    stage.mkdir(parents=True)
    try:
        root = await inst.materialize(src, stage)
        if src.get("path"):
            root = root / src["path"]
            if not root.is_dir():
                raise ValueError(f"{src['path']} is not a folder in that repository")
        commit = await _commit(root if (root / ".git").exists() else next((p for p in [root, *root.parents] if (p / ".git").exists()), root))
        folders = find_plugins(root)
        if not folders:
            raise ValueError(f"No {mf.FILE} found there, so it is not an AFH plugin")
        if "local" in src:  # copy a local folder now, so what is installed is exactly what was shown
            copied = stage / "local"
            shutil.copytree(root, copied, ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules"))
            folders = [copied / f.relative_to(root) for f in folders]
    except BaseException:
        inst.rmtree(stage)
        raise
    plugins = []
    for f in folders:
        try:
            m = mf.load(f)
        except mf.ManifestError as err:
            plugins.append({"folder": str(f.relative_to(stage)), "error": str(err)})
            continue
        installed = HOST.plugins.get(m["id"])
        size = sum(x.stat().st_size for x in f.rglob("*") if x.is_file() and ".git" not in x.relative_to(f).parts)
        plugins.append({"folder": str(f.relative_to(stage)), "id": m["id"], "name": m["name"], "version": m["version"], "description": m["description"],
                        "author": m["author"], "homepage": m["homepage"], "adds": mf.summary(m),
                        "permissions": [{"id": k, "label": mf.PERMISSIONS[k]} for k in m["permissions"]],
                        "runsCode": bool(m.get("backend") or m.get("frontend")), "files": sum(1 for x in f.rglob("*") if x.is_file()), "bytes": size,
                        "update": bool(installed), "installedVersion": (installed.manifest or {}).get("version") if installed else None,
                        "compatible": mf.version_ok(m.get("afh", ""), _version())})
    meta = {"source": source.strip(), "commit": commit, "github": src.get("github"), "at": int(time.time())}
    (stage / ".preview.json").write_text(json.dumps({"meta": meta, "plugins": plugins}), encoding="utf-8")
    return {"token": token, **meta, "plugins": plugins}


def _version() -> str:
    from ... import __version__

    return __version__


async def confirm(token: str, ids: list[str] | None = None, enable: bool = True) -> list[dict]:
    """Install what ``preview`` showed (all of it, or ``ids``); turn them on unless ``enable`` is False."""
    stage = _staging() / token
    if not token.isalnum() or not (stage / ".preview.json").is_file():
        raise ValueError("That install expired; start it again")
    data = json.loads((stage / ".preview.json").read_text(encoding="utf-8"))
    chosen = [p for p in data["plugins"] if p.get("id") and (not ids or p["id"] in ids)]
    if not chosen:
        raise ValueError("Nothing to install")
    plugins_dir().mkdir(parents=True, exist_ok=True)
    done = []
    for p in chosen:
        src = stage / p["folder"]
        dest = plugins_dir() / p["id"]
        was_on = HOST.plugins.get(p["id"]) is not None and HOST.plugins[p["id"]].status == "on"
        if was_on:
            await HOST.deactivate(p["id"], publish=False)
        if dest.exists():
            inst.rmtree(dest)
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        store.save_settings({"plugins": {"approved": {p["id"]: folder_hash(dest)},
                                         "sources": {p["id"]: {"source": data["meta"]["source"], "commit": data["meta"]["commit"], "installed": int(time.time()),
                                                               "folder": p["folder"]}}}})
        dev = dict(plugin_settings().get("dev") or {})
        if p["id"] in dev:  # an install replaces a development link of the same id
            dev.pop(p["id"])
            _replace_key("dev", dev)
        HOST.scan()
        if enable or was_on:
            await HOST.set_enabled(p["id"], True)
        done.append(HOST.public(HOST.plugins[p["id"]]))
    inst.rmtree(stage)
    return done


def _replace_key(key: str, value: Any) -> None:
    current = dict(plugin_settings())
    current[key] = value
    store.replace_setting("plugins", current)


async def remove(pid: str) -> None:
    p = HOST.plugins.get(pid)
    if p is None:
        HOST.scan()
        p = HOST.plugins.get(pid)
    if p is None:
        raise KeyError(f"No plugin {pid}")
    await HOST.deactivate(pid)
    current = dict(plugin_settings())
    for key in ("enabled", "approved", "sources", "values", "dev"):
        d = dict(current.get(key) or {})
        d.pop(pid, None)
        current[key] = d
    store.replace_setting("plugins", current)
    if p.dir.resolve().parent == plugins_dir().resolve() and p.dir.exists():  # never a linked folder elsewhere
        inst.rmtree(p.dir)
    data = data_root() / pid
    if data.exists():
        inst.rmtree(data)
    HOST.plugins.pop(pid, None)
    HOST._publish("plugin.changed", plugin=pid, status="removed")


async def link(folder: str) -> dict:
    """Use a plugin straight from a folder you are working on (no copy, no approval of each change)."""
    path = Path(folder).expanduser().resolve()
    m = mf.load(path)
    current = dict(plugin_settings())
    current["dev"] = {**(current.get("dev") or {}), m["id"]: str(path)}
    store.replace_setting("plugins", current)
    if HOST.plugins.get(m["id"]) and HOST.plugins[m["id"]].status == "on":
        await HOST.deactivate(m["id"], publish=False)
    HOST.plugins.pop(m["id"], None)
    HOST.scan()
    return HOST.public(HOST.plugins[m["id"]])


# ---- plugin lists ------------------------------------------------------------------------------


def indexes() -> list[str]:
    s = plugin_settings()
    return [u for u in (s.get("indexes") if isinstance(s.get("indexes"), list) else [DEFAULT_INDEX]) if isinstance(u, str) and u.strip()]


async def _fetch_index(url: str) -> dict:
    hit = _index_cache.get(url)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": "agent-flow-harness"}) as client:
            resp = await client.get(url)
        if resp.status_code == 404:
            out = {"url": url, "error": "This plugin list is not published yet", "plugins": []}
        elif resp.status_code != 200:
            out = {"url": url, "error": f"HTTP {resp.status_code}", "plugins": []}
        else:
            data = resp.json()
            rows = data.get("plugins") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise ValueError("not a plugin list (it needs a \"plugins\" array)")
            plugins = [{k: r.get(k) for k in ("id", "name", "description", "author", "source", "version", "tags", "homepage", "icon")}
                       for r in rows if isinstance(r, dict) and r.get("id") and r.get("source")]
            out = {"url": url, "name": (data.get("name") if isinstance(data, dict) else None) or url, "plugins": plugins}
    except Exception as err:
        out = {"url": url, "error": f"{type(err).__name__}: {err}", "plugins": []}
    _index_cache[url] = (time.time(), out)
    return out


async def browse(refresh: bool = False) -> dict:
    if refresh:
        _index_cache.clear()
    lists = await asyncio.gather(*(_fetch_index(u) for u in indexes()))
    installed = {p.id: (p.manifest or {}).get("version") for p in HOST.plugins.values()}
    for lst in lists:
        for row in lst["plugins"]:
            row["installed"] = row["id"] in installed
            row["installedVersion"] = installed.get(row["id"])
    return {"lists": lists}


# ---- a new plugin -----------------------------------------------------------------------------

BACKEND = '''"""{name}: the part that runs inside AFH. The plugin guide lists everything ``afh`` can do."""


def activate(afh):
    @afh.tool("{tool}", "Say hello to someone (an example tool from the {name} plugin).",
              {{"type": "object", "properties": {{"name": {{"type": "string", "description": "who to greet"}}}}, "required": ["name"]}})
    async def hello(ctx, input):
        return f"Hello, {{input['name']}}! (from the {name} plugin)"

    @afh.command("{id}", "What the {name} plugin can do")
    async def about(args, info):
        return {{"reply": "The {name} plugin is on. Edit its files in {{}} and press Reload.".format(afh.dir)}}
'''

FRONTEND = '''// {name}: the part that runs in the AFH window. The plugin guide lists everything `afh` can do.
export function activate(afh) {{
  afh.panel({{
    id: "{id}", title: "{name}", icon: "sparkle",
    render(body) {{
      body.replaceChildren(afh.ui.el("div.drawer-empty", afh.ui.el("div", "Hello from the {name} plugin.")));
    }},
  }});
}}
'''


def scaffold(pid: str, name: str = "", description: str = "", folder: str | None = None, *, backend: bool = True, frontend: bool = True) -> dict:
    """The starting files of a new plugin, linked for development (edit, then Reload)."""
    if not mf.ID.match(pid):
        raise ValueError("The id must be 2-41 lowercase letters, digits or dashes")
    name = name.strip() or pid.replace("-", " ").title()
    dest = Path(folder).expanduser().resolve() if folder else plugins_dir() / pid
    if (dest / mf.FILE).exists():
        raise ValueError(f"There is already a plugin in {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {"id": pid, "name": name, "version": "0.1.0", "description": description or f"The {name} plugin.", "author": "",
                                "afh": f">={_version()}", "permissions": []}
    if backend:
        (dest / "backend.py").write_text(BACKEND.format(name=name, id=pid, tool=pid.replace("-", "_") + "_hello"), encoding="utf-8")
        manifest["backend"] = "backend.py"
    if frontend:
        (dest / "ui.js").write_text(FRONTEND.format(name=name, id=pid), encoding="utf-8")
        manifest["frontend"] = "ui.js"
        manifest["permissions"].append("ui")
    (dest / mf.FILE).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    current = dict(plugin_settings())
    current["dev"] = {**(current.get("dev") or {}), pid: str(dest)}
    store.replace_setting("plugins", current)
    HOST.scan()
    return {"dir": str(dest), **HOST.public(HOST.plugins[pid])}
