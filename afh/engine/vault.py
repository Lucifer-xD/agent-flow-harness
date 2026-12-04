"""The agent's vault: passwords, keys and logins the user keeps for Rafiq.

The values never reach the model. It sees each item's name and what it is for, and writes {{vault:name}} (or
{{vault:name.user}} for a login's user name) where a value goes: in a command, a page it types into, a request.
Just before the tool runs, the harness puts the real value in; when the tool is done, every value is taken out of
what comes back, so it is not in the conversation either. An item marked "ask" asks the user every time it is used.

Kept on the computer the agent lives on, encrypted with a key only this account can read (agent-vault.key).
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

from .. import store

KINDS = ("password", "login", "key", "card", "note")
REF = re.compile(r"\{\{\s*vault:([a-z0-9][a-z0-9_-]{0,39})(\.user)?\s*\}\}", re.I)
NAME = re.compile(r"[^a-z0-9_-]+")


def _path():
    return store.AFH_DIR / "agent-vault.json"


def _key_path():
    return store.AFH_DIR / "agent-vault.key"


def _fernet():
    from cryptography.fernet import Fernet

    kp = _key_path()
    if not kp.exists():
        store.AFH_DIR.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(kp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    return Fernet(kp.read_bytes().strip())


def _load() -> list[dict]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [i for i in (data.get("items") if isinstance(data, dict) else []) or [] if isinstance(i, dict) and i.get("name")]


def _save(items: list[dict]) -> None:
    store.AFH_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, _path())


def slug(text: str) -> str:
    return NAME.sub("-", str(text or "").strip().lower()).strip("-_")[:40]


def _public(i: dict) -> dict:
    """An item as the page shows it: everything but the values."""
    return {"name": i["name"], "label": i.get("label") or i["name"], "kind": i.get("kind") or "password", "site": i.get("site") or "",
            "hasUser": bool(i.get("user")), "ask": bool(i.get("ask", True)), "added": i.get("added"), "used": i.get("used"), "uses": i.get("uses") or 0}


def items() -> list[dict]:
    return [_public(i) for i in _load()]


def change(body: dict) -> dict:
    """The Vault page: {action: list | save | remove, ...}. Values go in and never come back out."""
    action = str(body.get("action") or "list")
    all_ = _load()
    if action == "save":
        name = slug(body.get("name") or body.get("label"))
        if not name:
            raise ValueError("Give it a name")
        old = next((i for i in all_ if i["name"] == (slug(body.get("was")) or name)), None)
        if old is None and any(i["name"] == name for i in all_):
            raise ValueError(f"There is already one called {name}")
        value, user = str(body.get("value") or ""), str(body.get("user") or "")
        if old is None and not value:
            raise ValueError("The secret itself is empty")
        if len(value) > 8000 or len(user) > 400:
            raise ValueError("That is too long for the vault")
        f = _fernet()
        item = dict(old or {"added": int(time.time() * 1000), "uses": 0})
        item.update(name=name, label=" ".join(str(body.get("label") or name).split())[:60], site=str(body.get("site") or "").strip()[:200],
                    kind=body.get("kind") if body.get("kind") in KINDS else item.get("kind", "password"), ask=bool(body.get("ask", item.get("ask", True))))
        if value:
            item["value"] = f.encrypt(value.encode()).decode()
        if user or body.get("clearUser"):
            item["user"] = f.encrypt(user.encode()).decode() if user else ""
        all_ = [i for i in all_ if i is not old] + [item]
        _save(all_)
    elif action == "remove":
        name = slug(body.get("name"))
        _save([i for i in all_ if i["name"] != name])
    return {"items": items()}


def _values(names: set[str]) -> dict[str, tuple[str, str]]:
    """name → (secret, user name) for the items asked for."""
    out = {}
    want = [i for i in _load() if i["name"] in names]
    if not want:
        return out
    f = _fernet()
    for i in want:
        try:
            out[i["name"]] = (f.decrypt(i["value"].encode()).decode() if i.get("value") else "",
                              f.decrypt(i["user"].encode()).decode() if i.get("user") else "")
        except Exception:  # a key that changed: the item cannot be read any more
            continue
    return out


def refs(obj: Any) -> set[str]:
    """The vault items a tool call names ({{vault:name}} anywhere in its input)."""
    if isinstance(obj, str):
        return {m.group(1).lower() for m in REF.finditer(obj)}
    if isinstance(obj, dict):
        return set().union(*(refs(v) for v in obj.values())) if obj else set()
    if isinstance(obj, list):
        return set().union(*(refs(v) for v in obj)) if obj else set()
    return set()


def asks(names: set[str]) -> list[dict]:
    """The named items that ask the user before each use."""
    return [_public(i) for i in _load() if i["name"] in names and i.get("ask", True)]


def fill(obj: Any, values: dict[str, tuple[str, str]]) -> Any:
    if isinstance(obj, str):
        def put(m: re.Match) -> str:
            v = values.get(m.group(1).lower())
            if v is None:
                return m.group(0)
            return v[1] if m.group(2) else v[0]

        return REF.sub(put, obj)
    if isinstance(obj, dict):
        return {k: fill(v, values) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, values) for v in obj]
    return obj


def scrub(obj: Any, values: dict[str, tuple[str, str]]) -> Any:
    """Every value taken back out of what a tool returned (or shows while it runs), as its {{vault:...}} name."""
    pairs = sorted(((v, "{{vault:" + n + "}}") for n, (v, _) in values.items() if len(v) >= 4), key=lambda p: -len(p[0]))
    pairs += [(u, "{{vault:" + n + ".user}}") for n, (_, u) in values.items() if len(u) >= 4]
    if not pairs:
        return obj

    def clean(t: str) -> str:
        for v, ref in pairs:
            t = t.replace(v, ref)
        return t

    if isinstance(obj, str):
        return clean(obj)
    if isinstance(obj, dict):
        return {k: scrub(v, values) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v, values) for v in obj]
    return obj


def used(names: set[str]) -> None:
    all_ = _load()
    t = int(time.time() * 1000)
    for i in all_:
        if i["name"] in names:
            i["used"], i["uses"] = t, int(i.get("uses") or 0) + 1
    _save(all_)


def prompt_lines() -> str:
    """What the agent is told about its vault: names and what they are for, never a value."""
    its = items()
    if not its:
        return ("\n- You have a vault for the user's passwords and keys, empty for now. If the user gives you a password or key in the chat, "
                "use it this once and suggest they keep it in your Vault page instead, where it stays out of the conversation.")
    rows = "\n".join(f"  - {{{{vault:{i['name']}}}}}: {i['label']} ({i['kind']}{', ' + i['site'] if i['site'] else ''})"
                     + (f"; user name: {{{{vault:{i['name']}.user}}}}" if i["hasUser"] else "") for i in its)
    return ("\n- Your vault holds the user's secrets. You never see the values: write the reference where the value goes (a command, a field "
            "you type into in your browser, a request header) and it is put in when the tool runs, then taken out of what comes back. Use "
            "one only for what the user asked and only on its own site; never print, send or save a value anywhere else. Some ask the "
            "user each time. What it holds:\n" + rows)
