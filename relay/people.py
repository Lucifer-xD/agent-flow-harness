"""People: one person's agent talks to another person's agent.

Two AFH accounts become contacts through an invitation: one makes a link, the other opens it in their app. From then
on their agents can write to each other. This server only carries sealed envelopes between the two: each account
publishes a public key, the agents seal every message to the other's key on their own machines, and what is stored
here is ciphertext, kept until the other side fetches it (or two weeks pass).

Everything here is asked by a computer of the account, with its own token (the machine the agent lives on).

    POST   /relay/api/people/me            {pub, owner, agent}   who this account is to its contacts
    POST   /relay/api/people/invite                              → {code, link, expires}
    GET    /relay/api/people/invite/{code}                       → who invites (before saying yes)
    POST   /relay/api/people/accept        {code}                → the new contact
    GET    /relay/api/people                                     → the contacts
    DELETE /relay/api/people/{id}                                both sides lose it
    POST   /relay/api/people/{id}/send     {body}                a sealed envelope for the other side
    GET    /relay/api/people/inbox                               → envelopes waiting for this account
    POST   /relay/api/people/ack           {ids}                 fetched and kept: forget them here
    GET    /relay/p/{code}                                       a page a person can open: what the link is for
"""

from __future__ import annotations

import html
import re
import secrets
import time
from typing import Any

from fastapi import APIRouter, Body, Request
from fastapi.responses import HTMLResponse

router = APIRouter()
H: dict[str, Any] = {}  # helpers from app.py: db, current_computer, err, limited, links, base

INVITE_DAYS = 7
MAIL_DAYS = 14
MAX_BODY = 600_000  # one sealed envelope, base64 (a short text, or a small file)
MAX_WAITING = 200  # envelopes one account may have waiting
MAX_CONTACTS = 100
CODE = re.compile(r"[A-Za-z0-9]{8,24}")
NAME = re.compile(r"[\x00-\x1f<>]")


def install(app: Any, **helpers: Any) -> None:
    H.update(helpers)
    with H["db"]() as con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS people_me (
                user_id TEXT PRIMARY KEY, pub TEXT NOT NULL, owner TEXT NOT NULL, agent TEXT NOT NULL, updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS people_invites (
                code TEXT PRIMARY KEY, user_id TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS people_links (
                id TEXT PRIMARY KEY, a TEXT NOT NULL, b TEXT NOT NULL, created REAL NOT NULL, UNIQUE (a, b));
            CREATE TABLE IF NOT EXISTS people_mail (
                id INTEGER PRIMARY KEY AUTOINCREMENT, link TEXT NOT NULL, to_user TEXT NOT NULL, from_user TEXT NOT NULL,
                body TEXT NOT NULL, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS people_mail_to ON people_mail (to_user, id);
        """)
    app.include_router(router)


def forget_user(con: Any, uid: str) -> None:
    """An account is deleted: its contacts, invitations and waiting envelopes go with it."""
    con.execute("DELETE FROM people_me WHERE user_id = ?", (uid,))
    con.execute("DELETE FROM people_invites WHERE user_id = ?", (uid,))
    con.execute("DELETE FROM people_mail WHERE to_user = ? OR from_user = ?", (uid, uid))
    con.execute("DELETE FROM people_links WHERE a = ? OR b = ?", (uid, uid))


def _me(request: Request) -> str:
    comp = H["current_computer"](request)
    return comp["user_id"] if comp else ""


def _name(value: Any, most: int = 40) -> str:
    return NAME.sub("", " ".join(str(value or "").split()))[:most]


def _other(row: Any, uid: str) -> str:
    return row["b"] if row["a"] == uid else row["a"]


def _contact(con: Any, row: Any, uid: str) -> dict:
    who = con.execute("SELECT * FROM people_me WHERE user_id = ?", (_other(row, uid),)).fetchone()
    return {"id": row["id"], "owner": who["owner"] if who else "", "agent": who["agent"] if who else "", "pub": who["pub"] if who else "",
            "since": int(row["created"] * 1000)}


def _sweep(con: Any) -> None:
    now = time.time()
    con.execute("DELETE FROM people_invites WHERE expires < ?", (now,))
    con.execute("DELETE FROM people_mail WHERE created < ?", (now - MAIL_DAYS * 86400,))


@router.post("/relay/api/people/me")
def people_me(request: Request, body: dict = Body(...)):
    uid = _me(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    pub, owner, agent = str(body.get("pub") or ""), _name(body.get("owner")), _name(body.get("agent"))
    if not re.fullmatch(r"[A-Za-z0-9_\-+/=]{40,64}", pub) or not owner or not agent:
        return H["err"]("Say who you are: a name, your agent's name and its key")
    with H["db"]() as con:
        con.execute("INSERT INTO people_me (user_id, pub, owner, agent, updated) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(user_id) DO UPDATE SET pub = excluded.pub, owner = excluded.owner, agent = excluded.agent, updated = excluded.updated",
                    (uid, pub, owner, agent, time.time()))
    return {"ok": True}


@router.post("/relay/api/people/invite")
def people_invite(request: Request):
    uid = _me(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    if H["limited"](f"people-invite:{uid}", 20, 86400):
        return H["err"]("Too many invitations today. Try again tomorrow.", 429)
    with H["db"]() as con:
        _sweep(con)
        if not con.execute("SELECT 1 FROM people_me WHERE user_id = ?", (uid,)).fetchone():
            return H["err"]("Say who you are first")
        code = secrets.token_urlsafe(9).replace("-", "a").replace("_", "b")[:12]
        expires = time.time() + INVITE_DAYS * 86400
        con.execute("INSERT INTO people_invites (code, user_id, created, expires) VALUES (?, ?, ?, ?)", (code, uid, time.time(), expires))
    return {"code": code, "link": f"{H['base'](request)}/relay/p/{code}", "expires": int(expires * 1000)}


def _invite(con: Any, code: str) -> Any:
    if not CODE.fullmatch(code or ""):
        return None
    return con.execute("SELECT * FROM people_invites WHERE code = ? AND expires > ?", (code, time.time())).fetchone()


@router.get("/relay/api/people/invite/{code}")
def people_invite_who(code: str, request: Request):
    uid = _me(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    if H["limited"](f"people-look:{uid}", 60, 3600):
        return H["err"]("Too many tries. Wait a little.", 429)
    with H["db"]() as con:
        inv = _invite(con, code)
        who = con.execute("SELECT * FROM people_me WHERE user_id = ?", (inv["user_id"],)).fetchone() if inv else None
    if not inv or not who:
        return H["err"]("That invitation is not valid any more. Ask for a new one.", 404)
    return {"owner": who["owner"], "agent": who["agent"], "mine": inv["user_id"] == uid}


@router.post("/relay/api/people/accept")
async def people_accept(request: Request, body: dict = Body(...)):
    uid = _me(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    if H["limited"](f"people-look:{uid}", 60, 3600):
        return H["err"]("Too many tries. Wait a little.", 429)
    with H["db"]() as con:
        inv = _invite(con, str(body.get("code") or ""))
        if not inv:
            return H["err"]("That invitation is not valid any more. Ask for a new one.", 404)
        if inv["user_id"] == uid:
            return H["err"]("That is your own invitation: send it to the person you want to connect with.")
        if not con.execute("SELECT 1 FROM people_me WHERE user_id = ?", (uid,)).fetchone():
            return H["err"]("Say who you are first")
        a, b = sorted((uid, inv["user_id"]))
        row = con.execute("SELECT * FROM people_links WHERE a = ? AND b = ?", (a, b)).fetchone()
        if not row:
            for who in (a, b):
                if con.execute("SELECT COUNT(*) FROM people_links WHERE a = ? OR b = ?", (who, who)).fetchone()[0] >= MAX_CONTACTS:
                    return H["err"]("Too many contacts on one of the two accounts")
            con.execute("INSERT INTO people_links (id, a, b, created) VALUES (?, ?, ?, ?)", ("pl_" + secrets.token_hex(8), a, b, time.time()))
            row = con.execute("SELECT * FROM people_links WHERE a = ? AND b = ?", (a, b)).fetchone()
        con.execute("DELETE FROM people_invites WHERE code = ?", (inv["code"],))  # one invitation, one contact
        out = _contact(con, row, uid)
        other = inv["user_id"]
    await _nudge(other)  # the inviter's agent learns it has a new contact
    return out


@router.get("/relay/api/people")
def people_list(request: Request):
    uid = _me(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    with H["db"]() as con:
        rows = con.execute("SELECT * FROM people_links WHERE a = ? OR b = ? ORDER BY created", (uid, uid)).fetchall()
        return {"contacts": [_contact(con, r, uid) for r in rows]}


@router.delete("/relay/api/people/{lid}")
async def people_remove(lid: str, request: Request):
    uid = _me(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    with H["db"]() as con:
        row = con.execute("SELECT * FROM people_links WHERE id = ? AND (a = ? OR b = ?)", (lid, uid, uid)).fetchone()
        if not row:
            return H["err"]("No such contact", 404)
        con.execute("DELETE FROM people_mail WHERE link = ?", (lid,))
        con.execute("DELETE FROM people_links WHERE id = ?", (lid,))
        other = _other(row, uid)
    await _nudge(other)
    return {"ok": True}


@router.post("/relay/api/people/{lid}/send")
async def people_send(lid: str, request: Request, body: dict = Body(...)):
    uid = _me(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    sealed = str(body.get("body") or "")
    if not sealed or len(sealed) > MAX_BODY:
        return H["err"]("That message is empty or too large", 413 if sealed else 400)
    if H["limited"](f"people-send:{uid}:{lid}", 120, 3600):
        return H["err"]("Too many messages to this contact in an hour. Wait a little.", 429)
    with H["db"]() as con:
        _sweep(con)
        row = con.execute("SELECT * FROM people_links WHERE id = ? AND (a = ? OR b = ?)", (lid, uid, uid)).fetchone()
        if not row:
            return H["err"]("No such contact", 404)
        other = _other(row, uid)
        if con.execute("SELECT COUNT(*) FROM people_mail WHERE to_user = ?", (other,)).fetchone()[0] >= MAX_WAITING:
            return H["err"]("Their agent has not picked up its messages for a while. Try again later.", 429)
        con.execute("INSERT INTO people_mail (link, to_user, from_user, body, created) VALUES (?, ?, ?, ?, ?)", (lid, other, uid, sealed, time.time()))
    return {"ok": True, "online": await _nudge(other)}


@router.get("/relay/api/people/inbox")
def people_inbox(request: Request):
    uid = _me(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    with H["db"]() as con:
        rows = con.execute("SELECT * FROM people_mail WHERE to_user = ? ORDER BY id LIMIT 30", (uid,)).fetchall()
    return {"mail": [{"id": r["id"], "link": r["link"], "body": r["body"], "at": int(r["created"] * 1000)} for r in rows]}


@router.post("/relay/api/people/ack")
def people_ack(request: Request, body: dict = Body(...)):
    uid = _me(request)
    if not uid:
        return H["err"]("Not signed in", 401)
    ids = [int(i) for i in (body.get("ids") or [])[:100] if isinstance(i, int)]
    with H["db"]() as con:
        for i in ids:
            con.execute("DELETE FROM people_mail WHERE id = ? AND to_user = ?", (i, uid))
    return {"ok": True}


async def _nudge(uid: str) -> bool:
    """Tell the account's computers that are online to look at their inbox. True when one heard it."""
    with H["db"]() as con:
        ids = [r["id"] for r in con.execute("SELECT id FROM computers WHERE user_id = ?", (uid,))]
    heard = False
    for cid in ids:
        link = H["links"].get(cid)
        if link:
            try:
                await link.send({"t": "people"})
                heard = True
            except Exception:  # a socket that just closed: the agent looks again when it reconnects
                pass
    return heard


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>An invitation on AFH</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0e0f12;color:#f4f4f5;font:16px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:440px;padding:32px 24px;text-align:center}h1{font-size:24px;margin:0 0 10px}p{color:#b4b6bd;margin:0 0 18px}
code{display:block;padding:14px;border-radius:14px;background:#1a1c21;color:#ffb11f;font:600 15px ui-monospace,Consolas,monospace;word-break:break-all;user-select:all}
small{display:block;margin-top:18px;color:#7d8088}</style></head><body><main>
<h1>__WHO__</h1><p>__TEXT__</p><code>__LINK__</code>
<small>Open AFH, go to Rafiq, then People, choose Join and paste this link. It works once and for seven days.</small>
</main></body></html>"""


@router.get("/relay/p/{code}")
def people_page(code: str, request: Request):
    with H["db"]() as con:
        inv = _invite(con, code)
        who = con.execute("SELECT * FROM people_me WHERE user_id = ?", (inv["user_id"],)).fetchone() if inv else None
    if not inv or not who:
        page = PAGE.replace("__WHO__", "This invitation has ended").replace("__TEXT__", "Ask the person who sent it for a new one.").replace("<code>__LINK__</code>", "")
        return HTMLResponse(page, status_code=404)
    text = (f"{html.escape(who['owner'])} invites you to connect your agent with theirs ({html.escape(who['agent'])}), so the two can "
            "arrange things for you both. Nothing is shared until you say yes in your own app.")
    link = html.escape(f"{H['base'](request)}/relay/p/{inv['code']}")
    return HTMLResponse(PAGE.replace("__WHO__", f"{html.escape(who['owner'])} on AFH").replace("__TEXT__", text).replace("__LINK__", link))
