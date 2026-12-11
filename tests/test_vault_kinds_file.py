"""The phone's tests read the vault's kinds from a file written out of the engine: it must be the engine's own list."""

import json
from pathlib import Path

from afh.engine import vault


def test_the_phones_copy_of_the_kinds_is_the_engines():
    path = Path(__file__).resolve().parent.parent / "app" / "test" / "vault_types.json"
    assert json.loads(path.read_text(encoding="utf-8")) == vault.types()
