// What Rafiq sent in his chat (engine/sentfiles.py): a song with a player, a picture, a video, any other file with its
// name and a button that saves it. The sound itself lives outside the page's nodes: the chat redraws a message whenever
// something in it changes, and a song that is playing has to go on through that.
import { el, icon } from "./ui.js";
import { fileIcon } from "./fileicons.js";
import { api } from "./api.js";

export const sizeText = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB` : `${(n / 1048576).toFixed(1)} MB`);
const IMG = /\.(png|jpe?g|gif|webp)$/i;
const sounds = new Map(); // path -> its Audio
const urlOf = (f, save) => api.url("/api/agent/file/whole", save ? { path: f.path, save: 1 } : { path: f.path });
const clock = (s) => (Number.isFinite(s) ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}` : "");

export function saveFile(f) {
  const a = el("a", { href: urlOf(f, true), download: f.name });
  document.body.append(a);
  a.click();
  a.remove();
}
const saveKey = (f) => el("button.sf-key", { type: "button", title: "Save", "aria-label": "Save", html: icon("download"), on: { click: (e) => { e.stopPropagation(); saveFile(f); } } });
const tailOf = (f) => [(String(f.name).split(".").pop() || "").toUpperCase().slice(0, 5), f.size ? sizeText(f.size) : ""].filter(Boolean).join(" · ");

function player(f) {
  let a = sounds.get(f.path);
  if (!a) {
    a = new Audio();
    a.preload = "metadata";
    a.src = urlOf(f);
    sounds.set(f.path, a);
  }
  const bar = el("input.sf-bar", { type: "range", min: "0", max: "1000", step: "1", value: "0", "aria-label": "Place in the sound" });
  const at = el("span.sf-at"), play = el("button.sf-play", { type: "button" });
  let held = false;
  const draw = () => {
    const on = !a.paused && !a.ended, d = a.duration, p = Number.isFinite(d) && d ? a.currentTime / d : 0;
    if (play.dataset.on !== String(on)) {
      play.dataset.on = String(on);
      play.innerHTML = icon(on ? "pause" : "play");
      play.title = on ? "Pause" : "Play";
    }
    if (!held) { bar.value = String(Math.round(p * 1000)); bar.style.setProperty("--p", `${p * 100}%`); }
    at.textContent = a.error ? "It can't be played here; save it" : Number.isFinite(d) ? `${clock(a.currentTime)} / ${clock(d)}` : tailOf(f);
  };
  play.addEventListener("click", () => {
    if (!a.paused) { a.pause(); return; }
    for (const [p, o] of sounds) if (p !== f.path) o.pause(); // one at a time
    if (a.error) a.load(); // the line dropped last time
    a.play().catch(() => draw());
  });
  bar.addEventListener("input", () => { held = true; bar.style.setProperty("--p", `${bar.value / 10}%`); if (Number.isFinite(a.duration)) at.textContent = `${clock(a.duration * bar.value / 1000)} / ${clock(a.duration)}`; });
  bar.addEventListener("change", () => { held = false; if (Number.isFinite(a.duration)) a.currentTime = a.duration * bar.value / 1000; });
  // set, not added: the newest drawing of this message is the one that follows the sound
  a.ontimeupdate = a.onplay = a.onpause = a.onended = a.onloadedmetadata = a.ondurationchange = a.onerror = a.onseeked = draw;
  draw();
  return el("div.sf-card.sound", play, el("div.sf-mid", el("b", { dir: "auto", title: f.name }, f.name), bar, at), saveKey(f));
}

/** One sent file. `see(path)` opens a picture whole, `pic(path)` is the address of its small copy. */
export function sentFile(f, { pic, see } = {}) {
  const mime = String(f.mime || "");
  let body;
  if (mime.startsWith("audio/")) body = player(f);
  else if (mime.startsWith("video/")) {
    body = el("div.sf-video", el("video", { src: urlOf(f), controls: true, preload: "metadata", playsInline: true }),
      el("div.sf-under", el("span", { dir: "auto", title: f.name }, f.name), saveKey(f)));
  } else if (IMG.test(f.path) && pic) {
    body = el("div.sf-pic", el("img.ac-pic", { src: pic(f.path), alt: f.name, title: f.name, on: { click: () => see?.(f.path), error: (e) => e.target.classList.add("gone") } }), saveKey(f));
  } else {
    body = el("div.sf-card", el("i.sf-icon", fileIcon(f.name)), el("div.sf-mid", el("b", { dir: "auto", title: f.name }, f.name), el("span.sf-at", tailOf(f))), saveKey(f));
  }
  return f.caption ? el("div.sf-one", body, el("p.sf-cap", { dir: "auto" }, f.caption)) : body;
}
