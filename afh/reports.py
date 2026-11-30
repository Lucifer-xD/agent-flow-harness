"""Error reports: what broke, sent to AFH's developer so it can be fixed, only if the user turned it on.

Off until the user says yes (Settings → Report a bug → Send error reports, or the one-time question).
A report says what broke and where, never what the user was working on:

  sent      the app version and system, the error and its stack (AFH's own code and its libraries),
            for a model call the provider's kind, host, model, status and its error reply, and the
            last few things AFH did (event names and tool names only)
  never     prompts, replies, code, file contents, keys, tokens, cookies, emails, your paths or names

What counts: a bug in AFH (an exception), a model that answered something it shouldn't (a 5xx, an
unexpected 4xx, a broken stream, an empty reply), the window or the backend crashing, and errors in
the app's own pages. What doesn't: the answers everyone knows, like a usage or rate limit, an
expired sign-in, a wrong key, a dropped connection or a thread too long for the model.

Reports wait in ~/.afh/reports/queue.jsonl (the desktop app adds its crashes there too) and go to
the AFH server in the background. Turning reports off empties the queue.
"""
from __future__ import annotations

import asyncio
import collections
import hashlib
import json
import logging
import os
import platform
import re
import sys
import sysconfig
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import __version__, store
from .bugreport import scrub as scrub_secrets

log = logging.getLogger("afhreports")  # not under "afh": its own failures must never report themselves
URL = os.environ.get("AFH_REPORTS_URL", "https://agentflowharness.com/relay/api/reports")
SEND_EVERY = 60.0  # seconds between sends while there is something to send
BATCH = 20
MAX_QUEUE = 300
DAILY_CAP = 300  # reports per day from one computer, so a loop can't flood anyone
PER_KIND_HOUR = 5  # the same problem at most this often an hour; the rest only adds to its count
PKG = Path(__file__).resolve().parent  # .../afh

_lock = threading.Lock()
_crumbs: collections.deque = collections.deque(maxlen=25)
_seen: dict[str, list[float]] = {}  # fingerprint -> send times this hour
_held: collections.Counter = collections.Counter()  # fingerprint -> repeats not sent yet
_sent_today: list[float] = []
_busy = threading.local()


def folder() -> Path:
    return store.AFH_DIR / "reports"


def queue_path() -> Path:
    return folder() / "queue.jsonl"


def enabled() -> bool | None:
    """True / False once the user chose; None while they haven't been asked."""
    try:
        value = (store.load_settings().get("reports") or {}).get("errors")
    except Exception:
        return False
    return value if isinstance(value, bool) else None


def install_id() -> str:
    """A random id for this computer's AFH, so the server can count how many installs see a problem."""
    p = folder() / "install-id"
    try:
        value = p.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[0-9a-f]{32}", value):
            return value
    except OSError:
        pass
    value = uuid.uuid4().hex
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(value, encoding="utf-8")
    except OSError:
        pass
    return value


# ---- privacy ------------------------------------------------------------------------------------

_HOME = str(Path.home())
_USER = os.environ.get("USERNAME") or os.environ.get("USER") or ""
_PRIVATE = [
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}(?:\.[A-Za-z0-9_\-]*)?"), "<jwt>"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "<email>"),
    (re.compile(r"(?i)\b(authorization|proxy-authorization|x-api-key|api-key|x-goog-api-key)(\"?\s*[:=]\s*\"?)(?:(?:Bearer|Basic|Token)\s+)?[^\s\"',;]+"), r"\1\2•••"),
    (re.compile(r"(?i)\b(cookie|set-cookie)(\"?\s*[:=]\s*\"?)[^\"\n]+"), r"\1\2•••"),  # every cookie on the line
    (re.compile(r"(?i)(__Secure-[\w.\-]+|session[-_]?token|access[-_]?token|refresh[-_]?token|id[-_]?token)(\"?\s*[:=]\s*\"?)[^\"\s&,;]+"), r"\1\2•••"),
    (re.compile(r"\b(sk-ant|sk-proj|sk|gsk|xai|ghp|gho|github_pat|glpat|hf|AIza)[-_][A-Za-z0-9_\-]{10,}"), r"\1-•••"),
    (re.compile(r"\b[0-9a-f]{40,}\b"), "<hex>"),
]
# an absolute path keeps only its last part: "C:\code\shop\pay.py" -> "<path>\pay.py"
_WIN_PATH = re.compile(r"\b[A-Za-z]:[\\/](?:[^\\/:*?\"<>|\r\n]+[\\/])*([^\\/:*?\"<>|\r\n\s'\",;)]*)")
_UNIX_PATH = re.compile(r"(?<![\w:/.])/(?:home|Users|root|tmp|private|var|mnt|srv|opt|workspace|data|media|Volumes)/(?:[^\s'\",;:)]+/)*([^\s'\",;:)/]*)")


def scrub(text: Any, limit: int = 4000) -> str:
    """A message or reply with nothing personal left in it."""
    s = str(text or "")
    s = _WIN_PATH.sub(lambda m: "<path>\\" + m.group(1) if m.group(1) else "<path>", s)
    s = _UNIX_PATH.sub(lambda m: "<path>/" + m.group(1) if m.group(1) else "<path>", s)
    if _HOME and len(_HOME) > 3:  # what's left of the home folder (a path in some other shape)
        s = s.replace(_HOME, "~").replace(_HOME.replace("\\", "/"), "~")
    if _USER and len(_USER) > 2:
        s = re.sub(rf"(?i)\b{re.escape(_USER)}\b", "<user>", s)
    s = scrub_secrets(s)
    for pattern, repl in _PRIVATE:
        s = pattern.sub(repl, s)
    return s if len(s) <= limit else s[:limit] + f" … ({len(s) - limit:,} more characters)"


_STDLIB = sorted({str(Path(x)).replace("\\", "/") for x in (sysconfig.get_paths().get("stdlib"), sysconfig.get_paths().get("platstdlib"),
                                                           os.path.dirname(os.__file__)) if x}, key=len, reverse=True)


def _frame_file(filename: str) -> tuple[str, bool]:
    """(where, open-source code) for a stack frame: AFH's own files and libraries keep their names."""
    p = filename.replace("\\", "/")
    pkg = str(PKG).replace("\\", "/")
    if p.startswith(pkg + "/"):
        return "afh/" + p[len(pkg) + 1:], True
    for mark in ("/site-packages/", "/dist-packages/"):
        if mark in p:
            return "site-packages/" + p.split(mark, 1)[1], True
    for lib in _STDLIB:  # Python's own library: "python/json/__init__.py"
        if lib and p.lower().startswith(lib.lower() + "/"):
            return "python/" + p[len(lib) + 1:], True
    if "/lib/python" in p.lower() or "/python3" in p.lower() and "/lib/" in p.lower():
        return "python/" + p.rsplit("/", 1)[-1], True
    if p.startswith("<"):
        return p, False
    return "<path>/" + p.rsplit("/", 1)[-1], False


def stack(exc: BaseException) -> list[dict]:
    frames = []
    for f in traceback.extract_tb(exc.__traceback__)[-30:]:
        where, ours = _frame_file(f.filename)
        frames.append({"file": where, "line": f.lineno, "function": f.name, **({"code": (f.line or "")[:200]} if ours else {})})
    return frames


def exception_info(exc: BaseException) -> dict:
    chain, e, seen = [], exc, 0
    while e is not None and seen < 4:
        chain.append({"type": type(e).__module__.replace("builtins", "").strip(".") + ("." if type(e).__module__ != "builtins" else "") + type(e).__name__,
                      "message": scrub(str(e), 1500), "stack": stack(e)})
        e, seen = e.__cause__ or (None if e.__suppress_context__ else e.__context__), seen + 1
    return {"type": chain[0]["type"], "message": chain[0]["message"], "stack": chain[0]["stack"], "causes": chain[1:]}


def _normal(text: str) -> str:
    """The same problem with different numbers, ids or quoted values gets the same fingerprint."""
    t = re.sub(r"<[a-z]+>|'[^']*'|\"[^\"]*\"", "_", str(text or "").lower())
    t = re.sub(r"\b[0-9a-f]{8,}\b|\d+", "N", t)
    return " ".join(t.split())[:160]


def fingerprint(*parts: Any) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:20]


# ---- what happened just before ------------------------------------------------------------------

_CRUMB_SKIP = re.compile(r"\.delta$|^session\.(text|reasoning)\.(started|ended)$|^(usage|heartbeat|files?\.)")


def crumb(ev: dict) -> None:
    """Engine events, kept as names (and tool names) only, so a report shows the steps that led to it."""
    t = ev.get("type") or ""
    if not t or _CRUMB_SKIP.search(t):
        return
    d = ev.get("data") or {}
    keep = {k: d[k] for k in ("name", "finish", "attempt", "kind", "mode") if isinstance(d.get(k), (str, int, bool))}
    err = d.get("error")
    if isinstance(err, dict):
        keep["error"] = str(err.get("type") or "")[:60]
    _crumbs.append({"t": int(time.time() * 1000), "type": t[:80], **keep})


# ---- making a report ----------------------------------------------------------------------------

def _system() -> dict:
    try:
        settings = store.load_settings()
        ui = settings.get("ui") or {}
        appearance = settings.get("appearance") or {}
    except Exception:
        ui, appearance = {}, {}
    return {
        "version": __version__,
        "build": "frozen" if getattr(sys, "frozen", False) else "source",
        "os": f"{platform.system()} {platform.release()} ({platform.version()})"[:120],
        "arch": platform.machine(),
        "python": platform.python_version(),
        "language": str(ui.get("language") or "")[:8],
        "interface": str(appearance.get("interface") or "")[:20],
    }


def report(kind: str, title: str, fp: str, **fields: Any) -> None:
    """Queue one report, if reports are on and this one isn't a repeat beyond the hourly allowance."""
    if getattr(_busy, "on", False) or enabled() is not True:
        return
    _busy.on = True
    try:
        now = time.time()
        with _lock:
            times = [t for t in _seen.get(fp, []) if now - t < 3600]
            if len(times) >= PER_KIND_HOUR:
                _held[fp] += 1
                _seen[fp] = times
                return
            today = [t for t in _sent_today if now - t < 86400]
            if len(today) >= DAILY_CAP:
                return
            times.append(now)
            _seen[fp] = times
            today.append(now)
            _sent_today[:] = today
            repeats = _held.pop(fp, 0)
        item = {"id": uuid.uuid4().hex, "time": int(now * 1000), "install": install_id(), "kind": kind,
                "title": scrub(title, 200), "fingerprint": fp, "count": 1 + repeats, "app": _system(),
                "breadcrumbs": list(_crumbs)[-20:], **fields}
        _append([item])
    except Exception:
        log.debug("could not queue a report", exc_info=True)
    finally:
        _busy.on = False


def _append(items: list[dict]) -> None:
    q = queue_path()
    q.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        lines = q.read_text(encoding="utf-8").splitlines() if q.exists() else []
        lines += [json.dumps(i, ensure_ascii=False) for i in items]
        q.write_text("\n".join(lines[-MAX_QUEUE:]) + "\n", encoding="utf-8")


def exception(exc: BaseException, where: str = "", **context: Any) -> None:
    info = exception_info(exc)
    ours = next((f for f in reversed(info["stack"]) if f["file"].startswith("afh/")), info["stack"][-1] if info["stack"] else {})
    fp = fingerprint("exception", info["type"], ours.get("file"), ours.get("function"), _normal(info["message"])[:60])
    report("exception", f"{info['type'].rsplit('.', 1)[-1]}: {info['message'][:140]}", fp, exception=info,
           context={"where": scrub(where, 200), **{k: scrub(v, 300) for k, v in context.items() if v not in (None, "")}})


# what a model's error reply looks like when it is the usual story, not a problem in AFH or the provider
_EXPECTED = re.compile(
    r"rate.?limit|too many requests|quota|usage.?limit|insufficient_quota|exceeded your current|billing|credit|payment|"
    r"resource.?exhausted|overloaded_error|capacity|plan (limit|allows)|upgrade (your|to)|limit (reached|resets)|try again (in|after|later)|"
    r"invalid.?(api.?)?key|incorrect api key|api key not valid|unauthori[sz]ed|authentication|not logged in|session expired|sign in|log in again|"
    r"context.?length|context window|too long|maximum context|prompt is too long|message_length_exceeds|reduce the length|"
    r"content.?(policy|filter|management)|safety|blocked|moderation", re.I)
_EXPECTED_STATUS = {401, 402, 429}


def expected(ev: dict) -> bool:
    kind = ev.get("kind")
    status = ev.get("status")
    text = f"{ev.get('message') or ''} {ev.get('response') or ''}"
    if kind in ("auth", "blocked", "aborted"):
        return True
    if kind == "network":  # the user's connection; a broken certificate setup is still worth knowing
        return "securely" not in (ev.get("message") or "")
    if status in _EXPECTED_STATUS:
        return True
    if status == 529:  # Anthropic "overloaded": the provider is busy, nothing to fix
        return True
    return bool(_EXPECTED.search(text))


def provider_error(provider: Any, model: Any, ev: dict, *, attempt: int = 1, final: bool = True, elapsed_ms: int | None = None,
                   streamed: bool = False) -> None:
    """A model call that ended in something it shouldn't have."""
    if expected(ev):
        return
    cfg = getattr(provider, "config", None)
    pkind = str(getattr(cfg, "kind", "") or type(provider).__name__)
    base = str(getattr(cfg, "base_url", "") or "")
    host = urlsplit(base).hostname or ""
    if host in ("localhost", "127.0.0.1", "::1") or re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host or "x") or host.endswith((".local", ".lan", ".internal")):
        host = "<local>"
    mid = str(getattr(model, "id", "") or "")
    pid = str(getattr(cfg, "id", "") or "")
    status = ev.get("status")
    ekind = ev.get("kind") or "error"
    message = scrub(ev.get("message") or "", 1500)
    headers = {k: scrub(v, 200) for k, v in (ev.get("headers") or {}).items()}
    for k in ("requestId", "request_id"):
        if ev.get(k):
            headers["request-id"] = scrub(ev[k], 120)
    fp = fingerprint("provider", pkind, host, status, ekind, _normal(message)[:80])
    what = f"HTTP {status}" if status else {"stream": "broken stream", "network": "connection", "empty": "empty reply"}.get(ekind, ekind)
    report("provider", f"{pkind} {what}: {message[:120] or '(no message)'}", fp,
           provider={"kind": pkind, "id": pid if pid in _KNOWN_IDS else "", "host": host, "model": scrub(mid, 120), "status": status,
                     "errorKind": ekind, "message": message, "response": scrub(ev.get("response") or "", 3000), "headers": headers,
                     "attempt": attempt, "final": final, "streamed": streamed, **({"elapsedMs": elapsed_ms} if elapsed_ms is not None else {})})


# provider ids that are the catalog's own names (a custom provider's id is the user's name for it: left out)
_KNOWN_IDS: set[str] = set()


def learn_provider_ids(ids) -> None:
    _KNOWN_IDS.update(str(i) for i in ids if i)


def client_error(data: dict) -> None:
    """An error in the app's own pages (web/), sent by the page through the local API."""
    msg = scrub(data.get("message") or "", 1500)
    kind = str(data.get("type") or "")
    msg = re.sub(r"^Uncaught (\(in promise\) )?", "", msg)  # the browser's prefix, and the type the title already has
    if kind and msg.startswith(kind + ": "):
        msg = msg[len(kind) + 2:]
    src = str(data.get("source") or "")
    src = re.sub(r"^https?://[^/]+", "", src).split("?")[0][:200]
    frames = []
    for line in str(data.get("stack") or "").splitlines()[:30]:
        line = re.sub(r"https?://(127\.0\.0\.1|localhost)(:\d+)?", "", line)
        frames.append(scrub(line.strip(), 300))
    top = next((f for f in frames if "/js/" in f), src)
    fp = fingerprint("client", _normal(msg)[:80], re.sub(r":\d+:\d+", "", top)[:120])
    report("client", f"{scrub(data.get('type') or 'Error', 60)}: {msg[:140]}", fp,
           client={"type": scrub(data.get("type") or "Error", 60), "message": msg, "source": src, "line": data.get("line"), "column": data.get("column"),
                   "stack": frames, "view": scrub(data.get("view") or "", 100), "userAgent": scrub(data.get("userAgent") or "", 200)})


# ---- engine logging: any error AFH logs with its stack becomes a report --------------------------

class _Handler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        if not record.exc_info or not record.exc_info[1] or getattr(_busy, "on", False):
            return
        exc = record.exc_info[1]
        if isinstance(exc, (asyncio.CancelledError, KeyboardInterrupt, SystemExit)):
            return
        if record.name == "asyncio" and isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            # Windows' event loop logs a connection the other side closed (a browser tab, a dropped stream) as an
            # error; nothing failed in AFH, and it was the most frequent "bug" in the reports.
            return
        try:
            exception(exc, where=f"{record.name}: {record.getMessage()[:160]}")
        except Exception:
            pass


_handler = _Handler(level=logging.ERROR)


def install_logging() -> None:
    for name in ("afh", "uvicorn.error", "asyncio"):
        lg = logging.getLogger(name)
        if _handler not in lg.handlers:
            lg.addHandler(_handler)


# ---- sending ------------------------------------------------------------------------------------

def clear() -> None:
    with _lock:
        try:
            queue_path().unlink()
        except OSError:
            pass


def pending() -> list[dict]:
    q = queue_path()
    if not q.exists():
        return []
    out = []
    for line in q.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("kind"):
            out.append(item)
    return out


def _finish(item: dict) -> dict:
    """Reports the desktop app wrote (crashes) come in raw: give them the same shape and privacy."""
    if item.get("install") and item.get("app"):
        return item
    raw = item
    message = scrub(raw.get("message") or "", 3000)
    fp = raw.get("fingerprint") or fingerprint("crash", raw.get("kind"), _normal(raw.get("reason") or message)[:80])
    return {"id": raw.get("id") or uuid.uuid4().hex, "time": raw.get("time") or int(time.time() * 1000), "install": install_id(),
            "kind": "crash", "title": scrub(raw.get("title") or "The app crashed", 200), "fingerprint": fp, "count": 1,
            "app": {**_system(), **{k: scrub(v, 80) for k, v in (raw.get("app") or {}).items()}},
            "crash": {"what": scrub(raw.get("what") or "", 80), "reason": scrub(raw.get("reason") or "", 200), "exitCode": raw.get("exitCode"),
                      "message": message}, "breadcrumbs": []}


async def send_once(client=None) -> int:
    """Send what's queued (if reports are on). Returns how many the server took."""
    on = enabled()
    if on is False:
        clear()
        return 0
    if on is not True:
        return 0
    items = [_finish(i) for i in pending()]
    if not items:
        return 0
    import httpx

    sent = 0
    own = client is None
    client = client or httpx.AsyncClient(timeout=15, headers={"user-agent": f"AFH/{__version__}"})
    try:
        for i in range(0, len(items), BATCH):
            chunk = items[i:i + BATCH]
            r = await client.post(URL, json={"reports": chunk})
            if r.status_code >= 300:
                break
            sent += len(chunk)
    except Exception:
        log.debug("sending reports failed", exc_info=True)
    finally:
        if own:
            await client.aclose()
    if sent:
        with _lock:
            rest = pending()[sent:] if len(pending()) >= sent else []
            q = queue_path()
            if rest:
                q.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rest) + "\n", encoding="utf-8")
            else:
                try:
                    q.unlink()
                except OSError:
                    pass
    return sent


async def sender() -> None:
    """Runs with the engine: sends queued reports every minute while there are any."""
    await asyncio.sleep(20)  # let the app start first
    while True:
        try:
            await send_once()
        except Exception:
            log.debug("report sender", exc_info=True)
        await asyncio.sleep(SEND_EVERY)
