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
