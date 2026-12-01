// Run timer: a clock in the composer that counts while the agent works on the open thread.
export function activate(afh) {
  const { el } = afh.ui;
  const runs = new Map(); // session id → {start, last}
  let tick = null;
  const fmt = (ms) => { const s = Math.round(ms / 1000); return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`; };
  const current = () => afh.app.thread()?.id;

  const slot = afh.slot("composer-right", (box) => {
    const r = runs.get(current());
    if (!r) { box.replaceChildren(); return; }
    const running = r.start != null;
    box.replaceChildren(el("span.run-timer" + (running ? ".is-running" : ""), { title: running ? "The agent is working" : "How long the last run took" },
      running ? fmt(Date.now() - r.start) : fmt(r.last)));
  });
  afh.css(`.run-timer { font: 500 11.5px/1 var(--mono, ui-monospace, monospace); color: var(--text-3); padding: 4px 8px; border-radius: 999px; border: 1px solid var(--border); white-space: nowrap; }
    .run-timer.is-running { color: var(--accent); border-color: color-mix(in srgb, var(--accent) 40%, var(--border)); }`);

  // One timer only while something runs: nothing ticks when the app is idle.
  const sync = () => {
    const busy = [...runs.values()].some((r) => r.start != null);
    if (busy && !tick) tick = setInterval(slot.refresh, 1000);
    if (!busy && tick) { clearInterval(tick); tick = null; }
    slot.refresh();
  };
  afh.on("session.execution.started", (ev) => { const sid = ev.data?.sessionID; if (sid) { runs.set(sid, { start: Date.now(), last: runs.get(sid)?.last || 0 }); sync(); } });
  for (const end of ["succeeded", "failed", "interrupted"]) {
    afh.on(`session.execution.${end}`, (ev) => {
      const r = runs.get(ev.data?.sessionID);
      if (r?.start != null) { r.last = Date.now() - r.start; r.start = null; sync(); }
    });
  }
  // Opening another thread shows its own timer.
  let shown = current();
  setInterval(() => { if (current() !== shown) { shown = current(); slot.refresh(); } }, 1500);
  afh.onUnload(() => clearInterval(tick));
}
