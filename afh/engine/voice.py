"""Voice input: speech recorded by the mic button becomes text in the composer.

With "ChatGPT (chat)" signed in (a free account works) the audio goes to ChatGPT's own dictation, the one
behind the mic button of chatgpt.com: accurate in any language, Arabic included, and it only writes down
what was said; it is not a model here and takes part in nothing else. Without that sign-in, or when another
provider is picked in Settings → Agent → Voice, it goes to the `/audio/transcriptions` endpoint (Whisper-style)
of a provider you set up: Groq or OpenAI by default, or any OpenAI-compatible one (a local Whisper server too).
"""
from __future__ import annotations

import os

import httpx

from . import config as provcfg

DEFAULT_MODELS = {"groq": "whisper-large-v3-turbo", "openai": "gpt-4o-mini-transcribe"}
EXTENSIONS = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav"}


def chatgpt(pid: str = ""):
    """The signed-in "ChatGPT (chat)" of this computer (the one called ``pid``, if given), or None. One that is switched
    off, or kept only for dictation, still counts: writing down speech is all this asks of it."""
    for c in provcfg._configs(only=pid, all_=True):
        if c.kind == "chatgpt-web" and (c.auth or {}).get("type") == "chatgpt-web":
            return c
    return None


async def _chatgpt(audio: bytes, mime: str, c) -> str:
    """ChatGPT's own dictation (``/backend-api/transcribe``) with this computer's sign-in."""
    from . import auth
    from .providers.sse import NETWORK_ERRORS, join_url, make_client

    r = None
    for again in (False, True):
        try:
            base, signed = await auth.prepare(c, None, force=again)
            async with make_client(signed) as client:
                client.headers.pop("content-type", None)  # the form sets its own
                r = await client.post(join_url(base, "/backend-api/transcribe"), headers={"accept": "*/*"},
                                      files={"file": (f"speech.{EXTENSIONS.get(mime, 'webm')}", audio, mime)})
        except NETWORK_ERRORS as exc:
            raise ValueError(f"ChatGPT could not be reached for dictation: {exc}") from exc
        except RuntimeError as exc:  # the sign-in is gone or cannot be refreshed
            raise ValueError(str(exc) or "Sign in to ChatGPT (chat) again in Settings → Models & accounts.") from exc
        if r.status_code not in (401, 403) or again:
            break
    if r.status_code >= 400:
        if r.status_code in (401, 403):
            raise ValueError("ChatGPT (chat) needs signing in again for dictation: Settings → Models & accounts.")
        if r.status_code == 429:
            raise ValueError("ChatGPT's dictation is used up on this account for now. Try again in a while.")
        raise ValueError(f"ChatGPT's dictation failed ({r.status_code}).")
    try:
        return str(r.json().get("text") or "").strip()
    except ValueError:
        return ""


def pick(settings: dict) -> tuple[str, str, str]:
    """(base url, api key, model) for transcription, or a ValueError saying what to set up."""
    voice = settings.get("voice") or {}
    providers = provcfg.load()["providers"]
    wanted = voice.get("provider") or ""
    order = [wanted] if wanted else ["groq", "openai"]
    for pid in order:
        p = providers.get(pid) or {}
        key = p.get("api_key") or ""
        if not key and pid in ("groq", "openai"):
            key = os.environ.get(f"{pid.upper()}_API_KEY", "")
        base = p.get("base_url") or {"groq": "https://api.groq.com/openai/v1", "openai": "https://api.openai.com/v1"}.get(pid, "")
        if base and (key or wanted):  # a chosen provider may be a local server without a key
            return base.rstrip("/"), key, voice.get("model") or DEFAULT_MODELS.get(pid, "whisper-1")
    if wanted:
        raise ValueError(f"The voice provider {wanted!r} isn't set up any more — pick another in Settings → Agent → Voice")
    raise ValueError("Voice typing needs ChatGPT (chat) signed in (a free account works) or a Groq or OpenAI key: Settings → Models & accounts")


async def transcribe(audio: bytes, mime: str, settings: dict) -> str:
    mime = mime.split(";")[0].strip() or "audio/webm"
    wanted = (settings.get("voice") or {}).get("provider") or ""
    c = chatgpt(wanted)
    if c is not None:
        try:
            return await _chatgpt(audio, mime, c)
        except ValueError:
            if wanted:
                raise
            try:  # automatic: a key you added can still write it down
                pick(settings)
            except ValueError:
                pass
            else:
                return await _whisper(audio, mime, settings)
            raise
    return await _whisper(audio, mime, settings)


async def _whisper(audio: bytes, mime: str, settings: dict) -> str:
    base, key, model = pick(settings)
    form = {"model": model, "response_format": "json"}
    language = ((settings.get("voice") or {}).get("language") or "").strip()
    if language:
        form["language"] = language
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(f"{base}/audio/transcriptions", headers=headers, data=form,
                              files={"file": (f"speech.{EXTENSIONS.get(mime, 'webm')}", audio, mime)})
    if r.status_code >= 400:
        try:
            err = r.json().get("error")
            msg = err.get("message") if isinstance(err, dict) else err
        except ValueError:
            msg = r.text[:200]
        raise ValueError(f"Transcription failed ({r.status_code}): {msg or r.reason_phrase}")
    return str(r.json().get("text") or "").strip()
