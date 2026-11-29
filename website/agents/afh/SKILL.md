---
name: agent-flow-harness
description: Install Agent Flow Harness (AFH), the free open-source AI coding agent for Windows, macOS and Linux, and drive a running AFH from code through its local API — start threads, send prompts, read replies and diffs, set goals and schedule jobs.
---

# Agent Flow Harness (AFH)

AFH is a free, open-source (MIT) AI coding agent. The desktop app runs on Windows 10/11 and macOS; the terminal app also runs on 64-bit Linux. It works with the models the user chooses: a ChatGPT, GitHub Copilot or other plan they sign in to, an API key from any of 230+ providers, or a local model (Ollama, LM Studio, vLLM, llama.cpp). Everything runs and is stored on the user's computer; nothing is sent to the developer unless the user turns on error reports (opt-in; never code, prompts or keys).

- Website: https://agentflowharness.com
- Source: https://github.com/Lucifer-xD/agent-flow-harness
- API reference: https://agentflowharness.com/api (OpenAPI: https://agentflowharness.com/openapi.json)

## Install

Ask the user before installing anything on their computer.

- **Desktop app (Windows):** the installer is linked from https://agentflowharness.com/download. It is not code-signed yet, so SmartScreen may warn; the user chooses *More info → Run anyway*. Its SHA-512 is on the download page and its SHA-256 in the GitHub release notes.
- **Desktop app (macOS):** DMGs for Apple Silicon and Intel are on https://github.com/Lucifer-xD/agent-flow-harness/releases/latest.
- **Terminal app, Windows (PowerShell):** `irm https://agentflowharness.com/install.ps1 | iex`
- **Terminal app, macOS and Linux:** `curl -fsSL https://agentflowharness.com/install.sh | bash`

The install scripts download a release from GitHub, check its SHA-256 against the release's `afh-checksums.txt`, and install for the current user only (no admin). Read them first if you like: https://agentflowharness.com/install.ps1 and https://agentflowharness.com/install.sh.

## Drive a running AFH from code

While AFH is open it serves an HTTP API on `127.0.0.1` only.

1. **Find it.** AFH writes `~/.afh/api.json` while it runs (`%USERPROFILE%\.afh\api.json` on Windows; under `$AFH_HOME` if that is set): `{"url": "http://127.0.0.1:53817", "version": "…", "pid": …}`. Use its `url`. The port changes each start unless the user set a fixed port.
2. **Authenticate.** The user creates a key in AFH → Settings → Developer and gives it to you, usually as the `AFH_API_KEY` environment variable. Send `Authorization: Bearer <key>` on every request. A key can do anything the app can, including running commands in the user's projects: never print it, log it or put it in files.
3. **Run a task in one call:**

```bash
curl -s "$URL/api/v1/run" \
  -H "Authorization: Bearer $AFH_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Add a /health endpoint with a test", "directory": "/path/to/project"}'
```

It starts a thread (or continues `sessionID`), sends the prompt and waits for the answer. A new thread runs with full access unless you send `"mode"`: pass `"mode": "ask"` if the user should approve each edit and command. With `"wait": false` it returns at once with the thread id; then read the thread with `GET /api/sessions/{id}/messages` and the changed files with `GET /api/sessions/{id}/diff`.

Other useful calls: `GET /api/sessions?directory=…` (threads in a project), `POST /api/sessions/{id}/prompt`, `POST /api/sessions/{id}/interrupt`, `PUT /api/sessions/{id}/goal`, `GET /api/sessions/{id}/permissions` and `POST /api/sessions/{id}/permissions/{requestID}` (pending approvals: leave those to the user unless they told you otherwise), and `/api/schedules` for recurring jobs. The full list is at https://agentflowharness.com/api.

Errors come back as `{"error": "message"}`: 401 means no key or a deleted key, 403 means the request did not come through 127.0.0.1/localhost, 503 means the engine is restarting (retry in a second or two).

## SDKs

One file each, no dependencies:

- Python (standard library only): https://agentflowharness.com/sdk/afh_sdk.py — `from afh_sdk import AFH; print(AFH().run("…", directory="…")["reply"])`
- JavaScript (Node 18+): https://agentflowharness.com/sdk/afh.mjs — `const afh = await AFH.connect(); (await afh.run("…", {directory: "…"})).reply`
