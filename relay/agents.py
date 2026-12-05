"""For AI agents: a public, read-only MCP server (/mcp, Streamable HTTP) and a site search
(/.well-known/search?q=…, Markdown). Both read the website's own public files from the server
(AFH_SITE_DIR, /var/www/afh): the Markdown pages scripts/site_agent_files.py builds at deploy time,
data/providers.json, downloads/latest.yml and cli.json. No accounts, no writes, nothing private.

TOOLS is also read by scripts/site_agent_files.py for /.well-known/mcp/server-card.json, so the card
always lists exactly what the server offers.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

SITE = "https://agentflowharness.com"
PAGES = ["index", "features", "rafiq", "download", "cli", "models", "docs", "api", "changelog"]
PROTOCOLS = ["2025-11-25", "2025-06-18", "2025-03-26"]  # newest first
SERVER = {"name": "agentflowharness", "title": "Agent Flow Harness"}
INSTRUCTIONS = ("Read-only facts about Agent Flow Harness (AFH), the free open-source AI coding agent: its newest release "
                "and downloads, the 230+ model providers it supports, and every page of agentflowharness.com as Markdown.")

TOOLS = [
    {"name": "afh_latest_release", "title": "Latest AFH release",
     "description": "The newest version of Agent Flow Harness, when it came out, and how to get it: the Windows installer with "
                    "its SHA-512, the Mac DMGs, and the one-line terminal installs with their SHA-256 checksums.",
     "inputSchema": {"type": "object", "properties": {}}, "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "afh_search_providers", "title": "Search AFH's model providers",
     "description": "Search the 230+ model providers Agent Flow Harness supports by name. Each result says how many models it "
                    "has, whether you sign in instead of pasting a key, and whether it runs on your own PC. Use \"local\" for "
                    "the ones that run on your PC, or \"sign in\" for the ones you sign in to.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "description": "Part of a provider's name, like \"deepseek\"; or \"local\" or \"sign in\"."}},
                     "required": ["query"]},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "afh_read_page", "title": "Read a page of agentflowharness.com",
     "description": "One page of agentflowharness.com as Markdown: the home page, features, Rafiq (the personal agent), download, the terminal app, models, "
                    "the getting-started docs, the local API reference, or the changelog.",
     "inputSchema": {"type": "object", "properties": {"page": {"type": "string", "enum": PAGES}}, "required": ["page"]},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "afh_search_site", "title": "Search agentflowharness.com",
     "description": "Search every page of agentflowharness.com with keywords or a question. Returns the best-matching sections "
                    "as Markdown, each with a link to its page.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 20}},
                     "required": ["query"]},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
]


def site_dir() -> Path:
    return Path(os.environ.get("AFH_SITE_DIR", "/var/www/afh"))


def _read(rel: str) -> str:
    return (site_dir() / rel).read_text(encoding="utf-8")


def _yml(text: str, key: str) -> str:
    m = re.search(rf"^{key}: '?([^'\n]+)'?$", text, re.M)
    return m.group(1).strip() if m else ""


def version() -> str:
    try:
        return _yml(_read("downloads/latest.yml"), "version") or "unknown"
    except OSError:
        return "unknown"


# ---- the tools --------------------------------------------------------------------------------

def latest_release() -> dict:
    yml = _read("downloads/latest.yml")
    try:
        cli = json.loads(_read("cli.json"))
    except (OSError, ValueError):
        cli = {}
    gh = "https://github.com/Lucifer-xD/agent-flow-harness/releases/latest/download/"
    return {
        "version": _yml(yml, "version"),
        "released": _yml(yml, "releaseDate"),
        "windows": {"installer": f"{SITE}/downloads/{_yml(yml, 'path')}", "sha512Base64": _yml(yml, "sha512"),
                    "note": "Not code-signed yet: SmartScreen may ask; choose More info, then Run anyway."},
        "mac": {"appleSilicon": gh + "AFH-mac-arm64.dmg", "intel": gh + "AFH-mac-x64.dmg"},
        "terminal": {"windows": f"irm {SITE}/install.ps1 | iex", "macAndLinux": f"curl -fsSL {SITE}/install.sh | bash",
                     "version": cli.get("version"), "sha256": cli.get("sha256")},
        "source": "https://github.com/Lucifer-xD/agent-flow-harness",
        "license": "MIT",
    }


def search_providers(query: str) -> dict:
    providers = json.loads(_read("data/providers.json"))["providers"]
    q = str(query or "").strip().lower()
    if q == "local":
        hits = [p for p in providers if p.get("local")]
    elif q in ("sign in", "signin", "login"):
        hits = [p for p in providers if p.get("login")]
    else:
        hits = [p for p in providers if q in f"{p.get('id', '')} {p.get('name', '')}".lower()]
    return {"total": len(providers), "matches": len(hits),
            "providers": [{"name": p["name"], "id": p["id"], "models": p.get("models"), "signIn": bool(p.get("login")),
                           "runsOnYourPC": bool(p.get("local")), **({"docs": p["docs"]} if p.get("docs") else {})} for p in hits[:30]]}


def read_page(page: str) -> str:
    if page not in PAGES:
        raise ValueError(f"page must be one of: {', '.join(PAGES)}")
    return _read(f"md/{page}.md")


_SECTIONS: dict = {"key": None, "items": []}


def sections() -> list[dict]:
    """Every page cut at its headings: {page, url, title, text}. Rebuilt when a deploy changes the pages."""
    files = [site_dir() / "md" / f"{p}.md" for p in PAGES]
    key = tuple((f.name, f.stat().st_mtime_ns) for f in files if f.exists())
    if _SECTIONS["key"] == key:
        return _SECTIONS["items"]
    items = []
    for f in files:
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8")
        page = f.stem
        url = SITE + "/" + ("" if page == "index" else page)
        m = re.search(r'^title: "?(.*?)"?$', text, re.M)
        page_title = m.group(1) if m else page
        body = text.split("---", 2)[2] if text.startswith("---") else text
        current, buf = page_title, []
        for line in body.splitlines():
            h = re.match(r"^#{1,4} (.+)", line)
            if h and buf:
                items.append({"page": page_title, "url": url, "title": current, "text": "\n".join(buf).strip()})
                buf = []
            if h:
                current = h.group(1).strip()
            else:
                buf.append(line)
        if buf:
            items.append({"page": page_title, "url": url, "title": current, "text": "\n".join(buf).strip()})
    _SECTIONS.update(key=key, items=[s for s in items if s["text"]])
    return _SECTIONS["items"]


def search(query: str, limit: int = 8) -> list[dict]:
    words = [w for w in re.findall(r"[\w.+#-]+", str(query or "").lower()) if len(w) > 1]
    if not words:
        return []
    scored = []
    for s in sections():
        title, text = s["title"].lower(), s["text"].lower()
        score = sum(4 * title.count(w) + min(text.count(w), 6) for w in words)
        score += 3 * sum(1 for w in words if w in title or w in text)  # more of the words beats one word repeated
        if all(w in title or w in text for w in words):
            score *= 2
        if score:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [{**s, "score": score} for score, s in scored[:max(1, min(int(limit or 8), 20))]]


def search_markdown(query: str, limit: int = 8) -> str:
    hits = search(query, limit)
    out = [f"# Search results for: {query}", ""]
    if not hits:
        out += ["Nothing on agentflowharness.com matched. Every page is listed in https://agentflowharness.com/llms.txt.", ""]
    for i, h in enumerate(hits, 1):
        snippet = h["text"] if len(h["text"]) <= 700 else h["text"][:700].rsplit(" ", 1)[0] + " …"
        out += [f"## {i}. {h['title']}", "", f"Page: [{h['page']}]({h['url']}) · relevance {h['score']}", "", snippet, ""]
    return "\n".join(out)


def call_tool(name: str, args: dict) -> tuple[str, bool]:
    """(text, is_error) for tools/call."""
    try:
        if name == "afh_latest_release":
            return json.dumps(latest_release(), indent=1, ensure_ascii=False), False
        if name == "afh_search_providers":
            return json.dumps(search_providers(args.get("query", "")), indent=1, ensure_ascii=False), False
        if name == "afh_read_page":
            return read_page(str(args.get("page", ""))), False
        if name == "afh_search_site":
            return search_markdown(str(args.get("query", "")), args.get("limit") or 8), False
    except (ValueError, KeyError, OSError) as e:
        return f"Error: {e}", True
    return f"Unknown tool: {name}", True


# ---- MCP over Streamable HTTP (stateless: every POST stands alone) ------------------------------

def rpc_error(rid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


_error = rpc_error


def handle_rpc(msg) -> dict | None:
    """One JSON-RPC message in, its response out (None for a notification)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
    rid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
    if "id" not in msg:
        return None  # notifications/initialized and the like
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {**SERVER, "version": version()},
            "instructions": INSTRUCTIONS}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        if name not in {t["name"] for t in TOOLS}:
            return _error(rid, -32602, f"Unknown tool: {name}")
        text, failed = call_tool(name, params.get("arguments") or {})
        return {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": text}], "isError": failed}}
    return _error(rid, -32601, f"Method not found: {method}")


def server_card() -> dict:
    """/.well-known/mcp/server-card.json"""
    return {
        "serverInfo": {**SERVER, "version": version()},
        "description": INSTRUCTIONS,
        "websiteUrl": SITE + "/",
        "repository": {"url": "https://github.com/Lucifer-xD/agent-flow-harness", "source": "github"},
        "transport": {"type": "streamable-http", "endpoint": f"{SITE}/mcp"},
        "remotes": [{"type": "streamable-http", "url": f"{SITE}/mcp", "supportedProtocolVersions": PROTOCOLS}],
        "authentication": {"required": False},
        "capabilities": {"tools": {"listChanged": False}},
        "tools": TOOLS,
    }
