"""AFH relay: accounts for remote access, and the pipe between a phone and the user's computer.

A computer running AFH keeps a WebSocket open to /relay/agent. A phone signed in to the same
account opens https://<site>/r/<computer>/ and every HTTP request there goes down that socket, is
answered by the computer's own AFH (its full UI and API) and streams back. The relay stores
accounts, sign-in sessions and the list of computers - never threads, files or keys; the rest only
passes through.

Run: uvicorn app:app --host 127.0.0.1 --port 8840 (nginx in front, see deploy/afh-website.nginx).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html as htmllib
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path

from fastapi import Body, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

import agents
import analytics
import errors
import people
import push
import store
import sync

log = logging.getLogger("afh.relay")
DB_PATH = Path(os.environ.get("AFH_RELAY_DB", "/var/lib/afh-relay/relay.db"))
STATIC = Path(__file__).parent / "static"
COOKIE = "afh_s"
DEV = os.environ.get("AFH_RELAY_DEV") == "1"  # local testing over plain http (an emulator can't keep Secure cookies there)
SESSION_DAYS = 90
MAX_BODY = 25 * 1024 * 1024
FIRST_BYTE_TIMEOUT = 90  # seconds for the computer to start answering
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s.]+(\.[^@\s.]+)+$")
# what a phone's request may carry to the computer, and what comes back
FORWARD_REQUEST = {"content-type", "accept", "last-event-id", "accept-language", "range"}
FORWARD_RESPONSE = {"content-type", "cache-control", "content-disposition", "content-range", "accept-ranges", "last-modified", "etag"}
# settings that decide who can reach the computer stay on the computer
BLOCKED = ("api/cloud", "api/remote")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
# The Android and iPhone apps run their own pages (https://localhost, capacitor://localhost) and call
# the API with a bearer token; no cookies cross origins, so nothing here works for other sites.
APP_ORIGINS = ["https://localhost", "capacitor://localhost", "ionic://localhost"] + (["http://localhost", "http://localhost:5173"] if DEV else [])
app.add_middleware(CORSMiddleware, allow_origins=APP_ORIGINS, allow_credentials=False, allow_methods=["*"],
                   allow_headers=["authorization", "content-type", "last-event-id", "accept"], max_age=86400)


# ---- storage --------------------------------------------------------------------------------


class ClosingConnection(sqlite3.Connection):
    """`with db() as con:` closes the connection at the end. A plain sqlite3 connection only commits there and
    stays open until it is collected; under load that kept hundreds open until the relay ran out of files."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None, factory=ClosingConnection)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, pw TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kind TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS computers (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL, token TEXT UNIQUE NOT NULL, created REAL NOT NULL,
                last_seen REAL, version TEXT);
            CREATE TABLE IF NOT EXISTS prefs (
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, key TEXT NOT NULL, value TEXT NOT NULL,
                PRIMARY KEY (user_id, key));
            CREATE TABLE IF NOT EXISTS push_tokens (
                token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                platform TEXT NOT NULL, created REAL NOT NULL, seen REAL NOT NULL);
        """)


def digest(token: str) -> str:
    """Tokens are stored hashed: a copy of the database can't sign anyone in."""
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)).split("$")[2], h)
    except ValueError:
        return False


# ---- rate limits ------------------------------------------------------------------------------

ATTEMPTS: dict[str, list[float]] = {}


def limited(key: str, most: int, window: float) -> bool:
    now = time.time()
    hits = [t for t in ATTEMPTS.get(key, []) if now - t < window]
    hits.append(now)
    ATTEMPTS[key] = hits
    if len(ATTEMPTS) > 20000:  # forget idle keys
        for k in [k for k, v in ATTEMPTS.items() if now - v[-1] > 3600]:
            ATTEMPTS.pop(k, None)
    return len(hits) > most


def client_ip(request: Request) -> str:
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "?")


def err(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


# ---- accounts ------------------------------------------------------------------------------


def new_session(con: sqlite3.Connection, user_id: str, kind: str) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    con.execute("INSERT INTO sessions VALUES (?,?,?,?,?)", (digest(token), user_id, kind, now, now + SESSION_DAYS * 86400))
    return token


def session_token(request: Request, cookie_only: bool = False) -> str:
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer ") and not cookie_only:
        return auth[7:].strip()
    return request.cookies.get(COOKIE) or ""


def current_user(request: Request, cookie_only: bool = False) -> sqlite3.Row | None:
    token = session_token(request, cookie_only)
    if not token:
        return None
    with db() as con:
        row = con.execute("SELECT u.*, s.expires, s.token AS sid FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
                          (digest(token),)).fetchone()
        if not row:
            return None
        if row["expires"] < time.time():
            con.execute("DELETE FROM sessions WHERE token = ?", (row["sid"],))
            return None
        if row["expires"] - time.time() < (SESSION_DAYS - 1) * 86400:  # slide: in use means signed in
            con.execute("UPDATE sessions SET expires = ? WHERE token = ?", (time.time() + SESSION_DAYS * 86400, row["sid"]))
        return row


def signed_in(user: sqlite3.Row, token: str, kind: str) -> JSONResponse:
    res = JSONResponse({"user": {"id": user["id"], "email": user["email"]}, **({"token": token} if kind != "web" else {})})
    if kind == "web":  # the website keeps it in an HttpOnly cookie, out of reach of page scripts
        res.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, secure=not DEV, samesite="lax", path="/")
    return res


def credentials(body: dict) -> tuple[str, str, str]:
    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")
    kind = body.get("kind") if body.get("kind") in ("desktop", "app") else "web"
    return email, password, kind


@app.post("/relay/api/signup")
def signup(request: Request, body: dict = Body(...)):
    email, password, kind = credentials(body)
    if limited("signup:" + client_ip(request), 8, 3600):
        return err("Too many new accounts from here - try again later", 429)
    if not EMAIL.match(email) or len(email) > 254:
        return err("Enter a valid email address")
    if len(password) < 8:
        return err("Use a password of at least 8 characters")
    if len(password) > 256:
        return err("That password is too long")
    with db() as con:
        if con.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            return err("There's already an account with that email - sign in instead", 409)
        uid = "u_" + secrets.token_hex(8)
        con.execute("INSERT INTO users VALUES (?,?,?,?)", (uid, email, hash_password(password), time.time()))
        token = new_session(con, uid, kind)
        user = con.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    log.info("signup %s", uid)
    return signed_in(user, token, kind)


@app.post("/relay/api/signin")
def signin(request: Request, body: dict = Body(...)):
    email, password, kind = credentials(body)
    if limited("signin:" + client_ip(request), 20, 600) or limited("signin:" + email, 10, 900):
        return err("Too many attempts - wait a few minutes", 429)
    with db() as con:
        user = con.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not user or not check_password(password, user["pw"]):
            return err("Wrong email or password", 401)
        token = new_session(con, user["id"], kind)
    return signed_in(user, token, kind)


@app.post("/relay/api/signout")
def signout(request: Request):
    token = session_token(request)
    if token:
        with db() as con:
            con.execute("DELETE FROM sessions WHERE token = ?", (digest(token),))
    res = JSONResponse({"ok": True})
    res.delete_cookie(COOKIE, path="/")
    return res


def computer_view(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["name"], "online": row["id"] in LINKS, "lastSeen": row["last_seen"], "version": row["version"]}


@app.get("/relay/api/me")
def me(request: Request):
    user = current_user(request)
    if not user:
        return err("Not signed in", 401)
    with db() as con:
        rows = con.execute("SELECT * FROM computers WHERE user_id = ? ORDER BY created", (user["id"],)).fetchall()
    return {"user": {"id": user["id"], "email": user["email"]}, "computers": [computer_view(r) for r in rows], "prefs": prefs_of(user["id"])}


# ---- the account's own choices ------------------------------------------------------------------------
#
# sync: Rafiq is one across the account's devices (the phone talks to the Rafiq on a computer of the account, and
# they share their model sign-ins), or each device keeps its own: then nothing of a computer's Rafiq reaches the
# phone through here, even on the same account.

PREFS = {"sync": True}


def prefs_of(uid: str) -> dict:
    with db() as con:
        rows = con.execute("SELECT key, value FROM prefs WHERE user_id = ?", (uid,)).fetchall()
    got = {r["key"]: json.loads(r["value"]) for r in rows if r["key"] in PREFS}
    return {**PREFS, **got}


def _owner(request: Request) -> str:
    """The account a request speaks for: a signed-in phone or website, or one of the account's computers."""
    user = current_user(request)
    if user:
        return user["id"]
    comp = current_computer(request)
    return comp["user_id"] if comp else ""


@app.get("/relay/api/prefs")
def get_prefs(request: Request):
    uid = _owner(request)
    if not uid:
        return err("Not signed in", 401)
    return prefs_of(uid)


@app.put("/relay/api/prefs")
def put_prefs(request: Request, body: dict = Body(default={})):
    uid = _owner(request)
    if not uid:
        return err("Not signed in", 401)
    with db() as con:
        for k, v in body.items():
            if k in PREFS and isinstance(v, type(PREFS[k])):
                con.execute("INSERT INTO prefs (user_id, key, value) VALUES (?, ?, ?) ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
                            (uid, k, json.dumps(v)))
    return prefs_of(uid)


@app.post("/relay/api/password")
def change_password(request: Request, body: dict = Body(...)):
    user = current_user(request)
    if not user:
        return err("Not signed in", 401)
    if limited("password:" + user["id"], 10, 900):
        return err("Too many attempts - wait a few minutes", 429)
    if not check_password(str(body.get("old") or ""), user["pw"]):
        return err("Your current password is wrong", 401)
    new = str(body.get("new") or "")
    if not 8 <= len(new) <= 256:
        return err("Use a password of at least 8 characters")
    with db() as con:
        con.execute("UPDATE users SET pw = ? WHERE id = ?", (hash_password(new), user["id"]))
        # every other sign-in ends; this one stays
        con.execute("DELETE FROM sessions WHERE user_id = ? AND token != ?", (user["id"], user["sid"]))
    return {"ok": True}


@app.post("/relay/api/account/delete")
async def delete_account(request: Request, body: dict = Body(...)):
    user = current_user(request)
    if not user:
        return err("Not signed in", 401)
    if not check_password(str(body.get("password") or ""), user["pw"]):
        return err("Wrong password", 401)
    with db() as con:
        ids = [r["id"] for r in con.execute("SELECT id FROM computers WHERE user_id = ?", (user["id"],))]
        people.forget_user(con, user["id"])
        sync.forget_user(con, user["id"])
        con.execute("DELETE FROM users WHERE id = ?", (user["id"],))
    for cid in ids:
        await drop_link(cid)
    log.info("account deleted %s", user["id"])
    res = JSONResponse({"ok": True})
    res.delete_cookie(COOKIE, path="/")
    return res


# ---- computers ---------------------------------------------------------------------------------


@app.post("/relay/api/computers")
def add_computer(request: Request, body: dict = Body(...)):
    """A desktop signs in once, then registers itself; its own token is what keeps it connected."""
    user = current_user(request)
    if not user:
        return err("Not signed in", 401)
    name = " ".join(str(body.get("name") or "My computer").split())[:60] or "My computer"
    with db() as con:
        if con.execute("SELECT COUNT(*) FROM computers WHERE user_id = ?", (user["id"],)).fetchone()[0] >= 20:
            return err("This account already has 20 computers - remove one first")
        cid = "c_" + secrets.token_hex(6)
        token = "afhc_" + secrets.token_urlsafe(32)
        con.execute("INSERT INTO computers (id, user_id, name, token, created) VALUES (?,?,?,?,?)", (cid, user["id"], name, digest(token), time.time()))
    return {"id": cid, "name": name, "token": token}


def owned(con: sqlite3.Connection, user: sqlite3.Row, cid: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM computers WHERE id = ? AND user_id = ?", (cid, user["id"])).fetchone()


@app.patch("/relay/api/computers/{cid}")
def rename_computer(cid: str, request: Request, body: dict = Body(...)):
    user = current_user(request)
    if not user:
        return err("Not signed in", 401)
    name = " ".join(str(body.get("name") or "").split())[:60]
    with db() as con:
        if not owned(con, user, cid):
            return err("No such computer", 404)
        if name:
            con.execute("UPDATE computers SET name = ? WHERE id = ?", (name, cid))
        return computer_view(con.execute("SELECT * FROM computers WHERE id = ?", (cid,)).fetchone())


@app.delete("/relay/api/computers/{cid}")
async def remove_computer(cid: str, request: Request):
    user = current_user(request)
    if not user:
        return err("Not signed in", 401)
    with db() as con:
        if not owned(con, user, cid):
            return err("No such computer", 404)
        con.execute("DELETE FROM computers WHERE id = ?", (cid,))
        sync.forget_device(con, user["id"], cid)
    await drop_link(cid)
    return {"ok": True}


@app.post("/relay/api/computer/forget")
async def forget_computer(request: Request):
    """A computer signing out of its account takes itself off the list (it only has its own token)."""
    token = session_token(request)
    with db() as con:
        comp = con.execute("SELECT id, user_id FROM computers WHERE token = ?", (digest(token),)).fetchone() if token else None
        if not comp:
            return err("Unknown computer", 401)
        con.execute("DELETE FROM computers WHERE id = ?", (comp["id"],))
        sync.forget_device(con, comp["user_id"], comp["id"])
    await drop_link(comp["id"])
    return {"ok": True}


# ---- linking a computer from the website -----------------------------------------------------------
# The desktop app never asks for the password: it starts a link, opens the website, the user signs in
# (or creates the account) there and approves, and the app picks up its computer token.

PAIRINGS: dict[str, dict] = {}
PAIR_SECONDS = 15 * 60
PAIR_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def pairing(code: str) -> dict | None:
    now = time.time()
    for k in [k for k, v in PAIRINGS.items() if now - v["created"] > PAIR_SECONDS]:
        PAIRINGS.pop(k, None)
    return PAIRINGS.get(code.strip().upper())


@app.post("/relay/api/link/start")
def link_start(request: Request, body: dict = Body(default={})):
    if limited("link:" + client_ip(request), 30, 3600):
        return err("Too many sign-in attempts from here - try again later", 429)
    code = "-".join("".join(secrets.choice(PAIR_ALPHABET) for _ in range(4)) for _ in range(2))
    poll = secrets.token_urlsafe(24)
    name = " ".join(str(body.get("name") or "My computer").split())[:60] or "My computer"
    PAIRINGS[code] = {"poll": poll, "name": name, "created": time.time(), "state": "waiting", "result": None}
    base = str(request.base_url).rstrip("/") if DEV else "https://" + (request.headers.get("host") or "agentflowharness.com")
    return {"code": code, "poll": poll, "url": f"{base}/account?link={code}", "expires": PAIR_SECONDS}


@app.get("/relay/api/link/poll")
def link_poll(poll: str):
    for code, p in list(PAIRINGS.items()):
        if hmac.compare_digest(p["poll"], poll):
            if time.time() - p["created"] > PAIR_SECONDS:
                PAIRINGS.pop(code, None)
                return err("The sign-in link expired - start again", 410)
            if p["state"] == "denied":
                PAIRINGS.pop(code, None)
                return err("Sign-in was cancelled in the browser", 410)
            if p["state"] == "approved":
                PAIRINGS.pop(code, None)  # the computer token is handed out once
                return p["result"]
            return JSONResponse({"waiting": True}, status_code=202)
    return err("Unknown or expired sign-in - start again", 410)


@app.get("/relay/api/link/{code}")
def link_info(code: str, request: Request):
    p = pairing(code)
    if not p or p["state"] != "waiting":
        return err("This link has expired. Start again from AFH on your computer.", 410)
    return {"name": p["name"], "expires": int(p["created"] + PAIR_SECONDS)}


@app.post("/relay/api/link/{code}/approve")
def link_approve(code: str, request: Request):
    user = current_user(request)
    if not user:  # or one of the account's own computers, setting up the user's agent on a server it just installed AFH on
        comp = current_computer(request)
        if comp:
            with db() as con:
                user = con.execute("SELECT * FROM users WHERE id = ?", (comp["user_id"],)).fetchone()
    if not user:
        return err("Sign in first", 401)
    p = pairing(code)
    if not p or p["state"] != "waiting":
        return err("This link has expired. Start again from AFH on your computer.", 410)
    with db() as con:
        if con.execute("SELECT COUNT(*) FROM computers WHERE user_id = ?", (user["id"],)).fetchone()[0] >= 20:
            return err("This account already has 20 computers - remove one first")
        cid = "c_" + secrets.token_hex(6)
        token = "afhc_" + secrets.token_urlsafe(32)
        con.execute("INSERT INTO computers (id, user_id, name, token, created) VALUES (?,?,?,?,?)", (cid, user["id"], p["name"], digest(token), time.time()))
    p.update(state="approved", result={"email": user["email"], "computer": {"id": cid, "name": p["name"], "token": token}})
    log.info("computer linked %s", cid)
    return {"ok": True, "computer": {"id": cid, "name": p["name"]}}


@app.post("/relay/api/link/{code}/deny")
def link_deny(code: str):
    p = pairing(code)
    if p and p["state"] == "waiting":
        p["state"] = "denied"
    return {"ok": True}


@app.get("/relay/api/health")
def health():
    return {"ok": True, "online": len(LINKS)}


# ---- the pipe: computer side ---------------------------------------------------------------


class Link:
    """One computer's open socket, and the requests waiting on it."""

    def __init__(self, ws: WebSocket, cid: str):
        self.ws, self.cid = ws, cid
        self.pending: dict[int, asyncio.Queue] = {}
        self.counter = 0
        self.lock = asyncio.Lock()

    def open(self) -> tuple[int, asyncio.Queue]:
        self.counter += 1
        q: asyncio.Queue = asyncio.Queue()
        self.pending[self.counter] = q
        return self.counter, q

    async def send(self, msg: dict) -> None:
        async with self.lock:
            await self.ws.send_text(json.dumps(msg, separators=(",", ":")))


LINKS: dict[str, Link] = {}


async def drop_link(cid: str) -> None:
    link = LINKS.pop(cid, None)
    if link:
        for q in link.pending.values():
            q.put_nowait({"t": "gone"})
        try:
            await link.ws.close(code=4403)
        except Exception:
            pass


@app.websocket("/relay/agent")
async def agent(ws: WebSocket):
    auth = ws.headers.get("authorization") or ""
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    with db() as con:
        comp = con.execute("SELECT * FROM computers WHERE token = ?", (digest(token),)).fetchone() if token else None
        if comp:
            version = (ws.headers.get("x-afh-version") or "")[:20]
            con.execute("UPDATE computers SET last_seen = ?, version = ? WHERE id = ?", (time.time(), version, comp["id"]))
    if not comp:
        await ws.close(code=4401)
        return
    await ws.accept()
    cid = comp["id"]
    old = LINKS.get(cid)
    if old:  # the same computer reconnected: the new socket wins
        await drop_link(cid)
    link = Link(ws, cid)
    LINKS[cid] = link
    log.info("computer online %s", cid)
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            kind = msg.get("t")
            if kind == "ping":
                await link.send({"t": "pong"})
                continue
            q = link.pending.get(msg.get("id"))
            if q is not None:
                q.put_nowait(msg)
    except (WebSocketDisconnect, RuntimeError, json.JSONDecodeError):
        pass
    finally:
        if LINKS.get(cid) is link:
            del LINKS[cid]
        for q in link.pending.values():
            q.put_nowait({"t": "gone"})
        with db() as con:
            con.execute("UPDATE computers SET last_seen = ? WHERE id = ?", (time.time(), cid))
        log.info("computer offline %s", cid)


# ---- the pipe: phone side --------------------------------------------------------------------


def page(title: str, text: str, status: int) -> HTMLResponse:
    html = (STATIC / "m" / "notice.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace("{{title}}", htmllib.escape(title)).replace("{{text}}", htmllib.escape(text)), status_code=status)


@app.api_route("/r/{cid}", methods=["GET"])
def computer_root(cid: str):
    return RedirectResponse(f"/r/{cid}/", status_code=307)


@app.api_route("/r/{cid}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy(cid: str, path: str, request: Request):
    navigating = request.method == "GET" and not path.startswith("api/") and "text/html" in (request.headers.get("accept") or "")
    user = current_user(request)
    if not user:
        return RedirectResponse("/account", status_code=303) if navigating else err("Sign in again", 401)
    with db() as con:
        comp = owned(con, user, cid)
    if not comp:
        return page("Not found", "This computer isn't on your account.", 404) if navigating else err("No such computer", 404)
    if path.startswith(BLOCKED) and request.method != "GET":
        return err("Change remote access settings on the computer itself", 403)
    if path.startswith("api/agent") and not prefs_of(user["id"])["sync"]:
        return err("Sync is off: this computer's Rafiq stays on the computer. Turn on Sync to use it here.", 403)
    if navigating and cid not in LINKS:
        return page(f"{comp['name']} is offline", "Open AFH on that computer and keep it signed in under Settings → Remote control. This page reconnects by itself.", 503)
    return await pipe(comp, request, path)


async def pipe(comp: sqlite3.Row, request: Request, path: str, peer: dict | None = None):
    """Send one request down a computer's socket and stream its answer back. `peer` names the computer that is
    asking, when it is one of the account's own (the receiving AFH is told, and decides what a peer may do)."""
    cid = comp["id"]
    link = LINKS.get(cid)
    if not link:
        return err(f"{comp['name']} is offline", 503)
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return err("That upload is too large", 413)
    body = await request.body()
    if len(body) > MAX_BODY:
        return err("That upload is too large", 413)
    rid, q = link.open()
    headers = {k: v for k, v in request.headers.items() if k.lower() in FORWARD_REQUEST}
    try:
        await link.send({"t": "req", "id": rid, "method": request.method, "path": "/" + path, "query": request.url.query,
                         "headers": headers, "body": base64.b64encode(body).decode() if body else "", **({"peer": peer} if peer else {})})
        first = await asyncio.wait_for(q.get(), FIRST_BYTE_TIMEOUT)
    except (asyncio.TimeoutError, RuntimeError, WebSocketDisconnect):
        link.pending.pop(rid, None)
        return err(f"{comp['name']} didn't answer", 504)
    if first.get("t") != "res":
        link.pending.pop(rid, None)
        return err(f"{comp['name']} went offline", 502)
    out_headers = {k: v for k, v in (first.get("headers") or {}).items() if k.lower() in FORWARD_RESPONSE}
    if "event-stream" in out_headers.get("content-type", "") or "x-afh-device" in out_headers.get("content-type", ""):
        out_headers["X-Accel-Buffering"] = "no"  # nginx: pass events (and a live screen) through as they come
    if first.get("end"):  # small answers come in one frame
        link.pending.pop(rid, None)
        return Response(base64.b64decode(first.get("body") or ""), status_code=int(first.get("status") or 502), headers=out_headers)

    async def stream():
        done = False
        try:
            while True:
                msg = await q.get()
                if msg.get("t") == "chunk":
                    yield base64.b64decode(msg.get("data") or "")
                elif msg.get("t") in ("end", "gone"):
                    done = True
                    break
        finally:
            link.pending.pop(rid, None)
            if not done and LINKS.get(cid) is link:  # the phone went away: stop the computer's side too
                try:
                    await link.send({"t": "cancel", "id": rid})
                except Exception:
                    pass

    return StreamingResponse(stream(), status_code=int(first.get("status") or 502), headers=out_headers)


# ---- AFH's own OAuth clients -----------------------------------------------------------------------
#
# Some apps (Google's Workspace servers) do not let a client register itself, so an agent needs a client that was
# registered by hand. AFH has one of its own, so a user only presses Connect and approves on the app's page. The
# client's secret lives here and nowhere else: an AFH on a user's computer sends the sign-in code (or a refresh
# token) here, the secret is added, the app's token endpoint is asked, and its answer goes straight back. Nothing
# of it is kept or logged. The sign-in itself happens between the user's browser and the app; the code can only
# come back to the user's own computer (a loopback address) and is bound to it by PKCE.


def _oauth_clients() -> dict:
    out: dict = {}
    try:
        raw = json.loads(os.environ.get("AFH_OAUTH_CLIENTS") or "{}")
    except ValueError:
        raw = {}
    if os.environ.get("AFH_GOOGLE_CLIENT_ID") and os.environ.get("AFH_GOOGLE_CLIENT_SECRET"):
        raw = {"google": {"client_id": os.environ["AFH_GOOGLE_CLIENT_ID"], "client_secret": os.environ["AFH_GOOGLE_CLIENT_SECRET"],
                          "token_endpoint": "https://oauth2.googleapis.com/token"}, **(raw if isinstance(raw, dict) else {})}
    for key, c in (raw if isinstance(raw, dict) else {}).items():
        if (isinstance(c, dict) and re.fullmatch(r"[a-z0-9-]{1,40}", str(key)) and c.get("client_id") and c.get("client_secret")
                and str(c.get("token_endpoint") or "").startswith("https://")):
            out[str(key)] = {"client_id": str(c["client_id"]), "client_secret": str(c["client_secret"]), "token_endpoint": str(c["token_endpoint"])}
    return out


OAUTH_CLIENTS = _oauth_clients()
OAUTH_KEEP = {"authorization_code": ("grant_type", "code", "redirect_uri", "code_verifier"), "refresh_token": ("grant_type", "refresh_token")}


@app.get("/relay/api/oauth/clients")
def oauth_clients():
    """The apps AFH has a client of its own for: the public id only."""
    return {"clients": {k: {"client_id": c["client_id"], "token_endpoint": c["token_endpoint"]} for k, c in OAUTH_CLIENTS.items()}}


@app.get("/relay/api/oauth/cb/{port}")
def oauth_way_back(port: int, request: Request):
    """Some apps only let a sign-in come back to an https address. This is one: it sends the browser straight on
    to the AFH on the user's own computer (a loopback port, nothing else), with the code as it came."""
    if not 1024 <= port <= 65535:
        return err("Not a port", 404)
    return RedirectResponse(f"http://127.0.0.1:{port}/callback" + (f"?{request.url.query}" if request.url.query else ""), status_code=302,
                            headers={"cache-control": "no-store", "referrer-policy": "no-referrer"})


# A sign-in started away from the computer (on the user's phone) cannot come back to a loopback address: the browser
# that holds the code is on the phone. So the computer names the sign-in it is waiting for (its `state`, a random
# value the app sends back untouched), and the app sends the browser here. The code goes down that computer's own
# line and nowhere else; nothing of it is kept or logged.
OAUTH_WAITING: dict[str, tuple[str, float]] = {}  # state → (computer id, until)
OAUTH_WAIT = 15 * 60
# An AFH with no account (a Rafiq on the user's own server, reached by its own line) has no line here to be handed
# the code down. It names the sign-in with a pickup secret of its own instead, and fetches what came back, once.
# The code is useless without the PKCE verifier, which never leaves that AFH.
OAUTH_PICKUP: dict[str, tuple[str, float]] = {}  # state → (sha-256 of the pickup secret, until)
OAUTH_HELD: dict[str, tuple[str, str, float]] = {}  # state → (what came back, sha-256 of the pickup secret, until)


def _sweep_oauth(now: float) -> None:
    for box in (OAUTH_WAITING, OAUTH_PICKUP):
        for k in [k for k, v in box.items() if v[1] < now]:
            box.pop(k, None)
    for k in [k for k, v in OAUTH_HELD.items() if v[2] < now]:
        OAUTH_HELD.pop(k, None)


@app.post("/relay/api/oauth/wait")
def oauth_wait(request: Request, body: dict = Body(default={})):
    me = current_computer(request)
    state = str(body.get("state") or "")
    if not 8 <= len(state) <= 512:
        return err("Not a sign-in", 400)
    now = time.time()
    _sweep_oauth(now)
    if not me:
        pickup = str(body.get("pickup") or "")
        if not 20 <= len(pickup) <= 200:
            return err("This computer is not on an AFH account", 401)
        if limited(f"oauthwait:{client_ip(request)}", 30, 60) or len(OAUTH_PICKUP) > 5000:
            return err("Too many sign-ins - wait a minute", 429)
        OAUTH_PICKUP[state] = (digest(pickup), now + OAUTH_WAIT)
        return {"ok": True, "pickup": True}
    if limited(f"oauthwait:{me['id']}", 60, 60):
        return err("Too many sign-ins - wait a minute", 429)
    OAUTH_WAITING[state] = (me["id"], now + OAUTH_WAIT)
    return {"ok": True}


@app.post("/relay/api/oauth/pickup")
def oauth_pickup(request: Request, body: dict = Body(default={})):
    """What came back for a sign-in named with a pickup secret: handed over once, then forgotten."""
    if limited(f"oauthpick:{client_ip(request)}", 120, 60):
        return err("Too many tries - wait a minute", 429)
    state, pickup = str(body.get("state") or ""), str(body.get("pickup") or "")
    _sweep_oauth(time.time())
    held = OAUTH_HELD.get(state)
    if held and pickup and hmac.compare_digest(held[1], digest(pickup)):
        OAUTH_HELD.pop(state, None)
        return {"query": held[0]}
    waiting = OAUTH_PICKUP.get(state)
    if waiting and pickup and hmac.compare_digest(waiting[0], digest(pickup)):
        return JSONResponse({"waiting": True}, status_code=202)
    return err("No such sign-in", 404)


@app.get("/relay/api/oauth/back")
async def oauth_back(request: Request):
    if limited(f"oauthback:{client_ip(request)}", 40, 60):
        return page("Too many tries", "Wait a minute, then start the sign-in again from AFH.", 429)
    state = str(request.query_params.get("state") or "")
    named = OAUTH_PICKUP.pop(state, None)
    if named and named[1] >= time.time():
        OAUTH_HELD[state] = (request.url.query[:8000], named[0], time.time() + 5 * 60)
        return page("Done", "You can close this page and go back to AFH: it finishes the sign-in by itself.", 200)
    cid, until = OAUTH_WAITING.get(state, ("", 0.0))
    if not cid or until < time.time():
        return page("This sign-in is not waiting any more", "Go back to AFH and press Connect again.", 404)
    with db() as con:
        comp = con.execute("SELECT * FROM computers WHERE id = ?", (cid,)).fetchone()
    if not comp or cid not in LINKS:
        return page("That computer went offline", "The sign-in was started for a computer that is not connected now. Open AFH there and press Connect again.", 503)
    OAUTH_WAITING.pop(str(request.query_params.get("state")), None)
    answer = await pipe(comp, request, "api/connectors/back")
    answer.headers["cache-control"] = "no-store"
    answer.headers["referrer-policy"] = "no-referrer"
    return answer


def way_back_ok(uri: str, request: Request) -> bool:
    """Where a sign-in code may have been sent: the user's own computer (a loopback address), or one of this
    server's own two ways back to it (the https page that forwards to a loopback port, and the page that hands a
    sign-in started on the phone to the computer that waits for it). Never anywhere else."""
    if re.fullmatch(r"http://(127\.0\.0\.1|localhost)(:\d{1,5})?/[A-Za-z0-9/_-]{0,80}", uri):
        return True
    hosts = {"agentflowharness.com", "www.agentflowharness.com", str(request.headers.get("host") or "").lower()}
    m = re.fullmatch(r"https://([a-z0-9.-]{1,80})(:\d{1,5})?/relay/api/oauth/(back|cb/\d{4,5})", uri)
    return bool(m and m.group(1) in hosts)


@app.post("/relay/api/oauth/{key}/token")
async def oauth_token(key: str, request: Request):
    from urllib.parse import parse_qsl

    c = OAUTH_CLIENTS.get(key)
    if not c:
        return err("AFH has no client of its own for that app", 404)
    if limited(f"oauth:{client_ip(request)}", 90, 60):
        return err("Too many sign-ins from here; wait a minute", 429)
    body = await request.body()
    if len(body) > 16384:
        return err("That is not a token request", 413)
    form = dict(parse_qsl(body.decode("utf-8", "replace")))
    keep = OAUTH_KEEP.get(form.get("grant_type") or "")
    if not keep:
        return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)
    send = {k: form[k] for k in keep if form.get(k)}
    if send["grant_type"] == "authorization_code" and not way_back_ok(send.get("redirect_uri") or "", request):
        return JSONResponse({"error": "invalid_request", "error_description": "The sign-in must come back to the user's own computer"}, status_code=400)
    send.update(client_id=c["client_id"], client_secret=c["client_secret"])
    try:
        r = await fwd_client().post(c["token_endpoint"], data=send, headers={"accept": "application/json"})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": "temporarily_unavailable", "error_description": f"The app's sign-in server did not answer ({type(exc).__name__})"}, status_code=502)
    return Response(r.content, status_code=r.status_code, media_type="application/json", headers={"cache-control": "no-store"})


# ---- the pipe: one of the account's computers asking another ---------------------------------------
#
# A thread on one computer hands a task to another AFH on the same account (afh/engine/peers.py: the `agent`
# tool). The asking computer proves itself with its own token, the one that keeps its socket open, and can
# reach nothing but /api/peer/ on the other one: far less than the account's owner on a phone, who gets the
# whole app. The receiving AFH learns which computer asked and has its own switch for taking tasks at all.


PEER_PATH = re.compile(r"info|profile|screen|pulse|device(/stream)?|chat(/(message|file|call|stop|move|memory|routine|trigger|channel|models|model|vault|people|apps|companion|react|compact|reset|health|login|answer/[A-Za-z0-9_]{1,64}))?|tasks(/[A-Za-z0-9_]{1,64}(/(message|stop|move|answer|file))?)?|move/[A-Za-z0-9_]{1,64}")


def current_computer(request: Request) -> sqlite3.Row | None:
    token = session_token(request)
    if not token.startswith("afhc_"):
        return None
    with db() as con:
        return con.execute("SELECT * FROM computers WHERE token = ?", (digest(token),)).fetchone()


# ---- phone notifications (push.py) ------------------------------------------------------------------------

PUSH_PHONES = 20  # push tokens one account keeps: the oldest go first


@app.post("/relay/api/push/token")
def push_register(request: Request, body: dict = Body(...)):
    """A phone signed in to the account hands over its push token (again at every start: the same one is kept once)."""
    user = current_user(request)
    if not user:
        return err("Not signed in", 401)
    token = str(body.get("token") or "").strip()
    platform = "ios" if body.get("platform") == "ios" else "android"
    if not 20 <= len(token) <= 4096:
        return err("Not a push token")
    now = time.time()
    with db() as con:
        con.execute("INSERT INTO push_tokens VALUES (?,?,?,?,?) ON CONFLICT(token) DO UPDATE SET user_id = excluded.user_id, platform = excluded.platform, seen = excluded.seen",
                    (token, user["id"], platform, now, now))
        extra = [r["token"] for r in con.execute("SELECT token FROM push_tokens WHERE user_id = ? ORDER BY seen DESC LIMIT -1 OFFSET ?", (user["id"], PUSH_PHONES))]
        for t in extra:
            con.execute("DELETE FROM push_tokens WHERE token = ?", (t,))
    return {"ok": True, "ready": push.ready()}


@app.post("/relay/api/push/forget")
def push_forget(request: Request, body: dict = Body(...)):
    """The phone signed out, or switched its notifications off."""
    user = current_user(request)
    if not user:
        return err("Not signed in", 401)
    with db() as con:
        con.execute("DELETE FROM push_tokens WHERE token = ? AND user_id = ?", (str(body.get("token") or ""), user["id"]))
    return {"ok": True}


@app.get("/relay/api/push")
def push_state(request: Request):
    """For a computer's settings: whether this server can notify phones, and how many of the account's phones take them."""
    me = current_computer(request)
    if not me:
        return err("This computer is not on an AFH account", 401)
    with db() as con:
        n = con.execute("SELECT COUNT(*) AS n FROM push_tokens WHERE user_id = ?", (me["user_id"],)).fetchone()["n"]
    return {"ready": push.ready(), "phones": n}


@app.post("/relay/api/push")
async def push_send(request: Request, body: dict = Body(...)):
    """A computer notifies its account's phones: {title, body, kind}. The words go to the phones and are not kept."""
    me = current_computer(request)
    if not me:
        return err("This computer is not on an AFH account", 401)
    if limited(f"push:{me['id']}", 240, 3600):
        return err("Too many notifications - wait a little", 429)
    title, text = str(body.get("title") or "AFH"), str(body.get("body") or "")
    if not text.strip():
        return err("Nothing to say")
    if not push.ready():
        return err("Notifications are not set up on this AFH server", 503)
    with db() as con:
        rows = [dict(r) for r in con.execute("SELECT token, platform FROM push_tokens WHERE user_id = ?", (me["user_id"],))]
    kind = body.get("kind") if body.get("kind") in ("message", "ask", "test") else "message"
    try:
        sent, gone = await push.send(rows, title, text, {"kind": kind, "computer": me["id"]})
    except Exception as exc:  # noqa: BLE001 - Google's answer is not the computer's problem
        log.warning("push: %s", type(exc).__name__)
        return err("Couldn't reach the notification service", 502)
    if gone:
        with db() as con:
            for t in gone:
                con.execute("DELETE FROM push_tokens WHERE token = ?", (t,))
    return {"sent": sent, "phones": len(rows) - len(gone)}


@app.get("/relay/api/peers")
def peers(request: Request):
    me = current_computer(request)
    if not me:
        return err("This computer is not on an AFH account", 401)
    with db() as con:
        rows = con.execute("SELECT * FROM computers WHERE user_id = ? AND id != ? ORDER BY created", (me["user_id"], me["id"])).fetchall()
    return {"me": {"id": me["id"], "name": me["name"]}, "computers": [computer_view(r) for r in rows]}


@app.api_route("/relay/api/peer/{cid}/{path:path}", methods=["GET", "POST"])
async def peer(cid: str, path: str, request: Request):
    me = current_computer(request)
    if not me:
        return err("This computer is not on an AFH account", 401)
    # the user's own mouse and keys on their agent's browser come many a second: their own, wider allowance
    if limited(f"peer-device:{me['id']}", 3000, 60) if path == "device" else limited(f"peer:{me['id']}", 600, 60):
        return err("Too many requests between your computers - wait a minute", 429)
    with db() as con:
        comp = con.execute("SELECT * FROM computers WHERE id = ? AND user_id = ?", (cid, me["user_id"])).fetchone()
    if not comp or comp["id"] == me["id"]:
        return err("No such computer on your account", 404)
    if not PEER_PATH.fullmatch(path):  # nothing that could be read as another path on the computer ("../sessions")
        return err("Not something one computer can ask another", 404)
    return await pipe(comp, request, "api/peer/" + path, peer={"id": me["id"], "name": me["name"]})


# ---- a trigger's link: anything may open it, and it wakes that computer's agent ----------------------
#
# The agent on a computer can wait on a private link (afh/engine/triggers.py, kind "hook"): a service's webhook, a
# script or a phone shortcut opens it, and the agent is woken with what was sent. No account is asked for: the long
# random key in the address is the permission, and all it can do is reach /api/hook/<key> on that one computer,
# which knows its own keys and answers 404 for any other. Small bodies only, and not many a minute.

HOOK_KEY = re.compile(r"[A-Za-z0-9_-]{16,80}")
HOOK_BODY = 64 * 1024


@app.api_route("/relay/hook/{cid}/{key}", methods=["GET", "POST"])
async def hook(cid: str, key: str, request: Request):
    if not HOOK_KEY.fullmatch(key) or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", cid):
        return err("No such link", 404)
    if limited(f"hook:{cid}", 60, 60) or limited(f"hook-ip:{client_ip(request)}", 120, 60):
        return err("Too many calls to this link - wait a minute", 429)
    if int(request.headers.get("content-length") or 0) > HOOK_BODY or len(await request.body()) > HOOK_BODY:
        return err("Too much to send to this link (64 KB at most)", 413)
    with db() as con:
        comp = con.execute("SELECT * FROM computers WHERE id = ?", (cid,)).fetchone()
    if not comp:
        return err("No such link", 404)
    return await pipe(comp, request, "api/hook/" + key)


# ---- chat on the website: a pass-through to model providers and the web ------------------------
#
# Browsers can't call most model APIs (no CORS) or read other sites, so the web chat sends those
# requests here with the target in X-AFH-Target. The relay forwards them as they are and streams the
# answer back; keys and messages pass through and are never stored or logged. Only for signed-in
# accounts, only to public https addresses.

FWD_DROP = {"host", "cookie", "origin", "referer", "content-length", "connection", "accept-encoding", "user-agent", "te",
            "upgrade", "priority", "x-real-ip", "x-forwarded-for", "x-forwarded-proto", "x-forwarded-host", "x-afh-target", "x-afh-ua"}
FWD_RESPONSE = {"content-type", "cache-control", "retry-after", "x-request-id", "location"}
FWD_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
_fwd_client = None


def fwd_client():
    global _fwd_client
    if _fwd_client is None:
        import httpx
        _fwd_client = httpx.AsyncClient(timeout=httpx.Timeout(connect=20, read=300, write=60, pool=20), follow_redirects=False,
                                        limits=httpx.Limits(max_connections=200, max_keepalive_connections=40))
    return _fwd_client


async def public_host(host: str, port: int) -> bool:
    """Every address the name resolves to is on the public internet (not this server or a private network)."""
    import ipaddress
    import socket
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return False
    addrs = {ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos}
    return bool(addrs) and all(a.is_global for a in addrs)


@app.api_route("/relay/api/fwd", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def forward(request: Request):
    from urllib.parse import urlsplit
    user = current_user(request, cookie_only=True)  # Authorization here is the provider's key, not ours
    if not user:
        return err("Sign in again", 401)
    if limited(f"fwd:{user['id']}", 1500, 3600):
        return err("Too many requests through AFH this hour. Try again later.", 429)
    target = request.headers.get("x-afh-target") or ""
    u = urlsplit(target)
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        return err("Only https addresses can be reached", 400)
    if not await public_host(u.hostname, u.port or 443):
        return err(f"{u.hostname} can't be reached from AFH", 400)
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return err("That request is too large", 413)
    body = await request.body()
    if len(body) > MAX_BODY:
        return err("That request is too large", 413)
    headers = {k: v for k, v in request.headers.items() if k.lower() not in FWD_DROP and not k.lower().startswith("sec-")}
    headers["user-agent"] = request.headers.get("x-afh-ua") or FWD_UA
    headers["accept-encoding"] = "identity"  # bytes go straight through, so ask for them plain
    client = fwd_client()
    import httpx
    try:
        req = client.build_request(request.method, target, headers=headers, content=body or None)
        res = await client.send(req, stream=True)
    except httpx.TimeoutException:
        return err(f"{u.hostname} didn't answer in time", 504)
    except httpx.HTTPError:
        return err(f"Couldn't reach {u.hostname}", 502)
    out = {k: v for k, v in res.headers.items() if k.lower() in FWD_RESPONSE}
    out["X-Accel-Buffering"] = "no"
    out["Cache-Control"] = "no-store"
    out["X-AFH-Fwd"] = "1"  # the provider's own answer, not the relay's

    async def stream():
        try:
            async for chunk in res.aiter_raw():
                yield chunk
        except httpx.HTTPError:
            pass
        finally:
            await res.aclose()

    return StreamingResponse(stream(), status_code=res.status_code, headers=out)


# ---- assets for the notice pages; accounts themselves live on the website (/account) ------------


@app.get("/m")
@app.get("/m/")
def mobile_index():
    return RedirectResponse("/account", status_code=301)


@app.get("/m/{name}")
def mobile_file(name: str):
    f = STATIC / "m" / name
    if not re.fullmatch(r"[\w.-]+", name) or not f.is_file() or name == "notice.html":
        return err("Not found", 404)
    return FileResponse(f, headers={"Cache-Control": "no-cache"})


# ---- the owner's numbers (website/admin.html) ---------------------------------------------------

ADMINS = {e.strip().lower() for e in os.environ.get("AFH_ADMINS", "").split(",") if e.strip()}
INGEST_EVERY = 300  # seconds between reads of the access log


@app.on_event("startup")
async def start_analytics() -> None:
    async def loop() -> None:
        while True:
            try:
                await asyncio.to_thread(analytics.ingest)
            except Exception:
                log.exception("analytics: reading the access log failed")
            await asyncio.sleep(INGEST_EVERY)

    app.state.analytics = asyncio.create_task(loop())


@app.get("/relay/api/admin/stats")
async def admin_stats(request: Request, days: int = 30):
    user = current_user(request)
    if not user or user["email"].lower() not in ADMINS:
        return err("Not found", 404)
    try:
        await asyncio.to_thread(analytics.ingest)  # up to the minute
    except Exception:
        log.exception("analytics: reading the access log failed")
    data = await asyncio.to_thread(analytics.stats, max(1, min(days, 365)))
    week = time.time() - 7 * 86400
    with db() as con:
        one = lambda q, *a: con.execute(q, a).fetchone()[0]  # noqa: E731
        data["accounts"] = {
            "users": one("SELECT COUNT(*) FROM users"),
            "usersWeek": one("SELECT COUNT(*) FROM users WHERE created >= ?", week),
            "computers": one("SELECT COUNT(*) FROM computers"),
            "computersWeek": one("SELECT COUNT(*) FROM computers WHERE last_seen >= ?", week),
            "online": len(LINKS),
            "phones": one("SELECT COUNT(*) FROM sessions WHERE kind = 'app' AND expires > ?", time.time()),
            "versions": [{"key": r[0] or "?", "n": r[1]} for r in con.execute(
                "SELECT version, COUNT(*) FROM computers WHERE last_seen >= ? GROUP BY version ORDER BY 2 DESC", (week,))],
        }
    return data


# ---- for AI agents: a read-only MCP server and a site search (agents.py) -------------------------

MCP_MAX_BODY = 256 * 1024


@app.post("/mcp")
async def mcp(request: Request):
    if limited("mcp:" + client_ip(request), 600, 3600):
        return JSONResponse(agents.rpc_error(None, -32000, "Too many requests; try again later."), status_code=429)
    raw = await request.body()
    if len(raw) > MCP_MAX_BODY:
        return JSONResponse(agents.rpc_error(None, -32600, "Request too large"), status_code=413)
    try:
        msg = json.loads(raw)
    except ValueError:
        return JSONResponse(agents.rpc_error(None, -32700, "Parse error"), status_code=400)
    if isinstance(msg, list):
        out = [r for r in (await asyncio.to_thread(agents.handle_rpc, m) for m in msg[:50]) if r is not None]
        return JSONResponse(out) if out else Response(status_code=202)
    out = await asyncio.to_thread(agents.handle_rpc, msg)
    return JSONResponse(out) if out is not None else Response(status_code=202)


@app.api_route("/mcp", methods=["GET", "DELETE"])
async def mcp_other() -> Response:
    # stateless: no server-sent stream and no session to end
    return Response(status_code=405, headers={"Allow": "POST"})


@app.api_route("/.well-known/search", methods=["GET", "POST", "QUERY"])
async def site_search(request: Request, q: str = "", limit: int = 8) -> Response:
    if limited("search:" + client_ip(request), 300, 600):
        return Response("Too many searches; try again in a few minutes.\n", status_code=429, media_type="text/plain")
    if not q and request.method != "GET":  # QUERY/POST with the query as text or {"q": …}
        body = (await request.body())[:4096].decode("utf-8", "replace")
        try:
            q = str((json.loads(body) or {}).get("q", ""))
        except (ValueError, AttributeError):
            q = body
    q = " ".join(q.split())[:300]
    headers = {"Accept-Query": "text/plain, application/json", "Cache-Control": "no-cache"}
    if not q:
        return Response("# Search for agents\n\nAsk with `GET /.well-known/search?q=your+question`. Every page is also listed in "
                        "https://agentflowharness.com/llms.txt.\n", status_code=400, media_type="text/markdown; charset=utf-8", headers=headers)
    text = await asyncio.to_thread(agents.search_markdown, q, limit)
    return Response(text, media_type="text/markdown; charset=utf-8", headers=headers)


# ---- error reports from AFH apps that turned them on (errors.py, website/admin.html → Errors) ----

REPORTS_MAX_BODY = 1024 * 1024


@app.post("/relay/api/reports")
async def receive_reports(request: Request):
    if limited("reports:" + client_ip(request), 120, 3600):
        return err("Too many reports; try again later", 429)
    raw = await request.body()
    if len(raw) > REPORTS_MAX_BODY:
        return err("Too large", 413)
    try:
        items = (json.loads(raw) or {}).get("reports")
    except (ValueError, AttributeError):
        return err("Bad request")
    if not isinstance(items, list) or not items:
        return err("No reports")
    accepted = await asyncio.to_thread(errors.ingest, items[:50])
    return {"accepted": accepted}


def admin(request: Request) -> bool:
    user = current_user(request)
    return bool(user and user["email"].lower() in ADMINS)


@app.get("/relay/api/admin/errors")
async def admin_errors(request: Request, days: int = 14, status: str = "", kind: str = "", q: str = "", version: str = "", sort: str = "recent"):
    if not admin(request):
        return err("Not found", 404)
    return await asyncio.to_thread(errors.overview, days, status, kind, q[:100], version[:40], sort)


@app.get("/relay/api/admin/errors/{fp}")
async def admin_error(request: Request, fp: str):
    if not admin(request):
        return err("Not found", 404)
    found = await asyncio.to_thread(errors.issue, fp)
    return found if found else err("No such issue", 404)


@app.patch("/relay/api/admin/errors/{fp}")
async def admin_error_update(request: Request, fp: str, body: dict = Body(...)):
    if not admin(request):
        return err("Not found", 404)
    found = await asyncio.to_thread(errors.update, fp, body.get("status"), body.get("note"))
    return found if found else err("No such issue", 404)


@app.delete("/relay/api/admin/errors/{fp}")
async def admin_error_delete(request: Request, fp: str):
    if not admin(request):
        return err("Not found", 404)
    return {"deleted": await asyncio.to_thread(errors.delete, fp)}


init_db()
analytics.init_db()
errors.init_db()
store.install(app, db=db, current_user=current_user, digest=digest, limited=limited, client_ip=client_ip, admins=ADMINS, data_dir=DB_PATH.parent)
people.install(app, db=db, current_computer=current_computer, err=err, limited=limited, links=LINKS,
               base=lambda request: str(request.base_url).rstrip("/") if DEV else "https://" + (request.headers.get("host") or "agentflowharness.com"))
sync.install(app, db=db, owner=_owner, current_computer=current_computer, err=err, limited=limited, links=LINKS, prefs=prefs_of)
