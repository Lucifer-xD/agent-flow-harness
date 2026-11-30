"""Skills and MCP servers run as slash commands, like any harness: `/skill-name what to do`, `/server what to do`,
`/server:prompt args`. Installed skills stay out of the model's way until one is run (unless the user lets the
model pick them). And skills install from anywhere: a folder, a SKILL.md, a .zip, a link."""

from __future__ import annotations

import asyncio
import io
import sys
import zipfile
from pathlib import Path

import pytest

from afh import store as appstore
from afh.engine import commands as cmdmod
from afh.engine import install as instmod
from afh.engine import mcp as mcpmod
from afh.engine.agents import all_agents

from test_engine_features import FakeProvider, home, make_engine, run_prompt  # noqa: F401 - home is a fixture

SKILL = "---\nname: colors\ndescription: Builds a colour palette from a brand colour\n---\nAlways answer with five hex colours.\n"
DEMO_SERVER = '''
from mcp.server import MCPServer
app = MCPServer("demo")

@app.tool()
def shout(text: str) -> str:
    """Shout a text back in capitals."""
    return text.upper()

@app.prompt()
def review(file: str, focus: str = "bugs") -> str:
    """Review one file."""
    return f"Review {file} and look for {focus}."

app.run()
'''


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))  # no real ~/.claude/skills in these tests
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    p = tmp_path / "proj"
    (p / ".afh" / "skills" / "colorspalette").mkdir(parents=True)
    (p / ".afh" / "skills" / "colorspalette" / "SKILL.md").write_text(SKILL, encoding="utf-8")
    (p / ".afh" / "skills" / "colorspalette" / "palette.py").write_text("print('x')\n", encoding="utf-8")
    return p


def sent(p: FakeProvider, i: int = 0) -> str:
    r = p.requests[i]
    return (r.system or "") + "\n" + "\n".join(m.text for m in r.messages)


def test_a_skill_runs_with_its_name_and_goes_to_the_model_only_then(home, project):
    p = FakeProvider(["Here are five colours.", "ok"])
    e = make_engine(p)
    assert any(c["name"] == "colorspalette" and c["source"] == "skill" for c in e.commands(str(project)))
    s = asyncio.run(run_prompt(e, project, "/colorspalette a palette for a coffee shop"))
    text = sent(p)
    assert "Always answer with five hex colours." in text and "a palette for a coffee shop" in text
    assert "palette.py" in text  # the skill's own files are listed, with its folder
    user = [m for m in e.store.list_messages(s["id"]) if m.get("type") == "user"][0]
    assert user["command"] == {"name": "colorspalette", "args": "a palette for a coffee shop", "source": "skill"}
    # the next message without the command: the skill was loaded once, nothing new is added
    asyncio.run(run_prompt(e, project, "thanks", sid=s["id"]))
    assert sent(p, 1).count("Always answer with five hex colours.") == 1


def test_installed_skills_cost_nothing_until_run(home, project):
    e = make_engine(FakeProvider(["hi"]))
    s = e.create_session(str(project))
    agent = all_agents()[0]
    assert "skill" not in [t.spec.name for t in e.tools_for(s, agent)]
    assert "colorspalette" not in e.system_prompt_for(s, agent)
    p = FakeProvider(["hi"])
    e = make_engine(p)
    asyncio.run(run_prompt(e, project, "hello"))
    assert "five hex colours" not in sent(p) and "colorspalette" not in sent(p)
    # the user can let the model pick them by itself
    appstore.save_settings({"skills": {"modelPicks": True}})
    assert "skill" in [t.spec.name for t in e.tools_for(s, agent)] and "colorspalette" in e.system_prompt_for(s, agent)


def test_a_skill_with_no_words_after_it_still_runs(home, project):
    p = FakeProvider(["done"])
    e = make_engine(p)
    asyncio.run(run_prompt(e, project, "/colorspalette"))
    assert "Use the colors skill." in sent(p) and "five hex colours" in sent(p)


def test_your_own_command_keeps_its_name_over_a_skill(home, project):
    (project / ".afh" / "commands").mkdir(parents=True)
    (project / ".afh" / "commands" / "colorspalette.md").write_text("My own prompt $ARGUMENTS", encoding="utf-8")
    p = FakeProvider(["ok"])
    e = make_engine(p)
    asyncio.run(run_prompt(e, project, "/colorspalette now"))
    assert "My own prompt now" in sent(p) and "five hex colours" not in sent(p)


def test_a_nested_skill_runs_by_its_folder_name():
    from afh.engine.skills import Skill

    def sk(i):
        return Skill(id=i, name=i, description="", path="", dir="", body="", advertise=True, source="x")
    names = [c["name"] for c in cmdmod.skill_commands([sk("synced/4a6600c5-a617_124648bf/pdf"), sk("synced/4a6600c5-a617_124648bf/docx"), sk("a/pptx"), sk("b/pptx")])]
    assert names == ["pdf", "docx", "a:pptx", "b:pptx"]


def test_command_names_and_prompt_arguments():
    assert cmdmod.command_name("frontend/React Tips") == "frontend:react-tips"
    assert cmdmod.command_name("???") is None
    spec = [{"name": "file", "required": True}, {"name": "focus", "required": False}]
    assert cmdmod.prompt_arguments(spec, "a.py security issues") == {"file": "a.py", "focus": "security issues"}
    assert cmdmod.prompt_arguments(spec, "focus=speed file=b.py") == {"file": "b.py", "focus": "speed"}
    assert cmdmod.prompt_arguments([{"name": "q", "required": True}], "what is new today") == {"q": "what is new today"}
    with pytest.raises(ValueError, match="file"):
        cmdmod.prompt_arguments(spec, "")


def test_mcp_server_and_its_prompts_as_commands(home, project, tmp_path):
    srv = tmp_path / "demo_server.py"
    srv.write_text(DEMO_SERVER, encoding="utf-8")

    async def go():
        p = FakeProvider(["shouted", "reviewed"])
        e = make_engine(p)
        e.loop = asyncio.get_running_loop()
        e.mcp = mcpmod.McpManager()
        await e.mcp.start([{"name": "demo", "type": "local", "command": [sys.executable, str(srv)]}])
        try:
            cmds = {c["name"]: c for c in e.commands(str(project))}
            assert cmds["demo"]["source"] == "mcp" and cmds["demo:review"]["source"] == "mcp-prompt"
            assert cmds["demo:review"]["args"] == "<file> [focus]"
            sid = e.create_session(str(project), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
            await e.prompt(sid, "/demo shout hello")
            await e.runs[sid].task
            assert 'MCP server "demo"' in sent(p) and "demo_shout" in sent(p) and "shout hello" in sent(p)
            await e.prompt(sid, "/demo:review app.py speed")
            await e.runs[sid].task
            assert "Review app.py and look for speed." in sent(p, 1)
            with pytest.raises(ValueError, match="Write what to do"):
                await e.prompt(sid, "/demo")
        finally:
            await e.mcp.stop()

    asyncio.run(go())


# ---- installing from anywhere ------------------------------------------------------------------------


def make_skill(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(SKILL.replace("name: colors", f"name: {name}"), encoding="utf-8")
    (folder / "ref.md").write_text("notes\n", encoding="utf-8")
    return folder


def test_install_from_a_folder_a_skill_md_and_a_zip(home, tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    src = make_skill(tmp_path / "src" / "brand-colors", "brand-colors")
    out = asyncio.run(instmod.install_skill(str(src / "SKILL.md"), "global", str(tmp_path)))
    assert [i["name"] for i in out["installed"]] == ["brand-colors"] and (home / "skills" / "brand-colors" / "ref.md").exists()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("pack/one/SKILL.md", SKILL.replace("name: colors", "name: one"))
        zf.writestr("pack/two/SKILL.md", SKILL.replace("name: colors", "name: two"))
    (tmp_path / "pack.zip").write_bytes(buf.getvalue())
    out = asyncio.run(instmod.install_skill(f'"{tmp_path / "pack.zip"}"', "global", str(tmp_path)))  # pasted with quotes
    assert sorted(i["name"] for i in out["installed"]) == ["one", "two"]

    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escape/SKILL.md", SKILL)
    (tmp_path / "evil.zip").write_bytes(evil.getvalue())
    with pytest.raises(RuntimeError, match="unsafe"):
        asyncio.run(instmod.install_skill(str(tmp_path / "evil.zip"), "global", str(tmp_path)))
    with pytest.raises(ValueError, match="not a skill"):
        (tmp_path / "notes.txt").write_text("x")
        asyncio.run(instmod.install_skill(str(tmp_path / "notes.txt"), "global", str(tmp_path)))


def test_install_from_links(home, tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    assert instmod.parse_source("https://raw.githubusercontent.com/acme/skills/main/design/colors/SKILL.md") == {
        "url": "https://github.com/acme/skills.git", "ref": "main", "path": "design/colors", "github": "acme/skills"}
    assert instmod.parse_source("https://example.com/s/colors.zip") == {"zipurl": "https://example.com/s/colors.zip"}
    assert instmod.parse_source("https://example.com/s/SKILL.md") == {"mdurl": "https://example.com/s/SKILL.md"}
    assert instmod.parse_source("https://github.com/acme/skills/tree/main/design")["path"] == "design"

    class Resp:
        def __init__(self, text):
            self.text, self.content = text, text.encode()

    async def fake_download(url):
        return Resp(SKILL if url.endswith(".md") else "not a skill")

    monkeypatch.setattr(instmod, "_download", fake_download)
    out = asyncio.run(instmod.install_skill("https://example.com/s/SKILL.md", "global", str(tmp_path)))
    assert [i["name"] for i in out["installed"]] == ["colors"] and (home / "skills" / "colors" / "SKILL.md").exists()


def test_a_skill_run_before_a_compaction_still_reaches_the_model_after_it():
    from afh.engine.runner import to_chat

    skill = {"type": "system", "text": "SKILL colors: always five hex colours.", "metadata": {"notice": "skill", "instructionSources": ["colors"]}}
    msgs = [{"type": "user", "text": "/colors coffee"}, skill, {"type": "assistant", "content": [{"type": "text", "text": "done"}]},
            {"type": "compaction", "text": "The user asked for a palette."}, {"type": "user", "text": "now a darker one"}]
    texts = [m.text for m in to_chat(msgs)]
    assert texts[0].startswith("Summary of the conversation so far") and "always five hex colours" in texts[2]
    assert sum("always five hex colours" in t for t in texts) == 1 and texts[-1] == "now a darker one"
    # run again after the compaction: it is in the live part already, so it is not repeated
    texts = [m.text for m in to_chat(msgs + [dict(skill)])]
    assert sum("always five hex colours" in t for t in texts) == 1
    # no compaction: nothing is carried
    assert sum("always five hex colours" in m.text for m in to_chat(msgs[:3])) == 1
