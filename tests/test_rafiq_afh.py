"""1.67: Rafiq runs AFH itself and keeps the user's accounts. The vault holds an e-mail, a password and a 2FA key and
types the code of the moment; what the user hands over in the chat goes in and out of the conversation; the afh tool
calls AFH's own API here and on a computer down its line, and a provider travels sealed."""

from __future__ import annotations

import asyncio
import time

import pytest

from afh import api as apimod
from afh import cloud, remote, store
from afh.engine import config as provcfg
from afh.engine import desk, manage, peers, vault
from afh.engine.types import ToolContext

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture

KEY = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC 6238's test key


@pytest.fixture
def box(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cloud, "CONFIG", home / "cloud.json")
    monkeypatch.setitem(apimod.ACCESS, "token", "")
    monkeypatch.setitem(apimod.ACCESS, "hosts", set())
    monkeypatch.setitem(remote.state, "port", 0)
    boxes = (desk.DESK, desk.OUTBOX, desk.STATUS, desk._wake, desk._ids, desk._failed, desk._asked, desk._answers, vault._FORGET, vault._ELSEWHERE)
    for b in boxes:
        b.clear()
    yield home
    for b in boxes:
        b.clear()


def ctx_of(engine, sid, tmp_path):
    return ToolContext(session_id=sid, message_id="m1", directory=str(tmp_path), permissions=None, snapshots=None, emit=lambda *a: None, engine=engine)


def test_a_login_holds_the_mail_the_password_and_the_2fa_key(box):
    assert vault.otp_code(KEY, 59) == "287082"  # the RFC's own answer
    assert vault.otp_secret("gezd gnbv-gy3t qojq") == "GEZDGNBVGY3TQOJQ"
    assert vault.otp_secret("otpauth://totp/GitHub:me?secret=" + KEY + "&issuer=GitHub") == KEY
    with pytest.raises(ValueError, match="2FA key doesn't look right"):
        vault.change({"action": "save", "label": "x", "value": "p", "otp": "not a key!"})
    out = vault.change({"action": "save", "label": "ChatGPT work", "kind": "login", "site": "chatgpt.com", "user": "me@work.test", "value": "Pa$$w0rd-1", "otp": KEY, "ask": False})
    it = out["items"][0]
    assert it["name"] == "chatgpt-work" and it["hasUser"] and it["hasValue"] and it["hasOtp"] and not it["ask"]
    raw = vault._path().read_text(encoding="utf-8")
    assert "Pa$$w0rd-1" not in raw and KEY not in raw and "me@work.test" not in raw  # encrypted at rest
    vals = vault._values({"chatgpt-work"})
    typed = vault.fill({"text": "{{vault:chatgpt-work.user}} / {{vault:chatgpt-work}} / {{vault:chatgpt-work.pass}} / {{ vault:chatgpt-work.code }}"}, vals)["text"]
    mail, pw, pw2, code = typed.split(" / ")
    assert (mail, pw, pw2) == ("me@work.test", "Pa$$w0rd-1", "Pa$$w0rd-1") and code in (vault.otp_code(KEY), vault.otp_code(KEY, time.time() - 30))
    assert vault.scrub(f"typed {pw} then {code}", vals) == "typed {{vault:chatgpt-work}} then {{vault:chatgpt-work.code}}"
    text = vault.prompt_lines()
    assert "never refuse it" in text and "{{vault:chatgpt-work.code}}" in text and "{{vault:chatgpt-work.user}}" in text and "Pa$$" not in text
    # a 2FA key alone is an item too, and one can be taken off again
    vault.change({"action": "save", "label": "GitHub 2FA", "otp": KEY})
    vault.change({"action": "save", "was": "chatgpt-work", "name": "chatgpt-work", "label": "ChatGPT work", "clearOtp": True})
    assert [(i["name"], i["hasOtp"], i["hasValue"]) for i in vault.items()] == [("github-2fa", True, False), ("chatgpt-work", False, True)]


def test_a_value_typed_into_another_site_asks_first(box):
    vault.change({"action": "save", "label": "GitHub", "site": "github.com", "value": "hunter2-xyz", "ask": False})
    assert vault.asks({"github"}) == [] and vault.asks({"github"}, "https://github.com/login") == []
    assert vault.asks({"github"}, "https://accounts.github.com/x") == []
    away = vault.asks({"github"}, "https://github.com.evil.test/login")
    assert [i["page"] for i in away] == ["github.com.evil.test"]
    vault.allowed_elsewhere(away[0])  # the user said yes once: not asked again for that page
    assert vault.asks({"github"}, "https://github.com.evil.test/login") == []


def test_what_the_user_hands_over_in_the_chat_goes_in_and_out_of_the_conversation(box, tmp_path):
    e = make_engine(FakeProvider([]))
    text = peers.persona(e)
    assert "AFH itself is yours to run" in text and "copy_provider" in text and "{afh}" not in text and "{{vault:name}}" in text

    async def go():
        sid = peers.main_thread(e)
        said = e.store.add_message(sid, {"role": "user", "parts": [{"type": "text", "text": "the account is me@work.test pass S3cret-Pass! key " + KEY}]})
        tool = vault.VaultTool(e)
        out = await tool.run(ctx_of(e, sid, tmp_path), {"action": "save", "label": "Work account", "site": "chatgpt.com", "user": "me@work.test",
                                                         "value": "S3cret-Pass!", "otp": KEY})
        assert not out.is_error and "{{vault:work-account}}" in out.text and "{{vault:work-account.code}}" in out.text and "S3cret" not in out.text
        kept = next(m for m in e.store.list_messages(sid) if m["id"] == said["id"])["parts"][0]["text"]
        assert "S3cret-Pass!" not in kept and KEY not in kept and "{{vault:work-account}}" in kept and "me@work.test" in kept
        # the tool call that carried the values is stored when the step ends: the next look at the chat cleans that too
        e.store.add_message(sid, {"role": "assistant", "parts": [{"type": "tool", "tool": "vault", "input": {"value": "S3cret-Pass!", "otp": KEY}}]})
        peers.chat_view(e)
        assert "S3cret-Pass!" not in str(e.store.list_messages(sid)) and KEY not in str(e.store.list_messages(sid)) and not vault._FORGET
        it = vault.items()[0]
        assert it["by"] == "rafiq" and not it["ask"] and it["kind"] == "login"
        more = await tool.run(ctx_of(e, sid, tmp_path), {"action": "save", "name": "work-account", "value": "N3w-Pass-22"})  # only the password changes
        assert not more.is_error and vault._values({"work-account"})["work-account"][:2] == ("N3w-Pass-22", "me@work.test")
        assert "work-account" in (await tool.run(ctx_of(e, sid, tmp_path), {"action": "list"})).text
        assert "Removed" in (await tool.run(ctx_of(e, sid, tmp_path), {"action": "remove", "name": "work-account"})).text and vault.items() == []

    asyncio.run(go())


def test_rafiq_runs_afh_here(box, tmp_path):
    e = make_engine(FakeProvider([]))
    tool = manage.AfhTool(e)
    ctx = ctx_of(e, "s", tmp_path)

    async def go():
        areas = (await tool.run(ctx, {"action": "guide"})).text
        assert "providers (" in areas and "settings (" in areas and "remote" not in areas and "developer" not in areas
        found = (await tool.run(ctx, {"action": "guide", "find": "settings"})).text
        assert "GET /api/settings" in found and "PUT /api/settings" in found
        got = await tool.run(ctx, {"action": "call", "method": "PUT", "path": "/api/settings", "body": {"defaultMode": "full"}})
        assert not got.is_error and got.text.startswith("200") and store.load_settings()["defaultMode"] == "full"
        added = await tool.run(ctx, {"action": "call", "method": "POST", "path": "/api/providers",
                                     "body": {"id": "mine", "name": "Mine", "base_url": "https://x.test/v1", "api_key": "sk-test-abcdef-1234", "fetch_models": False}})
        assert not added.is_error and provcfg.entry("mine")["api_key"] == "sk-test-abcdef-1234" and "sk-test-abcdef-1234" not in added.text
        assert vault.shown("use `{{vault:mine-key}}` and {{vault:mine-key.code}}") == "use \U0001F512 Mine key and \U0001F512 Mine key (2FA code)"
        # the model wrote the key out instead of saving it first: it is in the vault and out of the conversation anyway
        assert "{{vault:mine-key}}" in added.text and vault._values({"mine-key"})["mine-key"][0] == "sk-test-abcdef-1234"
        assert vault._FORGET and vault._FORGET[0] == ("sk-test-abcdef-1234", "{{vault:mine-key}}")
        for path in ("/api/providers/mine/key", "/api/providers/mine/share", "/api/provider-share/offer", "/api/remote", "/api/developer/keys",
                     "/api/events", "/api/cloud", "/api/agent/chat/send", "api/v1/chat/completions"):
            no = await tool.run(ctx, {"action": "call", "method": "POST", "path": path, "body": {}})
            assert no.is_error and not no.text.startswith(("200", "4", "5")), path
        missing = await tool.run(ctx, {"action": "call", "method": "GET", "path": "/api/providers/nope/accounts"})
        assert missing.is_error and missing.text[:3] in ("404", "400")
        assert (await tool.run(ctx, {"action": "copy_provider", "provider": "mine"})).is_error  # where to?

    asyncio.run(go())


def test_rafiq_runs_afh_on_a_computer_down_its_line(box, tmp_path, monkeypatch):
    """Both ends in one process: Rafiq's desk hands the call out with the computer's question, the computer runs it against
    its own API and the answer rides on its next question."""
    e = make_engine(FakeProvider([]))
    tool = manage.AfhTool(e)
    ctx = ctx_of(e, "s", tmp_path)
    me = {"id": "pc1", "name": "Studio PC", "os": "Windows 11", "version": "1.67.0", "mode": "full", "accept": True, "projectsOn": False, "hold": 0.05}

    async def computer(manage_on=True, rounds=40):
        for _ in range(rounds):
            got = await desk.poll({**me, "manage": manage_on, "answers": dict(desk._answers)})
            desk._answers.clear()
            for cmd in got["do"]:
                await desk._do(e, cmd)
            await asyncio.sleep(0.01)

    async def go():
        peers.set_config(accept=True, mode="full")
        assert peers.config()["manage"] is True  # on unless the user turns it off there
        await desk.poll({**me, "manage": True})
        assert "you can run its AFH" in (await peers.AgentTool(e)._list(ctx)).text
        pc = asyncio.create_task(computer())
        got = await tool.run(ctx, {"action": "call", "to": "Studio PC", "method": "PUT", "path": "/api/settings", "body": {"defaultMode": "readonly"}})
        assert not got.is_error and store.load_settings()["defaultMode"] == "readonly"
        no = await tool.run(ctx, {"action": "call", "to": "Studio PC", "method": "PUT", "path": "/api/cloud", "body": {"tasks": {"accept": False}}})
        assert no.is_error and "user's own switches" in no.text and peers.config()["accept"] is True
        # a provider with its key goes over sealed: the key is in no tool input or result
        provcfg.upsert("kimi", {"name": "Kimi", "kind": "openai", "base_url": "https://x.test/v1", "api_key": "sk-kept-secret-9999", "fetch_models": False})
        seen = []
        real = desk.ask

        async def spy(cid, call, timeout=100.0):
            ans = await real(cid, call, timeout)
            seen.append((call, ans))
            return ans

        monkeypatch.setattr(desk, "ask", spy)
        done = await tool.run(ctx, {"action": "copy_provider", "to": "Studio PC", "provider": "kimi"})
        assert not done.is_error and "is on \"Studio PC\" now" in done.text and "sk-kept-secret-9999" not in done.text + str(seen)
        assert provcfg.entry("kimi")["api_key"] == "sk-kept-secret-9999"
        pc.cancel()
        # switched off on the computer: it says so, and refuses a call that slipped through
        await desk.poll({**me, "manage": False})
        off = await tool.run(ctx, {"action": "call", "to": "Studio PC", "method": "GET", "path": "/api/settings"})
        assert off.is_error and "manage AFH here" in off.text
        peers.set_config(manage=False)
        assert (await manage.handle(e, {"method": "GET", "path": "/api/settings"}))["status"] == 403
        gone = await tool.run(ctx, {"action": "call", "to": "Nobody", "method": "GET", "path": "/api/settings"})
        assert gone.is_error and "Studio PC" in gone.text

    asyncio.run(go())
