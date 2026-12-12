"""afh/net.py: one TLS setup for the clients that are made again and again, and the tidy that hands freed
memory back on Linux. Nothing here touches the network."""

from __future__ import annotations

import asyncio
import logging
import ssl

import httpx

from afh import net
from afh.engine import sync
from afh.engine.providers import sse
from afh.engine.tools import web


def _setup_of(client: httpx.AsyncClient) -> ssl.SSLContext:
    return client._transport._pool._ssl_context


def test_tls_is_made_once():
    assert isinstance(net.tls(), ssl.SSLContext)
    assert net.tls() is net.tls()
    assert net.tls().verify_mode == ssl.CERT_REQUIRED and net.tls().check_hostname  # the same checks a client makes for itself


def test_the_repeating_clients_share_it():
    async def go():
        made = [sync._client("https://relay.example", "token"), sse.make_client({}), web.make_client()]
        try:
            assert all(_setup_of(c) is net.tls() for c in made)
        finally:
            for c in made:
                await c.aclose()

    asyncio.run(go())


def test_a_client_with_its_own_transport_is_untouched():
    async def go():
        client = sse.make_client({}, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True})))
        try:
            assert (await client.get("https://model.example/v1")).json() == {"ok": True}
        finally:
            await client.aclose()

    asyncio.run(go())


def test_tidy_only_where_there_is_something_to_hand_back(monkeypatch):
    calls = []
    monkeypatch.setattr(net, "_trim", lambda n: calls.append(n))
    assert net.tidy() is True and calls == [0]
    monkeypatch.setattr(net, "_trim", False)  # not glibc: nothing to call
    assert net.tidy() is False and calls == [0]


def test_keep_tidy_ends_at_once_without_glibc(monkeypatch):
    monkeypatch.setattr(net, "_trim", False)
    asyncio.run(asyncio.wait_for(net.keep_tidy(every=0.01), 1))


def test_keep_tidy_runs_again_and_again(monkeypatch):
    calls = []
    monkeypatch.setattr(net, "_trim", lambda n: calls.append(n))

    async def go():
        task = asyncio.create_task(net.keep_tidy(every=0.01))
        for _ in range(200):
            if len(calls) >= 3:
                break
            await asyncio.sleep(0.01)
        task.cancel()

    asyncio.run(go())
    assert len(calls) >= 3


def test_request_lines_are_off_in_the_log():
    """run.py sets this at start: httpx's INFO line is the whole address, and a Telegram bot's has its key in it."""
    import pathlib

    src = (pathlib.Path(__file__).resolve().parents[1] / "run.py").read_text(encoding="utf-8")
    assert 'logging.getLogger("httpx").setLevel(logging.WARNING)' in src
    assert logging.WARNING > logging.INFO
