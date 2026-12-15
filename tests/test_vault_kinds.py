"""The vault holds more than a password: every kind is a list of named parts (an account, a key, a card, a server,
a bank account, an ID document, a note, or parts the user names). Each part is written by its own name, and the secret
ones never come back."""

from __future__ import annotations

import pytest

from afh.engine import vault

from tests.test_engine_features import home  # noqa: F401

VISA = "4242424242424242"  # the card networks' own test numbers
AMEX = "378282246310005"


def _save(**body):
    return vault.change({"action": "save", "ask": False, **body})


def test_every_kind_says_what_it_holds():
    kinds = {t["k"]: t for t in vault.types()}
    assert list(kinds)[:3] == ["login", "key", "card"] and {"server", "bank", "identity", "password", "note", "other"} <= set(kinds)
    card = [f["k"] for f in kinds["card"]["fields"]]
    assert card[:4] == ["value", "holder", "exp", "cvv"] and {"type", "pin", "zip"} <= set(card)
    for t in kinds.values():  # the main secret of every kind is called "value", and no part takes a name that means something else
        assert any(f["k"] == "value" for f in t["fields"]) and not {f["k"] for f in t["fields"]} & vault._TAKEN


def test_a_card_keeps_every_part_and_shows_only_its_face(home):  # noqa: F811
    out = _save(label="My Visa", kind="card", value="4242 4242-4242 4242", fields={"holder": "A TEST NAME", "exp": "8/2027", "cvv": "123", "type": "debit"})
    it = out["items"][0]
    assert it["kind"] == "card" and it["brand"] == "Visa" and it["last4"] == "4242" and it["type"] == "Debit"
    assert it["has"] == ["value", "holder", "exp", "cvv", "type"] and it["hasValue"]
    assert VISA not in str(out) and "'123'" not in str(out["items"]) and "A TEST NAME" not in str(out)  # nothing private in the list
    v = vault._values({"my-visa"})["my-visa"]
    assert v[0] == VISA and v[3]["exp"] == "08/27" and (v[3]["month"], v[3]["year"], v[3]["year4"]) == ("08", "27", "2027")
    filled = vault.fill({"n": "{{vault:my-visa}}", "more": "{{vault:my-visa.exp}} {{vault:my-visa.cvv}} {{vault:my-visa.holder}} {{vault:my-visa.year4}}"}, {"my-visa": v})
    assert filled == {"n": VISA, "more": "08/27 123 A TEST NAME 2027"}


def test_secret_parts_never_come_back_from_a_tool(home):  # noqa: F811
    _save(label="My Visa", kind="card", value=VISA, fields={"holder": "A TEST NAME", "exp": "08/27", "cvv": "123"})
    v = vault._values({"my-visa"})
    back = vault.scrub("paid with 4242 4242 4242 4242 (4242-4242-4242-4242, 4242424242424242), code 123, order 51234, 1.123, A TEST NAME 08/27", v)
    assert "4242" not in back.replace("{{vault:my-visa}}", "") and "code {{vault:my-visa.cvv}}" in back
    assert "order 51234" in back and "1.123" in back  # the same digits inside another number are not the code
    assert "A TEST NAME 08/27" in back  # a name and a date are not secrets


def test_what_does_not_look_like_a_card_is_refused(home):  # noqa: F811
    with pytest.raises(ValueError, match="card number"):
        _save(label="Bad", kind="card", value="1234")
    with pytest.raises(ValueError, match="expiry"):
        _save(label="Bad", kind="card", value=VISA, fields={"exp": "13/27"})
    with pytest.raises(ValueError, match="security code"):
        _save(label="Bad", kind="card", value=VISA, fields={"cvv": "12"})
    with pytest.raises(ValueError, match="already means"):
        _save(label="Bad", kind="other", value="x", fields={"code": "1"})
    assert vault.items() == []


def test_changing_one_part_keeps_the_rest(home):  # noqa: F811
    _save(label="My Visa", kind="card", value=VISA, fields={"exp": "08/27", "cvv": "123"})
    vault.change({"action": "save", "was": "my-visa", "name": "my-visa", "label": "My Visa", "kind": "card", "fields": {"cvv": "999"}})
    v = vault._values({"my-visa"})["my-visa"]
    assert v[0] == VISA and v[3]["cvv"] == "999" and v[3]["exp"] == "08/27"
    vault.change({"action": "save", "was": "my-visa", "name": "my-visa", "label": "My Visa", "kind": "card", "clear": ["cvv"]})
    assert "cvv" not in vault.items()[0]["has"]


def test_other_kinds_and_parts_the_user_names(home):  # noqa: F811
    _save(label="AWS", kind="key", value="wJalrXUtnFEMI/K7MDENG", fields={"id": "AKIDEXAMPLE"})
    _save(label="Box", kind="server", site="203.0.113.7", user="root", fields={"port": "2222", "key": "-----BEGIN KEY-----\nabc\n-----END KEY-----"})
    _save(label="Gym", kind="other", fields={"Member No": "77-120", "locker code": "4410"})
    by = {i["name"]: i for i in vault.items()}
    assert by["aws"]["has"] == ["value", "id"] and by["box"]["has"] == ["user", "port", "key"] and not by["box"]["hasValue"]
    assert by["gym"]["extra"] == ["member_no", "locker_code"]
    v = vault._values({"aws", "box", "gym"})
    assert vault.fill("{{vault:aws.id}}:{{vault:aws}} {{vault:box.user}}@h -p {{vault:box.port}} {{vault:gym.member_no}}", v) == "AKIDEXAMPLE:wJalrXUtnFEMI/K7MDENG root@h -p 2222 77-120"
    # a key's id and a port are not secrets; a private key and a part the user named are
    back = vault.scrub("AKIDEXAMPLE 2222 -----BEGIN KEY-----\nabc\n-----END KEY----- 77-120", v)
    assert back == "AKIDEXAMPLE 2222 {{vault:box.key}} {{vault:gym.member_no}}"
    assert vault.lacking({"cmd": "{{vault:box}} {{vault:aws.id}} {{vault:gym.nothing}}"}, v) == ["box", "gym.nothing"]


def test_an_old_item_reads_as_before(home):  # noqa: F811
    _save(label="GitHub", kind="login", site="github.com", user="me@example.com", value="hunter2-Zx9", otp="JBSWY3DPEHPK3PXP")
    it = vault.items()[0]
    assert (it["hasUser"], it["hasValue"], it["hasOtp"]) == (True, True, True) and it["has"] == ["user", "value", "otp"]
    v = vault._values({"github"})["github"]
    assert v[:2] == ("hunter2-Zx9", "me@example.com") and len(v[2]) == 6
    assert vault.fill("{{vault:github}} {{vault:github.pass}} {{vault:github.user}} {{vault:github.code}}", {"github": v}) == f"hunter2-Zx9 hunter2-Zx9 me@example.com {v[2]}"
    assert vault.refs_of(it) == ["{{vault:github.user}}", "{{vault:github}}", "{{vault:github.code}}"]
    assert "{{vault:github.user}}" in vault.prompt_lines() and "hunter2" not in vault.prompt_lines()


def test_a_card_typed_in_a_message_goes_to_the_vault_with_its_date_and_code(home, tmp_path):  # noqa: F811
    project = str(tmp_path / "shop")
    assert vault.found("pay with 4242 4242 4242 4242 please") == [("4242 4242 4242 4242", "card")]
    # a long number that is not a card: wrong check digit, an order number, a time in milliseconds
    assert vault.found("order 4242424242424241, ref 1234567812345678, at 1765432100000") == []
    text, names = vault.keep("ادفع بالكارت 4242 4242 4242 4242 تاريخ 08/27 و cvv 123", project, by="you", logins=True)
    assert names == ["shop-card"] and "4242" not in text.replace("shop-card", "")
    assert "{{vault:shop-card.exp}}" in text and "cvv {{vault:shop-card.cvv}}" in text
    it = vault.items()[0]
    assert it["kind"] == "card" and it["label"] == "Visa ending 4242" and it["ask"] is True and it["has"] == ["value", "exp", "cvv"]
    # the same card again is found, not saved twice
    _, again = vault.keep(f"again {VISA}", project)
    assert again == ["shop-card"] and len(vault.items()) == 1
    assert vault.card_brand(AMEX) == "American Express" and vault.card_groups(AMEX) == "3782 822463 10005"


def test_the_tool_saves_a_card_and_says_how_to_write_it(home):  # noqa: F811
    import asyncio

    from afh.engine.types import ToolContext

    class _E:
        store = type("S", (), {"list_messages": staticmethod(lambda sid: []), "save_message": staticmethod(lambda sid, m: None)})()

        def _afh(self, sid):
            return {"origin": "agent"}

    tool = vault.VaultTool(_E())
    ctx = ToolContext(session_id="s1", message_id="m1", directory=".", permissions=None, snapshots=None, emit=lambda *a: None, settings={}, read_only=False, jobs=None, engine=None)
    res = asyncio.run(tool.run(ctx, {"action": "save", "label": "Shopping card", "value": VISA, "fields": {"exp": "08/27", "cvv": "123", "holder": "A TEST NAME"}}))
    assert not res.is_error and "{{vault:shopping-card.cvv}}" in res.text and VISA not in res.text
    it = vault.items()[0]
    assert it["kind"] == "card" and it["ask"] is True  # a card asks unless the user says otherwise
    listed = asyncio.run(tool.run(ctx, {"action": "list"}))
    assert "card Visa ending 4242" in listed.text and "{{vault:shopping-card.exp}}" in listed.text
