"""Signing in to ChatGPT (chat) / Gemini (web) inside the agent's own browser (afh/engine/browser_signin.py): the user
signs in on the site through the live view, AFH reads the login the browser then holds."""

from __future__ import annotations

import asyncio

import pytest

from afh.engine import auth as provider_auth
from afh.engine import browser_signin, device, peers
from afh.engine.tools import browser as br


class Tab(br.Tab):
    def __init__(self, cookies=None, ua="Mozilla/5.0 (X11; Linux x86_64) Chrome/140.0 Safari/537.36"):
        super().__init__()
        self.sent: list[tuple[str, dict]] = []
        self.cookies = cookies or []
        self.ua = ua

    async def send(self, method, params=None, timeout=30):
        self.sent.append((method, params or {}))
        if method == "Network.getCookies":
            return {"cookies": self.cookies}
        if method == "Runtime.evaluate":
            return {"result": {"value": self.ua}}
        return {}


class Engine:
    def __init__(self):
        self.reloaded = 0
        self.refreshed: list[str] = []
        self.events: list[dict] = []

    def reload_providers(self):
        self.reloaded += 1

    async def refresh_models(self, pid):
        self.refreshed.append(pid)

    def publish(self, e):
        self.events.append(e)

    def is_running(self, sid):
        return False


@pytest.fixture
def agent(monkeypatch):
    for box in (device.PAUSED, device.HANDED):
        box.clear()
    home = {"tab": Tab()}
    monkeypatch.setattr(peers, "main_thread", lambda engine, create=True: "s_agent")
    monkeypatch.setattr(peers, "_browser_tab", lambda sid: home["tab"])
    yield home
    br.LAST_URL.pop("s_agent", None)
    for box in (device.PAUSED, device.HANDED):
        box.clear()


def test_start_opens_the_sites_sign_in_page_and_hands_the_wheel_to_the_user(agent):
    st = asyncio.run(device.control(Engine(), {"op": "signin", "provider": "gemini-chat"}))
    assert ("Page.navigate", {"url": browser_signin.SITES["gemini-chat"]}) in agent["tab"].sent
    assert st["control"] is True and "s_agent" in device.PAUSED  # the agent waits while the user signs in
    with pytest.raises(ValueError):
        asyncio.run(device.control(Engine(), {"op": "signin", "provider": "openai"}))  # only the two website logins


def test_signed_in_before_the_login_exists_says_so_and_keeps_the_wheel(agent):
    device.PAUSED.add("s_agent")
    got = asyncio.run(device.control(Engine(), {"op": "signed-in", "provider": "chatgpt-chat"}))
    assert got["ok"] is False and "Not signed in to ChatGPT yet" in got["error"]
    assert "s_agent" in device.PAUSED


def test_a_chatgpt_login_in_the_browser_becomes_the_provider(agent, monkeypatch):
    agent["tab"].cookies = [{"name": "__Secure-next-auth.session-token.0", "value": "a" * 30},
                            {"name": "__Secure-next-auth.session-token.1", "value": "b" * 10},
                            {"name": "oai-did", "value": "dev-1"}, {"name": "_ga", "value": "x"}]
    seen = {}

    async def fake_import(creds):
        seen.update(creds)
        return {"account": "me@example.com", "plan": "plus", "secret": "never returned"}

    monkeypatch.setattr(provider_auth, "import_chatgpt_web", fake_import)
    device.PAUSED.add("s_agent")
    eng = Engine()
    got = asyncio.run(device.control(eng, {"op": "signed-in", "provider": "chatgpt-chat"}))
    assert got == {"ok": True, "provider": "chatgpt-chat", "account": "me@example.com", "plan": "plus", "warning": ""}
    assert seen["session_token"] == "a" * 30 + "b" * 10 and seen["device_id"] == "dev-1" and seen["ua"].startswith("Mozilla")
    assert eng.reloaded == 1 and eng.refreshed == ["chatgpt-chat"] and "s_agent" not in device.PAUSED  # the agent gets its browser back


def test_a_google_login_becomes_gemini_with_every_account_and_a_headless_agent_is_not_passed_on(agent, monkeypatch):
    agent["tab"].cookies = [{"name": "__Secure-1PSID", "value": "p" * 40, "domain": ".google.com"},
                            {"name": "__Secure-1PSIDTS", "value": "t" * 30, "domain": ".google.com"},
                            {"name": "other", "value": "x", "domain": ".example.com"}]
    agent["tab"].ua = "Mozilla/5.0 HeadlessChrome/140.0"
    seen = {}

    async def fake_import(creds, pick):
        seen.update(creds, pick=pick)
        return {"account": "me@mail.example", "accounts": [{"index": 0, "account": "me@mail.example"}]}

    monkeypatch.setattr(provider_auth, "import_gemini_web", fake_import)
    got = asyncio.run(browser_signin.finish(Engine(), "s_agent", "gemini-chat"))
    assert got["ok"] is True and got["accounts"][0]["index"] == 0
    assert seen["pick"] == "all" and "ua" not in seen
    assert [c[0] for c in seen["cookies"]] == ["__Secure-1PSID", "__Secure-1PSIDTS"]


def test_a_server_with_no_screen_opens_the_sign_in_in_a_window_on_xvfb(monkeypatch):
    m = br.BrowserManager()
    monkeypatch.setattr(br.sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(br.shutil, "which", lambda name: None)
    assert m.screenless() and not m.can_window()
    with pytest.raises(br.ToolError, match="xvfb"):
        asyncio.run(m._screen())
    monkeypatch.setenv("DISPLAY", ":0")
    assert asyncio.run(m._screen()) == {} and m.can_window()
