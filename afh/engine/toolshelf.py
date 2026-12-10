"""Connected apps' tools on a shelf: named when wanted, instead of all described in every request.

Every tool of every connected app (MCP server) used to be sent with its full description and schema in every
request. A handful is fine; a user with twenty apps sends hundreds of tools, tens of thousands of tokens the model
reads on each step and mostly never uses, and models pick worse from a long list.

When the connected apps' tools pass a size, only the ones this thread has used or looked up stay in the request. The
rest go on the shelf: one small tool, `tools`, finds them by what they do (the best matches are ready to call from
the next step on) or by exact name. Below the size nothing changes.

What a thread has taken off the shelf is read back from the thread itself (its `tools` calls and the app tools it
called), so it survives a restart and needs no store of its own.
"""

from __future__ import annotations

import json
import re

from .tools.files import BaseTool, ToolError, str_arg
from .types import ToolContext, ToolResult, ToolSpec

AT_TOOLS = 24  # more connected-app tools than this...
AT_CHARS = 30_000  # ...or their descriptions and schemas longer than this: the shelf is used
TAKE = 5  # matches of a search that are ready to call at once
MORE = 12  # further matches named in the result
NAME = "tools"


def _size(tool) -> int:
    return len(tool.spec.name) + len(tool.spec.description or "") + len(json.dumps(tool.spec.parameters or {}, ensure_ascii=False))


def needed(tools: list) -> bool:
    return len(tools) > AT_TOOLS or sum(_size(t) for t in tools) > AT_CHARS


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9؀-ۿ]+", (text or "").lower()) if len(w) > 1]


def search(tools: list, query: str) -> list:
    """The tools that fit `query`, best first: words in the name count most, then the app's name, then the description."""
    want = _words(query)
    if not want:
        return []
    scored = []
    for t in tools:
        name = _words(t.spec.name)
        app = _words(getattr(t, "server", ""))
        text = set(_words(t.spec.description or ""))
        score = 0
        for w in want:
            if w in name or any(w in n or n in w for n in name if len(n) > 3):
                score += 3
            elif w in app:
                score += 2
            elif w in text:
                score += 1
        if score:
            scored.append((score, -len(t.spec.name), t))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [t for _, _, t in scored]


def taken(engine, sid: str, every: list) -> set[str]:
    """Names this thread has off the shelf: what its `tools` calls handed it, and any app tool it has called."""
    known = engine.shelf.get(sid)
    if known is None:
        known = set()
        names = {t.spec.name for t in every}
        for m in engine.store.list_messages(sid):
            if m.get("type") != "assistant":
                continue
            for p in m.get("content", []):
                if p.get("type") != "tool":
                    continue
                if p.get("name") in names:
                    known.add(p["name"])
                elif p.get("name") == NAME:
                    known.update(n for n in ((p.get("state") or {}).get("metadata") or {}).get("ready") or [] if n in names)
        engine.shelf[sid] = known
    return known


def arrange(engine, session: dict, apps: list) -> list:
    """The connected apps' tools as this thread gets them: all of them, or the ones it has taken plus the shelf."""
    if not apps or (engine.settings().get("agent") or {}).get("toolShelf", True) is False or not needed(apps):
        return apps
    have = taken(engine, session["id"], apps)
    return [t for t in apps if t.spec.name in have] + [ShelfTool(engine, apps)]


class ShelfTool(BaseTool):
    def __init__(self, engine, apps: list):
        self.engine = engine
        self.apps = apps
        per: dict[str, int] = {}
        for t in apps:
            per[getattr(t, "server", "app")] = per.get(getattr(t, "server", "app"), 0) + 1
        listing = ", ".join(f"{name} ({n})" for name, n in sorted(per.items()))
        self.spec = ToolSpec(
            name=NAME,
            description=(
                f"The user's connected apps have {len(apps)} tools; to keep requests small only the ones this thread has used are "
                "listed to you. This finds the rest. Give `query` (what you want to do, a few words: \"send email\", \"list pull "
                f"requests\") and the best {TAKE} matches are ready to call from your next step on, with more named below them; or "
                "give `names` to get exact tools by name. Look here before you tell the user something cannot be done, and before "
                f"you reach for the browser to do what an app's tool could do. Connected now: {listing}."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "What you want to do, in a few words."},
                    "names": {"type": "array", "items": {"type": "string"}, "description": "Exact tool names to get, as a result of this tool gave them."},
                },
            },
        )

    async def _run(self, ctx: ToolContext, input: dict) -> ToolResult:
        query = str_arg(input, "query", required=False).strip()
        names = [str(n) for n in (input.get("names") or []) if isinstance(n, (str, int))]
        if not query and not names:
            raise ToolError("Give `query` (what you want to do) or `names` (exact tool names).")
        by_name = {t.spec.name: t for t in self.apps}
        ready = [by_name[n] for n in names if n in by_name]
        unknown = [n for n in names if n not in by_name]
        found = search(self.apps, query) if query else []
        ready += [t for t in found[:TAKE] if t not in ready]
        more = [t for t in found[TAKE:TAKE + MORE] if t not in ready]
        taken(self.engine, ctx.session_id, self.apps).update(t.spec.name for t in ready)
        lines: list[str] = []
        if ready:
            lines.append("Ready to call from your next step on:")
            lines += [f"- {t.spec.name} ({getattr(t, 'server', 'app')}): {' '.join((t.spec.description or '').split())[:220]}" for t in ready]
        if more:
            lines.append("\nAlso matching (get one with `names`):")
            lines += [f"- {t.spec.name}: {' '.join((t.spec.description or '').split())[:120]}" for t in more]
        if unknown:
            lines.append("\nNo tool has this name: " + ", ".join(unknown) + ". Search with `query` instead.")
        if not ready and not more:
            lines.append(f"Nothing among the connected apps' tools matches \"{query}\". Try other words (the app's name, or the "
                         "thing it acts on); if no app does it, do it another way or tell the user which app to connect.")
        return ToolResult(text="\n".join(lines), is_error=not ready and not more and bool(unknown),
                          metadata={"query": query, "ready": [t.spec.name for t in ready], "more": [t.spec.name for t in more]})
