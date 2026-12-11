"""The agent's vault: accounts, keys, cards and whatever else is private that the user keeps for Rafiq.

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

REF = re.compile(r"\{\{\s*vault:([a-z0-9][a-z0-9_-]{0,39})(\.[a-z][a-z0-9_]{0,23})?\s*\}\}", re.I)
NAME = re.compile(r"[^a-z0-9_-]+")
PART = re.compile(r"[^a-z0-9]+")


# ---- what an item can be ------------------------------------------------------------------------------------
# Every kind is a list of parts. One table says it all, and every screen draws its form from it (it travels with the
# list), so a kind added here shows up on Windows, in the terminal and on the phone without touching them.
# A part: k (its name: {{vault:item.k}}; "value" is the item's main secret, written {{vault:item}}), label, type
# (text | secret | area | otp | card | exp | pick), secret (hidden everywhere and taken out of what tools return),
# opt (may be left empty), hint, half (sits beside the next one), digits, options (for a pick).

def _p(k: str, label: str, type_: str = "text", secret: bool = False, **more: Any) -> dict:
    return {"k": k, "label": label, "type": type_, "secret": secret, **more}


TYPES: dict[str, dict] = {
    "login": {"label": "Account", "icon": "user", "site": "Site or app", "about": "An e-mail, user name or ID with its password",
              "fields": [_p("user", "E-mail, user name or ID", hint="you@example.com"),
                         _p("value", "Password", "secret", True),
                         _p("otp", "Two-step key", "otp", True, opt=True, hint="Only if the account has one")]},
    "key": {"label": "API key or token", "icon": "key", "site": "Service", "about": "An API key, an access token, a client secret",
            "fields": [_p("value", "Key or token", "secret", True),
                       _p("id", "Key ID or client ID", opt=True, hint="Only if it comes in two parts")]},
    "card": {"label": "Card", "icon": "card", "site": "", "about": "Credit, debit, prepaid or virtual", "ask": True,
             "fields": [_p("value", "Card number", "card", True, hint="1234 5678 9012 3456", digits=True),
                        _p("holder", "Name on the card"),
                        _p("exp", "Expires", "exp", hint="MM/YY", half=True, digits=True),
                        _p("cvv", "Security code", "secret", True, hint="CVV", half=True, digits=True),
                        _p("type", "What it is", "pick", opt=True, options=["Credit", "Debit", "Prepaid", "Virtual"]),
                        _p("pin", "PIN", "secret", True, opt=True, half=True, digits=True),
                        _p("zip", "Billing postcode", opt=True, half=True)]},
    "server": {"label": "Server", "icon": "server", "site": "Host or address", "about": "SSH, a database, a control panel",
               "fields": [_p("user", "User name", hint="root", half=True),
                          _p("port", "Port", opt=True, hint="22", half=True, digits=True),
                          _p("value", "Password", "secret", True, opt=True),
                          _p("key", "Private key", "area", True, opt=True, hint="-----BEGIN OPENSSH PRIVATE KEY-----")]},
    "bank": {"label": "Bank account", "icon": "bank", "site": "Bank", "about": "An account number, IBAN and SWIFT", "ask": True,
             "fields": [_p("holder", "Account holder"),
                        _p("value", "Account number", "secret", True, digits=True),
                        _p("iban", "IBAN", opt=True),
                        _p("swift", "SWIFT or BIC", opt=True, half=True),
                        _p("branch", "Branch or routing number", opt=True, half=True)]},
    "identity": {"label": "ID document", "icon": "id", "site": "", "about": "A passport, a national ID, a licence", "ask": True,
                 "fields": [_p("holder", "Full name"),
                            _p("value", "Document number", "secret", True),
                            _p("exp", "Expires", opt=True, hint="2031-05-14", half=True),
                            _p("country", "Country", opt=True, half=True)]},
    "password": {"label": "Password or PIN", "icon": "lock", "site": "Where it is used", "about": "One secret on its own: a Wi-Fi password, a door code",
                 "fields": [_p("value", "Password or PIN", "secret", True)]},
    "note": {"label": "Secure note", "icon": "note", "site": "", "about": "Recovery codes, a private text",
             "fields": [_p("value", "The text", "area", True)]},
    "other": {"label": "Something else", "icon": "box", "site": "Where it is used", "about": "Name the parts yourself",
              "fields": [_p("value", "The secret", "secret", True, opt=True)]},
}
KINDS = tuple(TYPES)
# names a part cannot take: they already mean something after the dot
_TAKEN = {"code", "pass", "number", "month", "year", "year4", "last4", "name", "label", "site", "kind"}
_TOP = ("value", "user", "otp")  # kept beside the item since the first vault; every other part lives under "fields"
MAX_EXTRA = 12

# card numbers: who issued it, from its first digits (enough to name it on the card's face; nothing is looked up)
_BRANDS = (
    ("Meeza", re.compile(r"^(?:507803|507808|507809|507810)")),
    ("American Express", re.compile(r"^3[47]")),
    ("Diners Club", re.compile(r"^3(?:0[0-5]|[689])")),
    ("JCB", re.compile(r"^35(?:2[89]|[3-8])")),
    ("Mir", re.compile(r"^220[0-4]")),
    ("Mastercard", re.compile(r"^(?:5[1-5]|2(?:2[2-9][1-9]|2[3-9]|[3-6]|7[01]|720))")),
    ("Discover", re.compile(r"^(?:6011|65|64[4-9])")),
    ("UnionPay", re.compile(r"^62")),
    ("RuPay", re.compile(r"^(?:60|6521|6522|81|82|508)")),
    ("Verve", re.compile(r"^(?:5060|5061|5078|5079|6500)")),
    ("Maestro", re.compile(r"^(?:5018|5020|5038|5893|6304|6759|676[1-3])")),
    ("Visa", re.compile(r"^4")),
)


def card_brand(number: str) -> str:
    digits = re.sub(r"\D", "", str(number or ""))
    return next((name for name, rx in _BRANDS if rx.match(digits)), "") if digits else ""


def _luhn(digits: str) -> bool:
    total = 0
    for at, ch in enumerate(reversed(digits)):
        d = int(ch)
        if at % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def card_groups(digits: str) -> str:
    """A card number as it is printed: 4-6-5 for a fifteen-digit one, fours otherwise."""
    if len(digits) == 15:
        return " ".join((digits[:4], digits[4:10], digits[10:]))
    return " ".join(digits[i:i + 4] for i in range(0, len(digits), 4))


def _exp(text: str) -> str:
    """An expiry as MM/YY, however it was typed (08/27, 8/2027, 0827, 08-27). ValueError when it is not one."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    m = re.fullmatch(r"(\d{1,2})\s*[/\-. ]\s*(\d{2}|\d{4})", raw) or re.fullmatch(r"(\d{2})(\d{2})", raw)
    if not m or not 1 <= int(m.group(1)) <= 12:
        raise ValueError("That expiry date doesn't look right. Write it as on the card: month and year, like 08/27.")
    return f"{int(m.group(1)):02d}/{m.group(2)[-2:]}"


def types() -> list[dict]:
    """The kinds as a screen needs them, in the order they are offered."""
    return [{"k": k, **v} for k, v in TYPES.items()]


def _part(text: Any) -> str:
    return PART.sub("_", str(text or "").strip().lower()).strip("_")[:24]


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


# ---- one vault on every device of the account (engine/sync.py carries it, locked with the key only they hold) ----

_OWN = ("used", "uses")  # this computer's own: when an item was used here


def shared() -> dict[str, dict]:
    """Every item as the account's set keeps it: its parts read. An item with a part this computer can no longer
    read is left out, so a broken copy never replaces a good one somewhere else."""
    f = _fernet()
    out: dict[str, dict] = {}
    for i in _load():
        parts = _open(i, f)
        if set(parts) != set(_held(i)):
            continue
        e = {k: v for k, v in i.items() if k not in _TOP and k not in ("fields", "name", *_OWN)}
        e["parts"] = parts
        out[i["name"]] = e
    return out


def take(name: str, e: dict) -> None:
    """Puts an item of the account's set in this computer's vault, locked with this computer's own key."""
    name = slug(name)
    if not name or not isinstance(e, dict):
        return
    f = _fernet()
    all_ = _load()
    old = next((i for i in all_ if i["name"] == name), None)
    item: dict[str, Any] = {k: v for k, v in e.items() if k != "parts"}
    item["name"] = name
    fields: dict[str, str] = {}
    for k, v in (e.get("parts") or {}).items():
        if not v:
            continue
        enc = f.encrypt(str(v).encode()).decode()
        if k in _TOP:
            item[k] = enc
        else:
            fields[str(k)] = enc
    if fields:
        item["fields"] = fields
    for k in _OWN:
        if old and old.get(k) is not None:
            item[k] = old[k]
    _save([i for i in all_ if i is not old] + [item])


def drop(name: str) -> None:
    """An item the user removed on another device goes from this one too."""
    _save([i for i in _load() if i["name"] != name])


def _told(gone: str = "") -> None:
    """The vault changed here: the account's other devices get it."""
    try:
        from . import sync

        if gone:
            sync.vault_removed(gone)
        sync.poke()
    except Exception:  # noqa: BLE001 - keeping a secret never fails because of it
        pass


def _held(i: dict) -> list[str]:
    """The parts an item really holds, in the order its kind lists them, then the ones the user named."""
    have = [k for k in _TOP if i.get(k)] + [k for k, v in (i.get("fields") or {}).items() if v]
    order = [f["k"] for f in TYPES.get(i.get("kind") or "", {}).get("fields", [])]
    return [k for k in order if k in have] + [k for k in have if k not in order]


def _open(i: dict, f: Any = None) -> dict[str, str]:
    """Every part of an item, read. A part that cannot be read any more is left out."""
    f = f or _fernet()
    out: dict[str, str] = {}
    for k, enc in [(k, i.get(k)) for k in _TOP] + list((i.get("fields") or {}).items()):
        if not enc:
            continue
        try:
            out[k] = f.decrypt(enc.encode()).decode()
        except Exception:  # a key that changed
            continue
    return out


def _public(i: dict) -> dict:
    """An item as the page shows it: everything but the values. A card also says who issued it and its last four
    digits, as its own plastic does, so one card can be told from another."""
    kind = i.get("kind") or "password"
    held = _held(i)
    out = {"name": i["name"], "label": i.get("label") or i["name"], "kind": kind, "site": i.get("site") or "",
           "hasUser": bool(i.get("user")), "hasValue": bool(i.get("value")), "hasOtp": bool(i.get("otp")), "has": held, "ask": bool(i.get("ask", True)),
           "by": i.get("by") or "", "added": i.get("added"), "used": i.get("used"), "uses": i.get("uses") or 0,
           "project": os.path.basename(str(i.get("project") or "").rstrip("\\/"))}
    known = {f["k"] for f in TYPES.get(kind, {}).get("fields", [])}
    extra = [k for k in held if k not in known]
    if extra:
        out["extra"] = extra
    if kind == "card" and held:
        try:
            got = _open(i)
        except Exception:
            got = {}
        number = got.get("value") or ""
        out.update(brand=card_brand(number), last4=number[-4:] if len(number) >= 8 else "", type=got.get("type") or "")
    return out


def items() -> list[dict]:
    return [_public(i) for i in _load()]


def _clean_part(kind: str, k: str, v: str) -> str:
    """One part as it is kept: a card's number as digits, its expiry as MM/YY, and so on. ValueError when it cannot be."""
    v = v.strip() if k != "value" or kind == "card" else v
    if not v:
        return ""
    spec = next((f for f in TYPES.get(kind, {}).get("fields", []) if f["k"] == k), None)
    if kind == "card" and k == "value":
        digits = re.sub(r"[\s-]", "", v)
        if not digits.isdigit() or not 12 <= len(digits) <= 19:
            raise ValueError("That card number doesn't look right: it is the long number on the card, 12 to 19 digits.")
        return digits
    if spec and spec["type"] == "exp":
        return _exp(v)
    if kind == "card" and k == "cvv" and not re.fullmatch(r"\d{3,4}", v):
        raise ValueError("The security code is the 3 or 4 digits printed on the card.")
    if kind == "card" and k == "pin" and not re.fullmatch(r"\d{4,12}", v):
        raise ValueError("A card's PIN is digits only.")
    if spec and spec["type"] == "pick" and v not in spec.get("options", []):
        return next((o for o in spec.get("options", []) if o.lower() == v.lower()), "")
    if kind == "bank" and k == "iban":
        return re.sub(r"\s+", "", v).upper()
    return v


def change(body: dict) -> dict:
    """The Vault page: {action: list | save | remove, ...}. Values go in and never come back out.

    save: `value`, `user` and `otp` as ever, and `fields` for every other part by its name ({"exp": "08/27", "cvv":
    "123"}, or a part the user named themselves). `clear`: the names of parts to empty."""
    action = str(body.get("action") or "list")
    all_ = _load()
    if action == "save":
        name = slug(body.get("name") or body.get("label"))
        if not name:
            raise ValueError("Give it a name")
        old = next((i for i in all_ if i["name"] == (slug(body.get("was")) or name)), None)
        if old is None and any(i["name"] == name for i in all_):
            raise ValueError(f"There is already one called {name}")
        kind = body.get("kind") if body.get("kind") in KINDS else (old or {}).get("kind", "password")
        given: dict[str, str] = {k: str(body.get(k) or "") for k in _TOP}
        more = body.get("fields") if isinstance(body.get("fields"), dict) else {}
        for k, v in more.items():
            k = _part(k)
            if not k or v is None:
                continue
            if k in _TAKEN:
                raise ValueError(f"A part cannot be called “{k}”: that name already means something. Pick another.")
            given[k] = str(v)
        otp = otp_secret(given.pop("otp"))
        given = {k: _clean_part(kind, k, v) for k, v in given.items()}
        if any(len(v) > 8000 for v in given.values()) or len(given.get("user", "")) > 400:
            raise ValueError("That is too long for the vault")
        if old is None and not otp and not any(v for k, v in given.items() if k != "user"):
            raise ValueError("A card needs its number" if kind == "card" else "The secret itself is empty")
        clear = {_part(k) for k in (body.get("clear") or []) if isinstance(k, str)}
        clear |= {"user"} if body.get("clearUser") else set()
        clear |= {"otp"} if body.get("clearOtp") else set()
        f = _fernet()
        item = dict(old or {"added": int(time.time() * 1000), "uses": 0, **({"by": str(body["by"])[:40]} if body.get("by") else {})})
        if body.get("project"):
            item["project"] = str(body["project"])
        item.update(name=name, label=" ".join(str(body.get("label") or name).split())[:60], site=str(body.get("site") or "").strip()[:200], kind=kind,
                    ask=bool(body.get("ask", item.get("ask", bool(TYPES.get(kind, {}).get("ask", True))))))
        parts = dict(item.get("fields") or {})
        for k in clear:
            if k in _TOP:
                item[k] = ""
            else:
                parts.pop(k, None)
        for k, v in given.items():
            if not v:
                continue
            if k in _TOP:
                item[k] = f.encrypt(v.encode()).decode()
            else:
                parts[k] = f.encrypt(v.encode()).decode()
        if otp:
            item["otp"] = f.encrypt(otp.encode()).decode()
        known = {p["k"] for p in TYPES.get(kind, {}).get("fields", [])}
        if len([k for k in parts if k not in known]) > MAX_EXTRA:
            raise ValueError(f"An item holds at most {MAX_EXTRA} parts of your own")
        if parts:
            item["fields"] = parts
        else:
            item.pop("fields", None)
        all_ = [i for i in all_ if i is not old] + [item]
        _save(all_)
        _told(old["name"] if old and old["name"] != item["name"] else "")
    elif action == "remove":
        name = slug(body.get("name"))
        _save([i for i in all_ if i["name"] != name])
        _told(name)
    return {"items": items(), "types": types()}


def _values(names: set[str]) -> dict[str, tuple]:
    """name → (secret, user name, the 2FA code of the moment, every other part by its name, what to hide) for the items
    asked for. The last is the list of (text, reference) a tool's output must not show: each secret part as it may
    come back (a card's number also in the groups it is printed in)."""
    out = {}
    want = [i for i in _load() if i["name"] in names]
    if not want:
        return out
    f = _fernet()
    for i in want:
        got = _open(i, f)
        if not got and _held(i):  # a key that changed: the item cannot be read any more
            continue
        n, kind = i["name"], i.get("kind") or "password"
        value, key = got.get("value", ""), got.get("otp", "")
        more = {k: v for k, v in got.items() if k not in _TOP}
        secret = {p["k"] for p in TYPES.get(kind, {}).get("fields", []) if p.get("secret")}
        known = {p["k"] for p in TYPES.get(kind, {}).get("fields", [])}
        hide = [(v, "{{vault:" + n + "." + k + "}}") for k, v in more.items() if k in secret or k not in known]
        if kind == "card" and value:
            hide += [(card_groups(value), "{{vault:" + n + "}}"), (card_groups(value).replace(" ", "-"), "{{vault:" + n + "}}")]
            more.update(number=value, last4=value[-4:])
            m = re.fullmatch(r"(\d{2})/(\d{2})", more.get("exp", ""))
            if m:
                more.update(month=m.group(1), year=m.group(2), year4="20" + m.group(2))
        try:
            code = otp_code(key) if key else ""
        except Exception:
            code = ""
        out[n] = (value, got.get("user", ""), code, more, hide)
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
    known kind of key, a password inside an address, a value right after "password:", "token =", "api key is", or the
    long number of a payment card."""
    spans: list[tuple[int, int, str]] = []
    for rx, what in _KNOWN:
        spans += [(m.start(), m.end(), what) for m in rx.finditer(text)]
    spans += [(m.start(1), m.end(1), "password") for m in _IN_URL.finditer(text)]
    spans += _cards(text)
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


# a card typed in a message: the long number (15 or 16 digits of a known issuer that pass the card check), and beside it
# its expiry and security code when the message gives them
_CARD = re.compile(r"(?<![\w/=.+-])(?:\d[ -]?){14,15}\d(?![\w-])")
_CVV = re.compile(r"(?i)\b(?:cvv2?|cvc2?|csc|cid|security code)\b\s*(?:is|=|:|-)?\s*(\d{3,4})(?!\d)")
_EXPIRY = re.compile(r"(?<![\d/])(0?[1-9]|1[0-2])\s?/\s?(\d{2}|20\d{2})(?![\d/])")


def _cards(text: str) -> list[tuple[int, int, str]]:
    out = []
    for m in _CARD.finditer(text):
        digits = re.sub(r"[ -]", "", m.group(0))
        if len(digits) in (15, 16) and card_brand(digits) and _luhn(digits):
            out.append((m.start(), m.end(), "card"))
    return out


def keep(text: str, project: str = "", by: str = "afh", logins: bool = False) -> tuple[str, list[str]]:
    """Move every secret written in `text` into the vault and return the text with each one replaced by its
    reference, plus the items' names. The same value is never saved twice: its item is found again.

    `logins`: a message that gives one password and one e-mail address is an account: the address is kept with it,
    as its user name ({{vault:name.user}}). A card's number takes its expiry and security code with it when the same
    message gives them."""
    hits = found(text)
    if not hits:
        return text, []
    names: list[str] = []
    folder = os.path.basename(str(project).rstrip("\\/"))
    mails = sorted(set(_EMAIL.findall(text))) if logins else []
    user = mails[0] if len(mails) == 1 and [w for _, w in hits].count("password") == 1 else ""
    cards: list[str] = []
    for value, what in hits:
        card = what == "card"
        secret = re.sub(r"\D", "", value) if card else value
        all_ = _load()
        mine = [i for i in all_ if _same_project(str(i.get("project") or ""), project)] if project else []
        held = _values({i["name"] for i in mine})
        name = next((n for n, v in held.items() if v[0] == secret), "")
        if not name:
            account = bool(user) and what == "password"
            word = "account" if account else what
            base = slug(f"{folder}-{word}" if folder else word) or "secret"
            taken = {i["name"] for i in all_}
            name = next(n for n in (base if k == 1 else f"{base[:36]}-{k}" for k in range(1, 500)) if n not in taken)
            label = user if account else (f"{word} ({folder})" if folder else word) + (f" {name.rsplit('-', 1)[-1]}" if name != base else "")
            if card:
                label = f"{card_brand(secret) or 'Card'} ending {secret[-4:]}"
            change({"action": "save", "name": name, "label": label,
                    "kind": "card" if card else "login" if account else "password" if what == "password" else "key", "value": secret, "ask": card, "by": by,
                    **({"user": user} if account else {}), **({"project": project} if project else {})})
        text = text.replace(value, "{{vault:" + name + "}}")
        names.append(name)
        if card:
            cards.append(name)
    if len(set(cards)) == 1:  # one card in the message: the expiry and the code written beside it are its own
        name, parts = cards[0], {}
        for k, rx in (("cvv", _CVV), ("exp", _EXPIRY)):
            m = rx.search(text)
            if not m:
                continue
            a, b = (m.start(1), m.end(1)) if k == "cvv" else (m.start(), m.end())
            parts[k] = text[a:b]
            text = text[:a] + "{{vault:" + name + "." + k + "}}" + text[b:]
        if parts:
            try:
                add_parts(name, parts)
            except ValueError:  # an expiry that is not one: the item keeps its number, the text keeps what was written
                pass
    return text, names


def add_parts(name: str, parts: dict[str, str]) -> None:
    """More parts for an item that exists; everything else about it stays."""
    it = next((i for i in _load() if i["name"] == name), None)
    if it is None:
        raise ValueError(f"Nothing called {name} in the vault")
    change({"action": "save", "was": name, "name": name, "label": it.get("label"), "site": it.get("site"), "kind": it.get("kind"),
            "ask": bool(it.get("ask", True)), "fields": parts})


PARTS_RULE = (
    "An item can hold more parts, each written by its own name after a dot: a card is {{vault:name}} (its number), "
    "{{vault:name.exp}} (MM/YY; .month, .year and .year4 are its pieces), {{vault:name.cvv}} and {{vault:name.holder}}; a key may "
    "have {{vault:name.id}}; a server {{vault:name.key}} (its private key) and {{vault:name.port}}; a bank account .iban and .swift; "
    "and any part the user named themselves. The list of what an item holds names every part it has: use only those. A card, a bank "
    "account or an ID document is for the one payment or form the user asked for, on the site they named: never anywhere else, and "
    "never just to check that it works."
)

THREAD_RULES = (
    "- **Vault** (`vault` tool): where passwords, API keys, tokens, logins and cards live. It is encrypted on this computer and "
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
    "itself needs it there, such as a git-ignored .env.\n"
    "  " + PARTS_RULE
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
        f"- {i['label']} ({_about(i)}): " + ", ".join(refs_of(i)) for i in mine)


def _part_of(v: tuple, part: str) -> str | None:
    """One part of an item's values by the name after the dot ("" is the item's main secret). None: it has no such part."""
    if part in ("", "pass", "value"):
        return v[0]
    if part == "user":
        return v[1]
    if part == "code":
        return v[2] if len(v) > 2 else ""
    more = v[3] if len(v) > 3 else {}
    return more.get(part)


def lacking(obj: Any, values: dict[str, tuple]) -> list[str]:
    """The references in a tool's input that name a part its item does not hold ("card.cvv" when no code was saved),
    so the tool is stopped with a plain word instead of typing an empty value or the reference itself."""
    out: list[str] = []

    def walk(o: Any) -> None:
        if isinstance(o, str):
            for m in REF.finditer(o):
                v = values.get(m.group(1).lower())
                part = (m.group(2) or "").lower().lstrip(".")
                key = f"{m.group(1).lower()}.{part}" if part else m.group(1).lower()
                if v is not None and not _part_of(v, part) and key not in out:
                    out.append(key)
        elif isinstance(o, dict):
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(obj)
    return out


def fill(obj: Any, values: dict[str, tuple]) -> Any:
    if isinstance(obj, str):
        def put(m: re.Match) -> str:
            v = values.get(m.group(1).lower())
            if v is None:
                return m.group(0)
            got = _part_of(v, (m.group(2) or "").lower().lstrip("."))
            return m.group(0) if got is None else got

        return REF.sub(put, obj)
    if isinstance(obj, dict):
        return {k: fill(v, values) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, values) for v in obj]
    return obj


def _swap(text: str, value: str, ref: str) -> str:
    """`value` taken out of a text, its reference in its place. A short run of digits (a card's security code, a PIN)
    only where it stands alone, so the 123 inside another number is left as it is."""
    if value.isdigit() and len(value) < 8:
        return re.sub(r"(?<![\d.])" + re.escape(value) + r"(?![\d.])", lambda _m: ref, text)
    return text.replace(value, ref)


def scrub(obj: Any, values: dict[str, tuple]) -> Any:
    """Every value taken back out of what a tool returned (or shows while it runs), as its {{vault:...}} name."""
    # the secret itself, the code of the moment and every other secret part. A user name is a name, not a secret: the
    # user writes it in the open and reads it in the answer, and a model that set it itself is thrown by seeing a
    # reference come back. The same goes for the name on a card and its expiry.
    pairs = [(v[0], "{{vault:" + n + "}}") for n, v in values.items() if len(v[0]) >= 4]
    pairs += [(v[2], "{{vault:" + n + ".code}}") for n, v in values.items() if len(v) > 2 and len(v[2]) >= 6]
    for v in values.values():
        pairs += [(text, ref) for text, ref in (v[4] if len(v) > 4 else []) if len(text) >= 3]
    pairs.sort(key=lambda p: -len(p[0]))
    if not pairs:
        return obj

    def clean(t: str) -> str:
        for v, ref in pairs:
            t = _swap(t, v, ref)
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
    "\n- Your vault keeps the user's accounts, passwords, keys and cards for you: encrypted on this machine, and by reference no model ever "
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
    "user each time, and any item asks when the page open is not its own site. " + PARTS_RULE
)


_SHOWN = re.compile(r"`?\{\{\s*vault:([a-z0-9][a-z0-9_-]{0,39})(\.[a-z][a-z0-9_]{0,23})?\s*\}\}`?", re.I)
_SHOWN_PART = {"user": "user name", "code": "2FA code", "exp": "expiry", "cvv": "security code", "holder": "name", "pin": "PIN", "pass": "", "value": "", "number": ""}


def shown(text: str) -> str:
    """A message as its reader sees it: a vault reference reads as a lock and the item's name, not as code."""
    if "{{" not in text:
        return text
    labels = {i["name"]: i["label"] for i in _load()}

    def one(m: "re.Match") -> str:
        word = (m.group(2) or "").lower().lstrip(".")
        word = _SHOWN_PART.get(word, word.replace("_", " "))
        part = f" ({word})" if word else ""
        return "\U0001F512 " + labels.get(m.group(1).lower(), m.group(1)) + part

    return _SHOWN.sub(one, text).replace("(the 2FA key, in the vault)", "\U0001F512 2FA key")


def prompt_lines() -> str:
    """What the agent is told about its vault: how it works, the names and what they are for, never a value."""
    its = items()
    if not its:
        return RULES + " It is empty for now."

    def row(i: dict) -> str:
        return f"  - {i['label']} ({_about(i)}): " + ", ".join(refs_of(i))

    return RULES + " What it holds:\n" + "\n".join(row(i) for i in its)


# ---- what the user handed over in the chat leaves the conversation ----------------------------------------------

_FORGET: list[tuple[str, str]] = []  # (a value said in the chat, the reference that stands for it now); in memory only


def forget_later(pairs: list[tuple[str, str]]) -> None:
    _FORGET.extend((v, ref) for v, ref in pairs if len(v) >= 4 or (len(v) == 3 and v.isdigit()))


def forget(engine: "Engine", sid: str, done: bool = True) -> int:
    """Take the values out of the stored conversation, each replaced by its reference. With `done` (the turn is over, the
    tool call that carried them is stored too) the list is emptied. Returns how many messages changed."""
    if not _FORGET or not sid:
        return 0
    pairs = sorted(_FORGET, key=lambda p: -len(p[0]))

    def clean(o: Any) -> Any:
        if isinstance(o, str):
            for v, ref in pairs:
                o = _swap(o, v, ref)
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


def refs_of(i: dict) -> list[str]:
    """Every reference a (public) item answers to, the main one first."""
    n = i["name"]
    out = []
    for k in i.get("has") or []:
        out.append("{{vault:" + n + "}}" if k == "value" else "{{vault:" + n + ".code}}" if k == "otp" else "{{vault:" + n + "." + k + "}}")
    if i.get("kind") == "card" and "exp" in (i.get("has") or []):
        out.append("(.month .year .year4)")
    return out


def _holds(i: dict) -> str:
    """What a (public) item holds, in words."""
    kind = i.get("kind") or "password"
    names = {f["k"]: f["label"].lower() for f in TYPES.get(kind, {}).get("fields", [])}
    return ", ".join("the 2FA key" if k == "otp" else names.get(k, k) for k in i.get("has") or [])


def _about(i: dict) -> str:
    kind = TYPES.get(i.get("kind") or "", {}).get("label", i.get("kind") or "").lower()
    card = f" {i['brand']} ending {i['last4']}" if i.get("brand") and i.get("last4") else ""
    return f"{kind}{card}{', ' + i['site'] if i.get('site') else ''}"


class VaultTool:
    """Rafiq's own hand on its vault: what the user gives it in the chat goes in, and out of the conversation."""

    spec = ToolSpec(
        name="vault",
        description=(
            "Your vault: the user's accounts, passwords, keys, cards and other private details, kept encrypted on this machine and used "
            "by reference so no model sees them. Actions:\n"
            "- `list`: what it holds (names, what they are for and which parts each has, never a value).\n"
            "- `save`: keep what the user just gave you in the chat. `label` (\"ChatGPT work account\"), `site` (\"chatgpt.com\"), `kind` "
            "(login: an account · key: an API key or token · card · server · bank · identity: an ID document · password · note · "
            "other), `user` (the e-mail, user name or ID), `value` (the main secret: the password, the key, a card's number, an "
            "account or document number), `otp` (the 2FA secret key or its otpauth:// link, when given), and `fields` for every other "
            "part by its name: a card's `exp` (MM/YY), `cvv`, `holder`, `type` (Credit / Debit / Prepaid / Virtual), `pin`, `zip`; a "
            "key's `id`; a server's `key` (private key) and `port`; a bank account's `holder`, `iban`, `swift`, `branch`; an ID's "
            "`holder`, `exp`, `country`; or any name of your own for something else the user gave. Give `name` to add to or change an "
            "item that exists (only the parts you pass change). The values are then taken out of this conversation; from then on write "
            "{{vault:name}} for the main secret and {{vault:name.part}} for a part ({{vault:name.user}}, {{vault:name.code}} for the "
            "2FA code of the moment, {{vault:name.cvv}}, …).\n"
            "- `remove`: delete item `name`, when the user asks."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "save", "remove"]},
                "name": {"type": "string", "description": "save: an existing item to change; remove: the item."},
                "label": {"type": "string", "description": "save: what it is, in a few words."},
                "site": {"type": "string", "description": "save: the site or service it belongs to (\"github.com\"), a server's host."},
                "kind": {"type": "string", "enum": list(KINDS)},
                "user": {"type": "string", "description": "save: the e-mail, user name or ID."},
                "value": {"type": "string", "description": "save: the main secret itself: the password, the key, the card number."},
                "otp": {"type": "string", "description": "save: the 2FA secret key (base32) or otpauth:// link."},
                "fields": {"type": "object", "description": "save: the other parts by name, e.g. {\"exp\": \"08/27\", \"cvv\": \"123\", \"holder\": \"A NAME\"}.",
                           "additionalProperties": {"type": "string"}},
                "ask": {"type": "boolean", "description": "save: true when the user wants to be asked before each use (a card asks unless they say otherwise)."},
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
                more = {str(k): str(v) for k, v in (input.get("fields") if isinstance(input.get("fields"), dict) else {}).items() if v not in (None, "")}
                body = {k: input.get(k) for k in ("label", "site", "kind", "user", "value", "otp") if input.get(k)}
                if more:
                    body["fields"] = more
                if old is not None:
                    body = {"label": old.get("label"), "site": old.get("site"), "kind": old.get("kind"), **body, "was": name, "name": name,
                            "ask": bool(input.get("ask", old.get("ask", False)))}
                else:
                    kind = body.get("kind") or ("card" if {"cvv", "exp"} & set(more) else "login" if body.get("user") or body.get("otp") else "key")
                    body |= {"ask": bool(input.get("ask", bool(TYPES.get(kind, {}).get("ask", False)))), "by": "rafiq" if project is None else "afh",
                             **({"project": project} if project else {}), "kind": kind}
                    if name:
                        body["name"] = name
                before = {i["name"] for i in _load()}
                change({"action": "save", **body})
                saved = old["name"] if old is not None else next(iter({i["name"] for i in _load()} - before), slug(body.get("name") or body.get("label")))
                value = str(input.get("value") or "")
                gave = [(value, "{{vault:" + saved + "}}"), (re.sub(r"[\s-]", "", value), "{{vault:" + saved + "}}"), (str(input.get("otp") or ""), "(the 2FA key, in the vault)")]
                if input.get("otp"):
                    gave.append((otp_secret(input.get("otp")), "(the 2FA key, in the vault)"))
                kind = next((i.get("kind") for i in _load() if i["name"] == saved), "")
                hidden = {p["k"] for p in TYPES.get(kind, {}).get("fields", []) if p.get("secret")}
                known = {p["k"] for p in TYPES.get(kind, {}).get("fields", [])}
                gave += [(v, "{{vault:" + saved + "." + _part(k) + "}}") for k, v in more.items() if _part(k) in hidden or _part(k) not in known]
                forget_later(gave)
                forget(self.engine, ctx.session_id, done=False)
                it = next(i for i in items() if i["name"] == saved)
                return ToolResult(f"Saved in the vault as \"{it['label']}\": it really holds {_holds(it)} now, exactly as the user gave them. For safety "
                                  "the real values were just replaced by references in this conversation, the user's own message included: that is "
                                  "your doing, not something the user wrote, and nothing is missing. Do not ask for them again and do not repeat "
                                  "them. Use it by reference: " + ", ".join(refs_of(it)) + ".", metadata={"vault": saved})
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
                f"- {i['name']}: {i['label']} ({_about(i)})"
                + "; holds: " + _holds(i) + "; write: " + " ".join(refs_of(i))
                + ("; asks the user each time" if i["ask"] else "") for i in its))
        except ValueError as exc:
            return ToolResult(str(exc), is_error=True)
