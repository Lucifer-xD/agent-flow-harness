"""One set: what the user set up once is the same on every device of the AFH account.

First it was the providers, their models and the model choices (1.70). Since 1.74 it is also who the user is and how
AFH speaks to them (About you, custom instructions), the language, the look, the voice, goal and budget choices, and
the vault. There is nothing to press: signing in to the account is the whole of it.

Nothing is shared by hand. Every device signed in to the account keeps one document with the others (relay/sync.py
stores it): each provider as providers.json has it, with its accounts, models, hidden models, effort levels and
whether it is on, and the choices that are about models (the default model, how accounts take turns, the delegates).
Add, remove, switch off, sign in, pick: the change is on the other devices in seconds.

The document is locked with a key that only the user's devices hold (AES-256-GCM). The first device makes it; a
device that joins publishes a public key (X25519) and the next device that has the key leaves it for the newcomer,
locked to that public key. The AFH server stores ciphertext and never the key.

How two devices agree. Each provider (and each choice) carries the time it last changed. A device remembers, for
each, the time and the fingerprint it last saw. What changed here since then goes up; what changed there comes down;
when both changed, the later one stays. A provider removed here is marked gone and goes from the others too. The
first time a device meets a provider that both sides already have, nothing is lost: the accounts of both are joined.

Kept to the device, on purpose: the ChatGPT plan sign-in (its tokens are one per machine), providers at an address
only this computer can reach (Ollama, LM Studio), and which account is in use right now.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import json
import logging
import os
import platform
import secrets
import threading
import time
import zlib
from typing import Any

import httpx

from .. import __version__, net, store
from . import config as provcfg

log = logging.getLogger("afh.sync")

DEVICE_ONLY = ("chatgpt-plan",)  # one sign-in per machine: a copied refresh token would end both
# The Claude subscription travels (1.77.4): it holds no sign-in, only "use the Claude Code on this computer". Each device
# runs its own Claude Code, signed in there, and lists the models that one offers; one without it lists none.
OWN_LIST = ("claude-code", "antigravity-app")  # kinds whose model list is each device's own: never sent, never taken from the set


def _own_list(p: dict) -> bool:
    return p.get("kind") in OWN_LIST or p.get("catalog") in OWN_LIST
CHOICES = ("defaultModel", "accounts", "delegation")  # the settings that are about models
MODEL_PICKS = ("defaultModel", "rafiqModel")  # one model each: AFH's for new threads, and the one Rafiq thinks with
# 1.74, what a person sets once and expects everywhere: settings of their own (not of one machine)
OWN = ("personalization", "voice", "goals", "budget")
LOOK = ("theme", "interface", "darkPreset", "lightPreset", "accent", "accentOverride", "font", "fontSize", "density", "bubbles")  # of settings.ui
ALL_CHOICES = CHOICES + ("rafiqModel",) + OWN + ("language", "look")
WATCHED = CHOICES + OWN + ("ui",)  # a change of one of these settings looks at once (store._sync_soon)
WRAP_INFO = b"afh-sync-wrap-1"
EVERY = 20  # seconds between looks when nothing nudges (the AFH server nudges a computer the moment another device writes)
state: dict[str, Any] = {"status": "off", "error": "", "last": 0.0, "devices": [], "rev": 0, "applied": 0, "sent": 0, "took": []}
_lock = threading.RLock()
_applying = threading.local()
_timer: dict[str, Any] = {"handle": None, "task": None, "again": False}


def _path():
    return store.AFH_DIR / "sync.json"


def _load() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    store.AFH_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(_path())


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def now_ms() -> int:
    return int(time.time() * 1000)


# ---- the lock ------------------------------------------------------------------------------------


def key_id(key: bytes) -> str:
    return hashlib.sha256(b"afh-sync-key-1" + key).hexdigest()[:32]


def seal(key: bytes, doc: dict) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = secrets.token_bytes(12)
    raw = zlib.compress(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)
    return _b64(nonce + AESGCM(key).encrypt(nonce, raw, None))


def unseal(key: bytes, blob: str) -> dict:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    raw = _unb64(blob)
    doc = json.loads(zlib.decompress(AESGCM(key).decrypt(raw[:12], raw[12:], None)).decode("utf-8"))
    if not isinstance(doc, dict):
        raise ValueError("not a set")
    doc.setdefault("providers", {})
    doc.setdefault("choices", {})
    return doc


def _pair() -> tuple[str, str]:
    from .share import _pair as pair

    private, public = pair()
    return _b64(private), _b64(public)


def _wrap_key(private: str, theirs: str) -> bytes:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

    shared = X25519PrivateKey.from_private_bytes(_unb64(private)).exchange(X25519PublicKey.from_public_bytes(_unb64(theirs)))
    return hashlib.sha256(shared + WRAP_INFO).digest()


def wrap(private: str, theirs: str, key: bytes) -> str:
    """The set's key, locked so that only the holder of ``theirs``' private half opens it."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = secrets.token_bytes(12)
    return _b64(nonce + AESGCM(_wrap_key(private, theirs)).encrypt(nonce, key, None))


def unwrap(private: str, sender: str, box: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    raw = _unb64(box)
    return AESGCM(_wrap_key(private, sender)).decrypt(raw[:12], raw[12:], None)


# ---- what this computer has ----------------------------------------------------------------------


def _syncs(pid: str, p: dict) -> bool:
    from .share import _local_host

    if pid in DEVICE_ONLY or (p.get("auth") or {}).get("type") in DEVICE_ONLY or p.get("catalog") in DEVICE_ONLY:
        return False
    return not _local_host(str(p.get("base_url") or ""))


def shared_entry(p: dict) -> dict:
    """A provider as the set keeps it: all of it but what is this computer's (the account in use and its copy)."""
    e = {k: copy.deepcopy(v) for k, v in p.items() if k not in ("api_key", "auth", "active") and not (k == "fetched" and _own_list(p))}
    e["enabled"] = p.get("enabled", True) is not False
    e["accounts"] = [{k: v for k, v in a.items() if k in ("id", "enabled", "label", "api_key", "auth")} for a in (p.get("accounts") or []) if isinstance(a, dict)]
    return e


def fingerprint(e: dict) -> str:
    """The same for two entries that are the same provider in the same state, whatever order a fetch listed its models in."""
    c = copy.deepcopy(e)
    for k in ("fetched", "hidden"):
        if isinstance(c.get(k), list):
            c[k] = sorted(c[k], key=lambda m: str(m.get("id") if isinstance(m, dict) else m))
    for k in ("models", "fetched", "hidden", "headers", "extra", "overrides", "params"):  # empty and absent are the same
        if not c.get(k):
            c.pop(k, None)
    for a in c.get("accounts") or []:
        if a.get("enabled", True) is not False:
            a.pop("enabled", None)
    return hashlib.sha256(json.dumps(c, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()[:24]


class Unreadable(RuntimeError):
    """providers.json is there but can't be read: nothing is synced, so its providers are never taken for removed."""


def _local() -> dict[str, dict]:
    if provcfg.PATH.exists():
        try:
            if not isinstance(json.loads(provcfg.PATH.read_text(encoding="utf-8")).get("providers", {}), dict):
                raise ValueError
        except (OSError, ValueError, AttributeError):
            raise Unreadable("The providers file on this computer can't be read") from None
    return {pid: shared_entry(p) for pid, p in provcfg.load()["providers"].items() if isinstance(p, dict) and _syncs(pid, p)}


def _join(theirs: dict, mine: dict) -> dict:
    """First meeting of a provider both sides have: theirs, and every account of mine that it lacks."""
    out = copy.deepcopy(theirs)
    out.setdefault("accounts", [])
    for a in mine.get("accounts") or []:
        if not any(provcfg._same(a, b) or a.get("id") == b.get("id") for b in out["accounts"]):
            out["accounts"].append(copy.deepcopy(a))
    return out


def _put_here(pid: str, e: dict) -> str:
    """Puts a provider of the set on this computer. Returns the fingerprint of what is here now (the file may
    tidy an entry another kind of device wrote, and that is no change of the user's)."""
    cur = provcfg.entry(pid) or {}
    p = copy.deepcopy(e)
    if cur.get("active"):
        p["active"] = cur["active"]  # which account is in use stays this computer's (replace_entry mends one that left)
    if _own_list(p):
        p.pop("fetched", None)
        if cur.get("fetched"):
            p["fetched"] = cur["fetched"]  # what this computer's own Claude Code lists
    provcfg.replace_entry(pid, p)
    now = provcfg.entry(pid)
    return fingerprint(shared_entry(now)) if isinstance(now, dict) else fingerprint(e)


def _choice(k: str, settings: dict) -> Any:
    if k == "rafiqModel":
        from . import peers

        return peers.profile().get("model")
    if k == "language":
        lang = (settings.get("ui") or {}).get("language")
        return lang if lang in ("en", "ar") else None
    if k == "look":
        ui = settings.get("ui") or {}
        return {x: ui[x] for x in LOOK if x in ui}
    return settings.get(k)


def _choose(k: str, v: Any) -> None:
    if k == "rafiqModel":
        from . import peers

        if v:
            peers.set_profile(model=v)
        return
    if k == "language":
        if v in ("en", "ar"):  # a phone that follows its system says nothing
            store.save_settings({"ui": {"language": v}})
        return
    if k == "look":
        if isinstance(v, dict):
            store.save_settings({"ui": {x: v[x] for x in LOOK if x in v}})
        return
    if k in OWN and not isinstance(v, dict):
        return
    store.replace_setting(k, v)
    if k == "personalization":
        store.write_personalization(store.load_settings()["personalization"])


def _untouched(k: str, v: Any) -> bool:
    """A setting of the user's own that is still as AFH came. A device says nothing about one until the user sets it,
    so a computer that was just installed never replaces what the user wrote somewhere else with an empty form."""
    if k not in OWN and k not in ("language", "look"):
        return False
    return v is None or v == _choice(k, store.default_settings())


def _has_model(k: str, v: Any, shared: bool = False) -> bool:
    """A model pick is taken only where its provider is, and travels only when its provider is part of the set."""
    if k not in MODEL_PICKS or not isinstance(v, dict) or not v.get("providerID"):
        return True
    p = provcfg.entry(str(v["providerID"]))
    return p is not None and (not shared or _syncs(str(v["providerID"]), p))


def merge(doc: dict, seen: dict, name: str) -> tuple[bool, list[str], bool]:
    """Bring this computer and the set to one state. Returns (the set changed, what changed here, choices changed here)."""
    changed, here = False, []
    local = _local()
    theirs = doc["providers"]
    stamp = now_ms()

    def up(pid: str, e: dict | None) -> int:
        nonlocal changed
        rev = max(stamp, int((theirs.get(pid) or {}).get("rev") or 0) + 1)
        theirs[pid] = {"rev": rev, "by": name, **({"entry": e} if e is not None else {"gone": True})}
        changed = True
        return rev

    gone_here = set(seen.get("#removed") or [])
    for pid, mine in local.items():
        gone_here.discard(pid)  # it is here (again)
        fp = fingerprint(mine)
        was, d = seen.get(pid), theirs.get(pid)
        if was and was.get("here") and was.get("fp") == fp:  # nothing changed here since the last look
            if d and int(d.get("rev") or 0) > int(was.get("rev") or 0):
                if d.get("gone"):
                    provcfg.remove(pid)
                    seen[pid] = {"rev": d["rev"], "fp": "", "here": False}
                else:
                    seen[pid] = {"rev": d["rev"], "fp": _put_here(pid, d["entry"]), "here": True}
                here.append(pid)
            elif not d:  # the set lost it (a new key, a set that started over): it goes up again
                seen[pid] = {"rev": up(pid, mine), "fp": fp, "here": True}
            continue
        if d and not d.get("gone") and fingerprint(d["entry"]) == fp:
            seen[pid] = {"rev": d["rev"], "fp": fp, "here": True}
            continue
        if not was and d and not d.get("gone"):  # both had it before they met: nothing of either is lost
            joined = _join(d["entry"], mine)
            rev = d["rev"] if fingerprint(joined) == fingerprint(d["entry"]) else up(pid, joined)
            seen[pid] = {"rev": rev, "fp": _put_here(pid, joined), "here": True}
            here.append(pid)
            continue
        seen[pid] = {"rev": up(pid, mine), "fp": fp, "here": True}  # it changed here (or is new here): the later one stays
    for pid, d in list(theirs.items()):
        if pid in local:
            continue
        was = seen.get(pid)
        if pid in gone_here and not d.get("gone"):  # removed on this computer, by the user: it goes from every device
            gone_here.discard(pid)
            seen[pid] = {"rev": up(pid, None), "fp": "", "here": False}
            continue
        gone_here.discard(pid)
        if d.get("gone"):
            seen[pid] = {"rev": d["rev"], "fp": "", "here": False}
        elif not was or was.get("here") or int(d.get("rev") or 0) > int(was.get("rev") or 0):
            # new to this computer, changed there, or lost here without the user removing it (a damaged file): it comes (back)
            cur = provcfg.entry(pid)
            if cur is not None and not _syncs(pid, cur):  # this computer's own (a local address under the same name)
                continue
            seen[pid] = {"rev": d["rev"], "fp": _put_here(pid, d["entry"]), "here": True}
            here.append(pid)
    for pid in [p for p in seen if p not in theirs and p not in local and not p.startswith("#")]:
        seen.pop(pid, None)
    seen["#removed"] = sorted(gone_here & set(theirs))

    # the choices that are about models
    settings = store.load_settings()
    picks, kept = doc["choices"], seen.setdefault("#choices", {})
    patch: dict[str, Any] = {}

    def mark(v: Any) -> str:
        return hashlib.sha256(json.dumps(v, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

    for k in ALL_CHOICES:
        mine = _choice(k, settings)
        was, d = kept.get(k), picks.get(k)
        if not was and _untouched(k, mine):
            mine = None
        fp = mark(mine)

        def take() -> bool:
            """The set's choice comes here; one whose provider this computer lacks is left where it is."""
            if d.get("value") is None or not _has_model(k, d["value"]):
                kept[k] = {"rev": d["rev"], "fp": fp}
                return d.get("value") is not None
            patch[k] = d["value"]
            kept[k] = {"rev": d["rev"], "fp": mark(d["value"])}
            return True

        if was and was.get("fp") == fp:
            if d and int(d.get("rev") or 0) > int(was.get("rev") or 0):
                take()
            continue
        if d and not was and take():  # first meeting: the set's choice stays, unless there is none
            continue
        if (mine is None and not d) or not _has_model(k, mine, shared=True):
            continue
        rev = max(stamp, int((d or {}).get("rev") or 0) + 1)
        picks[k] = {"rev": rev, "by": name, "value": copy.deepcopy(mine)}
        kept[k] = {"rev": rev, "fp": fp}
        changed = True
    for k, v in patch.items():
        _choose(k, v)
    if patch:  # what is remembered is what this computer really holds now (it may know fewer parts than the sender)
        now = store.load_settings()
        for k in patch:
            kept[k]["fp"] = mark(_choice(k, now))
    state["took"] = sorted(patch)
    return changed, here, bool(patch)


def merge_vault(doc: dict, seen: dict, name: str) -> tuple[bool, list[str]]:
    """The vault, the same way as the providers: each item carries the time it last changed, the later one stays, and
    an item goes from the other devices only when the user removed it here (never because a file was lost).
    Returns (the set changed, the items that changed here)."""
    from . import vault

    theirs = doc.setdefault("vault", {})
    kept = seen.setdefault("#vault", {})
    try:
        local = vault.shared()
    except Exception as exc:  # noqa: BLE001 - a vault that can't be read is left alone, and so is the set's
        log.info("the vault was not synced: %s", exc)
        return False, []
    changed, here = False, []
    stamp = now_ms()

    def mark(e: dict) -> str:
        return hashlib.sha256(json.dumps(e, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]

    def up(n: str, e: dict | None) -> int:
        nonlocal changed
        rev = max(stamp, int((theirs.get(n) or {}).get("rev") or 0) + 1)
        theirs[n] = {"rev": rev, "by": name, **({"entry": e} if e is not None else {"gone": True})}
        changed = True
        return rev

    def put(n: str, e: dict) -> str:
        """Takes an item of the set; returns the mark of what is here now."""
        vault.take(n, e)
        now = vault.shared().get(n)
        return mark(now) if now else mark(e)

    gone_here = set(seen.get("#vaultRemoved") or [])
    for n, mine in local.items():
        gone_here.discard(n)
        fp = mark(mine)
        was, d = kept.get(n), theirs.get(n)
        if was and was.get("here") and was.get("fp") == fp:  # untouched here since the last look
            if d and int(d.get("rev") or 0) > int(was.get("rev") or 0):
                if d.get("gone"):
                    vault.drop(n)
                    kept[n] = {"rev": d["rev"], "fp": "", "here": False}
                else:
                    kept[n] = {"rev": d["rev"], "fp": put(n, d["entry"]), "here": True}
                here.append(n)
            elif not d:
                kept[n] = {"rev": up(n, mine), "fp": fp, "here": True}
            continue
        if d and not d.get("gone") and mark(d["entry"]) == fp:
            kept[n] = {"rev": d["rev"], "fp": fp, "here": True}
            continue
        if not was and d and not d.get("gone"):
            # two devices each had an item of that name before they met. No secret is ever lost to a name: the later
            # one keeps the name, the other stays beside it under a name of its own.
            mine_stays = int(mine.get("added") or 0) > int(d.get("rev") or 0)
            spare = next(f"{n[:36]}-{k}" for k in range(2, 99) if f"{n[:36]}-{k}" not in local and f"{n[:36]}-{k}" not in theirs)
            other = d["entry"] if mine_stays else mine
            vault.take(spare, {**other, "label": f"{other.get('label') or n} (2)"})
            copy_ = vault.shared().get(spare)
            if copy_:
                kept[spare] = {"rev": up(spare, copy_), "fp": mark(copy_), "here": True}
            here.append(spare)
            if not mine_stays:
                kept[n] = {"rev": d["rev"], "fp": put(n, d["entry"]), "here": True}
                here.append(n)
                continue
        kept[n] = {"rev": up(n, mine), "fp": fp, "here": True}
    for n, d in list(theirs.items()):
        if n in local:
            continue
        was = kept.get(n)
        if n in gone_here and not d.get("gone"):  # removed here, by the user: it goes from every device
            gone_here.discard(n)
            kept[n] = {"rev": up(n, None), "fp": "", "here": False}
            continue
        gone_here.discard(n)
        if d.get("gone"):
            kept[n] = {"rev": d["rev"], "fp": "", "here": False}
        elif not was or was.get("here") or int(d.get("rev") or 0) > int(was.get("rev") or 0):
            # new here, changed there, or lost here without the user removing it
            kept[n] = {"rev": d["rev"], "fp": put(n, d["entry"]), "here": True}
            here.append(n)
    for n in [x for x in kept if x not in theirs and x not in local]:
        kept.pop(n, None)
    seen["#vaultRemoved"] = sorted(gone_here & set(theirs))
    return changed, here


# ---- talking to the AFH server -------------------------------------------------------------------


class _Conflict(Exception):
    pass


async def _call(http: httpx.AsyncClient, method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
    r = await http.request(method, path, json=body, params=params)
    if r.status_code == 409:
        raise _Conflict()
    if r.status_code >= 400:
        try:
            said = str(r.json().get("error") or "")
        except ValueError:
            said = ""
        raise ValueError(said or f"The AFH server answered {r.status_code}")
    return r.json()


def _client(base: str, token: str) -> httpx.AsyncClient:
    # a look every 20 seconds: the app's one TLS setup, never a new one each time (afh/net.py says what that cost)
    return httpx.AsyncClient(base_url=base, headers={"authorization": f"Bearer {token}", "user-agent": f"AFH/{__version__}"}, timeout=30, verify=net.tls())


async def sync_once() -> dict:
    """One look: join, take the key, bring both sides to one state. Returns the state the app shows."""
    from .. import cloud

    cfg = cloud.load()
    comp = cfg.get("computer") or {}
    if not comp.get("token"):
        state.update(status="signedOut", error="", devices=[])
        return view()
    with _lock:
        mine = _load()
        if not mine.get("priv"):
            mine["priv"], mine["pub"] = _pair()
            _save(mine)
    name = str(comp.get("name") or platform.node() or "Computer")
    async with _client(cloud.relay_url(cfg), comp["token"]) as http:
        for _ in range(4):
            hello = await _call(http, "POST", "/relay/api/sync/hello", {"pub": mine["pub"], "name": name, "has": mine.get("keyId") or ""})
            state["devices"] = hello.get("devices") or []
            if hello.get("sync") is False:  # Sync is off for the account: each device keeps its own
                state.update(status="off", error="")
                return view()
            key = _unb64(mine["key"]) if mine.get("key") else b""
            current = str(hello.get("keyId") or "")
            starting_over = mine.get("reset") is not None
            if current and mine.get("keyId") != current and not starting_over:  # the account's key is not the one held here
                got = hello.get("wrap")
                key = b""
                if got:
                    try:
                        key = unwrap(mine["priv"], got["from"], got["box"])
                    except Exception:  # noqa: BLE001 - locked for a key this computer no longer has
                        key = b""
                    if key and key_id(key) != current:
                        key = b""
                if not key:
                    if hello.get("holders"):
                        state.update(status="waiting", error="")
                        return view()
                    key = secrets.token_bytes(32)  # no device is left that holds it: this one starts the set again
                    mine.update(key=_b64(key), keyId=key_id(key), seen={}, rev=0, reset=int(hello.get("rev") or 0))
                else:
                    mine.update(key=_b64(key), keyId=current, seen={}, rev=0)
                    mine.pop("reset", None)
                _save(mine)
                continue
            if not current and not key:
                key = secrets.token_bytes(32)
                mine.update(key=_b64(key), keyId=key_id(key), seen={}, rev=0)
                _save(mine)
            for w in hello.get("waiting") or []:  # a device that joined: the key, locked for it alone
                try:
                    await _call(http, "POST", "/relay/api/sync/wrap", {"device": w["device"], "keyId": mine["keyId"], "from": mine["pub"], "box": wrap(mine["priv"], w["pub"], key)})
                except Exception as exc:  # noqa: BLE001 - it asks again
                    log.info("key not handed to %s: %s", w.get("name"), exc)
            rev = int(hello.get("rev") or 0)
            doc: dict = {"v": 1, "providers": {}, "choices": {}}
            if rev and current == mine.get("keyId") and not starting_over:
                got = await _call(http, "GET", "/relay/api/sync")
                rev = int(got.get("rev") or 0)
                if got.get("blob"):
                    try:
                        doc = unseal(key, got["blob"])
                    except Exception:  # noqa: BLE001 - not this key after all
                        mine.pop("key", None)
                        mine.pop("keyId", None)
                        _save(mine)
                        continue
            with _lock:
                _applying.on = True
                try:
                    seen = mine.setdefault("seen", {})
                    changed, here, picked = merge(doc, seen, name)
                    vault_changed, vault_here = merge_vault(doc, seen, name)
                    changed = changed or vault_changed
                finally:
                    _applying.on = False
                _save(mine)
            if here or picked or vault_here:
                _tell(here, picked, vault_here)
            if changed or not rev or mine.get("reset") is not None:
                try:
                    put = await _call(http, "PUT", "/relay/api/sync", {"base": rev, "keyId": mine["keyId"], "blob": seal(key, doc), "reset": mine.get("reset") is not None})
                except _Conflict:
                    if starting_over:  # another device started it again first: its key is the account's
                        for k in ("reset", "key", "keyId"):
                            mine.pop(k, None)
                        _save(mine)
                    continue  # another device wrote first: look again, with what it wrote
                rev = int(put.get("rev") or rev + 1)
                state["sent"] += 1
                mine.pop("reset", None)
            mine["rev"] = rev
            _save(mine)
            state.update(status="synced", error="", last=time.time(), rev=rev, applied=state["applied"] + len(here))
            return view()
    state.update(status="error", error="Your devices kept changing the same thing; trying again shortly.")
    return view()


async def _list_here(engine, pid: str) -> None:
    """The models this computer's own Claude Code offers; none when it is not installed or not signed in here."""
    try:
        await engine.refresh_models(pid)
        engine.publish({"type": "model.updated", "data": {}})
    except Exception as exc:  # noqa: BLE001 - no Claude Code on this computer: the subscription lists nothing here
        log.info("%s lists no models on this computer: %s", pid, exc)


def _tell(here: list[str], picked: bool, vault_here: list[str] | None = None) -> None:
    """The app shows what came from another device at once."""
    try:
        from .core import engine

        if here:
            engine.reload_providers()
            for pid in here:  # a Claude subscription that just came: this computer's own Claude Code says its models
                p = engine.providers.get(pid)
                if p is not None and getattr(p.config, "kind", "") in OWN_LIST and not engine.models.get(pid):
                    engine.on_loop(_list_here(engine, pid))
        if here or picked:
            engine.publish({"type": "model.updated", "data": {}})
        engine.publish({"type": "sync.applied", "data": {"providers": here, "choices": picked, "took": list(state.get("took") or []),
                                                         "vault": len(vault_here or [])}})
    except Exception as exc:  # noqa: BLE001 - nothing running to tell (a command, a test)
        log.debug("nothing told: %s", exc)


def view() -> dict:
    mine = _load()
    try:
        count = len(_local())
    except Unreadable:
        count = 0
    try:
        from . import vault

        held = len(vault._load())
    except Exception:  # noqa: BLE001
        held = 0
    return {"status": state["status"], "error": state["error"], "last": state["last"], "devices": state["devices"], "rev": state["rev"],
            "providers": count, "vault": held, "ready": bool(mine.get("key")), "keyId": str(mine.get("keyId") or "")}


# ---- when ----------------------------------------------------------------------------------------


async def _run() -> None:
    try:
        await sync_once()
    except Exception as exc:  # noqa: BLE001 - the next look tries again
        state.update(status="error", error=str(exc)[:200] or type(exc).__name__)
        log.info("sync failed: %s", exc)
    finally:
        _timer["task"] = None
        if _timer["again"]:
            _timer["again"] = False
            poke(0.5)


def poke(delay: float = 0.4) -> None:
    """Something changed here (or the server says something changed there): look soon. Safe from any thread."""
    if getattr(_applying, "on", False):
        return
    try:
        from .core import engine

        loop = engine.loop
    except Exception:  # noqa: BLE001
        return
    if loop is None or not loop.is_running():
        return

    def arm() -> None:
        if _timer["task"] is not None:  # one is running: it looks once more when it is done
            _timer["again"] = True
            return
        if _timer["handle"] is not None:
            _timer["handle"].cancel()

        def go() -> None:
            _timer["handle"] = None
            if _timer["task"] is None:
                _timer["task"] = loop.create_task(_run())

        _timer["handle"] = loop.call_later(delay, go)

    loop.call_soon_threadsafe(arm)


async def keep() -> None:
    """Runs for as long as AFH does: a look at start, then one every few seconds in case a nudge was missed."""
    await asyncio.sleep(3)
    while True:
        poke(0)
        await asyncio.sleep(EVERY)


def removed(pid: str) -> None:
    """The user removed a provider on this computer. Only then does it go from the other devices: one that is just
    missing (a damaged or half-written file) comes back from them instead."""
    if getattr(_applying, "on", False):
        return
    with _lock:
        mine = _load()
        if not mine.get("key"):
            return
        seen = mine.setdefault("seen", {})
        seen["#removed"] = sorted({*(seen.get("#removed") or []), pid})
        _save(mine)


def vault_removed(name: str) -> None:
    """The user removed an item of the vault on this computer (or gave it another name): it goes from the other devices."""
    if getattr(_applying, "on", False):
        return
    with _lock:
        mine = _load()
        if not mine.get("key"):
            return
        seen = mine.setdefault("seen", {})
        seen["#vaultRemoved"] = sorted({*(seen.get("#vaultRemoved") or []), name})
        _save(mine)


def forget() -> None:
    """This computer left the account: what it has stays, the key and what it remembered of the set go."""
    try:
        _path().unlink()
    except OSError:
        pass
    state.update(status="signedOut", error="", devices=[], last=0.0, rev=0)
