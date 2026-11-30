"""Error reports (afh/reports.py): opt-in, scrubbed, only unexpected problems, sent in batches."""

import asyncio
import json
import types

import httpx
import pytest

from afh import reports, store
from afh.engine.providers import sse


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "AFH_DIR", tmp_path)
    monkeypatch.setattr(store, "SETTINGS_PATH", tmp_path / "settings.json")
    for state in (reports._seen, reports._held, reports._crumbs):
        state.clear()
    reports._sent_today.clear()
    return tmp_path


def turn(on):
    store.save_settings({"reports": {"errors": on}})


def queued():
    return reports.pending()


def provider(kind="openai", pid="openai", base="https://api.openai.com/v1"):
    return types.SimpleNamespace(config=types.SimpleNamespace(kind=kind, id=pid, base_url=base))


MODEL = types.SimpleNamespace(id="gpt-6")


def test_off_until_the_user_says_yes(home):
    assert reports.enabled() is None
    reports.provider_error(provider(), MODEL, sse.http_error(500, "boom"))
    assert queued() == []
    turn(True)
    reports.provider_error(provider(), MODEL, sse.http_error(500, "boom"))
    assert len(queued()) == 1
    turn(False)
    assert asyncio.run(reports.send_once()) == 0
    assert queued() == []  # turning it off deletes what was waiting


def test_scrub_removes_what_is_private():
    text = (r"C:\Users\someone\Desktop\shop\pay.py failed for me@example.com with sk-proj-abcdefghijklmnop "
            "Authorization: Bearer abc.def x-goog-api-key=AIzaSyA12345678901234567 "
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig /home/someone/code/app.py "
            "see https://api.openai.com/v1/chat session_token=tok123 cookie: a=b; __Secure-next-auth.session-token=xyz")
    out = reports.scrub(text)
    for secret in ("someone", "shop", "me@example.com", "abcdefghijklmnop", "abc.def", "AIzaSy", "tok123", "a=b", "xyz", "eyJhbGci"):
        assert secret not in out, secret
    assert r"<path>\pay.py" in out and "<path>/app.py" in out
    assert "https://api.openai.com/v1/chat" in out  # addresses that aren't the user's stay readable


@pytest.mark.parametrize("ev", [
    sse.http_error(429, '{"error":{"message":"Rate limit reached"}}'),
    sse.http_error(401, "invalid api key"),
    sse.http_error(402, "payment required"),
    sse.http_error(400, '{"error":{"message":"prompt is too long: 250000 tokens > 200000"}}'),
    sse.http_error(403, '{"error":{"message":"You exceeded your current quota"}}'),
    {"kind": "network", "message": "Couldn't connect to the server"},
    {"kind": "aborted", "message": "Stopped"},
    {"kind": "auth", "message": "Sign in again"},
])
def test_expected_replies_are_never_reported(home, ev):
    turn(True)
    assert reports.expected(ev)
    reports.provider_error(provider(), MODEL, ev)
    assert queued() == []


@pytest.mark.parametrize("ev", [
    sse.http_error(500, '{"error":{"message":"The server had an error","type":"server_error"}}', {"x-request-id": "req_1", "retry-after": "1"}),
    sse.http_error(404, '{"error":{"message":"No endpoints found for qwen/qwen4-coder."}}'),
    sse.stream_error({"type": "error", "error": {"type": "api_error", "message": "Internal server error"}}),
    {"kind": "empty", "status": 200, "message": "The model answered with an empty reply"},
    {"kind": "network", "message": "Couldn't connect securely: certificate verify failed"},
])
def test_odd_replies_are_reported_with_the_details(home, ev):
    turn(True)
    assert not reports.expected(ev)
    reports.provider_error(provider(), MODEL, ev, attempt=2, final=True, elapsed_ms=1234, streamed=False)
    [item] = queued()
    p = item["provider"]
    assert item["kind"] == "provider" and p["host"] == "api.openai.com" and p["model"] == "gpt-6"
    assert p["attempt"] == 2 and p["final"] is True and p["elapsedMs"] == 1234
    assert p["status"] == ev.get("status")
    if ev.get("status") == 500:
        assert p["headers"]["x-request-id"] == "req_1" and "server_error" in p["response"]


def test_local_hosts_and_custom_ids_stay_private(home):
    turn(True)
    reports.learn_provider_ids(["openai"])
    reports.provider_error(provider("openai", "my-secret-box", "http://192.168.1.20:8000/v1"), MODEL, sse.http_error(500, "x"))
    p = queued()[0]["provider"]
    assert p["host"] == "<local>" and p["id"] == ""


def test_the_same_problem_is_grouped_and_capped(home):
    turn(True)
    for _ in range(9):
        reports.provider_error(provider(), MODEL, sse.http_error(500, "boom"))
    items = queued()
    assert len(items) == reports.PER_KIND_HOUR
    assert len({i["fingerprint"] for i in items}) == 1


def test_an_exception_keeps_afh_frames_and_code(home):
    turn(True)
    try:
        sse.http_error(500, None)  # a bug-shaped failure inside AFH's own code
    except TypeError as e:
        reports.exception(e, "test", thread="t1")
    [item] = queued()
    stack = item["exception"]["stack"]
    ours = [f for f in stack if f["file"].startswith("afh/")]
    assert ours and all("code" in f for f in ours)
    assert any(f["file"].startswith("python/json/") for f in stack)
    assert all("code" not in f for f in stack if f["file"].startswith("<path>"))
    assert item["context"] == {"where": "test", "thread": "t1"}


def test_logged_errors_become_reports(home):
    import logging

    turn(True)
    reports.install_logging()
    try:
        {}["missing"]
    except KeyError:
        logging.getLogger("afh.engine.test").exception("it broke")
    logging.getLogger("afh.engine.test").error("no stack, not reported")
    [item] = queued()
    assert item["exception"]["type"] == "KeyError"


def test_crumbs_keep_names_only(home):
    turn(True)
    reports.crumb({"type": "tool.call", "data": {"name": "read_file", "args": {"path": "secret.txt"}}})
    reports.crumb({"type": "message.delta", "data": {"text": "private words"}})
    reports.provider_error(provider(), MODEL, sse.http_error(500, "boom"))
    crumbs = queued()[0]["breadcrumbs"]
    assert crumbs == [{"t": crumbs[0]["t"], "type": "tool.call", "name": "read_file"}]


def test_client_errors_drop_the_browser_prefix(home):
    turn(True)
    reports.client_error({"type": "TypeError", "message": "Uncaught TypeError: x is undefined", "source": "http://127.0.0.1:5000/js/main.js?v=2",
                          "line": 3, "stack": "TypeError: x is undefined\n    at f (http://127.0.0.1:5000/js/main.js:3:1)"})
    [item] = queued()
    assert item["title"] == "TypeError: x is undefined"
    assert item["client"]["source"] == "/js/main.js" and "127.0.0.1" not in json.dumps(item)


def test_send_once_posts_batches_and_empties_the_queue(home, monkeypatch):
    turn(True)
    for n in range(25):
        reports.report("exception", f"problem {n}", f"{n:016x}")
    with open(reports.queue_path(), "a", encoding="utf-8") as fh:  # a crash the desktop shell wrote
        fh.write(json.dumps({"kind": "crash", "what": "backend", "reason": "exited", "exitCode": 1, "title": "The engine stopped"}) + "\n")
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"accepted": len(bodies[-1]["reports"])})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await reports.send_once(client)

    assert asyncio.run(go()) == 26
    assert [len(b["reports"]) for b in bodies] == [20, 6]
    crash = bodies[-1]["reports"][-1]
    assert crash["kind"] == "crash" and crash["crash"]["what"] == "backend" and len(crash["install"]) == 32
    assert queued() == []


def test_send_once_keeps_the_queue_when_the_server_is_down(home):
    turn(True)
    reports.report("exception", "problem", "a" * 16)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503))) as client:
            return await reports.send_once(client)

    assert asyncio.run(go()) == 0
    assert len(queued()) == 1


def test_a_connection_the_other_side_closed_is_not_a_bug(home):
    # The most frequent "bug" from 1.40.4: Windows' event loop logging a closed connection.
    import logging

    turn(True)
    reports.install_logging()
    try:
        raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
    except ConnectionResetError:
        logging.getLogger("asyncio").exception("Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)")
    assert queued() == []
