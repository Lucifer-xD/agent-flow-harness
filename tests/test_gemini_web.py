"""The Gemini (web) lane: Google's stream frames, the model list, the request it sends (a temporary chat with the
whole conversation), tool calls through the text protocol, and Gemini's own sandbox kept out of the work."""

from __future__ import annotations

import asyncio
import json
from urllib.parse import parse_qs

import httpx

from afh.engine import auth, gemini_import
from afh.engine.providers import gemini_web as gw
from afh.engine.types import ChatMessage, ChatRequest, ProviderConfig, ToolSpec
from tests.test_engine_features import home  # noqa: F401  (fixture)

MODEL = "fbb127bbb056c959"


def frame(obj) -> str:
    text = json.dumps(obj)
    return f"{len(text) + 1}\n{text}\n"  # the length counts the newline that ends the marker


def reply_part(text: str, done: bool = False, thought: str = "", tool: str = "") -> list:
    cand = ["rc_1", [text]] + [None] * 6 + [[2 if done else 1]]
    if thought:
        cand += [None] * (37 - len(cand)) + [[[thought]]]
    body = [None, ["c_1", "r_1"], None, None, [cand]]
    if tool:
        body += [None, [None, [tool]]]
    return [["wrb.fr", None, json.dumps(body)]]


def status_reply() -> str:
    data = [None] * 18
    data[14] = 1000
    def row(mid, short, real, label, number):  # the shape Gemini sends (checked live 2026-12-05)
        m = [None] * 20
        m[0], m[1], m[2], m[10], m[11], m[12], m[17], m[19] = mid, short, real, short, label, real, number, real
        return m
    data[15] = [row(MODEL, "4 Hydrogen", "4 Hydrogen", "Everyday help", 1), row("9d8ca3786ebdfbea", "Neon", "4 Neon", "Deeper analysis", 3)]
    data[16] = []
    data[17] = []
    return ")]}'\n\n" + frame([["wrb.fr", "otAQ7b", json.dumps(data), None, None, None, "generic"]])


def config() -> ProviderConfig:
    return ProviderConfig(id="gemini-chat", name="Gemini (web)", kind="gemini-web", base_url="https://gemini.google.com",
                          auth={"type": "gemini-web", "cookies": {"__Secure-1PSID": "x" * 30}, "access": "tok", "bl": "boq_x", "fsid": "1",
                                "lang": "en", "expires": 9e12})


def tools():
    return [ToolSpec("bash", "Run a command", {"type": "object", "properties": {"command": {"type": "string"}}})]


def run(provider, req):
    async def go():
        return [ev async for ev in provider.stream(req)]
    return asyncio.run(go())


def mock(replies: list[str], seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        if "batchexecute" in request.url.path:
            return httpx.Response(200, text=status_reply())
        seen.append(request)
        return httpx.Response(200, text=")]}'\n\n" + replies[min(len(seen) - 1, len(replies) - 1)])
    return httpx.MockTransport(handler)


def patch_prepare(monkeypatch):
    async def prepare(cfg, req=None, force=False):
        return "https://gemini.google.com", {"cookie": "a=b"}
    monkeypatch.setattr(auth, "prepare", prepare)


def test_frames_split_and_keep_the_rest():
    text = ")]}'\n\n" + frame([1, 2]) + frame([["x", "ü😀"]])
    got, rest = gw.frames(text + "12\n[3")
    assert got == [1, 2, ["x", "ü😀"]] and rest.strip() == "12\n[3"


def test_models_from_user_status():
    found, status = gw.parse_models(status_reply())
    assert status == 1000
    assert [m["id"] for m in found] == [MODEL, "9d8ca3786ebdfbea"]
    assert found[0]["name"] == "4 Hydrogen" and found[1]["number"] == 3 and found[0]["cap"] == 1
    assert gw.display_name(found[0]) == "Gemini 4 Hydrogen (Everyday help)" and gw.display_name(found[1]) == "Gemini 4 Neon (Deeper analysis)"
    other = [dict(found[1], id="another-accounts-id")]  # the same model under another Google account
    assert gw.pick_model(other, "9d8ca3786ebdfbea")["id"] == "another-accounts-id"


def test_model_header_and_temporary_request():
    head = json.loads(gw.model_header({"id": MODEL, "number": 3, "cap": 4, "field": 12}, True, "S"))
    assert head[4] == MODEL and head[11] == 4 and head[14] == 3 and head[-2:] == [2, "S"]
    inner = gw.build_inner("hi", "en", 3, False, "T")
    assert len(inner) == 81 and inner[0][0] == "hi" and inner[45] == 1 and inner[79] == 3 and inner[80] == 1 and inner[59] == "T"


def test_reply_streams_text_and_thoughts(monkeypatch):
    patch_prepare(monkeypatch)
    seen: list = []
    body = frame(reply_part("Hel", thought="think")) + frame(reply_part("Hello there", done=True, thought="thinking more"))
    p = gw.GeminiWebProvider(config(), transport=mock([body], seen))
    evs = run(p, ChatRequest(model=MODEL, system="Be brief.", messages=[ChatMessage(role="user", text="hi")]))
    text = "".join(e["text"] for e in evs if e["type"] == "text.delta")
    thought = "".join(e["text"] for e in evs if e["type"] == "reasoning.delta")
    assert text == "Hello there" and thought == "thinking more"
    assert evs[-1] == {"type": "finish", "reason": "stop"}
    form = parse_qs(seen[0].content.decode())
    inner = json.loads(json.loads(form["f.req"][0])[1])
    assert inner[45] == 1 and "Be brief." in inner[0][0] and inner[0][0].rstrip().endswith("hi")
    assert form["at"] == ["tok"] and json.loads(seen[0].headers[gw.MODEL_HEADER])[4] == MODEL


def test_tool_call_becomes_a_tool_event(monkeypatch):
    patch_prepare(monkeypatch)
    seen: list = []
    call = 'Checking.\n<tool_call>\n{"name": "bash", "arguments": {"command": "dir"}}\n</tool_call>'
    p = gw.GeminiWebProvider(config(), transport=mock([frame(reply_part(call, done=True))], seen))
    evs = run(p, ChatRequest(model=MODEL, system="", messages=[ChatMessage(role="user", text="list files")], tools=tools()))
    end = next(e for e in evs if e["type"] == "tool.end")
    assert end["name"] == "bash" and end["input"] == {"command": "dir"}
    assert evs[-1]["reason"] == "tool_calls"
    prompt = json.loads(json.loads(parse_qs(seen[0].content.decode())["f.req"][0])[1])[0][0]
    assert "Harness protocol" in prompt and "native Gemini tool" in prompt and "no code execution" in prompt


def test_own_sandbox_is_stopped_and_sent_back(monkeypatch):
    patch_prepare(monkeypatch)
    seen: list = []
    sandboxed = frame(reply_part("Let me run it.", tool="data_analysis_tool"))
    after = frame(reply_part('<tool_call>\n{"name": "bash", "arguments": {"command": "python x.py"}}\n</tool_call>', done=True))
    p = gw.GeminiWebProvider(config(), transport=mock([sandboxed, after], seen))
    evs = run(p, ChatRequest(model=MODEL, system="", messages=[ChatMessage(role="user", text="run x.py")], tools=tools()))
    assert len(seen) == 2
    second = json.loads(json.loads(parse_qs(seen[1].content.decode())["f.req"][0])[1])[0][0]
    assert "Gemini's own sandbox" in second and "data_analysis_tool" in second
    assert next(e for e in evs if e["type"] == "tool.end")["input"] == {"command": "python x.py"}


def test_generated_image_counts_as_its_own_tool(monkeypatch):
    patch_prepare(monkeypatch)
    seen: list = []
    img = frame(reply_part("Here it is http://googleusercontent.com/image_generation_content/0", done=True))
    ok = frame(reply_part("A cat is a small furry animal.", done=True))
    p = gw.GeminiWebProvider(config(), transport=mock([img, ok], seen))
    evs = run(p, ChatRequest(model=MODEL, system="", messages=[ChatMessage(role="user", text="draw a cat")], tools=tools()))
    assert len(seen) == 2 and "googleusercontent" not in "".join(e.get("text", "") for e in evs if e["type"] == "text.delta")


def test_usage_limit_is_a_429(monkeypatch):
    patch_prepare(monkeypatch)
    seen: list = []
    limit = frame([["wrb.fr", None, None, None, None, [None, None, [[None, [1037]]]]]])
    p = gw.GeminiWebProvider(config(), transport=mock([limit], seen))
    evs = run(p, ChatRequest(model=MODEL, system="", messages=[ChatMessage(role="user", text="hi")]))
    assert evs[-1]["type"] == "error" and evs[-1]["status"] == 429 and "quota" in evs[-1]["message"]


def test_paste_reads_cookie_lines_and_json():
    psid, ts = "g.a000" + "p" * 40, "sidts-" + "t" * 30
    for text in (f"__Secure-1PSID={psid}; __Secure-1PSIDTS={ts}; OSID=o1",
                 f"Cookie: __Secure-1PSID={psid}\n__Secure-1PSIDTS={ts}\nOSID=o1",
                 json.dumps([{"name": "__Secure-1PSID", "value": psid}, {"name": "__Secure-1PSIDTS", "value": ts}, {"name": "OSID", "value": "o1"}])):
        got = gemini_import.parse_paste(text)["cookies"]
        assert got == [["__Secure-1PSID", psid, ".google.com"], ["__Secure-1PSIDTS", ts, ".google.com"], ["OSID", "o1", "gemini.google.com"]]
    assert gemini_import.parse_paste(psid)["cookies"] == [["__Secure-1PSID", psid, ".google.com"]]


def test_cookie_jar_keeps_each_domain():
    jar = auth._gemini_jar([["__Secure-1PSID", "a" * 30, ".google.com"], ["OSID", "o", "gemini.google.com"], ["LSID", "l", "accounts.google.com"],
                            ["SIDCC", "g", ".google.com"], ["SIDCC", "acc", "accounts.google.com"]])
    sent = auth._for_gemini(jar)
    assert sent["OSID"] == "o" and sent["SIDCC"] == "g" and "LSID" not in sent and len(sent["__Secure-1PSID"]) == 30
    assert auth._gemini_jar({"__Secure-1PSID": "b" * 30}).get("__Secure-1PSID") == "b" * 30  # the older {name: value} form


def test_gemini_web_is_a_signed_in_kind():
    assert "gemini-web" in auth.SIGNED_IN and auth.PROVIDERS["gemini-web"]["id"] == "gemini-chat"


def test_dns_fallback_only_for_google_hosts(monkeypatch):
    import socket

    from afh.engine import dns_fallback as dns

    def broken(host, *a, **k):
        if host == "93.184.216.34":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, 443))]
        raise socket.gaierror(11004, "getaddrinfo failed")

    monkeypatch.setattr(dns, "_system", broken)
    monkeypatch.setattr(dns, "_doh", lambda host: ["93.184.216.34"])
    assert dns._getaddrinfo("gemini.google.com", 443)[0][4][0] == "93.184.216.34"
    try:
        dns._getaddrinfo("example.org", 443)
        raise AssertionError("other names must fail as before")
    except socket.gaierror:
        pass


# ---- several Google accounts in one browser (/u/0 … /u/7), and Google's "Verify your account" ----

def gemini_page(email: str) -> str:
    return f'<script>WIZ_global_data = {{"SNlM0e":"at-{email}","cfb2h":"boq_assistant-bard-web-server_1","FdrFJe":"1","TuX5cc":"en","oPEP7c":"{email}"}}</script>'


def browser_with_accounts(emails: list[str]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "gemini.google.com":
            n = int(path.split("/")[2]) if path.startswith("/u/") else 0
            if n < len(emails):
                return httpx.Response(200, text=gemini_page(emails[n]))
            if n == len(emails):  # Google sends a place with no account back to the first one
                return httpx.Response(302, headers={"location": "https://gemini.google.com/app"})
            return httpx.Response(302, headers={"location": "https://accounts.google.com/ServiceLogin?passive=1"})
        return httpx.Response(200, text="<html>sign in</html>")
    return httpx.MockTransport(handler)


def test_every_signed_in_google_account_is_found(monkeypatch):
    monkeypatch.setattr(auth, "_gemini_transport", browser_with_accounts(["a@x.test", "b@x.test", "c@x.test"]))
    found = asyncio.run(auth.gemini_accounts([["__Secure-1PSID", "p" * 30, ".google.com"]], "ua"))
    assert [(g["authuser"], g["account"]) for g in found] == [(0, "a@x.test"), (1, "b@x.test"), (2, "c@x.test")]
    assert found[1]["access"] == "at-b@x.test" and found[1]["jar"]


def test_sign_in_all_or_some_accounts(monkeypatch, home):  # noqa: F811
    from afh.engine import config as provcfg

    monkeypatch.setattr(auth, "_gemini_transport", browser_with_accounts(["a@x.test", "b@x.test", "c@x.test"]))
    creds = {"cookies": [["__Secure-1PSID", "p" * 30, ".google.com"]]}
    out = asyncio.run(auth.import_gemini_web(creds, "all"))
    assert [a["index"] for a in out["accounts"]] == [0, 1, 2]
    accs = provcfg.accounts("gemini-chat")
    assert [a["auth"]["account"] for a in accs] == ["a@x.test", "b@x.test", "c@x.test"]
    assert provcfg.entry("gemini-chat")["active"] == accs[0]["id"]  # the first one is in use, the others wait
    asyncio.run(auth.import_gemini_web(creds, [2]))  # the same account again only renews it
    assert len(provcfg.accounts("gemini-chat")) == 3


def test_each_account_talks_on_its_own_address(monkeypatch):
    cfg = config()
    cfg.auth = cfg.auth | {"authuser": 2, "cookies": {"__Secure-1PSID": "x" * 30}}
    base, headers = asyncio.run(auth.prepare(cfg))
    assert base == "https://gemini.google.com/u/2" and headers["referer"] == "https://gemini.google.com/u/2/"
    assert auth.gemini_path(0) == "" and auth.gemini_path("7") == "/u/7" and auth.gemini_path(9) == ""


VERIFY_BODY = json.dumps({"error": {"code": 403, "message": "Verify your account to continue.", "status": "PERMISSION_DENIED", "details": [
    {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "VALIDATION_REQUIRED", "domain": "cloudcode-pa.googleapis.com",
     "metadata": {"validation_error_message": "Verify your account to continue.", "validation_url_link_text": "Verify your account",
                  "validation_url": "https://accounts.google.com/v3/signin/continue?plt=X&flowName=GlifWebSignIn&authuser",
                  "validation_learn_more_url": "https://support.google.com/accounts?p=al_alert"}}]}})


def test_verify_your_account_gets_a_button():
    from afh.engine.providers.sse import http_error
    from afh.engine.runner import ProviderError as RunError

    ev = http_error(403, VERIFY_BODY)
    assert ev["verify"]["url"].startswith("https://accounts.google.com/v3/signin/continue")
    assert ev["verify"]["learn"] == "https://support.google.com/accounts?p=al_alert" and "verify this account" in ev["message"]
    assert RunError(ev).to_dict()["verify"]["label"] == "Verify your account"
    forged = VERIFY_BODY.replace("https://accounts.google.com/v3", "https://evil.example/v3")
    assert "verify" not in http_error(403, forged)  # only Google's own pages get a button
