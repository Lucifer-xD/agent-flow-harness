"""The muse.ai login from the user's own browser, for the Muse (web) provider.

Same three ways in as the Gemini (web) login (gemini_import.py):
* ``read_via_extension`` — the running browser hands over its muse.ai cookies through the AFH extension.
* ``read_browser_session`` — the cookie file of a closed browser (classic ``v10`` encryption only).
* ``parse_paste`` — a Cookie header, ``name=value`` lines, DevTools rows or a cookie-export JSON.

The sign-in is muse.ai's own session cookie (``hatch_sess``); every muse.ai cookie is kept with it, as the browser
sends them. Nothing here contacts the network.
"""

from __future__ import annotations

import asyncio
import glob
import json
import os
import sqlite3

from .chrome_import import ImportError_, _aes_key, _browsers, _cleanup, _copy_locked, _decrypt

SITE = "https://muse.ai"
SESSION = "hatch_sess"
HOSTS = ("muse.ai", ".muse.ai", "www.muse.ai", ".www.muse.ai")
NOT_FOUND = "No muse.ai sign-in found. Sign in at muse.ai in your browser, or paste its cookies (at least hatch_sess)."


def _checked(jar: list[list[str]], source: str) -> dict:
    """{cookies: [[name, value, domain], …], source}, once the muse.ai session is among them."""
    jar = [[str(n), str(v), str(d or ".muse.ai")] for n, v, d in jar if n and v and str(d or ".muse.ai") in HOSTS]
    if not any(n == SESSION and len(v) >= 20 for n, v, _ in jar):
        raise ImportError_("not_found", NOT_FOUND)
    return {"cookies": jar, "source": source}


async def read_via_extension(link) -> dict:
    """The cookies the running browser has for muse.ai, through the AFH extension (a DevTools link, see
    afh/engine/tools/chrome.py), read in a background tab that is closed again."""
    made = await link.send("Target.createTarget", {"url": "about:blank", "background": True})
    tid = str(made.get("targetId") or "")
    sid = ""
    try:
        sid = (await link.send("Target.attachToTarget", {"targetId": tid, "flatten": True})).get("sessionId") or ""
        got = await link.send("Network.getCookies", {"urls": [SITE + "/"]}, sid, 15)
        jar = [[str(c.get("name") or ""), str(c.get("value") or ""), str(c.get("domain") or "")]
               for c in got.get("cookies") or [] if isinstance(c, dict)]
        if not any(n == SESSION and len(v) >= 20 for n, v, _ in jar):
            raise ImportError_("not_found", "You're not signed in to muse.ai in your browser. Sign in at muse.ai there, then try again.")
        return _checked(jar, f"{link.name}, through the AFH extension")
    finally:
        for method, params in (("Target.detachFromTarget", {"sessionId": sid}), ("Target.closeTarget", {"targetId": tid})):
            if all(params.values()):
                try:
                    await link.send(method, params, None, 5)
                except Exception:  # noqa: BLE001
                    pass


def read_browser_session(browser: str | None = None) -> dict:
    """{cookies, source} from the first browser profile signed in to muse.ai. The browser must be closed and use the
    classic cookie encryption; otherwise this raises with a reason the UI acts on (as chrome_import does)."""
    browsers = [b for b in _browsers() if browser is None or b[0].lower() == browser.lower()]
    if not browsers:
        raise ImportError_("no_browser", "No supported browser found. Paste the cookies instead.")
    saw_locked = saw_app_bound = False
    marks = ",".join("?" for _ in HOSTS)
    for name, ud in browsers:
        try:
            key = _aes_key(ud)
        except Exception:
            continue
        for db in glob.glob(os.path.join(ud, "*", "Network", "Cookies")) + glob.glob(os.path.join(ud, "Network", "Cookies")):
            try:
                tmp = _copy_locked(db)
            except ImportError_ as exc:
                saw_locked = saw_locked or exc.reason == "locked"
                continue
            try:
                con = sqlite3.connect(tmp)
                rows = con.execute(f"SELECT host_key, name, encrypted_value FROM cookies WHERE host_key IN ({marks})", HOSTS).fetchall()
                con.close()
            except sqlite3.Error:
                continue
            finally:
                _cleanup(tmp)
            try:
                jar = [[cname, _decrypt(enc, key), host] for host, cname, enc in rows]
            except ImportError_ as exc:
                saw_app_bound = saw_app_bound or exc.reason == "app_bound"
                continue
            if any(n == SESSION and len(v) >= 20 for n, v, _ in jar):
                prof = os.path.relpath(os.path.dirname(os.path.dirname(db)), ud)
                return _checked(jar, f"{name} ({prof})")
    if saw_locked:
        raise ImportError_("locked", "Your browser is open, so AFH can't read its login. Add the AFH extension, close the browser once, or paste the cookies.")
    if saw_app_bound:
        raise ImportError_("app_bound", "Your browser encrypts cookies with app-bound encryption, which AFH won't bypass. "
                           "Add the AFH extension, or paste the cookies instead.")
    raise ImportError_("not_found", "No muse.ai login found in your browser. Sign in at muse.ai first, or paste the cookies.")


def parse_paste(text: str) -> dict:
    """Cookies pasted as muse.ai's Cookie header (``a=1; b=2``), ``name=value`` lines, rows copied from DevTools'
    cookie table, or a cookie-export JSON (a list of {name, value, domain}, or one {name: value} object). A bare
    value on its own is taken as hatch_sess."""
    text = (text or "").strip()
    jar: list[list[str]] = []
    if text[:1] in "[{":
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, list):
            jar = [[str(c.get("name") or ""), str(c.get("value") or ""), str(c.get("domain") or ".muse.ai")]
                   for c in data if isinstance(c, dict)]
        elif isinstance(data, dict):
            jar = [[str(k), v, ".muse.ai"] for k, v in data.items() if isinstance(v, str)]
    if not jar:
        for line in text.replace("\r", "\n").split("\n"):
            line = line.strip()
            if line.lower().startswith("cookie:"):
                line = line[7:].strip()
            cells = line.split("\t")
            if len(cells) > 2 and cells[0].strip() and "=" not in cells[0]:  # DevTools: name, value, domain, …
                jar.append([cells[0].strip(), cells[1].strip(), cells[2].strip() or ".muse.ai"])
                continue
            for part in line.split(";"):
                name, eq, value = part.strip().partition("=")
                if eq and name.strip():
                    jar.append([name.strip(), value.strip().strip('"'), ".muse.ai"])
    if not jar and text and " " not in text and "=" not in text.rstrip("."):
        jar = [[SESSION, text, ".muse.ai"]]
    return _checked(jar, "pasted")


async def browser_login(browser: str | None = None) -> dict:
    """The muse.ai login from the user's browser: through the AFH extension when it is connected (works with the
    browser open), else from the cookie file."""
    from .tools.chrome import EXTENSION

    link = EXTENSION.link if EXTENSION.connected else None
    if link is not None and (not browser or link.name.lower() == str(browser).lower()):
        try:
            return await read_via_extension(link)
        except ImportError_:
            raise
        except Exception:  # noqa: BLE001 - the extension is paused, or an older one: try the file
            pass
    return await asyncio.to_thread(read_browser_session, browser)
