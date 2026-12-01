"""Plugins (1.41): the manifest, the host's lifecycle and clean-up, every seam a plugin can use in a run
(tools, wraps, commands, hooks, agents, providers, skills, shell hooks, MCP, routes), install with
approval of the files, the crash guard, safe mode, and the example plugins themselves."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from afh import __version__
from afh import store as appstore
from afh.engine import agents as agentsmod
from afh.engine import hooks as hooksmod
from afh.engine import skills as skillsmod
from afh.engine.plugins import HOST, folder_hash
from afh.engine.plugins import host as hostmod
from afh.engine.plugins import installer
from afh.engine.plugins import manifest as mf
from afh.engine.types import ProviderConfig, ToolResult

from test_engine_features import FakeProvider, home, make_engine, notices, run_prompt, text_of, tool_results  # noqa: F401 - home is a fixture

EXAMPLES = Path(__file__).resolve().parent.parent / "plugins" / "examples"


@pytest.fixture
def plugs(home, monkeypatch):
    """A clean plugin host over the scratch AFH home."""
    monkeypatch.delenv("AFH_SAFE_MODE", raising=False)
    HOST.__init__()
    yield home / "plugins"
    for p in list(HOST.plugins.values()):
        hostmod._purge_modules(p.id)
    HOST.__init__()


def make(root: Path, pid: str, backend: str | None = None, **manifest) -> Path:
    d = root / pid
    d.mkdir(parents=True, exist_ok=True)
    m = {"id": pid, "name": pid.title(), "version": "1.0.0", **manifest}
    if backend is not None:
        (d / "backend.py").write_text(backend, encoding="utf-8")
        m["backend"] = "backend.py"
    (d / mf.FILE).write_text(json.dumps(m), encoding="utf-8")
    return d


def enable(*ids: str) -> None:
    appstore.save_settings({"plugins": {"enabled": {i: True for i in ids}}})


def link(pid: str, folder: Path) -> None:
    cur = dict(appstore.load_settings().get("plugins") or {})
    cur["dev"] = {**(cur.get("dev") or {}), pid: str(folder)}
    appstore.replace_setting("plugins", cur)


# ---- the manifest ---------------------------------------------------------------------------------


def test_manifest_checks_what_a_person_can_fix(tmp_path):
    with pytest.raises(mf.ManifestError, match="id"):
        mf.validate({"id": "Bad Id", "name": "x"}, tmp_path)
    with pytest.raises(mf.ManifestError, match="name"):
        mf.validate({"id": "ok"}, tmp_path)
    with pytest.raises(mf.ManifestError, match="outside"):
        mf.validate({"id": "ok", "name": "Ok", "backend": "../evil.py"}, tmp_path)
    with pytest.raises(mf.ManifestError, match="not found"):
        mf.validate({"id": "ok", "name": "Ok", "backend": "missing.py"}, tmp_path)
    with pytest.raises(mf.ManifestError, match="colors"):
        mf.validate({"id": "ok", "name": "Ok", "contributes": {"themes": [{"id": "tt", "accent": "#ffffff", "colors": {"bg": "#000000"}}]}}, tmp_path)
    with pytest.raises(mf.ManifestError, match="AFH's own"):
        mf.validate({"id": "ok", "name": "Ok", "contributes": {"interfaces": [{"id": "onyx"}]}}, tmp_path)
    with pytest.raises(mf.ManifestError, match="prompt"):
        mf.validate({"id": "ok", "name": "Ok", "contributes": {"commands": [{"name": "x"}]}}, tmp_path)
    m = mf.validate({"id": "ok", "name": "Ok", "permissions": ["shell", "made-up"], "settings": [{"key": "level", "type": "select", "options": ["a", "b"]}]}, tmp_path)
    assert m["permissions"] == ["shell"] and m["settings"][0]["options"] == ["a", "b"] and m["contributes"]["themes"] == []


@pytest.mark.parametrize("spec,version,ok", [
    ("", "1.41.0", True), (">=1.41.0", "1.41.0", True), (">=1.41.0", "1.40.5", False), (">=1.41 <2", "1.99.0", True),
    (">=1.41 <2", "2.0.0", False), ("^1.41.0", "1.50.1", True), ("^1.41.0", "2.0.0", False), ("~1.41.0", "1.41.9", True),
    ("~1.41.0", "1.42.0", False), ("1.41.x", "1.41.3", True), ("1.41.x", "1.42.0", False),
])
def test_version_ranges(spec, version, ok):
    assert mf.version_ok(spec, version) is ok


def test_every_example_plugin_is_valid_and_fits_this_version():
    ids = sorted(d.name for d in EXAMPLES.iterdir() if d.is_dir())
    assert ids == ["glacier-theme", "guard-rails", "pomodoro", "run-timer", "scratchpad", "zen"]
    for d in EXAMPLES.iterdir():
        m = mf.load(d)
        assert m["id"] == d.name and mf.version_ok(m["afh"], __version__), d.name
        assert m["description"] and mf.summary(m)


# ---- lifecycle -----------------------------------------------------------------------------------

BACKEND = '''
import json
STATE = {"unloaded": 0}

def activate(afh):
    @afh.tool("count_words", "Count words", {"type": "object", "properties": {"text": {"type": "string"}}})
    async def count(ctx, input):
        return f"{len(input['text'].split())} words in {ctx.directory and 'the project'}"

    @afh.command("hello", "Say hello")
    async def hello(args, info):
        return {"reply": "Hello " + (args or "there")}

    @afh.command("ask", "Send a prompt")
    def ask(args, info):
        return "Please " + args

    afh.command("standup", "Standup", prompt="Write a standup about $ARGUMENTS")

    @afh.hook("system_prompt")
    def sp(text, info):
        return text + "\\nPLUGIN RULE: answer in rhyme."

    @afh.hook("request")
    def req(r, info):
        r.temperature = 0.25

    @afh.hook("message")
    def msg(text, info):
        return text.replace("colour", "color")

    @afh.on("session.execution.*")
    def seen(ev):
        afh.publish("seen", kind=ev["type"])

    afh.on_unload(lambda: STATE.__setitem__("unloaded", STATE["unloaded"] + 1))
'''


def test_activate_registers_and_deactivate_removes_everything(plugs):
    async def go():
        make(plugs, "words", BACKEND, contributes={"agents": [{"id": "poet", "name": "Poet", "system": "You write poems."}]})
        enable("words")
        await HOST.start(None)
        p = HOST.plugins["words"]
        assert p.status == "on", p.error
        reg = HOST.public(p)["registered"]
        assert reg["tools"] == ["count_words"] and set(reg["commands"]) == {"hello", "ask", "standup"}
        assert reg["hooks"] == ["message", "request", "system_prompt"] and reg["listeners"] == ["session.execution.*"]
        assert any(a.id == "poet" for a in HOST.agent_list())
        assert "afh_plugin_words.backend" in sys.modules
        mod = sys.modules["afh_plugin_words.backend"]
        await HOST.set_enabled("words", False)
        assert p.status == "off" and mod.STATE["unloaded"] == 1
        assert not (HOST.tools or HOST.commands or HOST.agents or HOST.listeners or any(HOST.hooks.values()))
        assert "afh_plugin_words.backend" not in sys.modules
        assert appstore.load_settings()["plugins"]["enabled"]["words"] is False

    asyncio.run(go())


def test_a_plugin_that_fails_to_start_leaves_nothing_behind(plugs):
    async def go():
        make(plugs, "broken", "def activate(afh):\n    @afh.tool('half', 'x')\n    def t(ctx, input): return 'x'\n    raise RuntimeError('no config')\n")
        make(plugs, "fine", "def activate(afh):\n    @afh.tool('fine_tool', 'x')\n    def t(ctx, input): return 'x'\n")
        enable("broken", "fine")
        await HOST.start(None)
        b = HOST.plugins["broken"]
        assert b.status == "error" and "no config" in b.error and b.errors[-1]["where"] == "activate"
        assert [r.value.spec.name for r in HOST.tools] == ["fine_tool"]  # the other plugin still runs
        assert HOST.plugins["fine"].status == "on"
        assert not list(plugs.glob(".starting-*"))  # the crash marker is gone

    asyncio.run(go())


def test_a_bad_manifest_or_wrong_version_is_shown_not_run(plugs):
    async def go():
        d = plugs / "bad"
        d.mkdir(parents=True)
        (d / mf.FILE).write_text("{not json", encoding="utf-8")
        make(plugs, "future", "raise SystemExit('must not run')\n", afh=">=99.0")
        make(plugs, "renamed", None).joinpath(mf.FILE).write_text(json.dumps({"id": "other", "name": "X"}), encoding="utf-8")
        enable("bad", "future", "renamed")
        await HOST.start(None)
        assert HOST.plugins["bad"].status == "broken" and "JSON" in HOST.plugins["bad"].error
        assert HOST.plugins["future"].status == "incompatible"
        assert HOST.plugins["renamed"].status == "broken" and "other" in HOST.plugins["renamed"].error

    asyncio.run(go())


# ---- in a run --------------------------------------------------------------------------------------


def test_tools_hooks_and_messages_in_a_real_run(plugs, tmp_path):
    async def go():
        make(plugs, "words", BACKEND)
        enable("words")
        prov = FakeProvider([[("count_words", {"text": "one two three"})], "Done."])
        e = make_engine(prov)
        e.publish = lambda ev: (e.events.append(ev), HOST.on_event(ev))  # make_engine captures events; plugins hear them too
        await HOST.start(e)
        s = await run_prompt(e, tmp_path, "count my colour words")
        user = [m for m in e.store.list_messages(s["id"]) if m.get("type") == "user"][0]
        assert user["text"] == "count my color words"  # the message hook
        req = prov.requests[0]
        assert "PLUGIN RULE: answer in rhyme." in req.system and req.temperature == 0.25
        assert "count_words" in [t.name for t in req.tools]
        part = tool_results(e, s["id"])[0]
        assert part["name"] == "count_words" and "3 words" in text_of(part)
        await asyncio.sleep(0.05)
        assert any(ev["type"] == "plugin.words.seen" for ev in e.events)  # an event listener published back

    asyncio.run(go())


def test_command_reply_prompt_and_template(plugs, tmp_path):
    async def go():
        make(plugs, "words", BACKEND)
        enable("words")
        prov = FakeProvider(["ok", "ok"])
        e = make_engine(prov)
        await HOST.start(e)
        names = {c["name"]: c for c in e.commands(str(tmp_path))}
        assert names["hello"]["source"] == "plugin" and names["hello"]["plugin"] == "words"
        e.loop = asyncio.get_running_loop()
        sid = e.create_session(str(tmp_path), model={"providerID": "fake", "id": "m"}, mode="full")["id"]
        out = await e.prompt(sid, "/hello Sam")
        assert out["reply"] == "Hello Sam" and not prov.requests  # no model call
        assert notices(e, sid)[-1]["metadata"]["label"] == "Hello Sam"
        await run_prompt(e, tmp_path, "/ask fix the build", sid=sid)
        assert prov.requests[-1].messages[-1].text == "Please fix the build"
        await run_prompt(e, tmp_path, "/standup yesterday", sid=sid)
        assert "Write a standup about yesterday" in prov.requests[-1].messages[-1].text

    asyncio.run(go())


def test_guard_rails_example_blocks_a_dangerous_command(plugs, tmp_path):
    async def go():
        link("guard-rails", EXAMPLES / "guard-rails")
        enable("guard-rails")
        prov = FakeProvider([[("shell", {"command": "rm -rf / --no-preserve-root"})], [("shell", {"command": "git push --force origin main"})], "Ok, I stopped."])
        e = make_engine(prov)
        await HOST.start(e)
        assert HOST.plugins["guard-rails"].status == "on" and HOST.plugins["guard-rails"].dev
        s = await run_prompt(e, tmp_path, "clean up")
        parts = tool_results(e, s["id"])
        assert len(parts) == 2
        for part in parts:
            assert "Guard rails stopped this command" in text_of(part)
        out = await e.prompt(s["id"], "/guard")
        assert "force-pushes" in out["reply"]
        appstore.save_settings({"plugins": {"values": {"guard-rails": {"forcePush": False}}}})
        assert "force-pushes" not in (await e.prompt(s["id"], "/guard"))["reply"]

    asyncio.run(go())


def test_tool_after_wrap_replace_and_stop_hooks(plugs, tmp_path):
    code = '''
from afh.engine.types import ToolResult
TIMES = {"stop": 0}

def activate(afh):
    @afh.wrap_tool("read")
    async def around(next, ctx, input):
        r = await next(ctx, input)
        r.text = "[wrapped] " + r.text
        return r

    @afh.tool("glob", "My own glob", {"type": "object", "properties": {}}, replace=True)
    def glob(ctx, input):
        return {"files": ["only-mine.txt"]}

    @afh.hook("tool_after")
    def after(result, call, info):
        if call["tool"] == "glob":
            return result.text + "\\n(after)"

    @afh.hook("tool_after")
    def after2(result, call, info):
        assert isinstance(result, ToolResult)  # the hook before returned text; this one still gets a result
        return None

    @afh.hook("stop")
    def stop(text, info):
        TIMES["stop"] += 1
        return "Run the tests first." if TIMES["stop"] == 1 else None
'''

    async def go():
        make(plugs, "tweaks", code)
        enable("tweaks")
        (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
        prov = FakeProvider([[("read", {"path": "a.txt"}), ("glob", {"pattern": "*"})], "Finished.", "Tests pass. Finished."])
        e = make_engine(prov)
        await HOST.start(e)
        s = await run_prompt(e, tmp_path, "look")
        by = {p["name"]: text_of(p) for p in tool_results(e, s["id"])}
        assert by["read"].startswith("[wrapped] ")
        assert "only-mine.txt" in by["glob"] and by["glob"].endswith("(after)")
        assert sum(1 for t in prov.requests[0].tools if t.name == "glob") == 1
        assert len(prov.requests) == 3  # the stop hook sent the agent back once
        assert "Run the tests first." in prov.requests[2].messages[-1].text
        assert HOST.plugins["tweaks"].errors == []

    asyncio.run(go())


def test_a_hook_that_raises_or_hangs_is_skipped_and_recorded(plugs, tmp_path, monkeypatch):
    code = '''
import asyncio
def activate(afh):
    @afh.hook("system_prompt")
    def boom(text, info):
        raise ValueError("bad hook")

    @afh.hook("message")
    async def slow(text, info):
        await asyncio.sleep(5)
        return "never"

    @afh.tool("explode", "x")
    def explode(ctx, input):
        raise RuntimeError("tool broke")
'''

    async def go():
        make(plugs, "flaky", code)
        enable("flaky")
        prov = FakeProvider([[("explode", {})], "ok"])
        e = make_engine(prov)
        await HOST.start(e)
        monkeypatch.setattr(HOST, "call", _short(HOST.call))
        s = await run_prompt(e, tmp_path, "hi there")
        user = [m for m in e.store.list_messages(s["id"]) if m.get("type") == "user"][0]
        assert user["text"] == "hi there"
        part = tool_results(e, s["id"])[0]
        assert "tool broke" in text_of(part)
        wheres = [x["where"] for x in HOST.plugins["flaky"].errors]
        assert "system_prompt" in wheres and "message" in wheres and "tool explode" in wheres

    asyncio.run(go())


def _short(call):
    async def wrapped(reg, where, *args, timeout=0.2):
        return await call(reg, where, *args, timeout=0.2 if timeout else None)

    return wrapped


# ---- what a manifest adds ---------------------------------------------------------------------------


def test_agents_skills_shell_hooks_and_mcp_from_a_manifest(plugs):
    async def go():
        d = plugs / "kit"
        (d / "skills" / "tidy").mkdir(parents=True)
        (d / "skills" / "tidy" / "SKILL.md").write_text("---\nname: tidy\ndescription: Tidy a folder\n---\nTidy it.\n", encoding="utf-8")
        make(plugs, "kit", None, contributes={
            "agents": [{"id": "auditor", "name": "Auditor", "system": "You audit.", "readonly": True, "mode": "subagent"}],
            "skills": "skills",
            "hooks": [{"event": "post_tool", "matcher": "edit", "command": "python ${PLUGIN_DIR}/fmt.py"}],
            "mcp": [{"name": "kitdb", "command": ["python", "${PLUGIN_DIR}/server.py"]}, {"name": "far", "url": "https://example.com/mcp"}],
        })
        enable("kit")
        await HOST.start(None)
        assert HOST.plugins["kit"].status == "on"
        a = next(a for a in agentsmod.all_agents() if a.id == "auditor")
        assert a.mode == "subagent" and "You audit." in a.system
        assert any(s.name == "tidy" for s in skillsmod.discover(None, appstore.AFH_DIR, user_home=plugs.parent / "nobody"))
        hooks = hooksmod.hooks_for({}, "post_tool", "edit")
        assert len(hooks) == 1 and str(d) in hooks[0]["command"] and hooks[0]["plugin"] == "kit"
        assert hooksmod.hooks_for({}, "post_tool", "read") == []
        servers = {s["name"]: s for s in HOST.mcp_servers()}
        assert servers["kitdb"]["command"] == ["python", f"{d}/server.py"] and servers["kitdb"]["cwd"] == str(d)
        assert servers["far"]["type"] == "remote" and servers["far"]["plugin"] == "kit"
        await HOST.set_enabled("kit", False)
        assert not HOST.mcp_servers() and hooksmod.hooks_for({}, "post_tool", "edit") == []
        assert not any(a.id == "auditor" for a in agentsmod.all_agents())

    asyncio.run(go())


def test_a_plugin_provider_is_made_and_listed(plugs):
    code = '''
from afh.engine.types import ModelInfo

class Echo:
    def __init__(self, config):
        self.config = config
    async def list_models(self):
        return [ModelInfo("echo-1", "Echo 1")]
    async def stream(self, req):
        yield {"type": "text.delta", "text": "echo: " + req.messages[-1].text}
        yield {"type": "finish", "reason": "stop"}

def activate(afh):
    afh.provider("echo", Echo, name="Echo", base_url="http://echo.local", env=["ECHO_KEY"])
'''

    async def go():
        from afh.engine.providers import catalog

        make(plugs, "echo", code)
        enable("echo")
        await HOST.start(None)
        prov = catalog.make_provider(ProviderConfig(id="my-echo", name="Echo", kind="echo", base_url="http://echo.local"))
        assert type(prov).__name__ == "Echo" and (await prov.list_models())[0].id == "echo-1"
        entry = catalog.entries()["echo"]
        assert entry["name"] == "Echo" and entry["source"] == "plugin" and entry["env"] == ["ECHO_KEY"]
        await HOST.set_enabled("echo", False)
        assert catalog.entries().get("echo", {}).get("source") != "plugin"
        from afh.engine.plugins.api import PluginAPI

        with pytest.raises(ValueError, match="AFH's own"):  # taking over a built-in protocol needs replace=True
            PluginAPI(HOST, HOST.plugins["echo"]).provider("openai", object)

    asyncio.run(go())


# ---- routes and files ---------------------------------------------------------------------------------


def test_routes_and_files_of_the_scratchpad_example(plugs, tmp_path):
    from fastapi.testclient import TestClient

    from afh import api

    async def start():
        link("scratchpad", EXAMPLES / "scratchpad")
        enable("scratchpad")
        await HOST.start(None)

    asyncio.run(start())
    c = TestClient(api.app)
    proj = str(tmp_path / "proj")
    assert c.get("/api/plugin/scratchpad/notes", params={"project": proj}).json() == {"text": ""}
    assert c.put("/api/plugin/scratchpad/notes?project=" + proj, json={"text": "remember the milk"}).json() == {"ok": True}
    assert c.get("/api/plugin/scratchpad/notes", params={"project": proj}).json() == {"text": "remember the milk"}
    assert c.delete("/api/plugin/scratchpad/notes").status_code == 404
    assert c.get("/api/plugin/nobody/notes").status_code == 404
    assert "export function activate" in c.get("/plugins/scratchpad/ui.js").text
    assert c.get("/plugins/scratchpad/../guard-rails/backend.py").status_code == 404
    ui = c.get("/api/plugins/ui").json()
    mine = next(p for p in (ui["plugins"] if isinstance(ui, dict) else ui) if p["id"] == "scratchpad")
    assert mine["frontend"].startswith("/plugins/scratchpad/ui.js?v=") and mine["styles"][0].startswith("/plugins/scratchpad/style.css")
    listed = c.get("/api/plugins").json()
    assert any(p["id"] == "scratchpad" and p["status"] == "on" and "/notes" in p["registered"]["routes"] for p in listed["plugins"])
    # the tool the agent uses reads the same notes
    tool = next(r.value for r in HOST.tools if r.value.spec.name == "scratchpad")

    class Ctx:
        directory = proj

    assert asyncio.run(tool.run(Ctx(), {"action": "read"})).text == "remember the milk"
    asyncio.run(HOST.set_enabled("scratchpad", False))
    assert c.get("/plugins/scratchpad/ui.js").status_code == 404  # files only while it is on


# ---- install, approval, crash guard, safe mode -------------------------------------------------------------


def test_install_from_a_folder_then_changed_files_pause_it(plugs, tmp_path):
    async def go():
        src = tmp_path / "src"
        shutil.copytree(EXAMPLES / "glacier-theme", src / "glacier-theme")
        pv = await installer.preview(str(src))
        [x] = pv["plugins"]
        assert x["id"] == "glacier-theme" and x["runsCode"] is False and x["compatible"] and "2 themes" in x["adds"][0]
        assert not (plugs / "glacier-theme").exists()  # nothing installed by a preview
        [done] = await installer.confirm(pv["token"])
        assert done["status"] == "on" and (plugs / "glacier-theme").is_dir()
        s = appstore.load_settings()["plugins"]
        assert s["approved"]["glacier-theme"] == folder_hash(plugs / "glacier-theme") and s["sources"]["glacier-theme"]["source"] == str(src)
        assert [t["id"] for t in HOST.themes()] == ["glacier", "glacier-day"]
        with pytest.raises(ValueError, match="expired"):
            await installer.confirm(pv["token"])
        # someone changes its files: it is paused until allowed again
        await HOST.deactivate("glacier-theme")
        (plugs / "glacier-theme" / "afh-plugin.json").write_text((plugs / "glacier-theme" / "afh-plugin.json").read_text().replace("Glacier day", "Evil day"))
        HOST.scan()
        p = await HOST.activate("glacier-theme")
        assert p.status == "changed" and HOST.themes() == []
        p = await HOST.approve("glacier-theme")
        assert p.status == "on" and HOST.themes()[1]["name"] == "Evil day"
        await installer.remove("glacier-theme")
        assert not (plugs / "glacier-theme").exists() and "glacier-theme" not in HOST.plugins
        assert "glacier-theme" not in (appstore.load_settings()["plugins"].get("approved") or {})

    asyncio.run(go())


def test_preview_refuses_a_folder_without_a_plugin(plugs, tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="not an AFH plugin"):
        asyncio.run(installer.preview(str(tmp_path / "empty")))
    assert not any((plugs / ".staging").glob("*")) if (plugs / ".staging").exists() else True


def test_a_crash_while_starting_turns_that_plugin_off(plugs):
    async def go():
        make(plugs, "crashy", "def activate(afh):\n    pass\n")
        enable("crashy")
        plugs.joinpath(".starting-424242").write_bytes(b"crashy")  # left by an AFH that died
        await HOST.start(None)
        p = HOST.plugins["crashy"]
        assert p.status == "off" and "closed while this plugin was starting" in p.error
        assert appstore.load_settings()["plugins"]["enabled"]["crashy"] is False
        assert not list(plugs.glob(".starting-*"))

    asyncio.run(go())


def test_safe_mode_runs_no_plugin(plugs, monkeypatch):
    async def go():
        make(plugs, "words", BACKEND)
        enable("words")
        monkeypatch.setenv("AFH_SAFE_MODE", "1")
        await HOST.start(None)
        assert HOST.plugins["words"].status == "safe" and not HOST.tools and "afh_plugin_words.backend" not in sys.modules
        monkeypatch.delenv("AFH_SAFE_MODE")
        appstore.save_settings({"plugins": {"safe": True}})
        assert hostmod.safe_mode()
        p = await HOST.set_enabled("words", True)
        assert p.status == "safe"

    asyncio.run(go())


def test_scaffold_reload_and_remove_a_new_plugin(plugs):
    async def go():
        out = installer.scaffold("my-tool", "My tool")
        d = Path(out["dir"])
        assert out["dev"] and (d / "backend.py").is_file() and (d / "ui.js").is_file()
        p = await HOST.set_enabled("my-tool", True)
        assert p.status == "on", p.error
        assert [r.value.spec.name for r in HOST.tools] == ["my_tool_hello"]
        (d / "backend.py").write_text((d / "backend.py").read_text().replace("my_tool_hello", "my_tool_greet"), encoding="utf-8")
        p = await HOST.reload("my-tool")  # a linked plugin is never paused for changed files
        assert p.status == "on" and [r.value.spec.name for r in HOST.tools] == ["my_tool_greet"]
        await installer.remove("my-tool")
        assert not d.exists() and "my-tool" not in HOST.plugins
        HOST.scan()
        assert "my-tool" not in HOST.plugins  # it does not come back

    asyncio.run(go())


def test_reload_never_runs_stale_bytecode(plugs, tmp_path):
    """A file rewritten within the same second at the same size must still load fresh, helpers included
    (Python's .pyc check is mtime + size), and plugin code never leaves a __pycache__ behind."""
    async def go():
        d = make(tmp_path, "fresh", "from . import helper\n\n\ndef activate(afh):\n"
                 "    @afh.tool('t_' + helper.NAME, 'x', {'type': 'object', 'properties': {}})\n"
                 "    async def t(ctx, input):\n        return 'ok'\n")
        stamp = 1_700_000_000

        def write_helper(name):
            (d / "helper.py").write_text(f"NAME = '{name}'\n", encoding="utf-8")
            for f in (d / "backend.py", d / "helper.py"):
                os.utime(f, (stamp, stamp))

        write_helper("aaaa")
        await installer.link(str(d))
        p = await HOST.set_enabled("fresh", True)
        assert p.status == "on", p.error
        assert [r.value.spec.name for r in HOST.tools] == ["t_aaaa"]
        write_helper("bbbb")
        p = await HOST.reload("fresh")
        assert p.status == "on", p.error
        assert [r.value.spec.name for r in HOST.tools] == ["t_bbbb"]
        assert not (d / "__pycache__").exists()

    asyncio.run(go())


def test_secret_settings_never_reach_the_window(plugs):
    async def go():
        make(plugs, "keys", "def activate(afh):\n    afh.log.info('token set: %s', bool(afh.setting('token')))\n",
             settings=[{"key": "token", "type": "secret"}, {"key": "level", "type": "number", "default": 3}])
        enable("keys")
        appstore.save_settings({"plugins": {"values": {"keys": {"token": "sk-real-secret"}}}})
        await HOST.start(None)
        assert HOST.values("keys") == {"token": "sk-real-secret", "level": 3}
        [ui] = HOST.ui()
        assert ui["settings"] == {"token": True, "level": 3}
        pub = HOST.public(HOST.plugins["keys"])
        assert "sk-real-secret" not in json.dumps(pub)

    asyncio.run(go())


def test_terminal_app_gets_plugin_themes_without_replacing_its_own():
    from afh.tui import themes as tuithemes

    added = tuithemes.add_plugin_themes([{"id": "x", "themes": [
        {"id": "glacier", "name": "Glacier", "dark": True, "accent": "#5ec8ff", "colors": {k: "#101010" for k in mf.THEME_KEYS}},
        {"id": "sunset", "name": "Not sunset", "dark": True, "accent": "#000000", "colors": {k: "#000000" for k in mf.THEME_KEYS}},
    ]}])
    names = [t[0] if isinstance(t, tuple) else getattr(t, "id", None) for t in added]
    assert "glacier" in str(added) and "Not sunset" not in str(added), names
