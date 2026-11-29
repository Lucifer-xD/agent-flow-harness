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


def test_the_mcp_card_and_the_search_tags(tmp_path, monkeypatch):
    monkeypatch.setenv("AFH_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("AFH_SITE_DIR", raising=False)
    gen.build(ROOT / "website", tmp_path)
    import os

    assert "AFH_SITE_DIR" not in os.environ  # building the card leaves the environment as it was
    card = json.loads((tmp_path / "well-known/mcp/server-card.json").read_text(encoding="utf-8"))
    assert card["remotes"][0]["url"] == "https://agentflowharness.com/mcp"
    assert {t["name"] for t in card["tools"]} == {"afh_latest_release", "afh_search_providers", "afh_read_page", "afh_search_site"}
    # the version comes from downloads/latest.yml, which only exists where a release was built (not in CI)
    has_release = (ROOT / "website" / "downloads" / "latest.yml").exists()
    assert re.fullmatch(r"\d+\.\d+\.\d+", card["serverInfo"]["version"]) if has_release else card["serverInfo"]["version"] == "unknown"
    site = tmp_path / "site"
    (site / "downloads").mkdir(parents=True)
    (site / "downloads" / "latest.yml").write_text("version: 9.8.7\npath: AFH-Setup-9.8.7.exe\n", encoding="utf-8")
    assert gen.mcp_card(site)["serverInfo"]["version"] == "9.8.7"
    for page in gen.PAGES:
        src = (ROOT / "website" / f"{page}.html").read_text(encoding="utf-8")
        assert gen.meta(src, "agent:endpoint") == "https://agentflowharness.com/.well-known/search?q={query}", page
        md = (tmp_path / "md" / f"{page}.md").read_text(encoding="utf-8")
        front = md.split("---", 2)[1]
        assert "agent:\n  endpoint: \"https://agentflowharness.com/.well-known/search?q={query}\"\n  method: \"GET\"" in front, page
    llms = (tmp_path / "llms.txt").read_text(encoding="utf-8")
    assert "/mcp" in llms and "/.well-known/search" in llms
