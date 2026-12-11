"""Put the user's agent on a server with one button: AFH over SSH, as a locked-down always-on service.

The user gives a server as ``user@host`` (root or a user with passwordless sudo) and nothing else. AFH tries
this computer's SSH key; when the server does not know it yet and takes a password, the user types that
password once and AFH puts the key there itself (``let_in``), so every later run needs nothing. One run then:

1. checks the connection and the system;
2. downloads this version of AFH there from GitHub (the source, with its own Python venv), installs a
   browser of its own (Google Chrome, on x86-64 Debian/Ubuntu), and runs it as the system user
   ``afh-agent`` that can write nowhere but its own folder (systemd service ``afh-agent``, nothing listening
   on the network: it reaches the account through one outgoing socket to the relay);
3. when this computer is on an AFH account, adds it there too: the server asks for a link code and THIS
   computer approves it with its own account token (no browser round trip). With no account it is reached
   by its own line instead (line.py: an SSH tunnel and a key of that AFH's own, made for this computer);
4. gives it the model sign-ins the user ticked (the provider share codes of engine/share.py, sent over the
   SSH connection's input, never on a command line or to the relay);
5. makes it the place the agent lives (peers.home()).

Run again on the same server, it updates AFH there and keeps the agent's conversation, memory and sign-ins.
The SSH key never leaves this computer. A password, when one is needed, goes to the server over SSH once,
to add the key: it is never written to disk, to the job the page follows, or to a log.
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
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import __version__, cloud, store

if TYPE_CHECKING:
    from .core import Engine

log = logging.getLogger("afh.agent_install")

REPO = "https://github.com/Lucifer-xD/agent-flow-harness"
HOST_RE = re.compile(r"^(?:[A-Za-z0-9._-]{1,64}@)?[A-Za-z0-9][A-Za-z0-9.:-]{0,252}$")
JOB: dict[str, Any] = {"running": False}
_KEY: dict[str, str] = {}
_lock = threading.Lock()


def _ssh_exe() -> str:
    found = shutil.which("ssh")
    if found:
        return found
    if sys.platform == "win32":
        p = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "OpenSSH" / "ssh.exe"
        if p.is_file():
            return str(p)
    return ""


def _key() -> dict | None:
    d = Path.home() / ".ssh"
    for name in ("id_ed25519", "id_ecdsa", "id_rsa"):
        pub = d / f"{name}.pub"
        if (d / name).is_file() and pub.is_file():
            try:
                return {"path": str(d / name), "public": pub.read_text(encoding="utf-8").strip()}
            except OSError:
                continue
    return None


def _servers() -> list[dict]:
    from . import peers

    try:
        data = json.loads(peers._agent_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get("servers") if isinstance(data, dict) else None
    return [r for r in rows if isinstance(r, dict) and r.get("host")] if isinstance(rows, list) else []


def _remember(row: dict) -> None:
    from . import peers

    f = peers._agent_file()
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    rows = [r for r in data.get("servers") or [] if isinstance(r, dict) and r.get("host") != row["host"]]
    data["servers"] = [*rows, row][-10:]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def forget(host: str) -> dict:
    from . import peers

    f = peers._agent_file()
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        data["servers"] = [r for r in data.get("servers") or [] if r.get("host") != host]
        f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, ValueError, AttributeError):
        pass
    return state()


def _providers() -> list[dict]:
    """The model providers on this computer that have a key or a sign-in to give the agent (no key comes back)."""
    from . import config as provcfg

    out = []
    for pid, p in (provcfg.load().get("providers") or {}).items():
        if not isinstance(p, dict):
            continue
        has = bool(p.get("api_key") or p.get("auth") or any((a.get("api_key") or a.get("auth")) for a in p.get("accounts") or []))
        if has:
            out.append({"id": pid, "name": p.get("name") or pid})
    return out


def state() -> dict:
    dm = (store.load_settings().get("defaultModel") or {})
    return {"ssh": bool(_ssh_exe()), "key": _key(), "servers": _servers(), "providers": _providers(), "defaultProvider": dm.get("providerID") or "",
            "signedIn": bool((cloud.load().get("computer") or {}).get("token")), "version": __version__,
            "job": {k: v for k, v in JOB.items() if k != "secret"}}


def make_key() -> dict:
    """An SSH key for this computer (ed25519, in the usual place) when it has none."""
    if _key():
        return state()
    exe = shutil.which("ssh-keygen") or (str(Path(_ssh_exe()).with_name("ssh-keygen.exe")) if _ssh_exe() else "")
    if not exe:
        raise ValueError("No ssh-keygen on this computer. On Windows: Settings → System → Optional features → OpenSSH Client.")
    d = Path.home() / ".ssh"
    d.mkdir(parents=True, exist_ok=True)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    r = subprocess.run([exe, "-q", "-t", "ed25519", "-N", "", "-C", "afh-agent", "-f", str(d / "id_ed25519")], capture_output=True, text=True,
                       timeout=30, stdin=subprocess.DEVNULL, creationflags=flags)
    if r.returncode != 0:
        raise ValueError("Couldn't make a key: " + (r.stderr or r.stdout).strip()[:300])
    return state()


def _target(host: str) -> str:
    host = host.strip()
    if not HOST_RE.match(host) or host.startswith("-"):
        raise ValueError("Write the server as user@address, e.g. root@203.0.113.7")
    return host if "@" in host else "root@" + host


def _run_ssh(host: str, port: int, command: str, stdin: str = "", on_line=None, timeout: float = 1800) -> tuple[int, str]:
    """One SSH command with this computer's key only (never a password prompt), its output line by line."""
    exe = _ssh_exe()
    if not exe:
        raise ValueError("No SSH client on this computer. On Windows: Settings → System → Optional features → OpenSSH Client.")
    args = [exe, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=20",
            "-p", str(int(port or 22)), _target(host), command]
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=flags)
    out: list[str] = []

    def feed() -> None:
        try:
            proc.stdin.write(stdin.replace("\r", "").encode("utf-8"))
            proc.stdin.close()
        except OSError:
            pass

    threading.Thread(target=feed, daemon=True).start()
    end = time.time() + timeout
    for raw in proc.stdout:
        line = raw.decode("utf-8", "replace").rstrip()
        out.append(line)
        if on_line:
            on_line(line)
        if time.time() > end:
            proc.kill()
            break
    code = proc.wait()
    return code, "\n".join(out)


def _ways(text: str) -> set[str]:
    """How the server lets people in, from its refusal: "Permission denied (publickey,password)"."""
    found = re.findall(r"Permission denied \(([^)]*)\)", text)
    return {w.strip() for w in found[-1].split(",")} if found else set()


def _why(text: str) -> str:
    low = text.lower()
    if "permission denied" in low:
        return "The server didn't take this computer's key."
    if "could not resolve" in low or "name or service not known" in low:
        return "That address doesn't resolve. Check the server's address."
    if "timed out" in low or "no route" in low or "connection refused" in low:
        return "Couldn't reach the server on that port. Is it on, and is SSH open?"
    if "host key verification failed" in low or "remote host identification has changed" in low:
        return "The server's identity changed since this computer last saw it (a reinstalled server?). Remove its old line from ~/.ssh/known_hosts and try again."
    return text.strip().splitlines()[-1][:300] if text.strip() else "SSH failed"


CHECK = ('echo AFH-OK; id -u; (sudo -n true 2>/dev/null && echo SUDO-YES || echo SUDO-NO); . /etc/os-release 2>/dev/null; echo "OS=$PRETTY_NAME"; '
         'echo "ARCH=$(uname -m)"; echo "MEM=$(awk \'/MemTotal/{print int($2/1024)}\' /proc/meminfo)"; '
         'echo "PY=$(python3 -c \'import sys; print(\"%d.%d\" % sys.version_info[:2])\' 2>/dev/null)"; '
         'echo "AGENT=$(systemctl is-active afh-agent 2>/dev/null)"')


LET_IN = ('umask 077; mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys && IFS= read -r KEY && '
          '(grep -qxF "$KEY" ~/.ssh/authorized_keys || printf "%s\\n" "$KEY" >> ~/.ssh/authorized_keys) && '
          'chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys && '
          '(command -v restorecon >/dev/null 2>&1 && restorecon -R ~/.ssh >/dev/null 2>&1; echo AFH-KEY-OK)')


def _known_hosts() -> str | None:
    f = Path.home() / ".ssh" / "known_hosts"
    return str(f) if f.is_file() else None


async def let_in(host: str, port: int, password: str) -> None:
    """Sign in with the password the user typed, once, and add this computer's key so it is never needed again.
    The server must be the one the key attempt just met (its identity is in known_hosts by then)."""
    try:
        import asyncssh
    except ImportError:
        raise ValueError("This AFH can't sign in with a password. Add this computer's key to the server instead (shown below).") from None
    if not _key():
        make_key()
    key = _key()
    if not key:
        raise ValueError("Couldn't make an SSH key on this computer")
    user, _, addr = _target(host).partition("@")
    try:
        async with asyncssh.connect(addr, port=int(port or 22), username=user, password=password, client_keys=None, agent_path=None, config=None,
                                    known_hosts=_known_hosts(), preferred_auth=("password", "keyboard-interactive"),
                                    connect_timeout=20, login_timeout=40) as conn:
            done = await conn.run(f"sh -c '{LET_IN}'", input=key["public"] + "\n", check=False, timeout=40)  # whatever the login shell is
    except asyncssh.PermissionDenied:
        more = " Some servers never let root in with a password: use the user your host gave you instead (ubuntu, debian…)." if user == "root" else ""
        raise ValueError("The server didn't take that password." + more) from None
    except asyncssh.HostKeyNotVerifiable:
        raise ValueError("Couldn't confirm it is the same server as a moment ago, so the password was not sent. Try again.") from None
    except (OSError, asyncssh.Error, asyncio.TimeoutError) as exc:
        raise ValueError(_why(str(exc)) if str(exc) else "Couldn't reach the server with that password") from None
    if "AFH-KEY-OK" not in str(done.stdout or ""):
        raise ValueError("Signed in, but couldn't add this computer's key there: " + (str(done.stderr or done.stdout or "").strip()[-200:] or "no reason given"))


async def check(host: str, port: int = 22) -> dict:
    """Can this computer get in and install? `need` says what is missing: "password" (the server takes one and does
    not know this computer's key yet) or "key" (it takes keys only)."""
    if not _key():  # nothing for the user to do about keys: this computer gets one when it has none
        try:
            make_key()
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    code, out = await asyncio.to_thread(_run_ssh, host, port, CHECK, "", None, 40)
    if code != 0 or "AFH-OK" not in out:
        if "permission denied" in out.lower():
            if _ways(out) & {"password", "keyboard-interactive"}:
                return {"ok": False, "need": "password", "user": _target(host).partition("@")[0]}
            return {"ok": False, "need": "key", "error": "This server takes SSH keys only, no password. Add this computer's key to it once, then try again."}
        return {"ok": False, "error": _why(out)}
    lines = out.splitlines()
    i = lines.index("AFH-OK")
    uid = lines[i + 1].strip() if len(lines) > i + 1 else ""
    kv = dict(line.split("=", 1) for line in lines if "=" in line and line.split("=", 1)[0] in ("OS", "ARCH", "MEM", "PY", "AGENT"))
    root, sudo = uid == "0", "SUDO-YES" in out
    res = {"ok": root or sudo, "root": root, "sudo": sudo, "os": kv.get("OS", ""), "arch": kv.get("ARCH", ""), "memory": int(kv.get("MEM") or 0),
           "python": kv.get("PY", ""), "installed": kv.get("AGENT", "") in ("active", "activating", "failed", "inactive")}
    if not res["ok"]:
        res["error"] = "That user can't install software: sign in as root, or give the user passwordless sudo."
    return res


def _script(name: str) -> str:
    """The server's side, shared with the phone app (app/assets/rafiq/, kept the same by a test)."""
    return (Path(__file__).parent / "data" / name).read_text(encoding="utf-8")


SCRIPT = _script("rafiq-install.sh")  # installs or updates Rafiq; ends with @@JSON (sign-ins given, link code, this device's line key)
PAIR = _script("rafiq-pair.sh")  # a line key to the Rafiq already there, for one more device


def _set(**fields: Any) -> None:
    with _lock:
        JOB.update(fields)


def _say(line: str) -> None:
    with _lock:
        if line.startswith("@@STEP "):
            JOB["steps"] = [*JOB.get("steps", []), {"text": line[7:], "at": int(time.time() * 1000)}]
        elif line.startswith("@@NOTE "):
            JOB["notes"] = [*JOB.get("notes", []), line[7:]]
        elif line.startswith("@@FAIL "):
            JOB["error"] = line[7:]
        elif line.startswith("@@JSON "):
            try:
                got = json.loads(line[7:])
            except ValueError:
                return
            _KEY["key"] = str(got.pop("key", "") or "")  # a line key never reaches JOB, which the page reads
            JOB["result"] = got
        elif line.strip():
            JOB["log"] = [*JOB.get("log", []), line[:400]][-40:]


def start(engine: "Engine", body: dict) -> dict:
    """Begin installing (or updating) the agent on a server, or (``connect``) only connecting to the Rafiq already
    there; the page follows JOB through state()."""
    if JOB.get("running"):
        raise ValueError("An install is already running")
    host = _target(str(body.get("host") or ""))
    port = int(body.get("port") or 22)
    name = " ".join(str(body.get("name") or "Server agent").split())[:60] or "Server agent"
    pids = [str(p) for p in body.get("providers") or [] if isinstance(p, str)]
    password = str(body.get("password") or "")  # only ever handed to let_in: not kept in JOB, never logged
    only = bool(body.get("connect"))
    JOB.clear()
    _KEY.clear()
    JOB.update(running=True, host=host, port=port, name=name, started=int(time.time() * 1000), steps=[{"text": "Checking the server", "at": int(time.time() * 1000)}],
               notes=[], log=[], error="", done=False, connect=only)
    asyncio.create_task(_connect(engine, host, port, name, password) if only else _install(engine, host, port, name, pids, password))
    return state()


def _device() -> str:
    import platform

    return base64.b64encode((platform.node() or "a computer")[:60].encode("utf-8")).decode("ascii")


async def _let_me_in(host: str, port: int, password: str) -> dict:
    """check(), and when the server wants the password once: in with it, this computer's key added, check again."""
    c = await check(host, port)
    if c.get("need") == "password":
        if not password:
            raise ValueError("The server asks for a password")
        _say("@@STEP Signing in with your password, once")
        await let_in(host, port, password)
        _say("@@STEP Letting this computer in from now on")
        c = await check(host, port)
        if c.get("need"):
            raise ValueError("The server took the password, but it doesn't let keys in, so AFH can't stay connected to it. "
                             "Turn on PubkeyAuthentication in its SSH settings, then try again.")
    if not c.get("ok"):
        raise ValueError(c.get("error") or "Can't use that server")
    return c


async def _connect(engine: "Engine", host: str, port: int, name: str, password: str = "") -> None:
    """A Rafiq already on that server (put there from the phone, say): this computer gets a line of its own to it."""
    from . import line, peers

    try:
        await _let_me_in(host, port, password)
        password = ""
        _say("@@STEP Asking Rafiq there for a key of this computer's own")
        code, out = await asyncio.to_thread(_run_ssh, host, port, "bash -s", PAIR.replace("__DEVICE__", _device()), _say, 180)
        result = JOB.get("result") or {}
        key = _KEY.pop("key", "")
        if code != 0 or not key:
            raise ValueError(JOB.get("error") or _why(out))
        row = line.add(host, port, key, name, str(result.get("version") or ""))
        _say("@@STEP Opening the line")
        st = await line.status(row)
        if not st.get("online"):
            raise ValueError(st.get("error") or "The line didn't open")
        peers.set_agent(row["id"], picked=True)
        _set(done=True, cid=row["id"])
        engine.publish({"type": "agent.installed", "data": {"computer": row["id"], "name": name}})
    except Exception as exc:
        log.warning("connecting to the agent on %s failed: %s", host, exc)
        _set(error=str(exc) or type(exc).__name__)
    finally:
        _set(running=False, ended=int(time.time() * 1000))


def _codes(pids: list[str]) -> str:
    from . import share

    dm = store.load_settings().get("defaultModel") or {}
    lines = []
    for i, pid in enumerate(pids):
        try:
            code = share.export(pid, include_secrets=True, default_model=dm)["code"]
        except Exception as exc:  # a provider removed meanwhile
            log.info("share %s: %s", pid, exc)
            continue
        lines.append(json.dumps({"id": pid, "code": code, "makeDefault": pid == dm.get("providerID") or (i == 0 and dm.get("providerID") not in pids)}))
    return "\n".join(lines)


async def _install(engine: "Engine", host: str, port: int, name: str, pids: list[str], password: str = "") -> None:
    from . import peers

    try:
        c = await _let_me_in(host, port, password)
        password = ""
        _set(system={k: c.get(k) for k in ("os", "arch", "memory", "python")})
        signed = bool((cloud.load().get("computer") or {}).get("token"))
        tarball = f"{REPO}/archive/refs/tags/v{__version__}.tar.gz"
        script = (SCRIPT.replace("__NAME__", base64.b64encode(name.encode("utf-8")).decode("ascii")).replace("__VERSION__", __version__)
                  .replace("__TARBALL__", tarball).replace("__FALLBACK__", f"{REPO}/archive/refs/heads/main.tar.gz").replace("__CODES__", _codes(pids))
                  .replace("__LINK__", "1" if signed else "0").replace("__DEVICE__", _device()))
        code, out = await asyncio.to_thread(_run_ssh, host, port, "bash -s", script, _say, 1800)
        result = JOB.get("result") or {}
        key = _KEY.pop("key", "")  # this computer's line key: kept with the line, never shown on the page
        if code != 0:
            raise ValueError(JOB.get("error") or _why(out))
        from . import line

        row = line.add(host, port, key, name, __version__) if key else None
        cid = result.get("computerId") or ""
        if not signed and not result.get("signedIn"):
            if not row:
                raise ValueError("AFH started there but didn't give this computer a key; try again in a minute.")
            _say("@@STEP Opening its line")
            st = await line.status(row)
            if not st.get("online"):
                raise ValueError(st.get("error") or "It's installed but the line to it didn't open. Look again in a minute.")
            peers.set_agent(row["id"], picked=True)
            _remember({"host": host, "port": port, "cid": row["id"], "name": name, "installed": int(time.time() * 1000), "version": __version__,
                       "system": JOB.get("system")})
            failed = [p["id"] for p in result.get("providers") or [] if not p.get("ok")]
            if failed:
                _say("@@NOTE Couldn't give it: " + ", ".join(str(f) for f in failed))
            if not result.get("models") and not pids:
                _say("@@NOTE It has no model yet: install again with a sign-in ticked.")
            _set(done=True, cid=row["id"], models=result.get("models") or 0)
            engine.publish({"type": "agent.installed", "data": {"computer": row["id"], "name": name}})
            return
        if not result.get("signedIn"):
            if not result.get("link"):
                raise ValueError("AFH started there but didn't give a link code; try again in a minute.")
            _say("@@STEP Adding it to your AFH account")
            r = await peers.call("POST", f"/relay/api/link/{result['link']}/approve", {})
            cid = (r.get("computer") or {}).get("id") or ""
        _say("@@STEP Waiting for it to come online")
        for _ in range(40):
            try:
                rows = await peers.computers(details=False)
            except peers.PeerError:
                rows = []
            hit = next((r for r in rows if r["id"] == cid or (not cid and r["name"] == name)), None)
            if hit and hit.get("online"):
                cid = hit["id"]
                break
            await asyncio.sleep(3)
        else:
            raise ValueError("It's installed but hasn't come online yet. Look again in a minute; if it stays offline, run the install again.")
        peers.set_agent(cid, picked=True)
        _remember({"host": host, "port": port, "cid": cid, "name": name, "installed": int(time.time() * 1000), "version": __version__,
                   "system": JOB.get("system")})
        failed = [p["id"] for p in result.get("providers") or [] if not p.get("ok")]
        if failed:
            _say("@@NOTE Couldn't give it: " + ", ".join(str(f) for f in failed))
        if not result.get("models") and not pids:
            _say("@@NOTE It has no model yet: install again with a sign-in ticked.")
        _set(done=True, cid=cid, models=result.get("models") or 0)
        engine.publish({"type": "agent.installed", "data": {"computer": cid, "name": name}})
    except Exception as exc:
        log.warning("agent install on %s failed: %s", host, exc)
        _set(error=str(exc) or type(exc).__name__)
    finally:
        _set(running=False, ended=int(time.time() * 1000))
