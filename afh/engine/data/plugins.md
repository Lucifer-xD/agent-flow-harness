# AFH plugins

A plugin adds to AFH or changes it: new tools for the agent, slash commands, new modes, model providers,
MCP servers, skills, code that runs at every step of a run, new routes in AFH's API, and in the window new
panels, buttons, themes and whole interfaces. A plugin is a folder with an `afh-plugin.json` file.

- **Install one:** Settings → Plugins → Add a plugin (a GitHub link, `owner/repo`, a `.zip` or a folder),
  the Browse tab, or `afh plugin add <source>` in a terminal. You always see what a plugin adds before it is
  installed.
- **Make one:** type `/make-plugin <what you want>` in a thread and the agent writes it for you, or
  Settings → Plugins → Make one → Starting files, or `afh plugin new <id> [name]`.
- **Examples:** [`plugins/examples`](../../../plugins/examples) in AFH's repository.

> A plugin runs with your permissions: its Python code can do anything AFH can do on your computer.
> Install plugins only from people you trust. AFH checks a plugin's files when you install it and pauses
> it if they change later, until you allow the new files.

---

## 1. The folder

```
my-plugin/
  afh-plugin.json     what it is and what it adds (required)
  backend.py          Python that runs inside AFH            (optional)
  ui.js               an ES module that runs in the window   (optional)
  style.css           CSS for the window                     (optional)
  lib/                extra Python modules (added to the import path)
  skills/             skills, each a folder with SKILL.md    (optional)
```

Installed plugins live in `~/.afh/plugins/<id>/`. Their own data goes in `~/.afh/plugin-data/<id>/`
(`afh.data_dir`), which survives updates and is deleted with the plugin.

## 2. The manifest: `afh-plugin.json`

```json
{
  "id": "my-plugin",
  "name": "My plugin",
  "version": "1.0.0",
  "description": "One or two sentences: what it does for the user.",
  "author": "Your name",
  "homepage": "https://github.com/you/my-plugin",
  "afh": ">=1.41.0",
  "backend": "backend.py",
  "frontend": "ui.js",
  "styles": ["style.css"],
  "permissions": ["tools", "ui"],
  "settings": [
    {"key": "level", "label": "How strict", "type": "select", "options": ["low", "high"], "default": "low"},
    {"key": "token", "label": "API token", "type": "secret", "help": "From example.com → Settings"}
  ],
  "contributes": {
    "themes": [],
    "interfaces": [],
    "commands": [],
    "agents": [],
    "skills": "skills",
    "mcp": [],
    "hooks": []
  }
}
```

Only `id` and `name` are required.

| Field | Meaning |
| --- | --- |
| `id` | Lowercase letters, digits and dashes, 2–41 characters. It is the folder name once installed. |
| `afh` | The AFH versions it works with: `>=1.41.0`, `>=1.41 <2`, `^1.41.0`, `~1.41.0`, `1.41.x`. A plugin that does not match is not started. |
| `backend` | A Python file with `def activate(afh)` (sync or async). |
| `frontend` | An ES module with `export function activate(afh)` (sync or async). |
| `styles` | CSS files added to the window while the plugin is on. |
| `permissions` | What it does, shown to the user before install: `shell`, `network`, `files`, `prompt`, `tools`, `ui`, `secrets`. They are a promise to the user, not a sandbox. |
| `settings` | A form in Settings → Plugins → the plugin → Settings. Types: `text`, `number`, `toggle`, `select` (with `options`), `secret`, `textarea`. |

Every path must stay inside the plugin's folder.

### What a manifest can add without code

**Themes**: they show in Settings → Appearance next to AFH's own themes, and in the terminal app.

```json
{"id": "glacier", "name": "Glacier", "dark": true, "accent": "#5ec8ff", "accent0": "#9be7ff", "accent2": "#7a8cff",
 "colors": {"bg": "#0a1118", "side": "#0c141c", "panel": "#101a24", "panel2": "#15212d", "panel3": "#1c2a38",
            "border": "#1e2c3a", "border2": "#2b3d4f", "text": "#e6f1fa", "text2": "#a5b8c8", "text3": "#6d8396", "code": "#070d13"}}
```

All eleven colors are required (`#rrggbb`). `accent0`/`accent2` are optional gradient ends.

**Interfaces**: a whole new look, picked in Settings → Appearance → Interface. Its CSS should style
`html[data-ui="<id>"] …` only, so it changes nothing while another interface is picked. `dark`/`light` name the
themes it starts with (usually the plugin's own); `mode` is the one it opens in. The ids `studio`, `onyx` and
`pebble` belong to AFH.

```json
{"id": "zen", "name": "Zen", "sub": "One calm column", "css": "zen.css", "mode": "dark", "dark": "zen-ink", "light": "zen-rice"}
```

The window's main parts, for interface CSS: `.app` (the grid), `.sidebar`, `.main`, `.topbar`, `.thread`,
`.msg.user .bubble`, `.msg.assistant`, `.composer-wrap`, `.composer`, `.drawer` (the Workbench). Colors are CSS
variables: `--bg`, `--bg-side`, `--panel`, `--panel-2`, `--border`, `--border-2`, `--text`, `--text-2`, `--text-3`,
`--accent`, and `--font`, `--mono`. Look at `plugins/examples/zen/zen.css`.

**Commands**: slash commands that send a prompt (`$ARGUMENTS` is everything after the name, `$1`…`$9` one word each):

```json
{"name": "review-pr", "description": "Review the open PR", "args": "[focus]", "prompt": "Review the open pull request. Focus on $ARGUMENTS."}
```

**Agents**: a mode in the agent picker (`"mode": "primary"`) or a subagent (`"subagent"`):

```json
{"id": "security", "name": "Security", "description": "Finds vulnerabilities", "system": "You audit code for security bugs…", "readonly": true, "color": "#ff5f56"}
```

**Skills**: `"skills": "skills"` adds every `skills/<name>/SKILL.md` to AFH's skills (run them with `/skill`).

**MCP servers**: started with AFH while the plugin is on. `${PLUGIN_DIR}` is the plugin's folder.

```json
{"name": "notes", "command": ["python", "${PLUGIN_DIR}/server.py"], "environment": {"MODE": "fast"}}
{"name": "remote", "url": "https://mcp.example.com/mcp", "headers": {"Authorization": "Bearer …"}}
```

**Shell hooks**: commands at fixed points (the same as Settings → Hooks):

```json
{"event": "post_tool", "matcher": "edit|write", "command": "python ${PLUGIN_DIR}/format.py", "timeout": 30}
```

A hook gets a JSON payload on stdin and `AFH_EVENT`, `AFH_TOOL`, `AFH_TOOL_INPUT`, `AFH_FILES`,
`AFH_SESSION_ID`, `AFH_PROJECT_DIR`. In `pre_tool` and `stop`, exit code 2 blocks the call or sends the agent
back to work with the hook's output.

## 3. Python: `backend.py`

```python
def activate(afh):
    @afh.tool("word_count", "Count the words in a text", {
        "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]})
    async def word_count(ctx, input):
        return f"{len(input['text'].split())} words"

    @afh.command("hello", "Say hello without the model")
    async def hello(args, info):
        return {"reply": f"Hello {args or 'there'}!"}

    @afh.hook("system_prompt")
    def add_rule(text, info):
        return text + "\n\nAlways answer in British English."
```

`activate` runs when AFH starts (or when the plugin is turned on or reloaded). An optional
`def deactivate()` runs when it is turned off. Everything a plugin registers is removed when it is turned off,
so it never needs to clean up after itself. Sync or `async` functions both work everywhere.

### The `afh` object

| | |
| --- | --- |
| `afh.id`, `afh.dir`, `afh.manifest`, `afh.version` | the plugin's id, folder, manifest, and AFH's version |
| `afh.log` | a `logging.Logger` (lines go to AFH's log) |
| `afh.data_dir` | a folder for the plugin's own files |
| `afh.settings`, `afh.setting(key, default)` | the user's values for the manifest's `settings` |
| `afh.save_settings(values)` | save values (merged) |
| `afh.engine` | the AFH engine itself: sessions, providers, MCP… Powerful, but not a stable API |
| `afh.publish(type, **data)` | an event to the window and other plugins: `plugin.<id>.<type>` |
| `afh.task(coro)` | a background task, cancelled when the plugin is turned off |
| `afh.on_unload(fn)` | called when the plugin is turned off or reloaded |
| `await afh.ask_model(prompt, system=..., model=...)` | one answer from the default model (or `{"providerID", "id"}`) outside any thread |

### Tools

```python
@afh.tool(name, description, json_schema, permission=None, replace=False)
async def fn(ctx, input): ...
```

- `ctx.directory` is the project folder, `ctx.session_id` the thread, `ctx.engine` the engine,
  `ctx.emit(type, data)` sends progress.
- Return a `str`, a `dict`/`list` (sent as JSON) or a `ToolResult` (`from afh.engine.types import ToolResult`).
  Raise an exception to report an error to the model.
- `permission="edit" | "shell" | "read" | "web" | "mcp"`: ask the user the way AFH's own tools do, following
  the thread's mode (Ask, Auto…).
- `replace=True` takes the place of a built-in tool with the same name, e.g. your own `web_fetch`.

**Wrap any tool**, built-in or not:

```python
@afh.wrap_tool("shell")
async def timed(next, ctx, input):
    started = time.time()
    result = await next(ctx, input)          # change input before, or the result after
    result.text += f"\n(took {time.time() - started:.1f}s)"
    return result
```

### Commands

```python
afh.command("standup", "Write my standup", prompt="Summarise what changed in git since yesterday as a standup note.")

@afh.command("stats", "Project stats", args="[folder]")
async def stats(args, info):            # info: {"session", "directory", "engine"}
    return "Count the files in " + (args or "this project")   # text: sent to the model as the user's message
    # return {"reply": "…"}                                    # shown in the thread; the model is not called
    # return None                                              # nothing happens
```

### Hooks: code at every step of a run

```python
@afh.hook("system_prompt")   # (text, info) -> new text or None
@afh.hook("request")         # (req: ChatRequest, info) -> change it in place, or return a new one
@afh.hook("message")         # (text, info) -> the user's message, changed, before it is saved and sent
@afh.hook("tool_before")     # (call, info) -> {"block": "why"} or {"input": {...}} or None
@afh.hook("tool_after")      # (result, call, info) -> text or a ToolResult to replace what the model sees
@afh.hook("stop")            # (final_text, info) -> text to send the agent back to work, or None to let it finish
```

`call` is `{"tool": name, "input": {...}}`. `info` has `session`, `sessionID`, `directory`, `agent`, `model`,
`engine` (and `call_id` for tool hooks). When several plugins hook the same point, each gets what the one
before returned. A hook that takes longer than 15 seconds is skipped.

```python
@afh.hook("tool_before")
def no_force_push(call, info):
    if call["tool"] == "shell" and "push --force" in call["input"].get("command", ""):
        return {"block": "Force-pushing is not allowed in this project."}
```

### Events

```python
@afh.on("session.execution.*")          # glob over event types; "*" for all
async def seen(ev):                     # ev: {"id", "type", "created", "data": {...}}
    afh.log.info("%s in %s", ev["type"], ev["data"].get("sessionID"))
```

Useful types: `session.created`, `session.execution.started|succeeded|failed|interrupted`,
`session.step.started|ended`, `session.tool.*`, `permission.asked`, `session.notice`, and every plugin's
`plugin.<id>.<type>`.

### Routes: your own API

```python
@afh.route("/items", methods=["GET", "POST"])
async def items(request):                # a Starlette Request
    if request.method == "POST":
        body = await request.json()
    return {"items": [...]}               # dict/list → JSON; str; bytes; or any Starlette Response
```

The route is `/api/plugin/<id>/items`, behind the same sign-in as the rest of AFH's API (so it also works
from the phone app and the website through the relay). `"/files/*"` matches everything below `/files/`.

Files in the plugin's folder are served at `/plugins/<id>/<path>` while the plugin is on.

### Model providers

```python
def activate(afh):
    afh.provider("my-llm", factory, name="My LLM", base_url="https://api.example.com/v1", env=["MY_LLM_KEY"])

from afh.engine.types import ModelInfo

def factory(config):        # config: ProviderConfig (id, name, kind, base_url, api_key, headers, extra…)
    return MyProvider(config)

class MyProvider:
    def __init__(self, config):
        self.config = config

    async def list_models(self):
        return [ModelInfo("my-model", "My model", context=128_000)]

    async def stream(self, req):          # req: ChatRequest (model, system, messages, tools, variant…)
        yield {"type": "text.delta", "text": "Hello"}
        yield {"type": "usage", "input": 10, "output": 1}
        yield {"type": "finish", "reason": "stop"}
```

Other events: `reasoning.delta`, `tool.start` / `tool.delta` / `tool.end` (tool calls), and
`{"type": "error", "message": ...}`; see `afh/engine/types.py`. With `name`, it is listed under
Settings → Models → Connect a provider. For an OpenAI-compatible service you
do not need a plugin: use a custom endpoint.

### Agents from code

```python
afh.agent("reviewer", "Reviewer", "You review diffs for bugs…", description="Reviews changes", readonly=True, mode="subagent")
```

## 4. The window: `ui.js`

```js
export function activate(afh) {
  const { el } = afh.ui;
  afh.panel({ id: "notes", title: "Notes", icon: "book", render: (body) => body.replaceChildren(el("p", "Hello")) });
  afh.slot("topbar", (box) => box.replaceChildren(el("button.btn.sm", { onclick: () => afh.toast("Hi") }, "Hi")));
  afh.command("hi", { description: "Say hi", run: () => afh.toast("Hi!") });
}
```

| | |
| --- | --- |
| `afh.panel({id, title, icon, render(body, {thread, title})})` | a tab in the Workbench; returns `{open(), refresh()}` |
| `afh.slot(name, render(box, {thread}))` | put something in `topbar`, `composer-left`, `composer-right`, `sidebar`, `sidebar-foot` or `home` (the welcome screen); returns `{el, refresh(), remove()}` |
| `afh.command(name, {description, args, run(args, {thread})})` | a slash command the window runs itself |
| `afh.on(pattern, fn(ev))` | the same events as Python (`"plugin.<id>.*"` for your backend's); returns an unsubscribe function |
| `afh.onMessage(fn(node, message, thread))` | called after each message is drawn: add to it or change it |
| `afh.renderTool(name, fn(part, thread))` | draw a tool's card yourself; return an element, or null for the normal card |
| `afh.settingsPage(render(container))` | your own page under the plugin's Settings |
| `afh.css(text)`, `afh.stylesheet(file)` | add CSS |
| `afh.theme({...})`, `afh.interface({...})` | the same as in the manifest, from code |
| `afh.api.get/post/put/del(path, body)` | your backend's routes (`/api/plugin/<id>/…`) |
| `afh.afhApi` | AFH's own API, as the window uses it |
| `afh.app` | `state`, `ctx`, `thread()`, `send(text)`, `openThread(id)`, `newThread()`, `openSettings(tab)`. Not a stable API |
| `afh.ui` | AFH's own helpers: `el`, `ico`, `icon`, `modal`, `toast`, `confirmDialog`, `promptDialog`, `popover`, `toggle`, `copyText`, `escapeHtml` |
| `afh.asset(file)` | the URL of a file in the plugin's folder |
| `afh.settings` | the user's values (a secret shows only that it is set) |
| `afh.onUnload(fn)` | |

`el("div.card#id", {attrs, dataset, onclick}, ...children)` makes elements the way the rest of AFH does, and
`ico("name")` draws one of AFH's icons. Use AFH's CSS variables (`var(--panel)`, `var(--accent)`…) so a plugin
follows every theme.

Turning a plugin with window parts on or off reloads the window; that is the only way to take its parts off
cleanly. Window parts show in the desktop app and in the browser; the terminal app shows themes only.

## 5. While you make one

- `afh plugin new my-plugin "My plugin"` (or Settings → Plugins → Make one) writes starting files and links
  the folder, so AFH runs it from where it is without copying.
- `afh plugin link <folder>` links a folder you already have.
- After a change: **Reload** on its card, `afh plugin reload <id>`, or ask the agent (it has a `reload_plugin`
  action). Window changes need a window reload (Ctrl+R).
- Errors: on the plugin's card in Settings → Plugins (the last ones, with where they happened), in AFH's log,
  and in the window's developer console for `ui.js`.
- A linked plugin is never paused for changed files.

## 6. Safety

- **Before install** AFH shows what a plugin adds, which permissions it says it needs, and whether it runs code.
- **Changed files**: AFH keeps a fingerprint of an installed plugin's files. If they change, the plugin is
  paused (status "files changed") until the user allows the new files.
- **Errors never stop AFH**: every call into a plugin is guarded. Its errors are kept on its card.
- **Crash guard**: if AFH stops while a plugin is starting, that plugin is turned off on the next start.
- **Safe mode**: Settings → Plugins → Safe mode, `afh plugin safe on`, or start with `run.py --safe`
  (or `AFH_SAFE_MODE=1`). No plugin runs.
- Plugins can use Python's standard library, and anything bundled with AFH. Put pure-Python packages you need
  in the plugin's `lib/` folder.

## 7. Sharing a plugin

Put the folder in a GitHub repository (the manifest at its root, or one plugin per folder). People install it
with `owner/repo`, the repository's link, or a link to a folder in it (`…/tree/main/plugins/x`).
`github:owner/repo#tag` pins a version.

**Plugin lists**: the Browse tab reads JSON lists of plugins. AFH's community list is
`https://raw.githubusercontent.com/Lucifer-xD/afh-plugins/main/index.json`; to be listed, open a pull request
there. Anyone can host a list and add it under Browse → Plugin lists:

```json
{
  "plugins": [
    {"id": "guard-rails", "name": "Guard rails", "description": "Stops dangerous commands", "author": "you",
     "source": "github:you/afh-guard-rails", "version": "1.0.0", "tags": ["safety"], "homepage": "https://github.com/you/afh-guard-rails"}
  ]
}
```
