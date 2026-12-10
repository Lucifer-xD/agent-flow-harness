"""A password the user types never reaches a model: it goes into the vault first and the message keeps its reference."""

from __future__ import annotations

import asyncio
import json
import sys

from afh import store as appstore
from afh.engine import vault

from tests.test_engine_features import FakeProvider, home, make_engine, notices, run_prompt, text_of, tool_results  # noqa: F401

PW = "Zx9kLm2pQ7"


def _py(code: str) -> str:
    return ("& " if sys.platform == "win32" else "") + f'"{sys.executable}" -c "{code}"'


def test_arabic_words_and_pasted_pairs_are_found():
    assert vault.found(f"الباسورد {PW}") == [(PW, "password")]
    assert vault.found(f"كلمة السر بتاعي: {PW}") == [(PW, "password")]
    assert vault.found(f"buyer@example.com:{PW}") == [(PW, "password")]
    # words about a password, an address with a port, a repository: none of them is a secret
    assert vault.found("الباسورد موجود في الملف") == []
    assert vault.found("الباسورد المطلوب123 مش معايا") == []
    assert vault.found("git@github.com:owner/repo.git") == []
    assert vault.found("root@server.local:8080") == []


def test_one_mail_and_one_password_are_kept_as_an_account(home, tmp_path):  # noqa: F811
    project = str(tmp_path / "shop")
    text, names = vault.keep(f"log in with buyer@example.com, password: {PW}", project, by="you", logins=True)
    assert names == ["shop-account"] and PW not in text and "{{vault:shop-account}}" in text and "buyer@example.com" in text
    it = vault.items()[0]
    assert it["kind"] == "login" and it["hasUser"] and it["by"] == "you"
    assert vault._values({"shop-account"})["shop-account"][:2] == (PW, "buyer@example.com")
    # two addresses: nobody can say whose password it is, so it stays a password
    _, other = vault.keep(f"a@example.com or b@example.com, password: {PW}x9", project, logins=True)
    assert other == ["shop-password"]


def test_a_typed_password_never_reaches_the_model_and_still_works(home, tmp_path):  # noqa: F811
    p = FakeProvider([[("shell", {"command": _py("print(len('{{vault:shop-account}}'), '{{vault:shop-account}}')")})], "Logged in."])
    e = make_engine(p)
    project = tmp_path / "shop"
    project.mkdir()

    async def go():
        return await run_prompt(e, project, f"سجل دخول في الموقع بالاكونت buyer@example.com والباسورد {PW}")

    s = asyncio.run(go())
    said = next(m for m in e.store.list_messages(s["id"]) if m["type"] == "user")
    assert PW not in said["text"] and "{{vault:shop-account}}" in said["text"] and said["metadata"]["vault"] == ["shop-account"]
    # nothing that was sent to the model, in any request, holds the value
    sent = json.dumps([[getattr(m, "__dict__", m) for m in r.messages] for r in p.requests], default=str, ensure_ascii=False) + "".join(r.system for r in p.requests)
    assert PW not in sent and "{{vault:shop-account}}" in sent
    # the command ran with the real value (its length is the password's), and the value was taken out of what came back
    out = text_of(tool_results(e, s["id"])[0])
    assert out.split()[0] == str(len(PW)) and PW not in out
    assert next(ev for ev in e.events if ev["type"] == "session.inbox.enqueued")["data"]["item"]["payload"]["vault"] == ["shop-account"]
    assert PW not in json.dumps(e.events, default=str, ensure_ascii=False)


def test_the_switch_leaves_messages_as_typed(home, tmp_path):  # noqa: F811
    e = make_engine(FakeProvider(["ok"]))

    async def go():
        return await run_prompt(e, tmp_path, f"password: {PW}", agent={"vaultCatch": False})

    s = asyncio.run(go())
    assert PW in next(m for m in e.store.list_messages(s["id"]) if m["type"] == "user")["text"] and vault.items() == []


def test_the_threads_are_told_to_take_an_account_and_keep_it_out_of_files():
    rules = vault.THREAD_RULES
    assert "Do not refuse it" in rules and "environment variables" in rules and "$env:SITE_PASS" in rules
    assert appstore.DEFAULT_SETTINGS["agent"]["vaultCatch"] is True
