"""Free models (Kilo Gateway): the gateway answers for its free models without an account or a key. AFH asks as
itself; without a key only the models the gateway marks free are listed, its router first; a key opens the rest.
Everything here runs offline against httpx.MockTransport."""

from __future__ import annotations

import asyncio
import json
import time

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


# ---- a free model at its limit hands the step to another free model -----------------------------------

from afh.engine import freemodels  # noqa: E402
from afh.engine.runner import to_chat  # noqa: E402
from afh.engine.types import ModelInfo  # noqa: E402
from tests.test_engine_features import make_engine  # noqa: E402

LIMIT = {"type": "error", "status": 429, "kind": "http", "message": "Rate limit exceeded: free-models-per-day", "response": '{"error":{"message":"Rate limit exceeded: free-models-per-day","code":429}}'}
QUOTA = {"type": "error", "status": 429, "kind": "http", "message": "You exceeded your current quota", "response": '{"error":{"message":"You exceeded your current quota","type":"insufficient_quota"}}'}


class Gateway:
    """A free gateway: each model answers from its own script, or refuses with its own error."""

    def __init__(self, refuse: dict | None = None, key: str = ""):
        self.config = ProviderConfig(id="fake", name="Free Gateway", kind="openai", base_url="http://fake", api_key=key, extra={"free_without_key": True})
        self.refuse, self.asked, self.seen = dict(refuse or {}), [], []

    async def stream(self, req):
        self.asked.append(req.model)
        self.seen.append(req)
        if req.model in self.refuse:
            yield self.refuse[req.model]
            return
        yield {"type": "text.delta", "text": f"Done by {req.model}."}
        yield {"type": "usage", "input": 10, "output": 5, "reasoning": 0, "cache_read": 0, "cache_write": 0}
        yield {"type": "finish", "reason": "stop"}

    async def list_models(self):
        return []


MODELS = [ModelInfo(id="auto", name="Auto Free", context=256_000), ModelInfo(id="big", name="Big", context=1_000_000, variants=["low", "high"]),
          ModelInfo(id="chatty", name="Chatty", context=200_000, tools=False), ModelInfo(id="tiny", name="Tiny", context=16_000),
          ModelInfo(id="other", name="Other", context=200_000)]


@pytest.fixture
def gateway(home):  # noqa: F811
    freemodels.resting.clear()
    freemodels.gone.clear()
    yield
    freemodels.resting.clear()
    freemodels.gone.clear()


async def ask(e, project, text, model="big", variant=None, sid=None):
    e.loop = asyncio.get_running_loop()
    if sid is None:
        sid = e.create_session(str(project), model={"providerID": "fake", "id": model, "variant": variant}, mode="full")["id"]
    await e.prompt(sid, text)
    await e.runs[sid].task
    return e.store.get_session(sid)


def free_engine(gw: Gateway):
    e = make_engine(gw)
    e.models = {"fake": list(MODELS)}
    return e


def said(e, sid):
    return [m["metadata"]["label"] for m in e.store.list_messages(sid) if m.get("type") == "synthetic" and (m.get("metadata") or {}).get("notice") == "model"]


def test_a_free_model_at_its_limit_hands_the_step_to_another(gateway, tmp_path):
    gw = Gateway(refuse={"big": LIMIT})
    e = free_engine(gw)
    s = run(ask(e, tmp_path, "build it", variant="high"))
    msgs = e.store.list_messages(s["id"])
    assert gw.asked == ["big", "auto"]  # one refusal, no retries in vain, then the gateway's first model
    assert said(e, s["id"]) == ["Big reached its limit. Now using Auto Free."]
    assert not any("reached its limit" in (m.text or "") for m in to_chat(msgs))  # shown, never sent to the model
    done = [m for m in msgs if m.get("type") == "assistant" and m.get("finish") != "switched"]
    assert done[-1]["content"][0]["text"] == "Done by auto." and done[-1]["model"]["id"] == "auto"
    assert gw.seen[0].variant == "high" and gw.seen[1].variant is None  # an effort level only where the model has it
    assert s["model"]["id"] == "big"  # the user's choice stands
    assert not any(x["type"] in ("session.execution.failed", "session.step.failed") for x in e.events)


def test_while_it_rests_the_next_message_goes_straight_to_the_stand_in(gateway, tmp_path):
    gw = Gateway(refuse={"big": LIMIT})
    e = free_engine(gw)
    s = run(ask(e, tmp_path, "one"))
    run(ask(e, tmp_path, "two", sid=s["id"]))
    assert gw.asked == ["big", "auto", "auto"]  # the resting model is not asked again
    assert len(said(e, s["id"])) == 2  # said once in each reply
    freemodels.resting[("fake", "big")] = 1.0  # its limit lifted
    gw.refuse.clear()
    run(ask(e, tmp_path, "three", sid=s["id"]))
    assert gw.asked[-1] == "big" and len(said(e, s["id"])) == 2


def test_when_every_free_model_is_at_its_limit_the_error_is_said(gateway, tmp_path):
    gw = Gateway(refuse={m.id: QUOTA for m in MODELS})
    e = free_engine(gw)
    s = run(ask(e, tmp_path, "build it"))
    assert gw.asked == ["big", "auto", "other", "tiny"]  # each one once (never the one that can't use tools), no loop
    failed = [x for x in e.events if x["type"] == "session.step.failed"]
    assert len(failed) == 1 and failed[0]["data"]["error"]["status"] == 429
    assert s["model"]["id"] == "big"


def test_with_a_key_the_chosen_model_stands(gateway, tmp_path):
    gw = Gateway(refuse={"big": QUOTA}, key="kilo-test-key")
    e = free_engine(gw)
    s = run(ask(e, tmp_path, "build it"))
    assert gw.asked == ["big"] and said(e, s["id"]) == [] and not freemodels.resting
    assert any(x["type"] == "session.step.failed" for x in e.events)


def test_which_errors_rest_a_free_model():
    now = time.time()
    assert freemodels.refused(LIMIT) > now and freemodels.refused(QUOTA) > now
    assert freemodels.refused({"status": 503, "message": "Provider returned error", "response": ""}) > now  # overloaded
    assert freemodels.refused({"status": 404, "message": "No endpoints found for this model", "response": ""}) > now  # gone for now
    paid = '{"error":{"code":"PAID_MODEL_AUTH_REQUIRED","message":"You need to sign in to use this model."},"error_type":"paid_model_auth_required"}'
    assert freemodels.refused({"status": 401, "message": "You need to sign in to use this model.", "response": paid}) > now  # free no more
    assert freemodels.refused({"status": 400, "message": "messages: field required", "response": ""}) == 0.0
    assert freemodels.refused({"kind": "network", "message": "connection reset", "response": ""}) == 0.0
    assert freemodels.refused({"status": 401, "message": "bad token", "response": ""}) == 0.0
    long = freemodels.refused({**LIMIT, "headers": {"retry-after": str(40 * 3600)}})
    assert long <= now + freemodels.LONGEST + 5  # a wrong reset time never parks a model for days
    assert not freemodels.is_gone(LIMIT) and freemodels.is_gone({"status": 404, "message": "The requested model does not exist", "response": ""})


def test_a_model_the_gateway_dropped_is_said_as_such(gateway, tmp_path):
    left = {"type": "error", "status": 404, "kind": "http", "message": "The requested model 'big' does not exist.", "response": '{"error_type":"model_not_found"}'}
    gw = Gateway(refuse={"big": left})
    e = free_engine(gw)
    s = run(ask(e, tmp_path, "build it"))
    assert gw.asked == ["big", "auto"] and said(e, s["id"]) == ["Big is not available right now. Now using Auto Free."]


def test_the_stand_in_has_room_and_reads_images_when_asked(gateway):
    class E:
        models = {"fake": list(MODELS) + [ModelInfo(id="eyes", name="Eyes", context=200_000, input=["text", "image"])]}

    big = MODELS[1]
    assert freemodels.another(E, "fake", big).id == "auto"
    assert freemodels.another(E, "fake", big, images=True).id == "eyes"
    freemodels.rest("fake", "auto", time.time() + 60)
    assert freemodels.another(E, "fake", big).id == "other"  # not the one without tools, not the small one first
    assert freemodels.ref_for({"providerID": "fake", "id": "big", "variant": "high"}, MODELS[0]) == {"providerID": "fake", "id": "auto", "variant": None}
