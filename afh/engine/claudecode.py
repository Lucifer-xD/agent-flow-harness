"""Your Claude subscription in AFH, through the official Claude Code program.

Anthropic's rule (code.claude.com/docs/en/legal-and-compliance, "Authentication and credential use"): a Claude
subscription signs in only to Anthropic's own apps, and other products must never offer a Claude.ai sign-in, route
requests through plan credentials, or collect, store or pass on Claude credentials or session tokens. The same page
says this does not prevent an end user from signing in to the unmodified Claude Code binary with their own
subscription, also where another product runs Claude Code. So this is the only shape AFH uses:

* the program is Claude Code itself, installed the way Anthropic publishes it, never changed or patched;
* the user signs in with Claude Code's own command (``claude auth login``), on Anthropic's own page, with their
  own account. On a machine with a screen that is Claude Code's own window. On one without (a server) AFH runs the
  same command there, shows its link in the app the user holds, and types in the one-time code the page gives the
  user (``Login`` below): the code goes to Claude Code's own process and nowhere else, never kept, never logged.
  AFH never reads, copies, stores or forwards what the sign-in leaves on the machine, and never removes or
  disables any of the program's sign-in methods;
* AFH starts the user's own ``claude`` for the user's own threads, on the user's own machine, and talks to it over
  the documented print-mode stream (``-p --input-format stream-json --output-format stream-json``, the protocol
  the official Agent SDK speaks), with permission questions coming back on that stream (``--permission-prompt-tool
  stdio``). Nobody else's requests ever go through it; it is billed to the user's own plan.
* AFH says in plain text that it runs Claude Code, and never names a feature of its own after Claude Code.

What Claude Code does shows in the thread as AFH shows any model: streamed text and thinking, each tool call as it is
written, permission cards from the thread's own rules, Claude Code's questions as AFH question cards, its to-do list
in AFH's dock, file changes with diffs and undo.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, AsyncIterator

from . import sentfiles
from .runner import Interrupted, ProviderError, Run, _attached_at
from .types import ChatRequest, ModelInfo, PermissionDenied, ProviderConfig, event, new_id, now_ms

log = logging.getLogger("afh.claudecode")

PROVIDER_ID = "claude-code"
KIND = "claude-code"
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
STREAM_LIMIT = 64 * 1024 * 1024  # one stream line can carry a whole file Claude Code wrote


INSTALL_WINDOWS = "irm https://claude.ai/install.ps1 | iex"
INSTALL_UNIX = "curl -fsSL https://claude.ai/install.sh | bash"
SIGN_IN = "claude auth login"


# ---- the program ---------------------------------------------------------------------------------


def command() -> list[str] | None:
    """How to start the user's own Claude Code, or None when it is not installed. AFH_CLAUDE_BIN points tests at a
    stand-in (a .py file runs with this Python)."""
    given = os.environ.get("AFH_CLAUDE_BIN")
    if given:
        return [sys.executable, given] if given.endswith(".py") else [given]
    found = shutil.which("claude")
    if found:
        return [found]
    home = Path.home()
    for p in (home / ".local" / "bin" / "claude.exe", home / ".local" / "bin" / "claude", home / ".claude" / "local" / "claude"):
        if p.exists():
            return [str(p)]
    return None


def _env() -> dict:
    env = dict(os.environ)
    # AFH itself may have been started from inside a Claude Code session (its terminal, or its desktop app). That session
    # hands its children its own ids, its sockets, its app name and even the address it talks to Claude through: a
    # Claude Code AFH starts would take them as its own (wrong app on its sessions, another session's server and
    # limits). Started that way, none of it goes on; started any other way, your own settings are left alone.
    inside = "CLAUDECODE" in env or "CLAUDE_CODE_SESSION_ID" in env or "CLAUDE_CODE_ENTRYPOINT" in env
    for k in list(env):
        if k == "CLAUDECODE" or (inside and (k.startswith("CLAUDE_") or k.startswith("ANTHROPIC_"))):
            env.pop(k, None)
    return env


def _quiet() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


async def _run(args: list[str], timeout: float = 20) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.PIPE, env=_env(), **_quiet())
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return -1, "timed out"
    return proc.returncode or 0, (out or b"").decode("utf-8", "replace") + (err or b"").decode("utf-8", "replace")


async def status() -> dict:
    """Is Claude Code installed, which version, is someone signed in and how. Only `claude auth status` is asked:
    AFH never opens Claude Code's own files. The account's address is left out of what AFH keeps or shows."""
    cmd = command()
    if not cmd:
        return {"installed": False, "signedIn": False, "install": INSTALL_WINDOWS if sys.platform == "win32" else INSTALL_UNIX}
    code, out = await _run([*cmd, "--version"])
    version = out.strip().split(" ")[0] if code == 0 else ""
    code, out = await _run([*cmd, "auth", "status", "--json"])
    try:
        st = json.loads(out[out.index("{"): out.rindex("}") + 1])
    except ValueError:
        st = {}
    method = str(st.get("authMethod") or "none")
    plan = st.get("subscriptionType") or st.get("subscription") or ""
    return {"installed": True, "version": version, "signedIn": bool(st.get("loggedIn")), "method": method,
            "plan": str(plan) if plan else "", "subscription": method not in ("none", "api_key", "apiKey"),
            "signIn": SIGN_IN, "headless": headless()}


def headless() -> bool:
    """No screen to open a window on (a server): the user runs the command in their own terminal."""
    if sys.platform in ("win32", "darwin"):
        return False
    return not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def open_terminal(line: str, title: str) -> bool:
    """Run `line` in a new visible terminal window that the user types into: Claude Code's own installer or its own
    sign-in, in its own window. False on a machine with no screen."""
    if sys.platform == "win32":
        subprocess.Popen(["powershell", "-NoExit", "-NoProfile", "-Command", f"$Host.UI.RawUI.WindowTitle = '{title}'; {line}"],
                         creationflags=subprocess.CREATE_NEW_CONSOLE, env=_env())
        return True
    if sys.platform == "darwin":
        script = line.replace("\\", "\\\\").replace('"', '\\"')
        subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script "{script}"', "-e", 'tell application "Terminal" to activate'])
        return True
    if headless():
        return False
    for term in (["x-terminal-emulator", "-e"], ["gnome-terminal", "--"], ["konsole", "-e"], ["xterm", "-e"]):
        if shutil.which(term[0]):
            subprocess.Popen([*term, "bash", "-lc", f"{line}; exec bash"], env=_env())
            return True
    return False


def install() -> dict:
    """Anthropic's own installer, in a window the user watches. On a server it runs here and its output comes back."""
    if sys.platform == "win32" or not headless():
        line = INSTALL_WINDOWS if sys.platform == "win32" else INSTALL_UNIX
        if open_terminal(line, "Install Claude Code"):
            return {"started": True, "window": True, "command": line}
    out = subprocess.run(["bash", "-lc", INSTALL_UNIX], capture_output=True, text=True, timeout=600)
    return {"started": True, "window": False, "command": INSTALL_UNIX, "code": out.returncode, "output": (out.stdout + out.stderr)[-4000:]}


def sign_in() -> dict:
    """Claude Code's own sign-in in its own window: Anthropic's page opens, the user signs in there. AFH only waits
    and asks `claude auth status` afterwards. On a server the user runs the command in their terminal."""
    cmd = command()
    if not cmd:
        raise RuntimeError("Claude Code is not installed yet")
    if sys.platform == "win32":
        line = "& " + " ".join("'" + c.replace("'", "''") + "'" for c in cmd) + " auth login"
    else:
        line = " ".join(_sh(c) for c in [*cmd, "auth", "login"])
    if open_terminal(line, "Sign in to Claude Code"):
        return {"window": True, "command": SIGN_IN}
    return {"window": False, "command": SIGN_IN}


def _sh(s: str) -> str:
    return s if re.fullmatch(r"[\w./:@=-]+", s) else "'" + s.replace("'", "'\\''") + "'"


# ---- the whole set-up from an app: install, sign in by link and code, turn it on -----------------
#
# On a machine with no screen (a server) Claude Code's own sign-in prints a link and waits for the code its page
# shows. AFH runs that command in a terminal it holds, shows the link in the app the user is holding, and types the
# code the user gives into that terminal: what the user would do by hand over SSH, without the SSH. The code goes to
# Claude Code's own process and nowhere else: AFH never keeps it and never logs it, and it never reads what the
# sign-in leaves behind. On a machine with a screen the sign-in opens in Claude Code's own window, as before.

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b[()][A-Z0-9]|\x1b[=>]")
_LINK = re.compile(r"https://[^\s\"<>]+")
LOGIN_TIME = 15 * 60  # a sign-in nobody finishes is ended


class Login:
    """One run of Claude Code's own sign-in, in a terminal AFH holds. States: starting, link (its page is waiting for
    the user), checking (the code was handed over), done, failed."""

    def __init__(self) -> None:
        self.state = "starting"
        self.url = ""
        self.error = ""
        self.proc: asyncio.subprocess.Process | None = None
        self.master = -1
        self.text = ""
        self.sent_at = 0  # where in the output the code was typed: what comes after tells whether it was taken
        self.on_done: Any = None
        self.tasks: list[asyncio.Task] = []

    def view(self) -> dict:
        return {"state": self.state, "url": self.url, "error": self.error}

    @property
    def live(self) -> bool:
        return self.state in ("starting", "link", "checking")

    async def start(self, on_done: Any = None, flag: bool = True) -> None:
        cmd = command()
        if not cmd:
            raise RuntimeError("Claude Code is not installed yet")
        self.on_done = on_done
        args = [*cmd, "auth", "login", *(["--claudeai"] if flag else [])]
        env = {**_env(), "TERM": "xterm-256color", "NO_COLOR": "1"}
        if os.name == "posix":
            import fcntl
            import pty
            import struct
            import termios

            self.master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 2000, 0, 0))  # wide: its long link stays on one line
            try:
                self.proc = await asyncio.create_subprocess_exec(*args, stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True)
            finally:
                os.close(slave)
            os.set_blocking(self.master, False)
            asyncio.get_running_loop().add_reader(self.master, self._readable)
        else:
            self.proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                             stderr=asyncio.subprocess.STDOUT, env=env, **_quiet())
            self.tasks.append(asyncio.create_task(self._pump()))
        self.tasks.append(asyncio.create_task(self._wait(flag)))

    def _readable(self) -> None:
        try:
            data = os.read(self.master, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self._close()
            return
        self._saw(data)

    async def _pump(self) -> None:
        assert self.proc and self.proc.stdout
        while True:
            data = await self.proc.stdout.read(65536)
            if not data:
                return
            self._saw(data)

    def _saw(self, data: bytes) -> None:
        self.text = (self.text + _ANSI.sub("", data.decode("utf-8", "replace")).replace("\r", ""))[-20000:]
        if self.state in ("starting", "link") and not self.sent_at:
            # its link can come in pieces: one that ends where the output ends so far may still be growing, so it is
            # taken only once something follows it, and a longer one that comes later replaces it
            links = [m.group(0) for m in _LINK.finditer(self.text)
                     if m.end() < len(self.text) and ("oauth" in m.group(0) or "claude" in m.group(0) or "anthropic" in m.group(0))]
            if links:
                self.url = max(links, key=len) if self.state == "link" else links[-1]
                self.state = "link"
        elif self.state == "checking" and re.search(r"paste code|invalid|try again", self.text[self.sent_at:], re.I):
            # it asks again: that code was not the one its page gave
            self.state = "link"
            self.error = "Claude didn't take that code. Open the page again and copy the whole code."

    def send(self, code: str) -> None:
        code = "".join(str(code or "").split())
        if not code or len(code) > 4096 or not code.isprintable():
            raise ValueError("Paste the code the sign-in page shows")
        if self.state not in ("link", "checking") or not self.proc or self.proc.returncode is not None:
            raise ValueError("That sign-in is over. Start again.")
        self.error = ""
        self.sent_at = len(self.text)
        self.state = "checking"
        if self.master >= 0:
            os.write(self.master, code.encode("utf-8") + b"\r")
        elif self.proc.stdin:
            self.proc.stdin.write(code.encode("utf-8") + b"\n")

    async def _wait(self, flag: bool) -> None:
        assert self.proc
        try:
            await asyncio.wait_for(self.proc.wait(), LOGIN_TIME)
        except asyncio.TimeoutError:
            self.stop("The sign-in waited too long. Start again.")
            return
        if self.state == "failed":
            return
        self._close()
        said = [ln.strip() for ln in _LINK.sub("", self.text[self.sent_at:]).splitlines() if ln.strip()]
        if flag and self.proc.returncode and not self.url and re.search(r"unknown option|unknown argument", self.text, re.I):
            self.text = ""  # an older Claude Code: its sign-in has no such switch
            await self.start(self.on_done, flag=False)
            return
        st = await status()
        if st.get("signedIn"):
            self.state = "done"
            if self.on_done:
                try:
                    await self.on_done()
                except Exception as err:
                    log.info("claude code: connecting after the sign-in: %s", err)
                    self.error = str(err)
        else:
            self.state = "failed"
            self.error = (said[-1][:300] if said and self.proc.returncode else "") or "The sign-in did not finish. Start again."

    def _close(self) -> None:
        if self.master >= 0:
            try:
                asyncio.get_running_loop().remove_reader(self.master)
            except (RuntimeError, ValueError):
                pass
            try:
                os.close(self.master)
            except OSError:
                pass
            self.master = -1

    def stop(self, why: str = "") -> None:
        if self.live:
            self.state = "failed"
            self.error = why or "Stopped"
        if self.proc and self.proc.returncode is None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass
        self._close()


LOGIN: Login | None = None
SETUP: dict = {"installing": False, "installError": "", "window": 0.0, "connect": False}


async def connect(engine: Any) -> dict:
    """Add the Claude plan's models to AFH once Claude Code is installed and signed in. Nothing secret is kept: the
    provider only says "the user's own Claude Code runs these"."""
    from . import config as provcfg
    from .providers.catalog import entries

    st = await status()
    if not st.get("installed"):
        raise ValueError("Claude Code is not installed on this computer yet")
    if not st.get("signedIn"):
        raise ValueError("Claude Code is not signed in yet. Sign in first")
    cat = entries()[PROVIDER_ID]
    base = {"name": cat["name"], "kind": cat["kind"], "base_url": "", "headers": {}, "extra": {}, "fetch_models": True,
            "catalog": PROVIDER_ID, "enabled": True}
    provcfg.add_account(PROVIDER_ID, {"auth": {"type": "claude-code", "via": "claude-code", "plan": st.get("plan") or ""}}, base,
                        label=plan_label(st.get("plan")), activate=True)
    provcfg.upsert(PROVIDER_ID, {"fetch_models": True})
    engine.reload_providers()
    try:
        await models(force=True)
        await engine.refresh_models(PROVIDER_ID)
    except Exception as err:
        log.info("claude code models: %s", err)
    engine.publish({"type": "model.updated", "data": {}})
    SETUP["connect"] = False
    return {"ok": True, "id": PROVIDER_ID, "plan": st.get("plan") or ""}


async def _install_job() -> None:
    try:
        out = await asyncio.to_thread(install)
        if out.get("window"):
            SETUP["window"] = time.time()
        elif out.get("code"):
            tail = [ln.strip() for ln in str(out.get("output") or "").splitlines() if ln.strip()]
            SETUP["installError"] = (tail[-1][:300] if tail else "") or "The installer stopped with an error"
    except Exception as err:
        SETUP["installError"] = str(err) or type(err).__name__
    finally:
        SETUP["installing"] = False


async def setup(engine: Any, body: dict | None = None) -> dict:
    """Everything an app needs to put the Claude subscription on this machine, one step at a time: ``status``,
    ``install`` (Anthropic's own installer), ``start`` (the sign-in: by link and code where there is no screen, in
    Claude Code's own window where there is one), ``code`` (what the sign-in page showed), ``cancel``, ``connect``.
    Every answer is the whole picture, so the app only draws it; once the sign-in is through, the plan's models are
    added by themselves."""
    global LOGIN
    from . import config as provcfg

    body = body or {}
    op = str(body.get("op") or "status")
    if op == "install":
        if not SETUP["installing"]:
            SETUP.update(installing=True, installError="", connect=True)
            asyncio.create_task(_install_job())
    elif op == "start":
        if not command():
            raise ValueError("Claude Code is not installed here yet")
        SETUP["connect"] = True
        if headless() or body.get("link"):
            if not (LOGIN and LOGIN.live):
                LOGIN = Login()
                await LOGIN.start(lambda: connect(engine))
        else:
            sign_in()
            SETUP["window"] = time.time()
    elif op == "code":
        if not LOGIN:
            raise ValueError("That sign-in is over. Start again.")
        LOGIN.send(str(body.get("code") or ""))
    elif op == "cancel":
        if LOGIN:
            LOGIN.stop()
        LOGIN = None
        SETUP.update(window=0.0, connect=False)
    elif op == "connect":
        await connect(engine)
    elif op != "status":
        raise KeyError(op)
    st = await status()
    st["connected"] = PROVIDER_ID in (provcfg.load().get("providers") or {})
    if st.get("signedIn") and st.get("subscription") and not st["connected"] and SETUP["connect"] and not (LOGIN and LOGIN.live):
        try:  # signed in in Claude Code's own window: the rest needs nobody
            await connect(engine)
            st["connected"] = True
        except Exception as err:
            log.info("claude code: connecting by itself: %s", err)
    waiting = time.time() - SETUP["window"] < LOGIN_TIME
    st["installing"] = SETUP["installing"] or (waiting and not st.get("installed"))
    st["installError"] = SETUP["installError"]
    st["window"] = waiting and bool(st.get("installed")) and not st.get("signedIn")
    st["login"] = LOGIN.view() if LOGIN else None
    return st


# ---- asking Claude Code itself (no message is sent: nothing is spent from the plan) ---------------


class _Talk:
    """A short-lived Claude Code process for control questions only: its models, a model's window, the plan's usage."""

    def __init__(self, cwd: str | None = None):
        self.cwd = cwd or str(Path.home())
        self.proc: asyncio.subprocess.Process | None = None
        self.n = 0

    async def __aenter__(self) -> "_Talk":
        cmd = command()
        if not cmd:
            raise RuntimeError("Claude Code is not installed")
        self.proc = await asyncio.create_subprocess_exec(*cmd, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                                                         "--model", "haiku", cwd=self.cwd, env=_env(), limit=STREAM_LIMIT, stdin=asyncio.subprocess.PIPE,
                                                         stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, **_quiet())
        return self

    async def ask(self, req: dict, timeout: float = 30) -> dict:
        assert self.proc and self.proc.stdin and self.proc.stdout
        self.n += 1
        rid = f"afh-{self.n}"
        self.proc.stdin.write((json.dumps({"type": "control_request", "request_id": rid, "request": req}) + "\n").encode("utf-8"))
        await self.proc.stdin.drain()

        async def answer() -> dict:
            async for line in self.proc.stdout:  # type: ignore[union-attr]
                try:
                    obj = json.loads(line.decode("utf-8", "replace"))
                except ValueError:
                    continue
                r = obj.get("response") or {}
                if obj.get("type") == "control_response" and r.get("request_id") == rid:
                    if r.get("subtype") == "error":
                        raise RuntimeError(str(r.get("error") or "Claude Code refused"))
                    return r.get("response") or {}
            raise RuntimeError("Claude Code stopped")

        return await asyncio.wait_for(answer(), timeout)

    async def __aexit__(self, *exc) -> None:
        p = self.proc
        if not p:
            return
        try:
            p.stdin.close()  # type: ignore[union-attr]
            await asyncio.wait_for(p.wait(), 5)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass


def _home_dir() -> Path:
    from .. import store as appstore

    d = Path(appstore.AFH_DIR) / "claude-code"
    d.mkdir(parents=True, exist_ok=True)
    return d


async def version() -> str:
    cmd = command()
    if not cmd:
        return ""
    code, out = await _run([*cmd, "--version"])
    return out.strip().split(" ")[0] if code == 0 else ""


_commands: list[dict] = []  # Claude Code's own slash commands and skills, as its last start listed them


async def probe_models() -> list[dict]:
    """The models the signed-in account can use, as Claude Code lists them, each with its real context window (asked
    model by model: a model's window depends on the plan). Saved for this Claude Code version."""
    async with _Talk() as talk:
        init = await talk.ask({"subtype": "initialize"}, timeout=60)
        _commands[:] = [{"name": str(c.get("name")), "description": str(c.get("description") or "")[:200], "hint": str(c.get("argumentHint") or "")}
                        for c in init.get("commands") or [] if isinstance(c, dict) and c.get("name")]
        out = []
        for m in init.get("models") or []:
            if not isinstance(m, dict) or not m.get("value") or m.get("value") == "default":
                continue
            window = 0
            try:
                await talk.ask({"subtype": "set_model", "model": m["value"]})
                window = int((await talk.ask({"subtype": "get_context_usage"})).get("maxTokens") or 0)
            except Exception as err:
                log.info("claude code: no window for %s: %s", m.get("value"), err)
            out.append({**{k: m.get(k) for k in ("value", "resolvedModel", "displayName", "description", "supportedEffortLevels", "supportsFastMode")},
                        "context": window})
    if not out:
        raise RuntimeError("Claude Code listed no models: is it signed in?")
    return out


def _cached_models() -> dict:
    try:
        return json.loads((_home_dir() / "models.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


async def models(force: bool = False) -> list[dict]:
    have = _cached_models()
    v = await version()
    if not force and have.get("models") and have.get("version") == v and time.time() - float(have.get("at") or 0) < 7 * 86400:
        return have["models"]
    got = await probe_models()
    (_home_dir() / "models.json").write_text(json.dumps({"version": v, "at": time.time(), "models": got, "commands": list(_commands),
                                                         "learned": have.get("learned") or {}}, ensure_ascii=False), encoding="utf-8")
    return got


def learn_window(model: str, window: int) -> bool:
    """The real context window of a model, which Claude Code knows only after a turn: before one it says a default
    (1M for Haiku 5.5, where the account's real window was 400k). Kept per model; True when it changed."""
    if not model or window <= 0:
        return False
    have = _cached_models()
    learned = dict(have.get("learned") or {})
    if learned.get(model) == window:
        return False
    learned[model] = window
    have["learned"] = learned
    try:
        (_home_dir() / "models.json").write_text(json.dumps(have, ensure_ascii=False), encoding="utf-8")
    except OSError:
        return False
    return True


def slash_commands() -> list[dict]:
    """Claude Code's own commands and skills for AFH's / menu. Typed in a Claude thread they reach Claude Code as they
    are, and it runs them itself."""
    from . import commands as cmdmod

    out = []
    for c in _commands or _cached_models().get("commands") or []:
        name = str(c.get("name") or "").lstrip("/")
        if not name or ":" not in name and not cmdmod.NAME.match(name):
            continue
        out.append({"name": name, "description": f"Claude Code: {c.get('description') or name}", "source": "claude-code",
                    **({"args": c["hint"]} if c.get("hint") else {})})
    return out


def model_info(m: dict, learned: dict | None = None) -> ModelInfo:
    efforts = [e for e in (m.get("supportedEffortLevels") or []) if isinstance(e, str)]
    learned = _cached_models().get("learned") or {} if learned is None else learned
    window = learned.get(str(m.get("resolvedModel") or "")) or learned.get(str(m["value"])) or m.get("context")
    return ModelInfo(id=str(m["value"]), name="Claude " + str(m.get("displayName") or m["value"]), context=int(window or 200_000),
                     output=64_000, tools=True, reasoning=True, variants=efforts, input=["text", "image"])


async def plan_usage() -> dict:
    """The plan's limits as Claude Code reports them: the 5-hour session, the week, and any model's own weekly cap."""
    async with _Talk() as talk:
        await talk.ask({"subtype": "initialize"}, timeout=60)
        return await talk.ask({"subtype": "get_usage"})


# ---- AFH's tool servers and skills, for Claude Code ------------------------------------------------
#
# The tool servers stay AFH's: AFH keeps them connected and signed in (and renews their tokens), and serves each one
# to Claude Code at a local address of AFH's own (/mcp-bridge/<name>, api.py). Claude Code is only told the address
# and a key that works for nothing else. Every call still asks the thread's rules first, on Claude Code's question.
# AFH's skills go as a plugin folder Claude Code loads for that run (--plugin-dir); skills Claude Code already finds
# itself (~/.claude/skills, the project's .claude/skills) are not sent twice.

BRIDGE_KEY = base64.urlsafe_b64encode(os.urandom(24)).decode().rstrip("=")
_SAFE = re.compile(r"[^A-Za-z0-9_-]")


def bridge_name(name: str) -> str:
    return (_SAFE.sub("_", name).strip("_") or "server")[:40]


def mcp_config(engine: Any, own: str | None = None) -> str | None:
    """A config file naming AFH's connected tool servers for Claude Code, or None when there are none. `own` is a run's
    key for AFH's own tools (Rafiq's browser, vault, AFH itself...), served at /mcp-own/<key> for that run only."""
    try:
        from ..api import ACCESS

        port = ACCESS.get("port")
    except Exception:
        port = None
    mgr = getattr(engine, "mcp", None)
    if not port or (not mgr and not own):
        return None
    servers = {}
    for s in (mgr.status() if mgr else []):
        if s.get("status") != "connected" or not s.get("tools") or bridge_name(s["name"]) == OWN:
            continue
        from urllib.parse import quote

        servers[bridge_name(s["name"])] = {"type": "http", "url": f"http://127.0.0.1:{port}/mcp-bridge/{quote(s['name'], safe='')}",
                                           "headers": {"Authorization": f"Bearer {BRIDGE_KEY}"}}
    if own:
        servers[OWN] = {"type": "http", "url": f"http://127.0.0.1:{port}/mcp-own/{own}", "headers": {"Authorization": f"Bearer {BRIDGE_KEY}"}}
    if not servers:
        return None
    f = _home_dir() / (f"mcp-{own[:10]}.json" if own else "mcp.json")
    f.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    return str(f)


OWN_SKILL_SOURCES = ("global:claude", "project:claude")  # Claude Code reads these itself


def skills_plugin(engine: Any, directory: str) -> str | None:
    """A plugin folder with AFH's skills for this folder (a copy, refreshed when a skill changes), or None."""
    import hashlib

    try:
        skills = [sk for sk in engine.skills_for(directory) if sk.source not in OWN_SKILL_SOURCES]
    except Exception:
        return None
    if not skills:
        return None
    sig = hashlib.sha1()
    for sk in skills:
        for f in sorted(Path(sk.dir).rglob("*")):
            if f.is_file() and not any(part in (".git", "node_modules", "__pycache__", ".venv") for part in f.parts):
                st = f.stat()
                sig.update(f"{f}|{st.st_mtime_ns}|{st.st_size}".encode())
    key = hashlib.sha1(directory.encode("utf-8", "replace")).hexdigest()[:12]
    root = _home_dir() / "plugins" / key
    if (root / ".sig").exists() and (root / ".sig").read_text() == sig.hexdigest():
        return str(root)
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)
    (root / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (root / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "afh", "version": "1.0.0",
                                                                     "description": "Skills from Agent Flow Harness"}), encoding="utf-8")
    for sk in skills:
        dest = root / "skills" / bridge_name(sk.id.replace("/", "-"))
        try:
            shutil.copytree(sk.dir, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".venv"))
        except OSError as err:
            log.info("claude code: skill %s not copied: %s", sk.id, err)
    (root / ".sig").write_text(sig.hexdigest())
    return str(root)



# ---- AFH's own tools, for Claude Code ----------------------------------------------------------------
#
# When Claude Code is Rafiq's model, Rafiq keeps his hands: the browser the user watches and takes over, AFH itself,
# his vault, memory, triggers, people... They are served to that run alone at /mcp-own/<key> (api.py) and run here,
# in AFH, exactly as on any other model: the tool asks the thread's rules itself, {{vault:...}} is filled only for
# the tool and scrubbed from what comes back. Claude Code's own file, shell and web tools stand in for AFH's.

OWN = "afh"  # Claude Code calls them mcp__afh__<name>
OWN_PREFIX = f"mcp__{OWN}__"
NATIVE = {"read", "write", "edit", "patch", "glob", "grep", "list", "shell", "webfetch", "websearch", "todo", "question",
          "subagent", "skill", "jobs", "harness"}  # Claude Code has its own of these
OWN_RUNS: dict[str, Any] = {}  # key -> the ClaudeCodeRun whose tools it opens

OWN_NOTE = """# You are Rafiq, inside AFH

You are Rafiq, the user's personal agent in AFH (Agent Flow Harness). Claude Code is only the engine you think with;
everything below about who you are, your memory and your rules is yours.

Your own AFH tools reach you as `mcp__afh__<name>`: wherever the instructions below name one of your tools (browser,
chrome, computer, afh, me, vault, trigger, routine, memory, threads, agent, people, identity, goal, design...), call its
`mcp__afh__` form. For websites and the user's accounts use `mcp__afh__browser`: it is the browser the user can watch
live and take over, and where your sign-ins live. Messages that arrive as reminders, trigger notices or task reports
come from AFH waking you, not from the user typing. Files you want the user to have go with `mcp__afh__send_file`: it puts
them in the chat they are reading, with a player for sound and video (your SendUserFile lands there too)."""


def own_tools(engine: Any, session: dict, agent: Any) -> list:
    """Rafiq's tools Claude Code does not have its own of. Connected apps go through /mcp-bridge, as for every thread."""
    from . import toolshelf

    shelf: set[str] = set()
    if getattr(engine, "mcp", None):
        try:
            shelf = {t.spec.name for t in engine.mcp.tools()}
        except Exception:
            shelf = set()
    return [t for t in engine.tools_for(session, agent) if t.spec.name not in NATIVE and t.spec.name not in shelf and t.spec.name != toolshelf.NAME]


def own_specs(key: str) -> list[dict]:
    run = OWN_RUNS.get(key)
    from . import steps

    return [{"name": t.spec.name, "description": t.spec.description, "inputSchema": steps.schema_with_why(t.spec.parameters)}
            for t in (run.own if run else [])]


async def call_own(key: str, name: str, args: dict) -> dict:
    """One of Rafiq's tools, run in AFH for Claude Code; the answer in MCP's shape (text, then any screenshots)."""
    from . import toolfix, vault as vaultmod
    from .runner import _Unseen, guard_guest, vault_input
    from .types import ToolContext, ToolResult

    run = OWN_RUNS.get(key)
    if run is None:
        return {"content": [{"type": "text", "text": "This run has ended; AFH's tools are no longer open to it."}], "isError": True}
    tool = next((t for t in run.own if t.spec.name == name), None)
    if tool is None:
        return {"content": [{"type": "text", "text": f"Unknown tool '{name}'. Available: {', '.join(t.spec.name for t in run.own)}"}], "isError": True}
    e = run.engine
    from . import steps

    _, args = steps.take_why(args if isinstance(args, dict) else {})  # his words on the step stay in the chat, not in the tool
    args = toolfix.repair_input(tool, args)
    secrets: dict = {}
    mid = (run.last_msg or {}).get("id") or new_id("msg")
    ctx = ToolContext(session_id=run.sid, message_id=mid, directory=run.directory, permissions=_Unseen(run.gate, secrets),
                      snapshots=e.snapshots_for(run.sid, mid), emit=lambda t, d: None, settings=e.settings(),
                      read_only=e.is_read_only(run.session, run.agent), jobs=e.jobs, engine=e)
    try:
        await guard_guest(e, run.session, run.sid, run.gate, name, args, run.__dict__.setdefault("_guest_ok", set()))
        result = await tool.run(ctx, await vault_input(e, run.session, run.sid, run.gate, name, args, secrets))
    except PermissionDenied as err:
        result = ToolResult(text=f"The user did not allow this action. {err.message}".strip(), is_error=True)
    except asyncio.CancelledError:
        raise
    except Exception as err:
        log.exception("afh tool %s for claude code failed", name)
        result = ToolResult(text=f"{type(err).__name__}: {err}", is_error=True)
    if (result.metadata or {}).get("sent"):  # Claude Code hands back only the words: what was sent waits here for its step
        run.own_sent.append((args.get("files"), result.metadata["sent"]))
    text = vaultmod.scrub(result.text, secrets) if secrets else result.text
    if name not in toolfix.UNCAPPED:
        text, _ = toolfix.cap(text, new_id("call"))
    content: list[dict] = [{"type": "text", "text": text or "(no output)"}]
    for uri in result.images or []:
        if isinstance(uri, str) and uri.startswith("data:") and ";base64," in uri:
            head, data = uri.split(",", 1)
            content.append({"type": "image", "data": data, "mimeType": head[5:].split(";")[0] or "image/png"})
    return {"content": content, "isError": bool(result.is_error)}


def rafiq_prompt(engine: Any) -> str:
    """Rafiq's own instructions (who he is, his memory, his rules) as a file for --append-system-prompt-file."""
    from . import peers

    f = _home_dir() / "rafiq.md"
    f.write_text(OWN_NOTE + "\n\n" + peers.persona(engine), encoding="utf-8")
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    return str(f)


def plan_label(plan: Any) -> str:
    plan = str(plan or "").strip()
    return f"Claude {plan[:1].upper()}{plan[1:]}" if plan else "Claude"


def brings_afh_tools(engine: Any) -> bool:
    """The user's switch (Settings → the Claude subscription → Connection): on unless turned off."""
    try:
        from . import config as provcfg

        return (provcfg.entry(PROVIDER_ID) or {}).get("extra", {}).get("afhTools", True) is not False
    except Exception:
        return True


# ---- the keeper: Claude Code outlives AFH (1.77.4, afh/cckeeper.py) ------------------------------


def runs_dir() -> Path:
    d = _home_dir() / "runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _keeper_command() -> list[str]:
    """How to start the keeper. The installed Windows app runs a copy of its backend kept in AFH's own folder: the
    keeper may outlive this version, and an update must be able to replace every installed file meanwhile."""
    if not getattr(sys, "frozen", False):
        return [sys.executable, "-I", str(Path(__file__).resolve().parent.parent / "cckeeper.py")]
    if sys.platform != "win32":
        return [sys.executable, "--claude-keeper"]
    from .. import __version__, store as appstore

    base = Path(appstore.AFH_DIR) / "keeper"
    here = base / __version__
    exe = here / "afh-keeper.exe"
    if not exe.exists():
        src = Path(sys.executable).parent
        tmp = base / f"{__version__}.new-{os.getpid()}"
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(src, tmp)
        os.replace(tmp / Path(sys.executable).name, tmp / "afh-keeper.exe")
        shutil.rmtree(here, ignore_errors=True)
        os.replace(tmp, here)
        for old in base.iterdir():  # older copies: gone once no keeper runs from them
            if old.name != __version__:
                shutil.rmtree(old, ignore_errors=True)
    return [str(exe), "--claude-keeper"]


class _Input:
    def __init__(self, kept: "Kept"):
        self.kept = kept
        self.closed = False

    def write(self, data: bytes) -> None:
        if not self.closed and self.kept.writer is not None:
            self.kept.writer.write(data)

    async def drain(self) -> None:
        if self.kept.writer is not None:
            try:
                await self.kept.writer.drain()
            except (ConnectionError, OSError):
                self.kept.gone()

    def close(self) -> None:
        if not self.closed:
            self.write(b'{"afh": "close"}\n')
            self.closed = True

    def is_closing(self) -> bool:
        return self.closed or self.kept.writer is None or self.kept.writer.is_closing()


class _Nothing:
    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class Kept:
    """Claude Code held by its keeper, with what ClaudeCodeRun uses of a process: stdin, stdout lines, wait, kill.
    `offset` counts the bytes of out.jsonl read so far; with no keeper left (it ended while AFH was closed), the lines
    come from the file alone."""

    def __init__(self, folder: Path, offset: int = 0):
        self.folder = folder
        self.offset = offset
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.stdin = _Input(self)
        self.stdout = self
        self.stderr = _Nothing()
        self.returncode: int | None = None
        self.done = asyncio.Event()
        self.file = None

    @property
    def pid(self) -> int:
        return int(self.state().get("child") or 0)

    def state(self) -> dict:
        try:
            return json.loads((self.folder / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    @classmethod
    async def start(cls, args: list[str], cwd: str, sid: str) -> "Kept":
        from .. import cckeeper

        folder = runs_dir() / new_id("ccr")
        folder.mkdir(parents=True)
        (folder / "spec.json").write_text(json.dumps({"args": args, "cwd": cwd}), encoding="utf-8")
        (folder / "thread.json").write_text(json.dumps({"session": sid, "started": now_ms()}), encoding="utf-8")
        cmd = await asyncio.to_thread(_keeper_command)
        cckeeper.own_line([*cmd, "--own", str(folder)], _env())
        for _ in range(300):  # it says where it listens once Claude Code is running
            if (folder / "state.json").exists() or (folder / "exit.json").exists():
                break
            await asyncio.sleep(0.05)
        kept = cls(folder)
        if not await kept.connect():
            gone = kept.exit_info()
            raise RuntimeError(gone.get("error") or "Claude Code could not be started")
        return kept

    async def connect(self) -> bool:
        st = self.state()
        if st.get("port"):
            try:
                self.reader, self.writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", int(st["port"]), limit=STREAM_LIMIT), 5)
                self.writer.write((json.dumps({"token": st.get("token"), "from": self.offset}) + "\n").encode())
                await self.writer.drain()
                return True
            except (OSError, asyncio.TimeoutError):
                self.reader = self.writer = None
        if (self.folder / "out.jsonl").exists():  # the keeper is gone: what Claude Code said is all in the file
            self.file = open(self.folder / "out.jsonl", "rb")
            self.file.seek(self.offset)
            self.stdin.closed = True
            return True
        return False

    def exit_info(self) -> dict:
        try:
            return json.loads((self.folder / "exit.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def err_tail(self) -> str:
        try:
            return (self.folder / "err.txt").read_bytes().decode("utf-8", "replace")
        except OSError:
            return ""

    def __aiter__(self):
        return self

    async def __anext__(self) -> bytes:
        if self.file is not None:
            line = self.file.readline()
            if not line or not line.endswith(b"\n"):
                self._end()
                raise StopAsyncIteration
        else:
            try:
                line = await self.reader.readline() if self.reader else b""
            except (ConnectionError, OSError, ValueError):
                line = b""
            if not line or not line.endswith(b"\n"):
                self._end()
                raise StopAsyncIteration
        self.offset += len(line)
        return line

    def _end(self) -> None:
        if self.file is not None:
            self.file.close()
            self.file = None
        self.gone()
        if not self.done.is_set():
            self.done.set()

    def gone(self) -> None:
        w, self.writer = self.writer, None
        if w is not None:
            try:
                w.close()
            except Exception:
                pass

    async def wait(self) -> int:
        await self.done.wait()
        for _ in range(40):  # exit.json is written just after the last line
            info = self.exit_info()
            if info:
                self.returncode = int(info.get("code") if info.get("code") is not None else -1)
                return self.returncode
            if self.alive():
                await asyncio.sleep(0.25)
                continue
            break
        self.returncode = -1 if not self.alive() else None
        return self.returncode if self.returncode is not None else 0

    def alive(self) -> bool:
        pid = int(self.state().get("pid") or 0)
        return bool(pid) and _pid_alive(pid)

    def kill(self) -> None:
        if self.writer is not None and not self.writer.is_closing():
            self.writer.write(b'{"afh": "kill"}\n')
            return
        pid = self.pid
        if pid and _pid_alive(pid):
            try:
                os.kill(pid, 9)
            except OSError:
                pass

    def answered(self) -> set[str]:
        """The questions of Claude Code that AFH already answered (they are in in.jsonl)."""
        out: set[str] = set()
        try:
            for line in (self.folder / "in.jsonl").read_bytes().splitlines():
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict) and obj.get("type") == "control_response":
                    out.add(str((obj.get("response") or {}).get("request_id") or ""))
        except OSError:
            pass
        return out

    async def finish(self) -> None:
        """All of it is shown: the folder goes (marked done first: a folder Windows would not let go of yet is never
        shown again, only removed on a later start)."""
        self.gone()
        try:
            (self.folder / "done").write_text("1", encoding="utf-8")
        except OSError:
            pass
        for _ in range(40):  # the keeper ends a moment after Claude Code
            if not self.alive():
                break
            await asyncio.sleep(0.1)
        shutil.rmtree(self.folder, ignore_errors=True)


def _pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _digest(path: Path) -> str:
    import hashlib

    try:
        return hashlib.sha1(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _said(obj: dict) -> str:
    """The words of a user message to Claude Code (its text blocks), to know it again when it is said back."""
    content = (obj.get("message") or {}).get("content")
    if isinstance(content, str):
        return content.strip()
    return "\n".join(str(b.get("text") or "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text").strip()


def kept_runs() -> list[tuple[Path, dict]]:
    out = []
    for d in sorted(runs_dir().iterdir()) if runs_dir().exists() else []:
        if (d / "done").exists():
            shutil.rmtree(d, ignore_errors=True)
            continue
        try:
            out.append((d, json.loads((d / "thread.json").read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            if time.time() - d.stat().st_mtime > 3600:
                shutil.rmtree(d, ignore_errors=True)
    return out


def reattach_all(engine: Any) -> list[str]:
    """After AFH restarts: every Claude Code run that went on without it is shown again, from where AFH stopped
    reading, and AFH talks to it again (a question it asked meanwhile comes up now)."""
    back: list[str] = []
    for folder, info in kept_runs():
        sid = str(info.get("session") or "")
        session = engine.store.get_session(sid) if sid else None
        if session and ((engine._afh(sid).get("claudeCode") or {}).get("standing") or {}).get("folder") == folder.name:
            continue  # Rafiq's Claude Code standing between his turns: stand_rafiq watches it again
        if not session or sid in engine.runs:
            k = Kept(folder)
            if session is None:
                k.kill()
                shutil.rmtree(folder, ignore_errors=True)
            continue
        k = Kept(folder)
        if not k.alive() and not k.exit_info():
            # Its keeper went down with AFH and left no word of how it ended: on a server, systemd stops every process of
            # the service on a restart, the keeper too. There is nothing to come back to; the thread is picked up like any
            # run a restart cut off (core.resume_interrupted), on Claude Code's own conversation, which kept every step.
            log.info("claude code run for %s ended with AFH: resumed instead", sid)
            shutil.rmtree(folder, ignore_errors=True)
            continue
        run = ClaudeCodeRun(engine, session)
        run.kept_folder = folder
        engine.runs[sid] = run
        run.task = asyncio.ensure_future(run.run())
        run.task.add_done_callback(run.ended)
        back.append(sid)
    return back


# ---- Rafiq's Claude Code stays open, in the Claude app too (Remote Control) ------------------------
#
# Only Rafiq's own conversation. His Claude Code turns Remote Control on (an SDK control request, `remote_control`), so the
# user sees and talks to the same conversation from the Claude app, and it does not close when a reply is done: its
# keeper holds it between his turns. AFH stops reading then ("standing"), and a small watcher wakes a run as soon as
# Claude Code says anything again (the user wrote to it from the Claude app); that run shows it in Rafiq's chat.

WATCH: dict[str, asyncio.Task] = {}  # thread id -> the watcher of its standing Claude Code


def remote_name(engine: Any) -> str:
    """The name the conversation has in the Claude app: Rafiq's own."""
    try:
        from .peers import profile

        return str(profile().get("name") or "Rafiq")
    except Exception:
        return "Rafiq"


def watch(engine: Any, sid: str, folder: Path, offset: int) -> None:
    stop_watch(sid)
    WATCH[sid] = asyncio.ensure_future(_watch(engine, sid, folder, offset))


def stop_watch(sid: str) -> None:
    t = WATCH.pop(sid, None)
    if t and not t.done() and t is not asyncio.current_task():
        t.cancel()


WAKES = ("user", "assistant", "stream_event", "control_request")


async def _watch(engine: Any, sid: str, folder: Path, offset: int) -> None:
    k = Kept(folder, offset)
    woke = False
    try:
        if not await k.connect() or k.file is not None:  # the keeper is gone: nothing stands any more
            k.file and k.file.close()
            forget_standing(engine, sid, kill=False)
            return
        async for line in k:
            try:
                obj = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(obj, dict) and (obj.get("type") in WAKES or (obj.get("type") == "system" and obj.get("subtype") in ("status", "compact_boundary"))):
                woke = True
                break
        if not woke:  # Claude Code ended (closed from the Claude app, or it stopped)
            forget_standing(engine, sid, kill=False)
            return
    except asyncio.CancelledError:
        raise
    except Exception as err:
        log.info("claude code watcher: %s", err)
        return
    finally:
        k.gone()
        if WATCH.get(sid) is asyncio.current_task():
            WATCH.pop(sid, None)
    session = engine.store.get_session(sid)
    if session and sid not in engine.runs:
        run = engine.start_run(session)
        run.woken = True  # set before its task first runs: it reads on from where the last run rested


def forget_standing(engine: Any, sid: str, kill: bool = True) -> None:
    """No Claude Code stands for this thread any more (closed in the Claude app, its model changed, AFH restarted
    without it): the next run starts a new one, on the same conversation."""
    stop_watch(sid)
    try:
        meta = dict(engine._afh(sid).get("claudeCode") or {})
    except Exception:
        return
    st = meta.pop("standing", None)
    if st is None:
        return
    engine._patch_afh(sid, claudeCode=meta)
    folder = runs_dir() / str(st.get("folder") or "")
    if st.get("folder") and folder.exists():
        if kill:
            Kept(folder).kill()
        try:
            (folder / "done").write_text("1", encoding="utf-8")
        except OSError:
            pass
        shutil.rmtree(folder, ignore_errors=True)


def cut_back(meta: dict, kept: list[dict]) -> dict | None:
    """Claude Code keeps the conversation in its own record, so going back in AFH has to reach it too. `kept` are the
    messages left in the thread; the answer is what AFH then remembers about its Claude Code session:

    - `at`: the line the next run cuts the record at. It goes on as a copy (--fork-session), so the whole one stays
      and "put it back" still finds it;
    - no `session` when the record has nothing to cut at: the next run starts a new one and is told what was said."""
    from .ccimport import point_after

    meta = {k: v for k, v in meta.items() if k not in ("standing", "remote", "upto", "at")}
    session = str(meta.get("session") or "")
    for m in reversed(kept) if session else ():
        if m.get("type") == "assistant" and m.get("via") == "claude-code" and m.get("ccMessage"):
            at = point_after(session, str(m["ccMessage"]))
            if at:
                return {**meta, "upto": m["id"], "at": at}
    meta.pop("session", None)
    return {**meta, "rewound": True} if kept else None


def gone_back(engine: Any, sid: str, edited: bool = False) -> None:
    """The thread's messages were cut (a rewind) or rewritten (the context editor, `edited`): Claude Code follows."""
    meta = dict(engine._afh(sid).get("claudeCode") or {})
    if not meta:
        return
    forget_standing(engine, sid)  # an open one still holds what was taken back
    meta.pop("standing", None)
    kept = engine.store.list_messages(sid)
    if edited:  # its record says what the messages said before: only a new one can say what they say now
        meta.pop("session", None)
    engine._patch_afh(sid, claudeCode=cut_back(meta, kept))


def stand_rafiq(engine: Any) -> str | None:
    """When AFH starts: Rafiq on the Claude plan gets his Claude Code open again (in the Claude app too) without
    waiting for his next message. A standing one that is still there is watched again; one left from a model he no
    longer uses is closed."""
    try:
        from .peers import profile

        sid = str(profile().get("thread") or "")
    except Exception:
        return None
    session = engine.store.get_session(sid) if sid else None
    if not session:
        return None
    meta = dict(engine._afh(sid).get("claudeCode") or {})
    st = meta.get("standing") or {}
    try:
        provider = engine.resolve_model(engine.model_ref_for(session, engine.agent_for(session)))[0]
        on_claude = is_claude_code(provider)
    except Exception:
        on_claude = False
    if not on_claude:
        forget_standing(engine, sid)
        return None
    if sid in engine.runs:
        return None
    folder = runs_dir() / str(st.get("folder") or "-")
    if st and Kept(folder).alive():
        watch(engine, sid, folder, int(st.get("offset") or 0))
        return sid
    forget_standing(engine, sid, kill=False)
    if not meta.get("session"):
        return None  # his first turn on Claude opens it
    run = engine.start_run(session)
    run.standup = True
    return sid


# ---- the provider: models, and plain completions for AFH's helpers -------------------------------


class ClaudeCodeProvider:
    """The models of the user's Claude plan. A thread on one of them runs as ClaudeCodeRun; `stream` is a plain answer
    with no tools, for AFH's small helpers (it is never used for a thread's own steps)."""

    def __init__(self, config: ProviderConfig):
        self.config = config

    async def list_models(self) -> list[ModelInfo]:
        """Straight from Claude Code: the models this account has, their real names, effort levels and windows."""
        return [model_info(m) for m in await models()]

    async def stream(self, req: ChatRequest) -> AsyncIterator[dict]:
        cmd = command()
        if not cmd:
            yield {"type": "error", "message": "Claude Code is not installed on this computer", "status": None, "kind": "auth", "response": ""}
            return
        text = "\n\n".join(f"{'User' if m.role in ('user', 'tool') else 'Assistant'}: {m.text}" for m in req.messages if m.text)
        args = [*cmd, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--model", req.model,
                "--tools", "", "--no-session-persistence", "--system-prompt", req.system or "Answer briefly."]
        proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.PIPE, env=_env(), limit=STREAM_LIMIT, **_quiet())
        try:
            proc.stdin.write(text.encode("utf-8"))
            await proc.stdin.drain()
            proc.stdin.close()
            async for line in proc.stdout:
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if obj.get("type") == "stream_event":
                    ev = obj.get("event") or {}
                    d = ev.get("delta") or {}
                    if ev.get("type") == "content_block_delta" and d.get("type") == "text_delta":
                        yield {"type": "text.delta", "text": d.get("text", "")}
                elif obj.get("type") == "result":
                    if obj.get("is_error"):
                        yield {"type": "error", "message": friendly(str(obj.get("result") or "Claude Code failed")), "status": None, "kind": "auth", "response": ""}
                    else:
                        yield {"type": "finish", "reason": "stop"}
            await proc.wait()
        finally:
            if proc.returncode is None:
                proc.kill()


def friendly(said: str) -> str:
    low = said.lower()
    if "not logged in" in low or "/login" in low or "authentication" in low:
        return "Claude Code is not signed in. Sign in under Settings → Models → Claude subscription."
    return said


# ---- names: Claude Code's tools shown as AFH's own cards ----------------------------------------

# Claude Code tool -> (AFH card, {Claude Code field: AFH field})
TOOLS: dict[str, tuple[str, dict[str, str]]] = {
    "Read": ("read", {"file_path": "path", "offset": "offset", "limit": "limit"}),
    "Write": ("write", {"file_path": "path", "content": "content"}),
    "Edit": ("edit", {"file_path": "path", "old_string": "oldString", "new_string": "newString", "replace_all": "replaceAll"}),
    "Glob": ("glob", {"pattern": "pattern", "path": "path"}),
    "Grep": ("grep", {"pattern": "pattern", "path": "path", "glob": "include"}),
    "Bash": ("shell", {"command": "command", "description": "description", "timeout": "timeout", "run_in_background": "background"}),
    "PowerShell": ("shell", {"command": "command", "description": "description", "timeout": "timeout", "run_in_background": "background"}),
    "WebFetch": ("webfetch", {"url": "url"}),
    "TodoWrite": ("todo", {"todos": "todos"}),
    "AskUserQuestion": ("question", {"questions": "questions"}),
}
EDITS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


def afh_name(name: str) -> str:
    if name.startswith(OWN_PREFIX):  # Rafiq's own tool: its own AFH card
        return name[len(OWN_PREFIX):]
    return TOOLS[name][0] if name in TOOLS else name


def afh_input(name: str, inp: dict) -> dict:
    """The input as AFH's card for the same tool reads it. Fields AFH has no name for keep Claude Code's."""
    if not isinstance(inp, dict):
        return {}
    if name not in TOOLS:
        return dict(inp)
    names = TOOLS[name][1]
    out = {names.get(k, k): v for k, v in inp.items()}
    if name == "AskUserQuestion":
        out["questions"] = [{**q, "multiple": bool(q.get("multiSelect"))} for q in inp.get("questions") or [] if isinstance(q, dict)]
    if name == "Grep" and inp.get("output_mode"):
        out["output_mode"] = inp["output_mode"]
    return out


_KEY = re.compile(r'(?<!\\)"(' + "|".join(sorted({k for _, f in TOOLS.values() for k in f if k != f[k]}, key=len, reverse=True)) + r')"(?=\s*:)')


class _Translator:
    """A tool call's JSON as it streams, renamed to AFH's field names on the fly (so the Live pane follows a file
    Claude Code is writing). The last few characters wait until a key name in them is complete."""

    HOLD = 24

    def __init__(self, name: str):
        self.name = name
        self.raw = ""
        self.sent = 0

    def feed(self, piece: str) -> str:
        self.raw += piece
        return self._take(final=False)

    def finish(self) -> str:
        return self._take(final=True)

    def renamed(self) -> str:
        if self.name not in TOOLS:
            return self.raw
        fields = TOOLS[self.name][1]
        return _KEY.sub(lambda m: f'"{fields.get(m.group(1), m.group(1))}"', self.raw)

    def _take(self, final: bool) -> str:
        full = self.renamed()
        upto = len(full) if final else max(self.sent, len(full) - self.HOLD)
        out, self.sent = full[self.sent:upto], upto
        return out


# ---- permissions ----------------------------------------------------------------------------------


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _rel(path: str, directory: str) -> str:
    try:
        return os.path.relpath(path, directory).replace("\\", "/")
    except ValueError:
        return path.replace("\\", "/")


def planned_change(name: str, inp: dict, directory: str) -> tuple[str, str | None, str | None] | None:
    """(file, now, after) for an edit Claude Code asks to make, to show the diff on the card."""
    path = str(inp.get("file_path") or inp.get("notebook_path") or "")
    if not path:
        return None
    full = Path(path if os.path.isabs(path) else os.path.join(directory, path))
    now = _read(full) if full.exists() else None
    after = now
    if name == "Write":
        after = str(inp.get("content") or "")
    elif name == "Edit" and now is not None:
        old, new = str(inp.get("old_string") or ""), str(inp.get("new_string") or "")
        after = now.replace(old, new) if inp.get("replace_all") else now.replace(old, new, 1)
    elif name == "MultiEdit" and now is not None:
        for e in inp.get("edits") or []:
            old, new = str(e.get("old_string") or ""), str(e.get("new_string") or "")
            after = after.replace(old, new) if e.get("replace_all") else after.replace(old, new, 1)
    else:
        return None
    return str(full), now, after


def classify(name: str, inp: dict, directory: str) -> tuple[str, list[str], dict]:
    """A Claude Code tool → the AFH action its rules know (edit / shell / read / web / mcp / tool)."""
    from .tools.files import make_diff

    if name in ("Bash", "PowerShell"):
        cmd = str(inp.get("command") or "")
        return "shell", [cmd], {"command": cmd, "description": str(inp.get("description") or "")}
    if name in EDITS:
        change = planned_change(name, inp, directory)
        path = str(inp.get("file_path") or inp.get("notebook_path") or "")
        meta: dict = {"tool": name}
        if change:
            full, now, after = change
            meta["files"] = [make_diff(_rel(full, directory), now, after).to_dict()]
            path = full
        return "edit", [path], meta
    if name in ("Read", "Glob", "Grep", "LS", "NotebookRead"):
        return "read", [str(inp.get("file_path") or inp.get("path") or inp.get("pattern") or "*")], {}
    if name == "WebFetch":
        return "web", [str(inp.get("url") or "")], {}
    if name == "WebSearch":
        return "web", ["search:" + str(inp.get("query") or "")], {}
    if name.startswith("mcp__"):
        from .mcp import sanitize_tool_name

        server, _, tool = name[5:].partition("__")
        return "mcp", [sanitize_tool_name(server, tool)], {"server": server, "tool": tool, "input": inp}
    return "tool", [name], {"title": f"Claude Code wants to use {name}", "input": inp}


# ---- the run ----------------------------------------------------------------------------------------


class ClaudeCodeRun(Run):
    """One run of a thread whose model is on the Claude plan: the user's own Claude Code does the work, AFH shows it."""

    def __init__(self, engine: Any, session: dict):
        super().__init__(engine, session)
        self.proc: asyncio.subprocess.Process | None = None
        self.parts: dict[str, tuple[dict, dict]] = {}  # tool_use id -> (step message, part)
        self.blocks: dict[int, dict] = {}  # content index -> {"part", "kind", "tr"}
        self.cc_names: dict[str, str] = {}  # tool_use id -> Claude Code's tool name
        self.before: dict[str, tuple[str, str | None]] = {}  # tool_use id -> (file, content before the edit)
        self.started_at: dict[str, float] = {}
        self.turns = 0  # user turns sent and not yet answered (a "result" each)
        self.asked: dict[str, asyncio.Task] = {}  # permission requests in hand, by request id
        self.replies: dict[str, asyncio.Future] = {}
        self.write_lock = asyncio.Lock()
        self.last_msg: dict | None = None
        self.closing: asyncio.Task | None = None
        self.error: dict | None = None
        self.directory = session["location"]["directory"]
        self.ordinal = {"text": 0, "reasoning": 0}
        self.kept_folder: Path | None = None  # set when AFH comes back to a run its keeper held meanwhile
        self.answers_by_q: dict[str, dict] = {}  # the user's answers to Claude Code's questions, by question, in AFH's shape
        self.detached = False  # AFH is closing: Claude Code goes on with its keeper
        self.answered: set[str] = set()
        self.own: list = []  # Rafiq's own AFH tools this run serves to Claude Code (own_tools)
        self.own_key: str | None = None
        self.own_sent: list[tuple[Any, list[dict]]] = []  # files his send_file just gave the user, until that step's result comes by
        self.stands = False  # Rafiq's Claude Code: it stays open when every message is answered (Remote Control)
        self.rested = False  # it did: AFH stopped reading, its keeper holds it
        self.resting = asyncio.Event()
        self.woken = False  # started because the standing Claude Code spoke again (the Claude app)
        self.standup = False  # started only to open Rafiq's Claude Code when AFH starts, with nothing to send
        self.sent: list[str] = []  # the text of each message AFH sent, to tell its echo from one typed in the Claude app
        self.heard = 0.0  # when Claude Code last said something
        self._sig = ""
        self._told = ""  # a digest of the instructions this Claude Code was given

    def detach(self) -> bool:
        """AFH is closing: let go of Claude Code without stopping it (its keeper holds it until AFH is back)."""
        if not isinstance(self.proc, Kept) or self.abort.is_set():
            return False
        self.detached = True
        if self.task and not self.task.done():
            self.task.cancel()
        return True

    def keeps(self) -> bool:
        """Closing AFH does not stop this run."""
        return isinstance(self.proc, Kept)

    def _checkpoint(self) -> None:
        """Where a run that AFH comes back to goes on from: after a whole line, with no step half shown."""
        k = self.proc
        if not isinstance(k, Kept) or (self.msg and not (self.msg.get("time") or {}).get("completed")) or self.asked:
            return  # a question still open is asked again when AFH comes back, so the checkpoint stays before it
        before = {t: v for t, v in self.before.items() if v[1] is None or len(v[1]) < 2_000_000}
        data = {"offset": k.offset, "turns": self.turns, "at": now_ms(), "parts": {t: [m["id"], p["id"]] for t, (m, p) in self.parts.items()},
                "names": self.cc_names, "before": before, "startedAt": self.started_at, "last": (self.last_msg or {}).get("id")}
        try:
            tmp = k.folder / "check.tmp"
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, k.folder / "check.json")
        except OSError:
            log.debug("checkpoint", exc_info=True)

    def _come_back(self, folder: Path) -> Kept:
        """Back after AFH was closed: the state at the last checkpoint, and the half-shown step after it removed (it
        is shown again, whole, from the file)."""
        try:
            c = json.loads((folder / "check.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            c = {}
        store = self.engine.store
        msgs = {m["id"]: m for m in store.list_messages(self.sid)}
        at = int(c.get("at") or 0)
        keep = {mid for mid, _ in (c.get("parts") or {}).values()} | {c.get("last")}
        for m in list(msgs.values()):
            if m.get("type") == "assistant" and m.get("via") == "claude-code" and m["id"] not in keep \
                    and int((m.get("time") or {}).get("created") or 0) > at:
                store.delete_message(self.sid, m["id"])
                msgs.pop(m["id"], None)
        for tid, (mid, pid) in (c.get("parts") or {}).items():
            m = msgs.get(mid)
            part = next((p for p in (m or {}).get("content") or [] if p.get("id") == pid), None)
            if m and part:
                self.parts[tid] = (m, part)
        self.cc_names = dict(c.get("names") or {})
        self.before = {t: tuple(v) for t, v in (c.get("before") or {}).items()}
        self.started_at = {t: float(v) for t, v in (c.get("startedAt") or {}).items()}
        self.turns = int(c.get("turns") or 0)
        self.last_msg = msgs.get(c.get("last")) if c.get("last") else None
        kept = Kept(folder, int(c.get("offset") or 0))
        self.answered = kept.answered()
        return kept

    # ---- talking to the program

    async def send(self, obj: dict) -> None:
        if not self.proc or not self.proc.stdin or self.proc.stdin.is_closing():
            return
        if obj.get("type") == "user":
            self.sent.append(_said(obj))
        async with self.write_lock:
            self.proc.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            await self.proc.stdin.drain()

    async def request(self, sub: dict, timeout: float = 30) -> dict:
        if not self.proc or not self.proc.stdin or self.proc.stdin.is_closing():
            raise RuntimeError("Claude Code is not listening")
        rid = new_id("req")
        fut = asyncio.get_running_loop().create_future()
        self.replies[rid] = fut
        await self.send({"type": "control_request", "request_id": rid, "request": sub})
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self.replies.pop(rid, None)

    def user_content(self, messages: list[dict]) -> list[dict]:
        blocks: list[dict] = []
        for m in messages:
            text = m.get("text", "")
            where = [w for w in (_attached_at(f) for f in m.get("files", []) if isinstance(f, dict)) if w]
            if where:
                text = (text + "\n\n" if text else "") + "\n".join(f"[Attached file: {w}]" for w in where)
            if text:
                blocks.append({"type": "text", "text": text})
            for f in m.get("files", []) or []:
                uri = str((f or {}).get("uri") or "")
                if uri.startswith("data:") and ";base64," in uri:
                    head, data = uri.split(",", 1)
                    blocks.append({"type": "image", "source": {"type": "base64", "media_type": head[5:].split(";")[0], "data": data}})
        return blocks

    def opening(self, meta: dict) -> list[dict]:
        """What goes to Claude Code when the run starts: the user's messages it has not had yet. A thread that began on
        another model gets its earlier conversation once, as a transcript, so Claude Code knows what came before."""
        msgs = self.engine.store.list_messages(self.sid)
        upto = meta.get("upto")
        start = 0
        found = next((i + 1 for i, m in enumerate(msgs) if m["id"] == upto), None) if upto else None
        last_reply = max((i for i, m in enumerate(msgs) if m.get("type") == "assistant"), default=-1)
        start = last_reply + 1 if found is None else found
        away = ""  # turns another model answered since Claude Code was last here: its record does not have them
        if meta.get("session"):
            here = max([i + 1 for i, m in enumerate(msgs) if m.get("via") == "claude-code"] + [start])
            if last_reply >= here:
                from .core import transcript_of

                away, start = transcript_of(msgs[here:last_reply + 1]).strip(), last_reply + 1
        new = [m for m in msgs[start:] if m.get("type") == "user" or (m.get("type") in ("synthetic", "system") and m.get("text"))]
        blocks = self.user_content(new)
        if away:
            blocks.insert(0, {"type": "text", "text": "While you were away, another model carried this conversation on. What was said:\n\n"
                                                     + away[-120_000:] + "\n\n(End of that part.)"})
        earlier = msgs[:start]
        if not meta.get("session") and any(m.get("type") in ("user", "assistant") for m in earlier):
            from .core import transcript_of

            told = transcript_of(earlier)
            if told.strip():
                blocks.insert(0, {"type": "text", "text": ("This conversation was going on before this session. What was said so far:\n\n" if meta.get("rewound")
                                                          else "This conversation started in AFH on another model. What was said so far:\n\n")
                                                         + told[-120_000:] + "\n\n(End of the earlier conversation.)"})
        if msgs:
            self.engine._patch_afh(self.sid, claudeCode={**meta, "upto": msgs[-1]["id"]})
        return blocks

    async def run(self) -> None:  # noqa: C901 - one loop over one stream
        e = self.engine
        store = e.store
        await asyncio.sleep(0)  # woken / standup are set just after the task is made
        if not self.standup:
            self.emit("session.execution.started")
            store.touch(self.sid)
        failed = False
        self.step_saved = False
        notes: asyncio.Task | None = None
        stderr: asyncio.Task | None = None
        try:
            agent = e.agent_for(self.session)
            self.agent = agent
            self.gate = e.gate_for(self.session, agent)
            self.ref = e.model_ref_for(self.session, agent)
            _, model = e.resolve_model(self.ref)
            from . import companion

            rafiq = companion.is_rafiq(e, self.session)  # Rafiq on Claude: his own tools and instructions go with him
            cmd = command()
            if not cmd:
                raise ProviderError({"message": "Claude Code is not installed on this computer. Install it under Settings → Models → Claude subscription.",
                                     "status": None, "kind": "auth", "response": ""})
            meta = dict(e._afh(self.sid).get("claudeCode") or {})
            if meta.get("directory") and meta.get("directory") != self.directory:
                meta = {}  # Claude Code keeps conversations per folder
            args = [*cmd, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                    "--include-partial-messages", "--permission-prompt-tool", "stdio", "--model", model.id]
            if rafiq:
                args += ["--replay-user-messages"]  # what is typed in the Claude app comes back on this line too
            variant = self.ref.get("variant")
            if variant and variant in (model.variants or []):
                args += ["--effort", variant]
            if agent.id == "plan":
                args += ["--permission-mode", "plan"]
            if meta.get("session"):
                args += ["--resume", meta["session"]]
                if meta.get("at"):  # the thread went back (cut_back): the conversation up to there, as a copy
                    args += ["--resume-session-at", meta["at"], "--fork-session"]
            if brings_afh_tools(e):
                if rafiq:
                    self.own = own_tools(e, self.session, agent)
                    if self.own:
                        self.own_key = base64.urlsafe_b64encode(os.urandom(18)).decode().rstrip("=")
                        OWN_RUNS[self.own_key] = self
                cfg = mcp_config(e, self.own_key)
                if cfg:
                    args += ["--mcp-config", cfg]
                plugin = skills_plugin(e, self.directory)
                if plugin:
                    args += ["--plugin-dir", plugin]
            told = ""
            if rafiq:
                told = rafiq_prompt(e)
                args += ["--append-system-prompt-file", told]
                told = _digest(Path(told))
            sig = json.dumps([model.id, variant or "", agent.id, self.directory, bool(rafiq), brings_afh_tools(e)])
            self._sig = sig
            self._told = told
            standing = meta.pop("standing", None)
            reused = False
            if standing and self.kept_folder is None:
                stop_watch(self.sid)
                e._patch_afh(self.sid, claudeCode=meta)
                folder = runs_dir() / str(standing.get("folder") or "-")
                k = Kept(folder, int(standing.get("offset") or 0))
                if rafiq and standing.get("sig") == sig and k.alive() and await k.connect() and k.file is None:
                    self.proc, reused = k, True  # Rafiq's Claude Code, open since his last reply
                    if standing.get("key"):
                        if self.own_key:
                            OWN_RUNS.pop(self.own_key, None)
                        self.own_key = str(standing["key"])
                        OWN_RUNS[self.own_key] = self
                else:
                    if k.file is not None:
                        k.file.close()
                    k.gone()
                    meta["standing"] = standing
                    e._patch_afh(self.sid, claudeCode=meta)
                    forget_standing(e, self.sid)  # another model or setting now: it starts again, same conversation
                    meta = dict(e._afh(self.sid).get("claudeCode") or {})
            if reused:
                blocks = self.opening(meta)
                if told and standing.get("told") != told and blocks:
                    # his instructions changed while his Claude Code stood (his memory, a rule): it started with the old ones
                    text = Path(rafiq_prompt(e)).read_text(encoding="utf-8")
                    blocks.insert(0, {"type": "text", "text": "<system-reminder>Your instructions (who you are, your memory, your rules) "
                                      "changed since this conversation began. These replace the earlier ones:\n\n" + text + "\n</system-reminder>"})
                else:
                    told = standing.get("told") or told  # still the ones it started with
                self._told = told
            elif self.kept_folder is not None:
                # AFH was closed while Claude Code worked: show what it did meanwhile, then talk to it again
                self.proc = self._come_back(self.kept_folder)
                if not await self.proc.connect():
                    await self.proc.finish()
                    raise ProviderError({"message": "Claude Code's work while AFH was closed could not be read", "status": None, "kind": "stream", "response": ""})
                self._notice("resume", "AFH was closed — Claude Code kept working; here is what it did")
                blocks = []
                msgs = self.engine.store.list_messages(self.sid)
                upto = meta.get("upto")
                after = next((i + 1 for i, m in enumerate(msgs) if m["id"] == upto), len(msgs)) if upto else len(msgs)
                self.queued.extend(m for m in msgs[after:] if m.get("type") == "user")  # sent while AFH was closing
            else:
                blocks = self.opening(meta)
                try:
                    self.proc = await Kept.start(args, self.directory, self.sid)
                except Exception as err:  # no keeper: Claude Code as AFH's own child, as before 1.77.4
                    log.warning("claude code keeper: %s", err)
                    self.proc = await asyncio.create_subprocess_exec(*args, cwd=self.directory, env=_env(), limit=STREAM_LIMIT,
                                                                     stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                                     stderr=asyncio.subprocess.PIPE, **_quiet())
            stderr = asyncio.create_task(self._drain_stderr())
            reader = asyncio.create_task(self._read())
            if self.kept_folder is None and not reused:
                hello: dict = {}
                try:
                    hello = (await self.request({"subtype": "initialize"}, timeout=60)).get("response") or {}
                except asyncio.TimeoutError:
                    log.info("claude code: no answer to initialize")
                if rafiq and isinstance(self.proc, Kept) and hello.get("remote_control_available") is not False:
                    await self._remote_on()
            elif reused or (rafiq and self.kept_folder is not None and meta.get("remote")):
                self.stands = True  # Remote Control is on in it already
            if blocks and self.standup:  # something was waiting for him after all: an ordinary turn
                self.standup = False
                self.emit("session.execution.started")
                store.touch(self.sid)
            if blocks:
                self.turns += 1  # counted before it goes: the answer can come back before send() returns
                await self.send({"type": "user", "message": {"role": "user", "content": blocks}, "parent_tool_use_id": None, "session_id": meta.get("session") or ""})
            notes = asyncio.create_task(self._pass_notes())
            guard = None
            if not self.turns and not self.queued:
                if not self.stands:
                    self.proc.stdin.close()
                elif self.woken:
                    guard = asyncio.create_task(self._rest_when_quiet())  # it spoke: wait for what it says
                else:
                    self.resting.set()  # nothing to say to it: it only had to be opened
            if self.stands:
                rest = asyncio.create_task(self.resting.wait())
                await asyncio.wait({reader, rest}, return_when=asyncio.FIRST_COMPLETED)
                if guard:
                    guard.cancel()
                if rest.done() and not reader.done() and not self.abort.is_set():
                    reader.cancel()
                    try:
                        await reader
                    except (asyncio.CancelledError, Exception):
                        pass
                    self._rest()
                else:
                    rest.cancel()
                    await reader
            else:
                await reader
            if self.abort.is_set():
                raise Interrupted()
            if self.error:
                raise ProviderError(self.error)
            if not self.standup:
                self.emit("session.execution.succeeded")
        except (Interrupted, asyncio.CancelledError) as err:
            if isinstance(err, asyncio.CancelledError):
                if self.detached:  # AFH is closing: Claude Code goes on with its keeper, this run is picked up later
                    for t in (notes, stderr):
                        if t and not t.done():
                            t.cancel()
                    if isinstance(self.proc, Kept):
                        self.proc.gone()
                    e.runs.pop(self.sid, None)
                    return
                if not self.abort.is_set():
                    raise
                asyncio.current_task().uncancel()
            await self._interrupt()
            self._mark_interrupted()
            self.emit("session.execution.interrupted")
        except ProviderError as err:
            failed = True
            if self.msg and not self.msg.get("error"):
                self.msg["error"] = err.to_dict()
                self.msg.setdefault("time", {})["completed"] = now_ms()
                store.save_message(self.sid, self.msg)
            self.emit("session.execution.failed", error=err.to_dict())
            self._keep_failure(err.to_dict())
        except Exception as err:
            failed = True
            log.exception("claude code run failed")
            self.emit("session.execution.failed", error={"type": type(err).__name__, "message": str(err)})
            self._keep_failure({"type": type(err).__name__, "message": str(err)})
        finally:
            for t in (notes, stderr):
                if t and not t.done():
                    t.cancel()
            for t in list(self.asked.values()):
                t.cancel()
            if self.stands and not self.rested and not self.detached:
                forget_standing(e, self.sid, kill=False)  # it ended (stopped, failed): nothing stands
            if not self.detached and not self.rested:
                await self._close()
                if isinstance(self.proc, Kept):
                    await self.proc.finish()
            if not self.detached and not self.standup:
                store.touch(self.sid, idle=True)
            e.runs.pop(self.sid, None)
            if self.own_key and not self.detached and not self.rested:
                OWN_RUNS.pop(self.own_key, None)
                try:
                    (_home_dir() / f"mcp-{self.own_key[:10]}.json").unlink(missing_ok=True)
                except OSError:
                    pass
            for req in [r for r in e.pending.values() if r.session_id == self.sid]:
                req.reply("reject", "The run ended")
        if self.queued and not self.abort.is_set() and not failed:
            e.start_run(self.session)  # a message sent just as Claude Code finished: it gets its own turn now
            return
        if not failed and not self.standup:
            await e.after_run(self.session)

    async def _drain_stderr(self) -> None:
        self.stderr_tail = ""
        async for line in self.proc.stderr:
            self.stderr_tail = (self.stderr_tail + line.decode("utf-8", "replace"))[-4000:]

    async def _remote_on(self) -> None:
        """Rafiq's conversation in the Claude app too (Remote Control). It then stays open between his turns."""
        try:
            r = await self.request({"subtype": "remote_control", "enabled": True, "name": remote_name(self.engine)}, timeout=30)
        except Exception as err:
            log.info("claude code: remote control not turned on: %s", err)
            return
        if r.get("subtype") != "success":
            log.info("claude code: remote control refused: %s", r.get("error"))
            return
        got = r.get("response") or {}
        self.stands = True
        meta = dict(self.engine._afh(self.sid).get("claudeCode") or {})
        url = str(got.get("session_url") or "")
        if url.startswith("https://"):
            meta["remote"] = {"url": url, "name": remote_name(self.engine), "at": now_ms()}
        self.engine._patch_afh(self.sid, claudeCode=meta)
        self.emit("session.claudecode.remote", url=meta.get("remote", {}).get("url"))

    def _rest(self) -> None:
        """Every message answered: Claude Code stays open (Remote Control), its keeper holds it, and a watcher wakes a
        run when it says anything again."""
        k = self.proc
        if not isinstance(k, Kept):
            return
        self.rested = True
        self._checkpoint()
        meta = dict(self.engine._afh(self.sid).get("claudeCode") or {})
        meta["standing"] = {"folder": k.folder.name, "offset": k.offset, "sig": self._sig, "key": self.own_key, "told": self._told, "at": now_ms()}
        self.engine._patch_afh(self.sid, claudeCode=meta)
        k.gone()
        watch(self.engine, self.sid, k.folder, k.offset)

    async def _rest_when_quiet(self) -> None:
        """A woken run whose Claude Code said something that was no turn (nothing to answer): it rests again."""
        while True:
            await asyncio.sleep(5)
            if not self.turns and not self.asked and not self.queued and time.time() - self.heard > 15:
                self.resting.set()
                return

    def _replayed(self, obj: dict) -> None:
        """A message Claude Code got, said back. AFH's own are known; any other was typed in the Claude app: it is shown in
        Rafiq's chat, as the user's."""
        content = (obj.get("message") or {}).get("content")
        if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return
        said = _said(obj)
        if said in self.sent:
            self.sent.remove(said)
            return
        if not said.strip():
            return
        msg = {"id": new_id("msg"), "type": "user", "text": said, "time": {"created": now_ms()}, "metadata": {"from": "claude-app"}}
        self.engine.store.add_message(self.sid, msg)
        self.turns += 1
        meta = dict(self.engine._afh(self.sid).get("claudeCode") or {})
        self.engine._patch_afh(self.sid, claudeCode={**meta, "upto": msg["id"]})
        self.emit("session.inbox.enqueued", inboxID=msg["id"], item={"type": "user", "payload": {"text": said, "from": "claude-app"}, "delivery": "steer"})
        self.emit("session.inbox.delivered", inboxID=msg["id"])

    async def _pass_notes(self) -> None:
        """Messages the user sends while Claude Code works go straight to it; it reads them when it can."""
        while True:
            await asyncio.sleep(0.3)
            if self.queued and self.proc and self.proc.stdin and not self.proc.stdin.is_closing():
                notes = list(self.queued)
                self.take_notes()
                blocks = self.user_content([{**m, "text": m.get("text", "")} for m in notes])
                if blocks:
                    self.turns += 1
                    await self.send({"type": "user", "message": {"role": "user", "content": blocks}, "parent_tool_use_id": None, "session_id": ""})
                    meta = dict(self.engine._afh(self.sid).get("claudeCode") or {})
                    self.engine._patch_afh(self.sid, claudeCode={**meta, "upto": notes[-1]["id"]})

    async def _interrupt(self) -> None:
        if self.proc and self.proc.returncode is None:
            try:
                await asyncio.wait_for(self.request({"subtype": "interrupt"}, timeout=3), 4)
            except Exception:
                pass

    async def _close(self) -> None:
        p = self.proc
        if not p:
            return
        try:
            if p.stdin and not p.stdin.is_closing():
                p.stdin.close()
        except Exception:
            pass
        try:
            if isinstance(p, Kept):
                await asyncio.wait_for(p.done.wait(), 8)
            else:
                await asyncio.wait_for(p.wait(), 8)
        except (asyncio.TimeoutError, Exception):
            try:
                p.kill()
                if not isinstance(p, Kept):
                    await asyncio.wait_for(p.wait(), 5)
            except Exception:
                pass

    async def _read(self) -> None:
        assert self.proc and self.proc.stdout
        async for line in self.proc.stdout:
            try:
                obj = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            self.heard = time.time()
            try:
                await self.handle(obj)
            except (Interrupted, asyncio.CancelledError):
                raise
            except Exception:
                log.exception("claude code: could not show %s", str(obj.get("type")))
            if obj.get("type") not in ("stream_event", "control_response"):
                self._checkpoint()
            if obj.get("type") == "result":
                self.turns = max(0, self.turns - 1)
                if not self.turns and not self.queued and self.proc.stdin and not self.proc.stdin.is_closing():
                    # every message answered: ask how full the context is, then Claude Code ends, and so does the run
                    self.closing = asyncio.create_task(self._context_then_close())
        try:
            await asyncio.wait_for(self.proc.wait(), 10)
        except asyncio.TimeoutError:
            return
        if self.proc.returncode not in (0, None) and not self.error and not self.abort.is_set() and not self.msg:
            await asyncio.sleep(0.2)  # the last lines of its error output
            tail = self.proc.err_tail() if isinstance(self.proc, Kept) else getattr(self, "stderr_tail", "")
            said = (tail or "").strip().splitlines()
            self.error = {"message": friendly(said[-1] if said else f"Claude Code stopped (exit {self.proc.returncode})"),
                          "status": None, "kind": "stream", "response": ""}

    # ---- what Claude Code says

    async def handle(self, obj: dict) -> None:
        t = obj.get("type")
        if t == "control_response":
            r = obj.get("response") or {}
            fut = self.replies.get(str(r.get("request_id") or ""))
            if fut and not fut.done():
                fut.set_result(r)
        elif t == "control_request":
            rid, req = str(obj.get("request_id") or ""), obj.get("request") or {}
            if rid in self.answered:
                return  # answered before AFH was closed
            if req.get("subtype") == "can_use_tool":
                self.asked[rid] = asyncio.create_task(self._permission(rid, req))
            else:
                await self.send({"type": "control_response", "response": {"subtype": "error", "request_id": rid,
                                                                           "error": f"AFH does not handle {req.get('subtype')}"}})
        elif t == "control_cancel_request":
            task = self.asked.pop(str(obj.get("request_id") or ""), None)
            if task:
                task.cancel()
        elif t == "system":
            self._system(obj)
        elif t == "stream_event":
            if obj.get("parent_tool_use_id"):
                return  # a helper agent inside Claude Code: its finished steps show on the card that started it
            self._stream(obj.get("event") or {})
        elif t == "assistant":
            self._assistant(obj)
        elif t == "user":
            if obj.get("isReplay"):
                self._replayed(obj)
            else:
                self._results(obj)
        elif t == "result":
            self._result(obj)

    def _system(self, obj: dict) -> None:
        sub = obj.get("subtype")
        if sub == "init":
            meta = dict(self.engine._afh(self.sid).get("claudeCode") or {})
            meta.pop("at", None)  # the copy that ends there is this session now
            meta.pop("rewound", None)
            meta.update({"session": obj.get("session_id"), "directory": self.directory, "model": obj.get("model"),
                         "version": obj.get("claude_code_version")})
            self.engine._patch_afh(self.sid, claudeCode=meta)
            self.emit("session.claudecode", model=obj.get("model"), version=obj.get("claude_code_version"), mode=obj.get("permissionMode"))
        elif sub == "compact_boundary":
            self._notice("compaction", "Claude Code summarised the earlier part of this conversation to make room")
        elif sub == "status" and obj.get("status") == "compacting":
            self.emit("session.notice", kind="compaction", label="Claude Code is summarising the conversation…")

    def _new_step(self, mid: str | None = None) -> dict:
        self._end_step()
        msg = {"id": new_id("msg"), "type": "assistant", "agent": self.agent.id, "model": self.ref, "content": [],
               "time": {"created": now_ms(), "streamed": now_ms()}, "via": "claude-code"}
        if mid:
            msg["ccMessage"] = mid
        self.engine.store.add_message(self.sid, msg)
        self.step_saved = True
        self.msg = msg
        self.blocks = {}
        self.ordinal = {"text": 0, "reasoning": 0}
        self.tokens = {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
        self.emit("session.step.started", assistantMessageID=msg["id"], agent=self.agent.id, model=self.ref, started=msg["time"]["created"])
        return msg

    def _end_step(self, stop: str | None = None) -> None:
        msg = self.msg
        if not msg or msg.get("time", {}).get("completed"):
            return
        for b in self.blocks.values():
            if b["kind"] in ("text", "reasoning") and not b.get("closed"):
                self._close_block(b)
        tools = any(p.get("type") == "tool" for p in msg["content"])
        msg["tokens"] = getattr(self, "tokens", None) or {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
        msg["finish"] = "tool-calls" if tools else ("length" if stop == "max_tokens" else "stop")
        msg["time"]["completed"] = now_ms()
        self.engine.store.save_message(self.sid, msg)
        self.engine.add_usage(self.sid, msg["tokens"], None)  # the plan pays: no per-token cost
        self.emit("session.step.ended", assistantMessageID=msg["id"], finish=msg["finish"], tokens=msg["tokens"], cost=None)
        s = self.engine.store.get_session(self.sid) or {}
        self.emit("session.usage.updated", tokens=s.get("tokens"), cost=s.get("cost", 0))

    def _usage(self, u: dict | None) -> None:
        if not u:
            return
        tk = self.tokens
        if u.get("input_tokens") is not None:
            tk["input"] = int(u.get("input_tokens") or 0)
        if u.get("cache_read_input_tokens") is not None:
            tk["cache"]["read"] = int(u.get("cache_read_input_tokens") or 0)
        if u.get("cache_creation_input_tokens") is not None:
            tk["cache"]["write"] = int(u.get("cache_creation_input_tokens") or 0)
        if u.get("output_tokens") is not None:
            tk["output"] = int(u.get("output_tokens") or 0)

    def _close_block(self, b: dict) -> None:
        b["closed"] = True
        if b.get("hidden"):
            return  # a thinking block that never had words was never shown
        part, msg = b["part"], self.msg
        if b["kind"] == "reasoning":
            part.setdefault("time", {})["completed"] = now_ms()
            self.emit("session.reasoning.ended", assistantMessageID=msg["id"], ordinal=part["ordinal"], text=part["text"])
        else:
            self.emit("session.text.ended", assistantMessageID=msg["id"], ordinal=part["ordinal"], text=part["text"])

    def _stream(self, ev: dict) -> None:
        et = ev.get("type")
        if et == "message_start":
            m = ev.get("message") or {}
            self._new_step(m.get("id"))
            self._usage(m.get("usage"))
            return
        msg = self.msg or self._new_step()
        if et == "content_block_start":
            idx, block = int(ev.get("index") or 0), ev.get("content_block") or {}
            bt = block.get("type")
            if bt in ("text", "thinking", "redacted_thinking"):
                kind = "text" if bt == "text" else "reasoning"
                if any(b["kind"] == kind for b in self.blocks.values()):
                    self.ordinal[kind] += 1
                part = {"type": kind, "text": block.get("text") or block.get("thinking") or "", "ordinal": self.ordinal[kind]}
                if kind == "reasoning":
                    part["time"] = {"created": now_ms()}
                self.blocks[idx] = {"part": part, "kind": kind}
                if kind == "reasoning" and not part["text"]:
                    # shown only once it has words: a model may think without saying (its thinking left out of the
                    # stream), and an empty "Thought" would only be noise
                    self.blocks[idx]["hidden"] = True
                else:
                    msg["content"].append(part)
                    self.emit("session.text.started" if kind == "text" else "session.reasoning.started", assistantMessageID=msg["id"], ordinal=part["ordinal"])
            elif bt in ("tool_use", "server_tool_use", "mcp_tool_use"):
                for b in self.blocks.values():
                    if b["kind"] in ("text", "reasoning") and not b.get("closed"):
                        self._close_block(b)
                name = str(block.get("name") or "tool")
                tid = str(block.get("id") or new_id("call"))
                part = {"type": "tool", "id": tid, "name": afh_name(name), "state": {"status": "streaming", "input": ""},
                        "time": {"created": now_ms()}, "cc": {"name": name}}
                msg["content"].append(part)
                self.parts[tid] = (msg, part)
                self.cc_names[tid] = name
                self.blocks[idx] = {"part": part, "kind": "tool", "tr": _Translator(name)}
                self.emit("session.tool.input.started", assistantMessageID=msg["id"], id=tid, name=part["name"])
        elif et == "content_block_delta":
            b = self.blocks.get(int(ev.get("index") or 0))
            d = ev.get("delta") or {}
            if not b:
                return
            dt = d.get("type")
            if dt == "text_delta" and b["kind"] == "text":
                b["part"]["text"] += d.get("text", "")
                self.emit("session.text.delta", assistantMessageID=msg["id"], ordinal=b["part"]["ordinal"], delta=d.get("text", ""))
            elif dt == "thinking_delta" and b["kind"] == "reasoning":
                if not d.get("thinking"):
                    return
                if b.pop("hidden", False):
                    msg["content"].append(b["part"])
                    self.emit("session.reasoning.started", assistantMessageID=msg["id"], ordinal=b["part"]["ordinal"])
                b["part"]["text"] += d.get("thinking", "")
                self.emit("session.reasoning.delta", assistantMessageID=msg["id"], ordinal=b["part"]["ordinal"], delta=d.get("thinking", ""))
            elif dt == "input_json_delta" and b["kind"] == "tool":
                piece = b["tr"].feed(d.get("partial_json", ""))
                b["part"]["state"]["input"] = b["tr"].renamed()
                if piece:
                    self.emit("session.tool.input.delta", assistantMessageID=msg["id"], id=b["part"]["id"], delta=piece)
        elif et == "content_block_stop":
            b = self.blocks.get(int(ev.get("index") or 0))
            if not b or b.get("closed"):
                return
            if b["kind"] in ("text", "reasoning"):
                self._close_block(b)
                return
            b["closed"] = True
            tr: _Translator = b["tr"]
            rest = tr.finish()
            part = b["part"]
            if rest:
                self.emit("session.tool.input.delta", assistantMessageID=msg["id"], id=part["id"], delta=rest)
            try:
                raw = json.loads(tr.raw) if tr.raw.strip() else {}
            except ValueError:
                raw = {}
            self._called(msg, part, raw)
        elif et == "message_delta":
            self._usage(ev.get("usage"))
            self.stop_reason = (ev.get("delta") or {}).get("stop_reason")
        elif et == "message_stop":
            self._end_step(getattr(self, "stop_reason", None))

    def _called(self, msg: dict, part: dict, raw: dict) -> None:
        """A tool call is written: show it as called, and keep what a file looked like before Claude Code changes it."""
        name = part["cc"]["name"]
        part["cc"]["input"] = raw
        inp = afh_input(name, raw)
        part["state"] = {"status": "running", "input": inp, "metadata": {}}
        self.emit("session.tool.input.ended", assistantMessageID=msg["id"], id=part["id"], text=json.dumps(inp, ensure_ascii=False))
        self.emit("session.tool.called", assistantMessageID=msg["id"], id=part["id"], input=inp, executed=False)
        self.started_at[part["id"]] = time.time()
        if name in EDITS:
            path = str(raw.get("file_path") or raw.get("notebook_path") or "")
            if path:
                full = path if os.path.isabs(path) else os.path.join(self.directory, path)
                existed = os.path.exists(full)
                self.before[part["id"]] = (full, _read(Path(full)) if existed else None)
                try:
                    self.engine.snapshots_for(self.sid, msg["id"]).record(full)  # undo puts it back
                except Exception:
                    log.debug("snapshot", exc_info=True)
        if name == "TodoWrite" and isinstance(raw.get("todos"), list):
            self.engine.set_todos(self.sid, raw["todos"])
        self.engine.store.save_message(self.sid, msg)

    def _assistant(self, obj: dict) -> None:
        """A whole message. Normally it was already shown as it streamed; a message that came only whole (an error
        Claude Code wrote itself, a helper agent's step) is shown from here."""
        m = obj.get("message") or {}
        parent = obj.get("parent_tool_use_id")
        if parent:
            hit = self.parts.get(str(parent))
            if hit:
                pmsg, ppart = hit
                lines = []
                for c in m.get("content") or []:
                    if c.get("type") == "tool_use":
                        inp = c.get("input") or {}
                        what = inp.get("file_path") or inp.get("command") or inp.get("pattern") or inp.get("url") or inp.get("query") or ""
                        lines.append(f"{c.get('name')} {str(what)[:160]}".strip())
                    elif c.get("type") == "text" and c.get("text"):
                        lines.append(c["text"].strip().splitlines()[0][:200])
                if lines:
                    self.emit("session.tool.progress", assistantMessageID=pmsg["id"], id=ppart["id"], metadata={"live": "\n".join(lines)})
            return
        if obj.get("error") or m.get("model") == "<synthetic>":
            said = "".join(c.get("text", "") for c in m.get("content") or [] if c.get("type") == "text") or str(obj.get("error"))
            if obj.get("error"):
                self.error = {"message": friendly(said), "status": None, "kind": "auth" if "auth" in str(obj.get("error")) else "stream",
                              "response": str(obj.get("error"))}
                return
        if self.msg and self.msg.get("ccMessage") == m.get("id"):
            # fill in any tool call whose streamed input was cut, from the whole message
            for c in m.get("content") or []:
                if c.get("type") == "tool_use":
                    hit = self.parts.get(str(c.get("id")))
                    if hit and hit[1]["state"].get("status") == "streaming":
                        self._called(hit[0], hit[1], c.get("input") or {})
            return
        if any(mm.get("ccMessage") == m.get("id") for mm in [self.msg] if mm):
            return
        msg = self._new_step(m.get("id"))
        for c in m.get("content") or []:
            ct = c.get("type")
            if ct == "text" and c.get("text"):
                part = {"type": "text", "text": c["text"], "ordinal": self.ordinal["text"]}
                self.ordinal["text"] += 1
                msg["content"].append(part)
                self.emit("session.text.started", assistantMessageID=msg["id"], ordinal=part["ordinal"])
                self.emit("session.text.delta", assistantMessageID=msg["id"], ordinal=part["ordinal"], delta=part["text"])
                self.emit("session.text.ended", assistantMessageID=msg["id"], ordinal=part["ordinal"], text=part["text"])
            elif ct == "thinking" and c.get("thinking"):
                part = {"type": "reasoning", "text": c["thinking"], "ordinal": self.ordinal["reasoning"], "time": {"created": now_ms(), "completed": now_ms()}}
                self.ordinal["reasoning"] += 1
                msg["content"].append(part)
                self.emit("session.reasoning.started", assistantMessageID=msg["id"], ordinal=part["ordinal"])
                self.emit("session.reasoning.delta", assistantMessageID=msg["id"], ordinal=part["ordinal"], delta=part["text"])
                self.emit("session.reasoning.ended", assistantMessageID=msg["id"], ordinal=part["ordinal"], text=part["text"])
            elif ct == "tool_use":
                name, tid = str(c.get("name") or "tool"), str(c.get("id") or new_id("call"))
                part = {"type": "tool", "id": tid, "name": afh_name(name), "state": {"status": "streaming", "input": ""}, "time": {"created": now_ms()}, "cc": {"name": name}}
                msg["content"].append(part)
                self.parts[tid] = (msg, part)
                self.emit("session.tool.input.started", assistantMessageID=msg["id"], id=tid, name=part["name"])
                self._called(msg, part, c.get("input") or {})
        self._usage(m.get("usage"))
        self._end_step(m.get("stop_reason"))

    def _results(self, obj: dict) -> None:
        if obj.get("parent_tool_use_id"):
            return
        m = obj.get("message") or {}
        content = m.get("content")
        if not isinstance(content, list):
            return
        structured = obj.get("tool_use_result")
        for c in content:
            if not isinstance(c, dict) or c.get("type") != "tool_result":
                continue
            tid = str(c.get("tool_use_id") or "")
            hit = self.parts.get(tid)
            if not hit:
                continue
            msg, part = hit
            body = c.get("content")
            out: list[dict] = []
            if isinstance(body, str):
                out.append({"type": "text", "text": body})
            elif isinstance(body, list):
                for x in body:
                    if x.get("type") == "text":
                        out.append({"type": "text", "text": x.get("text", "")})
                    elif x.get("type") == "image" and (x.get("source") or {}).get("type") == "base64":
                        s = x["source"]
                        out.append({"type": "image", "uri": f"data:{s.get('media_type', 'image/png')};base64,{s.get('data', '')}"})
            if not out:
                out = [{"type": "text", "text": "(no output)"}]
            meta: dict = {"via": "claude-code"}
            name = part["cc"]["name"]
            if tid in self.started_at:
                meta["duration_ms"] = int((time.time() - self.started_at.pop(tid)) * 1000)
            error = bool(c.get("is_error"))
            if not error and tid in self.before:
                from .tools.files import make_diff

                full, old = self.before.pop(tid)
                new = _read(Path(full)) if os.path.exists(full) else None
                if new != old:
                    meta["files"] = [make_diff(_rel(full, self.directory), old, new).to_dict()]
            if name == "AskUserQuestion" and isinstance(structured, dict) and structured.get("answers"):
                from . import questions as qmod

                asked = [q for q in (structured.get("questions") or (((part.get("state") or {}).get("input")) if isinstance((part.get("state") or {}).get("input"), dict) else {}).get("questions") or []) if isinstance(q, dict)]
                # kept in AFH's shape, one {selected, other} per question, the way every page and the agent read them
                meta["answers"] = [self.answers_by_q.pop(str(q.get("question") or ""), None) or a
                                   for q, a in zip(asked, qmod.as_list(structured.get("answers"), asked))] if asked else qmod.as_list(structured.get("answers"))
                if asked:
                    meta["questions"] = asked
            if afh_name(name) in (sentfiles.CLAUDE, sentfiles.NAME) and not error:
                # SendUserFile by itself reaches only the Claude app: the chat the user reads in AFH gets the files too
                inp = part["state"].get("input") if isinstance(part["state"].get("input"), dict) else {}
                i = next((i for i, (asked, _) in enumerate(self.own_sent) if asked == inp.get("files")), None) if name != sentfiles.CLAUDE else None
                meta["sent"] = self.own_sent.pop(i)[1] if i is not None else sentfiles.keep(inp.get("files"), self.directory, str(inp.get("caption") or ""))[0]
            text0 = out[0].get("text", "") if out and out[0].get("type") == "text" else ""
            if error:
                part["state"] = {"status": "error", "input": part["state"].get("input") or {}, "content": out, "metadata": meta,
                                 "error": {"type": "ToolError", "message": text0[:500]}}
                if "permission" in text0.lower() and ("denied" in text0.lower() or "reject" in text0.lower()):
                    meta["rejected"] = True
                self.emit("session.tool.failed", assistantMessageID=msg["id"], id=tid, error=part["state"]["error"], content=out, metadata=meta, executed=True)
            else:
                part["state"] = {"status": "completed", "input": part["state"].get("input") or {}, "content": out, "metadata": meta}
                self.emit("session.tool.success", assistantMessageID=msg["id"], id=tid, content=out, metadata=meta, executed=True)
            self.engine.store.save_message(self.sid, msg)

    async def _context_then_close(self) -> None:
        """Claude Code's own count of what its context holds now (system prompt, tools, skills, the conversation), shown
        on the meter by the message box instead of a guess from the last step's tokens."""
        last = self.last_msg
        replied = last is not None  # a turn the model answered: only then is Claude Code's window the real one
        if last is None:  # a turn with no reply (/compact): the meter sits on the thread's last answer
            last = next((m for m in reversed(self.engine.store.list_messages(self.sid)) if m.get("type") == "assistant"), None)
        try:
            if last is not None:
                r = (await self.request({"subtype": "get_context_usage"}, timeout=8)).get("response") or {}
                used, top = int(r.get("totalTokens") or 0), int(r.get("maxTokens") or 0)
                real = str(r.get("model") or "")
                if not replied:  # it says its default again then (1M for Haiku 5.5): the window learned stays
                    top = int((_cached_models().get("learned") or {}).get(real) or top)
                if used:
                    last["context"] = {"used": used, "max": top}
                    self.engine.store.save_message(self.sid, last)
                    self.emit("session.context", assistantMessageID=last["id"], used=used, max=top)
                if replied and top and learn_window(real, top):
                    # the picker and every meter take the real window from now on
                    ids = {str(m["value"]) for m in _cached_models().get("models") or [] if m.get("resolvedModel") == real or m.get("value") == real}
                    ids.add(str(self.ref.get("id") or ""))  # the model this run used is that one
                    for mi in self.engine.models.get(str(self.ref.get("providerID") or "claude-code"), []):
                        if mi.id in ids:
                            mi.context = top
                    self.engine.publish(event("model.updated"))
        except Exception as err:
            log.info("claude code: context not read: %s", err)
        finally:
            if self.stands and not self.turns and not self.queued and not self.abort.is_set():
                self.resting.set()  # Rafiq's Claude Code stays open (Remote Control)
            elif self.proc and self.proc.stdin and not self.proc.stdin.is_closing() and not self.turns:
                self.proc.stdin.close()

    def _result(self, obj: dict) -> None:
        self.last_msg = self.msg or self.last_msg
        self._end_step()
        if obj.get("is_error") and not self.error:
            said = str(obj.get("result") or obj.get("subtype") or "Claude Code stopped with an error")
            if obj.get("subtype") not in ("success",) or obj.get("terminal_reason") == "api_error" or said:
                self.error = {"message": friendly(said), "status": obj.get("api_error_status"), "kind": "stream", "response": str(obj.get("subtype") or "")}
        denials = obj.get("permission_denials") or []
        meta = dict(self.engine._afh(self.sid).get("claudeCode") or {})
        meta["turns"] = int(meta.get("turns") or 0) + int(obj.get("num_turns") or 0)
        if obj.get("session_id"):
            meta["session"] = obj["session_id"]
        self.engine._patch_afh(self.sid, claudeCode=meta)
        if denials:
            log.info("claude code: %d tool call(s) not allowed", len(denials))

    # ---- permission questions

    async def _permission(self, rid: str, req: dict) -> None:
        name = str(req.get("tool_name") or "")
        inp = req.get("input") or {}
        tid = str(req.get("tool_use_id") or "")
        try:
            if name == "AskUserQuestion":
                resp = await self._question(inp)
            elif name == "ExitPlanMode":
                resp = await self._plan(inp)
            elif name.startswith(OWN_PREFIX) and self.own_key:
                resp = {"behavior": "allow", "updatedInput": inp}  # the AFH tool asks the thread's rules itself when it runs (call_own)
            else:
                action, resources, meta = classify(name, inp, self.directory)
                meta = {**meta, "via": "claude-code", "ccTool": name}
                if req.get("description"):
                    meta.setdefault("description", str(req["description"]))
                if tid and tid in self.parts:
                    meta["toolCallID"] = tid
                await self.gate.require(action, resources, meta)
                resp = {"behavior": "allow", "updatedInput": inp}
        except PermissionDenied as err:
            resp = {"behavior": "deny", "message": err.message or "The user did not allow this."}
        except asyncio.CancelledError:
            return
        except Exception as err:
            log.exception("claude code permission")
            resp = {"behavior": "deny", "message": f"AFH could not ask the user: {err}"}
        finally:
            self.asked.pop(rid, None)
        await self.send({"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": resp}})

    async def _question(self, inp: dict) -> dict:
        from . import questions as qmod

        raw = [{**q, "multiple": bool(q.get("multiSelect"))} for q in inp.get("questions") or [] if isinstance(q, dict)]
        qs = qmod.clean(raw)
        decision, _, answers = await self.gate.ask_user("question", {"title": "Claude has a question", "questions": qs})
        if decision == "reject" or not answers:
            return {"behavior": "deny", "message": "The user dismissed the questions. Carry on with your best judgement or ask in plain text."}
        _, norm = qmod.report(qs, answers)
        out: dict[str, str] = {}
        for q, a in zip(qs, norm):
            self.answers_by_q[q["question"]] = a  # how the answer is kept with the step, once Claude Code reports it
            said = ", ".join(a["selected"])
            if a["other"]:
                said = f"{said}, {a['other']}" if said else a["other"]
            out[q["question"]] = said
        return {"behavior": "allow", "updatedInput": {**inp, "answers": out}}

    async def _plan(self, inp: dict) -> dict:
        plan = str(inp.get("plan") or "")
        decision, message, answers = await self.gate.ask_user("question", {"title": "Claude's plan", "questions": [{
            "question": (plan[:900] + ("…" if len(plan) > 900 else "")) or "Claude Code has finished planning. Start the work?",
            "header": "Plan", "options": [{"label": "Start the work", "description": "Claude Code leaves plan mode and does it"},
                                          {"label": "Keep planning", "description": "Say what to change in the box below"}], "multiple": False}]})
        picked = ((answers or [{}])[0] or {})
        if decision != "reject" and "Start the work" in (picked.get("selected") or []):
            return {"behavior": "allow", "updatedInput": inp}
        why = str(picked.get("other") or message or "").strip()
        return {"behavior": "deny", "message": "The user wants to keep planning." + (f" They said: {why}" if why else "")}


def is_claude_code(provider: Any) -> bool:
    return getattr(getattr(provider, "config", None), "kind", "") == KIND
