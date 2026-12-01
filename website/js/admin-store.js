// The owner's plugin store review (admin.html#store): plugins that run code wait here until approved;
// reports people sent; and every plugin in the store, to verify, take down or put back.
// Data: GET /relay/api/admin/store; GET …/store/<id>/<version>/files[?path=] reads a waiting zip;
// POST …/store/<id>/<version> {action: approve|reject, note}; POST …/store/<id> {verified, removed, reason, clearReports}.
// All of them answer 404 to anyone but the owner.
(() => {
  const BASE = "/relay/api/admin/store";
  let A = null;
  let data = null;

  async function call(path, body) {
    const res = await fetch(path, { credentials: "same-origin", method: body ? "POST" : "GET", headers: body ? { "content-type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
    if (!res.ok) {
      let msg = `The server answered ${res.status}`;
      try { msg = (await res.json()).error || msg; } catch {}
      const e = new Error(msg);
      e.status = res.status;
      throw e;
    }
    return res.json();
  }
  const ago = (t) => {
    if (!t) return "—";
    const s = Math.max(0, Date.now() / 1000 - t);
    if (s < 3600) return `${Math.max(1, Math.floor(s / 60))} min ago`;
    if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
    return new Date(t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  };
  const kb = (n) => (n > 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round((n || 0) / 1e3)) + " KB");

  async function load(api) {
    A = api;
    document.title = "Store · AFH";
    if (!data) A.root.replaceChildren(A.tabs(), A.h("p.adm-loading", "Loading…"));
    try {
      data = await call(BASE);
    } catch (e) {
      if (e.status === 404 || e.status === 401) return A.message("Sign in with the site owner's account to review the store.", "/account?next=/admin%23store", "Sign in");
      return A.message(e.message);
    }
    render();
  }

  function render() {
    const { h } = A;
    const pending = data.pending || [], reports = data.reports || [], plugins = data.plugins || [];
    const reported = new Map();
    for (const r of reports) reported.set(r.plugin, (reported.get(r.plugin) || 0) + 1);
    A.root.replaceChildren(
      A.tabs(),
      h("div.adm-head", h("div", h("h1", "Store"), h("p", "Plugins that run code wait here until you approve them. Plugins without code go up at once.")),
        h("button.err-icon", { type: "button", title: "Reload", "aria-label": "Reload", onclick: () => load(A) }, "↻")),
      h("div.adm-tiles",
        A.tile("Waiting for review", pending.length, pending.length ? "Oldest first" : "Nothing to review"),
        A.tile("Reports", reports.length, reported.size ? `About ${reported.size} plugin${reported.size === 1 ? "" : "s"}` : "None"),
        A.tile("Live plugins", plugins.filter((p) => p.live && !p.removed).length, `${plugins.filter((p) => p.removed).length} taken down`),
        A.tile("Installs", plugins.reduce((n, p) => n + (p.downloads || 0), 0), "All plugins, all time")),
      h("section.adm-card.st-sec",
        h("h2", "Waiting for review"),
        pending.length ? h("div.st-queue", pending.map(reviewCard)) : h("div.err-calm", h("b", "All caught up"), "Nothing is waiting.")),
      h("section.adm-card.st-sec",
        h("h2", "Reports"),
        reports.length ? h("table.adm-table.st-table", h("tbody", reports.map((r) => h("tr",
          h("td", h("b", r.plugin)), h("td.st-reason", r.reason), h("td.err-dim", r.by), h("td.err-dim", ago(r.created)),
          h("td", h("button.st-btn", { type: "button", onclick: (e) => act(e.target, r.plugin, { clearReports: true }) }, "Clear")))))) :
          h("p.adm-empty", "No reports.")),
      h("section.adm-card.st-sec",
        h("h2", "Every plugin"),
        h("div.st-scroll", h("table.adm-table.st-table.st-all",
          h("thead", h("tr", h("th", "Plugin"), h("th", "Owner"), h("th", "Live"), h("th", "Installs"), h("th", "Verified"), h("th", ""))),
          h("tbody", plugins.map((p) => h(`tr${p.removed ? ".st-removed" : ""}`,
            h("td", h("b", p.name || p.id), h("div.err-dim.mono", p.id), reported.get(p.id) ? h("span.err-badge.err-back", `${reported.get(p.id)} report${reported.get(p.id) === 1 ? "" : "s"}`) : null),
            h("td.err-dim", p.owner === "afh" ? "AFH" : p.owner),
            h("td.mono", p.live || "—"),
            h("td", A.fmt(p.downloads)),
            h("td", h("input", { type: "checkbox", ...(p.verified ? { checked: "" } : {}), "aria-label": `${p.id} verified`, onchange: (e) => act(e.target, p.id, { verified: e.target.checked }) })),
            h("td", p.removed
              ? h("button.st-btn", { type: "button", onclick: (e) => act(e.target, p.id, { removed: false }) }, "Put back")
              : h("button.st-btn.bad", { type: "button", onclick: (e) => takeDown(e.target, p) }, "Take down")))))))),
      h("p.adm-foot", "A plugin you take down leaves the store at once; people who installed it keep their copy. A rejected version goes back to its maker with your note."),
    );
  }

  function reviewCard(v) {
    const { h } = A;
    const files = h("div.st-files", { hidden: "" });
    const note = h("textarea.st-note", { rows: "2", placeholder: "A note for the maker (shown when you reject it)" });
    const card = h("article.st-item",
      h("div.st-item-head",
        h("div", h("b", v.name), " ", h("span.mono.err-dim", `${v.id} ${v.version}`)),
        h("span.err-dim", `${v.owner} · ${ago(v.published)} · ${v.files} files · ${kb(v.size)}`)),
      v.description ? h("p.st-desc", v.description) : null,
      h("div.st-chips", (v.codeReasons || []).map((r) => h("span.st-chip.code", r)), (v.permissions || []).map((p) => h("span.st-chip", p.label))),
      h("div.st-actions",
        h("button.st-btn", { type: "button", onclick: () => toggleFiles(v, files) }, "Read the files"),
        h("span.st-grow"),
        note,
        h("button.st-btn.bad", { type: "button", onclick: (e) => decide(e.target, v, "reject", note.value) }, "Reject"),
        h("button.st-btn.go", { type: "button", onclick: (e) => decide(e.target, v, "approve", note.value) }, "Approve")),
      files);
    return card;
  }

  async function toggleFiles(v, box) {
    const { h } = A;
    if (!box.hidden) { box.hidden = true; return; }
    box.hidden = false;
    box.replaceChildren(h("p.adm-loading", "Reading…"));
    const base = `${BASE}/${encodeURIComponent(v.id)}/${encodeURIComponent(v.version)}/files`;
    let list;
    try { list = (await call(base)).files; } catch (e) { box.replaceChildren(h("p.adm-empty", e.message)); return; }
    const code = h("pre.st-code", "Choose a file.");
    const names = h("div.st-names", list.map((f, i) => h(`button${i === 0 ? ".on" : ""}`, { type: "button", onclick: (e) => show(f.path, e.currentTarget) }, f.path, h("small", kb(f.size)))));
    async function show(path, btn) {
      names.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === btn));
      code.textContent = "Reading…";
      try { const r = await call(`${base}?path=${encodeURIComponent(path)}`); code.textContent = r.text ?? r.note ?? "(binary file)"; }
      catch (e) { code.textContent = e.message; }
    }
    box.replaceChildren(names, code);
    const first = list.find((f) => /backend\.py$|\.py$/.test(f.path)) || list[0];
    if (first) show(first.path, [...names.children][list.indexOf(first)]);
  }

  async function decide(btn, v, action, note) {
    if (action === "reject" && !note.trim()) { btn.closest(".st-item").querySelector(".st-note").focus(); return; }
    btn.disabled = true;
    try { await call(`${BASE}/${encodeURIComponent(v.id)}/${encodeURIComponent(v.version)}`, { action, note }); await load(A); }
    catch (e) { btn.disabled = false; alertRow(btn, e.message); }
  }

  async function takeDown(btn, p) {
    const row = btn.closest("tr");
    if (!btn.dataset.sure) { btn.dataset.sure = "1"; btn.textContent = "Sure? Take down"; setTimeout(() => { delete btn.dataset.sure; btn.textContent = "Take down"; }, 4000); return; }
    await act(btn, p.id, { removed: true, reason: "Taken down by AFH" });
    row?.classList.add("st-removed");
  }

  async function act(el, pid, body) {
    el.disabled = true;
    try { await call(`${BASE}/${encodeURIComponent(pid)}`, body); await load(A); }
    catch (e) { el.disabled = false; alertRow(el, e.message); }
  }

  function alertRow(el, msg) {
    const n = A.h("span.err-warn.st-msg", " ", msg);
    el.after(n);
    setTimeout(() => n.remove(), 6000);
  }

  window.AFHStore = { load: (api) => load(api), stop() {} };
})();
