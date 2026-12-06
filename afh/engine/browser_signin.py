"""Signing in to ChatGPT (chat) or Gemini (web) inside the agent's own browser.

The two are website logins: no official sign-in page hands an app a token, and a phone can't read the cookies of
its own browser. So the agent's browser (on its server, or the computer it lives on) opens the site's sign-in page,
the user signs in there themselves through the live view with Take control (any account, Google or e-mail), and
AFH reads the login the browser now holds, the way the computer's "from my browser" import does. Nothing is typed
for the user. Where it can (a server with Xvfb and xdotool) the sign-in runs in the normal browser (tools/xscreen.py),
a plain Chrome with no DevTools attached, whatever the browser setting: Google refuses to sign in a browser that
DevTools drives ("This browser or app may not be secure"). Elsewhere it opens as a real window, never headless.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from . import chrome_import, gemini_import, muse_import

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger("afh.browser_signin")

SITES = {
    "chatgpt-chat": "https://chatgpt.com/auth/login",
    "gemini-chat": "https://accounts.google.com/ServiceLogin?continue=https%3A%2F%2Fgemini.google.com%2Fapp",
    "muse-chat": "https://muse.ai/",
}
NAMES = {"chatgpt-chat": "ChatGPT", "gemini-chat": "Gemini", "muse-chat": "Muse"}


def _which(provider: str) -> str:
    pid = str(provider or "")
    if pid not in SITES:
        raise ValueError("Sign-in in the browser is for ChatGPT (chat), Gemini (web) and Muse (web)")
    return pid


async def start(engine: "Engine", sid: str, provider: str):
    """Open the sign-in page in the agent's browser, in a real window, and return its tab (the caller takes control)."""
    from . import peers
    from .. import store
    from .tools import browser as br

    pid = _which(provider)
    if br.MANAGER.can_normal():
        br.MANAGER.signing = True
        tab = await br.MANAGER.tab(sid, store.load_settings())
        await tab.send("Page.navigate", {"url": SITES[pid]})
        br.LAST_URL[sid] = SITES[pid]
        return tab
    tab = peers._browser_tab(sid)
    managed = tab is None or (br.MANAGER.tabs.get(sid) or (None, None))[1] is tab
    if managed and (tab is None or not br.MANAGER.visible) and br.MANAGER.can_window():
        # a headless browser can't sign in to Google: (re)open the thread's tab in a window
        if tab is not None:
            await br.MANAGER.close_tab(sid)
        tab = await br.MANAGER.tab(sid, store.load_settings(), window=True)
    elif tab is None:
        tab = await br.MANAGER.tab(sid, store.load_settings())
    res = await tab.send("Page.navigate", {"url": SITES[pid]})
    if res.get("errorText"):
        raise ValueError(f"Couldn't open the {NAMES[pid]} sign-in page: {res['errorText']}")
    br.LAST_URL[sid] = SITES[pid]
    return tab


async def _ua(tab) -> str:
    """The browser's own user agent, unless it is a headless one (AFH's default then)."""
    try:
        res = await tab.send("Runtime.evaluate", {"expression": "navigator.userAgent", "returnByValue": True}, 10)
        ua = str((res.get("result") or {}).get("value") or "")
    except Exception:  # noqa: BLE001
        return ""
    return "" if "Headless" in ua else ua


def _getter(tab):
    """How to ask this tab's browser for its cookies: DevTools directly, or the normal browser through its profile."""
    from .. import store
    from .tools import browser as br

    if tab is not None and tab is br.MANAGER.screen:
        return lambda urls: br.MANAGER.cookies(urls, store.load_settings())

    async def ask(urls: list[str]) -> list[dict]:
        got = await tab.send("Network.getCookies", {"urls": urls}, 15)
        return [c for c in got.get("cookies") or [] if isinstance(c, dict)]

    return ask


async def read(tab, provider: str) -> dict:
    """The login the browser holds now, in the form the importers take. ImportError_ when it isn't signed in yet."""
    pid = _which(provider)
    _cookies = (lambda t, urls: _getter(t)(urls))
    where = "the agent's browser"
    if pid == "chatgpt-chat":
        jar = {str(c.get("name")): str(c.get("value") or "") for c in await _cookies(tab, [chrome_import.CHATGPT + "/"])
               if chrome_import._wanted(str(c.get("name")))}
        if len(chrome_import.join_session(jar)) <= 20:
            raise chrome_import.ImportError_("not_found", "Not signed in to ChatGPT yet. Finish signing in on chatgpt.com, then tap I'm signed in.")
        creds = chrome_import._from_jar(jar)
    elif pid == "muse-chat":
        jar = [[str(c.get("name") or ""), str(c.get("value") or ""), str(c.get("domain") or "")]
               for c in await _cookies(tab, [muse_import.SITE + "/"])]
        try:
            creds = muse_import._checked(jar, where)
        except muse_import.ImportError_ as exc:
            raise muse_import.ImportError_("not_found", "Not signed in to muse.ai yet. Finish signing in, then tap I'm signed in.") from exc
    else:
        jar = [[str(c.get("name") or ""), str(c.get("value") or ""), str(c.get("domain") or "")]
               for c in await _cookies(tab, [gemini_import.GEMINI + "/", gemini_import.ACCOUNTS + "/"])]
        try:
            creds = gemini_import._checked(jar, where)
        except gemini_import.ImportError_ as exc:
            raise gemini_import.ImportError_("not_found", "Not signed in to Google yet. Finish signing in, then tap I'm signed in.") from exc
    from .tools import browser as br

    ua = "" if tab is br.MANAGER.screen else await _ua(tab)
    if ua:
        creds["ua"] = ua
    creds["source"] = where
    return creds


async def finish(engine: "Engine", sid: str, provider: str) -> dict:
    """Save the login the browser holds as the provider. {ok, account, …} or {ok: false, error}."""
    from . import auth as provider_auth
    from . import peers
    from .tools import browser as br

    pid = _which(provider)
    tab = peers._browser_tab(sid) or br.MANAGER.screen
    if tab is None:
        return {"ok": False, "reason": "closed", "error": "The browser was closed. Start the sign-in again."}
    try:
        creds = await read(tab, pid)
        if pid == "chatgpt-chat":
            info = await provider_auth.import_chatgpt_web(creds)
        elif pid == "muse-chat":
            info = await provider_auth.import_muse_web(creds)
        else:
            info = await provider_auth.import_gemini_web(creds, "all")
    except (chrome_import.ImportError_, gemini_import.ImportError_, muse_import.ImportError_) as exc:
        return {"ok": False, "reason": exc.reason, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        log.info("browser sign-in to %s: %s", pid, exc)
        return {"ok": False, "reason": "failed", "error": str(exc)}
    br.MANAGER.signing = False  # the browser goes back to the mode the settings say, next time it is used
    engine.reload_providers()
    warning = ""
    try:
        await engine.refresh_models(pid)
    except Exception as err:  # noqa: BLE001
        warning = f"Connected, but {NAMES[pid]}'s model list didn't load: {err}"
    engine.publish({"type": "model.updated", "data": {}})
    return {"ok": True, "provider": pid, **{k: v for k, v in info.items() if k in ("account", "accounts", "plan")}, "warning": warning}
