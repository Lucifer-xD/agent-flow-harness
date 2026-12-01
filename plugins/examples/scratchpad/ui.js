// Scratchpad: a Workbench tab with the project's notes. Saves as you type; follows the agent's edits live.
export function activate(afh) {
  const { el } = afh.ui;
  let box = null, project = null, timer = null;
  const current = () => afh.app.thread()?.session?.location?.directory || afh.app.ctx?.project?.() || "";

  async function load(body) {
    project = current();
    if (!project) { body.replaceChildren(el("div.drawer-empty", el("div", "Open a project to use its scratchpad."))); box = null; return; }
    const { text } = await afh.api.get(`/notes?project=${encodeURIComponent(project)}`);
    box = el("textarea.scratch-text", { placeholder: "Notes for this project. The agent can read and write them with its scratchpad tool.", spellcheck: true });
    box.value = text;
    box.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => afh.api.put(`/notes?project=${encodeURIComponent(project)}`, { text: box.value }), 500);
    });
    body.replaceChildren(el("div.scratch", box, el("div.scratch-foot", "Saved as you type")));
  }

  const panel = afh.panel({ id: "notes", title: "Scratchpad", icon: "book", render: (body) => load(body) });
  afh.on("plugin.scratchpad.changed", async (ev) => {
    if (!box || ev.data?.project !== project || document.activeElement === box) return;
    const { text } = await afh.api.get(`/notes?project=${encodeURIComponent(project)}`);
    box.value = text;
  });
  afh.command("scratch", { description: "Open the scratchpad", run: () => panel.open() });
}
