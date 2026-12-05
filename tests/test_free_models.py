"""Free models (Kilo Gateway): the gateway answers for its free models without an account or a key. AFH asks as
itself; without a key only the models the gateway marks free are listed, its router first; a key opens the rest.
Everything here runs offline against httpx.MockTransport."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from afh import api as apimod
from afh import remote
from afh.engine import config as provcfg
from afh.engine.providers import OpenAICompatProvider, catalog
from afh.engine.types import ChatMessage, ChatRequest, ProviderConfig
from tests.test_engine_features import home  # noqa: F401  (fixture)

ROWS = {"data": [
    {"id": "anthropic/claude-sonnet-5.5", "name": "Claude Sonnet 5.5", "context_length": 1_000_000, "isFree": False, "pricing": {"prompt": "0.000003", "completion": "0.000015"},
     "supported_parameters": ["tools", "reasoning", "reasoning_effort"], "architecture": {"input_modalities": ["text", "image"]}},
    {"id": "nvidia/nemotron-3-ultra:free", "name": "NVIDIA: Nemotron 3 Ultra (free)", "context_length": 1_000_000, "top_provider": {"max_completion_tokens": 65536}, "isFree": True,
     "mayTrainOnYourPrompts": True, "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["include_reasoning", "reasoning", "reasoning_effort", "tools"],
     "architecture": {"input_modalities": ["text"]}},
    {"id": "kilo-auto/frontier", "name": "Auto Frontier", "context_length": 1_000_000, "isFree": False, "pricing": {"prompt": "0", "completion": "0"}, "autoRouting": {"models": ["a"]}},
    {"id": "small/chat:free", "name": "Small Chat (free)", "context_length": 32_000, "isFree": True, "pricing": {"prompt": "0", "completion": "0"},
     "supported_parameters": ["temperature"], "architecture": {"input_modalities": ["text", "image", "video"]}},
    {"id": "kilo-auto/free", "name": "Auto Free", "context_length": 256_000, "top_provider": {"max_completion_tokens": 32768}, "isFree": True, "pricing": {"prompt": "0", "completion": "0"},
     "supported_parameters": ["tools", "reasoning", "include_reasoning"], "architecture": {"input_modalities": ["text"]}, "autoRouting": {"models": ["nvidia/nemotron-3-ultra:free"]}},
]}


def run(coro):
    return asyncio.run(coro)


def kilo(key: str = "", handler=None) -> tuple[OpenAICompatProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request) if handler else httpx.Response(200, json=ROWS)

    cfg = catalog.config_from_catalog("kilo", api_key=key)
    return OpenAICompatProvider(cfg, transport=httpx.MockTransport(answer)), seen


def test_the_entry_is_the_documented_gateway_and_needs_no_key(home, monkeypatch):  # noqa: F811
    monkeypatch.delenv("KILO_API_KEY", raising=False)
    e = catalog.entries()["kilo"]
    assert e["base_url"] == "https://ai-gateway.kilo.ai/api/v1" and e["needs_key"] is False and e["free"] is True
    assert "log" in e["notice"] and "200" in e["notice"]  # what free costs is said, not hidden
    assert e["source"] == "afh"  # AFH's own entry, not the generated one that asks for a key


def test_asks_as_afh_with_no_key_and_no_borrowed_identity(home, monkeypatch):  # noqa: F811
    monkeypatch.delenv("KILO_API_KEY", raising=False)
    p, seen = kilo()
    run(p.list_models())
    h = seen[0].headers
    assert str(seen[0].url) == "https://ai-gateway.kilo.ai/api/v1/models"
    assert "authorization" not in h
    assert h["user-agent"].startswith("AFH ")
    assert not [k for k in h if k.lower().startswith(("x-kilocode", "x-opencode"))]


def test_without_a_key_only_free_models_are_listed_router_first(home, monkeypatch):  # noqa: F811
    monkeypatch.delenv("KILO_API_KEY", raising=False)
    p, _ = kilo()
    models = run(p.list_models())
    assert [m.id for m in models] == ["kilo-auto/free", "nvidia/nemotron-3-ultra:free", "small/chat:free"]  # no paid model, no metered router
    by = {m.id: m for m in models}
    ultra = by["nvidia/nemotron-3-ultra:free"]
    assert ultra.context == 1_000_000 and ultra.output == 65536 and ultra.tools and ultra.reasoning and ultra.variants == ["low", "medium", "high"] and ultra.input == ["text"]
    small = by["small/chat:free"]  # the row says it: no tools, no thinking, takes images
    assert small.tools is False and small.reasoning is False and small.variants == [] and small.input == ["text", "image"]
    assert by["kilo-auto/free"].reasoning and by["kilo-auto/free"].variants == []


def test_a_key_opens_every_model(home):  # noqa: F811
    p, seen = kilo("kilo-test-key")
    models = run(p.list_models())
    assert seen[0].headers["authorization"] == "Bearer kilo-test-key"
    assert {m.id for m in models} == {r["id"] for r in ROWS["data"]}


def test_a_list_without_the_free_mark_falls_back_to_zero_prices():
    assert catalog.row_is_free({"pricing": {"prompt": "0", "completion": "0.0"}})
    assert not catalog.row_is_free({"pricing": {"prompt": "0", "completion": "0.000001"}})
    assert not catalog.row_is_free({"pricing": {"prompt": "-1", "completion": "-1"}})  # a router that reports no price is not free
    assert not catalog.row_is_free({})
    assert not catalog.row_is_free({"isFree": False, "pricing": {"prompt": "0", "completion": "0"}})  # the gateway's own word wins


def test_the_effort_goes_out_the_way_the_gateway_reads_it(home, monkeypatch):  # noqa: F811
    monkeypatch.delenv("KILO_API_KEY", raising=False)
    p, _ = kilo()
    body = p.build_body(ChatRequest(model="nvidia/nemotron-3-ultra:free", system="", messages=[ChatMessage(role="user", text="hi")], variant="low"))
    assert body["reasoning"] == {"effort": "low"} and "reasoning_effort" not in body


def test_other_providers_are_not_filtered_or_reshaped():
    cfg = ProviderConfig(id="x", name="X", kind="openai", base_url="https://api.example.com/v1")  # no key, but not a free gateway
    p = OpenAICompatProvider(cfg, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=ROWS)))
    models = run(p.list_models())
    assert len(models) == len(ROWS["data"])
    assert next(m for m in models if m.id == "small/chat:free").tools is True  # guessed as before, the row is not trusted


def test_before_the_first_list_a_keyless_setup_shows_no_paid_model(home, monkeypatch):  # noqa: F811
    monkeypatch.delenv("KILO_API_KEY", raising=False)
    e = catalog.entries()["kilo"]
    entry = {"name": e["name"], "kind": e["kind"], "base_url": e["base_url"], "extra": dict(e["extra"]), "catalog": "kilo", "enabled": True}
    assert [m.id for m in provcfg.models_of(entry, "kilo")] == ["kilo-auto/free"]
    listed = [{"id": "kilo-auto/free", "name": "Auto Free"}, {"id": "small/chat:free", "name": "Small Chat (free)", "tools": False}]
    got = provcfg.models_of({**entry, "fetched": listed}, "kilo")
    assert [m.id for m in got] == ["kilo-auto/free", "small/chat:free"] and got[1].tools is False  # the gateway's facts stay as it gave them
    # with a key and no list yet, the bundled list of its models stands in, as for any provider
    assert len(provcfg.models_of({**entry, "api_key": "kilo-test-key"}, "kilo")) > 5


@pytest.fixture
def client(home, monkeypatch):  # noqa: F811
    monkeypatch.setitem(apimod.ACCESS, "token", "")
    monkeypatch.setitem(apimod.ACCESS, "hosts", set())
    monkeypatch.setitem(remote.state, "port", 0)
    monkeypatch.delenv("KILO_API_KEY", raising=False)
    return TestClient(apimod.app)


def test_the_api_offers_it_as_free_and_connects_it_with_one_call(client, monkeypatch):
    row = next(c for c in client.get("/api/providers").json()["catalog"] if c["id"] == "kilo")
    assert row["free"] is True and row["needsKey"] is False and "log" in row["notice"]
    assert not any(c.get("free") for c in client.get("/api/providers").json()["catalog"] if c["id"] in ("openai", "openrouter", "ollama"))

    real = catalog.make_provider
    calls: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=ROWS)

    monkeypatch.setattr(catalog, "make_provider", lambda cfg, transport=None: real(cfg, transport=httpx.MockTransport(answer)))
    # what is free right now, before connecting: asked without a key
    free = client.get("/api/providers/free-models?catalog=kilo").json()["models"]
    assert [m["id"] for m in free] == ["kilo-auto/free", "nvidia/nemotron-3-ultra:free", "small/chat:free"]
    assert free[2]["image"] is True and free[2]["tools"] is False
    assert "authorization" not in calls[0].headers
    assert client.get("/api/providers/free-models?catalog=openai").status_code >= 400  # nothing there is given away

    out = client.post("/api/providers", json={"catalog": "kilo", "id": "kilo"}).json()
    assert out["id"] == "kilo" and out["free"] is True and out["hasKey"] is False
    saved = provcfg.entry("kilo")
    assert saved["base_url"] == "https://ai-gateway.kilo.ai/api/v1" and not saved.get("api_key")
    assert saved["headers"]["user-agent"].startswith("AFH ")
    assert [m["id"] for m in saved["fetched"]] == ["kilo-auto/free", "nvidia/nemotron-3-ultra:free", "small/chat:free"]
    assert json.dumps(saved).count("claude-sonnet") == 0  # no paid model was stored for a keyless setup
