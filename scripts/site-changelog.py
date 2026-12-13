"""Writes the website's changelog page from CHANGELOG.md, so the two never drift:

    python scripts/site-changelog.py

Every `## version (date)` in CHANGELOG.md becomes one release on website/changelog.html (between the two
`<!-- releases -->` marks). The first is "Latest". Releases listed in MAJOR get the big treatment."""

import html
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "website" / "changelog.html"
MAJOR = {"1.60.0", "1.59.0", "1.54.0", "1.46.0", "1.41.0", "1.36.0", "1.34.0", "1.26.0", "1.21.0", "1.20.0", "1.9.0", "1.0"}


def inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]*)\)", r'<a href="\2">\1</a>', out)
    return out


def releases(md: str) -> list[dict]:
    found = []
    for block in re.split(r"^## ", md, flags=re.M)[1:]:
        head, _, body = block.partition("\n")
        m = re.match(r"(.+?)\s*\((\d{4})-(\d\d)-(\d\d)\)\s*(.*)$", head.strip())  # a title may follow the date
        if not m:
            continue
        name = m.group(1).strip()
        version, _, rest = name.partition(" and ")
        rel = {"version": version.strip(), "rest": rest.strip(), "day": date(int(m.group(2)), int(m.group(3)), int(m.group(4))), "title": m.group(5).strip(), "parts": []}
        items: list[str] | None = None
        for line in body.splitlines():
            if not line.strip():
                continue
            t = re.match(r"^\*\*(.+)\*\*$", line.strip())
            if t and not rel["parts"] and (not rel["title"] or rel["title"] == m.group(5).strip()):
                rel["title"] = t.group(1)
            elif re.match(r"^\s*[-*] ", line):
                if items is None:
                    items = []
                    rel["parts"].append(items)
                items.append(re.sub(r"^\s*[-*] ", "", line))
            elif items is not None and line.startswith(" "):
                items[-1] += " " + line.strip()
            else:
                items = None
                rel["parts"].append(line.strip())
        found.append(rel)
    return found


def render(rel: dict, latest: bool) -> str:
    v = rel["version"]
    anchor = "v" + re.sub(r"[^0-9A-Za-z.]+", "-", v).strip("-")
    day = rel["day"]
    when = f"{day.strftime('%b')} {day.day}, {day.year}"
    cls = "cl-rel" + (" latest" if latest else "") + (" major" if v in MAJOR else "")
    side = [f'<h2><a href="#{anchor}">{html.escape(v)}</a></h2>']
    if rel["rest"]:
        side.append(f"<span>{html.escape(rel['rest'])}</span>")
    side.append(f'<time datetime="{day.isoformat()}">{when}</time>')
    if latest:
        side.append('<em class="badge green">Latest</em>')
    body = []
    if rel["title"]:
        body.append(f'            <p class="title">{inline(rel["title"])}</p>')
    for part in rel["parts"]:
        if isinstance(part, list):
            body.append("            <ul>\n" + "\n".join(f"              <li>{inline(i)}</li>" for i in part) + "\n            </ul>")
        else:
            body.append(f"            <p>{inline(part)}</p>")
    return (f'        <article class="{cls}" id="{anchor}">\n          <header class="cl-side">{"".join(side)}</header>\n'
            f'          <div class="cl-body">\n' + "\n".join(body) + "\n          </div>\n        </article>")


def main() -> None:
    rels = releases((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    page = PAGE.read_text(encoding="utf-8")
    a, b = "<!-- releases -->", "<!-- /releases -->"
    start, end = page.index(a) + len(a), page.index(b)
    out = "\n" + "\n\n".join(render(r, i == 0) for i, r in enumerate(rels)) + "\n        "
    PAGE.write_text(page[:start] + out + page[end:], encoding="utf-8", newline="\n")
    print(f"website/changelog.html: {len(rels)} releases, latest {rels[0]['version']}")


if __name__ == "__main__":
    main()
