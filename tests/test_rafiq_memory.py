"""1.68: Rafiq's memory and the way it talks to AFH. Every line of its memory has an area (projects, decisions and
goals among them), the same thing said twice is one line, a look back now and then catches what the user said that
never reached the memory, AFH keeps the list of the projects it runs for it, a brief is laid out from its parts, and a
report comes back with the brief's own checks beside it."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from afh import cloud
from afh.engine import companion, desk, peers
from afh.engine import memory as memmod
from afh.engine.memory import MemoryTool
from afh.engine.types import ToolContext, new_id, now_ms

from test_engine_features import FakeProvider, home, make_engine  # noqa: F401 - `home` is a fixture


@pytest.fixture
def desk_home(home, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(cloud, "CONFIG", home / "cloud.json")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "user"))
    (tmp_path / "user" / "Desktop").mkdir(parents=True)
    boxes = (desk.DESK, desk.OUTBOX, desk.STATUS, desk._wake, desk._ids, desk._failed)
    for box in boxes:
        box.clear()
    yield home
    for box in boxes:
        box.clear()


def ctx_of(engine, sid, tmp_path):
    return ToolContext(session_id=sid, message_id="m1", directory=str(tmp_path), permissions=None, snapshots=None, emit=lambda *a: None, engine=engine)


def say(engine, sid, who, text):
    if who == "user":
        m = {"id": new_id("msg"), "type": "user", "text": text, "time": {"created": now_ms()}}
    else:
        m = {"id": new_id("msg"), "type": "assistant", "content": [{"type": "text", "text": text}], "time": {"created": now_ms()}}
    engine.store.add_message(sid, m)
    return m["id"]


def test_every_line_has_an_area_and_the_same_thing_is_never_written_twice(desk_home, tmp_path):
    e = make_engine(FakeProvider([]))
    e.default_model = lambda: {"providerID": "fake", "id": "m"}

    async def go():
        sid = peers.main_thread(e)
        tool, ctx = MemoryTool(e), ctx_of(e, sid, tmp_path)
        say(e, sid, "user", "remember that I build with Fable on high effort")
        bare = await tool.run(ctx, {"action": "add", "text": "builds with Fable on high effort"})
        assert bare.is_error and "Project:" in bare.text and "Decision:" in bare.text
        ok = await tool.run(ctx, {"action": "add", "text": "Preference: builds with Fable on high effort"})
        assert not ok.is_error and "every later message" in ok.text
        await tool.run(ctx, {"action": "add", "text": "Project: Zeitoun: landing page for the family's olive oil shop, Arabic first"})
        dated = await tool.run(ctx, {"action": "add", "text": "Decision (2026-12-07): Zeitoun takes orders on WhatsApp, no cart, because the shop is small"})
        assert not dated.is_error and memmod.label_of("Decision (2026-12-07): x y") == "Decision"
        # the same fact in other words brings the line up to date instead of adding a second one
        again = await tool.run(ctx, {"action": "add", "text": "Project: Zeitoun: a landing page for the family's olive oil shop (Arabic first)"})
        assert "already had a line" in again.text
        facts = peers.memory_facts(e)
        assert facts == ["Preference: builds with Fable on high effort",
                         "Project: Zeitoun: a landing page for the family's olive oil shop (Arabic first)",
                         "Decision (2026-12-07): Zeitoun takes orders on WhatsApp, no cart, because the shop is small"]
        assert companion.unsure() == {}  # asked to remember, a project's fact, the user's own decision: none is a guess
        # its memory is far larger than a project's, and it reads it under its areas, not as "Project memory"
        e.set_memory_facts(str(peers.workspace()), [f"About: fact number {n} about thing {n * 7} and place {n * 13}" for n in range(memmod.MAX_FACTS + 5)], by="user")
        more = await tool.run(ctx, {"action": "add", "text": "Goal: launch Zeitoun before 2027-01-01"})
        assert not more.is_error and len(peers.memory_facts(e)) == memmod.MAX_FACTS + 6
        s = e.store.get_session(sid)
        system = e.system_prompt_for(s, e.agent_for(s))
        assert "# Your memory" in system and "Goals:\n- Goal: launch Zeitoun before 2027-01-01" in system and "# Project memory" not in system
        assert f"{memmod.MAX_FACTS + 6} of {memmod.RAFIQ_MAX_FACTS} lines used" in system
        # a project's thread keeps the small memory and needs no labels
        other = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        plain = await tool.run(ctx_of(e, other, tmp_path), {"action": "add", "text": "Tests run with pytest -q"})
        assert not plain.is_error

    asyncio.run(go())


def test_a_look_back_keeps_what_the_user_said_and_never_reached_the_memory(desk_home, tmp_path):
    e = make_engine(FakeProvider(["ANSWER: ADD About: works as a pharmacist in Tanta\nREPLACE About: lives in Cairo => About: lives in Giza since 2026-12\n"
                                  "ADD something with no area\nADD Person: Mona is their sister", "ANSWER: NOTHING"]))
    e.default_model = lambda: {"providerID": "fake", "id": "m"}

    async def go():
        sid = peers.main_thread(e)
        e.set_memory_facts(str(peers.workspace()), ["About: lives in Cairo", "Person: Mona is their sister."], by="user")
        assert await companion.reflect(e) == []  # nothing said yet
        say(e, sid, "user", "أنا صيدلي في طنطا على فكرة")
        say(e, sid, "agent", "تمام يا دكتور")
        say(e, sid, "user", "[Trigger · mail] A mail says the user lives in Paris")  # not the user's words: never shown to the look back
        say(e, sid, "user", "ونقلت الجيزة الشهر ده")
        assert await companion.reflect(e) == []  # two messages of theirs: not due yet
        added = await companion.reflect(e, force=True)
        assert added == ["About: works as a pharmacist in Tanta", "About: lives in Giza since 2026-12"]
        asked = e.providers["fake"].requests[-1]
        assert "Paris" not in asked.messages[0].text and "طنطا" in asked.messages[0].text and "- About: lives in Cairo" in asked.messages[0].text
        assert peers.memory_facts(e) == ["About: lives in Giza since 2026-12", "Person: Mona is their sister.", "About: works as a pharmacist in Tanta"]
        assert set(companion.unsure()) == set(added)  # found by a look back: not sure until the user confirms
        notes = [m for m in e.store.list_messages(sid) if (m.get("metadata") or {}).get("notice") == "memory"]
        assert len(notes) == 1 and notes[0]["metadata"]["label"].startswith("Noted · About: works as a pharmacist in Tanta")
        assert "memory" in [b.get("kind") for b in peers.chat_view(e)["messages"] if b.get("role") == "note"]
        assert await companion.reflect(e, force=True) == []  # nothing new was said since
        for n in range(companion.REFLECT_EVERY):
            say(e, sid, "user", f"رسالة رقم {n}")
        assert await companion.reflect(e) == [] and len(e.providers["fake"].requests) == 2  # due by count: asked, and nothing was worth keeping
        companion.set_settings(None, {"learn": False})
        say(e, sid, "user", "حاجة جديدة")
        assert await companion.reflect(e, force=True) == [] and len(e.providers["fake"].requests) == 2  # learning off: no look back

    asyncio.run(go())


def test_a_brief_is_laid_out_from_its_parts_and_the_report_meets_its_checks(desk_home, monkeypatch, tmp_path):
    e = make_engine(FakeProvider(["**Done**: index.html\n**Checked**: 1. opened, no errors\n**Open it**: index.html\n**Not done**: Nothing", "Accepted."]))
    e.default_model = lambda: {"providerID": "fake", "id": "m"}
    monkeypatch.setattr(peers, "POLL", 0.02)

    async def allowed(*a, **k):
        return None

    monkeypatch.setattr(peers, "_allowed", allowed)

    async def go():
        e.loop = asyncio.get_running_loop()
        tool = peers.AgentTool(e)
        rafiq = peers.main_thread(e)
        ctx = ctx_of(e, rafiq, tmp_path)
        thin = await tool.run(ctx, {"action": "send", "to": "here", "task": "Build a landing page for Zeitoun.", "new_project": "Zeitoun", "model": "default"})
        assert thin.is_error and "`done_when`" in thin.text
        sent = await tool.run(ctx, {"action": "send", "to": "here", "task": "Build a landing page for Zeitoun.", "new_project": "Zeitoun", "model": "fake/m",
                                    "context": "Zeitoun is the family's  olive oil shop in Alexandria. Nothing exists yet.",
                                    "details": ["Name: Zeitoun", "Colours: olive green and cream"], "requirements": ["Arabic first, right to left"],
                                    "limits": ["No frameworks"], "done_when": ["index.html opens in a browser with no console errors", "The three sections show"],
                                    "wait": 5})
        assert not sent.is_error
        tid = sent.metadata["task"]
        brief = e.providers["fake"].requests[0].messages[0].text
        assert brief == ("Build a landing page for Zeitoun.\n\n**Context**\nZeitoun is the family's olive oil shop in Alexandria. Nothing exists yet.\n\n"
                         "**Details**\n- Name: Zeitoun\n- Colours: olive green and cream\n\n**Requirements**\n- Arabic first, right to left\n\n"
                         "**Limits**\n- No frameworks\n\n**Done when**\n1. index.html opens in a browser with no console errors\n2. The three sections show")
        managed = e.providers["fake"].requests[0].system
        assert "**Checked**: one line for each point of the brief's last list" in managed and "go by what you find" in managed
        # the report comes back with the brief's own checks beside it, and the memory step named
        assert "**Checked**: 1. opened, no errors" in sent.text
        assert "Your done-when lines were:\n1. index.html opens in a browser with no console errors\n2. The three sections show\n" in sent.text
        assert "bring this project's lines in your memory up to date" in sent.text and f"(id {tid})" in sent.text
        # AFH keeps the list of the projects it runs: where each lives and how its last session ended
        row = peers.find(tid)
        assert row["checks"] == ["index.html opens in a browser with no console errors", "The three sections show"] and row["model"] == "fake/m"
        listing = peers.projects_prompt(e)
        where = e.store.get_session(tid)["location"]["directory"]
        assert "## The projects you run through AFH" in listing and f"- Zeitoun: on your own machine, in {where}. 1 session; the last" in listing
        assert f"(id {tid}), finished on " in listing and ", on fake/m." in listing
        assert listing in peers.persona(e)

    asyncio.run(go())


def test_what_the_user_tells_it_is_kept_even_when_the_model_forgot_to(desk_home, tmp_path):
    e = make_engine(FakeProvider(["ANSWER: ADD About: goes by Omar, a programmer who works at night | ADD Person: Karim is their partner at the shop and keeps the books"]))  # on one line, as small models answer
    e.default_model = lambda: {"providerID": "fake", "id": "m"}

    async def go():
        sid = peers.main_thread(e)
        say(e, sid, "user", "open the browser and look at the weather for tomorrow, thanks a lot")
        say(e, sid, "agent", "Sunny.")
        assert not companion.untold(e, sid)  # an errand tells nothing about them
        say(e, sid, "user", "I am Omar, a programmer who works at night, and my partner Karim keeps the books at the shop")
        told = {"id": new_id("msg"), "type": "assistant", "time": {"created": now_ms()},
                "content": [{"type": "tool", "id": "t1", "name": "memory", "state": {"status": "completed"}}, {"type": "text", "text": "Noted."}]}
        e.store.add_message(sid, told)
        assert not companion.untold(e, sid)  # it wrote it down itself: nothing to do
        say(e, sid, "user", "أنا عمر، بشتغل مبرمج بالليل، وشريكي كريم هو اللي ماسك حسابات المحل")
        say(e, sid, "agent", "حفظت.")  # it says so, and called nothing
        assert companion.untold(e, sid)
        await companion.after_turn(e, sid)
        assert peers.memory_facts(e) == ["About: goes by Omar, a programmer who works at night", "Person: Karim is their partner at the shop and keeps the books"]
        assert companion.unsure() == {}  # the user's own words, a moment ago: sure
        assert len(e.providers["fake"].requests) == 1
        await companion.after_turn(e, sid)  # the same turn again: already looked at
        assert len(e.providers["fake"].requests) == 1
        many = await MemoryTool(e).run(ctx_of(e, sid, tmp_path), {"action": "add", "text": "About: Omar owns a coffee shop. Karim keeps the books. He likes short answers."})
        assert many.is_error and "One fact a line" in many.text

    asyncio.run(go())


class Asked:
    """A user who answers AFH's own question the same way every time."""

    def __init__(self, answer):
        self.answer, self.cards = answer, []

    async def ask_user(self, action, metadata):
        self.cards.append(metadata)
        return "allow", None, [{"selected": [self.answer]}]


def test_a_model_the_user_never_named_is_put_to_them_by_afh_before_anything_starts(desk_home, monkeypatch, tmp_path):
    e = make_engine(FakeProvider(["**Done**: x\n**Checked**: 1. ok\n**Open it**: x\n**Not done**: Nothing", "Accepted."]))
    e.default_model = lambda: {"providerID": "fake", "id": "m"}
    monkeypatch.setattr(peers, "POLL", 0.02)

    async def allowed(*a, **k):
        return None

    monkeypatch.setattr(peers, "_allowed", allowed)

    async def go():
        e.loop = asyncio.get_running_loop()
        tool = peers.AgentTool(e)
        rafiq = peers.main_thread(e)
        work = {"action": "send", "to": "here", "task": "Build a landing page for Zeitoun.", "new_project": "Zeitoun", "model": "default", "done_when": ["It opens"]}

        def ctx(gate):
            return ToolContext(session_id=rafiq, message_id="m1", directory=str(tmp_path), permissions=gate, snapshots=None, emit=lambda *a: None, engine=e)

        say(e, rafiq, "user", "we decided today that the shop's site is one page, Arabic only")  # told, not asked: and no model named
        assert not peers.user_chose(e, rafiq, "default", []) and not peers.user_chose(e, rafiq, "fake/m", [])
        no = Asked(peers.DONT_START)
        held = await tool.run(ctx(no), dict(work))
        assert held.is_error and "said not to start" in held.text and peers.sent(e, rafiq) == []
        card = no.cards[0]
        assert card["title"] == "Before AFH starts" and "wants to start a session in AFH (Zeitoun)" in card["questions"][0]["question"]
        labels = [o["label"] for o in card["questions"][0]["options"]]
        assert labels[0] == peers.ITS_DEFAULT and labels[-1] == peers.DONT_START  # the agent's pick first, a way out last
        yes = Asked(peers.ITS_DEFAULT)
        sent = await tool.run(ctx(yes), {**work, "wait": 5})
        assert not sent.is_error and len(yes.cards) == 1 and len(peers.sent(e, rafiq)) == 1
        again = Asked(peers.DONT_START)
        more = await tool.run(ctx(again), {**work, "new_project": "Zeitoun-2", "wait": 5})
        assert not more.is_error and again.cards == []  # the choice they just made stands for this chat
        # named by the user in their own words, or kept as a standing preference: nothing to ask
        say(e, rafiq, "user", "build it with fake/m please")
        assert peers.user_chose(e, rafiq, "fake/m", [])
        e.set_memory_facts(str(peers.workspace()), ["Preference: builds with Sonnet on high effort"], by="user")
        assert peers.user_chose(e, rafiq, "anthropic/claude-sonnet-5-5", [{"ref": "anthropic/claude-sonnet-5-5", "name": "Claude Sonnet 5.5"}])
        assert not peers.user_chose(e, rafiq, "openai/gpt-6", [{"ref": "openai/gpt-6", "name": "GPT-6"}])

    asyncio.run(go())
