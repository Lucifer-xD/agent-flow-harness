"""Rafiq's board (peers.board): his day in one place, read by Today and Tasks on every screen. One queue of what waits
for the user whatever asked, what he works on now, what comes next, what is finished, and the files he made."""

from __future__ import annotations

from pathlib import Path

import pytest

from afh import cloud
from afh.engine import companion, peers, robotcheck
from afh.engine.types import new_id, now_ms

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture


@pytest.fixture
def rafiq(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cloud, "CONFIG", home / "cloud.json")
    e = make_engine(FakeProvider([]))
    e.default_model = lambda: {"providerID": "fake", "id": "m"}
    return e


def user(e, sid, text):
    e.store.add_message(sid, {"id": new_id("msg"), "type": "user", "text": text, "time": {"created": now_ms()}})


def agent(e, sid, text="", parts=()):
    content = [*parts, *([{"type": "text", "text": text}] if text else [])]
    e.store.add_message(sid, {"id": new_id("msg"), "type": "assistant", "content": content, "time": {"created": now_ms()}})


def wrote(path, status="completed"):
    return {"type": "tool", "name": "write", "state": {"status": status, "input": {"path": str(path), "content": "x"}}}


def test_an_empty_day_is_an_empty_board_and_looking_creates_nothing(rafiq):
    b = peers.chat_view(rafiq)["board"]
    assert (b["queue"], b["working"], b["done"], b["made"]) == ([], [], [], [])
    assert peers.main_thread(rafiq, create=False) in ("", None)


def test_files_he_wrote_are_what_he_made_newest_first_each_once_and_only_while_they_exist(rafiq):
    sid = peers.main_thread(rafiq)
    desk = peers.workspace()
    desk.mkdir(parents=True, exist_ok=True)
    (desk / "plan.md").write_text("one", encoding="utf-8")
    (desk / "sheet.csv").write_text("a,b", encoding="utf-8")
    user(rafiq, sid, "write me a plan")
    agent(rafiq, sid, "Here.", [wrote("plan.md"), wrote(desk / "gone.txt"), wrote(desk / "refused.md", "error")])
    agent(rafiq, sid, "And the sheet, and the plan again.", [wrote(desk / "sheet.csv"), wrote(desk / "plan.md")])
    made = peers.chat_view(rafiq)["board"]["made"]
    assert [m["name"] for m in made] == ["plan.md", "sheet.csv"]
    assert made[0]["path"] == str(desk / "plan.md") and made[0]["size"] == 3 and made[1]["ext"] == "csv"


def test_sessions_he_handed_off_stand_under_working_waiting_or_done(rafiq, monkeypatch):
    sid = peers.main_thread(rafiq)
    rows = [{"id": "t1", "title": "Build the shop page", "state": "working", "steps": 4, "doing": "edit", "sent": 10, "via": "self"},
            {"id": "t2", "title": "Deploy", "name": "Server", "state": "waiting", "waiting": [{"action": "shell", "resources": ["git push"]}], "sent": 20, "via": "relay"},
            {"id": "t3", "title": "Fix the tests", "name": "Laptop", "state": "done", "answer": "All 40 pass now.", "ended": 30, "sent": 5, "via": "relay"},
            {"id": "t4", "title": "Old one", "name": "Laptop", "state": "failed", "error": "No model", "ended": 25, "sent": 4, "via": "relay"}]
    monkeypatch.setattr(peers, "sent", lambda engine, s: rows if s == sid else [])
    b = peers.chat_view(rafiq)["board"]
    assert [(w["id"], w["where"], w["steps"]) for w in b["working"]] == [("job:t1", "his own computer", 4)]
    assert [(q["kind"], q["job"], q["detail"]) for q in b["queue"]] == [("session", "t2", "shell: git push")]
    assert [(d["id"], d["state"], d["text"]) for d in b["done"]] == [("job:t3", "done", "All 40 pass now."), ("job:t4", "failed", "No model")]
    assert [(m["kind"], m["job"]) for m in b["made"]] == [("report", "t3")]  # a report that came back is his work; a failure is not


def test_what_waits_for_the_user_is_one_queue_whatever_asked(rafiq, monkeypatch):
    sid = peers.main_thread(rafiq)
    user(rafiq, sid, "book the table")

    class Req:
        def __init__(self, rid, action, resources=(), metadata=None):
            self.id, self.session_id, self.action, self.resources, self.metadata = rid, sid, action, list(resources), metadata or {}

    rafiq.pending["p1"] = Req("p1", "question", metadata={"questions": [{"question": "Which evening?", "options": [{"label": "Friday"}, {"label": "Saturday"}]}]})
    rafiq.pending["p2"] = Req("p2", "shell", ["curl example.com"])
    rafiq.pending["px"] = type("Other", (), {"id": "px", "session_id": "another", "action": "shell", "resources": [], "metadata": {}})()
    monkeypatch.setattr(robotcheck, "view", lambda s: {"site": "shop.example", "kind": "captcha"} if s == sid else None)
    monkeypatch.setattr(companion, "unsure", lambda: {"Person: Sara is the designer": 1})
    monkeypatch.setattr(peers, "memory_facts", lambda engine: ["Person: Sara is the designer", "About: likes tea"])
    try:
        q = peers.chat_view(rafiq)["board"]["queue"]
    finally:
        rafiq.pending.clear()
    assert [(x["kind"], x["id"]) for x in q] == [("question", "ask:p1"), ("step", "ask:p2"), ("check", "check:shop.example"), ("fact", "fact:Person: Sara is the designer")]
    assert q[0]["title"] == "Which evening?" and [o["label"] for o in q[0]["questions"][0]["options"]] == ["Friday", "Saturday"]
    assert q[1]["rid"] == "p2" and q[1]["detail"] == "curl example.com"


def test_a_routine_that_ran_is_done_with_what_he_said_and_the_next_ones_are_in_order(rafiq, monkeypatch):
    sid = peers.main_thread(rafiq)
    user(rafiq, sid, peers.ROUTINE_MARK + "Morning mail]\n\nRead my mail and tell me what matters.")
    agent(rafiq, sid, "Two mails matter: Sara's draft and the invoice.")
    monkeypatch.setattr(peers, "routines", lambda: [{"id": "r2", "name": "Evening", "enabled": True, "nextRun": 2000, "when": "every day at 20:00"},
                                                     {"id": "r1", "name": "Morning mail", "enabled": True, "nextRun": 1000, "when": "every day at 08:00"},
                                                     {"id": "r3", "name": "Off", "enabled": False, "nextRun": None, "when": "every day at 12:00"}])
    b = peers.chat_view(rafiq)["board"]
    assert [(d["kind"], d["title"], d["text"]) for d in b["done"]] == [("routine", "Morning mail", "Two mails matter: Sara's draft and the invoice.")]
    assert [n["title"] for n in b["next"]] == ["Morning mail", "Evening"]
