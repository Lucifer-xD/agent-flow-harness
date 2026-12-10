// Settings window: a grouped sidebar with search, and one page per tab. Big tabs live in their own
// modules (models, skills, delegation, remote). Every page is built from the same few pieces (header,
// card, row, field, seg), restyled together in settings.css.

import { api, native } from "./api.js";
import { INTERFACES, INTERFACE_LOOKS, MESSAGE_ANIMS, PRESETS, SIGNATURE, THEME_TRANSITIONS, applyAppearance, defaultLook, interfacePatch, luminance, resolveTheme, themeTransition, themesFor } from "./appearance.js";
import { delegationPane } from "./delegate.js";
import { arabicFor } from "./i18n.js";
import { logoNode } from "./logo.js";
import { modelsPane } from "./settings-models.js";
import { agentPane, commandsPane, hooksPane, usagePane } from "./settings-power.js";
import { vaultPane } from "./settings-vault.js";
import { bugPane, developerPane, githubPane, schedulesPane } from "./settings-dev.js";
import { remotePane } from "./settings-remote.js";
import { updatesCard } from "./updates.js";
import { skillsPane } from "./settings-skills.js";
import { pluginsPane } from "./settings-plugins.js";
import { connectorsPane } from "./settings-connectors.js";
import { basename, confirmDialog, copyText, el, ico, icon, modal, slidePills, toast, toggle } from "./ui.js";

const GROUPS = [
  ["Basics", [["general", "General", "sliders"], ["appearance", "Appearance", "sparkle"], ["personalization", "Personalization", "user"], ["vault", "Vault", "lock"]]],
  ["Models", [["models", "Models & accounts", "cpu"], ["usage", "Usage & cost", "coin"]]],
  ["Extend", [["plugins", "Plugins", "puzzle"], ["connectors", "Connectors", "plug"]]],
  ["How the agent works", [["agent", "Agent", "checklist"], ["delegation", "Delegation", "branch"], ["prompts", "Prompts & agents", "scroll"], ["skills", "Skills", "book"],
    ["mcp", "MCP servers", "plug"], ["commands", "Commands", "slash"], ["hooks", "Hooks", "hook"], ["schedules", "Schedules", "clock"]]],
  ["Connect", [["github", "GitHub", "github"], ["remote", "Remote control", "globe"], ["developer", "Developer", "code"]]],
  ["Help", [["bug", "Report a bug", "bug"], ["about", "About", "info"]]],
];
/** Every tab, in order: [id, label, icon, group]. The command palette lists these too. */
export const SETTINGS_TABS = GROUPS.flatMap(([group, tabs]) => tabs.map(([id, label, ic]) => [id, label, ic, group]));

// What the search box finds: the cards and rows of each page, with words people type for them.
// "Title" or ["Title", "other words"]. Choosing one opens the page and points at it.
const FIND = {
  general: ["New threads", ["Default mode", "build plan agent"], ["Default approval mode", "ask first full access read only permissions"], "Reopen the last thread on start", ["Pick up after a restart", "resume crash"],
    ["Interface language", "arabic english translate"], ["Layout direction", "rtl ltr right to left"], ["Show thinking", "reasoning"], ["Show model, tokens and time under replies", "meta"],
    ["Send with", "enter ctrl"], ["Ask before deleting a thread", "confirm"], ["Live file view", "edits"], ["Sounds", "tone"], ["Desktop notifications", "notify"], ["Keyboard", "shortcuts keys hotkeys"]],
  appearance: [["Interface", "studio focus compact canvas layout"], ["Theme", "dark light mode colors"], ["Accent", "color"], ["Font", "typeface inter serif mono"], ["Text size", "font size zoom"],
    ["Corner roundness", "radius"], ["Density", "compact comfortable"], ["Your messages", "bubbles flat"], ["Glass effect", "blur translucent"], ["Animations", "motion"], "Animation speed",
    "Theme switch effect", "New messages", "Logo flows while a model works", ["Custom CSS", "style"]],
  plugins: [["Store", "plugin store marketplace browse install extension addon community themes interfaces"], ["Installed", "add a plugin github zip folder update"],
    ["Make & publish", "create build develop new plugin publish share upload store"], ["Safe mode", "disable all plugins broken crash"]],
  connectors: [["Connectors", "gmail google drive calendar docs sheets notion linear jira slack github figma stripe vercel supabase sentry canva official mcp apps integrations"],
    ["Add your own", "custom connector remote mcp url"]],
  personalization: ["Use personalization", ["About you", "name role"], ["How it responds", "tone length concise detailed custom instructions"]],
  models: [["Default model", "model"], ["Your providers", "accounts keys sign-ins models visibility"], ["Connect a provider", "api key sign in add provider openai anthropic gemini chatgpt copilot grok openrouter ollama local custom endpoint"],
    ["Several accounts", "rotation switch limit threshold 90% order used up wait"]],
  usage: [["Last 30 days", "tokens cost spending"], "By model", ["Spending limits", "budget per thread per day"]],
  agent: [["Work loop", "steps"], "Steps per run", ["Compact the conversation at", "context"], ["Check the to-do list before finishing", "todo"], ["Computer control", "computer use mouse keyboard screen"],
    ["Your Chrome", "browser edge brave real chrome"], ["Browser", "playwright headless"], ["Voice", "speech mic transcribe"], ["Goals", "autopilot"], ["Error checks after edits", "typescript ruff lint"]],
  delegation: [["Subagents", "explorer researcher coder tester reviewer writer helper"], ["Delegates", "leader models"], "Leader instructions"],
  prompts: [["Harness system prompt", "system prompt"], ["Per-mode replacement", "agent prompt"], ["Global instructions", "agents.md"], ["Project instructions", "agents.md"]],
  skills: [["Installed", "skills"], ["Skill store", "install skills"]],
  mcp: [["Servers", "mcp tools"], ["Popular servers", "playwright context7 github filesystem chrome devtools"]],
  commands: [["Your commands", "slash"], "From files", "Built in"],
  hooks: [["Your hooks", "before after tool"], "Templates"],
  vault: [["Your secrets", "password account login key token api secret credentials 2fa two-step otp"], ["Keep what I type out of the model's sight", "password in chat message hide secret"]],
  schedules: [["Jobs", "cron schedule recurring"]],
  github: [["Agent", "github app /afh issues pull requests"], "Watch for /afh", "Who can start work", "Repositories", "Recent work"],
  remote: [["Remote control", "phone lan network"], ["Password", "remote"], "Reachable from outside your network", ["Connect a device", "qr phone"], ["AFH account", "phone app sign in"]],
  developer: [["API keys", "developer api"], "Where the API is", "Fixed port", ["Command line", "afh cli terminal"], "Quick start"],
  bug: [["Error reports", "send error reports crash telemetry privacy"], "Send error reports", ["What went wrong", "bug report issue"], "Include the backend log"],
  about: [["Version", "about"], ["Updates", "update download automatically"], ["Reload engine", "restart"], "Where things live", "Open source"],
};
const ACCENTS = ["#ff6a2a", "#ff3d71", "#f59f00", "#2fbf71", "#22b8cf", "#4f8cff", "#7c6cff", "#e64980", "#ffffff"];
const RESTART_NOTE = "Saving reconnects MCP servers; running threads keep going.";

let instance = null;

export function openSettings(tab = "general", ctx, opts = {}) {
  if (instance) return instance.show(tab, opts);
  const buttons = {};
  const ind = el("span.m-ind", { "aria-hidden": "true" });
  const list = el("div.m-list", ind);
  for (const [group, tabs] of GROUPS) {
    list.append(el("div.m-group", group));
    for (const [id, label, ic] of tabs) {
      buttons[id] = el("button.m-tab", { type: "button", dataset: { tab: id }, on: { click: () => show(id) } }, ico(ic), el("span", label));
      list.append(buttons[id]);
    }
  }
  const results = el("div.m-results", { hidden: true, role: "listbox" });
  const q = el("input.m-search-inp", { type: "text", placeholder: "Search settings", "aria-label": "Search settings", spellcheck: false, autocomplete: "off" });
  const clear = el("button.m-search-x", { type: "button", title: "Clear", hidden: true, html: icon("x"), on: { click: () => { q.value = ""; runSearch(); q.focus(); } } });
  const search = el("label.m-search", ico("search"), q, clear, el("kbd", "Ctrl F"));
  const nav = el("nav.m-nav", el("div.m-brand", el("h3", "Settings")), search, list, results,
    el("div.m-foot", ico("check"), el("span", "Changes save on their own unless a page shows a Save button.")));
  const titleEl = el("b.m-top-title");
  const crumb = el("span.m-top-crumb");
  const top = el("div.m-top", el("div.m-top-text", crumb, el("span.m-top-sep", "/"), titleEl), el("button.icon-btn.m-close", { title: "Close (Esc)", html: icon("x"), on: { click: () => m.close() } }));
  const scroller = el("div.m-scroll");
  const body = el("div.m-body", top, scroller);
  let current = null;
  let seq = 0;
  const moveInd = () => {
    const b = buttons[current];
    if (!b || !b.offsetParent || list.hidden) { ind.classList.remove("show"); return; }
    const first = !ind.classList.contains("show");
    if (first) ind.style.transition = "none";
    ind.style.transform = `translate(${b.offsetLeft}px, ${b.offsetTop}px)`;
    ind.style.height = `${b.offsetHeight}px`;
    ind.style.width = `${b.offsetWidth}px`;
    ind.classList.add("show");
    if (first) requestAnimationFrame(() => requestAnimationFrame(() => (ind.style.transition = "")));
    // where the tabs scroll sideways (a narrow window), keep the open one in view
    if (list.scrollWidth > list.clientWidth + 4) list.scrollTo({ left: b.offsetLeft - list.clientWidth / 2 + b.offsetWidth / 2, behavior: "smooth" });
  };
  const show = async (id, o = {}) => {
    if (!PANES[id]) id = "general";
    const token = ++seq;
    const same = id === current;
    current = id;
    Object.entries(buttons).forEach(([k, b]) => { b.classList.toggle("on", k === id); b.setAttribute("aria-current", k === id ? "page" : "false"); });
    requestAnimationFrame(moveInd);
    const t = SETTINGS_TABS.find((x) => x[0] === id);
    crumb.textContent = t[3];
    titleEl.textContent = t[1];
    const keep = same ? scroller.scrollTop : 0;
    const pane = el(`div.m-pane${same ? ".quiet" : ""}`, { dataset: { tab: id } });
    if (same) {
      // a redraw of the open page: build it off screen and swap, so nothing jumps or flashes
      try { await PANES[id](pane, ctx, o); } catch (e) { pane.append(el("div.error-card", ico("alert"), el("div", e.message))); }
      if (token !== seq) return;
      scroller.replaceChildren(pane);
      scroller.scrollTop = keep;
    } else {
      top.classList.remove("titled", "lifted");
      scroller.replaceChildren(pane);
      scroller.scrollTop = 0;
      try { await PANES[id](pane, ctx, o); } catch (e) { pane.append(el("div.error-card", ico("alert"), el("div", e.message))); }
      if (token !== seq) return;
    }
    addToc(pane, scroller, same);
    slidePills(pane);
    if (o.find) pointAt(pane, o.find);
  };
  // the page title moves into the top bar once the page's own title scrolls away
  scroller.addEventListener("scroll", () => {
    const h = scroller.querySelector(".m-pane > h2");
    top.classList.toggle("titled", !!h && scroller.scrollTop > h.offsetTop + h.offsetHeight - 6);
    top.classList.toggle("lifted", scroller.scrollTop > 4);
  }, { passive: true });

  // ---- search
  const index = SETTINGS_TABS.flatMap(([id, label, ic, group]) => [
    { id, title: label, where: group, ic, words: `${label} ${group}`, page: true },
    ...(FIND[id] || []).map((x) => { const [title, more] = Array.isArray(x) ? x : [x, ""]; return { id, title, where: label, ic, words: `${title} ${more} ${label}` }; }),
  ]);
  const haystack = (h) => `${h.words} ${arabicFor(h.title) || ""} ${arabicFor(h.where) || ""}`.toLowerCase();
  let hits = [];
  let kb = 0;
  const pick = (h) => { q.value = ""; runSearch(); show(h.id, h.page ? {} : { find: h.title }); };
  const runSearch = () => {
    const needle = q.value.trim().toLowerCase();
    clear.hidden = !needle;
    nav.classList.toggle("searching", !!needle);
    results.hidden = !needle;
    list.hidden = !!needle;
    if (!needle) { requestAnimationFrame(moveInd); return; }
    const words = needle.split(/\s+/);
    const starts = (h) => (h.title.toLowerCase().startsWith(words[0]) ? 2 : 0) + (h.page ? 1 : 0);
    hits = index.filter((h) => words.every((w) => haystack(h).includes(w))).sort((a, b) => starts(b) - starts(a)).slice(0, 14);
    kb = 0;
    results.replaceChildren(...(hits.length ? hits.map((h, i) => el(`button.m-hit${i === 0 ? ".kb" : ""}`, { type: "button", style: { "--i": String(Math.min(i, 8)) }, on: { click: () => pick(h) } },
      ico(h.ic), el("span.m-hit-text", el("b", h.title), el("span", h.page ? h.where : h.where)), el("span.m-hit-go", { html: icon("chev") })))
      : [el("div.m-nohit", "Nothing matches. Try other words, like “dark”, “key” or “phone”.")]));
  };
  q.addEventListener("input", runSearch);
  q.addEventListener("keydown", (e) => {
    const btns = [...results.querySelectorAll(".m-hit")];
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      kb = Math.max(0, Math.min(btns.length - 1, kb + (e.key === "ArrowDown" ? 1 : -1)));
      btns.forEach((b, i) => b.classList.toggle("kb", i === kb));
      btns[kb]?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") { e.preventDefault(); if (hits[kb]) pick(hits[kb]); }
    else if (e.key === "Escape" && q.value) { e.preventDefault(); e.stopImmediatePropagation(); q.value = ""; runSearch(); }
  });
  const onKey = (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f" && !document.querySelector(".modal.small")) { e.preventDefault(); q.focus(); q.select(); } };
  document.addEventListener("keydown", onKey, true);
  const onResize = () => moveInd();
  addEventListener("resize", onResize);

  const m = modal([nav, body], { onClose: () => {
    instance = null; ctx.onReady = null; ctx.onCatalogEvent = null; ctx.redraw = null;
    document.removeEventListener("keydown", onKey, true); removeEventListener("resize", onResize);
  } });
  m.box.classList.add("settings");
  ctx.onReady = () => current && ["mcp"].includes(current) && show(current);
  let timer = 0;
  ctx.onCatalogEvent = (type) => {
    if (current === "mcp") { clearTimeout(timer); timer = setTimeout(() => show(current), 900); }
    if (current === "plugins" && String(type || "").startsWith("plugin.")) { clearTimeout(timer); timer = setTimeout(() => ctx.onPluginsChanged?.(), 300); }
    if (current === "connectors" && (String(type || "").startsWith("connectors.") || String(type || "").startsWith("mcp."))) { clearTimeout(timer); timer = setTimeout(() => ctx.onConnectorsChanged?.(), 250); }
  };
  ctx.redraw = (id, o) => show(id, o);
  instance = { show };
  show(tab, opts);
}

/** Long pages get a row of their sections under the title; it stays at the top and follows the scroll. */
function addToc(pane, scroller, quiet) {
  const cards = [...pane.querySelectorAll(":scope > .card")].filter((c) => c.querySelector(":scope > .card-head h3"));
  if (cards.length < 4) return;
  const top = (c) => c.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop;
  let lock = 0;
  const btns = cards.map((c) => el("button", { type: "button", on: { click: () => {
    lock = Date.now() + 700;
    mark(btns[cards.indexOf(c)]);
    scroller.scrollTo({ top: Math.max(0, top(c) - 64), behavior: "smooth" });
  } } }, c.querySelector(":scope > .card-head h3").textContent));
  const toc = el(`div.seg.m-toc${quiet ? ".quiet" : ""}`, { role: "navigation", "aria-label": "On this page" }, btns);
  const mark = (b) => {
    if (!b || b.classList.contains("on")) return;
    btns.forEach((x) => x.classList.toggle("on", x === b));
    if (toc.scrollWidth > toc.clientWidth) toc.scrollTo({ left: b.offsetLeft - toc.clientWidth / 2 + b.offsetWidth / 2, behavior: "smooth" });
  };
  const anchor = pane.querySelector(":scope > .lead") || pane.querySelector(":scope > h2");
  if (anchor) anchor.after(toc); else pane.prepend(toc);
  const spy = () => {
    if (!toc.isConnected) { scroller.removeEventListener("scroll", spy); return; }
    toc.classList.toggle("stuck", toc.getBoundingClientRect().top <= scroller.getBoundingClientRect().top + 1);
    if (Date.now() < lock) return;
    const y = scroller.scrollTop + 90;
    let cur = 0;
    cards.forEach((c, i) => { if (top(c) <= y) cur = i; });
    if (scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 4) cur = cards.length - 1;
    mark(btns[cur]);
  };
  btns[0].classList.add("on");
  scroller.addEventListener("scroll", spy, { passive: true });
  requestAnimationFrame(spy);
}

/** Scroll to the card or row titled `title` and make it glow for a moment. */
function pointAt(pane, title) {
  const want = title.toLowerCase();
  const said = (arabicFor(title) || "").toLowerCase();
  const cands = [...pane.querySelectorAll(".card-head h3, .row .rl b, .field > label, h3, b")];
  const text = (n) => n.textContent.trim().toLowerCase();
  const hit = cands.find((n) => text(n) === want || (said && text(n) === said)) || cands.find((n) => text(n).startsWith(want));
  const target = hit?.closest(".row, .field, .card") || hit;
  if (!target) return;
  setTimeout(() => {
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.classList.remove("m-flash");
    void target.offsetWidth;
    target.classList.add("m-flash");
    setTimeout(() => target.classList.remove("m-flash"), 2400);
  }, 60);
}

const header = (title, lead) => [el("h2", title), lead ? el("p.lead", lead) : null];
const card = (title, sub, action, ...children) => el("div.card", el("div.card-head", el("div", el("h3", title), sub ? el("p", sub) : null), action || null), ...children);
/** The colors to draw an interface's picture in: the look it will open in. */
function thumbColors(id, ui) {
  const saved = (ui.interface || "studio") === id ? ui : ui.looks?.[id] || defaultLook(id);
  const t = resolveTheme({ ...saved, interface: id });
  const text = t.text, mix = (a, b, k) => `color-mix(in srgb, ${a} ${k}%, ${b})`;
  const side = t.side || mix(t.bg, text, 97), panel = t.panel || mix(t.bg, text, 95), panel2 = t.panel2 || mix(t.bg, text, 92);
  return { "--bg": t.bg, "--bg-side": side, "--panel": panel, "--panel-2": panel2, "--card": panel, "--text": text, "--text-3": t.text3 || mix(text, t.bg, 55),
    "--line": mix(text, "transparent", 9), "--line-2": mix(text, "transparent", 14), "--line-3": mix(text, "transparent", 22),
    "--accent": t.accent, "--accent-2": `color-mix(in srgb, ${t.accent} 70%, #ff3d71)`, "--accent-ink": luminance(t.accent) > 0.5 ? "#111" : "#fff" };
}
/** A small drawing of each interface for the Appearance picker, in the colors it opens with. */
function interfaceThumb(id, ui) {
  const i = (cls) => el(`i.${cls}`);
  const style = thumbColors(id, ui);
  if (id === "pebble") return el("span.ui-thumb.pebble", { "aria-hidden": "true", style },
    el("span.t-side", i("t-line"), i("t-line.s"), i("t-line"), i("t-line.s")),
    el("span.t-main", el("span.t-col", i("t-you"), i("t-say"), el("span.t-pebs", i("t-peb"), i("t-peb.s"), i("t-peb")), i("t-say.s")), i("t-box")));
  if (id === "one") return el("span.ui-thumb.one", { "aria-hidden": "true", style },
    el("span.t-side", i("t-key"), i("t-line"), i("t-line.s"), i("t-line"), i("t-line.s")),
    el("span.t-body", el("span.t-sheet", i("t-you"), i("t-say"), i("t-run"), i("t-ask"), i("t-say.s"), i("t-box"))));
  if (id === "onyx") return el("span.ui-thumb.canvas", { "aria-hidden": "true", style },
    el("span.t-side", i("t-line"), i("t-line.s"), i("t-line"), i("t-line.s")),
    el("span.t-body", el("span.t-sheet", i("t-you"), i("t-say"), i("t-tool"), i("t-tool"), i("t-say.s"), i("t-box"))));
  return el("span.ui-thumb.studio", { "aria-hidden": "true", style },
    el("span.t-side", i("t-line"), i("t-line.s"), i("t-line"), i("t-line.s")),
    el("span.t-main", el("span.t-col", i("t-you"), i("t-say"), i("t-tool"), i("t-tool"), i("t-say.s")), el("span.t-box")));
}
const row = (title, sub, control) => el("div.row", el("div.rl", el("b", title), sub ? el("span", sub) : null), control);
const field = (label, input, help) => el("div.field", el("label", label), input, help ? el("div.help", help) : null);

function seg(options, value, onChange) {
  const box = el("div.seg");
  for (const [v, label] of options) box.append(el(`button${v === value ? ".on" : ""}`, { type: "button", on: { click: (e) => { box.querySelectorAll("button").forEach((b) => b.classList.remove("on")); e.currentTarget.classList.add("on"); onChange(v); } } }, label));
  return box;
}

function slider(min, max, step, value, fmt, onInput, onChange) {
  const input = el("input", { type: "range", min, max, step, value, style: { width: "170px", accentColor: "var(--accent)" } });
  const label = el("span.h-muted", { style: { fontStyle: "normal", width: "48px", textAlign: "right" } }, fmt(value));
  input.addEventListener("input", () => { label.textContent = fmt(Number(input.value)); onInput?.(Number(input.value)); });
  input.addEventListener("change", () => onChange(Number(input.value)));
  return el("div", { style: { display: "flex", alignItems: "center", gap: "10px" } }, input, label);
}

async function guard(fn, okMsg) {
  try {
    const out = await fn();
    if (out?.restarting) toast("Saved — reconnecting…", "ok");
    else if (okMsg) toast(okMsg, "ok");
    return out ?? true;
  } catch (e) {
    toast(e.message, "err", 6000);
    return null;
  }
}

const PANES = {
  delegation: (pane, ctx) => delegationPane(pane, ctx),
  models: (pane, ctx, opts) => modelsPane(pane, ctx, opts),
  skills: (pane, ctx) => skillsPane(pane, ctx),
  plugins: (pane, ctx, opts) => pluginsPane(pane, ctx, opts),
  connectors: (pane, ctx, opts) => connectorsPane(pane, ctx, opts),
  remote: (pane, ctx) => remotePane(pane, ctx),
  agent: (pane, ctx) => agentPane(pane, ctx),
  hooks: (pane, ctx) => hooksPane(pane, ctx),
  vault: (pane, ctx) => vaultPane(pane, ctx),
  commands: (pane, ctx) => commandsPane(pane, ctx),
  usage: (pane, ctx) => usagePane(pane, ctx),
  schedules: (pane, ctx) => schedulesPane(pane, ctx),
  developer: (pane, ctx) => developerPane(pane, ctx),
  github: (pane) => githubPane(pane),
  bug: (pane) => bugPane(pane),

  async general(pane, ctx) {
    const s = ctx.S.settings;
    const save = (patch) => ctx.saveSettings(patch).catch((e) => toast(e.message, "err"));
    const ui = (k) => (v) => save({ ui: { [k]: v } });
    const agents = ctx.S.agents.filter((a) => !a.hidden && a.mode !== "subagent");
    const agentSel = el("select.sel", { style: { width: "200px" }, on: { change: (e) => save({ defaultAgent: e.target.value }) } }, agents.map((a) => el("option", { value: a.id, selected: a.id === s.defaultAgent }, a.name)));
    pane.append(...header("General", "How Agent Flow Harness behaves. Looks are in Appearance."),
      card("New threads", null, null,
        row("Default mode", "Build, Plan, Delegate or one of your agents", agentSel),
        row("Default approval mode", "Ask first shows every edit and command before it runs", seg([["ask", "Ask first"], ["full", "Full access"], ["readonly", "Read only"]], s.defaultMode, (v) => save({ defaultMode: v }))),
        row("Reopen the last thread on start", null, toggle(s.ui.reopenLast !== false, ui("reopenLast"))),
        row("Pick up after a restart", "If AFH closes while a thread is working (an update, a crash), it continues that thread when it opens again", toggle(s.agent?.resumeOnRestart !== false, (v) => save({ agent: { resumeOnRestart: v } })))),
      card("Language & direction", null, null,
        row("Interface language", null, seg([["en", "English"], ["ar", "العربية"]], s.ui.language || "en", (v) => ctx.setLanguage(v))),
        row("Layout direction", "The conversation always follows the text: Arabic paragraphs read right to left, English left to right.", seg([["auto", "Automatic"], ["ltr", "Left to right"], ["rtl", "Right to left"]], s.ui.direction || "auto", ui("direction")))),
      card("Conversation", null, null,
        row("Show thinking", "Display the model's reasoning when it shares it", toggle(s.ui.showReasoning, ui("showReasoning"))),
        row("Show model, tokens and time under replies", "Otherwise only on hover", toggle(s.ui.showMeta !== false, ui("showMeta"))),
        row("Send with", null, seg([["enter", "Enter"], ["ctrl-enter", "Ctrl + Enter"]], s.ui.sendKey, ui("sendKey"))),
        row("Ask before deleting a thread", null, toggle(s.ui.confirmDelete !== false, ui("confirmDelete"))),
        row("Live file view", "Open a side pane and show files being written or edited as it happens", toggle(s.ui.liveFiles !== false, ui("liveFiles")))),
      card("Notifications", "When you're in another window", null,
        row("Sounds", "A short tone when a run finishes or needs your approval", toggle(s.ui.sounds !== false, ui("sounds"))),
        row("Desktop notifications", "System notification when a thread finishes or needs approval", toggle(s.ui.notify !== false, (v) => { ui("notify")(v); if (v && "Notification" in window && Notification.permission === "default") Notification.requestPermission(); }))),
      card("Keyboard", null, null, el("div.card-body", el("pre.h-pre", "Enter / Shift+Enter   send / new line\n/                     commands: /goal /compact /review …\nCtrl+P                command palette: actions, threads, models, themes\nEsc                  stop the running thread\nCtrl+N                new thread\nCtrl+K                search threads\nCtrl+B                toggle sidebar\nCtrl+,                settings"))));
  },

  async appearance(pane, ctx) {
    const s = ctx.S.settings;
    const u = s.ui;
    const save = (patch) => ctx.saveSettings({ ui: patch }).catch((e) => toast(e.message, "err"));
    const preview = (patch) => applyAppearance({ ...ctx.S.settings.ui, ...patch }); // live, before save
    const presetGrid = el("div.preset-groups");
    const drawPresets = () => {
      presetGrid.replaceChildren();
      const darkGrid = el("div.preset-grid"), lightGrid = el("div.preset-grid"), ownGrid = el("div.preset-grid"), sigGrid = el("div.preset-grid");
      const iface = INTERFACES.find((x) => x.id === (u.interface || "studio")) || INTERFACES[0];
      const { own, classic } = themesFor(iface.id);
      if (own.length) presetGrid.append(el("div.preset-group-title", ico("sparkle"), `${iface.name} themes`), ownGrid);
      presetGrid.append(el("div.preset-group-title", ico("sparkle"), "Signature themes"), sigGrid);
      presetGrid.append(el("div.preset-group-title", ico("moon"), own.length ? "Classic dark themes" : "Dark themes"), darkGrid, el("div.preset-group-title", ico("sun"), own.length ? "Classic light themes" : "Light themes"), lightGrid);
      for (const id of [...own, ...classic]) {
        const p = PRESETS[id];
        (own.includes(id) ? ownGrid : SIGNATURE.includes(id) ? sigGrid : p.dark ? darkGrid : lightGrid).append(el(`button.preset${u.preset === id ? ".on" : ""}`, { type: "button", style: { background: p.bg, color: p.text, borderColor: u.preset === id ? p.accent : "transparent" }, on: { click: async (e) => {
          // Picking a theme also makes it your favourite for its mode, and switches to that mode.
          const patch = { preset: id, accentOverride: false, bg: p.bg, text: p.text, accent: p.accent, [p.dark ? "darkPreset" : "lightPreset"]: id };
          const nowDark = document.documentElement.dataset.theme === "dark";
          if (nowDark !== p.dark) patch.theme = p.dark ? "dark" : "light";
          Object.assign(u, patch);
          themeTransition(u, () => applyAppearance({ ...ctx.S.settings.ui, ...patch }), e.currentTarget);
          await save(patch); drawPresets(); drawCustom();
        } } },
          el("span.preset-dot", { style: { background: p.accent2 ? `linear-gradient(135deg, ${p.accent0 || p.accent}, ${p.accent} 50%, ${p.accent2})` : p.accent } }), el("span", p.name), el("span.preset-sub", p.dark ? "dark" : "light")));
      }
      darkGrid.append(el(`button.preset${u.preset === "custom" ? ".on" : ""}`, { type: "button", style: { background: u.bg, color: u.text, borderColor: u.preset === "custom" ? u.accent : "transparent" }, on: { click: async () => { u.preset = "custom"; await save({ preset: "custom" }); drawPresets(); drawCustom(); } } },
        el("span.preset-dot", { style: { background: u.accent } }), el("span", "Custom"), el("span.preset-sub", "your colors")));
    };
    drawPresets();
    const colorField = (label, key, onPick) => {
      const input = el("input", { type: "color", value: u[key] || "#000000", style: { width: "44px", height: "30px", border: "0", background: "none", padding: "0", cursor: "pointer" } });
      const hexBox = el("input.inp", { value: u[key] || "", style: { width: "110px", fontFamily: "var(--mono)" } });
      const commit = async (v) => { if (!/^#[0-9a-f]{6}$/i.test(v)) return; u[key] = v; hexBox.value = v; input.value = v; onPick(v); };
      input.addEventListener("input", () => { hexBox.value = input.value; preview({ [key]: input.value, preset: "custom" }); });
      input.addEventListener("change", () => commit(input.value));
      hexBox.addEventListener("change", () => commit(hexBox.value.trim()));
      return row(label, null, el("div", { style: { display: "flex", gap: "8px", alignItems: "center" } }, input, hexBox));
    };
    const customBox = el("div");
    const drawCustom = () => {
      customBox.replaceChildren(
        colorField("Background", "bg", (v) => save({ bg: v, preset: "custom" }).then(drawPresets)),
        colorField("Text", "text", (v) => save({ text: v, preset: "custom" }).then(drawPresets)),
        row("Accent", "Buttons, focus rings, the active thread, the delegation cards", el("div", { style: { display: "flex", gap: "8px", alignItems: "center" } },
          el("div.swatches", ACCENTS.map((c) => el(`button.swatch${c === u.accent ? ".on" : ""}`, { type: "button", style: { background: c }, on: { click: async (e) => { u.accent = c; u.accentOverride = true; await save({ accent: c, accentOverride: true }); e.currentTarget.parentElement.querySelectorAll(".swatch").forEach((b) => b.classList.remove("on")); e.currentTarget.classList.add("on"); drawPresets(); } } }))),
          (() => { const i = el("input", { type: "color", value: u.accent, title: "Custom accent", style: { width: "30px", height: "30px", border: "0", background: "none", padding: "0", cursor: "pointer" } }); i.addEventListener("input", () => preview({ accent: i.value, accentOverride: true })); i.addEventListener("change", async () => { u.accent = i.value; u.accentOverride = true; await save({ accent: i.value, accentOverride: true }); drawPresets(); }); return i; })())));
    };
    drawCustom();
    // Interface: the layout and treatment of the whole app. Each one keeps its own look (theme, light or
    // dark, colors): switching brings back the look you left it in, or its own default the first time.
    const ifaceGrid = el("div.ui-picks");
    const drawInterfaces = () => {
      const cur = u.interface || "studio";
      ifaceGrid.replaceChildren(...INTERFACES.map((x) => {
        const look = INTERFACE_LOOKS[x.id];
        const swatches = (look.own.length ? look.own : look.show).map((id) => el("i.ui-pick-dot", { title: PRESETS[id].name, style: { background: PRESETS[id].accent, boxShadow: `inset 0 0 0 3px ${PRESETS[id].bg}` } }));
        return el(`button.ui-pick${cur === x.id ? ".on" : ""}`, { type: "button", dataset: { ui: x.id }, "aria-pressed": String(cur === x.id), on: { click: async (e) => {
          if ((u.interface || "studio") === x.id) return;
          const patch = interfacePatch(u, x.id);
          Object.assign(u, patch);
          themeTransition(u, () => applyAppearance({ ...ctx.S.settings.ui, ...patch }), e.currentTarget);
          await save(patch);
          ctx.redraw?.("appearance");
        } } },
          interfaceThumb(x.id, u),
          el("span.ui-pick-text", el("b", x.name, cur === x.id ? el("span.ui-pick-on", ico("check"), "In use") : null), el("span", x.sub),
            el("span.ui-pick-look", el("span.ui-pick-dots", swatches), look.own.length ? `Its own themes · ${look.mode} by default` : `The classic themes · ${look.mode} by default`)));
      }));
    };
    drawInterfaces();
    pane.append(...header("Appearance", "Make it yours: interface, theme, colors, type, shape and motion. Changes apply instantly."),
      card("Interface", "How the whole app is laid out. Each interface has its own themes and remembers its own look, text size and shape; the classic themes work with all of them.", null, el("div.card-body", ifaceGrid)),
      card("Theme", null, seg([["system", "Follow system"], ["dark", "Dark"], ["light", "Light"]], u.theme, (v) => save({ theme: v }).then(drawPresets)), el("div.card-body", presetGrid), customBox),
      card("Type", null, null,
        row("Font", null, seg([["inter", "Inter"], ["system", "System"], ["rounded", "Rounded"], ["serif", "Serif"], ["mono", "Mono"]], u.font || "inter", (v) => save({ font: v }))),
        row("Text size", null, slider(12, 18, 1, u.fontSize, (v) => `${v}px`, (v) => preview({ fontSize: v }), (v) => save({ fontSize: v })))),
      card("Shape & layout", null, null,
        row("Corner roundness", null, slider(0, 24, 2, u.radius ?? 12, (v) => `${v}px`, (v) => preview({ radius: v }), (v) => save({ radius: v }))),
        row("Density", null, seg([["comfortable", "Comfortable"], ["compact", "Compact"]], u.density, (v) => save({ density: v }))),
        row("Your messages", "Bubbles on the right, or flat with an accent bar", seg([["bubbles", "Bubbles"], ["flat", "Flat"]], u.bubbles || "bubbles", (v) => save({ bubbles: v }))),
        row("Glass effect", "Translucent composer, sidebar and menus", toggle(u.glass !== false, (v) => save({ glass: v })))),
      card("Motion", null, null,
        row("Animations", "Messages, panels, menus", toggle(u.animations, (v) => save({ animations: v }))),
        row("Animation speed", null, slider(0.5, 2, 0.1, u.animSpeed || 1, (v) => `${v.toFixed(1)}×`, (v) => preview({ animSpeed: v }), (v) => save({ animSpeed: v }))),
        row("Theme switch effect", "How the screen changes when you switch light/dark or pick a theme", el("div", { style: { display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" } },
          seg(THEME_TRANSITIONS, u.themeTransition || "circle", (v) => { u.themeTransition = v; save({ themeTransition: v }); }),
          el("button.btn.ghost.sm", { type: "button", title: "Try it", on: { click: (e) => {
            const btn = e.currentTarget;
            const root = document.documentElement;
            const flipped = root.dataset.theme === "dark" ? "light" : "dark";
            themeTransition(u, () => { root.dataset.theme = flipped; }, btn);
            setTimeout(() => themeTransition(u, () => applyAppearance(ctx.S.settings.ui), btn), 1100);
          } } }, ico("sparkle"), "Try"))),
        row("New messages", "How messages and replies arrive in the thread", seg(MESSAGE_ANIMS, u.msgAnim || "rise", (v) => { u.msgAnim = v; save({ msgAnim: v }); })),
        row("Logo flows while a model works", null, toggle(u.logoAnim !== false, (v) => save({ logoAnim: v }))),
        el("div.row", el("div.rl", el("b", "Preview")), el("div", { style: { display: "flex", gap: "16px", alignItems: "center" } }, logoNode({ size: 64 }), logoNode({ size: 64, working: true })))),
      card("Custom CSS", "For power users: anything here is injected into the app", null, el("div.card-body",
        (() => { const ta = el("textarea.ta.code", { rows: 6, value: u.customCss || "", placeholder: ".bubble { border-radius: 6px }\n.thread-inner { max-width: 960px }" }); return el("div", ta, el("div.actions", el("button.btn.primary.sm", { on: { click: () => save({ customCss: ta.value }).then(() => toast("Applied", "ok")) } }, "Apply"))); })())));
  },

  async personalization(pane, ctx) {
    const p = { ...ctx.S.settings.personalization };
    const inp = (k, ph) => el("input.inp", { value: p[k] || "", placeholder: ph, on: { input: (e) => { p[k] = e.target.value; dirty(); } } });
    const ta = (k, ph, rows = 4) => el("textarea.ta", { rows, value: p[k] || "", placeholder: ph, on: { input: (e) => { p[k] = e.target.value; dirty(); } } });
    const saveBtn = el("button.btn.primary", { disabled: true, on: { click: async () => { await guard(() => ctx.saveSettings({ personalization: p }), "Personalization saved — applies to the next message"); saveBtn.disabled = true; } } }, "Save");
    const dirty = () => (saveBtn.disabled = false);
    pane.append(...header("Personalization", "Tell the agent about you and how you like to work. This becomes an instructions file every thread reads."),
      card("Use personalization", "Turn off to send none of this to the model", toggle(p.enabled, (v) => { p.enabled = v; dirty(); })),
      card("About you", null, null, el("div.card-body",
        el("div.grid2", field("What should it call you?", inp("name", "Alex")), field("What do you do?", inp("role", "Full-stack developer"))),
        field("Anything else it should know?", ta("about", "I mostly work in TypeScript and Python. I prefer small, focused commits.")))),
      card("How it responds", null, null, el("div.card-body",
        field("Response length", seg([["concise", "Concise"], ["balanced", "Balanced"], ["detailed", "Detailed"]], p.style, (v) => { p.style = v; dirty(); })),
        field("Tone", inp("tone", "friendly, direct, no emoji")),
        field("Custom instructions", ta("instructions", "Always run the test suite before saying you're done.\nUse pnpm, not npm.", 6), "Plain text or Markdown. Added to every thread's instructions."))),
      el("div.actions", saveBtn));
  },

  async mcp(pane, ctx) {
    pane.append(...header("MCP servers", "Give agents new tools through the Model Context Protocol. Local servers run on your computer; remote ones are plain HTTP."));
    const servers = await api.get("/api/mcp");
    const list = el("div");
    for (const s of servers) {
      const st = s.disabled ? "disabled" : s.status?.status || "unknown";
      const where = s.type === "remote" ? s.url : (s.command || []).join(" ");
      list.append(el("div.list-item", el("span", { className: `status-dot ${st}`, title: st }),
        el("div.li-main", el("div.li-title", s.name, el("span.pill-tag", s.type), el("span.pill-tag", s.source === "afh" ? "added here" : s.source), el("span.pill-tag", st)),
          el("div.li-sub", { title: where }, where || ""), s.status?.error ? el("div.li-sub", { style: { color: "var(--bad)" } }, s.status.error) : null),
        !s.disabled && s.source !== "plugin" ? el("button.btn.ghost.sm", { title: "Reconnect", on: { click: () => guard(() => api.post(`/api/mcp/${encodeURIComponent(s.name)}/reconnect`), "Reconnecting…") } }, ico("refresh")) : null,
        s.source !== "plugin" ? toggle(!s.disabled, (on) => guard(() => api.post(`/api/mcp/${encodeURIComponent(s.name)}/enabled`, { enabled: on }))) : null,
        s.source === "afh" ? el("button.btn.ghost.sm.danger", { title: "Remove", on: { click: async () => { if (await confirmDialog({ title: `Remove ${s.name}?`, body: RESTART_NOTE, confirm: "Remove", danger: true })) guard(() => api.del(`/api/mcp/${encodeURIComponent(s.name)}`)); } } }, ico("trash")) : null));
    }
    if (!servers.length) list.append(el("div.empty-row", "No MCP servers configured."));
    const RECOMMENDED = [
      { name: "chrome-devtools", title: "Chrome DevTools", sub: "Drive a real Chrome: navigate, click, screenshots, console, network", command: "npx -y chrome-devtools-mcp@latest" },
      { name: "filesystem", title: "Filesystem", sub: "Read/write a folder outside the project", command: "npx -y @modelcontextprotocol/server-filesystem C:\\path\\to\\folder" },
      { name: "github", title: "GitHub", sub: "Issues, PRs and repos (needs GITHUB_PERSONAL_ACCESS_TOKEN)", command: "npx -y @modelcontextprotocol/server-github", environment: "GITHUB_PERSONAL_ACCESS_TOKEN=" },
      { name: "playwright", title: "Playwright", sub: "Browser automation and end-to-end testing", command: "npx -y @playwright/mcp@latest" },
      { name: "context7", title: "Context7", sub: "Up-to-date library documentation for the model", command: "npx -y @upstash/context7-mcp" },
    ];
    let type = "local";
    const name = el("input.inp", { placeholder: "filesystem" });
    const command = el("input.inp", { placeholder: "npx -y @modelcontextprotocol/server-filesystem C:\\code" });
    const url = el("input.inp", { placeholder: "https://mcp.example.com/mcp" });
    const kv = el("textarea.ta", { rows: 3, placeholder: "KEY=value (one per line)" });
    const localF = el("div", field("Command", command, "The program and its arguments. Quote paths that contain spaces."));
    const remoteF = el("div", { hidden: true }, field("URL", url));
    const kvField = field("Environment variables", kv);
    const form = el("div.inline-form", { hidden: true },
      el("div.grid2", field("Name", name), field("Type", seg([["local", "Local (stdio)"], ["remote", "Remote (HTTP)"]], type, (v) => { type = v; localF.hidden = v !== "local"; remoteF.hidden = v !== "remote"; kvField.querySelector("label").textContent = v === "local" ? "Environment variables" : "Headers"; kv.placeholder = v === "local" ? "KEY=value (one per line)" : "Authorization: Bearer …"; }))),
      localF, remoteF, kvField,
      el("div.note", el("b", "Only add servers you trust. "), "A local MCP server runs on your computer with your permissions. ", RESTART_NOTE),
      el("div.actions", el("button.btn.ghost", { on: { click: () => (form.hidden = true) } }, "Cancel"),
        el("button.btn.primary", { on: { click: () => guard(() => api.post("/api/mcp", type === "local" ? { name: name.value, type, command: command.value, environment: kv.value } : { name: name.value, type, url: url.value, headers: kv.value })) } }, "Add server")));
    const rec = el("div", RECOMMENDED.filter((r) => !servers.some((s) => s.name === r.name)).map((r) => el("div.list-item", ico("plug"), el("div.li-main", el("div.li-title", r.title), el("div.li-sub", { style: { fontFamily: "var(--font)" } }, r.sub)),
      el("button.btn.sm", { on: { click: () => { form.hidden = false; name.value = r.name; command.value = r.command; kv.value = r.environment || ""; form.scrollIntoView({ behavior: "smooth", block: "nearest" }); } } }, ico("plus"), "Add"))));
    pane.append(card("Servers", `${servers.length} configured`, el("button.btn.sm", { on: { click: () => { form.hidden = !form.hidden; name.focus(); } } }, ico("plus"), "Add server"), list, form),
      card("Popular servers", "One click to prefill the form", null, rec.childElementCount ? rec : el("div.empty-row", "All added.")));
  },

  async prompts(pane, ctx, opts = {}) {
    const project = ctx.project();
    const data = await api.get(api.q("/api/prompts", { directory: project }));
    const custom = new Set(ctx.S.settings.customAgents || []);
    pane.append(...header("Prompts & agents", "One harness system prompt goes to every model in every mode. Edit it here, replace it per mode if you want, create your own agents, and manage AGENTS.md."));

    // ---- the harness prompt
    const sysTa = el("textarea.ta.code", { value: data.system, style: { minHeight: "320px" } });
    const sysSave = el("button.btn.primary", { on: { click: () => guard(() => api.put("/api/prompts/system", { text: sysTa.value })) } }, "Save prompt");
    pane.append(card("Harness system prompt", data.systemIsDefault ? "AFH's default — sent to every model, before AGENTS.md, personalization, skills and the environment" : "Your custom prompt — sent to every model", el("span.pill-tag.accent", data.systemIsDefault ? "default" : "custom"),
      el("div.card-body", sysTa,
        el("div.actions", { style: { marginTop: "10px" } },
          el("button.btn.ghost", { on: { click: async () => { await copyText(sysTa.value); toast("Copied", "ok", 1200); } } }, ico("copy"), "Copy"),
          data.systemIsDefault ? null : el("button.btn.ghost", { on: { click: async () => { if (await confirmDialog({ title: "Reset to AFH's default prompt?", body: RESTART_NOTE, confirm: "Reset" })) guard(() => api.put("/api/prompts/system", { text: "" })); } } }, "Reset to default"),
          el("span", { style: { flex: 1 } }), sysSave))));

    // ---- per-mode replacements
    const agents = data.agents.filter((a) => !a.hidden && !a.delegate && !a.leader && a.mode !== "subagent");
    let selected = agents.find((a) => a.id === opts.agent) || agents[0];
    const tabs = el("div.agent-tabs");
    const editor = el("div");
    const drawAgent = () => {
      tabs.replaceChildren(...agents.map((a) => el(`button.chip-btn${a.id === selected.id ? ".on" : ""}`, { type: "button", on: { click: () => { selected = a; drawAgent(); } } }, a.name, custom.has(a.id) ? el("span.pill-tag.accent", "custom") : null, data.agentOverrides[a.id] ? el("span.pill-tag", "replaced") : null)));
      const override = data.agentOverrides[selected.id] || "";
      const ta = el("textarea.ta.code", { value: override, placeholder: selected.id === "plan" ? "Empty = the harness prompt plus the plan-mode rules below." : "Empty = the harness prompt above. Paste a full prompt here to replace it for this mode only." });
      editor.replaceChildren(
        el("div.help", { style: { color: "var(--text-3)", fontSize: "12.5px", marginBottom: "10px" } }, selected.description || ""),
        selected.id === "plan" && !override ? el("pre.h-pre", { style: { marginBottom: "10px" } }, data.planRules) : null,
        ta,
        el("div.actions", { style: { marginTop: "10px" } },
          custom.has(selected.id) ? el("button.btn.danger", { on: { click: async () => { if (await confirmDialog({ title: `Delete agent "${selected.name}"?`, body: RESTART_NOTE, confirm: "Delete", danger: true })) guard(() => api.del(`/api/agents/${selected.id}`)); } } }, ico("trash"), "Delete agent") : null,
          el("span", { style: { flex: 1 } }),
          override ? el("button.btn.ghost", { on: { click: () => guard(() => api.put(`/api/prompts/agent/${selected.id}`, { system: "" })) } }, "Use the harness prompt") : null,
          el("button.btn.primary", { on: { click: () => guard(() => api.put(`/api/prompts/agent/${selected.id}`, { system: ta.value })) } }, "Save for this mode")));
    };
    if (selected) drawAgent();
    const newAgent = el("div.card", { hidden: true });
    pane.append(card("Per-mode replacement", "Optional. Leave empty to use the harness prompt.", el("button.btn.sm", { on: { click: () => (newAgent.hidden = !newAgent.hidden) } }, ico("plus"), "New agent"), el("div.card-body", tabs, editor)));

    const f = { id: el("input.inp", { placeholder: "reviewer" }), description: el("input.inp", { placeholder: "Reviews changes for bugs and risky code" }), system: el("textarea.ta.code", { placeholder: "Optional: a full system prompt for this agent (empty = the harness prompt)", style: { minHeight: "120px" } }) };
    let mode = "primary", readonly = false;
    const modelSel = el("select.sel", el("option", { value: "" }, "Thread's model"), ctx.S.models.map((m) => el("option", { value: `${m.providerID}/${m.id}` }, `${m.name} — ${m.providerID}`)));
    newAgent.append(el("div.card-head", el("div", el("h3", "New agent"), el("p", "Shows up in the mode picker"))), el("div.card-body",
      el("div.grid2", field("Id", f.id, "lowercase, used in config"), field("Description", f.description)),
      el("div.grid2", field("Shown as", seg([["primary", "Main mode"], ["subagent", "Subagent"], ["all", "Both"]], mode, (v) => (mode = v))), field("Model", modelSel)),
      row("Read only", "Never edits files or runs commands", toggle(false, (v) => (readonly = v))),
      field("System prompt", f.system),
      el("div.actions", el("button.btn.ghost", { on: { click: () => (newAgent.hidden = true) } }, "Cancel"),
        el("button.btn.primary", { on: { click: () => guard(() => api.post("/api/agents", { id: f.id.value, description: f.description.value, system: f.system.value, mode, model: modelSel.value || null, readonly })) } }, "Create agent"))));
    pane.append(newAgent);

    const mdEditor = (title, sub, text, path, save) => {
      const ta = el("textarea.ta.code", { value: text, placeholder: "# Instructions\n\n- Use TypeScript strict mode\n- Run `pnpm test` before finishing" });
      return card(title, path, el("button.btn.primary.sm", { on: { click: () => guard(() => save(ta.value), "Saved — applies to the next message") } }, "Save"), el("div.card-body", el("div.help", { style: { color: "var(--text-3)", fontSize: "12.5px", marginBottom: "8px" } }, sub), ta));
    };
    pane.append(mdEditor("Global instructions", "AGENTS.md read by every thread in every project.", data.globalInstructions, data.globalInstructionsPath, (text) => api.put("/api/prompts/global", { text })));
    if (project) pane.append(mdEditor(`Project instructions · ${basename(project)}`, "AGENTS.md at the project root. Commit it to share with your team.", data.projectInstructions, data.projectInstructionsPath, (text) => api.put("/api/prompts/project", { directory: project, text })));
  },

  async about(pane, ctx) {
    const info = await api.get("/api/bootstrap");
    pane.append(...header("About", "Agent Flow Harness is an open-source desktop coding agent with its own engine: no third-party harness, every prompt and tool is yours to see and change."),
      card("Made by Mostafa Adel", "The creator and developer of AFH. Say hi, ask a question or report a problem.", null,
        el("div.card-body.maker-links",
          ...[["Facebook", "https://www.facebook.com/Mostafaadel.xD/"], ["Telegram", "https://t.me/LuciferxxD"], ["GitHub", "https://github.com/Lucifer-xD"]].map(([n, u]) =>
            el("button.btn.ghost.sm", { type: "button", on: { click: () => native.openExternal(u) } }, ico("external"), n)))),
      card("Version", null, el("span.pill-tag.accent", `v${info.version}`),
        row("Engine", "AFH Engine (Python, in-process)", el("span.status-dot.active")),
        row("Models available", null, el("span", String(ctx.S.models.length))),
        row("Reload engine", "Re-reads providers, agents and reconnects MCP servers", el("button.btn.sm", { on: { click: () => guard(() => api.post("/api/restart")) } }, ico("refresh"), "Restart"))),
      updatesCard({ card, row, settings: ctx.S.settings, save: (patch, msg) => ctx.saveSettings(patch).then(() => msg && toast(msg, "ok", 1400)).catch((e) => toast(e.message, "err")) }),
      card("Where things live", null, null, el("div.card-body",
        el("div.note", el("b", "Everything stays on this computer. "), "Settings, API keys and threads live under ~/.afh. Nothing is sent anywhere except to the model providers you configure, and error reports if you turn them on (Report a bug)."),
        el("pre.h-pre", "~/.afh/settings.json       appearance, projects, personalization, delegation, prompts, agents, MCP servers\n~/.afh/providers.json      providers and API keys\n~/.afh/afh.db              threads, messages and undo snapshots\n~/.afh/skills/             installed skills\n~/.afh/worktrees/          git worktrees of threads that work on their own branch\n~/.afh/commands/           your slash commands as Markdown files (optional)\n~/.afh/personalization.md  generated instructions\n~/.afh/AGENTS.md           global instructions\n<project>/.afh/memory.md   project memory: facts the agent keeps between threads (editable from the sidebar)\n~/.afh/schedules.json      scheduled jobs\n~/.afh/api-keys.json       developer API keys (hashed)\n~/.afh/logs/               the backend log (goes into bug reports, keys masked)"))),
      card("Open source", "MIT licensed. Uses marked (MIT), DOMPurify (Apache-2.0/MPL-2.0), highlight.js (BSD-3), Electron (MIT), FastAPI (MIT).", null));
  },
};
