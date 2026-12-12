"""The keeper of one Claude Code run (1.77.4): a small program of its own that holds Claude Code, so closing AFH (an
update, a restart, the window) does not end what Claude Code is doing. AFH talks to Claude Code through it; when AFH
goes, Claude Code keeps working and everything it says is kept in a file; when AFH comes back it reads on from where
it stopped and talks to it again. A question Claude Code asks while AFH is closed waits for AFH.

Standard library only: it runs as `python -I cckeeper.py <folder>` from a source checkout, and as
`afh-keeper.exe --claude-keeper <folder>` from a copy of the installed backend (engine/claudecode.py makes it), so an
update can replace the installed files while it runs.

The folder holds:
  spec.json   what to run: {"args": [...], "cwd": "..."}; the environment is the keeper's own (AFH starts it with it)
  state.json  where to reach it: {"port", "token", "pid", "child"}; written once Claude Code is running
  out.jsonl   every line Claude Code wrote, in order
  in.jsonl    every line AFH sent it
  err.txt     the end of what Claude Code wrote to its error output
  exit.json   {"code"} once Claude Code has ended

AFH connects to 127.0.0.1:<port>, sends {"token", "from": <byte offset in out.jsonl>} on one line, and gets out.jsonl
from there on and then each new line as it comes. Each line AFH sends goes to Claude Code; {"afh": "close"} ends its
input, {"afh": "kill"} ends it. When Claude Code ends, the keeper sends what is left, closes the line and ends too.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ALONE = 12 * 3600  # no AFH for this long: nobody is coming back, Claude Code is stopped


def _write(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def _flags() -> int:
    if sys.platform != "win32":
        return 0
    return subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | 0x01000000  # CREATE_BREAKAWAY_FROM_JOB


def own_line(cmd: list[str], env: dict | None = None) -> None:
    """Start `cmd` as a program of its own: not a child AFH's closing takes with it (on Windows, out of the desktop
    app's job, and with a parent that is already gone, so a kill of AFH's process tree does not reach it)."""
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "env": env, "close_fds": True}
    if sys.platform == "win32":
        try:
            subprocess.Popen(cmd, creationflags=_flags(), **kw)
        except OSError:  # a job that does not let its programs leave: still detached from AFH's process tree
            subprocess.Popen(cmd, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP, **kw)
    else:
        subprocess.Popen(cmd, start_new_session=True, **kw)


class Keeper:
    def __init__(self, folder: Path):
        self.folder = folder
        spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
        self.args, self.cwd = list(spec["args"]), spec.get("cwd") or None
        self.token = secrets.token_hex(16)
        self.lock = threading.Lock()  # one line at a time into out.jsonl and to AFH
        self.client: socket.socket | None = None
        self.alone_since = time.time()
        self.ended = threading.Event()
        self.err = b""

    def run(self) -> int:
        quiet = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        self.child = subprocess.Popen(self.args, cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **quiet)
        self.out = open(self.folder / "out.jsonl", "ab")
        self.inp = open(self.folder / "in.jsonl", "ab")
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        srv.settimeout(1.0)
        _write(self.folder / "state.json", {"port": srv.getsockname()[1], "token": self.token, "pid": os.getpid(), "child": self.child.pid})
        threading.Thread(target=self._pump_out, daemon=True).start()
        threading.Thread(target=self._pump_err, daemon=True).start()
        while not self.ended.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                if self.client is None and time.time() - self.alone_since > ALONE:
                    self._kill()
                continue
            except OSError:
                break
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()
        srv.close()
        return 0

    def _kill(self) -> None:
        try:
            self.child.kill()
        except OSError:
            pass

    def _pump_out(self) -> None:
        for line in iter(self.child.stdout.readline, b""):
            with self.lock:
                self.out.write(line)
                self.out.flush()
                self._send(line)
        code = self.child.wait()
        _write(self.folder / "exit.json", {"code": code, "at": time.time()})
        with self.lock:
            self.out.close()
            c, self.client = self.client, None
            if c is not None:
                try:
                    c.shutdown(socket.SHUT_WR)  # AFH reads to the end, then sees the line close
                except OSError:
                    pass
        self.ended.set()

    def _pump_err(self) -> None:
        for chunk in iter(lambda: self.child.stderr.read(4096), b""):
            self.err = (self.err + chunk)[-4000:]
            try:
                (self.folder / "err.txt").write_bytes(self.err)
            except OSError:
                pass

    def _send(self, data: bytes) -> None:
        c = self.client
        if c is None:
            return
        try:
            c.sendall(data)
        except OSError:
            self._drop(c)

    def _drop(self, c: socket.socket) -> None:
        if self.client is c:
            self.client = None
            self.alone_since = time.time()
        try:
            c.close()
        except OSError:
            pass

    def _serve(self, conn: socket.socket) -> None:
        f = conn.makefile("rb")
        try:
            hello = json.loads(f.readline() or b"{}")
        except ValueError:
            hello = {}
        if not secrets.compare_digest(str(hello.get("token") or ""), self.token):
            conn.close()
            return
        with self.lock:
            old, self.client = self.client, None
            if old is not None:
                self._drop(old)  # one AFH at a time: the newest one
            start = max(0, int(hello.get("from") or 0))
            try:
                with open(self.folder / "out.jsonl", "rb") as r:
                    r.seek(start)
                    while chunk := r.read(1 << 20):
                        conn.sendall(chunk)
            except OSError:
                conn.close()
                return
            if self.ended.is_set() or self.out.closed:
                try:
                    conn.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                return
            self.client = conn
        for line in iter(f.readline, b""):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                obj = None
            what = obj.get("afh") if isinstance(obj, dict) else None
            try:
                if what == "close":
                    self.child.stdin.close()
                elif what == "kill":
                    self._kill()
                elif what is None:
                    self.inp.write(line if line.endswith(b"\n") else line + b"\n")
                    self.inp.flush()
                    self.child.stdin.write(line if line.endswith(b"\n") else line + b"\n")
                    self.child.stdin.flush()
            except (OSError, ValueError):
                pass  # its input is closed: it is finishing
        with self.lock:
            self._drop(conn)


def main(argv: list[str]) -> int:
    if not argv:
        return 2
    if argv[0] == "--own":  # the first start: start the real keeper on a line of its own, then end at once
        return own_line([*_self_command(), *argv[1:]], dict(os.environ)) or 0
    folder = Path(argv[0])
    try:
        return Keeper(folder).run()
    except Exception as exc:  # noqa: BLE001 - said where AFH looks
        try:
            _write(folder / "exit.json", {"code": -1, "error": f"{type(exc).__name__}: {exc}", "at": time.time()})
        except OSError:
            pass
        return 1


def _self_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--claude-keeper"]
    return [sys.executable, "-I", os.path.abspath(__file__)]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
