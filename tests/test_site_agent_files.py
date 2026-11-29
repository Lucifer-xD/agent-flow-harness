"""The files that make agentflowharness.com readable by AI agents are built at deploy time from the
pages and the code (scripts/site_agent_files.py): check they build, parse and agree with each other."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("site_agent_files", ROOT / "scripts" / "site_agent_files.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


def test_the_agent_files_build_and_agree(tmp_path, monkeypatch):
    monkeypatch.setenv("AFH_HOME", str(tmp_path / "home"))
    made = gen.build(ROOT / "website", tmp_path)
    for page in gen.PAGES:
        md = (tmp_path / "md" / f"{page}.md").read_text(encoding="utf-8")
        assert md.startswith("---\ntitle: ") and "<" not in md.split("---", 2)[2][:200]
    assert "## All " in (tmp_path / "md" / "models.md").read_text(encoding="utf-8")  # the list the page draws in the browser

    skill = (ROOT / "website" / gen.SKILL).read_bytes()
    index = json.loads((tmp_path / "well-known/agent-skills/index.json").read_text(encoding="utf-8"))
    assert index["skills"][0]["digest"] == "sha256:" + hashlib.sha256(skill).hexdigest()

    api = json.loads((tmp_path / "openapi.json").read_text(encoding="utf-8"))
    assert "/api/v1/run" in api["paths"] and "/api/sessions/{sid}/messages" in api["paths"]
    assert api["servers"][0]["url"].startswith("http://127.0.0.1")
    assert not any("/settings" in p or "/providers" in p for p in api["paths"])  # only what the API page documents

    catalog = json.loads((tmp_path / "well-known/api-catalog").read_text(encoding="utf-8"))
    assert catalog["linkset"][0]["service-desc"][0]["href"].endswith("/openapi.json")
    ard = json.loads((tmp_path / "well-known/ai-catalog.json").read_text(encoding="utf-8"))
    assert all(e["identifier"].startswith("urn:air:agentflowharness.com:") and ("url" in e) != ("data" in e) for e in ard["entries"])
    assert "well-known/poppy.json" in made and "llms.txt" in made


def test_nginx_serves_markdown_for_the_same_pages():
    conf = (ROOT / "deploy" / "afh-website.nginx").read_text(encoding="utf-8")
    listed = re.search(r"rewrite \^/\(([\w|]+)\)", conf).group(1).split("|")
    assert sorted(listed + ["index"]) == sorted(gen.PAGES)
