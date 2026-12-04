// Rafiq: the user's own always-on AFH, as someone to talk to (its own app since 1.44; rebuilt from nothing in 1.45).
//
// One conversation with a character that has a face, a name and a state: you write in your own words, it does the
// work on its own computer and tells you what came of it, like a person in a messenger (no steps or thinking in the
// chat). It lives on this computer (which can stay awake in the tray and start with Windows) or on a server it was
// put on with one button (engine/agent_install.py); its app is the same either way and talks to it through
// /api/agent/*.
// The app takes over the window, in three columns (web/agent.css holds the design and its rules):
//   the rail   who it is (its face, name and state), its pages, and what it runs on (its own model, where it lives)
//   the stage  the chat, or one page in its place: Abilities, Memory, Vault, Routines, Tasks, Look, Settings
//   the desk   opens on the right: what it is doing now, its browser (live), and what it did, newest first
// Its model is its own (peers: profile.model), whatever AFH's threads use. The Vault holds passwords and keys it can
// use without ever seeing them (engine/vault.py). Every part of the Look is the user's (peers.LOOK, kept with the
// agent so every computer shows the same face), and it can be anyone: told "become a sleepy cat", it draws itself an
// original face as an SVG (the identity tool; peers.clean_svg on the way in, DOMPurify again here). It is called
// Rafiq until the user names it. The first time, a welcome introduces it. While its app is closed, the sidebar button
// wears its face and lights up with a new message, which also comes as a notification.

import { api } from "./api.js";
import { openAccount } from "./settings-remote.js";
import { openSettings } from "./settings.js";
import { ago, confirmDialog, el, ico, icon, markdownDone, modal, popover, toast } from "./ui.js";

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
const LOOK = { body: "#3fcf8e", body2: "#1f9d6b", face: "plate", eyes: "pill", mouth: "smile", extra: "tuft", shape: "pebble", accent: "", tint: "soft",
  bubbles: "round", talk: "bubbles", work: "hide", text: "m", hero: "big", window: "right", motion: "full", met: false, avatar: "", character: "" };
const DEFAULT_NAME = "Rafiq"; // peers.DEFAULT_NAME: Arabic for a companion on the road
// two flat tones each: the body and the shade down its side
const PRESETS = [["Leaf", "#3fcf8e", "#1f9d6b"], ["Sky", "#5aa9ff", "#2f7de0"], ["Coral", "#ff7a59", "#e0522f"], ["Sun", "#ffc53d", "#f09a1a"],
  ["Lilac", "#a58bff", "#7b5fe0"], ["Rose", "#ff6f91", "#e04a70"], ["Sand", "#d9c7a8", "#b8a37f"], ["Graphite", "#8a8f9c", "#5b5f6b"]];
const swatch = (a, b) => `linear-gradient(135deg, ${a} 50%, ${b} 50%)`;
const CHOICES = [
  ["Face", [
    ["shape", "Shape", [["pebble", "Pebble"], ["round", "Round"], ["square", "Square"]]],
    ["face", "Visor", [["plate", "On"], ["bare", "Off"]]],
    ["eyes", "Eyes", [["pill", "Pill"], ["round", "Round"], ["dot", "Dot"], ["happy", "Happy"]]],
    ["mouth", "Mouth", [["smile", "Smile"], ["open", "Open"], ["none", "None"]]],
    ["extra", "On top", [["tuft", "Tuft"], ["antenna", "Antenna"], ["halo", "Halo"], ["none", "Nothing"]]]]],
  ["Page", [
    ["tint", "Paper", [["none", "Plain"], ["soft", "A little of its colour"], ["strong", "More"]]],
    ["bubbles", "Your messages", [["round", "Round"], ["square", "Square"]]],
    ["talk", "Its messages", [["bubbles", "Bubbles"], ["plain", "Plain text"], ["cards", "Outlined"]]],
    ["work", "What it did", [["hide", "On the desk only"], ["show", "Under its messages too"]]],
    ["text", "Text size", [["s", "Small"], ["m", "Medium"], ["l", "Large"]]],
    ["hero", "Its portrait", [["big", "Large"], ["small", "Compact"]]],
    ["motion", "Motion", [["full", "Full"], ["calm", "Calm"], ["off", "Off"]]]]]];
const STATES = [["awake", "Awake"], ["thinking", "Typing"], ["working", "Working"], ["waiting", "Waiting"], ["asleep", "Asleep"]];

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
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.36 ? "#0e1311" : "#ffffff";
}

/** The page's colours from the Look, as custom properties on `node` (everything inside follows them). */
function paintVars(node, L) {
  const accent = L.accent || L.body;
  node.style.setProperty("--c1", L.body);
  node.style.setProperty("--c2", L.body2);
  node.style.setProperty("--ac", accent);
  node.style.setProperty("--ac-ink", inkOn(accent));
}

// ---- the face: one flat shape in its colour, a second tone down one side, and a dark visor with two eyes ----
// No gradients and no shine: it has to read at 24 px beside a message and at 128 px on the Look page alike.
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
const VISOR = "#101214";
function avatarSvg(L) {
  if (L.avatar) {
    const own = ownFace(L.avatar, ++avSeq);
    if (own) return `<svg viewBox="0 0 120 120" aria-hidden="true"><g class="whole">${own}${BADGES}</g></svg>`;
  }
  const clip = "rqc" + (++avSeq);
  const [x, y, w, h, r] = { round: [14, 20, 92, 90, 45], square: [16, 26, 88, 84, 22] }[L.shape] || [12, 26, 96, 84, 38];
  const plate = L.face !== "bare";
  const fg = plate ? "#ffffff" : VISOR;
  const eyes = {
    round: `<circle class="eye" cx="47" cy="64" r="6.2" fill="${fg}"/><circle class="eye" cx="73" cy="64" r="6.2" fill="${fg}"/>`,
    dot: `<circle class="eye" cx="47" cy="64" r="4.2" fill="${fg}"/><circle class="eye" cx="73" cy="64" r="4.2" fill="${fg}"/>`,
    happy: `<path class="eye" d="M41 67 q6 -8 12 0" stroke="${fg}" stroke-width="3.6" fill="none" stroke-linecap="round"/><path class="eye" d="M67 67 q6 -8 12 0" stroke="${fg}" stroke-width="3.6" fill="none" stroke-linecap="round"/>`,
  }[L.eyes] || `<rect class="eye" x="42.5" y="56" width="9" height="16" rx="4.5" fill="${fg}"/><rect class="eye" x="68.5" y="56" width="9" height="16" rx="4.5" fill="${fg}"/>`;
  const mouth = { open: `<ellipse class="mouth" cx="60" cy="80" rx="4" ry="3.2" fill="${fg}"/>`, none: "" }[L.mouth]
    ?? `<path class="mouth" d="M55 79 q5 3.6 10 0" stroke="${fg}" stroke-width="2.6" fill="none" stroke-linecap="round"/>`;
  const extra = {
    antenna: `<g class="x-antenna"><line x1="60" y1="${y + 4}" x2="60" y2="13" stroke-width="4" stroke-linecap="round" style="stroke:var(--c1)"/><circle cx="60" cy="10" r="6" style="fill:var(--c2)"/></g>`,
    halo: `<ellipse class="x-halo" cx="60" cy="${y - 9}" rx="24" ry="6" fill="none" stroke-width="4" style="stroke:var(--c2)"/>`,
    none: "",
  }[L.extra] ?? `<path class="x-tuft" d="M58 ${y + 5} C55 ${y - 7} 61 ${y - 15} 73 ${y - 14}" fill="none" stroke-width="7" stroke-linecap="round" style="stroke:var(--c1)"/>`;
  const body = `x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}"`;
  return `<svg viewBox="0 0 120 120" aria-hidden="true"><defs><clipPath id="${clip}"><rect ${body}/></clipPath></defs>
    <g class="whole">${extra}
      <g class="body"><rect ${body} style="fill:var(--c2)"/>
        <circle cx="${x + w * 0.4}" cy="${y + h * 0.36}" r="${w * 0.57}" clip-path="url(#${clip})" style="fill:var(--c1)"/>
        ${plate ? `<rect x="27" y="47" width="66" height="42" rx="21" fill="${VISOR}"/>` : ""}
        <g class="eyes">${eyes}</g>${mouth}</g>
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
// Opening it fades the app in over AFH while its face travels in a straight line from the sidebar button to its place
// in the rail and the three columns settle one after another; closing runs the same way back. Motion is short and
// says what moved where: a marker slides to the page you pick, your message rises from the box, its bubbles land one
// after another, its reaction pops once. The face is alive: its eyes follow the pointer, it leans in while you type,
// its mouth moves while a reply comes in, it hops when it finishes, it squashes when you poke it. Nothing loops while
// it is idle, and Motion: Off or the system's reduced motion turns all of it off.
const VIEWS = [["chat", "Chat", "chat"], ["can", "Abilities", "zap"], ["memory", "Memory", "book"], ["vault", "Vault", "lock"], ["routines", "Routines", "clock"],
  ["tasks", "Tasks", "list"], ["look", "Look", "face"], ["settings", "Settings", "settings"]];
const STROKE = 'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"';
const SVGS = {
  chat: `<svg ${STROKE}><path d="M20.5 11.6a8.2 8.2 0 0 1-12 7.3L4 20l1.2-4.1a8.2 8.2 0 1 1 15.3-4.3z"/></svg>`,
  back: `<svg ${STROKE}><path d="M19 12H5M11 18l-6-6 6-6"/></svg>`,
  arrow: `<svg ${STROKE}><path d="M5 12h14M13 6l6 6-6 6"/></svg>`,
  wand: `<svg ${STROKE}><path d="m3 21 11-11M14 4v2M18 8h2M16.5 5.5 18 4M12.5 7.5l4 4"/></svg>`,
  face: `<svg ${STROKE}><rect x="3.5" y="6" width="17" height="14.5" rx="6"/><path d="M9.5 12v2.2M14.5 12v2.2M11.5 6c0-1.6.9-2.7 2.6-2.9"/></svg>`,
  desk: `<svg ${STROKE}><rect x="3" y="4.5" width="18" height="15" rx="3"/><path d="M14.5 4.5v15"/></svg>`,
};
const vico = (n) => (SVGS[n] ? el("span.ico", { html: SVGS[n] }) : ico(n));
const VAULT_KINDS = [["password", "Password", "lock"], ["login", "Login", "user"], ["key", "API key", "key"], ["card", "Card", "shield"], ["note", "Secure note", "book"]];
const IDEAS = ["a sleepy orange cat", "a tiny robot with a big antenna", "a friendly ghost", "a cactus in sunglasses", "a wise old owl", "a little green dragon",
  "a fluffy cloud", "a space astronaut fox"];

export function openAgent(ctx, opts = {}) {
  if (ctx) lastCtx = ctx;
  if (page) { if (opts.view) page.show(opts.view); return; }
  const open = new Set(), trails = new Set(), drafts = { text: "", replies: {}, fact: "", name: null, instr: null, become: "" };
  const cache = new Map(), sigs = {};
  let timer = 0, shotTimer = 0, blinkTimer = 0, saveTimer = 0, atBottom = true, sending = false, picked = {}, shot = null, awake = null;
  let view = opts.view || "chat", swapAt = 0, look = null, preview = "", colourRev = 0, primed = false, pendingText = "";
  let meetStep = -1, meetSeen = false, meetWhere = "here", meetName = null, closing = false, lastId = null, lastState = "", typingAt = 0;
  let px = -1, py = -1, trackRaf = 0, pokes = [], appAnim = null, flying = false;
  let vaultItems = null, vaultBusy = false, vaultForm = null, vaultRev = 0, sheet = null;
  // the desk opens by itself while its browser is open (deskAuto), or stays as you left it
  let deskOpen = local("afh-agent-desk") === "1" && innerWidth > 1180, deskAuto = false;
  const once = (k, sig, fn) => { if (sigs[k] !== sig) { sigs[k] = sig; fn(); } };
  const reduced = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  const root = el("div.ac.ag-app#agent-app", { dataset: { view, desk: deskOpen ? "1" : "" } });
  const rail = el("nav.rq-rail");
  const tools = el("div.rq-tools");
  const intro = el("div.rq-intro");
  const thread = el("div.ac-thread");
  const tail = el("div.ac-tail");
  const scroll = el("div.ac-scroll", el("div.ac-col", intro, thread, tail));
  const ta = el("textarea.ac-input", { rows: 1, dir: "auto" });
  const sendBtn = el("button.ac-send", { type: "button" });
  const plusBtn = el("button.ac-plus", { type: "button", title: "More", html: icon("plus") });
  const box = el("div.ac-box", plusBtn, ta, sendBtn);
  const composer = el("div.ac-composer", box,
    el("div.rq-hint", el("span", el("kbd", "Enter"), " to send"), el("span", el("kbd", "Shift"), " ", el("kbd", "Enter"), " for a new line")));
  const main = el("section.rq-chat", tools, scroll, composer);
  const pageIn = el("div.ag-page-in");
  const pageBox = el("section.ag-page", pageIn);
  const stage = el("div.rq-stage", main, pageBox);
  const desk = el("aside.rq-desk");
  const meet = el("div.ac-meet");
  root.append(el("div.ag-drag"), rail, stage, desk, meet);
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
    if (chat?.state === "working") return "typing…"; // like a person in a chat app; what it does is on the desk
    return "Awake";
  };
  const modelInfo = () => chat?.abilities?.model || {};
  const modelLabel = () => { const m = modelInfo(); return m.id ? `${m.name || m.id}${m.variant ? " · " + m.variant : ""}` : "Pick a model"; };
  const livesText = () => { const remote = remoteHome(); return remote ? `${remote.name} · always on` : `${homeName()} · ${awake ? "stays awake" : "while AFH is open"}`; };
  const live = (look_, st, cls = "") => { const a = avatar(look_, st, cls); a.dataset.track = "1"; return a; };
  const clock = (at, short) => new Date(at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", ...(short ? { hour12: false } : {}) });

  // ---- coming in and going back: the app fades over AFH while its face travels from the sidebar button to its place ----
  const btnRect = () => {
    const r = document.querySelector("#btn-agent .ag-ico")?.getBoundingClientRect();
    return r && r.width && r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight ? r : null;
  };
  const SINK = { opacity: 0, transform: "scale(0.985)" };
  const fly = (from, to, done) => {
    if (!from || !to?.width) { done?.(); return; }
    const f = avatar(L(), "awake", ".ag-flyer");
    paintVars(f, L());
    Object.assign(f.style, { left: to.left + "px", top: to.top + "px", width: to.width + "px", height: to.height + "px" });
    document.body.append(f);
    const a = f.animate([{ transform: `translate(${from.left - to.left}px, ${from.top - to.top}px) scale(${from.width / to.width})` }, { transform: "none" }],
      { duration: 380, easing: "cubic-bezier(0.2, 0.7, 0.2, 1)" });
    a.onfinish = a.oncancel = () => { f.remove(); done?.(); };
  };
  const railFace = () => rail.querySelector(".rq-id > .ac-av");
  const enter = () => {
    if (!moving()) { if (appEl) appEl.style.visibility = "hidden"; return; }
    root.classList.add("entering");
    appAnim = appEl?.animate([{ opacity: 1, transform: "none" }, SINK], { duration: 240, easing: "ease-out", fill: "forwards" });
    if (appAnim) appAnim.onfinish = () => { if (!closing && appEl) appEl.style.visibility = "hidden"; };
    const r = btnRect(), face = railFace();
    if (face && r && face.getBoundingClientRect().width) {
      flying = true; // the rail may be redrawn while it travels: the face there stays hidden until it lands
      face.style.visibility = "hidden";
      fly(r, face.getBoundingClientRect(), () => { flying = false; const f = railFace(); if (f) f.style.visibility = ""; });
    }
    setTimeout(() => root.classList.remove("entering"), 800);
  };
  const leave = () => new Promise((done) => {
    if (appEl) appEl.style.visibility = "";
    appAnim?.cancel();
    if (!moving()) { done(); return; }
    root.classList.add("leaving");
    appEl?.animate([SINK, { opacity: 1, transform: "none" }], { duration: 200, easing: "ease-out" });
    const r = btnRect(), face = railFace(), icoBox = document.querySelector("#btn-agent .ag-ico");
    const from = face?.getBoundingClientRect();
    if (r && icoBox && from?.width) {
      face.style.visibility = "hidden";
      icoBox.style.visibility = "hidden";
      fly(from, r, () => { icoBox.style.visibility = ""; });
    }
    root.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 180, easing: "ease-in", fill: "forwards" }).onfinish = () => done();
    setTimeout(done, 500); // never stuck on a lost animation
  });
  const close = async () => {
    if (closing) return;
    closing = true;
    clearTimeout(timer); clearTimeout(shotTimer); clearInterval(blinkTimer);
    window.removeEventListener("keydown", onKey, true);
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("resize", onResize);
    if (saveTimer) { clearTimeout(saveTimer); saveLook(); }
    page = null;
    await leave();
    root.remove();
    document.body.classList.remove("agent-open");
    refreshAgentButton();
  };

  // ---- the face reacts: its eyes follow the pointer, it squashes when poked, hops when it finishes ----
  const track = () => {
    trackRaf = 0;
    if (!moving() || px < 0) return;
    root.querySelectorAll(".ac-av[data-track]").forEach((a) => {
      const r = a.getBoundingClientRect();
      if (!r.width) return;
      const dx = px - (r.left + r.width / 2), dy = py - (r.top + r.height / 2);
      const d = Math.hypot(dx, dy) || 1, k = Math.min(1, d / 260);
      a.style.setProperty("--ex", (dx / d * 4.2 * k).toFixed(2) + "px");
      a.style.setProperty("--ey", (dy / d * 3.2 * k).toFixed(2) + "px");
      a.style.setProperty("--hr", (dx / d * 3.5 * k).toFixed(2) + "deg");
    });
  };
  const onMove = (e) => { px = e.clientX; py = e.clientY; if (!trackRaf) trackRaf = requestAnimationFrame(track); };
  window.addEventListener("pointermove", onMove, { passive: true });
  const play = (a, cls, ms) => { if (!moving() || !a) return; a.classList.remove(cls); void a.offsetWidth; a.classList.add(cls); setTimeout(() => a.classList.remove(cls), ms); };
  /** You poked it: a squash; five quick pokes make it dizzy. */
  const poke = (a) => {
    const now = Date.now();
    pokes = [...pokes.filter((t) => now - t < 1600), now];
    if (pokes.length >= 5) { pokes = []; play(a, "dizzy", 1150); } else play(a, "boop", 420);
  };
  root.addEventListener("click", (e) => { const a = e.target.closest(".ac-av[data-track]"); if (a) poke(a); });
  const faces = () => [railFace(), pageBox.querySelector(".ag-look-stage .ac-av")].filter((a) => a?.isConnected && a.getBoundingClientRect().width);
  const cheer = () => faces().forEach((a) => play(a, "joy", 520));
  /** It took on a new identity (the identity tool): the new face lands, and a note says who it is now. */
  const morph = () => {
    faces().forEach((a) => play(a, "morph", 720));
    const rib = el("div.ag-ribbon", avatar(L(), "awake"), el("span", el("b", { dir: "auto" }, name()), el("small", { dir: "auto" }, L().character || "has a new look")));
    root.append(rib);
    setTimeout(() => { rib.classList.add("out"); setTimeout(() => rib.remove(), 260); }, 3400);
  };

  // Esc: the picker, the welcome, a page, the desk over a narrow window, then back to AFH
  const onKey = (e) => {
    if (e.key !== "Escape" || document.querySelector(".scrim") || document.querySelector(".pop")) return;
    e.stopImmediatePropagation();
    if (sheet) closeSheet();
    else if (meetStep >= 0) finishMeet(false);
    else if (view !== "chat") setView("chat");
    else if (deskOpen && innerWidth <= 1180) toggleDesk(false);
    else close();
  };
  window.addEventListener("keydown", onKey, true);
  scroll.addEventListener("scroll", () => { atBottom = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 60; }, { passive: true });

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
    if (v === "chat") { if (innerWidth > 820) ta.focus(); if (atBottom) scroll.scrollTop = scroll.scrollHeight; }
  };
  const toggleDesk = (on = !deskOpen) => {
    deskOpen = on; deskAuto = false;
    root.dataset.desk = on ? "1" : "";
    local("afh-agent-desk", on ? "1" : "0");
    render();
  };
  page = { load, close, show: setView };

  // ---- its model: its own, whatever AFH's threads use ----
  const closeSheet = () => {
    if (!sheet) return;
    const n = sheet; sheet = null;
    n.classList.remove("show");
    setTimeout(() => n.remove(), moving() ? 240 : 0);
  };
  const pickModel = async () => {
    if (sheet) return;
    const wrap = el("div.ag-sheet-wrap", { on: { click: (e) => { if (e.target === wrap) closeSheet(); } } });
    const panel = el("div.ag-sheet");
    wrap.append(panel);
    root.append(wrap);
    sheet = wrap;
    requestAnimationFrame(() => wrap.classList.add("show"));
    let data = null, q = "", chosen = null;
    const find = el("input.ac-field.ag-sheet-find", { placeholder: "Search models", dir: "auto" });
    find.addEventListener("input", () => { q = find.value.trim().toLowerCase(); drawList(); });
    const list = el("div.ag-sheet-list");
    const save = async (ref) => {
      try {
        const r = await api.post("/api/agent/chat/model", ref);
        if (r?.messages) chat = r;
        closeSheet(); render();
        toast(`${name()} thinks with ${modelLabel()} now`, "ok", 2600);
      } catch (e) { toast(e.message, "err", 6000); }
    };
    const drawList = () => {
      if (!data) { list.replaceChildren(el("div.ag-sheet-wait", el("span.ac-spin"), `Looking at the models on ${homeName()}…`)); return; }
      const cur = data.model || {};
      const rows = data.models.filter((m) => !q || `${m.name} ${m.id} ${m.provider}`.toLowerCase().includes(q));
      if (!rows.length) { list.replaceChildren(el("p.ac-fine", data.models.length ? "Nothing matches." : `No models on ${homeName()} yet. Add a provider in AFH's Settings → Models there.`)); return; }
      const by = new Map();
      for (const m of rows) { if (!by.has(m.provider)) by.set(m.provider, []); by.get(m.provider).push(m); }
      list.replaceChildren(...[...by].map(([prov, ms]) => el("section.ag-sheet-prov", el("h4", prov),
        ms.map((m) => {
          const isCur = cur.providerID === m.providerID && cur.id === m.id;
          const isOpen = chosen ? chosen.providerID === m.providerID && chosen.id === m.id : isCur;
          return el(`div.ag-mrow${isCur ? ".cur" : ""}${isOpen && m.variants.length ? ".open" : ""}`,
            el("button.ag-mpick", { type: "button", on: { click: () => { if (m.variants.length) { chosen = m; drawList(); } else save({ providerID: m.providerID, id: m.id }); } } },
              el("span.ag-mname", el("b", m.name), m.name !== m.id ? el("small", m.id) : null),
              m.context ? el("span.ag-mctx", `${Math.round(m.context / 1000)}k`) : null,
              isCur ? el("span.ac-check", { html: icon("check") }) : null),
            isOpen && m.variants.length ? el("div.ag-efforts", el("span", "Effort"), m.variants.map((v) => el(`button${isCur && cur.variant === v ? ".on" : ""}`, { type: "button",
              on: { click: () => save({ providerID: m.providerID, id: m.id, variant: v }) } }, v))) : null);
        }))));
    };
    panel.append(
      el("header.ag-sheet-head", el("div", el("h3", `${name()}'s model`),
        el("p", `Only ${name()} uses it. AFH's threads keep the model you pick there.`)), el("button.ac-iconbtn", { type: "button", title: "Close (Esc)", html: icon("x"), on: { click: closeSheet } })),
      find, list);
    drawList();
    setTimeout(() => find.focus(), 60);
    try { data = await api.post("/api/agent/chat/models", {}); } catch (e) { data = { models: [], model: null }; toast(e.message, "err", 6000); }
    drawList();
  };

  // ---- its browser's screen, while it has one open: it shows on the desk, which opens for it ----
  const watchScreen = async () => {
    clearTimeout(shotTimer);
    if (!root.isConnected) return;
    const was = !!shot?.open;
    try { shot = await api.get("/api/agent/screen"); } catch { shot = null; }
    if (shot?.open && !was && !deskOpen && innerWidth > 820) { deskOpen = deskAuto = true; root.dataset.desk = "1"; }
    if (!shot?.open && was && deskAuto) { deskOpen = deskAuto = false; root.dataset.desk = ""; }
    once("desk", deskSig(), drawDesk);
    once("tools", toolsSig(), drawTools);
    const img = desk.querySelector(".rq-shot img");
    if (img && shot?.image && img.getAttribute("src") !== shot.image) img.src = shot.image;
    shotTimer = shot?.open ? setTimeout(watchScreen, chat?.state === "working" ? 1800 : 6000) : 0;
  };
  const bigger = () => {
    const big = el("img", { src: shot?.image || "", alt: "" });
    const d = modal(el("div.m-body.ag-screen-big", el("div.ag-screen-bar", el("small", shot?.url || ""), el("button.icon-btn", { html: icon("x"), on: { click: () => d.close() } })), big), { small: true });
    d.box.classList.add("ag-screen-modal");
    const again = setInterval(async () => { if (!big.isConnected) return clearInterval(again); try { const s = await api.get("/api/agent/screen"); if (s.image) big.src = s.image; } catch { /* next time */ } }, 1500);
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

  // ---- the rail: who it is, its pages, and what it runs on ----
  const counts = () => ({ memory: (chat?.memory || []).length, tasks: running(), routines: (chat?.routines || []).filter((r) => r.enabled).length, vault: vaultItems?.length || 0 });
  const railSig = () => JSON.stringify([name(), L().character, shapeKey(L()), statusText(), baseState(), view, counts(), livesText(), modelLabel()]);
  const drawRail = () => {
    const c = counts();
    const item = ([k, label, ic]) => el(`button${k === view ? ".on" : ""}`, { type: "button", dataset: { v: k }, on: { click: () => setView(k) } },
      vico(ic), el("span", label), c[k] ? el("em", String(c[k])) : null);
    rail.replaceChildren(
      el("button.rq-back", { type: "button", title: "Back to AFH (Esc)", on: { click: close } }, vico("back"), el("span", "AFH")),
      el("div.rq-id", live(L(), agentState()),
        el("div.rq-id-text", el("b", { dir: "auto" }, name()), el(`span.rq-status.${baseState()}`, el("i"), el("span", statusText())),
          L().character ? el("small.rq-char", { dir: "auto" }, L().character) : null)),
      el("div.rq-nav", el("i.rq-ind"), VIEWS.slice(0, 6).map(item), el("hr"), VIEWS.slice(6).map(item)),
      el("div.rq-spec",
        el("button", { type: "button", title: `The model ${name()} thinks with. Only ${name()}: AFH's threads keep their own.`, on: { click: () => pickModel() } }, el("small", "Model"), el("span", modelLabel())),
        el("div", { title: "Where it lives. Change it in Settings." }, el("small", "Lives on"), el("span", livesText()))));
    if (flying) { const f = railFace(); if (f) f.style.visibility = "hidden"; }
    moveInd(false);
  };
  /** The marker beside the open page slides to it (a line under it in a phone's row of pages). */
  const moveInd = (animate = true) => {
    const ind = rail.querySelector(".rq-ind"), on = rail.querySelector(`.rq-nav button[data-v="${view}"]`);
    if (!ind || !on) return;
    const nav = rail.querySelector(".rq-nav");
    const vertical = getComputedStyle(nav).flexDirection === "column";
    if (!vertical) nav.scrollTo({ left: on.offsetLeft - (nav.clientWidth - on.offsetWidth) / 2, behavior: animate && moving() ? "smooth" : "auto" });
    // the rail is redrawn when the page changes: start from where the marker was, so it is seen to move
    const to = vertical ? `translateY(${on.offsetTop}px)` : `translateX(${on.offsetLeft}px)`;
    ind.style.width = vertical ? "" : on.offsetWidth + "px";
    if (sigs.ind && sigs.ind !== to && moving()) {
      ind.style.transition = "none"; ind.style.transform = sigs.ind; void ind.offsetWidth; ind.style.transition = "";
    }
    ind.style.transform = sigs.ind = to;
  };
  const onResize = () => { if (root.isConnected) { sigs.ind = ""; moveInd(false); } };
  window.addEventListener("resize", onResize);

  // ---- over the chat's corner: tasks that run, and the desk's switch ----
  const toolsSig = () => JSON.stringify([deskOpen, running()]);
  const drawTools = () => tools.replaceChildren(
    running() ? el("button.rq-pill", { type: "button", on: { click: () => setView("tasks") } }, el("i"), `${running()} task${running() === 1 ? "" : "s"} running`) : null,
    el(`button.rq-tool${deskOpen ? ".on" : ""}`, { type: "button", title: deskOpen ? "Hide the desk" : `The desk: what ${name()} is doing, its browser, its activity`, html: SVGS.desk,
      on: { click: () => toggleDesk() } }));

  // ---- the desk: what it does now, its browser, and what it did, newest first ----
  const activity = () => {
    const out = [];
    for (const b of [...(chat?.messages || [])].reverse()) {
      if (b.role !== "agent" || !(b.steps || []).length) continue;
      for (let i = b.steps.length - 1; i >= 0 && out.length < 12; i--) out.push({ kind: b.steps[i], did: (b.did || [])[i] || "", at: b.at, live: !!b.live && i === b.steps.length - 1 });
      if (out.length >= 12) break;
    }
    return out;
  };
  const cap1 = (t) => (t ? t[0].toUpperCase() + t.slice(1) : "");
  const deskSig = () => JSON.stringify([deskOpen, chat?.state, chat?.doing, baseState(), activity(), !!shot?.open, !!shot?.image, shot?.url, shot?.error, name(), homeName()]);
  const drawDesk = () => {
    if (!deskOpen) return; // what it showed stays while it slides away
    const working = chat?.state === "working", base = baseState(), acts = activity();
    const now = base === "asleep" ? "Asleep" : base === "waiting" ? "Waiting for your answer" : working ? NOW[chat.doing] || "Writing to you" : "Nothing right now";
    desk.replaceChildren(el("div.rq-desk-in",
      el("header.rq-desk-head", el("b", "Desk"), el("button.ac-iconbtn.sm", { type: "button", title: "Hide the desk", html: icon("x"), on: { click: () => toggleDesk(false) } })),
      el(`section.rq-now.${base}`, el("h4", "Now"), el("b", now),
        working && acts[0]?.live && acts[0].did ? el("small", { dir: "ltr" }, acts[0].did) : null,
        working ? el("div.rq-progress", el("i")) : null),
      el("section", el("h4", "Browser", shot?.open ? el(`span.rq-live${working ? ".on" : ""}`, el("i"), working ? "Live" : "Idle") : null),
        shot?.open ? [el("button.rq-shot", { type: "button", title: "Watch it bigger", on: { click: bigger } },
          shot.image ? el("img", { src: shot.image, alt: "" }) : el("span", shot.error || "Opening…")),
        shot.url ? el("div.rq-url", { dir: "ltr" }, shot.url) : null]
          : el("p.rq-none", `Closed. When ${name()} opens a site, you watch it here.`)),
      el("section.rq-acts", el("h4", "Activity"),
        acts.length ? el("ol", acts.map((a) => el(`li${a.live ? ".live" : ""}`, el("time", a.live ? "now" : a.at ? clock(a.at, true) : ""),
          el("div", el("b", a.live ? NOW[a.kind] || cap1(STEP[a.kind] || a.kind) : cap1(STEP[a.kind] || a.kind)), a.did ? el("small", { dir: "ltr" }, a.did) : null))))
          : el("p.rq-none", `Commands, files and pages ${name()} touches on ${homeName()} are listed here.`))));
  };
  const setStates = (st) => {
    root.dataset.state = baseState();
    root.querySelectorAll(".ac-av[data-live]").forEach((a) => {
      if (preview && a.closest(".ag-look-stage")) return;
      if (a.classList.contains("s-" + st)) return;
      a.className = a.className.replace(/\bs-\w+/g, "").replace(/\bblink\b/, "").trim() + " s-" + st;
      if (L().motion !== "off") { void a.offsetWidth; a.classList.add("blink"); setTimeout(() => a.classList.remove("blink"), 260); }
    });
  };

  // ---- an empty chat: who it is, in words, and things to try ----
  const say = (t) => { ta.value = t; drafts.text = t; fit(); ta.focus(); ta.setSelectionRange(t.length, t.length); };
  const drawIntro = () => intro.replaceChildren(
    el("h1", { dir: "auto" }, `Hey, I'm ${name()}.`),
    el("p", `Tell me what you need the way you'd text a friend. I do it on my own computer, ${homeName()}, and tell you how it went.`),
    el("h4", "Try"),
    el("div.rq-try", triesList().slice(0, 4).map(([i, t]) => el("button", { type: "button", dir: "auto", on: { click: () => say(t) } },
      vico(i), el("span", t.trim()), el("span.ico.arr", { html: SVGS.arrow })))));

  // ---- the conversation ----
  const remembered = (b) => {
    const fs = (b.steps || []).map((s, i) => (s === "memory" ? (b.did || [])[i] : "")).filter((t) => t && t !== "list");
    return fs.length ? el("div.ac-mems", fs.slice(0, 3).map((t) => el("button.ac-mem", { type: "button", dir: "auto", title: "Open what it remembers", on: { click: () => setView("memory") } }, ico("book"), t))) : null;
  };
  const trail = (b) => {
    const steps = b.steps || [];
    if (!steps.length) return null;
    const kinds = [...new Set(steps)];
    const node = el(`div.ac-trail${trails.has(b.id) ? ".open" : ""}`, { dir: "ltr" });
    node.append(
      el("button", { type: "button", on: { click: () => { trails.has(b.id) ? trails.delete(b.id) : trails.add(b.id); node.classList.toggle("open"); } } },
        ico("chev"), `${steps.length} step${steps.length === 1 ? "" : "s"} · ${kinds.slice(0, 3).map((s) => STEP[s] || s).join(", ")}${kinds.length > 3 ? "…" : ""}`),
      el("ol", steps.map((s, i) => el("li", el("span", STEP[s] || s), (b.did || [])[i] ? el("small", { dir: "auto" }, b.did[i]) : null))));
    return node;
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
  const mface = () => avatar(L(), "", ".rq-mface");
  /** One message. `faced`: its small face stands beside it (the last of its messages in a row, as in any messenger). */
  const msgNode = (b, cont, seen, faced) => {
    if (b.role === "note") return el(`div.ac-note${b.kind ? "." + b.kind : ""}`, el("span", ico(b.kind === "checkin" ? "sun" : b.kind === "routine" ? "clock" : "info"), b.text));
    if (b.role === "user") {
      return el(`div.ac-msg.user${b.react ? ".reacted" : ""}`,
        el("div.ac-ubub", el("p", { dir: "auto" }, b.text), b.react ? el("span.ac-react", { title: `${name()} reacted ${b.react}` }, b.react) : null),
        seen ? el("small.ac-seen", "Seen") : null);
    }
    const work = L().work === "show";
    // while its first words are still coming it shows dots, like a person typing, never half a sentence
    const parts = (b.live && !(b.steps || []).length ? [] : chunks(b.text)).map((t) => markdownDone(t))
      .filter((h) => /<(img|pre|code|table|hr)\b/.test(h) || h.replace(/<[^>]*>/g, "").trim());
    const dots = b.live && chat?.state !== "waiting";
    const extras = [b.error ? el("div.ac-err", ico("alert"), el("span", b.error)) : null, b.stopped ? el("div.ac-stopped", ico("stop"), "Stopped") : null,
      work ? remembered(b) : null, dots ? typing() : work && !b.live ? trail(b) : null].filter(Boolean);
    if (!parts.length && !extras.length) return el("div.ac-msg.agent", { hidden: true }); // steps with no words yet: nothing to show
    return el(`div.ac-msg.agent${cont ? ".cont" : ""}${b.live ? ".is-live" : ""}${faced ? ".tail" : ""}`, mface(), el("div.ac-mbody", parts.map((h, i) => bub(h, i)), extras));
  };
  const drawThread = () => {
    const msgs = chat?.messages || [];
    const lk = shapeKey(L());
    const kids = [];
    let prevDay = "", prevRole = "", prevAt = 0, lastUser = -1;
    msgs.forEach((b, i) => { if (b.role === "user") lastUser = i; });
    const last = msgs[msgs.length - 1];
    const tailBusy = !!(chat?.waiting || []).length || (chat?.state === "working" && !(last?.role === "agent" && last.live));
    const seenNow = busy() && !msgs.slice(lastUser + 1).some((b) => b.role === "agent" && b.text && !(b.live && !(b.steps || []).length));
    for (const [i, b] of msgs.entries()) {
      const day = dayLabel(b.at);
      if (day && (day !== prevDay || (prevAt && b.at - prevAt > 45 * 60e3))) {
        prevDay = day;
        const label = `${day} ${clock(b.at)}`;
        if (!cache.has("day:" + label)) cache.set("day:" + label, { sig: label, n: el("div.ac-day", label) });
        kids.push(cache.get("day:" + label).n);
      }
      if (b.at) prevAt = b.at;
      const cont = b.role === "agent" && prevRole === "agent";
      const seen = i === lastUser && seenNow;
      const next = msgs[i + 1];
      const faced = b.role === "agent" && (next ? next.role !== "agent" : !tailBusy);
      const sig = JSON.stringify([b, lk, cont, b.live ? chat?.state : "", seen, L().work, faced]);
      let c = cache.get(b.id);
      if (!c || c.sig !== sig) {
        const n = msgNode(b, cont, seen, faced);
        if (moving() && primed && b.react && c && !c.react) n.classList.add("pop");
        if (moving() && b.role === "agent" && !b.live && ((c && c.live) || (!c && primed))) n.classList.add("land");
        const echo = b.role === "user" && pendingText && b.text === pendingText;
        if ((!c && primed && !echo && b.role !== "agent") || b.id === "pending") n.classList.add("rise");
        if (echo) pendingText = "";
        c = { sig, n, react: b.react || "", live: !!b.live };
        cache.set(b.id, c);
      }
      kids.push(c.n);
      prevRole = b.role === "note" ? "" : b.role;
    }
    if (kids.length !== thread.children.length || kids.some((k, i) => thread.children[i] !== k)) thread.replaceChildren(...kids);
    if (chat?.messages) primed = true;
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
        el("small", "Or write your answer below."));
    }
    return el("div.ac-ask", el("b", `Allow this step? ${w.action}${w.resources?.length ? `: ${w.resources.join(", ")}` : ""}`),
      el("div.ac-ask-foot",
        el("button.ac-go", { type: "button", on: { click: () => answer({ decision: "once" }) } }, "Allow"),
        el("button.ac-ghost", { type: "button", on: { click: () => answer({ decision: "always" }) } }, "Always"),
        el("button.ac-ghost", { type: "button", on: { click: () => answer({ decision: "reject", message: "The user said no." }) } }, "No")));
  };
  const drawTail = () => {
    const last = chat?.messages?.at?.(-1);
    const waits = chat?.waiting || [];
    const thinking = chat?.state === "working" && !(last?.role === "agent" && last.live) && !waits.length;
    tail.replaceChildren(
      ...waits.map((w, i) => el(`div.ac-msg.agent.rise${i === waits.length - 1 ? ".tail" : ""}`, mface(), el("div.ac-mbody", waitingCard(w)))),
      thinking ? el("div.ac-msg.agent.tail.rise", mface(), el("div.ac-mbody", typing())) : null);
  };

  // ---- the box you write in ----
  let nodAt = 0;
  const fit = () => {
    ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 160) + "px";
    composerState();
    setStates(agentState());
  };
  const triesList = () => [
    ["monitor", "How much space and memory are free on your computer?"],
    ["globe", "Open weather.com and tell me today's weather in Cairo"],
    ["face", "Become a sleepy orange cat called Mishmish"],
    ["clock", "Every morning at 9, check that my site loads and tell me if anything is wrong"],
  ];
  const composerState = () => {
    ta.placeholder = `Message ${name()}`;
    const stop = busy() && !ta.value.trim();
    if (sendBtn.dataset.mode !== (stop ? "stop" : "send")) {
      sendBtn.dataset.mode = stop ? "stop" : "send";
      sendBtn.innerHTML = icon(stop ? "stop" : "arrow-up");
      sendBtn.title = stop ? "Stop" : "Send (Enter)";
    }
    box.dataset.empty = ta.value.trim() ? "" : "1";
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
    if (Date.now() - nodAt > 420 && ta.value.trim()) { nodAt = Date.now(); faces().forEach((a) => play(a, "nod", 340)); }
  });
  ta.addEventListener("blur", () => setStates(agentState()));
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
  sendBtn.addEventListener("click", () => send());
  // the + in the box: what you do with it besides talking
  plusBtn.addEventListener("click", () => popover(plusBtn, [
    { title: "Remember something", sub: "A fact about you it keeps", icon: "book", onSelect: () => say("Remember this about me: ") },
    { title: "Remind me", sub: "In a while, or every day", icon: "clock", onSelect: () => say("Remind me in 30 minutes to ") },
    { title: "Add to its vault", sub: "A password or key it uses without seeing it", icon: "lock", onSelect: () => { setView("vault"); vaultEdit(null); } },
    { title: "Change its model", sub: modelLabel(), icon: "cpu", onSelect: () => pickModel() },
  ], { width: 280 }));

  // ---- its pages: abilities, memory, the vault, routines, tasks, look, settings ----
  // memory, routines, questions and its face come with the agent's own thread; the rest depends on its computer's tools
  const capsList = () => {
    const tools = new Set(chat?.host?.tools || []);
    const has = (...t) => !chat?.host?.tools || t.some((x) => tools.has(x));
    const mem = (chat?.memory || []).length, rts = (chat?.routines || []).length;
    return [
      { icon: "terminal", name: "Its own computer", text: `Runs commands, reads and writes files and installs what it needs, on ${homeName()}.`, on: has("shell", "read"), try: "How much space and memory are free on your computer?" },
      { icon: "globe", name: "The web", text: "Searches the web and reads pages for you.", on: has("websearch", "webfetch"), try: "What's in the news about AI today?" },
      { icon: "monitor", name: "Its own browser", text: "Opens sites, clicks and fills forms on its computer. You watch it on the desk.", on: has("browser"), try: "Open weather.com and tell me today's weather in Cairo" },
      { icon: "book", name: "Memory", text: mem ? `Keeps what you tell it about yourself: ${mem} thing${mem === 1 ? "" : "s"} so far, all yours to fix.` : "Keeps what you tell it about yourself, all yours to see and fix.", on: true, try: "Remember this about me: ", tab: "memory" },
      { icon: "clock", name: "Reminders and routines", text: rts ? `${rts} routine${rts === 1 ? "" : "s"}, plus a daily check-in if you like.` : "Reminds you, or does something every day or hour, and checks in once a day if you like.", on: true, try: "Every morning at 8, tell me the weather in Cairo", tab: "routines" },
      { icon: "face", name: "Any character you like", text: "Ask it to become a cat, a robot, a ghost: it draws itself a new face, takes a name and changes its colours.", on: true, try: "Become a tiny robot with a big antenna", tab: "look" },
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
      el("span.ac-ci", vico(c.icon)),
      el("div", el("b", c.name), el("p", c.text),
        c.try ? el("button.ac-try", { type: "button", dir: "auto", on: { click: () => useTry(c.try) } }, "Try: " + c.try.trim()) : null),
      c.tab ? el("button.ac-chip", { type: "button", on: { click: () => setView(c.tab) } }, "Open") : el(`span.rq-state${c.on ? ".on" : ""}`, c.on ? "On" : "Off"));
    return [
      el("div.ac-group", "Built in"),
      el("div.ag-grid", capsList().map(capRow)),
      el("div.ac-group", "Thinks with"),
      el("div.ag-grid", el("div.ac-cap.on", el("span.ac-ci", ico("cpu")),
        el("div", el("b", model.id ? modelLabel() : "No model chosen yet"), el("p", model.id ? `${model.providerName || model.provider} · only ${name()} uses it; AFH's threads keep their own.` : `Pick the model ${name()} thinks with.`)),
        el("button.ac-chip", { type: "button", on: { click: () => pickModel() } }, "Change"))),
      el("div.ac-group", "Your apps"),
      apps.length ? el("div.ag-grid", apps.map((a) => el("div.ac-cap.on", el("span.ac-ci.logo", logoOf(a)),
        el("div", el("b", a.name), el("p", a.description || "Signed in: it can use this app for you."),
          el("button.ac-try", { type: "button", on: { click: () => useTry(`What's new in my ${a.name} today?`) } }, `Try: What's new in my ${a.name} today?`)),
        el("span.rq-state.on", a.state === "on" || a.state === "connected" ? "On" : a.state || "On"))))
        : el("p.ac-fine", `No apps yet. Connect Gmail, Drive, GitHub and more in Settings → Connectors${here ? "" : ` on ${homeName()}`}, and ${name()} can use them too.`),
      here ? el("button.ac-link", { type: "button", on: { click: () => { close(); openSettings("connectors", lastCtx); } } }, ico("plug"), "Connect an app") : null,
    ];
  };
  const loadVault = async () => {
    if (vaultBusy) return;
    vaultBusy = true;
    try { vaultItems = (await api.post("/api/agent/chat/vault", { action: "list" })).items || []; } catch (e) { vaultItems = []; toast(e.message, "err", 6000); }
    vaultBusy = false; vaultRev++; sigs.page = ""; render();
  };
  const vaultDo = async (body, done) => {
    try { vaultItems = (await api.post("/api/agent/chat/vault", body)).items || []; done?.(); vaultRev++; sigs.page = ""; render(); return true; }
    catch (e) { toast(e.message, "err", 6000); return false; }
  };
  const vaultEdit = (item) => { vaultForm = item ? { was: item.name, label: item.label, kind: item.kind, site: item.site, user: "", value: "", ask: item.ask, hasUser: item.hasUser }
    : { label: "", kind: "password", site: "", user: "", value: "", ask: true }; vaultRev++; sigs.page = ""; render(); setTimeout(() => pageBox.querySelector('[data-k="v-label"]')?.focus(), 60); };
  const vaultFormEl = () => {
    const f = vaultForm;
    const field = (k, label, attrs = {}) => {
      const n = el(`${attrs.area ? "textarea" : "input"}.ac-field`, { dataset: { k: "v-" + k }, dir: "auto", ...attrs.at });
      n.value = f[k] || "";
      n.addEventListener("input", () => { f[k] = n.value; });
      return el("label.ag-vf", el("span", label), n);
    };
    const secret = field("value", f.kind === "note" ? "The note" : f.kind === "card" ? "Card number and details" : f.kind === "key" ? "The key" : "Password",
      { area: f.kind === "note", at: { type: f.kind === "note" ? undefined : "password", autocomplete: "new-password", spellcheck: false, placeholder: f.was ? "Leave empty to keep the one saved" : "" } });
    const eye = el("button.ac-iconbtn.sm.ag-eye", { type: "button", title: "Show", html: icon("eye"), on: { click: () => { const i = secret.querySelector("input"); if (i) i.type = i.type === "password" ? "text" : "password"; } } });
    if (f.kind !== "note") secret.append(eye);
    const save = () => {
      if (!f.label.trim()) { toast("Give it a name", "err", 3000); return; }
      vaultDo({ action: "save", was: f.was, label: f.label, name: f.was || f.label, kind: f.kind, site: f.site, user: f.user, value: f.value, ask: f.ask }, () => { vaultForm = null; toast("Saved in the vault", "ok", 2000); });
    };
    return el("div.ag-vform",
      el("div.ag-vform-head", el("b", f.was ? `Change “${f.label}”` : "A new secret"), el("button.ac-iconbtn.sm", { type: "button", title: "Cancel", html: icon("x"), on: { click: () => { vaultForm = null; vaultRev++; sigs.page = ""; render(); } } })),
      el("div.ag-kinds", VAULT_KINDS.map(([k, t, ic]) => el(`button${f.kind === k ? ".on" : ""}`, { type: "button", on: { click: () => { f.kind = k; vaultRev++; sigs.page = ""; render(); } } }, ico(ic), t))),
      el("div.ag-vgrid", field("label", "Name", { at: { placeholder: f.kind === "key" ? "OpenAI key" : "GitHub", maxlength: 60 } }),
        field("site", "Where it is used", { at: { placeholder: "github.com", spellcheck: false } })),
      f.kind === "login" ? field("user", "User name or e-mail", { at: { placeholder: f.hasUser ? "Leave empty to keep the one saved" : "", autocomplete: "off", spellcheck: false } }) : null,
      secret,
      el("label.ac-switch", el("span", el("b", "Ask me every time"), el("small", `${name()} asks before each use. Turn off for things it uses on its own, like a routine's key.`)),
        el("input", { type: "checkbox", checked: !!f.ask, on: { change: (e) => { f.ask = e.target.checked; } } }), el("i.ac-tog")),
      el("div.rq-line.end", el("button.ac-ghost", { type: "button", on: { click: () => { vaultForm = null; vaultRev++; sigs.page = ""; render(); } } }, "Cancel"),
        el("button.ac-go", { type: "button", on: { click: save } }, f.was ? "Save" : "Lock it away")));
  };
  const vaultTab = () => {
    if (vaultItems === null) { loadVault(); return [el("div.ag-sheet-wait", el("span.ac-spin"), "Opening the vault…")]; }
    const kindOf = (k) => VAULT_KINDS.find(([v]) => v === k) || VAULT_KINDS[0];
    const card = (i) => {
      const [, kt, ic] = kindOf(i.kind);
      const ref = `{{vault:${i.name}}}`;
      return el("div.ag-vcard",
        el("span.ag-vico", ico(ic)),
        el("div.ag-vtext", el("b", { dir: "auto" }, i.label), el("small", [kt, i.site, i.hasUser ? "with user name" : ""].filter(Boolean).join(" · ")),
          el("span.ag-vmeta", i.uses ? `Used ${i.uses} time${i.uses === 1 ? "" : "s"}${i.used ? " · " + ago(i.used) : ""}` : "Not used yet", i.ask ? el("em", "asks first") : null)),
        el("div.ag-vacts",
          el("button.ac-iconbtn.sm", { type: "button", title: `Copy ${ref}: write it in a message or a routine and ${name()} uses the value`, html: icon("copy"),
            on: { click: async () => { try { await navigator.clipboard.writeText(ref); toast(`Copied ${ref}`, "ok", 1800); } catch { toast(ref, "info", 4000); } } } }),
          el("button.ac-iconbtn.sm", { type: "button", title: "Change", html: icon("edit"), on: { click: () => vaultEdit(i) } }),
          el("button.ac-iconbtn.sm", { type: "button", title: "Delete", html: icon("trash"), on: { click: async () => {
            if (await confirmDialog({ title: `Delete “${i.label}”?`, body: `${name()} can't use it any more. This can't be undone.`, confirm: "Delete" })) vaultDo({ action: "remove", name: i.name });
          } } })));
    };
    return [
      el("div.ag-vhero",
        el("div", el("h3", `${name()} uses them. It never sees them.`),
          el("p", "When it needs one, it writes its name, like ", el("code", "{{vault:github}}"), `, and AFH puts the real value in for that one step, then takes it back out of what comes back. Kept encrypted on ${homeName()}.`)),
        !vaultForm ? el("button.ac-go", { type: "button", on: { click: () => vaultEdit(null) } }, ico("plus"), "Add a secret") : null),
      vaultForm ? vaultFormEl() : null,
      el("div.ac-group", vaultItems.length ? `In the vault · ${vaultItems.length}` : "In the vault"),
      vaultItems.length ? el("div.ag-vlist", vaultItems.map(card)) : el("div.ac-empty", ico("lock"), "Nothing yet. Passwords, logins and API keys you add stay here, out of the chat."),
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
      fs.length ? el("div.rq-stack", order.filter((k) => groups.has(k)).map((k) => el("div.ac-memgroup",
        el("div.ac-group", (AREAS.find(([a]) => a === k) || [, "Other"])[1]),
        groups.get(k).map(([full, text]) => el("div.ac-fact", el("span", { dir: "auto" }, text),
          el("button.ac-iconbtn.sm", { type: "button", title: "Forget this", html: icon("x"), on: { click: () => act(() => api.post("/api/agent/chat/memory", { action: "remove", old: full })) } }))))))
        : el("div.ac-empty", ico("book"), "Nothing yet. Tell it about yourself in the chat, or add something below."),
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
      el("div.ac-group", "Scheduled"),
      rows.length ? rows.map((r) => el(`div.ac-rt${r.enabled ? "" : ".off"}`,
        el("span.ac-ci", ico("clock")),
        el("span", el("b", { dir: "auto" }, r.name), el("small", r.enabled ? `${r.when}${r.nextRun && r.every !== "once" ? ` · next ${new Date(r.nextRun).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}` : ""}` : r.every === "once" && r.lastRun ? "Done" : "Off")),
        el("button.ac-iconbtn.sm", { type: "button", title: "Run now", html: icon("zap"), on: { click: () => act(() => api.post("/api/agent/chat/routine", { action: "run", id: r.id })) } }),
        el("button.ac-iconbtn.sm", { type: "button", title: "Remove", html: icon("trash"), on: { click: async () => {
          if (await confirmDialog({ title: "Remove this routine?", body: `“${r.name}” (${r.when}) won't run again.`, confirm: "Remove", danger: true })) act(() => api.post("/api/agent/chat/routine", { action: "remove", id: r.id }));
        } } })))
        : el("div.ac-empty", ico("clock"), "No routines yet."),
      el("p.ac-fine", "Ask it in the chat to remind you, or to do something every day or hour: “every morning at 8, tell me the weather in Cairo”."),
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
        el("div.ac-look-preview", live(l, preview || baseState()), el("b", { dir: "auto" }, name()), l.character ? el("small.ag-char", { dir: "auto" }, l.character) : null, stateRow),
        el("div.ag-sample", el("div.ac-msg.user.reacted", el("div.ac-ubub", el("p", "Can you check my site?"), el("span.ac-react", "👍"))),
          el("div.ac-msg.agent.tail", avatar(l, "", ".rq-mface"), el("div.ac-mbody", bub("<p>On it, one sec 🏃</p>", 0), bub("<p>Loads in 0.8 s. Your site is healthier than my sleep schedule.</p>", 1)))),
        el("p.ac-fine", "Poke it. It follows your pointer, too.")),
      el("div.ag-look-controls",
        old ? el("p.ac-fine.warn", `${homeName()} runs an older AFH: the look shows here but is kept only after you update it there.`) : null,
        el("div.ag-become",
          el("div.ag-become-head", vico("wand"), el("div", el("b", "Become anyone"), el("p", `Describe a character and ${name()} draws itself as it: a new face, its colours, and a name if you give one. An original drawing, never a copy of a famous character.`))),
          el("div.rq-line", desc, el("button.ac-go", { type: "button", on: { click: () => become(desc.value) } }, "Transform")),
          el("div.ag-ideas", IDEAS.map((t) => el("button", { type: "button", on: { click: () => become(t) } }, t))),
          l.avatar ? el("button.ac-link", { type: "button", on: { click: () => { colourRev++; setLook({ avatar: "", character: "" }, { now: true }); } } }, ico("undo"), "Back to the built-in face") : null),
        el("div.ac-group", "Colours"),
        el("div.ac-swatches", PRESETS.map(([t, a, b]) => el(`button${l.body === a && l.body2 === b ? ".on" : ""}`, { type: "button", title: t,
          style: { background: swatch(a, b) }, on: { click: () => { colourRev++; setLook({ body: a, body2: b }); } } }))),
        el("div.ac-colours", colour("body", "Body", l.body), colour("body2", "Shade", l.body2),
          el("label.ac-colour", el("input", { type: "color", value: l.accent || l.body, on: {
            input: (e) => setLook({ accent: e.target.value }, { quiet: true }), change: (e) => { colourRev++; setLook({ accent: e.target.value }); } } }), el("span", "Accent")),
          l.accent ? el("button.ac-chip", { type: "button", on: { click: () => { colourRev++; setLook({ accent: "" }); } } }, "Accent from the body") : null),
        CHOICES.map(([group, rows]) => [el("div.ac-group", group + (group === "Face" && l.avatar ? " (its own face is drawn instead)" : "")), rows.map(([key, label, opts]) => el("div.ac-choice", el("span", label),
          el("div.ac-seg", opts.map(([v, t]) => el(`button${l[key] === v ? ".on" : ""}`, { type: "button", on: { click: () => setLook({ [key]: v }) } }, t)))))]),
        el("div.ac-look-foot",
          el("button.ac-ghost", { type: "button", on: { click: async () => {
            if (await confirmDialog({ title: "Back to the first look?", body: "The colours, face and page go back to how they came.", confirm: "Reset" })) { colourRev++; setLook({ ...LOOK, met: true }); }
          } } }, ico("undo"), "Reset the look"))));
  };
  const homeRow = (id, nm, state, text) => el(`button.ac-home${(over?.home || "self") === id ? ".on" : ""}`, { type: "button", dataset: { state },
    on: { click: () => act(async () => { over = await api.put("/api/agent", { agent: id }); chat = null; shot = null; cache.clear(); primed = false; lastId = null; }) } },
    el("i.rq-dot"), el("span", el("b", nm), el("small", text)), (over?.home || "self") === id ? el("span.ac-check", { html: icon("check") }) : null);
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
      el("div.rq-line", nm, el("button.ac-ghost", { type: "button", on: { click: saveName } }, "Save")),
      el("p.ac-fine", `It's called ${DEFAULT_NAME} until you name it. You can also just tell it: “call yourself Nova”.`),
      el("div.ac-group", "Model"),
      el("button.ag-setrow", { type: "button", on: { click: () => pickModel() } }, el("span.ac-ci", ico("cpu")),
        el("span", el("b", modelLabel()), el("small", `${modelInfo().providerName || modelInfo().provider || ""}${modelInfo().id ? " · " : ""}only ${name()} uses it; AFH keeps its own`)), ico("chev")),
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
      el("div.rq-line.end", el("button.ac-go", { type: "button", on: { click: async () => { if (await act(() => api.post("/api/agent/chat/profile", { instructions: ins.value }))) { drafts.instr = null; toast("Saved", "ok", 1600); } } } }, "Save instructions")),
      el("div.ac-group", "Recent activity"),
      recent.length ? recent.map((b) => el("div.ac-act", el("small", b.at ? ago(b.at) : ""), el("span", [...new Set(b.steps)].map((s) => STEP[s] || s).join(", ")), el("i", String(b.steps.length))))
        : el("p.ac-fine", "What it does on its computer shows up here: commands, files, pages."),
      el("div.ac-group", "Welcome"),
      el("button.ac-link", { type: "button", on: { click: () => { meetStep = 0; meetName = null; setView("chat"); render(); } } }, vico("face"), "Show the welcome again"),
    ];
  };
  const pageData = () => {
    if (view === "can") return [chat?.host?.tools, chat?.abilities, chat?.memory?.length, chat?.routines?.length, homeName(), name()];
    if (view === "memory") return chat?.memory;
    if (view === "vault") return [vaultRev, homeName(), name()];
    if (view === "routines") return [chat?.routines, chat?.checkin];
    if (view === "tasks") return [over?.sent, over?.incoming, [...open]];
    if (view === "look") { const { body, body2, accent, ...rest } = L(); return [rest, colourRev, name(), !chat?.profile?.look, baseState()]; }
    if (view === "settings") return [over, awake, chat?.profile, modelLabel(), (chat?.messages || []).filter((b) => b.steps?.length && !b.live).map((b) => b.id)];
    return null;
  };
  const SUBS = { can: "Its tools, its model and the apps it can use for you.", memory: "What you told it about yourself. Yours to read and fix.",
    vault: "Passwords and keys it can use without ever seeing them.", routines: "What it does on its own, on time.", tasks: "Work handed between your computers.",
    look: "Its face, its colours and how the page reads.", settings: "Its name, how it talks and where it lives." };
  // a page in sections: each heading and what follows it, up to the next heading
  const sections = (content) => {
    const out = [];
    let body = null;
    for (const n of [content].flat(Infinity).filter(Boolean)) {
      if (n.classList?.contains("ac-group")) { body = el("div.ag-sec-body"); out.push(el("section.ag-sec", n, body)); }
      else if (body) body.append(n);
      else out.push(n);
    }
    return out;
  };
  const drawPage = () => {
    if (view === "chat") return;
    const keep = pageBox.scrollTop;
    const active = document.activeElement, k = active?.dataset?.k, caret = k ? active.selectionStart : 0;
    const content = { can: canTab, memory: memoryTab, vault: vaultTab, routines: routinesTab, tasks: tasksTab, look: lookTab, settings: settingsTab }[view]();
    const [, title] = VIEWS.find(([v]) => v === view);
    pageIn.className = `ag-page-in v-${view}`;
    pageIn.replaceChildren(el("header.rq-ph", el("h1", view === "can" ? `What ${name()} can do` : title), el("p", SUBS[view])),
      el("div.ag-pbody", view === "look" ? content : sections(content)));
    // a page that was just opened comes in piece by piece
    if (Date.now() - swapAt < 600 && moving()) {
      [pageIn.firstChild, ...pageIn.querySelector(".ag-pbody").children].forEach((n, i) => { n.style.setProperty("--i", Math.min(i, 10)); n.classList.add("ag-in"); });
    }
    pageBox.scrollTop = keep;
    if (k) { const n = pageBox.querySelector(`[data-k="${k}"]`); if (n) { n.focus(); try { n.setSelectionRange(caret, caret); } catch { /* not text */ } } }
  };

  // ---- the welcome: the first time the app opens ----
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
      body = [live(l, "awake"), el("h2", { dir: "auto" }, `Hi, I'm ${n}`),
        el("p", "I live on my own computer, keep working while you're away, and remember what you tell me. Pick my colour and what to call me. Later you can tell me to become any character you like."),
        el("div.ac-swatches.center", PRESETS.map(([t, a, b]) => el(`button${l.body === a && l.body2 === b ? ".on" : ""}`, { type: "button", title: t,
          style: { background: swatch(a, b) }, on: { click: () => { setLook({ body: a, body2: b }); } } }))),
        el("div.ac-seg.center", [["pebble", "Pebble"], ["round", "Round"], ["square", "Square"]].map(([v, t]) => el(`button${l.shape === v ? ".on" : ""}`, { type: "button", on: { click: () => setLook({ shape: v }) } }, t))),
        nm];
    } else if (meetStep === 1) {
      const can = !!over?.signedIn;
      body = [live(l, "working"), el("h2", { dir: "auto" }, `Where should ${n} live?`), el("p", "The place decides when it can work. You can move it later in Settings."),
        el("div.ac-wheres",
          el(`button.ac-where${meetWhere === "here" ? ".on" : ""}`, { type: "button", on: { click: () => { meetWhere = "here"; drawMeet(); } } },
            ico("monitor"), el("b", "This computer"), el("span", window.afh?.agentAwake ? "Works while AFH runs. Turn on Stay awake and it starts with Windows." : "Works while AFH runs here.")),
          el(`button.ac-where${meetWhere === "server" ? ".on" : ""}`, { type: "button", on: { click: () => { meetWhere = "server"; drawMeet(); } } },
            ico("globe"), el("b", "A server"), el("span", can ? "Always on, day and night. AFH installs it there for you over SSH." : "Always on, day and night. Sign in to your AFH account first."))),
        meetWhere === "here" && window.afh?.agentAwake && awake !== null ? el("label.ac-switch.meet-awake",
          el("span", el("b", "Stay awake"), el("small", "Start with the computer and keep running in the tray")),
          el("input", { type: "checkbox", checked: !!awake, on: { change: async (e) => { awake = await window.afh.agentAwake.set(e.target.checked); } } }), el("i.ac-tog")) : null];
    } else {
      body = [live(l, "thinking"), el("h2", { dir: "auto" }, `What ${n} can do`), el("p", "All of this works from the first message. Abilities in the rail lists it any time, with things to try."),
        el("div.ac-mcaps", capsList().filter((c) => c.on).map((c) => el("span", vico(c.icon), c.name)),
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
    for (const k of ["tint", "bubbles", "talk", "work", "text", "hero", "motion"]) root.dataset[k] = l[k];
    root.dataset.busy = base === "working" || base === "thinking" ? "1" : "";
    root.dataset.empty = chat && !chat.error && !(chat.messages || []).length && !(chat.waiting || []).length ? "1" : "";
    root.dataset.desk = deskOpen ? "1" : "";
    once("rail", railSig(), drawRail);
    once("tools", toolsSig(), drawTools);
    once("intro", JSON.stringify([name(), homeName()]), drawIntro);
    once("desk", deskSig(), drawDesk);
    setStates(st);
    drawThread();
    once("tail", JSON.stringify([chat?.waiting, chat?.state, chat?.messages?.at?.(-1)?.live, shapeKey(l), picked]), drawTail);
    once("page", JSON.stringify([view, pageData()]), drawPage);
    once("meet", JSON.stringify([meetStep, meetWhere, shapeKey(l), l.body, l.body2, awake, meetStep === 0 ? "" : meetName]), drawMeet);
    composerState();
    if (atBottom && view === "chat") scroll.scrollTop = scroll.scrollHeight;
    // the face talks while a reply comes in
    const lastMsg = chat?.messages?.at?.(-1);
    const talking = !!(lastMsg?.role === "agent" && lastMsg.live && lastMsg.text);
    root.querySelectorAll(".ac-av[data-live]").forEach((a) => a.classList.toggle("talk", talking));
    // it finished something: a hop; it became someone else: the new face lands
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
