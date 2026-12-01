"""Build the AFH Store's starter plugins: one zip per folder in plugins/examples, into relay/store_seed.

The relay loads them at start as live, verified plugins owned by AFH (relay/store.py seed()); a new
version of an example goes up when its version in afh-plugin.json changes. deploy-relay.ps1 runs this.
"""

from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "plugins" / "examples"
OUT = ROOT / "relay" / "store_seed"
SKIP = {"__pycache__", ".git", "node_modules", "data"}
STAMP = (2026, 1, 1, 0, 0, 0)  # fixed times, so the same files make the same zip (and the same SHA-256)


def build(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            rel = f.relative_to(folder)
            if f.is_dir() or any(p in SKIP for p in rel.parts) or f.suffix in (".pyc", ".pyo"):
                continue
            info = zipfile.ZipInfo(rel.as_posix(), STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, f.read_bytes())
    return buf.getvalue()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.zip"):
        old.unlink()
    made = []
    for folder in sorted(p for p in SRC.iterdir() if (p / "afh-plugin.json").is_file()):
        manifest = json.loads((folder / "afh-plugin.json").read_text(encoding="utf-8"))
        name = f"{manifest['id']}-{manifest['version']}.zip"
        (OUT / name).write_bytes(build(folder))
        made.append(name)
    print("store seed: " + ", ".join(made))
    return 0


if __name__ == "__main__":
    sys.exit(main())
