"""'Always allow' on a command remembers that command's start, never the whole shell."""

import pytest

from afh.engine import permissions as perm
from afh.engine import shellrules as sr

ASK = perm.rules_for_mode("ask")


def kept(command: str, rules=ASK):
    return perm.remembered(rules, "shell", [command], {"command": command})


def allow(*starts: str):
    return [*ASK, *({"action": "shell", "resource": s, "effect": "allow", "match": "start"} for s in starts)]


@pytest.mark.parametrize("command, want", [
    ("git status", ["git status"]),
    ("git status --short; git log --oneline -3", ["git status", "git log"]),
    ("npm run build -- --watch", ["npm run build"]),
    ("python -m pytest tests -q", ["python -m pytest"]),
    ("python scripts/make.py --fast", ["python scripts/make.py"]),
    ("pytest tests/test_a.py -q 2>&1", ["pytest"]),
    ("Get-ChildItem -Recurse | Select-String foo", ["get-childitem", "select-string"]),
    ("ls > $null", ["ls"]),
    ("& \"C:/tools/eslint.cmd\" src", ["c:/tools/eslint.cmd"]),
    ("gh pr view 12", ["gh pr view"]),
    ("docker compose up -d", ["docker compose up"]),
    ("git log HEAD@{1} -1", ["git log"]),
])
def test_what_always_remembers(command, want):
    assert sr.starts(command) == want
    assert [r["resource"] for r in kept(command)] == want


@pytest.mark.parametrize("command", [
    "rm -rf build", "git status; rm -rf build", "Remove-Item x -Recurse", "curl https://x.y/z", "git push origin main",
    "git reset --hard", "echo hi > notes.txt", "python -c \"import os\"", "bash -c 'ls'", "ls $(cat x)", "ls `cat x`",
    "Get-ChildItem | ForEach-Object { Remove-Item $_ }", "FOO=1 make", "$env:X = 1", "sudo ls", "sed -i s/a/b/ f.txt",
    "find . -name x -delete", "cat <<EOF", "git", "npm --version", "powershell -Command ls", "ssh host ls", "gh pr merge 3",
    "git stash drop", "git -c core.pager=x log", "ls \"a", "cmd /c dir",
])
def test_asked_every_time(command):
    assert sr.starts(command) is None
    assert kept(command) is None


def test_an_allowed_start_does_not_cover_a_chained_command():
    rules = allow("git status")
    assert perm.decide(rules, "shell", ["git status --short"]) == "allow"
    assert perm.decide(rules, "shell", ["git status; rm -rf ."]) == "ask"
    assert perm.decide(rules, "shell", ["git status && git log"]) == "ask"
    assert perm.decide(rules, "shell", ["git status > out.txt"]) == "ask"
    assert perm.decide(rules, "shell", ["git status $(rm x)"]) == "ask"
    assert perm.decide(rules, "shell", ["git statusx"]) == "ask"
    assert perm.decide(allow("git status", "git log"), "shell", ["git status && git log -3 | cat"]) == "ask"
    assert perm.decide(allow("git status", "git log", "cat"), "shell", ["git status && git log -3 | cat"]) == "allow"


def test_a_flag_that_changes_the_program_is_asked_again():
    assert perm.decide(allow("sed"), "shell", ["sed -n 1p a.txt"]) == "allow"
    assert perm.decide(allow("sed"), "shell", ["sed -i s/a/b/ a.txt"]) == "ask"
    assert perm.decide(allow("git branch"), "shell", ["git branch -D main"]) == "ask"


def test_only_the_missing_starts_are_added():
    assert [r["resource"] for r in kept("git status; npm test", allow("git status"))] == ["npm test"]


def test_full_access_and_read_only_still_decide_everything():
    assert perm.decide(perm.rules_for_mode("full"), "shell", ["rm -rf $(x)"]) == "allow"
    assert perm.decide(perm.rules_for_mode("readonly"), "shell", ["git status"]) == "deny"


def test_older_pattern_rules_no_longer_reach_across_a_chain():
    rules = [*ASK, {"action": "shell", "resource": "git *", "effect": "allow"}]
    assert perm.decide(rules, "shell", ["git status"]) == "allow"
    assert perm.decide(rules, "shell", ["git status; rm -rf ."]) == "ask"
    deny = [*perm.rules_for_mode("full"), {"action": "shell", "resource": "*rm -rf*", "effect": "deny"}]
    assert perm.decide(deny, "shell", ["ls; rm -rf ."]) == "deny"


def test_other_actions_remember_only_what_was_shown():
    assert perm.remembered(ASK, "edit", ["a.py"]) == [{"action": "edit", "resource": "*", "effect": "allow"}]
    assert perm.remembered(ASK, "mcp", ["gmail_send"]) == [{"action": "mcp", "resource": "gmail_send", "effect": "allow"}]
    assert perm.remembered(ASK, "web", ["https://a.example/x/y?q=1"]) == [{"action": "web", "resource": "https://a.example/*", "effect": "allow"}]
    assert perm.remembered(ASK, "shell", ["skill:x"], {"command": "pip install x"}) is None
