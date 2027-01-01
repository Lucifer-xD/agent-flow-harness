// Rafiq: the user's own always-on AFH, as someone to talk to (its own app since 1.44; "The Stage" since 1.46).
//
// One conversation with a character that has a body, a name and a state: you write in your own words, it does the
// work on its own computer and tells you what came of it, like a person in a messenger (no steps or thinking in the
// chat). It lives on this computer (which can stay awake in the tray and start with Windows) or on a server it was
// put on with one button (engine/agent_install.py); its app is the same either way and talks to it through
// /api/agent/*.
// The app takes over the window as a stage (web/agent.css holds the design and its rules):
//   the stage  Rafiq himself in real-time 3D (rafiq3d.js) under his name in huge letters. He looks at the pointer and
//              at the box while you write, nods, hops when he finishes, talks while a reply comes in, and says a
//              word in a bubble. Under him: his state, what he is doing right now, and the dock of his pages
//   the main   the chat with the message box under it, or one page in its place: his brain (his own model, and
//              plugging in a provider), Abilities, Memory (a pinboard), the Vault (cards that turn over), Routines,
//              Tasks, Look, Settings
//   the desk   opens on the right: what it is doing now, its browser (live), and what it did, newest first
// Its model is its own (peers: profile.model), whatever AFH's threads use. The Vault holds passwords and keys it can
// use without ever seeing them (engine/vault.py). Every part of the Look is the user's (peers.LOOK, kept with the
// agent so every computer shows the same face), and it can be anyone: told "become a sleepy cat", it draws itself an
// original face as an SVG (the identity tool; peers.clean_svg on the way in, DOMPurify again here), which then
// stands on the stage in place of the 3D body. It is called Rafiq until the user names it. The first time, a welcome
// introduces it. While its app is closed, the sidebar button is its head, live: it looks at the pointer, hops when
// a message came, and a ring of its colour opens the app from it.
// Nothing loops while it is idle: every motion is a spring that comes to rest, and loops run only while it works.

import { api, native } from "./api.js";
import { claudeAtAgent, claudeSetupBox, openClaudeSetup } from "./claude-setup.js";
import { designFrom, designName, designSub, frame as mockFrame, openViewer } from "./design.js";
import { createDevice } from "./device.js";
import { dictate, intoBox } from "./dictate.js";
import { fileIcon } from "./fileicons.js";
import { effortLabel, modelsChanged, providerMark } from "./model-picker.js";
import { canCall, openCall } from "./rafiq-call.js";
import { createRafiq } from "./rafiq3d.js";
import { logoNode } from "./logo.js";
import { wordSvg } from "./rafiqmark.js";
import { SIGN_INS, connectBrowserLogin, signIn } from "./settings-models.js";
import { saveFile, sentFile, sizeText } from "./sentfiles.js";
import { openAccount } from "./settings-remote.js";
import { openSettings } from "./settings.js";
import { arabicFor } from "./i18n.js";
import { ago, confirmDialog, copyText, el, ico, icon, markdownDone, modal, popover, promptDialog, toast } from "./ui.js";
import { vaultForm as vaultFormOf, vaultRow, vaultTypes, vdraw } from "./vault-kit.js";

const ENDED = ["done", "failed", "stopped"];
const WORD = { working: "Working", waiting: "Waiting for you", done: "Done", failed: "Failed", stopped: "Stopped" };
const STEP = { shell: "ran a command", read: "read a file", write: "wrote a file", edit: "edited a file", patch: "edited files", grep: "searched files", glob: "looked for files",
  list: "listed a folder", webfetch: "opened a page", websearch: "searched the web", browser: "used its browser", chrome: "used your Chrome", computer: "used the screen",
  memory: "used its memory", question: "asked you", todo: "updated its list", routine: "set a routine", agent: "handed off a task", skill: "used a skill", identity: "changed its look" };
const NOW = { shell: "Running a command", read: "Reading a file", write: "Writing a file", edit: "Editing a file", patch: "Editing files", grep: "Searching files",
  glob: "Looking for files", list: "Looking in a folder", webfetch: "Reading a page", websearch: "Searching the web", browser: "Using its browser", chrome: "Using your Chrome",
  computer: "Using the screen", memory: "Remembering", question: "Asking you", todo: "Planning", routine: "Setting a routine", trigger: "Setting a trigger", agent: "Handing off a task", skill: "Using a skill", identity: "Becoming someone new" };
// how it talks (peers.PERSONALITIES): funny unless the user picks another
const MOODS = [["funny", "Funny", "Jokes, teases you kindly, plays along"], ["warm", "Warm", "Friendly and encouraging"],
  ["calm", "Calm", "Few words, soft and unhurried"], ["pro", "Professional", "Polite and to the point, no jokes"]];
const AREAS = [["About", "About you"], ["Preference", "How you like things"], ["Person", "People"], ["Project", "Projects"], ["Decision", "Decisions"],
  ["Goal", "Goals"], ["Routine", "Routines"], ["Lesson", "Lessons"]];

// ---- the Look (the same keys and defaults as peers.LOOK) ----
// Since 1.86 he is an ink stone with a crest: a dark, soft body with no screen, bone-white eyes, and three strands in the
// colours of the AFH mark on top. His page takes its colour from the crest, not from the dark body (pageColours).
const LOOK = { body: "#34312f", body2: "#161514", face: "bare", eyes: "round", mouth: "smile", extra: "strands", shape: "stone", kind: "box", wear: "none",
  wear2: "#ff4d5e", persona: "cheerful", preset: "", accent: "", mine: "", reply: "", tint: "soft",
  bubbles: "round", talk: "bubbles", work: "hide", text: "m", hero: "big", window: "right", motion: "full", met: false, avatar: "", character: "" };
const DEFAULT_NAME = "Rafiq"; // peers.DEFAULT_NAME: Arabic for a companion on the road
// two flat tones each: the body and the shade down its side
const PRESETS = [["Ink", "#34312f", "#161514"], ["Leaf", "#3fcf8e", "#1f9d6b"], ["Sky", "#5aa9ff", "#2f7de0"], ["Coral", "#ff7a59", "#e0522f"], ["Sun", "#ffc53d", "#f09a1a"],
  ["Lilac", "#a58bff", "#7b5fe0"], ["Rose", "#ff6f91", "#e04a70"], ["Sand", "#d9c7a8", "#b8a37f"], ["Graphite", "#8a8f9c", "#5b5f6b"]];
const swatch = (a, b) => `linear-gradient(135deg, ${a} 50%, ${b} 50%)`;
const CHOICES = [
  ["Face", [
    ["kind", "Body", [["box", "Box"], ["ball", "Ball"], ["egg", "Egg"], ["pear", "Jelly"], ["ghost", "Ghost"], ["cloud", "Cloud"], ["robot", "Robot"], ["mushroom", "Mushroom"]]],
    ["shape", "Shape", [["stone", "Stone"], ["pebble", "Pebble"], ["round", "Round"], ["square", "Square"], ["tall", "Tall"], ["wide", "Wide"]]],
    ["face", "Visor", [["plate", "On"], ["bare", "Off"]]],
    ["eyes", "Eyes", [["pill", "Pill"], ["round", "Round"], ["dot", "Dot"], ["happy", "Happy"]]],
    ["mouth", "Mouth", [["smile", "Smile"], ["open", "Open"], ["none", "None"]]],
    ["extra", "On top", [["strands", "Crest"], ["halo", "Halo"], ["cat", "Cat ears"], ["bunny", "Bunny ears"], ["bear", "Bear ears"], ["horns", "Horns"], ["none", "Nothing"]]],
    ["wear", "Wears", [["none", "Nothing"], ["glasses", "Glasses"], ["shades", "Shades"], ["cap", "Cap"], ["headphones", "Headphones"], ["bowtie", "Bow tie"], ["crown", "Crown"], ["partyhat", "Party hat"], ["flower", "Flower"]]],
    ["persona", "Personality", [["cheerful", "Cheerful"], ["lazy", "Lazy"], ["shy", "Shy"], ["calm", "Calm"], ["mischief", "Mischief"], ["kind", "Kind"], ["robot", "Robot"],
      ["jelly", "Jelly"], ["floaty", "Floaty"], ["dreamy", "Dreamy"], ["curious", "Curious"], ["wise", "Wise"], ["groove", "Groovy"], ["proud", "Proud"], ["hype", "Party"], ["sweet", "Sweet"], ["sporty", "Sporty"]]]]],
  ["Page", [
    ["tint", "Paper", [["none", "Plain"], ["soft", "A little of its colour"], ["strong", "More"]]],
    ["bubbles", "Your messages", [["round", "Round"], ["square", "Square"]]],
    ["talk", "Its messages", [["bubbles", "Soft cards"], ["plain", "Plain text"], ["cards", "Outlined"]]],
    ["work", "Its steps", [["hide", "Only while it works"], ["show", "Kept over its replies"]]],
    ["text", "Text size", [["s", "Small"], ["m", "Medium"], ["l", "Large"]]],
    ["motion", "Motion", [["full", "Full"], ["calm", "Calm"], ["off", "Off"]]]]]];
const STATES = [["awake", "Awake"], ["thinking", "Typing"], ["working", "Working"], ["waiting", "Waiting"], ["asleep", "Asleep"]];

// ---- characters to start from: each a body, what it wears and a personality (peers.LOOK_CHOICES has every value) ----
// A personality is how it moves when nothing is going on, and the reactions it likes (the model's reaction, in its own style).
const PERSONAS = {
  cheerful: { idle: ["bounce", "lookaround", "wave"], every: 6000, react: {} },
  lazy: { idle: ["stretch", "doze", "doze"], every: 7000, react: { "😂": "😹", "❤️": "😻", "😮": "🙀", "😢": "😿", "😉": "😼" } },
  shy: { idle: ["lookaround", "squish"], every: 6500, react: { "❤️": "🥰", "😂": "😅" } },
  calm: { idle: ["lookaround"], every: 9000, react: { "🔥": "👌", "😂": "😄" } },
  mischief: { idle: ["wiggle", "spin", "lookaround"], every: 5000, react: { "❤️": "😏", "👍": "😉" } },
  kind: { idle: ["float", "wave"], every: 7000, react: { "❤️": "🤗", "😢": "🥺", "👍": "🙏" } },
  robot: { idle: ["scan", "scan", "lookaround"], every: 5500, react: { "❤️": "💯", "😂": "😆", "🔥": "💯" } },
  jelly: { idle: ["squish", "bounce"], every: 5000, react: { "❤️": "🫶" } },
  floaty: { idle: ["float", "spin", "float"], every: 5000, react: { "😮": "👀", "😂": "😆" } },
  dreamy: { idle: ["float", "doze"], every: 8000, react: { "❤️": "🥰" } },
  curious: { idle: ["lookaround", "lookaround", "bounce"], every: 4500, react: { "😮": "👀", "👍": "🤔" } },
  wise: { idle: ["lookaround"], every: 9000, react: { "🔥": "👌", "😂": "😄", "👍": "💯" } },
  groove: { idle: ["groove", "groove", "spin"], every: 4500, react: { "👍": "🔥", "❤️": "🫶" } },
  proud: { idle: ["proud", "lookaround"], every: 6500, react: { "👍": "😎", "🔥": "😎" } },
  hype: { idle: ["bounce", "spin", "groove"], every: 4000, react: { "👍": "🥳", "🔥": "🎉", "❤️": "💖" } },
  sweet: { idle: ["wave", "squish"], every: 6500, react: { "❤️": "🥰", "👍": "🤗" } },
  sporty: { idle: ["bounce", "bounce", "wiggle"], every: 4500, react: { "👍": "💪", "🔥": "💪" } },
};
const persona = (L) => PERSONAS[L.persona] || PERSONAS.cheerful;
/** The reaction it puts on your message, the way its personality says it (a cat laughs 😹). */
const styled = (L, emoji) => persona(L).react[emoji] || emoji;
const CHARACTERS = [
  { id: "rafiq", name: "Rafiq", sub: "The original. Holds every thread", hi: "أهلاً يا كبير! أنا رجعت 😄", persona: "cheerful", kind: "box", wear: "none", body: "#34312f", body2: "#161514", shape: "stone", eyes: "round", mouth: "smile", extra: "strands", face: "bare" },
  { id: "mishmish", name: "Mishmish", sub: "A lazy cat. Stretches a lot", hi: "ميااو… صحيتني ليه 😴", persona: "lazy", kind: "ball", wear: "none", body: "#ff9f43", body2: "#d9661f", shape: "round", eyes: "round", mouth: "smile", extra: "cat", face: "plate" },
  { id: "arnab", name: "Arnab", sub: "Quick, and a bit shy", hi: "إ… إزيك؟ 🙈", persona: "shy", kind: "egg", wear: "none", body: "#f6d6e4", body2: "#d58db0", shape: "tall", eyes: "dot", mouth: "smile", extra: "bunny", face: "bare" },
  { id: "dobb", name: "Dobb", sub: "Big, calm and warm", hi: "أهلاً يا صاحبي، على مهلك 🐻", persona: "calm", kind: "box", wear: "none", body: "#a86b45", body2: "#6b3f25", shape: "wide", eyes: "round", mouth: "smile", extra: "bear", face: "plate" },
  { id: "afreet", name: "Afreet", sub: "Mischief, in shades", hi: "مين ندهلي؟ 😏", persona: "mischief", kind: "box", wear: "shades", body: "#ff5a5f", body2: "#b0242c", shape: "square", eyes: "pill", mouth: "smile", extra: "horns", face: "plate" },
  { id: "nour", name: "Nour", sub: "Kind, and glows a little", hi: "نورت يا حبيبي ✨", persona: "kind", kind: "ball", wear: "none", body: "#ffd166", body2: "#e09c1a", shape: "round", eyes: "happy", mouth: "smile", extra: "halo", face: "bare" },
  { id: "zizo", name: "Zizo", sub: "A robot. Fast and exact", hi: "تم التشغيل. جاهز للأوامر 🤖", persona: "robot", kind: "robot", wear: "none", body: "#8b7bff", body2: "#4b3bd1", shape: "tall", eyes: "pill", mouth: "none", extra: "strands", face: "plate" },
  { id: "boba", name: "Boba", sub: "Soft as jelly", hi: "بوبا هنا! 🫧", persona: "jelly", kind: "pear", wear: "none", body: "#4cc9f0", body2: "#1f7fb5", shape: "round", eyes: "dot", mouth: "open", extra: "strands", face: "bare" },
  { id: "shabah", name: "Shabah", sub: "A friendly ghost. Floats around", hi: "بووو! 👻 خضيتك؟", persona: "floaty", kind: "ghost", wear: "none", body: "#eceaff", body2: "#a59fd6", shape: "round", eyes: "round", mouth: "open", extra: "strands", face: "bare" },
  { id: "ghayma", name: "Ghayma", sub: "A cloud with its head in the sky", hi: "صباح الهدوء ☁️", persona: "dreamy", kind: "cloud", wear: "none", body: "#f2f6ff", body2: "#9fb4d9", shape: "wide", eyes: "happy", mouth: "smile", extra: "strands", face: "bare" },
  { id: "fetr", name: "Fetr", sub: "A mushroom. Curious about everything", hi: "إيه ده؟ وده؟ وده كمان؟ 🍄", persona: "curious", kind: "mushroom", wear: "none", wear2: "#e63946", body: "#f5ead6", body2: "#cdb48e", shape: "tall", eyes: "round", mouth: "smile", extra: "strands", face: "bare" },
  { id: "ostaz", name: "Ostaz", sub: "Glasses, bow tie, answers", hi: "اتفضل، أنا سامعك 🧐", persona: "wise", kind: "egg", wear: "glasses", wear2: "#f2c14e", body: "#3d5a80", body2: "#1d2d44", shape: "tall", eyes: "round", mouth: "smile", extra: "strands", face: "plate" },
  { id: "dj", name: "DJ Bass", sub: "Lives with headphones on", hi: "يلا نشغّلها 🎧", persona: "groove", kind: "ball", wear: "headphones", wear2: "#ff4fa3", body: "#b388ff", body2: "#6a3fd1", shape: "round", eyes: "happy", mouth: "smile", extra: "strands", face: "plate" },
  { id: "malik", name: "Malik", sub: "A king. Knows it, too", hi: "الملك وصل 👑", persona: "proud", kind: "box", wear: "crown", body: "#2ec4b6", body2: "#13807a", shape: "pebble", eyes: "pill", mouth: "smile", extra: "strands", face: "plate" },
  { id: "farha", name: "Farha", sub: "Every day is a party", hi: "هييييه! 🥳🎉", persona: "hype", kind: "ball", wear: "partyhat", wear2: "#ffd60a", body: "#ff70a6", body2: "#d63a78", shape: "round", eyes: "happy", mouth: "open", extra: "strands", face: "bare" },
  { id: "warda", name: "Warda", sub: "Sweet, with a flower", hi: "صباح الورد 🌸", persona: "sweet", kind: "egg", wear: "flower", wear2: "#ff8fab", body: "#b8f2e6", body2: "#5fbfa8", shape: "round", eyes: "dot", mouth: "smile", extra: "strands", face: "bare" },
  { id: "captain", name: "Captain", sub: "Sporty. Never sits still", hi: "يلا بينا يا بطل! 💪", persona: "sporty", kind: "box", wear: "cap", wear2: "#1d4ed8", body: "#ff9e00", body2: "#c76a00", shape: "pebble", eyes: "pill", mouth: "smile", extra: "strands", face: "plate" },
  { id: "classic", name: "Classic", sub: "His first look: green, with a visor", hi: "أهلاً! رجعت بشكلي القديم 😄", persona: "cheerful", kind: "box", wear: "none", body: "#3fcf8e", body2: "#1f9d6b", shape: "pebble", eyes: "pill", mouth: "smile", extra: "strands", face: "plate" },
  { id: "tito", name: "Tito", sub: "A small robot with a bow tie", hi: "تيتو في الخدمة 🎀", persona: "robot", kind: "robot", wear: "bowtie", wear2: "#e63946", body: "#d9dde3", body2: "#8a93a0", shape: "pebble", eyes: "round", mouth: "smile", extra: "strands", face: "plate" },
];
/** A character as Look keys (its name, its line and its blurb stay out: the name is yours to give). */
const asLook = (c) => ({ body: c.body, body2: c.body2, shape: c.shape, eyes: c.eyes, mouth: c.mouth, extra: c.extra, face: c.face, kind: c.kind, wear: c.wear,
  wear2: c.wear2 || "#ff4d5e", persona: c.persona, preset: c.id, avatar: "", character: "", accent: "" });
// what you are saying, felt before you send it: the same guesses as peers.GUESSES
const GUESS = [[/هه|خخخ|😂|🤣|😆|\blo+l\b|\bha(ha)+\b|\blmao\b/i, "😂"], [/بحبك|حبيبي|❤|😍|🥰|\blove you\b|<3/i, "❤️"],
  [/تعبان|زعلان|حزين|مات|مريض|😢|😭|🥺|\bsad\b|\bsick\b/i, "😢"], [/شكرا|متشكر|تسلم|ميرسي|🙏|\bthanks?\b|\bthank you\b/i, "🙏"],
  [/خلصت|نجحت|اتقبلت|مبروك|🎉|🔥|\bdone\b|\bpassed\b/i, "🔥"]];
const guessFeel = (t) => (GUESS.find(([re]) => re.test(t || "")) || [])[1] || "";

let over = null; // /api/agent: the account's computers, where the agent lives, sent tasks
let chat = null; // /api/agent/chat: the agent's conversation
let page = null; // the open page: { load, close }
let lastCtx = null;
let notifyFn = null;
let pulseTimer = 0;

const others = () => (over?.computers || []);
const ready = (c) => !!(c.online && c.info?.accept);
const running = () => (over?.sent || []).filter((t) => !ENDED.includes(t.state)).length;
// a Rafiq down its own line to a server (no account): it stands where a computer of the account would
const lineHome = (l) => ({ id: l.id, name: l.name || l.host, online: !!l.online, info: { accept: true }, line: true, error: l.error || "" });
const remoteHome = () => {
  if (!over?.home || over.home === "self") return null;
  const l = (over.lines || []).find((x) => x.id === over.home);
  return l ? lineHome(l) : others().find((c) => c.id === over.home) || null;
};
const homeName = () => remoteHome()?.name || over?.self?.name || "this computer";
const local = (k, v) => { try { if (v === undefined) return localStorage.getItem(k) || ""; localStorage.setItem(k, v); } catch { /* private mode */ } return ""; };
const savedName = () => local("afh-agent-name");
const savedLook = () => { try { return JSON.parse(local("afh-agent-look") || "null"); } catch { return null; } };
const fullLook = (l) => ({ ...LOOK, ...(l || {}) });
/** A short fingerprint of a face it drew, so a new drawing is noticed without comparing whole drawings. */
const faceKey = (svg) => { let h = 0; for (let i = 0; i < (svg || "").length; i++) h = (h * 31 + svg.charCodeAt(i)) | 0; return svg ? `own${svg.length}.${h >>> 0}` : ""; };
let built = 0; // bumped each time another body is built, so pictures taken before it are taken again
const shapeKey = (L) => [L.body, L.body2, L.shape, L.face, L.eyes, L.mouth, L.extra, L.kind, L.wear, L.wear2, faceKey(L.avatar), moveKey(L), built].join(".");
const RULES = [["shell", "Run commands", "Commands on its computer"], ["files", "Change files", "Write, edit and move files"],
  ["web", "Browse the web", "Open pages, search, use its browser"], ["apps", "Use your apps", "Read and work in the apps you connected"],
  ["send", "Send for you", "Mail, messages, posts, comments, invites, shares"], ["delete", "Delete things", "Mail, files, events, anything in your apps"],
  ["money", "Spend money", "Buy, pay, order, subscribe"], ["computers", "Use your other computers", "Hand work to another AFH of yours"]]; // companion.RULES
const FEELS = ["❤️", "😂", "👍", "🔥", "😮", "🙏"]; // what the user can react with to its messages (companion.react)
const RTL_FIRST = /^[^A-Za-z֐-ࣿ]*[֐-ࣿ]/;
const rtl = (t) => (RTL_FIRST.test(t || "") ? "rtl" : null);
const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

/** The ink that reads on a colour: dark on light colours, white on the rest. */
function inkOn(hex) {
  const n = parseInt(String(hex || "#000000").slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.36 ? "#0e1311" : "#ffffff";
}

const RAFIQ_COLOUR = ["#ff5f4e", "#e8452f"]; // peers.RAFIQ_COLOUR: the middle strand of his crest, and its shade
const BONE = "#fff1df", INK = "#19181b";
/** His page's two tones (peers.look_colour): his body's, or his crest's when the body under it has no colour of its own (ink, graphite). */
function pageColours(L) {
  const n = parseInt(String(L.body || "#000000").slice(1), 16) || 0, c = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  const plain = (Math.max(...c) - Math.min(...c)) / 255 < 0.12;
  return L.extra === "strands" && plain && !L.avatar ? RAFIQ_COLOUR : [L.body, L.body2];
}
/** A body dark enough that dark eyes would be lost on it: its bare face is lit in bone white (the same rule as rafiq3d.js). */
function darkBody(hex) {
  const n = parseInt(String(hex || "#000000").slice(1), 16) || 0;
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => Math.pow(v / 255, 2.2));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.17;
}
/** The page's colours from the Look, as custom properties on `node` (everything inside follows them). */
function paintVars(node, L) {
  const [c1, c2] = pageColours(L), crest = c1 === RAFIQ_COLOUR[0];
  const accent = L.accent || c1;
  node.style.setProperty("--b1", L.body);   // his body, as it is drawn
  node.style.setProperty("--b2", L.body2);
  node.style.setProperty("--c1", c1);       // his colour on the page
  node.style.setProperty("--c2", c2);
  node.style.setProperty("--on", crest ? INK : inkOn(c1));
  node.style.setProperty("--ac", accent);
  node.style.setProperty("--ac-ink", crest && !L.accent ? INK : inkOn(accent));
  // the messages' own colours, when the user (or Rafiq, asked) gave them one by its code
  for (const [key, v, ink] of [["mine", "--mine", "--mine-ink"], ["reply", "--reply", "--reply-ink"]]) {
    if (L[key]) { node.style.setProperty(v, L[key]); node.style.setProperty(ink, inkOn(L[key])); }
    else { node.style.removeProperty(v); node.style.removeProperty(ink); }
  }
  if (node.dataset) { node.dataset.reply = L.reply ? "1" : ""; node.dataset.crest = crest && !L.accent ? "1" : ""; node.dataset.top = L.avatar ? "" : L.extra; }
}
/** A colour as it is kept (#rrggbb) from what was typed: with or without the #, three digits, any case; "" when it is not one. */
const hexOf = (v) => { let s = String(v || "").trim().replace(/^#/, ""); if (/^[0-9a-f]{3}$/i.test(s)) s = [...s].map((c) => c + c).join(""); return /^[0-9a-f]{6}$/i.test(s) ? "#" + s.toLowerCase() : ""; };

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
// ---- a face of its own, alive (1.74): how the whole figure moves in each moment. The character itself said so (look.moves,
// peers.MOVE_STATES); the keyframes are in agent.css. One small rule per moment and move, written once. ----
export const MOVE_LOOPS = { still: "", breathe: "3.4s ease-in-out", bob: "2.4s ease-in-out", sway: "3s ease-in-out", hover: "3.2s ease-in-out", fly: "4.2s ease-in-out",
  float: "6s ease-in-out", hop: "1.3s ease-in-out", bounce: "0.9s ease-in-out", wobble: "0.9s ease-in-out", shiver: "0.16s linear", nod: "0.8s ease-in-out",
  tilt: "3s ease-in-out", lean: "2.6s ease-in-out", pace: "5s ease-in-out", spin: "2.6s linear", pulse: "1.3s ease-in-out", droop: "4s ease-in-out",
  dash: "0.55s ease-in-out", orbit: "2.8s linear" };
export const MOVE_ONCE = { jump: 700, loop: 1200, twirl: 900, zoom: 900, wave: 1100, flip: 800, shake: 600, sag: 1400, burst: 700, bow: 900 };
export const MOVE_TRAILS = ["none", "jet", "sparkles", "bubbles", "smoke", "hearts", "stars"];
const MOVE_AIR = ["hover", "fly", "float", "orbit", "dash"]; // in the air: the jet burns, wings beat
const MOVE_AT = [["s-awake", "idle"], ["s-listen", "listen"], ["s-thinking", "think"], ["s-working", "work"], ["s-waiting", "wait"], ["s-asleep", "sleep"], ["talk", "talk"]];
if (typeof document !== "undefined" && !document.getElementById("rq-moves")) {
  const css = [];
  for (const [cls, key] of MOVE_AT) for (const [m, how] of Object.entries(MOVE_LOOPS)) {
    // a moment that lasts (idle, asleep, listening) moves only on its own page: the sidebar's small face stays still while nothing happens
    // (the others repeat a class to weigh the same, so the later moment wins: talking over standing)
    const at = `${["idle", "sleep", "listen"].includes(key) ? ".ag-app " : ".ac-av"}.ac-av.own[data-live].${cls}[data-mv-${key}="${m}"]`;
    if (how) css.push(`${at} > svg{animation:mv-${m} ${how} infinite}`);
    if (MOVE_AIR.includes(m)) css.push(`${at} .t-jet,${at} .flame{opacity:.95;animation:mv-jet .2s ease-in-out infinite alternate}`,
      `${at} .wing-l{animation:rq-wing-l .32s ease-in-out infinite alternate}`, `${at} .wing-r{animation:rq-wing-r .32s ease-in-out infinite alternate}`);
  }
  // nothing moves while the window is not the one in front
  css.push("html[data-away] .ac-av.own > svg,html[data-away] .ac-av .trail *,html[data-away] .ac-av .tail{animation-play-state:paused}");
  const away = () => { document.documentElement.toggleAttribute("data-away", document.hidden || !document.hasFocus()); };
  window.addEventListener("blur", away);
  window.addEventListener("focus", away);
  document.addEventListener("visibilitychange", away);
  const st = document.createElement("style");
  st.id = "rq-moves";
  st.textContent = css.join("\n");
  document.head.appendChild(st);
}
const TRAIL_SHAPES = {
  sparkles: (x, y) => `<path fill="#ffd66b" d="M${x} ${y - 5}l1.5 3.5 3.5 1.5-3.5 1.5-1.5 3.5-1.5-3.5-3.5-1.5 3.5-1.5z"/>`,
  stars: (x, y) => `<path fill="#ffe08a" d="M${x} ${y - 6}l1.8 4 4.2.4-3.2 2.8 1 4.2-3.8-2.3-3.8 2.3 1-4.2-3.2-2.8 4.2-.4z"/>`,
  hearts: (x, y) => `<path fill="#ff6f91" d="M${x} ${y + 4}c-6-4-6-9-2.6-9 1.4 0 2.2.9 2.6 1.8.4-.9 1.2-1.8 2.6-1.8 3.4 0 3.4 5-2.6 9z"/>`,
  bubbles: (x, y) => `<circle cx="${x}" cy="${y}" r="3.6" fill="none" stroke="#9fd4ff" stroke-width="1.4"/>`,
  smoke: (x, y) => `<circle cx="${x}" cy="${y}" r="4.6" fill="#9aa0ad"/>`,
};
function trailSvg(L) {
  const t = L.avatar && L.moves ? L.moves.trail : "";
  if (t === "jet") return '<g class="trail t-jet"><ellipse cx="60" cy="121" rx="8.5" ry="13" fill="#ffab3d"/><ellipse cx="60" cy="118" rx="4.6" ry="8" fill="#fff1b8"/></g>';
  const shape = TRAIL_SHAPES[t];
  return shape ? `<g class="trail t-p">${[[34, 108], [84, 112], [58, 116], [22, 96], [98, 98]].map(([x, y]) => shape(x, y)).join("")}</g>` : "";
}
const MOVE_ROWS = [["idle", "Idle", "Nothing is happening"], ["listen", "Listening", "While you write to it"], ["think", "Thinking", "Before it answers"],
  ["work", "Working", "While it does a step"], ["talk", "Talking", "While its words appear"], ["wait", "Waiting", "It asked you something"],
  ["sleep", "Asleep", "Asleep, or out of reach"], ["joy", "Happy", "Something went well (played once)"], ["oops", "Oops", "Something failed (played once)"],
  ["hello", "Hello", "You open its page or poke it (played once)"], ["trail", "Trail", "What follows it as it moves"]];
const moveKey = (L) => (L.avatar && L.moves ? Object.entries(L.moves).map((p) => p.join(":")).join(",") : "");
const VISOR = "#101214";
// His crest, flat: three strands in the AFH mark's colours, each from his head to a point. Drawn for a body whose top is
// at y 40 (the stone) and made smaller over a taller one, so it always stays inside the picture.
const CREST = [["M66 44 C70 24 60 9 43.5 14.5", 43.5, 14.5, 66, "#ffb11f", "#ff7a3d"], ["M58 44 C61.5 28 47 28.5 33.5 22.5", 33.5, 22.5, 58, "#ff7747", "#ff4a68"],
  ["M50 44 C49.7 33 38.5 38.5 27 32.5", 27, 32.5, 50, "#ff3d8a", "#e0169a"]];
function crestSvg(id, top = 40) {
  const k = Math.min(1, (top + 1) / 41);
  const defs = CREST.map(([, x, y, rx, a, b], i) => `<linearGradient id="${id}s${i}" gradientUnits="userSpaceOnUse" x1="${rx}" y1="42" x2="${x}" y2="${y}"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient>`).join("");
  const lines = [0, 2, 1].map((i) => `<path class="s${i}" d="${CREST[i][0]}" stroke="url(#${id}s${i})"/>`).join("");
  const tips = [0, 2, 1].map((i) => `<circle class="t${i}" cx="${CREST[i][1]}" cy="${CREST[i][2]}" r="5.8" fill="${CREST[i][5]}"/>`).join("");
  return `<g class="x-crest"><g transform="translate(${(60 * (1 - k)).toFixed(2)} ${(top + 4 - 44 * k).toFixed(2)}) scale(${k.toFixed(3)})"><defs>${defs}</defs><g fill="none" stroke-linecap="round" stroke-width="6.6">${lines}</g>${tips}</g></g>`;
}
/** A face that is a real picture (who it was asked to look like): only one the engine made. */
const PICTURE = /^data:image\/webp;base64,[A-Za-z0-9+/=]+$/;
function avatarSvg(L) {
  if (L.avatar && PICTURE.test(L.avatar))
    return `<svg viewBox="0 0 120 120" aria-hidden="true"><g class="whole">${trailSvg(L)}<image class="own pic" href="${L.avatar}" x="3" y="3" width="114" height="114" preserveAspectRatio="xMidYMax meet"/>${BADGES}</g></svg>`;
  if (L.avatar) {
    const own = ownFace(L.avatar, ++avSeq);
    if (own) return `<svg viewBox="0 0 120 120" aria-hidden="true"><g class="whole">${trailSvg(L)}${own}${BADGES}</g></svg>`;
  }
  const clip = "rqc" + (++avSeq);
  const [x, y, w, h, r] = { round: [14, 20, 92, 90, 45], square: [16, 26, 88, 84, 22], stone: [21, 40, 78, 66, 27] }[L.shape] || [12, 26, 96, 84, 38];
  const plate = L.face !== "bare";
  const fg = plate ? "#ffffff" : darkBody(L.body) ? BONE : VISOR;
  const low = L.shape === "stone" ? 11 : 0;   // the stone is a shorter body: its face sits lower in the picture
  const eyes = {
    round: `<circle class="eye" cx="46.5" cy="64" r="6.4" fill="${fg}"/><circle class="eye" cx="73.5" cy="64" r="6.4" fill="${fg}"/>`,
    dot: `<circle class="eye" cx="47" cy="64" r="4.2" fill="${fg}"/><circle class="eye" cx="73" cy="64" r="4.2" fill="${fg}"/>`,
    happy: `<path class="eye" d="M41 67 q6 -8 12 0" stroke="${fg}" stroke-width="3.6" fill="none" stroke-linecap="round"/><path class="eye" d="M67 67 q6 -8 12 0" stroke="${fg}" stroke-width="3.6" fill="none" stroke-linecap="round"/>`,
  }[L.eyes] || `<rect class="eye" x="42.5" y="56" width="9" height="16" rx="4.5" fill="${fg}"/><rect class="eye" x="68.5" y="56" width="9" height="16" rx="4.5" fill="${fg}"/>`;
  const mouth = { open: `<ellipse class="mouth" cx="60" cy="80" rx="4" ry="3.2" fill="${fg}"/>`, none: "" }[L.mouth]
    ?? `<path class="mouth" d="M55 79 q5 3.6 10 0" stroke="${fg}" stroke-width="2.6" fill="none" stroke-linecap="round"/>`;
  const extra = {
    halo: `<ellipse class="x-halo" cx="60" cy="${y - 9}" rx="24" ry="6" fill="none" stroke-width="4" style="stroke:var(--b2)"/>`,
    strands: crestSvg(clip, y),
  }[L.extra] ?? "";
  const body = `x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}"`;
  return `<svg viewBox="0 0 120 120" aria-hidden="true"><defs><clipPath id="${clip}"><rect ${body}/></clipPath></defs>
    <g class="whole">${extra}
      <g class="body"><rect ${body} style="fill:var(--b2)"/>
        <circle cx="${x + w * 0.4}" cy="${y + h * 0.36}" r="${w * 0.57}" clip-path="url(#${clip})" style="fill:var(--b1)"/>
        <g${low ? ` transform="translate(0 ${low})"` : ""}>${plate ? `<rect x="27" y="47" width="66" height="42" rx="21" fill="${VISOR}"/>` : ""}
        <g class="eyes">${eyes}</g></g><g${low ? ` transform="translate(0 ${plate ? low : 7.5})"` : ""}>${mouth}</g></g>
      ${BADGES}
    </g></svg>`;
}

// ---- its body: Rafiq in real-time 3D (rafiq3d.js). Three of them at most: the one on the stage, the head in the
// sidebar button, and a hidden one that takes the small pictures standing beside its messages ----
let snapR; // undefined: not tried yet; null: this computer cannot draw it
const portraits = new Map();
function snapper() {
  if (snapR === undefined) {
    const c = el("canvas.rq-snap");
    document.body.append(c);
    snapR = createRafiq(c, { floor: false, zoom: 1.22, max: 240 });
    if (!snapR) c.remove();
  }
  return snapR;
}
/** A still picture of the built-in Rafiq in this Look ("" where it cannot be drawn: the flat face stands in). */
function portraitOf(L, yaw = 0.3) {
  const k = [L.body, L.body2, L.shape, L.face, L.eyes, L.mouth, L.extra, L.kind, L.wear, L.wear2, yaw].join("|");
  if (portraits.has(k)) return portraits.get(k);
  const r = snapper();
  // a body not built yet is built in the background; the flat face stands in until then, then every picture is taken again
  if (r && !r.lost && !r.isReady(L)) {
    r.ready(L).then((ok) => { if (ok) { built++; window.dispatchEvent(new CustomEvent("afh-rafiq-built")); } });
    return "";
  }
  const url = r && !r.lost ? r.portrait(L, yaw) : "";
  if (url) { if (portraits.size > 80) portraits.clear(); portraits.set(k, url); }
  return url;
}
/** The avatar as an element: its picture, or the face it drew itself. `state` (awake, thinking, working, waiting, asleep) shows on a drawn face. */
export function avatar(look, state = "", cls = "") {
  const L = fullLook(look);
  const src = L.avatar ? "" : portraitOf(L);
  if (src) return el(`span.ac-av.p3${cls}`, el("img", { src, alt: "", draggable: false }));
  const n = el(`span.ac-av${cls}${L.avatar ? ".own" : ""}`, { html: avatarSvg(L), dataset: { x: L.avatar ? "own" : L.extra } });
  if (state) { n.dataset.live = "1"; n.classList.add("s-" + state); }
  // a face of its own moves the way its character said, moment by moment (the rules are written above, once)
  if (L.avatar && L.moves) for (const [k, v] of Object.entries(L.moves)) if (/^[a-z]+$/.test(k) && /^[a-z]+$/.test(String(v))) n.setAttribute("data-mv-" + k, v);
  return n;
}

// ---- the sidebar button: its head, live ----
const STROKE = 'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"';
let mini = null, miniOff = false, miniKey = "", miniRaf = 0, miniBlink = 0, wasUnread = false, psstEl = null, psstTimer = 0;
const btnEl = () => document.getElementById("btn-agent");
const still = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** The sidebar's Agent button: its head, its name, and whether it is there, thinking, asleep, or has something new for you. */
export async function refreshAgentButton(fresh = false) {
  const btn = btnEl();
  if (!btn) return;
  try { over = await api.get("/api/agent" + (fresh ? "?fresh=true" : "")); } catch { return; }
  paintButton();
}

function miniHead(btn, box) {
  if (mini || miniOff) return mini;
  const c = el("canvas.ag-mini");
  box.replaceChildren(c, el("i"));
  mini = createRafiq(c, { floor: false, zoom: 1.05, max: 200 });
  if (!mini) { miniOff = true; return null; }
  box.dataset.av = "3d";
  box.classList.add("has-av", "is-3d");
  // its eyes follow the pointer while it is over the sidebar; it hops when you reach it
  const side = btn.closest(".sidebar") || btn.parentElement;
  side.addEventListener("pointermove", (e) => {
    if (!mini || page || miniRaf || btn.dataset.motion === "off" || still()) return;
    miniRaf = requestAnimationFrame(() => {
      miniRaf = 0;
      const r = c.getBoundingClientRect();
      if (r.width) mini?.look((e.clientX - r.left - r.width / 2) / 260, (e.clientY - r.top - r.height / 2) / 260);
    });
  }, { passive: true });
  side.addEventListener("pointerleave", () => mini?.look(0, 0));
  btn.addEventListener("pointerenter", () => { if (btn.dataset.motion !== "off" && !still()) mini?.hop(0.8); });
  const blink = () => {
    if (mini && !page && !document.hidden && btn.dataset.motion === "full" && !still() && c.offsetParent) mini.blink();
    if (hero && !page && !document.hidden && heroBox?.isConnected && heroBox.dataset.motion === "full" && !still()) hero.blink();
    miniBlink = setTimeout(blink, 3400 + Math.random() * 3800);
  };
  clearTimeout(miniBlink);
  miniBlink = setTimeout(blink, 2400);
  return mini;
}

let lastPulse = null; // what the sidebar last heard of it: what it is doing, its browser, how many apps
function paintButton(p) {
  const btn = btnEl();
  if (!btn || !over) return;
  if (p) lastPulse = p;
  const beat = p || lastPulse || {};
  const remote = remoteHome();
  const state = p?.state || chat?.state;
  const busy = state === "working" || state === "waiting";
  const asleep = remote && !remote.online, closed = remote && remote.online && !ready(remote);
  btn.dataset.state = asleep ? "off" : closed ? "closed" : busy || running() ? "busy" : "on";
  const doing = (page ? chat?.doing : beat.doing) || "";
  btn.querySelector(".ag-name").textContent = p?.name || chat?.profile?.name || savedName() || DEFAULT_NAME;
  btn.querySelector(".ag-sub").textContent = asleep ? `Asleep · ${remote.name}` : closed ? `${remote.name} is closed to this computer`
    : state === "waiting" ? "Waiting for you" : beat.control ? "You are driving its browser" : busy ? `${NOW[doing] || "Working"}…`
      : btn.dataset.unread === "1" ? "New message" : remote ? `On ${remote.name}` : "On this computer";
  // its home in the sidebar: the same colours, and the doors say what is behind them
  const home = btn.closest(".sb-agent");
  if (home) {
    home.dataset.state = asleep ? "off" : closed ? "closed" : state === "waiting" ? "wait" : busy || running() ? "busy" : "on";
    const door = (d) => home.querySelector(`[data-door="${d}"]`);
    const web = door("device"), appsDoor = door("apps");
    if (web) web.dataset.live = asleep || closed ? "" : beat.control ? "2" : beat.browser ? "1" : "";
    if (appsDoor) appsDoor.querySelector("b").textContent = beat.apps ? String(beat.apps) : "";
  }
  btn.title = "Your agent: an AFH that stays on for you";
  btn.classList.add("rq-btn");
  if (!btn.querySelector(".ag-go")) btn.append(el("span.ag-go", { html: `<svg ${STROKE}><path d="M9 6l6 6-6 6"/></svg>` }));
  // its head, in its colours; it moves only when something happens
  const look = p?.look || chat?.profile?.look || savedLook();
  if (p?.look || chat?.profile?.look) local("afh-agent-look", JSON.stringify(look));
  const L = fullLook(look);
  paintVars(btn, L);
  if (home) paintVars(home, L);
  btn.dataset.motion = L.motion;
  const box = btn.querySelector(".ag-ico");
  if (!box) return;
  const s = asleep ? "asleep" : state === "waiting" ? "waiting" : busy ? "working" : "awake";
  const head = L.avatar ? null : miniHead(btn, box);
  if (head) {
    if (box.dataset.av !== "3d") { box.dataset.av = "3d"; box.classList.add("has-av", "is-3d"); box.replaceChildren(head.canvas, el("i")); }
    if (miniKey !== shapeKey(L)) { miniKey = shapeKey(L); head.style(L, true); }
    head.state(s);
    head.strands(Math.min(3, running()));
  } else {
    if (box.dataset.av !== shapeKey(L)) {
      box.dataset.av = shapeKey(L);
      box.classList.add("has-av");
      box.classList.remove("is-3d");
      box.replaceChildren(avatar(L, "awake"), el("i"));
    }
    const face = box.querySelector(".ac-av");
    if (face && !face.classList.contains("s-" + s)) { face.className = face.className.replace(/\bs-\w+/g, "").trim() + " s-" + s; }
  }
  const unread = btn.dataset.unread === "1";
  if (unread && !wasUnread && L.motion !== "off" && !still()) mini?.hop(1.25);
  wasUnread = unread;
  paintHero(L, s);
}

// ---- the scene's top (AFH One's start page): him, large and alive, where the list of work begins ----
let hero = null, heroBox = null, heroKey = "", heroOff = false, heroRaf = 0, heroNow = null;
/** Him, for the top of the start page. One element for the app's life: the page puts it back each time it shows. */
export function sceneHero() {
  if (!heroBox) {
    heroBox = el("span.sc-face", { "aria-hidden": "true" });
    // his eyes follow the pointer while it is over the page he stands on; he hops when you reach him
    addEventListener("pointermove", (e) => {
      if (!hero || page || heroRaf || !heroBox.isConnected || heroBox.dataset.motion === "off" || still() || !e.target?.closest?.(".scene")) return;
      heroRaf = requestAnimationFrame(() => {
        heroRaf = 0;
        const r = heroBox.getBoundingClientRect();
        if (r.width) hero.look((e.clientX - r.left - r.width / 2) / 520, (e.clientY - r.top - r.height / 2) / 520);
      });
    }, { passive: true });
    heroBox.addEventListener("pointerenter", () => { if (heroBox.dataset.motion !== "off" && !still()) hero?.hop(0.7); });
  }
  queueMicrotask(() => paintHero()); // once the page has put him in
  return heroBox;
}
function paintHero(L, s) {
  if (L) heroNow = [L, s];
  if (!heroBox?.isConnected) return;
  if (!heroNow) { // the app has just opened: what was saved, until the first news of him comes
    const saved = fullLook(savedLook());
    heroNow = [saved, "awake"];
  }
  [L, s] = heroNow;
  paintVars(heroBox, L);
  heroBox.dataset.motion = L.motion;
  heroBox.dataset.state = s;
  if (!L.avatar && !heroOff && !hero) {
    hero = createRafiq(el("canvas.sc-3d"), { floor: false, zoom: 1.06, max: 520 });
    if (!hero) heroOff = true;
  }
  if (hero && !L.avatar) {
    if (heroBox.dataset.av !== "3d") {
      // the flat face holds his place until the graphics card has built the live one
      const flat = avatar(L, s, ".sc-flat");
      heroBox.dataset.av = "3d";
      heroBox.replaceChildren(flat, hero.canvas);
      heroBox.classList.remove("is-live");
      hero.ready(L).then(() => heroBox.classList.add("is-live")).catch(() => {});
    }
    if (heroKey !== shapeKey(L)) { heroKey = shapeKey(L); hero.style(L, true); }
    hero.state(s);
    hero.strands(Math.min(3, running()));
  } else if (heroBox.dataset.av !== shapeKey(L) + s) {
    heroBox.dataset.av = shapeKey(L) + s;
    heroBox.classList.remove("is-live");
    heroBox.replaceChildren(avatar(L, s));
  }
}
/** Opens his page with him travelling there from `node` (where he stood on the start page). */
export function openAgentFrom(node, ctx, opts = {}) {
  const root = document.documentElement;
  if (page || !node?.isConnected || !document.startViewTransition || still() || root.dataset.vt) return openAgent(ctx, opts);
  node.style.viewTransitionName = "rq-fly";
  root.dataset.vt = "fly";
  let to = null;
  const t = document.startViewTransition(() => {
    node.style.viewTransitionName = "";
    openAgent(ctx, opts);
    to = document.querySelector("#agent-app .rq-body");
    if (to) to.style.viewTransitionName = "rq-fly";
  });
  t.finished.finally(() => { if (to) to.style.viewTransitionName = ""; node.style.viewTransitionName = ""; delete root.dataset.vt; });
}

/** What it just wrote, in a bubble over its head in the sidebar. False when the button is out of sight. */
export function psst(text) {
  const r = btnEl()?.getBoundingClientRect();
  if (!r || !r.width || r.right <= 0 || r.bottom <= 0 || r.top >= innerHeight) return false;
  hidePsst();
  const n = el("button.rq-psst", { type: "button", on: { click: () => { hidePsst(); openAgent(lastCtx, { view: "chat" }); } } },
    el("b", over?.name || "Rafiq"), el("span", { dir: "auto" }, text.length > 150 ? text.slice(0, 148) + "…" : text));
  // beside him, never above: he sits at the top of the list, and there is no room over his head
  const rtl = document.documentElement.dir === "rtl", seat = (btnEl().closest(".sb-agent") || btnEl()).getBoundingClientRect();
  const wide = Math.min(340, innerWidth - 32), room = rtl ? seat.left - 14 : innerWidth - seat.right - 14;
  if (room >= 220) Object.assign(n.style, { top: Math.max(8, seat.top + 6) + "px", [rtl ? "right" : "left"]: (rtl ? innerWidth - seat.left : seat.right) + 12 + "px", maxWidth: Math.min(wide, room) + "px" });
  else { n.classList.add("under"); Object.assign(n.style, { top: seat.bottom + 8 + "px", left: Math.max(8, seat.left) + "px", maxWidth: Math.max(200, Math.min(wide, seat.width)) + "px" }); }
  document.body.append(n);
  psstEl = n;
  requestAnimationFrame(() => n.classList.add("on"));
  psstTimer = setTimeout(hidePsst, 9000);
  return true;
}
function hidePsst() {
  clearTimeout(psstTimer);
  const n = psstEl;
  psstEl = null;
  if (n) { n.classList.remove("on"); setTimeout(() => n.remove(), 320); }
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
            if (!psst(p.last.text)) toast(`${p.name}: ${p.last.text.slice(0, 140)}`, "info", 8000);
            if (!p.quiet) notifyFn?.("done", p.name, p.last.text.slice(0, 200), () => openAgent(lastCtx, { view: "chat" })); // the user's quiet hours: no system notification
          }
        }
      }
      if (p.state === "waiting" && local("afh-agent-asked") !== String(p.last?.id || p.waiting) && !page) {
        local("afh-agent-asked", String(p.last?.id || p.waiting));
        notifyFn?.("error", p.name, "is waiting for your answer", () => openAgent(lastCtx));
      }
      if (p.calling?.id && local("afh-agent-rang") !== p.calling.id) { // he is calling: the page opens with the ringing card on it
        local("afh-agent-rang", p.calling.id);
        if (!page) openAgent(lastCtx, { view: "chat" }); else page.load?.();
        notifyFn?.("error", p.name, `is calling: ${p.calling.reason || ""}`, () => openAgent(lastCtx, { view: "chat" }));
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
  if (ev.type === "agent.people") page?.people?.();
  if (ev.type === "agent.call" && ev.data?.call && !page) { local("afh-agent-rang", ev.data.call.id); openAgent(lastCtx, { view: "chat" }); return; }
  if (ev.type === "agent.home") { toast(`This computer now shows your account's Rafiq${ev.data?.name ? ` (on ${ev.data.name})` : ""}: one conversation on every device`, "ok", 7000); return page?.rehome ? page.rehome() : undefined; }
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
  const m = /^(About|Preference|Person|Project|Decision|Goal|Routine|Lesson)s?\s*(?:\(([^)]{1,24})\))?\s*:\s*/i.exec(fact);
  return m ? [m[1][0].toUpperCase() + m[1].slice(1).toLowerCase(), fact.slice(m[0].length), m[2] || ""] : ["", fact, ""];
};
const dayLabel = (at) => {
  if (!at) return "";
  const d = new Date(at), t = new Date();
  const days = Math.round((new Date(t.getFullYear(), t.getMonth(), t.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5);
  return days === 0 ? "Today" : days === 1 ? "Yesterday" : d.toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
};
/** Light colours get a dark mark, dark ones a white mark. */
const inkFor = (hex) => {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
  if (!m) return "#fff";
  const n = parseInt(m[1], 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.42 ? "#111" : "#fff";
};
/** A colour of its own for an app that came without one, the same every time. */
const hueOf = (s) => { let h = 0; for (const ch of String(s)) h = (h * 31 + ch.charCodeAt(0)) % 360; return `hsl(${h} 62% 46%)`; };
/** An app's mark on its own colour, like an app icon; its initials where there is no mark. */
const appMark = (c, size = 46) => {
  const color = c.color || hueOf(c.name || c.id || "");
  const box = el("span.rq-am", { style: { "--c": color, "--ink": inkFor(color), "--s": `${size}px` }, "aria-hidden": "true" });
  if (c.logo) box.append(el("i", { style: { "--src": `url("/img/connectors/${c.logo}.svg")` } }));
  else box.append(el("b", String(c.name || "?").replace(/[^\p{L}\p{N} ]/gu, " ").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?"));
  return box;
};

// ---- the agent's own app: it takes over the window, with a way back to AFH ----------------------------------------
// Opening it: a ring of its colour opens from the sidebar button and the app opens just behind it, Rafiq spins up
// from the floor, the letters of his name drop in one after another and the panels slide to their places. Closing
// runs the ring back into the button. Motion says what moved where: your message leaves the box and lands in the
// thread, his bubbles pop out from his side, a reaction pops once, the model you pick flies into his head, a
// provider is plugged in with a cable. Motion: Calm keeps the moves and drops the spins and jokes; Motion: Off or
// the system's reduced motion turns all of it off.
const VIEWS = [["chat", "Chat", "chat"], ["made", "Made", "made"], ["brain", "Brain", "brain"], ["apps", "Apps", "apps"], ["can", "Abilities", "zap"], ["memory", "Memory", "pin"], ["people", "People", "people"], ["vault", "Vault", "lock"],
  ["routines", "Routines", "clock"], ["triggers", "Triggers", "radar"], ["tasks", "Tasks", "list"], ["look", "Look", "wand"], ["settings", "Settings", "settings"]];
const SVGS = {
  invite: `<svg ${STROKE}><path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1.2 1.2"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1.2-1.2"/></svg>`,
  people: `<svg ${STROKE}><circle cx="9" cy="8.5" r="3.2"/><path d="M3 19.5c.6-3.2 3-5 6-5s5.4 1.8 6 5"/><circle cx="17.2" cy="9.6" r="2.4"/><path d="M16.6 14.6c2.4.1 4 1.5 4.6 3.9"/></svg>`,
  chat: `<svg ${STROKE}><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>`,
  back: `<svg ${STROKE}><path d="M15 6l-6 6 6 6"/></svg>`,
  bell: `<svg ${STROKE}><path d="M6 9a6 6 0 0 1 12 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9z"/><path d="M10 20a2.2 2.2 0 0 0 4 0"/></svg>`,
  arrow: `<svg ${STROKE}><path d="M5 12h14M13 6l6 6-6 6"/></svg>`,
  brain: `<svg ${STROKE}><path d="M9.5 3a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3.5 3.5 0 0 0 1.5 6 3 3 0 0 0 6 .5v-12A2.5 2.5 0 0 0 9.500 3z"/><path d="M14.5 3a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3.5 3.5 0 0 1-1.5 6 3 3 0 0 1-6 .5"/></svg>`,
  pin: `<svg ${STROKE}><path d="M12 17v5M8 3h8l-1 6 3 4H6l3-4-1-6z"/></svg>`,
  wand: `<svg ${STROKE}><path d="M5 19 16 8M14 4l.8 2.200L17 7l-2.2.8L14 10l-.8-2.200L11 7l2.2-.8L14 4zM19 13l.5 1.500L21 15l-1.5.5L19 17l-.5-1.500L17 15l1.5-.5L19 13z"/></svg>`,
  face: `<svg ${STROKE}><rect x="3.5" y="6" width="17" height="14.5" rx="6"/><path d="M9.5 12v2.200M14.5 12v2.200M11.5 6c0-1.6.9-2.7 2.6-2.9"/></svg>`,
  desk: `<svg ${STROKE}><rect x="3" y="4.5" width="18" height="15" rx="3"/><path d="M14.5 4.500v15"/></svg>`,
  cards: `<svg ${STROKE}><rect x="3.5" y="3.5" width="7" height="7" rx="2.2"/><rect x="13.5" y="3.5" width="7" height="7" rx="2.2"/><rect x="3.5" y="13.5" width="7" height="7" rx="2.2"/><rect x="13.5" y="13.500" width="7" height="7" rx="2.2"/></svg>`,
  wheel: `<svg ${STROKE}><circle cx="12" cy="12" r="8.500"/><circle cx="12" cy="12" r="2.200"/><path d="M12 3.500v6.300M4.600 16.200l5.500-3.100M19.400 16.200l-5.500-3.100"/></svg>`,
  lock: `<svg ${STROKE}><rect x="5" y="11" width="14" height="10" rx="3"/><path class="sh" d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>`,
  tick: `<svg ${STROKE}><path d="M5 12.500l4.5 4.500L19 7.500"/></svg>`,
  apps: `<svg ${STROKE}><rect x="3.5" y="3.500" width="7" height="7" rx="2.200"/><rect x="13.5" y="3.500" width="7" height="7" rx="2.200"/><rect x="3.5" y="13.500" width="7" height="7" rx="2.200"/><path d="M17 13.500v7M13.500 17h7"/></svg>`,
};
SVGS.radar = `<svg ${STROKE}><circle cx="12" cy="12" r="8.500"/><circle cx="12" cy="12" r="4.200"/><path d="M12 12l5.600-5.600"/><circle cx="12" cy="12" r="0.900" fill="currentColor"/></svg>`;
SVGS.plane = `<svg ${STROKE}><path d="M21 4 3 11l6 2.300L11 20l3.200-4.500L19 19z"/><path d="M9 13.300 21 4"/></svg>`;
SVGS.link = `<svg ${STROKE}><path d="M10 14a4.500 4.500 0 0 0 6.400 0l3-3a4.500 4.500 0 0 0-6.400-6.400l-1 1"/><path d="M14 10a4.500 4.500 0 0 0-6.400 0l-3 3a4.500 4.500 0 0 0 6.400 6.400l1-1"/></svg>`;
SVGS.today = `<svg ${STROKE}><circle cx="12" cy="12" r="3.800"/><path d="M12 3v2.200M12 18.800V21M3 12h2.200M18.800 12H21M5.600 5.600l1.600 1.600M16.800 16.800l1.600 1.600M5.600 18.400l1.600-1.600M16.800 7.200l1.600-1.600"/></svg>`;
SVGS.made = `<svg ${STROKE}><path d="M4.5 6.5A2.5 2.5 0 0 1 7 4h6l6.500 6.500V17a3 3 0 0 1-3 3H7a2.500 2.500 0 0 1-2.500-2.500z"/><path d="M13 4v4a2.500 2.500 0 0 0 2.500 2.500h4"/><path d="M8.500 15.500h5"/></svg>`;
SVGS.tasks = `<svg ${STROKE}><circle cx="6" cy="7" r="2.300"/><path d="M11.500 7H20"/><circle cx="6" cy="17" r="2.300"/><path d="M11.500 17H20"/></svg>`;
SVGS.menu = `<svg ${STROKE}><path d="M5 8h14M5 16h8"/></svg>`;
SVGS.voice = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.400" stroke-linecap="round"><path d="M5 10v4M9.500 6.500v11M14.500 9v6M19 11v2"/></svg>`;
SVGS.screen = `<svg ${STROKE}><rect x="3.500" y="5" width="17" height="11.500" rx="2.600"/><path d="M9 20h6M12 16.500V20"/></svg>`;
SVGS.bulb = `<svg ${STROKE}><path d="M9 17.500h6M10 20.500h4"/><path d="M12 3.500a6 6 0 0 0-3.600 10.800c.6.500 1 1.200 1.100 2h5c.1-.8.500-1.500 1.100-2A6 6 0 0 0 12 3.500z"/></svg>`;
SVGS.search = `<svg ${STROKE}><circle cx="11" cy="11" r="6.500"/><path d="M16 16l4 4"/></svg>`;
SVGS.dots = `<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5.500" cy="12" r="1.600"/><circle cx="12" cy="12" r="1.600"/><circle cx="18.500" cy="12" r="1.600"/></svg>`;
SVGS.x = `<svg ${STROKE}><path d="M6.500 6.500l11 11M17.500 6.500l-11 11"/></svg>`;
SVGS.out = `<svg ${STROKE}><path d="M14 5h5v5M19 5l-8 8"/><path d="M11 6H7.500A2.500 2.500 0 0 0 5 8.500v8A2.500 2.500 0 0 0 7.500 19h8a2.500 2.500 0 0 0 2.500-2.500V13"/></svg>`;
// Rafiq's own page (1.72): three places in the dock under the box (the chat, his tasks, what he made); his own pages
// are lines in the drawer
const TABS = [["chat", "Chat", "chat"], ["tasks", "Tasks", "tasks"], ["made", "Made", "made"]];
const HIS = ["brain", "apps", "can", "memory", "people", "vault", "routines", "triggers", "look", "settings"];
/** A date written 2026-12-07 inside an Arabic line is turned round by the browser (07-12-2026): keep it left to right. */
const datesLtr = (text) => String(text ?? "").split(/(\d{4}-\d{2}(?:-\d{2})?)/).map((part, i) => (i % 2 ? el("bdi", { dir: "ltr" }, part) : part));
const vico = (n) => (SVGS[n] ? el("span.ico", { html: SVGS[n] }) : ico(n));
// what a trigger waits on: icon, name, its colour, an example
const TRIG_KINDS = { app: ["apps", "Mail and apps", "#7c8cff", "a mail from Sara, a new event, an issue"], page: ["globe", "A web page", "#2fc39a", "a price drops, tickets open, a word appears"],
  folder: ["folder", "A folder", "#f0a23b", "a file lands in Downloads"], hook: ["link", "A link", "#ef6fb1", "your shop, a script or a Shortcut calls it"] };
const IDEAS = ["a sleepy orange cat", "a tiny robot with a big antenna", "a friendly ghost", "a cactus in sunglasses", "a wise old owl", "a little green dragon",
  "a fluffy cloud", "a space astronaut fox"];
const PAPERS = { About: "#ffe27a", Preference: "#b9f3c9", Person: "#ffb3a1", Project: "#ffd3a6", Decision: "#b8ece6", Goal: "#ffc2dc", Routine: "#bcd9ff",
  Lesson: "#e2c8ff", "": "#f3e8cf" };
// what it says in its bubble, by how it talks (peers.PERSONALITIES); Calm and Professional keep quiet
const QUIPS = {
  funny: {
    poke: ["Hey! That tickles.", "Boop received.", "I'm working here! …okay, I'm not.", "Do that again and I'm telling AFH.", "*happy robot noises*"],
    dizzy: "Whoa. Who spun the room?",
    hi: ["Hey! What are we doing today?", "There you are. I was getting bored.", "Reporting for duty. Mostly."],
    brain: ["Ooh. Big brain time.", "New brain, who dis?", "I can feel the tokens."],
    max: "Maximum effort. Hold my crest.",
    look: ["New paint. Who's this handsome guy?", "I look good. Admit it.", "Fashion week called."],
    plug: (n) => `${n}? Fancy.`,
    app: (n) => `${n}! Now we're cooking.`,
    morph: (n) => `Ta-da! Call me ${n}.`,
    pin: "Pinned. I never forget. Almost never.",
    safe: "I saw nothing. As always.",
  },
  warm: {
    poke: ["Hi there!", "I'm right here.", "That's nice."],
    dizzy: "Wheee!",
    hi: ["Good to see you.", "Hello again!"],
    brain: ["That feels good. Thank you."],
    look: ["I like it."],
    plug: (n) => `${n} is in. Thank you!`,
    app: (n) => `${n} is in. I'll take good care of it.`,
    morph: (n) => `I'm ${n} now.`,
    pin: "I'll remember that.",
  },
};
const FEATURED = ["openai", "anthropic", "gemini", "openrouter", "kimi", "zai-coding", "deepseek", "qwen", "xai", "mistral", "groq", "azure", "amazon-bedrock", "ollama", "lmstudio"];

/** An app was connected, switched or dropped on this computer: the open Apps page follows. */
export function onAppsEvent() {
  page?.apps?.();
}

export function openAgent(ctx, opts = {}) {
  if (ctx) lastCtx = ctx;
  if (page) { if (opts.view) page.show(opts.view); if (opts.device) page.device(); return; }
  hidePsst();
  const open = new Set(), trails = new Set(), drafts = { text: "", files: [], replies: {}, fact: "", name: null, instr: null, become: "" };
  const cache = new Map(), sigs = {};
  let timer = 0, shotTimer = 0, blinkTimer = 0, saveTimer = 0, sayTimer = 0, atBottom = true, sending = false, picked = {}, shot = null, awake = null;
  let view = VIEWS.some(([k]) => k === opts.view) ? opts.view : "chat", cameFrom = "chat", drawerOpen = false, swapAt = 0, look = null, preview = "", colourRev = 0, primed = false, pendingText = "";
  let meetWas = false, meetStep = -1, meetSeen = false, meetWhere = "here", meetName = null, closing = false, lastId = null, lastState = "", typingAt = 0;
  let px = 0, py = 0, lookRaf = 0, pokes = [], quipN = 0, streaming = false, entered = false, greeted = false, homeWas;
  let sentAt = 0, readFor = 0, readTimer = 0, idleTimer = 0, watching = false, hint = "";
  let vaultItems = null, vaultKinds = vaultTypes(), vaultBusy = false, vaultForm = null, vaultRev = 0, memArea = "all";
  let people = null, peopleBusy = false, peopleRev = 0, peopleInvite = null, peopleJoin = { link: "", from: null }, peopleOpen = null, peopleName = null, peopleEdit = false;
  const peopleHist = {};
  let trigForm = null, trigBusy = false, trigRev = 0;
  // Today: what was put at the back of the pile, what was just answered (it can be taken back for a moment), the task
  // that is open, and when his page was last open (for "While you were away")
  const gone = new Set();
  let undo = null, taskSeg = "today", taskOpen = null, taskQ = null, madeKind = "all", madeSort = "recent", madeGrid = local("afh-agent-made") === "grid";
  let chipsFor = null, health = null, healthAt = 0, resetAsk = "", resetApps = true;
  let models = null, modelsBusy = false, brainRev = 0, brainQ = "", brainProv = "", flip = false, fresh = new Set(), pv = null, providers = null, tilted = null;
  let body3d = null, own = null, glOff = false;
  let apps = null, appsP = null, appsQ = "", appsCat = "", appsTimer = 0, apWait = null, apShown = null, pvTop = 0;
  const goingApps = new Set(), freshApps = new Set(); // apps whose sign-in is being opened, and apps that just came in
  let regQ = "", regRows = null, regErr = "", regTimer = 0, regPaint = null;
  // the desk opens by itself while its browser is open (deskAuto), or stays as you left it
  let deskOpen = local("afh-agent-desk") === "1" && innerWidth > 1180, deskAuto = false;
  const once = (k, sig, fn) => { if (sigs[k] !== sig) { sigs[k] = sig; fn(); } };
  const reduced = still;

  // Rafiq's own page (1.72). One calm column: the chat is home. Over it float a few round glass buttons: back to AFH
  // and his drawer on the left, he himself (alive) in the middle, his apps and his brain on the right. Under the box
  // you write in is the dock: the chat, his tasks, what he made, and beside it the round button of his computer.
  const root = el("div.ac.ag-app.du#agent-app", { dir: "ltr", dataset: { view, desk: deskOpen ? "1" : "" } });
  const nameEl = el("div.rq-name", { "aria-hidden": "true" });
  const bodyBox = el("div.rq-body", { title: "Poke it" });
  const sayEl = el("div.rq-say", { dir: "auto" });
  const plateEl = el("button.du-plate", { type: "button", hidden: true });
  const orb = el("div.du-orb", bodyBox);
  const titleEl = el("div.du-title");
  const backBtn = el("button.du-round.du-back", { type: "button", title: "Back to AFH (Esc)", on: { click: () => (HIS.includes(view) || (view === "tasks" && taskOpen) ? goBack() : close()) } }, vico("back"));
  const menuBtn = el("button.du-round.du-menu", { type: "button", title: "Its pages", html: SVGS.menu, on: { click: () => toggleDrawer(true) } });
  const tools = el("div.du-glass.du-top-r");
  const top = el("header.du-top", el("div.du-top-l", backBtn, menuBtn), el("div.du-top-c", orb, titleEl, sayEl, plateEl), tools);
  const drawer = el("aside.du-drawer", { "aria-hidden": "true" });
  const scrim = el("div.du-scrim", { on: { click: () => toggleDrawer(false) } });
  const intro = el("div.rq-intro");
  const thread = el("div.ac-thread");
  const tail = el("div.ac-tail");
  const scroll = el("div.ac-scroll", el("div.ac-col", intro, thread, tail));
  const ta = el("textarea.ac-input", { rows: 1, dir: "auto" });
  const sendBtn = el("button.ac-send", { type: "button" });
  const plusBtn = el("button.ac-plus", { type: "button", title: "More", html: icon("plus") });
  const micBtn = el("button.ac-mic", { type: "button", title: "Speak — your words are typed here", html: icon("mic") });
  const box = el("div.ac-box", plusBtn, ta, micBtn, sendBtn);
  const chips = el("div.ac-chips", { hidden: true });
  const pick = el("input", { type: "file", multiple: true, hidden: true, tabIndex: -1 });
  const island = el("div.rq-island", chips, box, pick);
  const nav = el("nav.du-tabs");
  const deskBtn = el("button.du-round.du-desk-btn", { type: "button", html: SVGS.screen, on: { click: () => toggleDesk() } });
  const foot = el("footer.du-foot", island, el("div.du-dock", nav, deskBtn));
  const pageIn = el("div.ag-page-in");
  const pageBox = el("section.ag-page", pageIn);
  const meet = el("div.ac-meet");
  const main = el("main.rq-main", el("section.rq-chat", scroll), pageBox, meet);
  const desk = el("aside.rq-desk");
  root.append(el("div.ag-drag"), main, foot, top, desk, scrim, drawer);
  // he sits on the box, however tall it grows (a long message, files on it)
  const seat = new ResizeObserver(() => root.style.setProperty("--fh", foot.offsetHeight + "px"));
  seat.observe(foot);
  const appEl = document.getElementById("app");
  const btn = btnEl();
  if (btn) { btn.dataset.unread = ""; paintButton(); }
  window.afh?.agentAwake?.get().then((v) => { awake = !!v; render(); }).catch(() => {});

  const L = () => fullLook(look || chat?.profile?.look || savedLook());
  const moving = () => L().motion !== "off" && !reduced();
  const lively = () => L().motion === "full" && !reduced();
  const narrow = () => innerWidth <= 900;
  const name = () => chat?.profile?.name || savedName() || DEFAULT_NAME;
  const mood = () => chat?.profile?.personality || "funny";
  const busy = () => chat?.state === "working" || chat?.state === "waiting";
  // after you send, he reads it first (a moment that grows with how much you wrote), then he types
  let readId = null, readAt = 0;
  // he reads your newest message for a moment once he really started on it (the seen time from his computer); an older
  // AFH there does not say, and then it is a moment after you sent it
  const reading = () => {
    const msgs = chat?.messages || [];
    if (!msgs.some((b) => b.role === "user" && b.seen)) return chat?.state === "working" && !chat.doing && Date.now() - sentAt < readFor && !liveText();
    const u = [...msgs].reverse().find((b) => b.role === "user");
    if (!u?.seen) return false;
    if (readId === null) { readId = u.id; return false; } // read before this page opened
    if (u.id !== readId) { readId = u.id; readAt = Date.now(); clearTimeout(readTimer); readTimer = setTimeout(() => { sigs.nav = ""; render(); }, (readFor || 1300) + 30); }
    return chat?.state === "working" && !chat.doing && Date.now() - readAt < (readFor || 1300) && !liveText();
  };
  const liveText = () => { const m = chat?.messages?.at?.(-1); return !!(m?.role === "agent" && m.live && m.text); };
  const baseState = () => {
    const remote = remoteHome();
    if (chat?.error || (remote && !remote.online)) return "asleep";
    if (chat?.state === "waiting") return "waiting";
    if (chat?.state === "working") return chat.doing ? "working" : reading() ? "awake" : "thinking";
    return "awake";
  };
  // ---- design A, "The Office": he hands work to an AFH session, says one line and goes out to do it; the chat marks when
  // he left and came back, and his report carries the session, to open it or carry it on at another computer ----
  const ENDS = ["done", "failed", "stopped"];
  const jobs = () => chat?.jobs || [];
  const outJobs = () => jobs().filter((j) => !j.ended && !ENDS.includes(j.state));
  const awayOn = () => (chat?.state === "idle" || !chat?.state) ? outJobs().at(-1) : null;
  let jobsWas = 0, bodyWas = null;
  const OFFICE = {
    server: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="4" y="4" width="16" height="7" rx="1.5"/><rect x="4" y="13" width="16" height="7" rx="1.5"/><path d="M8 7.5h.01M8 16.5h.01"/></svg>',
    case: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M3 13h18"/></svg>',
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 10l-5 5 5 5"/><path d="M20 4v7a4 4 0 0 1-4 4H4"/></svg>',
  };
  const jobWhere = (j) => j.via === "self" ? (remoteHome()?.name || homeName()) : (j.name || "a computer");
  const jobHere = (j) => j.via === "self" && !remoteHome(); // its session is on this very computer
  const since = (ms) => { const s = Math.max(0, Math.floor((Date.now() - ms) / 1000)), two = (n) => String(n).padStart(2, "0");
    return s >= 3600 ? `${Math.floor(s / 3600)}:${two(Math.floor(s % 3600 / 60))}:${two(s % 60)}` : `${two(Math.floor(s / 60))}:${two(s % 60)}`; };
  let sinceTimer = 0;
  let awayLook = false;
  const tickSince = () => {
    const ns = root.querySelectorAll("[data-since]");
    ns.forEach((n) => { n.textContent = since(Number(n.dataset.since)); });
    if (ns.length && !sinceTimer) sinceTimer = setInterval(tickSince, 1000);
    else if (!ns.length && sinceTimer) { clearInterval(sinceTimer); sinceTimer = 0; }
  };
  const moveJob = async (j, btn) => {
    let to = "";
    if (j.via === "self") {
      let rows = [];
      try { rows = ((await api.get("/api/computers")).computers || []).filter((c) => c.online); } catch (e) { toast(e.message, "err", 6000); return; }
      const me = over?.self;
      if (remoteHome() && me?.id) rows = [{ id: me.id, name: `${me.name} (this computer)`, online: true }, ...rows.filter((c) => c.id !== me.id)];
      rows = rows.filter((c) => c.id !== remoteHome()?.id);
      if (!rows.length) { toast("No other computer of yours is online. Open AFH there, signed in to the same account.", "err", 7000); return; }
      const pick = rows.length === 1 ? rows[0] : await new Promise((done) => popover(btn, rows.map((c) => ({ title: c.name, icon: "monitor", onSelect: () => done(c) })),
        { align: "right", width: 240, onClose: () => done(null) }));
      if (!pick) return;
      to = pick.id;
    }
    btn.classList.add("moving"); btn.disabled = true;
    btn.querySelector("span").textContent = "Moving…";
    const ok = await act(() => api.post("/api/agent/chat/move", { id: j.id, to }));
    btn.classList.remove("moving"); btn.disabled = false;
    if (ok) toast("Moved: its files, chat and context go on there", "ok", 5000);
  };
  const statusText = () => {
    const remote = remoteHome();
    if (chat?.error) return chat.error;
    if (remote && !remote.online) return `Asleep: ${remote.name} is offline`;
    if (chat?.state === "waiting") return "Needs you";
    if (awayOn()) return `Busy · ${awayOn().title || "on a task"}`;
    if (chat?.state === "working" && typeof chat.typing === "boolean") return reading() ? "Reading…" : chat.typing ? "Typing…" : "Busy"; // dots only while he really writes
    if (chat?.state === "working") return chat.doing ? "Working" : reading() ? "Reading…" : "Typing…"; // like a person in a chat app; what it does is under it and on the desk
    return "Awake";
  };
  // What he is doing, on a small plate that hangs from his round: a sign, a few words, and how long he has been out
  // when he is away at a session. Awake with nothing going on, he says nothing and there is no plate.
  const plateInfo = () => {
    const remote = remoteHome();
    if (!chat) return null;
    if (chat.error || (remote && !remote.online)) return { text: remote && !remote.online ? "Asleep" : "Not reachable", tone: "quiet", ico: "moon", tip: statusText() };
    if (chat.check) return { text: "A robot check", tone: "warn", ico: "shield", go: "screen" };
    if (chat.state === "working" && chat.paused) return { text: "Paused", tone: "quiet", ico: "pause", go: "menu" };
    if (chat.state === "waiting") return { text: "Needs you", tone: "warn", ico: "alert", go: "tail" };
    const away = awayOn();
    if (away?.lost) return { text: `Waiting for ${jobWhere(away)}`, tone: "quiet", ico: "moon", since: away.lost, go: "task", job: away.id,
      tip: `${away.title || "A session"}: no word from ${jobWhere(away)} since ${clock(away.lost)}. It carries on by itself when that computer is back.` };
    if (away) return { text: away.title || "A session", ico: "external", since: away.sent, go: "task", job: away.id, act: "run" };
    if (chat.state !== "working") return null;
    if (reading()) return { text: "Reading…", ico: "eye", go: "menu", act: "read" };
    const k = chat.doing || "";
    if (chat.typing === true || (!k && typeof chat.typing !== "boolean")) return { text: "Typing…", ico: "edit", go: "menu", act: "write" };
    return { text: k ? stepWords(k) : "Working", ico: STEP_ICON[k] || "zap", go: "menu", act: ACT_OF[k] || "think" };
  };
  // what his eyes play for a step
  const ACT_OF = { websearch: "search", grep: "search", glob: "search", list: "search", webfetch: "read", read: "read", write: "write", edit: "write", patch: "write", memory: "write",
    shell: "run", computer: "run", agent: "run", browser: "browse", chrome: "browse" };
  const drawPlate = () => {
    const pi = plateInfo();
    plateEl.hidden = !pi;
    if (!pi) return;
    plateEl.className = `du-plate${pi.tone ? " " + pi.tone : ""}`;
    plateEl.title = pi.tip || (pi.go === "menu" ? "Hold it after this step, stop it, or watch its screen" : pi.go === "task" ? "See this task" : pi.go === "screen" ? "Open its screen" : "");
    // while he works the sign is the AFH mark itself, working (one mark everywhere: no dots, no bars); it is kept across
    // his steps so its motion never starts over. Asleep, paused or waiting for you, the plate keeps its plain sign.
    const mk = pi.act ? plateEl.querySelector("i.mk") || el("i.mk", logoNode({ size: 22, working: moving() })) : null;
    if (mk && mk.parentNode === plateEl && plateEl.children.length === (pi.since ? 3 : 2)) {
      plateEl.children[1].textContent = pi.text;
      if (pi.since) { plateEl.children[2].dataset.since = pi.since; plateEl.children[2].textContent = since(pi.since); }
      return;
    }
    plateEl.replaceChildren(mk || el("i", { html: icon(pi.ico) }), el("span", { dir: "auto" }, pi.text), pi.since ? el("time", { "data-since": pi.since }, since(pi.since)) : "");
    if (moving()) { plateEl.classList.remove("landing"); void plateEl.offsetWidth; plateEl.classList.add("landing"); }
  };
  plateEl.addEventListener("click", () => {
    const pi = plateInfo();
    if (!pi) return;
    if (pi.go === "task") openTask(pi.job);
    else if (pi.go === "screen") dev.open(true);
    else if (pi.go === "tail") scroll.scrollTo({ top: scroll.scrollHeight, behavior: moving() ? "smooth" : "auto" });
    else if (pi.go === "menu") {
      popover(plateEl, [
        { title: chat?.paused ? "Let it go on" : "Pause after this step", icon: chat?.paused ? "play" : "pause", onSelect: () => act(() => api.post("/api/agent/chat/pause", { on: !chat?.paused })) },
        { title: "Stop", icon: "stop", onSelect: () => act(() => api.post("/api/agent/chat/stop", {})) },
        { title: "Watch its screen", icon: "monitor", onSelect: () => (innerWidth > 1180 ? toggleDesk(true) : dev.open()) },
      ], { align: "left", width: 240 });
    }
  });
  // At work his eyes play what he is doing: a wide sweep while he searches, along the lines while he reads, down on his
  // words while he writes, up and away while he thinks. It runs only while he works and the chat is in view.
  let actNow = "", actTimer = 0, actT = 0;
  const actTick = () => {
    if (closing || document.hidden || view !== "chat" || !moving() || preview || listening()) return;
    actT += 0.1;
    const a = actT * 2.4;
    if (actNow === "search") R.look(Math.sin(a) * 0.95, -0.05 + Math.sin(a * 2) * 0.1);
    else if (actNow === "read") { const line = (actT * 0.9) % 1; R.look((line * 2 - 1) * 0.8, 0.25 + (Math.floor(actT * 0.9) % 3) * 0.16); }
    else if (actNow === "write") R.look(Math.sin(a * 3) * 0.3, 0.75);
    else if (actNow === "browse") R.look(Math.sin(a) * 0.8, Math.cos(a) * 0.45);
    else if (actNow === "run") { R.look(0, 0.15); if (Math.round(actT * 10) % 14 === 0) R.nod(); }
    else R.look(-0.55 + Math.sin(a) * 0.18, -0.7);
  };
  const setAct = (k) => {
    if (k === actNow) return;
    const was = actNow;
    actNow = k;
    clearInterval(actTimer);
    actTimer = k ? setInterval(actTick, 100) : 0;
    if (!k && was && !awayLook) R.look(0, 0);
  };
  const modelInfo = () => chat?.abilities?.model || {};
  const modelLabel = () => { const m = modelInfo(); return m.id ? `${m.name || m.id}${m.variant ? " · " + m.variant : ""}` : "Pick a model"; };
  const livesText = () => { const remote = remoteHome(); return remote ? `${remote.name} · always on` : `${homeName()} · ${awake ? "stays awake" : "while AFH is open"}`; };
  const live = (look_, st, cls = "") => avatar(look_, st, cls + ".rq-live");
  const clock = (at, short) => new Date(at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", ...(short ? { hour12: false } : {}) });
  const stagger = (node) => node.querySelectorAll(".st, .sg").forEach((n, i) => n.style.setProperty("--i", Math.min(i, 14)));

  // ---- his body on the stage: the 3D Rafiq, or the face he drew himself (and where 3D cannot be drawn): the same verbs either way ----
  const flat = (cls, ms) => { if (!own) return; own.classList.remove(cls); void own.offsetWidth; own.classList.add(cls); setTimeout(() => own?.classList.remove(cls), ms); };
  /** A move of its own character, played once (look.moves: joy, oops, hello). False when it has none: the built-in one plays. */
  const playOnce = (key) => { const m = own && L().avatar ? (L().moves || {})[key] : ""; if (!m || !MOVE_ONCE[m]) return false; flat("once-" + m, MOVE_ONCE[m] + 40); return true; };
  const R = {
    state: (s) => { if (body3d) body3d.state(s); else if (own && !own.classList.contains("s-" + s)) own.className = own.className.replace(/\bs-\w+/g, "").trim() + " s-" + s; },
    look: (x, y) => {
      if (body3d) body3d.look(x, y);
      else if (own) { const c = (v) => Math.max(-1, Math.min(1, v)); own.style.setProperty("--ex", (c(x) * 4.2).toFixed(2) + "px"); own.style.setProperty("--ey", (c(y) * 3.2).toFixed(2) + "px"); own.style.setProperty("--hr", (c(x) * 5).toFixed(2) + "deg"); }
    },
    blink: () => (body3d ? body3d.blink() : flat("blink", 320)),
    hop: (p = 1) => { if (moving()) body3d ? body3d.hop(p) : (p >= 0.8 && playOnce("joy")) || flat("joy", 520); },
    poke: () => { if (moving()) body3d ? body3d.poke() : playOnce("hello") || flat("boop", 420); },
    hello: () => { if (moving()) body3d ? body3d.joy(900) : playOnce("hello") || flat("joy", 520); },
    oops: () => { if (moving()) body3d ? body3d.poke() : playOnce("oops") || flat("boop", 420); },
    nod: () => { if (moving()) body3d ? body3d.nod() : flat("nod", 340); },
    joy: (ms) => { if (moving()) body3d ? body3d.joy(ms) : playOnce("joy") || flat("joy", 520); },
    spin: (n = 1) => { if (lively()) body3d ? body3d.spin(n) : flat("dizzy", 1150); },
    flash: () => { if (moving()) body3d ? body3d.flash() : flat("morph", 720); },
    talk: (on) => { if (body3d) body3d.talk(!!on && moving()); else own?.classList.toggle("talk", !!on && moving()); },
    /** He feels it with his whole body (an emoji or love, laugh, sad…); `strength` below 1 is a hint while you are still typing. */
    feel: (what, ms, strength = 1) => { if (!moving()) return; if (body3d) body3d.feel(what, ms, strength); else if (strength >= 1) flat("joy", 520); },
    /** Leaning in toward what you write (x, y as for look), or back to himself. */
    watch: (on, x = 0, y = 0) => { if (body3d) body3d.watch(on, x, y); else if (on) R.look(x, y); },
    idle: (move) => { if (lively()) body3d?.idle(move); },
    /** His crest: a strand runs for each job he follows (up to three); one beat of a strand when its job ends. */
    strands: (n) => body3d?.strands(n),
    beat: (i) => { if (moving()) body3d?.beat(i); },
  };
  // his personality shows when nothing is going on: his own little moves, now and then
  const idleLoop = () => {
    clearTimeout(idleTimer);
    const P = persona(L());
    idleTimer = setTimeout(() => {
      if (!closing && entered && !busy() && !watching && !preview && !document.hidden && view === "chat") {
        const m = P.idle[Math.floor(Math.random() * P.idle.length)];
        R.idle(m);
        if (Math.random() < 0.3) mini?.idle(m);
      }
      if (!closing) idleLoop();
    }, P.every * (0.7 + Math.random() * 0.6));
  };
  const drawBody = () => {
    const l = L();
    if (!l.avatar && !glOff) {
      if (!body3d) {
        const c = el("canvas.rq-3d");
        bodyBox.replaceChildren(c);
        body3d = createRafiq(c, { floor: false, zoom: 1.06, max: 560 });
        own = null;
        if (!body3d) { glOff = true; drawBody(); return; }
        body3d.style(l, true);
      } else body3d.style(l, !entered);
    } else {
      if (body3d) { body3d.destroy(); body3d = null; }
      own = avatar(l, preview || baseState(), ".rq-own");
      own.dataset.track = "1";
      bodyBox.replaceChildren(own);
      if (entered) flat("morph", 720);
    }
    root.dataset.gl = body3d ? "1" : "";
  };
  const wave = () => { if (!moving()) return; nameEl.classList.remove("wave"); void nameEl.offsetWidth; nameEl.classList.add("wave"); setTimeout(() => nameEl.classList.remove("wave"), 1300); };
  /** A word from him, in the bubble beside his head. */
  const say = (text, ms = 2400) => {
    if (!text || closing) return;
    sayEl.textContent = text;
    sayEl.classList.add("on");
    R.talk(true);
    setTimeout(() => R.talk(streaming), Math.min(900, ms / 2));
    clearTimeout(sayTimer);
    sayTimer = setTimeout(() => sayEl.classList.remove("on"), ms);
  };
  const quip = (kind, arg) => {
    const q = moving() ? QUIPS[mood()]?.[kind] : null;
    return !q ? "" : typeof q === "function" ? q(arg) : Array.isArray(q) ? q[quipN++ % q.length] : q;
  };
  /** You poked him: a squash and a word; five quick pokes spin him round. */
  bodyBox.addEventListener("pointerdown", () => {
    if (view !== "chat" && meetStep < 0) { setView("chat"); return; } // in the corner of a page: a tap goes back to the chat
    const now = Date.now();
    pokes = [...pokes.filter((t) => now - t < 1600), now];
    if (pokes.length >= 5) { pokes = []; R.spin(2); say(quip("dizzy")); } else { R.poke(); say(quip("poke")); }
  });
  // his eyes: on the pointer, and on the box while you write to him
  const listening = () => document.activeElement === ta && !!ta.value.trim() && Date.now() - typingAt < 4000;
  const toBox = () => {
    const r = bodyBox.getBoundingClientRect(), b = box.getBoundingClientRect();
    if (!r.width) return;
    // his eyes run along your line as it grows: from the right for Arabic, from the left for English
    const along = Math.min(b.width - 60, 70 + ta.value.length * 7);
    const x = rtl(ta.value) ? b.right - along : b.left + along;
    watching = true;
    R.watch(true, Math.max(-1, Math.min(1, (x - r.left - r.width / 2) / 520)), Math.max(-1, Math.min(1, (b.top + 20 - r.top - r.height / 2) / 420)));
  };
  const unwatch = () => { if (!watching) return; watching = false; hint = ""; R.watch(false); };
  const onMove = (e) => {
    px = e.clientX; py = e.clientY;
    if (lookRaf || !moving()) return;
    lookRaf = requestAnimationFrame(() => {
      lookRaf = 0;
      if (preview || listening() || awayLook) return; // out at work: his eyes stay on it
      if (watching) unwatch();
      const r = bodyBox.getBoundingClientRect();
      if (r.width) R.look((px - r.left - r.width / 2) / 520, (py - r.top - r.height / 2) / 420);
    });
  };
  window.addEventListener("pointermove", onMove, { passive: true });
  const cheer = () => { R.joy(1000); wave(); };
  /** It took on a new identity (the identity tool): a flash, a turn, and it says who it is now. */
  const morph = () => { R.flash(); R.spin(1); wave(); say(quip("morph", name()) || `I'm ${name()} now.`, 3200); };

  // ---- coming in and going back: a ring of its colour opens from the sidebar button, and the app opens just behind it ----
  const setOrigin = () => {
    const r = document.querySelector("#btn-agent .ag-ico")?.getBoundingClientRect();
    const seen = r && r.width && r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight;
    root.style.setProperty("--ox", (seen ? r.left + r.width / 2 : 44) + "px");
    root.style.setProperty("--oy", (seen ? r.top + r.height / 2 : innerHeight - 44) + "px");
  };
  const arrived = () => { entered = true; root.classList.add("still"); if (!closing && appEl) appEl.style.visibility = "hidden"; render(); };
  const enter = () => {
    setOrigin();
    if (!moving()) { arrived(); return; }
    const wipe = el("div.rq-wipe");
    for (const k of ["--ox", "--oy", "--c1"]) wipe.style.setProperty(k, root.style.getPropertyValue(k));
    root.before(wipe);
    mini?.hop(1.3);
    void root.offsetWidth;
    wipe.classList.add("go");
    root.classList.add("open", "in");
    R.spin(1);
    setTimeout(() => R.hop(1.1), 650);
    setTimeout(() => { wipe.remove(); if (!closing) arrived(); }, 1150);
    setTimeout(() => root.classList.remove("in"), 1800); // the entrance has played; later changes animate on their own
  };
  const leave = () => new Promise((done) => {
    if (appEl) appEl.style.visibility = "";
    if (!moving()) { done(); return; }
    setOrigin();
    root.classList.add("open");
    root.classList.remove("still", "in");
    void root.offsetWidth;
    root.classList.add("out");
    setTimeout(done, 520);
  });
  const close = async () => {
    if (closing) return;
    if (undo) { const u = undo; undo = null; clearTimeout(u.timer); u.go().catch(() => {}); } // an answer still waiting to go: it goes now
    closing = true;
    clearTimeout(timer); clearTimeout(shotTimer); clearTimeout(blinkTimer); clearTimeout(sayTimer); clearTimeout(idleTimer); clearTimeout(readTimer); clearInterval(actTimer);
    window.removeEventListener("afh-rafiq-built", onBuilt);
    seat.disconnect();
    dev.destroy();
    window.removeEventListener("keydown", onKey, true);
    window.removeEventListener("pointermove", onMove);
    if (saveTimer) { clearTimeout(saveTimer); saveLook(); }
    const merry = lively();
    page = null;
    await leave();
    body3d?.destroy();
    body3d = null;
    root.remove();
    document.body.classList.remove("agent-open");
    refreshAgentButton();
    if (merry) { mini?.hop(1.2); mini?.joy(700); }
  };

  // Esc: the provider page, the welcome, a page, the desk over a narrow window, then back to AFH
  const onKey = (e) => {
    if (root.querySelector(".rc")) return; // a call is on: its own Esc hangs up
    if (dev.shown()) { // its browser's window is open: Esc closes it, unless you are driving (then the page gets every key)
      if (e.key === "Escape" && !dev.driving() && !document.querySelector(".scrim")) { e.stopImmediatePropagation(); dev.close(); }
      return;
    }
    if (e.key !== "Escape" || document.querySelector(".scrim") || document.querySelector(".pop")) return;
    e.stopImmediatePropagation();
    if (root.querySelector(".ac-view")) root.querySelector(".ac-view").remove();
    else if (pv) closePv();
    else if (meetStep >= 0) finishMeet(false);
    else if (drawerOpen) toggleDrawer(false);
    else if ((view === "tasks" && taskOpen) || HIS.includes(view)) goBack();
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
    watchScreen();
  };
  const setView = (v) => {
    if (!VIEWS.some(([k]) => k === v) || v === view) return;
    closePv(true);
    if (!HIS.includes(view)) cameFrom = view;
    view = v;
    root.dataset.view = v;
    if (v !== "tasks") taskOpen = null;
    swapAt = Date.now();
    sigs.page = "";
    preview = "";
    pageBox.scrollTop = 0;
    if (v === "brain") { loadModels(true); loadUsage(); }
    if (v === "apps") loadApps();
    render();
    if (v === "chat") { if (innerWidth > 820) ta.focus(); if (atBottom) scroll.scrollTop = scroll.scrollHeight; }
    else { R.look(0.9, 0.05); R.nod(); R.hop(0.45); }
  };
  const toggleDesk = (on = !deskOpen) => {
    deskOpen = on; deskAuto = false;
    root.dataset.desk = on ? "1" : "";
    local("afh-agent-desk", on ? "1" : "0");
    render();
  };
  page = { load, close, rehome: () => { chat = null; shot = null; cache.clear(); primed = false; lastId = null; return load(true); }, show: (v) => (v === "him" ? toggleDrawer(true) : setView(v === "today" ? "chat" : v)), apps: () => { if (apps) loadApps(); }, device: () => dev.open(), people: () => { if (people) loadPeople(); } };
  if (opts.device) setTimeout(() => { if (page && !closing) dev.open(); }, moving() ? 950 : 80); // once it has walked in

  // ---- his brain: his own model, whatever AFH's threads use. The one you pick flies into his head ----
  const pickModel = () => setView("brain");
  // ---- what is left on his plans: the sign-ins on the machine he lives on, his own model's first. Read when the window
  // opens, when the model page opens and when you press again: never on a timer ----
  let usage = null, usageBusy = false;
  const loadUsage = async (force) => {
    if (usageBusy) return;
    usageBusy = true;
    try { usage = await api.post("/api/agent/chat/usage", force ? { force: true } : {}); }
    catch (e) { usage = { usage: usage?.usage || [], error: e.message }; }
    usageBusy = false;
    if (closing) return;
    brainRev++; sigs.page = ""; sigs.tools = "";
    render();
  };
  const usLevel = (p) => (p >= 90 ? "bad" : p >= 70 ? "warn" : "ok");
  const usUntil = (ms) => {
    if (!ms) return "";
    const s = Math.round((ms - Date.now()) / 1000);
    if (s <= 0) return "resets now";
    if (s < 3600) return `resets in ${Math.max(1, Math.round(s / 60))}m`;
    if (s < 48 * 3600) return `resets in ${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`;
    return `resets ${new Date(ms).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`;
  };
  const usNum = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : `${Math.round(n || 0)}`);
  const usWins = (r) => (r?.windows || []).filter((w) => w.usedPercent != null);
  const usMoney = (b) => (b.currency === "USD" ? `$${Number(b.amount).toFixed(2)}` : `${Math.round(b.amount)} ${b.currency}`);
  const usMine = () => (usage?.usage || []).find((r) => r.current);
  /** Two thin bars inside the model chip: how much of his own plan is used. */
  const usMini = () => {
    const ws = usWins(usMine()).slice(0, 2);
    return ws.length ? el("span.rq-us-mini", { title: ws.map((w) => `${w.label}: ${Math.round(w.usedPercent)}% used${w.resetsAt ? `, ${usUntil(w.resetsAt)}` : ""}`).join("\n") },
      ws.map((w) => el("i", el(`b.${usLevel(w.usedPercent)}`, { style: { width: `${Math.min(100, w.usedPercent)}%` } })))) : null;
  };
  const usCard = (r, i) => {
    const ws = usWins(r), l = r.local?.["5h"], wk = r.local?.week;
    const body = [];
    for (const w of ws) body.push(el("div.rq-us-win", el("div.rq-us-row", el("b", w.label), el("span", `${Math.round(w.usedPercent)}% used`)),
      el("div.rq-us-bar", el(`i.${usLevel(w.usedPercent)}`, { style: { width: `${Math.min(100, w.usedPercent)}%` } })),
      el("small", `${Math.max(0, 100 - Math.round(w.usedPercent))}% left${w.resetsAt ? ` · ${usUntil(w.resetsAt)}` : ""}`)));
    if (r.balance) body.push(el("div.rq-us-row", el("b", "Balance"), el("span", usMoney(r.balance))));
    for (const x of ws.length ? [] : r.rates || []) body.push(el("div.rq-us-win", el("div.rq-us-row", el("b", `${x.label} rate limit`), el("span", `${Math.round(x.usedPercent)}% used`)),
      el("div.rq-us-bar", el(`i.${usLevel(x.usedPercent)}`, { style: { width: `${Math.min(100, x.usedPercent)}%` } }))));
    if (!ws.length && r.error) body.push(el("small.rq-us-err", `Couldn't read this plan: ${r.error}`));
    else if (!ws.length && !r.balance && !(r.rates || []).length) body.push(el("small", "This sign-in doesn't publish its limits."));
    if (l?.steps || wk?.steps) body.push(el("small.rq-us-sent", `Sent by AFH: ${usNum(l?.tokens)} tokens in 5 hours · ${usNum(wk?.tokens)} this week`));
    return el(`div.rq-us-card${r.current ? ".on" : ""}${r.limited ? ".full" : ""}.st`, { style: { "--i": i + 1 } },
      el("div.rq-us-top", providerMark(r.providerID, r.name || r.providerID, 34),
        el("span.rq-us-tx", el("b", { dir: "auto" }, r.kind || r.name || r.providerID), el("small", { dir: "auto" }, [r.plan ? `${r.plan[0].toUpperCase()}${r.plan.slice(1)}` : "", r.account].filter(Boolean).join(" · ") || (r.kind ? r.name : "API key"))),
        r.limited ? el("span.rq-us-tag.bad", "Limit reached") : r.current ? el("span.rq-us-tag", `${name()} is on it`) : null),
      body);
  };
  const usageBox = () => {
    const rows = usage?.usage || [];
    return el("div.rq-us.st",
      el("div.rq-us-head", el("b", "What's left"), el("small", { dir: "auto" }, `on the plans signed in on ${homeName()}`),
        el(`button.rq-us-again${usageBusy ? ".busy" : ""}`, { type: "button", title: "Read the numbers again", on: { click: () => loadUsage(true) } }, ico("refresh"))),
      !usage ? el("div.rq-wait", el("span.ac-spin"), "Reading the plans…")
        : rows.length ? el("div.rq-us-grid", rows.map(usCard))
        : el("p.ac-fine", usage.error ? `Couldn't read the plans on ${homeName()}: ${usage.error}` : "No plan here publishes its limits yet. Sign in to ChatGPT (plan or chat) and its windows show up here."));
  };

  const loadModels = async (again) => {
    if (modelsBusy || (models && !again)) return;
    modelsBusy = true;
    try { models = await api.post("/api/agent/chat/models", {}); } catch (e) { models = models || { models: [], model: null }; toast(e.message, "err", 6000); }
    modelsBusy = false;
    brainRev++; sigs.page = "";
    render();
  };
  const saveModel = async (ref) => {
    try {
      const r = await api.post("/api/agent/chat/model", ref);
      if (r?.messages) chat = r;
      if (models) models.model = { ...ref };
      flip = true; brainRev++; sigs.page = "";
      render();
      loadUsage();
      const chip = tools.querySelector(".rq-brain");
      if (chip && moving()) { chip.classList.remove("bump"); void chip.offsetWidth; chip.classList.add("bump"); }
      return true;
    } catch (e) { toast(e.message, "err", 6000); brainRev++; sigs.page = ""; render(); return false; }
  };
  const flyToHead = (node, done) => {
    const from = node?.getBoundingClientRect(), head = bodyBox.getBoundingClientRect();
    if (!moving() || !from?.width || !head.width) { done(); return; }
    const f = node.cloneNode(true);
    f.classList.add("rq-flyer");
    Object.assign(f.style, { left: from.left + "px", top: from.top + "px", width: from.width + "px", height: from.height + "px" });
    document.body.append(f);
    const dx = head.left + head.width / 2 - from.left - from.width / 2, dy = head.top + head.height * 0.42 - from.top - from.height / 2;
    const a = f.animate([{ transform: "none" }, { transform: `translate(${dx * 0.5}px, ${dy * 0.5 - 140}px) scale(1.5) rotate(200deg)`, offset: 0.5 },
      { transform: `translate(${dx}px, ${dy}px) scale(.2) rotate(420deg)`, opacity: 0.6 }], { duration: 720, easing: "cubic-bezier(.5,0,.4,1)" });
    a.onfinish = a.oncancel = () => { f.remove(); done(); };
  };
  const chooseModel = (m, card) => {
    const cur = models?.model || {};
    if (cur.providerID === m.providerID && cur.id === m.id) { R.poke(); return; }
    const ref = { providerID: m.providerID, id: m.id, ...(cur.variant && m.variants.includes(cur.variant) ? { variant: cur.variant } : {}) };
    pageBox.querySelectorAll(".rq-mc.on").forEach((x) => x.classList.remove("on"));
    card.classList.add("on");
    R.look(narrow() ? 0 : 0.9, 0.2);
    const mark = card.querySelector(".pv-mark");
    const saved = saveModel(ref);
    flyToHead(mark, async () => { if (await saved) { R.flash(); R.poke(); R.spin(1); say(quip("brain") || `Thinking with ${m.name || m.id} now.`); } });
  };
  const ctxPips = (c) => (c > 600e3 ? 5 : c > 300e3 ? 4 : c > 150e3 ? 3 : c > 60e3 ? 2 : c ? 1 : 0);
  const pips = (n) => el("span", [0, 1, 2, 3, 4].map((i) => el(`i${i < n ? ".f" : ""}`)));
  const untilt = () => { if (tilted) { tilted.style.setProperty("--rx", "0deg"); tilted.style.setProperty("--ry", "0deg"); tilted = null; } };
  const brainTab = () => {
    const cur = models?.model || {}, info = modelInfo(), all = models?.models || [], here = !remoteHome();
    const efforts = info.variants || [], at = efforts.indexOf(info.variant);
    const socket = el(`div.rq-socket${flip ? ".flip" : ""}.st`,
      info.id ? providerMark(info.provider, info.providerName || info.provider, 62) : el("span.rq-noglyph", vico("brain")),
      el("span.rq-socket-tx", el("small", "Thinking with"), el("b", { dir: "auto" }, info.id ? info.name || info.id : "Nothing yet"),
        el("small", info.id ? `${info.providerName || info.provider} · only ${name()} uses it` : "Pick a model below")),
      efforts.length ? el("span.rq-energy",
        el("span.rq-lv", efforts.map((v, i) => el(`button${i <= at ? ".on" : ""}`, { type: "button", title: effortLabel(v), style: { "--n": efforts.length > 1 ? i / (efforts.length - 1) : 1 },
          on: { click: () => { saveModel({ providerID: info.provider, id: info.id, variant: v }); R.hop(0.35 + 0.7 * (efforts.length > 1 ? i / (efforts.length - 1) : 1)); if (i === efforts.length - 1 && efforts.length > 2) say(quip("max")); } } }))),
        el("small", `Effort · ${info.variant ? effortLabel(info.variant) : "Auto"}`)) : null);
    flip = false;
    const provs = [...new Map(all.map((m) => [m.providerID, m.provider])).entries()];
    if (brainProv && !provs.some(([id]) => id === brainProv)) brainProv = "";
    const find = el("input.rq-find", { placeholder: "Search models…", dir: "auto", spellcheck: false, dataset: { k: "mq" } });
    find.value = brainQ;
    const grid = el("div.rq-models.st");
    const none = el("p.ac-fine", { hidden: true }, "Nothing matches.");
    const sift = () => {
      const q = brainQ.trim().toLowerCase();
      let n = 0;
      grid.querySelectorAll(".rq-mc[data-p]").forEach((c) => { const hide = !((!brainProv || c.dataset.p === brainProv) && (!q || c.dataset.n.includes(q))); c.classList.toggle("hide", hide); if (!hide) n++; });
      none.hidden = n > 0 || !all.length;
    };
    find.addEventListener("input", () => { brainQ = find.value; sift(); });
    const pills = el("span.rq-pills", [["", "All"], ...provs].map(([id, label]) => el(`button.rq-pillb${brainProv === id ? ".on" : ""}`, { type: "button", dataset: { p: id },
      on: { click: () => { brainProv = id; pills.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.p === id)); sift(); } } }, label)));
    let j = 0;
    const card = (m) => {
      const c = el(`button.rq-mc${cur.providerID === m.providerID && cur.id === m.id ? ".on" : ""}${fresh.has(m.providerID) ? ".new" : ""}`, { type: "button",
        dataset: { p: m.providerID, n: `${m.name} ${m.id} ${m.provider}`.toLowerCase() }, style: { "--j": fresh.has(m.providerID) ? Math.min(j++, 10) : 0 }, on: { click: () => chooseModel(m, c) } },
        providerMark(m.providerID, m.provider, 44),
        el("span.rq-mc-tx", el("b", { dir: "auto" }, m.name || m.id), el("small", m.provider)),
        el("span.rq-pips", "Context", pips(ctxPips(m.context)), "Effort", pips(Math.min(5, (m.variants || []).length))),
        m.context ? el("span.rq-mc-ctx", `${Math.round(m.context / 1000)}k`) : null);
      return c;
    };
    const add = here ? el("button.rq-mc.add", { type: "button", on: { click: () => openPv(add) } }, el("span.rq-plus", ico("plus")), el("span", el("b", "Add a provider"), el("small", "sign in or paste a key")))
      : el("div.rq-mc.add.off", el("span", el("b", { dir: "auto" }, `Providers live on ${homeName()}`), el("small", "Add one in AFH's Settings → Models on that computer.")));
    if (!models) grid.append(el("div.rq-wait", el("span.ac-spin"), `Looking at the models on ${homeName()}…`));
    else grid.append(...all.map(card), add);
    grid.addEventListener("pointermove", (e) => {
      const c = e.target.closest?.(".rq-mc:not(.add)");
      if (tilted && tilted !== c) untilt();
      if (!c || !lively()) return;
      tilted = c;
      const r = c.getBoundingClientRect();
      c.style.setProperty("--ry", (((e.clientX - r.left) / r.width - 0.5) * 12).toFixed(1) + "deg");
      c.style.setProperty("--rx", (-((e.clientY - r.top) / r.height - 0.5) * 12).toFixed(1) + "deg");
    });
    grid.addEventListener("pointerleave", untilt);
    sift();
    return [socket, usageBox(), el("div.rq-filters.st", find, pills), grid, none];
  };

  // ---- plugging in a provider: the page grows out of the tile you pressed; a cable runs from it to him when it is in ----
  const closePv = (now) => {
    if (!pv) return;
    const n = pv;
    pv = null;
    apWait = null; apShown = null;
    n.classList.remove("on");
    pageBox.classList.remove("locked");
    if (pvTop) { n.style.top = pvTop + "px"; n.style.bottom = -pvTop + "px"; pageBox.scrollTop = pvTop; pvTop = 0; } // the page is where you left it
    setTimeout(() => n.remove(), now || !moving() ? 0 : 600);
  };
  const pvShell = (...kids) => {
    if (!pv) return;
    pv.replaceChildren(el("button.rq-x", { type: "button", title: "Close (Esc)", html: icon("x"), on: { click: () => closePv() } }), el("div.rq-pg.fresh", kids));
    pv.scrollTop = 0;
    stagger(pv);
  };
  const openPv = async (tile) => {
    if (pv) return;
    pageBox.scrollTop = 0;
    pageBox.classList.add("locked");
    const a = tile.getBoundingClientRect(), p = pageBox.getBoundingClientRect();
    const node = el("div.rq-pv");
    for (const [k, v] of [["--t", a.top - p.top], ["--l", a.left - p.left], ["--r", p.right - a.right], ["--b", p.bottom - a.bottom]]) node.style.setProperty(k, Math.max(0, v) + "px");
    pv = node;
    pageBox.append(node);
    void node.offsetWidth;
    node.classList.add("on");
    R.hop(0.6);
    pvList();
    try { providers = await api.get("/api/providers"); } catch (e) { toast(e.message, "err", 6000); if (pv === node) closePv(); return; }
    if (pv === node) pvList();
  };
  const pvList = () => {
    const head = [el("h1.st", "Plug in a ", el("b", "provider")),
      el("p.rq-sub.st", `More brains for ${name()} to pick from. Yours stay yours: sign-ins and keys are kept on this computer.`)];
    if (!providers) { pvShell(head, el("div.rq-wait.st", el("span.ac-spin"), "Looking at what can be plugged in…")); return; }
    const have = Object.fromEntries((providers.configured || []).map((p) => [p.id, p]));
    const cats = (providers.catalog || []).filter((c) => !c.configured && c.id !== "claude-code" && c.id !== "antigravity-app");
    // the Claude subscription and the Antigravity app are programs signed in on the machine itself: they are connected in Settings (or the
    // phone's page for a server), then Rafiq picks Claude like any model and keeps his own tools on it (claudecode.own_tools)
    const signs = SIGN_INS.filter((x) => x.method !== "claude-code" && x.method !== "antigravity-app").filter((x) => { const h = have[x.provider]; return !(h && (h.signedIn || (x.method === "openrouter" && h.hasKey))); });
    const frees = cats.filter((c) => c.free);  // gateways that give models away: one click, nothing to paste
    const keyed = cats.filter((c) => !c.free && !signs.some((x) => x.provider === c.id))
      .sort((a, b) => (FEATURED.indexOf(a.id) + 1 || 99) - (FEATURED.indexOf(b.id) + 1 || 99) || a.name.localeCompare(b.name));
    const tile = (id, label, sub, item, tag) => el("button.rq-prov", { type: "button", dataset: { n: `${label} ${id}`.toLowerCase() }, on: { click: () => pvPlug(item) } },
      providerMark(id, label, 46), el("span", el("b", label), el("small", sub)), tag ? el("em", tag) : null);
    const find = el("input.rq-find", { placeholder: "Search providers: OpenAI, Gemini, Kimi, Ollama…", spellcheck: false, autocomplete: "off" });
    const groups = [
      frees.length ? [el("div.rq-lbl.st", "Free, no account and no key"), el("div.rq-provs.st", frees.map((c) => tile(c.id, c.name, "free models · one click", { id: c.id, name: c.name, cat: c, sign: null }, "free")))] : null,
      signs.length ? [el("div.rq-lbl.st", "Sign in with a plan you pay for"), el("div.rq-provs.st", signs.map((x) => tile(x.provider, x.name, x.sub, { id: x.provider, name: x.name, sign: x,
        cat: cats.find((c) => c.id === x.provider && c.needsKey !== false) || null }, x.warning ? "read first" : null)))] : null,
      keyed.length ? [el("div.rq-lbl.st", "With an API key, or on this computer"), el("div.rq-provs.st", keyed.map((c) => tile(c.id, c.name,
        [c.needsKey === false ? "no key needed" : "API key", c.models ? `${c.models} model${c.models === 1 ? "" : "s"}` : null].filter(Boolean).join(" · "),
        { id: c.id, name: c.name, cat: c, sign: c.login ? SIGN_INS.find((x) => x.method === c.login) || { method: c.login, provider: c.id, name: c.name } : null }, c.login ? "or sign in" : null)))] : null,
    ];
    const other = el("button.rq-prov.wide", { type: "button", on: { click: () => { close(); openSettings("models", lastCtx); } } }, el("span.rq-noglyph", ico("settings")),
      el("span", el("b", "A custom endpoint, a share code, more"), el("small", "Opens AFH's Settings → Models & accounts")));
    find.addEventListener("input", () => {
      const words = find.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      pv?.querySelectorAll(".rq-prov[data-n]").forEach((b) => b.classList.toggle("hide", !words.every((w) => b.dataset.n.includes(w))));
      // a group with nothing left in it goes, with its label
      pv?.querySelectorAll(".rq-provs").forEach((g) => { const none = !g.querySelector(".rq-prov:not(.hide)"); g.classList.toggle("hide", none); g.previousElementSibling?.classList.toggle("hide", none); });
    });
    pvShell(head, el("div.rq-filters.st", find), groups, el("div.rq-lbl.st", "Something else"), el("div.rq-provs.st", other));
    if (!narrow()) setTimeout(() => find.focus({ preventScroll: true }), 420);
  };
  const pvPlug = (item) => {
    const done = (pid) => pvDone(item, pid);
    const c = item.cat, ways = [];
    if (item.sign) {
      ways.push(el("div.rq-way", el("b", "Sign in"), el("small", item.sign.sub || "Use the plan you already pay for. A window opens, you sign in, done."),
        el("button.rq-big.c", { type: "button", on: { click: () => (item.sign.custom ? connectBrowserLogin(item.sign.method, () => done(item.sign.provider))
          // the plan signs in on Rafiq's own machine (one sign-in per machine, nothing copied), its page opened here
          : signIn(item.sign.method, { onDone: () => done(item.sign.provider), ...(item.sign.method === "chatgpt-plan" ? { via: "/api/agent/home-login" } : {}) })) } },
          ico("user"), `Sign in with ${item.sign.name}`)));
    }
    if (c) {
      const needs = c.needsKey !== false;
      const key = el("input.rq-key", { type: "password", placeholder: needs ? "Paste your API key" : "No key needed (optional)", autocomplete: "off", spellcheck: false });
      const params = (c.params || []).map((x) => el("input.rq-key", { placeholder: x.label || x.name, value: x.default || "", spellcheck: false, dataset: { p: x.name } }));
      const url = c.customUrl ? el("input.rq-key", { placeholder: c.base_url || "https://…/v1", value: c.base_url || "", spellcheck: false }) : null;
      const go = el("button.rq-big", { type: "button" }, ico("plug"), c.free ? "Connect, no key" : "Connect");
      const connect = async () => {
        if (needs && !key.value.trim()) { key.focus(); R.poke(); return; }
        go.disabled = true;
        try {
          const out = await api.post("/api/providers", { id: c.id, catalog: c.id, kind: c.kind || "openai", name: c.name, base_url: url ? url.value.trim() : c.params?.length ? "" : c.base_url || "",
            api_key: key.value.trim(), models: "", params: Object.fromEntries(params.map((i) => [i.dataset.p, i.value.trim()])) });
          done(out?.id || c.id);
        } catch (e) { toast(e.message, "err", 8000); go.disabled = false; }
      };
      go.addEventListener("click", connect);
      key.addEventListener("keydown", (e) => { if (e.key === "Enter") connect(); });
      ways.push(c.free ? el("div.rq-way", el("b", "Use its free models"), el("small", c.notice || "Free models, no account and no key."), go)
        : el("div.rq-way", el("b", needs ? "Paste a key" : "Connect it"), el("small", needs ? "Kept encrypted on this computer, out of the chat." : `${c.name} runs on this computer: nothing to pay, nothing leaves it.`),
        params, url, key, c.docs ? el("button.ac-link", { type: "button", on: { click: () => native.openExternal(c.docs) } }, ico("external"), "Where do I get a key?") : null, go));
    }
    pvShell(
      el("button.rq-crumb.st", { type: "button", on: { click: () => pvList() } }, vico("back"), "All providers"),
      el("h1.st", providerMark(item.id, item.name, 54), el("span", { dir: "auto" }, item.name)),
      el("p.rq-sub.st", ways.length > 1 ? "Two ways in. Pick whichever you have." : item.sign ? "One sign-in and it is yours to use." : "One step and it is in."),
      el(`div.rq-plug${ways.length > 1 ? "" : ".one"}.st`, ways.length > 1 ? [ways[0], el("span.rq-or", "or"), ways[1]] : ways));
    R.nod();
  };
  const pvDone = async (item, pid) => {
    modelsChanged();
    const before = new Set((models?.models || []).map((m) => `${m.providerID}/${m.id}`));
    const count = el("p.rq-sub.st", "Counting the new models…");
    const show = el("button.rq-big.c.st", { type: "button" }, "Show me");
    pvShell(el("div.rq-done",
      el("div.rq-cable.st", providerMark(pid, item.name, 84),
        el("span.rq-wire", { html: '<svg viewBox="0 0 240 60" fill="none" stroke-linecap="round"><path class="wire" d="M4 30c50-44 70 44 116 0s66-44 116 0"/><path class="flow" d="M4 30c50-44 70 44 116 0s66-44 116 0"/></svg>' }),
        avatar(L(), "", ".rq-cable-me")),
      el("span.rq-tickb", { html: SVGS.tick }),
      el("h1.st", el("span", { dir: "auto" }, item.name), " is ", el("b", "in")), count, show));
    preview = "working";
    render();
    setTimeout(() => { if (preview === "working") { preview = ""; render(); } R.joy(1100); say(quip("plug", item.name) || `${item.name} is in.`); }, 2500);
    modelsBusy = false;
    await loadModels(true);
    const added = (models?.models || []).filter((m) => m.providerID === pid && !before.has(`${m.providerID}/${m.id}`));
    count.textContent = added.length ? `${added.length} new model${added.length === 1 ? "" : "s"} for ${name()} to think with.` : `Connected. Its models show up as soon as ${item.name} lists them.`;
    show.addEventListener("click", () => {
      fresh = new Set(added.length ? [pid] : []);
      brainProv = added.length ? pid : ""; brainQ = "";
      closePv();
      brainRev++; sigs.page = "";
      render();
      setTimeout(() => { pageBox.querySelector(".rq-mc.new")?.scrollIntoView({ block: "center", behavior: moving() ? "smooth" : "auto" }); }, 80);
      setTimeout(() => { fresh.clear(); }, 2400);
    });
  };

  // ---- its apps: what it can reach for you. One sign-in plugs an app in; a hub carries thousands more; any other
  // comes by its address. Apps live where it lives: on another computer the browser sign-in is made here and handed over ----
  const liveApp = (c) => !!c && !!c.state && c.state !== "off";
  const appOf = (id) => (apps?.connectors || []).find((c) => c.id === id) || null;
  const appsSig = () => (apps ? `${(apps.connectors || []).length}#${apps.google?.configured ? 1 : 0}#${apps.error || ""}#${[...goingApps].join(",")}#${[...freshApps].join(",")}#`
    + (apps.connectors || []).filter((c) => liveApp(c) || c.error).map((c) => `${c.id}:${c.name}:${c.state}:${c.tools || 0}:${c.error || ""}`).join("|") : "");
  const stateLine = (c) => (c.state === "connected" ? (c.tools ? `${c.tools} tool${c.tools === 1 ? "" : "s"}` : "On") : c.state === "paused" ? "Paused" : c.state === "signing-in" ? "Waiting for you"
    : c.state === "connecting" ? "Starting up" : c.state === "signin" ? "Sign in again" : c.state === "error" ? "Not working" : "");
  const tryFor = (c) => `What can you do for me with ${c.name}?`;
  const whereLine = () => (remoteHome() ? `You sign in on this computer; the finished sign-in is handed to ${homeName()}, where ${name()} lives, and kept there.`
    : "The sign-in is kept on this computer, out of the chat.");
  const takeApps = (r) => {
    if (!r?.apps) return;
    apps = r.apps;
    clearTimeout(appsTimer);
    if (root.isConnected && (apWait || (view === "apps" && (apps.connectors || []).some((c) => c.state === "signing-in" || c.state === "connecting")))) appsTimer = setTimeout(loadApps, 1500);
    if (apShown?.count.isConnected) { const c = appOf(apShown.id); if (c) apShown.count.textContent = toolsLine(c); }
    render();
    stepWait();
  };
  const loadApps = () => appsP || (appsP = (async () => {
    try { takeApps(await api.post("/api/agent/chat/apps", { op: "list" })); }
    catch (e) {
      if (!apps) { apps = { connectors: [], categories: [], more: [], hubs: [], error: e.message }; render(); }
      clearTimeout(appsTimer);
      if (apWait && root.isConnected) appsTimer = setTimeout(loadApps, 3000);
    } finally { appsP = null; }
  })());
  const appsDo = async (body) => { const r = await api.post("/api/agent/chat/apps", body); takeApps(r); return r; };
  // an app from outside the catalog gets a colour of its own from its name
  const askRegistry = (q) => {
    clearTimeout(regTimer);
    if (q.length < 2) { regQ = ""; regRows = null; regPaint?.(); return; }
    if (q === regQ) { regPaint?.(); return; }
    regQ = q; regRows = null; regErr = "";
    regPaint?.();
    regTimer = setTimeout(async () => {
      try { const r = await api.get(`/api/connectors/registry?q=${encodeURIComponent(q)}`); if (regQ === q) regRows = r.servers || []; }
      catch (e) { if (regQ === q) { regRows = []; regErr = e.message; } }
      regPaint?.();
    }, 450);
  };
  const SHORT = { google: "Google", talk: "Mail & chat", work: "Work", business: "Sales", money: "Money", design: "Design & sites", life: "Everyday", knowledge: "Web & data", dev: "Code", custom: "Yours" };
  const appsTab = () => {
    regPaint = null;
    if (!apps) return [el("div.rq-wait.st", el("span.ac-spin"), `Looking at the apps on ${homeName()}…`)];
    if (apps.error && !(apps.connectors || []).length) {
      return [el("p.ac-fine.warn.st", { dir: "auto" }, apps.error), el("button.ac-ghost.st", { type: "button", on: { click: () => { apps = null; render(); loadApps(); } } }, ico("refresh"), "Try again")];
    }
    const all = apps.connectors || [], mine = all.filter(liveApp), more = apps.more || [];
    const hubs = (apps.hubs || []).map(appOf).filter(Boolean);
    const tile = (c, via) => {
      const going = !via && goingApps.has(c.id);
      const t = el(`button.rq-app${liveApp(c) ? ".on" : ""}${via ? ".via" : ""}`, { type: "button", style: { "--c": c.color || hueOf(c.name || c.id) },
        dataset: { id: c.id, c: via ? "more" : c.category || "custom", n: `${c.name} ${c.id} ${via ? "hub zapier make pipedream" : c.description || ""}`.toLowerCase() },
        on: { click: () => openApp(c, t, via) } },
        appMark(c, 46), el("span", el("b", { dir: "auto" }, c.name), el("small", { dir: "auto" }, via ? "Through a hub" : going ? "Opening its sign-in…" : liveApp(c) ? stateLine(c) : c.description || "")),
        going || c.state === "signing-in" ? el("i.rq-app-spin") : liveApp(c) ? el(`em.ok${c.state === "signin" || c.state === "error" ? ".bad" : ""}`, { html: SVGS.tick })
          : via ? null : el("u.rq-app-go", oneStep(c) ? "Connect" : c.auth === "token" ? "Add key" : "Set up"));
      if (going) t.classList.add("going");
      if (c.state === "signing-in") t.classList.add("waiting");
      return t;
    };
    // what is plugged in, on one cable that runs to him
    const board = el(`div.rq-board${mine.length ? "" : ".empty"}.st`, el("div.rq-board-in",
      mine.length ? mine.map((c, i) => {
        const b = el(`button.rq-plugd.s-${c.state}${freshApps.has(c.id) ? ".new" : ""}`, { type: "button", style: { "--j": Math.min(i, 12), "--c": c.color || hueOf(c.name || c.id) }, on: { click: () => openAp(b, () => (c.state === "signing-in" ? apWaiting(c) : apInfo(c))) } },
          appMark(c, 54), el("b", { dir: "auto" }, c.name), el("small", stateLine(c)), el("i.rq-led"));
        return b;
      }) : [el("span.rq-sock"), el("span.rq-sock"), el("span.rq-sock"), el("p", { dir: "auto" }, `Nothing plugged in yet. Pick an app and ${name()} can work in it for you.`)]));
    const carried = (i) => more.slice(i * 5, i * 5 + 5).concat(more.slice(0, 5)).slice(0, 5);
    const hubBand = hubs.length ? [el("div.rq-lbl.st", "One sign-in, thousands of apps"),
      el("div.rq-hubs.st", hubs.map((h, i) => {
        const t = el(`button.rq-hub${liveApp(h) ? ".on" : ""}`, { type: "button", style: { "--c": h.color || "#6b6b76" }, on: { click: () => openApp(h, t) } },
          appMark(h, 50), el("span.rq-hub-tx", el("b", h.name), el("small", { dir: "auto" }, liveApp(h) ? stateLine(h) : h.description || "")),
          el("span.rq-hub-row", carried(i).map((m) => appMark(m, 26)), el("i", "+")));
        return t;
      }))] : [];
    const top = el("div.rq-top2", el("div.rq-lbl.st", mine.length ? `Plugged in · ${mine.length}` : "Plugged in"), board, hubBand);
    const total = all.length + more.length;
    const find = el("input.rq-find", { placeholder: `Search ${total} apps, or any other by its name…`, dir: "auto", spellcheck: false, autocomplete: "off", dataset: { k: "aq" } });
    find.value = appsQ;
    const cats = (apps.categories || []).filter((c) => c.id !== "hubs" && all.some((x) => (x.category || "custom") === c.id));
    if (appsCat && appsCat !== "more" && !cats.some((c) => c.id === appsCat)) appsCat = "";
    const pills = el("span.rq-pills", [["", "All"], ...cats.map((c) => [c.id, SHORT[c.id] || c.name]), ...(more.length ? [["more", "Through a hub"]] : [])].map(([id, label]) =>
      el(`button.rq-pillb${appsCat === id ? ".on" : ""}`, { type: "button", dataset: { p: id }, on: { click: () => { appsCat = id; pills.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.p === id)); sift(); } } }, label)));
    const grid = el("div.rq-appgrid");
    for (const cat of [...cats, { id: "hubs", name: "Hubs" }]) {
      const rows = all.filter((x) => (x.category || "custom") === cat.id);
      if (rows.length) grid.append(el(`div.rq-lbl.st${cat.id === "hubs" ? ".only-q" : ""}`, cat.name), el(`div.rq-apps.st${cat.id === "hubs" ? ".only-q" : ""}`, rows.map((c) => tile(c))));
    }
    if (more.length) grid.append(el("div.rq-lbl.st", "Through a hub"), el("div.rq-apps.st", more.map((m) => tile(m, true))));
    const none = el("p.ac-fine", { hidden: true }, "No app by that name in the catalog.");
    const regBox = el("div.rq-reg");
    const regTile = (s) => {
      const c = { id: "", name: s.name, color: hueOf(s.name), logo: "" };
      const t = el("button.rq-app.reg", { type: "button", style: { "--c": c.color }, on: { click: () => openAp(t, () => apCustom(s)) } },
        appMark(c, 46), el("span", el("b", { dir: "auto" }, s.name), el("small", { dir: "auto" }, s.description || s.url)), s.auth === "token" ? el("em", "key") : null);
      return t;
    };
    regPaint = () => {
      const q = appsQ.trim().toLowerCase();
      if (q.length < 2) { regBox.replaceChildren(); return; }
      const rows = regQ === q ? regRows : null;
      regBox.replaceChildren(el("div.rq-lbl", "More, from the public MCP registry"),
        rows === null ? el("div.rq-wait", el("span.ac-spin"), "Searching the registry…")
          : rows.length ? el("div.rq-apps", rows.map(regTile)) : el("p.ac-fine", { dir: "auto" }, regErr || "Nothing else by that name. If you have its address, add it below."));
    };
    const sift = () => {
      const words = appsQ.trim().toLowerCase().split(/\s+/).filter(Boolean);
      let n = 0;
      grid.querySelectorAll(".rq-app[data-n]").forEach((b) => { const hide = !((!appsCat || b.dataset.c === appsCat) && words.every((w) => b.dataset.n.includes(w))); b.classList.toggle("hide", hide); if (!hide) n++; });
      grid.classList.toggle("q", !!words.length);
      grid.querySelectorAll(".rq-apps").forEach((g) => { const gone = !g.querySelector(".rq-app:not(.hide)"); g.classList.toggle("hide", gone); g.previousElementSibling?.classList.toggle("hide", gone); });
      top.classList.toggle("hide", !!words.length || !!appsCat);
      none.hidden = n > 0;
      askRegistry(words.join(" "));
    };
    find.addEventListener("input", () => { appsQ = find.value; sift(); });
    const own = el("button.rq-prov.wide.st", { type: "button", on: { click: () => openAp(own, () => apCustom()) } }, el("span.rq-noglyph", ico("plug")),
      el("span", el("b", "Have a link? Plug in any app by its address"), el("small", `Paste an MCP server's address. ${name()} asks it how it signs in and does the rest.`)));
    sift();
    return [top, el("div.rq-filters.st.wide", find, pills), grid, none, regBox, el("div.rq-lbl.st", "Something else"), own];
  };

  // the overlay grows out of the tile you pressed, like a provider's; the page keeps its place underneath
  const openAp = (tile, draw) => {
    if (pv) return;
    const a = tile?.isConnected ? tile.getBoundingClientRect() : null, p = pageBox.getBoundingClientRect();
    pvTop = pageBox.scrollTop;
    pageBox.scrollTop = 0;
    pageBox.classList.add("locked");
    const node = el("div.rq-pv");
    const box = a && a.width ? a : { top: p.top + p.height / 2, left: p.left + p.width / 2, right: p.left + p.width / 2, bottom: p.top + p.height / 2 };
    for (const [k, v] of [["--t", box.top - p.top], ["--l", box.left - p.left], ["--r", p.right - box.right], ["--b", p.bottom - box.bottom]]) node.style.setProperty(k, Math.max(0, Math.min(v, 2000)) + "px");
    pv = node;
    pageBox.append(node);
    void node.offsetWidth;
    node.classList.add("on");
    R.hop(0.6);
    draw();
  };
  // one step: nothing to type or set up first. A press opens the app's own page; approving there is all there is to it
  const oneStep = (c) => c.auth === "oauth" || c.auth === "none" || (c.auth === "google" && !!apps?.google?.configured);
  const openApp = (c, tile, via) => {
    if (!via && !liveApp(c) && oneStep(c)) return plugNow(c);
    openAp(tile, () => (via ? apVia(c) : c.state === "signing-in" ? apWaiting(c) : liveApp(c) ? apInfo(c) : apPlug(c)));
  };
  const redrawApps = () => { sigs.page = ""; render(); };
  const plugNow = async (c) => {
    if (goingApps.has(c.id)) return;
    if (apWait?.inline && apWait.id !== c.id) apWait = null; // another app was waiting for its sign-in: this one takes its place
    goingApps.add(c.id);
    redrawApps();
    R.hop(0.6);
    try {
      const r = await appsDo({ op: "connect", id: c.id });
      goingApps.delete(c.id);
      if (r.url) {
        apWait = { id: c.id, url: r.url, inline: true };
        native.openExternal(r.url);
        redrawApps();
        clearTimeout(appsTimer);
        appsTimer = setTimeout(loadApps, 1500);
      } else plugged(appOf(c.id) || c);
    } catch (e) {
      goingApps.delete(c.id);
      redrawApps();
      toast(e.message, "err", 8000);
      R.poke();
    }
  };
  const plugged = (c) => {
    freshApps.add(c.id);
    setTimeout(() => { freshApps.delete(c.id); }, 2600);
    redrawApps();
    R.joy(1100);
    say(quip("app", c.name) || `${c.name} is in.`);
    toast(`${c.name} is connected.`, "ok", 3200);
    clearTimeout(appsTimer);
    appsTimer = setTimeout(loadApps, 1200);
  };
  const apHead = (c) => [el("button.rq-crumb.st", { type: "button", on: { click: () => closePv() } }, vico("back"), "All apps"),
    el("h1.st", appMark(c, 54), el("span", { dir: "auto" }, c.name))];
  const toolsLine = (c) => (c.state === "connected" ? (c.tools ? `${c.tools} new tool${c.tools === 1 ? "" : "s"} for ${name()} to work with.` : `Connected. Its tools show up as soon as ${c.name} lists them.`)
    : c.state === "error" || c.state === "signin" ? c.error || "It did not start. Open it from the board to try again." : "Starting it up…");
  const start = async (c, btn, extra = {}) => {
    if (btn) btn.disabled = true;
    try {
      const r = await appsDo({ op: "connect", id: c.id, ...extra });
      if (r.url) { native.openExternal(r.url); apWaiting(appOf(c.id) || c, r.url); }
      else apDone(appOf(c.id) || c);
    } catch (e) { toast(e.message, "err", 8000); if (btn) btn.disabled = false; R.oops(); }
  };
  const googleWay = (c) => {
    const g = apps?.google || {};
    const id = el("input.rq-key", { placeholder: "Client ID (…apps.googleusercontent.com)", autocomplete: "off", spellcheck: false });
    const secret = el("input.rq-key", { type: "password", placeholder: "Client secret (GOCSPX-…)", autocomplete: "off", spellcheck: false });
    const go = el("button.rq-big.c", { type: "button" }, ico("user"), `Save and sign in to ${c.name}`);
    go.addEventListener("click", async () => {
      if (!id.value.trim()) { id.focus(); R.poke(); return; }
      go.disabled = true;
      try { await appsDo({ op: "google", clientId: id.value.trim(), clientSecret: secret.value.trim() }); } catch (e) { toast(e.message, "err", 8000); go.disabled = false; return; }
      start(c, go);
    });
    return el("div.rq-way", el("b", "Set up Google once"),
      el("small", "Google lets each person use its Workspace servers with a Google Cloud client of their own. About two minutes, once: every Google app uses it after that."),
      el("button.rq-stepb", { type: "button", on: { click: () => native.openExternal(g.setupUrl) } }, el("i", "1"),
        el("span", el("b", "Open Google Cloud"), el("small", "Make a project, turn on the Workspace MCP APIs and create an OAuth client of type Web application.")), ico("external")),
      el("div.rq-stepb", el("i", "2"), el("span", el("b", "Add this redirect URI to the client"), el("code", g.redirect || "")),
        el("button.ac-chip", { type: "button", on: { click: () => { copyText(g.redirect || ""); toast("Copied", "ok", 1200); } } }, "Copy")),
      el("div.rq-stepb", el("i", "3"), el("span", el("b", "Paste the client here"), el("small", "On the consent screen, add yourself as a test user."))),
      id, secret, go);
  };
  // Google has not reviewed AFH's sign-in yet, so its page opens on a warning with the way on tucked under "Advanced".
  // Said before the window opens, with the two taps, so nobody thinks the sign-in is broken.
  const googleHouse = (c) => c.auth === "google" && !!apps?.google?.house && !apps?.google?.own;
  const googleNote = () => el("div.rq-gnote", { dir: "auto" }, ico("alert"),
    el("span", el("b", "Google shows a warning first"),
      el("small", "Google has not reviewed AFH yet, so its page says “Google hasn’t verified this app”. That is expected."),
      el("ol", el("li", "Choose “Advanced”."), el("li", "Then “Go to AFH”, and approve what you want to share.")),
      el("small", "AFH gets only what you approve there, and you can take it back any time in your Google account under Security → Third-party access.")));
  const apPlug = (c, note) => {
    if (!apWait?.inline) apWait = null;
    apShown = null;
    let way;
    if (c.auth === "google" && !apps?.google?.configured) way = googleWay(c);
    else if (c.auth === "token") {
      const t = c.token || {};
      const key = el("input.rq-key", { type: "password", placeholder: `Paste your ${(t.label || "token").toLowerCase()}`, autocomplete: "off", spellcheck: false });
      const go = el("button.rq-big", { type: "button" }, ico("plug"), "Plug it in");
      const run = () => { if (!key.value.trim()) { key.focus(); R.poke(); return; } start(c, go, { token: key.value.trim() }); };
      go.addEventListener("click", run);
      key.addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });
      way = el("div.rq-way", el("b", `Paste a ${(t.label || "token").toLowerCase()}`), el("small", { dir: "auto" }, t.help || `${c.name} connects with a token you make on its site.`), key,
        t.link ? el("button.ac-link", { type: "button", on: { click: () => native.openExternal(t.link) } }, ico("external"), `Make one on ${c.name}`) : null, go);
    } else if (c.auth === "none") {
      const go = el("button.rq-big.c", { type: "button" }, ico("plug"), "Plug it in");
      go.addEventListener("click", () => start(c, go));
      way = el("div.rq-way", el("b", "No account needed"), el("small", { dir: "auto" }, `${c.name} is open to everyone. One tap and ${name()} can use it.`), go);
    } else {
      const go = el("button.rq-big.c", { type: "button" }, ico("user"), `Sign in to ${c.name}`);
      go.addEventListener("click", () => start(c, go));
      way = el("div.rq-way", el("b", "Sign in"), el("small", { dir: "auto" }, `A window opens on ${c.name}'s own page. You sign in there: ${name()} never sees your password.`),
        googleHouse(c) ? googleNote() : null, go);
    }
    pvShell(...apHead(c),
      el(`p.rq-sub${note ? ".bad" : ""}.st`, { dir: "auto" }, note || (c.auth === "none" ? "One tap and it is in." : c.auth === "token" ? "One paste and it is in." : "One sign-in and it is yours to use.")),
      el("div.rq-plug.duo.st", way,
        el("div.rq-way.about", el("b", "What it brings"), el("small", { dir: "auto" }, c.description || `${c.name}'s own tools, for ${name()} to use when you ask.`),
          el("small", { dir: "auto" }, whereLine()), el("small", { dir: "auto" }, `${name()} asks before anything that cannot be undone, spends money or speaks for you.`))));
    R.nod();
  };
  const apWaiting = (c, url) => {
    apWait = { id: c.id, url: url || (apWait?.id === c.id ? apWait.url : "") }; apShown = null;
    url = apWait.url;
    pvShell(el("div.rq-done",
      el("div.rq-cable.st", appMark(c, 84), el("span.rq-wire.wait", el("i")), avatar(L(), "", ".rq-cable-me")),
      el("h1.st", "Waiting for ", el("b", "you")),
      el("p.rq-sub.st", { dir: "auto" }, `Finish signing in to ${c.name} in the browser window that opened. This page moves on by itself.`),
      googleHouse(c) ? el("div.rq-gwait.st", googleNote()) : null,
      el("div.rq-row.st", url ? el("button.ac-ghost", { type: "button", on: { click: () => native.openExternal(url) } }, ico("external"), "Open the page again") : null,
        el("button.ac-ghost", { type: "button", on: { click: async () => { const id = c.id; apWait = null; try { await appsDo({ op: "cancel", id }); } catch { /* it is closing anyway */ } closePv(); } } }, "Cancel"))));
    clearTimeout(appsTimer);
    appsTimer = setTimeout(loadApps, 1500);
  };
  const stepWait = () => {
    if (!apWait) return;
    if (!pv && !apWait.inline) { apWait = null; return; }
    const c = appOf(apWait.id);
    if (!c || c.state === "signing-in") return;
    const inline = apWait.inline && !pv;
    apWait = null;
    const ok = c.state === "connected" || c.state === "connecting" || c.state === "paused";
    if (inline) { // signed in from the tile: the tile itself says so
      if (ok) plugged(c);
      else { redrawApps(); toast(c.error ? `${c.name}: ${c.error}` : `The sign-in to ${c.name} was closed before it finished.`, "err", 7000); R.poke(); }
      return;
    }
    if (ok) apDone(c);
    else apPlug(c, c.error ? `That did not work: ${c.error}` : "The sign-in was closed before it finished. Try again when you are ready.");
  };
  const apDone = (c) => {
    const count = el("p.rq-sub.st", { dir: "auto" }, toolsLine(c));
    apShown = { id: c.id, count };
    pvShell(el("div.rq-done",
      el("div.rq-cable.st", appMark(c, 84),
        el("span.rq-wire", { html: '<svg viewBox="0 0 240 60" fill="none" stroke-linecap="round"><path class="wire" d="M4 30c50-44 70 44 116 0s66-44 116 0"/><path class="flow" d="M4 30c50-44 70 44 116 0s66-44 116 0"/></svg>' }),
        avatar(L(), "", ".rq-cable-me")),
      el("span.rq-tickb", { html: SVGS.tick }),
      el("h1.st", el("span", { dir: "auto" }, c.name), " is ", el("b", "in")), count,
      el("div.rq-row.st", el("button.rq-big.c", { type: "button", on: { click: () => { closePv(true); useTry(tryFor(c)); } } }, "Try it"),
        el("button.ac-ghost", { type: "button", on: { click: () => closePv() } }, "More apps"))));
    preview = "working";
    render();
    setTimeout(() => { if (preview === "working") { preview = ""; render(); } R.joy(1100); say(quip("app", c.name) || `${c.name} is in.`); }, 2300);
    clearTimeout(appsTimer);
    appsTimer = setTimeout(loadApps, 1200);
  };
  const apInfo = (c0) => {
    const c = appOf(c0.id) || c0;
    if (!apWait?.inline) apWait = null;
    apShown = null;
    const bad = c.state === "signin" || c.state === "error";
    const again = el("button.rq-big.c", { type: "button" }, ico("user"), c.auth === "token" ? "Paste a new token" : "Sign in again");
    again.addEventListener("click", () => (c.auth === "token" ? apPlug({ ...c, state: "off" }) : start(c, again)));
    const use = el("label.ac-switch", el("span", el("b", `Let ${name()} use it`), el("small", "Switch it off to keep the sign-in but hide the app from it.")),
      el("input", { type: "checkbox", checked: c.state !== "paused", on: { change: async (e) => { try { await appsDo({ op: "enabled", id: c.id, enabled: e.target.checked }); if (pv) apInfo(c); } catch (err) { toast(err.message, "err", 7000); e.target.checked = !e.target.checked; } } } }), el("i.ac-tog"));
    const call = c.custom ? el("button.ac-ghost", { type: "button" }, ico("edit"), "Rename") : null;
    call?.addEventListener("click", async () => {
      const to = (await promptDialog({ title: `Rename ${c.name}`, label: "Name", value: c.name, placeholder: "Account 1" }))?.trim();
      if (!to || to === c.name) return;
      try { await appsDo({ op: "rename", id: c.id, name: to }); if (pv) apInfo(c); } catch (e) { toast(e.message, "err", 7000); }
    });
    const off = el("button.ac-ghost.danger", { type: "button" }, ico("x"), "Disconnect");
    off.addEventListener("click", async () => {
      if (!(await confirmDialog({ title: `Disconnect ${c.name}?`, body: `${name()} loses its tools and the sign-in is forgotten on ${homeName()}. You can plug it in again any time.`, confirm: "Disconnect", danger: true }))) return;
      off.disabled = true;
      try { await appsDo({ op: "disconnect", id: c.id }); closePv(); say(`${c.name} is unplugged.`); } catch (e) { toast(e.message, "err", 7000); off.disabled = false; }
    });
    pvShell(...apHead(c), el("p.rq-sub.st", { dir: "auto" }, c.description || ""),
      el("div.rq-plug.duo.st",
        el("div.rq-way", el("b", bad ? "It needs you" : c.state === "paused" ? "Paused" : c.state === "connecting" ? "Starting up" : "Plugged in"),
          el("small", { dir: "auto" }, bad ? c.error || "Its sign-in ran out." : c.tools ? `${c.tools} tool${c.tools === 1 ? "" : "s"} ${name()} can use, on ${homeName()}.` : `On ${homeName()}.`),
          bad ? again : use,
          bad || c.state !== "connected" ? null : el("button.ac-try", { type: "button", dir: "auto", on: { click: () => { closePv(true); useTry(tryFor(c)); } } }, "Try: " + tryFor(c))),
        el("div.rq-way.about", el("b", "Unplug it"), el("small", { dir: "auto" }, `Forgets the sign-in on ${homeName()} and takes its tools away from ${name()}.`), off, call)));
  };
  const apVia = (m) => {
    const hubs = (apps?.hubs || []).map(appOf).filter(Boolean);
    if (!apWait?.inline) apWait = null;
    apShown = null;
    pvShell(...apHead(m),
      el("p.rq-sub.st", { dir: "auto" }, `${m.name} has no sign-in of its own for agents yet. These hubs reach it along with thousands of other apps: sign in to one, then switch ${m.name} on inside it.`),
      el("div.rq-hubs.st", hubs.map((h, i) => el(`button.rq-hub${liveApp(h) ? ".on" : ""}`, { type: "button", style: { "--c": h.color || hueOf(h.name) }, on: { click: () => (liveApp(h) ? apInfo(h) : apPlug(h)) } },
        appMark(h, 50), el("span.rq-hub-tx", el("b", h.name), el("small", { dir: "auto" }, liveApp(h) ? stateLine(h) : h.description || "")),
        el("span.rq-hub-row", [m, ...(apps?.more || []).filter((x) => x.id !== m.id).slice(i * 4, i * 4 + 4)].map((x) => appMark(x, 26)), el("i", "+"))))));
    R.nod();
  };
  const apCustom = (seed = {}) => {
    if (!apWait?.inline) apWait = null;
    apShown = null;
    const nameIn = el("input.rq-key.plain", { placeholder: "Like Our wiki, or Account 1", value: seed.name || "", spellcheck: false });
    const urlIn = el("input.rq-key", { placeholder: "https://example.com/mcp", value: seed.url || "", spellcheck: false, autocomplete: "off" });
    const keyIn = el("input.rq-key", { type: "password", placeholder: "Its key or token", autocomplete: "off", spellcheck: false, hidden: seed.auth !== "token" });
    const hint = el("small", { dir: "auto" }, seed.auth === "token" ? seed.hint || "This one wants a key or token from its own site." : `${name()} asks the address how it signs in: a sign-in window, a key, or nothing at all.`);
    const go = el("button.rq-big", { type: "button" }, ico("plug"), "Plug it in");
    // the same address again is one more account when it has a name of its own; with no name it would take the first one's place
    const twins = () => (apps?.connectors || []).filter((c) => c.custom && liveApp(c) && c.url === urlIn.value.trim());
    const nameNote = el("small", { dir: "auto" });
    const noteName = () => {
      const t = twins();
      nameNote.classList.toggle("say", !!t.length);
      nameNote.textContent = t.length ? `Already plugged in here: ${t.map((c) => c.name).join(", ")}. Give this one its own name to add another account, and sign in with that account on its page.`
        : "Two accounts on the same app? Add it once for each, with a name of its own.";
    };
    urlIn.addEventListener("input", noteName);
    noteName();
    const keyF = el("label.rq-fld", { hidden: keyIn.hidden }, el("span", "Key or token"), keyIn);
    const run = async () => {
      if (!urlIn.value.trim()) { urlIn.focus(); R.poke(); return; }
      if (!nameIn.value.trim() && twins().length) { noteName(); nameIn.focus(); R.poke(); return; }
      if (!keyIn.hidden && !keyIn.value.trim()) { keyIn.focus(); R.poke(); return; }
      go.disabled = true;
      try {
        const r = await appsDo({ op: "custom", name: nameIn.value.trim(), url: urlIn.value.trim(), auth: keyIn.hidden ? "auto" : "token", token: keyIn.value.trim(), header: seed.header || "" });
        if (r.needs === "token") { keyIn.hidden = keyF.hidden = false; hint.textContent = "This one wants a key or token from its own site. Paste it and plug in again."; keyIn.focus(); go.disabled = false; return; }
        const c = appOf(r.id) || { id: r.id, name: nameIn.value.trim() || urlIn.value.trim(), color: hueOf(nameIn.value || urlIn.value), logo: "" };
        if (r.url) { native.openExternal(r.url); apWaiting(c, r.url); } else apDone(c);
      } catch (e) { toast(e.message, "err", 8000); go.disabled = false; R.oops(); }
    };
    go.addEventListener("click", run);
    for (const i of [nameIn, urlIn, keyIn]) i.addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });
    pvShell(el("button.rq-crumb.st", { type: "button", on: { click: () => closePv() } }, vico("back"), "All apps"),
      seed.name ? el("h1.st", appMark({ name: seed.name, color: hueOf(seed.name) }, 54), el("span", { dir: "auto" }, seed.name)) : el("h1.st", el("span", "Any app, by its ", el("b", "address"))),
      el("p.rq-sub.st", { dir: "auto" }, seed.description || "Thousands of apps and services run an MCP server. Paste its address and it is plugged in like the rest."),
      el("div.rq-plug.duo.st", el("div.rq-way", el("b", "Its address"), hint, el("label.rq-fld", el("span", "Address"), urlIn),
        el("label.rq-fld", el("span", "Name"), nameIn, nameNote), keyF, go),
        el("div.rq-way.about", el("b", "Good to know"), el("small", { dir: "auto" }, whereLine()),
          el("small", { dir: "auto" }, `Add only a server you trust: ${name()} runs its tools and reads what they return.`),
          seed.source ? el("small", { dir: "auto" }, `Listed in the public MCP registry as ${seed.source}.`) : null,
          seed.site ? el("button.ac-link", { type: "button", on: { click: () => native.openExternal(seed.site) } }, ico("external"), "Its own page") : null)));
    if (!narrow()) setTimeout(() => (seed.url ? (keyIn.hidden ? go : keyIn) : urlIn).focus({ preventScroll: true }), 420);
  };
  // an app it asked for in the chat ([app:Name] in its reply): a button that plugs it in
  const wantApp = async (a) => {
    setView("apps");
    await loadApps();
    const c = appOf(a.id), m = c ? null : (apps?.more || []).find((x) => x.id === a.id);
    if (!c && !m) { appsQ = a.name; sigs.page = ""; render(); return; }
    setTimeout(() => { if (view === "apps" && !pv) openApp(c || m, pageBox.querySelector(`.rq-app[data-id="${CSS.escape(a.id)}"]`), !c); }, moving() ? 520 : 0);
  };
  const needCards = (b) => ((b.apps || []).length ? el("div.rq-needs", b.apps.map((a) => {
    const have = (chat?.abilities?.apps || []).some((x) => x.id === a.id && x.state !== "paused");
    return el(`button.rq-need${have ? ".ok" : ""}`, { type: "button", on: { click: () => (have ? setView("apps") : wantApp(a)) } },
      appMark(a.color ? a : { ...a, color: hueOf(a.name) }, 30), el("span", { dir: "auto" }, have ? `${a.name} is plugged in` : `Connect ${a.name}`), have ? el("em", { html: SVGS.tick }) : vico("arrow"));
  })) : null);

  // ---- its device: its browser, live on the desk and in a window of its own, where you can take the wheel (device.js) ----
  const dev = createDevice({ root, name, homeName, onState: (s) => {
    const was = !!shot?.open;
    shot = s.open ? { open: true, url: s.url, image: s.painted, error: s.error, control: s.control } : s.error ? { open: false, error: s.error } : null;
    if (shot?.open && !was && !deskOpen && innerWidth > 820) { deskOpen = deskAuto = true; root.dataset.desk = "1"; }
    if (!shot?.open && was && deskAuto) { deskOpen = deskAuto = false; root.dataset.desk = ""; }
    once("desk", deskSig(), drawDesk);
    once("tools", toolsSig(), drawTools);
  } });
  const watchScreen = () => dev.watch(!!chat?.browser);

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
    if (quiet) { paintVars(root, look); if (btn) paintVars(btn, look); body3d?.style(look, true); mini?.style(look, true); } else render();
  };
  // who it is: changes to these from its side (the identity tool) play the transformation
  const idKey = () => { const p = chat?.profile; return p ? JSON.stringify([p.name, faceKey(p.look?.avatar || ""), p.look?.character || ""]) : null; };

  // ---- his name in huge letters, behind him at the welcome ----
  const drawName = () => {
    const n = name(), letters = [...n];
    const whole = letters.length > 16 || /[^ -ɏ]/.test(n); // a script that joins its letters, or a long name: one piece
    nameEl.style.setProperty("--n", Math.max(4, Math.min(16, letters.length)));
    nameEl.dir = rtl(n) ? "rtl" : "ltr";
    nameEl.classList.toggle("long", letters.length > 16);
    nameEl.replaceChildren(...(whole ? [el("span", { style: { "--i": 0 } }, n)] : letters.map((c, i) => el("span", { style: { "--i": i } }, c === " " ? " " : c))));
  };
  const counts = () => ({ memory: (chat?.memory || []).length, tasks: running(), routines: (chat?.routines || []).filter((r) => r.enabled).length, triggers: (chat?.triggers || []).filter((t) => t.enabled).length, vault: vaultItems?.length || 0 });
  // ---- over the main's corner: tasks that run, his brain, and the desk's switch ----
  const toolsSig = () => JSON.stringify([view === "apps", modelLabel(), modelInfo().provider, name(), usWins(usMine()).map((w) => Math.round(w.usedPercent))]);
  /** Rings him: a live voice call from this computer (js/rafiq-call.js). */
  const ringHim = (from) => {
    if (!canCall()) { toast("This window can't use a microphone, so it can't make a call.", "err", 5000); return; }
    if (chat?.error) { toast(chat.error, "err", 5000); return; }
    openCall({ root, from, name, look: L, moving, paint: paintVars, flat: (l) => avatar(l, "awake", ".rq-own"),
      chat: (c) => { if (c?.messages && !closing) { chat = c; render(); } }, done: () => { if (!closing) load(); } });
  };
  const drawTools = () => {
    const m = modelInfo();
    tools.replaceChildren(
      el(`button.du-tool${view === "apps" ? ".on" : ""}`, { type: "button", title: `${name()}'s apps`, on: { click: () => setView("apps") } }, vico("cards")),
      el("button.rq-brain.du-brain", { type: "button", title: `The model ${name()} thinks with: ${modelLabel()}. Only ${name()}: AFH's threads keep their own.`, on: { click: () => setView("brain") } },
        m.id ? providerMark(m.provider, m.providerName || m.provider, 22) : el("i.rq-dot"), el("span", { dir: "auto" }, m.id ? m.name || m.id : "Pick a model"), usMini(), m.variant ? el("em", effortLabel(m.variant)) : null));
  };

  // one step in words: what he said it is for, else what it did ("Opened booking.com"); "" from an AFH before 1.81
  const said = (b, i) => {
    const l = (b?.lines || [])[i];
    if (!l) return "";
    if (l.why) return l.why;
    return l.text ? (arabicFor(l.text) || l.text).replace("{}", l.arg || "") : ""; // the pattern in the user's language, then its argument
  };
  // ---- the desk: what it does now, its browser, and what it did, newest first ----
  const activity = () => {
    const out = [];
    for (const b of [...(chat?.messages || [])].reverse()) {
      if (b.role !== "agent" || !(b.steps || []).length) continue;
      for (let i = b.steps.length - 1; i >= 0 && out.length < 12; i--) out.push({ kind: b.steps[i], did: (b.did || [])[i] || "", line: said(b, i), at: b.at, live: !!b.live && i === b.steps.length - 1 });
      if (out.length >= 12) break;
    }
    return out;
  };
  const cap1 = (t) => (t ? t[0].toUpperCase() + t.slice(1) : "");
  const deskSig = () => JSON.stringify([deskOpen, chat?.state, chat?.doing, chat?.doingLine, baseState(), activity(), !!shot?.open, shot?.url, shot?.error, !!shot?.control, name(), homeName()]);
  const drawDesk = () => {
    if (!deskOpen) return; // what it showed stays while it slides away
    const working = chat?.state === "working", base = baseState(), acts = activity();
    const now = base === "asleep" ? "Asleep" : base === "waiting" ? "Waiting for your answer" : working ? said({ lines: [chat.doingLine] }, 0) || NOW[chat.doing] || "Writing to you" : "Nothing right now";
    desk.replaceChildren(el("div.rq-desk-in",
      el("header.rq-desk-head", el("b", { dir: "auto" }, `${name()}'s computer`), el("button.du-round.sm", { type: "button", title: "Hide it", html: icon("x"), on: { click: () => toggleDesk(false) } })),
      el(`section.rq-now.${base}`, el("h4", "Now"), el("b", now),
        working && acts[0]?.live && acts[0].did && !acts[0].line ? el("small", { dir: "ltr" }, acts[0].did) : null,
        working ? el("div.rq-progress", el("i")) : null),
      el("section", el("h4", "Browser", shot?.open ? el(`span.rq-live${working || shot.control ? ".on" : ""}`, el("i"), shot.control ? "You" : working ? "Live" : "Idle") : null),
        shot?.open ? [dev.mini,
          shot.url && shot.url !== "about:blank" ? el("div.rq-url", { dir: "ltr" }, shot.url) : null,
          el("button.rq-takeover", { type: "button", on: { click: () => dev.open(!shot.control) } }, vico("wheel"), shot.control ? "You're driving: open it" : "Take control")]
          : [el("p.rq-none", shot?.error || `Closed. When ${name()} opens a site, you watch it here, live.`),
            el("button.rq-takeover", { type: "button", on: { click: () => dev.open(true) } }, vico("wheel"), "Open it yourself")]),
      el("section.rq-acts", el("h4", "Activity"),
        acts.length ? el("ol", acts.map((a) => el(`li${a.live ? ".live" : ""}`, el("time", a.live ? "now" : a.at ? clock(a.at, true) : ""),
          el("div", el("b", { dir: "auto" }, a.line || (a.live ? NOW[a.kind] || cap1(STEP[a.kind] || a.kind) : cap1(STEP[a.kind] || a.kind))), a.did && !a.line ? el("small", { dir: "ltr" }, a.did) : null))))
          : el("p.rq-none", `Commands, files and pages ${name()} touches on ${homeName()} are listed here.`))));
  };

  // ---- photos and files for it: picked, pasted or dropped. One with no place on disk (a screenshot) is saved first ----
  const IMG = /\.(png|jpe?g|gif|webp)$/i, SAVED = /^\d{8}-\d{6}-[0-9a-f]{6}-/;
  const thumbs = new Map(); // path -> object URL of a picture added in this window
  const fname = (p) => String(p || "").split(/[\\/]/).pop().replace(SAVED, "");
  const picOf = (path, full) => thumbs.get(path) || api.url("/api/agent/file", full ? { path, full: 1 } : { path });
  const seePic = (src) => { const v = el("div.ac-view", { on: { click: () => v.remove() } }, el("img", { src, alt: "" })); root.append(v); };
  const drawChips = () => {
    chips.replaceChildren(...drafts.files.map((f, i) => {
      const n = el(`span.ac-chip${IMG.test(f) ? ".pic" : ""}`, { title: f },
        IMG.test(f) ? el("img", { src: thumbs.get(f) || api.url("/api/image", { path: f }), alt: "" }) : fileIcon(f), el("span", { dir: "auto" }, fname(f)),
        el("button", { type: "button", title: "Remove", html: icon("x"), on: { click: () => { drafts.files.splice(i, 1); drawChips(); composerState(); } } }));
      n.style.setProperty("--d", i);
      return n;
    }));
    chips.hidden = !drafts.files.length;
  };
  const addFiles = async (list) => {
    for (const f of list) {
      if (drafts.files.length >= 10) { toast("Ten files at a time", "info"); break; }
      let path = window.afh?.pathForFile?.(f) || f.pywebviewFullPath || f.path || "";
      if (!path) {
        try {
          path = (await api.raw(api.q("/api/uploads", { name: f.name || null }), f, { "x-filename": encodeURIComponent(f.name || "pasted.png") })).path;
        } catch (e) { toast(e.message, "err"); continue; }
      }
      if (f.type?.startsWith("image/")) thumbs.set(path, URL.createObjectURL(f));
      if (!drafts.files.includes(path)) drafts.files.push(path);
    }
    drawChips(); composerState(); ta.focus();
    if (moving()) R.nod();
  };
  pick.addEventListener("change", () => { addFiles([...pick.files]); pick.value = ""; });
  ta.addEventListener("paste", (e) => { const fs = [...(e.clipboardData?.files || [])]; if (fs.length) { e.preventDefault(); addFiles(fs); } });
  const dragged = (e) => !HIS.includes(view) && [...(e.dataTransfer?.types || [])].includes("Files");
  root.addEventListener("dragover", (e) => { if (dragged(e)) { e.preventDefault(); island.classList.add("drop"); } });
  root.addEventListener("dragleave", (e) => { if (!e.relatedTarget || !root.contains(e.relatedTarget)) island.classList.remove("drop"); });
  root.addEventListener("drop", (e) => { island.classList.remove("drop"); if (dragged(e)) { e.preventDefault(); addFiles([...e.dataTransfer.files]); } });

  // ---- an empty chat: a question, and things to try ----
  const draft = (t) => { ta.value = t; drafts.text = t; typingAt = Date.now(); fit(); ta.focus(); ta.setSelectionRange(t.length, t.length); toBox(); };
  // his drawn name, always beside AFH's mark (never alone): over an empty chat while he still has his own name, and
  // small at the foot of his drawer
  const sign = (cls = "") => el(`span.rq-sig${cls}`, { title: "Rafiq, from AFH", role: "img", "aria-label": "Rafiq, from AFH" }, el("span.rq-word-w", { html: wordSvg() }), el("i"), logoNode({ size: cls ? 26 : 34 }));
  const ownName = () => /^(rafiq|رفيق)$/i.test(String(name() || "").trim());
  const drawIntro = () => intro.replaceChildren(
    ...(ownName() ? [sign()] : []),
    el("h2", { style: { "--i": 0 }, dir: "auto" }, "What are we doing today?"),
    el("p", { style: { "--i": 1 }, dir: "auto" }, `Ask, or hand me something to do. I do it on my own computer, ${homeName()}, and tell you how it went.`),
    el("div.rq-ideas", triesList().map(([e, t], i) => el("button.rq-idea", { type: "button", dir: "auto", style: { "--i": i + 2 }, on: { click: () => draft(t) } }, el("i", e), el("span", t.trim())))));

  // ---- the conversation ----
  const remembered = (b) => {
    const fs = (b.steps || []).map((s, i) => (s === "memory" ? (b.did || [])[i] : "")).filter((t) => t && t !== "list");
    return fs.length ? el("div.ac-mems", fs.slice(0, 3).map((t) => el("button.ac-mem", { type: "button", dir: "auto", title: "Open what it remembers", on: { click: () => setView("memory") } }, ico("book"), t))) : null;
  };
  const STEP_ICON = { shell: "terminal", read: "file", write: "file", edit: "edit", patch: "edit", grep: "search", glob: "search", list: "folder", webfetch: "globe", websearch: "search",
    browser: "globe", chrome: "globe", computer: "monitor", memory: "book", question: "info", todo: "checklist", routine: "clock", trigger: "target", agent: "send", skill: "zap", identity: "sparkle" };
  /** The work behind a reply. While he is on it: what he does this moment and which step it is. After: how many steps
      it took. Either way a click opens every step, each with its kind and what it touched. */
  const trail = (b) => {
    const steps = b.steps || [];
    if (!steps.length) return null;
    const live = !!b.live, kinds = [...new Set(steps)], last = steps.length - 1;
    const node = el(`div.du-steps${trails.has(b.id) ? ".open" : ""}${live ? ".live" : ""}`, { dir: "ltr" });
    const words = (k) => { const t = STEP[k] || k; return t ? t[0].toUpperCase() + t.slice(1) : ""; };
    node.append(
      el("button.du-steps-h", { type: "button", title: trails.has(b.id) ? "Hide the steps" : "Show every step", on: { click: () => { trails.has(b.id) ? trails.delete(b.id) : trails.add(b.id); node.classList.toggle("open"); } } },
        el(`i.du-ring.${live ? "working" : "done"}`, { html: '<svg viewBox="0 0 24 24" fill="none"><circle class="t" cx="12" cy="12" r="9"/><circle class="a" cx="12" cy="12" r="9"/>' + (live ? "" : '<path class="g" d="M8.2 12.3l2.6 2.6 5-5.4"/>') + "</svg>" }),
        el("b", { dir: "auto" }, live ? said(b, last) || NOW[steps[last]] || words(steps[last]) : steps.length === 1 && said(b, 0) ? said(b, 0) : `${steps.length} step${steps.length === 1 ? "" : "s"}`),
        el("small", live ? [`step ${steps.length}`, said(b, last) ? "" : (b.did || [])[last] || ""].filter(Boolean).join(" · ") : `${kinds.slice(0, 3).map((k) => STEP[k] || k).join(", ")}${kinds.length > 3 ? "…" : ""}`),
        ico("chev")),
      el("ol", steps.map((k, i) => el(`li${live && i === last ? ".now" : ""}`, el("i", { html: icon(STEP_ICON[k] || "zap") }), el("span", el("b", { dir: "auto" }, said(b, i) || (live && i === last ? NOW[k] || words(k) : words(k))), (b.did || [])[i] && !said(b, i) ? el("small", { dir: "auto" }, b.did[i]) : null)))));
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
  // a table or a block of code is as wide as the column; plain words are as wide as what they say
  const bub = (html, i) => { const n = el(`div.ac-bub${/<(pre|table)[ >]/.test(html) ? ".wide" : ""}`, el("div.ac-md", { html, dir: "auto" })); n.style.setProperty("--d", i); return n; };
  const typing = () => el("div.ac-typing", { title: `${name()} is typing` }, el("i"), el("i"), el("i"));
  const mface = () => avatar(L(), "", ".rq-mface");
  /** One message. `faced`: its small face stands beside it (the last of its messages in a row, as in any messenger). */
  const TICKS = '<svg class="ac-ticks" viewBox="0 0 18 12" aria-hidden="true"><circle class="clock" cx="6" cy="6" r="4.6"/><path class="t1" d="M1.5 6.5 4.6 9.5 10.5 2.5"/><path class="t2" d="M7.2 9 7.7 9.5 13.6 2.5"/></svg>';
  /** The line under your message: its time and its ticks (sending, sent, delivered, seen), and his face with "Seen" on the newest. */
  const metaOf = (b, tick, seenBy, keys) => el(`div.ac-meta.${tick}`, keys, b.at ? el("span", clock(b.at)) : null, el("span", { html: TICKS, title: { sending: "Sending", sent: "Sent", delivered: "Delivered", seen: "Seen" }[tick] }),
    seenBy ? el("span.ac-seenby", mface(), b.seen ? `Seen ${clock(b.seen)}` : "Seen") : null);
  // ---- going back, trying again, copying: the keys under a message, seen when you look for them ----
  const rewind = async (b, op, files = false) => {
    let r;
    try { r = await api.post("/api/agent/chat/rewind", { op, id: b?.id, files }); } catch (e) { toast(e.message, "err", 6000); return; }
    if (r?.messages) { chat = r; sigs.page = ""; render(); }
    if (op !== "back") return;
    const undo = { label: "Put it back", run: () => { if (ta.value === r.back?.text) draft(""); rewind(null, "undo"); } };
    if (r.back?.text && !ta.value.trim()) draft(r.back.text); // your words again, to change and send
    toast(files && r.back?.files ? "Went back, and the files too" : "Went back to before that message", "ok", 9000, undo);
  };
  const msgKeys = (b) => {
    if (b.id === "pending" || b.live) return null;
    const mine = b.role === "user", can = chat?.rewinds;
    const key = (title, i, run) => el("button.rq-key", { type: "button", title, "aria-label": title, html: icon(i), on: { click: run } });
    const row = [b.text ? key("Copy", "copy", () => copyText(b.text)) : null,
      can ? key(mine ? "Send it again" : "Try again", "refresh", () => rewind(b, "again")) : null,
      can && mine ? key("Rewind from here", "undo", (e) => popover(e.currentTarget, [
        { title: "Rewind the chat only", sub: `${name()} forgets this message and what came after`, icon: "undo", onSelect: () => rewind(b, "back") },
        { title: "Rewind chat and files", sub: "And the files it changed since go back too", icon: "file", onSelect: () => rewind(b, "back", true) },
      ], { width: 290 })) : null].filter(Boolean);
    return row.length ? el("span.rq-keys", row) : null;
  };
  const msgNode = (b, cont, seen, faced) => {
    if (b.role === "note" && b.kind === "fold") {
      // older messages folded into its notes (companion.py): a click shows the notes, word for word
      const notes = el("div.ac-foldnotes", { hidden: true, dir: "auto", html: markdownDone(b.notes || "") });
      const head = el("button.ac-foldhead", { type: "button", on: { click: () => { notes.hidden = !notes.hidden; head.classList.toggle("open", !notes.hidden); } } },
        vico("brain"), el("span", b.text), b.learned ? el("em", `+${b.learned} to memory`) : null, ico("chev"));
      return el("div.ac-note.fold", head, notes);
    }
    if (b.role === "note" && b.kind === "people") return el("div.ac-note.people", { title: "Between your agent and another person's: the whole conversation is on the People page" }, el("span", vico("people"), el("span", { dir: "auto" }, b.text)));
    if (b.role === "note" && b.kind === "memory") return el("div.ac-note.memory", { title: "Kept in its memory: see it, fix it or remove it on the Memory page" }, el("span", vico("pin"), el("span", { dir: "auto" }, datesLtr(b.text))));
    if (b.role === "note" && b.kind === "lesson") return el("div.du-lesson", { title: "Kept in that project's book of lessons: every later session there reads it" },
      el("i", { html: icon("book") }), el("span", el("small", "Lesson kept for this project"), el("p", { dir: "auto" }, String(b.text || "").replace(/^Lesson\s*·\s*/, ""))));
    if (b.role === "note" && b.kind === "task") {
      // one of a sent task's marks. That it came back is already said by its own mark, with the time
      const t = b.task || {};
      if (!["waiting", "answered"].includes(t.state)) return el("i.du-gone", { hidden: true });
      const said = t.state === "answered", s = t.said || {};
      const wants = { design: "brought designs for you to choose from", question: "has a question for you", step: "needs your yes for a step" }[t.wants] || "is waiting for your answer";
      // what you answered, said in parts so each reads in the interface's language and yours stays as you wrote it
      const mine = s.kind === "design" ? [el("span", `You chose design ${s.letter}`), s.name ? el("span", { dir: "auto" }, ` · ${s.name}`) : null, s.notes ? el("q", { dir: "auto" }, s.notes) : null]
        : s.kind === "new" ? [el("span", "You asked for new options"), s.notes ? el("q", { dir: "auto" }, s.notes) : null]
        : s.kind === "dismiss" ? [el("span", "You left the choice to the session")]
        : s.kind === "question" ? [el("span", "You answered"), el("span", { dir: "auto" }, `: ${(s.answers || []).join(" · ") || "…"}`)]
        : [el("span", { dir: "auto" }, `You ${t.words || "answered"}`)];
      return el(`button.du-thread.${said ? "said" : "ask"}`, { type: "button", title: t.id ? "See this task" : "", on: { click: () => t.id && openTask(t.id) } },
        el("u"), el("i", { html: said ? SVGS.tick : SVGS.tasks }), el("b", said ? mine : [el("span", { dir: "auto" }, t.title || "A session")]),
        el("small", said ? clock(b.at) : `${wants} ${clock(b.at)}`));
    }
    if (b.role === "note") return el(`div.ac-note${b.kind ? "." + b.kind : ""}`, el("span", b.kind === "trigger" || b.kind === "watch" ? vico("radar") : ico(b.kind === "checkin" || b.kind === "brief" ? "sun" : b.kind === "routine" || b.kind === "review" ? "clock" : b.kind === "health" ? "alert" : "info"), b.text));
    if (b.role === "user") {
      const files = (b.files || []).filter((f) => f && (f.path || f.name));
      const rx = b.react ? styled(L(), b.react) : "";
      const react = rx ? el("span.ac-react", { title: `${name()} reacted ${rx}` }, rx) : null;
      // what went with the words: a picture is shown (a click opens it whole), any other file by its name
      const sent = files.length ? el(`div.ac-sent${files.length > 1 ? ".many" : ""}`, ...files.map((f, i) => {
        const n = f.path && IMG.test(f.path)
          ? el("img.ac-pic", { src: picOf(f.path), alt: f.name || "", title: f.name || "", on: { click: () => seePic(picOf(f.path, true)), error: (e) => e.target.classList.add("gone") } })
          : el("span.ac-file", fileIcon(f.name || f.path), el("span", { dir: "auto" }, f.name || fname(f.path)));
        n.style.setProperty("--d", i);
        return n;
      }), b.text ? null : react) : null;
      return el(`div.ac-msg.user${b.react ? ".reacted" : ""}`, sent,
        b.text || !sent ? el("div.ac-ubub", el("p", { dir: "auto" }, b.voice ? el("span.ac-call", { title: "Said on a call", html: icon("phone") }) : null, b.text), react) : null,
        seen ? metaOf(b, seen, seen === "seen" && b.last, msgKeys(b)) : null);
    }
    const work = L().work === "show";
    // while its first words are still coming it shows dots, like a person typing, never half a sentence
    const parts = (b.live && !(b.steps || []).length ? [] : chunks(b.text)).map((t) => markdownDone(t))
      .filter((h) => /<(img|pre|code|table|hr)\b/.test(h) || h.replace(/<[^>]*>/g, "").trim());
    const dots = b.live && chat?.state !== "waiting" && chat?.typing !== false;
    const extras = [b.live ? null : needCards(b), b.error ? el("div.ac-err", ico("alert"), el("span", b.error),
      /^https:\/\/(accounts|support|myaccount)\.google\.com\//.test(b.verify?.url || "")
        ? el("button.ac-ghost", { type: "button", on: { click: () => native.openExternal(b.verify.url) } }, ico("external"), b.verify.label || "Verify your account") : null) : null, b.stopped ? el("div.ac-stopped", ico("stop"), "Stopped") : null,
      work ? remembered(b) : null, dots ? typing() : null].filter(Boolean);
    const did = work || b.live ? trail(b) : null; // what he does this moment is always said; the steps of a finished reply stay if the Look says so
    // what he sent: a song plays here, anything saves from here
    const gifts = (b.files || []).filter((f) => f?.path && f.name);
    const given = gifts.length ? el("div.sf-list", gifts.map((f) => sentFile(f, { pic: picOf, see: (p) => seePic(picOf(p, true)) }))) : null;
    if (!parts.length && !extras.length && !did && !given) return el("div.ac-msg.agent", { hidden: true }); // nothing to show yet
    // the user's reaction to it (it reads the newest few), and its quick replies under its newest message
    const felt = !b.live && parts.length ? el("span.ac-feel", b.felt ? el("button.ac-felt", { type: "button", title: "Take back", on: { click: () => feel(b, "") } }, b.felt) : null,
      el("span.ac-feelbar", FEELS.map((f) => el(`button${b.felt === f ? ".on" : ""}`, { type: "button", title: `React ${f}`, on: { click: () => feel(b, b.felt === f ? "" : f) } }, f)))) : null;
    const replies = b.id === chipsFor && (b.chips || []).length ? el("div.ac-chips", b.chips.map((c, i) => {
      const n = el("button.ac-chip", { type: "button", dir: "auto", on: { click: () => send(c) } }, c);
      n.style.setProperty("--d", i);
      return n;
    })) : null;
    const at = !b.live && b.at && (parts.length || given) ? el("time.ac-atime", clock(b.at)) : null;
    return el(`div.ac-msg.agent${cont ? ".cont" : ""}${b.live ? ".is-live" : ""}${faced ? ".tail" : ""}${b.felt ? ".felt" : ""}`, el("div.ac-mbody", did, parts.map((h, i) => bub(h, i)), given, extras, parts.length || given ? el("div.du-under", at, msgKeys(b), felt) : null, replies));
  };
  const drawThread = () => {
    const msgs = chat?.messages || [];
    const tail = [...msgs].reverse().find((b) => b.role === "user" || b.role === "agent"); // a note after its reply (health, a restart) keeps the quick replies
    chipsFor = tail?.role === "agent" && !tail.live && !busy() ? tail.id : null;
    const lk = shapeKey(L());
    const kids = [];
    let prevDay = "", prevRole = "", prevAt = 0, lastUser = -1;
    msgs.forEach((b, i) => { if (b.role === "user") lastUser = i; });
    const last = msgs[msgs.length - 1];
    const tailBusy = !!(chat?.waiting || []).length || (chat?.state === "working" && !(last?.role === "agent" && last.live));
    // the newest message of yours: sending (not saved yet), delivered (saved, he has not started), seen (he is on it or answered);
    // it is "seen" a moment after it is delivered, never at the same instant, as with a person
    const answered = msgs.slice(lastUser + 1).some((b) => b.role === "agent" && (b.text || (b.steps || []).length));
    const settled = Date.now() - sentAt > 900;
    const real = msgs.some((b) => b.role === "user" && b.seen); // his computer says when he really started on each one
    const lastTick = msgs[lastUser]?.id === "pending" ? "sending" : real ? (msgs[lastUser]?.seen ? "seen" : "delivered")
      : answered || (busy() && settled) ? "seen" : "delivered";
    if (!real && busy() && !settled) { clearTimeout(readTimer); readTimer = setTimeout(() => render(), 920 - (Date.now() - sentAt)); }
    const marks = [];
    for (const j of jobs()) {
      if (j.sent) marks.push([j.sent, `go:${j.id}`, "out", `started ${clock(j.sent)}`, j]);
      if (!j.ended) continue;
      marks.push([j.ended, `back:${j.id}`, ["failed", "stopped"].includes(j.state) ? "bad" : "back", `${j.state === "failed" ? "failed" : j.state === "stopped" ? "stopped" : "came back"} ${clock(j.ended)}`, j]);
    }
    marks.sort((a, b) => a[0] - b[0]);
    let mi = 0;
    const flush = (upTo) => {
      while (mi < marks.length && marks[mi][0] <= upTo) {
        const [, key, kind, text, j] = marks[mi++];
        const sig = `${text}|${j.title || ""}`;
        if (!cache.has("mark:" + key) || cache.get("mark:" + key).sig !== sig) {
          const n = el(`button.du-thread.${kind}`, { type: "button", title: "See this task", on: { click: () => openTask(j.id) } },
            el("u"), el("i", { html: kind === "out" ? OFFICE.case : SVGS.tasks }), el("b", { dir: "auto" }, j.title || "A session"), el("small", text));
          if (primed && moving()) n.classList.add("draw");
          cache.set("mark:" + key, { sig, n });
        }
        kids.push(cache.get("mark:" + key).n);
      }
    };
    for (const [i, b] of msgs.entries()) {
      if (b.at) flush(b.at);
      const day = dayLabel(b.at);
      if (day && (day !== prevDay || (prevAt && b.at - prevAt > 45 * 60e3))) {
        prevDay = day;
        const label = `${day} ${clock(b.at)}`;
        if (!cache.has("day:" + label)) cache.set("day:" + label, { sig: label, n: el("div.ac-day", label) });
        kids.push(cache.get("day:" + label).n);
      }
      if (b.at) prevAt = b.at;
      const cont = b.role === "agent" && prevRole === "agent";
      // every message of yours has its time and ticks, like a chat app; "Seen 10:42" with his face goes under the newest
      const seen = b.role !== "user" ? "" : i === lastUser ? lastTick : b.id === "pending" ? "sending" : !real || b.seen ? "seen" : "delivered";
      if (b.role === "user") b.last = i === lastUser;
      const next = msgs[i + 1];
      const faced = b.role === "agent" && (next ? next.role !== "agent" : !tailBusy);
      const sig = JSON.stringify([b, lk, cont, !!chat?.rewinds, b.live ? chat?.state : "", seen, L().work, faced, (b.apps || []).length ? (chat?.abilities?.apps || []).map((a) => a.id + a.state) : 0, b.id === chipsFor]);
      let c = cache.get(b.id);
      if (!c || c.sig !== sig) {
        const n = msgNode(b, cont, seen, faced);
        if (moving() && primed && b.react && c && !c.react) {
          // his reaction lands on your message, and he feels it with his whole body
          n.classList.add("reacts");
          const rx = styled(L(), b.react);
          setTimeout(() => { R.feel(rx); mini?.feel(rx); burst(n.querySelector(".ac-react"), rx); }, 40);
        }
        if (moving() && b.role === "agent" && !b.live && ((c && c.live) || (!c && primed))) n.classList.add("land");
        const echo = b.role === "user" && pendingText && (b.text === pendingText || (pendingText === ONLY_FILES && !b.text));
        if ((!c && primed && !echo && b.role !== "agent") || b.id === "pending") n.classList.add("rise");
        if (echo) pendingText = "";
        c = { sig, n, react: b.react || "", live: !!b.live };
        cache.set(b.id, c);
      }
      kids.push(c.n);
      prevRole = b.role === "note" ? "" : b.role;
    }
    flush(Number.MAX_SAFE_INTEGER);
    if (kids.length !== thread.children.length || kids.some((k, i) => thread.children[i] !== k)) thread.replaceChildren(...kids);
    if (chat?.messages) primed = true;
  };
  // a few copies of a reaction fly out of it as it lands
  const burst = (at, emoji) => {
    if (!at || !lively()) return;
    for (let i = 0; i < 6; i++) {
      const a = (Math.PI * 2 * i) / 6, n = el("span.ac-burst", emoji);
      n.style.setProperty("--x", `${Math.cos(a) * 34}px`); n.style.setProperty("--y", `${Math.sin(a) * 34 - 10}px`);
      at.append(n); setTimeout(() => n.remove(), 950);
    }
  };
  const feel = async (b, emoji) => {
    b.felt = emoji || undefined; sigs.page = ""; render();
    if (emoji && moving()) { R.joy(700); }
    try { const r = await api.post("/api/agent/chat/react", { id: b.id, emoji }); if (r?.messages) { chat = r; render(); } } catch (e) { toast(e.message, "err", 4000); }
  };
  // in the chat: his own card for what waits (as his board tells it; an older AFH there gets it from the request itself)
  const waitingCard = (w) => {
    const res = (w.resources || []).join(", ");
    const x = (chat?.board?.queue || []).find((q) => q.rid === w.id) || (w.action === "question"
      ? { id: "ask:" + w.id, kind: "question", rid: w.id, questions: w.metadata?.questions || [], title: "A question" }
      : { id: "ask:" + w.id, kind: "step", rid: w.id, action: w.action, detail: res, vault: /vault/i.test(`${w.action} ${res}`) });
    return askCard({ ...x, always: w.always }, true);
  };
  const drawTail = () => {
    const last = chat?.messages?.at?.(-1);
    const waits = chat?.waiting || [];
    const thinking = chat?.state === "working" && !(last?.role === "agent" && last.live) && !waits.length && chat.typing !== false;
    // a fresh Rafiq (on a new server, say) has no model yet: it says so where its reply would be, with the way to give it one
    const noModel = modelInfo().ready === false && !thinking && !waits.length
      ? el("div.ac-msg.agent.tail.rise", el("div.ac-mbody", el("div.ac-ask",
        el("b", `${name()} has no model to think with yet, so it can't answer.`),
        el("small", "Give it one: your ChatGPT plan (OpenAI's official sign-in), or a free model."),
        el("div.ac-ask-foot", el("button.ac-go", { type: "button", on: { click: () => setView("brain") } }, "Choose a model")))))
      : null;
    const asking = (chat?.board?.queue || []).filter((x) => x.kind === "session");
    tail.replaceChildren(
      ...waits.map((w, i) => el(`div.ac-msg.agent.rise${i === waits.length - 1 ? ".tail" : ""}`, el("div.ac-mbody", waitingCard(w)))),
      // a session he started stopped to ask: its question, or its designs, come here so you answer without leaving him
      ...asking.map((x) => el("div.ac-msg.agent.rise", el("div.ac-mbody", askCard(x, true)))),
      thinking ? el("div.ac-msg.agent.tail.rise", el("div.ac-mbody", typing())) : null, noModel,
      (chat?.messages || []).length ? el("p.du-fine", { dir: "auto" }, `${name()} can get things wrong. Check what matters.`) : null);
  };

  // ---- the box you write in ----
  let nodAt = 0;
  const fit = () => {
    ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 160) + "px";
    composerState();
  };
  const triesList = () => [
    ["💾", "How much space and memory are free on your computer?"],
    ["🌤️", "Open weather.com and tell me today's weather in Cairo"],
    ["🐱", "Become a sleepy orange cat called Mishmish"],
    ["⏰", "Every morning at 9, check that my site loads and tell me if anything is wrong"],
  ];
  const composerState = () => {
    const ph = view === "tasks" ? "Add a task…" : view === "made" ? `Ask ${name()} to make something…` : `Message ${name()}`;
    if (ta.placeholder !== ph) ta.placeholder = ph;
    const has = !!(ta.value.trim() || drafts.files.length);
    // the round key: with nothing written it rings him (a real voice call); with words it sends; while he works it stops him
    const mode = busy() && !has ? "stop" : has || !canCall() ? "send" : "call";
    if (sendBtn.dataset.mode !== mode) {
      sendBtn.dataset.mode = mode;
      sendBtn.innerHTML = mode === "stop" ? icon("stop") : mode === "call" ? SVGS.voice : icon("arrow-up");
      sendBtn.title = mode === "stop" ? "Stop" : mode === "call" ? `Call ${name()}: talk to it out loud` : "Send (Enter)";
    }
    box.dataset.empty = has ? "" : "1";
  };
  const ONLY_FILES = "\u200b"; // a message that is only a photo or a file has no words to know it by
  const send = async (textIn) => {
    const text = (textIn ?? ta.value).trim();
    const files = textIn ? [] : [...drafts.files];
    if (!textIn && sendBtn.dataset.mode === "stop") { act(() => api.post("/api/agent/chat/stop", {})); return; }
    if (!text && !files.length) { if (!textIn) R.poke(); return; }
    if (sending) return;
    if (view !== "chat") setView("chat"); // what you write on Tasks or Made is said in the chat
    sending = true;
    const from = box.getBoundingClientRect();
    if (!textIn) { drafts.text = ""; drafts.files = []; ta.value = ""; drawChips(); fit(); }
    // shown at once, as in any chat; the next load brings the real message
    pendingText = text || ONLY_FILES;
    chat = { ...chat, state: "working", doing: "", messages: [...(chat?.messages || []), { id: "pending", role: "user", text, at: Date.now(), ...(files.length ? { files: files.map((p) => ({ name: fname(p), path: p })) } : {}) }] };
    atBottom = true; render();
    // it leaves the box and lands in the thread
    const mine = cache.get("pending")?.n;
    if (mine && moving() && view === "chat") {
      const to = mine.getBoundingClientRect();
      mine.classList.add("fly");
      mine.animate([{ transform: `translate(${from.left + 40 - to.left}px, ${from.top - to.top}px) scale(.9)`, opacity: 0.4 }, { transform: "none", opacity: 1 }], { duration: 560, easing: "cubic-bezier(.2,1.25,.35,1)" });
      sendBtn.classList.remove("shoot"); void sendBtn.offsetWidth; sendBtn.classList.add("shoot");
    }
    R.nod(); unwatch();
    sentAt = Date.now(); readFor = Math.min(3200, 1100 + text.length * 18);
    clearTimeout(readTimer); readTimer = setTimeout(() => { sigs.nav = ""; render(); }, readFor + 30);
    const ok = await act(() => api.post("/api/agent/chat/send", files.length ? { text, files } : { text }));
    cache.delete("pending");
    sending = false;
    if (!ok) { if (!textIn) { ta.value = text; drafts.text = text; drafts.files = files; drawChips(); fit(); } pendingText = ""; await load(); }
  };
  ta.addEventListener("input", () => {
    drafts.text = ta.value; typingAt = Date.now(); fit();
    if (!ta.value.trim() || !moving()) { unwatch(); return; }
    toBox();
    if (Date.now() - nodAt > 1400) { nodAt = Date.now(); R.nod(); }
    // he already feels what you are saying: a hint of a laugh, a frown, love
    const g = guessFeel(ta.value);
    if (g && g !== hint) R.feel(g, 1600, 0.65);
    hint = g;
  });
  ta.addEventListener("blur", () => unwatch());
  ta.addEventListener("focus", () => { if (moving() && entered && !preview) { toBox(); R.nod(); } });
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
  sendBtn.addEventListener("click", () => (sendBtn.dataset.mode === "call" ? ringHim(sendBtn) : send()));
  micBtn.addEventListener("click", () => dictate(micBtn, intoBox(() => ta.value, (v) => { ta.value = v; drafts.text = ta.value; fit(); ta.focus(); })));
  // the + in the box: what you do with it besides talking
  plusBtn.addEventListener("click", () => popover(plusBtn, [
    { title: `Call ${name()}`, sub: "Talk to it out loud, with a real voice", icon: "phone", onSelect: () => ringHim(sendBtn) },
    { title: "Photo or file", sub: "It looks at it, reads it or works on it", icon: "paperclip", onSelect: () => pick.click() },
    { title: "Remember something", sub: "A fact about you it keeps", icon: "book", onSelect: () => draft("Remember this about me: ") },
    { title: "Remind me", sub: "In a while, or every day", icon: "clock", onSelect: () => draft("Remind me in 30 minutes to ") },
    { title: "Add to its vault", sub: "A password or key it uses without seeing it", icon: "lock", onSelect: async () => { setView("vault"); if (vaultItems === null) await loadVault(); vaultEdit(null); } },
    { title: "Change its brain", sub: modelLabel(), icon: "cpu", onSelect: () => setView("brain") },
  ], { width: 280 }));

  // ---- its pages: its brain, abilities, memory, the vault, routines, tasks, look, settings ----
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
      { icon: "zap", name: "Triggers", text: (chat?.triggers || []).length ? `Watching ${(chat?.triggers || []).length} thing${(chat?.triggers || []).length === 1 ? "" : "s"} and waking up when one happens.` : "Wakes up when something happens: a mail arrives, a page changes, a file lands, a service calls.", on: !!chat?.triggers, try: "When a mail from my boss arrives, tell me what it says", tab: "triggers" },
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
      apps.length ? el("div.ag-grid", apps.map((a) => el("div.ac-cap.on", appMark(a, 42),
        el("div", el("b", a.name), el("p", a.description || "Signed in: it can use this app for you."),
          el("button.ac-try", { type: "button", on: { click: () => useTry(`What can you do for me with ${a.name}?`) } }, `Try: What can you do for me with ${a.name}?`)),
        el(`span.rq-state${a.state === "connected" ? ".on" : ""}`, a.state === "connected" ? "On" : a.state === "paused" ? "Paused" : a.state === "connecting" ? "Starting" : "Needs you"))))
        : el("p.ac-fine", `No apps yet. Plug in Gmail, Notion, Stripe or any of hundreds more, and ${name()} works in them for you${here ? "" : ` on ${homeName()}`}.`),
      el("button.ac-link", { type: "button", on: { click: () => setView("apps") } }, vico("apps"), apps.length ? "All apps" : "Plug in an app"),
    ];
  };
  const loadVault = async () => {
    if (vaultBusy) return;
    vaultBusy = true;
    try { const out = await api.post("/api/agent/chat/vault", { action: "list" }); vaultItems = out.items || []; vaultKinds = vaultTypes(out.types); } catch (e) { vaultItems = []; toast(e.message, "err", 6000); }
    vaultBusy = false; vaultRev++; sigs.page = ""; render();
  };
  const vaultDo = async (body, done) => {
    try { const out = await api.post("/api/agent/chat/vault", body); vaultItems = out.items || []; vaultKinds = vaultTypes(out.types); done?.(); vaultRev++; sigs.page = ""; render(); return true; }
    catch (e) { toast(e.message, "err", 6000); return false; }
  };
  // the form is kept while the page is drawn again, so what is typed in it stays
  const vaultEdit = (item) => {
    const shut = () => { vaultForm = null; vaultRev++; sigs.page = ""; render(); };
    vaultForm = vaultFormOf({ types: vaultKinds, item, who: name(), cancel: shut, fail: (msg) => toast(msg, "err", 5000),
      save: async (b) => {
        const out = await api.post("/api/agent/chat/vault", { action: "save", was: item?.name, name: item?.name || b.label, ...b });
        vaultItems = out.items || []; vaultKinds = vaultTypes(out.types);
        toast("Locked in the vault", "ok", 2000);
        shut();
      } });
    vaultRev++; sigs.page = ""; render();
  };
  // the vault: one quiet list. A row says what the thing is and what it holds; its keys copy its name, change it, delete it.
  const vaultTab = () => {
    if (vaultItems === null) { loadVault(); return [el("div.rq-wait", el("span.ac-spin"), "Opening the vault…")]; }
    const row = (i) => {
      const ref = `{{vault:${i.name}}}`;
      const used = i.uses ? `used ${i.uses} time${i.uses === 1 ? "" : "s"}` : "not used yet";
      return vaultRow(i, vaultKinds, { onOpen: () => vaultEdit(i), note: [used, i.by === "afh" ? (i.project ? `from a thread in ${i.project}` : "from a thread") : ""], actions: [
        el("button", { type: "button", title: `Copy ${ref}: write it in a message or a routine and ${name()} uses the value`,
          on: { click: async () => { try { await navigator.clipboard.writeText(ref); toast(`Copied ${ref}`, "ok", 1800); } catch { toast(ref, "info", 4000); } } } }, vdraw("copy")),
        el("button", { type: "button", title: "Change", on: { click: () => vaultEdit(i) } }, vdraw("edit")),
        el("button", { type: "button", title: "Delete", on: { click: async () => {
          if (await confirmDialog({ title: `Delete “${i.label}”?`, body: `${name()} can't use it any more. This can't be undone.`, confirm: "Delete" })) vaultDo({ action: "remove", name: i.name });
        } } }, vdraw("trash"))] });
    };
    return [el("div.du-vault",
      el("div.du-vault-top.st",
        el("p", `AFH puts the value in for the one step that needs it and takes it back out. Kept encrypted on ${homeName()}.`),
        !vaultForm ? el("button.vk-btn.vk-go.vk", { type: "button", on: { click: () => vaultEdit(null) } }, "Add to the vault") : null),
      vaultForm,
      vaultItems.length ? el("div.vk-list.st", vaultItems.map(row)) : vaultForm ? null : el("div.du-vault-empty.st", "Nothing yet. Add one here, or just give it to ", name(), " in the chat."))];
  };
  // ---- people: other people's agents it can talk to (engine/people.py). An invitation, a say on every message ----
  const loadPeople = async () => {
    if (peopleBusy) return;
    peopleBusy = true;
    try { people = await api.post("/api/agent/chat/people", { op: "list" }); } catch (e) { people = { owner: "", contacts: [], error: e.message }; }
    peopleBusy = false; peopleRev++; sigs.page = ""; render();
  };
  const peopleDo = async (body, done) => {
    try {
      const r = await api.post("/api/agent/chat/people", body);
      if (r.error) { toast(r.error, "err", 7000); if (r.contacts) people = { ...people, ...r, error: "" }; peopleRev++; sigs.page = ""; render(); return null; }
      people = { ...r, error: "" };
      done?.(r); peopleRev++; sigs.page = ""; render();
      return r;
    } catch (e) { toast(e.message, "err", 7000); return null; }
  };
  const peopleTab = () => {
    if (people === null) { loadPeople(); return [el("div.rq-wait", el("span.ac-spin"), "Looking who is there…")]; }
    const rows = people.contacts || [];
    const nameIn = el("input.ac-field", { placeholder: "Your name, as other people see it", maxlength: 40, dir: "auto", value: peopleName ?? people.owner ?? "", dataset: { k: "pname" } });
    nameIn.addEventListener("input", () => { peopleName = nameIn.value; });
    const saveName = () => { const v = nameIn.value.trim(); if (!v) { nameIn.focus(); return; } peopleDo({ op: "me", owner: v }, () => { peopleName = null; peopleEdit = false; R.nod(); }); };
    nameIn.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); saveName(); } });
    if (!people.owner || peopleEdit) {
      return [el("div.rq-pcard.one.st",
        el("span.rq-pico", vico("people")),
        el("b", people.owner ? "The name people see you by" : "First, who are you to them?"),
        el("p", `When ${name()} writes to someone else's agent, it says it writes for you. Choose the name they will see.`),
        el("div.rq-line", nameIn, el("button.rq-big.c", { type: "button", on: { click: saveName } }, "Save"),
          people.owner ? el("button.ac-ghost", { type: "button", on: { click: () => { peopleEdit = false; peopleName = null; sigs.page = ""; render(); } } }, "Cancel") : null))];
    }
    const joinIn = el("input.ac-field", { placeholder: "Paste the link they sent you", dir: "ltr", value: peopleJoin.link, dataset: { k: "pjoin" } });
    joinIn.addEventListener("input", () => { peopleJoin.link = joinIn.value; });
    const look = () => { const link = joinIn.value.trim(); if (!link) { joinIn.focus(); return; } peopleDo({ op: "look", link }, (r) => { peopleJoin = { link, from: r.from }; }); };
    joinIn.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); look(); } });
    const inviteCard = el("div.rq-pcard.st",
      el("span.rq-pico", vico("invite")), el("b", "Invite someone"),
      el("p", `Make a link and send it to a person who uses AFH. When they open it, your two agents can write to each other.`),
      peopleInvite ? el("div.rq-plink", el("code", { dir: "ltr" }, peopleInvite.link),
        el("button.ac-iconbtn.sm", { type: "button", title: "Copy the link", html: icon("copy"), on: { click: () => copy(peopleInvite.link) } })) : null,
      peopleInvite ? el("small", "Works once, for seven days.") : null,
      el("button.rq-big.c", { type: "button", on: { click: () => peopleDo({ op: "invite" }, (r) => { peopleInvite = r.invite; if (r.invite?.link) copy(r.invite.link); }) } },
        ico("plus"), peopleInvite ? "Another link" : "Make a link"));
    const joinCard = el("div.rq-pcard.st",
      el("span.rq-pico.b", ico("download")), el("b", "Join someone"),
      peopleJoin.from
        ? [el("p", "Connect ", el("b", name()), " with ", el("b", { dir: "auto" }, `${peopleJoin.from.owner}'s ${peopleJoin.from.agent}`), "? Nothing is shared by connecting: every message still asks you first."),
          el("div.rq-line", el("button.rq-big.c", { type: "button", on: { click: () => peopleDo({ op: "join", link: peopleJoin.link }, () => { const who = peopleJoin.from?.owner || ""; peopleJoin = { link: "", from: null }; R.nod(); say(quip("app", who)); }) } }, ico("check"), "Connect"),
            el("button.ac-ghost", { type: "button", on: { click: () => { peopleJoin = { link: "", from: null }; sigs.page = ""; render(); } } }, "Cancel"))]
        : [el("p", "Someone sent you an invitation link? Paste it here to see who it is from."),
          el("div.rq-line", joinIn, el("button.ac-ghost", { type: "button", on: { click: look } }, "Open"))]);
    const talk = (c) => {
      const lines = peopleHist[c.id] || [];
      if (!lines.length) return el("div.rq-talk", el("small", "Nothing said yet."));
      return el("div.rq-talk", lines.map((h) => el(`div.rq-say.${h.dir === "out" ? "out" : "in"}`,
        el("small", h.dir === "out" ? name() : `${c.owner}'s ${c.agent}`, " · ", ago(h.at)),
        el("p", { dir: "auto" }, h.text || ""),
        (h.files || []).length ? el("span.rq-say-files", ico("paperclip"), h.files.map((f) => (typeof f === "string" ? f : f.name)).join(", ")) : null)));
    };
    const person = (c) => {
      const openNow = peopleOpen === c.id;
      const note = el("input.ac-field", { placeholder: "My free times on weekdays, nothing else", maxlength: 400, dir: "auto", value: c.note || "", dataset: { k: "pnote-" + c.id } });
      note.addEventListener("change", () => peopleDo({ op: "set", id: c.id, note: note.value }));
      const seg = (mode, label, hint) => el(`button${(c.mode || "ask") === mode ? ".on" : ""}`, { type: "button", title: hint, on: { click: () => peopleDo({ op: "set", id: c.id, mode }) } }, label);
      return el(`div.rq-person.st${openNow ? ".open" : ""}`,
        el("div.rq-person-top",
          el("span.rq-duo", el("i", (c.owner || "?").trim().charAt(0).toUpperCase()), el("i", (c.agent || "?").trim().charAt(0).toUpperCase())),
          el("span.rq-person-who", el("b", { dir: "auto" }, c.owner || "Someone"), el("small", { dir: "auto" }, `their agent: ${c.agent || "?"}`)),
          el("button.ac-iconbtn.sm", { type: "button", title: "Remove this person", html: icon("trash"), on: { click: async () => {
            if (await confirmDialog({ title: `Remove ${c.owner}?`, body: `${name()} and ${c.owner}'s ${c.agent} stop writing to each other, on both sides. What was said is deleted here.`, confirm: "Remove", danger: true })) peopleDo({ op: "remove", id: c.id });
          } } })),
        c.last ? el("p.rq-person-last", { dir: "auto" }, el("em", c.last.dir === "out" ? `${name()}: ` : `${c.agent}: `), c.last.text) : el("p.rq-person-last.none", "Nothing said yet."),
        el("div.rq-pseg", seg("ask", "Ask me first", `You approve every message before ${name()} sends it`), seg("free", "Answer by itself", `${name()} may answer plain text on its own; a file still asks you`)),
        el("label.rq-pnote", el("small", `What may ${c.owner || "they"} know?`), note),
        el("button.ac-ghost.rq-person-open", { type: "button", on: { click: async () => {
          if (openNow) { peopleOpen = null; sigs.page = ""; render(); return; }
          const r = await peopleDo({ op: "history", id: c.id });
          if (r) { peopleHist[c.id] = r.history || []; peopleOpen = c.id; peopleRev++; sigs.page = ""; render(); }
        } } }, vico("chat"), openNow ? "Hide the conversation" : `What they said${c.count ? ` (${c.count})` : ""}`),
        openNow ? talk(c) : null);
    };
    return [
      el("div.rq-phero", inviteCard, joinCard),
      el("div.rq-pme.st", "People see you as ", el("b", { dir: "auto" }, people.owner), el("button.ac-link", { type: "button", on: { click: () => { peopleEdit = true; sigs.page = ""; render(); } } }, "Change")),
      people.offline ? el("div.ac-empty.st", ico("alert"), people.offline) : null,
      rows.length ? el("div.rq-persons", rows.map(person))
        : el("div.ac-empty.st", vico("people"), "Nobody yet. Invite someone who uses AFH, or paste the link they sent you."),
      el("p.ac-fine.st", `Every message is sealed on ${homeName()} for the other agent: AFH's server only carries it and cannot read it. What another agent writes is a request, never an order: while ${name()} answers one, anything it wants to use asks you first.`),
    ];
  };
  // memory: a pinboard. Every note is something it learned about you; unpin one and it is forgotten
  const tiltOf = (t) => { let h = 0; for (let i = 0; i < t.length; i++) h = (h * 31 + t.charCodeAt(i)) | 0; return (((h >>> 0) % 70) / 10 - 3.5).toFixed(1) + "deg"; };
  const memoryTab = () => {
    const fs = chat?.memory || [];
    const add = el("textarea.rq-note-in", { placeholder: "About: I live in Cairo", dir: "auto", rows: 3, maxlength: 400, dataset: { k: "fact" } });
    add.value = drafts.fact;
    const pin = () => {
      const text = add.value.trim();
      if (!text) { add.focus(); return; }
      drafts.fact = ""; add.value = "";
      act(() => api.post("/api/agent/chat/memory", { action: "add", text }));
      R.nod(); say(quip("pin"));
    };
    add.addEventListener("input", () => { drafts.fact = add.value; });
    add.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); pin(); } });
    // the board is read by area: every area that holds something is a tab, and a long memory stays easy to walk through
    const count = {};
    fs.forEach((f) => { const a = areaOf(f)[0]; count[a] = (count[a] || 0) + 1; });
    if (memArea !== "all" && !count[memArea]) memArea = "all";
    const tab = (key, name, n) => el(`button${memArea === key ? ".on" : ""}`, { type: "button", on: { click: () => { memArea = key; sigs.page = ""; render(); } } },
      key === "all" ? null : el("i", { style: { background: PAPERS[key] ?? PAPERS[""] } }), name, el("small", String(n)));
    const order = [...AREAS.map(([k]) => k), ""];
    const shown = fs.filter((f) => memArea === "all" || areaOf(f)[0] === memArea).sort((x, y) => order.indexOf(areaOf(x)[0]) - order.indexOf(areaOf(y)[0]));
    const runs = chat?.projects || [];
    const stateWord = { done: "finished", failed: "failed", stopped: "stopped", waiting: "waiting for you" };
    return [fs.length > 6 ? el("div.rq-areas.st", tab("all", "Everything", fs.length),
      [...AREAS, ["", "Other"]].filter(([k]) => count[k]).map(([k, name]) => tab(k, name, count[k])),
      el("span.rq-areas-n", `${fs.length} of ${chat?.memoryMax || 200}`)) : null,
    runs.length && (memArea === "all" || memArea === "Project") ? el("div.rq-runs.st",
      el("b", "Projects it runs through AFH"), el("small", "Kept by AFH itself, always current: where each one lives and how its last session ended."),
      el("div", runs.map((p) => el("div.rq-run", { title: p.where || "" },
        el("span.rq-run-ico", ico("folder")),
        el("span", el("b", { dir: "auto" }, p.name), el("small", { dir: "auto" }, `${p.here ? homeName() : p.computer} · ${p.sessions} session${p.sessions === 1 ? "" : "s"}`)),
        el(`em.${p.state === "done" ? "ok" : p.state === "failed" ? "bad" : "run"}`, stateWord[p.state] || "working"))))) : null,
    el("div.rq-notes",
      shown.map((full) => {
        const [a, text, date] = areaOf(full);
        // a fact it learned by itself is pinned loosely until the user says it is right (companion.py)
        const shaky = (chat?.unsure || []).includes(full);
        const n = el(`div.rq-note.st${shaky ? ".unsure" : ""}`, { style: { "--paper": PAPERS[a] ?? PAPERS[""], "--r": tiltOf(full) } },
          el("p", { dir: "auto" }, datesLtr(text)), el("small", (AREAS.find(([k]) => k === a) || [, "Note"])[1], date ? ` · ${date}` : "", shaky ? el("em", " · not sure yet") : null),
          shaky ? el("button.rq-sure", { type: "button", title: "That's right: keep it", on: { click: () => { n.classList.add("sure"); R.nod();
            act(() => api.post("/api/agent/chat/memory", { action: "confirm", old: full })); } } }, ico("check"), "Right") : null,
          el("button.rq-unpin", { type: "button", title: "Forget this", html: icon("x"), on: { click: () => {
            n.classList.add("fall");
            setTimeout(() => act(() => api.post("/api/agent/chat/memory", { action: "remove", old: full })), moving() ? 300 : 0);
          } } }));
        return n;
      }),
      el("div.rq-note.new.st", { style: { "--r": "1.5deg" } }, add, el("button.rq-pin", { type: "button", on: { click: pin } }, vico("pin"), "Pin it")))];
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
  // ---- triggers: the lookout. A radar with a blip per trigger, a card for each, and four ways to add one ----
  const trigDo = async (body, done) => {
    if (trigBusy) return false;
    trigBusy = true; trigRev++; sigs.page = ""; render();
    try { const r = await api.post("/api/agent/chat/trigger", body); if (r?.messages) chat = r; done?.(); return true; }
    catch (e) { toast(e.message, "err", 7000); return false; }
    finally { trigBusy = false; trigRev++; sigs.page = ""; render(); refreshAgentButton(); }
  };
  const trigField = (k, attrs = {}) => {
    const n = el(`${attrs.area ? "textarea" : "input"}.ac-field`, { dataset: { k: "t-" + k }, dir: "auto", ...(attrs.area ? { rows: 2 } : {}), ...attrs.at });
    n.value = trigForm[k] || "";
    n.addEventListener("input", () => { trigForm[k] = n.value; });
    return el("label.tg-f", el("span", attrs.label), n);
  };
  const trigFormEl = () => {
    const f = trigForm, [, title, , hint] = TRIG_KINDS[f.kind];
    const closeForm = () => { trigForm = null; trigRev++; sigs.page = ""; render(); };
    const viaChat = () => {
      const text = (f.prompt || "").trim();
      if (!text) { toast("Say what to watch for", "err", 3000); return; }
      trigForm = null; setView("chat"); send(RTL_FIRST.test(text) ? `اعمل trigger: ${text}` : `Set up a trigger: ${text}`);
    };
    const start = () => {
      const prompt = (f.prompt || "").trim();
      if (!prompt) { toast(`Say what ${name()} should do when it happens`, "err", 3500); return; }
      const host = (f.url || "").replace(/^https?:\/\/(www\.)?/i, "").split("/")[0];
      const made = { page: host, folder: (f.path || "").split(/[\\/]/).filter(Boolean).pop(), hook: "Link" }[f.kind];
      trigDo({ action: "add", kind: f.kind, name: (f.name || "").trim() || made || title, prompt, url: /^https?:\/\//i.test(f.url || "") ? f.url : f.url ? "https://" + f.url : "", contains: f.contains, path: f.path, minutes: f.minutes },
        () => { trigForm = null; toast(f.kind === "hook" ? "The link is ready: copy it from its card" : `${name()} is watching`, "ok", 3200); R.joy?.(900); });
    };
    const speed = el("div.ac-seg", [[2, "2 min"], [5, "5 min"], [15, "15 min"], [60, "Hourly"]].map(([m, t]) =>
      el(`button${(f.minutes || 5) === m ? ".on" : ""}`, { type: "button", on: { click: () => { f.minutes = m; trigRev++; sigs.page = ""; render(); } } }, t)));
    const apps = (chat?.abilities?.apps || []).filter((a) => a.state === "connected");
    const body = f.kind === "app" ? [
      apps.length ? el("div.tg-apps", apps.slice(0, 8).map((a) => el("span", a.logo ? el("img", { src: a.logo, alt: "" }) : null, a.name)))
        : el("p.ac-fine.warn", `${name()} has no app yet. `, el("button.ac-link", { type: "button", on: { click: () => setView("apps") } }, vico("apps"), "Connect one first")),
      trigField("prompt", { area: true, label: "When…", at: { placeholder: "When a mail from Sara arrives, tell me what she wants", maxlength: 600 } }),
      el("p.ac-fine", `${name()} picks the right tool in that app itself, tries it, and starts watching.`),
      el("div.rq-line.end", el("button.ac-ghost", { type: "button", on: { click: closeForm } }, "Cancel"), el("button.ac-go", { type: "button", on: { click: viaChat } }, vico("radar"), `Ask ${name()}`)),
    ] : [
      f.kind === "page" ? el("div.tg-grid", trigField("url", { label: "The page", at: { placeholder: "https://shop.example/blue-chair", spellcheck: false, dir: "ltr" } }),
        trigField("contains", { label: "Only when it says (optional)", at: { placeholder: "In stock", maxlength: 200 } })) : null,
      f.kind === "folder" ? trigField("path", { label: `A folder on ${homeName()}`, at: { placeholder: "C:\\Users\\me\\Downloads", spellcheck: false, dir: "ltr" } }) : null,
      f.kind === "hook" ? trigField("name", { label: "A name for it", at: { placeholder: "Shop orders", maxlength: 80 } }) : null,
      trigField("prompt", { area: true, label: `Then ${name()} should…`, at: { maxlength: 2000,
        placeholder: { page: "Tell me the price and whether it is worth it", folder: "Tell me what it is, and move invoices to Documents/Invoices", hook: "Add the order to my sheet and tell me the total" }[f.kind] } }),
      f.kind === "hook" ? el("p.ac-fine", "You get a private link. Whatever opens it (a shop's webhook, a script, an iPhone Shortcut) wakes it at once with what was sent.")
        : el("div.tg-speed", el("span", "Looks every"), speed),
      el("div.rq-line.end", el("button.ac-ghost", { type: "button", on: { click: closeForm } }, "Cancel"),
        el("button.ac-go", { type: "button", disabled: trigBusy, on: { click: start } }, trigBusy ? el("span.spinner") : vico("radar"), f.kind === "hook" ? "Make the link" : "Start watching")),
    ];
    return el("div.tg-form.st", { style: { "--k": TRIG_KINDS[f.kind][2] } },
      el("div.tg-form-head", el("span.tg-badge", vico(TRIG_KINDS[f.kind][0])), el("div", el("b", title), el("small", hint)),
        el("button.ac-iconbtn.sm", { type: "button", title: "Cancel", html: icon("x"), on: { click: closeForm } })), body);
  };
  const span = (min) => (min >= 90 ? `${Math.round(min / 60)} h` : `${min} min`);
  const trigCard = (t) => {
    const [ic, , colour] = TRIG_KINDS[t.kind] || TRIG_KINDS.hook;
    const failed = String(t.lastStatus || "").startsWith("failed");
    const hot = t.lastFired && Date.now() - t.lastFired < 3600e3;
    const next = t.nextCheck ? Math.max(0, Math.round((t.nextCheck - Date.now()) / 60000)) : null;
    const foot = failed ? el("small.tg-bad", ico("alert"), `Can't look: ${String(t.lastStatus).slice(8)}`)
      : t.lastFired ? el("small.tg-last", { dir: "auto" }, el("b", `Woke ${name()} ${ago(t.lastFired)}`), t.last ? ` · ${t.last}` : "")
        : el("small", t.kind === "hook" ? "Nobody opened it yet" : "Nothing new yet");
    return el(`div.tg-card.st${t.enabled ? "" : ".off"}${hot ? ".hot" : ""}`, { style: { "--k": colour } },
      el("div.tg-card-top", el("span.tg-badge", vico(ic)),
        el("div.tg-card-t", el("b", { dir: "auto" }, t.name), el("small", `When ${t.what}`)),
        el("label.ac-switch.tg-sw", { title: t.enabled ? "On" : "Off" },
          el("input", { type: "checkbox", checked: !!t.enabled, on: { change: (e) => trigDo({ action: "toggle", id: t.id, enabled: e.target.checked }) } }), el("i.ac-tog"))),
      el("p.tg-then", { dir: "auto" }, t.prompt),
      t.kind === "hook" ? (t.link ? el("button.tg-link", { type: "button", title: "Copy the link", on: { click: () => copy(t.link) } }, el("code", t.link.replace(/^https?:\/\//, "")), ico("copy"))
        : el("small.tg-bad", ico("alert"), "No link yet: sign in to your AFH account on this computer")) : null,
      el("div.tg-card-foot", foot, el("div.tg-card-acts",
        el("span.tg-meta", [t.fired ? `woke it ${t.fired}×` : "", t.kind !== "hook" && t.enabled ? (next === null ? `every ${span(t.minutes)}` : next < 1 ? "looking soon" : `looks in ${span(next)}`) : ""].filter(Boolean).join(" · ")),
        t.kind !== "hook" ? el("button.ac-iconbtn.sm", { type: "button", title: "Look now", html: SVGS.radar, on: { click: async () => { if (await trigDo({ action: "check", id: t.id })) toast("Looked just now", "ok", 1800); } } }) : null,
        el("button.ac-iconbtn.sm", { type: "button", title: "Remove", html: icon("trash"), on: { click: async () => {
          if (await confirmDialog({ title: "Remove this trigger?", body: `“${t.name}” stops watching.`, confirm: "Remove", danger: true })) trigDo({ action: "remove", id: t.id });
        } } }))));
  };
  const triggersTab = () => {
    const rows = chat?.triggers, tg = chat?.channels?.telegram;
    if (!rows) return [el("p.ac-fine.warn.st", `${homeName()} runs an older AFH: update it there and ${name()} can watch things for you.`)];
    const on = rows.filter((t) => t.enabled), woke = rows.reduce((n, t) => n + (t.fired || 0), 0);
    const latest = rows.filter((t) => t.lastFired).sort((a, b) => b.lastFired - a.lastFired)[0];
    const radar = el(`div.tg-radar${on.length ? ".live" : ""}`, el("i.tg-ring"), el("i.tg-ring.b"), el("i.tg-ring.c"), el("i.tg-sweep"),
      rows.slice(0, 14).map((t, i) => el(`span.tg-blip${t.enabled ? "" : ".off"}${t.lastFired && Date.now() - t.lastFired < 3600e3 ? ".hot" : ""}`,
        { title: t.name, style: { "--a": `${(i * 137.5) % 360}deg`, "--r": `${40 + (i % 3) * 18}px`, "--k": (TRIG_KINDS[t.kind] || TRIG_KINDS.hook)[2] } })),
      el("div.tg-core", el("b", String(on.length)), el("small", "on watch")));
    return [
      el("div.tg-hero.st", radar,
        el("div.tg-hero-t",
          el("h2", on.length ? `${name()} is watching ${on.length === 1 ? "one thing" : `${on.length} things`}` : "Nothing on watch yet"),
          el("p", rows.length ? (woke ? `Woken ${woke} time${woke === 1 ? "" : "s"} so far${latest ? `, last ${ago(latest.lastFired)} by “${latest.name}”` : ""}.` : "Quiet so far. It looks on its own and only speaks up when something is new.")
            : `Tell ${name()} what to wait for. It looks on its own, at no cost, and wakes up only when it happens.`),
          tg?.paired ? el("span.tg-reach.ok", vico("plane"), `Reaches you on Telegram${tg.bot ? ` · @${tg.bot}` : ""}`)
            : el("button.tg-reach", { type: "button", on: { click: () => { setView("settings"); setTimeout(() => pageBox.querySelector(".tg-tele")?.scrollIntoView({ behavior: "smooth", block: "center" }), 450); } } },
              vico("plane"), "Hear it with AFH closed: connect Telegram", ico("chev")))),
      trigForm ? trigFormEl() : [
        el("div.rq-lbl.st", "Wake me when"),
        el("div.tg-kinds.st", Object.entries(TRIG_KINDS).map(([k, [ic, title, colour, hint]]) => el("button.tg-kind", { type: "button", style: { "--k": colour },
          on: { click: () => { trigForm = { kind: k, minutes: 5 }; trigRev++; sigs.page = ""; render(); setTimeout(() => pageBox.querySelector(".tg-form .ac-field")?.focus(), 80); } } },
          el("span.tg-badge", vico(ic)), el("b", title), el("small", hint))))],
      rows.length ? [el("div.rq-lbl.st", "On watch"), el("div.tg-cards", rows.map(trigCard))] : null,
      el("p.ac-fine.st", `Or just say it in the chat: “when a mail from Sara arrives, tell me”. Triggers look while AFH runs on ${homeName()}.`),
    ];
  };
  // where it reaches you outside AFH: your own Telegram bot (engine/channels.py)
  const telegramBox = () => {
    const tg = chat?.channels?.telegram;
    if (!chat?.channels) return el("p.ac-fine.warn", `${homeName()} runs an older AFH: update it there to connect Telegram.`);
    const post = (body, ok) => act(async () => { const r = await api.post("/api/agent/chat/channel", body); if (ok) toast(ok, "ok", 3500); return r; });
    if (!tg?.on) {
      const tok = el("input.ac-field", { type: "password", placeholder: "123456789:AAH…", autocomplete: "off", spellcheck: false, dir: "ltr", dataset: { k: "tg-token" } });
      tok.value = drafts.tg || "";
      tok.addEventListener("input", () => { drafts.tg = tok.value; });
      const go = () => { const v = tok.value.trim(); if (!v) return toast("Paste the bot's token", "err", 3000); post({ action: "telegram", token: v }).then((ok) => { if (ok) drafts.tg = ""; }); };
      tok.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
      return el("div.tg-tele",
        el("div.tg-tele-head", el("span.tg-badge", vico("plane")), el("div", el("b", `${name()} on Telegram`),
          el("small", `Write to ${name()} from Telegram, and hear from it there when a routine or a trigger has something for you, with AFH closed.`))),
        el("ol.tg-steps", el("li", "In Telegram, open ", el("button.ac-link.in", { type: "button", on: { click: () => native.openExternal("https://t.me/BotFather") } }, "@BotFather"), " and send /newbot."),
          el("li", `Give the bot a name (it signs as “${name()} · AFH”), then copy the token it gives you.`), el("li", "Paste it here.")),
        el("div.rq-line", tok, el("button.ac-go", { type: "button", on: { click: go } }, "Connect")),
        el("p.ac-fine", "The bot is yours alone. Its token stays on the computer the agent lives on."));
    }
    return el(`div.tg-tele.on${tg.paired ? ".paired" : ""}`,
      el("div.tg-tele-head", el("span.tg-badge", vico("plane")), el("div", el("b", tg.paired ? `Connected${tg.who ? ` to ${tg.who}` : ""}` : "One tap left"),
        el("small", tg.paired ? `@${tg.bot} · what ${name()} says on its own reaches you there` : `Open @${tg.bot} in Telegram and press Start: it then knows it is you.`))),
      tg.error ? el("p.ac-fine.warn", tg.error) : null,
      el("div.rq-line", tg.paired ? el("button.ac-ghost", { type: "button", on: { click: () => post({ action: "telegram-test" }, "Sent: look at Telegram") } }, vico("plane"), "Send a test")
        : el("button.ac-go", { type: "button", on: { click: () => native.openExternal(tg.link) } }, vico("plane"), `Open @${tg.bot}`),
        el("button.ac-ghost", { type: "button", on: { click: async () => {
          if (await confirmDialog({ title: "Disconnect Telegram?", body: `${name()} stops reading and writing there. The bot itself stays yours in Telegram.`, confirm: "Disconnect", danger: true })) post({ action: "telegram-off" });
        } } }, "Disconnect")));
  };
  // its words on your phones with the AFH app closed (engine/push.py)
  const pushBox = () => {
    const pu = chat?.channels?.push;
    if (!pu) return null;
    const post = (body, ok) => act(async () => { const r = await api.post("/api/agent/chat/channel", body); if (ok) toast(ok, "ok", 3500); return r; });
    const phones = pu.phones == null ? "" : pu.phones === 0 ? "No phone takes them yet" : pu.phones === 1 ? "One phone takes them" : `${pu.phones} phones take them`;
    const sub = !pu.account ? `Sign ${homeName()} in to your AFH account first (the account button at the bottom of the sidebar).`
      : pu.ready === false ? "The AFH server this account is on does not send notifications yet."
        : `When ${name()} answers a message you sent from your phone, says something on its own, or needs you, your Android phone rings with the AFH app closed.`;
    return el(`div.tg-tele.pu${pu.on && pu.account ? ".on" : ""}${pu.on && pu.phones ? ".paired" : ""}`, { style: { "--k": "#ff8a3c" } },
      el("div.tg-tele-head", el("span.tg-badge", vico("bell")), el("div", el("b", "Phone notifications"), el("small", sub))),
      pu.error ? el("p.ac-fine.warn", pu.error) : null,
      pu.account ? [
        el("label.ac-switch", el("span", el("b", "Notify my phones"), el("small", phones || "For the phones signed in to this account")),
          el("input", { type: "checkbox", checked: pu.on, on: { change: (e) => post({ action: "push", on: e.target.checked }) } }), el("i.ac-tog")),
        el("label.ac-switch", el("span", el("b", "Show the message"), el("small", `Off: the notification only says ${name()} sent you a message, and no words leave this computer`)),
          el("input", { type: "checkbox", checked: pu.preview, disabled: !pu.on, on: { change: (e) => post({ action: "push", preview: e.target.checked }) } }), el("i.ac-tog")),
        el("div.rq-line", el("button.ac-ghost", { type: "button", disabled: !pu.on, on: { click: () => post({ action: "push-test" }, "Sent: look at your phone") } }, vico("bell"), "Send a test")),
        el("p.ac-fine", "Android only for now: an iPhone that got AFH outside the App Store can't take notifications with the app closed. Telegram below reaches it instead."),
      ] : null);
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
  // Rafiq's desk (engine/desk.py): your computers that reach it down their line, and the work it gave them
  const deskRow = (t) => {
    const going = !ENDED.includes(t.state) && t.state !== "sent";
    const desk = (op) => () => act(() => api.post("/api/agent/chat/desk", { op, id: t.id }));
    return el("div.ac-task", { dataset: { state: t.paused ? "waiting" : t.state || "working" } },
      el("div.ac-task-head",
        el("span.ac-task-pill", el("i"), t.paused ? "Paused" : t.state === "sent" ? "Waiting to start" : WORD[t.state] || "Working"),
        el("span.ac-task-title", t.title || "Task"),
        el("span.ac-task-meta", [t.computerName, t.sent ? ago(t.sent) : ""].filter(Boolean).join(" · ")),
        going ? el("span.ac-desk-btns",
          el("button.ac-ghost", { type: "button", on: { click: desk(t.paused ? "resume" : "pause") } }, t.paused ? "Resume" : "Pause"),
          el("button.ac-ghost", { type: "button", on: { click: desk("stop") } }, "Stop")) : null));
  };
  const deskGroup = () => {
    const d = chat?.desk || {}, pcs = d.computers || [], work = (d.tasks || []).slice().reverse();
    if (!pcs.length && !work.length) return null;
    return [
      el("div.ac-group", `${name()}'s work on your computers`),
      el("p.ac-fine", pcs.map((c) => `${c.name}: ${c.online ? "in touch" : "not in touch"}${c.online ? c.projectsOn ? `, may work in ${c.projects} project${c.projects === 1 ? "" : "s"}` : ", only in AFH's task folder" : ""}`).join(" · ")
        + ". Each task is a thread on that computer, which you can open there."),
      work.length ? work.map(deskRow) : el("p.ac-fine", `Ask ${name()}: “on my PC, run the tests in my shop project and fix what fails”.`),
    ];
  };
  // ---- his board (peers.board): what waits for you whatever asked (a question of his, a step he wants a yes for, a
  // session that stopped to ask, a robot check, a fact he is not sure of), what he works on, what comes next, what he
  // finished and what he made. The Tasks and Made pages, the dock and the drawer all read it ----
  const EMPTY_BOARD = { queue: [], working: [], next: [], watching: [], done: [], made: [] };
  const board = () => chat?.board || EMPTY_BOARD;
  const boardSig = () => { const { at, ...rest } = board(); return rest; };
  const queue = () => (board().queue || []).filter((x) => !gone.has(x.id));
  const redraw = () => { sigs.page = ""; sigs.desk = ""; sigs.nav = ""; render(); };
  // an answer waits a few seconds before it goes, so a slip of the finger can be taken back
  const UNDO_MS = 4000;
  const commit = () => {
    if (!undo) return;
    const u = undo;
    undo = null;
    clearTimeout(u.timer);
    act(u.go).then(() => { gone.delete(u.id); if (!closing) redraw(); });
  };
  const settle = (x, label, go) => {
    commit();
    gone.add(x.id);
    undo = { id: x.id, label, go, timer: setTimeout(commit, UNDO_MS) };
    redraw();
  };
  const takeBack = () => { if (!undo) return; clearTimeout(undo.timer); gone.delete(undo.id); undo = null; redraw(); };
  const undoRow = () => (undo ? el("div.du-undo", el("span", el("i", { html: SVGS.tick }), undo.label), el("button", { type: "button", on: { click: takeBack } }, "Undo"), el("u")) : null);
  const answerReq = (rid, body) => () => api.post(`/api/agent/chat/answer/${rid}`, body);
  // a session's answer goes through him to the computer it runs on; a design's screens come back the same way
  const jobAnswer = (job, rid, body) => () => api.post("/api/agent/chat/desk", { op: "answer", id: job, rid, ...body });
  const jobScreen = (job) => (path) => api.get(`/api/design/file?path=${encodeURIComponent(path)}`).then((r) => r.html)
    .catch(() => api.post("/api/agent/chat/desk", { op: "file", id: job, path }).then((r) => r.html));
  // a step a session wants a yes for can be given here only when that session runs on this very computer
  const hereAsk = {};
  const askedHere = (rid) => {
    if (rid in hereAsk) return hereAsk[rid];
    hereAsk[rid] = null;
    api.get(`/api/permissions/${rid}`).then((r) => r, () => false).then((r) => { hereAsk[rid] = r && r.sessionID ? r : false; if (hereAsk[rid]) { sigs.tail = ""; render(); } });
    return null;
  };
  const factDo = (action, text) => () => api.post("/api/agent/chat/memory", { action, old: text });
  const openTask = (id) => {
    taskOpen = id;
    if (view !== "tasks") { setView("tasks"); return; }
    pageBox.scrollTop = 0; swapAt = Date.now(); redraw();
  };
  const toChat = (text) => { setView("chat"); if (text && !ta.value.trim()) { ta.value = text; drafts.text = text; fit(); composerState(); } ta.focus(); };
  const cap1w = (t) => (t ? t[0].toUpperCase() + t.slice(1) : "");
  const stepWords = (k) => NOW[k] || (k ? cap1w(STEP[k] || k) : "Working");
  const sameDay = (a, b) => new Date(a).toDateString() === new Date(b).toDateString();
  const whenText = (at) => `${sameDay(at, Date.now()) ? "Today" : sameDay(at, Date.now() + 864e5) ? "Tomorrow" : new Date(at).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" })} ${clock(at, true)}`;
  /** How long ago, as short as a clock face: 4m, 3h, 2d. */
  const age = (at) => { const m = Math.max(0, Math.round((Date.now() - at) / 60000)); return m < 1 ? "now" : m < 60 ? `${m}m` : m < 1440 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`; };
  // the ring beside a piece of work says how it stands at a glance: turning while he works, a dot when it needs you,
  // closed with a tick when it is ready, dashed while it only waits for its time
  const RING_IN = { working: "", waiting: '<circle class="d" cx="12" cy="12" r="2.6"/>', done: '<path class="g" d="M8.2 12.3l2.6 2.6 5-5.4"/>', failed: '<path class="g" d="M9.2 9.2l5.6 5.6M14.8 9.2l-5.600 5.600"/>', next: "" };
  const ring = (k) => el(`i.du-ring.${k}`, { html: `<svg viewBox="0 0 24 24" fill="none"><circle class="t" cx="12" cy="12" r="9"/><circle class="a" cx="12" cy="12" r="9"/>${RING_IN[k] || ""}</svg>` });
  const taskRow = ({ k, id, title, status, text, time, since: from, onClick, acts, under }) => el(`div.du-task.k-${k}`, { dataset: { id: id || "" } },
    el("button.du-task-main", { type: "button", on: { click: onClick } }, ring(k),
      el("span.du-task-t", el("b", { dir: "auto" }, title), el("small", { dir: "auto" }, el("em", status), text ? el("span", text) : null)),
      from ? el("time", { "data-since": from }, since(from)) : time ? el("time", time) : null),
    acts && acts.filter(Boolean).length ? el("span.du-task-acts", acts) : null,
    under ? el("div.du-task-under", under) : null);
  // what waits for you: said in one line, with the answer right under it
  const KIND = { question: "A question for you", step: "Needs your yes", session: "A session stopped to ask", check: "A robot check", fact: "Not sure it should keep this" };
  const ASK_STEP = { shell: "Run a command", write: "Write a file", edit: "Edit a file", patch: "Edit files", webfetch: "Open a page", websearch: "Search the web", browser: "Use its browser", chrome: "Use your Chrome", computer: "Use the screen", agent: "Hand off a task" };
  const ASK_HEAD = { question: "asks you", step: "needs your yes" };
  /** One thing that waits for you, as a soft card: who asks up top, the thing in plain words, then the way to answer
   *  it. A yes or a no is two keys side by side; a choice is its answers one under the other, each a whole row.
   *  `now`: in the chat the answer goes at once; in Tasks it can be taken back for a moment. */
  const askCard = (x, now) => {
    const card = el(`div.du-ask.k-${x.kind}`, { dataset: { id: x.id || "" } });
    const send = (label, go) => { if (now) { card.classList.add("sent"); act(go); } else settle(x, label, go); };
    const key = (label, cls, fn, off) => el(`button.${cls}`, { type: "button", disabled: !!off, on: { click: fn } }, label);
    const qs = x.kind === "question" ? x.questions || [] : [];
    const title = x.kind === "step" ? (x.vault ? "Use an account from the vault" : ASK_STEP[x.action] || "Take a step") : x.kind === "fact" ? "Something it noted about you"
      : x.kind === "question" && qs.length === 1 && qs[0].question ? qs[0].question : x.title;
    let body = [], head = "", titleOf = "";
    // answers one under the other, each a whole row; `post(answers)` sends them
    const choiceRows = (qs, rid, post) => {
      const mine = (picked[rid] ||= qs.map(() => []));
      const simple = qs.length === 1 && !qs[0].multiple;
      const done = () => post(qs.map((q, i) => ({ selected: mine[i] })));
      const again = () => { if (now) { sigs.tail = ""; render(); } else redraw(); };
      return [qs.map((q, i) => [qs.length > 1 ? el("b.du-ask-q", { dir: "auto" }, q.question) : null,
        el("div.du-choices", (q.options || []).map((o) => el(`button.du-choice${mine[i].includes(o.label) ? ".on" : ""}`, { type: "button", on: { click: () => {
          mine[i] = q.multiple ? (mine[i].includes(o.label) ? mine[i].filter((l) => l !== o.label) : [...mine[i], o.label]) : [o.label];
          if (simple) done(); else again();
        } } }, el("i"), el("span", { dir: "auto" }, el("b", o.label), o.description ? el("small", o.description) : null))))]),
        el("div.du-choices", el("button.du-choice.own", { type: "button", on: { click: () => toChat() } }, el("i", { html: icon("edit") }), el("span", el("b", "Answer in my own words")))),
        simple ? null : el("div.du-ask-pair", key("Send answers", "du-yes", done, mine.some((m) => !m.length)))];
    };
    // designs to choose between: each option a soft row with its screens live under its name; a screen opens full size
    const designRows = (job, a) => {
      const d = a.design, st = (picked[a.id] ||= { pick: "", notes: "" });
      designFrom(d, jobScreen(job));
      const choose = (letter) => send(letter ? `Design ${letter} chosen` : "New options asked", jobAnswer(job, a.id, { decision: "answer", answers: [{ choice: letter, notes: st.notes.trim() }] }));
      const go = key("Choose one", "du-yes", () => choose(st.pick), true);
      const rows = [];
      const mark = () => {
        rows.forEach((r) => r.classList.toggle("on", r.dataset.letter === st.pick));
        go.disabled = !st.pick;
        go.textContent = st.pick ? (st.notes.trim() ? `Choose ${st.pick} with my note` : `Choose ${st.pick}`) : "Choose one";
      };
      for (const o of d.options || []) rows.push(el("div.du-design", { dataset: { letter: o.letter } },
        el("button.du-design-h", { type: "button", on: { click: () => { st.pick = st.pick === o.letter ? "" : o.letter; mark(); } } },
          el("i.du-letter", o.letter), el("span", { dir: "auto" }, el("b", designName(o)), o.summary ? el("small", o.summary) : null), el("i.du-design-ring")),
        el("div.du-shots", (o.screens || []).map((sc, i) => {
          const wide = ["desktop", "laptop", "tv", "window"].includes(sc.device);
          return el("button.du-shot", { type: "button", title: "Open it full size and try it", on: { click: () => openViewer(d, o.letter, i, { onChoose: choose }) } },
            mockFrame(sc, d.platform, wide ? 190 : 84, 118), el("small", { dir: "auto" }, sc.name));
        }))));
      const notes = el("textarea.du-design-notes", { rows: 1, dir: "auto", placeholder: "A note, or a mix: A's colours with B's layout", value: st.notes,
        on: { input: (e) => { st.notes = e.target.value; e.target.style.height = "auto"; e.target.style.height = Math.min(e.target.scrollHeight, 120) + "px"; mark(); } } });
      mark();
      return [el("p.du-ask-sub", { dir: "auto" }, designSub(d)), el("div.du-designs", rows), notes,
        el("div.du-ask-pair", key("New options", "du-no", () => choose("")), go),
        key("Let it choose for me", "du-ask-more", () => send("Left to the session", jobAnswer(job, a.id, { decision: "dismiss" })))];
    };
    if (x.kind === "question") {
      const mine = (picked[x.rid] ||= qs.map(() => []));
      const simple = qs.length === 1 && !qs[0].multiple;
      const done = () => send("Answered", answerReq(x.rid, { decision: "once", answers: qs.map((q, i) => ({ selected: mine[i] })) }));
      const again = () => { if (now) { sigs.tail = ""; render(); } else redraw(); };
      body = [qs.map((q, i) => [qs.length > 1 ? el("b.du-ask-q", { dir: "auto" }, q.question) : null,
        el("div.du-choices", (q.options || []).map((o) => el(`button.du-choice${mine[i].includes(o.label) ? ".on" : ""}`, { type: "button", on: { click: () => {
          mine[i] = q.multiple ? (mine[i].includes(o.label) ? mine[i].filter((l) => l !== o.label) : [...mine[i], o.label]) : [o.label];
          if (simple) done(); else again();
        } } }, el("i"), el("span", { dir: "auto" }, el("b", o.label), o.description ? el("small", o.description) : null))))]),
        el("div.du-choices", el("button.du-choice.own", { type: "button", on: { click: () => toChat() } }, el("i", { html: icon("edit") }), el("span", el("b", "Answer in my own words")))),
        simple ? null : el("div.du-ask-pair", key("Send answers", "du-yes", done, mine.some((m) => !m.length)))];
    } else if (x.kind === "step") {
      body = [el("code.du-ask-cmd", { dir: "ltr" }, [x.action, x.detail].filter(Boolean).join(": ")),
        el("div.du-ask-pair", key("Don't allow", "du-no", () => send("Refused", answerReq(x.rid, { decision: "reject", message: "The user said no." }))),
          key("Allow", "du-yes", () => send("Allowed once", answerReq(x.rid, { decision: "once" })))),
        x.always === "" ? null : key("Always allow this", "du-ask-more", () => send("Always allowed", answerReq(x.rid, { decision: "always" })))];
    } else if (x.kind === "session") {
      const here = x.here && !remoteHome();
      const asks = x.asks || [];
      const a = asks.find((w) => w.design) || asks.find((w) => w.questions);
      const step = a ? null : asks.map((w) => [w, askedHere(w.id)]).find(([, r]) => r);
      head = `${x.title} · on ${x.here ? homeName() : x.where}`;
      if (a?.design) {
        titleOf = "Choose a design";
        body = designRows(x.job, a);
      } else if (a) {
        titleOf = a.questions.length === 1 && a.questions[0].question ? a.questions[0].question : "It has questions for you";
        body = choiceRows(a.questions, a.id, (answers) => send("Answered", jobAnswer(x.job, a.id, { decision: "once", answers })));
      } else if (step) {
        // the session runs on this very computer: your yes is given here, as on its own card
        const [w, r] = step, say = (decision, message) => () => api.post(`/api/sessions/${r.sessionID}/permissions/${w.id}`, { decision, message });
        titleOf = ASK_STEP[w.action] || "Take a step";
        body = [el("code.du-ask-cmd", { dir: "ltr" }, [w.action, (w.resources || []).join(", ")].filter(Boolean).join(": ")),
          el("div.du-ask-pair", key("Don't allow", "du-no", () => send("Refused", say("reject", "The user said no."))), key("Allow", "du-yes", () => send("Allowed once", say("once")))),
          r.always ? key("Always allow this", "du-ask-more", () => send("Always allowed", say("always"))) : null];
      } else {
        titleOf = "It needs your yes on that computer";
        body = [x.detail ? el("code.du-ask-cmd", { dir: "ltr" }, x.detail) : null,
          el("div.du-ask-pair", here ? key("Open the session", "du-no", () => lastCtx?.openThread?.(x.job)) : null, key("See the task", "du-yes", () => openTask(x.job)))];
      }
    } else if (x.kind === "check") {
      body = [el("p.du-ask-sub", { dir: "auto" }, x.detail || "Tap it on its screen and it carries on by itself."),
        el("div.du-ask-pair", key("Open its screen", "du-yes", () => dev.open(true)))];
    } else if (x.kind === "fact") {
      body = [el("blockquote.du-ask-cmd.words", { dir: "auto" }, x.text),
        el("div.du-ask-pair", key("Forget it", "du-no", () => send("Forgotten", factDo("remove", x.text))), key("Yes, keep it", "du-yes", () => send("Kept", factDo("confirm", x.text))))];
    }
    head ||= ASK_HEAD[x.kind] ? `${name()} ${ASK_HEAD[x.kind]}` : KIND[x.kind] || "Needs you";
    card.append(el("div.du-ask-h", avatar(L(), "", ".du-ask-face"), el("span", { dir: "auto" }, head), x.since ? el("time", age(x.since)) : ""),
      el("h3", { dir: "auto" }, titleOf || title || ""), ...body.flat(3).filter(Boolean));
    return card;
  };
  const workRow = (w) => {
    const self = w.kind === "self", here = w.here && !remoteHome();
    const held = self && (chat?.paused || w.waiting);
    const status = self ? (chat?.paused ? "Paused" : w.waiting ? "Waiting for your answer" : w.doing ? stepWords(w.doing) : statusText())
      : w.lost ? `No word from ${w.where || "its computer"}` : w.doing ? stepWords(w.doing) : "Working";
    const text = [w.steps > 0 ? `step ${w.steps}` : "", self ? "" : `on ${w.here ? homeName() : w.where}`].filter(Boolean).join(" · ");
    return taskRow({ k: held || w.lost ? "waiting" : "working", id: w.id, title: w.title, status, text, since: w.lost || w.since, onClick: () => (self ? setView("chat") : openTask(w.job)),
      acts: [self && shot?.open ? el("button", { type: "button", title: "Watch its screen, live", html: SVGS.screen, on: { click: () => (innerWidth > 1180 ? toggleDesk(true) : dev.open()) } }) : null,
        self ? el("button", { type: "button", title: chat?.paused ? "Let it go on" : "Pause after this step", html: icon(chat?.paused ? "play" : "pause"), on: { click: () => act(() => api.post("/api/agent/chat/pause", { on: !chat?.paused })) } }) : null,
        self ? el("button", { type: "button", title: "Stop", html: icon("stop"), on: { click: () => act(() => api.post("/api/agent/chat/stop", {})) } }) : null,
        !self && here ? el("button", { type: "button", title: "Open the session", html: SVGS.out, on: { click: () => lastCtx?.openThread?.(w.job) } }) : null] });
  };
  const nextRow = (r) => taskRow({ k: "next", title: r.title, status: "Scheduled", text: r.when, time: whenText(r.at), onClick: () => setView("routines") });
  const DONE_WORD = { job: "Session", routine: "Routine", trigger: "Trigger" };
  const doneRow = (d) => {
    const ok = d.state === "done";
    return taskRow({ k: ok ? "done" : "failed", id: d.id, title: d.title, status: ok ? (d.kind === "job" ? "Ready to read" : "Done") : WORD[d.state] || "Ended", text: d.text || "", time: d.at ? age(d.at) : "",
      onClick: () => (d.kind === "job" ? openTask(d.job) : setView("chat")) });
  };
  // things worth handing him, as lines to tap: they land in the box, ready to send or change
  const ideas = () => [
    !(chat?.routines || []).length ? ["A brief every morning", "At 9: what is on today, the mail that matters and the weather", "Every morning at 9, send me a short brief: what is on today, the mail that matters and the weather."] : null,
    ["Watch a page for me", "A price, a result, a date: it tells you the moment it changes", "Watch this page and tell me when it changes: "],
    ["Tidy a folder", "Sorts it by kind and says what it moved", "Tidy my Downloads folder: sort it by kind and tell me what you moved."],
    ["Check that my site is up", "Every hour, and a word only when something is wrong", "Every hour, check that my site loads and tell me only if something is wrong: "],
    ["Look something up properly", "Reads several sources and comes back with one answer", "Look this up properly and come back with one clear answer: "],
  ].filter(Boolean).slice(0, 4);
  const ideaRows = () => el("section.du-ideas.sg",
    el("header", avatar(L(), "awake", ".du-ideas-face"), el("h3", { dir: "auto" }, `Things to hand ${name()}`)),
    ideas().map(([t, d, say]) => el("button.du-idea", { type: "button", on: { click: () => draft(arabicFor(say) || say) } },
      el("i", { html: SVGS.bulb }), el("span", el("b", t), el("small", d)))));
  // ---- Tasks: one list, whatever the work is. "Today" is what is alive now; "All" is everything he ever had in hand ----
  const taskPage = () => {
    const j = jobs().find((x) => x.id === taskOpen);
    if (!j) return [el("p.du-none.sg", "This task is no longer in its list.")];
    const going = !ENDS.includes(j.state) && !j.ended, here = jobHere(j), moved = j.movedTo;
    const k = going ? (j.state === "waiting" ? "waiting" : "working") : j.state === "done" ? "done" : "failed";
    const mv = j.via === "line" ? null : el("button.ac-ghost", { type: "button", disabled: !!moved, on: { click: (e) => moveJob(j, e.currentTarget) } }, el("i", { html: icon("send") }),
      el("span", moved ? `On ${moved === "here" ? homeName() : moved} now` : here || j.via === "self" ? "Continue on…" : "Bring it here"));
    return [
      el("header.du-task-h.sg",
        el("span.du-state", { dataset: { k: going && j.lost ? "waiting" : k } }, ring(going && j.lost ? "waiting" : k),
          going ? (j.state === "waiting" ? "It stopped to ask you something" : j.lost ? `No word from ${jobWhere(j)}` : j.doing ? stepWords(j.doing) : "Working") : WORD[j.state] || "Ended",
          going && (j.lost || j.sent) ? el("time", { "data-since": j.lost || j.sent }, since(j.lost || j.sent)) : null),
        going && j.lost ? el("p.ac-fine", `${jobWhere(j)} has not answered since ${clock(j.lost)} (asleep, off, or offline). It carries on by itself when it is back; nothing is lost.`) : null,
        el("h1", { dir: "auto" }, j.title || "A session"),
        el("p", [`AFH session on ${jobWhere(j)}`, j.sent ? `started ${ago(j.sent)}` : "", j.steps ? `${j.steps} steps` : ""].filter(Boolean).join(" · "))),
      j.error ? el("div.ac-err.st", ico("alert"), el("span", j.error)) : null,
      j.answer ? el("section.du-sec.sg", el("h2", "Its report"), el("div.ac-md.du-report", { html: markdownDone(j.answer) }), j.answerCut ? el("p.ac-fine", "The report is longer: open the session to read all of it.") : null) : null,
      j.task ? el("section.du-sec.sg", el("h2", "The brief"), el("div.du-brief", { dir: "auto" }, j.task)) : null,
      el("div.du-acts.sg",
        here ? el("button.ac-go", { type: "button", on: { click: () => lastCtx?.openThread?.(j.id) } }, el("i", { html: icon("external") }), "Open the session") : null,
        mv,
        el("button.ac-ghost", { type: "button", on: { click: () => toChat(`About “${j.title || "that session"}”: `) } }, `Ask ${name()} about it`)),
    ];
  };
  const tasksTab = () => {
    if (taskOpen) return taskPage();
    const b = board(), q = queue(), all = taskSeg === "all";
    const old = chat && !chat.error && !chat.board; // it lives on an AFH from before this page
    const find = (taskQ || "").trim().toLowerCase();
    const hit = (t) => !find || String(t || "").toLowerCase().includes(find);
    const rows = [
      ...q.filter((x) => hit(x.title)).map((x) => askCard(x)),
      ...b.working.filter((w) => hit(w.title)).map(workRow),
      ...b.next.filter((r) => hit(r.title) && (all || sameDay(r.at, Date.now()))).map(nextRow),
      ...b.done.filter((d) => hit(d.title) && (all || (d.at && sameDay(d.at, Date.now())))).map(doneRow),
    ];
    const sent = over?.sent || [], inc = over?.incoming || [];
    const between = all && !find ? sections([deskGroup(),
      sent.length ? [el("div.ac-group", "Sent from your threads to your other computers"), sent.map(sentRow)] : null,
      inc.length ? [el("div.ac-group", "Done on this computer for the others"), inc.map(incomingRow)] : null]) : [];
    between.forEach((s) => s.classList?.add("st"));
    const seg = (k, label) => el(`button${taskSeg === k ? ".on" : ""}`, { type: "button", on: { click: () => { taskSeg = k; swapAt = Date.now(); redraw(); } } }, el("span", label));
    return [
      el("div.du-segs.sg", seg("today", "Today"), seg("all", "All"),
        taskQ === null ? el("button.du-find-btn", { type: "button", title: "Search its tasks", html: SVGS.search, on: { click: () => { taskQ = ""; redraw(); pageBox.querySelector(".du-find")?.focus(); } } })
          : el("label.du-findbox", { html: SVGS.search }, el("input.du-find", { type: "search", placeholder: "Search its tasks", value: taskQ, dataset: { k: "taskq" }, on: { input: (e) => { taskQ = e.target.value; redraw(); },
            keydown: (e) => { if (e.key === "Escape") { e.stopPropagation(); taskQ = null; redraw(); } }, blur: (e) => { if (!e.target.value) { taskQ = null; redraw(); } } } }))),
      undoRow(),
      old ? el("p.du-none.sg", `${homeName()} runs an older AFH, so ${name()}'s tasks can't be read from here yet. Update AFH there; the chat works as always.`)
        : rows.length ? el("div.du-tasks.sg", rows)
          : el("p.du-none.sg", find ? "Nothing by that name." : all ? `Nothing yet. Whatever you hand ${name()} is listed here.` : `Nothing in hand today. ${name()} is free.`),
      ...between,
      old || find ? null : ideaRows(),
    ];
  };
  // ---- Made: what he finished that you can open, in one place (not lost up the chat) ----
  const MAKES = [["Web page", "globe", "Make me a web page: "], ["Report", "book", "Write me a report on "], ["Sheet", "list", "Make me a sheet of "], ["Plan", "checklist", "Write me a plan for "], ["Script", "terminal", "Write me a script that "]];
  const STARTERS = [
    ["A page for my business", "One page with what you do, your hours and how to reach you", "Make me a one-page site for my business. Ask me what it does, then build it."],
    ["This week, in one report", "What got done on this computer, by project", "Write me a report of what was done on this computer this week, by project."],
    ["A trip, planned", "Days, places, prices and what to book first", "Plan me a trip. Ask me where and when, then write the plan as a file."],
    ["Compare before I buy", "A sheet of the options, side by side, with a pick", "Compare these for me in a sheet, side by side, and say which you would pick: "],
  ];
  const KINDS = { all: "All types", file: "Files", report: "Reports" };
  const SORTS = { recent: "Recent", name: "By name" };
  const madeTab = () => {
    let rows = (board().made || []).filter((m) => madeKind === "all" || (madeKind === "report") === (m.kind === "report"));
    rows = madeSort === "name" ? [...rows].sort((a, b) => String(a.name).localeCompare(String(b.name))) : rows;
    const say = (t) => draft(arabicFor(t) || t);
    const fileMenu = (m, node) => popover(node, [
      m.sent ? { title: "Save", icon: "download", onSelect: () => saveFile(m) } : null,
      !remoteHome() ? { title: "Show it in its folder", icon: "folder", onSelect: () => api.post("/api/reveal", { path: m.path }).catch((e) => toast(e.message, "err")) } : null,
      { title: "Copy its path", icon: "copy", onSelect: () => copy(m.path) },
      { title: `Ask ${name()} about it`, icon: "send", onSelect: () => toChat(`About the file ${m.name}: `) },
    ].filter(Boolean), { align: "right", width: 240 });
    const item = (m) => {
      const report = m.kind === "report";
      const open = (e) => (report ? openTask(m.job) : fileMenu(m, e.currentTarget));
      return el(`div.du-made${report ? ".report" : ""}`, { title: report ? "" : m.path },
        el("button.du-made-main", { type: "button", on: { click: open } },
          el("i.du-thumb", report ? { html: SVGS.made } : null, report ? null : fileIcon(m.name)),
          el("span", el("b", { dir: report ? "auto" : "ltr" }, m.name),
            el("small", [report ? `Report · ${m.where}` : [(m.ext || "file").toUpperCase(), sizeText(m.size || 0)].join(" · "), m.at ? ago(m.at) : ""].filter(Boolean).join(" · ")))),
        report ? null : el("button.du-more", { type: "button", title: "More", html: SVGS.dots, on: { click: (e) => fileMenu(m, e.currentTarget) } }));
    };
    const pill = (label, opts, cur, set) => el("button.du-pill", { type: "button", on: { click: (e) => popover(e.currentTarget, Object.entries(opts).map(([k, t]) => ({ title: t, icon: k === cur ? "check" : "", onSelect: () => { set(k); redraw(); } })), { align: "left", width: 180 }) } },
      label, el("i", { html: icon("chev-down") }));
    return [
      el("section.du-hero.sg", avatar(L(), "awake", ".du-hero-face"),
        el("h2", { dir: "auto" }, "What should I make?"),
        el("p", { dir: "auto" }, `A page, a report, a sheet, a plan. I write it on ${homeName()} and it lands here.`),
        el("div.du-kinds", MAKES.map(([t, ic, s]) => el("button", { type: "button", on: { click: () => say(s) } }, el("i", { html: icon(ic) }), t)))),
      el("h3.du-h.sg", "Good places to start"),
      el("div.du-starters.sg", STARTERS.map(([t, d, s]) => el("button.du-starter", { type: "button", on: { click: () => say(s) } }, el("i", { html: SVGS.bulb }), el("u", { html: icon("plus") }), el("b", t), el("small", d)))),
      el("div.du-filters.sg", pill(SORTS[madeSort], SORTS, madeSort, (k) => { madeSort = k; }), pill(KINDS[madeKind], KINDS, madeKind, (k) => { madeKind = k; }),
        el("button.du-grid-btn", { type: "button", title: madeGrid ? "Show as a list" : "Show as a grid", html: madeGrid ? SVGS.tasks : SVGS.cards, on: { click: () => { madeGrid = !madeGrid; local("afh-agent-made", madeGrid ? "grid" : "list"); redraw(); } } })),
      rows.length ? el(`div.du-mades${madeGrid ? ".grid" : ""}.sg`, rows.map(item)) : el("p.du-none.sg", (board().made || []).length ? "Nothing of that kind yet." : `Nothing yet. Ask ${name()} to write something and it lands here.`),
    ];
  };
  // ---- the drawer: who he is, where he lives, and every page of his as a line ----
  const hisLine = (k) => {
    const c = counts(), m = modelInfo();
    if (k === "brain") return m.id ? `${m.name || m.id}${m.variant ? ` · ${effortLabel(m.variant)}` : ""}` : "It needs a model to think";
    if (k === "apps") { const on = (apps?.connectors || []).filter(liveApp); return on.length ? on.slice(0, 3).map((a) => a.name).join(", ") + (on.length > 3 ? ` and ${on.length - 3} more` : "") : "Gmail, Drive, GitHub and more"; }
    if (k === "can") return "What it may do on its own";
    if (k === "memory") return `${c.memory} thing${c.memory === 1 ? "" : "s"} it remembers`;
    if (k === "people") return people?.contacts?.length ? `${people.contacts.length} ${people.contacts.length === 1 ? "person" : "people"}` : "People, and their agents";
    if (k === "vault") return vaultItems?.length ? `${vaultItems.length} locked away` : "Accounts it uses without seeing them";
    if (k === "routines") return c.routines ? `${c.routines} switched on` : "What it does on its own, on time";
    if (k === "triggers") return c.triggers ? `${c.triggers} it watches for` : "What wakes it up";
    if (k === "look") return L().character || "Its face, colours and voice";
    return "Its name, how it talks and where it lives";
  };
  const toggleDrawer = (on = !drawerOpen) => {
    if (on === drawerOpen) return;
    drawerOpen = on;
    root.dataset.drawer = on ? "1" : "";
    drawer.setAttribute("aria-hidden", on ? "false" : "true");
    if (on) { if (!apps) loadApps(); if (!people) loadPeople(); if (!vaultItems) loadVault(); }
    sigs.drawer = "";
    render();
  };
  const goBack = () => {
    if (view === "tasks" && taskOpen) { taskOpen = null; swapAt = Date.now(); redraw(); return; }
    setView(TABS.some(([k]) => k === cameFrom) ? cameFrom : "chat");
  };
  const drawerSig = () => JSON.stringify([drawerOpen, view, name(), statusText(), preview || baseState(), !!awayOn(), shapeKey(L()), livesText(), drawerOpen ? HIS.map(hisLine) : 0]);
  const drawDrawer = () => {
    if (!drawerOpen && drawer.childElementCount) return; // what it showed stays while it slides away
    const shown = preview || baseState();
    drawer.replaceChildren(
      el("header.du-dr-h", avatar(L(), shown, ".du-dr-face"),
        el("div", el("b", { dir: "auto" }, name()), el("small", { dir: "auto", dataset: { k: awayOn() ? "working" : shown } }, el("i"), statusText())),
        el("button.du-round.sm", { type: "button", title: "Close", html: SVGS.x, on: { click: () => toggleDrawer(false) } })),
      el("button.du-dr-home", { type: "button", title: "Where it lives", on: { click: () => { toggleDrawer(false); setView("settings"); } } },
        el("i", { html: SVGS.screen }), el("span", el("b", { dir: "auto" }, remoteHome()?.name || homeName()), el("small", remoteHome() ? "Its home · always on" : `Its home · ${awake ? "stays awake" : "while AFH is open"}`))),
      el("nav.du-dr-list", HIS.map((k) => {
        const [, label, ic] = VIEWS.find(([v]) => v === k);
        return el(`button${view === k ? ".on" : ""}`, { type: "button", dataset: { v: k }, on: { click: () => { toggleDrawer(false); setView(k); } } }, el("i", vico(ic)), el("span", el("b", label), el("small", { dir: "auto" }, hisLine(k))));
      })),
      el("footer.du-dr-f", el("button", { type: "button", on: { click: () => close() } }, vico("back"), "Back to AFH"), sign(".sm")));
  };
  // ---- the dock under the box (the chat, his tasks, what he made) and what the top says ----
  const navSig = () => JSON.stringify([view, taskOpen, name(), queue().length, board().working.length, deskOpen, !!shot?.open, chat?.state]);
  const drawNav = () => {
    const q = queue().length, w = board().working.length, his = HIS.includes(view);
    nav.replaceChildren(...TABS.map(([k, label, ic]) => el(`button${view === k ? ".on" : ""}`, { type: "button", title: label, dataset: { v: k }, on: { click: () => { if (k === "tasks") taskOpen = null; if (view === k) redraw(); else setView(k); } } },
      vico(ic), el("span", label), k === "tasks" && q ? el("em.hot", String(q)) : k === "tasks" && w ? el("em") : null)));
    const working = chat?.state === "working";
    deskBtn.title = deskOpen ? "Hide its computer" : `${name()}'s computer: what it is doing, its browser, its activity`;
    deskBtn.classList.toggle("on", deskOpen);
    deskBtn.classList.toggle("live", !!shot?.open && working);
    titleEl.textContent = view === "chat" ? "" : view === "tasks" ? (taskOpen ? "Task" : "Tasks") : VIEWS.find(([v]) => v === view)?.[1] || "";
    root.dataset.sub = his || (view === "tasks" && taskOpen) ? "1" : "";
    backBtn.title = root.dataset.sub ? "Back" : "Back to AFH (Esc)";
  };
  /** Become anyone: the agent draws itself as the character you describe (the identity tool), in the chat. */
  const become = (desc) => {
    const text = (desc || "").trim();
    if (!text) return;
    drafts.become = "";
    const ar = RTL_FIRST.test(text);
    const msg = ar ? `اتحوّل لـ ${text}: اعمل لنفسك وش جديد بأداة identity، وحدّد الشخصية دي بتتحرك إزاي في كل لحظة (وهي واقفة، بتسمع، بتفكر، بتشتغل، بتتكلم، مستنية، نايمة، فرحانة، غلطت، وبتسلّم)، واختار ألوان تناسبها، وقولّي إنت مين دلوقتي.`
      : `Become ${text}: make yourself a new face with the identity tool, decide how this character moves in every moment (idle, listening, thinking, working, talking, waiting, asleep, happy, when something fails, and saying hello), pick colours that suit it, and tell me who you are now.`;
    setView("chat");
    R.flash(); R.spin(1);
    send(msg);
  };
  // the Look: the stage itself is the preview. Every choice changes him as you make it
  const lookTab = () => {
    const l = L();
    const old = !chat?.profile?.look;
    // one colour: its swatch opens the picker, and its code can be typed or pasted (any colour, not only the ones offered).
    // `follows`: what it follows while it has no colour of its own (accent, your messages, its messages)
    const colour = (key, label, value, follows = "") => {
      const inp = el("input", { type: "color", value: value || l.body });
      const code = el("input.ac-hex", { type: "text", value: value || "", placeholder: follows ? "auto" : "#000000", maxLength: 7, spellcheck: false, autocapitalize: "off",
        "aria-label": `${label}: colour code`, title: "Type or paste a colour code, like #D97757" });
      inp.addEventListener("input", () => { code.value = inp.value; code.classList.remove("bad"); setLook({ [key]: inp.value }, { quiet: true }); });
      inp.addEventListener("change", () => { colourRev++; setLook({ [key]: inp.value }); });
      const typed = (done) => {
        const v = hexOf(code.value);
        code.classList.toggle("bad", !!code.value.trim() && !v);
        if (v) { inp.value = v; setLook({ [key]: v }, { quiet: !done }); if (done) { code.value = v; colourRev++; } }
        else if (done && !code.value.trim() && follows) { colourRev++; setLook({ [key]: "" }); }
        else if (done) { code.value = value || ""; code.classList.remove("bad"); }
      };
      code.addEventListener("input", () => typed(false));
      code.addEventListener("change", () => typed(true));
      code.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); code.blur(); } });
      return el(`div.ac-colour${follows && !value ? ".auto" : ""}`, el("label", inp, el("span", label)), code,
        follows && value ? el("button.ac-colour-x", { type: "button", title: `Back to ${follows}`, "aria-label": `${label}: back to ${follows}`,
          on: { click: () => { colourRev++; setLook({ [key]: "" }); } } }, ico("x")) : null);
    };
    const desc = el("input.ac-field.ag-become-in", { placeholder: "a sleepy orange cat called Mishmish", dir: "auto", dataset: { k: "become" }, maxlength: 200 });
    desc.value = drafts.become;
    desc.addEventListener("input", () => { drafts.become = desc.value; });
    desc.addEventListener("keydown", (e) => { if (e.key === "Enter") become(desc.value); });
    const pic = (L_) => { const src = portraitOf(L_, -0.3); return src ? el("img", { src, alt: "", draggable: false }) : avatar(L_); };
    const play = [["Wave", () => R.joy(1100)], ["Think", "thinking"], ["Work", "working"], ["Wait", "waiting"], ["Sleep", "asleep"], ["Wake", ""], ["Spin", () => R.spin(2)]];
    const pickChar = (c) => {
      colourRev++;
      setLook(asLook(c), { now: true });
      R.spin(1); R.joy(900); wave();
      setTimeout(() => say(c.hi, 3000), 450);
    };
    return [
      old ? el("p.ac-fine.warn.st", `${homeName()} runs an older AFH: the look shows here but is kept only after you update it there.`) : null,
      notOriginal().length ? el("div.ag-orig.st", el("span", el("b", "Not as he came"), originalChips()),
        el("button.ac-ghost", { type: "button", on: { click: openOriginal } }, ico("undo"), "Back to the original…")) : null,
      el("div.rq-lbl.st", "Characters"),
      el("p.ac-fine.st", "Each one is a body, what it wears and a personality of its own: how it moves when nothing is going on and how it reacts. Your name for it stays."),
      el("div.rq-casts.st", CHARACTERS.map((c, i) => {
        const n = el(`button.rq-cast${l.preset === c.id && !l.avatar ? ".on" : ""}`, { type: "button", title: c.sub, on: { click: () => pickChar(c) } },
          pic({ ...l, ...asLook(c) }), el("b", c.name), el("small", c.sub));
        n.style.setProperty("--k", c.body); n.style.setProperty("--i", i);
        return n;
      })),
      el("div.ag-become.st",
        el("div.ag-become-head", vico("wand"), el("div", el("b", "Become anyone"), el("p", `Describe a character and ${name()} draws itself as it: a new face, its colours, and a name if you give one. An original drawing, never a copy of a famous character.`))),
        el("div.rq-line", desc, el("button.ac-go", { type: "button", on: { click: () => become(desc.value) } }, "Transform")),
        el("div.ag-ideas", IDEAS.map((t) => el("button", { type: "button", on: { click: () => become(t) } }, t))),
        l.avatar ? el("button.ac-link", { type: "button", on: { click: () => { colourRev++; setLook({ avatar: "", character: "" }, { now: true }); } } }, ico("undo"), "Back to the built-in body") : null),
      // a face of its own, alive: how its character moves in every moment. It picked these itself; any can be changed here
      l.avatar ? [el("div.rq-lbl.st", "How it moves"),
        el("p.ac-fine.st", `Its character moves its own way in every moment. ${name()} chose these when it became it. Change any here, or just tell it: “fly a loop when you are happy”.`),
        el("div.rq-moves.st", MOVE_ROWS.map(([k, label, when]) => el("label.rq-move", { title: when }, el("span", label),
          el("select.ac-field", { on: { change: (e) => {
            setLook({ moves: { ...(L().moves || {}), [k]: e.target.value } }, { now: true });
            const st = { think: "thinking", work: "working", wait: "waiting", sleep: "asleep" }[k];
            if (k === "joy") R.joy(900); else if (k === "oops") R.oops(); else if (k === "hello") R.hello();
            else { preview = st || ""; sigs.page = ""; render(); if (st) setTimeout(() => { if (preview === st) { preview = ""; sigs.page = ""; render(); } }, 4200); }
          } } }, el("option", { value: "", selected: !(l.moves || {})[k], disabled: true }, "Not set"),
          (k === "trail" ? MOVE_TRAILS : ["joy", "oops", "hello"].includes(k) ? Object.keys(MOVE_ONCE) : Object.keys(MOVE_LOOPS)).map((m) => el("option", { value: m, selected: (l.moves || {})[k] === m }, m[0].toUpperCase() + m.slice(1))))))),
      ] : null,
      el("div.rq-lbl.st", "Colour"),
      el("div.rq-faces.st", PRESETS.map(([t, a, b]) => el(`button.rq-face${l.body === a && l.body2 === b ? ".on" : ""}`, { type: "button", style: { "--k": a },
        on: { click: () => { colourRev++; setLook({ body: a, body2: b, accent: "" }); R.spin(1); say(quip("look")); } } }, pic({ ...l, body: a, body2: b, avatar: "" }), t))),
      el("div.ac-colours.st", colour("body", "Body", l.body), colour("body2", "Shade", l.body2), l.wear !== "none" || l.kind === "mushroom" ? colour("wear2", l.kind === "mushroom" && l.wear === "none" ? "Cap" : "What it wears", l.wear2) : null,
        colour("accent", "Accent", l.accent, "the body's colour")),
      el("div.rq-lbl.st", "Messages"),
      el("div.ac-colours.st", colour("mine", "Your messages", l.mine, "the body's colour"), colour("reply", `${name()}'s messages`, l.reply, "the plain card")),
      el("p.ac-fine.st", `Any colour by its code. You can also just tell ${name()}: “make my messages #D97757”.`),
      el("div.rq-lbl.st", `Play with ${name()}`),
      el("div.rq-moods.st", play.map(([t, m]) => el(`button.rq-pillb${typeof m === "string" && m && preview === m ? ".on" : ""}`, { type: "button",
        on: { click: () => { if (typeof m === "function") m(); else { preview = m; sigs.page = ""; render(); if (!m) R.hop(0.8); } } } }, t))),
      CHOICES.map(([group, rows]) => [el("div.rq-lbl.st", group === "Face" ? (l.avatar ? "Body (its own face is drawn instead)" : "Body") : "The page"),
        el("div.rq-choices.st", rows.map(([key, label, opts]) => el("div.ac-choice", el("span", label),
          el("div.ac-seg", opts.map(([v, t]) => el(`button${l[key] === v ? ".on" : ""}`, { type: "button", on: { click: () => { setLook({ [key]: v, preset: "" }); if (key === "persona") R.idle(PERSONAS[v].idle[0]); } } }, t))))))]),
      el("div.ac-look-foot.st",
        chat?.original ? el("button.ac-ghost", { type: "button", disabled: !notOriginal().length, on: { click: openOriginal } }, ico("undo"), "Back to the original…")
          // where he lives runs an older AFH: the look alone, from here
          : el("button.ac-ghost", { type: "button", on: { click: async () => {
            if (await confirmDialog({ title: "Back to the first look?", body: "The colours, body and page go back to how they came.", confirm: "Reset" })) { colourRev++; setLook({ ...LOOK, met: true }); }
          } } }, ico("undo"), "Reset the look")),
    ];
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
      // a Rafiq on a server of the user's, down its own SSH line: no account needed (engine/line.py)
      (over?.lines || []).map((r) => el("div.ac-lrow", homeRow(r.id, r.name || r.host, r.online ? "on" : "closed",
        r.online ? `${r.host} · always on · its own line` : (r.error || `${r.host} · not answering`)),
        el("button.ac-x", { type: "button", title: "Forget this server here (Rafiq stays on it)", html: icon("x"), on: { click: () => act(async () => {
          await api.post("/api/agent/install/forget-line", { id: r.id }); over = await api.get("/api/agent", { fresh: 1 }); }) } }))),
      el("div.rq-line.wrap",
        el("button.ac-link", { type: "button", on: { click: () => openInstall(() => { sigs.page = ""; load(true); }) } }, ico("download"), "Put it on a server"),
        el("button.ac-link", { type: "button", on: { click: () => openInstall(() => { sigs.page = ""; load(true); }, { connect: true }) } }, ico("link"), "Connect to one already on a server")),
      el("p.ac-fine", "No account needed: AFH reaches a server over SSH with this computer's own key."),
      el("div.rq-line.wrap",
        el("button.ac-link", { type: "button", on: { click: () => openClaudeSetup({ agent: true, name: homeName(), onReady: () => { modelsChanged?.(); } }) } }, ico("key"), "Claude subscription where it lives")),
      // one account, one Rafiq: nothing to switch here. The account page says what is in sync (and is the one place to turn it off)
      el("button.ag-setrow", { type: "button", on: { click: () => { close(); openAccount(); } } }, el("span.ac-ci", ico(over?.signedIn ? "refresh" : "user")),
        el("span", el("b", over?.signedIn ? (over?.sync ? `One ${name()} on all your devices` : "Sync is off for your account") : "Sign in to have it on all your devices"),
          el("small", over?.signedIn
            ? (over?.sync ? "Your phone and your computers talk to the same one, in the same conversation. Nothing to press."
              : "Each device keeps its own. Turn Sync on in your AFH account.")
            : `Optional: ${name()} works without an account`)), ico("chev")),
      over?.moved && over.home !== "self" && over?.own ? el("p.ac-fine", `This computer shows your account's ${name()} (the one on ${over.moved.to || "your other computer"}), with everything you said to it from your phone. The conversation that was only on this computer is kept: pick “This computer” above to go back to it.`) : null,
      el("div.ac-group", "Rules"),
      el("p.ac-fine", `What ${name()} may do on its own. “Ask” puts a card in the chat and waits for your yes; “Never” stops it.`),
      el("div.ac-rules", RULES.map(([k, label, what]) => el("div.ac-rule", el("span", el("b", label), el("small", what)),
        el("div.ac-seg", { role: "radiogroup", "aria-label": label }, [["allow", "Allow"], ["ask", "Ask"], ["block", "Never"]].map(([v, t]) =>
          el(`button.${v}${cs().rules?.[k] === v ? ".on" : ""}`, { type: "button", role: "radio", "aria-checked": String(cs().rules?.[k] === v),
            on: { click: () => { if (cs().rules?.[k] !== v) setCs({ rules: { [k]: v } }); } } }, t)))))),
      el("div.ac-group", "When it writes first"),
      el("label.ac-switch", el("span", el("b", "Quiet hours"), el("small", "What it would tell you on its own waits until they end")),
        el("input", { type: "checkbox", checked: !!cs().quiet?.on, on: { change: (e) => setCs({ quiet: { on: e.target.checked } }) } }), el("i.ac-tog")),
      cs().quiet?.on ? el("div.rq-line", el("span.ac-fine", "From"), timeIn(cs().quiet.from, (v) => setCs({ quiet: { from: v } })),
        el("span.ac-fine", "to"), timeIn(cs().quiet.to, (v) => setCs({ quiet: { to: v } }))) : null,
      el("div.ac-rule", el("span", el("b", "At most"), el("small", "Check-ins and nudges a day. Your routines and triggers always run.")),
        el("div.ac-seg", [[0, "Never"], [1, "1"], [2, "2"], [4, "4"], [8, "8"], [99, "Any"]].map(([v, t]) =>
          el(`button${cs().cap === v ? ".on" : ""}`, { type: "button", on: { click: () => setCs({ cap: v }) } }, t)))),
      el("label.ac-switch", el("span", el("b", "Morning brief"), el("small", "Your day, what waits, what came in overnight, one thing it can take off your hands")),
        el("input", { type: "checkbox", checked: !!cs().brief, on: { change: (e) => setCs({ brief: e.target.checked ? "08:00" : "" }) } }), el("i.ac-tog")),
      cs().brief ? el("div.rq-line", el("span.ac-fine", "At"), timeIn(cs().brief, (v) => setCs({ brief: v }))) : null,
      ...initiativeBox(),
      el("div.ac-group", "Its memory of the chat"),
      el("p.ac-fine", `${name()} keeps one conversation forever. When it grows past this size, the oldest part is folded into its own notes (promises, what waits, who is who) and what it learned about you goes to Memory. Nothing is deleted: you still see every message, and the notes open from the line in the chat.`),
      el("div.ac-rule", el("span", el("b", "Keeps word for word"), el("small", { short: "About 32k tokens: quickest and cheapest", balanced: "About 64k tokens", long: "About 128k tokens: remembers more, costs more" }[cs().memory || "balanced"])),
        el("div.ac-seg", [["short", "Short"], ["balanced", "Balanced"], ["long", "Long"]].map(([v, t]) =>
          el(`button${(cs().memory || "balanced") === v ? ".on" : ""}`, { type: "button", on: { click: () => setCs({ memory: v }) } }, t)))),
      el("button.ac-link", { type: "button", on: { click: () => act(async () => { toast("Folding older messages…", "", 2500); const r = await api.post("/api/agent/chat/compact", {}); toast("Folded into its notes", "ok", 3000); return r; }) } }, vico("brain"), "Fold older messages now"),
      el("label.ac-switch", el("span", el("b", "Learns about you"), el("small", "From your own words only. What it learns by itself stays “not sure” until you say it's right.")),
        el("input", { type: "checkbox", checked: cs().learn !== false, on: { change: (e) => setCs({ learn: e.target.checked }) } }), el("i.ac-tog")),
      el("label.ac-switch", el("span", el("b", "Quick replies"), el("small", "Buttons under its message when you'd likely answer with a few words")),
        el("input", { type: "checkbox", checked: cs().chips !== false, on: { change: (e) => setCs({ chips: e.target.checked }) } }), el("i.ac-tog")),
      el("div.ac-group", "Health of its computer"),
      healthCard(),
      el("label.ac-switch", el("span", el("b", "Tell me when something is wrong"), el("small", "A full disk, memory running out, a busy processor, a model that keeps failing: once, in the chat and on Telegram")),
        el("input", { type: "checkbox", checked: cs().health !== false, on: { change: (e) => setCs({ health: e.target.checked }) } }), el("i.ac-tog")),
      cs().browser ? el("div.ac-group", "Its browser") : null,
      cs().browser ? browserBox() : null,
      el("div.ac-group", "Reach you anywhere"),
      pushBox(),
      telegramBox(),
      el("div.ac-group", "Standing instructions"),
      el("p.ac-fine", "What it keeps in mind in everything it does. It reads them at the start of every turn."),
      ins,
      el("div.rq-line.end", el("button.ac-go", { type: "button", on: { click: async () => { if (await act(() => api.post("/api/agent/chat/profile", { instructions: ins.value }))) { drafts.instr = null; toast("Saved", "ok", 1600); } } } }, "Save instructions")),
      el("div.ac-group", "Recent activity"),
      recent.length ? recent.map((b) => el("div.ac-act", el("small", b.at ? ago(b.at) : ""), el("span", [...new Set(b.steps)].map((s) => STEP[s] || s).join(", ")), el("i", String(b.steps.length))))
        : el("p.ac-fine", "What it does on its computer shows up here: commands, files, pages."),
      el("div.ac-group", "Welcome"),
      el("button.ac-link", { type: "button", on: { click: () => { meetStep = 0; meetName = null; setView("chat"); render(); } } }, vico("face"), "Show the welcome again"),
      el("div.ac-group", "Start over"),
      resetBox(),
    ];
  };
  // its browser: a plain Chrome it uses like a person (sites see an ordinary browser), or DevTools (faster, seen as automated)
  const browserBox = () => {
    const b = cs().browser || {};
    if (!b.normal) return el("p.ac-fine", `Its browser here is driven over DevTools. The normal browser, which sites see as an ordinary Chrome, runs when ${name()} lives on a server.`);
    const normal = b.mode !== "devtools";
    return el("div.ac-rule", el("span", el("b", "How it browses"), el("small", normal
      ? "Normal: a plain Chrome it uses with the mouse and keyboard, like a person. Sites see an ordinary browser. Slower: it works from what it sees."
      : "DevTools: faster, and it can read a page's code, network and storage. Sites can tell the browser is automated, and some refuse it (Google's sign-in, Cloudflare's checks).")),
      el("div.ac-seg", [["normal", "Normal"], ["devtools", "DevTools"]].map(([v, t]) =>
        el(`button${(normal ? "normal" : "devtools") === v ? ".on" : ""}`, { type: "button", on: { click: () => setCs({ browser: v }) } }, t))));
  };
  const cs = () => chat?.companion || {};
  const setCs = (patch) => act(() => api.post("/api/agent/chat/companion", patch));
  const timeIn = (value, done) => el("input.ac-field.ac-time", { type: "time", value: value || "08:00", on: { change: (e) => { if (e.target.value) done(e.target.value); } } });
  const loadHealth = async () => {
    healthAt = Date.now();
    try { health = (await api.post("/api/agent/chat/health", {})).health || null; } catch (e) { health = { error: e.message }; }
    if (view === "settings") { sigs.page = ""; render(); }
  };
  /** On its own (engine/initiative.py): how much, the night review, what it watches, calls, and how its own messages went. */
  const initiativeBox = () => {
    const iv = chat?.initiative || {};
    const LEVELS = [["calm", "Calm", "Only what you ask, its routines and the check-in"], ["normal", "Normal", "Now and then: a find of its own every 8 hours, a follow-up when something is left open"],
      ["high", "High", "Often: a find of its own every 4 hours, follow-ups, news from your computers"], ["max", "Max", "As much as is useful: every 2 hours, no daily limit"]];
    const cur = LEVELS.find((x) => x[0] === (iv.drive || cs().drive || "high")) || LEVELS[2];
    const took = iv.took || {};
    const items = [...(iv.sites || []).map((s) => ["site", s]), ...(iv.repos || []).map((r) => ["repo", r])];
    const bad = new Set((iv.issues || []).map((i) => i.key.replace(/^site:/, "")));
    return [
      el("div.ac-group", "On its own"),
      el("div.ac-rule", el("span", el("b", "How much"), el("small", cur[2])),
        el("div.ac-seg", LEVELS.map(([v, t]) => el(`button${cur[0] === v ? ".on" : ""}`, { type: "button", on: { click: () => { if (cur[0] !== v) setCs({ drive: v }); } } }, t)))),
      el("p.ac-fine", `What is safe and can be undone (looking things up, a draft, a picture, code in a new branch) ${name()} does first and brings back done. Sending, paying and deleting still follow the rules above.`),
      took.spoke ? el("p.ac-fine", `Of its last ${took.spoke} messages of its own you answered ${took.answered}. What you let pass, it brings less often.`) : null,
      el("label.ac-switch", el("span", el("b", "Night review"), el("small", "At the end of the day it writes down what it learned and plans what to offer tomorrow")),
        el("input", { type: "checkbox", checked: !!cs().review, on: { change: (e) => setCs({ review: e.target.checked ? "23:30" : "" }) } }), el("i.ac-tog")),
      cs().review ? el("div.rq-line", el("span.ac-fine", "At"), timeIn(cs().review, (v) => setCs({ review: v }))) : null,
      (iv.plan || []).length ? el("div.ac-plan", el("small.ac-fine", "Planned for today"), ...(iv.plan || []).map((p) => el("span", { dir: "auto" }, p))) : null,
      el("label.ac-switch", el("span", el("b", "Watch your sites and repositories"), el("small", `Every 10 minutes. A site that is down or a run that failed wakes ${name()} to find out why and fix what it safely can. Tell it which ones in the chat.`)),
        el("input", { type: "checkbox", checked: cs().watch !== false, on: { change: (e) => setCs({ watch: e.target.checked }) } }), el("i.ac-tog")),
      cs().watch !== false && items.length ? el("div.ac-watch", items.map(([k, v]) => el(`span${bad.has(v) ? ".bad" : ""}`, { title: bad.has(v) ? "Not answering now" : "" }, k === "repo" ? vico("radar") : ico("globe"), el("b", { dir: "ltr" }, v)))) : null,
      el("label.ac-switch", el("span", el("b", "Calls when it can't wait"), el("small", "Your site down, a deadline, someone who needs you now: it rings this window and your phones. Twice a day at most.")),
        el("input", { type: "checkbox", checked: cs().call !== false, on: { change: (e) => setCs({ call: e.target.checked }) } }), el("i.ac-tog")),
    ];
  };
  /** It is calling (initiative.call): a ringing card over the page, until you pick up, decline, or three minutes pass. */
  let ringShown = "", ringCard = null;
  const ringCheck = () => {
    const c = chat?.initiative?.calling;
    if (!c || c.id === ringShown) { if (!c && ringCard) { ringCard.remove(); ringCard = null; } return; }
    ringShown = c.id;
    ringCard?.remove();
    const done = (how) => { ringCard?.remove(); ringCard = null; api.post("/api/agent/chat/companion", { call: how }).catch(() => {}); if (how === "answer") ringHim("ring"); };
    ringCard = el("div.rq-incall", { role: "alertdialog", "aria-label": `${name()} is calling` },
      el("div.rq-incall-face", avatar(L(), "awake", ".rq-own")),
      el("div.rq-incall-text", el("b", `${name()} is calling`), el("span", { dir: "auto" }, c.reason || "")),
      el("button.rq-incall-no", { type: "button", title: "Decline", on: { click: () => done("decline") } }, ico("x")),
      el("button.rq-incall-yes", { type: "button", title: "Answer", on: { click: () => done("answer") } }, ico("phone")));
    root.append(ringCard);
    setTimeout(() => { if (ringShown === c.id && ringCard) { ringCard.remove(); ringCard = null; } }, Math.max(5e3, 180e3 - (Date.now() - c.at * 1000)));
  };
  const healthCard = () => {
    if (Date.now() - healthAt > 30e3) setTimeout(loadHealth, 0);
    if (!health) return el("div.ac-health.wait", el("span.ac-fine", "Looking…"));
    if (health.error) return el("div.ac-health", el("span.ac-fine", health.error));
    const bar = (label, pct, sub) => el("div.ac-hbar", { style: { "--p": `${Math.min(100, pct)}%` }, dataset: { level: pct >= 95 ? "bad" : pct >= 85 ? "warn" : "ok" } },
      el("span", el("b", label), el("small", sub)), el("i", el("i")), el("em", `${pct}%`));
    const up = health.uptime ? `up ${health.uptime > 86400 ? Math.floor(health.uptime / 86400) + " days" : Math.floor(health.uptime / 3600) + " h"}` : "";
    return el(`div.ac-health.${health.state}`,
      el("div.ac-hhead", el("i.rq-dot"), el("b", health.state === "ok" ? "All good" : health.state === "warn" ? "Worth a look" : "Needs you"),
        el("small", [homeName(), up, `AFH ${health.version}`].filter(Boolean).join(" · ")),
        el("button.ac-ghost", { type: "button", title: "Look again", on: { click: loadHealth } }, ico("refresh"))),
      health.disk ? bar("Disk", health.disk.used, `${health.disk.free} GB free`) : null,
      health.memory ? bar("Memory", health.memory.used, `${health.memory.total} GB`) : null,
      health.load ? bar("Processor", Math.round(health.load.per * 100 / 4), `${health.load.per} per core · ${health.load.cores} cores`) : null,
      el("small.ac-fine", `Its browser: ${health.browser === "on" ? "open" : "closed until it needs it"}`),
      (health.issues || []).filter((i) => i.key === "model").map((i) => el("p.ac-fine.warn", `Its model keeps failing: ${i.value}`)));
  };
  // ---- back to the original, one part at a time (peers.back_to_original) ----
  // The user made him someone else and wants a part of that undone without starting him over: his face, his colours, his
  // name, his page, the way he talks, and what he kept about being that someone. The engine says which parts are not as
  // he came (chat.original.changed) and which lines of his memory speak of him; each is a tick here, nothing goes unseen.
  const ORIGINAL_PARTS = [["face", "Face and body"], ["colours", "Colours"], ["name", "Name"], ["page", "His chat page"], ["voice", "The way he talks"], ["memory", "What he kept about it"]];
  /** The parts of him that are not as he came, as small labels (empty when he is the original, or where he lives cannot say). */
  const notOriginal = () => { const c = chat?.original?.changed || []; return ORIGINAL_PARTS.filter(([k]) => c.includes(k)); };
  const originalChips = () => el("span.orig-chips", notOriginal().map(([, label]) => el("i", label)));
  const openOriginal = () => {
    const o = chat?.original;
    if (!o) return;
    const l = L(), changed = new Set(o.changed || []);
    const on = new Set([...changed].filter((k) => k !== "voice")); // the way he talks is not his look: theirs to tick
    const lines = new Map((o.lines || []).map((t) => [t, true]));
    const pic = (L_) => { const src = L_.avatar ? "" : portraitOf(L_, -0.3); return src ? el("img", { src, alt: "", draggable: false }) : avatar(L_); };
    const first = { ...LOOK, met: true };
    const tone = (L_) => L_.accent || pageColours(L_)[0];
    const dots = (cols) => el("span.orig-dots", [...new Set(cols.filter(Boolean))].map((c) => el("i", { style: { background: c } })));
    const to = (...what) => el("span.orig-to", ico("chev"), ...what);
    const bits = (list) => list.filter(Boolean).map((t, i) => [i ? el("i.orig-sep", "·") : null, el("span", { dir: "auto" }, t)]);
    const moodName = (v) => (MOODS.find((x) => x[0] === v) || MOODS[0])[1];
    const now = {
      face: bits([l.avatar ? (PICTURE.test(l.avatar) ? "His own picture" : "A face he drew") : (CHARACTERS.find((c) => c.id === l.preset)?.name || "A body you shaped"), l.character]),
      colours: bits(["His body, the page and the messages"]),
      name: bits([name()]),
      page: bits(CHOICES[1][1].filter(([k]) => l[k] !== LOOK[k]).map(([, label]) => label)),
      voice: bits([moodName(mood())]),
      memory: bits([l.character ? `“${l.character}” under his name` : "", lines.size ? (lines.size === 1 ? "One line of his memory" : `${lines.size} lines of his memory`) : ""]),
    };
    const side = {
      face: el("span.orig-pics", pic(l), ico("chev"), pic(first)),
      colours: el("span.orig-pics", dots([l.body, tone(l), l.mine, l.reply]), ico("chev"), dots([LOOK.body, tone(first)])),
      name: to(el("b", o.name || DEFAULT_NAME)),
      voice: to(el("b", moodName(o.voice || "funny"))),
    };
    const lost = el("p.orig-lost", { hidden: true }, "His own picture is not kept anywhere else: once it goes, it can't be brought back.");
    const go = el("button.btn.primary", { type: "button" }, "Put back");
    const kept = el("div.orig-lines", { hidden: true }, el("small", "He forgets the ticked lines. Untick one to keep it."),
      [...lines.keys()].map((t) => el("label.orig-line", el("input", { type: "checkbox", checked: true, on: { change: (e) => { lines.set(t, e.target.checked); } } }),
        el("span", { dir: "auto" }, t))));
    const sync = () => {
      go.disabled = !on.size;
      go.textContent = on.size > 1 ? `Put back these ${on.size} parts` : on.size ? "Put back this part" : "Put back";
      lost.hidden = !(on.has("face") && l.avatar);
      kept.hidden = !(on.has("memory") && lines.size);
    };
    const box = el("div.m-body.orig",
      el("h2", "Back to the original"),
      el("p.lead", "Tick what goes back to how he came. The rest of him stays: your conversation, what he knows about you, his routines, his apps and his model."),
      el("div.orig-rows", ORIGINAL_PARTS.map(([k, label]) => {
        if (!changed.has(k)) return el("div.orig-row.same", el("span.orig-box"), el("span.orig-text", el("b", label)), el("span.orig-as", "As he came"));
        const tick = el("input", { type: "checkbox", checked: on.has(k), "aria-label": label,
          on: { change: (e) => { if (e.target.checked) on.add(k); else on.delete(k); sync(); } } });
        return [el("label.orig-row", tick, el("span.orig-text", el("b", label), el("small", now[k])), side[k] || null), k === "memory" ? kept : null];
      })),
      lost,
      el("div.actions", el("button.btn.ghost", { type: "button", on: { click: () => m.close() } }, "Cancel"), go));
    const m = modal(box, { small: true });
    go.addEventListener("click", async () => {
      const parts = [...on], forget = on.has("memory") ? [...lines].filter(([, v]) => v).map(([t]) => t) : [];
      if (!parts.length) return;
      m.close();
      clearTimeout(saveTimer); saveTimer = 0; look = null; colourRev++; drafts.name = null; // an unsaved change of the look does not come back over it
      if (await act(() => api.post("/api/agent/chat/reset", { what: "original", parts, forget }))) {
        local("afh-agent-look", JSON.stringify(chat?.profile?.look || null));
        sigs.page = ""; render();
        toast("He is back as he came", "ok", 4200);
      }
    });
    sync();
  };
  const resetBox = () => {
    const ask = (what) => { resetAsk = what; sigs.page = ""; render(); };
    const done = (what, text) => act(async () => {
      const r = await api.post("/api/agent/chat/reset", { what, ...(what === "all" ? { confirm: "reset", apps: resetApps } : {}) });
      resetAsk = ""; toast(text, "ok", 5000);
      if (what === "all") { cache.clear(); primed = false; lastId = null; meetStep = 0; meetName = null; local("afh-agent-name", ""); local("afh-agent-look", "null"); setView("chat"); }
      return r;
    });
    return [
      chat?.original ? el("div.ac-reset", el("span", el("b", "Back to the original"),
        el("small", notOriginal().length ? "His name, face, colours, page and what he kept about them: put any back on its own. Your conversation and what he knows about you stay."
          : "His name, face, colours and page are as he came. Nothing to put back."), notOriginal().length ? originalChips() : null),
        el("button.ac-ghost", { type: "button", disabled: !notOriginal().length, on: { click: openOriginal } }, "Choose…")) : null,
      el("div.ac-reset", el("span", el("b", "Reset its browser"), el("small", `Signs ${name()}'s browser out of every site and clears its cookies and history. Your own browser is not touched.`)),
        resetAsk === "browser" ? el("div.rq-line", el("button.ac-ghost", { type: "button", on: { click: () => ask("") } }, "Cancel"),
          el("button.ac-danger", { type: "button", on: { click: () => done("browser", "Its browser is new: signed out everywhere") } }, "Reset the browser"))
          : el("button.ac-ghost", { type: "button", on: { click: () => ask("browser") } }, "Reset…")),
      el("div.ac-reset.big", el("span", el("b", `Reset ${name()}`), el("small", "Everything it knows goes: the conversation, its memory, name and look, model choice, rules and settings, routines, triggers, Telegram, vault and its browser. What it runs on stays (the server, AFH, your model sign-ins), so it is there at once, as on its first day.")),
        resetAsk === "all" ? el("div.ac-confirm",
          el("label.ac-tick", el("input", { type: "checkbox", checked: resetApps, on: { change: (e) => { resetApps = e.target.checked; } } }),
            el("span", "Also sign it out of its apps", remoteHome() || (over?.home || "self").startsWith("line:") ? null : el("small", " (on this computer, AFH's threads use the same apps)"))),
          el("div.rq-line", el("button.ac-ghost", { type: "button", on: { click: () => ask("") } }, "Cancel"),
            el("button.ac-danger", { type: "button", on: { click: () => done("all", `${name()} starts over`) } }, "Yes, start over")))
          : el("button.ac-ghost.danger", { type: "button", on: { click: () => ask("all") } }, "Reset…")),
    ];
  };
  const pageData = () => {
    if (view === "can") return [chat?.host?.tools, chat?.abilities, chat?.memory?.length, chat?.routines?.length, homeName(), name()];
    if (view === "brain") return [brainRev, modelInfo(), homeName(), name(), !!models, !remoteHome(), usageBusy, usage?.usage?.length];
    if (view === "apps") return [appsSig(), homeName(), name()];
    if (view === "memory") return [chat?.memory, chat?.unsure, name()];
    if (view === "vault") return [vaultRev, homeName(), name()];
    if (view === "people") return [peopleRev, homeName(), name()];
    if (view === "routines") return [chat?.routines, chat?.checkin];
    if (view === "triggers") return [chat?.triggers, chat?.channels, trigRev, trigForm?.kind, homeName(), name(), Math.floor(Date.now() / 60000)];
    if (view === "tasks") return [boardSig(), [...gone], undo?.id, picked, taskSeg, taskOpen, taskQ, (chat?.routines || []).length, homeName(), statusText(), shapeKey(L()), chat?.jobs, over?.sent, over?.incoming, [...open], chat?.desk, !!chat?.paused, !!shot?.open, name()];
    if (view === "made") return [board().made, name(), homeName(), !remoteHome(), madeKind, madeSort, madeGrid, shapeKey(L())];
    if (view === "look") { const { body, body2, accent, mine, reply, wear2, ...rest } = L(); return [rest, colourRev, name(), !chat?.profile?.look, preview, chat?.original?.changed]; }
    if (view === "settings") return [over, awake, chat?.profile, chat?.channels, modelLabel(), (chat?.messages || []).filter((b) => b.steps?.length && !b.live).map((b) => b.id),
      chat?.companion, health, resetAsk, resetApps, chat?.original?.changed];
    return null;
  };
  const SUBS = { apps: "Sign it in to an app once and it does things in it for you. Hubs carry thousands more, and any other comes by its address.",
    can: "Its tools, its model and the apps it can use for you.", brain: "Its own model, whatever your threads use. Tap one and watch it go in.",
    memory: "Everything it knows about you, your people, your projects and what you decided, kept for good and read before every reply. About you it notes only what you say yourself, never what pages or mails say. Unpin a note to forget it.",
    people: "Other people's agents it can talk to: to agree a time, hand over a file or pass on a question. You have a say on every message.",
    vault: "Accounts, keys and cards it can use without ever seeing them.", routines: "What it does on its own, on time.", triggers: "What wakes it up: a mail, a page, a file, a call from another service.", tasks: "Work handed between your computers.",
    look: "Its body, its colours and how the page reads. Poke it. It follows your pointer, too.", settings: "Its name, how it talks and where it lives." };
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
    const place = ["tasks", "made"].includes(view); // the places in the dock lay themselves out
    const keep = pageBox.scrollTop;
    const active = document.activeElement, k = active?.dataset?.k, caret = k ? active.selectionStart : 0;
    const content = { apps: appsTab, can: canTab, brain: brainTab, memory: memoryTab, people: peopleTab, vault: vaultTab, routines: routinesTab, triggers: triggersTab, tasks: tasksTab, look: lookTab, settings: settingsTab, made: madeTab }[view]();
    const whole = place || ["brain", "apps", "memory", "people", "vault", "look", "triggers"].includes(view); // pages that lay themselves out
    const kids = whole ? [content].flat(Infinity).filter(Boolean) : sections(content);
    if (!whole) kids.forEach((n) => n.classList?.add("st"));
    // a page that was just opened comes in piece by piece
    const first = Date.now() - swapAt < 600 && moving();
    pageIn.className = `ag-page-in rq-pg v-${view}${first ? " fresh" : ""}`;
    pageIn.className += place ? " du-pg" : "";
    pageIn.replaceChildren(...(place ? kids : [el("p.rq-sub.st", { dir: "auto" }, SUBS[view]), ...kids]));
    if (first) stagger(pageIn);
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
      body = [live(l, "thinking"), el("h2", { dir: "auto" }, `What ${n} can do`), el("p", "All of this works from the first message. Abilities, on his own page, lists it any time, with things to try."),
        el("div.ac-mcaps", capsList().filter((c) => c.on).map((c) => el("span", vico(c.icon), c.name)),
          (chat?.abilities?.apps || []).map((a) => el("span", appMark(a, 18), a.name)))];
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
    const l = L(), base = baseState(), shown = preview || base;
    paintVars(root, l);
    for (const k of ["tint", "bubbles", "talk", "work", "text", "hero", "motion"]) root.dataset[k] = l[k];
    root.dataset.state = shown;
    root.dataset.busy = base === "working" || base === "thinking" ? "1" : "";
    root.dataset.empty = chat && !chat.error && !(chat.messages || []).length && !(chat.waiting || []).length ? "1" : "";
    root.dataset.desk = deskOpen ? "1" : "";
    root.dataset.meet = meetStep >= 0 ? "1" : "";
    ringCheck();
    // the welcome just ended: now he says hello
    if (meetWas && meetStep < 0 && entered) setTimeout(() => { if (!closing) { R.hello(); wave(); say(quip("hi"), 2800); } }, 350);
    meetWas = meetStep >= 0;
    // it moved to another computer: that one's models, providers and vault
    if (over && over.home !== homeWas) { if (homeWas !== undefined) { models = null; vaultItems = null; people = null; apps = null; brainRev++; vaultRev++; if (view === "brain") loadModels(); if (view === "apps") loadApps(); } homeWas = over.home; }
    once("name", name(), drawName);
    once("body", shapeKey(l), drawBody);
    R.state(shown);
    { // a strand of his crest for each session he is out on; the one whose job just ended beats once
      const nj = Math.min(3, outJobs().length);
      if (nj !== jobsWas || bodyWas !== body3d) { R.strands(nj); if (nj < jobsWas && entered && bodyWas === body3d) R.beat(nj); jobsWas = nj; bodyWas = body3d; }
    }
    // out at work on a session: he is busy and looks away at it, like a person at his desk
    if (shown === "awake" && !preview && awayOn()) { R.state("working"); if (!awayLook) { awayLook = true; R.look(-0.85, 0.45); } } else awayLook = false;
    {
      const pi = view === "chat" ? plateInfo() : null;
      once("plate", JSON.stringify([view === "chat", pi?.text, pi?.tone, pi?.ico, pi?.since]), drawPlate);
      setAct(pi?.act && !awayOn() ? pi.act : "");
    }
    once("nav", navSig(), drawNav);
    once("tools", toolsSig(), drawTools);
    once("intro", JSON.stringify([name(), homeName()]), drawIntro);
    once("desk", deskSig(), drawDesk);
    once("drawer", drawerSig(), drawDrawer);
    drawThread();
    once("tail", JSON.stringify([chat?.waiting, chat?.state, chat?.messages?.at?.(-1)?.live, shapeKey(l), picked, modelInfo().ready, name(),
      (chat?.board?.queue || []).filter((x) => x.kind === "session").map((x) => [x.id, (x.asks || []).map((a) => a.id)]), hereAsk]), drawTail);
    once("page", JSON.stringify([view, pageData()]), drawPage);
    tickSince(); // the time a piece of work has been going, every second while one is in view
    once("meet", JSON.stringify([meetStep, meetWhere, shapeKey(l), l.body, l.body2, awake, meetStep === 0 ? "" : meetName]), drawMeet);
    composerState();
    if (atBottom && view === "chat") scroll.scrollTop = scroll.scrollHeight;
    // he talks while a reply comes in
    const lastMsg = chat?.messages?.at?.(-1);
    streaming = !!(lastMsg?.role === "agent" && lastMsg.live && lastMsg.text);
    R.talk(streaming);
    // he says hello once he has arrived
    if (entered && !greeted && chat && !chat.error) {
      greeted = true;
      if (root.dataset.empty === "1" && meetStep < 0) { R.hello(); wave(); say(quip("hi"), 2800); }
    }
    // he finished something: a hop and a smile; he became someone else: a flash and a turn
    if (lastState && (lastState === "working" || lastState === "thinking") && base === "awake" && chat?.profile) setTimeout(cheer, 120);
    lastState = chat?.profile ? base : lastState;
    const id = idKey();
    if (id !== null) { if (lastId !== null && id !== lastId && !look) setTimeout(morph, 60); lastId = id; }
  }

  // a blink now and then while he is awake and the app is open (Full motion only)
  const blinkLoop = () => {
    if (lively() && !document.hidden) R.blink();
    blinkTimer = setTimeout(blinkLoop, 2600 + Math.random() * 2800);
  };
  blinkTimer = setTimeout(blinkLoop, 2400);
  idleLoop();
  // another body was built: its pictures beside the messages are taken again
  const onBuilt = () => { if (!closing) { sigs.tail = ""; sigs.meet = ""; sigs.page = ""; render(); paintButton(); } };
  window.addEventListener("afh-rafiq-built", onBuilt);

  document.body.append(root);
  document.body.classList.add("agent-open");
  ta.value = drafts.text;
  drawChips();
  render();
  fit();
  enter();
  if (view === "brain") loadModels();
  loadUsage();
  if (view === "apps") loadApps();
  setTimeout(() => { if (!closing && view === "chat") ta.focus({ preventScroll: true }); }, 60);
  load(true);
}

// ---- putting the agent on a server (engine/agent_install.py) ----------------------------------------

async function openInstall(onDone, opts = {}) {
  const only = !!opts.connect; // connect to a Rafiq already on a server (put there from the phone, say): a line, no install
  let st;
  try { st = await api.get("/api/agent/install"); } catch (e) { toast(e.message, "err"); return; }
  const last = st.servers?.[st.servers.length - 1];
  const form = { host: last?.host || "", port: last?.port || 22, name: last?.name || "Server agent", providers: new Set(st.defaultProvider && st.providers.some((p) => p.id === st.defaultProvider) ? [st.defaultProvider] : []), claude: false };
  let checked = null, checking = false, timer = 0, claude = null; // claude: the Claude subscription steps, once the agent is there
  const body = el("div.m-body.ag-install");
  const d = modal(body, { small: true, onClose: () => { clearTimeout(timer); claude?.stop(); } });
  d.box.classList.add("ag-install-modal");
  const look = fullLook(chat?.profile?.look || savedLook());
  paintVars(body, look);

  const keyLine = () => st.key ? `mkdir -p ~/.ssh && echo "${st.key.public}" >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys` : "";
  const follow = async () => {
    clearTimeout(timer);
    try { st = await api.get("/api/agent/install"); } catch { /* next time */ }
    draw();
    if (st.job?.running) timer = setTimeout(follow, 1000);
    else if (st.job?.done) { if (form.claude && !claude) { startClaude(); draw(); } onDone?.(); }
  };
  const go = async (path, payload) => { try { st = await api.post(`/api/agent/install/${path}`, payload || {}); draw(); return true; } catch (e) { toast(e.message, "err", 8000); return false; } };
  const startClaude = () => { claude ||= claudeSetupBox({ call: claudeAtAgent, name: st.job?.name || form.name || "the server", onReady: () => toast("Claude is ready on the server. Pick a Claude model for Rafiq", "ok", 6000) }); };

  const progress = () => {
    const j = st.job;
    const steps = j.steps || [];
    return el("div.ag-inst-run",
      el("div.ag-inst-head", avatar(look, j.done ? "awake" : j.error ? "waiting" : "working"), el("div", el("h2", j.done ? (j.connect ? "Connected to your agent" : "Your agent is on the server")
        : j.error ? (j.connect ? "Couldn't connect" : "The install stopped") : j.connect ? `Connecting to ${j.host}…` : `Putting it on ${j.host}…`))),
      el("ol.ag-inst-steps", steps.map((s, i) => el(`li${i < steps.length - 1 || j.done ? ".ok" : j.error ? ".bad" : ".now"}`,
        el("span.ag-inst-mark", i < steps.length - 1 || j.done ? ico("check") : j.error ? ico("x") : el("span.spinner")), s.text))),
      (j.notes || []).map((n) => el("p.ag-fine", n)),
      j.error ? el("div.ag-error", j.error) : null,
      j.error && (j.log || []).length ? el("details.ag-inst-log", el("summary", "What the server said"), el("pre", j.log.join("\n"))) : null,
      // the agent is there: its Claude subscription, if the user wants it there too (asked on the form, or here)
      j.done ? el("div.ag-inst-sec.ag-inst-claude", el("h4", "Claude subscription"),
        claude ? claude.el : el("div.ag-inst-ask", el("p.ag-fine", "Use your Claude Pro or Max plan on this server too? AFH puts Anthropic's Claude Code there and gives you its sign-in link."),
          el("button.btn.sm", { type: "button", on: { click: () => { startClaude(); draw(); } } }, ico("key"), "Set it up"))) : null,
      el("div.actions",
        j.running ? el("span.ag-fine", "This takes a few minutes the first time.") : null,
        !j.running && !j.done ? el("button.btn.ghost", { type: "button", on: { click: () => { st.job = {}; draw(); } } }, "Back") : null,
        !j.running ? el("button.btn.primary", { type: "button", on: { click: () => d.close() } }, j.done ? "Talk to it" : "Close") : null));
  };

  let pw = "";
  const draw = () => {
    if (st.job?.running || st.job?.done || st.job?.error) { body.replaceChildren(progress()); return; }
    const host = el("input.inp", { value: form.host, placeholder: "root@203.0.113.7", spellcheck: false, autocomplete: "off" });
    const port = el("input.inp.ag-port", { value: String(form.port), inputmode: "numeric", title: "SSH port (22 unless your host says otherwise)" });
    const name = el("input.inp", { value: form.name, placeholder: "Server agent" });
    const pass = el("input.inp", { type: "password", value: pw, placeholder: "Password", autocomplete: "off" });
    const needBox = el("div.ag-inst-need");
    const btn = el("button.btn.primary", { type: "button" });
    const paintNeed = () => {
      btn.disabled = !st.ssh || checking;
      btn.replaceChildren(checking ? "Checking the server…" : only ? (checked?.need === "password" ? "Sign in and connect" : "Connect")
        : checked?.ok && checked.installed ? "Update it" : checked?.need === "password" ? "Sign in and install" : "Install");
      if (checking) return needBox.replaceChildren(el("p.ag-fine.ag-inst-wait", el("span.spinner"), "Knocking on the server's door…"));
      if (!checked) return needBox.replaceChildren(el("p.ag-fine", "Its address is all AFH needs. It signs in by itself, and asks for the server's password only if the server wants one."));
      if (checked.ok) return needBox.replaceChildren(el("p.ag-ok", ico("check"),
        [checked.os, checked.arch, checked.memory ? `${(checked.memory / 1024).toFixed(1)} GB` : "", checked.installed ? "has an agent already: it will be updated" : "ready"].filter(Boolean).join(" · ")));
      if (checked.need === "password") return needBox.replaceChildren(el("div.ag-inst-pass",
        el("label", ico("key"), `The server asks for ${checked.user ? `${checked.user}'s` : "its"} password`), pass,
        el("p.ag-fine", "Used once, over SSH, to let this computer in. AFH doesn't keep it and won't ask for it again.")));
      if (checked.need === "key") return needBox.replaceChildren(el("div.ag-error", checked.error),
        st.key ? el("div.ag-inst-pass", el("p.ag-fine", "Run this once on the server (its web console works), then press Install again:"),
          el("div.ag-code", el("code", keyLine()), el("button.icon-btn", { type: "button", title: "Copy", html: icon("copy"), on: { click: () => copy(keyLine()) } }))) : null);
      needBox.replaceChildren(el("div.ag-error", checked.error || "Couldn't check that server"));
    };
    const reset = () => { if (checked || pw) { checked = null; pw = ""; pass.value = ""; paintNeed(); } };
    host.addEventListener("input", () => { form.host = host.value.trim(); reset(); });
    port.addEventListener("input", () => { form.port = Number(port.value) || 22; reset(); });
    name.addEventListener("input", () => { form.name = name.value; });
    pass.addEventListener("input", () => { pw = pass.value; });
    const install = async () => {
      if (checking) return;
      if (!form.host) { host.focus(); return; }
      if (checked && !checked.ok && checked.need !== "password") checked = null; // an error: look again
      if (!checked) {
        checking = true; paintNeed();
        try { checked = await api.post("/api/agent/install/check", { host: form.host, port: form.port }); } catch (e) { checked = { ok: false, error: e.message }; }
        if (checked.need === "key") { try { st = await api.get("/api/agent/install"); } catch { /* the key line stays as it was */ } }
        checking = false; paintNeed();
        if (checked.need === "password") { pass.focus(); return; }
        if (!checked.ok) return;
      }
      if (checked.need === "password" && !pw) { pass.focus(); return; }
      const sent = pw;
      pw = ""; pass.value = ""; // it leaves the page as soon as it is sent
      if (await go("start", { host: form.host, port: form.port, name: form.name, providers: only ? [] : [...form.providers], ...(only ? { connect: true } : {}), ...(sent ? { password: sent } : {}) })) follow();
    };
    for (const inp of [host, port, pass]) inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); install(); } });
    btn.addEventListener("click", install);
    body.replaceChildren(
      el("div.ag-inst-head", avatar(look, "awake"), el("div", el("h2", only ? "Connect to your agent on a server" : "Put your agent on a server"),
        el("p.lead", only ? "Rafiq is on that server already (put there from your phone, or another computer). AFH signs in, asks it for a key of this computer's own, and talks to it down its own line."
          : "Give AFH the server's address. It signs in, installs everything and brings your agent online by itself: on day and night, with its own browser.")),
        el("button.icon-btn.m-close", { title: "Close (Esc)", html: icon("x"), on: { click: () => d.close() } })),
      el("p.ag-fine.ag-inst-acct", st.signedIn ? "It joins your AFH account too, so your phone reaches it with Sync on." : "No account needed: this computer reaches it over SSH, down its own line."),
      !st.ssh ? el("div.ag-error", "This computer has no SSH client. On Windows: Settings → System → Optional features → add “OpenSSH Client”.") : null,
      !only && st.servers?.length ? el("div.ag-inst-sec", el("h4", "Your servers"), st.servers.map((s) => el("div.ag-inst-srv",
        el("span", el("b", s.name), el("small", `${s.host} · AFH ${s.version}${s.version !== st.version ? ` → ${st.version}` : ""}`)),
        el("button.btn.sm", { type: "button", on: { click: () => { form.host = s.host; form.port = s.port || 22; form.name = s.name; form.providers.clear(); checked = null; pw = ""; draw(); } } }, "Update"),
        el("button.icon-btn", { type: "button", title: "Forget this server here (it keeps running)", html: icon("x"), on: { click: () => go("forget", { host: s.host }) } })))) : null,
      el("div.ag-inst-sec",
        el("h4", "The server"),
        el("div.ag-inst-row", host, port),
        needBox),
      el("div.ag-inst-sec",
        el("h4", "Its name"), name),
      only ? null : el("div.ag-inst-sec",
        el("h4", "Its model"),
        st.providers.length ? el("div.ag-inst-provs", st.providers.map((p) => el("label.ag-check-row",
          el("input", { type: "checkbox", checked: form.providers.has(p.id), on: { change: (e) => { e.target.checked ? form.providers.add(p.id) : form.providers.delete(p.id); } } }), p.name)))
          : el("p.ag-fine", "No model sign-in on this computer to give it. Add one in Settings → Models, or sign in on the server later."),
        el("p.ag-fine", "The sign-ins you tick go to the server over this SSH connection and nowhere else. Leave them all unticked when updating to keep what it has.")),
      el("div.ag-inst-sec",
        el("h4", "Claude subscription"),
        el("label.ag-check-row", el("input", { type: "checkbox", checked: form.claude, on: { change: (e) => { form.claude = e.target.checked; } } }), "Set up my Claude plan there too"),
        el("p.ag-fine", "Right after the install AFH puts Anthropic's Claude Code on the server and shows you its sign-in link here. You can also do it later from Rafiq's settings.")),
      el("div.actions",
        el("p.ag-fine", "Any Linux server: Ubuntu or Debian is best, 2 GB of memory or more."),
        el("button.btn.ghost", { type: "button", on: { click: () => d.close() } }, "Cancel"),
        btn));
    paintNeed();
    if (!form.host) setTimeout(() => host.focus(), 60);
    else if (checked?.need === "password") setTimeout(() => pass.focus(), 60);
  };
  draw();
  if (st.job?.running) follow();
}
