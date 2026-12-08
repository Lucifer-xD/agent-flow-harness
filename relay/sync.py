"""One set: an account's providers, models and choices, the same on every device it is signed in on.

The devices keep one document between them (afh/engine/sync.py on a computer, app/lib/core/sync.dart on a phone).
It is stored here locked: the key is made on the user's first device and never comes here in the clear. A device
that joins publishes a public key; the next device that holds the key locks it to that public key and leaves it
here for the newcomer, so the two need not be online together. What this server keeps is ciphertext, a number
that counts the changes, and the devices' public keys.

    POST /relay/api/sync/hello  {device, pub, name, has}   → {rev, keyId, wrap, waiting, devices}
    GET  /relay/api/sync?rev=N                              → {rev, keyId, blob} ({rev} alone when N is current)
    PUT  /relay/api/sync        {base, keyId, blob, reset}  → {rev} or 409 {rev, keyId} when someone wrote first
    POST /relay/api/sync/wrap   {device, keyId, from, box}  the key, locked for one device
    POST /relay/api/sync/bye    {device}                    a device that signs out

Asked by a signed-in phone (its account session) or by a computer of the account (its own token).
"""

from __future__ import annotations

import re
import time
from typing import Any

from fastapi import APIRouter, Body, Request

router = APIRouter()
H: dict[str, Any] = {}  # helpers from app.py: db, owner, current_computer, err, limited, links, prefs

MAX_BLOB = 3_000_000  # characters of base64: hundreds of providers with their model lists are far under it
MAX_DEVICES = 40
DEVICE_DAYS = 120  # a device not seen for this long no longer waits for the key
B64 = re.compile(r"[A-Za-z0-9_-]{16,200}")
KEY_ID = re.compile(r"[a-f0-9]{16,64}")
DEVICE = re.compile(r"[A-Za-z0-9_-]{6,80}")


def install(app: Any, **helpers: Any) -> None:
    H.update(helpers)
    with H["db"]() as con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS sync_doc (
                user_id TEXT PRIMARY KEY, rev INTEGER NOT NULL, key_id TEXT NOT NULL, blob TEXT NOT NULL, updated REAL NOT NULL, by TEXT);
            CREATE TABLE IF NOT EXISTS sync_devices (
                user_id TEXT NOT NULL, device TEXT NOT NULL, pub TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
                has TEXT, wrap_key TEXT, wrap_from TEXT, wrap_box TEXT, seen REAL NOT NULL,
                PRIMARY KEY (user_id, device));
        """)
    app.include_router(router)


def forget_user(con: Any, uid: str) -> None:
    con.execute("DELETE FROM sync_doc WHERE user_id = ?", (uid,))
    con.execute("DELETE FROM sync_devices WHERE user_id = ?", (uid,))


def forget_device(con: Any, uid: str, device: str) -> None:
    con.execute("DELETE FROM sync_devices WHERE user_id = ? AND device = ?", (uid, device))


def _who(request: Request, body: dict | None = None) -> tuple[str, str, str]:
    """(the account, this device's id, its kind). A computer is its own id; a phone names itself."""
    comp = H["current_computer"](request)
    if comp:
        return comp["user_id"], comp["id"], "computer"
    uid = H["owner"](request)
    device = str((body or {}).get("device") or request.query_params.get("device") or "")
    return uid, (device if DEVICE.fullmatch(device) else ""), "phone"


def _doc(con: Any, uid: str) -> dict:
    row = con.execute("SELECT rev, key_id FROM sync_doc WHERE user_id = ?", (uid,)).fetchone()
    return {"rev": row["rev"], "keyId": row["key_id"]} if row else {"rev": 0, "keyId": ""}


async def _nudge(uid: str, but: str = "") -> None:
    """Tell the account's other computers that are online: the set changed, or a device waits for the key."""
    with H["db"]() as con:
        ids = [r["id"] for r in con.execute("SELECT id FROM computers WHERE user_id = ?", (uid,))]
    for cid in ids:
        link = H["links"].get(cid)
        if link and cid != but:
            try:
                await link.send({"t": "sync"})
            except Exception:  # a socket that just closed: it syncs when it is back
                pass


@router.post("/relay/api/sync/hello")
async def hello(request: Request, body: dict = Body(default={})):
    uid, device, kind = _who(request, body)
    if not uid:
        return H["err"]("Not signed in", 401)
    if not device:
        return H["err"]("Which device is this?")
    if H["limited"](f"sync:{uid}", 600, 60):
        return H["err"]("Too many requests - wait a minute", 429)
    pub, has = str(body.get("pub") or ""), str(body.get("has") or "")
    if not B64.fullmatch(pub):
        return H["err"]("That device has no usable key")
    name = re.sub(r"[\x00-\x1f<>]", "", str(body.get("name") or ""))[:60] or ("Computer" if kind == "computer" else "Phone")
    now = time.time()
    with H["db"]() as con:
        doc = _doc(con, uid)
        con.execute("DELETE FROM sync_devices WHERE user_id = ? AND seen < ?", (uid, now - DEVICE_DAYS * 86400))
        mine = con.execute("SELECT * FROM sync_devices WHERE user_id = ? AND device = ?", (uid, device)).fetchone()
        if not mine and con.execute("SELECT COUNT(*) FROM sync_devices WHERE user_id = ?", (uid,)).fetchone()[0] >= MAX_DEVICES:
            con.execute("DELETE FROM sync_devices WHERE rowid IN (SELECT rowid FROM sync_devices WHERE user_id = ? ORDER BY seen LIMIT 1)", (uid,))
        fresh = not mine or mine["pub"] != pub  # a new public key: a key locked for the old one is of no use
        con.execute(
            "INSERT INTO sync_devices (user_id, device, pub, name, kind, has, seen) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id, device) DO UPDATE SET pub = excluded.pub, name = excluded.name, kind = excluded.kind, has = excluded.has, seen = excluded.seen"
            + (", wrap_key = NULL, wrap_from = NULL, wrap_box = NULL" if fresh else ""),
            (uid, device, pub, name, kind, has if KEY_ID.fullmatch(has) else None, now))
        rows = con.execute("SELECT * FROM sync_devices WHERE user_id = ? ORDER BY seen DESC", (uid,)).fetchall()
    me = next(r for r in rows if r["device"] == device)
    current = doc["keyId"]
    wrap = {"from": me["wrap_from"], "box": me["wrap_box"]} if current and me["wrap_key"] == current and me["wrap_box"] else None
    # who still needs the key: devices that neither hold it nor have it waiting for them
    waiting = [{"device": r["device"], "pub": r["pub"], "name": r["name"]} for r in rows
               if current and r["device"] != device and r["has"] != current and r["wrap_key"] != current]
    holders = sum(1 for r in rows if current and r["has"] == current and r["device"] != device)
    if current and has != current and not wrap:  # this one waits: a computer that holds the key hears of it at once
        await _nudge(uid, but=device)
    return {**doc, "sync": H["prefs"](uid).get("sync") is not False, "wrap": wrap, "waiting": waiting if has == current else [], "holders": holders,
            "devices": [{"name": r["name"], "kind": r["kind"], "seen": r["seen"], "me": r["device"] == device, "ready": bool(current) and r["has"] == current} for r in rows]}


@router.post("/relay/api/sync/wrap")
async def wrap(request: Request, body: dict = Body(default={})):
    uid, device, _ = _who(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    to, key_id, sender, box = (str(body.get(k) or "") for k in ("device", "keyId", "from", "box"))
    if not (DEVICE.fullmatch(to) and KEY_ID.fullmatch(key_id) and B64.fullmatch(sender) and B64.fullmatch(box)):
        return H["err"]("That is not a locked key")
    with H["db"]() as con:
        if _doc(con, uid)["keyId"] != key_id:
            return H["err"]("That key is no longer the account's", 409)
        done = con.execute("UPDATE sync_devices SET wrap_key = ?, wrap_from = ?, wrap_box = ? WHERE user_id = ? AND device = ?", (key_id, sender, box, uid, to)).rowcount
    if done:
        await _nudge(uid, but=device)  # a computer that waited takes it now; a phone asks on its own
    return {"ok": bool(done)}


@router.get("/relay/api/sync")
def read(request: Request, rev: int = -1):
    uid = H["owner"](request)
    if not uid:
        return H["err"]("Not signed in", 401)
    if H["limited"](f"sync:{uid}", 600, 60):
        return H["err"]("Too many requests - wait a minute", 429)
    with H["db"]() as con:
        row = con.execute("SELECT * FROM sync_doc WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        return {"rev": 0, "keyId": ""}
    if rev == row["rev"]:
        return {"rev": row["rev"], "keyId": row["key_id"]}
    return {"rev": row["rev"], "keyId": row["key_id"], "blob": row["blob"]}


@router.put("/relay/api/sync")
async def write(request: Request, body: dict = Body(default={})):
    uid, device, _ = _who(request, body)
    if not uid:
        return H["err"]("Not signed in", 401)
    if H["limited"](f"sync-w:{uid}", 240, 60):
        return H["err"]("Too many changes at once - wait a minute", 429)
    blob, key_id = str(body.get("blob") or ""), str(body.get("keyId") or "")
    try:
        base = int(body.get("base"))
    except (TypeError, ValueError):
        return H["err"]("Which version does this change?")
    if not blob or len(blob) > MAX_BLOB or not re.fullmatch(r"[A-Za-z0-9_-]+", blob) or not KEY_ID.fullmatch(key_id):
        return H["err"]("That is not a locked set", 413 if len(blob) > MAX_BLOB else 400)
    with H["db"]() as con:
        con.execute("BEGIN IMMEDIATE")
        cur = _doc(con, uid)
        reset = bool(body.get("reset")) and cur["rev"] == base  # a new key, when no device is left that holds the old one
        if cur["rev"] != base or (cur["keyId"] and cur["keyId"] != key_id and not reset):
            con.execute("ROLLBACK")
            return H["err"]("Another device changed it first", 409) if cur["rev"] != base else H["err"]("That is not the account's key", 409)
        rev = base + 1
        con.execute("INSERT INTO sync_doc (user_id, rev, key_id, blob, updated, by) VALUES (?,?,?,?,?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET rev = excluded.rev, key_id = excluded.key_id, blob = excluded.blob, updated = excluded.updated, by = excluded.by",
                    (uid, rev, key_id, blob, time.time(), device))
        if reset or not cur["keyId"]:  # keys locked for the old one are of no use
            con.execute("UPDATE sync_devices SET wrap_key = NULL, wrap_from = NULL, wrap_box = NULL WHERE user_id = ?", (uid,))
        if device:
            con.execute("UPDATE sync_devices SET has = ?, seen = ? WHERE user_id = ? AND device = ?", (key_id, time.time(), uid, device))
        con.execute("COMMIT")
    await _nudge(uid, but=device)
    return {"rev": rev, "keyId": key_id}


@router.post("/relay/api/sync/bye")
def bye(request: Request, body: dict = Body(default={})):
    uid, device, _ = _who(request, body)
    if not uid:
        return H["err"]("Not signed in", 401)
    if device:
        with H["db"]() as con:
            forget_device(con, uid, device)
    return {"ok": True}
