// Settings → Connectors: the official MCP servers of the apps people use (Gmail, Drive, Notion, GitHub, Figma…),
// connected with one sign-in in the browser. AFH keeps the sign-in on this computer and refreshes it; the agent
// gets the app's tools like any MCP server's. Google needs a one-time client of your own (Google gives none out).

import { api, native } from "./api.js";
import { copyText, el, ico, modal, toast, toggle } from "./ui.js";

const STATE = {
  connected: ["Connected", "ok"], connecting: ["Connecting…", "warn"], "signing-in": ["Waiting for your sign-in…", "warn"],
  signin: ["Sign in again", "bad"], error: ["Not working", "bad"], paused: ["Paused", ""], off: ["", ""],
};
const AUTH = { oauth: "Sign in", google: "Sign in with Google", token: "Access token", none: "No sign-in" };

/** Light colours get a dark mark, dark ones a white mark. */
function inkFor(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
  if (!m) return "#fff";
  const n = parseInt(m[1], 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.42 ? "#111" : "#fff";
}

/** The app's mark on its own colour, like an app icon; its initials when there is no mark. */
export function connectorLogo(c, size = 40) {
  const color = c.color || "#6b6b76";
  const box = el("span.conn-logo", { style: { "--c": color, "--ink": inkFor(color), "--s": `${size}px` }, "aria-hidden": "true" });
  if (c.logo) box.append(el("span.conn-mark", { style: { "--src": `url("/img/connectors/${c.logo}.svg")` } }));
  else box.append(el("span.conn-letters", String(c.name || "?").replace(/[^\p{L}\p{N} ]/gu, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase()));
  return box;
}

function dialog(title, body, actions = []) {
  let m;
  const buttons = actions.map((a) => {
    const b = el(`button.btn.${a.primary ? "primary" : "ghost"}`, { type: "button" }, a.label);
    b.addEventListener("click", async () => {
      if (a.onClick) { b.disabled = true; const r = await a.onClick(b); b.disabled = false; if (r === false) return; }
      m.close();
    });
    return b;
  });
  m = modal(el("div.m-body.plug-dialog.conn-dialog", el("h2", title), body, buttons.length ? el("div.actions", buttons) : null), { small: true });
  return m;
}

export async function connectorsPane(pane, ctx, opts = {}) {
  pane.classList.add("settings-connectors");
  pane.append(el("h2", "Connectors"), el("p.lead", "Let the agent work in your apps. Each connector is the app's own official server: you sign in once in your browser, the sign-in stays on this computer, and the agent gets that app's tools."));
  const state = { data: null, q: "", cat: "", waiting: null };
  const top = el("div.conn-top");
  const tools = el("div.plug-store-tools");
  const grid = el("div.conn-grid", { "aria-live": "polite" });
  const custom = el("section.plug-sec.conn-custom");
  pane.append(top, tools, grid, custom);

  async function load(refresh = false) {
    state.data = await api.get(`/api/connectors${refresh ? "?refresh=true" : ""}`);
    if (state.waiting) {
      const c = state.data.connectors.find((x) => x.id === state.waiting);
      if (c && c.state !== "signing-in") {
        if (c.state === "connected" || c.state === "connecting") toast(`${c.name} is connected`, "ok");
        else if (c.error) toast(`${c.name}: ${c.error}`, "err", 8000);
        state.waiting = null;
      }
    }
    draw();
  }
  ctx.onConnectorsChanged = () => load().catch(() => {});

  const search = el("input.inp", { type: "search", placeholder: "Search connectors", "aria-label": "Search connectors" });
  search.addEventListener("input", () => { state.q = search.value.trim().toLowerCase(); drawGrid(); });
  const chips = el("div.plug-chips");
  tools.append(el("label.plug-search", ico("search"), search), el("div.plug-store-row", chips));

  function draw() {
    const d = state.data;
    const mine = d.connectors.filter((c) => c.state !== "off");
    top.replaceChildren(...(mine.length ? [el("div.conn-mine-head", el("b", "Connected"), el("span", `${mine.length}`)), el("div.conn-mine", ...mine.map(connectedRow))] : []));
    const cats = [["", "All"], ...d.categories.filter((c) => d.connectors.some((x) => x.category === c.id)).map((c) => [c.id, c.name])];
    chips.replaceChildren(...cats.map(([id, name]) => el(`button.plug-chip${state.cat === id ? ".on" : ""}`, { type: "button", on: { click: () => { state.cat = id; draw(); } } }, name)));
    drawGrid();
    drawCustom();
    if (opts.connector) {
      const c = d.connectors.find((x) => x.id === opts.connector);
      opts.connector = null;
      if (c) setTimeout(() => { grid.querySelector(`[data-id="${CSS.escape(c.id)}"]`)?.scrollIntoView({ block: "center", behavior: "smooth" }); if (c.state === "off") connect(c); }, 250);
    }
  }

  function drawGrid() {
    const d = state.data;
    const words = state.q.split(/\s+/).filter(Boolean);
    const rows = d.connectors.filter((c) => (!state.cat || c.category === state.cat) && words.every((w) => `${c.name} ${c.description} ${c.category}`.toLowerCase().includes(w)));
    if (!rows.length) { grid.replaceChildren(el("div.plug-empty", ico("search"), el("b", "No connector matches"), el("span", "Add any app's MCP server yourself below."))); return; }
    const byCat = state.cat || state.q ? [[null, rows]] : d.categories.map((cat) => [cat, rows.filter((c) => c.category === cat.id)]).filter(([, r]) => r.length);
    let i = 0;
    grid.replaceChildren(...byCat.flatMap(([cat, list]) => [
      cat ? el("div.conn-cat", cat.name) : null,
      el("div.conn-tiles", ...list.map((c) => tile(c, i++))),
    ].filter(Boolean)));
  }

  function statePill(c) {
    const [label, tone] = STATE[c.state] || [c.state, ""];
    return label ? el(`span.plug-state.${tone || "plain"}`, el("i"), label) : null;
  }

  function tile(c, i) {
    const busy = c.state === "signing-in" || c.state === "connecting";
    let action;
    if (c.state === "off") action = el("button.btn.sm", { type: "button", on: { click: (e) => { e.stopPropagation(); connect(c, e.currentTarget); } } }, "Connect");
    else if (c.state === "signing-in") action = el("button.btn.sm.ghost", { type: "button", on: { click: () => cancel(c) } }, "Cancel");
    else if (c.state === "signin" || c.state === "error") action = el("button.btn.sm.primary", { type: "button", on: { click: (e) => connect(c, e.currentTarget) } }, "Reconnect");
    else action = el("span.conn-ok", ico("check"));
    return el(`article.conn-tile${c.state !== "off" ? ".on" : ""}${busy ? ".busy" : ""}`, { dataset: { id: c.id }, style: { "--i": String(Math.min(i, 16)) } },
      connectorLogo(c, 38),
      el("div.conn-tile-main",
        el("b", c.name),
        el("span", c.state !== "off" ? (STATE[c.state]?.[0] || c.state) + (c.tools ? ` · ${c.tools} tools` : "") : c.description)),
      action);
  }

  function connectedRow(c) {
    const on = toggle(c.state !== "paused", async (v, t) => {
      try { state.data = await api.post(`/api/connectors/${c.id}/enabled`, { enabled: v }); draw(); }
      catch (e) { toast(e.message, "err"); t.classList.toggle("on", !v); }
    });
    on.setAttribute("aria-label", `${c.name} on or off`);
    const off = el("button.btn.ghost.sm", { type: "button", title: "Disconnect and forget the sign-in" }, "Disconnect");
    off.addEventListener("click", async () => {
      off.disabled = true;
      try { state.data = await api.del(`/api/connectors/${c.id}`); toast(`${c.name} disconnected`, "ok"); draw(); } catch (e) { toast(e.message, "err"); off.disabled = false; }
    });
    const again = c.state === "signin" || c.state === "error" ? el("button.btn.sm.primary", { type: "button", on: { click: (e) => connect(c, e.currentTarget) } }, "Reconnect") : null;
    return el("div.conn-row", connectorLogo(c, 32),
      el("div.plug-row-main", el("b", c.name), el("span", c.error && c.state !== "connected" ? c.error : c.tools ? `${c.tools} tools for the agent` : c.account || AUTH[c.auth] || "")),
      el("div.plug-row-side", statePill(c), again, off, c.state === "signing-in" ? null : on));
  }

  async function connect(c, btn) {
    if (c.auth === "google" && !state.data.google.configured) return googleSetup(c);
    if (c.auth === "token") return tokenDialog(c);
    const label = btn?.textContent;
    if (btn) { btn.disabled = true; btn.replaceChildren(el("span.spinner"), "Opening…"); }
    try {
      const r = await api.post(`/api/connectors/${c.id}/connect`, {});
      if (r.url) {
        state.waiting = c.id;
        native.openExternal(r.url);
        toast(`Finish signing in to ${c.name} in your browser`, "info", 6000);
      } else toast(`${c.name} is connected`, "ok");
      await load();
    } catch (e) {
      toast(e.message, "err", 8000);
      if (btn) { btn.disabled = false; btn.textContent = label; }
    }
  }

  async function cancel(c) {
    try { await api.post(`/api/connectors/${c.id}/cancel`, {}); state.waiting = null; await load(); } catch (e) { toast(e.message, "err"); }
  }

  function tokenDialog(c) {
    const t = c.token || {};
    const input = el("input.inp", { type: "password", placeholder: t.label || "Token", autocomplete: "off", "aria-label": t.label || "Token" });
    dialog(`Connect ${c.name}`, el("div.conn-form",
      el("div.conn-head", connectorLogo(c, 44), el("p", t.help || `${c.name} connects with an access token.`)),
      t.link ? el("button.conn-step", { type: "button", on: { click: () => native.openExternal(t.link) } }, el("span.conn-n", "1"), el("span", `Make a ${t.label || "token"} on ${c.name}`), ico("external")) : null,
      el("div.field", el("label", t.label || "Token"), input, el("div.help", "It stays on this computer, and is sent only to " + new URL(c.url).host + "."))),
    [{ label: "Cancel" }, { label: "Connect", primary: true, onClick: async () => {
      try { await api.post(`/api/connectors/${c.id}/connect`, { token: input.value }); toast(`${c.name} is connected`, "ok"); await load(); }
      catch (e) { toast(e.message, "err", 7000); return false; }
    } }]);
    setTimeout(() => input.focus(), 40);
  }

  function googleSetup(c) {
    const g = state.data.google;
    const id = el("input.inp", { placeholder: "…apps.googleusercontent.com", autocomplete: "off", "aria-label": "Client ID" });
    const secret = el("input.inp", { type: "password", placeholder: "GOCSPX-…", autocomplete: "off", "aria-label": "Client secret" });
    const redirect = el("code.conn-copy", g.redirect);
    const copy = el("button.btn.ghost.sm", { type: "button", on: { click: () => { copyText(g.redirect); toast("Copied", "ok", 1200); } } }, ico("copy"), "Copy");
    dialog("Set up Google once", el("div.conn-form",
      el("p.conn-lead", "Google lets each person use its Workspace servers with their own Google Cloud client. It takes about two minutes, and every Google connector uses it."),
      el("button.conn-step", { type: "button", on: { click: () => native.openExternal(g.setupUrl) } }, el("span.conn-n", "1"),
        el("span", el("b", "Open Google Cloud"), el("span", "Make a project, turn on the Workspace MCP APIs, and create an OAuth client of type Web application.")), ico("external")),
      el("div.conn-step.static", el("span.conn-n", "2"), el("span", el("b", "Add this redirect URI to the client"), el("span.conn-copyrow", redirect, copy))),
      el("div.conn-step.static", el("span.conn-n", "3"), el("span", el("b", "Paste the client here"), el("span", "On the consent screen, add yourself as a test user."))),
      el("div.conn-2", el("div.field", el("label", "Client ID"), id), el("div.field", el("label", "Client secret"), secret)),
      el("div.help", "They stay on this computer.")),
    [{ label: "Cancel" }, { label: `Save and connect ${c.name}`, primary: true, onClick: async () => {
      try { state.data = await api.put("/api/connectors/google", { clientId: id.value.trim(), clientSecret: secret.value.trim() }); }
      catch (e) { toast(e.message, "err", 7000); return false; }
      setTimeout(() => connect(state.data.connectors.find((x) => x.id === c.id) || c), 50);
    } }]);
    setTimeout(() => id.focus(), 40);
  }

  function drawCustom() {
    if (custom.dataset.done) return;
    custom.dataset.done = "1";
    const name = el("input.inp", { placeholder: "My app", "aria-label": "Name" });
    const url = el("input.inp", { placeholder: "https://example.com/mcp", "aria-label": "Server URL" });
    const auth = el("select.inp", { "aria-label": "Sign-in" }, el("option", { value: "oauth" }, "Sign in (OAuth)"), el("option", { value: "none" }, "No sign-in"));
    const add = el("button.btn.sm", { type: "button" }, ico("plus"), "Add and connect");
    add.addEventListener("click", async () => {
      add.disabled = true;
      try {
        const r = await api.post("/api/connectors/custom", { name: name.value.trim(), url: url.value.trim(), auth: auth.value });
        if (r.url) { state.waiting = r.id; native.openExternal(r.url); toast("Finish signing in in your browser", "info", 6000); }
        else toast(`${name.value.trim() || "It"} is connected`, "ok");
        name.value = ""; url.value = "";
        await load();
      } catch (e) { toast(e.message, "err", 8000); } finally { add.disabled = false; }
    });
    custom.append(el("div.plug-sec-head", el("h3", ico("plug"), "Add your own"), el("p", "Any app's remote MCP server (an https link). If it supports sign-in, AFH does the rest.")),
      el("div.conn-custom-form", el("div.field", el("label", "Name"), name), el("div.field.grow", el("label", "Server URL"), url), el("div.field", el("label", "Sign-in"), auth), add),
      el("p.conn-foot", "Connected apps show up as MCP servers too (Settings → MCP servers), so every model and mode can use them. Their tools follow your approval mode, like any other tool."));
  }

  grid.replaceChildren(el("div.plug-loading", el("span.spinner"), "Loading…"));
  try { await load(); } catch (e) { grid.replaceChildren(el("div.plug-empty", ico("alert"), el("b", "Couldn't load connectors"), el("span", e.message))); }
}
