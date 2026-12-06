"""A "not a robot" check in the agent's browser: the agent stops and the user is called to tap it.

AFH never solves these checks. When the page the agent is on is one (Cloudflare's "Just a moment…", Google's
"unusual traffic" page, a visible reCAPTCHA / hCaptcha / Turnstile box…), three things happen:

* the agent is told, in its browser result, to leave the check alone and wait for the page to move on;
* the user is called: a notification on their phones and a message from their Telegram bot, saying which site,
  so they open the agent's live screen and tap it themselves (once per site every few minutes, never a stream);
* the live screen and the agent's home show it (``CHECKS``), until the page has moved past it.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.robotcheck")

AGAIN_AFTER = 600.0  # seconds before the same site calls the user a second time
CHECKS: dict[str, dict] = {}  # thread id -> {"site", "kind", "url", "at"}: a check on its screen right now
_called: dict[tuple[str, str], float] = {}  # (thread, site) -> when the user was last called about it

# a check's page is titled with nothing but these words (maybe "…", "!" or "| Site" after them)
_TITLES = re.compile(
    r"^(just a moment|un instant|einen moment|un momento|attention required|verify you are (a )?human|are you a (robot|human)|"
    r"human verification|security check|robot check|one more step|pardon our interruption|access to this page has been denied|"
    r"captcha|hcaptcha|recaptcha|ddos-guard)[.!…?]*\s*(?:$|[|\-–—:]\s)", re.I)
# these say enough on their own, whatever follows
_LEADS = re.compile(r"^(checking your browser|checking if the site connection is secure|verifying you are human|please verify you are a human)", re.I)

# for a tab whose page can be read (DevTools): the title and address, and a challenge box that is actually showing
PROBE = r"""(() => {
  const shown = (e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 40 && r.height > 40 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity !== 0; };
  const f = [...document.querySelectorAll('iframe')].find((e) => /recaptcha|hcaptcha|challenges\.cloudflare\.com|arkoselabs|funcaptcha|captcha-delivery/.test(e.src || '')
    && !/size=invisible/.test(e.src || '') && shown(e));
  return {t: document.title, u: location.href, c: f ? ((f.src.match(/recaptcha|hcaptcha|cloudflare|arkoselabs|funcaptcha|captcha-delivery/) || [''])[0]) : ''};
})()"""

_BOXES = {"recaptcha": "a reCAPTCHA", "hcaptcha": "an hCaptcha", "cloudflare": "Cloudflare's", "arkoselabs": "an Arkose",
          "funcaptcha": "an Arkose", "captcha-delivery": "a DataDome"}


def site_of(url: str) -> str:
    host = (urlsplit(url or "").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def looks_like(title: str, url: str, box: str = "") -> str:
    """Which check is on the page, in words ("Cloudflare's check"), or "" when there is none."""
    title, url = (title or "").strip(), url or ""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if box:
        return f"{_BOXES.get(box, 'a')} check".replace("a a", "a")
    if re.search(r"(^|\.)google\.[a-z.]+$", host) and parts.path.startswith("/sorry"):
        return "Google's unusual-traffic check"
    if "challenges.cloudflare.com" in host or "/cdn-cgi/challenge-platform" in parts.path:
        return "Cloudflare's check"
    if _TITLES.match(title) or _LEADS.match(title):
        low = title.lower()
        if low.startswith(("just a moment", "attention required", "un instant", "einen moment", "un momento")):
            return "Cloudflare's check"
        return "a \"not a robot\" check"
    return ""


def note_for(kind: str, called: bool) -> str:
    """The line the agent reads under its browser result."""
    who = "AFH has asked the user to tap it from your live screen" if called else "the user has to pass it themselves"
    return (f"\n\n[{kind[0].upper() + kind[1:]} is on this page. Don't try to solve it or get around it yourself: {who}. "
            "Wait about 30 seconds (take a screenshot then) and carry on once the page has moved past it. If it is still there "
            "after a few tries, tell the user plainly what you were doing and that the site wants them to pass its check.]")


def seen(engine: "Engine | None", sid: str, title: str, url: str, box: str = "", agent: bool = False) -> str:
    """The page the agent's tab is on now. Returns the note for its result ("" when there is no check)."""
    kind = looks_like(title, url, box)
    if not kind:
        if CHECKS.pop(sid, None) is not None:
            _changed(sid)
        return ""
    site = site_of(url) or "a site"
    fresh = sid not in CHECKS or CHECKS[sid].get("site") != site
    CHECKS[sid] = {"site": site, "kind": kind, "url": url, "at": int(time.time() * 1000)}
    if fresh:
        _changed(sid)
    called = False
    if agent and engine is not None:
        last = _called.get((sid, site), 0.0)
        if time.monotonic() - last > AGAIN_AFTER or not last:
            _called[(sid, site)] = time.monotonic()
            called = True
            try:
                asyncio.get_running_loop().create_task(call_user(engine, site, kind))
            except RuntimeError:
                called = False
    return note_for(kind, called or agent)


def _changed(sid: str) -> None:
    """The live screen redraws its banner."""
    try:
        from . import device

        device.tell_check(sid, CHECKS.get(sid))
    except Exception as exc:  # noqa: BLE001 - the banner is a nicety
        log.debug("check banner: %s", exc)


def message(name: str, site: str, kind: str) -> str:
    return (f"{name} stopped at {kind} on {site}. Open {name}'s screen in the AFH app (or AFH on your computer) and tap it - "
            f"{name} carries on by itself once the page moves on.")


async def call_user(engine: "Engine", site: str, kind: str) -> dict:
    """A notification to the phones and a word from the Telegram bot. What could not be sent is only logged."""
    from . import channels, peers, push

    name = peers.profile()["name"]
    text = message(name, site, kind)
    out = {"push": 0, "telegram": False}
    if push.on():
        try:
            out["push"] = await push.notify(text, kind="ask")
        except Exception as exc:  # noqa: BLE001 - no phone, no account: Telegram may still reach them
            log.info("check: no push (%s)", exc)
    try:
        if (channels.public().get("telegram") or {}).get("paired"):
            await channels.BOT.say(text)
            out["telegram"] = True
    except Exception as exc:  # noqa: BLE001
        log.info("check: no Telegram (%s)", exc)
    return out


def view(sid: str) -> dict | None:
    c = CHECKS.get(sid)
    return dict(c) if c else None


def clear(sid: str) -> None:
    if CHECKS.pop(sid, None) is not None:
        _changed(sid)
