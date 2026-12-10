"""Secrets live in the vault for every thread; the project memory keeps only their reference."""

import pytest

from afh import store
from afh.engine import permissions as perm
from afh.engine import vault


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "AFH_DIR", tmp_path / "home")
    vault._THREADS.clear()
    vault._FORGET.clear()
    return tmp_path


GH = "ghp_" + "a1B2c3D4e5" * 4


def test_found_is_careful():
    assert vault.found(f"Deploy token: {GH}") == [(GH, "github")]
    assert vault.found("The password is stored in the .env file") == []
    assert vault.found("password: hunter22") == [("hunter22", "password")]
    assert vault.found("db at postgres://app:s3cretPW@db.local:5432/x") == [("s3cretPW", "password")]
    assert vault.found("token = {{vault:demo-github}}") == []
    assert vault.found("Run tests with pnpm test; the api key is read from process.env.KEY") == []


def test_keep_moves_the_value_and_finds_it_again(home):
    project = str(home / "shop")
    text, names = vault.keep(f"Deploy with token {GH} on the server", project)
    assert names == ["shop-github"] and GH not in text and "{{vault:shop-github}}" in text
    again, names2 = vault.keep(f"same token {GH}", project)
    assert names2 == names and len(vault.items()) == 1
    assert vault._values({"shop-github"})["shop-github"][0] == GH
    assert vault.items()[0]["project"] == "shop" and vault.items()[0]["by"] == "afh"


def test_a_thread_uses_its_projects_items_freely_and_asks_for_others(home):
    project, other = str(home / "shop"), str(home / "blog")
    vault.keep(f"token {GH}", project)
    vault.change({"action": "save", "label": "My bank", "value": "pw-123456", "ask": False})
    assert vault.asks({"shop-github"}, "", project, "ses_1") == []
    assert [i["name"] for i in vault.asks({"shop-github"}, "", other, "ses_2")] == ["shop-github"]
    asked = vault.asks({"my-bank"}, "", project, "ses_1")
    assert [i["name"] for i in asked] == ["my-bank"] and asked[0]["thread"] == "ses_1"
    vault.allowed_elsewhere(asked[0])
    assert vault.asks({"my-bank"}, "", project, "ses_1") == []
    assert [i["name"] for i in vault.asks({"my-bank"}, "", project, "ses_9")] == ["my-bank"]
    assert vault.asks({"my-bank"}) == []  # Rafiq: the vault is its own


def test_project_lines_name_items_never_values(home):
    project = str(home / "shop")
    assert vault.project_lines(project) == ""
    vault.keep(f"token {GH}", project)
    lines = vault.project_lines(project)
    assert "{{vault:shop-github}}" in lines and GH not in lines


def test_a_command_with_a_vault_item_is_still_read_as_a_command():
    rules = [*perm.rules_for_mode("ask"), {"action": "shell", "resource": "gh pr view", "effect": "allow", "match": "start"}]
    assert perm.decide(rules, "shell", ["gh pr view {{vault:shop-github}}"]) == "allow"
