"""The Google AI plan: AFH drives the user's own Antigravity app and shows what it does as AFH's own thread.

Everything runs against tests/fake_antigravity.py, a stand-in for Antigravity's local service. No network, no real
Antigravity, no sign-in. AFH_ANTIGRAVITY_DATA points at an empty folder, so the user's real Antigravity is never found."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from afh.engine import agapp
from afh.engine.types import ModelInfo, ProviderConfig

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - home is a fixture

FAKE = str(Path(__file__).with_name("fake_antigravity.py"))


@pytest.fixture
def ag(monkeypatch, tmp_path):
    log = tmp_path / "ag-log.jsonl"
    monkeypatch.setenv("AFH_ANTIGRAVITY_LS", FAKE)
    monkeypatch.setenv("AFH_ANTIGRAVITY_DATA", str(tmp_path / "agdata"))
    monkeypatch.setenv("FAKE_AG_LOG", str(log))
    agapp._current, agapp._lock = None, None
    yield log
    agapp.stop_service()
    agapp._current, agapp._lock = None, None


def engine_with_antigravity():
    e = make_engine(FakeProvider([]))
    e.providers["antigravity-app"] = agapp.AntigravityAppProvider(ProviderConfig(id="antigravity-app", name="Antigravity app", kind="antigravity-app", base_url=""))
    e.models["antigravity-app"] = [ModelInfo(id="gemini-4-hydrogen", name="Gemini 4 Hydrogen", context=1_048_576, output=65_536, tools=True, variants=["low", "high"])]
    return e


def calls(log: Path, method: str | None = None) -> list[dict]:
    got = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return [x["data"]["body"] for x in got if x["kind"] == "call" and (method is None or x["data"]["method"] == method)]


async def answer_cards(e, decision="once"):
    seen = set()
    while True:
        for rid, req in list(e.pending.items()):
            if rid not in seen:
                seen.add(rid)
                req.reply(decision, None)
        await asyncio.sleep(0.01)


async def run(e, project, text, mode="ask", sid=None, decision="once", variant=None):
    e.loop = asyncio.get_running_loop()
    if sid is None:
        model = {"providerID": "antigravity-app", "id": "gemini-4-hydrogen", **({"variant": variant} if variant else {})}
        sid = e.create_session(str(project), model=model, mode=mode)["id"]
    helper = asyncio.create_task(answer_cards(e, decision))
    try:
        await e.prompt(sid, text)
        await asyncio.wait_for(e.runs[sid].task, 30)
    finally:
        helper.cancel()
    return sid


def assistant(e, sid):
    return [m for m in e.store.list_messages(sid) if m.get("type") == "assistant"]


def test_models_are_one_per_model_with_its_efforts():
    from fake_antigravity import MODELS

    got, quota = agapp.group_models(MODELS)
    assert [m["id"] for m in got] == ["gemini-4-hydrogen"]  # the disabled model and the editor's own model are left out
    h = got[0]
    assert h["name"] == "Gemini 4 Hydrogen" and h["efforts"] == ["low", "high"] and h["default"] == "high"
    assert h["ids"] == {"high": "gemini-4-hydrogen-high", "low": "gemini-4-hydrogen-low"}
    info = agapp.model_info(h)
    assert info.variants == ["low", "high"] and info.context == 1048576 and "image" in info.input
    assert quota["gemini-4-hydrogen"]["left"] == 0.4 and agapp.quota_line(quota) == "40% left"


def test_a_turn_shows_as_an_afh_thread(home, ag, tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_antigravity()
    sid = asyncio.run(run(e, project, "hello"))

    # a conversation in the thread's own folder, asking before every action, on the model and effort picked
    start = calls(ag, "StartCascade")[0]
    assert start["source"] == agapp.SOURCE and start["workspaceUris"] == [agapp.folder_uri(str(project))]
    assert calls(ag, "UpdateConversationAnnotations")[0]["annotations"]["permissionPreset"] == agapp.ASK_FIRST
    sent = calls(ag, "SendUserCascadeMessage")[0]
    assert sent["items"][0]["text"] == "hello"
    assert sent["cascadeConfig"]["plannerConfig"]["planModel"] == "MODEL_PLACEHOLDER_M525"  # Hydrogen at its default effort

    msgs = assistant(e, sid)
    assert len(msgs) == 1 and msgs[0]["via"] == "antigravity"
    assert msgs[0]["content"][0]["text"] == "Hello from Hydrogen."
    deltas = "".join(ev["data"]["delta"] for ev in e.events if ev["type"] == "session.text.delta")
    assert deltas == "Hello from Hydrogen."  # streamed as it grew, nothing twice
    assert msgs[0]["tokens"]["input"] == 200
    meta = e._afh(sid)["antigravity"]
    assert meta["cascade"] and meta["running"] is False and meta["directory"] == str(project)
    assert any(ev["type"] == "session.execution.succeeded" for ev in e.events)

    # the next message goes into the same conversation, with only the new words, at the effort picked now
    asyncio.run(run(e, project, "hello", sid=sid))
    assert len(calls(ag, "StartCascade")) == 1
    assert calls(ag, "SendUserCascadeMessage")[1]["items"][0]["text"] == "hello"
    assert len(assistant(e, sid)) == 2


def test_the_effort_picked_is_the_model_sent(home, ag, tmp_path):
    e = engine_with_antigravity()
    asyncio.run(run(e, tmp_path, "hello", variant="low"))
    assert calls(ag, "SendUserCascadeMessage")[0]["cascadeConfig"]["plannerConfig"]["planModel"] == "MODEL_PLACEHOLDER_M527"


def test_a_command_meets_the_threads_rules(home, ag, tmp_path):
    e = engine_with_antigravity()
    sid = asyncio.run(run(e, tmp_path, "run echo hi"))
    asked = [ev for ev in e.events if ev["type"] == "permission.asked"]
    assert asked and asked[0]["data"]["action"] == "shell" and asked[0]["data"]["resources"] == ["echo hi"]
    answer = calls(ag, "HandleCascadeUserInteraction")[0]["interaction"]
    assert answer["permission"] == {"allow": True, "scope": "PERMISSION_SCOPE_ONCE"} and answer["trajectoryId"].startswith("traj-")
    msgs = assistant(e, sid)
    tool = msgs[0]["content"][-1]
    assert tool["type"] == "tool" and tool["name"] == "shell" and tool["state"]["input"]["command"] == "echo hi"
    assert tool["state"]["status"] == "completed" and tool["state"]["content"][0]["text"].strip() == "hi"
    assert msgs[-1]["content"][0]["text"] == "It printed hi."
    # thinking shows as thinking
    assert msgs[0]["content"][0]["type"] == "reasoning" and msgs[0]["content"][0]["text"] == "Plan it."


def test_a_refused_command_is_not_run(home, ag, tmp_path):
    e = engine_with_antigravity()
    sid = asyncio.run(run(e, tmp_path, "run rm -rf x", decision="reject"))
    answer = calls(ag, "HandleCascadeUserInteraction")[0]["interaction"]["permission"]
    assert answer["allow"] is False and answer["userDenyInstruction"]
    tool = assistant(e, sid)[0]["content"][-1]
    assert tool["state"]["status"] == "error" and tool["state"]["metadata"].get("rejected")
    assert assistant(e, sid)[-1]["content"][0]["text"] == "Okay, I won't."


def test_full_access_answers_without_a_card(home, ag, tmp_path):
    e = engine_with_antigravity()
    asyncio.run(run(e, tmp_path, "run echo hi", mode="bypass"))
    assert not [ev for ev in e.events if ev["type"] == "permission.asked"]
    assert calls(ag, "HandleCascadeUserInteraction")[0]["interaction"]["permission"]["allow"] is True


def test_a_written_file_has_its_diff_and_undo(home, ag, tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_antigravity()
    sid = asyncio.run(run(e, project, "write note.txt"))
    assert (project / "note.txt").read_text(encoding="utf-8") == "hi from antigravity\n"
    asked = [ev for ev in e.events if ev["type"] == "permission.asked"]
    assert asked[0]["data"]["action"] == "edit"
    tool = assistant(e, sid)[0]["content"][-1]
    assert tool["name"] == "write" and tool["state"]["input"]["path"].endswith("note.txt")
    assert tool["state"]["status"] == "completed" and tool["state"]["metadata"]["files"][0]["status"] == "added"


def test_an_error_ends_the_run_in_its_own_words(home, ag, tmp_path):
    e = engine_with_antigravity()
    asyncio.run(run(e, tmp_path, "fail"))
    failed = [ev for ev in e.events if ev["type"] == "session.execution.failed"]
    assert failed and "Quota reached" in failed[0]["data"]["error"]["message"]


def test_stop_cancels_the_work_in_antigravity(home, ag, tmp_path):
    e = engine_with_antigravity()

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "antigravity-app", "id": "gemini-4-hydrogen"}, mode="bypass")["id"]
        await e.prompt(sid, "slow")
        for _ in range(200):
            if any(ev["type"] == "session.tool.called" for ev in e.events):
                break
            await asyncio.sleep(0.05)
        e.interrupt(sid)
        await asyncio.wait_for(asyncio.shield(e.runs[sid].task) if sid in e.runs else asyncio.sleep(0), 10)
        return sid

    asyncio.run(go())
    assert calls(ag, "CancelCascade")
    assert any(ev["type"] == "session.execution.interrupted" for ev in e.events)


def test_closing_afh_does_not_stop_antigravity(home, ag, tmp_path):
    e = engine_with_antigravity()

    async def go():
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "antigravity-app", "id": "gemini-4-hydrogen"}, mode="bypass")["id"]
        await e.prompt(sid, "slow")
        for _ in range(200):
            if any(ev["type"] == "session.tool.called" for ev in e.events):
                break
            await asyncio.sleep(0.05)
        run_ = e.runs[sid]
        assert run_.keeps() and run_.detach()  # what AFH does when it closes
        await asyncio.sleep(0.3)
        assert sid not in e.runs and e._afh(sid)["antigravity"]["running"] is True
        assert not calls(ag, "CancelCascade")  # Antigravity was left working
        agapp._current = None  # a new AFH finds the service again from its file
        back = agapp.reattach_all(e)
        assert back == [sid]
        await asyncio.wait_for(e.runs[sid].task, 30)
        return sid

    sid = asyncio.run(go())
    msgs = assistant(e, sid)
    tools = [p for m in msgs for p in m["content"] if p.get("type") == "tool"]
    assert len(tools) == 1 and tools[0]["state"]["status"] == "completed"  # the card it had, finished, not a second one
    assert msgs[-1]["content"][0]["text"] == "Finished the slow one."
    notes = [m for m in e.store.list_messages(sid) if (m.get("metadata") or {}).get("notice") == "resume"]
    assert len(notes) == 1
    assert len(calls(ag, "SendUserCascadeMessage")) == 1  # coming back sends nothing


def test_not_installed_and_not_signed_in(home, monkeypatch, tmp_path):
    monkeypatch.delenv("AFH_ANTIGRAVITY_LS", raising=False)
    monkeypatch.setenv("AFH_ANTIGRAVITY_DIR", str(tmp_path / "nowhere"))
    st = asyncio.run(agapp.status())
    assert st["installed"] is False and st["download"].startswith("https://antigravity.google")


def test_status_reads_the_sign_in_and_the_quota(home, ag):
    st = asyncio.run(agapp.status())
    assert st["installed"] and st["signedIn"] and st["models"] == 1 and st["quota"]["gemini-4-hydrogen"]["left"] == 0.4


def test_the_model_list_is_each_devices_own():
    from afh.engine import sync

    assert "antigravity-app" in sync.OWN_LIST


def test_the_window_comes_before_afhs_own_copy(home, ag, tmp_path):
    """With Antigravity's window open, AFH talks to the window's service: there Antigravity asks before it acts."""
    import os

    d = Path(os.environ["AFH_ANTIGRAVITY_DATA"]) / "daemon"
    d.mkdir(parents=True)
    (d / "hub_1.json").write_text(json.dumps({"pid": os.getppid(), "httpPort": 1111, "csrfToken": "w"}), encoding="utf-8")
    agapp._state_file().write_text(json.dumps({"pid": os.getpid(), "port": 2222, "token": "m"}), encoding="utf-8")
    try:
        found = agapp._found_services()
        assert [(s.port, s.own) for s in found] == [(1111, False), (2222, True)]
    finally:
        agapp._state_file().unlink()


def test_a_share_code_never_carries_the_sign_in(home):
    from afh.engine import config as provcfg, share

    provcfg.add_account("antigravity-app", {"auth": {"type": "antigravity-app", "via": "antigravity-app"}},
                        {"name": "Antigravity app", "kind": "antigravity-app", "base_url": "", "catalog": "antigravity-app"}, label="Google AI plan", activate=True)
    out = share.bundle("antigravity-app")
    assert out["secrets"] is False and "accounts" not in out["provider"] and out["provider"]["kind"] == "antigravity-app"


def test_a_pause_after_a_command_does_not_end_the_turn(home, ag, tmp_path):
    """Antigravity's run reads idle for a moment between a command and its reply: the turn waits for the reply."""
    project = tmp_path / "proj"
    project.mkdir()
    e = engine_with_antigravity()
    sid = asyncio.run(run(e, project, "gap echo hi", mode="full"))
    texts = [p.get("text") for m in assistant(e, sid) for p in m["content"] if p.get("type") == "text"]
    assert "Answered after a pause." in texts
