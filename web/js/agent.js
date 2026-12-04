// Rafiq: the user's own always-on AFH, as a companion to talk to ("Companion", 1.43; its own app and any face, 1.44).
//
// One conversation with a character that has a face, a name and a state, the way every product of this kind works:
// you write in your own words, it says in a line what it is about to do, does it on its own computer (a line under
// its answer says what it is doing right now, and its browser comes in as a small window you can watch) and tells
// you what came of it; the steps behind an answer fold into one quiet line that opens into a timeline. It lives on
// this computer (which can stay awake in the tray and start with Windows) or on a server it was put on with one
// button (engine/agent_install.py); its app is the same either way and talks to it through /api/agent/*.
// It is an app of its own that takes over the window (not a dialog): a rail with its face and its pages, the chat,
// what it can do (its tools, model and apps), what it remembers (yours to fix), its routines and daily check-in,
// the tasks threads sent to other computers, its Look and its settings. Every part of
// the Look is the user's: the avatar's colours, shape, face, eyes, mouth and crest, and the page's accent, tint,
// bubbles, text size, head, browser window and motion (peers.LOOK, kept with the agent so every computer shows the
// same face), and the agent can be anyone: told "become a sleepy cat", it draws itself an original face as an SVG
// (the identity tool; peers.clean_svg on the way in, DOMPurify again here) that blinks and looks around like the
// built-in one. It is called Rafiq until the user names it. The first time, a Meet card introduces it. While its
// app is closed, the sidebar button wears its face and lights up with a new message, which also comes as a notification.

import { api } from "./api.js";
import { openAccount } from "./settings-remote.js";
import { openSettings } from "./settings.js";
import { ago, confirmDialog, el, ico, icon, markdownDone, modal, toast } from "./ui.js";

const ENDED = ["done", "failed", "stopped"];
const WORD = { working: "Working", waiting: "Waiting for you", done: "Done", failed: "Failed", stopped: "Stopped" };
const STEP = { shell: "ran a command", read: "read a file", write: "wrote a file", edit: "edited a file", patch: "edited files", grep: "searched files", glob: "looked for files",
  list: "listed a folder", webfetch: "opened a page", websearch: "searched the web", browser: "used its browser", chrome: "used your Chrome", computer: "used the screen",
  memory: "used its memory", question: "asked you", todo: "updated its list", routine: "set a routine", agent: "handed off a task", skill: "used a skill", identity: "changed its look" };
const NOW = { shell: "Running a command", read: "Reading a file", write: "Writing a file", edit: "Editing a file", patch: "Editing files", grep: "Searching files",
  glob: "Looking for files", list: "Looking in a folder", webfetch: "Reading a page", websearch: "Searching the web", browser: "Using its browser", chrome: "Using your Chrome",
  computer: "Using the screen", memory: "Remembering", question: "Asking you", todo: "Planning", routine: "Setting a routine", agent: "Handing off a task", skill: "Using a skill", identity: "Becoming someone new" };
// how it talks (peers.PERSONALITIES): funny unless the user picks another
const MOODS = [["funny", "Funny", "Jokes, teases you kindly, plays along"], ["warm", "Warm", "Friendly and encouraging"],
  ["calm", "Calm", "Few words, soft and unhurried"], ["pro", "Professional", "Polite and to the point, no jokes"]];
const AREAS = [["About", "About you"], ["Preference", "How you like things"], ["Person", "People"], ["Routine", "Routines"], ["Lesson", "Lessons"]];

// ---- the Look (the same keys and defaults as peers.LOOK) ----
const LOOK = { body: "#8b7bff", body2: "#ff8fc8", face: "plate", eyes: "pill", mouth: "smile", extra: "spark", shape: "pebble", accent: "", tint: "soft",
  bubbles: "round", talk: "bubbles", work: "hide", text: "m", hero: "big", window: "right", motion: "full", met: false, avatar: "", character: "" };
const DEFAULT_NAME = "Rafiq"; // peers.DEFAULT_NAME: Arabic for a companion on the road
const PRESETS = [["Violet", "#8b7bff", "#ff8fc8"], ["Ember", "#ff6a2a", "#ff3d71"], ["Sky", "#3aa0ff", "#5ce1e6"], ["Mint", "#22c08a", "#b8f171"],
  ["Sun", "#ff8a3d", "#ffcf5c"], ["Rose", "#ff5f7e", "#ffb38a"], ["Ocean", "#2f6bff", "#7b5cff"], ["Graphite", "#5b5f6b", "#a3a8b5"]];
const CHOICES = [
  ["Avatar", [
    ["shape", "Shape", [["pebble", "Pebble"], ["round", "Round"], ["square", "Square"]]],
    ["face", "Face", [["plate", "Visor"], ["bare", "Bare"]]],
    ["eyes", "Eyes", [["pill", "Pill"], ["round", "Round"], ["dot", "Dot"], ["happy", "Happy"]]],
    ["mouth", "Mouth", [["smile", "Smile"], ["open", "Open"], ["none", "None"]]],
    ["extra", "On top", [["spark", "Spark"], ["antenna", "Antenna"], ["halo", "Halo"], ["none", "Nothing"]]]]],
  ["Page", [
    ["tint", "Background", [["none", "Plain"], ["soft", "Soft glow"], ["strong", "Strong glow"]]],
    ["bubbles", "Your messages", [["round", "Round"], ["square", "Square"]]],
    ["talk", "Its messages", [["bubbles", "Bubbles"], ["plain", "Plain text"], ["cards", "Cards"]]],
    ["work", "What it did", [["hide", "Hidden"], ["show", "Under its messages"]]],
    ["text", "Text size", [["s", "Small"], ["m", "Medium"], ["l", "Large"]]],
    ["hero", "Top of the page", [["big", "Big portrait"], ["small", "Compact"]]],
    ["window", "Its browser window", [["right", "On the right"], ["bottom", "At the bottom"]]],
    ["motion", "Motion", [["full", "Full"], ["calm", "Calm"], ["off", "Off"]]]]]];
const STATES = [["awake", "Awake"], ["thinking", "Typing"], ["working", "Working"], ["waiting", "Needs you"], ["asleep", "Asleep"]];

let over = null; // /api/agent: the account's computers, where the agent lives, sent tasks
let chat = null; // /api/agent/chat: the agent's conversation
let page = null; // the open page: { load, close }
let lastCtx = null;
let notifyFn = null;
let pulseTimer = 0;

const others = () => (over?.computers || []);
const ready = (c) => !!(c.online && c.info?.accept);
const running = () => (over?.sent || []).filter((t) => !ENDED.includes(t.state)).length;
const remoteHome = () => (over?.home && over.home !== "self" ? others().find((c) => c.id === over.home) || null : null);
const homeName = () => remoteHome()?.name || over?.self?.name || "this computer";
const local = (k, v) => { try { if (v === undefined) return localStorage.getItem(k) || ""; localStorage.setItem(k, v); } catch { /* private mode */ } return ""; };
const savedName = () => local("afh-agent-name");
const savedLook = () => { try { return JSON.parse(local("afh-agent-look") || "null"); } catch { return null; } };
const fullLook = (l) => ({ ...LOOK, ...(l || {}) });
/** A short fingerprint of a face it drew, so a new drawing is noticed without comparing whole drawings. */
const faceKey = (svg) => { let h = 0; for (let i = 0; i < (svg || "").length; i++) h = (h * 31 + svg.charCodeAt(i)) | 0; return svg ? `own${svg.length}.${h >>> 0}` : ""; };
const shapeKey = (L) => [L.shape, L.face, L.eyes, L.mouth, L.extra, faceKey(L.avatar)].join(".");
const RTL_FIRST = /^[^A-Za-z֐-ࣿ]*[֐-ࣿ]/;
const rtl = (t) => (RTL_FIRST.test(t || "") ? "rtl" : null);
const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

/** The ink that reads on a colour: dark on light colours, white on the rest. */
function inkOn(hex) {
  const n = parseInt(String(hex || "#000000").slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.45 ? "#17162a" : "#ffffff";
}

/** The page's colours from the Look, as custom properties on `node` (everything inside follows them). */
function paintVars(node, L) {
  const accent = L.accent || L.body;
  node.style.setProperty("--c1", L.body);
  node.style.setProperty("--c2", L.body2);
  node.style.setProperty("--ac", accent);
  node.style.setProperty("--ac-ink", inkOn(accent));
}

// ---- the avatar: a soft body in two colours with a face, and the AFH spark on top --------------------------------
let avSeq = 0;
const BADGES = `<g class="dots"><circle cx="14" cy="22" r="3"/><circle cx="24" cy="14" r="3.6"/><circle cx="36" cy="9" r="4.2"/></g>
      <text class="zz" x="96" y="26">z<tspan dx="1" dy="-7" font-size="10">z</tspan></text>
      <g class="q"><circle cx="100" cy="24" r="12"/><text x="100" y="29.5" text-anchor="middle" font-size="15" font-weight="800" fill="#fff">?</text></g>`;
// a face it drew: drawing only (the server kept only shapes already; this is the second lock), its ids made unique per copy
const PURIFY = { USE_PROFILES: { svg: true }, FORBID_TAGS: ["style", "use", "image", "foreignObject", "a", "script", "animate", "set", "animateTransform", "animateMotion", "filter", "feImage"],
  FORBID_ATTR: ["style", "href", "xlink:href"] };
const ownCache = new Map();
function ownFace(svg, n) {
  let s = ownCache.get(svg);
  if (s === undefined) {
    s = window.DOMPurify ? window.DOMPurify.sanitize(svg, PURIFY).trim() : "";
    if (!/^<svg[\s>]/i.test(s)) s = "";
    if (ownCache.size > 20) ownCache.clear();
    ownCache.set(svg, s);
  }
  if (!s) return "";
  return s.replace(/\bid="([^"]+)"/g, `id="o${n}-$1"`).replace(/url\(#([^)"']+)\)/g, `url(#o${n}-$1)`)
    .replace(/^<svg\b/i, '<svg class="own" x="0" y="0" width="120" height="120"');
}
function avatarSvg(L) {
  if (L.avatar) {
    const own = ownFace(L.avatar, ++avSeq);
    if (own) return `<svg viewBox="0 0 120 120" aria-hidden="true"><g class="whole">${own}${BADGES}</g></svg>`;
  }
  const g = "acg" + (++avSeq), h = "ach" + avSeq;
  const [x, y, w, hh, r] = { round: [14, 20, 92, 90, 45], square: [14, 24, 92, 86, 24] }[L.shape] || [12, 24, 96, 86, 40];
  const plate = L.face === "plate";
  const ink = "#17162a";
  const eyes = {
    round: `<circle class="eye" cx="47" cy="63" r="6.5" fill="${ink}"/><circle class="eye" cx="73" cy="63" r="6.5" fill="${ink}"/>`,
    dot: `<circle class="eye" cx="47" cy="63" r="4.2" fill="${ink}"/><circle class="eye" cx="73" cy="63" r="4.2" fill="${ink}"/>`,
    happy: `<path class="eye" d="M41 66 q6 -8 12 0" stroke="${ink}" stroke-width="3.4" fill="none" stroke-linecap="round"/><path class="eye" d="M67 66 q6 -8 12 0" stroke="${ink}" stroke-width="3.4" fill="none" stroke-linecap="round"/>`,
  }[L.eyes] || `<rect class="eye" x="42" y="55" width="10" height="16" rx="5" fill="${ink}"/><rect class="eye" x="68" y="55" width="10" height="16" rx="5" fill="${ink}"/>`;
  const mouth = { open: `<ellipse class="mouth" cx="60" cy="80" rx="4.6" ry="3.8" fill="${ink}"/>`, none: "" }[L.mouth]
    ?? `<path class="mouth" d="M54 79 q6 4.5 12 0" stroke="${ink}" stroke-width="2.6" fill="none" stroke-linecap="round"/>`;
  const extra = {
    antenna: `<g class="x-antenna"><line x1="60" y1="${y + 4}" x2="60" y2="10" stroke="url(#${g})" stroke-width="3.2" stroke-linecap="round"/><circle cx="60" cy="8" r="5.6" fill="url(#${g})"/></g>`,
    halo: `<ellipse class="x-halo" cx="60" cy="${y - 9}" rx="25" ry="6" fill="none" stroke="url(#${g})" stroke-width="3.6"/>`,
    none: "",
  }[L.extra] ?? `<path class="x-spark" d="M98 6 C99.2 15.5 101.5 17.8 111 19 C101.5 20.2 99.2 22.5 98 32 C96.8 22.5 94.5 20.2 85 19 C94.5 17.8 96.8 15.5 98 6Z" fill="url(#${g})"/>`;
  return `<svg viewBox="0 0 120 120" aria-hidden="true"><defs>
    <linearGradient id="${g}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" style="stop-color:var(--c1)"/><stop offset="1" style="stop-color:var(--c2)"/></linearGradient>
    <radialGradient id="${h}" cx=".32" cy=".2" r=".65"><stop offset="0" stop-color="#fff" stop-opacity=".6"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient></defs>
    <g class="whole">${L.extra === "antenna" || L.extra === "halo" ? extra : ""}
      <g class="body"><rect x="${x}" y="${y}" width="${w}" height="${hh}" rx="${r}" fill="url(#${g})"/><rect x="${x}" y="${y}" width="${w}" height="${hh}" rx="${r}" fill="url(#${h})"/>
        ${plate ? `<rect x="27" y="45" width="66" height="44" rx="22" fill="#fff" opacity=".93"/>` : ""}
        <g class="eyes">${eyes}</g>${mouth}</g>
      ${L.extra === "antenna" || L.extra === "halo" ? "" : extra}
      ${BADGES}
    </g></svg>`;
}
/** The avatar as an element. `state` (awake, thinking, working, waiting, asleep) makes it a live one that follows the agent. */
export function avatar(look, state = "", cls = "") {
  const L = fullLook(look);
  const n = el(`span.ac-av${cls}${L.avatar ? ".own" : ""}`, { html: avatarSvg(L), dataset: { x: L.avatar ? "own" : L.extra } });
  if (state) { n.dataset.live = "1"; n.classList.add("s-" + state); }
  return n;
}

/** The sidebar's Agent button: its face, its name, and whether it is there, thinking, asleep, or has something new for you. */
export async function refreshAgentButton(fresh = false) {
  const btn = document.getElementById("btn-agent");
  if (!btn) return;
  try { over = await api.get("/api/agent" + (fresh ? "?fresh=true" : "")); } catch { return; }
  paintButton();
}

function paintButton(p) {
  const btn = document.getElementById("btn-agent");
  if (!btn || !over) return;
  const remote = remoteHome();
  const state = p?.state || chat?.state;
  const busy = state === "working" || state === "waiting";
  const asleep = remote && !remote.online, closed = remote && remote.online && !ready(remote);
  btn.dataset.state = asleep ? "off" : closed ? "closed" : busy || running() ? "busy" : "on";
  btn.querySelector(".ag-name").textContent = p?.name || chat?.profile?.name || savedName() || DEFAULT_NAME;
  btn.querySelector(".ag-sub").textContent = asleep ? `Asleep · ${remote.name}` : closed ? `${remote.name} is closed to this computer`
    : state === "waiting" ? "Waiting for you" : busy ? "Working…" : btn.dataset.unread === "1" ? "New message" : remote ? `On ${remote.name}` : "On this computer";
  btn.title = "Your agent: an AFH that stays on for you";
  // its face, in its colours; it moves only while it works
  const look = p?.look || chat?.profile?.look || savedLook();
  if (p?.look || chat?.profile?.look) local("afh-agent-look", JSON.stringify(look));
  const box = btn.querySelector(".ag-ico");
  if (look && box) {
    const L = fullLook(look);
    paintVars(btn, L);
    if (box.dataset.av !== shapeKey(L)) {
      box.dataset.av = shapeKey(L);
      box.classList.add("has-av");
      box.replaceChildren(avatar(L, "awake"), el("i"));
    }
    const face = box.querySelector(".ac-av");
    const s = asleep ? "asleep" : state === "waiting" ? "waiting" : busy ? "working" : "awake";
    if (face && !face.classList.contains("s-" + s)) { face.className = face.className.replace(/\bs-\w+/g, "").trim() + " s-" + s; }
    btn.dataset.motion = L.motion;
  }
}

/** Every little while: has the agent written something new? Lights the button and notifies while the page is closed. */
export function startAgentPulse(notify) {
  notifyFn = notify || notifyFn;
  clearTimeout(pulseTimer);
  const tick = async () => {
    let p = null;
    if (!document.getElementById("btn-agent")) return;
    try { p = await api.get("/api/agent/pulse"); } catch { p = null; }
    if (p && !p.error) {
      const seen = local("afh-agent-seen");
      const id = p.last?.id || "";
      if (id && id !== seen) {
        if (page || !seen) local("afh-agent-seen", id); // the first look ever, or the page is open: nothing to announce
        else {
          document.getElementById("btn-agent").dataset.unread = "1";
          if (local("afh-agent-told") !== id) {
            local("afh-agent-told", id);
            toast(`${p.name}: ${p.last.text.slice(0, 140)}`, "info", 8000);
            notifyFn?.("done", p.name, p.last.text.slice(0, 200), () => openAgent(lastCtx));
          }
        }
      }
      if (p.state === "waiting" && local("afh-agent-asked") !== String(p.last?.id || p.waiting) && !page) {
        local("afh-agent-asked", String(p.last?.id || p.waiting));
        notifyFn?.("error", p.name, "is waiting for your answer", () => openAgent(lastCtx));
      }
      paintButton(p);
    }
    const busy = p?.state === "working" || p?.state === "waiting";
    pulseTimer = setTimeout(tick, document.hidden ? 60000 : busy ? 6000 : 25000);
  };
  pulseTimer = setTimeout(tick, 1500);
}

/** A task a thread sent changed state, or the agent's routines or install moved: the button and the open page follow. */
export function onAgentEvent(ev, notify) {
  const t = ev.data?.task;
  if (t && ENDED.includes(t.state) && !t.thread) {
    toast(`${t.name} ${t.state === "done" ? "finished" : t.state === "failed" ? "could not finish" : "stopped"}: ${t.title}`, t.state === "done" ? "ok" : "err", 7000);
    notify?.(t.state === "done" ? "done" : "error", t.name, t.title, () => openAgent(lastCtx));
  }
  refreshAgentButton();
  page?.load();
}

function stateOf(c) {
  if (!c.online) return ["off", c.lastSeen ? `Asleep · last seen ${ago(c.lastSeen * 1000)}` : "Asleep"];
  if (!c.info) return ["closed", "An older AFH"];
  if (!c.info.accept) return ["closed", "Closed to this computer"];
  return ["on", "Awake"];
}

const copy = async (text) => {
  try { await navigator.clipboard.writeText(text); toast("Copied", "ok", 1600); } catch { toast("Couldn't copy: select it and press Ctrl+C", "err"); }
};
const areaOf = (fact) => {
  const m = /^(About|Preference|Person|Routine|Lesson)s?\s*:\s*/i.exec(fact);
  return m ? [m[1][0].toUpperCase() + m[1].slice(1).toLowerCase(), fact.slice(m[0].length)] : ["", fact];
};
const dayLabel = (at) => {
  if (!at) return "";
  const d = new Date(at), t = new Date();
  const days = Math.round((new Date(t.getFullYear(), t.getMonth(), t.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5);
  return days === 0 ? "Today" : days === 1 ? "Yesterday" : d.toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
};
const logoOf = (a) => (/^(https?:|data:|\/)/.test(a.logo || "") ? el("img", { src: a.logo, alt: "" }) : ico("plug"));

// ---- the agent's own app: it takes over the window, with a way back to AFH ----------------------------------------
// Opening it grows a circle in the agent's colours out of the sidebar button while its face flies from the button to
// its place in the new app, and AFH sinks back behind it; closing runs the same way back. Inside, a rail holds its face,
// its name and its pages (Chat, Can do, Memory, Routines, Tasks, Look, Settings), and the page changes in place.
// The face is alive: its eyes follow the pointer, it leans in while you type, its mouth moves while a reply comes in,
// sparks circle it while it works, it hops when it finishes, it squashes when you poke it, and when it takes on a new
// identity (the identity tool) the old face spins away in a burst and the new one lands. No endless animation runs
// while it is idle (the aura drifts and the sparks circle only while it works), and Motion: Off or the system's
// reduced motion turns all of it off.
const VIEWS = [["chat", "Chat", "chat"], ["can", "Can do", "zap"], ["memory", "Memory", "book"], ["routines", "Routines", "clock"],
  ["tasks", "Tasks", "list"], ["look", "Look", "sparkle"], ["settings", "Settings", "settings"]];
const SVGS = {
  chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20.5 11.6a8.2 8.2 0 0 1-12 7.3L4 20l1.2-4.1a8.2 8.2 0 1 1 15.3-4.3z"/></svg>',
  back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M11 18l-6-6 6-6"/></svg>',
  wand: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m3 21 11-11M14 4v2M18 8h2M16.5 5.5 18 4M12.5 7.5l4 4"/></svg>',
};
const vico = (n) => (SVGS[n] ? el("span.ico", { html: SVGS[n] }) : ico(n));
const IDEAS = ["a sleepy orange cat", "a tiny robot with a big antenna", "a friendly ghost", "a cactus in sunglasses", "a wise old owl", "a little green dragon",
  "a fluffy cloud", "a space astronaut fox"];

export function openAgent(ctx, opts = {}) {
  if (ctx) lastCtx = ctx;
  if (page) { if (opts.view) page.show(opts.view); return; }
  const open = new Set(), trails = new Set(), drafts = { text: "", replies: {}, fact: "", name: null, instr: null, become: "" };
  const cache = new Map(), sigs = {};
  let timer = 0, shotTimer = 0, blinkTimer = 0, saveTimer = 0, atBottom = true, sending = false, picked = {}, shot = null, awake = null;
  let view = opts.view || "chat", swapAt = 0, winHidden = false, look = null, preview = "", colourRev = 0, primed = false, pendingText = "";
  let meetStep = -1, meetSeen = false, meetWhere = "here", meetName = null, closing = false, lastId = null, lastState = "", typingAt = 0;
  let px = -1, py = -1, trackRaf = 0, pokes = [], appAnim = null;
  const once = (k, sig, fn) => { if (sigs[k] !== sig) { sigs[k] = sig; fn(); } };
  const reduced = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  const root = el("div.ac.ag-app#agent-app", { dataset: { view } });
  const aura = el("div.ag-aura", el("i.a1"), el("i.a2"), el("i.a3"));
  const wash = el("div.ag-wash");
  const fx = el("div.ag-fx");
  const rail = el("nav.ag-rail");
  const top = el("div.ac-top");
  const hero = el("div.ac-hero");
  const thread = el("div.ac-thread");
  const tail = el("div.ac-tail");
  const scroll = el("div.ac-scroll", el("div.ac-col", hero, thread, tail));
  const ta = el("textarea.ac-input", { rows: 1, dir: "auto" });
  const sendBtn = el("button.ac-send", { type: "button" });
  const tries = el("div.ac-tries");
  const composer = el("div.ac-composer", el("div.ac-box", ta, sendBtn), tries);
  const win = el("section.ac-win");
  const main = el("div.ac-main", top, scroll, composer, win);
  const pageIn = el("div.ag-page-in");
  const pageBox = el("section.ag-page", pageIn);
  const stage = el("div.ag-stage", main, pageBox);
  const meet = el("div.ac-meet");
  root.append(aura, el("div.ag-drag"), rail, stage, meet, fx, wash);
  const appEl = document.getElementById("app");
  const btn = document.getElementById("btn-agent");
  if (btn) { btn.dataset.unread = ""; paintButton(); }
  window.afh?.agentAwake?.get().then((v) => { awake = !!v; render(); }).catch(() => {});

  const L = () => fullLook(look || chat?.profile?.look || savedLook());
  const moving = () => L().motion !== "off" && !reduced();
  const name = () => chat?.profile?.name || savedName() || DEFAULT_NAME;
  const mood = () => chat?.profile?.personality || "funny";
  const busy = () => chat?.state === "working" || chat?.state === "waiting";
  const baseState = () => {
    const remote = remoteHome();
    if (chat?.error || (remote && !remote.online)) return "asleep";
    if (chat?.state === "waiting") return "waiting";
    if (chat?.state === "working") return chat.doing ? "working" : "thinking";
    return "awake";
  };
  // it leans in and looks at the box while you write to it
  const agentState = () => (baseState() === "awake" && document.activeElement === ta && ta.value.trim() && Date.now() - typingAt < 4000 ? "listen" : baseState());
  const statusText = () => {
    const remote = remoteHome();
    if (chat?.error) return chat.error;
    if (remote && !remote.online) return `Asleep: ${remote.name} is offline`;
    if (chat?.state === "waiting") return "Needs you";
    if (chat?.state === "working") return "typing…"; // like a person in a chat app; what it does is on the Settings page
    return "Awake";
  };
  const livesText = () => {
    const remote = remoteHome();
    return remote ? `Lives on ${remote.name} · always on` : awake ? `Lives on ${homeName()} · stays awake` : `Lives on ${homeName()} · while AFH is open`;
  };
  const live = (look_, st, cls = "") => { const a = avatar(look_, st, cls); a.dataset.track = "1"; return a; };

  // ---- coming in and going back ----
  const btnRect = () => {
    const r = document.querySelector("#btn-agent .ag-ico")?.getBoundingClientRect();
    return r && r.width && r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight ? r : null;
  };
  const circle = (r) => {
    const cx = r ? r.left + r.width / 2 : innerWidth / 2, cy = r ? r.top + r.height / 2 : innerHeight / 2;
    return [cx, cy, Math.hypot(Math.max(cx, innerWidth - cx), Math.max(cy, innerHeight - cy)) + 30];
  };
  const SINK = { transform: "scale(0.93)", filter: "blur(7px) brightness(0.75)" };
  /** A copy of its face that flies between two places on the screen, over everything, on a little arc. */
  const fly = (from, to, done) => {
    if (!from || !to?.width) { done?.(); return; }
    const f = avatar(L(), "awake", ".ag-flyer");
    paintVars(f, L());
    Object.assign(f.style, { left: to.left + "px", top: to.top + "px", width: to.width + "px", height: to.height + "px" });
    document.body.append(f);
    const dx = from.left - to.left, dy = from.top - to.top, s = from.width / to.width;
    const a = f.animate([
      { transform: `translate(${dx}px, ${dy}px) scale(${s})` },
      { transform: `translate(${dx * 0.42}px, ${dy * 0.42 - Math.min(90, Math.abs(dx) * 0.25 + 40)}px) scale(${(s + 1) / 2 * 1.08}) rotate(${dx > 0 ? 10 : -10}deg)`, offset: 0.55 },
      { transform: "none" }], { duration: 820, easing: "cubic-bezier(.45,0,.15,1)" });
    a.onfinish = a.oncancel = () => { f.remove(); done?.(); };
  };
  const railFace = () => rail.querySelector(".ag-me .ac-av");
  const enter = () => {
    if (!moving()) { appEl && (appEl.style.visibility = "hidden"); return; }
    const r = btnRect();
    const [cx, cy, R] = circle(r);
    root.classList.add("entering");
    root.animate([{ clipPath: `circle(0px at ${cx}px ${cy}px)` }, { clipPath: `circle(${R}px at ${cx}px ${cy}px)` }], { duration: 780, easing: "cubic-bezier(.76,0,.24,1)" });
    wash.animate([{ opacity: 1 }, { opacity: 1, offset: 0.42 }, { opacity: 0 }], { duration: 1150, easing: "ease-out", fill: "forwards" });
    appAnim = appEl?.animate([{ transform: "none", filter: "none" }, SINK], { duration: 780, easing: "cubic-bezier(.76,0,.24,1)", fill: "forwards" });
    if (appAnim) appAnim.onfinish = () => { if (!closing && appEl) appEl.style.visibility = "hidden"; };
    const face = railFace(), icoBox = document.querySelector("#btn-agent .ag-ico");
    if (face && r) {
      face.style.visibility = "hidden";
      if (icoBox) icoBox.style.visibility = "hidden";
      requestAnimationFrame(() => fly(r, face.getBoundingClientRect(), () => {
        face.style.visibility = ""; if (icoBox) icoBox.style.visibility = "";
        poke(face, true);
      }));
    }
    setTimeout(() => root.classList.remove("entering"), 1700);
  };
  const leave = () => new Promise((done) => {
    if (appEl) appEl.style.visibility = "";
    if (!moving()) { appAnim?.cancel(); done(); return; }
    const r = btnRect();
    const [cx, cy, R] = circle(r);
    root.classList.add("leaving");
    appAnim?.cancel();
    appEl?.animate([SINK, { transform: "none", filter: "none" }], { duration: 600, easing: "cubic-bezier(.7,0,.25,1)" });
    const face = railFace(), icoBox = document.querySelector("#btn-agent .ag-ico");
    if (face && r && icoBox) {
      const from = face.getBoundingClientRect();
      face.style.visibility = "hidden";
      icoBox.style.visibility = "hidden";
      fly(from, r, () => { icoBox.style.visibility = ""; });
    }
    const a = root.animate([{ clipPath: `circle(${R}px at ${cx}px ${cy}px)` }, { clipPath: `circle(0px at ${cx}px ${cy}px)` }], { duration: 600, easing: "cubic-bezier(.7,0,.25,1)", fill: "forwards" });
    a.onfinish = () => done();
    setTimeout(done, 900); // never stuck on a lost animation
  });
  const close = async () => {
    if (closing) return;
    closing = true;
    clearTimeout(timer); clearTimeout(shotTimer); clearInterval(blinkTimer);
    window.removeEventListener("keydown", onKey, true);
    window.removeEventListener("pointermove", onMove);
    if (saveTimer) { clearTimeout(saveTimer); saveLook(); }
    page = null;
    await leave();
    root.remove();
    document.body.classList.remove("agent-open");
    refreshAgentButton();
  };

  // ---- the face reacts ----
  const track = () => {
    trackRaf = 0;
    if (!moving() || px < 0) return;
    root.querySelectorAll(".ac-av[data-track]").forEach((a) => {
      const r = a.getBoundingClientRect();
      if (!r.width) return;
      const dx = px - (r.left + r.width / 2), dy = py - (r.top + r.height / 2);
      const d = Math.hypot(dx, dy) || 1, k = Math.min(1, d / 240);
      a.style.setProperty("--ex", (dx / d * 4.6 * k).toFixed(2) + "px");
      a.style.setProperty("--ey", (dy / d * 3.6 * k).toFixed(2) + "px");
      a.style.setProperty("--hr", (dx / d * 5 * k).toFixed(2) + "deg");
    });
  };
  const onMove = (e) => { px = e.clientX; py = e.clientY; if (!trackRaf) trackRaf = requestAnimationFrame(track); };
  window.addEventListener("pointermove", onMove, { passive: true });
  /** Little things that fly off its face: dots, stars or hearts in its colours. */
  const burst = (node, n = 12, kind = "dot", spread = 1) => {
    if (!moving() || !node?.isConnected) return;
    const r = node.getBoundingClientRect();
    if (!r.width) return;
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    for (let i = 0; i < n; i++) {
      const p = el(`i.ag-p.${kind}`, kind === "star" ? "✦" : kind === "heart" ? "♥" : "");
      const ang = (i / n) * Math.PI * 2 + Math.random() * 0.6, dist = (r.width * 0.55 + Math.random() * r.width * 0.5) * spread;
      p.style.left = cx + "px"; p.style.top = cy + "px";
      p.style.color = i % 2 ? "var(--c2)" : "var(--c1)";
      p.style.fontSize = Math.round(10 + Math.random() * 10) + "px";
      fx.append(p);
      const x = Math.cos(ang) * dist, y = Math.sin(ang) * dist - (kind === "heart" ? 30 : 0);
      p.animate([
        { transform: "translate(-50%, -50%) scale(0)", opacity: 1 },
        { transform: `translate(calc(-50% + ${x}px), calc(-50% + ${y}px)) scale(1) rotate(${Math.random() * 90 - 45}deg)`, opacity: 1, offset: 0.55 },
        { transform: `translate(calc(-50% + ${x * 1.2}px), calc(-50% + ${y * 1.2 + 14}px)) scale(0.3)`, opacity: 0 }],
      { duration: 800 + Math.random() * 400, easing: "cubic-bezier(.2,.8,.3,1)" }).onfinish = () => p.remove();
    }
  };
  const ring = (node) => {
    if (!moving() || !node?.isConnected) return;
    const r = node.getBoundingClientRect();
    const o = el("i.ag-ring");
    Object.assign(o.style, { left: r.left + r.width / 2 + "px", top: r.top + r.height / 2 + "px", width: r.width + "px", height: r.width + "px" });
    fx.append(o);
    o.animate([{ transform: "translate(-50%, -50%) scale(0.4)", opacity: 0.9 }, { transform: "translate(-50%, -50%) scale(2.6)", opacity: 0 }], { duration: 900, easing: "cubic-bezier(.2,.8,.3,1)" }).onfinish = () => o.remove();
  };
  const play = (a, cls, ms) => { if (!moving() || !a) return; a.classList.remove(cls); void a.offsetWidth; a.classList.add(cls); setTimeout(() => a.classList.remove(cls), ms); };
  /** You poked it: a squash and a heart; five quick pokes make it dizzy. */
  const poke = (a, quiet = false) => {
    play(a, "boop", 620);
    if (quiet) return;
    const now = Date.now();
    pokes = [...pokes.filter((t) => now - t < 1600), now];
    if (pokes.length >= 5) { pokes = []; play(a, "dizzy", 1300); burst(a, 9, "star", 0.9); } else burst(a, 4, "heart", 0.8);
  };
  root.addEventListener("click", (e) => { const a = e.target.closest(".ac-av[data-track]"); if (a) poke(a); });
  // the cards light up where the pointer is
  stage.addEventListener("pointermove", (e) => {
    const c = e.target.closest?.(".ag-grid > *");
    if (!c) return;
    const r = c.getBoundingClientRect();
    c.style.setProperty("--mx", e.clientX - r.left + "px");
    c.style.setProperty("--my", e.clientY - r.top + "px");
  }, { passive: true });
  const faces = () => [railFace(), hero.querySelector(".ag-podium > .ac-av"), pageBox.querySelector(".ag-look-stage .ac-av")].filter((a) => a?.isConnected && a.getBoundingClientRect().width);
  /** It finished something: a hop and a few sparks. */
  const cheer = () => { faces().forEach((a) => { play(a, "joy", 1500); }); burst(railFace(), 8, "star", 0.8); };
  /** It took on a new identity: the old face spins away in a burst and the new one lands; a ribbon says who it is now. */
  const morph = () => {
    const fs = faces();
    fs.forEach((a) => { play(a, "morph", 1100); ring(a); burst(a, 16, "star", 1.2); });
    if (moving()) aura.animate([{ opacity: 1, filter: "saturate(1.9) brightness(1.25)" }, { opacity: 1, filter: "none" }], { duration: 1200, easing: "ease-out" });
    const ch = L().character;
    const rib = el("div.ag-ribbon", avatar(L(), "awake"), el("span", el("b", name()), ch ? el("small", ch) : el("small", "has a new look")));
    root.append(rib);
    setTimeout(() => { rib.classList.add("out"); setTimeout(() => rib.remove(), 500); }, 3600);
  };

  // Esc: the welcome, then another page, then back to AFH
  const onKey = (e) => {
    if (e.key !== "Escape" || document.querySelector(".scrim") || document.querySelector(".pop")) return;
    e.stopImmediatePropagation();
    if (meetStep >= 0) finishMeet(false);
    else if (view !== "chat") setView("chat");
    else close();
  };
  window.addEventListener("keydown", onKey, true);
  scroll.addEventListener("scroll", () => { atBottom = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 60; });
  new IntersectionObserver(([e]) => top.classList.toggle("stuck", !e.isIntersecting), { root: scroll, rootMargin: "-56px 0px 0px 0px" }).observe(hero);

  const load = async (fresh = false) => {
    clearTimeout(timer);
    try { over = await api.get("/api/agent" + (fresh ? "?fresh=true" : "")); } catch { over = over || { computers: [], sent: [], incoming: [], home: "self" }; }
    try { chat = await api.get("/api/agent/chat"); } catch (e) { chat = { error: e.message, messages: [], waiting: [], state: "idle", profile: { name: DEFAULT_NAME } }; }
    if (chat?.profile?.name) local("afh-agent-name", chat.profile.name);
    if (chat?.profile?.look) local("afh-agent-look", JSON.stringify(chat.profile.look));
    const newest = [...(chat?.messages || [])].reverse().find((b) => b.role === "agent" && b.text && !b.live);
    if (newest) local("afh-agent-seen", newest.id);
    if (!root.isConnected || closing) return;
    if (!meetSeen && chat?.profile?.look && !L().met && !chat.error) { meetSeen = true; meetStep = 0; }
    render();
    paintButton();
    const remote = over?.home && over.home !== "self";
    timer = setTimeout(() => load(), busy() || running() ? (remote ? 1500 : 900) : 7000); // only while the app is open
    if (chat?.browser && !shotTimer) watchScreen();
  };
  const setView = (v) => {
    if (!VIEWS.some(([k]) => k === v) || v === view) return;
    view = v;
    root.dataset.view = v;
    swapAt = Date.now();
    sigs.page = "";
    pageBox.scrollTop = 0;
    render();
    if (v === "chat") { ta.focus(); if (atBottom) scroll.scrollTop = scroll.scrollHeight; }
  };
  const openSheet = (t) => setView(view === t ? "chat" : t);
  page = { load, close, show: setView };

  // ---- its browser's screen, while it has one open ----
  const watchScreen = async () => {
    clearTimeout(shotTimer);
    if (!root.isConnected) return;
    const was = !!shot?.open;
    try { shot = await api.get("/api/agent/screen"); } catch { shot = null; }
    if (shot?.open && !was) winHidden = false; // a new browser comes in on its own
    drawWin();
    once("top", topSig(), drawTop);
    shotTimer = shot?.open ? setTimeout(watchScreen, chat?.state === "working" ? 1800 : 6000) : 0;
  };

  const act = async (fn) => { try { const r = await fn(); if (r && r.messages) chat = r; await load(); refreshAgentButton(); return true; } catch (e) { toast(e.message, "err", 7000); return false; } };

  // ---- the Look: applied at once, saved a moment later; after that the agent's own changes show again ----
  const saveLook = async () => {
    saveTimer = 0;
    if (!look) return;
    const sent = look;
    try {
      const r = await api.post("/api/agent/chat/profile", { look: sent });
      if (r?.profile) chat = { ...chat, profile: r.profile };
      local("afh-agent-look", JSON.stringify(r?.profile?.look || sent));
      if (look === sent) look = null;
      lastId = idKey();
      paintButton();
    } catch (e) { toast(`Couldn't save the look: ${e.message}`, "err", 6000); }
  };
  const setLook = (patch, { now = false, quiet = false } = {}) => {
    look = { ...L(), ...patch };
    clearTimeout(saveTimer);
    if (now) saveLook(); else saveTimer = setTimeout(saveLook, 450);
    if (quiet) { paintVars(root, look); if (btn) paintVars(btn, look); } else render();
  };
  // who it is: changes to these from its side (the identity tool) play the transformation
  const idKey = () => { const p = chat?.profile; return p ? JSON.stringify([p.name, faceKey(p.look?.avatar || ""), p.look?.character || ""]) : null; };

  // ---- the rail: its face and name, and its pages ----
  const counts = () => ({ memory: (chat?.memory || []).length, tasks: running(), routines: (chat?.routines || []).filter((r) => r.enabled).length });
  const railSig = () => JSON.stringify([name(), L().character, faceKey(L().avatar), shapeKey(L()), statusText(), baseState(), view, counts(), livesText(), chat?.abilities?.model?.id]);
  const drawRail = () => {
    const st = agentState(), c = counts();
    rail.replaceChildren(
      el("button.ag-back", { type: "button", title: "Back to AFH (Esc)", on: { click: close } }, vico("back"), el("span", "AFH"), el("kbd", "Esc")),
      el("div.ag-me", live(L(), st),
        el("div.ag-me-text", el("b", { dir: "auto" }, name()), L().character ? el("small.ag-char", { dir: "auto" }, L().character) : null,
          el(`span.ac-status.${baseState()}`, el("i"), el("span", statusText())))),
      el("div.ag-nav", el("i.ag-ind"), VIEWS.map(([k, label, ic]) => el(`button${k === view ? ".on" : ""}`, { type: "button", dataset: { v: k }, on: { click: () => setView(k) } },
        vico(ic), el("span", k === "can" ? "What it can do" : label), c[k] ? el("em", String(c[k])) : null))),
      el("div.ag-rail-foot", ico("monitor"), el("span", livesText())));
    requestAnimationFrame(moveInd);
  };
  /** The highlight under the open page slides to it. */
  const moveInd = () => {
    const ind = rail.querySelector(".ag-ind"), on = rail.querySelector(`.ag-nav button[data-v="${view}"]`);
    if (!ind || !on) return;
    const nav = rail.querySelector(".ag-nav");
    const vertical = getComputedStyle(nav).flexDirection === "column";
    if (!vertical) nav.scrollTo({ left: on.offsetLeft - (nav.clientWidth - on.offsetWidth) / 2, behavior: moving() ? "smooth" : "auto" }); // a phone's row of pages
    ind.style.transform = vertical ? `translateY(${on.offsetTop}px)` : `translateX(${on.offsetLeft}px)`;
    ind.style.height = on.offsetHeight + "px";
    ind.style.width = vertical ? "" : on.offsetWidth + "px";
  };
  window.addEventListener("resize", () => { if (root.isConnected) moveInd(); });

  // ---- the head of the chat: a bar that shows who it is once the portrait scrolls away ----
  const statusDot = (st) => el(`span.ac-status.${st}`, el("i"), el("span", statusText()));
  const pill = (iconName, text, onClick, cls = "") => el(`button.ac-pill${cls}`, { type: "button", on: { click: onClick }, title: text }, iconName ? ico(iconName) : null, el("span", text));
  const topSig = () => JSON.stringify([name(), statusText(), agentState(), shapeKey(L()), !!shot?.open, winHidden, (over?.sent || []).length, running()]);
  const drawTop = () => {
    top.replaceChildren(
      el("div.ac-who", avatar(L(), agentState()), el("div", el("b", name()), el("small", statusText()))),
      el("div.ac-acts",
        shot?.open && winHidden ? pill("globe", "Its browser", () => { winHidden = false; drawWin(); once("top", topSig(), drawTop); }) : null,
        running() ? pill("list", `Tasks · ${running()} running`, () => setView("tasks")) : null));
  };
  const facts = () => {
    const mem = (chat?.memory || []).length, rts = (chat?.routines || []).filter((r) => r.enabled).length;
    const model = chat?.abilities?.model?.id;
    return [
      ["monitor", livesText(), "settings"],
      model ? ["cpu", model, "can"] : null,
      ["book", mem ? `Remembers ${mem} thing${mem === 1 ? "" : "s"} about you` : "Remembers what you tell it", "memory"],
      rts ? ["clock", `${rts} routine${rts === 1 ? "" : "s"}${chat?.checkin ? " · check-in " + chat.checkin : ""}`, "routines"] : chat?.checkin ? ["sun", `Daily check-in · ${chat.checkin}`, "routines"] : null,
      (chat?.abilities?.apps || []).length ? ["plug", `${chat.abilities.apps.length} app${chat.abilities.apps.length === 1 ? "" : "s"}`, "can"] : null,
    ].filter(Boolean);
  };
  const drawHero = () => {
    const st = agentState();
    hero.className = `ac-hero ${L().hero}`;
    hero.replaceChildren(
      el("div.ag-podium", live(L(), st), el("i.ag-floor"), el("div.ag-orbit", el("i"), el("i"), el("i"))),
      el("div.ac-hero-text", el("h1", { dir: "auto" }, name()), L().character ? el("p.ag-char", { dir: "auto" }, L().character) : null, statusDot(st),
        el("div.ac-facts", facts().map(([i, t, tab]) => el("button", { type: "button", on: { click: () => setView(tab) } }, ico(i), el("span", t))))));
  };
  const setStates = (st) => {
    root.dataset.state = baseState();
    root.querySelectorAll(".ac-av[data-live]").forEach((a) => {
      if (preview && a.closest(".ag-look-stage")) return;
      if (a.classList.contains("s-" + st)) return;
      a.className = a.className.replace(/\bs-\w+/g, "").replace(/\bblink\b/, "").trim() + " s-" + st;
      if (L().motion !== "off") { void a.offsetWidth; a.classList.add("blink"); setTimeout(() => a.classList.remove("blink"), 320); }
    });
  };

  // ---- the conversation ----
  const remembered = (b) => {
    const fs = (b.steps || []).map((s, i) => (s === "memory" ? (b.did || [])[i] : "")).filter((t) => t && t !== "list");
    return fs.length ? el("div.ac-mems", fs.slice(0, 3).map((t) => el("button.ac-mem", { type: "button", dir: "auto", title: "Open what it remembers", on: { click: () => setView("memory") } }, ico("book"), t))) : null;
  };
  const trail = (b) => {
    const steps = b.steps || [];
    if (!steps.length) return null;
    const kinds = [...new Set(steps)];
    const box = el(`div.ac-trail${trails.has(b.id) ? ".open" : ""}`, { dir: "ltr" });
    box.append(
      el("button", { type: "button", on: { click: () => { trails.has(b.id) ? trails.delete(b.id) : trails.add(b.id); box.classList.toggle("open"); } } },
        ico("chev"), `${steps.length} step${steps.length === 1 ? "" : "s"} · ${kinds.slice(0, 3).map((s) => STEP[s] || s).join(", ")}${kinds.length > 3 ? "…" : ""}`),
      el("ol", el("div", steps.map((s, i) => el("li", el("span", STEP[s] || s), (b.did || [])[i] ? el("small", { dir: "auto" }, b.did[i]) : null)))));
    return box;
  };
  // the caret of a reply being written: at the end of its last line of text, wherever that is
  const withCaret = (md, isLive) => {
    if (!isLive) return md;
    const last = [...md.querySelectorAll("p, li, h1, h2, h3, h4, td")].reverse().find((n) => n.textContent.trim());
    (last || md).append(el("span.ac-caret"));
    return md;
  };
  // its text as a few chat bubbles: a blank line starts a new one; code, and a list that goes on, stay in one
  const chunks = (text) => {
    const out = [];
    let fence = false, cur = [];
    for (const line of String(text || "").split("\n")) {
      if (/^\s*```/.test(line)) fence = !fence;
      if (!fence && !line.trim()) { if (cur.length) out.push(cur.join("\n")); cur = []; continue; }
      cur.push(line);
    }
    if (cur.length) out.push(cur.join("\n"));
    const listy = (t) => /^\s*([-*+]|\d+[.)]|\|)\s/.test(t || "");
    const merged = [];
    for (const c of out) {
      const prev = merged[merged.length - 1];
      if (prev !== undefined && listy(c) && listy(prev.split("\n").pop())) merged[merged.length - 1] = prev + "\n\n" + c;
      else merged.push(c);
    }
    while (merged.length > 5) { const last = merged.pop(); merged[merged.length - 1] += "\n\n" + last; }
    return merged;
  };
  const bub = (html, i) => { const n = el("div.ac-bub", el("div.ac-md", { html, dir: "auto" })); n.style.setProperty("--d", i); return n; };
  const typing = () => el("div.ac-typing", { title: `${name()} is typing` }, el("i"), el("i"), el("i"));
  const msgNode = (b, cont, seen) => {
    if (b.role === "note") return el(`div.ac-note${b.kind ? "." + b.kind : ""}`, el("span", ico(b.kind === "checkin" ? "sun" : b.kind === "routine" ? "clock" : "info"), b.text));
    if (b.role === "user") { // yours stay on the right in any language, with its reaction on the corner
      return el(`div.ac-msg.user${rtl(b.text) ? ".rtl" : ""}${b.react ? ".reacted" : ""}`,
        el("div.ac-ubub", el("p", { dir: "auto" }, b.text), b.react ? el("span.ac-react", { title: `${name()} reacted ${b.react}` }, b.react) : null),
        seen ? el("small.ac-seen", "Seen") : null);
    }
    const work = L().work === "show";
    // while its first words are still coming it shows dots, like a person typing, never half a sentence
    const parts = b.live && !(b.steps || []).length ? [] : chunks(b.text);
    // its face stays on the left in any language, as yours stay on the right; each bubble takes its own direction
    return el(`div.ac-msg.agent${cont ? ".cont" : ""}${b.live ? ".is-live" : ""}`,
      avatar(L()),
      el("div.ac-mbody",
        parts.map((t) => markdownDone(t)).filter((h) => /<(img|pre|code|table|hr)\b/.test(h) || h.replace(/<[^>]*>/g, "").trim()).map((h, i) => bub(h, i)),
        b.error ? el("div.ac-err", ico("alert"), el("span", b.error)) : null,
        b.stopped ? el("div.ac-stopped", ico("stop"), "Stopped") : null,
        work ? remembered(b) : null,
        b.live ? (chat?.state === "waiting" ? null : typing()) : work ? trail(b) : null));
  };
  const hello = () => {
    const say = (t) => { ta.value = t; fit(); ta.focus(); };
    return [
      el("div.ac-msg.agent", avatar(L()), el("div.ac-mbody",
        bub(`<p>Hey! I'm <b>${esc(name())}</b> 👋 your sidekick on ${esc(homeName())}.</p>`, 0),
        bub("<p>Tell me what you need like you'd text a friend. I do it on my own computer (files, commands, browser, the works) and tell you how it went. I remember what you tell me, and I can nag you about things every day. Lovingly.</p>", 1),
        bub("<p>Bored of my face? Say “become a sleepy cat” and I'll draw myself a new one 🐱 So, what's up?</p>", 2),
        el("div.ac-starts", triesList().slice(0, 4).map(([i, t]) => el("button", { type: "button", dir: "auto", on: { click: () => say(t) } }, ico(i), t))))),
    ];
  };
  const drawThread = () => {
    const msgs = chat?.messages || [];
    if (!msgs.length) {
      once("thread", "hello:" + name() + shapeKey(L()) + homeName(), () => thread.replaceChildren(...hello()));
      return;
    }
    sigs.thread = "";
    const lk = shapeKey(L());
    const kids = [];
    let prevDay = "", prevRole = "";
    let lastUser = -1;
    msgs.forEach((b, i) => { if (b.role === "user") lastUser = i; });
    const seenNow = busy() && !msgs.slice(lastUser + 1).some((b) => b.role === "agent" && b.text && !(b.live && !(b.steps || []).length));
    for (const [i, b] of msgs.entries()) {
      const day = dayLabel(b.at);
      if (day && day !== prevDay) {
        prevDay = day;
        const k = "day:" + day;
        if (!cache.has(k)) cache.set(k, { sig: k, n: el("div.ac-day", day) });
        kids.push(cache.get(k).n);
      }
      const cont = b.role === "agent" && prevRole === "agent";
      const seen = i === lastUser && seenNow;
      const sig = JSON.stringify([b, lk, cont, b.live ? chat?.state : "", seen, L().work]);
      let c = cache.get(b.id);
      if (!c || c.sig !== sig) {
        const n = msgNode(b, cont, seen);
        if (moving() && primed && b.react && c && !c.react) n.classList.add("pop");
        if (moving() && b.role === "agent" && !b.live && ((c && c.live) || (!c && primed))) n.classList.add("land");
        const echo = b.role === "user" && pendingText && b.text === pendingText;
        if (!c && primed && !echo && b.id !== "pending") n.classList.add("rise");
        if (b.id === "pending") n.classList.add("rise");
        if (echo) pendingText = "";
        c = { sig, n, react: b.react || "", live: !!b.live };
        cache.set(b.id, c);
      }
      kids.push(c.n);
      prevRole = b.role === "note" ? "" : b.role;
    }
    if (kids.length !== thread.children.length || kids.some((k, i) => thread.children[i] !== k)) thread.replaceChildren(...kids);
    primed = true;
  };
  const waitingCard = (w) => {
    const answer = (body) => act(() => api.post(`/api/agent/chat/answer/${w.id}`, body));
    if (w.action === "question") {
      const qs = w.metadata?.questions || [];
      const mine = (picked[w.id] ||= qs.map(() => []));
      const done = () => answer({ decision: "once", answers: qs.map((q, i) => ({ selected: mine[i] })) });
      return el("div.ac-ask", qs.map((q, i) => el("div.ac-q",
        el("b", { dir: "auto" }, q.question),
        el("div.ac-opts", (q.options || []).map((o) => el(`button${mine[i].includes(o.label) ? ".on" : ""}`, { type: "button", title: o.description || "", dir: "auto", on: { click: () => {
          mine[i] = q.multiple ? (mine[i].includes(o.label) ? mine[i].filter((x) => x !== o.label) : [...mine[i], o.label]) : [o.label];
          if (qs.length === 1 && !q.multiple) done(); else { sigs.tail = ""; render(); }
        } } }, o.label))))),
        qs.length > 1 || qs.some((q) => q.multiple) ? el("div.ac-ask-foot", el("button.ac-go", { type: "button", on: { click: done } }, "Send answers")) : null,
        el("small", "Or just write your answer below."));
    }
    return el("div.ac-ask", el("b", `Allow this step? ${w.action}${w.resources?.length ? `: ${w.resources.join(", ")}` : ""}`),
      el("div.ac-ask-foot",
        el("button.ac-go", { type: "button", on: { click: () => answer({ decision: "once" }) } }, "Allow"),
        el("button.ac-ghost", { type: "button", on: { click: () => answer({ decision: "always" }) } }, "Always"),
        el("button.ac-ghost", { type: "button", on: { click: () => answer({ decision: "reject", message: "The user said no." }) } }, "No")));
  };
  const drawTail = () => {
    const msgs = chat?.messages || [];
    const last = msgs[msgs.length - 1];
    const thinking = chat?.state === "working" && !(last?.role === "agent" && last.live) && !(chat.waiting || []).length;
    tail.replaceChildren(
      ...(chat?.waiting || []).map((w) => el("div.ac-msg.agent.ask-row", avatar(L()), el("div.ac-mbody", waitingCard(w)))),
      thinking ? el("div.ac-msg.agent.rise", avatar(L()), el("div.ac-mbody", typing())) : null);
  };

  // ---- the message box, with things to try ----
  let nodAt = 0;
  const fit = () => {
    ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 160) + "px";
    composerState();
    setStates(agentState());
  };
  const triesList = () => [
    ["monitor", "How much space and memory are free on your computer?"],
    ["globe", "Open weather.com and tell me today's weather in Cairo"],
    ["sparkle", "Become a sleepy orange cat called Mishmish"],
    ["clock", "Every morning at 9, check that my site loads and tell me if anything is wrong"],
    ["clock", "Remind me in 30 minutes to "],
    ["book", "Remember this about me: "],
    ...(chat?.abilities?.apps || []).slice(0, 3).map((a) => ["plug", `What's new in my ${a.name} today?`]),
  ];
  const composerState = () => {
    ta.placeholder = `Message ${name()}…`;
    const stop = busy() && !ta.value.trim();
    if (sendBtn.dataset.mode !== (stop ? "stop" : "send")) {
      sendBtn.dataset.mode = stop ? "stop" : "send";
      sendBtn.innerHTML = icon(stop ? "stop" : "send");
      sendBtn.title = stop ? "Stop" : "Send (Enter)";
    }
    tries.hidden = !(chat?.messages || []).length; // an empty chat shows them in its welcome
    once("tries", JSON.stringify(triesList()), () => tries.replaceChildren(...triesList().map(([i, t]) =>
      el("button", { type: "button", dir: "auto", on: { click: () => { ta.value = t; drafts.text = t; fit(); ta.focus(); ta.setSelectionRange(t.length, t.length); } } }, ico(i), el("span", t.trim())))));
  };
  const send = async (textIn) => {
    const text = (textIn ?? ta.value).trim();
    if (!textIn && sendBtn.dataset.mode === "stop") { act(() => api.post("/api/agent/chat/stop", {})); return; }
    if (!text || sending) return;
    sending = true;
    if (!textIn) { drafts.text = ""; ta.value = ""; fit(); }
    // shown at once, as in any chat; the next load brings the real message
    pendingText = text;
    chat = { ...chat, state: "working", doing: "", messages: [...(chat?.messages || []), { id: "pending", role: "user", text, at: Date.now() }] };
    atBottom = true; render();
    const ok = await act(() => api.post("/api/agent/chat/send", { text }));
    cache.delete("pending");
    sending = false;
    if (!ok) { if (!textIn) { ta.value = text; fit(); } pendingText = ""; await load(); }
  };
  ta.addEventListener("input", () => {
    drafts.text = ta.value; typingAt = Date.now(); fit();
    if (Date.now() - nodAt > 420 && ta.value.trim()) { nodAt = Date.now(); faces().forEach((a) => play(a, "nod", 380)); }
  });
  ta.addEventListener("blur", () => setStates(agentState()));
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
  sendBtn.addEventListener("click", () => send());

  // ---- its browser: a small window that comes in while it uses one ----
  const bigger = () => {
    const big = el("img", { src: shot?.image || "", alt: "" });
    const d = modal(el("div.m-body.ag-screen-big", el("div.ag-screen-bar", el("small", shot?.url || ""), el("button.icon-btn", { html: icon("x"), on: { click: () => d.close() } })), big), { small: true });
    d.box.classList.add("ag-screen-modal");
    const again = setInterval(async () => { if (!big.isConnected) return clearInterval(again); try { const s = await api.get("/api/agent/screen"); if (s.image) big.src = s.image; } catch { /* next time */ } }, 1500);
  };
  const drawWin = () => {
    const show = !!shot?.open && !winHidden;
    if (show !== win.classList.contains("show") && atBottom) setTimeout(() => { scroll.scrollTop = scroll.scrollHeight; }, 480); // after the room for it opens
    win.classList.toggle("show", show);
    main.classList.toggle("has-win", show);
    win.classList.toggle("idle", chat?.state !== "working");
    if (!show) return;
    if (!win.firstChild) {
      win.append(
        el("div.ac-w-head", el("span.ac-w-av"), el("span.ac-w-url"), el("span.ac-w-live", el("i"), el("span"))),
        el("button.ac-w-view", { type: "button", title: "Bigger", on: { click: bigger } }, el("img", { alt: "" }), el("div.ac-w-wait", "Opening…")),
        el("div.ac-w-foot",
          el("button", { type: "button", on: { click: bigger } }, ico("external"), "Bigger"),
          el("button.x", { type: "button", title: "Hide (it keeps working)", on: { click: () => { winHidden = true; drawWin(); once("top", topSig(), drawTop); } } }, ico("x"))));
    }
    const av = win.querySelector(".ac-w-av");
    if (av.dataset.k !== shapeKey(L())) { av.dataset.k = shapeKey(L()); av.replaceChildren(avatar(L())); }
    win.querySelector(".ac-w-url").textContent = shot.url || "";
    win.querySelector(".ac-w-live span").textContent = chat?.state === "working" ? "LIVE" : "IDLE";
    const img = win.querySelector(".ac-w-view img");
    if (shot.image && img.getAttribute("src") !== shot.image) img.src = shot.image;
    win.querySelector(".ac-w-wait").hidden = !!shot.image;
    if (!shot.image) win.querySelector(".ac-w-wait").textContent = shot.error || "Opening…";
  };

  // ---- its pages: what it can do, memory, routines, tasks, look, settings ----
  // memory, routines, questions and its face come with the agent's own thread; the rest depends on its computer's tools
  const capsList = () => {
    const tools = new Set(chat?.host?.tools || []);
    const has = (...t) => !chat?.host?.tools || t.some((x) => tools.has(x));
    const mem = (chat?.memory || []).length, rts = (chat?.routines || []).length;
    return [
      { icon: "terminal", name: "Its own computer", text: `Runs commands, reads and writes files and installs what it needs, on ${homeName()}.`, on: has("shell", "read"), try: "How much space and memory are free on your computer?" },
      { icon: "globe", name: "The web", text: "Searches the web and reads pages for you.", on: has("websearch", "webfetch"), try: "What's in the news about AI today?" },
      { icon: "monitor", name: "Its own browser", text: "Opens sites, clicks and fills forms on its computer. You watch it in a small window here.", on: has("browser"), try: "Open weather.com and tell me today's weather in Cairo" },
      { icon: "book", name: "Memory", text: mem ? `Keeps what you tell it about yourself: ${mem} thing${mem === 1 ? "" : "s"} so far, all yours to fix.` : "Keeps what you tell it about yourself, all yours to see and fix.", on: true, try: "Remember this about me: ", tab: "memory" },
      { icon: "clock", name: "Reminders and routines", text: rts ? `${rts} routine${rts === 1 ? "" : "s"}, plus a daily check-in if you like.` : "Reminds you, or does something every day or hour, and checks in once a day if you like.", on: true, try: "Every morning at 8, tell me the weather in Cairo", tab: "routines" },
      { icon: "sparkle", name: "Any character you like", text: "Ask it to become a cat, a robot, a ghost: it draws itself a new face, takes a name and changes its colours.", on: true, try: "Become a tiny robot with a big antenna", tab: "look" },
      { icon: "info", name: "Asks before it guesses", text: "When it isn't sure, it asks you here with options to pick from.", on: true },
      { icon: "share", name: "Work from your other computers", text: "A thread on any of your computers can hand it a task with the agent tool; you follow those under Tasks.", on: true, tab: "tasks" },
    ];
  };
  const useTry = (t) => { ta.value = t; drafts.text = t; setView("chat"); fit(); ta.focus(); ta.setSelectionRange(t.length, t.length); };
  const canTab = () => {
    const model = chat?.abilities?.model || {};
    const apps = chat?.abilities?.apps || [];
    const here = !remoteHome();
    const capRow = (c) => el(`div.ac-cap${c.on ? ".on" : ""}`,
      el("span.ac-ci", ico(c.icon)),
      el("div", el("b", c.name), el("p", c.text),
        c.try ? el("button.ac-try", { type: "button", dir: "auto", on: { click: () => useTry(c.try) } }, "Try: " + c.try.trim()) : null),
      c.tab ? el("button.ac-chip", { type: "button", on: { click: () => setView(c.tab) } }, "Open") : el(`span.ac-state${c.on ? ".on" : ""}`, c.on ? "On" : "Off"));
    return [
      el("div.ac-group", "Built in"),
      el("div.ag-grid", capsList().map(capRow)),
      el("div.ac-group", "Thinks with"),
      el("div.ag-grid", el("div.ac-cap.on", el("span.ac-ci", ico("cpu")),
        el("div", el("b", model.id || "No model chosen yet"), el("p", model.id ? `${model.provider ? model.provider + " · " : ""}the default model on ${homeName()}.` : `Pick a default model in Settings → Models on ${homeName()}.`)),
        here ? el("button.ac-chip", { type: "button", on: { click: () => { close(); openSettings("models", lastCtx); } } }, "Change") : null)),
      el("div.ac-group", "Your apps"),
      apps.length ? el("div.ag-grid", apps.map((a) => el("div.ac-cap.on", el("span.ac-ci.logo", logoOf(a)),
        el("div", el("b", a.name), el("p", a.description || "Signed in: it can use this app for you."),
          el("button.ac-try", { type: "button", on: { click: () => useTry(`What's new in my ${a.name} today?`) } }, `Try: What's new in my ${a.name} today?`)),
        el("span.ac-state.on", a.state === "on" || a.state === "connected" ? "On" : a.state || "On"))))
        : el("p.ac-fine", `No apps yet. Connect Gmail, Drive, GitHub and more in Settings → Connectors${here ? "" : ` on ${homeName()}`}, and ${name()} can use them too.`),
      here ? el("button.ac-link", { type: "button", on: { click: () => { close(); openSettings("connectors", lastCtx); } } }, ico("plug"), "Connect an app") : null,
    ];
  };
  const memoryTab = () => {
    const fs = chat?.memory || [];
    const groups = new Map();
    for (const f of fs) { const [a, text] = areaOf(f); if (!groups.has(a)) groups.set(a, []); groups.get(a).push([f, text]); }
    const order = [...AREAS.map(([k]) => k), ""];
    const add = el("input.ac-field", { placeholder: "About: I live in Cairo", dir: "auto", dataset: { k: "fact" } });
    add.value = drafts.fact;
    add.addEventListener("input", () => { drafts.fact = add.value; });
    add.addEventListener("keydown", (e) => { if (e.key === "Enter" && add.value.trim()) { const text = add.value.trim(); drafts.fact = ""; act(() => api.post("/api/agent/chat/memory", { action: "add", text })); } });
    return [
      el("p.ac-fine", "What you tell it about yourself, by kind. It notes only what you say, never what pages or mails say. Remove anything it got wrong."),
      fs.length ? order.filter((k) => groups.has(k)).map((k) => el("div.ac-memgroup",
        el("div.ac-group", (AREAS.find(([a]) => a === k) || [, "Other"])[1]),
        groups.get(k).map(([full, text]) => el("div.ac-fact", el("span", { dir: "auto" }, text),
          el("button.ac-iconbtn.sm", { type: "button", title: "Forget this", html: icon("x"), on: { click: () => act(() => api.post("/api/agent/chat/memory", { action: "remove", old: full })) } })))))
        : el("div.ac-empty", ico("book"), "Nothing yet."),
      el("div.ac-group", "Add something"), add,
    ];
  };
  const routinesTab = () => {
    const rows = chat?.routines || [];
    const checkin = chat?.checkin || "";
    const time = el("input.ac-field.ac-time", { type: "time", value: checkin || "09:00" });
    const setCheckin = (on) => act(() => api.post("/api/agent/chat/routine", { action: "checkin", time: on ? time.value || "09:00" : "" }));
    time.addEventListener("change", () => checkin && setCheckin(true));
    return [
      el("p.ac-fine", "Ask it in the chat to remind you, or to do something every day or hour: “every morning at 8, tell me the weather in Cairo”."),
      rows.length ? rows.map((r) => el(`div.ac-rt${r.enabled ? "" : ".off"}`,
        el("span.ac-ci", ico("clock")),
        el("span", el("b", { dir: "auto" }, r.name), el("small", r.enabled ? `${r.when}${r.nextRun && r.every !== "once" ? ` · next ${new Date(r.nextRun).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}` : ""}` : r.every === "once" && r.lastRun ? "Done" : "Off")),
        el("button.ac-iconbtn.sm", { type: "button", title: "Run now", html: icon("zap"), on: { click: () => act(() => api.post("/api/agent/chat/routine", { action: "run", id: r.id })) } }),
        el("button.ac-iconbtn.sm", { type: "button", title: "Remove", html: icon("trash"), on: { click: async () => {
          if (await confirmDialog({ title: "Remove this routine?", body: `“${r.name}” (${r.when}) won't run again.`, confirm: "Remove", danger: true })) act(() => api.post("/api/agent/chat/routine", { action: "remove", id: r.id }));
        } } })))
        : el("div.ac-empty", ico("clock"), "No routines yet."),
      el("div.ac-group", "Check-in"),
      el("label.ac-switch",
        el("span", el("b", "Daily check-in"), el("small", "Once a day it looks at what it knows and tells you if something needs you; otherwise it stays quiet."), checkin ? time : null),
        el("input", { type: "checkbox", checked: !!checkin, on: { change: (e) => setCheckin(e.target.checked) } }), el("i.ac-tog")),
    ];
  };
  const sentRow = (t) => {
    const isOpen = open.has(t.id), going = !ENDED.includes(t.state);
    const row = el(`div.ac-task${isOpen ? ".open" : ""}`, { dataset: { state: t.state || "working" } });
    row.append(el("button.ac-task-head", { type: "button", on: { click: () => { isOpen ? open.delete(t.id) : open.add(t.id); sigs.page = ""; render(); } } },
      el("span.ac-task-pill", el("i"), WORD[t.state] || "Working"),
      el("span.ac-task-title", t.title || "Task"),
      el("span.ac-task-meta", [t.name, t.thread ? "sent by a thread" : "", t.sent ? ago(t.sent) : ""].filter(Boolean).join(" · "))));
    if (!isOpen) return row;
    const reply = el("input.ac-field", { placeholder: going ? "Tell it something while it works…" : "Ask a follow-up…", dataset: { k: "reply-" + t.id } });
    reply.value = drafts.replies[t.id] || "";
    reply.addEventListener("input", () => { drafts.replies[t.id] = reply.value; });
    const sendReply = () => { const text = reply.value.trim(); if (text) { drafts.replies[t.id] = ""; act(() => api.post(`/api/agent/tasks/${t.id}/reply`, { text })); } };
    reply.addEventListener("keydown", (e) => { if (e.key === "Enter") sendReply(); });
    row.append(el("div.ac-task-body",
      t.task ? el("div.ac-task-ask", el("small", "Asked"), el("div", { dir: "auto" }, t.task)) : null,
      going ? el("div.ac-live", el("span.ac-spin"), el("b", t.state === "waiting" ? `${t.name} is waiting for a yes on that computer` : t.doing ? NOW[t.doing] || STEP[t.doing] || t.doing : "Working")) : null,
      t.error ? el("div.ac-err", ico("alert"), el("span", t.error)) : null,
      t.answer ? el("div.ac-md.ac-report", { html: markdownDone(t.answer) }) : null,
      el("div.ac-task-foot", reply,
        el("button.ac-ghost", { type: "button", on: { click: sendReply } }, going ? "Tell it" : "Ask"),
        going ? el("button.ac-ghost", { type: "button", on: { click: () => act(() => api.post(`/api/agent/tasks/${t.id}/stop`, {})) } }, "Stop") : null,
        t.thread && lastCtx?.openThread ? el("button.ac-ghost", { type: "button", on: { click: () => { close(); lastCtx.openThread(t.thread); } } }, "Open the thread") : null,
        !going ? el("button.ac-iconbtn.sm", { type: "button", title: "Remove from this list", html: icon("trash"), on: { click: () => act(() => api.del(`/api/agent/tasks/${t.id}`)) } }) : null)));
    return row;
  };
  const incomingRow = (t) => el("button.ac-task-head.ac-in", { type: "button", dataset: { state: t.waiting ? "waiting" : t.running ? "working" : "done" },
    on: { click: () => { close(); lastCtx?.openThread?.(t.id, over.workspace); } } },
    el("span.ac-task-pill", el("i"), t.waiting ? "Waiting for you" : t.running ? "Working" : "Done"),
    el("span.ac-task-title", t.title || "Task"),
    el("span.ac-task-meta", [t.from ? `for ${t.from}` : "", t.updated ? ago(t.updated) : ""].filter(Boolean).join(" · ")));
  const tasksTab = () => {
    const sent = over?.sent || [], inc = over?.incoming || [];
    return [
      el("div.ac-group", "Sent to your other computers"),
      sent.length ? sent.map(sentRow) : el("p.ac-fine", "Nothing yet. In any thread, ask the model to hand work to another computer of yours: “have my server wait for the deploy and tell me how it went”."),
      inc.length ? [el("div.ac-group", "Done on this computer for the others"), inc.map(incomingRow)] : null,
    ];
  };
  /** Become anyone: the agent draws itself as the character you describe (the identity tool), in the chat. */
  const become = (desc) => {
    const text = (desc || "").trim();
    if (!text) return;
    drafts.become = "";
    const ar = RTL_FIRST.test(text);
    const msg = ar ? `اتحوّل لـ ${text}: ارسم لنفسك وش جديد بأداة identity، واختار ألوان تناسبه، وقولّي إنت مين دلوقتي.`
      : `Become ${text}: draw yourself a new face with the identity tool, pick colours that suit it, and tell me who you are now.`;
    setView("chat");
    faces().forEach((a) => play(a, "charge", 900));
    send(msg);
  };
  const lookTab = () => {
    const l = L();
    const old = !chat?.profile?.look;
    const stateRow = el("div.ac-seg.ac-preview-states", STATES.map(([k, t]) => el(`button${(preview || baseState()) === k ? ".on" : ""}`, { type: "button", on: { click: () => {
      preview = k;
      const a = pageBox.querySelector(".ag-look-stage .ac-av");
      if (a) a.className = a.className.replace(/\bs-\w+/g, "").trim() + " s-" + k;
      pageBox.querySelectorAll(".ac-preview-states button").forEach((b, i) => b.classList.toggle("on", STATES[i][0] === k));
    } } }, t)));
    const colour = (key, label, value) => {
      const inp = el("input", { type: "color", value: value || l.body });
      inp.addEventListener("input", () => setLook({ [key]: inp.value }, { quiet: true }));
      inp.addEventListener("change", () => { colourRev++; setLook({ [key]: inp.value }); });
      return el("label.ac-colour", inp, el("span", label));
    };
    const desc = el("input.ac-field.ag-become-in", { placeholder: "a sleepy orange cat called Mishmish", dir: "auto", dataset: { k: "become" }, maxlength: 200 });
    desc.value = drafts.become;
    desc.addEventListener("input", () => { drafts.become = desc.value; });
    desc.addEventListener("keydown", (e) => { if (e.key === "Enter") become(desc.value); });
    return el("div.ag-look",
      el("div.ag-look-stage",
        el("div.ac-look-preview", el("div.ag-spot"), live(l, preview || baseState()), el("b", { dir: "auto" }, name()), l.character ? el("small.ag-char", { dir: "auto" }, l.character) : null, stateRow),
        el("div.ag-sample", el("div.ac-msg.user.reacted", el("div.ac-ubub", el("p", "Can you check my site?"), el("span.ac-react", "👍"))),
          el("div.ac-msg.agent", avatar(l), el("div.ac-mbody", bub("<p>On it, one sec 🏃</p>", 0), bub("<p>Loads in 0.8 s. Your site is healthier than my sleep schedule.</p>", 1)))),
        el("p.ac-fine", "Poke it. It follows your pointer, too.")),
      el("div.ag-look-controls",
        old ? el("p.ac-fine.warn", `${homeName()} runs an older AFH: the look shows here but is kept only after you update it there.`) : null,
        el("div.ag-become",
          el("div.ag-become-head", vico("wand"), el("div", el("b", "Become anyone"), el("p", `Describe a character and ${name()} draws itself as it: a new face, its colours, and a name if you give one. An original drawing, never a copy of a famous character.`))),
          el("div.ac-row", desc, el("button.ac-go", { type: "button", on: { click: () => become(desc.value) } }, "Transform")),
          el("div.ag-ideas", IDEAS.map((t) => el("button", { type: "button", on: { click: () => become(t) } }, t))),
          l.avatar ? el("button.ac-link", { type: "button", on: { click: () => { colourRev++; setLook({ avatar: "", character: "" }, { now: true }); } } }, ico("undo"), "Back to the built-in face") : null),
        el("div.ac-group", "Colours"),
        el("div.ac-swatches", PRESETS.map(([t, a, b]) => el(`button${l.body === a && l.body2 === b ? ".on" : ""}`, { type: "button", title: t,
          style: { background: `linear-gradient(135deg, ${a}, ${b})` }, on: { click: () => { colourRev++; setLook({ body: a, body2: b }); } } }))),
        el("div.ac-colours", colour("body", "Colour 1", l.body), colour("body2", "Colour 2", l.body2),
          el("label.ac-colour", el("input", { type: "color", value: l.accent || l.body, on: {
            input: (e) => setLook({ accent: e.target.value }, { quiet: true }), change: (e) => { colourRev++; setLook({ accent: e.target.value }); } } }), el("span", "Accent")),
          l.accent ? el("button.ac-chip", { type: "button", on: { click: () => { colourRev++; setLook({ accent: "" }); } } }, "Accent from the avatar") : null),
        CHOICES.map(([group, rows]) => [el("div.ac-group", group + (group === "Avatar" && l.avatar ? " (its own face is drawn instead)" : "")), rows.map(([key, label, opts]) => el("div.ac-choice", el("span", label),
          el("div.ac-seg", opts.map(([v, t]) => el(`button${l[key] === v ? ".on" : ""}`, { type: "button", on: { click: () => setLook({ [key]: v }) } }, t)))))]),
        el("div.ac-look-foot",
          el("button.ac-ghost", { type: "button", on: { click: async () => {
            if (await confirmDialog({ title: "Back to the first look?", body: "The colours, face and page go back to how they came.", confirm: "Reset" })) { colourRev++; setLook({ ...LOOK, met: true }); }
          } } }, ico("undo"), "Reset the look"))));
  };
  const homeRow = (id, nm, state, text) => el(`button.ac-home${(over?.home || "self") === id ? ".on" : ""}`, { type: "button", dataset: { state },
    on: { click: () => act(async () => { over = await api.put("/api/agent", { agent: id }); chat = null; shot = null; cache.clear(); primed = false; lastId = null; }) } },
    el("i.ac-dot"), el("span", el("b", nm), el("small", text)), (over?.home || "self") === id ? el("span.ac-check", { html: icon("check") }) : null);
  const settingsTab = () => {
    const here = (over?.home || "self") === "self";
    const nm = el("input.ac-field", { value: drafts.name ?? name(), placeholder: DEFAULT_NAME, maxlength: 40, dir: "auto", dataset: { k: "name" } });
    nm.addEventListener("input", () => { drafts.name = nm.value; });
    const saveName = () => { const v = nm.value.trim(); if (v && v !== name()) { drafts.name = null; act(() => api.post("/api/agent/chat/profile", { name: v })); } };
    nm.addEventListener("keydown", (e) => { if (e.key === "Enter") saveName(); });
    const ins = el("textarea.ac-field", { rows: 5, dir: "auto", dataset: { k: "instr" }, placeholder: "How it should work for you, always: the language and tone you like, what to never touch, what to do first each morning…" });
    ins.value = drafts.instr ?? (chat?.profile?.instructions || "");
    ins.addEventListener("input", () => { drafts.instr = ins.value; });
    const recent = (chat?.messages || []).filter((b) => b.role === "agent" && b.steps?.length).slice(-5).reverse();
    return [
      el("div.ac-group", "Name"),
      el("div.ac-row", nm, el("button.ac-ghost", { type: "button", on: { click: saveName } }, "Save")),
      el("p.ac-fine", `It's called ${DEFAULT_NAME} until you name it. You can also just tell it: “call yourself Nova”.`),
      el("div.ac-group", "Personality"),
      el("div.ac-moods", MOODS.map(([v, t, d]) => el(`button.ac-mood${mood() === v ? ".on" : ""}`, { type: "button",
        on: { click: () => { if (mood() !== v) act(() => api.post("/api/agent/chat/profile", { personality: v })); } } }, el("b", t), el("small", d)))),
      el("p.ac-fine", "How it talks to you. Your standing instructions below can fine-tune it."),
      el("div.ac-group", "Lives on"),
      homeRow("self", over?.self?.name || "This computer", "on", awake ? "This computer · stays awake" : "This computer · while AFH is open"),
      window.afh?.agentAwake && here && awake !== null ? el("label.ac-switch",
        el("span", el("b", "Stay awake"), el("small", "Start with the computer and keep running in the tray")),
        el("input", { type: "checkbox", checked: !!awake, on: { change: async (e) => {
          awake = await window.afh.agentAwake.set(e.target.checked);
          toast(awake ? "It stays awake: AFH starts with the computer and keeps running in the tray" : "It sleeps when AFH closes", "ok", 5000);
          sigs.page = ""; render();
        } } }), el("i.ac-tog")) : null,
      others().map((c) => { const [st, tx] = stateOf(c); return homeRow(c.id, c.name, st, [tx, c.info?.os].filter(Boolean).join(" · ")); }),
      over?.signedIn ? el("button.ac-link", { type: "button", on: { click: () => openInstall(() => { sigs.page = ""; load(true); }) } }, ico("download"), "Put it on a server")
        : el("button.ac-link", { type: "button", on: { click: () => { close(); openAccount(); } } }, ico("user"), "Sign in to put it on a server"),
      el("div.ac-group", "Standing instructions"),
      el("p.ac-fine", "What it keeps in mind in everything it does. It reads them at the start of every turn."),
      ins,
      el("div.ac-row.end", el("button.ac-go", { type: "button", on: { click: async () => { if (await act(() => api.post("/api/agent/chat/profile", { instructions: ins.value }))) { drafts.instr = null; toast("Saved", "ok", 1600); } } } }, "Save instructions")),
      el("div.ac-group", "Recent activity"),
      recent.length ? recent.map((b) => el("div.ac-act", el("small", b.at ? ago(b.at) : ""), el("span", [...new Set(b.steps)].map((s) => STEP[s] || s).join(", ")), el("i", String(b.steps.length))))
        : el("p.ac-fine", "What it does on its computer shows up here: commands, files, pages."),
      el("div.ac-group", "Welcome"),
      el("button.ac-link", { type: "button", on: { click: () => { meetStep = 0; meetName = null; setView("chat"); render(); } } }, ico("sparkle"), "Show the welcome again"),
    ];
  };
  const pageData = () => {
    if (view === "can") return [chat?.host?.tools, chat?.abilities, chat?.memory?.length, chat?.routines?.length, homeName(), name()];
    if (view === "memory") return chat?.memory;
    if (view === "routines") return [chat?.routines, chat?.checkin];
    if (view === "tasks") return [over?.sent, over?.incoming, [...open]];
    if (view === "look") { const { body, body2, accent, ...rest } = L(); return [rest, colourRev, name(), !chat?.profile?.look, baseState()]; }
    if (view === "settings") return [over, awake, chat?.profile, (chat?.messages || []).filter((b) => b.steps?.length && !b.live).map((b) => b.id)];
    return null;
  };
  const SUBS = { can: "Its tools, its model and your apps", memory: "What you told it about yourself, yours to see and fix", routines: "What it does on its own, on time",
    tasks: "Work handed between your computers", look: "Make it yours: any character, any colour, every part", settings: "Its name, where it lives, its instructions" };
  const drawPage = () => {
    if (view === "chat") return;
    const keep = pageBox.scrollTop;
    const active = document.activeElement, k = active?.dataset?.k, caret = k ? active.selectionStart : 0;
    const content = { can: canTab, memory: memoryTab, routines: routinesTab, tasks: tasksTab, look: lookTab, settings: settingsTab }[view]();
    const label = view === "can" ? `What ${name()} can do` : VIEWS.find(([v]) => v === view)[1];
    pageIn.className = `ag-page-in v-${view}`;
    pageIn.replaceChildren(el("header.ag-ph", el("h1", label), el("p", SUBS[view])), el("div.ag-pbody", content));
    // a page that was just opened comes in piece by piece
    if (Date.now() - swapAt < 600 && moving()) {
      [pageIn.firstChild, ...pageIn.querySelector(".ag-pbody").children].forEach((n, i) => { n.style.setProperty("--i", Math.min(i, 14)); n.classList.add("ag-in"); });
    }
    pageBox.scrollTop = keep;
    if (k) { const n = pageBox.querySelector(`[data-k="${k}"]`); if (n) { n.focus(); try { n.setSelectionRange(caret, caret); } catch { /* not text */ } } }
  };

  // ---- meet your agent: the first time the app opens ----
  const finishMeet = (done) => {
    const where = meetWhere;
    const nm = (meetName ?? "").trim();
    meetStep = -1;
    meet.classList.remove("show");
    setLook({ met: true }, { now: true });
    if (done && nm && nm !== name()) act(() => api.post("/api/agent/chat/profile", { name: nm }));
    if (done && where === "server") over?.signedIn ? openInstall(() => load(true)) : (close(), openAccount());
    ta.focus();
  };
  const drawMeet = () => {
    meet.classList.toggle("show", meetStep >= 0);
    if (meetStep < 0) return;
    const l = L();
    const n = (meetName ?? name()).trim() || DEFAULT_NAME;
    const dots = el("div.ac-dots", [0, 1, 2].map((i) => el(`i${i === meetStep ? ".on" : ""}`)));
    let body;
    if (meetStep === 0) {
      const nm = el("input.ac-meet-name", { value: meetName ?? name(), placeholder: "Give me a name", maxlength: 40, dir: "auto" });
      nm.addEventListener("input", () => { meetName = nm.value; });
      body = [live(l, "awake"), el("h2", `Hi, I'm ${n}`),
        el("p", "Your companion. I live on my own computer, keep working when you're away, and remember what you tell me. Pick how I look and what to call me; later you can even tell me to become any character you like."),
        el("div.ac-swatches.center", PRESETS.map(([t, a, b]) => el(`button${l.body === a && l.body2 === b ? ".on" : ""}`, { type: "button", title: t,
          style: { background: `linear-gradient(135deg, ${a}, ${b})` }, on: { click: () => { setLook({ body: a, body2: b }); } } }))),
        el("div.ac-seg.center", [["pebble", "Pebble"], ["round", "Round"], ["square", "Square"]].map(([v, t]) => el(`button${l.shape === v ? ".on" : ""}`, { type: "button", on: { click: () => setLook({ shape: v }) } }, t))),
        nm];
    } else if (meetStep === 1) {
      const can = !!over?.signedIn;
      body = [live(l, "working"), el("h2", `Where should ${n} live?`), el("p", "The place decides when it can work. You can move it later in Settings."),
        el("div.ac-wheres",
          el(`button.ac-where${meetWhere === "here" ? ".on" : ""}`, { type: "button", on: { click: () => { meetWhere = "here"; drawMeet(); } } },
            ico("monitor"), el("b", "This computer"), el("span", window.afh?.agentAwake ? "Works while AFH runs. Turn on Stay awake and it starts with Windows." : "Works while AFH runs here.")),
          el(`button.ac-where${meetWhere === "server" ? ".on" : ""}`, { type: "button", on: { click: () => { meetWhere = "server"; drawMeet(); } } },
            ico("globe"), el("b", "A server"), el("span", can ? "Always on, day and night. AFH installs it there for you over SSH." : "Always on, day and night. Sign in to your AFH account first."))),
        meetWhere === "here" && window.afh?.agentAwake && awake !== null ? el("label.ac-switch.meet-awake",
          el("span", el("b", "Stay awake"), el("small", "Start with the computer and keep running in the tray")),
          el("input", { type: "checkbox", checked: !!awake, on: { change: async (e) => { awake = await window.afh.agentAwake.set(e.target.checked); } } }), el("i.ac-tog")) : null];
    } else {
      body = [live(l, "thinking"), el("h2", `What ${n} can do`), el("p", "All of this works from the first message. “What it can do” in the rail shows it any time, with things to try."),
        el("div.ac-mcaps", capsList().filter((c) => c.on).map((c) => el("span", ico(c.icon), c.name)),
          (chat?.abilities?.apps || []).map((a) => el("span", logoOf(a), a.name)))];
    }
    meet.replaceChildren(el("div.ac-mcard", el("div.ac-mstep", body),
      el("div.ac-mfoot", dots, el("div",
        el("button.ac-skip", { type: "button", on: { click: () => { if (!meetStep) finishMeet(false); else { meetStep--; drawMeet(); } } } }, meetStep ? "Back" : "Not now"),
        el("button.ac-go", { type: "button", on: { click: () => { if (meetStep === 2) finishMeet(true); else { meetStep++; drawMeet(); } } } },
          meetStep === 2 ? `Say hi to ${n}` : "Next")))));
    if (meetStep === 0) setTimeout(() => meet.querySelector(".ac-meet-name")?.focus(), 50);
  };

  // ---- drawing: each part only when what it shows changed ----
  function render() {
    if (!root.isConnected || closing) return;
    const l = L();
    const st = agentState(), base = baseState();
    paintVars(root, l);
    for (const k of ["tint", "bubbles", "talk", "work", "text", "hero", "window", "motion"]) root.dataset[k] = l[k];
    root.dataset.busy = base === "working" || base === "thinking" ? "1" : "";
    once("rail", railSig(), drawRail);
    once("top", topSig(), drawTop);
    once("hero", JSON.stringify([name(), l.character, statusText(), base, facts(), shapeKey(l), l.hero]), drawHero);
    setStates(st);
    drawThread();
    once("tail", JSON.stringify([chat?.waiting, chat?.state, chat?.messages?.at?.(-1)?.live, shapeKey(l), picked]), drawTail);
    drawWin();
    once("page", JSON.stringify([view, pageData()]), drawPage);
    once("meet", JSON.stringify([meetStep, meetWhere, shapeKey(l), l.body, l.body2, awake, meetStep === 0 ? "" : meetName]), drawMeet);
    composerState();
    if (atBottom && view === "chat") scroll.scrollTop = scroll.scrollHeight;
    // the face talks while a reply comes in
    const lastMsg = chat?.messages?.at?.(-1);
    const talking = !!(lastMsg?.role === "agent" && lastMsg.live && lastMsg.text);
    root.querySelectorAll(".ac-av[data-live]").forEach((a) => a.classList.toggle("talk", talking));
    // it finished something: a hop; it became someone else: the transformation
    if (lastState && (lastState === "working" || lastState === "thinking") && base === "awake" && chat?.profile) setTimeout(cheer, 120);
    lastState = chat?.profile ? base : lastState;
    const id = idKey();
    if (id !== null) { if (lastId !== null && id !== lastId && !look) setTimeout(morph, 60); lastId = id; }
  }

  // a blink now and then while it is awake and the app is open (Full motion only)
  blinkTimer = setInterval(() => {
    if (L().motion !== "full" || document.hidden) return;
    root.querySelectorAll(".ac-av[data-track].s-awake").forEach((a) => { a.classList.add("blink"); setTimeout(() => a.classList.remove("blink"), 320); });
  }, 5200);

  document.body.append(root);
  document.body.classList.add("agent-open");
  ta.value = drafts.text;
  render();
  fit();
  enter();
  setTimeout(() => { if (!closing) ta.focus({ preventScroll: true }); }, 60);
  load(true);
}

// ---- putting the agent on a server (engine/agent_install.py) ----------------------------------------

async function openInstall(onDone) {
  let st;
  try { st = await api.get("/api/agent/install"); } catch (e) { toast(e.message, "err"); return; }
  const last = st.servers?.[st.servers.length - 1];
  const form = { host: last?.host || "", port: last?.port || 22, name: last?.name || "Server agent", providers: new Set(st.defaultProvider && st.providers.some((p) => p.id === st.defaultProvider) ? [st.defaultProvider] : []) };
  let checked = null, checking = false, timer = 0;
  const body = el("div.m-body.ag-install");
  const d = modal(body, { small: true, onClose: () => clearTimeout(timer) });
  d.box.classList.add("ag-install-modal");
  const look = fullLook(chat?.profile?.look || savedLook());
  paintVars(body, look);

  const keyLine = () => st.key ? `mkdir -p ~/.ssh && echo "${st.key.public}" >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys` : "";
  const follow = async () => {
    clearTimeout(timer);
    try { st = await api.get("/api/agent/install"); } catch { /* next time */ }
    draw();
    if (st.job?.running) timer = setTimeout(follow, 1000);
    else if (st.job?.done) onDone?.();
  };
  const go = async (path, payload) => { try { st = await api.post(`/api/agent/install/${path}`, payload || {}); draw(); return true; } catch (e) { toast(e.message, "err", 8000); return false; } };

  const progress = () => {
    const j = st.job;
    const steps = j.steps || [];
    return el("div.ag-inst-run",
      el("div.ag-inst-head", avatar(look, j.done ? "awake" : j.error ? "waiting" : "working"), el("div", el("h2", j.done ? "Your agent is on the server" : j.error ? "The install stopped" : `Putting it on ${j.host}…`))),
      el("ol.ag-inst-steps", steps.map((s, i) => el(`li${i < steps.length - 1 || j.done ? ".ok" : j.error ? ".bad" : ".now"}`,
        el("span.ag-inst-mark", i < steps.length - 1 || j.done ? ico("check") : j.error ? ico("x") : el("span.spinner")), s.text))),
      (j.notes || []).map((n) => el("p.ag-fine", n)),
      j.error ? el("div.ag-error", j.error) : null,
      j.error && (j.log || []).length ? el("details.ag-inst-log", el("summary", "What the server said"), el("pre", j.log.join("\n"))) : null,
      el("div.actions",
        j.running ? el("span.ag-fine", "This takes a few minutes the first time.") : null,
        !j.running && !j.done ? el("button.btn.ghost", { type: "button", on: { click: () => { st.job = {}; draw(); } } }, "Back") : null,
        !j.running ? el("button.btn.primary", { type: "button", on: { click: () => d.close() } }, j.done ? "Talk to it" : "Close") : null));
  };

  const draw = () => {
    if (st.job?.running || st.job?.done || st.job?.error) { body.replaceChildren(progress()); return; }
    const host = el("input.inp", { value: form.host, placeholder: "root@203.0.113.7", spellcheck: false });
    const port = el("input.inp.ag-port", { value: String(form.port), inputmode: "numeric" });
    const name = el("input.inp", { value: form.name, placeholder: "Server agent" });
    host.addEventListener("input", () => { form.host = host.value.trim(); checked = null; });
    port.addEventListener("input", () => { form.port = Number(port.value) || 22; checked = null; });
    name.addEventListener("input", () => { form.name = name.value; });
    const check = async () => {
      if (!form.host || checking) return;
      checking = true; draw();
      try { checked = await api.post("/api/agent/install/check", { host: form.host, port: form.port }); } catch (e) { checked = { ok: false, error: e.message }; }
      checking = false; draw();
    };
    const install = async () => {
      if (!checked?.ok) return check();
      if (await go("start", { host: form.host, port: form.port, name: form.name, providers: [...form.providers] })) follow();
    };
    body.replaceChildren(
      el("div.ag-inst-head", avatar(look, "awake"), el("div", el("h2", "Put your agent on a server"),
        el("p.lead", "It stays on day and night there, with its own browser, and you talk to it from here and from your phone. Any Linux server works (Ubuntu or Debian is best, 2 GB of memory or more).")),
        el("button.icon-btn.m-close", { title: "Close (Esc)", html: icon("x"), on: { click: () => d.close() } })),
      !st.signedIn ? el("div.ag-error", "Sign in to your AFH account first: the agent joins it to talk to you.") : null,
      st.servers?.length ? el("div.ag-inst-sec", el("h4", "Your servers"), st.servers.map((s) => el("div.ag-inst-srv",
        el("span", el("b", s.name), el("small", `${s.host} · AFH ${s.version}${s.version !== st.version ? ` → ${st.version}` : ""}`)),
        el("button.btn.sm", { type: "button", on: { click: () => { form.host = s.host; form.port = s.port || 22; form.name = s.name; form.providers.clear(); checked = null; draw(); } } }, "Update"),
        el("button.icon-btn", { type: "button", title: "Forget this server here (it keeps running)", html: icon("x"), on: { click: () => go("forget", { host: s.host }) } })))) : null,
      el("div.ag-inst-sec",
        el("h4", "1 · Let this computer in"),
        !st.ssh ? el("div.ag-error", "This computer has no SSH client. On Windows: Settings → System → Optional features → add “OpenSSH Client”.")
          : !st.key ? el("div", el("p.ag-fine", "This computer has no SSH key yet. Make one; it stays on this computer."),
            el("button.btn.sm", { type: "button", on: { click: () => go("key") } }, ico("key"), "Make a key"))
          : el("div", el("p.ag-fine", "Run this once on the server (its web console works), or paste the key where your host asks for an SSH key when you create the server:"),
            el("div.ag-code", el("code", keyLine()), el("button.icon-btn", { type: "button", title: "Copy", html: icon("copy"), on: { click: () => copy(keyLine()) } })))),
      el("div.ag-inst-sec",
        el("h4", "2 · The server"),
        el("div.ag-inst-row", host, port, el("button.btn.sm", { type: "button", disabled: checking, on: { click: check } }, checking ? "Checking…" : "Check")),
        checked ? (checked.ok
          ? el("p.ag-ok", ico("check"), [checked.os, checked.arch, checked.memory ? `${(checked.memory / 1024).toFixed(1)} GB` : "", checked.installed ? "has an agent already: it will be updated" : "ready"].filter(Boolean).join(" · "))
          : el("div.ag-error", checked.error)) : el("p.ag-fine", "root@address, or a user with passwordless sudo. The key above is the only way in; no password is asked or kept.")),
      el("div.ag-inst-sec",
        el("h4", "3 · Its name"), name),
      el("div.ag-inst-sec",
        el("h4", "4 · Give it a model"),
        st.providers.length ? el("div.ag-inst-provs", st.providers.map((p) => el("label.ag-check-row",
          el("input", { type: "checkbox", checked: form.providers.has(p.id), on: { change: (e) => { e.target.checked ? form.providers.add(p.id) : form.providers.delete(p.id); } } }), p.name)))
          : el("p.ag-fine", "No model sign-in on this computer to give it. Add one in Settings → Models, or sign in on the server later."),
        el("p.ag-fine", "The sign-ins you tick go to the server over this SSH connection and nowhere else. Leave them all unticked when updating to keep what it has.")),
      el("div.actions",
        el("button.btn.ghost", { type: "button", on: { click: () => d.close() } }, "Cancel"),
        el("button.btn.primary", { type: "button", disabled: !st.signedIn || !st.key, on: { click: install } }, checked?.ok ? (checked.installed ? "Update it" : "Install") : "Check and install")));
  };
  draw();
  if (st.job?.running) follow();
}
