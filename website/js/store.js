// The Plugins page: the AFH plugin store (from /relay/api/store, the same list the app shows) and the
// connectors (from /connectors.json, the list the app refreshes from). "Install in AFH" opens
// afh://plugin/<id>: the app comes forward on that plugin's page, and the user installs it there.
const grid = document.querySelector("[data-plugins]");
const count = document.querySelector("[data-count]");
const search = document.querySelector("[data-search]");
const sortSel = document.querySelector("[data-sort]");
const kinds = document.querySelector("[data-kinds]");
const dlg = document.querySelector("[data-dialog]");
const conns = document.querySelector("[data-connectors]");
const API = "/relay/api/store";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const hash = (s) => [...String(s)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
const fmt = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(n || 0));
const KIND = { theme: "Theme", interface: "Interface" };
let state = { q: "", kind: "", sort: "popular" };
let rows = [];
let timer = 0;

const icon = (p, size = 44) => {
  const hue = hash(p.id) % 360;
  const letters = esc(String(p.name || p.id).split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase());
  return `<span class="sicon" style="--hue:${hue};--s:${size}px">${letters}${p.icon ? `<img src="${API}/${encodeURIComponent(p.id)}/icon?v=${encodeURIComponent(p.version)}" alt="" loading="lazy" onload="this.parentNode.classList.add('img')" onerror="this.remove()">` : ""}</span>`;
};
const check = '<svg class="sverified" viewBox="0 0 24 24" width="15" height="15" aria-label="Verified by AFH"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" fill="currentColor" opacity=".18"/><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" fill="none" stroke="currentColor" stroke-width="2"/><path d="m9 12 2 2 4-4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';

function card(p, i) {
  return `<article class="scard" style="--i:${i}" tabindex="0" data-id="${esc(p.id)}">
    <div class="scard-top">${icon(p)}<div class="sname"><b>${esc(p.name)}${p.verified ? check : ""}</b><span>${esc(p.author || "Unknown author")}</span></div></div>
    <p>${esc(p.description || "No description.")}</p>
    <div class="scard-foot">
      <span class="smeta"><span title="Installs">↓ ${fmt(p.downloads)}</span>${KIND[p.kind] ? `<span class="badge">${KIND[p.kind]}</span>` : ""}${p.hasCode ? '<span class="badge hot">Runs code</span>' : '<span class="badge green">No code</span>'}</span>
      <a class="btn btn-small btn-dark sinstall" href="afh://plugin/${encodeURIComponent(p.id)}" title="Opens AFH on this plugin">Install</a>
    </div>
  </article>`;
}

async function load() {
  grid.classList.add("busy");
  try {
    const res = await fetch(`${API}?${new URLSearchParams(state)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    rows = (await res.json()).plugins || [];
    count.textContent = rows.length ? `${rows.length} plugin${rows.length === 1 ? "" : "s"}` : "";
    grid.innerHTML = rows.length ? rows.map(card).join("") : `<p class="empty">${state.q ? "Nothing matches. Try other words." : "Nothing here yet."}</p>`;
  } catch {
    count.textContent = "";
    grid.innerHTML = '<p class="empty">The store didn\'t answer. Try again in a minute.</p>';
  } finally { grid.classList.remove("busy"); }
}

/** A small, safe Markdown: headings, lists, bold, italics, code and links; everything else is text. */
function md(text) {
  const inline = (s) => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|\W)\*([^*]+)\*(?=\W|$)/g, "$1<i>$2</i>")
    .replace(/\[([^\]]+)\]\((https:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener nofollow">$1</a>');
  const out = [];
  let list = null, code = null;
  for (const line of String(text || "").split(/\r?\n/)) {
    if (code !== null) { if (/^```/.test(line)) { out.push(`<pre><code>${esc(code)}</code></pre>`); code = null; } else code += (code ? "\n" : "") + line; continue; }
    if (/^```/.test(line)) { code = ""; continue; }
    const li = /^\s*[-*]\s+(.*)/.exec(line);
    if (li) { if (!list) { list = []; } list.push(`<li>${inline(li[1])}</li>`); continue; }
    if (list) { out.push(`<ul>${list.join("")}</ul>`); list = null; }
    const hd = /^(#{1,4})\s+(.*)/.exec(line);
    if (hd) out.push(`<h${Math.min(4, hd[1].length + 2)}>${inline(hd[2])}</h${Math.min(4, hd[1].length + 2)}>`);
    else if (line.trim()) out.push(`<p>${inline(line)}</p>`);
  }
  if (list) out.push(`<ul>${list.join("")}</ul>`);
  if (code !== null) out.push(`<pre><code>${esc(code)}</code></pre>`);
  return out.join("");
}

async function open(id) {
  const row = rows.find((r) => r.id === id) || { id, name: id };
  dlg.innerHTML = `<div class="sd-body"><p class="empty">Loading…</p></div>`;
  if (!dlg.open) dlg.showModal();
  let p;
  try {
    const res = await fetch(`${API}/${encodeURIComponent(id)}`);
    if (!res.ok) throw new Error();
    p = await res.json();
  } catch { dlg.innerHTML = `<div class="sd-body"><p class="empty">Couldn't load ${esc(row.name)}.</p><form method="dialog"><button class="btn btn-ghost">Close</button></form></div>`; return; }
  const cmd = `afh plugin add store:${p.id}`;
  dlg.innerHTML = `<div class="sd-body">
    <header class="sd-head">${icon(p, 64)}<div><h2 id="sd-title">${esc(p.name)}${p.verified ? check : ""}</h2>
      <p>${esc(p.author || "Unknown author")} · v${esc(p.version)} · ${fmt(p.downloads)} installs</p></div>
      <form method="dialog"><button class="sd-x" aria-label="Close">×</button></form></header>
    ${p.description ? `<p class="sd-desc">${esc(p.description)}</p>` : ""}
    <div class="sd-facts">
      <div><span>Adds</span><div class="chips">${(p.adds || []).map((a) => `<span class="badge">${esc(a)}</span>`).join("") || '<span class="badge">Nothing listed</span>'}</div></div>
      ${(p.permissions || []).length ? `<div><span>Can</span><div class="chips">${p.permissions.map((x) => `<span class="badge hot">${esc(x.label)}</span>`).join("")}</div></div>` : ""}
      <div><span>Code</span><p>${p.hasCode ? "Runs code on your computer. Read by the AFH team before it went up." : "No code: only themes, styles or settings."}</p></div>
    </div>
    ${p.readme ? `<div class="sd-readme">${md(p.readme)}</div>` : ""}
    <div class="sd-go">
      <a class="btn btn-primary" href="afh://plugin/${encodeURIComponent(p.id)}">Install in AFH</a>
      <div class="sd-cmd"><code>${esc(cmd)}</code><button type="button" class="sd-copy" data-copy="${esc(cmd)}">Copy</button></div>
    </div>
    <p class="sd-foot">Nothing happens? <a href="/download">Get AFH</a> first, then press Install again.${p.homepage ? ` · <a href="${esc(p.homepage)}" target="_blank" rel="noopener nofollow">Homepage</a>` : ""}</p>
  </div>`;
  history.replaceState(null, "", `#${p.id}`);
}

grid.addEventListener("click", (e) => {
  if (e.target.closest(".sinstall")) return;
  const c = e.target.closest(".scard");
  if (c) open(c.dataset.id);
});
grid.addEventListener("keydown", (e) => {
  const c = e.target.closest(".scard");
  if (c && (e.key === "Enter" || e.key === " ") && !e.target.closest("a")) { e.preventDefault(); open(c.dataset.id); }
});
dlg.addEventListener("click", (e) => {
  if (e.target === dlg) dlg.close();
  const b = e.target.closest("[data-copy]");
  if (b) navigator.clipboard.writeText(b.dataset.copy).then(() => { b.textContent = "Copied"; setTimeout(() => { b.textContent = "Copy"; }, 1400); }, () => { b.textContent = "Select it"; });
});
dlg.addEventListener("close", () => { if (/^#[a-z0-9]/.test(location.hash) && !["#store", "#connectors", "#publish"].includes(location.hash)) history.replaceState(null, "", "#store"); });
search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { state.q = search.value.trim(); load(); }, 220); });
sortSel.addEventListener("change", () => { state.sort = sortSel.value; load(); });
kinds.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  kinds.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
  state.kind = b.dataset.kind;
  load();
});

// ---- connectors ------------------------------------------------------------------------------------
function ink(hex) {
  const n = parseInt(String(hex || "").replace("#", ""), 16);
  if (Number.isNaN(n)) return "#fff";
  const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * lin((n >> 16) & 255) + 0.7152 * lin((n >> 8) & 255) + 0.0722 * lin(n & 255) > 0.42 ? "#111" : "#fff";
}
async function loadConnectors() {
  try {
    const d = await (await fetch("/connectors.json")).json();
    const names = Object.fromEntries(d.categories.map((c) => [c.id, c.name]));
    conns.innerHTML = d.categories.map((cat) => {
      const list = d.connectors.filter((c) => c.category === cat.id);
      if (!list.length) return "";
      return `<div class="ccat"><h3>${esc(names[cat.id])}</h3><div class="crow">${list.map((c) => `<a class="cchip" href="afh://connector/${encodeURIComponent(c.id)}" title="${esc(c.description)}">
        <span class="clogo" style="--c:${esc(c.color || "#666")};--ink:${ink(c.color)}">${c.logo ? `<i style="--src:url('/assets/connectors/${esc(c.logo)}.svg')"></i>` : esc(c.name[0])}</span>${esc(c.name)}</a>`).join("")}</div></div>`;
    }).join("");
  } catch { conns.innerHTML = '<p class="empty">Couldn\'t load the connectors.</p>'; }
}

await load();
loadConnectors();
const deep = location.hash.slice(1);
if (deep && !["store", "connectors", "publish"].includes(deep)) open(deep);
