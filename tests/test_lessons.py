"""1.68: the book of mistakes. A correction Rafiq sends back to a session carries its lesson into that project's
.afh/lessons.md, a model corrected in its own thread saves one itself, every later thread of the project reads them
in its prompt, and the same mistake caught again is counted, not written twice."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from afh import api as apimod
from afh import cloud
from afh.engine import desk, lessons, peers
from afh.engine.memory import MemoryTool
from afh.engine.types import ToolContext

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


def test_the_book_counts_a_mistake_made_again_and_keeps_the_users_notes(tmp_path):
    project = str(tmp_path)
    first, new = lessons.add(project, "Run the build before reporting done.", by="Rafiq")
    assert new and first["times"] == 1 and first["by"] == "Rafiq"
    again, new = lessons.add(project, "run the build before reporting DONE")
    assert not new and again["times"] == 2 and len(lessons.read(project)) == 1
    lessons.add(project, "Never edit the generated files in dist/; change the sources in src/.")
    path = lessons.path_for(project)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Lessons") and "<!-- x2 · " in text and "· Rafiq -->" in text
    path.write_text(text + "\nA note of my own.\n- Mine: use pnpm, never npm\n", encoding="utf-8")  # the user edits the file by hand
    assert [i["text"] for i in lessons.read(project)][-1] == "Mine: use pnpm, never npm"
    kept = lessons.set_texts(project, ["Run the build before reporting done.", "Mine: use pnpm, never npm", "  ", "mine: use pnpm, never npm"])
    assert [(i["text"], i["times"]) for i in kept] == [("Run the build before reporting done.", 2), ("Mine: use pnpm, never npm", 1)]
    assert "A note of my own." in path.read_text(encoding="utf-8")
    assert lessons.add(project, "short")[0] is None  # not a rule
    section = lessons.prompt_section(project)
    assert "Do not make any of them again" in section and "- Run the build before reporting done. (caught 2 times)" in section and "x2" not in section
    assert "No mistakes on record" in lessons.prompt_section(str(tmp_path / "other"))
    for n in range(60):  # a full book drops the oldest of the least repeated, never the one caught twice
        lessons.add(project, f"Rule number {n} about thing {n * 7} and place {n * 13}")
    left = lessons.read(project)
    assert len(left) == lessons.MAX_LESSONS and left[0]["times"] == 2 and left[-1]["text"].startswith("Rule number 59")


def test_a_correction_from_rafiq_becomes_a_lesson_every_later_session_reads(desk_home, monkeypatch, tmp_path):
    e = make_engine(FakeProvider(["Built it. Not tested.", "Tested now: it opens.", "A second session's answer."]))
    e.default_model = lambda: {"providerID": "fake", "id": "m"}
    monkeypatch.setattr(peers, "POLL", 0.02)
    monkeypatch.setattr(peers, "profile", lambda: {"name": "Nova", "thread": "", "model": {"providerID": "fake", "id": "m"}})

    async def allowed(*a, **k):
        return None

    monkeypatch.setattr(peers, "_allowed", allowed)

    async def go():
        e.loop = asyncio.get_running_loop()
        seen = []
        was = e.publish
        e.publish = lambda ev: (seen.append(ev), was(ev))[1]
        tool = peers.AgentTool(e)
        rafiq = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full", origin="agent")["id"]
        ctx = ctx_of(e, rafiq, tmp_path)
        sent = await tool.run(ctx, {"action": "send", "to": "here", "task": "Build the site.", "new_project": "shop", "model": "default", "wait": 5, "done_when": ["It opens in a browser."]})
        tid = sent.metadata["task"]
        project = e.store.get_session(tid)["location"]["directory"]
        assert "No mistakes on record" in e.providers["fake"].requests[0].system
        back = await tool.run(ctx, {"action": "reply", "id": tid, "text": "You did not open the page. Open it and tell me what you see.",
                                    "lesson": "Open the page in a browser before reporting that it works.", "wait": 5})
        assert "Tested now" in back.text
        book = lessons.read(project)
        assert [(i["text"], i["by"]) for i in book] == [("Open the page in a browser before reporting that it works.", "Nova")]
        # the corrected session reads it from its very next step, and so does a new session in the project, on any model
        assert "- Open the page in a browser before reporting that it works." in e.providers["fake"].requests[1].system
        other = e.create_session(project, model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        await e.prompt(other, "Add a contact page.")
        await e.wait(other) if hasattr(e, "wait") else await asyncio.sleep(0.5)
        assert "- Open the page in a browser before reporting that it works." in e.providers["fake"].requests[-1].system
        # Rafiq's own conversation shows what was learned, and does not carry the book in its own prompt
        notes = [b for b in peers.chat_view(e)["messages"] if b.get("kind") == "lesson"] if peers.main_thread(e, create=False) == rafiq else None
        stored = [m for m in e.store.list_messages(rafiq) if (m.get("metadata") or {}).get("notice") == "lesson"]
        assert stored and stored[0]["metadata"]["label"] == "Lesson · Open the page in a browser before reporting that it works."
        assert notes is None or notes
        assert any(ev.get("type") == "project.lessons.updated" and ev["data"]["new"] and ev["data"]["directory"] == project for ev in seen)
        # a model corrected by the user in its own thread saves the rule itself
        mem = MemoryTool(e)
        saved = await mem.run(ctx_of(e, other, tmp_path), {"action": "lesson", "text": "Keep every page's title under 60 characters."})
        assert not saved.is_error and len(lessons.read(project)) == 2
        twice = await mem.run(ctx_of(e, other, tmp_path), {"action": "lesson", "text": "keep every page's title under 60 characters"})
        assert "caught 2 times" in twice.text and len(lessons.read(project)) == 2
        refused = await mem.run(ctx, {"action": "lesson", "text": "Rafiq's own chat keeps no book of its own."})
        assert refused.is_error

    asyncio.run(go())


def test_a_lesson_travels_with_the_correction_to_another_computer(desk_home, tmp_path):
    e = make_engine(FakeProvider(["Done.", "Fixed."]))
    e.default_model = lambda: {"providerID": "fake", "id": "m"}

    async def go():
        e.loop = asyncio.get_running_loop()
        peers.set_config(accept=True, mode="full")
        peer = {"id": "pc_other", "name": "Server"}
        v = await peers.start_task(e, peer, {"task": "Write the report.", "title": "Report"})
        for _ in range(100):
            if not e.is_running(v["id"]):
                break
            await asyncio.sleep(0.05)
        await peers.task_message(e, peer, v["id"], "The totals are wrong: add them up again.", None, None, "Check every total by adding it up again before the report goes out.")
        project = e.memory_project(v["id"])
        assert [i["text"] for i in lessons.read(project)] == ["Check every total by adding it up again before the report goes out."]

    asyncio.run(go())


def test_the_app_reads_and_edits_the_book(desk_home, tmp_path):
    project = str(tmp_path)
    assert apimod.get_lessons(project)["items"] == []
    out = apimod.set_lessons({"directory": project, "add": "Write commit messages in English."})
    assert [i["text"] for i in out["items"]] == ["Write commit messages in English."] and out["items"][0]["by"] == "you"
    out = apimod.set_lessons({"directory": project, "lessons": ["Write commit messages in English.", "Never push to main without the tests."]})
    assert len(out["items"]) == 2 and out["path"].endswith("lessons.md")
    assert apimod.set_lessons({"directory": project, "lessons": []})["items"] == []
