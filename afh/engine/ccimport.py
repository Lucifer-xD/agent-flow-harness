"""Bringing the user's Claude Code sessions into AFH, so work already started there goes on here.

Claude Code keeps every session as a file on this computer, whether it ran in a terminal or in the Claude app's Code
tab: ``~/.claude/projects/<folder>/<session id>.jsonl``, one line per event. AFH lists them (a picker shows them; the
user picks some or all), then turns each picked one into an AFH thread: the same folder, the messages, the thinking and
every tool card with its result. The thread remembers the Claude Code session, so its next message resumes that very
session in Claude Code (claudecode.py, ``--resume``): nothing starts over.

Only files on this computer are read. Nothing leaves it, and no Claude sign-in is touched."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from .types import new_id, now_ms

log = logging.getLogger("afh.ccimport")

HEAD_BYTES = 2 << 20  # enough of a file's start for its folder and first message
TAIL_BYTES = 1 << 20  # and of its end for the newest title and model
TOOL_TEXT = 24_000  # a tool's output kept per card; longer output is cut
_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
_WRAPPED = re.compile(r"^\s*<(command-name|command-message|command-args|local-command-stdout|local-command-stderr|local-command-caveat|bash-input|bash-stdout|bash-stderr)>", re.S)
_cache: dict[str, tuple[float, int, dict | None]] = {}


def claude_home() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def _files() -> list[Path]:
    root = claude_home() / "projects"
    if not root.is_dir():
        return []
    return [f for d in root.iterdir() if d.is_dir() for f in d.glob("*.jsonl") if f.is_file()]


def _ms(ts: Any) -> int | None:
    if not isinstance(ts, str) or not ts:
        return None
    try:
        return int(dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


_INTERRUPTED = re.compile(r"\[Request interrupted by user[^\]]*\]")  # Claude Code's own note when you stopped it, not your words


def _user_text(content: Any) -> str:
    """What the person typed, without the notes Claude Code adds around it."""
    if isinstance(content, str):
        parts = [content]
    elif isinstance(content, list):
        parts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
    else:
        return ""
    out = []
    for t in parts:
        if not isinstance(t, str) or _WRAPPED.match(t):
            continue
        t = _REMINDER.sub("", t).strip()
        if t and not t.startswith("Caveat: The messages below") and not _INTERRUPTED.fullmatch(t):
            out.append(t)
    return "\n\n".join(out)


def _lines(raw: bytes, cut_start: bool) -> list[dict]:
    text = raw.decode("utf-8", "replace").splitlines()
    if cut_start and text:
        text = text[1:]  # the first line may be a piece
    out = []
    for line in text:
        if not line.strip():
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict):
            out.append(d)
    return out


def _summary(f: Path) -> dict | None:
    """One session as the picker shows it, read from the start and the end of its file only."""
    st = f.stat()
    with open(f, "rb") as fh:
        head = _lines(fh.read(HEAD_BYTES), False)
        tail: list[dict] = []
        if st.st_size > HEAD_BYTES:
            fh.seek(max(HEAD_BYTES, st.st_size - TAIL_BYTES))
            tail = _lines(fh.read(), True)
    cwd = branch = app = first = ""
    earlier: list[str] = []  # the files this one goes on from (see list_sessions)
    for d in head:
        if d.get("type") == "derived-from" and isinstance(d.get("sessions"), list):
            earlier += [str(x["id"]) for x in d["sessions"] if isinstance(x, dict) and x.get("type") == "claude_code_session" and x.get("id")]
        cwd = cwd or str(d.get("cwd") or "")
        branch = branch or str(d.get("gitBranch") or "")
        app = app or str(d.get("entrypoint") or "")
        if not first and d.get("type") == "user" and not d.get("isMeta") and not d.get("isSidechain") and not d.get("isCompactSummary"):
            first = _user_text((d.get("message") or {}).get("content"))
    title = model = latest = ""
    last = 0
    for d in head + tail:
        if d.get("type") == "custom-title" and d.get("customTitle"):
            title = str(d["customTitle"])
        if d.get("type") == "assistant" and not d.get("isSidechain"):
            model = str((d.get("message") or {}).get("model") or model)
        if d.get("type") == "user" and not d.get("isMeta") and not d.get("isSidechain") and not d.get("isCompactSummary"):
            latest = _user_text((d.get("message") or {}).get("content")) or latest
        last = max(last, _ms(d.get("timestamp")) or 0)
    # A file that goes on from a compacted one opens with the summary and what came with it, often more than the
    # head read here: its first own words are then further in. The newest words stand in for them.
    first = first or latest
    if not first and not (title and earlier):
        return None  # nothing was ever asked in it
    title = title or first.strip().splitlines()[0][:90]
    return {"id": f.stem, "title": title, "first": first[:240], "directory": cwd, "exists": bool(cwd) and os.path.isdir(cwd),
            "branch": branch, "app": "desktop" if app == "claude-desktop" else "terminal",  # cli, sdk-cli and the rest run in a terminal
            "model": model if model and not model.startswith("<") else "", "modified": last or int(st.st_mtime * 1000),
            "size": st.st_size, "file": str(f), "earlier": sorted(set(earlier) - {f.stem})}


def list_sessions(engine: Any = None) -> list[dict]:
    """Every Claude Code session on this computer, newest first, each marked when it is already in AFH."""
    done = imported(engine) if engine is not None else {}
    out = []
    for f in _files():
        try:
            st = f.stat()
            hit = _cache.get(str(f))
            if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
                s = hit[2]
            else:
                s = _summary(f)
                _cache[str(f)] = (st.st_mtime, st.st_size, s)
        except OSError as err:
            log.info("claude code session %s not read: %s", f.name, err)
            continue
        if s:
            out.append({k: v for k, v in s.items() if k not in ("file", "earlier")}
                       | {"thread": done.get(s["id"]), "_earlier": s.get("earlier") or [], "_folder": f.parent.name})
    # The Claude app goes on in a new file each time it compacts a conversation (or forks, or starts it again), and
    # the new file names the ones before it. They are one conversation, the one the app shows once: only its newest
    # file is listed, the one Claude Code goes on with, and how many files came before it.
    # Only files in the same folder: a session started from inside another one (by a tool, a script, another app)
    # names that one too, and is a conversation of its own.
    folder = {s["id"]: s["_folder"] for s in out}
    for s in out:
        s["_earlier"] = [e for e in s["_earlier"] if folder.get(e) == s["_folder"]]
    older = {e for s in out for e in s["_earlier"]}
    shown = []
    for s in out:
        parts = s.pop("_earlier")
        s.pop("_folder")
        if s["id"] in older:  # an older part, also when it was brought in before this was known
            continue
        shown.append(s | ({"parts": len(parts) + 1} if parts else {}))
    shown.sort(key=lambda s: s["modified"], reverse=True)
    return shown


def imported(engine: Any) -> dict[str, str]:
    """Claude Code session id -> the AFH thread that holds it."""
    out: dict[str, str] = {}
    try:
        rows = engine.store.db.execute("SELECT id, metadata FROM session WHERE metadata LIKE '%claudeCode%'").fetchall()
    except Exception:
        return out
    for sid, meta in rows:
        try:
            cc = ((json.loads(meta or "{}").get("afh") or {}).get("claudeCode") or {})
        except ValueError:
            continue
        for key in ("importedFrom", "session"):
            if cc.get(key):
                out.setdefault(str(cc[key]), sid)
    return out


def show_folders(directories) -> list[str]:
    """Put these folders in the sidebar's project list, where AFH shows a folder's threads. A thread brought in from a
    folder that is not a project yet would be in AFH but in no list. Returns the folders it added."""
    from .. import store as appstore

    settings = appstore.load_settings()
    projects = list(settings.get("projects") or [])
    have = {os.path.normcase(p) for p in projects}
    added = []
    for d in directories:
        if not d or not os.path.isdir(d):
            continue
        d = str(Path(d).resolve())
        if os.path.normcase(d) not in have:
            have.add(os.path.normcase(d))
            added.append(d)
    if added:
        patch: dict[str, Any] = {"projects": projects + added}
        if not settings.get("lastProject"):
            patch["lastProject"] = added[0]  # AFH just installed: no folder open yet, so the sidebar shows that one
        appstore.save_settings(patch)
    return added


SHOWN_KEY = "claudeImportFolders"
FINISHED_KEY = "claudeImportFinished"


def finished_once(engine: Any) -> None:
    """Threads brought in before 1.77.4 were left as if a run were going in them, so a restart within 12 hours of the
    session's last message ran a turn of its own in it: once, every brought thread with nothing running is finished."""
    from .. import store as appstore

    if (appstore.load_settings().get("flags") or {}).get(FINISHED_KEY):
        return
    appstore.save_settings({"flags": {FINISHED_KEY: True}})
    try:
        rows = engine.store.db.execute("SELECT id, metadata FROM session WHERE idle IS NULL AND metadata LIKE '%claude-code%'").fetchall()
    except Exception:
        return
    for sid, meta in rows:
        try:
            if ((json.loads(meta or "{}").get("afh") or {}).get("importedFrom")) == "claude-code" and sid not in engine.runs:
                engine.store.mark_finished(sid)
        except ValueError:
            continue


def show_folders_once(engine: Any) -> None:
    """Threads brought in by 1.77.0 went to folders that were no project, so the sidebar never showed them: once,
    put those folders in the list."""
    from .. import store as appstore

    if (appstore.load_settings().get("flags") or {}).get(SHOWN_KEY):
        return
    dirs = []
    try:
        rows = engine.store.db.execute("SELECT id, directory, metadata, updated FROM session WHERE metadata LIKE '%claudeCode%' AND archived = 0").fetchall()
    except Exception:
        return
    for sid, directory, meta, updated in rows:
        try:
            m = json.loads(meta or "{}")
        except ValueError:
            continue
        afh = m.get("afh") or {}
        if afh.get("importedFrom") != "claude-code":
            continue
        cc = afh.get("claudeCode") or {}
        f = _find(str(cc.get("importedFrom") or ""))
        if f is not None and cc.get("session"):
            # 1.77.0 took the folder the work ended in; Claude Code resumes the session only in the one it began in
            right = _started_in(f, (_summary(f) or {}).get("directory"))
            if right and right != directory and os.path.isdir(right):
                cc["directory"] = right
                engine.store.update_session(sid, directory=right, metadata=m, updated=updated)
                directory = right
        dirs.append(directory)
    show_folders(dirs)
    appstore.save_settings({"flags": {SHOWN_KEY: True}})


def _started_in(f: Path, *folders: str | None) -> str:
    """The folder a session belongs to. Claude Code files a session under the folder it started in
    (projects/<that path with every other character as ->) and resumes it only from there, even when the work moved
    to another folder later on; the first of these that matches it, else the first one given."""
    given = [d for d in folders if d]
    for d in given:
        if re.sub(r"[^A-Za-z0-9]", "-", d) == f.parent.name:
            return d
    return given[0] if given else ""


def _find(session_id: str) -> Path | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", session_id or ""):
        return None
    for f in _files():
        if f.stem == session_id:
            return f
    return None


# ---- one session as an AFH thread ----------------------------------------------------------------


def point_after(session_id: str, message: str) -> str | None:
    """The line of a session's record that a reply (its message id) ends on, the results of its tools included: where
    `--resume-session-at` cuts. None when the record does not hold it (stopped before it was written, another computer)."""
    f = _find(session_id)
    if not f or not message:
        return None
    last, calls = None, set()
    with open(f, "rb") as fh:
        for raw in fh:
            if b'"uuid"' not in raw:
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("isSidechain") or not d.get("uuid"):
                continue
            m = d.get("message") if isinstance(d.get("message"), dict) else {}
            body = [c for c in m.get("content") or [] if isinstance(c, dict)] if isinstance(m.get("content"), list) else []
            if d.get("type") == "assistant" and m.get("id") == message:
                last = str(d["uuid"])
                calls |= {str(c.get("id")) for c in body if c.get("type") == "tool_use"}
            elif last and d.get("type") == "user" and any(c.get("type") == "tool_result" and str(c.get("tool_use_id")) in calls for c in body):
                last = str(d["uuid"])
    return last


def _chain(f: Path) -> list[int]:
    """Offsets of the lines on the session's current path: from its newest message back to the first, across
    summaries (a compacted session keeps its earlier part) and leaving out branches the user went back from."""
    parent: dict[str, tuple[str | None, int]] = {}
    leaf = None
    with open(f, "rb") as fh:
        pos = 0
        for raw in fh:
            here = pos
            pos += len(raw)
            if b'"uuid"' not in raw:
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("isSidechain"):
                continue
            uid = d.get("uuid")
            if not uid:
                continue
            # every line with an id is a link of the chain (attachments, notices too); only messages are shown
            keep = d.get("type") in ("user", "assistant")
            parent[uid] = (d.get("parentUuid") or d.get("logicalParentUuid"), here if keep else -1)
            if keep:
                leaf = uid
    out: list[int] = []
    seen: set[str] = set()
    while leaf and leaf in parent and leaf not in seen:
        seen.add(leaf)
        up, off = parent[leaf]
        if off >= 0:
            out.append(off)
        leaf = up
    return out[::-1]


def _tool_output(body: Any) -> list[dict]:
    out: list[dict] = []
    if isinstance(body, str):
        out.append({"type": "text", "text": body})
    elif isinstance(body, list):
        for x in body:
            if not isinstance(x, dict):
                continue
            if x.get("type") == "text":
                out.append({"type": "text", "text": str(x.get("text") or "")})
            elif x.get("type") == "image":
                out.append({"type": "text", "text": "[picture]"})
    for x in out:
        if len(x["text"]) > TOOL_TEXT:
            x["text"] = x["text"][:TOOL_TEXT] + f"\n… ({len(x['text']) - TOOL_TEXT} more characters in Claude Code's own record)"
    return out or [{"type": "text", "text": "(no output)"}]


def convert(f: Path, ref: dict) -> tuple[list[dict], dict]:
    """The session's messages as AFH messages, and what is known about it (folder, model, times, the last id)."""
    from .claudecode import afh_input, afh_name

    msgs: list[dict] = []
    tools: dict[str, dict] = {}
    info: dict[str, Any] = {"directory": "", "model": "", "created": None, "updated": None}
    cur: dict | None = None
    with open(f, "rb") as fh:
        for off in _chain(f):
            fh.seek(off)
            try:
                d = json.loads(fh.readline())
            except ValueError:
                continue
            when = _ms(d.get("timestamp")) or now_ms()
            info["created"] = info["created"] or when
            info["updated"] = when
            info["directory"] = info["directory"] or str(d.get("cwd") or "")
            m = d.get("message") or {}
            if d.get("type") == "user":
                if d.get("isCompactSummary"):
                    # what Claude Code read in place of the conversation before it (in earlier files when it went on in
                    # a new one): shown as AFH shows its own summaries, folded
                    said = _user_text(m.get("content"))
                    if said:
                        msgs.append({"id": new_id("msg"), "type": "compaction", "text": said, "time": {"created": when},
                                     "metadata": {"via": "claude-code", "imported": True}})
                    continue
                if d.get("isMeta"):
                    continue
                content = m.get("content")
                if isinstance(content, list):
                    for c in content:
                        if isinstance(c, dict) and c.get("type") == "tool_result":
                            part = tools.get(str(c.get("tool_use_id") or ""))
                            if not part:
                                continue
                            out = _tool_output(c.get("content"))
                            st = {"input": part["state"]["input"], "content": out, "metadata": {"via": "claude-code", "imported": True}}
                            if c.get("is_error"):
                                text0 = out[0].get("text", "")
                                part["state"] = {"status": "error", **st, "error": {"type": "ToolError", "message": text0[:500]}}
                            else:
                                part["state"] = {"status": "completed", **st}
                            part["time"]["completed"] = when
                text = _user_text(content)
                pics = sum(1 for c in content if isinstance(c, dict) and c.get("type") == "image") if isinstance(content, list) else 0
                if pics:
                    text = (text + "\n\n" if text else "") + " ".join(["[picture]"] * pics)
                if text:
                    cur = None
                    msgs.append({"id": new_id("msg"), "type": "user", "text": text, "time": {"created": when}})
            elif d.get("type") == "assistant":
                if d.get("isApiErrorMessage"):
                    continue
                mid = str(m.get("id") or d.get("uuid") or "")
                model = str(m.get("model") or "")
                if model and not model.startswith("<"):
                    info["model"] = model
                if cur is None or cur.get("ccMessage") != mid:
                    cur = {"id": new_id("msg"), "type": "assistant", "agent": "build", "model": ref, "content": [], "via": "claude-code",
                           "ccMessage": mid, "time": {"created": when, "completed": when}, "finish": "stop",
                           "tokens": {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}}
                    msgs.append(cur)
                cur["time"]["completed"] = when
                u = m.get("usage") or {}
                if u:
                    cur["tokens"] = {"input": int(u.get("input_tokens") or 0), "output": int(u.get("output_tokens") or 0), "reasoning": 0,
                                     "cache": {"read": int(u.get("cache_read_input_tokens") or 0), "write": int(u.get("cache_creation_input_tokens") or 0)}}
                for c in m.get("content") or []:
                    if not isinstance(c, dict):
                        continue
                    ct = c.get("type")
                    if ct == "text" and c.get("text"):
                        cur["content"].append({"type": "text", "text": c["text"], "ordinal": sum(p["type"] == "text" for p in cur["content"])})
                    elif ct == "thinking" and c.get("thinking"):
                        cur["content"].append({"type": "reasoning", "text": c["thinking"], "ordinal": sum(p["type"] == "reasoning" for p in cur["content"]),
                                               "time": {"created": when, "completed": when}})
                    elif ct == "tool_use":
                        name, tid = str(c.get("name") or "tool"), str(c.get("id") or new_id("call"))
                        part = {"type": "tool", "id": tid, "name": afh_name(name), "cc": {"name": name}, "time": {"created": when},
                                "state": {"status": "error", "input": afh_input(name, c.get("input") or {}), "content": [],
                                          "error": {"type": "aborted", "message": "No result was saved for this step"}}}
                        cur["content"].append(part)
                        cur["finish"] = "tool-calls"
                        tools[tid] = part
    msgs = [x for x in msgs if x["type"] in ("user", "compaction") or x["content"]]
    return msgs, info


def _model_ref(model: str, have: list[str]) -> str:
    """The id the picker knows the session's model by: Claude Code's own name for it, one the list has (a thread on a
    model that is not listed would move to another provider)."""
    from .claudecode import _cached_models

    listed = _cached_models().get("models") or []
    for m in listed:
        if model and model in (m.get("resolvedModel"), m.get("value")) and (not have or m.get("value") in have):
            return str(m["value"])
    if model in have:
        return model
    for family in ("opus", "sonnet", "haiku", "fable"):
        if family in model:
            if family in have or not have:
                return family
            near = next((h for h in have if family in h), None)
            if near:
                return near
    return next((h for h in ("sonnet", "opus") if h in have), have[0] if have else "sonnet")


def import_sessions(engine: Any, ids: list[str]) -> dict:
    """Each picked session as an AFH thread. One already imported opens the thread it is in instead."""
    from . import permissions as perm

    done = imported(engine)
    out: dict[str, Any] = {"imported": [], "existing": [], "failed": []}
    for cid in ids:
        if cid in done:
            out["existing"].append({"id": cid, "thread": done[cid]})
            continue
        f = _find(cid)
        if f is None:
            out["failed"].append({"id": cid, "error": "Not found on this computer"})
            continue
        try:
            summary = _summary(f) or {}
            info_ref = {"providerID": "claude-code", "id": "sonnet"}
            msgs, info = convert(f, info_ref)
            if not msgs:
                out["failed"].append({"id": cid, "error": "Nothing was said in it"})
                continue
            have = [m.id for m in (getattr(engine, "models", {}) or {}).get("claude-code", []) if not getattr(m, "hidden", False)]
            ref = {"providerID": "claude-code", "id": _model_ref(info["model"], have)}
            for x in msgs:
                if x["type"] == "assistant":
                    x["model"] = ref
            directory = _started_in(f, summary.get("directory"), info["directory"]) or str(Path.home())
            here = os.path.isdir(directory)
            cc: dict[str, Any] = {"importedFrom": cid, "directory": directory, "upto": msgs[-1]["id"]}
            if here:
                cc["session"] = cid  # its next message resumes this very session in Claude Code
            s = engine.store.create_session(directory if here else str(Path.home()), title=summary.get("title") or None, agent="build", model=ref,
                                            permissions=perm.rules_for_mode("ask"), metadata={"afh": {"mode": "ask", "claudeCode": cc,
                                                                                                         "importedFrom": "claude-code"}})
            tokens = {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
            for x in msgs:
                engine.store.add_message(s["id"], x)
                t = x.get("tokens")
                if t:
                    for k in ("input", "output"):
                        tokens[k] += t.get(k, 0)
                    for k in ("read", "write"):
                        tokens["cache"][k] += t["cache"].get(k, 0)
            engine.store.update_session(s["id"], tokens=tokens, created=info["created"] or now_ms(), updated=info["updated"] or now_ms())
            # nothing ran here: never taken for a run that AFH's closing cut off (resumed on its own at the next start)
            engine.store.mark_finished(s["id"])
            out["imported"].append({"id": cid, "thread": s["id"], "messages": len(msgs), "folderMissing": not here})
        except Exception as err:
            log.warning("claude code session %s not imported: %s", cid, err)
            out["failed"].append({"id": cid, "error": str(err) or err.__class__.__name__})
    folders = []
    for item in out["imported"] + out["existing"]:
        s = engine.store.get_session(item["thread"])
        if s:
            item["directory"] = s["location"]["directory"]
            folders.append(item["directory"])
    out["projectsAdded"] = show_folders(folders)  # so every thread it brings is in the sidebar, under its folder
    return out
