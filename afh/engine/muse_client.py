"""A client for Meta's Muse (muse.ai) the way its own web app talks to it, for the Muse (web) provider.

Muse keeps each user's agent on a VM of its own. The web app reaches it through Meta's gateway
(``wss://hatch.metaaivm.com/v1/noise``) with an end-to-end encrypted channel (Noise_XX_25519_AESGCM_SHA256)
and, inside it, small HTTP-like requests to the agent's daemon (``POST /chat/stream``, ``POST /chat/subscribe``…).
This module does the same with the user's own muse.ai sign-in (its cookies):

1. ``https://muse.ai`` names the VM (``gatewayUrl`` + ``vmName`` in the page);
2. ``/api/hatch/token`` gives a short-lived gateway token for it;
3. the Noise handshake (a new key pair each time, nothing kept), then requests and streamed answers.

Every AFH conversation is its own Muse side chat (a new ``session_id``), never the user's Main chat.
Nothing here is written to disk; cookies and tokens are never logged.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets
import uuid
from typing import Any, AsyncIterator
from urllib.parse import quote

import httpx
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

log = logging.getLogger("afh.muse")

SITE = "https://muse.ai"
GATEWAY = "wss://hatch.metaaivm.com/v1/noise"
APP_ID = "hatch-web"
APP_VERSION = "2"
PROTOCOL = b"Noise_XX_25519_AESGCM_SHA256"
CHUNK = 65489
CAPABILITIES = ["chat_cancel", "delta_stream"]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"


class MuseError(Exception):
    def __init__(self, message: str, code: str = "muse", status: int = 0):
        super().__init__(message)
        self.code = code
        self.status = status


# ---- protobuf, just what the gateway's envelopes need --------------------------------------------------

def _varint(n: int) -> bytes:
    n &= (1 << 64) - 1
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _key(field: int, wire: int) -> bytes:
    return _varint(field << 3 | wire)


def pb_int(field: int, n: int) -> bytes:
    return _key(field, 0) + _varint(n)


def pb_bytes(field: int, b: bytes | str) -> bytes:
    if isinstance(b, str):
        b = b.encode("utf-8")
    return _key(field, 2) + _varint(len(b)) + b


def pb_read(b: bytes) -> list[tuple[int, Any]]:
    """[(field, value)]: ints for varints, bytes for length-delimited fields."""
    out: list[tuple[int, Any]] = []
    i = 0
    while i < len(b):
        k = 0
        s = 0
        while True:
            x = b[i]
            i += 1
            k |= (x & 0x7F) << s
            s += 7
            if x < 0x80:
                break
        field, wire = k >> 3, k & 7
        if wire == 0:
            v = 0
            s = 0
            while True:
                x = b[i]
                i += 1
                v |= (x & 0x7F) << s
                s += 7
                if x < 0x80:
                    break
            out.append((field, v))
        elif wire == 2:
            n = 0
            s = 0
            while True:
                x = b[i]
                i += 1
                n |= (x & 0x7F) << s
                s += 7
                if x < 0x80:
                    break
            out.append((field, b[i:i + n]))
            i += n
        elif wire == 1:
            out.append((field, b[i:i + 8]))
            i += 8
        elif wire == 5:
            out.append((field, b[i:i + 4]))
            i += 4
        else:
            raise MuseError(f"bad protobuf wire type {wire}", "protocol")
    return out


def _first(fields: list[tuple[int, Any]], n: int, default: Any = None) -> Any:
    return next((v for f, v in fields if f == n), default)


def _signed(n: int) -> int:
    return n - (1 << 64) if n >= 1 << 63 else n


# ---- Noise_XX_25519_AESGCM_SHA256 (initiator) ----------------------------------------------------------

def _hkdf(ck: bytes, ikm: bytes) -> tuple[bytes, bytes]:
    temp = hmac.new(ck, ikm, hashlib.sha256).digest()
    one = hmac.new(temp, b"\x01", hashlib.sha256).digest()
    two = hmac.new(temp, one + b"\x02", hashlib.sha256).digest()
    return one, two


def _nonce(n: int) -> bytes:
    return b"\x00\x00\x00\x00" + n.to_bytes(8, "big")


def _pub(k: X25519PrivateKey) -> bytes:
    return k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


class Cipher:
    def __init__(self, key: bytes | None = None):
        self.aes = AESGCM(key) if key else None
        self.n = 0

    def encrypt(self, ad: bytes, data: bytes) -> bytes:
        if self.aes is None:
            return data
        out = self.aes.encrypt(_nonce(self.n), data, ad)
        self.n += 1
        return out

    def decrypt(self, ad: bytes, data: bytes) -> bytes:
        if self.aes is None:
            return data
        out = self.aes.decrypt(_nonce(self.n), data, ad)
        self.n += 1
        return out


class Handshake:
    """The initiator side of Noise XX, as muse.ai's web app runs it."""

    def __init__(self) -> None:
        h = PROTOCOL.ljust(32, b"\x00") if len(PROTOCOL) <= 32 else hashlib.sha256(PROTOCOL).digest()
        self.ck = h
        self.h = h
        self.c = Cipher()
        self.mix_hash(b"")  # empty prologue
        self.e: X25519PrivateKey | None = None
        self.re = b""
        self.rs = b""

    def mix_hash(self, data: bytes) -> None:
        self.h = hashlib.sha256(self.h + data).digest()

    def mix_key(self, ikm: bytes) -> None:
        self.ck, k = _hkdf(self.ck, ikm)
        self.c = Cipher(k)

    def encrypt_and_hash(self, data: bytes) -> bytes:
        out = self.c.encrypt(self.h, data)
        self.mix_hash(out)
        return out

    def decrypt_and_hash(self, data: bytes) -> bytes:
        out = self.c.decrypt(self.h, data)
        self.mix_hash(data)
        return out

    def message1(self) -> bytes:
        self.e = X25519PrivateKey.generate()
        epub = _pub(self.e)
        self.mix_hash(epub)
        payload = pb_bytes(1, secrets.token_bytes(32))  # the freshness nonce the web app sends
        return epub + self.encrypt_and_hash(payload)

    def read2(self, msg: bytes) -> bytes:
        if len(msg) < 96:
            raise MuseError("The gateway's handshake answer is too short", "protocol")
        assert self.e is not None
        self.re = msg[:32]
        self.mix_hash(self.re)
        self.mix_key(self.e.exchange(X25519PublicKey.from_public_bytes(self.re)))
        self.rs = self.decrypt_and_hash(msg[32:80])
        self.mix_key(self.e.exchange(X25519PublicKey.from_public_bytes(self.rs)))
        return self.decrypt_and_hash(msg[80:])  # the VM's attestation: not needed to talk to it

    def message3(self) -> bytes:
        s = X25519PrivateKey.generate()  # like the web app: a new static key for every connection
        first = self.encrypt_and_hash(_pub(s))
        self.mix_key(s.exchange(X25519PublicKey.from_public_bytes(self.re)))
        return first + self.encrypt_and_hash(b"")

    def split(self) -> tuple[Cipher, Cipher]:
        one, two = _hkdf(self.ck, b"")
        return Cipher(one), Cipher(two)


# ---- the frames inside the channel -----------------------------------------------------------------------

def request_frame(stream_id: int, verb: str, path: str, headers: list[tuple[str, str]], body: bytes, end: bool = True) -> bytes:
    req = (pb_bytes(1, verb) + pb_bytes(2, path) + b"".join(pb_bytes(3, pb_bytes(1, k) + pb_bytes(2, v)) for k, v in headers)
           + (pb_bytes(4, body) if body else b"") + (pb_int(5, 1) if end else b""))
    frame = pb_int(1, stream_id) + pb_bytes(2, req)
    return pb_bytes(2, frame)  # ServiceRequest{service: DAEMON (0, the default), payload: frame}


def chunks(payload: bytes) -> list[bytes]:
    cid = int.from_bytes(secrets.token_bytes(8), "little") & ((1 << 63) - 1)
    parts = [payload[i:i + CHUNK] for i in range(0, len(payload), CHUNK)] or [b""]
    total = len(parts)
    return [pb_int(1, cid) + pb_int(2, i) + pb_int(3, total) + pb_bytes(4, p) for i, p in enumerate(parts)]


class Assembler:
    def __init__(self) -> None:
        self.parts: dict[int, dict] = {}

    def push(self, frame: bytes) -> bytes | None:
        f = pb_read(frame)
        cid, idx, total, payload = _first(f, 1, 0), _first(f, 2, 0), _first(f, 3, 1) or 1, _first(f, 4, b"")
        if total == 1:
            return payload
        slot = self.parts.setdefault(cid, {"total": total, "chunks": {}})
        slot["chunks"][idx] = payload
        if len(slot["chunks"]) < slot["total"]:
            return None
        del self.parts[cid]
        return b"".join(slot["chunks"][i] for i in range(total))


def read_service_frame(payload: bytes) -> dict:
    inner = _first(pb_read(payload), 1, b"")  # ServiceResponse.payload
    f = pb_read(inner)
    out: dict[str, Any] = {"stream": _signed(_first(f, 1, 0))}
    if (resp := _first(f, 3)) is not None:
        r = pb_read(resp)
        out.update(kind="response", status=_first(r, 1, 0),
                   headers={pb_read(h)[0][1].decode().lower(): _first(pb_read(h), 2, b"").decode() for n, h in r if n == 2},
                   body=_first(r, 3, b""), end=bool(_first(r, 4, 0)))
    elif (chunk := _first(f, 4)) is not None:
        c = pb_read(chunk)
        out.update(kind="body", body=_first(c, 1, b""), end=bool(_first(c, 2, 0)))
    elif (reset := _first(f, 5)) is not None:
        r = pb_read(reset)
        out.update(kind="reset", code=_first(r, 1, 0), reason=(_first(r, 2, b"") or b"").decode("utf-8", "replace"))
    else:
        out["kind"] = "other"
    return out


# ---- the account and the gateway ------------------------------------------------------------------------

_GATEWAY_URL = re.compile(r'gatewayUrl\\?"\s*:\s*\\?"(wss://[0-9a-z.\-]+\.metaaivm\.com/?)')
_VM_NAME = re.compile(r'vmName\\?"\s*:\s*\\?"([0-9a-f\-]{8,64})')


def cookie_header(jar: list[list[str]]) -> str:
    return "; ".join(f"{n}={v}" for n, v, *_ in jar if n and v)


async def find_vm(client: httpx.AsyncClient) -> dict:
    """Which VM is this account's agent on (the web app reads it from the page it is served)."""
    r = await client.get(f"{SITE}/thread/new", headers={"Accept": "text/html"})
    if r.status_code in (401, 403) or "/login" in str(r.url):
        raise MuseError("Your muse.ai sign-in has ended. Sign in at muse.ai in your browser, then connect again.", "auth", r.status_code)
    gw = _GATEWAY_URL.search(r.text)
    name = _VM_NAME.search(r.text)
    if not gw or not name:
        raise MuseError("muse.ai didn't say which Muse is yours. Open muse.ai in your browser once (so your Muse is set up), then try again.",
                        "no_vm", r.status_code)
    return {"gatewayUrl": gw.group(1), "vmName": name.group(1)}


async def gateway_token(client: httpx.AsyncClient, vm: dict) -> dict:
    r = await client.post(f"{SITE}/api/hatch/token", json={"vmAddress": vm["gatewayUrl"], "vmName": vm["vmName"]})
    if r.status_code in (401, 403):
        raise MuseError("Your muse.ai sign-in has ended. Sign in at muse.ai in your browser, then connect again.", "auth", r.status_code)
    if r.status_code >= 400:
        raise MuseError(f"muse.ai refused a connection to your Muse ({r.status_code}).", "token", r.status_code)
    j = r.json()
    if not isinstance(j, dict) or not j.get("token"):
        raise MuseError("muse.ai gave no connection token.", "token", r.status_code)
    return {"token": str(j["token"]), "notary": str(j.get("notary_token") or "")}


async def wake_vm(client: httpx.AsyncClient, vm: dict, retry: int = 0) -> None:
    """Wake the account's Muse when it is asleep (the gateway answers 502 then), as muse.ai's page does."""
    try:
        await client.post(f"{SITE}/api/hatch/vm/wake", json={"vm_id": vm["vmName"], "retry_count": retry, "wake_trigger": "reconnect"},
                          timeout=10)
    except httpx.HTTPError as exc:
        log.info("muse wake: %s", type(exc).__name__)


WAKE_WAITS = (2, 3, 5, 8, 12, 15)  # seconds between tries while the Muse wakes up


def http_client(jar: list[list[str]], user_agent: str = UA) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(30.0), follow_redirects=True,
                             headers={"Cookie": cookie_header(jar), "User-Agent": user_agent or UA, "Origin": SITE, "Referer": SITE + "/",
                                      # muse.ai's API answers 403 to anything that doesn't say it comes from its own page
                                      "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"})


class Connection:
    """One open, encrypted channel to the user's Muse."""

    def __init__(self, ws, send: Cipher, recv: Cipher):
        self.ws = ws
        self.send_c = send
        self.recv_c = recv
        self.next_stream = 1
        self.streams: dict[int, asyncio.Queue] = {}
        self.asm = Assembler()
        self.reader: asyncio.Task | None = None
        self.closed = False
        self.lock = asyncio.Lock()

    @classmethod
    async def open(cls, jar: list[list[str]], user_agent: str = UA) -> "Connection":
        import websockets

        async with http_client(jar, user_agent) as client:
            vm = await find_vm(client)
            for attempt in range(len(WAKE_WAITS) + 1):
                tok = await gateway_token(client, vm)
                params = [("vm_id", vm["vmName"]), ("auth_token", tok["token"])]
                if tok["notary"]:
                    params.append(("notary_token", tok["notary"]))
                params += [("app_id", APP_ID), ("app_version", APP_VERSION), ("request_id", str(uuid.uuid4()))]
                url = GATEWAY + "?" + "&".join(f"{k}={quote(v, safe='')}" for k, v in params)
                try:
                    ws = await websockets.connect(url, origin=SITE, user_agent_header=user_agent or UA, max_size=None, open_timeout=20,
                                                  ping_interval=20)
                    break
                except Exception as exc:  # noqa: BLE001 - never echo the address: it carries the token
                    code = getattr(getattr(exc, "response", None), "status_code", 0) or 0
                    if code in (401, 403):
                        raise MuseError("Your Muse refused the connection (its sign-in has ended). Connect Muse (web) again.", "auth", 401) from None
                    if code == 429:
                        raise MuseError("Muse is limiting connections from this account for now. Try again in a little while.", "limit", 429) from None
                    if code in (502, 503, 504) and attempt < len(WAKE_WAITS):  # asleep: wake it, as the page does
                        await wake_vm(client, vm, attempt)
                        await asyncio.sleep(WAKE_WAITS[attempt])
                        continue
                    raise MuseError(f"Couldn't reach your Muse ({type(exc).__name__}{f' {code}' if code else ''}).", "connect", code) from None
        hs = Handshake()
        try:
            await ws.send(hs.message1())
            hs.read2(await asyncio.wait_for(ws.recv(), 20))
            await ws.send(hs.message3())
        except Exception as exc:  # noqa: BLE001
            await ws.close()
            raise MuseError(f"The secure handshake with your Muse failed ({type(exc).__name__}).", "handshake") from None
        send, recv = hs.split()
        conn = cls(ws, send, recv)
        conn.reader = asyncio.get_running_loop().create_task(conn._read())
        return conn

    async def _read(self) -> None:
        try:
            async for msg in self.ws:
                if isinstance(msg, str):
                    continue
                whole = self.asm.push(self.recv_c.decrypt(b"", msg))
                if whole is None:
                    continue
                frame = read_service_frame(whole)
                q = self.streams.get(frame["stream"])
                if q is not None:
                    q.put_nowait(frame)
        except Exception as exc:  # noqa: BLE001
            log.info("muse channel closed: %s", type(exc).__name__)
        finally:
            self.closed = True
            for q in self.streams.values():
                q.put_nowait({"kind": "reset", "code": -1, "reason": "connection closed"})

    async def request(self, verb: str, path: str, body: Any = None) -> AsyncIterator[dict]:
        """Send one request; yields the response head, then its body chunks, until the end."""
        if self.closed:
            raise MuseError("The connection to your Muse closed.", "closed")
        data = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = [("Content-Type", "application/json"), ("x-request-id", str(uuid.uuid4())), ("x-app-id", APP_ID),
                   ("Accept-Language", "en-US"), ("Accept-Encoding", "identity")]
        async with self.lock:
            sid = self.next_stream
            self.next_stream += 1
            q: asyncio.Queue = asyncio.Queue()
            self.streams[sid] = q
            for part in chunks(request_frame(sid, verb, path, headers, data)):
                await self.ws.send(self.send_c.encrypt(b"", part))
        try:
            while True:
                frame = await q.get()
                yield frame
                if frame["kind"] == "reset" or frame.get("end"):
                    return
        finally:
            self.streams.pop(sid, None)

    async def call(self, verb: str, path: str, body: Any = None, timeout: float = 60) -> Any:
        """A request whose whole answer is wanted at once (JSON)."""
        head: dict = {}
        parts: list[bytes] = []

        async def run() -> None:
            async for f in self.request(verb, path, body):
                if f["kind"] == "response":
                    head.update(f)
                    parts.append(f.get("body") or b"")
                elif f["kind"] == "body":
                    parts.append(f["body"])
                elif f["kind"] == "reset":
                    raise MuseError(f"Muse stopped the request: {f.get('reason') or f.get('code')}", "reset")

        await asyncio.wait_for(run(), timeout)
        raw = b"".join(parts)
        if (head.get("headers") or {}).get("content-encoding", "identity") not in ("identity", ""):
            raise MuseError("Muse answered in a compressed form AFH can't read.", "encoding")
        if int(head.get("status") or 0) >= 400:
            raise MuseError(f"Muse answered {head.get('status')}: {raw[:300].decode('utf-8', 'replace')}", "http", int(head.get("status") or 0))
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            return raw.decode("utf-8", "replace")

    async def close(self) -> None:
        self.closed = True
        try:
            await self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        if self.reader:
            self.reader.cancel()


def parse_events(buf: bytearray) -> list[dict]:
    """Complete JSON events out of a stream buffer (newline-separated, or SSE ``data:`` lines); the rest stays."""
    out = []
    while True:
        i = buf.find(b"\n")
        if i < 0:
            break
        line = bytes(buf[:i]).strip()
        del buf[:i + 1]
        if line.startswith(b"data:"):
            line = line[5:].strip()
        if not line or not line.startswith(b"{"):
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out
