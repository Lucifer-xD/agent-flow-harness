"""Rafiq's way of living with the user (engine/companion.py): rules, quiet hours, learning, quick replies, folding its
endless conversation, health, starting over; and its own line to a server (engine/line.py)."""

import asyncio
import datetime as dt
import json
from pathlib import Path

import pytest

from afh import store
from afh.engine import companion, initiative, line, peers
from afh.engine import permissions as perm


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "AFH_DIR", tmp_path)
    return tmp_path


def test_rules_go_on_top_of_its_full_thread_and_say_why_when_they_block():
    rules = [*perm.rules_for_mode("full"), *companion.gate_rules()]
    assert perm.decide(rules, "shell", ["ls"]) == "allow"
    assert perm.decide(rules, "mcp", ["gmail_search_messages"]) == "allow"
    assert perm.decide(rules, "mcp", ["gmail_send_message"]) == "ask"  # sending asks first by default
    assert perm.decide(rules, "mcp", ["drive_delete_file"]) == "ask"
    assert perm.decide(rules, "mcp", ["shop_checkout"]) == "ask"
    companion.set_settings(None, {"rules": {"send": "block", "shell": "ask", "web": "nonsense"}})
    rules = [*perm.rules_for_mode("full"), *companion.gate_rules()]
    assert perm.decide(rules, "mcp", ["slack_post_message"]) == "deny"
    assert perm.decide(rules, "shell", ["ls"]) == "ask"
    assert companion.settings()["rules"]["web"] == "allow"  # an unknown value is not taken
    said = companion.denied_text("mcp", ["slack_post_message"])
    assert "Send for you" in said and "Never" in said
    assert "Send for you: never" in companion.rules_prompt()


def test_the_gate_uses_its_own_words_for_a_block():
    async def go():
        g = perm.Gate("s", [{"action": "*", "resource": "*", "effect": "deny"}], lambda e: None, {}, lambda r: None)
        g.why_denied = lambda a, r: f"no {a}"
        with pytest.raises(Exception) as err:
            await g.require("shell", ["ls"])
        return str(err.value)

    assert asyncio.run(go()) == "no shell"


def test_quiet_hours_across_midnight_and_the_daily_cap():
    companion.set_settings(None, {"quiet": {"on": True, "from": "23:00", "to": "08:00"}, "cap": 2})
    at = lambda h, m=0: dt.datetime(2026, 12, 5, h, m)  # noqa: E731
    assert companion.quiet_now(at(23, 30)) and companion.quiet_now(at(3)) and not companion.quiet_now(at(8)) and not companion.quiet_now(at(14))
    companion.set_settings(None, {"quiet": {"from": "13:00", "to": "15:00"}})
    assert companion.quiet_now(at(14)) and not companion.quiet_now(at(15))
    companion.set_settings(None, {"quiet": {"on": False}})
    assert companion.may_nudge()
    companion.nudged()
    companion.nudged()
    assert companion.nudges_today() == 2 and not companion.may_nudge()
    assert companion.skip_proactive(peers.CHECKIN_ID) and not companion.skip_proactive(companion.BRIEF_ID)


def test_a_morning_brief_is_a_routine_of_its_own():
    from afh.engine import schedules

    companion.set_settings(None, {"brief": "07:30"})
    job = next(j for j in schedules.load() if j["id"] == companion.BRIEF_ID)
    assert job["time"] == "07:30" and job["target"] == "agent" and job["prompt"].startswith(companion.BRIEF_MARK)
    assert all(r["id"] != companion.BRIEF_ID for r in peers.routines())  # not listed with the user's own routines
    with pytest.raises(ValueError):
        companion.set_settings(None, {"brief": "7am"})
    companion.set_settings(None, {"brief": ""})
    assert not any(j["id"] == companion.BRIEF_ID for j in schedules.load())


class Msgs:
    def __init__(self, text):
        self.text = text

    def recent_messages(self, sid, n):
        return [{"type": "user", "text": self.text}]


class Eng:
    def __init__(self, text=""):
        self.store = Msgs(text)
        self.facts = []

    def read_memory(self, project):
        return "".join(f"- {f}\n" for f in self.facts)

    def set_memory_facts(self, project, items, by="agent"):
        self.facts = list(items)


def test_what_it_learns_by_itself_is_not_sure_until_the_user_says_so():
    e = Eng("I just got back from the gym")
    assert companion.learned(e, "s", "Routine: goes to the gym after work") == "unsure"
    e.store.text = "remember that my sister is called Mona"
    assert companion.learned(e, "s", "Person: sister Mona") == "sure"  # asked to remember: sure at once
    e.store.text = "افتكر إني بشرب القهوة من غير سكر"
    assert companion.learned(e, "s", "Preference: coffee without sugar") == "sure"
    assert list(companion.unsure()) == ["Routine: goes to the gym after work"]
    assert companion.learned(e, "s", "Routine: goes to the gym after work", again=True) == "sure"  # heard again
    assert companion.unsure() == {}
    e.facts = ["About: lives in Cairo", "Lesson: old guess"]
    data = json.loads((store.AFH_DIR / "rafiq.json").read_text())
    data["unsure"] = {"Lesson: old guess": 1, "About: lives in Cairo": 4102444800000}
    (store.AFH_DIR / "rafiq.json").write_text(json.dumps(data))
    assert companion.sweep(e) == 0 and len(e.facts) == 2  # room to spare: a guess stays, marked, for the user to settle
    from afh.engine import memory as memmod

    e.facts += [f"About: filler number {n} about thing {n * 7}" for n in range(memmod.RAFIQ_MAX_FACTS * 3 // 4)]
    assert companion.sweep(e) == 1 and "Lesson: old guess" not in e.facts and "About: lives in Cairo" in e.facts  # nearly full: a month unconfirmed goes
    e.facts = e.facts[:1]
    assert "not sure yet" in companion.learning_prompt(e.facts).lower() and "About: lives in Cairo" in companion.learning_prompt(e.facts)
    assert "- About: lives in Cairo (not sure yet" in companion.memory_prompt(e.facts)
    companion.confirm("About: lives in Cairo")
    assert "About: lives in Cairo" not in companion.learning_prompt(e.facts) and "(not sure yet" not in companion.memory_prompt(e.facts)
    # what the work proved about a project, and what the user decided in their own message, are not guesses
    e.store.text = "خلاص هنمشي من غير سلة مشتريات"
    assert companion.learned(e, "s", "Project: Zeitoun: the landing page is live") == "sure"
    assert companion.learned(e, "s", "Decision (2026-12-07): Zeitoun ships without a cart") == "sure"
    e.store.text = "[Trigger · mail] a mail arrived saying the plan changed"
    assert companion.learned(e, "s", "Decision (2026-12-07): the plan changed") == "unsure"  # not the user's own words


def test_a_fold_learns_only_the_learned_lines_and_as_not_sure():
    e = Eng()
    e.facts = ["About: lives in Cairo"]
    summary = ("## Promises\n- Remind at 9\n\nLearned:\n- About: lives in Cairo\n- Preference: short answers\n"
               "- something without a label\n- Person: Sara is their manager")
    assert companion.take_learned(e, summary) == 2
    assert e.facts == ["About: lives in Cairo", "Preference: short answers", "Person: Sara is their manager"]
    assert set(companion.unsure()) == {"Preference: short answers", "Person: Sara is their manager"}
    # the new areas are learned too, and a line that only repeats one in other words is not added twice
    assert companion.take_learned(e, "Learned:\n- Project: Zeitoun: landing page for the family's olive oil shop\n"
                                     "- Decision (2026-12-07): no cart for now, orders go to WhatsApp\n- Person: Sara is their manager.\n") == 2
    assert e.facts[-2:] == ["Project: Zeitoun: landing page for the family's olive oil shop", "Decision (2026-12-07): no cart for now, orders go to WhatsApp"]
    assert "Project: Zeitoun: landing page for the family's olive oil shop" not in companion.unsure()
    text = companion.memory_prompt(e.facts, "## The projects you run through AFH\n- Zeitoun: …")
    assert text.index("About them:") < text.index("People:") < text.index("Projects:") < text.index("Decisions:") < text.index("## The projects you run")
    assert "In the same turn you learn it" in text and "5 of 200 lines used" in text
    companion.set_settings(None, {"learn": False})
    assert companion.take_learned(e, "Learned:\n- Lesson: x happens") == 0


def test_it_folds_at_the_size_the_user_chose():
    assert companion.fold_budget(1_000_000, 0.8) == 64_000
    companion.set_settings(None, {"memory": "short"})
    assert companion.fold_budget(1_000_000, 0.8) == 32_000
    companion.set_settings(None, {"memory": "long"})
    assert companion.fold_budget(100_000, 0.8) == 80_000  # never above the coding rule


def test_quick_replies_come_off_the_end_of_a_reply():
    assert companion.chips("Want me to book it?\n[chips: Yes | Not now | Show options]") == ("Want me to book it?", ["Yes", "Not now", "Show options"])
    assert companion.chips("No chips here [chips: in the middle] and more") == ("No chips here [chips: in the middle] and more", [])
    assert companion.chips("x [replies: a|b|c|d]")[1] == ["a", "b", "c"]
    b = peers._bubble({"id": "m1", "type": "assistant", "content": [{"type": "text", "text": "Shall I?\n[chips: Yes | No]"}], "time": {"created": 1}})
    assert b["text"] == "Shall I?" and b["chips"] == ["Yes", "No"]


def test_a_fold_and_a_health_note_show_in_its_chat():
    fold = peers._bubble({"id": "c1", "type": "compaction", "text": "notes", "metadata": {"compacted": 40, "learned": 2}, "time": {"created": 5}})
    assert fold["kind"] == "fold" and fold["notes"] == "notes" and fold["learned"] == 2 and "40" in fold["text"]
    h = peers._bubble({"id": "h1", "type": "synthetic", "text": "[Health…]", "metadata": {"notice": "health", "label": "Health · The disk is 96% full."}})
    assert h["kind"] == "health"


def test_health_reads_its_computer():
    h = companion.health()
    assert h["state"] in ("ok", "warn", "bad") and 0 <= h["disk"]["used"] <= 100
    assert companion.describe({"key": "disk", "value": 96}) == "The disk is 96% full."


def test_reset_keeps_where_it_lives(monkeypatch, tmp_path):
    from afh.engine import schedules

    peers._agent_file().write_text(json.dumps({"name": "Nova", "thread": "s1", "lines": [{"id": "line:root@h", "key": "afh_x"}], "servers": [{"host": "root@h"}]}))
    companion.set_settings(None, {"brief": "08:00", "cap": 1})
    (store.AFH_DIR / "triggers.json").write_text("[]")
    ws = peers.workspace()
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "note.txt").write_text("x")
    (store.AFH_DIR / "browser-profile" / "chrome").mkdir(parents=True)

    class Store:
        def list_sessions(self):
            return [{"id": "s1"}, {"id": "s2"}]

        def get_session(self, sid):
            return None

    class E:
        store = Store()
        deleted = []

        def _afh(self, sid):
            return {"origin": "agent"} if sid == "s1" else {}

        def is_running(self, sid):
            return False

        def delete_session(self, sid):
            self.deleted.append(sid)

        def publish(self, ev):
            pass

    e = E()
    asyncio.run(companion.reset_all(e, apps=False))
    assert e.deleted == ["s1"]
    assert json.loads(peers._agent_file().read_text()) == {"servers": [{"host": "root@h"}], "lines": [{"id": "line:root@h", "key": "afh_x"}]}
    assert peers.profile()["name"] == "Rafiq"
    assert not ws.exists() and not (store.AFH_DIR / "browser-profile").exists() and not (store.AFH_DIR / "triggers.json").exists()
    assert companion.settings()["cap"] == initiative.LEVEL_CAP[initiative.DEFAULT_LEVEL]  # unset again: it follows the dial (1.82)
    assert not [j for j in schedules.load() if j.get("target") == "agent"]


def test_a_line_carries_the_rafiq_page_to_the_server(monkeypatch):
    row = line.add("root@203.0.113.7", 22, "afh_secret", "Home server")
    assert row["id"] == "line:root@203.0.113.7" and line.find(row["id"])["key"] == "afh_secret"
    assert "key" not in line.public(row)
    assert line.line_id("me@h", 2222) == "line:me@h:2222"
    seen = []

    async def fake(r, method, path, body=None, timeout=40.0, raw=False):
        seen.append((method, path, body))
        return (b"png", "image/png") if raw else {"messages": [], "ok": True}

    monkeypatch.setattr(line, "request", fake)
    run = asyncio.run
    run(line.agent_call(row, "view", {}))
    run(line.agent_call(row, "send", {"text": "hi"}))
    run(line.agent_call(row, "memory", {"action": "add", "text": "x"}))
    run(line.agent_call(row, "reset", {"what": "browser"}))
    run(line.agent_call(row, "answer", {"decision": "once"}, "r1"))
    got = run(line.agent_call(row, "file", {"path": "a.png"}))
    assert got == {"data": "cG5n", "mime": "image/png"}
    assert [s[:2] for s in seen] == [("GET", "/api/agent/chat"), ("POST", "/api/agent/chat/send"), ("POST", "/api/agent/chat/memory"),
                                     ("POST", "/api/agent/chat/reset"), ("POST", "/api/agent/chat/answer/r1"), ("GET", "/api/agent/file?path=a.png")]
    # peers sends the agent's requests down the line when it lives there
    peers.set_agent(row["id"])
    assert run(peers.agent_call(None, "view")) == {"messages": [], "ok": True}
    line.remove(row["id"])
    with pytest.raises(peers.PeerError):
        run(peers.agent_call(None, "view"))


def test_the_server_scripts_are_the_same_on_the_phone():
    root = Path(__file__).resolve().parents[1]
    for name in ("rafiq-install.sh", "rafiq-pair.sh"):
        assert (root / "app" / "assets" / "rafiq" / name).read_text(encoding="utf-8") == (root / "afh" / "engine" / "data" / name).read_text(encoding="utf-8")
