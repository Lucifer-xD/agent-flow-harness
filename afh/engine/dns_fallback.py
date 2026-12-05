"""A secure-DNS fallback for Google's hosts, used by the Gemini (web) lane.

Some home routers and ISPs don't answer for gemini.google.com (seen 2026-12-05: the router's resolver timed out
on it every time while www.google.com and accounts.google.com resolved). The page still opens in Chrome because
Chrome uses secure DNS. So when the system can't resolve a *.google.com name, AFH asks the same public resolvers
over HTTPS (Google's 8.8.8.8, then Cloudflare's 1.1.1.1) and connects to that address. Every other name, and every
name the system resolves, is untouched.
"""

from __future__ import annotations

import json
import socket
import ssl
import threading
import time
import urllib.request

_SUFFIX = ".google.com"
_DOH = ("https://8.8.8.8/resolve?type=A&name={}", "https://1.1.1.1/dns-query?type=A&name={}")
_cache: dict[str, tuple[list[str], float]] = {}
_lock = threading.Lock()
_installed = False
_system = socket.getaddrinfo


def _doh(host: str) -> list[str]:
    with _lock:
        got = _cache.get(host)
        if got and got[1] > time.time():
            return got[0]
    for url in _DOH:
        try:
            req = urllib.request.Request(url.format(host), headers={"accept": "application/dns-json"})
            with urllib.request.urlopen(req, timeout=6, context=ssl.create_default_context()) as resp:
                data = json.loads(resp.read().decode())
            ips = [a["data"] for a in data.get("Answer") or [] if a.get("type") == 1]
            if ips:
                ttl = min([int(a.get("TTL") or 300) for a in data.get("Answer") or [] if a.get("type") == 1] + [600])
                with _lock:
                    _cache[host] = (ips, time.time() + max(60, ttl))
                return ips
        except Exception:  # noqa: BLE001 - try the next resolver
            continue
    return []


def _getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):  # noqa: A002 - socket's own names
    try:
        return _system(host, port, family, type, proto, flags)
    except socket.gaierror:
        name = host.decode() if isinstance(host, bytes) else str(host or "")
        if not name.lower().rstrip(".").endswith(_SUFFIX) or family == socket.AF_INET6:
            raise
        ips = _doh(name.lower().rstrip("."))
        if not ips:
            raise
        out = []
        for ip in ips:
            out.extend(_system(ip, port, socket.AF_INET, type, proto, flags | socket.AI_NUMERICHOST))
        return out


def install() -> None:
    """Put the fallback in place (once). Only failed *.google.com lookups are affected."""
    global _installed
    if not _installed:
        socket.getaddrinfo = _getaddrinfo
        _installed = True
