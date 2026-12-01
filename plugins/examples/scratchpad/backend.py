"""Scratchpad: notes per project in the plugin's data folder, a tool for the agent and routes for the window."""

import hashlib
import json


def activate(afh):
    def path(project: str):
        key = hashlib.sha1(project.encode("utf-8")).hexdigest()[:16]
        return afh.data_dir / f"{key}.json"

    def read(project: str) -> str:
        try:
            return json.loads(path(project).read_text(encoding="utf-8")).get("text", "")
        except (OSError, ValueError):
            return ""

    def write(project: str, text: str) -> None:
        path(project).write_text(json.dumps({"project": project, "text": text}), encoding="utf-8")
        afh.publish("changed", project=project)  # the window hears plugin.scratchpad.changed

    @afh.tool("scratchpad", "The user's scratchpad for this project: notes you both read and write. action=read, or action=write with the full new text.",
              {"type": "object", "properties": {"action": {"type": "string", "enum": ["read", "write"]}, "text": {"type": "string"}}, "required": ["action"]})
    async def tool(ctx, input):
        if input.get("action") == "write":
            write(ctx.directory, str(input.get("text") or ""))
            return "Saved the scratchpad."
        return read(ctx.directory) or "(the scratchpad is empty)"

    @afh.route("/notes", methods=["GET", "PUT"])
    async def notes(request):
        project = request.query_params.get("project") or ""
        if request.method == "PUT":
            body = await request.json()
            write(project, str(body.get("text") or ""))
            return {"ok": True}
        return {"text": read(project)}
