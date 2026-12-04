"""Putting the agent on a server with one button (afh/engine/agent_install.py): what can be checked without a server."""

from __future__ import annotations

import pytest

from afh.engine import agent_install as ai


def test_only_a_plain_ssh_target_is_taken():
    assert ai._target("203.0.113.7") == "root@203.0.113.7"
    assert ai._target(" afh@server.example.com ") == "afh@server.example.com"
    for bad in ("-oProxyCommand=calc", "root@-x", "a b@host", "root@host;rm -rf /", "user@host$(id)", ""):
        with pytest.raises(ValueError):
            ai._target(bad)


def test_the_script_gets_its_values_and_no_secret_is_on_a_command_line(monkeypatch):
    seen = {}

    def fake_ssh(host, port, command, stdin="", on_line=None, timeout=0):
        seen.update(host=host, command=command, stdin=stdin)
        for line in ("@@STEP Getting what it needs", "@@NOTE Google Chrome installed.", 'noise', '@@JSON {"signedIn": true, "computerId": "c_x", "models": 3, "providers": []}'):
            on_line(line)
        return 0, ""

    monkeypatch.setattr(ai, "_run_ssh", fake_ssh)
    monkeypatch.setattr(ai, "_codes", lambda pids: '{"id": "chatgpt", "code": "AFH-PROVIDER-1:secret", "makeDefault": true}')
    ai.JOB.clear()
    import asyncio

    code, _ = asyncio.run(asyncio.to_thread(ai._run_ssh, "root@h", 22, "bash -s",
                                             ai.SCRIPT.replace("__CODES__", ai._codes(["chatgpt"])).replace("__NAME__", "U2VydmVy"), ai._say, 5))
    assert code == 0 and seen["command"] == "bash -s"  # the script and the sign-in code travel on the connection's input
    assert "AFH-PROVIDER-1:secret" in seen["stdin"] and "AFH-PROVIDER-1:secret" not in seen["command"]
    assert [s["text"] for s in ai.JOB["steps"]] == ["Getting what it needs"] and ai.JOB["notes"] == ["Google Chrome installed."]
    assert ai.JOB["result"]["computerId"] == "c_x" and ai.JOB["log"] == ["noise"]


def test_the_script_is_a_whole_bash_script():
    s = ai.SCRIPT
    assert s.count("<<'UNIT'") == 1 and "\nUNIT\n" in s and "\nDATA\n" in s and "\nPY\n" in s
    assert "Environment=AFH_BROWSER_NO_SANDBOX=1" in s and "ReadWritePaths=/var/lib/afh-agent" in s and "NoNewPrivileges=true" in s
    for mark in ("__NAME__", "__VERSION__", "__TARBALL__", "__FALLBACK__", "__CODES__"):
        assert mark in s


def test_state_lists_providers_without_their_keys(tmp_path, monkeypatch):
    from afh.engine import config as provcfg

    monkeypatch.setattr(provcfg, "load", lambda: {"providers": {"x": {"name": "X", "api_key": "sk-secret"}, "y": {"name": "Y"}}})
    out = ai._providers()
    assert out == [{"id": "x", "name": "X"}] and "sk-secret" not in repr(ai.state())


# ---- a server that asks for a password: AFH signs in once and adds this computer's key itself ------------


def _bash() -> str:
    import os
    import shutil

    for p in (r"C:\Program Files\Git\bin\bash.exe", "/bin/bash", "/usr/bin/bash"):
        if os.path.isfile(p):
            return p
    return shutil.which("bash") or ""


class _PasswordServer:
    """A real SSH server on this computer (asyncssh) that takes one password and runs commands in a scratch home."""

    def __init__(self, home, password="open-sesame"):
        self.home, self.password, self.tried = home, password, []

    async def start(self):
        import asyncssh

        outer = self

        class Auth(asyncssh.SSHServer):
            def begin_auth(self, username):
                return True

            def password_auth_supported(self):
                return True

            def validate_password(self, username, password):
                outer.tried.append((username, password))
                return password == outer.password

        async def run(process):
            import os
            import subprocess

            data = await process.stdin.read()
            done = await asyncio.to_thread(subprocess.run, [_bash(), "-c", process.command or "true"], input=data.encode(), capture_output=True,
                                           env={**os.environ, "HOME": str(self.home)})  # bytes: the key's line end stays as it was sent
            process.stdout.write(done.stdout.decode("utf-8", "replace"))
            process.stderr.write(done.stderr.decode("utf-8", "replace"))
            process.exit(done.returncode)

        self.key = asyncssh.generate_private_key("ssh-ed25519")
        self.server = await asyncssh.create_server(Auth, "127.0.0.1", 0, server_host_keys=[self.key], process_factory=run)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    def known_hosts_line(self) -> str:
        return f"[127.0.0.1]:{self.port} {self.key.export_public_key().decode().strip()}\n"


import asyncio  # noqa: E402


@pytest.mark.skipif(not _bash(), reason="needs bash to stand in for the server's shell")
def test_a_password_is_used_once_to_add_this_computers_key(tmp_path, monkeypatch):
    pytest.importorskip("asyncssh")
    home = tmp_path / "server-home"
    home.mkdir()
    public = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAItestkeytestkeytestkeytestkeytestkeytestk afh-agent"
    monkeypatch.setattr(ai, "_key", lambda: {"path": str(tmp_path / "id"), "public": public})
    known = tmp_path / "known_hosts"

    async def go():
        srv = await _PasswordServer(home).start()
        try:
            monkeypatch.setattr(ai, "_known_hosts", lambda: str(known))
            known.write_text("", encoding="utf-8")
            with pytest.raises(ValueError, match="same server"):  # a server this computer has not met: the password is not sent
                await ai.let_in("root@127.0.0.1", srv.port, "open-sesame")
            assert srv.tried == []
            known.write_text(srv.known_hosts_line(), encoding="utf-8")
            with pytest.raises(ValueError, match="didn't take that password.*never let root in"):
                await ai.let_in("root@127.0.0.1", srv.port, "wrong")
            await ai.let_in("root@127.0.0.1", srv.port, "open-sesame")
            await ai.let_in("root@127.0.0.1", srv.port, "open-sesame")  # again: the key is not added twice
        finally:
            srv.server.close()
        return srv

    srv = asyncio.run(go())
    assert (home / ".ssh" / "authorized_keys").read_text(encoding="utf-8").splitlines() == [public]
    assert ("root", "open-sesame") in srv.tried


def test_check_says_what_the_server_wants(monkeypatch):
    def refuse(ways):
        return lambda host, port, command, stdin="", on_line=None, timeout=0: (255, f"root@h: Permission denied ({ways}).")

    monkeypatch.setattr(ai, "_run_ssh", refuse("publickey,password"))
    assert asyncio.run(ai.check("root@h")) == {"ok": False, "need": "password", "user": "root"}
    monkeypatch.setattr(ai, "_run_ssh", refuse("publickey,keyboard-interactive"))
    assert asyncio.run(ai.check("ubuntu@h"))["need"] == "password"
    monkeypatch.setattr(ai, "_run_ssh", refuse("publickey"))
    out = asyncio.run(ai.check("root@h"))
    assert out["need"] == "key" and "keys only" in out["error"]
    monkeypatch.setattr(ai, "_run_ssh", lambda *a, **k: (255, "ssh: connect to host h port 22: Connection timed out"))
    assert "Couldn't reach" in asyncio.run(ai.check("root@h"))["error"]


def test_an_install_signs_in_with_the_password_then_goes_on_with_the_key(monkeypatch):
    """The password reaches let_in and nothing else: not the job the page reads, not a command line."""
    calls = []

    async def fake_check(host, port=22):
        calls.append("check")
        return {"ok": False, "need": "password", "user": "root"} if calls.count("check") == 1 else {"ok": False, "error": "stop here"}

    async def fake_let_in(host, port, password):
        calls.append(("let_in", password))

    monkeypatch.setattr(ai, "check", fake_check)
    monkeypatch.setattr(ai, "let_in", fake_let_in)

    async def go():
        ai.JOB.clear()
        ai.JOB.update(running=True, steps=[], notes=[], log=[], error="")
        await ai._install(None, "root@h", 22, "Server agent", [], "s3cret-pw")

    asyncio.run(go())
    assert calls == ["check", ("let_in", "s3cret-pw"), "check"]
    assert [s["text"] for s in ai.JOB["steps"]] == ["Signing in with your password, once", "Letting this computer in from now on"]
    assert ai.JOB["error"] == "stop here" and "s3cret-pw" not in repr(ai.JOB) and "s3cret-pw" not in repr(ai.state())

    calls.clear()

    async def no_password():
        ai.JOB.clear()
        ai.JOB.update(running=True, steps=[], notes=[], log=[], error="")
        await ai._install(None, "root@h", 22, "Server agent", [], "")

    asyncio.run(no_password())
    assert calls == ["check"] and ai.JOB["error"] == "The server asks for a password"
