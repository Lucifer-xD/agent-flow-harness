"""One set (afh/engine/sync.py + relay/sync.py): the providers, models and model choices of an account are the same on
every device, by themselves. Two computers and a real relay in one process; each computer has its own AFH folder."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from afh import cloud, store as appstore
from afh.engine import config as provcfg, peers, sync
from test_relay import relay  # noqa: F401  (fixture)


class Device:
    """One computer of the account: its own folder, its own token."""

    def __init__(self, root, name, token, cid):
        self.home = root / name
        self.home.mkdir()
        (self.home / "cloud.json").write_text(json.dumps({"enabled": True, "relay": "http://relay", "computer": {"id": cid, "name": name, "token": token}}))

    def use(self, monkeypatch):
        monkeypatch.setattr(appstore, "AFH_DIR", self.home)
        monkeypatch.setattr(appstore, "SETTINGS_PATH", self.home / "settings.json")
        monkeypatch.setattr(appstore, "PERSONALIZATION_PATH", self.home / "personalization.md")
        monkeypatch.setattr(provcfg, "PATH", self.home / "providers.json")
        sync.state.update(status="off", error="", devices=[])


@pytest.fixture
def account(relay, tmp_path, monkeypatch):  # noqa: F811
    web = TestClient(relay.app)
    web.post("/relay/api/signup", json={"email": "a@example.com", "password": "correct horse"})
    session = web.post("/relay/api/signin", json={"email": "a@example.com", "password": "correct horse", "kind": "desktop"}).json()["token"]
    monkeypatch.setattr(sync, "_client", lambda base, token: httpx.AsyncClient(
        transport=httpx.ASGITransport(app=relay.app), base_url="http://relay", headers={"authorization": f"Bearer {token}"}))
    monkeypatch.setattr(sync, "_tell", lambda *a, **k: None)

    def computer(name):
        c = web.post("/relay/api/computers", json={"name": name}, headers={"authorization": f"Bearer {session}"}).json()
        comp = c.get("computer") or c
        return Device(tmp_path, name, comp["token"], comp["id"])

    def go(device):
        device.use(monkeypatch)
        return asyncio.run(sync.sync_once())

    return computer, go, web, session, relay


def providers():
    return provcfg.load()["providers"]


def test_two_computers_become_one_set(account, monkeypatch):
    computer, go, web, session, relay = account  # noqa: F811
    pc, laptop = computer("PC"), computer("Laptop")

    pc.use(monkeypatch)
    provcfg.upsert("openai", {"name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-one",
                              "fetched": [{"id": "gpt-b"}, {"id": "gpt-a"}], "hidden": ["gpt-b"]})
    provcfg.upsert("ollama", {"name": "Ollama", "kind": "openai", "base_url": "http://localhost:11434/v1"})
    appstore.save_settings({"defaultModel": {"providerID": "openai", "id": "gpt-a", "variant": "high"}})
    assert go(pc)["status"] == "synced"

    # the laptop joins with nothing: it waits for the key, the PC leaves it, and everything is there
    assert go(laptop)["status"] == "waiting" and providers() == {}
    assert go(pc)["status"] == "synced"
    got = go(laptop)
    assert got["status"] == "synced" and [d["name"] for d in got["devices"] if d["ready"]] != []
    mine = providers()
    assert set(mine) == {"openai"}  # a provider at an address only the PC reaches stays the PC's
    assert mine["openai"]["api_key"] == "sk-one" and mine["openai"]["hidden"] == ["gpt-b"]
    assert appstore.load_settings()["defaultModel"] == {"providerID": "openai", "id": "gpt-a", "variant": "high"}

    # what the server keeps says nothing: no key, no provider, no model
    with relay.db() as con:
        kept = " ".join(str(v) for row in con.execute("SELECT * FROM sync_doc").fetchall() + con.execute("SELECT * FROM sync_devices").fetchall() for v in tuple(row))
    assert "sk-one" not in kept and "openai" not in kept and "gpt-a" not in kept

    # a change on either side reaches the other: a new provider, one switched off, a hidden model, the model picked
    provcfg.upsert("groq", {"name": "Groq", "kind": "openai", "base_url": "https://api.groq.com/openai/v1", "api_key": "gsk-two"})
    provcfg.upsert("openai", {"enabled": False})
    appstore.save_settings({"defaultModel": {"providerID": "groq", "id": "llama", "variant": ""}})
    go(laptop)
    go(pc)
    there = providers()
    assert there["groq"]["api_key"] == "gsk-two" and there["openai"]["enabled"] is False
    assert appstore.load_settings()["defaultModel"]["providerID"] == "groq"

    # removed on one, gone from the other; and it does not come back by itself
    provcfg.remove("groq")
    go(pc)
    go(laptop)
    assert "groq" not in providers()
    go(pc)
    assert "groq" not in providers()

    # an account added on one and another on the other, at once: the later change stays whole
    pc.use(monkeypatch)
    provcfg.add_account("openai", {"api_key": "sk-pc-second"})
    go(pc)
    go(laptop)
    assert [a.get("api_key") for a in providers()["openai"]["accounts"]] == ["sk-one", "sk-pc-second"]

    # nothing to say: a look changes nothing, and the server's copy keeps its number
    before = go(pc)["rev"]
    assert go(laptop)["rev"] == before and go(pc)["rev"] == before


def test_both_had_it_before_they_met_and_nothing_is_lost(account, monkeypatch):
    computer, go, *_ = account
    pc, laptop = computer("PC"), computer("Laptop")
    pc.use(monkeypatch)
    provcfg.upsert("openai", {"name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-pc"})
    laptop.use(monkeypatch)
    provcfg.upsert("openai", {"name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-laptop"})
    go(pc)
    go(laptop)  # waits
    go(pc)  # hands the key
    go(laptop)
    go(pc)
    for d in (pc, laptop):
        d.use(monkeypatch)
        assert sorted(a["api_key"] for a in providers()["openai"]["accounts"]) == ["sk-laptop", "sk-pc"]


def test_the_plan_sign_in_stays_on_its_machine_and_a_broken_file_removes_nothing(account, monkeypatch):
    computer, go, *_ = account
    pc, laptop = computer("PC"), computer("Laptop")
    pc.use(monkeypatch)
    provcfg.upsert("chatgpt-plan", {"name": "ChatGPT plan", "catalog": "chatgpt-plan", "auth": {"type": "chatgpt-plan", "refresh": "r1"}})
    provcfg.upsert("openai", {"name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-one"})
    go(pc)
    go(laptop)
    go(pc)
    go(laptop)
    assert set(providers()) == {"openai"}
    # the laptop's file is damaged: nothing is synced from it, so the PC keeps everything
    (laptop.home / "providers.json").write_text("{ not json")
    with pytest.raises(sync.Unreadable):
        go(laptop)
    assert sync.view()["providers"] == 0
    go(pc)
    assert set(providers()) == {"chatgpt-plan", "openai"}


def test_the_claude_subscription_reaches_every_device_and_each_keeps_its_own_models(account, monkeypatch):
    """Added once, on the PC: the laptop has it too, with no sign-in in it, and each lists what its own Claude Code offers."""
    computer, go, *_ = account
    pc, laptop = computer("PC"), computer("Laptop")
    pc.use(monkeypatch)
    provcfg.upsert("claude-code", {"name": "Claude subscription", "kind": "claude-code", "catalog": "claude-code", "base_url": "",
                                   "fetch_models": True, "auth": {"type": "claude-code", "via": "claude-code", "plan": "max"},
                                   "fetched": [{"id": "opus"}, {"id": "haiku"}]})
    for d in (pc, laptop, pc, laptop):  # the laptop is let into the set on the PC's next look
        go(d)
    got = providers()["claude-code"]
    assert got["kind"] == "claude-code" and not got.get("fetched")  # the PC's list is the PC's
    provcfg.replace_entry("claude-code", {**got, "fetched": [{"id": "haiku"}]})  # what the laptop's own Claude Code lists
    go(laptop)
    go(pc)
    go(laptop)
    assert [m["id"] for m in providers()["claude-code"]["fetched"]] == ["haiku"]
    pc.use(monkeypatch)
    assert [m["id"] for m in providers()["claude-code"]["fetched"]] == ["opus", "haiku"]


def test_when_no_device_holds_the_key_any_more_the_next_one_starts_the_set_again(account, monkeypatch):
    computer, go, web, session, relay = account  # noqa: F811
    pc, laptop = computer("PC"), computer("Laptop")
    pc.use(monkeypatch)
    provcfg.upsert("openai", {"name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-one"})
    go(pc)
    # the PC signs out for good before the laptop ever got the key
    cid = json.loads((pc.home / "cloud.json").read_text())["computer"]["id"]
    web.delete(f"/relay/api/computers/{cid}", headers={"authorization": f"Bearer {session}"})
    laptop.use(monkeypatch)
    provcfg.upsert("groq", {"name": "Groq", "kind": "openai", "base_url": "https://api.groq.com/openai/v1", "api_key": "gsk-two"})
    assert go(laptop)["status"] == "synced"
    third = computer("Third")
    go(third)
    go(laptop)
    assert go(third)["status"] == "synced" and set(providers()) == {"groq"}


def test_sync_switched_off_for_the_account_leaves_every_device_its_own(account, monkeypatch):
    computer, go, web, session, relay = account  # noqa: F811
    web.put("/relay/api/prefs", json={"sync": False})
    pc = computer("PC")
    pc.use(monkeypatch)
    provcfg.upsert("openai", {"name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-one"})
    assert go(pc)["status"] == "off"
    with relay.db() as con:
        assert con.execute("SELECT COUNT(*) FROM sync_doc").fetchone()[0] == 0


def test_a_provider_lost_without_being_removed_comes_back(account, monkeypatch):
    computer, go, *_ = account
    pc, laptop = computer("PC"), computer("Laptop")
    pc.use(monkeypatch)
    provcfg.upsert("openai", {"name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-one"})
    go(pc)
    go(laptop)
    go(pc)
    go(laptop)
    assert set(providers()) == {"openai"}
    # the laptop's file is gone (a reinstall, a cleaner): nobody removed the provider, so it returns, and the PC keeps it
    (laptop.home / "providers.json").unlink()
    go(laptop)
    assert providers()["openai"]["api_key"] == "sk-one"
    go(pc)
    assert set(providers()) == {"openai"}


def test_the_model_rafiq_thinks_with_is_one_and_a_pick_of_one_machine_stays_there(account, monkeypatch):
    computer, go, *_ = account
    pc, laptop = computer("PC"), computer("Laptop")
    pc.use(monkeypatch)
    provcfg.upsert("openai", {"name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-one"})
    provcfg.upsert("ollama", {"name": "Ollama", "kind": "openai", "base_url": "http://localhost:11434/v1"})
    peers.set_profile(model={"providerID": "openai", "id": "gpt-a", "variant": "high"})
    appstore.save_settings({"defaultModel": {"providerID": "ollama", "id": "llama3", "variant": ""}})
    go(pc)
    go(laptop)
    go(pc)
    go(laptop)
    assert peers.profile()["model"] == {"providerID": "openai", "id": "gpt-a", "variant": "high"}
    assert appstore.load_settings().get("defaultModel") is None  # a model only the PC reaches is not picked for the laptop

    # picked for Rafiq on the laptop: the PC's Rafiq thinks with it too
    peers.set_profile(model={"providerID": "openai", "id": "gpt-b"})
    go(laptop)
    go(pc)
    assert peers.profile()["model"] == {"providerID": "openai", "id": "gpt-b"}
    assert appstore.load_settings()["defaultModel"]["providerID"] == "ollama"
