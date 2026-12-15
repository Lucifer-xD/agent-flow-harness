"""A stand-in for the `claude` program in the Claude subscription tests: it speaks the same print-mode stream (stream-json
in and out, permission questions on the stream) with a scripted turn, and its sign-in by link and code. FAKE_CLAUDE_LOG gets the arguments and every line
AFH sent; FAKE_CLAUDE_SCRIPT picks the turn ("work", "deny", "signed-out")."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

LOG = os.environ.get("FAKE_CLAUDE_LOG")
SCRIPT = os.environ.get("FAKE_CLAUDE_SCRIPT", "work")
REMOTE = os.environ.get("FAKE_CLAUDE_REMOTE")  # it has Remote Control (the `remote_control` request works)
APP = os.environ.get("FAKE_CLAUDE_APP")  # a file: its words are "typed in the Claude app" while it runs
LOCK = threading.Lock()
SID = "11111111-2222-3333-4444-555555555555"
n = 0


def log(kind, obj):
    if LOG:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": kind, "data": obj}) + "\n")


def out(obj):
    with LOCK:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def chat(text):
    """A plain reply, no tools."""
    out({"type": "system", "subtype": "init", "session_id": SID, "model": "claude-haiku-test", "claude_code_version": "9.9.9", "permissionMode": "default", "tools": []})
    ev({"type": "message_start", "message": {"id": f"msg_c{time.time_ns()}", "usage": {"input_tokens": 50, "output_tokens": 1}}})
    ev({"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})
    ev({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}})
    ev({"type": "content_block_stop", "index": 0})
    ev({"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 3}})
    ev({"type": "message_stop"})
    out({"type": "result", "subtype": "success", "is_error": False, "result": text, "session_id": SID, "num_turns": 1})


def from_the_app():
    """Remote Control: what the user types in the Claude app comes in, is said back (--replay-user-messages), answered."""
    while True:
        time.sleep(0.1)
        if APP and os.path.exists(APP):
            try:
                said = Path(APP).read_text(encoding="utf-8")
                os.remove(APP)
            except OSError:
                continue
            out({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": said}]}, "session_id": SID, "parent_tool_use_id": None, "isReplay": True})
            chat("Hello from the app side.")


def read():
    while True:
        line = sys.stdin.readline()
        if not line:
            return None
        if line.strip():
            obj = json.loads(line)
            log("in", obj)
            return obj


def ask(name, inp, tid):
    """A permission question; returns AFH's answer."""
    global n
    n += 1
    rid = f"perm-{n}"
    out({"type": "control_request", "request_id": rid, "request": {"subtype": "can_use_tool", "tool_name": name, "input": inp, "tool_use_id": tid}})
    while True:
        obj = read()
        if obj is None:
            sys.exit(0)
        if obj.get("type") == "control_response" and obj["response"].get("request_id") == rid:
            return obj["response"]["response"]


def ev(e):
    out({"type": "stream_event", "event": e, "parent_tool_use_id": None, "session_id": SID})


def tool_message(mid, tid, name, inp, text=None):
    ev({"type": "message_start", "message": {"id": mid, "usage": {"input_tokens": 100, "cache_read_input_tokens": 50, "output_tokens": 1}}})
    i = 0
    if text:
        ev({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}})
        ev({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "Let me plan this."}})
        ev({"type": "content_block_stop", "index": 0})
        ev({"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}})
        for piece in (text[:5], text[5:]):
            ev({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": piece}})
        ev({"type": "content_block_stop", "index": 1})
        i = 2
    ev({"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": tid, "name": name, "input": {}}})
    raw = json.dumps(inp)
    for k in range(0, len(raw), 7):  # cut mid-key, as the real stream does
        ev({"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": raw[k:k + 7]}})
    ev({"type": "content_block_stop", "index": i})
    ev({"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 40}})
    ev({"type": "message_stop"})
    out({"type": "assistant", "message": {"id": mid, "model": "claude-haiku", "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]},
         "parent_tool_use_id": None, "session_id": SID})


def result(tid, text, error=False, structured=None):
    obj = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": error}]},
           "parent_tool_use_id": None, "session_id": SID}
    if structured is not None:
        obj["tool_use_result"] = structured
    out(obj)


def turn():
    out({"type": "system", "subtype": "init", "session_id": SID, "model": "claude-haiku-test", "claude_code_version": "9.9.9", "permissionMode": "default",
         "tools": ["Read", "Write", "Edit", "Bash", "AskUserQuestion", "TodoWrite"]})
    if SCRIPT == "signed-out":
        out({"type": "assistant", "message": {"id": "x", "model": "<synthetic>", "content": [{"type": "text", "text": "Not logged in · Please run /login"}]},
             "error": "authentication_failed", "parent_tool_use_id": None, "session_id": SID})
        out({"type": "result", "subtype": "success", "is_error": True, "result": "Not logged in · Please run /login", "session_id": SID, "num_turns": 1})
        return
    if SCRIPT == "send":  # it hands the user a song with its own tool, and the temporary file is gone a moment later
        song = os.environ["FAKE_CLAUDE_SONG"]
        tool_message("msg_s1", "tu_send", "SendUserFile", {"files": [song], "caption": "The song you asked for", "status": "normal"})
        result("tu_send", "1 file delivered to user.")
        chat("Here it is.")
        return
    # 1. write a file, after asking
    path = os.path.join(os.getcwd(), "hello.txt")
    inp = {"file_path": path, "content": "hello from claude\n"}
    tool_message("msg_1", "tu_write", "Write", inp, text="I'll write the file.")
    answer = ask("Write", inp, "tu_write")
    if answer["behavior"] == "allow":
        Path(path).write_text(answer["updatedInput"]["content"], encoding="utf-8")
        result("tu_write", f"File created successfully at: {path}")
    else:
        result("tu_write", f"Permission to use Write has been denied. {answer.get('message', '')}", error=True)
        out({"type": "result", "subtype": "success", "is_error": False, "result": "stopped", "session_id": SID, "num_turns": 1,
             "permission_denials": [{"tool_name": "Write"}]})
        return
    # 2. a question for the user
    q = {"questions": [{"question": "Which colour?", "header": "Colour", "options": [{"label": "Red", "description": ""}, {"label": "Blue", "description": ""}], "multiSelect": False}]}
    tool_message("msg_2", "tu_q", "AskUserQuestion", q)
    answer = ask("AskUserQuestion", q, "tu_q")
    picked = answer.get("updatedInput", {}).get("answers", {})
    result("tu_q", f"User has answered your questions: {json.dumps(picked)}", structured={"questions": q["questions"], "answers": picked})
    # 3. a to-do list (Claude Code doesn't ask for this one)
    todos = {"todos": [{"content": "Write the file", "status": "completed", "activeForm": "Writing the file"},
                       {"content": "Pick a colour", "status": "in_progress", "activeForm": "Picking a colour"}]}
    tool_message("msg_3", "tu_todo", "TodoWrite", todos)
    result("tu_todo", "Todos have been modified successfully")
    # 4. the answer
    ev({"type": "message_start", "message": {"id": "msg_4", "usage": {"input_tokens": 120, "output_tokens": 1}}})
    ev({"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})
    ev({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": f"Done. You picked {picked.get('Which colour?', '?')}."}})
    ev({"type": "content_block_stop", "index": 0})
    ev({"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 12}})
    ev({"type": "message_stop"})
    out({"type": "result", "subtype": "success", "is_error": False, "result": "Done.", "session_id": SID, "num_turns": 4, "total_cost_usd": 0.01})


MODELS = [
    {"value": "default", "displayName": "Default (recommended)", "description": "Use the default model"},
    {"value": "opus", "resolvedModel": "claude-opus-test", "displayName": "Opus 9", "description": "Most capable",
     "supportsEffort": True, "supportedEffortLevels": ["low", "medium", "high", "max"]},
    {"value": "claude-old-1", "displayName": "Old 1", "description": "Older model", "supportsEffort": False},
]
WINDOWS = {"opus": 1_000_000, "claude-old-1": 200_000, "haiku": 1_000_000}
REAL = {"haiku": 400_000}  # like the real one: a default before the first turn, the account's real window after it
RESOLVED = {"haiku": "claude-haiku-test", "opus": "claude-opus-test"}
current = {"model": "haiku"}


def control(sub, req):
    """Answers to AFH's control questions (no message is sent for any of them)."""
    if sub == "initialize":
        return {"models": MODELS, "commands": [{"name": "review", "description": "Review the change"}], "account": {"email": "someone@example.com"}}
    if sub == "set_model":
        current["model"] = req.get("model")
        return {}
    if sub == "get_context_usage":
        m = current["model"]
        top = REAL.get(m, WINDOWS.get(m, 200_000)) if current.get("turned") else WINDOWS.get(m, 200_000)
        return {"totalTokens": 41_234, "maxTokens": top, "model": RESOLVED.get(m, m), "categories": []}
    if sub == "get_usage":
        return {"subscription_type": "max", "limits": [
            {"kind": "session", "group": "session", "percent": 36, "resets_at": "2030-01-01T10:00:00Z"},
            {"kind": "weekly_all", "group": "weekly", "percent": 59, "resets_at": "2030-01-05T10:00:00Z"},
            {"kind": "weekly_scoped", "group": "weekly", "percent": 77, "scope": {"model": {"display_name": "Opus"}}, "resets_at": "2030-01-05T10:00:00Z"}]}
    return {}


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # the real program writes UTF-8
    sys.stdin.reconfigure(encoding="utf-8")
    log("args", sys.argv[1:])
    signed = os.environ.get("FAKE_CLAUDE_SIGNED")  # a file that is there once `auth login` went through
    if sys.argv[1:3] == ["auth", "status"]:
        on = SCRIPT != "signed-out" or bool(signed and Path(signed).exists())
        print(json.dumps({"loggedIn": on, "authMethod": "claude.ai" if on else "none", "subscriptionType": "max", "email": "someone@example.com"}))
        return
    if sys.argv[1:3] == ["auth", "login"]:
        # the real sign-in on a machine with no screen: a link, then it waits for the code the page shows
        print("Opening browser to sign in…")
        print("If the browser didn't open, visit: https://claude.ai/oauth/authorize?code=true&client_id=fake&state=abc")
        while True:
            sys.stdout.write("\nPaste code here if prompted > ")
            sys.stdout.flush()
            code = sys.stdin.readline()
            if not code:
                sys.exit(1)
            if code.strip() == "GOOD#abc":
                if signed:
                    Path(signed).write_text("yes", encoding="utf-8")
                print("Login successful.")
                return
            print("Invalid code. Please make sure the full code was copied")
    if sys.argv[1:2] == ["--version"]:
        print("9.9.9 (Claude Code)")
        return
    while True:
        obj = read()
        if obj is None:
            return
        if obj.get("type") == "control_request":
            sub = obj["request"].get("subtype")
            if sub == "remote_control":
                if not REMOTE:
                    out({"type": "control_response", "response": {"subtype": "error", "request_id": obj["request_id"], "error": "Unsupported control request subtype: remote_control"}})
                    continue
                out({"type": "control_response", "response": {"subtype": "success", "request_id": obj["request_id"], "response": {
                    "session_url": "https://claude.ai/code/session_fake", "bridge_session_id": "cse_fake", "keeps_session_id": False}}})
                out({"type": "system", "subtype": "bridge_state", "state": "connected", "session_id": SID})
                if APP:
                    threading.Thread(target=from_the_app, daemon=True).start()
                continue
            out({"type": "control_response", "response": {"subtype": "success", "request_id": obj["request_id"], "response": control(sub, obj["request"])}})
            if sub == "interrupt":
                return
        elif obj.get("type") == "user":
            current["turned"] = True
            if "--replay-user-messages" in sys.argv:
                out({**obj, "session_id": SID, "isReplay": True})
            if SCRIPT == "chat":
                chat("Hi.")
                continue
            said = obj["message"]["content"]
            said = said if isinstance(said, str) else " ".join(b.get("text", "") for b in said if isinstance(b, dict))
            if said.strip() == "/compact":  # like the real one: it summarises its own session, no model reply
                current["turned"] = False  # and says its default window again
                with open(os.path.join(os.getcwd(), "compacted.txt"), "a", encoding="utf-8") as f:
                    f.write("compact\n")
                out({"type": "system", "subtype": "status", "status": "compacting", "session_id": SID})
                out({"type": "system", "subtype": "compact_boundary", "session_id": SID, "compact_metadata": {"trigger": "manual", "pre_tokens": 50_000}})
                out({"type": "result", "subtype": "success", "is_error": False, "result": "", "session_id": SID, "num_turns": 0})
                continue
            turn()


if __name__ == "__main__":
    main()
