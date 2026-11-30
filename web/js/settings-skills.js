// Settings → Skills: browse skills.sh, install with one click, manage what's installed.

import { api, native } from "./api.js";
import { basename, confirmDialog, el, ico, icon, markdown, popover, toast, toggle } from "./ui.js";

const fmtInstalls = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(n || 0));

export async function skillsPane(pane, ctx) {
  const project = ctx.project();
  pane.append(el("h2", "Skills"), el("p.lead", "Skills are instruction packs you run yourself: type /name and what to do (for example /pdf fill this form), and only that skill goes to the model. Install them from skills.sh below, or from any GitHub link, SKILL.md, .zip or folder."));

  // ---- how skills reach the model
  const picks = !!(ctx.S.settings.skills || {}).modelPicks;
  pane.append(el("div.card", el("div.card-head", el("div", el("h3", "Using skills"), el("p", "Run one with /name in the composer (the / menu lists them), or mention it as @name inside a message."))),
    el("div.row", el("div.rl", el("b", "Let the model pick skills on its own"),
      el("span", "Off: an installed skill reaches the model only when you run it, so a hundred installed skills cost nothing. On: every skill's name and description go with each message, and the model loads one by itself when a task matches.")),
    toggle(picks, (v) => ctx.saveSettings({ skills: { modelPicks: v } }).then(() => toast(v ? "The model can pick skills by itself" : "Skills run only when you call them", "ok", 1800)).catch((e) => toast(e.message, "err"))))));

  // ---- add from anywhere
  const source = el("input.inp", { placeholder: "GitHub link, owner/repo, link to a SKILL.md or .zip, or a folder on this PC", style: { flex: "1 1 320px", minWidth: "0" } });
  const scopeSel = el("select.inp", { style: { width: "auto" } }, el("option", { value: "global" }, "All projects"), project ? el("option", { value: "project" }, `${basename(project)} only`) : null);
  const addBtn = el("button.btn.primary.sm", { type: "button" }, ico("plus"), "Install");
  const addFrom = async (src) => {
    src = (src || source.value).trim();
    if (!src) { source.focus(); return; }
    addBtn.disabled = true;
    toast("Installing…", "info", 1500);
    try {
      const r = await api.post("/api/skills/install-from", { source: src, scope: scopeSel.value, directory: project });
      const names = (r.installed || []).map((s) => "/" + (s.id || s.name).toLowerCase().replace(/\//g, ":"));
      const skipped = (r.skipped || []).map((s) => `${s.folder}: ${s.reason}`);
      if (names.length) toast(`Installed ${names.join(", ")}${skipped.length ? ` · skipped ${skipped.length}` : ""}`, "ok", 5000);
      else toast(skipped.length ? `Nothing installed: ${skipped.join("; ")}` : "Nothing installed", "err", 7000);
      source.value = "";
      await drawInstalled();
    } catch (e) {
      toast(e.message, "err", 7000);
    } finally {
      addBtn.disabled = false;
    }
  };
  addBtn.addEventListener("click", () => addFrom());
  source.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addFrom(); } });
  const pickers = native.available() ? [
    el("button.btn.sm", { type: "button", on: { click: async () => { const f = await native.pickFolder(); if (f) addFrom(f); } } }, ico("folder"), "Folder…"),
    el("button.btn.sm", { type: "button", on: { click: async () => { const f = ((await native.pickFiles()) || [])[0]; if (f) addFrom(f); } } }, ico("file"), "SKILL.md or .zip…"),
  ] : [];
  pane.append(el("div.card", el("div.card-head", el("div", el("h3", "Add a skill"), el("p", "From anywhere, not only the store. A repository with several skills installs all of them; a /tree/<branch>/<folder> link takes one."))),
    el("div.card-body", el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" } }, source, scopeSel, addBtn, ...pickers))));

  // ---- installed
  const installedBox = el("div");
  const drawInstalled = async () => {
    installedBox.replaceChildren(el("div.empty-row", el("span.spinner")));
    let list = [];
    try { list = await api.get(api.q("/api/skills/installed", { directory: project })); } catch (e) { installedBox.replaceChildren(el("div.empty-row", e.message)); return; }
    installedBox.replaceChildren();
    if (!list.length) installedBox.append(el("div.empty-row", "Nothing installed yet."));
    for (const s of list) {
      installedBox.append(el("div.list-item", ico("book"),
        el("div.li-main", el("div.li-title", s.name || s.slug, el("code.pill-tag", { title: "Type this in the composer to run the skill" }, "/" + String(s.slug || "").toLowerCase()), el("span.pill-tag", s.scope), s.managed ? null : el("span.pill-tag", "manual"), s.updateAvailable ? el("span.pill-tag.accent", "update") : null),
          el("div.li-sub", { style: { fontFamily: "var(--font)", whiteSpace: "normal" } }, s.description || s.source || s.path || "")),
        s.scope !== "external" ? el("button.btn.ghost.sm.danger", { title: "Remove", on: { click: async () => {
          if (!(await confirmDialog({ title: `Remove ${s.name || s.slug}?`, body: "The skill's folder is deleted. You can reinstall it from the store.", confirm: "Remove", danger: true }))) return;
          try { await api.del("/api/skills", { slug: s.slug, scope: s.scope, directory: project }); toast("Removed", "ok"); drawInstalled(); drawResults(); } catch (e) { toast(e.message, "err"); }
        } } }, ico("trash")) : null));
    }
    installedSlugs = new Set(list.map((s) => s.slug));
  };
  let installedSlugs = new Set();
  pane.append(el("div.card", el("div.card-head", el("div", el("h3", "Installed"), el("p", "Global skills live in ~/.afh/skills; project skills in .afh/skills (Claude/Agents/OpenCode skill folders are read too)")),
    el("button.btn.sm", { on: { click: async () => { try { const u = await api.post("/api/skills/check-updates", { directory: project }); toast(u.length ? `${u.length} update${u.length > 1 ? "s" : ""} available` : "Everything is up to date", "ok"); drawInstalled(); } catch (e) { toast(e.message, "err"); } } } }, ico("refresh"), "Check updates")), installedBox));

  // ---- store
  let view = "trending";
  let query = "";
  const search = el("input.inp", { placeholder: "Search thousands of skills — e.g. react, playwright, pdf, security review…", on: { input: () => { query = search.value.trim(); clearTimeout(search._t); search._t = setTimeout(drawResults, 350); } } });
  const tabs = el("div.seg");
  for (const [v, label] of [["trending", "Trending"], ["hot", "Hot"], ["all-time", "Most installed"], ["curated", "Official"]]) {
    tabs.append(el(`button${v === view ? ".on" : ""}`, { type: "button", on: { click: (e) => { view = v; tabs.querySelectorAll("button").forEach((b) => b.classList.remove("on")); e.currentTarget.classList.add("on"); drawResults(); } } }, label));
  }
  const results = el("div.skill-grid");
  const detailBox = el("div");
  const drawResults = async () => {
    results.replaceChildren(el("div.empty-row", el("span.spinner")));
    try {
      let items = [];
      if (query.length >= 2) items = (await api.get(api.q("/api/skills/search", { q: query, limit: 40 }))).data || [];
      else if (view === "curated") items = ((await api.get("/api/skills/curated")).data || []).flatMap((o) => (o.skills || []).map((s) => ({ ...s, source: s.source || `${o.owner}/${o.featuredRepo || ""}`, official: true })));
      else items = (await api.get(api.q("/api/skills/browse", { view, page: 0 }))).data || [];
      results.replaceChildren();
      if (!items.length) results.append(el("div.empty-row", "No skills found."));
      for (const s of items.slice(0, 60)) results.append(skillCard(s));
    } catch (e) {
      results.replaceChildren(el("div.empty-row", `Couldn't reach skills.sh: ${e.message}`));
    }
  };
  const skillCard = (s) => {
    const slug = s.slug || s.skillId || s.id?.split("/").pop();
    const installed = installedSlugs.has(slug);
    const card = el("div.skill",
      el("div.skill-head", el("div.skill-name", s.name || slug, s.official || s.isOfficial ? el("span.pill-tag.accent", "official") : null), el("span.skill-installs", ico("arrow-down"), fmtInstalls(s.installs))),
      el("div.skill-src", s.source || ""),
      el("div.skill-actions",
        el("button.btn.ghost.sm", { on: { click: () => showDetail(s, slug) } }, "Details"),
        installed ? el("span.pill-tag", ico("check"), " installed") : el("button.btn.primary.sm", { on: { click: (e) => installMenu(e.currentTarget, s, slug) } }, ico("plus"), "Install")));
    return card;
  };
  const installMenu = (anchor, s, slug) => popover(anchor, [
    { title: "Install for all projects", sub: "~/.afh/skills", icon: "globe", onSelect: () => install(s, slug, "global") },
    project ? { title: `Install for ${basename(project)} only`, sub: ".afh/skills in this project", icon: "folder", onSelect: () => install(s, slug, "project") } : null,
  ].filter(Boolean), { width: 300 });
  const install = async (s, slug, scope) => {
    toast(`Installing ${s.name || slug}…`, "info", 1500);
    try {
      await api.post("/api/skills/install", { source: s.source, slug, scope, directory: project });
      toast(`${s.name || slug} installed: run it with /${String(slug).toLowerCase()}`, "ok", 4000);
      await drawInstalled();
      drawResults();
    } catch (e) {
      toast(e.message, "err", 6000);
    }
  };
  const showDetail = async (s, slug) => {
    detailBox.replaceChildren(el("div.inline-form", el("div.empty-row", el("span.spinner"))));
    try {
      const { detail, audit } = await api.get(api.q("/api/skills/detail", { source: s.source, slug }));
      const skillMd = (detail.files || []).find((f) => /(^|\/)SKILL\.md$/i.test(f.path));
      const worst = (audit?.audits || []).map((a) => a.status).includes("fail") ? "fail" : (audit?.audits || []).map((a) => a.status).includes("warn") ? "warn" : audit?.audits?.length ? "pass" : null;
      detailBox.replaceChildren(el("div.inline-form",
        el("div", { style: { display: "flex", alignItems: "center", gap: "10px", marginBottom: "8px" } },
          el("b", s.name || slug), el("span.pill-tag", s.source), el("span.pill-tag", `${fmtInstalls(detail.installs ?? s.installs)} installs`),
          worst ? el(`span.pill-tag${worst === "pass" ? ".accent" : ""}`, { title: (audit.audits || []).map((a) => `${a.provider}: ${a.summary || a.status}`).join("\n") }, ico(worst === "pass" ? "shield-check" : "alert"), ` security audit: ${worst}`) : el("span.pill-tag", "no audit yet"),
          el("span", { style: { flex: 1 } }),
          installedSlugs.has(slug) ? el("span.pill-tag", "installed") : el("button.btn.primary.sm", { on: { click: (e) => installMenu(e.currentTarget, s, slug) } }, ico("plus"), "Install"),
          el("button.icon-btn", { html: icon("x"), on: { click: () => detailBox.replaceChildren() } })),
        el("div.tool-section-label", `${(detail.files || []).length} files: ${(detail.files || []).map((f) => f.path).slice(0, 8).join(", ")}${(detail.files || []).length > 8 ? "…" : ""}`),
        el("div.skill-md.md", { html: markdown(skillMd?.contents || "_No SKILL.md in this skill._") })));
      detailBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (e) {
      detailBox.replaceChildren(el("div.inline-form", el("div.empty-row", e.message)));
    }
  };
  pane.append(el("div.card", el("div.card-head", el("div", el("h3", "Skill store"), el("p", "Powered by skills.sh")), tabs), el("div.card-body", search, results), detailBox));
  await drawInstalled();
  drawResults();
}
