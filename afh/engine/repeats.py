"""A reply that gets stuck on itself while it is being written, and a connection that is simply gone.

1. Stuck text. Now and then a model falls into writing the same line, phrase or blank space over and over until it
   hits its output limit: minutes of waiting and thousands of paid tokens for nothing, and the loop guard only looks
   at finished steps. `stuck()` is run on the text as it arrives; the runner cuts the stream, tells the model what
   happened and asks once more, and if the second reply does it too, keeps what came before the repetition and stops.

2. No connection. A dropped connection was retried for about two and a half minutes and then the run failed, even
   when the whole machine was offline (a laptop lid closed, Wi-Fi that takes ten minutes to come back). When the
   provider's host cannot be reached at all, the run now waits for it (`wait_for`) and carries on by itself.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

WINDOW = 8000  # characters at the end of the text that are looked at
MIN_RUN = 2400  # the repeated stretch must be at least this long...
MIN_TIMES = 8  # ...and the piece must come at least this many times
MAX_UNIT = 800
CHECK_EVERY = 800  # characters of new text between two looks
PROBE = 48

NOTE = ("[AFH: your last reply got stuck writing the same thing over and over (\"{unit}\"), so it was cut and nothing of it was kept. "
        "Answer again from the start of that reply. Do not repeat a line or a phrase; if you were listing many similar items, "
        "summarise them instead.]")

OFFLINE_WAIT = 30 * 60  # how long a run waits for the connection to come back
POLL = 10


def stuck(text: str) -> tuple[int, str] | None:
    """(where the repetition starts in `text`, the repeated piece) when the end of `text` is one piece over and over."""
    if len(text) < MIN_RUN:
        return None
    tail = text[-WINDOW:]
    n = len(tail)
    probe = tail[-PROBE:]
    at = tail.rfind(probe, 0, n - 1)  # the nearest earlier copy of the last characters: the distance is the piece's length
    if at < 0:
        return None
    unit = (n - PROBE) - at
    if unit <= 0 or unit > MAX_UNIT:
        return None
    i = n - 1
    while i - unit >= 0 and tail[i] == tail[i - unit]:
        i -= 1
    run = (n - 1 - i) + unit  # the repeated stretch, the first copy included
    if run < max(MIN_RUN, unit * MIN_TIMES):
        return None
    return len(text) - run, tail[n - unit:]


def shown(unit: str) -> str:
    """The repeated piece as it is named to the model and the user."""
    cut = unit.find(chr(10))
    if 0 <= cut < len(unit) - 1:  # the piece was caught mid-line: turned so that it reads from the start of a line
        unit = unit[cut + 1:] + unit[: cut + 1]
    one = " ".join(unit.split())
    return (one[:80] + "…") if len(one) > 80 else (one or "blank space")


# ---- the connection ----------------------------------------------------------------------------------------


def _host(url: str) -> tuple[str, int]:
    try:
        parts = urlsplit(url if "//" in url else "//" + url)
        return (parts.hostname or "").lower(), parts.port or (80 if parts.scheme == "http" else 443)
    except ValueError:
        return "", 443


def _local(host: str) -> bool:
    """This computer or the network it sits on: a server there that does not answer is down, not out of reach."""
    if not host or "." not in host or host.endswith((".local", ".lan", ".internal", ".localhost", ".test")):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def _routed() -> bool:
    """Whether the computer has a way out at all. Nothing is sent: a datagram socket only asks the routing table."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # an address reserved for documentation
        return True
    except OSError:
        return False
    finally:
        s.close()


async def reachable(url: str) -> bool:
    """False when the provider's host cannot be reached at all (no route, no name lookup, no answer). A host that
    refuses the connection is reachable: its server is down, which waiting for the network does not fix."""
    host, port = _host(url)
    if _local(host):
        return True
    if not _routed():
        return False
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 6)
    except ConnectionRefusedError:
        return True
    except (OSError, asyncio.TimeoutError):
        return False
    writer.close()
    return True


async def wait_for(url: str, limit: float = OFFLINE_WAIT) -> bool:
    """Waits until the host can be reached again. True when it can; False when the wait ran out."""
    loop = asyncio.get_running_loop()
    end = loop.time() + limit
    while loop.time() < end:
        await asyncio.sleep(POLL)
        if await reachable(url):
            return True
    return False
