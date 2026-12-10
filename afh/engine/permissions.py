"""Approval rules per thread, and the ask-the-user flow the tools go through."""

from __future__ import annotations

import asyncio
import fnmatch
from typing import Callable

from . import shellrules
from .types import PermissionDenied, event, new_id

# Marks a thread that is never asked (the "bypass" mode). Full access still stops for the few things that are asked
# whatever the rules say: an address only a web page gave, a secrets file, another project's vault item. A thread with
# this rule does not: the user chose to be asked nothing. What a rule denies stays denied.
BYPASS = {"action": "bypass", "resource": "*", "effect": "allow"}

# Thread modes, as ordered rules: the last matching rule wins.
MODE_RULES: dict[str, list[dict]] = {
    "bypass": [{"action": "*", "resource": "*", "effect": "allow"}, BYPASS],
    "full": [{"action": "*", "resource": "*", "effect": "allow"}],
    "ask": [
        {"action": "*", "resource": "*", "effect": "allow"},
        {"action": "edit", "resource": "*", "effect": "ask"},
        {"action": "shell", "resource": "*", "effect": "ask"},
    ],
    "readonly": [
        {"action": "*", "resource": "*", "effect": "allow"},
        {"action": "edit", "resource": "*", "effect": "deny"},
        {"action": "shell", "resource": "*", "effect": "deny"},
    ],
}
# Sensible defaults on top of every mode: secrets files always ask.
BASE_RULES = [{"action": "read", "resource": "*.env", "effect": "ask"}, {"action": "read", "resource": "*.env.*", "effect": "ask"}]


def rules_for_mode(mode: str) -> list[dict]:
    if mode == "bypass":
        return [dict(r) for r in MODE_RULES["bypass"]]  # nothing on top: not even the ask about secrets files
    return [*MODE_RULES.get(mode, MODE_RULES["ask"]), *BASE_RULES]


def bypasses(rules: list[dict] | None) -> bool:
    """These rules belong to a thread that is never asked."""
    return any(r.get("action") == "bypass" and r.get("effect") == "allow" for r in rules or [])


def mode_of(rules: list[dict]) -> str:
    """Best-effort inverse of rules_for_mode, for the UI's mode pill."""
    if bypasses(rules):
        return "bypass"
    effects = {(r.get("action"), r.get("resource")): r.get("effect") for r in rules}
    e = effects.get(("edit", "*"))
    return "readonly" if e == "deny" else "ask" if e == "ask" else "full"


def _match(pattern: str, value: str) -> bool:
    if pattern == "*":
        return True
    value = value.replace("\\", "/")
    pattern = pattern.replace("\\", "/")
    return fnmatch.fnmatch(value, pattern) or fnmatch.fnmatch(value.rsplit("/", 1)[-1], pattern)


_RANK = {"allow": 0, "ask": 1, "deny": 2}


def _command_effect(rules: list[dict], command: str) -> str:
    """allow | ask | deny for a command line: every command in it is judged on its own, and the strictest wins.

    A rule for all commands ("*") covers anything. A remembered start ("git status", saved by "Always allow") covers
    one command that begins so. An older pattern rule ("git *") is matched against each command, never across a
    `;` or `&&`. An allow that is not for everything never covers a line AFH cannot see into, or a `>` into a file."""
    parts = shellrules.parse(command)
    worst = "allow"
    for part in (parts if parts else [None]):
        effect = "allow"
        for r in rules:
            if r.get("action") not in ("*", "shell"):
                continue
            res, eff = str(r.get("resource", "*")), r.get("effect", "allow")
            if res == "*":
                hit = True
            elif r.get("match") == "start":
                hit = part is not None and shellrules.covers(res, part)
            elif eff == "allow":
                hit = part is not None and not part.writes and _match(res, part.text)
            else:
                hit = _match(res, command) or (part is not None and _match(res, part.text))
            if hit:
                effect = eff  # last match wins
        if _RANK[effect] > _RANK[worst]:
            worst = effect
    return worst


def decide(rules: list[dict], action: str, resources: list[str]) -> str:
    """allow | ask | deny for an action on these resources (the strictest across resources)."""
    worst = "allow"
    for res in resources or ["*"]:
        if action == "shell":
            effect = _command_effect(rules, res)
        else:
            effect = "allow"
            for r in rules:
                if r.get("action") in ("*", action) and _match(str(r.get("resource", "*")), res):
                    effect = r.get("effect", "allow")  # last match wins
        if _RANK[effect] > _RANK[worst]:
            worst = effect
    return worst


def remembered(rules: list[dict], action: str, resources: list[str], metadata: dict | None = None) -> list[dict] | None:
    """The rules an "Always allow" on this request adds; None when it is something that is asked every time.

    Never more than what the user was shown: a command's own start, this app tool, this skill, this site. Only file
    changes are remembered as a whole ("all file changes in this thread"), since that is what the card says."""
    if action == "edit":
        return [{"action": "edit", "resource": "*", "effect": "allow"}]
    if action == "shell":
        command = str((metadata or {}).get("command") or "")
        if len(resources) != 1 or resources[0] != command:  # an install step shown as a command: not a command line
            return None
        parts = shellrules.parse(command)
        if not parts:
            return None
        out: list[dict] = []
        for part in parts:
            if _command_effect(rules, part.text) == "allow" and not part.writes:
                continue
            start = shellrules.start_of(part)
            if start is None:
                return None
            rule = {"action": "shell", "resource": start, "effect": "allow", "match": "start"}
            if rule not in out:
                out.append(rule)
        return out or None
    out = []
    for res in resources:
        if action == "web" and "://" in res:
            scheme, rest = res.split("://", 1)
            res = f"{scheme}://{rest.split('/', 1)[0].split('?', 1)[0]}/*"
        elif action == "web" and res.startswith("search:"):
            res = "search:*"
        rule = {"action": action, "resource": res, "effect": "allow"}
        if rule not in out:
            out.append(rule)
    return out or None


def remembered_label(rules: list[dict] | None) -> str:
    """What "Always allow" covers, in a few words for the button."""
    if not rules:
        return ""
    if rules[0]["action"] == "edit":
        return "file changes"
    return ", ".join(str(r["resource"]) for r in rules[:4]) + (" …" if len(rules) > 4 else "")


class Gate:
    """One thread's permission gate: evaluates rules and asks the user through the event stream."""

    def __init__(self, session_id: str, rules: list[dict], publish: Callable[[dict], None], pending: dict[str, "Request"], on_rules_changed: Callable[[list[dict]], None]):
        self.session_id = session_id
        self.rules = rules
        self.publish = publish
        self.pending = pending
        self.on_rules_changed = on_rules_changed
        self.why_denied: Callable[[str, list[str]], str] | None = None  # the personal agent's rules say it in their own words

    @property
    def bypass(self) -> bool:
        """The thread is in the "bypass" mode: nothing is put to the user. Read from the rules, so it follows the thread
        when its mode changes in the middle of a run."""
        return bypasses(self.rules)

    async def require(self, action: str, resources: list[str], metadata: dict | None = None) -> None:
        effect = decide(self.rules, action, resources)
        if self.bypass and effect != "deny":
            return
        must_ask = bool((metadata or {}).get("outside"))  # an address only outside content gave (engine/outside.py): asked whatever the rules say
        if effect == "allow" and not must_ask:
            return
        if effect == "deny":
            raise PermissionDenied(self.why_denied(action, resources) if self.why_denied else f"'{action}' is not allowed in this thread (read-only or denied by its rules)")
        keep = None if must_ask else remembered(self.rules, action, resources, metadata)
        req = Request(self.session_id, action, resources, metadata or {}, keep)
        self.pending[req.id] = req
        self.publish(event("permission.asked", self.session_id, **{k: v for k, v in req.to_dict().items() if k != "sessionID"}))
        try:
            decision, message = await req.future
        finally:
            self.pending.pop(req.id, None)
        self.publish(event("permission.replied", self.session_id, id=req.id, decision=decision))
        if decision == "always" and keep:  # with nothing to remember, "always" is a yes for this once
            self.rules = [*self.rules, *(r for r in keep if r not in self.rules)]
            self.on_rules_changed(self.rules)
        elif decision == "reject":
            raise PermissionDenied(message or "The user rejected this action.")

    async def ask_user(self, action: str, metadata: dict) -> tuple[str, str | None, list | None]:
        """Always wait for the user, whatever the thread's rules (questions are not permissions).
        Returns (decision, message, answers)."""
        req = Request(self.session_id, action, [], metadata, [{"action": action, "resource": "*", "effect": "allow"}])
        self.pending[req.id] = req
        self.publish(event("permission.asked", self.session_id, id=req.id, action=action, resources=[], metadata=metadata, save=["*"]))
        try:
            decision, message = await req.future
        finally:
            self.pending.pop(req.id, None)
        self.publish(event("permission.replied", self.session_id, id=req.id, decision=decision))
        return decision, message, req.answers


class Request:
    def __init__(self, session_id: str, action: str, resources: list[str], metadata: dict, keep: list[dict] | None = None):
        self.keep = keep  # what "Always allow" would remember; None = asked every time
        self.id = new_id("per")
        self.session_id = session_id
        self.action = action
        self.resources = resources
        self.metadata = metadata
        self.answers: list | None = None  # what the user picked, for "question" requests
        self.future: asyncio.Future = asyncio.get_event_loop().create_future()

    def to_dict(self) -> dict:
        # `save`: what "Always allow" remembers (empty: this is asked every time, so there is no such button).
        # `always`: the same in words for the button ("git status, npm run test").
        return {"id": self.id, "sessionID": self.session_id, "action": self.action, "resources": self.resources, "metadata": self.metadata,
                "save": [str(r["resource"]) for r in self.keep or []], "always": remembered_label(self.keep)}

    def reply(self, decision: str, message: str | None = None, answers: list | None = None) -> None:
        if not self.future.done():
            self.answers = answers
            self.future.set_result((decision, message))
