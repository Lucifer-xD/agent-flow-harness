"""Files Rafiq sends the user: a song, a video, a report. They stand in his chat with a player or a download button, on
every device, and go out on Telegram too.

Two ways lead here. `send_file` is his own tool, in both his modes. Claude Code also has one of its own, SendUserFile,
which by itself reaches only the Claude app: what it sends is kept here as well, so the chat the user is reading has it.

A sent file is copied into AFH's own folder first. He often makes one in a temporary folder that is cleaned later, or
writes over it with the next version, and what was sent has to stay what it was.
"""

from __future__ import annotations

import logging
import mimetypes
import os
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import Any

from .tools.files import BaseTool, ToolError
from .types import ToolContext, ToolResult, ToolSpec

log = logging.getLogger("afh.sentfiles")

NAME = "send_file"
CLAUDE = "SendUserFile"  # Claude Code's own tool for it
MOST = 10  # files in one go
BIGGEST = 1024 * 1024 * 1024
PIECE = 4 * 1024 * 1024  # what one request carries of a file, so a long song crosses the AFH server like a short one
STAMP = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}-")
# what the standard table lacks, or gets wrong on a Windows whose registry was changed by another program
MIMES = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav", ".ogg": "audio/ogg", ".opus": "audio/ogg",
         ".oga": "audio/ogg", ".flac": "audio/flac", ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime",
         ".mkv": "video/x-matroska", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
         ".svg": "image/svg+xml", ".pdf": "application/pdf", ".csv": "text/csv", ".md": "text/markdown", ".txt": "text/plain", ".json": "application/json",
         ".zip": "application/zip", ".html": "text/html", ".htm": "text/html"}


def mime_of(name: str) -> str:
    return MIMES.get(Path(name).suffix.lower()) or mimetypes.guess_type(name)[0] or "application/octet-stream"


def folder() -> Path:
    from .. import store

    f = store.AFH_DIR / "sent"
    f.mkdir(parents=True, exist_ok=True)
    return f


def _clean(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")[-120:] or "file"


def _keep(path: Path) -> Path:
    """A copy of it that stays. When there is no room for one, the file itself."""
    try:
        if path.resolve().parent == folder().resolve():
            return path  # sent again
        to = folder() / f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}-{_clean(path.name)}"
        shutil.copyfile(path, to)
        return to
    except OSError as exc:
        log.warning("keeping a copy of a sent file: %s", exc)
        return path


def _find(raw: Any, directory: str) -> Path:
    text = str(raw or "").strip().strip('"')
    if text.startswith("file:"):
        from urllib.parse import unquote, urlsplit

        text = unquote(urlsplit(text).path)
        if os.name == "nt" and re.match(r"^/[A-Za-z]:", text):
            text = text[1:]
    p = Path(text).expanduser()
    return p if p.is_absolute() else Path(directory or ".") / p


def entry(path: Path, name: str = "") -> dict:
    name = name or STAMP.sub("", path.name)
    return {"name": name, "path": str(path), "mime": mime_of(name), "size": path.stat().st_size}


def keep(paths: Any, directory: str, caption: str = "") -> tuple[list[dict], list[str]]:
    """The files as the chat shows them, copied to stay: (the entries, what was wrong with the others)."""
    out, wrong = [], []
    for raw in [paths] if isinstance(paths, str) else list(paths or []):
        p = _find(raw, directory)
        try:
            if not p.is_file():
                wrong.append(f"{raw}: there is no such file" + (" (it is a folder: zip it first)" if p.is_dir() else ""))
                continue
            if p.stat().st_size > BIGGEST:
                wrong.append(f"{raw}: over 1 GB")
                continue
            if len(out) >= MOST:
                wrong.append(f"{raw}: {MOST} files at a time")
                continue
            out.append(entry(_keep(p), STAMP.sub("", p.name)))
        except OSError as exc:
            wrong.append(f"{raw}: {exc}")
    if out and caption.strip():
        out[-1]["caption"] = caption.strip()[:1000]
    return out, wrong


def of_part(part: dict, directory: str = "") -> list[dict]:
    """What one step sent the user. A SendUserFile from before AFH kept them is read from what it was given."""
    if part.get("type") != "tool" or part.get("name") not in (NAME, CLAUDE):
        return []
    state = part.get("state") if isinstance(part.get("state"), dict) else {}
    if state.get("status") != "completed":
        return []
    sent = (state.get("metadata") or {}).get("sent")
    if isinstance(sent, list):
        return [f for f in sent if isinstance(f, dict) and f.get("path")]
    inp = state.get("input") if isinstance(state.get("input"), dict) else {}
    out = []
    for raw in inp.get("files") or [] if isinstance(inp.get("files"), list) else []:
        p = _find(raw, directory)
        try:
            if p.is_file():
                out.append(entry(p))
        except OSError:
            continue
    if out and str(inp.get("caption") or "").strip():
        out[-1]["caption"] = str(inp["caption"]).strip()[:1000]
    return out


def piece(path: Path, at: int, most: int = PIECE) -> bytes:
    with path.open("rb") as f:
        f.seek(max(0, int(at)))
        return f.read(min(max(1, int(most)), PIECE))


class SendFileTool(BaseTool):
    """His own way to hand the user a file."""

    spec = ToolSpec(
        name=NAME,
        description=(
            "Give the user one or more files in this chat: a song or a recording (they get a player), a video, a picture, a PDF, a "
            "document, a zip, anything. It is the only way a file reaches them: they are usually on their phone or another "
            "computer, where a path on this one opens nothing, so never answer with a path alone. Whatever they asked you to make, "
            "download or find as a file, send it with this when it is ready. `files` are paths on this computer; `caption` is an "
            "optional line under them. They can play or open it in the chat, save it and share it. On Telegram it arrives there too."
        ),
        parameters={
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MOST, "description": "Paths on this computer."},
                "caption": {"type": "string", "description": "A short line under the files, in the user's language. Optional."},
            },
            "required": ["files"],
        },
    )

    async def _run(self, ctx: ToolContext, input: dict) -> ToolResult:
        import asyncio

        paths = input.get("files") or input.get("file") or input.get("path")
        if not paths:
            raise ToolError("Give `files`: the paths of what to send.")
        sent, wrong = await asyncio.to_thread(keep, paths, ctx.directory, str(input.get("caption") or ""))
        if not sent:
            raise ToolError("Nothing was sent. " + "; ".join(wrong))
        said = "Sent, it is in the user's chat now: " + ", ".join(f["name"] for f in sent)
        return ToolResult(said + (".\nNot sent: " + "; ".join(wrong) if wrong else "."), metadata={"sent": sent})
