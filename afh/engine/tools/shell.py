"""The `shell` tool: runs a command in the project folder through PowerShell (Windows) or bash.

Windows notes: the command goes to powershell.exe as ``-EncodedCommand`` (base64 UTF-16) because
``-Command <text>`` is re-parsed by the shell and mangles quotes. A small wrapper script forces
UTF-8 output and turns the command's real status into the process exit code. PowerShell writes its
own error stream as CLIXML when stderr is a pipe; ``clean_clixml`` turns that back into plain text.
"""

from __future__ import annotations

import asyncio
import base64
import html
import os
import re
import signal
import subprocess
import sys
import time
from typing import Callable

from afh.engine.types import ToolContext, ToolResult, ToolSpec
from afh.engine.tools.files import BaseTool, ToolError, int_arg, str_arg, require_writable

IS_WINDOWS = sys.platform == "win32"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
DEFAULT_TIMEOUT = 120
MAX_TIMEOUT = 600
MAX_OUTPUT = 30_000
TRUNCATION_MARKER = "\n\n… (truncated) …\n\n"

_PS_WRAPPER = """[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ProgressPreference = 'SilentlyContinue'
{command}
$__afh_ok = $?
if ($LASTEXITCODE -ne $null -and $LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}
if (-not $__afh_ok) {{ exit 1 }}
"""


def build_argv(command: str, shell_pref: str | None) -> list[str] | None:
    """argv for the platform shell, or None when the command must go through cmd.exe (see spawn)."""
    if not IS_WINDOWS:
        return ["bash", "-lc", command]
    if shell_pref == "cmd":
        return None
    exe = "pwsh" if shell_pref == "pwsh" else "powershell"
    script = _PS_WRAPPER.format(command=command)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded]


def child_env() -> dict[str, str]:
    env = dict(os.environ)
    # Tools misbehave in a pipe: no pagers, no colour codes, UTF-8 from Python children.
    env.update({"NO_COLOR": "1", "TERM": "dumb", "PAGER": "cat", "GIT_PAGER": "cat", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})
    return env


async def spawn(command: str, cwd: str, shell_pref: str | None, *, stdin: int = subprocess.DEVNULL, env: dict[str, str] | None = None) -> asyncio.subprocess.Process:
    common = dict(cwd=cwd, env={**child_env(), **(env or {})}, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    argv = build_argv(command, shell_pref)
    if argv is None:
        # cmd.exe: let CreateProcess receive the line verbatim; chcp keeps the output UTF-8.
        return await asyncio.create_subprocess_shell(f"chcp 65001>nul & {command}", creationflags=CREATE_NO_WINDOW, **common)
    if IS_WINDOWS:
        return await asyncio.create_subprocess_exec(*argv, creationflags=CREATE_NO_WINDOW, **common)
    return await asyncio.create_subprocess_exec(*argv, start_new_session=True, **common)  # own process group for killpg


async def kill_tree(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    if IS_WINDOWS:
        try:
            killer = await asyncio.create_subprocess_exec("taskkill", "/T", "/F", "/PID", str(proc.pid), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
            await asyncio.wait_for(killer.wait(), 10)
        except (OSError, asyncio.TimeoutError):
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
    try:
        proc.kill()
    except ProcessLookupError:
        pass


_reaping: set[asyncio.Task] = set()


def kill_soon(proc: asyncio.subprocess.Process) -> None:
    """Kill a process tree without waiting for it: a stopped run ends now, not after taskkill."""
    if proc.returncode is not None:
        return
    task = asyncio.get_running_loop().create_task(kill_tree(proc))
    _reaping.add(task)
    task.add_done_callback(_reaping.discard)


_CLIXML_BLOCK = re.compile(r"<Objs [^>]*>(.*?)</Objs>", re.DOTALL)
_CLIXML_ITEM = re.compile(r'<S S="(\w+)">(.*?)</S>', re.DOTALL)
_CLIXML_ESC = re.compile(r"_x([0-9A-Fa-f]{4})_")
_PS_NOISE = re.compile(r"^\s*(At line:\d+|\+ )")


def clean_clixml(text: str) -> str:
    """PowerShell's error/warning stream arrives as CLIXML; turn it into the lines the user would see."""
    if "#< CLIXML" not in text and "<Objs " not in text:
        return text

    def render(block: re.Match) -> str:
        out = []
        for kind, raw in _CLIXML_ITEM.findall(block.group(1)):
            msg = html.unescape(_CLIXML_ESC.sub(lambda m: chr(int(m.group(1), 16)), raw)).rstrip()
            for line in msg.splitlines():
                if not line.strip() or _PS_NOISE.match(line):
                    continue
                out.append(f"WARNING: {line}" if kind.lower() == "warning" else line)
        return ("\n".join(out) + "\n") if out else ""

    text = text.replace("#< CLIXML\r\n", "").replace("#< CLIXML\n", "").replace("#< CLIXML", "")
    return _CLIXML_BLOCK.sub(render, text)


def truncate_output(text: str, limit: int = MAX_OUTPUT) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    half = (limit - len(TRUNCATION_MARKER)) // 2
    head, tail = text[:half], text[-half:]
    # Whole lines on both sides of the cut where a line break is near: half a line reads as a different line.
    cut = head.rfind("\n")
    if cut > half - 400:
        head = head[:cut]
    cut = tail.find("\n")
    if 0 <= cut < 400:
        tail = tail[cut + 1:]
    return head + TRUNCATION_MARKER + tail, True


LIVE_EVERY = 0.25  # seconds between live output updates of a running command
LIVE_TAIL = 6000  # characters of output each update carries
_CR_LINE = re.compile(r"[^\n]*\r(?=[^\n])")  # everything up to the last \r of a line


def live_tail(raw: bytes) -> str:
    """The end of a command's output as a terminal would show it: progress bars redrawn with \\r keep their last state."""
    text = clean_clixml(raw[-LIVE_TAIL * 2:].decode("utf-8", errors="replace")).replace("\r\n", "\n")
    return _CR_LINE.sub("", text)[-LIVE_TAIL:]


async def stream_output(ctx: ToolContext, output: Callable[[], tuple[int, bytes]]) -> None:
    """Send a running command's output to the app as it arrives, so its card fills in live.
    `output()` gives (bytes so far, the end of them). Runs until cancelled; only sends when there is something new."""
    sent = -1
    while True:
        await asyncio.sleep(LIVE_EVERY)
        size, raw = output()
        if size == sent:
            continue
        sent = size
        try:
            ctx.emit("session.tool.progress", {"content": [{"type": "text", "text": live_tail(raw)}], "metadata": {"live": True, "bytes": size}})
        except Exception:  # the live view must never break the command
            return


SILENT_TIP = ("It printed nothing. If it is waiting for input (a password, a yes/no question, a host key), it can never get any "
              "here: stop it and run it non-interactively (for ssh and scp add -o BatchMode=yes -o ConnectTimeout=10).")


# Models often reach for the shell where AFH has a better tool of its own. The result then carries a
# one-line pointer to it (once per thread for each kind), never a refusal: the command still ran.
_CODE_EXT = r"(py|pyw|js|mjs|cjs|ts|tsx|jsx|json|md|css|scss|html|vue|svelte|ya?ml|toml|ini|cfg|ps1|psm1|sh|go|rs|java|kt|cs|c|cc|cpp|h|hpp|rb|php|sql|xml|env)"
_TIPS = (
    ("edit", re.compile(r"\b(set-content|add-content|out-file)\b|\[io\.file\]::write|writealltext|\bsed\s+(-\w+\s+)*-i\b|\bperl\s+-p?i\b|"
                        r"(?<![\d&])>{1,2}\s*['\"]?[\w.:/\\-]+\." + _CODE_EXT + r"\b", re.I),
     "[AFH tip: change files with the `edit`, `write` or `patch` tools rather than shell commands — AFH then shows the diff in "
     "the Changes pane, checks the file for errors, and the user can undo it.]"),
    ("read", re.compile(r"^\s*(cat|type|get-content|gc|head|tail|more)\s", re.I),
     "[AFH tip: the `read` tool shows a file with line numbers and pages through big files (offset/limit) — use it to look at files.]"),
    ("search", re.compile(r"^\s*(grep|rg|findstr|select-string|sls|get-childitem|gci|dir|ls|find|tree)\b|\|\s*(select-string|sls|findstr|grep)\b", re.I),
     "[AFH tip: `grep` (regex over file contents) and `glob` (files by name pattern) search the project faster and skip "
     "node_modules, .git and other noise — use them for finding things.]"),
)
_REMOTE = re.compile(r"^\s*(ssh|scp|docker|kubectl|wsl|podman|vagrant)\b", re.I)
_TIPPED: dict[str, set[str]] = {}


def tool_tip(session_id: str, command: str) -> str:
    """A pointer to AFH's own tool when a shell command stands in for one ("" when none, or already said)."""
    if _REMOTE.match(command):  # files on another machine: the shell is the right tool there
        return ""
    said = _TIPPED.setdefault(session_id, set())
    if len(_TIPPED) > 500:
        _TIPPED.clear()
        _TIPPED[session_id] = said
    for kind, rx, tip in _TIPS:
        if kind not in said and rx.search(command):
            said.add(kind)
            return tip
    return ""


class ShellTool(BaseTool):
    spec = ToolSpec(
        name="shell",
        description=(
            "Runs a command in the project folder and returns its combined stdout/stderr and exit code. On Windows "
            "the command runs in PowerShell (use PowerShell syntax: `;` to chain, `Get-ChildItem`, `$env:VAR`); on "
            "other systems in bash. Use it for builds, tests, git and package managers. Quote paths with spaces, "
            "pass non-interactive flags, and never start commands that wait for input. A command still running after "
            "`timeout` seconds (default 120, max 600) is not killed: it carries on as a background job and you get its job id. "
            "For servers, watchers and anything that runs until stopped, "
            "set `background: true`: it starts a background job, returns its first output and a job id, and you check "
            "on it with the `jobs` tool. Output over 30000 characters is truncated in the middle. Not for files in the "
            "project: `read`, `glob` and `grep` look at them, and `edit`/`write`/`patch` change them (the user sees the "
            "diff and can undo it) — never Set-Content, Out-File, here-strings, sed -i or `>` redirects into source files. "
            "For ssh/scp always add -o BatchMode=yes -o ConnectTimeout=10 so a prompt can't hang the command."
        ),
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The command line to run."},
                "timeout": {"type": "integer", "description": f"Seconds to wait before the command moves to the background (default {DEFAULT_TIMEOUT}, max {MAX_TIMEOUT})."},
                "description": {"type": "string", "description": "One short sentence saying what the command does, shown to the user (e.g. 'Run the unit tests')."},
                "background": {"type": "boolean", "description": "Run as a background job (servers, watchers, long builds): returns right away with a job id. Default false."},
            },
            "required": ["command"],
        },
    )

    async def _run(self, ctx: ToolContext, input: dict) -> ToolResult:
        passed: list[str] = []
        result = await self._go(ctx, input, passed)
        if passed and isinstance(result, ToolResult):  # an address from outside that the user was asked about and allowed
            from .. import outside

            result.text = f"{result.text}\n\n{outside.allowed(passed)}"
        return result

    async def _go(self, ctx: ToolContext, input: dict, passed: list[str]) -> ToolResult:
        require_writable(ctx)
        command = str_arg(input, "command").strip()
        if not command:
            raise ToolError("Missing required parameter 'command'.")
        timeout = min(MAX_TIMEOUT, max(1, int_arg(input, "timeout", DEFAULT_TIMEOUT)))
        description = str_arg(input, "description", required=False)
        background = bool(input.get("background"))
        from .. import outside

        # a thread that is never asked (the bypass mode) is not asked about this either, and is not told it was
        strangers = [] if getattr(ctx.permissions, "bypass", False) else outside.in_command(ctx.engine, ctx.session_id, command)
        if strangers:  # the card says why it is asked; the model's own description follows
            description = outside.reason(strangers) + (f" The agent's note: {description}" if description else "")
        await ctx.permissions.require("shell", [command], {"command": command, "description": description, **({"background": True} if background else {}),
                                                           **({"outside": strangers} if strangers else {})})
        if strangers:
            outside.passed(ctx.engine, ctx.session_id, strangers)
            passed.extend(strangers)
        if background and ctx.jobs is not None:
            from afh.engine.jobs import START_WAIT, start_background

            return await start_background(ctx, command, description, START_WAIT)

        shell_pref = (ctx.settings or {}).get("shell")
        # The folder as it is before the command, so undo can put back what the command changes (engine/shadow.py)
        before = None
        if ((ctx.settings or {}).get("agent") or {}).get("commandUndo", True) is not False and hasattr(ctx.snapshots, "record_before"):
            from .. import shadow

            if not shadow.only_looks(command):
                before = await shadow.photograph(ctx.directory)
        started = time.monotonic()
        try:
            proc = await spawn(command, ctx.directory, shell_pref)
        except FileNotFoundError as e:
            raise ToolError(f"Could not start the shell ({e}).") from None

        buf = bytearray()

        async def pump() -> None:
            assert proc.stdout is not None
            while True:
                chunk = await proc.stdout.read(65536)
                if not chunk:
                    return
                buf.extend(chunk)

        pump_task = asyncio.create_task(pump())
        live_task = asyncio.create_task(stream_output(ctx, lambda: (len(buf), bytes(buf[-LIVE_TAIL * 2:]))))
        timed_out = False
        try:
            await asyncio.wait_for(proc.wait(), timeout)
        except asyncio.TimeoutError:
            # Still running: keep it going as a background job rather than throwing away what it was doing.
            live_task.cancel()
            pump_task.cancel()
            try:
                await pump_task
            except asyncio.CancelledError:
                pass
            job = ctx.jobs.adopt(ctx.session_id, command, ctx.directory, proc, bytes(buf), description) if ctx.jobs is not None else None
            if job is not None:
                return self._moved(command, description, bytes(buf), timeout, job.id, time.monotonic() - started)
            pump_task = asyncio.create_task(pump())
            timed_out = True
            await kill_tree(proc)
            await proc.wait()
        except asyncio.CancelledError:  # the run was stopped
            kill_soon(proc)
            pump_task.cancel()
            raise
        finally:
            live_task.cancel()
        # A surviving grandchild could hold the pipe open; do not wait on it forever.
        try:
            await asyncio.wait_for(pump_task, 5)
        except asyncio.TimeoutError:
            pump_task.cancel()

        elapsed = time.monotonic() - started
        touched: list[dict] = []
        if before:
            from .. import shadow

            for path, status, content in await shadow.changed(ctx.directory, before, await shadow.photograph(ctx.directory) or ""):
                ctx.snapshots.record_before(path, status != "added", content)
                touched.append({"file": path, "status": status})
        output = clean_clixml(buf.decode("utf-8", errors="replace")).replace("\r\n", "\n").strip()
        full = output
        output, truncated = truncate_output(output)
        if truncated:  # the middle is cut from what the model sees, never lost: the whole output goes to a file
            from ..toolfix import save_full

            saved = save_full(full, f"shell_{int(time.time() * 1000)}")
            output += (f"\n[{len(full):,} characters in all; the middle was cut. The whole output is in {saved}: "
                       "read it with the read tool (offset and limit) or search it with grep]") if saved else ""
        code = proc.returncode if proc.returncode is not None else -1
        text = output or "(no output)"
        if timed_out:
            text += f"\n[timed out after {timeout}s - the process tree was killed]"
            if not output:
                text += "\n" + SILENT_TIP
        elif code != 0:
            text += f"\n[exit code: {code}]"
        tip = tool_tip(ctx.session_id, command)
        if tip:
            text += "\n" + tip
        return ToolResult(text=text, is_error=timed_out, truncated=truncated,
                          metadata={"command": command, "description": description, "exit_code": code, "timed_out": timed_out, "duration_ms": int(elapsed * 1000),
                                    **({"changed": touched[:60]} if touched else {})})

    @staticmethod
    def _moved(command: str, description: str, raw: bytes, timeout: int, job_id: str, elapsed: float) -> ToolResult:
        output = clean_clixml(raw.decode("utf-8", errors="replace")).replace("\r\n", "\n").strip()
        output, truncated = truncate_output(output, 8000)
        text = (output or "(no output yet)") + (
            f"\n[still running after {timeout}s, so AFH did not kill it: it carries on as background job {job_id}. "
            f"Wait for it with jobs(action=\"output\", id=\"{job_id}\", wait=60), or stop it with jobs(action=\"stop\", id=\"{job_id}\") "
            "if it should have finished by now.]")
        if not output:
            text += "\n" + SILENT_TIP
        return ToolResult(text=text, truncated=truncated,
                          metadata={"command": command, "description": description, "exit_code": None, "timed_out": True,
                                    "background": True, "job": {"id": job_id}, "duration_ms": int(elapsed * 1000)})
