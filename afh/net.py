"""One TLS setup for the whole app, and freed memory handed back to the system.

Every ``httpx`` client that is given no TLS setup of its own builds one: the whole list of trusted
certificates, about half a megabyte of C memory. That is nothing for a click. On a timer it adds up: a
server's agent looks for its account's set every 20 seconds, so it built 180 an hour, each one freed only
when the collector next ran, and the C allocator kept every page it got back. Measured on a server after
nine quiet hours: 857 MB held, 40 MB of it in use.

``tls()`` is that setup, made once. Pass it as ``verify=`` wherever a client is made again and again (a
client made with a ``transport`` of its own ignores it, so tests that plug one in are untouched).

``keep_tidy()`` is the other half, for a process that stays up for days: every few minutes it collects
what waits to be collected and asks the C allocator to give its free pages back. Only glibc has that call
(Linux); everywhere else it does nothing.
"""

from __future__ import annotations

import asyncio
import ctypes
import gc
import logging
import ssl
import sys
import threading

import httpx

log = logging.getLogger("afh.net")

TIDY_EVERY = 600  # seconds between two tidies

_lock = threading.Lock()
_tls: ssl.SSLContext | None = None
_trim: object = None  # glibc's malloc_trim once found, False once known to be missing


def tls() -> ssl.SSLContext:
    """The app's one TLS setup: the same as a client builds for itself, built once."""
    global _tls
    if _tls is None:
        with _lock:
            if _tls is None:
                _tls = httpx.create_ssl_context()
    return _tls


def _malloc_trim():
    global _trim
    if _trim is None:
        _trim = False
        if sys.platform.startswith("linux"):
            try:
                _trim = ctypes.CDLL("libc.so.6").malloc_trim
            except (OSError, AttributeError):  # not glibc (musl has no such call)
                _trim = False
    return _trim or None


def tidy() -> bool:
    """Collect what waits to be collected, then hand the allocator's free pages back. True if it could."""
    trim = _malloc_trim()
    if trim is None:
        return False
    gc.collect()
    trim(0)
    return True


async def keep_tidy(every: float = TIDY_EVERY) -> None:
    """Runs for as long as AFH does, where there is something to hand back (Linux)."""
    if _malloc_trim() is None:
        return
    while True:
        await asyncio.sleep(every)
        try:
            await asyncio.to_thread(tidy)
        except Exception as exc:  # noqa: BLE001 - a tidy that failed is tried again next time
            log.debug("tidy failed: %s", exc)
