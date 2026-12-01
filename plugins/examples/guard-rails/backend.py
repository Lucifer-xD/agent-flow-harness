"""Guard rails: a tool_before hook that blocks dangerous shell commands before they run."""

import re

ALWAYS = [
    (r"\brm\s+(-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r)[a-z]*\s+(/|~|\*|/\*|[a-z]:\\?)(\s|$)", "deletes a whole disk or home folder"),
    (r"\bformat(\.com)?\s+[a-z]:", "formats a drive"),
    (r"\b(drop|truncate)\s+(database|schema)\b", "drops a database"),
    (r"\bmkfs(\.\w+)?\s", "formats a disk"),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "is a fork bomb"),
]
FORCE = (r"\bgit\s+push\b.*(\s--force\b|\s-f\b|\s--force-with-lease\b)", "force-pushes")


def activate(afh):
    def rules():
        out = list(ALWAYS)
        if afh.setting("forcePush", True):
            out.append(FORCE)
        for line in str(afh.setting("patterns", "") or "").splitlines():
            if line.strip():
                out.append((line.strip(), f"matches your pattern {line.strip()}"))
        return out

    @afh.hook("tool_before")
    def check(call, info):
        if call["tool"] not in ("shell", "bash"):
            return None
        command = str(call["input"].get("command") or "")
        for pattern, why in rules():
            try:
                if re.search(pattern, command, re.IGNORECASE):
                    afh.log.info("blocked %r", command)
                    return {"block": f"Guard rails stopped this command because it {why}. Find a safer way, or ask the user to run it."}
            except re.error:
                continue
        return None

    @afh.command("guard", "What Guard rails blocks")
    async def show(args, info):
        lines = [f"- {why}" for _, why in rules()]
        return {"reply": "Guard rails blocks commands that:\n" + "\n".join(lines)}
