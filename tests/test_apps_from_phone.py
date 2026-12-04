"""Connecting an app for the agent from the phone (or the website): the request comes down the AFH server's line, so
the sign-in page opens where the user is and comes back through the AFH server. What belongs to the computer itself
(its own Google client, taking over another computer's sign-in) stays there."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from afh import api as apimod
from afh import remote
from afh.engine import connectors, peers
from tests.test_engine_features import home  # noqa: F401  (fixture)


@pytest.fixture
def client(home, monkeypatch):  # noqa: F811
    monkeypatch.setitem(apimod.ACCESS, "token", "")
    monkeypatch.setitem(apimod.ACCESS, "hosts", set())
    monkeypatch.setitem(remote.state, "port", 0)
    return TestClient(apimod.app)


def test_from_the_phone_connect_comes_back_through_the_afh_server(client, monkeypatch):
    seen = []

    async def fake(engine, what, body=None, rid=""):
        seen.append((what, body))
        return {"apps": {"connectors": []}, "url": "https://app.example/authorize"}

    monkeypatch.setattr(peers, "agent_call", fake)
    phone = {"x-afh-via": "relay"}
    r = client.post("/api/agent/chat/apps", json={"op": "connect", "id": "linear"}, headers=phone)
    assert r.status_code == 200 and r.json()["url"] == "https://app.example/authorize"
    assert seen[-1] == ("apps", {"op": "connect", "id": "linear", "back": "relay"})
    for op in ("list", "enabled", "cancel", "disconnect", "custom"):
        assert client.post("/api/agent/chat/apps", json={"op": op, "id": "linear"}, headers=phone).status_code == 200
    for op in ("google", "adopt"):  # these stay on the computer
        r = client.post("/api/agent/chat/apps", json={"op": op, "id": "gmail"}, headers=phone)
        assert r.status_code == 403 and seen[-1][1]["op"] == "custom"

    # at the computer itself the way back is its own, whatever the page sends
    client.post("/api/agent/chat/apps", json={"op": "connect", "id": "linear", "back": "relay"})
    assert seen[-1] == ("apps", {"op": "connect", "id": "linear", "back": ""})
    # another of the user's computers asking is not "away": its sign-in is made there and handed over
    client.post("/api/agent/chat/apps", json={"op": "connect", "id": "linear"}, headers={**phone, "x-afh-peer": '{"id":"c2","name":"Laptop"}'})
    assert seen[-1][1]["back"] == ""


def test_the_page_a_phone_sign_in_comes_back_to(client, monkeypatch):
    async def nobody(query):
        assert query == "code=abc&state=xyz"
        return False, "This sign-in is not waiting any more", "Go back to AFH and press Connect again."

    monkeypatch.setattr(connectors, "came_back", nobody)
    r = client.get("/api/connectors/back?code=abc&state=xyz")
    assert r.status_code == 400 and "not waiting any more" in r.text and r.headers["cache-control"] == "no-store"
    assert r.headers["content-type"].startswith("text/html")

    async def done(query):
        return True, "Linear is connected", "You can go back to AFH now."

    monkeypatch.setattr(connectors, "came_back", done)
    r = client.get("/api/connectors/back?code=abc&state=xyz")
    assert r.status_code == 200 and "<h1>Linear is connected</h1>" in r.text
