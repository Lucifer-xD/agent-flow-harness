"""One set, grown (1.74): who the user is, the language, the look, the voice and goal choices and the vault are the
same on every device of the account, with nothing to press. Two computers and a real relay in one process."""

from __future__ import annotations

import asyncio

from afh import store as appstore
from afh.engine import sync, vault
from test_relay import relay  # noqa: F401  (fixture)
from test_sync import account  # noqa: F401  (fixture)


def test_what_you_wrote_about_yourself_is_on_the_other_computer(account, monkeypatch):
    computer, go, *_ = account
    a, b = computer("Desk"), computer("Laptop")
    go(a)
    go(b)
    a.use(monkeypatch)
    appstore.save_settings({"personalization": {"name": "Sam", "about": "I build boats", "instructions": "Short answers."}})
    go(a)
    go(b)
    b.use(monkeypatch)
    mine = appstore.load_settings()["personalization"]
    assert (mine["name"], mine["about"], mine["instructions"]) == ("Sam", "I build boats", "Short answers.")
    assert "I build boats" in (b.home / "personalization.md").read_text(encoding="utf-8")  # the prompt reads this file
    assert "personalization" in sync.state["took"]


def test_a_computer_that_was_just_installed_never_empties_what_you_set(account, monkeypatch):
    computer, go, *_ = account
    a, b = computer("Old"), computer("New")
    a.use(monkeypatch)
    appstore.save_settings({"personalization": {"name": "Sam", "about": "I build boats"}, "ui": {"language": "ar", "interface": "studio"}})
    b.use(monkeypatch)
    go(b)  # the new one is first to the account's set, with everything as AFH came
    go(a)  # the old one joins and waits for the key
    go(b)  # which the new one hands over
    go(a)
    a.use(monkeypatch)
    s = appstore.load_settings()
    assert s["personalization"]["about"] == "I build boats" and s["ui"]["language"] == "ar" and s["ui"]["interface"] == "studio"
    go(b)
    b.use(monkeypatch)
    s = appstore.load_settings()
    assert s["personalization"]["about"] == "I build boats" and s["ui"]["language"] == "ar" and s["ui"]["interface"] == "studio"


def test_the_language_and_the_look_follow_and_then_stay_quiet(account, monkeypatch):
    computer, go, _web, _session, relay = account  # noqa: F811
    a, b = computer("Desk"), computer("Laptop")
    go(a)
    go(b)
    a.use(monkeypatch)
    appstore.save_settings({"ui": {"language": "ar", "theme": "light", "fontSize": 16}})
    go(a)
    go(b)
    b.use(monkeypatch)
    ui = appstore.load_settings()["ui"]
    assert (ui["language"], ui["theme"], ui["fontSize"]) == ("ar", "light", 16)
    # nothing more to say: the two do not keep writing to each other
    rev = go(a)["rev"]
    for _ in range(3):
        go(b)
        go(a)
    assert go(b)["rev"] == rev
    # what is one machine's own (the width of its chat column) stays there
    appstore.save_settings({"ui": {"chatWidth": 1000}})
    go(b)
    go(a)
    a.use(monkeypatch)
    assert appstore.load_settings()["ui"]["chatWidth"] != 1000


def _item(name, **more):
    return {"action": "save", "name": name, "label": name, "kind": "login", "value": "pw-" + name, "user": "sam", **more}


def _read(name):
    return vault._open(next(i for i in vault._load() if i["name"] == name))


def test_the_vault_is_one_on_every_computer(account, monkeypatch):
    computer, go, _web, _session, relay = account  # noqa: F811
    a, b = computer("Desk"), computer("Laptop")
    a.use(monkeypatch)
    vault.change(_item("shop"))
    vault.change({"action": "save", "name": "everyday-card", "label": "Everyday card", "kind": "card", "value": "4242 4242 4242 4242",
                  "fields": {"exp": "08/29", "cvv": "123", "holder": "SAM TEST"}})
    go(a)
    go(b)  # joins, and waits for the key
    go(a)  # hands it over
    go(b)
    b.use(monkeypatch)
    assert _read("shop") == {"value": "pw-shop", "user": "sam"}
    card = next(i for i in vault.items() if i["name"] == "everyday-card")
    assert card["kind"] == "card" and card["ask"] is True  # a card still asks first, wherever it is
    assert _read("everyday-card")["cvv"] == "123"
    # each computer locks its copy with its own key: the stored text is not the same
    assert (a.home / "agent-vault.key").read_bytes() != (b.home / "agent-vault.key").read_bytes()
    # the AFH server holds only what it cannot read
    with relay.db() as con:
        blob = con.execute("SELECT blob FROM sync_doc").fetchone()["blob"]
    assert "4242" not in blob and "pw-shop" not in blob
    # changed on one, changed on the other; removed on one, gone from the other
    vault.change({**_item("shop"), "was": "shop", "value": "new-password"})
    go(b)
    go(a)
    a.use(monkeypatch)
    assert _read("shop")["value"] == "new-password"
    vault.change({"action": "remove", "name": "everyday-card"})
    go(a)
    go(b)
    b.use(monkeypatch)
    assert [i["name"] for i in vault.items()] == ["shop"]
    # and then they are quiet
    rev = go(b)["rev"]
    go(a)
    assert go(b)["rev"] == rev


def test_two_items_of_one_name_both_stay_and_a_lost_file_removes_nothing(account, monkeypatch):
    computer, go, *_ = account
    a, b = computer("Desk"), computer("Laptop")
    a.use(monkeypatch)
    vault.change(_item("api-key", value="the-desk-one"))
    go(a)
    b.use(monkeypatch)
    vault.change(_item("api-key", value="the-laptop-one"))
    go(b)
    go(a)
    go(b)
    go(a)
    for d in (a, b):
        d.use(monkeypatch)
        go(d)
        values = sorted(_read(i["name"])["value"] for i in vault.items())
        assert values == ["the-desk-one", "the-laptop-one"], d.home.name
    # a vault file that was lost (not removed by the user) comes back from the other devices
    b.use(monkeypatch)
    (b.home / "agent-vault.json").unlink()
    go(b)
    assert len(vault.items()) == 2
    go(a)
    a.use(monkeypatch)
    assert len(vault.items()) == 2
    # an item this computer can no longer read never replaces the good copy elsewhere
    (b.home / "agent-vault.key").unlink()
    b.use(monkeypatch)
    assert vault.shared() == {}
    go(b)
    go(a)
    a.use(monkeypatch)
    assert sorted(_read(i["name"])["value"] for i in vault.items()) == ["the-desk-one", "the-laptop-one"]


def test_a_change_of_your_own_settings_looks_at_once(monkeypatch):
    poked = []
    monkeypatch.setattr(sync, "poke", lambda delay=0.4: poked.append(delay))
    appstore._sync_soon({"personalization": {"name": "Sam"}})
    appstore._sync_soon({"ui": {"language": "ar"}})
    appstore._sync_soon({"lastThread": "x"})  # this computer's own
    assert len(poked) == 2
    assert sync.EVERY <= 20
