// Settings → Plugins, in three parts:
//   Store           the AFH plugin store: search, one-click install and update, a page for each plugin
//   Installed       what is on this computer (on/off, settings, reload, remove, errors), and adding from a link or folder
//   Make & publish  ask the agent to build one, start from the starting files, and publish yours to the store
// Nothing from a link or a folder runs before you have seen what it adds; store plugins that run code were reviewed first.

import { api, native } from "./api.js";
import { P as LOADED } from "./plugins.js";
import { confirmDialog, el, ico, markdown, modal, promptDialog, toast, toggle } from "./ui.js";

const STATUS = {
  on: ["On", "ok"], off: ["Off", ""], error: ["Failed to start", "bad"], broken: ["Can't be read", "bad"], changed: ["Files changed", "warn"],
  incompatible: ["Needs another AFH version", "warn"], safe: ["Paused", "warn"],
};
const KINDS = [["", "All"], ["plugin", "Plugins"], ["theme", "Themes"], ["interface", "Interfaces"]];
const SORTS = [["popular", "Popular"], ["new", "Newest"], ["name", "A to Z"]];
const fmtBytes = (n) => (n > 1e6 ? (n / 1e6).toFixed(1) + " MB" : n > 1e3 ? Math.round(n / 1e3) + " KB" : `${n || 0} B`);
const fmtCount = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(n || 0));
const fmtDate = (t) => (t ? new Date(t * 1000).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "");
const localIcon = (p) => (p.icon ? `/plugin-icon/${encodeURIComponent(p.id)}?v=${encodeURIComponent(p.version || "")}` : "");
const touchesWindow = (p) => (p.adds || []).some((a) => /window|theme|interface|Styles|panel|button/i.test(a)) || p.kind === "theme" || p.kind === "interface";

/** Window parts changed: the only clean way to add or take them off is to load the window again. */
function reloadSoon(msg) {
  toast(msg || "Applying… the window reloads", "ok", 1500);
  setTimeout(() => location.reload(), 900);
}

/** A dialog with a title, a body and buttons; an onClick that returns false keeps it open. */
function dialog({ title, body, actions, wide = false, cls = "" }) {
  let m;
  const buttons = actions.map((a) => {
    const b = el(`button.btn.${a.primary ? "primary" : a.danger ? "danger" : "ghost"}`, { type: "button" }, a.label);
    b.addEventListener("click", async () => {
      if (a.onClick) {
        b.disabled = true;
        const r = await a.onClick(b);
        b.disabled = false;
        if (r === false) return;
      }
      m.close();
    });
    return b;
  });
  m = modal(el(`div.m-body.plug-dialog${wide ? ".wide" : ""}${cls ? "." + cls : ""}`, title ? el("h2", title) : null, body, buttons.length ? el("div.actions", buttons) : null), { small: true });
  return m;
}

/** A plugin's picture: its own icon from the store, or its initials on a colour picked from its id. */
function plugIcon(p, size = 40, src = "") {
  const hue = [...String(p.id || p.name || "x")].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
  const letters = String(p.name || p.id || "?").replace(/[^\p{L}\p{N} ]/gu, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
  const box = el("span.plug-ic", { style: { "--hue": String(hue), "--s": `${size}px` }, "aria-hidden": "true" }, el("span", letters));
  if (src) {
    const img = el("img", { src, alt: "", loading: "lazy", decoding: "async" });
    img.addEventListener("load", () => box.classList.add("has-img"));
    img.addEventListener("error", () => img.remove());
    box.append(img);
  }
  return box;
}

/** Where an installed plugin came from, in a few words (never a long path). */
function sourceLabel(p) {
  const s = p.source || {};
  if (p.dev) return ["Your folder", "folder"];
  if (s.store) return ["AFH Store", "puzzle"];
  const src = String(s.source || "");
  const gh = /github\.com[/:]([^/]+\/[^/#?]+)|^github:([^#]+)/i.exec(src);
  if (gh) return [`GitHub · ${(gh[1] || gh[2]).replace(/\.git$/, "")}`, "github"];
  if (/\.zip($|\?)/i.test(src)) return ["Zip file", "download"];
  if (/^https?:/i.test(src)) return [new URL(src).host, "globe"];
  if (src) return ["A folder", "folder"];
  return ["Built in", "puzzle"];
}

export async function pluginsPane(pane, ctx, opts = {}) {
  pane.classList.add("settings-plugins");
  pane.append(el("h2", "Plugins"), el("p.lead", "Add tools, commands, themes, whole interfaces and panels to AFH. Plugins run on your computer with your permissions; the ones in the AFH Store that run code were reviewed before they went up."));
  const state = { tab: opts.plugin ? "store" : opts.tab || "store", data: null, store: null, q: "", kind: "", sort: "popular", updates: [] };
  const tabs = el("div.plug-tabs", { role: "tablist" });
  const body = el("div.plug-body");
  pane.append(tabs, body);

  const drawTabs = () => {
    const installed = state.data?.plugins?.length || 0;
    const ups = state.updates.length;
    tabs.replaceChildren(...[["store", "Store", "puzzle"], ["installed", "Installed", "check"], ["make", "Make & publish", "sparkle"]].map(([id, label, ic]) =>
      el(`button.plug-tab${state.tab === id ? ".on" : ""}`, { type: "button", role: "tab", "aria-selected": String(state.tab === id), on: { click: () => go(id) } },
        ico(ic), el("span", label),
        id === "installed" && installed ? el(`span.plug-count${ups ? ".hot" : ""}`, ups ? `${ups} update${ups === 1 ? "" : "s"}` : String(installed)) : null)));
  };
  const go = (id) => { state.tab = id; drawTabs(); draw(); };

  async function load() {
    state.data = await api.get("/api/plugins");
    drawTabs();
    return state.data;
  }
  async function loadUpdates() {
    try { state.updates = (await api.get("/api/plugins/store/updates")).updates || []; } catch { state.updates = []; }
    drawTabs();
  }

  async function draw() {
    body.replaceChildren(el("div.plug-loading", el("span.spinner"), "Loading…"));
    try {
      if (!state.data) await load();
      if (state.tab === "installed") return drawInstalled();
      if (state.tab === "store") return await drawStore();
      return await drawMake();
    } catch (e) {
      body.replaceChildren(el("div.plug-empty", ico("alert"), el("b", "Couldn't load this"), el("span", e.message),
        el("button.btn.sm", { type: "button", on: { click: () => draw() } }, ico("refresh"), "Try again")));
    }
  }
  ctx.onPluginsChanged = async () => { await load(); if (state.tab === "installed") drawInstalled(); };

  // ---- store -----------------------------------------------------------------------------------

  const storeIcon = (p) => (p.icon && state.store?.store ? `${state.store.store}/${encodeURIComponent(p.id)}/icon?v=${encodeURIComponent(p.version)}` : "");

  async function drawStore(refresh = false) {
    const search = el("input.inp.plug-search-in", { type: "search", value: state.q, placeholder: "Search the store", "aria-label": "Search the store" });
    const chips = el("div.plug-chips", ...KINDS.map(([k, label]) => el(`button.plug-chip${state.kind === k ? ".on" : ""}`, { type: "button", on: { click: () => { state.kind = k; fetchList(); } } }, label)));
    const sort = el("select.inp.plug-sort", { "aria-label": "Sort", on: { change: (e) => { state.sort = e.target.value; fetchList(); } } },
      ...SORTS.map(([v, l]) => el("option", { value: v, selected: v === state.sort }, l)));
    const grid = el("div.plug-store-grid", { "aria-live": "polite" });
    const tools = el("div.plug-store-tools", el("label.plug-search", ico("search"), search), el("div.plug-store-row", chips, sort));
    let timer = 0;
    search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { state.q = search.value.trim(); fetchList(); }, 220); });

    async function fetchList(force = false) {
      chips.querySelectorAll(".plug-chip").forEach((b, i) => b.classList.toggle("on", KINDS[i][0] === state.kind));
      grid.classList.add("busy");
      try {
        state.store = await api.get(`/api/plugins/store?${new URLSearchParams({ q: state.q, kind: state.kind, sort: state.sort, ...(force ? { refresh: "true" } : {}) })}`);
        const rows = state.store.plugins || [];
        grid.replaceChildren(...(rows.length ? rows.map((p, i) => storeTile(p, i)) : [el("div.plug-empty", ico("search"), el("b", state.q ? "Nothing matches" : "The store is empty for now"),
          el("span", state.q ? "Try other words, or clear the filter." : "Be the first: publish one from Make & publish."))]));
      } catch (e) {
        grid.replaceChildren(el("div.plug-empty", ico("globe"), el("b", "Can't reach the AFH Store"), el("span", e.message),
          el("button.btn.sm", { type: "button", on: { click: () => fetchList(true) } }, ico("refresh"), "Try again")));
      } finally { grid.classList.remove("busy"); }
    }

    const ups = state.updates.length ? el("div.plug-banner", ico("download"), el("span", el("b", `${state.updates.length} update${state.updates.length === 1 ? "" : "s"} ready`), ` for ${state.updates.map((u) => u.name).join(", ")}`),
      el("button.btn.sm.primary", { type: "button", on: { click: (e) => updateAll(e.currentTarget) } }, "Update all")) : null;
    const lists = el("details.plug-lists", { on: { toggle: (e) => { if (e.target.open && !e.target.dataset.done) { e.target.dataset.done = "1"; drawLists(listsBody); } } } },
      el("summary", ico("list"), "Other plugin lists", el("span.plug-dim", "GitHub index.json lists anyone can publish")));
    const listsBody = el("div.plug-lists-body");
    lists.append(listsBody);
    body.replaceChildren(tools, ups, grid, lists);
    grid.replaceChildren(...Array.from({ length: 6 }, () => el("div.plug-tile.skeleton", el("span"), el("span"), el("span"))));
    await fetchList(refresh);
    if (opts.plugin) { const id = opts.plugin; opts.plugin = null; openDetail(id); }
  }

  function installButton(p, { big = false } = {}) {
    const cls = `button.btn${big ? "" : ".sm"}`;
    if (p.installed && !p.update) return el(`${cls}.ghost.plug-installed`, { type: "button", disabled: true }, ico("check"), "Installed");
    if (p.compatible === false) return el(`${cls}.ghost`, { type: "button", disabled: true, title: `Made for AFH ${p.afh}` }, "Needs another AFH");
    const b = el(`${cls}.primary`, { type: "button" }, p.update ? "Update" : p.installed ? "Reinstall" : "Install");
    b.addEventListener("click", (e) => { e.stopPropagation(); install(p, b); });
    return b;
  }

  async function install(p, btn) {
    const label = btn?.textContent;
    if (btn) { btn.disabled = true; btn.replaceChildren(el("span.spinner"), p.update ? "Updating…" : "Installing…"); }
    try {
      const r = await api.post(`/api/plugins/store/${encodeURIComponent(p.id)}/install`, {});
      const bad = r.installed.filter((x) => x.status !== "on" && x.status !== "safe");
      if (bad.length) toast(bad.map((x) => `${x.name}: ${x.error || x.status}`).join("\n"), "err", 9000);
      state.updates = state.updates.filter((u) => u.id !== p.id);
      if (r.installed.some((x) => x.status === "on" && touchesWindow({ ...x, kind: p.kind }))) return reloadSoon(`${p.name} is installed`);
      toast(`${p.name} ${p.update ? "updated" : "installed"}`, "ok");
      await load();
      p.installed = true; p.update = false;
      btn?.replaceWith(installButton(p));
      body.querySelector(`.plug-tile[data-plugin="${CSS.escape(p.id)}"] .plug-tile-foot > .btn`)?.replaceWith(installButton(p));
      return true;
    } catch (e) {
      toast(e.message, "err", 8000);
      if (btn) { btn.disabled = false; btn.textContent = label; }
      return false;
    }
  }

  async function updateAll(btn) {
    btn.disabled = true;
    for (const u of [...state.updates]) await install(u, null);
    await loadUpdates();
    draw();
  }

  function storeTile(p, i) {
    const tile = el("article.plug-tile", { tabIndex: 0, style: { "--i": String(Math.min(i, 12)) }, dataset: { plugin: p.id }, "aria-label": p.name },
      el("div.plug-tile-top", plugIcon(p, 44, storeIcon(p)),
        el("div.plug-tile-name", el("b", p.name, p.verified ? el("span.plug-verified", { title: p.official ? "Made by AFH" : "Verified by AFH" }, ico("shield-check")) : null),
          el("span", p.author || "Unknown author"))),
      el("p.plug-tile-desc", p.description || "No description."),
      el("div.plug-tile-foot",
        el("div.plug-tile-meta",
          el("span", { title: "Installs" }, ico("arrow-down"), fmtCount(p.downloads)),
          p.kind !== "plugin" ? el("span.plug-kind", p.kind === "theme" ? "Theme" : "Interface") : null,
          p.hasCode ? el("span.plug-code", { title: "Runs code on your computer" }, ico("code"), "Code") : null),
        installButton(p)));
    const open = () => openDetail(p.id, p);
    tile.addEventListener("click", open);
    tile.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
    return tile;
  }

  async function openDetail(pid, row = null) {
    const content = el("div.plug-detail", el("div.plug-loading", el("span.spinner"), "Loading…"));
    const m = dialog({ title: null, body: content, actions: [], wide: true, cls: "plug-detail-dialog" });
    let p;
    try { p = await api.get(`/api/plugins/store/${encodeURIComponent(pid)}`); } catch (e) {
      content.replaceChildren(el("div.plug-empty", ico("alert"), el("b", row?.name || pid), el("span", e.message)), el("div.actions", el("button.btn.ghost", { type: "button", on: { click: () => m.close() } }, "Close")));
      return;
    }
    const act = installButton(p, { big: true });
    const reasons = (p.codeReasons || []).join(", ");
    content.replaceChildren(
      el("header.plug-detail-head", plugIcon(p, 64, storeIcon(p)),
        el("div.plug-detail-title",
          el("h2", p.name, p.verified ? el("span.plug-verified", { title: p.official ? "Made by AFH" : "Verified by AFH" }, ico("shield-check")) : null),
          el("div.plug-detail-sub", el("span", p.author || "Unknown author"), el("span", `v${p.version}`), el("span", `${fmtCount(p.downloads)} installs`), p.updated ? el("span", `Updated ${fmtDate(p.updated)}`) : null)),
        el("div.plug-detail-go", act, el("button.btn.ghost.sm.plug-x", { type: "button", title: "Close", "aria-label": "Close", on: { click: () => m.close() } }, ico("x")))),
      p.description ? el("p.plug-detail-desc", p.description) : null,
      el("div.plug-facts",
        el("div.plug-fact", el("span.plug-k", "Adds"), el("div", ...(p.adds?.length ? p.adds : ["Nothing listed"]).map((a) => el("span.pill-tag", a)))),
        (p.permissions || []).length ? el("div.plug-fact", el("span.plug-k", "Can"), el("div", ...p.permissions.map((x) => el("span.pill-tag.warn", x.label)))) : null,
        el("div.plug-fact", el("span.plug-k", "Code"), el("div", p.hasCode ? el("span.plug-code-note", ico("code"), `Runs code on your computer (${reasons || "Python or window code"}). Reviewed by AFH before it went up.`)
          : el("span.plug-safe-note", ico("shield-check"), "No code: only settings, themes or styles.")))),
      p.readme ? el("div.plug-readme.md", { html: markdown(p.readme) }) : null,
      el("footer.plug-detail-foot",
        el("span", `${p.files} files · ${fmtBytes(p.size)}`),
        p.afh ? el("span", `AFH ${p.afh}`) : null,
        p.homepage ? el("a", { href: p.homepage, on: { click: (e) => { e.preventDefault(); native.openExternal(p.homepage); } } }, ico("external"), "Homepage") : null,
        el("button.plug-report", { type: "button", on: { click: () => report(p) } }, ico("alert"), "Report")));
  }

  async function report(p) {
    const reason = await promptDialog({ title: `Report ${p.name}`, label: "What is wrong with it?", placeholder: "It does something it doesn't say, it's broken, it's spam…", confirm: "Send report" });
    if (!reason?.trim()) return;
    try { await api.post(`/api/plugins/store/${encodeURIComponent(p.id)}/report`, { reason: reason.trim() }); toast("Thanks. AFH will look at it.", "ok"); }
    catch (e) { toast(e.message, "err", 7000); }
  }

  async function drawLists(box) {
    box.replaceChildren(el("div.plug-loading", el("span.spinner"), "Reading the lists…"));
    let r;
    try { r = await api.get("/api/plugins/browse"); } catch (e) { box.replaceChildren(el("div.plug-note", e.message)); return; }
    const rows = r.lists.flatMap((l) => l.plugins.map((p) => ({ ...p, list: l.name })));
    const listsInput = el("textarea.inp", { rows: 2, placeholder: "One plugin list (index.json) link per line" }, (state.data.indexes || []).join("\n"));
    box.replaceChildren(
      ...r.lists.filter((l) => l.error).map((l) => el("div.plug-note.bad", ico("alert"), el("span", `${l.url}: ${l.error}`))),
      rows.length ? el("div.plug-rows", ...rows.map((p) => el("div.plug-row.slim", plugIcon(p, 32),
        el("div.plug-row-main", el("b", p.name || p.id, p.version ? el("span.plug-ver", ` ${p.version}`) : null), el("span", p.description || "")),
        el("button.btn.sm", { type: "button", on: { click: () => previewAndInstall(p.source) } }, p.installed ? "Reinstall" : "Install")))) : el("div.plug-note", "These lists are empty for now."),
      el("div.plug-lists-edit", listsInput, el("button.btn.sm", { type: "button", on: { click: async () => {
        try { await api.put("/api/plugins/indexes", { indexes: listsInput.value.split(/\s+/).filter(Boolean) }); await load(); drawLists(box); toast("Saved", "ok", 1200); } catch (e) { toast(e.message, "err"); }
      } } }, "Save lists")));
  }

  // ---- installed -------------------------------------------------------------------------------

  function drawInstalled() {
    const d = state.data;
    const out = [];
    if (d.safe) out.push(el("div.plug-banner.warn", ico("shield"), el("span", el("b", "Safe mode is on."), " No plugin runs until you turn it off."),
      el("button.btn.sm", { type: "button", on: { click: () => setSafe(false) } }, "Turn it off")));
    out.push(addBar());
    if (state.updates.length) out.push(el("div.plug-banner", ico("download"), el("span", el("b", `${state.updates.length} update${state.updates.length === 1 ? "" : "s"} in the store`)),
      el("button.btn.sm.primary", { type: "button", on: { click: (e) => updateAll(e.currentTarget) } }, "Update all")));
    if (!d.plugins.length) out.push(el("div.plug-empty", ico("puzzle"), el("b", "No plugins yet"), el("span", "Install one from the store, paste a link above, or make your own."),
      el("button.btn.sm.primary", { type: "button", on: { click: () => go("store") } }, "Open the store")));
    else out.push(el("div.plug-rows", ...d.plugins.map(pluginRow)));
    out.push(el("div.plug-foot",
      el("div.plug-foot-item", el("div", el("b", "Safe mode"), el("span", "Stops every plugin and starts none. Also: start AFH with AFH_SAFE_MODE=1.")), toggle(!!d.safe, (v) => setSafe(v))),
      el("div.plug-foot-item", el("div", el("b", "Plugins folder"), el("span.plug-path", { title: d.dir }, d.dir)),
        el("button.btn.ghost.sm", { type: "button", on: { click: () => api.post("/api/reveal", { path: d.dir }).catch((e) => toast(e.message, "err")) } }, ico("folder"), "Open"))));
    body.replaceChildren(...out);
  }

  async function setSafe(on) {
    try {
      await api.post("/api/plugins/safe", { on });
      reloadSoon(on ? "Safe mode on: every plugin stopped" : "Safe mode off: plugins start again");
    } catch (e) { toast(e.message, "err", 6000); }
  }

  function addBar() {
    const input = el("input.inp", { placeholder: "Paste a GitHub link, owner/repo, a .zip, or a folder path", "aria-label": "Plugin source" });
    const goBtn = el("button.btn.primary.sm", { type: "button" }, ico("plus"), "Add");
    const run = async () => {
      const src = input.value.trim();
      if (!src) return input.focus();
      goBtn.disabled = true;
      goBtn.replaceChildren(el("span.spinner"), "Reading…");
      try { await previewAndInstall(src); input.value = ""; } finally { goBtn.disabled = false; goBtn.replaceChildren(ico("plus"), "Add"); }
    };
    goBtn.addEventListener("click", run);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });
    return el("div.plug-add", el("label.plug-add-field", ico("download"), input), goBtn,
      el("p.plug-add-note", "You see what it adds and what it can touch before anything is installed or run."));
  }

  function pluginRow(p) {
    const [label, tone] = STATUS[p.status] || [p.status, ""];
    const winErr = LOADED.errors.get(p.id) || [];
    const errors = [...(p.errors || []), ...winErr.map((e) => ({ where: `window: ${e.where}`, message: e.message }))];
    const busy = (btn, fn) => async () => { btn.disabled = true; try { await fn(); } catch (e) { toast(e.message, "err", 7000); } finally { btn.disabled = false; } };
    const update = state.updates.find((u) => u.id === p.id);
    const reload = el("button.btn.ghost.sm", { type: "button", title: "Run its current files again" }, ico("refresh"), "Reload");
    reload.addEventListener("click", busy(reload, async () => {
      const r = await api.post(`/api/plugins/${p.id}/reload`);
      if (touchesWindow(p)) return reloadSoon(`${p.name} reloaded`);
      toast(r.status === "on" ? `${p.name} reloaded` : `${p.name}: ${r.error || r.status}`, r.status === "on" ? "ok" : "err", 5000);
      await load(); drawInstalled();
    }));
    const remove = el("button.btn.ghost.sm.danger", { type: "button" }, ico("trash"), "Remove");
    remove.addEventListener("click", busy(remove, async () => {
      if (!(await confirmDialog({ title: `Remove ${p.name}?`, body: p.dev ? "Its folder stays where it is; AFH stops using it." : "Its files and its saved data are deleted.", confirm: "Remove", danger: true }))) return;
      await api.del(`/api/plugins/${p.id}`);
      if (p.status === "on" && touchesWindow(p)) return reloadSoon(`${p.name} removed`);
      toast(`${p.name} removed`, "ok");
      await load(); drawInstalled();
    }));
    const on = toggle(p.enabled && p.status !== "off", async (v, t) => {
      try {
        const r = await api.post(`/api/plugins/${p.id}/enabled`, { enabled: v });
        if (v && r.status !== "on" && r.status !== "safe") { toast(`${p.name}: ${r.error || STATUS[r.status]?.[0] || r.status}`, "err", 7000); t.classList.remove("on"); }
        if (touchesWindow(p) && (r.status === "on" || !v)) return reloadSoon(v ? `${p.name} is on` : `${p.name} is off`);
        toast(v ? `${p.name} is on` : `${p.name} is off`, "ok", 1600);
        await load(); drawInstalled();
      } catch (e) { toast(e.message, "err", 6000); t.classList.toggle("on", !v); }
    });
    on.setAttribute("aria-label", `${p.name} on or off`);
    const hasSettings = (p.settings || []).length || LOADED.settingsPages.has(p.id);
    const reg = p.registered || {};
    const live = [...(reg.tools || []).map((t) => `tool ${t}`), ...(reg.wraps || []).map((t) => `wraps ${t}`), ...(reg.commands || []).map((c) => `/${c}`),
      ...(reg.hooks || []).map((h) => `hook ${h}`), ...(reg.providers || []).map((x) => `provider ${x}`), ...(reg.routes || []).map((r) => `route ${r}`)];
    const [srcLabel, srcIc] = sourceLabel(p);
    const more = el("div.plug-more",
      p.error ? el("div.plug-error", ico("alert"), el("span", p.error)) : null,
      el("div.plug-facts",
        (p.adds || []).length ? el("div.plug-fact", el("span.plug-k", "Adds"), el("div", ...p.adds.map((a) => el("span.pill-tag", a)))) : null,
        live.length ? el("div.plug-fact", el("span.plug-k", "Running"), el("div", ...live.map((a) => el("code.pill-tag", a)))) : null,
        (p.permissions || []).length ? el("div.plug-fact", el("span.plug-k", "Can"), el("div", ...p.permissions.map((x) => el("span.pill-tag.warn", x.label)))) : null,
        el("div.plug-fact", el("span.plug-k", "From"), el("div", el("span.plug-from", { title: p.source?.source || p.dir || "" }, ico(srcIc), srcLabel,
          p.source?.commit ? el("code", p.source.commit.slice(0, 8)) : null)))),
      errors.length ? el("details.plug-errs", el("summary", `${errors.length} recent error${errors.length === 1 ? "" : "s"}`),
        ...errors.slice(-6).map((e) => el("div.plug-err", el("b", e.where), el("span", e.message), e.trace ? el("pre", e.trace) : null))) : null,
      el("div.plug-actions",
        p.status === "changed" ? el("button.btn.sm", { type: "button", on: { click: async () => { try { await api.post(`/api/plugins/${p.id}/approve`); reloadSoon(`${p.name} allowed`); } catch (e) { toast(e.message, "err"); } } } }, ico("check"), "Allow the new files") : null,
        hasSettings ? el("button.btn.ghost.sm", { type: "button", on: { click: () => openSettings(p) } }, ico("sliders"), "Settings") : null,
        p.homepage ? el("button.btn.ghost.sm", { type: "button", on: { click: () => native.openExternal(p.homepage) } }, ico("external"), "Homepage") : null,
        reload, remove));
    const row = el(`div.plug-row${p.error || errors.length ? ".has-err" : ""}`, { dataset: { plugin: p.id } });
    const chev = el("button.plug-chev", { type: "button", "aria-expanded": "false", "aria-label": `Details of ${p.name}`, title: "Details" }, ico("chev-down"));
    const flip = () => { const open = row.classList.toggle("open"); chev.setAttribute("aria-expanded", String(open)); };
    chev.addEventListener("click", flip);
    const main = el("div.plug-row-main", { on: { click: flip } },
      el("b", p.name, p.version ? el("span.plug-ver", ` ${p.version}`) : null, p.dev ? el("span.pill-tag", "Developing") : null),
      el("span", p.description || p.author || ""));
    row.append(
      el("div.plug-row-head", plugIcon(p, 36, localIcon(p)),
        main,
        el("div.plug-row-side",
          update ? el("button.btn.sm.primary", { type: "button", on: { click: (e) => install(update, e.currentTarget) } }, "Update") : null,
          el(`span.plug-state.${tone || "plain"}`, el("i"), label),
          p.status === "broken" || p.status === "incompatible" ? null : on, chev)),
      more);
    if (p.error || errors.length) row.classList.add("open");
    return row;
  }

  function openSettings(p) {
    const inputs = {};
    const rows = (p.settings || []).map((s) => {
      let input;
      if (s.type === "toggle") input = toggle(!!s.value, () => {});
      else if (s.type === "select") input = el("select.inp", ...(s.options || []).map((o) => { const [v, l] = Array.isArray(o) ? o : typeof o === "object" ? [o.value, o.label] : [o, o]; return el("option", { value: v, selected: String(v) === String(s.value) }, l); }));
      else if (s.type === "textarea") input = el("textarea.inp", { rows: 4 }, s.value ?? "");
      else input = el("input.inp", { type: s.type === "number" ? "number" : s.type === "secret" ? "password" : "text", value: s.value ?? "", placeholder: s.type === "secret" ? "not set" : "" });
      inputs[s.key] = [s, input];
      return el("div.field", el("label", s.label), input, s.help ? el("div.help", s.help) : null);
    });
    const custom = LOADED.settingsPages.get(p.id);
    const customBox = custom ? el("div.plug-custom") : null;
    const m = dialog({
      title: `${p.name} settings`, body: el("div.plug-settings", ...rows, customBox),
      actions: rows.length ? [{ label: "Cancel" }, { label: "Save", primary: true, onClick: async () => {
        const values = {};
        for (const [k, [s, input]] of Object.entries(inputs)) values[k] = s.type === "toggle" ? input.classList.contains("on") : s.type === "number" ? Number(input.value) : input.value;
        try { await api.put(`/api/plugins/${p.id}/settings`, { values }); toast("Saved", "ok", 1400); await load(); drawInstalled(); } catch (e) { toast(e.message, "err"); return false; }
      } }] : [{ label: "Close", primary: true }],
    });
    if (custom) { try { custom(customBox); } catch (e) { customBox.append(el("div.plug-error", ico("alert"), el("span", e.message))); } }
    return m;
  }

  // ---- install from a link or folder (a preview first) ---------------------------------------------

  async function previewAndInstall(source) {
    let pv;
    try {
      pv = await api.post("/api/plugins/preview", { source });
    } catch (e) { toast(e.message, "err", 8000); return; }
    const ok = pv.plugins.filter((x) => x.id);
    const chosen = new Set(ok.filter((x) => x.compatible !== false).map((x) => x.id));
    const item = (x) => {
      if (x.error) return el("div.plug-pv.bad", el("b", x.folder), el("span", x.error));
      const box = el("input", { type: "checkbox", checked: chosen.has(x.id), disabled: ok.length === 1, on: { change: (e) => e.target.checked ? chosen.add(x.id) : chosen.delete(x.id) } });
      return el("div.plug-pv",
        el("div.plug-pv-head", ok.length > 1 ? box : null, plugIcon(x, 32), el("div.plug-row-main", el("b", x.name, el("span.plug-ver", ` ${x.version}`)), el("span", x.author ? `by ${x.author}` : "")),
          x.update ? el("span.pill-tag.warn", x.installedVersion ? `replaces ${x.installedVersion}` : "replaces the installed one") : null,
          x.compatible === false ? el("span.pill-tag.bad", "made for another AFH version") : null),
        x.description ? el("p", x.description) : null,
        el("div.plug-facts",
          el("div.plug-fact", el("span.plug-k", "Adds"), el("div", ...(x.adds.length ? x.adds : ["nothing"]).map((a) => el("span.pill-tag", a)))),
          x.permissions.length ? el("div.plug-fact", el("span.plug-k", "Can"), el("div", ...x.permissions.map((y) => el("span.pill-tag.warn", y.label)))) : null,
          el("div.plug-fact", el("span.plug-k", "Size"), el("div", el("span.plug-dim", `${x.files} files · ${fmtBytes(x.bytes)}`)))));
    };
    const runsCode = ok.some((x) => x.runsCode);
    dialog({
      title: ok.length === 1 ? `Install ${ok[0].name}?` : `Install plugins from ${pv.github || "this source"}?`,
      body: el("div.plug-preview",
        el("div.plug-from", ico("download"), el("span", pv.github || pv.source.split(/[\\/]/).slice(-2).join("/")), pv.commit ? el("code", pv.commit.slice(0, 8)) : null),
        ...pv.plugins.map(item),
        runsCode ? el("div.plug-warn", ico("alert"), el("span", "This runs code on your computer with your permissions (files, commands, the internet). Install it only if you trust who made it.")) : null),
      actions: [{ label: "Cancel" }, { label: "Install", primary: true, onClick: async () => {
        if (!chosen.size) { toast("Choose at least one", "info"); return false; }
        try {
          const r = await api.post("/api/plugins/install", { token: pv.token, ids: [...chosen], enable: true });
          const bad = r.installed.filter((p) => p.status !== "on" && p.status !== "safe");
          if (bad.length) toast(bad.map((p) => `${p.name}: ${p.error || p.status}`).join("\n"), "err", 9000);
          if (r.installed.some((p) => p.status === "on" && touchesWindow(p))) return reloadSoon(`Installed ${r.installed.map((p) => p.name).join(", ")}`);
          toast(`Installed ${r.installed.map((p) => p.name).join(", ")}`, "ok");
          state.tab = "installed"; drawTabs(); await load(); drawInstalled();
        } catch (e) { toast(e.message, "err", 8000); return false; }
      } }],
    });
  }

  // ---- make & publish ----------------------------------------------------------------------------

  async function drawMake() {
    const idea = el("textarea.inp", { rows: 3, placeholder: "A Pomodoro timer next to the message box that tells the agent to take a break…" });
    const ask = el("button.btn.primary.sm", { type: "button" }, ico("sparkle"), "Build it");
    ask.addEventListener("click", () => {
      const text = idea.value.trim();
      if (!text) return idea.focus();
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); // closes Settings
      ctx.setInput?.(`/make-plugin ${text}`);
    });
    const agentCard = el("section.plug-hero",
      el("div.plug-hero-text", el("h3", "Describe it. The agent builds it."), el("p", "It writes the plugin, turns it on, loads it and fixes what fails. You can publish it from here when it works.")),
      el("div.plug-hero-form", idea, el("div.plug-hero-go", el("span.plug-dim", "Runs /make-plugin in a new message"), ask)));

    // publish
    const pub = el("section.plug-sec", el("div.plug-sec-head", el("h3", ico("download"), "Publish to the AFH Store"),
      el("p", "Anyone with AFH can then install it with one click. Plugins without code go up at once; plugins that run code go up after AFH reviews them.")),
      el("div.plug-loading", el("span.spinner"), "Checking your AFH account…"));
    const mineBox = el("section.plug-sec", { hidden: true });

    // the starting files and a linked folder
    const idIn = el("input.inp", { placeholder: "my-plugin", "aria-label": "Id" });
    const nameIn = el("input.inp", { placeholder: "My plugin", "aria-label": "Name" });
    const descIn = el("input.inp", { placeholder: "What it does", "aria-label": "Description" });
    const make = el("button.btn.sm", { type: "button" }, ico("plus"), "Make the files");
    make.addEventListener("click", async () => {
      try {
        const r = await api.post("/api/plugins/new", { id: idIn.value.trim(), name: nameIn.value.trim(), description: descIn.value.trim() });
        toast(`Made ${r.name}. Turn it on under Installed.`, "ok", 6000);
        await load(); drawMake();
      } catch (e) { toast(e.message, "err", 6000); }
    });
    const linkIn = el("input.inp", { placeholder: "A folder with an afh-plugin.json", "aria-label": "Folder" });
    const pick = native.available() ? el("button.btn.ghost.sm", { type: "button", title: "Choose a folder", on: { click: async () => { const f = await native.pickFolder(); if (f) linkIn.value = f; } } }, ico("folder")) : null;
    const link = el("button.btn.sm", { type: "button" }, "Link");
    link.addEventListener("click", async () => {
      try { const r = await api.post("/api/plugins/link", { folder: linkIn.value.trim() }); toast(`Linked ${r.name}. Turn it on under Installed.`, "ok", 5000); await load(); drawMake(); }
      catch (e) { toast(e.message, "err", 6000); }
    });
    const build = el("section.plug-sec", el("div.plug-sec-head", el("h3", ico("code"), "Build it yourself"), el("p", "A Python part (a tool and a command) and a window part (a Workbench tab), linked so your edits apply when you press Reload.")),
      el("div.plug-form", el("div.field", el("label", "Id"), idIn), el("div.field", el("label", "Name"), nameIn), el("div.field.wide", el("label", "Description"), descIn), el("div.plug-form-go", make)),
      el("div.plug-split", el("span", "or work on one in your own folder")),
      el("div.plug-add", el("label.plug-add-field", ico("folder"), linkIn), pick, link),
      el("button.plug-guide", { type: "button", on: { click: () => native.openExternal("https://github.com/Lucifer-xD/agent-flow-harness/blob/main/afh/engine/data/plugins.md") } },
        ico("book"), el("span", el("b", "The plugin guide"), el("span", "The manifest, the Python API (tools, commands, hooks, providers, routes) and the window API (panels, buttons, themes, interfaces).")), ico("external")));
    body.replaceChildren(agentCard, pub, mineBox, build);

    let mine;
    try { mine = await api.get("/api/plugins/store/mine"); } catch (e) { mine = { signedIn: true, error: e.message, plugins: [] }; }
    const head = pub.firstChild;
    if (!mine.signedIn) {
      pub.replaceChildren(head, el("div.plug-account", ico("user"), el("div", el("b", "Sign in to your AFH account to publish"), el("span", "It's free, and it's the same account the phone app uses.")),
        el("button.btn.sm.primary", { type: "button", on: { click: () => ctx.redraw?.("remote", { find: "AFH account" }) } }, "Sign in")));
      return;
    }
    const byId = new Map((mine.plugins || []).map((x) => [x.id, x]));
    let taken = new Set();
    try { taken = new Set(((state.store && !state.q && !state.kind) ? state.store : await api.get("/api/plugins/store")).plugins.map((x) => x.id)); } catch {}
    // someone else's plugin (an example, or one installed from the store) can't be published under its id
    const local = state.data.plugins.filter((p) => byId.has(p.id) || !(taken.has(p.id) || p.source?.store));
    pub.replaceChildren(head,
      mine.error ? el("div.plug-note.bad", ico("alert"), el("span", mine.error)) : null,
      local.length ? el("div.plug-rows", ...local.map((p) => publishRow(p, byId.get(p.id)))) : el("div.plug-note", "Make or link a plugin first; it shows up here, ready to publish."));
    if ((mine.plugins || []).length) {
      mineBox.hidden = false;
      mineBox.replaceChildren(el("div.plug-sec-head", el("h3", ico("puzzle"), "Yours in the store")), el("div.plug-rows", ...mine.plugins.map(mineRow)));
    }
  }

  function storeStatus(x) {
    if (!x) return null;
    if (x.removed) return ["Removed", "bad", x.removedReason];
    const top = x.versions?.[0];
    if (!top) return null;
    if (top.status === "live") return ["Live", "ok", ""];
    if (top.status === "pending") return ["Waiting for review", "warn", ""];
    if (top.status === "rejected") return ["Not accepted", "bad", top.reviewNote];
    return [top.status, "", ""];
  }

  function publishRow(p, inStore) {
    const top = inStore?.versions?.[0];
    const already = top && top.version === p.version && top.status !== "rejected";
    const b = el(`button.btn.sm${already ? ".ghost" : ".primary"}`, { type: "button", disabled: !!already || p.status === "broken" },
      already ? (top.status === "pending" ? "Sent" : "Up to date") : inStore ? `Publish ${p.version}` : "Publish");
    b.addEventListener("click", async () => {
      if (!(await confirmDialog({ title: `Publish ${p.name} ${p.version}?`, body: `Everyone using AFH can see and install it. Its files are uploaded as they are now${p.dev ? " in your folder" : ""}. Check it has no keys or private notes in it.`, confirm: "Publish" }))) return;
      b.disabled = true; b.replaceChildren(el("span.spinner"), "Uploading…");
      try {
        const r = await api.post(`/api/plugins/${encodeURIComponent(p.id)}/publish`, {});
        toast(r.status === "pending" ? `${p.name} was sent. It runs code, so it goes up after a review.` : `${p.name} is in the store`, "ok", 7000);
        drawMake();
      } catch (e) { toast(e.message, "err", 9000); b.disabled = false; b.textContent = "Publish"; }
    });
    const st = storeStatus(inStore);
    return el("div.plug-row.slim", plugIcon(p, 32, localIcon(p)),
      el("div.plug-row-main", el("b", p.name, el("span.plug-ver", ` ${p.version || ""}`)), el("span", st ? `In the store: ${st[0].toLowerCase()}${top ? ` (${top.version})` : ""}` : p.dev ? "In your folder" : "Not published")),
      b);
  }

  function mineRow(x) {
    const st = storeStatus(x) || ["", "", ""];
    const top = x.versions?.[0] || {};
    const off = el("button.btn.ghost.sm.danger", { type: "button", title: "Take it out of the store" }, "Unpublish");
    off.addEventListener("click", async () => {
      if (!(await confirmDialog({ title: `Unpublish ${top.name || x.id}?`, body: "It leaves the store. People who installed it keep their copy.", confirm: "Unpublish", danger: true }))) return;
      try { await api.del(`/api/plugins/store/${encodeURIComponent(x.id)}`); toast("Unpublished", "ok"); drawMake(); } catch (e) { toast(e.message, "err"); }
    });
    return el("div.plug-row.slim", plugIcon({ id: x.id, name: top.name || x.id }, 32),
      el("div.plug-row-main", el("b", top.name || x.id, el("span.plug-ver", ` ${top.version || ""}`), x.verified ? el("span.plug-verified", ico("shield-check")) : null),
        el("span", st[2] ? `${st[0]}: ${st[2]}` : `${fmtCount(x.downloads)} installs`)),
      el(`span.plug-state.${st[1] || "plain"}`, el("i"), st[0]),
      x.removed ? null : off);
  }

  drawTabs();
  draw();
  loadUpdates();
}
