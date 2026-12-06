"""OpenAI's official plan sign-in (chatgpt-plan), Rafiq's machine signing in through another device's browser, and
the Antigravity guard: a suspended account is never called again, and Rafiq may run on Antigravity (the user agrees at sign-in)."""

from __future__ import annotations

import asyncio
import base64
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx

from afh import store
from afh.engine import auth
from afh.engine.providers import sse
from afh.engine.providers.openai_responses import OpenAIResponsesProvider
from afh.engine.types import ChatMessage, ChatRequest, ProviderConfig


def _jwt(claims: dict) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'none'})}.{enc(claims)}.sig"


class _Posts:
    """Stands in for httpx.AsyncClient in auth.py: records the token requests, answers with `answer`."""

    def __init__(self, answer: dict, status: int = 200):
        self.answer, self.status, self.seen = answer, status, []

    def __call__(self, *a, **k):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, data=None, json=None, **k):
        self.seen.append((url, data or json))
        return httpx.Response(self.status, json=self.answer, request=httpx.Request("POST", url))


def _run_plan(monkeypatch, tmp_path, answer: dict, back: dict | None = None):
    monkeypatch.setattr(store, "AFH_DIR", tmp_path)
    saved = {}
    monkeypatch.setattr(auth, "_save", lambda method, patch: saved.update({method: patch}) or "chatgpt-plan")
    posts = _Posts(answer)
    monkeypatch.setattr(auth.httpx, "AsyncClient", posts)

    async def go():
        login = await auth.start("chatgpt-plan", port=40123)
        q = parse_qs(urlsplit(login.url).query)
        reply = back if back is not None else {"code": "c1", "state": q["state"][0], "client_id": "oaiapp_test"}
        assert auth.hand_back(login.id, reply)
        await login.task
        return login, q

    login, q = asyncio.run(go())
    return login, q, saved, posts


def test_plan_sign_in_registers_afh_and_keeps_the_issued_client(monkeypatch, tmp_path):
    tokens = {"access_token": "at", "refresh_token": "rt", "expires_in": 3600, "id_token": _jwt({"email": "u@example.com"}),
              "scope": auth.PLAN_SCOPE}
    login, q, saved, posts = _run_plan(monkeypatch, tmp_path, tokens)
    assert login.status == "done", login.error
    assert q["client_id"] == ["dynamic_agent_client"] and q["agent_name_hint"] == ["Agent Flow Harness"]
    assert q["redirect_uri"] == ["http://127.0.0.1:40123/auth/callback"] and q["resource"] == ["https://api.openai.com/v1"]
    assert "chatgpt.tokens.use.direct" in q["scope"][0] and q["code_challenge_method"] == ["S256"]
    host = q["ext_agent_host_id"][0]
    assert host.startswith("urn:uuid:") and auth.plan_host()["host"] == host  # kept: the same host next time
    url, form = posts.seen[0]
    assert url == auth.PLAN_TOKEN and form["client_id"] == "oaiapp_test" and form["grant_type"] == "authorization_code"
    assert form["redirect_uri"] == "http://127.0.0.1:40123/auth/callback" and form["resource"] == auth.PLAN_RESOURCE
    a = saved["chatgpt-plan"]["auth"]
    assert a["type"] == "chatgpt-plan" and a["client_id"] == "oaiapp_test" and a["account"] == "u@example.com" and a["refresh"] == "rt"


def test_plan_sign_in_needs_the_plan_scope(monkeypatch, tmp_path):
    login, *_ = _run_plan(monkeypatch, tmp_path, {"access_token": "at", "refresh_token": "rt", "scope": "openid profile email"})
    assert login.status == "error" and "can't share its ChatGPT plan" in login.error


def test_plan_sign_in_refuses_a_foreign_answer(monkeypatch, tmp_path):
    login, *_ = _run_plan(monkeypatch, tmp_path, {}, back={"code": "c1", "state": "not-ours", "client_id": "oaiapp_test"})
    assert login.status == "error" and "did not match" in login.error


def test_only_the_plan_signs_in_through_another_device():
    async def go():
        try:
            await auth.start("chatgpt", port=40123)
        except ValueError as err:
            return str(err)
        return ""

    assert "another device" in asyncio.run(go())
    assert auth.hand_back("nope", {"code": "x"}) is False


def test_plan_requests_go_to_the_public_api(monkeypatch):
    monkeypatch.setattr(auth.provcfg, "save_creds", lambda *a, **k: None)
    cfg = ProviderConfig(id="chatgpt-plan", name="p", kind="responses", base_url="https://api.openai.com/v1",
                         auth={"type": "chatgpt-plan", "access": "at", "expires": time.time() + 3600, "client_id": "oaiapp_x"})
    base, h = asyncio.run(auth.prepare(cfg))
    assert base == "https://api.openai.com/v1" and h == {"authorization": "Bearer at"}
    p = OpenAIResponsesProvider(cfg)
    body = p.build_body(ChatRequest(model="m", system="be kind", messages=[ChatMessage("system", "a note"), ChatMessage("user", "x")],
                                    max_tokens=100, temperature=0.2))
    assert body["store"] is False and body["stream"] is True and body["instructions"] == "be kind"
    assert "max_output_tokens" not in body and "temperature" not in body
    assert all(i.get("role") != "system" and i.get("role") != "developer" for i in body["input"])  # plan sharing rejects them mid-chat


def test_plan_refresh_uses_the_issued_client(monkeypatch):
    posts = _Posts({"access_token": "new", "refresh_token": "rt2", "expires_in": 3600})
    monkeypatch.setattr(auth.httpx, "AsyncClient", posts)
    cfg = ProviderConfig(id="chatgpt-plan", name="p", kind="responses", base_url=auth.PLAN_RESOURCE, auth={"type": "chatgpt-plan", "refresh": "rt1", "client_id": "oaiapp_x"})
    fresh = asyncio.run(auth._refresh(cfg))
    url, form = posts.seen[0]
    assert form == {"grant_type": "refresh_token", "client_id": "oaiapp_x", "refresh_token": "rt1", "resource": auth.PLAN_RESOURCE}
    assert fresh["access"] == "new" and fresh["refresh"] == "rt2" and fresh["client_id"] == "oaiapp_x"


def test_plan_errors_say_what_to_do():
    used = json.dumps({"error": {"code": "subscription_sharing_usage_limit_exceeded", "message": "x"}})
    assert "chatgpt.com/settings/usage" in sse.error_message(used, 429)
    assert "Go, Plus, Pro or Business" in sse.error_message(json.dumps({"code": "subscription_sharing_user_not_eligible"}))


def test_a_suspended_antigravity_account_is_never_called_again(monkeypatch):
    saved = {}
    monkeypatch.setattr(auth.provcfg, "save_creds", lambda pid, aid, patch: saved.update({pid: patch}))
    from afh.engine.providers.antigravity import AntigravityProvider

    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(403, json={"error": {"code": 403, "message": "This service has been disabled in this account for violation of Terms of "
                                                                        "Service. Please submit an appeal to continue using this product."}})

    cfg = ProviderConfig(id="antigravity", name="Google Antigravity", kind="antigravity", base_url="https://example.invalid",
                         auth={"type": "antigravity", "access": "at", "expires": time.time() + 3600, "project": "p"})
    p = AntigravityProvider(cfg, transport=httpx.MockTransport(handler))

    async def collect():
        return [ev async for ev in p.stream(ChatRequest(model="gemini-x", system="", messages=[ChatMessage("user", "hi")]))]

    first = asyncio.run(collect())
    assert first[-1]["type"] == "error" and "turned Antigravity off" in first[-1]["message"] and not first[-1].get("missing")
    assert cfg.auth.get("blocked") and saved["antigravity"]["auth"]["blocked"]
    n = len(calls)
    again = asyncio.run(collect())
    assert len(calls) == n and "turned Antigravity off" in again[-1]["message"]  # nothing more went to Google


def test_rafiq_may_run_on_antigravity_by_the_users_choice():
    from afh.engine import peers

    class Cfg:
        def __init__(self, catalog, kind):
            self.catalog, self.auth = catalog, {"type": kind}

    class Prov:
        def __init__(self, catalog, kind):
            self.config = Cfg(catalog, kind)

    class Eng:
        providers = {"antigravity": Prov("antigravity", "antigravity"), "kilo": Prov("kilo", "")}

        def default_model(self):
            return {"providerID": "antigravity", "id": "gemini-x"}

        def list_models(self):
            return [{"providerID": "antigravity", "id": "gemini-x"}, {"providerID": "kilo", "id": "paid-one", "cost": {"input": 1}},
                    {"providerID": "kilo", "id": "kilo-auto/free"}]

    e = Eng()
    assert peers._agent_ok(e, {"providerID": "antigravity", "id": "gemini-x"})  # agreed to at sign-in (1.63.1)
    assert peers._agent_ok(e, {"providerID": "kilo", "id": "kilo-auto/free"})
    assert peers._agent_fallback(e) == {"providerID": "antigravity", "id": "gemini-x"}  # AFH's default is fine for it now
