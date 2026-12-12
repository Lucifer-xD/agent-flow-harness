"""A stand-in for Antigravity's local service (tests/test_antigravity_app.py): the same Connect JSON methods AFH uses,
with a tiny scripted agent behind them. No network, no real Antigravity, no sign-in.

What the agent does depends on the message:
* "hello"            -> one answer, streamed over a few reads
* "run <command>"    -> a run_command tool call (asks first when the conversation says so), then an answer
* "write <file>"     -> writes the file in the conversation's folder (asks first), then an answer
* "slow"             -> a command that takes a few seconds (to close AFH in the middle of it)
* "gap"              -> a command, then the run reads idle for a moment before the answer (as the real one does)
* "fail"             -> an error step
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

ARGS = sys.argv[1:]
PORT = int(ARGS[ARGS.index("--http_server_port") + 1]) if "--http_server_port" in ARGS else 0
TOKEN = ARGS[ARGS.index("--csrf_token") + 1] if "--csrf_token" in ARGS else ""
LOG = os.environ.get("FAKE_AG_LOG")
SIGNED = os.environ.get("FAKE_AG_SIGNED", "1") == "1"
LOCK = threading.Lock()
CONVS: dict[str, dict] = {}

MODELS = {"response": {
    "models": {
        "gemini-4-hydrogen-low": {"displayName": "Gemini 4 Hydrogen (Low)", "model": "MODEL_PLACEHOLDER_M527", "maxTokens": 1048576,
                                  "maxOutputTokens": 262144, "supportsImages": True, "quotaInfo": {"remainingFraction": 0.4, "resetTime": "2026-12-15T18:28:50Z"}},
        "gemini-4-hydrogen-high": {"displayName": "Gemini 4 Hydrogen (High)", "model": "MODEL_PLACEHOLDER_M525", "maxTokens": 1048576,
                                   "maxOutputTokens": 262144, "supportsImages": True, "quotaInfo": {"remainingFraction": 0.4, "resetTime": "2026-12-15T18:28:50Z"}},
        "gemini-4-neon-disabled": {"displayName": "Gemini 4 Neon", "model": "MODEL_PLACEHOLDER_M536", "disabled": True},
        "tab_flash_lite_preview": {"model": "MODEL_PLACEHOLDER_M19"},
    },
    "defaultAgentModelId": "gemini-4-hydrogen-high",
    "agentModelSorts": [{"displayName": "Recommended", "groups": [{"modelIds": ["gemini-4-hydrogen-high", "gemini-4-hydrogen-low", "gemini-4-neon-disabled"]}]}],
}}


def note(kind: str, data) -> None:
    if LOG:
        with LOCK, open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": kind, "data": data}) + "\n")


def step(kind: str, status: str = "DONE", **body) -> dict:
    return {"type": f"CORTEX_STEP_TYPE_{kind}", "status": f"CORTEX_STEP_STATUS_{status}", "metadata": body.pop("metadata", {}), **body}


def folder(conv: dict) -> str:
    p = unquote((conv.get("workspaces") or ["file://"])[0])[len("file://"):]
    return p[1:] if len(p) > 2 and p[0] == "/" and p[2] == ":" else p


def agent(cid: str, text: str) -> None:
    """The scripted work for one message, step by step, the way Antigravity's steps change while it works."""
    conv = CONVS[cid]
    steps = conv["steps"]
    ask = conv.get("preset") == "AGENT_PERMISSION_PRESET_REQUEST_REVIEW"

    def add(s):
        with LOCK:
            steps.append(s)
            return len(steps) - 1

    def wait_answer(idx):
        while True:
            with LOCK:
                a = conv["answers"].get(idx)
                if conv.get("cancel"):
                    return None
            if a is not None:
                return a
            time.sleep(0.05)

    words = text.split()
    first = words[0].lower() if words else ""
    tool_name, args, kind = None, {}, None
    if first in ("run", "slow", "gap"):
        cmd = " ".join(words[1:]) or "echo hi"
        tool_name, args, kind = "run_command", {"CommandLine": cmd, "toolSummary": "Run it"}, "RUN_COMMAND"
    elif first == "write":
        path = os.path.join(folder(conv), words[1] if len(words) > 1 else "out.txt")
        tool_name, args, kind = "write_to_file", {"TargetFile": path, "CodeContent": "hi from antigravity\n"}, "CODE_ACTION"
    elif first == "fail":
        add(step("ERROR_MESSAGE", errorMessage={"error": {"userErrorMessage": "Quota reached for this model"}}))
        conv["run"] = "RUN_STATE_IDLE"
        return
    if tool_name:
        call = {"id": "call_" + uuid.uuid4().hex[:8], "name": tool_name, "argumentsJson": json.dumps(args)}
        add(step("PLANNER_RESPONSE", plannerResponse={"thinking": "Plan it.", "response": "", "toolCalls": [call]},
                 metadata={"modelUsage": {"inputTokens": 120, "outputTokens": 30}}))
        time.sleep(0.2)
        if ask:
            resource = {"action": "command", "target": args.get("CommandLine")} if kind == "RUN_COMMAND" else {"action": "write_file", "target": args["TargetFile"]}
            idx = add(step("GENERIC", "WAITING", requestedInteraction={"permission": {"resource": resource, "actionDescription": "Run it"}},
                           generic={"args": args}, metadata={"toolCall": call, "sourceTrajectoryStepInfo": {"trajectoryId": "traj-" + cid}}))
            a = wait_answer(idx)
            if a is None:
                with LOCK:
                    steps[idx]["status"] = "CORTEX_STEP_STATUS_CANCELED"
                return
            allowed = bool((a.get("permission") or {}).get("allow"))
            at = idx  # as in Antigravity: the waiting step becomes the tool's own step, at the same place
            if not allowed:
                with LOCK:
                    steps[idx] = step("GENERIC", "ERROR", metadata={"toolCall": call}, generic={"output": "The user denied this"})
                add(step("PLANNER_RESPONSE", plannerResponse={"response": "Okay, I won't."}))
                conv["run"] = "RUN_STATE_IDLE"
                return
        else:
            at = None

        def put(s):
            if at is None:
                return add(s)
            with LOCK:
                steps[at] = s
            return at

        if kind == "RUN_COMMAND":
            idx = put(step("RUN_COMMAND", "RUNNING", runCommand={"commandLine": args["CommandLine"], "combinedOutput": {"full": ""}}, metadata={"toolCall": call}))
            time.sleep(4 if first == "slow" else 0.2)
            with LOCK:
                if conv.get("cancel"):
                    steps[idx]["status"] = "CORTEX_STEP_STATUS_CANCELED"
                    return
                steps[idx] = step("RUN_COMMAND", runCommand={"commandLine": args["CommandLine"], "exitCode": 0,
                                                             "combinedOutput": {"full": "Command exited with code 0.\n\nCommand output:\nhi\n"}}, metadata={"toolCall": call})
        else:
            with open(args["TargetFile"], "w", encoding="utf-8") as f:
                f.write(args["CodeContent"])
            put(step("CODE_ACTION", codeAction={"actionSpec": {"createFile": {"path": {"absoluteUri": "file:///" + args["TargetFile"]}}}}, metadata={"toolCall": call}))
        time.sleep(0.1)
        if first == "gap":
            conv["run"] = "RUN_STATE_IDLE"
            time.sleep(2.5)
            conv["run"] = "RUN_STATE_RUNNING"
    # the answer, written over a few reads
    final = {"hello": "Hello from Hydrogen.", "write": "Wrote it.", "run": "It printed hi.", "slow": "Finished the slow one.", "gap": "Answered after a pause."}.get(first, "Done.")
    idx = add(step("PLANNER_RESPONSE", "GENERATING", plannerResponse={"response": final[:5]}, metadata={"modelUsage": {"inputTokens": 200, "outputTokens": 10}}))
    time.sleep(0.3)
    with LOCK:
        steps[idx]["plannerResponse"]["response"] = final
        steps[idx]["status"] = "CORTEX_STEP_STATUS_DONE"
        conv["run"] = "RUN_STATE_IDLE"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.headers.get("x-antigravity-csrf-token") != TOKEN:
            return self.reply(403, {"code": "permission_denied", "message": "bad token"})
        method = self.path.rsplit("/", 1)[-1]
        note("call", {"method": method, "body": body})
        if method == "GetAuthStatus":
            return self.reply(200, {"authResult": {"hasValidAuth": SIGNED}})
        if not SIGNED and method in ("GetAvailableModels", "StartCascade", "CreateConversation"):
            return self.reply(400, {"code": "invalid_argument", "message": "unknown model"})
        if method == "GetAvailableModels":
            return self.reply(200, MODELS)
        if method == "StartCascade":
            cid = str(uuid.uuid4())
            CONVS[cid] = {"steps": [], "run": "RUN_STATE_IDLE", "answers": {}, "workspaces": body.get("workspaceUris") or []}
            return self.reply(200, {"cascadeId": cid})
        if method == "CreateConversation":
            cid = str(uuid.uuid4())
            CONVS[cid] = {"steps": [], "run": "RUN_STATE_RUNNING", "answers": {}, "workspaces": []}
            threading.Thread(target=agent, args=(cid, "hello"), daemon=True).start()
            return self.reply(200, {"conversation": {"id": cid}})
        cid = body.get("cascadeId") or body.get("conversationId") or ""
        conv = CONVS.get(cid)
        if conv is None:
            return self.reply(404, {"code": "not_found", "message": "no such conversation"})
        if method == "UpdateConversationAnnotations":
            conv["preset"] = (body.get("annotations") or {}).get("permissionPreset")
            return self.reply(200, {})
        if method == "SendUserCascadeMessage":
            text = body["items"][0]["text"]
            with LOCK:
                conv["steps"].append(step("USER_INPUT", userInput={"items": [{"text": text}]}))
                conv["run"] = "RUN_STATE_RUNNING"
                conv["cancel"] = False
            threading.Thread(target=agent, args=(cid, text), daemon=True).start()
            return self.reply(200, {})
        if method == "GetCascadeTrajectorySteps":
            with LOCK:
                return self.reply(200, {"steps": json.loads(json.dumps(conv["steps"][int(body.get("stepOffset") or 0):]))})
        if method == "GetCascadeTrajectory":
            with LOCK:
                return self.reply(200, {"trajectory": {"trajectoryId": "traj-" + cid, "steps": conv["steps"]},
                                        "status": "CASCADE_RUN_STATUS_" + ("IDLE" if conv["run"] == "RUN_STATE_IDLE" else "RUNNING")})
        if method == "GetConversation":
            return self.reply(200, {"id": cid, "state": {"runState": conv["run"]}})
        if method == "HandleCascadeUserInteraction":
            i = body.get("interaction") or {}
            with LOCK:
                conv["answers"][int(i.get("stepIndex"))] = i
            return self.reply(200, {})
        if method == "CancelCascade":
            with LOCK:
                conv["cancel"] = True
                conv["run"] = "RUN_STATE_IDLE"
                for s in conv["steps"]:
                    if s["status"] not in ("CORTEX_STEP_STATUS_DONE", "CORTEX_STEP_STATUS_ERROR"):
                        s["status"] = "CORTEX_STEP_STATUS_CANCELED"
            return self.reply(200, {})
        if method == "DeleteConversation":
            CONVS.pop(cid, None)
            return self.reply(200, {})
        return self.reply(501, {"code": "unimplemented", "message": method})


if __name__ == "__main__":
    note("args", ARGS)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
