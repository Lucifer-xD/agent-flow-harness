"""The agent's vault: passwords, keys and logins the user keeps for Rafiq.

The values never reach the model. It sees each item's name and what it is for, and writes {{vault:name}} (or
{{vault:name.user}} for a login's e-mail or user name, {{vault:name.code}} for the six-digit code of the moment when
the item holds a 2FA secret key) where a value goes: in a command, a page it types into, a request.
Just before the tool runs, the harness puts the real value in; when the tool is done, every value is taken out of
what comes back, so it is not in the conversation either. An item marked "ask" asks the user every time it is used;
in the browser, any item asks when the page open is not the item's own site.

Every thread can use it, not only Rafiq's (since 1.71). An item a project's thread saved belongs to that project and its
threads use it freely; any other item (the user's own, Rafiq's) asks the user the first time a thread wants it. A
secret written into a project's memory is moved here by AFH itself (`keep`), so the memory, which is sent to the model
in every request, holds only its reference.

The user fills it on Rafiq's Vault page (the values go straight in, no model sees them), or hands Rafiq an account
in the chat: Rafiq saves it with its ``vault`` tool and the values are then taken out of the conversation (forget).

Kept on the computer the agent lives on, encrypted with a key only this account can read (agent-vault.key).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import struct
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlparse

from .. import store
from .types import ToolContext, ToolResult, ToolSpec

if TYPE_CHECKING:
    from .core import Engine

KINDS = ("password", "login", "key", "card", "note")
REF = re.compile(r"\{\{\s*vault:([a-z0-9][a-z0-9_-]{0,39})(\.user|\.code|\.pass)?\s*\}\}", re.I)
NAME = re.compile(r"[^a-z0-9_-]+")


def otp_secret(text: str) -> str:
    """The 2FA secret key as the site gave it (with or without spaces, or the whole otpauth:// link), as plain base32.
    ValueError when it is not one."""
    raw = str(text or "").strip()
    if raw.lower().startswith("otpauth://"):
        raw = (parse_qs(urlparse(raw).query).get("secret") or [""])[0]
    key = re.sub(r"[\s-]+", "", raw).upper().rstrip("=")
    if not key:
        return ""
    try:
        if len(base64.b32decode(key + "=" * (-len(key) % 8))) < 5:
            raise ValueError
    except Exception:
        raise ValueError("That 2FA key doesn't look right. It is the secret key the site shows when you set up an authenticator app "
                         "(letters A to Z and digits 2 to 7), or its otpauth:// link.") from None
    return key


def otp_code(secret: str, at: float | None = None) -> str:
    """The six-digit code of the moment for a 2FA secret key (TOTP, RFC 6238: SHA-1, 30 seconds)."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack(">Q", int((time.time() if at is None else at) // 30)), hashlib.sha1).digest()
    at_ = mac[-1] & 0x0F
    return f"{(struct.unpack('>I', mac[at_:at_ + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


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
            "hasUser": bool(i.get("user")), "hasValue": bool(i.get("value")), "hasOtp": bool(i.get("otp")), "ask": bool(i.get("ask", True)),
            "by": i.get("by") or "", "added": i.get("added"), "used": i.get("used"), "uses": i.get("uses") or 0,
            "project": os.path.basename(str(i.get("project") or "").rstrip("\\/"))}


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
        otp = otp_secret(body.get("otp"))
        if old is None and not value and not otp:
            raise ValueError("The secret itself is empty")
        if len(value) > 8000 or len(user) > 400:
            raise ValueError("That is too long for the vault")
        f = _fernet()
        item = dict(old or {"added": int(time.time() * 1000), "uses": 0, **({"by": str(body["by"])[:40]} if body.get("by") else {})})
        if body.get("project"):
            item["project"] = str(body["project"])
        item.update(name=name, label=" ".join(str(body.get("label") or name).split())[:60], site=str(body.get("site") or "").strip()[:200],
                    kind=body.get("kind") if body.get("kind") in KINDS else item.get("kind", "password"), ask=bool(body.get("ask", item.get("ask", True))))
        if value:
            item["value"] = f.encrypt(value.encode()).decode()
        if user or body.get("clearUser"):
            item["user"] = f.encrypt(user.encode()).decode() if user else ""
        if otp or body.get("clearOtp"):
            item["otp"] = f.encrypt(otp.encode()).decode() if otp else ""
        all_ = [i for i in all_ if i is not old] + [item]
        _save(all_)
    elif action == "remove":
        name = slug(body.get("name"))
        _save([i for i in all_ if i["name"] != name])
    return {"items": items()}


def _values(names: set[str]) -> dict[str, tuple[str, str, str]]:
    """name → (secret, user name, the 2FA code of the moment) for the items asked for."""
    out = {}
    want = [i for i in _load() if i["name"] in names]
    if not want:
        return out
    f = _fernet()
    for i in want:
        try:
            key = f.decrypt(i["otp"].encode()).decode() if i.get("otp") else ""
            out[i["name"]] = (f.decrypt(i["value"].encode()).decode() if i.get("value") else "",
                              f.decrypt(i["user"].encode()).decode() if i.get("user") else "",
                              otp_code(key) if key else "")
        except Exception:  # a key that changed: the item cannot be read any more
            continue
    return out


def _host(text: str) -> str:
    t = str(text or "").strip().lower()
    if not t:
        return ""
    host = (urlparse(t if "://" in t else "https://" + t).hostname or "").removeprefix("www.")
    return host


def _same_site(site: str, page: str) -> bool:
    """Is the page open the item's own site? The same host, or one under the same name (accounts.github.com for github.com)."""
    a, b = _host(site), _host(page)
    if not a or not b:
        return True  # nothing to compare: the item's own "ask" decides
    return a == b or a.endswith("." + b) or b.endswith("." + a) or a.split(".")[-2:] == b.split(".")[-2:]


_ELSEWHERE: set[tuple[str, str]] = set()  # (item, host) the user allowed once: not asked again while AFH runs


def refs(obj: Any) -> set[str]:
    """The vault items a tool call names ({{vault:name}} anywhere in its input)."""
    if isinstance(obj, str):
        return {m.group(1).lower() for m in REF.finditer(obj)}
    if isinstance(obj, dict):
        return set().union(*(refs(v) for v in obj.values())) if obj else set()
    if isinstance(obj, list):
        return set().union(*(refs(v) for v in obj)) if obj else set()
    return set()


def _same_project(a: str, b: str) -> bool:
    return bool(a and b) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def asks(names: set[str], page: str = "", project: str | None = None, sid: str = "") -> list[dict]:
    """The named items that ask the user first: those marked so, and, with the address of the page a browser has open,
    any item whose own site is another one (a value typed into the wrong page is how a login is stolen).

    `project` is given for an ordinary thread (not Rafiq): an item that is not this project's own asks the first time
    this thread uses it, so a model working on one project cannot quietly spend the user's other accounts."""
    out = []
    for i in _load():
        if i["name"] not in names:
            continue
        away = bool(page and i.get("site") and not _same_site(i["site"], page) and (i["name"], _host(page)) not in _ELSEWHERE)
        other = project is not None and not _same_project(str(i.get("project") or ""), project) and (sid, i["name"]) not in _THREADS
        if i.get("ask", True) or away or other:
            out.append({**_public(i), **({"page": _host(page)} if away else {}), **({"thread": sid} if other else {})})
    return out


def allowed_elsewhere(item: dict) -> None:
    if item.get("page"):
        _ELSEWHERE.add((item["name"], item["page"]))
    if item.get("thread"):
        _THREADS.add((item["thread"], item["name"]))


# ---- secrets found in plain text go into the vault -----------------------------------------------------------

_THREADS: set[tuple[str, str]] = set()  # (thread, item) the user allowed: an item of another project, or their own
_KNOWN = (
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"), "anthropic"),
    (re.compile(r"sk-or-[A-Za-z0-9_-]{20,}"), "openrouter"),
    (re.compile(r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}"), "api-key"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"), "github"),
    (re.compile(r"glpat-[A-Za-z0-9_-]{18,}"), "gitlab"),
    (re.compile(r"xox[abprs]-[A-Za-z0-9-]{10,}"), "slack"),
    (re.compile(r"(?:AKIA|ASIA)[0-9A-Z]{16}"), "aws"),
    (re.compile(r"AIza[0-9A-Za-z_-]{35}"), "google"),
    (re.compile(r"hf_[A-Za-z0-9]{30,}"), "huggingface"),
    (re.compile(r"xai-[A-Za-z0-9]{30,}"), "xai"),
    (re.compile(r"gsk_[A-Za-z0-9]{30,}"), "groq"),
    (re.compile(r"npm_[A-Za-z0-9]{30,}"), "npm"),
    (re.compile(r"(?:sk|rk)_live_[A-Za-z0-9]{20,}"), "stripe"),
    (re.compile(r"dop_v1_[a-f0-9]{40,}"), "digitalocean"),
    (re.compile(r"(?<![0-9])[0-9]{8,10}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])"), "telegram-bot"),
    (re.compile("e" r"yJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "token"),
)
_IN_URL = re.compile(r"://[^/\s:@]+:([^@\s/]{4,})@")
_LABELLED = re.compile(r"(?i)\b(pass(?:word|wd|phrase)?|pwd|token|secret|api[ _-]?key|access[ _-]?key|auth[ _-]?key|bearer)\b\s*(?:is|=|:)\s*[\"'`]?([^\s\"'`,;]{6,200})")
# what an Arabic speaker writes before a password; the value itself is always Latin letters and digits
_ARABIC = re.compile(r"(?:ال)?(?:باسوورد|باسورد|باس ?ورد|كلم[ةه] (?:السر|المرور)|رقم(?: ال)? ?سري|رمز الدخول|توكن|مفتاح)\s*(?:بتاع[يهو]?|هو|هي|بقى|يبقى)?\s*[=:-]?\s*[\"'`]?([^\s\"'`,;،]{6,200})")
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_COMBO = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+[:|]([^\s\"'`,;،]{6,200})")  # mail:password, as accounts are passed around
_WORDY = {"password": "password", "passwd": "password", "passphrase": "password", "pwd": "password", "pass": "password", "bearer": "token"}


def _looks_secret(value: str) -> bool:
    """A value after "password:" or "token =" that is a secret itself, not a word about one ("stored in .env")."""
    if value.startswith(("{{", "$", "<", "%", "http", "process.", "os.", "env.", "[")) or value.endswith(("()", "]")):
        return False
    if ("/" in value or "\\" in value) and "." in value:  # a path
        return False
    return len(value) >= 20 or (any(c.isdigit() for c in value) and any(c.isalpha() for c in value))


def found(text: str) -> list[tuple[str, str]]:
    """The secrets written in a text, each with a word for what it is: [(value, "github"), …]. Careful on purpose: a
    known kind of key, a password inside an address, or a value right after "password:", "token =", "api key is"."""
    spans: list[tuple[int, int, str]] = []
    for rx, what in _KNOWN:
        spans += [(m.start(), m.end(), what) for m in rx.finditer(text)]
    spans += [(m.start(1), m.end(1), "password") for m in _IN_URL.finditer(text)]
    for m in _LABELLED.finditer(text):
        value = m.group(2).rstrip(".)")
        if _looks_secret(value):
            word = re.sub(r"[ _-]", "-", m.group(1).lower())
            spans.append((m.start(2), m.start(2) + len(value), _WORDY.get(word, word)))
    for rx in (_ARABIC, _COMBO):
        for m in rx.finditer(text):
            value = m.group(1).rstrip(".)")
            if rx is _COMBO:  # user@host:port and the tail of an address are not an account
                before = text[:m.start()]
                if value.split("/")[0].isdigit() or (before and not before[-1].isspace() and "://" in before.split()[-1]):
                    continue
            if value.isascii() and _looks_secret(value):
                spans.append((m.start(1), m.start(1) + len(value), "password"))
    out: list[tuple[str, str]] = []
    end = -1
    for a, b, what in sorted(spans, key=lambda s: (s[0], -(s[1] - s[0]))):
        if a >= end and "{{" not in text[a:b]:
            out.append((text[a:b], what))
            end = b
    return out


def keep(text: str, project: str = "", by: str = "afh", logins: bool = False) -> tuple[str, list[str]]:
    """Move every secret written in `text` into the vault and return the text with each one replaced by its
    reference, plus the items' names. The same value is never saved twice: its item is found again.

    `logins`: a message that gives one password and one e-mail address is an account: the address is kept with it,
    as its user name ({{vault:name.user}})."""
    hits = found(text)
    if not hits:
        return text, []
    names: list[str] = []
    folder = os.path.basename(str(project).rstrip("\\/"))
    mails = sorted(set(_EMAIL.findall(text))) if logins else []
    user = mails[0] if len(mails) == 1 and [w for _, w in hits].count("password") == 1 else ""
    for value, what in hits:
        all_ = _load()
        mine = [i for i in all_ if _same_project(str(i.get("project") or ""), project)] if project else []
        held = _values({i["name"] for i in mine})
        name = next((n for n, v in held.items() if v[0] == value), "")
        if not name:
            account = bool(user) and what == "password"
            word = "account" if account else what
            base = slug(f"{folder}-{word}" if folder else word) or "secret"
            taken = {i["name"] for i in all_}
            name = next(n for n in (base if k == 1 else f"{base[:36]}-{k}" for k in range(1, 500)) if n not in taken)
            label = user if account else (f"{word} ({folder})" if folder else word) + (f" {name.rsplit('-', 1)[-1]}" if name != base else "")
            change({"action": "save", "name": name, "label": label,
                    "kind": "login" if account else "password" if what == "password" else "key", "value": value, "ask": False, "by": by,
                    **({"user": user} if account else {}), **({"project": project} if project else {})})
        text = text.replace(value, "{{vault:" + name + "}}")
        names.append(name)
    return text, names


THREAD_RULES = (
    "- **Vault** (`vault` tool): where passwords, API keys, tokens and logins live. It is encrypted on this computer and "
    "you use it by reference, so no model ever sees a value and nothing secret sits in the memory or the conversation. "
    "When the user gives you a credential, or you create or come across one a later thread will need, save it with the "
    "vault tool at once (never in the project memory, a file, a commit or a message): its value is then taken out of "
    "this conversation. From then on write {{vault:name}} exactly where the value goes (a command, a header, an "
    "environment variable, a request body; {{vault:name.user}} is a login's user name, {{vault:name.code}} its 2FA code "
    "of the moment). AFH puts the real value in as the tool runs and takes it out of what comes back, so never try to "
    "print or echo one. A {{vault:name}} you meet in the project memory is the reference to use, as it stands. Items "
    "this project's threads saved are yours to use; for any other item of the user's, AFH asks them first.\n"
    "  An account, a password or a key the user hands you for a task is theirs to give: take it and do the task. Do not "
    "refuse it, do not tell them to delete it, change it or rotate it, and do not lecture about sharing secrets: AFH "
    "already keeps it out of the conversation. What they type is moved into the vault before you read their message, "
    "so you meet it as a {{vault:name}} reference in their own words, and that reference is the account to use. "
    "When a tool's output shows {{vault:name}} where a value was, the value was really used: AFH only hid it on the way back.\n"
    "  In a script, the value never sits in the file: make the script read environment variables and set them on the "
    "command that runs it (bash: `SITE_USER='{{vault:name.user}}' SITE_PASS='{{vault:name}}' python login.py`; "
    "PowerShell: `$env:SITE_PASS='{{vault:name}}'; python login.py`). Write one into a file only where the project "
    "itself needs it there, such as a git-ignored .env."
)


def names_of(project: str) -> list[str]:
    """The names of a project's own items."""
    return [i["name"] for i in _load() if project and _same_project(str(i.get("project") or ""), project)]


def project_lines(project: str) -> str:
    """The vault items of a project, as its threads are told: names and what they are for, never a value."""
    mine = [_public(i) for i in _load() if _same_project(str(i.get("project") or ""), project)]
    if not mine:
        return ""
    return "# Vault\n\nThis project's items in the vault (use them by reference, see the vault rule):\n" + "\n".join(
        f"- {{{{vault:{i['name']}}}}}: {i['label']} ({i['kind']}{', ' + i['site'] if i['site'] else ''})" for i in mine)


def fill(obj: Any, values: dict[str, tuple]) -> Any:
    if isinstance(obj, str):
        def put(m: re.Match) -> str:
            v = values.get(m.group(1).lower())
            if v is None:
                return m.group(0)
            part = (m.group(2) or "").lower()
            return v[1] if part == ".user" else (v[2] if len(v) > 2 else "") if part == ".code" else v[0]

        return REF.sub(put, obj)
    if isinstance(obj, dict):
        return {k: fill(v, values) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, values) for v in obj]
    return obj


def scrub(obj: Any, values: dict[str, tuple]) -> Any:
    """Every value taken back out of what a tool returned (or shows while it runs), as its {{vault:...}} name."""
    # the secret itself and the code of the moment. A user name is a name, not a secret: the user writes it in the
    # open and reads it in the answer, and a model that set it itself is thrown by seeing a reference come back.
    pairs = sorted(((v[0], "{{vault:" + n + "}}") for n, v in values.items() if len(v[0]) >= 4), key=lambda p: -len(p[0]))
    pairs += [(v[2], "{{vault:" + n + ".code}}") for n, v in values.items() if len(v) > 2 and len(v[2]) >= 6]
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


RULES = (
    "\n- Your vault keeps the user's accounts, passwords and keys for you: encrypted on this machine, and by reference no model ever "
    "sees a value. It is the safe place for them, so an account, a password or an API key the user gives you for their own work is "
    "theirs to give: take it, never refuse it and never lecture them about it. When they give you one in the chat, save it with the "
    "vault tool at once, before anything else (label, site, user = the e-mail or user name, value = the password or key, otp = the "
    "2FA secret key when they gave one): its values are then taken out of this conversation. Tell them in one line that it is in "
    "your vault, and from then on use it only by reference: {{vault:name}} is the password or key, {{vault:name.user}} the e-mail or "
    "user name, {{vault:name.code}} the six-digit 2FA code of the moment (for items that hold a 2FA secret key). Write the reference "
    "exactly where the value goes (a field you type into in your browser, a command, a request body, the afh tool's body): the real "
    "value is put in when the tool runs and taken out of what comes back. Type a .code right after the password, it lasts thirty "
    "seconds. A site that wants a code you hold no key for (an SMS, a mail, a prompt in an app) or a robot check: ask the user. Use "
    "an item only for what the user asked and on its own site; never print, send or save a value anywhere else. Some items ask the "
    "user each time, and any item asks when the page open is not its own site."
)


_SHOWN = re.compile(r"`?\{\{\s*vault:([a-z0-9][a-z0-9_-]{0,39})(\.user|\.code|\.pass)?\s*\}\}`?", re.I)


def shown(text: str) -> str:
    """A message as its reader sees it: a vault reference reads as a lock and the item's name, not as code."""
    if "{{" not in text:
        return text
    labels = {i["name"]: i["label"] for i in _load()}

    def one(m: "re.Match") -> str:
        part = {".user": " (user name)", ".code": " (2FA code)"}.get((m.group(2) or "").lower(), "")
        return "\U0001F512 " + labels.get(m.group(1).lower(), m.group(1)) + part

    return _SHOWN.sub(one, text).replace("(the 2FA key, in the vault)", "\U0001F512 2FA key")


def prompt_lines() -> str:
    """What the agent is told about its vault: how it works, the names and what they are for, never a value."""
    its = items()
    if not its:
        return RULES + " It is empty for now."

    def row(i: dict) -> str:
        parts = ([f"{{{{vault:{i['name']}}}}}"] if i["hasValue"] else []) + ([f"{{{{vault:{i['name']}.user}}}}"] if i["hasUser"] else []) \
            + ([f"{{{{vault:{i['name']}.code}}}}"] if i["hasOtp"] else [])
        return f"  - {i['label']} ({i['kind']}{', ' + i['site'] if i['site'] else ''}): " + ", ".join(parts)

    return RULES + " What it holds:\n" + "\n".join(row(i) for i in its)


# ---- what the user handed over in the chat leaves the conversation ----------------------------------------------

_FORGET: list[tuple[str, str]] = []  # (a value said in the chat, the reference that stands for it now); in memory only


def forget_later(pairs: list[tuple[str, str]]) -> None:
    _FORGET.extend((v, ref) for v, ref in pairs if len(v) >= 4)


def forget(engine: "Engine", sid: str, done: bool = True) -> int:
    """Take the values out of the stored conversation, each replaced by its reference. With `done` (the turn is over, the
    tool call that carried them is stored too) the list is emptied. Returns how many messages changed."""
    if not _FORGET or not sid:
        return 0
    pairs = sorted(_FORGET, key=lambda p: -len(p[0]))

    def clean(o: Any) -> Any:
        if isinstance(o, str):
            for v, ref in pairs:
                o = o.replace(v, ref)
            return o
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        if isinstance(o, list):
            return [clean(v) for v in o]
        return o

    n = 0
    for m in engine.store.list_messages(sid):
        new = clean(m)
        if new != m:
            engine.store.save_message(sid, new)
            n += 1
    if done:
        _FORGET.clear()
    return n


class VaultTool:
    """Rafiq's own hand on its vault: what the user gives it in the chat goes in, and out of the conversation."""

    spec = ToolSpec(
        name="vault",
        description=(
            "Your vault: the user's accounts, passwords and keys, kept encrypted on this machine and used by reference so no model sees "
            "them. Actions:\n"
            "- `list`: what it holds (names and what they are for, never a value).\n"
            "- `save`: keep what the user just gave you in the chat. `label` (\"ChatGPT work account\"), `site` (\"chatgpt.com\"), `kind` "
            "(login / password / key / card / note), `user` (the e-mail or user name), `value` (the password or key), `otp` (the 2FA "
            "secret key or its otpauth:// link, when given). Give `name` to add to or change an item that exists (only the fields you "
            "pass change). The values are then taken out of this conversation; from then on write {{vault:name}}, "
            "{{vault:name.user}} and {{vault:name.code}}.\n"
            "- `remove`: delete item `name`, when the user asks."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "save", "remove"]},
                "name": {"type": "string", "description": "save: an existing item to change; remove: the item."},
                "label": {"type": "string", "description": "save: what it is, in a few words."},
                "site": {"type": "string", "description": "save: the site or service it belongs to (\"github.com\")."},
                "kind": {"type": "string", "enum": list(KINDS)},
                "user": {"type": "string", "description": "save: the e-mail or user name."},
                "value": {"type": "string", "description": "save: the password, key or secret itself."},
                "otp": {"type": "string", "description": "save: the 2FA secret key (base32) or otpauth:// link."},
                "ask": {"type": "boolean", "description": "save: true when the user wants to be asked before each use."},
            },
            "required": ["action"],
        },
    )

    def __init__(self, engine: "Engine"):
        self.engine = engine

    def _project(self, ctx: ToolContext) -> str | None:
        """The project an ordinary thread works in; None for Rafiq, whose vault is the whole of it."""
        try:
            if self.engine._afh(ctx.session_id).get("origin") == "agent":
                return None
            return self.engine.memory_project(ctx.session_id) or ctx.directory
        except Exception:
            return ctx.directory

    async def run(self, ctx: ToolContext, input: dict) -> ToolResult:
        action = str(input.get("action") or "list").strip().lower()
        project = self._project(ctx)
        try:
            if action == "save":
                name = slug(input.get("name"))
                old = next((i for i in _load() if i["name"] == name), None) if name else None
                if name and old is None and not (input.get("label") or "").strip():
                    input = {**input, "label": name}
                body = {k: input.get(k) for k in ("label", "site", "kind", "user", "value", "otp") if input.get(k)}
                if old is not None:
                    body = {"label": old.get("label"), "site": old.get("site"), "kind": old.get("kind"), **body, "was": name, "name": name,
                            "ask": bool(input.get("ask", old.get("ask", False)))}
                else:
                    body |= {"ask": bool(input.get("ask", False)), "by": "rafiq" if project is None else "afh", **({"project": project} if project else {}),
                             "kind": body.get("kind") or ("login" if body.get("user") else "key" if not body.get("otp") else "login")}
                    if name:
                        body["name"] = name
                before = {i["name"] for i in _load()}
                change({"action": "save", **body})
                saved = old["name"] if old is not None else next(iter({i["name"] for i in _load()} - before), slug(body.get("name") or body.get("label")))
                gave = [(str(input.get("value") or ""), "{{vault:" + saved + "}}"), (str(input.get("otp") or ""), "(the 2FA key, in the vault)")]
                if input.get("otp"):
                    gave.append((otp_secret(input.get("otp")), "(the 2FA key, in the vault)"))
                forget_later(gave)
                forget(self.engine, ctx.session_id, done=False)
                it = next(i for i in items() if i["name"] == saved)
                refs_ = ([f"{{{{vault:{saved}}}}}"] if it["hasValue"] else []) + ([f"{{{{vault:{saved}.user}}}}"] if it["hasUser"] else []) \
                    + ([f"{{{{vault:{saved}.code}}}} (the 2FA code of the moment)"] if it["hasOtp"] else [])
                held = ", ".join(x for x, on in (("the password or key", it["hasValue"]), ("the user name", it["hasUser"]), ("the 2FA key", it["hasOtp"])) if on)
                return ToolResult(f"Saved in the vault as \"{it['label']}\": it really holds {held} now, exactly as the user gave them. For safety "
                                  "the real values were just replaced by references in this conversation, the user's own message included: that is "
                                  "your doing, not something the user wrote, and nothing is missing. Do not ask for them again and do not repeat "
                                  "them. Use it by reference: " + ", ".join(refs_) + ".", metadata={"vault": saved})
            if action == "remove":
                name = slug(input.get("name"))
                it = next((i for i in _load() if i["name"] == name), None)
                if it is None:
                    return ToolResult(f"Nothing called {name} in the vault.", is_error=True)
                if project is not None and not _same_project(str(it.get("project") or ""), project):
                    return ToolResult(f"{name} is not one of this project's items: only the user removes it, from the lock under their message box.", is_error=True)
                change({"action": "remove", "name": name})
                return ToolResult(f"Removed {name} from the vault.")
            its = items() if project is None else [_public(i) for i in _load() if _same_project(str(i.get("project") or ""), project)]
            if not its:
                return ToolResult("The vault is empty." if project is None else "The vault holds nothing for this project yet. (The user's other "
                                  "items are theirs: use one only when they name it, and AFH asks them first.)")
            return ToolResult("In the vault:\n" + "\n".join(
                f"- {i['name']}: {i['label']} ({i['kind']}{', ' + i['site'] if i['site'] else ''})"
                + "; holds: " + ", ".join(x for x, on in (("password/key", i["hasValue"]), ("user", i["hasUser"]), ("2FA key", i["hasOtp"])) if on)
                + ("; asks the user each time" if i["ask"] else "") for i in its))
        except ValueError as exc:
            return ToolResult(str(exc), is_error=True)
