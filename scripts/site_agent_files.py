"""Files that let AI agents read and use agentflowharness.com, built from the pages and the code at
deploy time (scripts/deploy-website.ps1), so they always match the version being deployed:

  md/<page>.md                     each public page as Markdown (nginx serves it for Accept: text/markdown)
  llms.txt                         an index of the site for language models
  openapi.json                     the documented part of AFH's local API (the app serves the full one at /api/openapi.json)
  well-known/api-catalog           RFC 9727 API catalog              } nginx serves well-known/ as /.well-known/
  well-known/agent-skills/index.json   Agent Skills discovery v0.2.0 } (the deploy skips dot folders)
  well-known/ai-catalog.json, ard.json Agentic Resource Discovery    }
  well-known/poppy.json            Personal Agent Protocol, website only

    python scripts/site_agent_files.py <website dir> <output dir>
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

SITE = "https://agentflowharness.com"
ROOT = Path(__file__).resolve().parents[1]
# the public pages, in the order llms.txt lists them (nginx's Markdown rewrite names the same ones)
PAGES = ["index", "features", "rafiq", "download", "cli", "models", "docs", "api", "changelog"]
SKILL = "agents/afh/SKILL.md"
AGENT_KEYS = ("endpoint", "method", "instructions", "documentation")  # the site search, as each page's <meta name="agent:...">

SKIP = {"script", "style", "svg", "noscript", "template", "button", "canvas", "nav", "footer", "header-nav", "select", "input"}
BLOCK = {"p", "div", "section", "article", "details", "summary", "ul", "ol", "li", "table", "tr", "pre", "h1", "h2", "h3", "h4", "h5", "h6", "header", "main", "br", "figure", "figcaption", "blockquote"}


class ToMarkdown(HTMLParser):
    """Just enough HTML → Markdown for these pages: headings, paragraphs, lists, links, code, tables."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.stack: list[str] = []
        self.lists: list[list] = []  # [kind, counter]
        self.href: list[str | None] = []
        self.pre = 0
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.table: list[list[str]] | None = None
        self.after_span = False

    def w(self, s: str) -> None:
        (self.cell if self.cell is not None else self.out).append(s)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.skip or tag in SKIP or a.get("aria-hidden") == "true" or "hidden" in a:
            if tag not in ("br", "img", "input", "meta", "link"):
                self.skip += 1
                self.stack.append("#skip")
            return
        if tag not in ("br", "img"):
            self.stack.append(tag)
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.w("\n\n" + "#" * int(tag[1]) + " ")
        elif tag in ("p", "div", "section", "article", "details", "figure", "blockquote"):
            self.w("\n\n")
        elif tag == "summary":
            self.w("\n\n**")
        elif tag == "br":
            self.w(" " if any(h in self.stack for h in ("h1", "h2", "h3", "h4", "h5", "h6")) else "  \n")
        elif tag in ("ul", "ol"):
            self.lists.append([tag, 0])
        elif tag == "li":
            depth = max(len(self.lists) - 1, 0)
            kind = self.lists[-1] if self.lists else ["ul", 0]
            kind[1] += 1
            self.w("\n" + "  " * depth + ("- " if kind[0] == "ul" else f"{kind[1]}. "))
        elif tag in ("b", "strong"):
            self.w("**")
        elif tag in ("i", "em"):
            self.w("*")
        elif tag == "code" and not self.pre:
            self.w("`")
        elif tag == "pre":
            self.pre += 1
            self.w("\n\n```\n")
        elif tag == "a":
            href = a.get("href") or ""
            if href.startswith("/"):
                href = SITE + href
            self.href.append(href if href.startswith(("http", "mailto")) else None)
            if self.href[-1]:
                prev = "".join(self.cell if self.cell is not None else self.out[-1:])
                self.w(("" if not prev or prev[-1:] in " \n([" else " ") + "[")
        elif tag == "img" and a.get("alt"):
            self.w(a["alt"])
        elif tag == "table":
            self.table = []
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []

    def handle_endtag(self, tag):
        if not self.stack:
            return
        top = self.stack.pop()
        if top == "#skip":
            self.skip -= 1
            return
        if self.skip:
            return
        if tag == "span":
            self.after_span = True
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p"):
            self.w("\n")
        elif tag == "summary":
            self.w("**\n")
        elif tag in ("ul", "ol"):
            if self.lists:
                self.lists.pop()
            self.w("\n")
        elif tag in ("b", "strong", "i", "em"):
            mark = "**" if tag in ("b", "strong") else "*"
            buf = self.cell if self.cell is not None else self.out
            if buf and buf[-1] == mark:  # empty (an icon): no marks at all
                buf.pop()
            else:
                self.w(mark)
        elif tag == "code" and not self.pre:
            self.w("`")
        elif tag == "pre":
            self.pre -= 1
            self.w("\n```\n")
        elif tag == "a":
            href = self.href.pop() if self.href else None
            if href:
                self.w(f"]({href})")
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()).replace("|", "\\|"))
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            rows, self.table = self.table, None
            if rows:
                n = max(len(r) for r in rows)
                rows = [r + [""] * (n - len(r)) for r in rows]
                lines = ["| " + " | ".join(rows[0]) + " |", "|" + " --- |" * n] + ["| " + " | ".join(r) + " |" for r in rows[1:]]
                self.w("\n\n" + "\n".join(lines) + "\n\n")

    def handle_data(self, data):
        if self.skip:
            return
        prev = "".join((self.cell if self.cell is not None else self.out)[-1:])
        if self.after_span and data[:1].isalnum() and prev[-1:].isalnum():
            self.w(" ")  # chips and tags: <span>OpenAI</span><span>Anthropic</span>
        self.after_span = False
        self.w(data if self.pre else re.sub(r"\s+", " ", data))

    def markdown(self) -> str:
        text = "".join(self.out)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n(?:[ \t]*\n)+", "\n\n", text)
        text = re.sub(r"\*\*\s*\*\*", "", text)
        text = re.sub(r"\[\s*\]\([^)]*\)", "", text)
        # a label and its text, or two buttons, sit side by side in the page: keep a space between them
        text = re.sub(r"(\*\*[^*\n]+\*\*|\]\([^)\s]+\))(?=[A-Z`])", r"\1 ", text)
        text = re.sub(r"\[\s+", "[", text)
        text = re.sub(r"\s+\]\(", "](", text)
        return text.strip() + "\n"


def meta(page_html: str, name: str) -> str:
    m = re.search(rf'<meta (?:name|property)="{name}" content="([^"]*)"', page_html)
    return html.unescape(m.group(1)) if m else ""


def release_values(website: Path) -> dict[str, str]:
    """What layout.js and download.js fill in from /downloads/latest.yml in the browser."""
    p = website / "downloads" / "latest.yml"
    if not p.exists():
        return {}
    y = p.read_text(encoding="utf-8")
    get = lambda k: (re.search(rf"^{k}: '?([^'\n]+)'?$", y, re.M) or [None, ""])[1].strip()
    out = {"version": get("version"), "file": get("path")}
    size = re.search(r"^\s+size: (\d+)", y, re.M)
    if size:
        out["size"] = f"{round(int(size.group(1)) / 1048576)} MB"
    date = get("releaseDate")
    if date:
        from datetime import datetime
        d = datetime.fromisoformat(date.replace("Z", "+00:00"))
        out["date"] = f"{d:%b} {d.day}, {d.year}"
    sha = get("sha512")
    if sha:
        import base64
        out["sha-hex"] = base64.b64decode(sha).hex()
    return out


def fill_release(page_html: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        if value:
            page_html = re.sub(rf'(<[^>]*\bdata-{key}\b[^>]*>)[^<]*', lambda m: m.group(1) + html.escape(value), page_html)
    return page_html


def page_markdown(page_html: str, url: str) -> tuple[str, str, str]:
    title = html.unescape(re.search(r"<title>(.*?)</title>", page_html, re.S).group(1).strip())
    desc = meta(page_html, "description")
    m = re.search(r"<main\b[^>]*>(.*)</main>", page_html, re.S)
    body = m.group(1) if m else re.search(r"<body\b[^>]*>(.*)</body>", page_html, re.S).group(1)
    p = ToMarkdown()
    p.feed(body)
    agent = "".join(f"  {k}: {json.dumps(meta(page_html, 'agent:' + k), ensure_ascii=False)}\n" for k in AGENT_KEYS if meta(page_html, "agent:" + k))
    front = (f"---\ntitle: {json.dumps(title, ensure_ascii=False)}\ndescription: {json.dumps(desc, ensure_ascii=False)}\nurl: {url}\n"
             + (f"agent:\n{agent}" if agent else "") + "---\n\n")
    return title, desc, front + f"# {title}\n\n" + (f"> {desc}\n\n" if desc else "") + p.markdown()


def documented_paths(api_html: str) -> set[str]:
    """Paths the API page documents, with every {param} written as {}."""
    paths = re.findall(r'class="m [a-z]+">[A-Z]+</span></td><td><code>([^<?]+)', api_html)
    paths += re.findall(r"(/api/v1/[\w/{}]+)", api_html)
    return {re.sub(r"\{[^}]+\}", "{}", p.strip()) for p in paths}


def openapi(api_html: str) -> dict:
    home = tempfile.mkdtemp(prefix="afh-openapi-")
    os.environ["AFH_HOME"] = home  # importing the app must not touch anyone's real ~/.afh
    sys.path.insert(0, str(ROOT))
    try:
        from afh import __version__
        from afh.api import app
        spec = app.openapi()
    finally:
        shutil.rmtree(home, ignore_errors=True)
    keep = documented_paths(api_html)
    spec["paths"] = {p: v for p, v in spec["paths"].items() if re.sub(r"\{[^}]+\}", "{}", p) in keep}
    used = json.dumps(spec["paths"])
    schemas = spec.get("components", {}).get("schemas", {})
    spec["components"] = {"schemas": {k: v for k, v in schemas.items() if f"#/components/schemas/{k}\"" in used}} if schemas else {}
    spec["info"] = {
        "title": "Agent Flow Harness local API",
        "version": __version__,
        "description": ("The HTTP API that AFH serves on 127.0.0.1 while it is open, the same one its own window uses. "
                        "AFH picks a free port at start and writes it to ~/.afh/api.json ({\"url\": …}). "
                        "Create a key in AFH → Settings → Developer and send it as a Bearer token. "
                        "This is the documented part; the app serves its full reference at /api/docs."),
        "license": {"name": "MIT", "url": "https://github.com/Lucifer-xD/agent-flow-harness/blob/main/LICENSE"},
    }
    spec["externalDocs"] = {"url": f"{SITE}/api"}
    spec["servers"] = [{"url": "http://127.0.0.1:{port}", "description": "AFH on this computer (see ~/.afh/api.json for the port)",
                        "variables": {"port": {"default": "53817"}}}]
    spec["components"]["securitySchemes"] = {"apiKey": {"type": "http", "scheme": "bearer", "description": "A key from AFH → Settings → Developer (starts with afh_)."}}
    spec["security"] = [{"apiKey": []}]
    return spec


def mcp_card(website: Path) -> dict:
    """The relay's MCP server (relay/agents.py) describes itself; the card is that, served as a file."""
    import importlib.util

    before = os.environ.get("AFH_SITE_DIR")
    os.environ["AFH_SITE_DIR"] = str(website)  # its version comes from the site's downloads/latest.yml
    try:
        spec = importlib.util.spec_from_file_location("afh_site_agents", Path(__file__).resolve().parent.parent / "relay" / "agents.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.server_card()
    finally:
        if before is None:
            os.environ.pop("AFH_SITE_DIR", None)
        else:
            os.environ["AFH_SITE_DIR"] = before


def build(website: Path, out: Path) -> list[str]:
    made = []

    def put(rel: str, data: str | bytes) -> None:
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        made.append(rel)

    index = []
    release = release_values(website)
    for name in PAGES:
        src = fill_release((website / f"{name}.html").read_text(encoding="utf-8"), release)
        url = SITE + "/" + ("" if name == "index" else name)
        title, desc, md = page_markdown(src, url)
        if name == "models":  # the page draws this list in the browser from data/providers.json
            providers = json.loads((website / "data" / "providers.json").read_text(encoding="utf-8"))["providers"]
            rows = []
            for p in sorted(providers, key=lambda p: p["name"].lower()):
                notes = [f"{p['models']} models" if p.get("models") else "", "sign in" if p.get("login") else "", "runs on your PC" if p.get("local") else ""]
                rows.append(f"- {p['name']}" + (f" ({', '.join(n for n in notes if n)})" if any(notes) else ""))
            md += f"\n## All {len(providers)} providers\n\n" + "\n".join(rows) + "\n"
        put(f"md/{name}.md", md)
        index.append((name, title, desc, url))

    skill = (website / SKILL).read_bytes()
    skill_desc = re.search(r"^description: (.+)$", skill.decode("utf-8"), re.M).group(1).strip()
    home_desc = index[0][2]
    llms = [f"# Agent Flow Harness", "", f"> {home_desc}", "",
            "AFH is free and open source (MIT): https://github.com/Lucifer-xD/agent-flow-harness. "
            "Every page below is also served as Markdown when you send `Accept: text/markdown`.", "", "## Pages", ""]
    llms += [f"- [{t}]({SITE}/md/{n}.md): {d}" for n, t, d, _ in index]
    llms += ["", "## For agents", "",
             f"- [Agent skill: install and drive AFH]({SITE}/{SKILL}): {skill_desc}",
             f"- [Local API, OpenAPI]({SITE}/openapi.json): the documented endpoints of the API AFH serves on 127.0.0.1",
             f"- [API catalog]({SITE}/.well-known/api-catalog)",
             f"- [Release feed]({SITE}/cli.json): the newest version and its SHA-256 checksums",
             f"- [MCP server]({SITE}/mcp): read-only tools to search the site, read pages and get the newest release (card: {SITE}/.well-known/mcp/server-card.json)",
             f"- [Site search]({SITE}/.well-known/search?q=install): `GET /.well-known/search?q=...`, results as Markdown", ""]
    put("llms.txt", "\n".join(llms))

    api_html = (website / "api.html").read_text(encoding="utf-8")
    put("openapi.json", json.dumps(openapi(api_html), indent=1, ensure_ascii=False))

    put("well-known/api-catalog", json.dumps({"linkset": [
        {"anchor": f"{SITE}/api",
         "service-desc": [{"href": f"{SITE}/openapi.json", "type": "application/vnd.oai.openapi+json"}],
         "service-doc": [{"href": f"{SITE}/api", "type": "text/html"}, {"href": f"{SITE}/md/api.md", "type": "text/markdown"}]},
        {"anchor": f"{SITE}/cli.json",
         "service-doc": [{"href": f"{SITE}/cli", "type": "text/html"}, {"href": f"{SITE}/md/cli.md", "type": "text/markdown"}]},
    ]}, indent=1))

    digest = "sha256:" + hashlib.sha256(skill).hexdigest()
    put("well-known/agent-skills/index.json", json.dumps({
        "$schema": "https://schemas.agentskills.io/discovery/0.2.0/schema.json",
        "skills": [{"name": "agent-flow-harness", "type": "skill-md", "description": skill_desc, "url": f"{SITE}/{SKILL}", "digest": digest}],
    }, indent=1, ensure_ascii=False))

    catalog = json.dumps({
        "specVersion": "0.91",
        "host": {"name": "Agent Flow Harness", "domain": "agentflowharness.com", "url": SITE + "/"},
        "entries": [
            {"identifier": "urn:air:agentflowharness.com:skills:agent-flow-harness", "displayName": "Agent Flow Harness skill",
             "type": "application/agent-skills+md", "url": f"{SITE}/{SKILL}", "description": skill_desc,
             "representativeQueries": ["install an open-source AI coding agent on Windows", "run a coding task in Agent Flow Harness from a script",
                                       "send a prompt to AFH's local API", "set a goal for an AFH thread"]},
            {"identifier": "urn:air:agentflowharness.com:api:local-api", "displayName": "AFH local API",
             "type": "application/vnd.oai.openapi+json", "url": f"{SITE}/openapi.json",
             "description": "The HTTP API AFH serves on 127.0.0.1 while it is open: threads, prompts, replies, diffs, goals, approvals and schedules.",
             "representativeQueries": ["start an AFH thread and wait for the reply", "read the files an AFH thread changed",
                                       "approve a pending AFH action", "schedule a recurring AFH job"]},
            {"identifier": "urn:air:agentflowharness.com:docs:llms", "displayName": "Agent Flow Harness site index",
             "type": "text/markdown", "url": f"{SITE}/llms.txt", "description": "Every page of agentflowharness.com as Markdown.",
             "representativeQueries": ["what is Agent Flow Harness", "which AI providers does AFH support", "how do I install AFH"]},
        ],
    }, indent=1, ensure_ascii=False)
    put("well-known/mcp/server-card.json", json.dumps(mcp_card(website), indent=1, ensure_ascii=False))
    put("well-known/ai-catalog.json", catalog)
    put("well-known/ard.json", catalog)

    put("well-known/poppy.json", json.dumps({
        "protocol_version": "1.0",
        "organization": {"name": "Agent Flow Harness", "domain": "agentflowharness.com", "logo_uri": f"{SITE}/assets/mark.svg"},
        "web": {},
    }, indent=1))
    return made


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    for rel in build(Path(sys.argv[1]), Path(sys.argv[2])):
        print(rel)
