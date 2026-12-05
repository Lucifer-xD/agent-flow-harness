"""Phone notifications with the app closed (Firebase Cloud Messaging).

A phone signed in to an AFH account hands the relay its push token. A computer on the same account (the one the
user's agent lives on) asks the relay to notify the account's phones: the title and the text go to Google's FCM for
those tokens and are not kept here. A token FCM no longer knows is forgotten.

The service account that may send is a JSON key file on the server (AFH_FCM_KEY_FILE), never in the repository.
Without it the relay answers that notifications are not set up, and nothing else changes.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from pathlib import Path

import httpx

log = logging.getLogger("afh.relay.push")
KEY_FILE = Path(os.environ.get("AFH_FCM_KEY_FILE", "/etc/afh-relay-fcm.json"))
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TITLE_MOST, BODY_MOST = 80, 500
_key: dict | None = None
_key_at = 0.0
_access: tuple[str, float] = ("", 0.0)


def _load() -> dict | None:
    """The service account, read again at most once a minute (so a key put there later is picked up)."""
    global _key, _key_at
    if _key is not None or time.time() - _key_at < 60:
        return _key
    _key_at = time.time()
    try:
        data = json.loads(KEY_FILE.read_text(encoding="utf-8"))
        if data.get("project_id") and data.get("client_email") and data.get("private_key"):
            _key = data
    except (OSError, ValueError):
        _key = None
    return _key


def ready() -> bool:
    return _load() is not None


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _assertion(key: dict) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    now = int(time.time())
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64(json.dumps({"iss": key["client_email"], "scope": SCOPE, "aud": key.get("token_uri") or "https://oauth2.googleapis.com/token",
                              "iat": now, "exp": now + 3000}).encode())
    signer = serialization.load_pem_private_key(key["private_key"].encode(), password=None)
    sig = signer.sign(f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{head}.{claims}.{_b64(sig)}"


async def _token(client: httpx.AsyncClient, key: dict) -> str:
    global _access
    if _access[0] and _access[1] - time.time() > 120:
        return _access[0]
    r = await client.post(key.get("token_uri") or "https://oauth2.googleapis.com/token",
                          data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": _assertion(key)}, timeout=20)
    r.raise_for_status()
    got = r.json()
    _access = (str(got["access_token"]), time.time() + float(got.get("expires_in") or 3000))
    return _access[0]


def message(token: str, platform: str, title: str, body: str, data: dict | None = None) -> dict:
    """One FCM message. Android gets data only, at high priority: the app's own service decides whether to show it
    (it stays quiet while the app is on screen). An iPhone gets a plain alert, which the system shows itself."""
    title, body = title.strip()[:TITLE_MOST], body.strip()[:BODY_MOST]
    fields = {str(k): str(v)[:200] for k, v in (data or {}).items() if v is not None}
    msg: dict = {"token": token, "data": {**fields, "title": title, "body": body}}
    if platform == "ios":
        msg["notification"] = {"title": title, "body": body}
        msg["apns"] = {"payload": {"aps": {"sound": "default", "thread-id": fields.get("kind") or "afh"}}}
    else:
        msg["android"] = {"priority": "HIGH", "ttl": "86400s"}
    return {"message": msg}


async def send(rows: list[dict], title: str, body: str, data: dict | None = None) -> tuple[int, list[str]]:
    """Notify these phones ([{token, platform}]). Returns how many FCM took, and the tokens it no longer knows."""
    key = _load()
    if not key or not rows:
        return 0, []
    sent, gone = 0, []
    async with httpx.AsyncClient() as client:
        access = await _token(client, key)
        url = f"https://fcm.googleapis.com/v1/projects/{key['project_id']}/messages:send"
        for row in rows:
            try:
                r = await client.post(url, json=message(row["token"], row.get("platform") or "android", title, body, data),
                                      headers={"authorization": f"Bearer {access}"}, timeout=20)
            except httpx.HTTPError as exc:
                log.warning("fcm: %s", type(exc).__name__)
                continue
            if r.status_code == 200:
                sent += 1
            elif r.status_code == 404 or (r.status_code == 400 and "registration token" in r.text.lower()):
                gone.append(row["token"])
            else:
                log.warning("fcm answered %s", r.status_code)
    return sent, gone
