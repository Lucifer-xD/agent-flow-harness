"""The `browser` tool: a real browser the agent drives to check its own work, or to do things on the
web for you — open a page (your dev server, a site), look at a screenshot, read the text, click and
type (on an element, or at x,y on the screenshot), run JavaScript and read the console.

Two places it can run:
- **The panel in the AFH window** (the desktop app): tabs in a side panel you watch live, can take
  over at any time, and browse in yourself. The page connects to /api/browser/host and relays the
  Chrome DevTools Protocol of its <webview> tabs (desktop/browser-main.js, web/js/browser.js).
- **Chrome or Edge** already on the computer, through the DevTools Protocol, with its own profile in
  ~/.afh/browser-profile/<browser> (your normal browser and sign-ins are never touched). It runs
  headless unless Settings → Agent → "Show the browser window" is on. Used by the CLI, when the
  window isn't open, or when Settings → Agent → Browser is set to Chrome/Edge.
One tab per thread either way. Screenshots go to vision models as images and show in the tool card.
"""
from __future__ import annotations

import asyncio
import base64
import itertools
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from afh.engine.tools.files import BaseTool, ToolError, str_arg
from afh.engine.types import ToolContext, ToolResult, ToolSpec

log = logging.getLogger("afh.browser")
VIEWPORT = (1280, 800)
MAX_TEXT = 30_000
NAV_TIMEOUT = 30.0
ACTIONS = ("open", "screenshot", "text", "elements", "zoom", "click", "double_click", "hover", "drag", "type", "press", "scroll",
           "back", "forward", "reload", "evaluate", "console", "network", "sources", "storage", "close")
LAST_URL: dict[str, str] = {}  # session id -> where its tab last was (to reopen it if the tab is lost)
FALLBACK: set[str] = set()  # threads whose panel tab stopped answering: they use Chrome/Edge instead
MODIFIERS = {"alt": 1, "ctrl": 2, "control": 2, "meta": 4, "cmd": 4, "command": 4, "win": 4, "shift": 8}


def find_browsers(settings: dict | None = None) -> list[str]:
    """Browsers to try, best first: the one set in Settings, then Chrome, then Edge."""
    custom = ((settings or {}).get("browser") or {}).get("path")
    candidates: list[str] = [custom] if custom else []
    if sys.platform == "win32":
        bases = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        candidates += [os.path.join(b, "Google", "Chrome", "Application", "chrome.exe") for b in bases if b]
        candidates += [os.path.join(b, "Microsoft", "Edge", "Application", "msedge.exe") for b in bases if b]
    elif sys.platform == "darwin":
        candidates += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    return list(dict.fromkeys(c for c in candidates if c and Path(c).is_file()))


class Tab:
    """One browser tab the tool talks to: DevTools commands, events, and the console kept for `console`."""

    viewport: tuple[int, int] = VIEWPORT

    def __init__(self):
        self.listeners: list[tuple[str, asyncio.Future]] = []
        self.console: list[str] = []
        self.requests: dict[str, dict] = {}  # requestId -> record, insertion-ordered, capped (the Network tab)
        self.taps: list = []  # callables(method, params) that also get every event (engine/device.py: the live view)

    async def send(self, method: str, params: dict | None = None, timeout: float = 30) -> dict:
        raise NotImplementedError

    async def screenshot(self) -> tuple[str, int, int]:
        """(base64 JPEG, width, height); width × height is the page's own coordinate space."""
        shot = await self.send("Page.captureScreenshot", {"format": "jpeg", "quality": 70})
        return shot["data"], self.viewport[0], self.viewport[1]

    async def close(self) -> None:
        pass

    def _event(self, method: str, params: dict) -> None:
        if method == "Runtime.consoleAPICalled":
            text = " ".join(str(a.get("value", a.get("description", ""))) for a in params.get("args", []))
            self._log(f"[{params.get('type', 'log')}] {text}")
        elif method == "Runtime.exceptionThrown":
            d = params.get("exceptionDetails") or {}
            self._log(f"[exception] {(d.get('exception') or {}).get('description') or d.get('text', '')}")
        elif method == "Log.entryAdded":
            e = params.get("entry") or {}
            self._log(f"[{e.get('level', 'log')}] {e.get('text', '')} {e.get('url', '')}".rstrip())
        elif method.startswith("Network."):
            self._net(method, params)
        for tap in list(self.taps):
            try:
                tap(method, params)
            except Exception:
                log.debug("a tap on %s failed", method, exc_info=True)
        for name, fut in list(self.listeners):
            if name == method and not fut.done():
                fut.set_result(params)
        self.listeners = [(n, f) for n, f in self.listeners if not f.done()]

    def _log(self, line: str) -> None:
        self.console.append(line[:2000])
        del self.console[:-200]

    def _net(self, method: str, params: dict) -> None:
        """Keep a record per request for the `network` action (last 300, like a DevTools Network tab)."""
        rid = params.get("requestId")
        if not rid:
            return
        if method == "Network.requestWillBeSent":
            req = params.get("request") or {}
            prev = self.requests.pop(rid, None)  # a redirect reuses the id: keep it newest in order
            self.requests[rid] = {
                "id": rid, "url": req.get("url", ""), "method": req.get("method", ""), "type": params.get("type", ""),
                "reqHeaders": req.get("headers") or {}, "start": params.get("timestamp"), "status": None, "statusText": "",
                "mime": "", "respHeaders": {}, "size": None, "ms": None, "error": None, "fromCache": False,
                "hasPost": bool(req.get("hasPostData") or req.get("postData")), "post": req.get("postData"),
            }
            if prev and prev.get("url"):
                self.requests[rid]["redirectedFrom"] = prev["url"]
            while len(self.requests) > 300:
                self.requests.pop(next(iter(self.requests)))
        elif method == "Network.responseReceived":
            r = self.requests.get(rid)
            if r:
                resp = params.get("response") or {}
                r["status"], r["statusText"] = resp.get("status"), resp.get("statusText") or ""
                r["mime"], r["respHeaders"] = resp.get("mimeType", ""), resp.get("headers") or {}
                r["fromCache"] = bool(resp.get("fromDiskCache") or resp.get("fromPrefetchCache"))
                r["type"] = params.get("type") or r["type"]
        elif method == "Network.loadingFinished":
            r = self.requests.get(rid)
            if r:
                r["size"] = params.get("encodedDataLength")
                if r.get("start") is not None and params.get("timestamp") is not None:
                    r["ms"] = round((params["timestamp"] - r["start"]) * 1000)
        elif method == "Network.loadingFailed":
            r = self.requests.get(rid)
            if r:
                r["error"] = params.get("errorText") or ("canceled" if params.get("canceled") else "failed")
                r["type"] = params.get("type") or r["type"]

    def wait_for(self, method: str) -> asyncio.Future:
        fut = asyncio.get_running_loop().create_future()
        self.listeners.append((method, fut))
        return fut


class CDP(Tab):
    """One DevTools websocket (a page of the Chrome/Edge the tool started): request/response by id."""

    def __init__(self, ws):
        super().__init__()
        self.ws = ws
        self.ids = itertools.count(1)
        self.waiting: dict[int, asyncio.Future] = {}
        self.reader = asyncio.create_task(self._read())

    @classmethod
    async def connect(cls, url: str) -> "CDP":
        import websockets

        ws = await websockets.connect(url, max_size=64 * 1024 * 1024, ping_interval=None)
        return cls(ws)

    async def _read(self) -> None:
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                if "id" in msg:
                    fut = self.waiting.pop(msg["id"], None)
                    if fut and not fut.done():
                        if "error" in msg:
                            fut.set_exception(ToolError(f"Browser: {msg['error'].get('message', msg['error'])}"))
                        else:
                            fut.set_result(msg.get("result") or {})
                    continue
                self._event(msg.get("method", ""), msg.get("params") or {})
        except Exception:
            pass
        finally:
            for fut in self.waiting.values():
                if not fut.done():
                    fut.set_exception(ToolError("The browser tab closed"))

    @property
    def closed(self) -> bool:
        return self.reader.done()

    async def send(self, method: str, params: dict | None = None, timeout: float = 30) -> dict:
        if self.closed:
            raise ToolError("The browser tab closed")
        i = next(self.ids)
        fut = asyncio.get_running_loop().create_future()
        self.waiting[i] = fut
        try:
            await self.ws.send(json.dumps({"id": i, "method": method, "params": params or {}}))
        except Exception:  # the connection dropped between calls
            self.waiting.pop(i, None)
            raise ToolError("The browser tab closed") from None
        return await asyncio.wait_for(fut, timeout)

    async def close(self) -> None:
        self.reader.cancel()
        try:
            await self.ws.close()
        except Exception:
            pass


class BrowserManager:
    """The browser process (started on first use) and one tab per thread."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.port: int | None = None
        self.visible = False
        self.browser_ws: str | None = None
        self.tabs: dict[str, tuple[str, CDP]] = {}  # session id -> (target id, connection)
        self.lock = asyncio.Lock()
        self.xvfb: subprocess.Popen | None = None  # a screen of its own on a server with none (see _screen)
        self.display = ""
        self.screen = None  # the normal browser (xscreen.Screen): a plain Chrome used like a person, instead of DevTools
        self.signing = False  # a sign-in is under way: the normal browser whatever the setting (browser_signin.py)

    def can_normal(self) -> bool:
        """The normal browser needs a screen of AFH's own (a server: Xvfb) and xdotool for the mouse and keyboard."""
        return self.screenless() and bool(shutil.which("Xvfb")) and bool(shutil.which("xdotool"))

    def mode(self, settings: dict | None) -> str:
        """"normal" or "devtools": the setting (Settings → the agent → Its browser), normal by default where it can run."""
        want = str(((settings or {}).get("browser") or {}).get("mode") or "")
        if self.signing or want == "normal" or (not want and self.can_normal()):
            return "normal" if self.can_normal() else "devtools"
        return "devtools"

    @staticmethod
    def screenless() -> bool:
        """A Linux server with no screen: a window there needs Xvfb, AFH's own invisible screen."""
        return sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY")

    def can_window(self) -> bool:
        """Whether a real browser window (not headless) can open here."""
        return not self.screenless() or bool(shutil.which("Xvfb"))

    async def _screen(self) -> dict[str, str]:
        """The environment a browser window needs on this machine: on a server with no screen, an Xvfb screen AFH starts
        (the same Chrome, the same pages, only drawn where nobody sees it but the live view). Sites like Google refuse to
        sign in a headless browser, so a sign-in there runs in a window on this screen."""
        if not self.screenless():
            return {}
        if self.xvfb and self.xvfb.poll() is None:
            return {"DISPLAY": self.display}
        exe = shutil.which("Xvfb")
        if not exe:
            raise ToolError("This server has no screen for a browser window. Install xvfb (sudo apt-get install xvfb), then try again.")
        for n in range(90, 130):
            if os.path.exists(f"/tmp/.X{n}-lock"):
                continue
            fb = self._fb_dir()
            fb.mkdir(parents=True, exist_ok=True)
            proc = subprocess.Popen([exe, f":{n}", "-screen", "0", f"{VIEWPORT[0]}x{VIEWPORT[1]}x24", "-nolisten", "tcp", "-fbdir", str(fb)],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(40):
                if os.path.exists(f"/tmp/.X11-unix/X{n}") or proc.poll() is not None:
                    break
                await asyncio.sleep(0.1)
            if proc.poll() is None:
                self.xvfb, self.display = proc, f":{n}"
                log.info("browser screen: Xvfb on :%s", n)
                return {"DISPLAY": self.display}
        raise ToolError("Couldn't start a screen for the browser (Xvfb).")

    def _profile(self) -> Path:
        from afh import store

        return store.AFH_DIR / "browser-profile"

    def _fb_dir(self) -> Path:
        from afh import store

        return store.AFH_DIR / "screen"

    async def _drop_tabs(self) -> None:
        for sid in list(self.tabs):
            await self.close_tab(sid)
        self.tabs.clear()

    async def _open_screen(self, settings: dict, url: str = "") -> None:
        """The normal browser: Chrome as anyone starts it, on the Xvfb screen, with no DevTools port."""
        from afh.engine.tools import xscreen

        exes = find_browsers(settings)
        if not exes:
            raise ToolError("No Chrome found on this server.")
        exe = exes[0]
        env = {**os.environ, **(await self._screen())}
        profile = self._profile() / Path(exe).stem.lower()  # the same profile as DevTools mode: one set of sign-ins
        profile.mkdir(parents=True, exist_ok=True)
        await self._close_stale(profile / "DevToolsActivePort")
        self._clean_exit(profile)
        args = [exe, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--password-store=basic",
                "--window-position=0,0", f"--window-size={VIEWPORT[0]},{VIEWPORT[1]}", "--disable-features=Translate",
                "--use-angle=swiftshader", "--enable-unsafe-swiftshader", url or "about:blank"]
        if os.environ.get("AFH_BROWSER_NO_SANDBOX"):
            args[1:1] = ["--no-sandbox", "--disable-dev-shm-usage"]
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        screen = xscreen.Screen(proc, self.display, self._fb_dir() / "Xvfb_screen0", VIEWPORT)
        screen.url = url
        for _ in range(60):  # its window is up once the screen has more than one colour
            await asyncio.sleep(0.25)
            if proc.poll() is not None:
                raise ToolError(f"{Path(exe).name} exited right after starting (code {proc.returncode})")
            try:
                img = await asyncio.to_thread(screen._image)
                if len(img.getcolors(2) or []) != 1:
                    break
            except Exception:  # noqa: BLE001 - nothing drawn yet
                pass
        self.screen = screen
        log.info("browser started: %s in normal mode on %s", Path(exe).name, self.display)

    @staticmethod
    def _clean_exit(profile: Path) -> None:
        """Chrome stopped by a restart of AFH asks "Restore pages?" over the page: mark its last exit as a normal one."""
        prefs = profile / "Default" / "Preferences"
        try:
            data = json.loads(prefs.read_text(encoding="utf-8"))
            prof = data.setdefault("profile", {})
            if prof.get("exit_type") != "Normal" or prof.get("exited_cleanly") is False:
                prof["exit_type"], prof["exited_cleanly"] = "Normal", True
                prefs.write_text(json.dumps(data), encoding="utf-8")
        except (OSError, ValueError, AttributeError):
            pass

    async def _close_screen(self) -> None:
        if self.screen is not None:
            await self.screen.close()
        self.screen = None

    async def cookies(self, urls: list[str], settings: dict) -> list[dict]:
        """The cookies the browser holds for these addresses. The normal browser has no DevTools to ask: it is closed (so it
        writes them to the profile), the same profile is opened for a moment with DevTools to read them, and the normal
        browser comes back where it was."""
        async with self.lock:
            back = self.screen.url if self.screen is not None else None
            if back is not None:
                await self._drop_tabs()
                await self._close_screen()
            try:
                if not self.port or not await self._alive():
                    await self._start_devtools(settings, False)
                async with httpx.AsyncClient(timeout=10) as client:
                    info = (await client.put(f"http://127.0.0.1:{self.port}/json/new?about:blank")).json()
                cdp = await CDP.connect(info["webSocketDebuggerUrl"])
                try:
                    got = await cdp.send("Network.getCookies", {"urls": urls}, 15)
                finally:
                    await cdp.close()
                    try:
                        async with httpx.AsyncClient(timeout=5) as client:
                            await client.get(f"http://127.0.0.1:{self.port}/json/close/{info['id']}")
                    except httpx.HTTPError:
                        pass
                return [c for c in got.get("cookies") or [] if isinstance(c, dict)]
            finally:
                if back is not None:
                    await self._stop_devtools()
                    await self._open_screen(settings, back if back.startswith("http") else "")

    async def _ensure(self, settings: dict) -> None:
        if self.mode(settings) == "normal":
            if self.screen is not None and not self.screen.closed:
                return
            if self.port or self.tabs:
                await self._drop_tabs()
                await self._stop_devtools()
            await self._open_screen(settings)
            return
        if self.screen is not None:
            await self._drop_tabs()
            await self._close_screen()
        visible = bool((settings.get("browser") or {}).get("visible"))
        # a window on AFH's own invisible screen stays: nobody sees it, and the sites that refused headless keep working
        if self.port and (visible == self.visible or (self.visible and self.xvfb is not None)) and await self._alive():
            return
        await self.shutdown()
        await self._start_devtools(settings, visible)

    async def _start_devtools(self, settings: dict, visible: bool) -> None:
        exes = find_browsers(settings)
        if not exes:
            raise ToolError("No Chrome or Edge found on this computer. Install one, or set its path in Settings → Agent → Browser.")
        problem = ""
        for exe in exes:  # some installs exit at once (policies, launch stubs): try the next one
            try:
                await self._launch(exe, visible)
                return
            except ToolError as err:
                problem = str(err)
                log.info("browser %s didn't start: %s", exe, err)
        raise ToolError(problem)

    async def _launch(self, exe: str, visible: bool) -> None:
        profile = self._profile() / Path(exe).stem.lower()  # Chrome and Edge profiles don't mix
        profile.mkdir(parents=True, exist_ok=True)
        port_file = profile / "DevToolsActivePort"
        await self._close_stale(port_file)
        args = [exe, "--remote-debugging-port=0", f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                "--disable-features=Translate", f"--window-size={VIEWPORT[0]},{VIEWPORT[1]}", "about:blank"]
        if not visible:
            args.insert(1, "--headless=new")
        if os.environ.get("AFH_BROWSER_NO_SANDBOX"):  # a server's agent service (agent_install.py): systemd is its sandbox
            args[1:1] = ["--no-sandbox", "--disable-dev-shm-usage"]
        env = {**os.environ, **(await self._screen())} if visible else None
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, env=env)
        self.visible = visible
        for _ in range(150):
            found = self._read_port(port_file)
            if found:
                self.port, self.browser_ws = found
                break
            # Edge's launcher can exit with 0 after handing off to the real browser: keep waiting then
            code = self.proc.poll()
            if code not in (None, 0):
                self.proc = None
                raise ToolError(f"{Path(exe).name} exited right after starting (code {code})")
            await asyncio.sleep(0.1)
        else:
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc = None
            raise ToolError(f"{Path(exe).name} didn't start within 15 seconds")
        log.info("browser started: %s (port %s, %s)", Path(exe).name, self.port, "visible" if visible else "headless")

    @staticmethod
    def _read_port(port_file: Path) -> tuple[int, str] | None:
        try:
            lines = port_file.read_text().splitlines()
            return int(lines[0]), f"ws://127.0.0.1:{int(lines[0])}{lines[1]}"
        except (OSError, ValueError, IndexError):
            return None

    async def _close_stale(self, port_file: Path) -> None:
        """A browser left over from an earlier run (AFH crashed) still holds the profile: close it."""
        found = self._read_port(port_file)
        port_file.unlink(missing_ok=True)
        if found:
            await self._close_browser(found[1])
            await asyncio.sleep(1)

    @staticmethod
    async def _close_browser(ws_url: str) -> None:
        try:
            import websockets

            async with websockets.connect(ws_url, open_timeout=3) as ws:
                await ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
                await asyncio.wait_for(ws.recv(), 3)
        except Exception:
            pass

    async def tab(self, sid: str, settings: dict, window: bool = False) -> CDP:
        """The thread's tab. ``window``: in a real browser window even if the settings say headless (a sign-in)."""
        async with self.lock:
            await self._ensure({**settings, "browser": {**(settings.get("browser") or {}), "visible": True}} if window else settings)
            if self.screen is not None:
                self.tabs[sid] = ("screen", self.screen)
                return self.screen
            if sid in self.tabs:
                if not self.tabs[sid][1].closed:
                    return self.tabs[sid][1]
                self.tabs.pop(sid)  # its tab was closed: the tool reopens the page in a new one
                raise ToolError("The browser tab closed")
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.put(f"http://127.0.0.1:{self.port}/json/new?about:blank")
                info = r.json()
            cdp = await CDP.connect(info["webSocketDebuggerUrl"])
            for m in ("Page.enable", "Runtime.enable", "Log.enable", "Network.enable"):
                await cdp.send(m)
            await cdp.send("Emulation.setDeviceMetricsOverride", {"width": VIEWPORT[0], "height": VIEWPORT[1], "deviceScaleFactor": 1, "mobile": False})
            self.tabs[sid] = (info["id"], cdp)
            return cdp

    async def close_tab(self, sid: str) -> None:
        entry = self.tabs.pop(sid, None)
        if not entry:
            return
        target, cdp = entry
        if target == "screen":  # the normal browser's one window stays; the thread just lets go of it
            return
        await cdp.close()
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                await client.get(f"http://127.0.0.1:{self.port}/json/close/{target}")
        except httpx.HTTPError:
            pass

    async def shutdown(self) -> None:
        await self._drop_tabs()
        await self._close_screen()
        await self._stop_devtools()
        if self.xvfb and self.xvfb.poll() is None:
            self.xvfb.terminate()
        self.xvfb = None

    async def _stop_devtools(self) -> None:
        if self.browser_ws:
            await self._close_browser(self.browser_ws)
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        self.port = None
        self.browser_ws = None

    async def _alive(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=2) as client:
                return (await client.get(f"http://127.0.0.1:{self.port}/json/version")).status_code == 200
        except httpx.HTTPError:
            return False


MANAGER = BrowserManager()


class PanelTab(Tab):
    """A tab of the browser panel in the AFH window; commands go through the page (PanelHost)."""

    def __init__(self, host: "PanelHost", tab: str):
        super().__init__()
        self.host = host
        self.tab = tab

    async def send(self, method: str, params: dict | None = None, timeout: float = 30) -> dict:
        return await self.host.request("cdp", timeout, tab=self.tab, method=method, params=params or {}) or {}

    async def screenshot(self) -> tuple[str, int, int]:
        shot = await self.host.request("shot", 30, tab=self.tab) or {}
        if shot.get("minimized"):
            raise ToolError("The AFH window is minimized, so its browser panel can't be seen. The action itself went through; "
                            "ask the user to restore the window (it can stay behind other windows), or use `text` to read the page.")
        if not shot.get("data"):
            raise ToolError("The browser panel couldn't take a screenshot; try again, or use `text` to read the page.")
        self.viewport = (int(shot["width"]), int(shot["height"]))
        return shot["data"], self.viewport[0], self.viewport[1]


class PanelHost:
    """The AFH window's browser panel, connected over /api/browser/host while the desktop app is open.

    Messages to the page: {id, op: "open", sid} → {tab}; {id, op: "cdp", tab, method, params} → the result;
    {id, op: "shot", tab} → {data, width, height}; {id, op: "close", tab}; {op: "activity", sid, tab, what}.
    From the page: {id, result} / {id, error}; {event: {tab, method, params}}; {op: "closed", tab} when you
    close a tab; {op: "takeover", sid} / {op: "handback", sid} when you take the agent's tab over or give it back.
    """

    def __init__(self):
        self.ws = None
        self.ids = itertools.count(1)
        self.pending: dict[int, asyncio.Future] = {}
        self.tabs: dict[str, PanelTab] = {}  # session id -> its tab
        self.paused: set[str] = set()  # threads whose tab you took over
        self.send_lock = asyncio.Lock()

    @property
    def connected(self) -> bool:
        return self.ws is not None

    async def serve(self, ws) -> None:
        """Runs for as long as the page stays connected; a newer page replaces an older one."""
        await ws.accept()
        old, self.ws = self.ws, ws
        if old is not None:
            self._drop()
            try:
                await old.close()
            except Exception:
                pass
        FALLBACK.clear()  # a fresh panel: threads that had moved to Chrome/Edge may use it again
        log.info("browser panel connected")
        try:
            while True:
                self._receive(await ws.receive_json())
        except Exception:
            pass
        finally:
            if self.ws is ws:
                self.ws = None
                self._drop()
                log.info("browser panel disconnected")

    def _receive(self, msg: dict) -> None:
        if not isinstance(msg, dict):
            return
        if "id" in msg and ("result" in msg or "error" in msg):
            fut = self.pending.pop(msg["id"], None)
            if fut and not fut.done():
                if msg.get("error"):
                    fut.set_exception(ToolError(f"Browser: {msg['error']}"))
                else:
                    fut.set_result(msg.get("result"))
            return
        if isinstance(msg.get("event"), dict):
            ev = msg["event"]
            for tab in self.tabs.values():
                if tab.tab == ev.get("tab"):
                    tab._event(str(ev.get("method", "")), ev.get("params") or {})
            return
        op, sid = msg.get("op"), str(msg.get("sid") or "")
        if op == "closed":
            for key, tab in list(self.tabs.items()):
                if tab.tab == msg.get("tab"):
                    del self.tabs[key]
        elif op == "takeover" and sid:
            self.paused.add(sid)
        elif op == "handback" and sid:
            self.paused.discard(sid)

    def _drop(self) -> None:
        for fut in self.pending.values():
            if not fut.done():
                fut.set_exception(ToolError("The AFH window's browser panel closed"))
        self.pending.clear()
        self.tabs.clear()

    async def _send(self, msg: dict) -> None:
        if self.ws is None:
            raise ToolError("The AFH window isn't open, so its browser panel isn't available")
        async with self.send_lock:
            await self.ws.send_json(msg)

    async def request(self, op: str, timeout: float = 30, **fields):
        i = next(self.ids)
        fut = asyncio.get_running_loop().create_future()
        self.pending[i] = fut
        try:
            await self._send({"id": i, "op": op, **fields})
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            raise ToolError(f"The browser panel didn't answer ({op})") from None
        finally:
            self.pending.pop(i, None)

    async def tab(self, sid: str) -> PanelTab:
        if sid in self.tabs:
            return self.tabs[sid]
        info = await self.request("open", 30, sid=sid) or {}
        tab = PanelTab(self, str(info.get("tab", "")))
        for m in ("Page.enable", "Runtime.enable", "Log.enable", "Network.enable"):
            await tab.send(m)
        self.tabs[sid] = tab
        return tab

    async def activity(self, sid: str, what: str, x: float | None = None, y: float | None = None, kind: str = "", **more) -> None:
        """Tells the page what the agent is doing, for the "AFH is using this tab" bar."""
        tab = self.tabs.get(sid)
        try:
            await self._send({"op": "activity", "sid": sid, "tab": tab.tab if tab else None, "what": what, "x": x, "y": y, "kind": kind, **more})
        except Exception:
            pass

    async def close_tab(self, sid: str) -> None:
        tab = self.tabs.pop(sid, None)
        if tab and self.ws is not None:
            try:
                await self.request("close", 10, tab=tab.tab)
            except ToolError:
                pass


PANEL = PanelHost()


def _lost(err: Exception) -> bool:
    """The tab is gone (the user closed it, the browser closed) or the panel stopped answering."""
    text = str(err)
    return "didn't answer" in text or "tab was closed" in text or "tab closed" in text or "panel closed" in text


def use_panel(settings: dict) -> bool:
    """The panel when the AFH window is open, unless Settings → Agent → Browser says Chrome/Edge."""
    return PANEL.connected and ((settings or {}).get("browser") or {}).get("where") != "external"

# Shared by _FIND_JS and _ELEMENTS_JS: every element of the page, open shadow roots and same-origin
# frames included; what a person would call an element ("Sign in", a field's label or placeholder);
# whether it is something you click or type into; whether it is visible.
_DOM_JS = """
const afhAll = () => {
  const out = [];
  const walk = (root) => {
    for (const el of root.querySelectorAll('*')) {
      out.push(el);
      if (el.shadowRoot) walk(el.shadowRoot);
      if (el.tagName === 'IFRAME' || el.tagName === 'FRAME') { try { if (el.contentDocument) walk(el.contentDocument); } catch (e) {} }
    }
  };
  walk(document);
  return out;
};
const afhNorm = (s) => String(s || '').replace(/\\s+/g, ' ').trim().toLowerCase();
const afhLabel = (el) => {
  const bits = [el.getAttribute('aria-label')];
  const by = el.getAttribute('aria-labelledby');
  if (by) for (const id of by.split(/\\s+/)) { const l = el.ownerDocument.getElementById(id); if (l) bits.push(l.innerText); }
  if (el.labels) for (const l of el.labels) bits.push(l.innerText);
  const tag = el.tagName;
  if (tag === 'INPUT' && ['button', 'submit', 'reset'].includes((el.type || '').toLowerCase())) bits.push(el.value);
  if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') bits.push(el.innerText);
  bits.push(el.placeholder, el.getAttribute('title'), el.getAttribute('alt'), el.getAttribute('name'));
  return bits.map(b => String(b || '').replace(/\\s+/g, ' ').trim()).filter(Boolean);
};
const AFH_ACTIVE = 'a[href],button,input,textarea,select,summary,label,[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[role=radio],[role=option],[role=switch],[role=textbox],[role=combobox],[role=searchbox],[onclick],[contenteditable=""],[contenteditable=true],[tabindex]:not([tabindex="-1"])';
const afhActive = (el) => { try { return el.matches(AFH_ACTIVE) || getComputedStyle(el).cursor === 'pointer'; } catch (e) { return false; } };
const afhShown = (el) => {
  try {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0.05;
  } catch (e) { return false; }
};
const afhRect = (el) => {
  const r = el.getBoundingClientRect();
  let x = r.left + r.width / 2, y = r.top + r.height / 2, w = el.ownerDocument.defaultView;
  while (w && w.frameElement) { const f = w.frameElement.getBoundingClientRect(); x += f.left; y += f.top; w = w.parent; }
  return {x, y, w: r.width, h: r.height};
};
"""

# Finds an element by `@N` (from the `elements` action), CSS selector, or what it says / is labelled
# (exact, then starts-with, then contains; buttons and fields before plain text). null when nothing matches.
_FIND_JS = "(q) => {" + _DOM_JS + """
  const all = afhAll();
  let el = null;
  const ref = /^@(\\d+)$/.exec(q.trim());
  if (ref) el = all.find(e => e.getAttribute && e.getAttribute('data-afh-ref') === ref[1]) || null;
  if (!el && !ref) { try { el = document.querySelector(q); } catch (e) {} }
  if (!el && !ref) {
    const want = afhNorm(q);
    const shown = all.filter(e => e.nodeType === 1 && afhShown(e));
    const score = (e) => {
      const labels = afhLabel(e).map(afhNorm);
      const active = afhActive(e);
      let best = 0;
      for (const l of labels) {
        if (!l || l.length > want.length * 4 + 60) continue;  // a whole section that merely contains the words
        best = Math.max(best, l === want ? 4 : l.startsWith(want) ? 3 : l.includes(want) ? 2 : 0);
      }
      return best ? best * 2 + (active ? 1 : 0) : 0;
    };
    let top = 0, area = Infinity;
    for (const e of shown) {
      const s = score(e);
      if (!s) continue;
      const r = e.getBoundingClientRect(), a = r.width * r.height;
      if (s > top || (s === top && a < area)) { top = s; area = a; el = e; }
    }
    if (el && !afhActive(el)) el = el.closest(AFH_ACTIVE) || el;
    if (el && el.tagName === 'LABEL' && el.control) el = el.control;
  }
  if (!el) return null;
  el.scrollIntoView({block: 'center', inline: 'center'});
  const p = afhRect(el);
  const label = (afhLabel(el)[0] || '').slice(0, 80);
  return {x: p.x, y: p.y, tag: el.tagName.toLowerCase(), text: el.type === 'password' ? '' : label};
}"""

# Numbers what you can click or type into on the page (visible ones only) and tags each with
# data-afh-ref, so `target: "@N"` finds it again. Password fields never show their value.
_ELEMENTS_JS = "(limit) => {" + _DOM_JS + """
  for (const e of afhAll()) if (e.removeAttribute) e.removeAttribute('data-afh-ref');
  const vw = innerWidth, vh = innerHeight, lines = [];
  let n = 0, more = 0;
  for (const e of afhAll()) {
    if (e.nodeType !== 1 || !afhActive(e) || !afhShown(e)) continue;
    // the parts of a clickable thing (they inherit its pointer cursor) are not things of their own
    if (!e.matches(AFH_ACTIVE) && e.parentElement && afhActive(e.parentElement)) continue;
    if (n >= limit) { more++; continue; }
    n++;
    e.setAttribute('data-afh-ref', String(n));
    const tag = e.tagName.toLowerCase(), role = e.getAttribute('role');
    let kind = role || (tag === 'a' ? 'link' : tag === 'input' ? 'input:' + (e.type || 'text') : tag);
    let label = (afhLabel(e)[0] || '').slice(0, 70);
    let extra = '';
    if (tag === 'input' || tag === 'textarea') {
      if (e.type === 'password') extra = ' (password field)';
      else if (['checkbox', 'radio'].includes(e.type)) extra = e.checked ? ' [checked]' : ' [not checked]';
      else if (e.value) extra = ' = “' + String(e.value).slice(0, 40) + '”';
    } else if (tag === 'select') {
      const o = e.options[e.selectedIndex]; extra = o ? ' = “' + o.text.slice(0, 40) + '”' : '';
    } else if (tag === 'a') {
      try { const u = new URL(e.href); extra = ' → ' + (u.host === location.host ? '' : u.host) + u.pathname.slice(0, 50); } catch (x) {}
    }
    const p = afhRect(e);
    const off = p.y < 0 || p.y > vh || p.x < 0 || p.x > vw ? ' (off screen, scrolls into view when used)' : '';
    if (e.disabled) extra += ' [disabled]';
    lines.push('@' + n + ' ' + kind + (label ? ' “' + label + '”' : '') + extra + off);
  }
  return {lines, more};
}"""


class BrowserTool(BaseTool):
    spec = ToolSpec(
        name="browser",
        description=(
            "A real web browser with DevTools to check your work like a user would, or to do things on the web: open your dev "
            "server or any page, see a screenshot, read the page text, click, type, press keys, scroll, run JavaScript in the "
            "page, read console errors, inspect network requests, and read the source files the page loaded. "
            "One tab per thread that keeps its state (and sign-ins) between calls; in the AFH app it is a side panel the user "
            "watches live and can take over. Actions: `open` (url), `screenshot`, `text` (the page's words: the cheapest way to "
            "read it), `elements` (numbers every button, link and field you can see: @1, @2… — then click/type with target \"@N\"; "
            "the surest way to hit the right thing), `zoom` (x,y to to_x,to_y: a close-up of part of the screenshot), `click` / "
            "`double_click` / `hover` (target: \"@N\", a CSS selector, or what the element says or is labelled — or x,y read off "
            "the latest screenshot), `drag` (x,y to to_x,to_y), `type` "
            "(text; into target or x,y if given, else the focused field; submit:true presses Enter), `press` (key, e.g. Enter, Tab, "
            "Escape, Ctrl+A), `scroll` (direction up/down/left/right, optional amount in pixels and x,y), `back`, `forward`, "
            "`reload`, `evaluate` (script: a JS expression, run in the page console — its value is returned), `console` (log "
            "messages and errors since the last call), `network` (the Network tab: every request the page made — method, status, type, "
            "size, timing; url=<part of a URL> gives one request in full: headers, request body, response body and a ready cURL line; "
            "find=<text> gives the requests whose body holds that text, so you can tell which call returned a value), `sources` (the "
            "Sources tab: the files the page loaded; url=<part of a URL> reads one; find=<a function's name or any text> returns the "
            "code around it, a function whole, from whichever file has it), `storage` (the Application tab: cookies, local and session "
            "storage), `close`. When the user asks for a specific request or a function of a site, do the thing on the page that "
            "triggers it, then use `network` / `sources` with find. "
            "Every action except text/elements/evaluate/console/network/sources/storage/close returns a fresh screenshot whose pixels are the "
            "page's coordinates. Start a dev server with the shell tool (background: true) first when you need one. "
            "For plain reading of a public page or API, `webfetch` is faster; use the browser when the page needs JavaScript, "
            "a sign-in, or interaction, or when webfetch was turned away."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(ACTIONS), "description": "What to do in this thread's tab."},
                "url": {"type": "string", "description": "For open: the page (http(s):// or file://). For network/sources: part of a request or file URL to drill into (omit to list)."},
                "target": {"type": "string", "description": "For click/double_click/hover/type: \"@N\" from `elements`, a CSS selector, or what the element says or is labelled."},
                "x": {"type": "number", "description": "For click/double_click/hover/drag/type/scroll/zoom: x on the latest screenshot (instead of target)."},
                "y": {"type": "number", "description": "y on the latest screenshot."},
                "to_x": {"type": "number", "description": "For drag: where to drop, x. For zoom: the far corner, x."},
                "to_y": {"type": "number", "description": "For drag: where to drop, y. For zoom: the far corner, y."},
                "text": {"type": "string", "description": "For type: the text to enter."},
                "submit": {"type": "boolean", "description": "For type: press Enter afterwards."},
                "key": {"type": "string", "description": "For press: a key such as Enter, Tab, Escape, ArrowDown, or a combination like Ctrl+A."},
                "direction": {"type": "string", "enum": ["up", "down", "left", "right"], "description": "For scroll."},
                "amount": {"type": "number", "description": "For scroll: how far in pixels (default 650)."},
                "script": {"type": "string", "description": "For evaluate: a JavaScript expression; its value is returned."},
                "find": {"type": "string", "description": "For network/sources: the text to look for in bodies or code (plain text, or /a regular expression/i)."},
                "offset": {"type": "integer", "description": "For network/sources with url: the character to start reading from, to continue a long body or file."},
            },
            "required": ["action"],
        },
    )

    async def _run(self, ctx: ToolContext, input: dict) -> ToolResult:
        """One action, with the tab put right when it is gone: the user closed it, or the panel stopped answering."""
        try:
            return await self._run_once(ctx, input)
        except ToolError as err:
            act = str(input.get("action") or "").strip().lower()
            # a script that runs long is not a lost tab
            if not _lost(err) or act == "close" or (act == "evaluate" and "didn't answer" in str(err)):
                raise
            lost = str(err)
        sid = ctx.session_id
        if "didn't answer" in lost and use_panel(ctx.settings):
            FALLBACK.add(sid)  # this thread carries on in Chrome/Edge instead of the panel
        PANEL.tabs.pop(sid, None)
        await MANAGER.close_tab(sid)
        action = str(input.get("action") or "").strip().lower()
        where = ("the browser panel stopped answering, so this thread now uses its own Chrome/Edge window" if sid in FALLBACK
                 else "the tab had been closed")
        if action == "open":
            res = await self._run_once(ctx, input)
            res.text = f"({where.capitalize()}; AFH opened a fresh tab.)\n" + res.text
            return res
        last = LAST_URL.get(sid)
        if not last:
            raise ToolError(f"This thread's browser tab is gone ({where}). Use `open` to load the page again.")
        res = await self._run_once(ctx, {"action": "open", "url": last})
        if action in ("screenshot", "reload"):
            res.text = f"({where.capitalize()}; AFH opened {last} again in a fresh tab.)\n" + res.text
            return res
        if action in ("text", "elements"):
            again = await self._run_once(ctx, input)
            again.text = f"({where.capitalize()}; AFH opened {last} again in a fresh tab.)\n" + again.text
            return again
        res.text = (f"{where.capitalize()}, so AFH opened {last} again in a fresh tab. Your `{action}` did NOT happen: look at "
                    f"this screenshot and do it again.\n\n" + res.text)
        return res

    async def _run_once(self, ctx: ToolContext, input: dict) -> ToolResult:
        action = str_arg(input, "action").strip().lower()
        if action not in ACTIONS:
            raise ToolError(f"Unknown action {action!r}. Use one of: {', '.join(ACTIONS)}.")
        sid = ctx.session_id
        from afh.engine import device

        agent = device.is_agent(sid)  # the user's agent has a browser of its own (its device), never the panel
        panel = use_panel(ctx.settings) and sid not in FALLBACK and not agent
        if agent and action != "close" and not await device.wait_turn(sid):
            return ToolResult(text="The user has taken over your browser and is still using it themselves. Don't use the browser until they "
                                   "hand it back; tell them what you wanted to do there.", is_error=True)
        if panel and sid in PANEL.paused:
            return ToolResult(text="The user has taken over this thread's browser tab and is using it themselves. Don't use the browser "
                                   "until they hand it back or ask you to; tell them what you wanted to do there.", is_error=True)
        if action == "close":
            await (PANEL.close_tab(sid) if panel else MANAGER.close_tab(sid))
            LAST_URL.pop(sid, None)
            return ToolResult(text="Closed this thread's browser tab.")
        url = ""
        if action == "open":
            url = self._open_url(input)
            await ctx.permissions.require("web", [url], {"url": url, "tool": "browser"})
        elif action == "evaluate":
            await ctx.permissions.require("web", ["javascript"], {"tool": "browser", "script": str(input.get("script", ""))[:500]})
        page = await (PANEL.tab(sid) if panel else MANAGER.tab(sid, ctx.settings))

        async def show(what: str, x=None, y=None, kind: str = "", **more) -> None:
            if panel:
                await PANEL.activity(sid, what, x, y, kind, **more)
            else:
                device.activity(sid, what, x, y, kind, **more)

        result = await self._act(page, action, input, url, show)
        if agent:
            result.text = device.handed_back(sid) + result.text
        try:  # remembered so a lost tab can be put back where it was; and a "not a robot" check is noticed (robotcheck.py)
            from afh.engine import robotcheck

            info = await self._eval(page, "({t: document.title, u: location.href})" if getattr(page, "fb", None) is not None else robotcheck.PROBE) or {}
            here = info.get("u") if isinstance(info, dict) else None
            if isinstance(here, str) and urlsplit(here).scheme in ("http", "https", "file"):
                LAST_URL[sid] = here
            if isinstance(info, dict) and action != "close":
                result.text += robotcheck.seen(ctx.engine, sid, str(info.get("t") or ""), str(here or ""), str(info.get("c") or ""), agent=agent)
        except (ToolError, asyncio.TimeoutError):
            pass
        return result

    @staticmethod
    def _open_url(input: dict) -> str:
        url = str_arg(input, "url").strip()
        if not urlsplit(url).scheme:
            url = "http://" + url
        if urlsplit(url).scheme not in ("http", "https", "file"):
            raise ToolError("Only http(s):// and file:// pages can be opened.")
        return url

    async def _act(self, page: Tab, action: str, input: dict, url: str, show) -> ToolResult:
        """One action in a tab, whichever browser the tab is in (`show` tells the panel what is happening)."""
        if action == "open":
            await show(f"Opening {url}")
            for attempt in range(3):
                loaded = page.wait_for("Page.loadEventFired")
                res = await page.send("Page.navigate", {"url": url})
                # a fresh browser can report the network changing while it settles: try again
                if res.get("errorText") not in ("net::ERR_NETWORK_CHANGED", "net::ERR_NETWORK_IO_SUSPENDED") or attempt == 2:
                    break
                await asyncio.sleep(1)
            if res.get("errorText"):
                return ToolResult(text=f"Couldn't open {url}: {res['errorText']}", is_error=True)
            await self._settle(loaded)
            return await self._shot(page, f"Opened {await self._where(page)}")
        if action == "screenshot":
            await show("Looking at the page", kind="look")
            return await self._shot(page, f"Screenshot of {await self._where(page)}")
        if action == "text":
            await show("Reading the page")
            text = await self._eval(page, "document.body ? document.body.innerText : ''")
            text = str(text or "")
            cut = len(text) > MAX_TEXT
            return ToolResult(text=f"{await self._where(page)}\n\n{text[:MAX_TEXT]}" + ("\n\n[…cut]" if cut else ""), truncated=cut)
        if action == "elements":
            await show("Finding what can be clicked")
            listing = await self._elements(page)
            return ToolResult(text=f"{await self._where(page)}\n\n" + (
                "What you can click or type into (use target \"@N\"; the numbers last until the page changes):\n" + listing if listing
                else "Nothing clickable is visible. Take a screenshot, scroll, or read the page with `text`."))
        if action == "zoom":
            return await self._zoom(page, input)
        if action in ("back", "forward", "reload"):
            await show({"back": "Going back", "forward": "Going forward", "reload": "Reloading"}[action])
            loaded = page.wait_for("Page.loadEventFired")
            if action == "reload":
                await page.send("Page.reload", {})
            else:
                await self._eval(page, f"history.{action}()")
            await self._settle(loaded, 10)
            return await self._shot(page, f"{'Reloaded' if action == 'reload' else 'Went ' + action}: {await self._where(page)}")
        into = ""
        if action in ("click", "double_click", "hover", "drag") or (action == "type" and (input.get("target") or input.get("x") is not None)):
            spot = await self._spot(page, input)
            if isinstance(spot, ToolResult):
                return spot
            x, y, what = spot
            if action == "hover":
                await show(f"Pointing at {what}", x, y, "move")
                await self._mouse(page, "mouseMoved", x, y)
                await asyncio.sleep(0.4)
                return await self._shot(page, f"Moved the pointer to {what}")
            if action == "drag":
                if input.get("to_x") is None or input.get("to_y") is None:
                    raise ToolError("drag needs to_x and to_y.")
                tx, ty = float(input["to_x"]), float(input["to_y"])
                await show(f"Dragging from {what} to ({round(tx)}, {round(ty)})", x, y, "drag", x2=tx, y2=ty)
                await self._mouse(page, "mouseMoved", x, y)
                await self._mouse(page, "mousePressed", x, y, clicks=1)
                for i in range(1, 9):  # a few steps in between, so pages that track the movement see it
                    await self._mouse(page, "mouseMoved", x + (tx - x) * i / 8, y + (ty - y) * i / 8, buttons=1)
                    await asyncio.sleep(0.02)
                await self._mouse(page, "mouseReleased", tx, ty, clicks=1)
                await asyncio.sleep(0.5)
                return await self._shot(page, f"Dragged from {what} to ({round(tx)}, {round(ty)})")
            clicks = 2 if action == "double_click" else 1
            await show(f"{'Double-clicking' if clicks == 2 else 'Clicking'} {what}", x, y, "click", count=clicks)
            await self._mouse(page, "mouseMoved", x, y)
            for n in range(1, clicks + 1):
                await self._mouse(page, "mousePressed", x, y, clicks=n)
                await self._mouse(page, "mouseReleased", x, y, clicks=n)
            if action != "type":
                await asyncio.sleep(0.6)
                return await self._shot(page, f"{'Double-clicked' if clicks == 2 else 'Clicked'} {what}")
            into = f" into {what}"
        if action == "type":
            await show(f"Typing{into}", kind="type")
            await page.send("Input.insertText", {"text": str(input.get("text", ""))})
            if input.get("submit"):
                await self._key(page, "Enter")
            await asyncio.sleep(0.5)
            return await self._shot(page, f"Typed{into or ' into the focused field'}" + (" and pressed Enter" if input.get("submit") else ""))
        if action == "press":
            key = str_arg(input, "key")
            await show(f"Pressing {key}", kind="key")
            await self._key(page, key)
            await asyncio.sleep(0.4)
            return await self._shot(page, f"Pressed {key}")
        if action == "scroll":
            direction = str(input.get("direction", "down")).lower()
            amount = abs(float(input.get("amount") or 650))
            dx = {"left": -amount, "right": amount}.get(direction, 0)
            dy = 0 if dx else (-amount if direction == "up" else amount)
            if input.get("x") is not None and input.get("y") is not None:
                x, y = float(input["x"]), float(input["y"])
            else:
                w, h = await self._size(page)
                x, y = w / 2, h / 2
            await show(f"Scrolling {direction}", x, y, "scroll", dir=direction)
            await page.send("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "deltaX": dx, "deltaY": dy})
            await asyncio.sleep(0.5)
            return await self._shot(page, f"Scrolled {direction}")
        if action == "evaluate":
            await show("Running JavaScript")
            value = await self._eval(page, str_arg(input, "script"))
            out = value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False, default=str)
            return ToolResult(text=str(out)[:MAX_TEXT])
        if action == "network":
            await show("Inspecting network")
            return await self._network(page, input)
        if action == "sources":
            await show("Inspecting source files")
            return await self._sources(page, input)
        if action == "storage":
            await show("Reading what the page keeps")
            return await self._storage(page)
        # console
        lines, page.console = page.console[:], []
        return ToolResult(text="\n".join(lines) if lines else "No console messages since the last check.")

    @staticmethod
    async def _settle(loaded: asyncio.Future, timeout: float = NAV_TIMEOUT) -> None:
        try:
            await asyncio.wait_for(loaded, timeout)
        except asyncio.TimeoutError:
            pass  # still loading; show what is there
        await asyncio.sleep(0.6)

    async def _spot(self, page: Tab, input: dict):
        """(x, y, description) of the target element or the given point, or a ToolResult explaining the miss."""
        if input.get("x") is not None and input.get("y") is not None:
            x, y = float(input["x"]), float(input["y"])
            label = await self._eval(page, f"({_AT_JS})({x}, {y})")
            return x, y, f"{label or 'the page'} at ({round(x)}, {round(y)})"
        target = str(input.get("target") or "").strip()
        if not target:
            raise ToolError("Give a target (CSS selector or visible text) or x and y from the screenshot.")
        spot = await self._eval(page, f"({_FIND_JS})({json.dumps(target)})")
        if not spot:
            # Say what IS there (and number it), so the next try can use @N instead of guessing again.
            where = await self._where(page)
            try:
                listing = await self._elements(page, 60)
            except ToolError:
                listing = ""
            hint = (f"\n\nWhat you can click or type into on this page now — use target \"@N\":\n{listing}" if listing
                    else " Try `elements`, `text`, or a screenshot and x,y.")
            what = "is no longer on the page (the page changed: call `elements` again)" if target.startswith("@") else "matches nothing on the page"
            return ToolResult(text=f"{target!r} {what} — {where}.{hint}", is_error=True)
        return spot["x"], spot["y"], f"{spot['tag']}{' “' + spot['text'] + '”' if spot.get('text') else ''}"

    async def _zoom(self, page: Tab, input: dict) -> ToolResult:
        """A close-up of part of the page (x,y to to_x,to_y on the latest screenshot), for small text and icons."""
        if any(input.get(k) is None for k in ("x", "y", "to_x", "to_y")):
            raise ToolError("zoom needs x,y and to_x,to_y: two opposite corners of the area, read off the latest screenshot.")
        (x1, x2), (y1, y2) = sorted((float(input["x"]), float(input["to_x"]))), sorted((float(input["y"]), float(input["to_y"])))
        w, h = x2 - x1, y2 - y1
        if w < 4 or h < 4:
            raise ToolError("The zoom area is too small: give two opposite corners (x,y and to_x,to_y).")
        sx, sy = 0.0, 0.0
        try:
            got = await self._eval(page, "[scrollX, scrollY]")
            sx, sy = float(got[0]), float(got[1])
        except (ToolError, TypeError, ValueError, IndexError):
            pass
        scale = max(1.0, min(3.0, 900 / max(w, h)))
        try:
            shot = await page.send("Page.captureScreenshot", {"format": "jpeg", "quality": 85,
                                                              "clip": {"x": x1 + sx, "y": y1 + sy, "width": w, "height": h, "scale": scale}})
        except ToolError as err:
            raise ToolError(f"Couldn't take a close-up here ({err}). Use `screenshot`, or `text` / `elements` to read small print.")
        return ToolResult(text=f"A close-up of ({x1:g},{y1:g})–({x2:g},{y2:g}), {scale:.1f}× larger. Keep using the full "
                               "screenshot's x,y for clicks.", images=["data:image/jpeg;base64," + shot["data"]],
                          metadata={"screenshot": True, "zoom": True})

    async def _elements(self, page: Tab, limit: int = 150) -> str:
        got = await self._eval(page, f"({_ELEMENTS_JS})({int(limit)})") or {}
        lines = list(got.get("lines") or [])
        if got.get("more"):
            lines.append(f"(+{got['more']} more — scroll, or use `text` / a CSS selector)")
        return "\n".join(lines)

    @staticmethod
    async def _mouse(page: Tab, kind: str, x: float, y: float, clicks: int = 0, buttons: int = 0) -> None:
        params = {"type": kind, "x": x, "y": y}
        if kind in ("mousePressed", "mouseReleased"):
            params.update(button="left", clickCount=clicks, buttons=1 if kind == "mousePressed" else 0)
        elif buttons:
            params.update(button="left", buttons=buttons)
        await page.send("Input.dispatchMouseEvent", params)

    @classmethod
    async def _size(cls, page: Tab) -> tuple[float, float]:
        size = await cls._eval(page, "[innerWidth, innerHeight]")
        return (float(size[0]), float(size[1])) if isinstance(size, list) and len(size) == 2 else page.viewport

    @staticmethod
    async def _eval(page: Tab, expr: str):
        res = await page.send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if res.get("exceptionDetails"):
            d = res["exceptionDetails"]
            raise ToolError(f"JavaScript error: {(d.get('exception') or {}).get('description') or d.get('text', '')}")
        return (res.get("result") or {}).get("value")

    async def _where(self, page: Tab) -> str:
        info = await self._eval(page, "({t: document.title, u: location.href})") or {}
        return f"{info.get('t') or '(untitled)'} — {info.get('u', '')}"

    @staticmethod
    def _keys(combo: str) -> dict:
        """The DevTools key event for "Enter", "a", "Ctrl+A", "Shift+Tab"…"""
        parts = [p for p in combo.replace(" ", "").split("+") if p] or ["+"]
        *mods, key = parts if not combo.strip().endswith("++") else [*parts, "+"]
        mask = 0
        for m in mods:
            mask |= MODIFIERS.get(m.lower(), 0)
        key = _KEY_NAMES.get(key.lower(), key)
        if len(key) == 1 and key.isalpha():
            key = key.upper() if mask & 8 else key.lower()
        if len(key) == 1:
            vk = ord(key.upper()) if key.isalnum() else _KEY_CODES.get(key, 0)
            code = f"Key{key.upper()}" if key.isalpha() else f"Digit{key}" if key.isdigit() else "Space" if key == " " else ""
        else:
            vk, code = _KEY_CODES.get(key, 0), key
        params = {"key": key, "code": code, "windowsVirtualKeyCode": vk, "modifiers": mask}
        if key == "Enter" and not mask:
            params["text"] = "\r"
        elif len(key) == 1 and not mask & ~8:  # plain or with Shift: it types the character
            params["text"] = key
        command = _EDIT_COMMANDS.get((mask & ~4 | (2 if mask & 4 else 0), key.lower()))  # Cmd works like Ctrl
        if command:
            params["commands"] = [command]  # pages get the key, the field does the edit
        return params

    @classmethod
    async def _key(cls, page: Tab, combo: str) -> None:
        params = cls._keys(combo)
        await page.send("Input.dispatchKeyEvent", {"type": "keyDown" if "text" in params else "rawKeyDown", **params})
        await page.send("Input.dispatchKeyEvent", {"type": "keyUp", **{k: v for k, v in params.items() if k != "text"}})

    # ---- DevTools: network, sources, storage ---------------------------------------------------------

    @staticmethod
    def _pattern(find: str):
        """What to look for: plain text, or a regular expression written /like this/ (add i for any case: /like this/i)."""
        m = re.fullmatch(r"/(.+)/([a-z]*)", find, re.S)
        try:
            return re.compile(m.group(1), re.I if "i" in m.group(2) else 0) if m else re.compile(re.escape(find))
        except re.error as err:
            raise ToolError(f"That regular expression doesn't compile: {err}")

    @staticmethod
    def _block(content: str, a: int, b: int, most: int = 6000) -> str:
        """The code around a match: the whole function or block when one starts there, else the lines around it."""
        start = max(content.rfind("\n", 0, a) + 1, a - 160)
        brace = content.find("{", b, b + 400)
        semi = content.find(";", b, brace if brace != -1 else b + 400)
        if brace != -1 and semi == -1:
            depth, i, stop = 0, brace, min(len(content), brace + most)
            while i < stop:
                c = content[i]
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        return content[start:i + 1]
                i += 1
            return content[start:stop] + "\n[…cut: longer than this]"
        end = content.find("\n", b)
        end = min(end if end != -1 else len(content), b + 400)
        return content[start:end]

    @staticmethod
    def _textual(mime: str, kind: str = "") -> bool:
        mime = (mime or "").lower()
        return kind in ("Document", "Script", "Stylesheet", "XHR", "Fetch") or any(t in mime for t in ("json", "javascript", "html", "text", "xml", "css"))

    @staticmethod
    def _curl(r: dict, post: str) -> str:
        def q(v: str) -> str:
            return "'" + str(v).replace("'", "'\\''") + "'"

        parts = [f"curl {q(r.get('url', ''))}"]
        if (r.get("method") or "GET") not in ("GET", "POST") or (r.get("method") == "POST" and not post):
            parts.append(f"-X {r['method']}")
        for k, v in list((r.get("reqHeaders") or {}).items())[:40]:
            if not k.startswith(":") and k.lower() not in ("content-length", "accept-encoding"):
                parts.append(f"-H {q(f'{k}: {v}')}")
        if post:
            parts.append(f"--data-raw {q(post[:4000])}")
        return " \\\n  ".join(parts)

    async def _post_data(self, page: Tab, r: dict) -> str:
        if r.get("post") is None and r.get("hasPost"):
            try:
                r["post"] = str((await page.send("Network.getRequestPostData", {"requestId": r["id"]}, timeout=10)).get("postData") or "")
            except (ToolError, asyncio.TimeoutError):
                r["post"] = ""
        return r.get("post") or ""

    async def _body(self, page: Tab, r: dict) -> str | None:
        """A response's text, or None when it has none to read (binary, gone from the browser's buffer)."""
        try:
            got = await page.send("Network.getResponseBody", {"requestId": r["id"]}, timeout=15)
        except (ToolError, asyncio.TimeoutError):
            return None
        return None if got.get("base64Encoded") else str(got.get("body") or "")

    async def _network(self, page: Tab, input: dict) -> ToolResult:
        """List the requests the page made; with url, one request in full; with find, the requests whose body holds a text."""
        reqs = list(page.requests.values())
        if not reqs:
            return ToolResult(text="No network requests recorded for this tab yet. Open or reload a page first "
                                   "(requests are captured from when the tab opens).")
        want = str(input.get("url") or "").strip().lower()
        find = str(input.get("find") or "").strip()
        if want:
            reqs = [r for r in reqs if want in (r.get("url") or "").lower()]
            if not reqs:
                return ToolResult(text=f"No recorded request's URL contains {want!r}. Call `network` with no url to list them.", is_error=True)
        if find:
            pat, hits = self._pattern(find), []
            for r in reversed(reqs[-160:]):
                if len(hits) >= 8:
                    break
                post = await self._post_data(page, r)
                body = await self._body(page, r) if self._textual(r.get("mime", ""), r.get("type", "")) and not r.get("error") else None
                for where, text in (("request body", post), ("response", body or "")):
                    m = pat.search(text) if text else None
                    if m:
                        a, b = max(0, m.start() - 200), min(len(text), m.end() + 300)
                        hits.append(f"{self._request_line(r).strip()}\n  in the {where}, at character {m.start()}:\n{text[a:b]}")
                        break
            if not hits:
                return ToolResult(text=f"No recorded request or response holds {find!r}" + (f" (among those whose URL contains {want!r})" if want else "") +
                                       ". The page may not have made that request yet: do the thing on the page that triggers it, then look again.")
            return ToolResult(text=f"Requests that hold {find!r} (newest first). Call `network` with url=<part of that URL> for the whole request:\n\n" +
                                   ("\n\n" + "─" * 48 + "\n\n").join(hits))
        if want:
            offset = max(0, int(input.get("offset") or 0))
            blocks = [await self._request_detail(page, r, offset) for r in reqs[-5:]]
            head = "" if len(reqs) <= 5 else f"(showing the last 5 of {len(reqs)} matching requests)\n\n"
            return ToolResult(text=head + ("\n\n" + "─" * 48 + "\n\n").join(blocks), truncated=len(reqs) > 5)
        lines = [self._request_line(r) for r in reqs[-150:]]
        extra = "" if len(reqs) <= 150 else f"(last 150 of {len(reqs)})\n"
        return ToolResult(text=f"Network requests (oldest first) — status, method, type, size, time, URL:\n{extra}" + "\n".join(lines) +
                               "\n\nCall `network` with url=<part of a URL> for one request in full (headers, bodies, a cURL line), or with "
                               "find=<text> for the requests whose body holds that text.")

    @staticmethod
    def _request_line(r: dict) -> str:
        status = "ERR" if r.get("error") else (str(r["status"]) if r.get("status") is not None else "...")
        size = r.get("size")
        size_s = (f"{round(size / 1024)}K" if isinstance(size, (int, float)) and size >= 1024
                  else str(int(size)) if isinstance(size, (int, float)) else "-")
        ms = f"{r['ms']}ms" if r.get("ms") is not None else ("cache" if r.get("fromCache") else "-")
        return f"{status:>4} {r.get('method', ''):4} {(r.get('type') or '')[:11]:11} {size_s:>6} {ms:>7}  {(r.get('url') or '')[:170]}"

    async def _request_detail(self, page: Tab, r: dict, offset: int = 0) -> str:
        def headers(h: dict) -> str:
            return "\n".join(f"  {k}: {v}" for k, v in list((h or {}).items())[:40]) or "  (none)"

        status = f"FAILED ({r['error']})" if r.get("error") else (
            f"{r['status']} {r.get('statusText', '')}".strip() if r.get("status") is not None else "(pending)")
        parts = [f"{r.get('method', '')} {r.get('url', '')}",
                 f"Status: {status}   Type: {r.get('type') or '?'}   {r.get('mime') or ''}".rstrip()]
        if r.get("redirectedFrom"):
            parts.append(f"Redirected from: {r['redirectedFrom']}")
        parts.append("Request headers:\n" + headers(r.get("reqHeaders")))
        post = await self._post_data(page, r)
        if post:
            parts.append("Request body:\n" + post[:6000] + ("\n[…cut]" if len(post) > 6000 else ""))
        if r.get("respHeaders"):
            parts.append("Response headers:\n" + headers(r.get("respHeaders")))
        body = await self._body(page, r)
        if body is None:
            body = "(no response body to show: it is binary, the request has none, or the browser no longer keeps it)"
            parts.append("Response body:\n" + body)
        else:
            piece = body[offset:offset + 12000]
            more = len(body) - offset - len(piece)
            parts.append(f"Response body ({len(body)} characters" + (f", from {offset}" if offset else "") + "):\n" + piece +
                         (f"\n[…{more} more: call again with offset={offset + len(piece)}]" if more > 0 else ""))
        parts.append("As cURL:\n" + self._curl(r, post))
        return "\n".join(parts)

    async def _sources(self, page: Tab, input: dict) -> ToolResult:
        """List the files the page loaded; with url, read one; with find, the places in them where a text is (a function, a name)."""
        tree = await page.send("Page.getResourceTree")
        res: list[dict] = []

        def walk(node: dict) -> None:
            frame = node.get("frame") or {}
            if frame.get("url"):
                res.append({"frameId": frame.get("id"), "url": frame["url"], "type": "Document"})
            for item in node.get("resources") or []:
                res.append({"frameId": frame.get("id"), "url": item.get("url"), "type": item.get("type"), "size": item.get("contentSize")})
            for child in node.get("childFrames") or []:
                walk(child)

        walk(tree.get("frameTree") or {})
        if not res:
            return ToolResult(text="No source files found. Open a page first.")
        want = str(input.get("url") or "").strip().lower()
        find = str(input.get("find") or "").strip()
        if find:
            pat, hits, looked = self._pattern(find), [], 0
            files = [x for x in res if x.get("type") in ("Document", "Script", "Stylesheet", "XHR", "Fetch", "Other") and (not want or want in (x.get("url") or "").lower())]
            for f in files[:120]:
                if len(hits) >= 10:
                    break
                try:
                    got = await page.send("Page.getResourceContent", {"frameId": f["frameId"], "url": f["url"]}, timeout=20)
                except (ToolError, asyncio.TimeoutError):
                    continue
                if got.get("base64Encoded"):
                    continue
                looked += 1
                content = got.get("content") or ""
                for n, m in enumerate(pat.finditer(content)):
                    if n >= 3 or len(hits) >= 10:
                        break
                    hits.append(f"{f['url']} — at character {m.start()}:\n{self._block(content, m.start(), m.end())}")
            if not hits:
                return ToolResult(text=f"{find!r} is in none of the {looked} files this page loaded" + (f" whose URL contains {want!r}" if want else "") +
                                       ". Try another spelling, a regular expression (/like this/i), or `network` with find for code that came in a response.")
            return ToolResult(text=f"Where {find!r} is in this page's code ({len(hits)} place{'s' if len(hits) != 1 else ''}; a function or block is given whole):\n\n" +
                                   ("\n\n" + "─" * 48 + "\n\n").join(hits))
        if want:
            match = next((x for x in res if want in (x.get("url") or "").lower()), None)
            if not match:
                return ToolResult(text=f"No loaded file's URL contains {want!r}. Call `sources` with no url to list them.", is_error=True)
            try:
                got = await page.send("Page.getResourceContent", {"frameId": match["frameId"], "url": match["url"]})
            except ToolError as err:
                return ToolResult(text=f"Couldn't read {match['url']}: {err}", is_error=True)
            content = got.get("content") or ""
            if got.get("base64Encoded"):
                return ToolResult(text=f"{match['url']} ({match.get('type')}) is binary ({len(content)} base64 chars); not shown as text.")
            offset = max(0, int(input.get("offset") or 0))
            piece = content[offset:offset + MAX_TEXT]
            more = len(content) - offset - len(piece)
            return ToolResult(text=f"{match['url']} ({match.get('type')}, {len(content)} characters" + (f", from {offset}" if offset else "") + f"):\n\n{piece}" +
                                   (f"\n\n[…{more} more: call again with offset={offset + len(piece)}, or use find=<text> to go straight to a function]" if more > 0 else ""),
                              truncated=more > 0)
        lines = [f"{(x.get('type') or '?'):10} {(x.get('url') or '')[:180]}" for x in res[:200]]
        extra = "" if len(res) <= 200 else f"(first 200 of {len(res)})\n"
        return ToolResult(text=f"Source files this page loaded (document, scripts, stylesheets, images…):\n{extra}" + "\n".join(lines) +
                               "\n\nCall `sources` with url=<part of a URL> to read one file, or with find=<text> (a function's name, a string) "
                               "to get the code around it from whichever file has it.")

    async def _storage(self, page: Tab) -> ToolResult:
        """What the page keeps in the browser: its cookies, local storage and session storage (the Application tab)."""
        def cut(v) -> str:
            v = str(v)
            return v if len(v) <= 300 else v[:300] + f"… ({len(v)} characters)"

        where = await self._eval(page, "location.href")
        try:
            cookies = (await page.send("Network.getCookies", {"urls": [where]} if isinstance(where, str) and where.startswith("http") else {})).get("cookies") or []
        except ToolError:
            cookies = []
        stores = await self._eval(page, "(() => { const d = (s) => { try { return Object.fromEntries(Object.keys(s).map(k => [k, s.getItem(k)])); } "
                                        "catch (e) { return {}; } }; return {local: d(localStorage), session: d(sessionStorage)}; })()") or {}
        out = [f"{await self._where(page)}", f"Cookies ({len(cookies)}):"]
        out += [f"  {c.get('name')} = {cut(c.get('value', ''))}   [{c.get('domain')}{c.get('path')}" + ("; HttpOnly" if c.get("httpOnly") else "") +
                ("; Secure" if c.get("secure") else "") + "]" for c in cookies[:80]] or ["  (none)"]
        for label, key in (("Local storage", "local"), ("Session storage", "session")):
            items = stores.get(key) or {}
            out.append(f"{label} ({len(items)}):")
            out += [f"  {k} = {cut(v)}" for k, v in list(items.items())[:80]] or ["  (none)"]
        return ToolResult(text="\n".join(out)[:MAX_TEXT])

    async def _shot(self, page: Tab, summary: str) -> ToolResult:
        data, w, h = await page.screenshot()
        uri = "data:image/jpeg;base64," + data
        errors = [line for line in page.console if line.startswith(("[error]", "[exception]"))]
        note = "\n\nConsole errors on this page:\n" + "\n".join(errors[-10:]) if errors else ""
        size = len(base64.b64decode(data)) // 1024
        if getattr(page, "fb", None) is not None:  # the normal browser (xscreen.py): the whole window, address bar included
            note += ("\n\nNormal browser (sites see an ordinary Chrome): this is its whole window, address bar included. Click, type, "
                     "press, scroll and zoom with x,y from this picture; the page's code and text can't be read here.")
        return ToolResult(text=f"{summary}. Screenshot attached ({w}×{h}, {size} KB; x,y on it are page coordinates).{note}",
                          images=[uri], metadata={"screenshot": True})


_KEY_NAMES = {"enter": "Enter", "return": "Enter", "tab": "Tab", "escape": "Escape", "esc": "Escape", "backspace": "Backspace",
              "delete": "Delete", "del": "Delete", "arrowdown": "ArrowDown", "down": "ArrowDown", "arrowup": "ArrowUp", "up": "ArrowUp",
              "arrowleft": "ArrowLeft", "left": "ArrowLeft", "arrowright": "ArrowRight", "right": "ArrowRight", "space": " ",
              "home": "Home", "end": "End", "pageup": "PageUp", "pagedown": "PageDown"}
_KEY_CODES = {"Enter": 13, "Tab": 9, "Escape": 27, "Backspace": 8, "Delete": 46, "ArrowDown": 40, "ArrowUp": 38, "ArrowLeft": 37,
              "ArrowRight": 39, " ": 32, "Home": 36, "End": 35, "PageUp": 33, "PageDown": 34}

_EDIT_COMMANDS = {(2, "a"): "selectAll", (2, "c"): "copy", (2, "x"): "cut", (2, "v"): "paste", (2, "z"): "undo", (10, "z"): "redo",
                  (2, "y"): "redo"}

# Names what is at a point (for "Clicked button “Save” at (412, 230)").
_AT_JS = """(x, y) => {
  const el = document.elementFromPoint(x, y);
  if (!el) return '';
  const t = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('alt') || el.placeholder || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
  return el.tagName.toLowerCase() + (t ? ' “' + t + '”' : '');
}"""
