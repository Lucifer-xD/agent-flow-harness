// Settings → Plugins: what is installed (on/off, settings, reload, remove, errors), plugin lists to browse,
// installing from a link or a folder (a preview first: nothing runs before you have seen it), and making a new one.

import { api } from "./api.js";
import { P as LOADED } from "./plugins.js";
import { confirmDialog, el, ico, modal, toast, toggle } from "./ui.js";

const STATUS = {
  on: ["On", "ok"], off: ["Off", ""], error: ["Failed to start", "bad"], broken: ["Can't be read", "bad"], changed: ["Files changed", "warn"],
  incompatible: ["Needs another AFH version", "warn"], safe: ["Paused (safe mode)", "warn"],
};
const fmtBytes = (n) => (n > 1e6 ? (n / 1e6).toFixed(1) + " MB" : n > 1e3 ? Math.round(n / 1e3) + " KB" : `${n || 0} B`);

/** Window parts changed: the only clean way to add or take them off is to load the window again. */
function reloadSoon(msg) {
  toast(msg || "Applying… the window reloads", "ok", 1500);
  setTimeout(() => location.reload(), 900);
}
/** A dialog with a title, a body and buttons; an onClick that returns false keeps it open. */
function dialog({ title, body, actions }) {
  let m;
  const buttons = actions.map((a) => {
    const b = el(`button.btn.${a.primary ? "primary" : "ghost"}`, { type: "button" }, a.label);
    b.addEventListener("click", async () => {
      if (a.onClick) {
        b.disabled = true;
        const r = await a.onClick();
        b.disabled = false;
        if (r === false) return;
      }
      m.close();
    });
    return b;
  });
  m = modal(el("div.m-body.plug-dialog", { style: { padding: "22px 24px" } }, el("h2", title), body, el("div.actions", buttons)), { small: true });
  return m;
}
const touchesWindow = (p) => (p.adds || []).some((a) => /window|theme|interface|Styles/i.test(a));

export async function pluginsPane(pane, ctx) {
  pane.classList.add("settings-plugins");
  pane.append(el("h2", "Plugins"), el("p.lead", "Plugins add to AFH or change it: new tools and commands for the agent, code that runs at every step, new providers, themes, whole interfaces, and panels and buttons in this window. They run on your computer with your permissions, so install them only from people you trust."));
  const state = { tab: "installed", data: null };
  const body = el("div.plug-body");
  const tabs = el("div.seg.plug-tabs");
  const drawTabs = () => tabs.replaceChildren(...[["installed", "Installed"], ["browse", "Browse"], ["make", "Make one"]].map(([id, label]) =>
    el(`button${state.tab === id ? ".on" : ""}`, { type: "button", on: { click: () => { state.tab = id; drawTabs(); draw(); } } }, label)));
  drawTabs();
  pane.append(tabs, body);

  async function load() {
    state.data = await api.get("/api/plugins");
    return state.data;
  }

  async function draw() {
    body.replaceChildren(el("div.empty-row", el("span.spinner")));
    try {
      if (!state.data) await load();
      if (state.tab === "installed") return drawInstalled();
      if (state.tab === "browse") return await drawBrowse();
      return drawMake();
    } catch (e) {
      body.replaceChildren(el("div.empty-row", `Couldn't load plugins: ${e.message}`));
    }
  }
  ctx.onPluginsChanged = async () => { await load(); if (state.tab === "installed") drawInstalled(); };

  // ---- installed -------------------------------------------------------------------------------

  function drawInstalled() {
    const d = state.data;
    const out = [];
    if (d.safe) out.push(el("div.card.plug-safe", el("div.card-head", el("div", el("h3", ico("shield"), " Safe mode is on"), el("p", "No plugin runs until you turn it off.")),
      el("button.btn.sm", { type: "button", on: { click: () => setSafe(false) } }, "Turn off safe mode"))));
    out.push(addCard());
    if (!d.plugins.length) out.push(el("div.card", el("div.empty-row", "No plugins yet. Paste a link above, browse a plugin list, or make your own.")));
    for (const p of d.plugins) out.push(pluginCard(p));
    out.push(el("div.card", el("div.card-head", el("div", el("h3", "Safe mode"), el("p", "Stops every plugin now and starts none until you turn it off. Use it if a plugin breaks AFH; you can also start AFH with AFH_SAFE_MODE=1.")),
      toggle(!!d.safe, (v) => setSafe(v))), el("div.row", el("div.rl", el("b", "Plugins folder"), el("span", d.dir)))));
    body.replaceChildren(...out);
  }

  async function setSafe(on) {
    try {
      await api.post("/api/plugins/safe", { on });
      reloadSoon(on ? "Safe mode on: every plugin stopped" : "Safe mode off: plugins start again");
    } catch (e) { toast(e.message, "err", 6000); }
  }

  function addCard() {
    const input = el("input.inp", { placeholder: "GitHub link, owner/repo, a .zip link or file, or a plugin folder on this PC", style: { flex: "1 1 320px", minWidth: "0" } });
    const go = el("button.btn.primary.sm", { type: "button" }, ico("plus"), "Add");
    const run = async () => {
      const src = input.value.trim();
      if (!src) return input.focus();
      go.disabled = true;
      go.replaceChildren(el("span.spinner"), "Reading…");
      try { await previewAndInstall(src); input.value = ""; } finally { go.disabled = false; go.replaceChildren(ico("plus"), "Add"); }
    };
    go.addEventListener("click", run);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });
    return el("div.card", el("div.card-head", el("div", el("h3", "Add a plugin"), el("p", "You see what it adds and what it can touch before anything is installed or run."))),
      el("div.inline-form", input, go));
  }

  function pluginCard(p) {
    const [label, tone] = STATUS[p.status] || [p.status, ""];
    const winErr = LOADED.errors.get(p.id) || [];
    const errors = [...(p.errors || []), ...winErr.map((e) => ({ where: `window: ${e.where}`, message: e.message }))];
    const busy = (btn, fn) => async () => { btn.disabled = true; try { await fn(); } catch (e) { toast(e.message, "err", 7000); } finally { btn.disabled = false; } };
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
    const hasSettings = (p.settings || []).length || LOADED.settingsPages.has(p.id);
    const actions = el("div.plug-actions",
      p.status === "changed" ? el("button.btn.sm", { type: "button", on: { click: async () => { try { await api.post(`/api/plugins/${p.id}/approve`); reloadSoon(`${p.name} allowed`); } catch (e) { toast(e.message, "err"); } } } }, ico("check"), "Allow the new files") : null,
      hasSettings ? el("button.btn.ghost.sm", { type: "button", on: { click: () => openSettings(p) } }, ico("sliders"), "Settings") : null,
      reload, remove);
    const reg = p.registered || {};
    const live = [...(reg.tools || []).map((t) => `tool ${t}`), ...(reg.wraps || []).map((t) => `wraps ${t}`), ...(reg.commands || []).map((c) => `/${c}`),
      ...(reg.hooks || []).map((h) => `hook ${h}`), ...(reg.providers || []).map((x) => `provider ${x}`), ...(reg.routes || []).map((r) => `route ${r}`)];
    return el("div.card.plug-card", { dataset: { plugin: p.id } },
      el("div.card-head",
        el("div.plug-title",
          el("h3", p.name, p.version ? el("span.plug-ver", ` ${p.version}`) : null),
          el("p", p.description || ""),
          el("div.plug-meta", el(`span.pill-tag.${tone || "plain"}`, label), p.dev ? el("span.pill-tag", "Developing") : null, p.author ? el("span.plug-by", `by ${p.author}`) : null,
            p.homepage ? el("a.plug-link", { href: p.homepage, target: "_blank", rel: "noopener" }, ico("external"), "Homepage") : null)),
        p.status === "broken" || p.status === "incompatible" ? null : on),
      p.error ? el("div.plug-error", ico("alert"), el("span", p.error)) : null,
      (p.adds || []).length ? el("div.plug-adds", el("span.plug-k", "Adds"), ...(p.adds || []).map((a) => el("span.pill-tag", a))) : null,
      live.length ? el("div.plug-adds", el("span.plug-k", "Running"), ...live.map((a) => el("code.pill-tag", a))) : null,
      (p.permissions || []).length ? el("div.plug-adds", el("span.plug-k", "Can"), ...p.permissions.map((x) => el("span.pill-tag.warn", x.label))) : null,
      errors.length ? el("details.plug-errs", el("summary", `${errors.length} recent error${errors.length === 1 ? "" : "s"}`),
        ...errors.slice(-6).map((e) => el("div.plug-err", el("b", e.where), el("span", e.message), e.trace ? el("pre", e.trace) : null))) : null,
      p.source?.source ? el("div.plug-src", ico("download"), el("span", p.source.source + (p.source.commit ? ` @ ${p.source.commit.slice(0, 10)}` : ""))) : null,
      actions);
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

  // ---- install (preview first) -------------------------------------------------------------------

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
        el("div.plug-pv-head", ok.length > 1 ? box : null, el("b", x.name), el("span.plug-ver", ` ${x.version}`), x.author ? el("span.plug-by", ` by ${x.author}`) : null,
          x.update ? el("span.pill-tag.warn", x.installedVersion ? `replaces ${x.installedVersion}` : "replaces the installed one") : null,
          x.compatible === false ? el("span.pill-tag.bad", "made for another AFH version") : null),
        x.description ? el("p", x.description) : null,
        el("div.plug-adds", el("span.plug-k", "Adds"), ...(x.adds.length ? x.adds : ["nothing"]).map((a) => el("span.pill-tag", a))),
        x.permissions.length ? el("div.plug-adds", el("span.plug-k", "Can"), ...x.permissions.map((y) => el("span.pill-tag.warn", y.label))) : null,
        el("div.plug-src", ico("folder"), el("span", `${x.files} files · ${fmtBytes(x.bytes)}`)));
    };
    const runsCode = ok.some((x) => x.runsCode);
    dialog({
      title: ok.length === 1 ? `Install ${ok[0].name}?` : `Install plugins from ${pv.github || "this source"}?`,
      body: el("div.plug-preview",
        el("div.plug-src", ico("download"), el("span", pv.source + (pv.commit ? ` @ ${pv.commit.slice(0, 10)}` : ""))),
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

  // ---- browse ----------------------------------------------------------------------------------

  async function drawBrowse(refresh = false) {
    const r = await api.get(`/api/plugins/browse${refresh ? "?refresh=1" : ""}`);
    const q = el("input.inp", { placeholder: "Search plugins", style: { flex: "1 1 220px", minWidth: "0" } });
    const listBox = el("div.plug-grid");
    const rows = r.lists.flatMap((l) => l.plugins.map((p) => ({ ...p, list: l.name })));
    const fill = () => {
      const s = q.value.trim().toLowerCase();
      const hits = rows.filter((p) => !s || `${p.name} ${p.description} ${p.author} ${(p.tags || []).join(" ")}`.toLowerCase().includes(s));
      listBox.replaceChildren(...(hits.length ? hits.map((p) => el("div.card.plug-tile",
        el("div.plug-tile-head", el("b", p.name || p.id), p.version ? el("span.plug-ver", ` ${p.version}`) : null),
        el("p", p.description || ""),
        el("div.plug-meta", p.author ? el("span.plug-by", `by ${p.author}`) : null, ...(p.tags || []).slice(0, 4).map((t) => el("span.pill-tag", t))),
        el("div.plug-actions", p.homepage ? el("a.btn.ghost.sm", { href: p.homepage, target: "_blank", rel: "noopener" }, ico("external"), "Page") : null,
          el("button.btn.sm" + (p.installed ? "" : ".primary"), { type: "button", on: { click: () => previewAndInstall(p.source) } }, p.installed ? "Reinstall" : "Install"))))
        : [el("div.empty-row", rows.length ? "No plugin matches." : "The plugin lists are empty for now.")]));
    };
    q.addEventListener("input", fill);
    fill();
    const errs = r.lists.filter((l) => l.error).map((l) => el("div.plug-src", ico("alert"), el("span", `${l.url}: ${l.error}`)));
    const listsInput = el("textarea.inp", { rows: 3, placeholder: "One plugin list (index.json) link per line" }, (state.data.indexes || []).join("\n"));
    body.replaceChildren(
      el("div.inline-form", q, el("button.btn.ghost.sm", { type: "button", on: { click: () => drawBrowse(true) } }, ico("refresh"), "Refresh")),
      ...errs, listBox,
      el("div.card", el("div.card-head", el("div", el("h3", "Plugin lists"), el("p", "Anyone can publish a list: an index.json with {\"plugins\": [{id, name, description, author, source, version, tags}]}, where source is a GitHub link or github:owner/repo#commit."))),
        listsInput, el("div.plug-actions", el("button.btn.sm", { type: "button", on: { click: async () => {
          try { await api.put("/api/plugins/indexes", { indexes: listsInput.value.split(/\s+/).filter(Boolean) }); await load(); drawBrowse(true); toast("Saved", "ok", 1200); } catch (e) { toast(e.message, "err"); }
        } } }, "Save lists"))));
  }

  // ---- make one --------------------------------------------------------------------------------

  function drawMake() {
    const idIn = el("input.inp", { placeholder: "my-plugin" });
    const nameIn = el("input.inp", { placeholder: "My plugin" });
    const descIn = el("input.inp", { placeholder: "What it does" });
    const make = el("button.btn.primary.sm", { type: "button" }, ico("plus"), "Make the files");
    make.addEventListener("click", async () => {
      try {
        const r = await api.post("/api/plugins/new", { id: idIn.value.trim(), name: nameIn.value.trim(), description: descIn.value.trim() });
        toast(`Made ${r.name} in ${r.dir}. Turn it on under Installed.`, "ok", 7000);
        state.tab = "installed"; drawTabs(); await load(); drawInstalled();
      } catch (e) { toast(e.message, "err", 6000); }
    });
    const idea = el("textarea.inp", { rows: 3, placeholder: "A Pomodoro timer next to the message box that tells the agent to take a break…" });
    const ask = el("button.btn.primary.sm", { type: "button" }, ico("sparkle"), "Ask the agent to make it");
    ask.addEventListener("click", () => {
      const text = idea.value.trim();
      if (!text) return idea.focus();
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); // closes Settings
      ctx.setInput?.(`/make-plugin ${text}`);
    });
    const linkIn = el("input.inp", { placeholder: "A folder with an afh-plugin.json", style: { flex: "1 1 320px", minWidth: "0" } });
    const link = el("button.btn.sm", { type: "button" }, ico("folder"), "Link");
    link.addEventListener("click", async () => {
      try { const r = await api.post("/api/plugins/link", { folder: linkIn.value.trim() }); toast(`Linked ${r.name}. Turn it on under Installed.`, "ok", 5000); state.tab = "installed"; drawTabs(); await load(); drawInstalled(); }
      catch (e) { toast(e.message, "err", 6000); }
    });
    body.replaceChildren(
      el("div.card", el("div.card-head", el("div", el("h3", "Describe it, the agent builds it"), el("p", "The agent writes the plugin, turns it on, loads it and fixes what fails. You can turn it off or remove it here."))),
        idea, el("div.plug-actions", ask)),
      el("div.card", el("div.card-head", el("div", el("h3", "Start from the starting files"), el("p", "A plugin with a Python part (a tool and a command) and a window part (a Workbench tab), linked so your edits apply when you press Reload."))),
        el("div.plug-form", el("div.field", el("label", "Id"), idIn), el("div.field", el("label", "Name"), nameIn), el("div.field", el("label", "Description"), descIn)),
        el("div.plug-actions", make)),
      el("div.card", el("div.card-head", el("div", el("h3", "Work on a plugin in your own folder"), el("p", "AFH uses it from there (no copy), and runs your changes when you press Reload."))),
        el("div.inline-form", linkIn, link)),
      el("div.card", el("div.card-head", el("div", el("h3", "The plugin guide"), el("p", "Everything a plugin can do, with examples: the manifest, the Python API (tools, commands, hooks, providers, routes) and the window API (panels, buttons, themes, interfaces)."))),
        el("div.plug-actions", el("a.btn.sm", { href: "https://github.com/Lucifer-xD/agent-flow-harness/blob/main/afh/engine/data/plugins.md", target: "_blank", rel: "noopener" }, ico("book"), "Open the guide"))));
  }

  draw();
}
