"""What an "always allow" on a command may cover, and whether a later command is covered by it.

A command line is taken apart into its separate commands (at ``;``, ``&&``, ``||``, ``|``, new lines). "Always allow"
remembers the start of each one (``git status``, ``npm run test``, ``python -m pytest``), never the whole shell, and a
later command line passes only when every command in it is covered. Three things are never remembered and so ask every
time: commands that delete, send or take over (``rm``, ``curl``, ``ssh``, ``sudo``…), commands that write a file through
``>``, and lines AFH cannot see into ahead of time (``$(…)``, script blocks, an inline ``-c "…"`` script).

Works for bash and PowerShell lines alike; where the two disagree it takes the careful reading.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Part:
    """One command of a command line."""

    tokens: list[str] = field(default_factory=list)
    text: str = ""
    writes: bool = False  # sends its output into a real file with > or >>


_NOWHERE = {"/dev/null", "$null", "nul", "&1", "&2", "null"}
_VAULT = re.compile(r"\{\{\s*vault:[a-z0-9][a-z0-9_.-]{0,45}\s*\}\}", re.I)
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def parse(command: str) -> list[Part] | None:
    """The separate commands of a command line; None when part of it cannot be seen ahead of time."""
    s = _VAULT.sub("vault-item", command)  # a vault reference stands for one word, whatever value goes in
    s = s.replace("`\r\n", " ").replace("`\n", " ").replace("\\\r\n", " ").replace("\\\n", " ")
    parts: list[Part] = []
    tokens: list[str] = []
    cur: list[str] = []
    has_cur = False
    start = 0
    quote = ""
    redirect = False  # the next word is where a > sends the output
    writes = False
    i, n = 0, len(s)

    def end_token() -> None:
        nonlocal cur, has_cur, redirect, writes
        if has_cur:
            word = "".join(cur)
            if redirect:
                if word.lower() not in _NOWHERE:
                    writes = True
                redirect = False
            else:
                tokens.append(word)
        cur, has_cur = [], False

    def end_part(at: int) -> None:
        nonlocal tokens, start, writes, redirect
        end_token()
        if redirect:  # a > with nothing after it
            writes = True
        if tokens:
            parts.append(Part(tokens, s[start:at].strip(), writes))
        tokens, writes, redirect = [], False, False

    while i < n:
        c = s[i]
        nxt = s[i + 1] if i + 1 < n else ""
        if quote:
            if c == quote:
                quote = ""
            elif quote == '"' and (c == "`" or (c == "$" and nxt == "(") or (c == "\\" and nxt == '"')):
                return None
            else:
                cur.append(c)
            i += 1
            continue
        if c in "\"'":
            quote, has_cur = c, True
        elif c == "`" or c in "()" or (c == "\\" and nxt in "\"'"):
            return None
        elif c == "{":
            if not (cur and cur[-1] in "$@"):  # ${VAR} and HEAD@{1} are plain words; anything else hides commands
                return None
            close = s.find("}", i)
            if close < 0 or any(ch in s[i:close] for ch in " \t;|&"):
                return None
            cur.append(s[i:close + 1])
            i = close
        elif c == "}":
            return None
        elif c in " \t":
            end_token()
        elif c in ";\n\r":
            end_part(i)
            start = i + 1
        elif c == "|":
            end_part(i)
            if nxt == "|":
                i += 1
            start = i + 1
        elif c == "&":
            if nxt == "&":
                end_part(i)
                i += 1
                start = i + 1
            elif nxt == ">":  # bash: &> file
                end_token()
                redirect = True
                i += 1
            elif not tokens and not has_cur:  # PowerShell's call operator: & "C:\path\tool.exe"
                pass
            else:
                end_part(i)
                start = i + 1
        elif c == ">":
            if has_cur and not "".join(cur).isdigit():
                end_token()
            cur, has_cur = [], False
            if nxt == ">":
                i += 1
                nxt = s[i + 1] if i + 1 < n else ""
            if nxt == "&":  # 2>&1
                i += 2
                while i < n and s[i].isdigit():
                    i += 1
                continue
            redirect = True
        elif c == "<":
            if nxt == "<":  # a here-document's body would be read as commands
                return None
            end_token()
        else:
            cur.append(c)
            has_cur = True
        i += 1
    if quote:
        return None
    end_part(n)
    return parts


# Programs with sub-commands: the remembered start goes one word deeper (git status, not git).
_SUBS = {"git", "npm", "pnpm", "yarn", "bun", "pip", "pip3", "cargo", "go", "docker", "podman", "kubectl", "dotnet", "gh", "flutter", "dart",
         "npx", "uv", "uvx", "poetry", "conda", "brew", "apt", "apt-get", "winget", "choco", "scoop", "make", "gradle", "gradlew", "mvn", "terraform",
         "helm", "adb", "deno", "composer", "bundle", "rake", "mix", "swift", "xcodebuild", "pipx", "nx", "turbo", "afh"}
# ...and these pairs one deeper still (npm run build, docker compose up, gh pr view).
_DEEPER = {("npm", "run"), ("pnpm", "run"), ("yarn", "run"), ("bun", "run"), ("docker", "compose"), ("uv", "run"), ("uv", "pip"), ("poetry", "run"),
           ("git", "stash"), ("git", "remote"), ("dotnet", "ef"), ("flutter", "pub"), ("dart", "pub"), ("npm", "exec"), ("pnpm", "exec"), ("pnpm", "dlx")}
# Programs that run other code: remembered only together with the script or module they run.
_RUNNERS = {"python", "python3", "py", "node", "ruby", "perl", "php", "bash", "sh", "zsh", "fish", "pwsh", "powershell", "cmd", "lua", "tsx", "ts-node"}
_INLINE = {"-c", "-e", "-r", "--eval", "-p", "--print", "-command", "-encodedcommand", "-enc", "-ec", "/c", "/k", "-"}
# Never remembered: each use is asked. They delete, overwrite, send out, take over or run what they are handed.
_NEVER = {
    "rm", "rmdir", "del", "erase", "rd", "remove-item", "ri", "unlink", "shred", "format", "mkfs", "dd", "diskpart", "truncate", "clear-content",
    "mv", "move", "move-item", "mi", "ren", "rename", "rename-item", "rni", "set-content", "sc", "out-file", "add-content", "ac", "tee", "tee-object",
    "new-item", "ni", "copy-item", "cpi", "cp", "copy", "xcopy", "robocopy", "rsync", "install",
    "sudo", "su", "doas", "runas", "chmod", "chown", "chgrp", "icacls", "takeown", "attrib", "reg", "regedit", "set-executionpolicy", "setx",
    "set-itemproperty", "new-itemproperty", "remove-itemproperty", "schtasks", "crontab", "systemctl", "service", "launchctl", "net", "netsh",
    "invoke-expression", "iex", "eval", "exec", "source", ".", "xargs", "start-process", "saps", "start", "invoke-command", "icm", "nohup", "env",
    "command", "builtin", "time", "watch", "timeout", "nice", "call", "forfiles", "wsl", "open", "xdg-open", "explorer", "invoke-item", "ii",
    "curl", "wget", "invoke-webrequest", "iwr", "invoke-restmethod", "irm", "ssh", "scp", "sftp", "ftp", "nc", "ncat", "netcat", "telnet", "socat",
    "kill", "pkill", "killall", "taskkill", "stop-process", "spps", "shutdown", "reboot", "halt", "poweroff", "restart-computer", "stop-computer",
    "tar", "unzip", "7z", "expand-archive", "compress-archive", "gpg", "openssl", "certutil", "bitsadmin", "mshta", "rundll32", "regsvr32", "wscript", "cscript", "osascript", "security", "cmdkey", "mount", "umount",
}
_NEVER_SUB = {
    "git": {"push", "reset", "clean", "rebase", "checkout", "restore", "switch", "filter-branch", "filter-repo", "update-ref", "gc", "config", "rm", "mv", "am", "apply"},
    "npm": {"publish", "unpublish", "login", "adduser", "token", "owner", "access", "deprecate", "config", "exec"},
    "pnpm": {"publish", "login", "config", "exec", "dlx"}, "yarn": {"publish", "login", "config", "dlx"}, "bun": {"publish", "x"},
    "cargo": {"publish", "login", "yank", "owner"}, "pip": {"uninstall", "config"}, "pip3": {"uninstall", "config"},
    "docker": {"rm", "rmi", "system", "volume", "push", "login", "exec", "run", "kill", "prune"}, "podman": {"rm", "rmi", "system", "volume", "push", "login", "exec", "run"},
    "kubectl": {"delete", "apply", "exec", "replace", "patch", "drain", "cordon", "scale", "edit", "create", "set"},
    "terraform": {"apply", "destroy", "import", "state", "taint"}, "helm": {"install", "upgrade", "uninstall", "delete", "rollback"},
    "gh": {"auth", "secret", "api", "ssh-key", "gpg-key", "codespace", "extension", "alias", "config"},
    "adb": {"shell", "install", "uninstall", "push", "root", "reboot"}, "brew": {"uninstall", "remove"}, "apt": {"remove", "purge", "autoremove"},
    "apt-get": {"remove", "purge", "autoremove"}, "winget": {"uninstall"}, "choco": {"uninstall"}, "scoop": {"uninstall"}, "conda": {"remove", "uninstall"},
    "dotnet": {"nuget"}, "flutter": {"clean"}, "afh": {"provider", "providers", "key", "keys", "login", "logout"},
}
_NEVER_VERB = {"delete", "merge", "close", "edit", "transfer", "archive", "rename", "create", "comment", "review", "ready", "reopen", "upload", "sync", "set", "remove", "drop", "clear", "pop"}
# A harmless program that one flag turns into a changing one: never covered when the flag is there.
_FLAG_RISK = {"sed": ("-i",), "perl": ("-i", "-pi"), "find": ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fls"), "awk": ("-i",), "gawk": ("-i",),
              "git": ("-c", "--exec-path", "--upload-pack", "--receive-pack", "--force", "-f", "--hard", "-D"), "sort": ("-o", "--output"),
              "rg": ("--pre",), "fd": ("-x", "--exec", "-X"),
              "go": ("-exec", "-toolexec"), "npm": ("--script-shell",)}


def _name(word: str) -> str:
    low = word.lower()
    for ext in (".exe", ".cmd", ".bat", ".ps1"):
        if low.endswith(ext) and "/" not in low and "\\" not in low:
            return low[: -len(ext)]
    return low


def _words(part: Part, depth: int) -> list[str] | None:
    """The program and its first `depth - 1` plain words; None when a flag sits where a sub-command should be."""
    out = [_name(part.tokens[0])]
    for word in part.tokens[1:]:
        if len(out) >= depth:
            break
        if word.startswith("-"):
            return None
        out.append(word)
    return out if len(out) == depth else None


def start_of(part: Part) -> str | None:
    """What "always allow" would remember for this command; None when it must be asked every time."""
    if not part.tokens or part.writes:
        return None
    program = _name(part.tokens[0])
    if not program or program[0] in "$@%" or _ASSIGN.match(part.tokens[0]) or program in _NEVER:
        return None
    if any(flag_hit(program, part)):
        return None
    if program in _RUNNERS:
        rest = part.tokens[1:]
        if not rest:
            return None
        if rest[0].lower() == "-m" and len(rest) > 1 and program in ("python", "python3", "py"):
            return f"{program} -m {rest[1]}"
        if rest[0].lower() in _INLINE or rest[0].startswith("-") or rest[0].startswith("/"):
            return None
        return f"{program} {rest[0]}"
    if program not in _SUBS:
        return program
    two = _words(part, 2)
    if two is None or two[1].lower() in _NEVER_SUB.get(program, ()):
        return None
    if (program, two[1].lower()) in _DEEPER or program == "gh":
        three = _words(part, 3)
        if three is None or (program in ("gh", "git") and three[2].lower() in _NEVER_VERB):
            return None
        return " ".join(three)
    return " ".join(two)


def flag_hit(program: str, part: Part):
    flags = _FLAG_RISK.get(program, ())
    return (w for w in part.tokens[1:] if any(w == f or (len(f) == 2 and w.startswith(f) and not w.startswith("--")) or w.startswith(f + "=") for f in flags))


def covers(start: str, part: Part) -> bool:
    """Whether a remembered start covers this command."""
    want = start.split(" ")
    if part.writes or len(part.tokens) < len(want) or _name(part.tokens[0]) != want[0]:
        return False
    if any(a != b for a, b in zip(part.tokens[1:len(want)], want[1:])):
        return False
    return start_of(part) is not None  # the same program with a flag that changes what it does is asked again


def starts(command: str) -> list[str] | None:
    """Every start "always allow" would remember for a whole command line; None when any of it must be asked every time."""
    parts = parse(command)
    if not parts:
        return None
    out: list[str] = []
    for part in parts:
        s = start_of(part)
        if s is None:
            return None
        if s not in out:
            out.append(s)
    return out
