"""A line of its own to a Rafiq on the user's server: no AFH account, no AFH server in between.

The Rafiq on a server (agent_install.py) listens on 127.0.0.1:8850 there and nowhere else. A line is an SSH
tunnel from this computer to that port (``ssh -N -L``, with this computer's key, the one the install put
there) and a key of that AFH's own API (devapi.py) that the install made for this computer. Everything the
Rafiq page asks then goes down the tunnel to the server's own /api/agent, as if the page were open there.

A line is kept in agent.json (``lines``): where (user@host, port), its key, and a name. Its id is
``line:<user@host[:port]>``, which peers.home() can hold like a computer id.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import socket
import subprocess
import sys
import time
from typing import Any, AsyncIterator

import httpx

log = logging.getLogger("afh.line")

PREFIX = "line:"
REMOTE_PORT = 8850
_tunnels: dict[str, tuple[subprocess.Popen, int]] = {}
_locks: dict[str, asyncio.Lock] = {}


class LineError(Exception):
    pass


def _file():
    from . import peers

    return peers._agent_file()


def _data() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def lines() -> list[dict]:
    rows = _data().get("lines")
    return [r for r in rows if isinstance(r, dict) and str(r.get("id") or "").startswith(PREFIX) and r.get("key")] if isinstance(rows, list) else []


def public(row: dict) -> dict:
    return {k: row.get(k) for k in ("id", "host", "port", "name", "added", "version")}


def line_id(host: str, port: int) -> str:
    return PREFIX + host + (f":{port}" if int(port or 22) != 22 else "")


def _server(lid: str) -> str:
    """The server a line id points at, without who signs in there: line:root@h and line:afh@h reach the same Rafiq."""
    rest = lid[len(PREFIX):] if lid.startswith(PREFIX) else lid
    return rest.rpartition("@")[2].lower()


def find(lid: str) -> dict | None:
    rows = lines()
    exact = next((r for r in rows if r["id"] == lid), None)
    if exact or not lid.startswith(PREFIX):
        return exact
    # Rafiq's home came from another device (Sync: the phone's line is root@server, this computer's own is afh@server):
    # the same server is the same Rafiq, so this computer's own line to it is the one to use
    same = [r for r in rows if _server(r["id"]) == _server(lid)]
    return same[0] if len(same) == 1 else None


def add(host: str, port: int, key: str, name: str, version: str = "") -> dict:
    from . import agent_install

    host = agent_install._target(host)
    row = {"id": line_id(host, port), "host": host, "port": int(port or 22), "key": key, "name": (name or host.partition("@")[2])[:60],
           "added": int(time.time() * 1000), **({"version": version} if version else {})}
    data = _data()
    data["lines"] = [r for r in data.get("lines") or [] if isinstance(r, dict) and r.get("id") != row["id"]] + [row]
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return row


def remove(lid: str) -> None:
    close(lid)
    data = _data()
    data["lines"] = [r for r in data.get("lines") or [] if isinstance(r, dict) and r.get("id") != lid]
    _file().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def close(lid: str) -> None:
    got = _tunnels.pop(lid, None)
    if got and got[0].poll() is None:
        got[0].kill()


def close_all() -> None:
    for lid in list(_tunnels):
        close(lid)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


async def tunnel(row: dict) -> int:
    """The local port of this line's tunnel, opened (or opened again) when needed."""
    from . import agent_install

    lid = row["id"]
    lock = _locks.setdefault(lid, asyncio.Lock())
    async with lock:
        got = _tunnels.get(lid)
        if got and got[0].poll() is None and await asyncio.to_thread(_open, got[1]):
            return got[1]
        close(lid)
        exe = agent_install._ssh_exe()
        if not exe:
            raise LineError("No SSH client on this computer. On Windows: Settings → System → Optional features → OpenSSH Client.")
        port = _free_port()
        args = [exe, "-N", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=15",
                "-o", "ServerAliveInterval=20", "-o", "ServerAliveCountMax=3", "-L", f"127.0.0.1:{port}:127.0.0.1:{REMOTE_PORT}",
                "-p", str(int(row.get("port") or 22)), agent_install._target(row["host"])]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=flags)
        for _ in range(100):
            if proc.poll() is not None:
                err = (proc.stderr.read() or b"").decode("utf-8", "replace") if proc.stderr else ""
                raise LineError(agent_install._why(err) if err.strip() else "The SSH line to the server closed")
            if await asyncio.to_thread(_open, port):
                _tunnels[lid] = (proc, port)
                return port
            await asyncio.sleep(0.2)
        proc.kill()
        raise LineError("The server didn't answer in 20 seconds. Is it on?")


async def request(row: dict, method: str, path: str, body: Any = None, timeout: float = 40.0, raw: bool = False) -> Any:
    """One request to the Rafiq at the far end of the line. Its errors come back as LineError, in its own words."""
    port = await tunnel(row)
    headers = {"authorization": f"Bearer {row['key']}", "x-afh-via": "line"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10)) as client:
            r = await client.request(method, f"http://127.0.0.1:{port}{path}", json=body if method != "GET" else None, headers=headers)
    except httpx.HTTPError as exc:
        close(row["id"])
        raise LineError(f"Lost the line to {row.get('name') or row['host']} ({type(exc).__name__}). Trying again opens it again.") from None
    if r.status_code == 401:
        raise LineError(f"{row.get('name') or row['host']} doesn't know this computer's key any more (was Rafiq installed again?). Connect it again.")
    if r.status_code >= 400:
        try:
            why = r.json().get("error")
        except ValueError:
            why = ""
        raise LineError(str(why or f"{row.get('name') or row['host']} answered {r.status_code}"))
    if raw:
        return r.content, r.headers.get("content-type", "application/octet-stream")
    return r.json() if r.content else {}


async def stream(row: dict, path: str) -> AsyncIterator[bytes]:
    port = await tunnel(row)
    async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
        async with client.stream("GET", f"http://127.0.0.1:{port}{path}", headers={"authorization": f"Bearer {row['key']}", "x-afh-via": "line"}) as r:
            if r.status_code != 200:
                raise LineError(f"{row.get('name') or row['host']} answered {r.status_code}")
            async for part in r.aiter_bytes():
                yield part


PATHS = {"view": ("GET", "/api/agent/chat"), "screen": ("GET", "/api/agent/screen"), "pulse": ("GET", "/api/agent/pulse"),
         "device": ("POST", "/api/agent/device")}


async def agent_call(row: dict, what: str, body: dict, rid: str = "") -> dict:
    """peers.agent_call for a Rafiq at the end of a line: the same requests, to that AFH's own Rafiq page API."""
    from . import peers

    if what == "send":
        attach = [*(body.get("attach") or []), *peers._to_attach(body.get("files") or [])]
        return await request(row, "POST", "/api/agent/chat/send", {"text": body.get("text"), **({"attach": attach} if attach else {}),
                                                                   **({"voice": True} if body.get("voice") else {})}, timeout=120 if attach else 30)
    if what == "file" and body.get("at") is not None:
        return await request(row, "POST", "/api/agent/file/piece", body, timeout=90)
    if what == "file":
        data, mime = await request(row, "GET", "/api/agent/file?" + httpx.QueryParams({"path": body.get("path") or "", **({"full": 1} if body.get("full") else {})}).__str__(),
                                   raw=True, timeout=60)
        return {"data": base64.b64encode(data).decode("ascii"), "mime": mime.split(";")[0]}
    if what == "answer":
        return await request(row, "POST", f"/api/agent/chat/answer/{rid}", body)
    if what in PATHS:
        method, path = PATHS[what]
        return await request(row, method, path, body if method == "POST" else None, timeout=25)
    return await request(row, "POST", f"/api/agent/chat/{what}", body, timeout=150 if what in ("compact", "reset", "apps") else 60)


async def status(row: dict) -> dict:
    """Is the Rafiq at the end of this line there: its name, its state, its version."""
    try:
        p = await request(row, "GET", "/api/agent/pulse", timeout=15)
        return {**public(row), "online": True, "state": p.get("state"), "agentName": p.get("name")}
    except LineError as exc:
        return {**public(row), "online": False, "error": str(exc)}
