"""One address, several accounts: each is an app of its own, told apart by the name the user gives it."""

import asyncio

import pytest

from afh.engine import connectors as conn
from afh.engine import peers

URL = "https://songs.example/mcp"


@pytest.fixture()
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(conn, "path", lambda: tmp_path / "connectors.json")
    monkeypatch.setattr(conn, "ENGINE", None)
    return tmp_path


def signed(cid: str, token: str) -> None:
    conn._update(cid, connected=True, enabled=True, tokens={"access_token": token, "token_type": "Bearer"})


def test_a_new_name_is_another_account_and_the_same_name_is_the_same_one(box):
    a = conn.add_custom("Account 1", URL)
    signed(a, "one")
    b = conn.add_custom("Account 2", URL)
    signed(b, "two")
    assert (a, b) == ("account-1", "account-2")
    assert conn._record(a)["tokens"]["access_token"] == "one" and conn._record(b)["tokens"]["access_token"] == "two"
    assert [s["name"] for s in conn.mcp_servers()] == [a, b]  # both run, side by side
    assert conn.add_custom("account  1", URL) == a and conn._record(a)["tokens"]["access_token"] == "one"
    assert conn.add_custom("", URL) == a and conn.find(a)["name"] == "account 1"


def test_names_in_arabic_keep_the_accounts_apart(box):
    a = conn.add_custom("حساب أحمد", URL)
    b = conn.add_custom("حساب منى", URL)
    signed(a, "one"), signed(b, "two")
    assert (a, b) == ("songs-example", "songs-example-2")
    said = peers.apps_prompt()
    assert 'حساب أحمد (its tools start with "songs-example")' in said and 'حساب منى (its tools start with "songs-example-2")' in said
    assert "different accounts" in said


def test_a_first_try_that_was_left_takes_the_name(box):
    a = conn.add_custom("", URL)
    assert conn.add_custom("Account 1", URL) == a and conn.find(a)["name"] == "Account 1"
    assert conn.add_custom("Account 2", URL) != a  # a named one waits for its own sign-in


def test_renaming_changes_the_name_only(box):
    a = conn.add_custom("", URL)
    signed(a, "one")
    b = conn.add_custom("Account 2", URL)
    conn.rename(a, " Account  1 ")
    assert conn.find(a)["name"] == "Account 1" and conn._record(a)["tokens"]["access_token"] == "one"
    with pytest.raises(ValueError, match="already one"):
        conn.rename(b, "account 1")
    with pytest.raises(ValueError, match="name"):
        conn.rename(a, " ")
    with pytest.raises(ValueError, match="by its address"):
        conn.rename("gmail", "Mail")


def test_a_second_account_signed_in_for_the_agents_computer(box, monkeypatch):
    """The window is here, Rafiq on another computer that has the first account: the second does not take its place."""
    mine = conn.add_custom("Something of mine", "https://other.example/mcp")
    conn._update(mine, connected=True)
    there = [{"id": "songs-example", "name": "Account 1", "url": URL, "custom": True, "state": "connected"},
             {"id": "account-2", "name": "Account 2", "url": "https://else.example/mcp", "custom": True, "state": "connected"},
             {"id": "notion", "name": "Notion", "url": "https://mcp.notion.com/mcp", "state": "off"}]
    signing = []

    async def call(method, path, body=None, timeout=40.0):
        return {"apps": {"connectors": [dict(r) for r in there]}}

    async def connect(cid, *, token="", carry=None, back=""):
        signing.append((cid, conn._carried(cid)["name"], conn.parcel(cid)["entry"]["url"]))
        return {"url": "https://songs.example/sign-in"}

    async def detect(url):
        return "oauth"

    monkeypatch.setattr(peers, "home", lambda: "server")
    monkeypatch.setattr(peers, "call", call)
    monkeypatch.setattr(conn, "connect", connect)
    monkeypatch.setattr(conn, "detect", detect)

    async def flow():
        for name in ("Account 2", "Account 1", ""):
            out = await peers.apps_call(None, {"op": "custom", "name": name, "url": URL})
            assert out["id"] == signing[-1][0]
            conn._drop(out["id"], "carry")

    asyncio.run(flow())
    assert signing == [("account-2-2", "Account 2", URL), ("songs-example", "Account 1", URL), ("songs-example", "Account 1", URL)]


def test_a_wrong_key_does_not_lose_the_app_that_worked(box, monkeypatch):
    a = conn.add_custom("Keyed", URL, "token")
    conn._update(a, connected=True, token="good")

    async def connect(cid, **kw):
        raise ValueError("did not accept that token")

    monkeypatch.setattr(conn, "connect", connect)

    async def flow():
        with pytest.raises(ValueError):
            await peers.apps_change(None, {"op": "custom", "name": "Keyed", "url": URL, "auth": "token", "token": "bad"})
        assert conn._record(a)["token"] == "good"
        with pytest.raises(ValueError):
            await peers.apps_change(None, {"op": "custom", "name": "Keyed 2", "url": URL, "auth": "token", "token": "bad"})
        assert list(conn.load()["connected"]) == [a]  # a new one that never worked leaves nothing

    asyncio.run(flow())
