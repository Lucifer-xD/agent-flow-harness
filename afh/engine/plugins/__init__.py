"""AFH plugins: a folder with an ``afh-plugin.json`` that adds to or changes anything in AFH — tools,
commands, agents, providers, prompts, tool calls, API routes, themes, interfaces and the window itself.
See afh/engine/data/plugins.md (the plugin guide)."""

from .host import HOST, PluginHost, folder_hash, plugins_dir, safe_mode  # noqa: F401
