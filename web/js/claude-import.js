// Bring Claude Code sessions into AFH: every session Claude Code kept on this computer (from a terminal or the Claude
// app's Code tab), in one list to pick from, one by one, by folder, or all at once. Each picked session becomes an AFH
// thread in the same folder, and its next message carries on that very session in Claude Code. Data:
// GET /api/claude-code/sessions, POST /api/claude-code/import (engine/ccimport.py).

import { api } from "./api.js";
import { ago, basename, el, ico, modal, toast } from "./ui.js";

const size = (n) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);
const APP = { desktop: "Claude app", terminal: "Terminal" };

/** Opens the picker. `onOpen(threadId)` opens a thread (the first imported one, or one already in AFH). */
export function openClaudeImport({ onOpen, onImported } = {}) {
  const body = el("div.m-body.dlg.cci");
  const dlg = modal(body, {});
  dlg.box.classList.add("cci-box");
  const picked = new Set();
  let all = [];
  let query = "";
  let hideDone = true;

  const search = el("input.inp.cci-search", { type: "search", placeholder: "Search by title or folder", on: { input: (e) => { query = e.target.value.trim().toLowerCase(); draw(); } } });
  const allBox = el("input", { type: "checkbox", on: { change: (e) => { for (const s of shown()) if (!s.thread) e.target.checked ? picked.add(s.id) : picked.delete(s.id); draw(); } } });
  const doneBox = el("input", { type: "checkbox", checked: true, on: { change: (e) => { hideDone = e.target.checked; draw(); } } });
  const list = el("div.cci-list", el("div.cci-empty", el("span.spinner"), " Reading your Claude Code sessions…"));
  const count = el("span.cci-count");
  const go = el("button.btn.primary", { type: "button", disabled: true, on: { click: run } }, ico("arrow-down"), "Import");
  const status = el("div.cci-status", { hidden: true });

  body.append(
    el("div.cci-head", el("span.cci-icon", ico("arrow-down")), el("div",
      el("h2", "Bring your Claude Code sessions"),
      el("p.lead", "Every session Claude Code kept on this computer, from the terminal or the Claude app. Pick the ones to carry on in AFH: each one opens as a thread in the same folder and goes on in the same Claude Code session."))),
    el("div.cci-tools", search,
      el("label.cci-check", allBox, el("span", "Select all")),
      el("label.cci-check", doneBox, el("span", "Hide ones already in AFH"))),
    list, status,
    el("div.actions", count, el("button.btn.ghost", { type: "button", on: { click: () => dlg.close() } }, "Close"), go));

  function shown() {
    return all.filter((s) => (!hideDone || !s.thread) && (!query || `${s.title} ${s.directory} ${s.first}`.toLowerCase().includes(query)));
  }

  function row(s) {
    const box = el("input", { type: "checkbox", checked: picked.has(s.id), disabled: !!s.thread,
      on: { change: (e) => { e.target.checked ? picked.add(s.id) : picked.delete(s.id); draw(); } } });
    // a conversation the Claude app went on with in new files (each time it compacted it): listed once, by its newest file
    const parts = s.parts > 1 ? `latest of ${s.parts} parts` : null;
    const meta = [APP[s.app] || null, s.model ? s.model.replace(/^claude-/, "") : null, ago(s.modified), parts, size(s.size)].filter(Boolean).join(" · ");
    return el(`label.cci-row${s.thread ? ".done" : ""}${picked.has(s.id) ? ".on" : ""}`, { title: s.first },
      box,
      el("div.cci-main", el("b", s.title),
        // several sessions may carry the same name: their first words tell them apart
        s.first && s.first.trim() !== (s.title || "").trim() ? el("span.cci-first", s.first) : null,
        el("span", meta),
        !s.exists ? el("span.cci-warn", ico("alert"), "Its folder is gone: the thread opens in your home folder and starts a new Claude Code session") : null),
      s.thread ? el("button.btn.sm.ghost", { type: "button", on: { click: (e) => { e.preventDefault(); dlg.close(); onOpen?.(s.thread); } } }, "Open") : null);
  }

  function draw() {
    const items = shown();
    if (!all.length) {
      list.replaceChildren(el("div.cci-empty", "No Claude Code sessions on this computer yet."));
    } else if (!items.length) {
      list.replaceChildren(el("div.cci-empty", query ? "Nothing matches." : "Every session here is already in AFH."));
    } else {
      // grouped by folder, newest folder first, as the user remembers their projects
      const groups = new Map();
      for (const s of items) {
        const k = s.directory || "";
        if (!groups.has(k)) groups.set(k, []);
        groups.get(k).push(s);
      }
      const out = [];
      for (const [dir, ss] of groups) {
        const free = ss.filter((s) => !s.thread);
        const on = free.length && free.every((s) => picked.has(s.id));
        out.push(el("div.cci-folder", el("label.cci-check", el("input", { type: "checkbox", checked: !!on, disabled: !free.length,
          on: { change: (e) => { for (const s of free) e.target.checked ? picked.add(s.id) : picked.delete(s.id); draw(); } } }),
          el("b", basename(dir) || "No folder")), el("span", dir)));
        out.push(...ss.map(row));
      }
      list.replaceChildren(...out);
    }
    const free = items.filter((s) => !s.thread);
    allBox.checked = free.length > 0 && free.every((s) => picked.has(s.id));
    allBox.indeterminate = !allBox.checked && free.some((s) => picked.has(s.id));
    count.textContent = picked.size ? `${picked.size} picked` : "";
    go.disabled = !picked.size;
    go.replaceChildren(ico("arrow-down"), picked.size > 1 ? `Import ${picked.size} sessions` : "Import");
  }

  async function run() {
    const ids = [...picked];
    go.disabled = true;
    status.hidden = false;
    status.className = "cci-status";
    status.replaceChildren(el("span.spinner"), ` Bringing ${ids.length === 1 ? "the session" : `${ids.length} sessions`} into AFH…`);
    let out;
    try {
      out = await api.post("/api/claude-code/import", { ids });
    } catch (e) {
      status.className = "cci-status bad";
      status.replaceChildren(ico("alert"), e.message);
      go.disabled = false;
      return;
    }
    const got = out.imported || [];
    for (const x of got) {
      const s = all.find((y) => y.id === x.id);
      if (s) s.thread = x.thread;
      picked.delete(x.id);
    }
    for (const x of out.existing || []) picked.delete(x.id);
    draw();
    onImported?.(out);
    const added = (out.projectsAdded || []).map((p) => basename(p));
    const failed = out.failed || [];
    status.className = `cci-status ${failed.length ? "warn" : "ok"}`;
    status.replaceChildren(ico(failed.length ? "alert" : "check"), el("div",
      el("b", got.length ? `${got.length} session${got.length === 1 ? "" : "s"} now in AFH` : "Nothing new imported"),
      failed.length ? el("span", `${failed.length} not imported: ${failed.slice(0, 3).map((f) => f.error).join(" · ")}`) : null,
      el("span", (got.length === 1 ? "It is in the sidebar under its folder" : "They are in the sidebar under their folders")
        + (added.length ? `, now in your projects: ${added.slice(0, 4).join(", ")}${added.length > 4 ? ` and ${added.length - 4} more` : ""}.`
          : `. ${got.length === 1 ? "It goes" : "Each one goes"} on in its Claude Code session when you send a message.`)),
      got.length ? el("button.btn.sm", { type: "button", on: { click: () => { dlg.close(); onOpen?.(got[0].thread); } } }, ico("arrow-up"), "Open the first one") : null));
    if (got.length) toast(`${got.length} Claude Code session${got.length === 1 ? "" : "s"} imported`, "ok", 2200);
  }

  api.get("/api/claude-code/sessions").then((r) => { all = r.sessions || []; draw(); }).catch((e) => {
    list.replaceChildren(el("div.cci-empty.bad", ico("alert"), ` ${e.message}`));
  });
  setTimeout(() => search.focus(), 50);
  return dlg;
}
