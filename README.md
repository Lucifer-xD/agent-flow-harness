<p align="center">
  <a href="https://agentflowharness.com"><img src="web/brand/logo-480.png" width="170" alt="Agent Flow Harness logo" /></a>
</p>

<h1 align="center">Agent Flow Harness</h1>

<p align="center">
  <b>Your agents. Your machine. Your flow.</b><br />
  A free, open-source desktop coding agent for Windows, also on Mac, with a terminal version if you prefer one. It plans, delegates and writes code with the models you choose,<br />
  and you can watch every line as it happens.
</p>

<p align="center">
  <a href="https://github.com/Lucifer-xD/agent-flow-harness/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Lucifer-xD/agent-flow-harness?label=desktop&color=ff6a2a" /></a>
  <a href="https://agentflowharness.com/download"><img alt="Windows 10 and 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6" /></a>
  <a href="https://agentflowharness.com/download"><img alt="macOS" src="https://img.shields.io/badge/macOS-Apple%20Silicon%20%7C%20Intel-555555" /></a>
  <a href="https://agentflowharness.com/download"><img alt="Android and iPhone 3.0.1" src="https://img.shields.io/badge/Android%20%7C%20iPhone-3.0.1-ff3d71" /></a>
  <a href="https://github.com/Lucifer-xD/agent-flow-harness/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/Lucifer-xD/agent-flow-harness/tests.yml?branch=main&label=tests" /></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/github/license/Lucifer-xD/agent-flow-harness?color=2ea44f" /></a>
</p>

<p align="center">
  <a href="https://agentflowharness.com/download"><b>Download</b></a> ·
  <a href="https://agentflowharness.com">Website</a> ·
  <a href="https://agentflowharness.com/docs">Docs</a> ·
  <a href="https://agentflowharness.com/rafiq">Rafiq</a> ·
  <a href="https://agentflowharness.com/plugins">Plugins</a> ·
  <a href="https://agentflowharness.com/api">API</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="https://agentflowharness.com/chat">AFH Chat</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/hero-light.webp" />
    <img src="docs/screenshots/hero-dark.webp" width="960" alt="AFH at work: the thread in the middle, with its goal and to-do list above the message box" />
  </picture>
</p>

## Why AFH

- **It finishes the job.** It plans the work as a to-do list you can edit, does it, runs the tests, checks the result in a real browser, and tells you plainly what's done or what's in the way.
- **You see everything.** Code streams into the Live pane as it's written. Every thought, tool call, command and diff is in the thread, and the Context view shows exactly what the model sees.
- **Any model, mixed freely.** 230+ providers, local models, or sign in with a plan you already pay for: ChatGPT, GitHub Copilot, Grok, Google Antigravity, MiniMax, Poe or OpenRouter. Lead with a strong model and hand work to fast, cheap ones.
- **Several accounts per provider.** Add every account or key you have; when one nears its limit, AFH moves the running task to the next one without stopping it. **Settings → Models & accounts** shows each one at a glance, and every setting is one search away.
- **You stay in control.** Choose Ask first, Full access or Read only. Stop is instant. Undo rewinds the thread *and the files on disk*.
- **It's yours.** Everything runs and is stored on your PC. No account needed, and nothing is sent to us unless you turn on error reports (off until you choose; never your code, prompts or keys). The engine is written from scratch in this repo, in plain Python.

## Contents

- [Get it](#get-it)
- [A tour](#a-tour)
- [What it can do](#what-it-can-do)
- [On your phone and on the web](#on-your-phone-and-on-the-web)
- [Models and providers](#models-and-providers)
- [Everyday use](#everyday-use)
- [Connectors](#connectors)
- [Plugins](#plugins)
- [Build on it: API and SDKs](#build-on-it-api-and-sdks)
- [Private by design](#private-by-design)
- [Run it from source](#run-it-from-source)
- [Contributing](#contributing)
- [License](#license)

## Get it

| | |
|---|---|
| **Windows** | Download the installer from **[agentflowharness.com/download](https://agentflowharness.com/download)** or [GitHub Releases](https://github.com/Lucifer-xD/agent-flow-harness/releases/latest) and run it. The app isn't code-signed yet, so Windows may say it protected your PC: choose **More info → Run anyway**. AFH updates itself after that. |
| **Mac** | Download the [Apple Silicon](https://github.com/Lucifer-xD/agent-flow-harness/releases/latest/download/AFH-mac-arm64.dmg) or [Intel](https://github.com/Lucifer-xD/agent-flow-harness/releases/latest/download/AFH-mac-x64.dmg) DMG and drag AFH to Applications. It isn't signed by Apple yet, so the first time, go to *System Settings → Privacy & Security* and choose **Open Anyway**. |
| **Terminal** | One command on Windows, Mac or Linux, below. No desktop app needed. |
| **Android** | Download the APK from the [download page](https://agentflowharness.com/download) and open it. Allow installs from your browser when asked. |
| **iPhone** | Download the IPA from the [download page](https://agentflowharness.com/download) and install it with [Sideloadly](https://sideloadly.io) or [AltStore](https://altstore.io). |
| **Web** | Open **[agentflowharness.com/chat](https://agentflowharness.com/chat)** and sign in. Nothing to install. |

```powershell
# Windows
irm https://agentflowharness.com/install.ps1 | iex
```

```bash
# macOS and Linux
curl -fsSL https://agentflowharness.com/install.sh | bash
```

Then type `afh` in a project folder. It's the same AFH, full screen: threads, models, approvals and every setting. See the [terminal guide](docs/cli.md).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/tui-light.png" />
    <img src="docs/screenshots/tui-dark.png" width="860" alt="AFH full screen in a terminal" />
  </picture>
</p>

**First run:** AFH opens *Models & accounts*. Sign in with a plan, start with free models (one click, no account and no key), paste an API key, or pick a local model (Ollama, LM Studio and friends need no key). Then open a project folder and ask for something.

## A tour

<table>
<tr>
<td width="50%"><img src="docs/screenshots/thread-done.webp" alt="A finished thread with the goal achieved" /><br /><b>It says how it knows it's done.</b> The to-do list is ticked off, the goal is marked achieved, and the reply says how the work was checked.</td>
<td width="50%"><img src="docs/screenshots/rafiq.webp" alt="Rafiq, your own agent, in his window" /><br /><b>Rafiq comes along.</b> Your own agent with a character: one chat for everything else. He hands the building to AFH, reviews it, and reaches your phone when AFH is closed.</td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/changes.webp" alt="The Changes tab with diffs" /><br /><b>Every change, reviewable.</b> The Workbench lists each file the thread touched, with diffs. Undo to any message rewinds the files too.</td>
<td width="50%"><img src="docs/screenshots/settings-models.webp" alt="Models and providers settings" /><br /><b>Bring any model.</b> Sign in with a plan you already pay for, paste a key, or point it at any compatible endpoint.</td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/settings-delegation.webp" alt="Delegation settings" /><br /><b>Models working together.</b> In Delegate mode one model leads and hands tasks to delegates, each with its own model and job.</td>
<td width="50%"><img src="docs/screenshots/connectors.webp" alt="The Connectors page" /><br /><b>Extend it in one click.</b> Connect Gmail, Drive, Notion and the rest of your apps, install plugins and skills, add MCP servers, or just ask: the agent can install new abilities itself.</td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/settings-hooks.webp" alt="Hooks settings" /><br /><b>Hooks.</b> Your own commands before or after any tool, or when the agent stops: format on save, block risky commands, "the tests must pass".</td>
<td width="50%"><img src="docs/screenshots/settings-usage.webp" alt="Usage and cost" /><br /><b>Know what it costs.</b> Tokens, cache hits and cost per model, 30 days of usage, your own prices and spending limits.</td>
</tr>
</table>

## What it can do

**Plans and finishes**
- **A to-do list you can touch:** every step shows above the message box, and your edits reach the agent on its next turn.
- **Goals with autopilot:** ask for a goal, or type `/goal`, and the agent works until it's met or reports *blocked* with what it needs.
- **It asks instead of guessing:** when a choice is really yours, it pauses with multiple-choice questions.
- **Design first:** before building a new app or site, it shows 2 to 4 design options as live screens in phone, tablet or desktop frames, and you pick one.
- **Project memory:** how to run the project, the gotcha that cost an hour, the way you like things done. Say "remember…", type `/remember`, or edit it under **Memory**.
- **Picks up after a restart:** close the app mid-run, or lose power, and interrupted runs resume by themselves.

**Splits the work**
- **Four modes:** *Build* does the work, *Plan* investigates without changing anything, *Delegate* leads and hands out tasks, and *Red Team* audits your own project. Or create your own agents.
- **Helpers in parallel:** subagents with a job (Explorer, Researcher, Coder, Tester, Reviewer, Writer) and your own run side by side, and you can watch any of them live.
- **Mix models:** lead with your strongest model, hand tests to a fast one and styles to another, across providers.
- **Git worktrees:** give a thread or a delegate its own branch and folder, then merge it back with one click.
- **Model races:** give one task to several models at once, each in its own worktree. Your tests score them, and you merge the winner.
- **GitHub agent:** write `/afh` and a task on an issue or pull request. AFH does the work on your computer and opens a draft pull request. Only people you allow can start it.
- **AFH in your terminal:** everything, full screen, with one command to install. Or run one task from a script or CI with `afh run`. See the [terminal guide](docs/cli.md).

**Works beyond the code**
- **A built-in browser:** a tabbed browser in the side panel with DevTools. Watch the agent click and type, or take over any time.
- **Your own Chrome:** when a task needs your sign-ins or a tab you have open, the agent can work in your real Chrome, Edge or Brave. No extension: your browser asks you to click Allow, and AFH asks about each new site.
- **Computer use:** for work with no file, command or web route, the agent can use desktop apps. It asks before it touches an app, and a frame around the screen shows while it's working.
- **Red Team mode:** finds the weaknesses an attacker could use in your own project and reports them. It stays in scope and never changes your code.
- **Errors caught after edits:** Python, JSON, TOML, JavaScript, TypeScript (your project's `tsc`), Go, PHP, Ruby and your own linters. Problems go straight back to the model.
- **Images and voice:** paste or drop screenshots and files, or press the mic and speak: with ChatGPT (chat) signed in, even a free account, ChatGPT's own dictation writes your words down in any language (a Groq or OpenAI speech key works too). The same mic is in Rafiq's chat and in the phone app.

**You watch it work**
- **One Workbench:** Live, Changes, Browser, Context, Prompt and Agents as tabs on the right.
- **Live files and commands:** code appears as it's generated, and command output scrolls in as it arrives.
- **Every step on a timeline:** thinking time, each tool call, tokens per second and how long each reply took.
- **Replies you can read at a glance:** each reply starts with its model's logo. What the model did on the way folds under one line (*Worked for 32s · Edited 3 files · Ran 1 command*), commands open as a small terminal, every file shows its language's icon, and the end of a reply lists the files it changed.

**You stay in control**
- **Approval modes:** *Ask first* shows every edit and command for approval, with diffs. *Full access* and *Read only* are one click away. Reading `.env` files always asks.
- **Stop is instant:** the run, the model call and any running command stop the moment you press Stop or Esc.
- **Rewind anything:** *Undo to here* rewinds the thread and the files on disk to just before a message. Or fork the thread from any point.
- **Nothing hidden:** *Context* shows and lets you edit everything the model sees, and *Prompt* shows the exact system prompt.
- **Cost you can see:** a usage meter for your plan's limits, tokens and cost per thread, and budgets that stop a run. Prompt caching is on by default for Anthropic.

**Built for long sessions**
- **Endless threads:** when a conversation fills the model's context, older parts are summarised for the model, and you can still read every message. Or type `/compact`.
- **Read an earlier thread:** ask a new thread to "read the session *Build a website* and continue". The model gets that thread word for word, every message, tool call and result, never a summary.
- **Background jobs:** dev servers, watchers and long builds run while the agent keeps working (`/jobs`).
- **Schedules:** run a prompt every few minutes, hourly, daily, on weekdays or weekly. Each run is a new thread you can read.
- **Bring your threads:** import from OpenCode or Zadloop, and export any thread as JSON or Markdown.

**Make it yours**
- **AFH One, the default look:** the same design language as the phone app and Rafiq's chat: a paper ground and white cards, an ink key for the main action, the controls in a floating bar under the box, and your accent only where something needs you.
- **One home for all your work:** three short lists, Waiting on you, Running now and Done today, from every project. Answer an approval right there with No or Allow, and watch each running thread say the step it is on. Rafiq stands on top with a plate that says how things stand.
- **Three more interfaces:** Pebble (your message as a bubble, the model's words in full, and its steps as a row of pebbles that open in place), Onyx (dense and monochrome, steps as quiet lines that fold when the reply is done) or Studio. Each is laid out differently, with its own parts, motion and themes.
- **59 themes** (37 dark, 22 light), the same in the app and the terminal, with your own accent colour, or build your own.
- **English and Arabic**, with a full right-to-left layout, switchable live.
- **Slash commands:** `/goal` `/todo` `/memory` `/remember` `/compact` `/jobs` `/new` `/cost` `/review` `/fix-tests` `/explain` `/commit`, plus your own as Markdown files (`.claude/commands` works too).
- **MCP servers and skills:** local or remote MCP servers, and skills from `~/.afh/skills` or the project. Skills made for other agents work as they are.
- **Connectors:** sign in once and the agent works inside Gmail, Google Drive, Calendar, Notion, Linear, Jira, GitHub, Sentry, Vercel, Canva, Stripe and more, through their official MCP servers. See [Connectors](#connectors).
- **Plugins:** add a feature, a tool, a provider, a theme or a whole interface, or install one from the plugin store in one click. See [Plugins](#plugins).

**Rafiq, your own agent**
- **One conversation with a character:** an agent that is always on, in its own window, with a 3D body, a name, a face and a look you shape, a model of its own and a memory you can read. It lives on this computer or on your own server: give AFH `root@address` and it installs itself there.
- **It works in your apps:** plug it in to Gmail, Drive, Calendar, Notion and the rest in one click. Watch its browser live, with its pointer, and take control any time.
- **It wakes up by itself:** routines on a schedule, and triggers: when a mail arrives, a page changes, a file lands in a folder or a private link is opened. Triggers only read; nothing that sends or deletes runs on a timer.
- **It reaches you:** in the app, on your phone, and on Telegram through a bot of your own, even with AFH closed.
- **Call it:** a voice call from the computer or the phone, on ChatGPT's live voice with your ChatGPT sign-in.
- **Threads hand it work:** a coding thread can give a task to your agent, or to another AFH of yours, and get the result back.

<p align="center">
  <img src="docs/screenshots/settings-themes.webp" width="820" alt="The Appearance settings with the theme gallery" />
</p>

## On your phone and on the web

<p align="center">
  <img src="docs/screenshots/phone.webp" width="900" alt="The AFH app for Android and iPhone: Rafiq, Home with what needs you, a live thread, a chat with a model, and picking a design" />
</p>

The **AFH app for Android and iPhone** does four things:

- **Chat with any model, straight from your phone.** Photos, files, voice, the web and your own assistants. Sign in to ChatGPT, Gemini and the rest on the phone itself, or bring a provider over from your computer in one tap. Add several accounts to a provider and AFH moves to the next one by itself when one reaches its limit. Keys stay in the phone's secure storage and chats go straight to the provider. It works with your computer off and without an account.
- **An assistant that can use your phone.** It searches the web, checks the weather, sets reminders, adds calendar events, finds contacts, and drafts calls, texts and emails for you to send. Each step shows in the reply.
- **Your computers, from anywhere.** Home shows what needs you. Follow threads live, allow or answer with a tap or from the notification, pick designs, read every change, browse the project, see the screen, and start new work with photos and files. Nothing to open on your router.
- **Rafiq, your own agent, in your pocket.** One chat with the agent that lives on your computer or your server. Watch its browser live and take control of it, connect its apps from the phone, read what it remembers, give it routines and triggers ("when a mail from Sara arrives, tell me"), reach it on Telegram, call it and talk to a real live voice, send it photos and files, and hear from it in a notification when it answers.

In English and Arabic, light and dark. The app's code is in [`app/`](app).

**[AFH Chat](https://agentflowharness.com/chat)** is the same chat in your browser, with your chats kept in your browser.

The optional **AFH account** is only for reaching your computers and the web chat. AFH itself needs none, and the server never stores your threads, files or keys.

## Models and providers

- **230+ providers** from the open [models.dev](https://models.dev) catalog: OpenAI, Anthropic, Google Gemini, Kimi, Z.AI, DeepSeek, Groq, OpenRouter, Mistral, xAI, Together, Fireworks, Cerebras, Perplexity and many more. Context sizes, effort levels, inputs and prices come from the catalog, and you can correct them by hand.
- **Sign in instead of pasting a key:**
  - **ChatGPT (Codex):** your Plus, Pro or Team plan.
  - **ChatGPT (chat):** the chat models on your ChatGPT plan, using your browser login.
  - **GitHub Copilot:** Claude, GPT and Gemini through your Copilot plan.
  - **Grok (xAI):** your SuperGrok or X Premium+ plan, with a code you approve on x.ai. AFH talks to xAI as the Grok CLI, the only app the plan pays for, so xAI could stop it working or act on your account.
  - **Google Antigravity:** Gemini and Claude on your Google account's quota.
  - **OpenRouter:** one account for hundreds of models.
  - **MiniMax Token Plan:** on minimax.io or minimax.cn.
  - **Poe** and **DigitalOcean:** sign in and AFH creates the key for you.
  - **ChatGPT with a code:** the same ChatGPT plan when there's no browser, such as over SSH.
- **Free models with no account and no key:** one click connects [Kilo Gateway](https://kilo.ai/docs/gateway)'s free models, which it opens to any app. Only the models it marks free are listed until you add a key of your own. Nobody pays for them, so their providers may log what you send and train on it: keep private things out. About 200 requests an hour. When a free model reaches its limit, AFH hands the task to another free model by itself and says so in the chat.
- **Local models with no key:** Ollama, LM Studio, vLLM, llama.cpp and Jan. AFH finds the ones running on your computer.
- **Any compatible endpoint:** anything that speaks the OpenAI, Anthropic or Gemini API.

See how to connect each one in [the guide](https://agentflowharness.com/docs#providers).

## Everyday use

| Where | What |
|---|---|
| **Mode** (message box) | *Build*, *Plan*, *Delegate*, *Red Team*, or your own agents. |
| **Approval** | *Ask first*, *Full access* or *Read only*, per thread, changeable any time. |
| **Model** | Model and effort level for this thread. |
| **Goal** and **Memory** | What done looks like, autopilot and the to-do list; what the agent knows about the project. |
| **Worktree** (new thread, git projects) | The thread works on its own branch, and the branch chip merges it back. |
| **Workbench** | Live, Changes, Browser, Context, Prompt and Agents. |
| **Type `/`** | Commands. |
| **Hover a message of yours** | **Undo to here** rewinds the thread and your files. |

| Key | Does |
|---|---|
| `Enter` / `Shift+Enter` | Send / new line |
| `Esc` | Stop |
| `Ctrl+N` | New thread |
| `Ctrl+K` | Search threads |
| `Ctrl+P` | Command palette |
| `Ctrl+B` | Hide or show the sidebar |
| `Ctrl+Shift+B` | Built-in browser |
| `Ctrl+,` | Settings |

## Connectors

Connectors let the agent work inside the apps you already use, through each app's own official MCP server:
Gmail, Google Drive, Calendar, Docs, Sheets and Slides, Notion, Linear, Jira and Confluence, ClickUp, Todoist,
Airtable, GitHub, Sentry, Vercel, Cloudflare, Supabase, PostHog, Canva, Webflow, Stripe, PayPal, Square,
Intercom, Zapier and more.

- **Connect** in **Settings → Connectors**: click Connect and sign in once in your browser. The sign-in is kept on
  your computer and renews itself; AFH's servers never see it.
- **Your own:** any remote MCP server can be added by its link. AFH asks the address how it signs in: a sign-in
  window, a key, or nothing at all.
- Google's apps are one click too wherever AFH's own Google sign-in is set up; otherwise they use a Google client
  of your own (the page walks you through it once). AFH's secret stays on its server, which keeps nothing.
- An app that only lets a sign-in come back to an https address returns by way of a page on the AFH server that
  only sends your browser on to your own computer.
- **For your agent:** its own **Apps** page lists every app in the catalog by what it is for, the hubs (Zapier, Make,
  Pipedream, IFTTT) that carry the apps with no sign-in of their own, and a search that also looks in the public MCP
  registry. When the agent lives on another computer you still sign in here, and the finished sign-in is handed to
  that computer. When a task needs an app that is not plugged in, the agent says so and shows a button that connects it.
- **Its browser, live:** a window inside your agent shows the browser it is using, with its pointer, wherever it
  lives. **Take control** makes that browser yours until you hand it back. It has DevTools of its own: any request
  in full, a search through the page's source, cookies and storage.
- **On a server:** give AFH the server's address (`root@address`). It signs in, asks for the password only if the
  server wants one (used once, never kept), installs everything and brings your agent online.

## Plugins

A plugin can add almost anything to AFH or change it: tools and slash commands for the agent, code that runs at
every step of a run (change the prompt, block a command, check the work before the agent stops), new model
providers, MCP servers, skills, new routes in the API, and in the window new panels, buttons, themes and whole
interfaces.

- **Install one** in **Settings → Plugins** from a GitHub link, `owner/repo`, a `.zip` or a folder. You see what it
  adds and what it can touch before anything runs. `afh plugin add <source>` works in a terminal.
- **The plugin store** in **Settings → Plugins → Store** (and at [agentflowharness.com/plugins](https://agentflowharness.com/plugins))
  lists plugins people made. One click installs one, checked against its published checksum. `afh plugin store` works too.
- **Publish yours** with **Publish** on its card or `afh plugin publish <folder>`. Plugins with no code go live at once;
  plugins that run code are read by the AFH team first.
- **Make one** by asking: `/make-plugin a Pomodoro timer next to the message box`. The agent writes it, loads it
  and fixes what fails. Or start from the files: `afh plugin new my-plugin`.
- **Safe by default:** a plugin whose files change is paused until you allow the new files, a plugin that breaks
  never takes AFH down with it, and **safe mode** (`run.py --safe`) starts with every plugin off.

The guide: [`afh/engine/data/plugins.md`](afh/engine/data/plugins.md). Six examples to copy:
[`plugins/examples`](plugins/examples) (a guard against dangerous commands, a shared scratchpad, a theme, a whole
interface, a run timer and a Pomodoro timer).

```python
# backend.py
def activate(afh):
    @afh.hook("tool_before")
    def no_force_push(call, info):
        if call["tool"] == "shell" and "push --force" in call["input"].get("command", ""):
            return {"block": "Force-pushing is not allowed here."}
```

## Build on it: API and SDKs

Everything the app does is a local REST API: create threads, send messages, stream every token and tool call, read replies and diffs, set goals and approve actions. Create a key in **Settings → Developer**.

```python
from afh_sdk import AFH            # sdk/python: one file, standard library only

afh = AFH()                        # finds the running app; key from $AFH_API_KEY
result = afh.run("Add a /health endpoint and a test for it", directory=r"C:\code\api")
print(result["reply"])

for event in afh.events():         # live events from every thread
    print(event["type"])
```

The JavaScript SDK is [`sdk/js/afh.mjs`](sdk/js/afh.mjs). Full reference: [agentflowharness.com/api](https://agentflowharness.com/api).

## Private by design

- Threads, settings, keys and undo history live in `%USERPROFILE%\.afh` on your PC, or in your phone's secure storage.
- Your code goes only to the model providers you choose.
- If you connect ChatGPT (chat), AFH reads your `chatgpt.com` login from your browser on your own computer, only when you ask it to. You can paste the session instead.
- With computer use, screenshots of the apps you allow go to the model you chose.
- The only other calls are the update check, the model catalog refresh, and the skill store, web search or voice if you use them.
- The website's server log counts downloads, visits and apps in use (from update checks and phone sign-ins) as daily totals. Your code and chats are never part of that.

Found a security problem? Please [report it privately](SECURITY.md).

## Run it from source

You need Python 3.12 and Node 20 or newer. The commands below are for Windows. On a Mac, use `.venv/bin/python` and `scripts/build-backend.sh`.

```powershell
git clone https://github.com/Lucifer-xD/agent-flow-harness.git
cd agent-flow-harness
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt

.venv\Scripts\python run.py --browser        # the backend, with the UI in your browser
.venv\Scripts\python -m pytest tests -q      # the tests
```

Or double-click `AFH.bat`, which sets everything up on first run. For the Electron window, the installer and the phone app, see [desktop/README-dev.md](desktop/README-dev.md) and [app/README.md](app/README.md).

| Folder | What's in it |
|---|---|
| [`afh/`](afh) | The Python backend (FastAPI + SSE), loopback only and token-protected |
| [`afh/engine/`](afh/engine) | The AFH Engine: the agent loop, tools, providers, sessions, permissions and more |
| [`web/`](web) | The desktop UI: plain HTML, CSS and JavaScript with no build step |
| [`desktop/`](desktop) | The Electron shell and the Windows and Mac installers |
| [`app/`](app) | The phone app (Flutter) |
| [`relay/`](relay) | The AFH account server: sign-in, computers and the relay |
| [`website/`](website) | agentflowharness.com, including AFH Chat |
| [`sdk/`](sdk) | The Python and JavaScript SDKs |
| [`scripts/`](scripts), [`deploy/`](deploy) | Build, install and deploy scripts |
| [`tests/`](tests) | The pytest suite |

[docs/architecture.md](docs/architecture.md) explains how it all fits together.

## Author

AFH is made by **Mostafa Adel**: [Facebook](https://www.facebook.com/Mostafaadel.xD/) · [Telegram](https://t.me/LuciferxxD) · [GitHub](https://github.com/Lucifer-xD).

## Contributing

Bug reports, ideas and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md), and please follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE). AFH includes or builds on the [marked](https://github.com/markedjs/marked) (MIT), DOMPurify (Apache-2.0/MPL-2.0), highlight.js (BSD-3-Clause), Electron (MIT), FastAPI (MIT), httpx (BSD-3-Clause), MCP Python SDK (MIT) and Flutter (BSD-3-Clause) projects. The Inter and JetBrains Mono fonts are under the SIL Open Font License.
