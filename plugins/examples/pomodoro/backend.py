"""Pomodoro: focus_log tool and /log route."""

from datetime import datetime


def activate(afh):
    def log_path():
        return afh.data_dir / "focus.log"

    @afh.tool(
        "focus_log",
        "Write a short line to the Pomodoro focus log file in the plugin's data folder.",
        {
            "type": "object",
            "properties": {
                "line": {
                    "type": "string",
                    "description": "Short focus note or status line to append to the log.",
                }
            },
            "required": ["line"],
        },
    )
    async def focus_log(ctx, input):
        text = " ".join(str(input.get("line") or "").splitlines()).strip()
        if not text:
            raise ValueError("line must not be empty")
        ts = datetime.now().astimezone().isoformat(timespec="seconds")
        entry = f"[{ts}] {text}"
        path = log_path()
        with path.open("a", encoding="utf-8") as f:
            f.write(entry + "\n")
        return f"Logged to {path.name}: {entry}"

    @afh.route("/log", methods=["GET"])
    async def get_log(request):
        path = log_path()
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            text = ""
        return {"lines": text.splitlines(), "text": text}
