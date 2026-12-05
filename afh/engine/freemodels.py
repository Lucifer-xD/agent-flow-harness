"""Free models with no key: when one reaches its limit, the run moves to another free model by itself.

A free model is limited by the company that runs it (so many requests a minute or a day), and it can drop off
its gateway for a while. Neither is a reason to stop a task: the gateway has other free models. The model that
refused rests until its limit lifts, the same step goes out again on the next one, and a line in the chat says
so. Only for a gateway used without a key (see catalog.keyless_free); with a key it is the user's paid account
and their choice of model stands.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from . import limits as limitsmod
from .providers import catalog

if TYPE_CHECKING:
    from .core import Engine
    from .types import ModelInfo, Provider

GONE_REST = 3600  # a model its gateway can't serve right now: look again in an hour
BUSY_REST = 5 * 60  # an overloaded model
LONGEST = 6 * 3600
# what a gateway says of a model it no longer gives away: gone from its list, or free no more
_GONE = ("no endpoints", "no allowed providers", "not a valid model", "model not found", "model_not_found", "does not exist", "no longer available",
         "paid_model_auth_required", "sign in to use this model")

# (provider id, model id) -> rests until (epoch seconds). In memory only: a restart asks again.
resting: dict[tuple[str, str], float] = {}
gone: set[tuple[str, str]] = set()  # of those, the ones that rest because the gateway no longer has them (not a limit)


def applies(provider: "Provider") -> bool:
    return catalog.keyless_free(provider.config)


def refused(ev: dict) -> float:
    """Until when the model that gave this error should rest, or 0 when the error is not a limit."""
    now = time.time()
    kind, until = limitsmod.classify(ev)
    if kind == "used_up":
        return min(max(until, now + limitsmod.RATE_REST), now + LONGEST)
    if kind == "overloaded":
        return now + BUSY_REST
    text = f"{ev.get('message') or ''} {ev.get('response') or ''}".lower()
    if ev.get("status") == 404 or any(w in text for w in _GONE):
        return now + GONE_REST
    return 0.0


def is_gone(ev: dict) -> bool:
    return limitsmod.classify(ev)[0] == "other" and refused(ev) > 0


def rest(pid: str, model: str, until: float, left: bool = False) -> None:
    resting[(pid, model)] = until
    (gone.add if left else gone.discard)((pid, model))


def is_resting(pid: str, model: str) -> bool:
    return resting.get((pid, model), 0.0) > time.time()


def another(engine: "Engine", pid: str, current: "ModelInfo", images: bool = False) -> "ModelInfo | None":
    """The free model to carry on with: the gateway's own order (its router first), among those that are not
    resting, can use tools when the current one can, and have room for the same conversation."""
    out = [m for m in engine.models.get(pid, []) if not m.hidden and m.id != current.id and not is_resting(pid, m.id) and (m.tools or not current.tools)]
    if not out:
        return None
    room = min(current.context, 100_000)
    out.sort(key=lambda m: (m.context < room, images and "image" not in (m.input or [])))  # a stable sort: the list's order otherwise
    return out[0]


def ref_for(ref: dict, model: "ModelInfo") -> dict:
    """The same choice on another model: the effort level only when that model has it."""
    variant = ref.get("variant")
    return {**ref, "id": model.id, "variant": variant if variant in (model.variants or []) else None}


def label(pid: str, old: "ModelInfo", new: "ModelInfo") -> str:
    why = "is not available right now" if (pid, old.id) in gone else "reached its limit"
    return f"{old.name or old.id} {why}. Now using {new.name or new.id}."
