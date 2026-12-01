// Plugins in the AFH window. The backend says which plugins are on (/api/bootstrap → plugins); their themes,
// interfaces and styles are added before the app's look is applied, then each plugin's frontend module runs
// `activate(afh)` with the API below. A plugin that throws never stops the app: its error is kept and shown
// in Settings → Plugins. Turning a plugin with window parts on or off reloads the window.

import { BASE, api } from "./api.js";
import { registerInterface, registerTheme } from "./appearance.js";
import { hooks as chatHooks } from "./chat.js";
import * as ui from "./ui.js";

/** Everything plugins added to the window, by plugin id. */
export const P = {
  list: [],
  safe: false,
  errors: new Map(), // id → [{where, message}]
  panels: new Map(), // tab key → {plugin, id, title, icon, render, onShow, onHide}
  commands: new Map(), // name → {plugin, description, args, run}
  listeners: [], // {plugin, pattern (RegExp), fn}
  messageHooks: [], // {plugin, fn(node, message, thread)}
  toolRenderers: new Map(), // tool name → {plugin, fn(part, thread)}
  settingsPages: new Map(), // id → render(container)
  home: [], // {plugin, render(container)} for the welcome screen
  unloads: [],
};
let host = null; // what main.js lends: {S, ctx, addTab, showTab, refreshDrawer, send, openThread, newThread}

const url = (u) => (u && u.startsWith("/") ? BASE + u : u);

export function pluginError(id, where, err) {
  const message = err?.message || String(err);
  console.error(`[plugin ${id}] ${where}:`, err);
  const list = P.errors.get(id) || [];
  list.push({ where, message, at: Date.now() });
  P.errors.set(id, list.slice(-10));
}

function guard(id, where, fn, fallback = null) {
  try {
    const r = fn();
    if (r && typeof r.then === "function") return r.catch((e) => { pluginError(id, where, e); return fallback; });
    return r;
  } catch (e) {
    pluginError(id, where, e);
    return fallback;
  }
}

function addLink(id, href) {
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = url(href);
  link.dataset.plugin = id;
  document.head.append(link);
}

/** Before the look is applied: styles, themes and interfaces from every plugin that is on. */
export function declarePlugins(list, safe = false) {
  P.list = Array.isArray(list) ? list : [];
  P.safe = !!safe;
  for (const p of P.list) {
    for (const s of p.styles || []) addLink(p.id, s);
    for (const t of p.themes || []) guard(p.id, `theme ${t.id}`, () => registerTheme(t, p.id));
    for (const f of p.interfaces || []) {
      guard(p.id, `interface ${f.id}`, () => registerInterface(f, p.id, (p.themes || []).map((t) => t.id)));
      if (f.css) addLink(p.id, f.css);
    }
  }
  chatHooks.message = (node, m, thread) => { for (const h of P.messageHooks) guard(h.plugin, "onMessage", () => h.fn(node, m, thread)); };
  chatHooks.tool = (p, thread) => {
    const r = P.toolRenderers.get(p.name);
    return r ? guard(r.plugin, `renderTool ${p.name}`, () => r.fn(p, thread)) : null;
  };
}

/** After the window is wired: run each plugin's frontend. */
export async function activatePlugins(lend) {
  host = lend;
  for (const p of P.list) {
    if (!p.frontend) continue;
    const afh = makeApi(p);
    try {
      const mod = await import(url(p.frontend));
      if (typeof mod.activate === "function") await mod.activate(afh);
    } catch (e) {
      pluginError(p.id, "activate", e);
      ui.toast(`The plugin ${p.name} failed to start: ${e.message || e}`, "err", 6000);
    }
  }
}

function slotOf(name) {
  return document.querySelector(`.plugin-slot[data-slot="${name}"]`);
}

export const SLOTS = ["topbar", "composer-left", "composer-right", "sidebar", "sidebar-foot", "home"];

function makeApi(p) {
  const id = p.id;
  const own = (path) => `/api/plugin/${id}/${String(path).replace(/^\/+/, "")}`;
  const afh = {
    id,
    name: p.name,
    version: p.version,
    /** The URL of a file in the plugin's folder (images, more modules...). */
    asset: (file) => BASE + p.base + String(file).replace(/^\/+/, ""),
    /** This plugin's settings, as saved in Settings → Plugins (secrets show only whether they are set). */
    settings: { ...(p.settings || {}) },
    ui: { el: ui.el, ico: ui.ico, icon: ui.icon, modal: ui.modal, toast: ui.toast, confirmDialog: ui.confirmDialog, promptDialog: ui.promptDialog, popover: ui.popover, closePopover: ui.closePopover, toggle: ui.toggle, copyText: ui.copyText, escapeHtml: ui.escapeHtml },
    toast: (msg, kind = "info", ms) => ui.toast(msg, kind, ms),
    /** This plugin's own backend routes (afh.route in Python): afh.api.get("/items"), .post(path, body)... */
    api: {
      get: (path) => api.get(own(path)),
      post: (path, body) => api.post(own(path), body),
      put: (path, body) => api.put(own(path), body),
      del: (path, body) => api.del(own(path), body),
    },
    /** AFH's own API (the same one the window uses): afh.afhApi.get("/api/sessions")... */
    afhApi: api,
    /** The app: its state and actions. Not a stable API — it can change between AFH versions. */
    get app() {
      return {
        state: host?.S, ctx: host?.ctx, thread: () => host?.S?.current || null,
        send: (text) => host?.send?.(text), openThread: (sid) => host?.openThread?.(sid), newThread: () => host?.newThread?.(),
        openSettings: (tab) => document.dispatchEvent(new CustomEvent("afh:settings", { detail: tab })),
      };
    },
    css(text) {
      const s = document.createElement("style");
      s.dataset.plugin = id;
      s.textContent = String(text);
      document.head.append(s);
      return { remove: () => s.remove() };
    },
    stylesheet: (file) => addLink(id, p.base + String(file).replace(/^\/+/, "")),
    theme: (t) => registerTheme(t, id),
    interface: (f) => registerInterface(f, id, []),
    /** A tab in the Workbench (the right-hand panel). render(body, {thread, title}) draws it each time it is shown. */
    panel(def) {
      if (!def?.id || typeof def.render !== "function") throw new Error("afh.panel needs an id and a render function");
      const key = `plugin-${id}-${def.id}`;
      P.panels.set(key, { plugin: id, ...def });
      host?.addTab?.(key, def.title || def.id, def.icon || "sparkle");
      return { open: () => host?.showTab?.(key), refresh: () => host?.refreshDrawer?.("open") };
    },
    /** Put something in a place of the window: topbar, composer-left, composer-right, sidebar, sidebar-foot, home. */
    slot(name, render) {
      if (name === "home") { // the welcome screen is drawn again each time it shows
        const entry = { plugin: id, render };
        P.home.push(entry);
        drawHomeSlots();
        return { remove: () => { P.home = P.home.filter((x) => x !== entry); drawHomeSlots(); } };
      }
      const box = slotOf(name);
      if (!box) throw new Error(`No slot "${name}"; use one of ${SLOTS.join(", ")}`);
      const item = ui.el("span.plugin-slot-item", { dataset: { plugin: id } });
      box.append(item);
      const draw = () => guard(id, `slot ${name}`, () => render(item, { thread: host?.S?.current || null }));
      draw();
      return { el: item, refresh: draw, remove: () => item.remove() };
    },
    /** A slash command the window runs itself: run(args, {thread}). */
    command(name, def) {
      const n = String(name).replace(/^\//, "");
      if (!/^[a-z0-9][a-z0-9_:-]*$/i.test(n) || typeof def?.run !== "function") throw new Error("afh.command needs a name and run()");
      P.commands.set(n.toLowerCase(), { plugin: id, description: def.description || "", args: def.args || "", run: def.run });
    },
    /** Events from AFH (and from plugin backends: plugin.<id>.<type>). "*" for all, "session.tool.*" for a group. */
    on(pattern, fn) {
      const rx = new RegExp("^" + String(pattern).split("*").map((s) => s.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(".*") + "$");
      const entry = { plugin: id, pattern: rx, fn };
      P.listeners.push(entry);
      return () => { P.listeners = P.listeners.filter((x) => x !== entry); };
    },
    /** Change how messages look: fn(node, message, thread) after each one is drawn. */
    onMessage(fn) { P.messageHooks.push({ plugin: id, fn }); },
    /** Draw a tool's card yourself: fn(part, thread) returns an element (or null for the normal card). */
    renderTool(name, fn) { P.toolRenderers.set(name, { plugin: id, fn }); },
    /** Your own page under Settings → Plugins → this plugin: render(container). */
    settingsPage(render) { P.settingsPages.set(id, render); },
    onUnload(fn) { P.unloads.push({ plugin: id, fn }); },
  };
  return afh;
}

/** The welcome screen's plugin slot: drawn each time the screen is. */
export function drawHomeSlots() {
  const box = slotOf("home");
  if (!box) return;
  box.replaceChildren();
  for (const h of P.home) {
    const item = ui.el("div.plugin-slot-item", { dataset: { plugin: h.plugin } });
    box.append(item);
    guard(h.plugin, "slot home", () => h.render(item, { thread: null }));
  }
}

/** Plugin panels: main.js calls this for a Workbench tab that belongs to a plugin. */
export function renderPanel(key, body, title) {
  const def = P.panels.get(key);
  if (!def) return false;
  title.replaceChildren(ui.ico(def.icon || "sparkle"), ui.el("span", def.title || def.id));
  guard(def.plugin, `panel ${def.id}`, () => def.render(body, { thread: host?.S?.current || null, title }));
  return true;
}

export function isPluginPanel(key) {
  return P.panels.has(key);
}

/** The window's own slash commands from plugins, for the / menu. */
export function pluginCommands() {
  return [...P.commands.entries()].map(([name, c]) => ({ name, description: c.description, args: c.args, source: "plugin", plugin: c.plugin, local: true }));
}

/** Runs a plugin's window command; true when one handled it. */
export async function runPluginCommand(name, args) {
  const c = P.commands.get(name);
  if (!c) return false;
  await guard(c.plugin, `/${name}`, () => c.run(args, { thread: host?.S?.current || null }));
  return true;
}

/** Every event, to the plugins listening for it. */
export function firePluginEvent(ev) {
  if (!P.listeners.length) return;
  const type = ev?.type || "";
  for (const l of P.listeners) if (l.pattern.test(type)) guard(l.plugin, `on ${type}`, () => l.fn(ev));
}

/** A plugin's window parts are on screen: reloading is the only clean way to take them off again. */
export function hasWindowParts(id) {
  return P.list.some((x) => x.id === id);
}
