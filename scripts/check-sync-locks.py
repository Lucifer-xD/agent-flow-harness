"""The phone and the computer lock the account's one set the same way: each opens what the other made.

    python scripts/check-sync-locks.py [path to dart]

Runs app/tool/sync_check.dart (the phone's side) against afh/engine/sync.py (the computer's). Needs the Dart SDK
that comes with Flutter; nothing leaves this machine.

Where this Python can't start Dart (the Microsoft Store Python hides the folder Dart keeps its packages in), the
same check in steps, from app/:

    dart run tool/sync_check.dart make > D/phone.json
    python ../scripts/check-sync-locks.py prepare D
    dart run tool/sync_check.dart open D/job.json > D/opened.json
    dart run tool/sync_check.dart wrap D/wrapjob.json > D/box.json
    python ../scripts/check-sync-locks.py verify D
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from afh.engine import sync  # noqa: E402


def _read(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig")
    return json.loads(text[text.index("{"):])


def prepare(d: Path) -> None:
    """The phone made D/phone.json: the computer opens it, and makes what the phone is to open."""
    made = _read(d / "phone.json")
    key = sync._unb64(made["key"])
    assert sync.key_id(key) == made["keyId"], "the key's id differs"
    doc = sync.unseal(key, made["blob"])
    assert doc["providers"]["openai"]["entry"]["name"] == "OpenAI ✓" and doc["providers"]["openai"]["by"] == "هاتف", doc
    print("ok  the computer opens a set the phone locked")
    mine_priv, mine_pub = sync._pair()
    key2 = os.urandom(32)
    blob = sync.seal(key2, {"v": 1, "providers": {"groq": {"rev": 9, "by": "كمبيوتر", "entry": {"id": "groq", "name": "Groq ✓"}}}, "choices": {}})
    (d / "job.json").write_text(json.dumps({"key": sync._b64(key2), "blob": blob, "priv": made["priv"], "from": mine_pub,
                                            "box": sync.wrap(mine_priv, made["pub"], key2)}), encoding="utf-8")
    (d / "wrapjob.json").write_text(json.dumps({"key": made["key"], "priv": made["priv"], "pub": mine_pub}), encoding="utf-8")
    (d / "computer.json").write_text(json.dumps({"priv": mine_priv, "key2": sync._b64(key2)}), encoding="utf-8")


def verify(d: Path) -> None:
    made, mine, got = _read(d / "phone.json"), _read(d / "computer.json"), _read(d / "opened.json")
    key2 = sync._unb64(mine["key2"])
    assert got["keyId"] == sync.key_id(key2) and got["doc"]["providers"]["groq"]["entry"]["name"] == "Groq ✓" and got["doc"]["providers"]["groq"]["by"] == "كمبيوتر", got
    assert got["unwrapped"] == mine["key2"], "the phone opened another key"
    print("ok  the phone opens a set the computer locked, and the key the computer left for it")
    assert sync.unwrap(mine["priv"], made["pub"], _read(d / "box.json")["box"]) == sync._unb64(made["key"]), "the computer opened another key"
    print("ok  the computer opens the key the phone left for it")


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] in ("prepare", "verify"):
        (prepare if sys.argv[1] == "prepare" else verify)(Path(sys.argv[2]))
        return
    exe = sys.argv[1] if len(sys.argv) > 1 else "dart"

    def dart(out: Path, *args: str) -> None:
        run = subprocess.run([exe, "run", "tool/sync_check.dart", *args], cwd=ROOT / "app", capture_output=True, text=True, encoding="utf-8", shell=os.name == "nt")
        if run.returncode:
            raise SystemExit(run.stderr or run.stdout)
        out.write_text(run.stdout, encoding="utf-8")

    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        dart(d / "phone.json", "make")
        prepare(d)
        dart(d / "opened.json", "open", str(d / "job.json"))
        dart(d / "box.json", "wrap", str(d / "wrapjob.json"))
        verify(d)


if __name__ == "__main__":
    main()
