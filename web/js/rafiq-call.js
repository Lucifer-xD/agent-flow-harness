// A call with Rafiq from the computer: you ring him, he picks up, and you talk.
//
// The voice is a real speech-to-speech model: ChatGPT's own live voice, through the "ChatGPT (chat)" sign-in of this
// computer (engine/livecall.py does the signed parts; the phone app does the same in app/lib/core/livevoice.dart).
// This window holds the connection itself: the microphone goes up, the voice comes down, and a data channel carries
// what was said as text. The voice is told who to be before it picks up (Rafiq's name, character, memory and the last
// things said), so it speaks as him. It has no hands: when you ask for real work it says "On it" / "حاضر", what you
// asked goes to Rafiq himself as a message said on the call, and his answer goes back into the call as a result
// (shown here at once, and told by the voice the next time it speaks).
//
// The screen is a phone call: rings spread from him while it rings (with a ringback tone), he hops when he picks
// up, a halo follows his voice, and the red button hangs up. Every loop here runs only while the call is on.

import { api } from "./api.js";
import { createRafiq } from "./rafiq3d.js";
import { el, toast } from "./ui.js";

const S = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const IC = {
  mic: S('<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>'),
  micOff: S('<path d="M3 3l18 18"/><path d="M9 9v2a3 3 0 0 0 4.6 2.5M15 10V6a3 3 0 0 0-5.6-1.5"/><path d="M5 11a7 7 0 0 0 11 5.7M19 11a7 7 0 0 1-.5 2.6M12 18v3"/>'),
  hang: S('<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>'),
  voice: S('<path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4"/>'),
  stop: '<svg viewBox="0 0 24 24"><rect x="7" y="7" width="10" height="10" rx="2.5" fill="currentColor"/></svg>',
  check: S('<path d="M20 6 9 17l-5-5"/>'),
};
const TASHKEEL = /[ً-ْـ]/g;
/** "On it" in its own words: the voice hands what was asked to Rafiq himself. */
const handsOver = (said) => {
  const s = String(said).replace(TASHKEEL, "").replace(/^[\s"'«“‘(\[-]+/, "").toLowerCase();
  return s.startsWith("حاضر") || s.startsWith("on it");
};
/** A written answer as words to be told: no markdown marks, no code fences, no links' addresses. */
const plain = (t) => String(t || "")
  .replace(/```[\s\S]*?```/g, " ").replace(/`([^`]*)`/g, "$1").replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
  .replace(/^[ \t]*([#>*-]+|\d+\.)[ \t]+/gm, "").replace(/[*_~]{1,3}/g, "").replace(/\s+/g, " ").trim();
const clock = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const local = (k, v) => { try { if (v === undefined) return localStorage.getItem(k) || ""; localStorage.setItem(k, v); } catch { /* private mode */ } return ""; };
const cap = (v) => (v ? v[0].toUpperCase() + v.slice(1) : "");

let open = null; // one call at a time

/** Whether a call can be made from this window at all. */
export const canCall = () => !!(navigator.mediaDevices?.getUserMedia && window.RTCPeerConnection);

/**
 * Rings Rafiq. `host`: { root, name(), look(), moving(), paint(node, look), flat(look) -> node, from: the button it
 * was started from, chat(chatView): what his conversation is now, done() }.
 */
export function openCall(host) {
  if (open) return open;
  const name = host.name(), L = host.look(), moving = host.moving();
  let phase = "ringing", sub = "listening", muted = false, task = false, fresh = false, over = false;
  let pc = null, dc = null, mic = null, call = null, chatId = "", parent = "", connectedAt = 0;
  let curId = "", curRole = "", cur = "";
  let mine = null, handNext = false, job = 0, drops = 0, turn = 0, raf = 0, tick = 0, ringTimer = 0, keepTimer = 0;
  let benched = false, actx = null, ringGain = null, inMeter = null, outMeter = null, body = null, telling = Promise.resolve();
  const given = new Set(), said = [];

  // ---- the screen ----
  const rings = el("div.rc-rings", el("i"), el("i"), el("i"));
  const halo = el("i.rc-halo");
  const bodyBox = el("div.rc-body");
  const nameEl = el("h2.rc-name", { dir: "auto" }, name);
  const dots = el("span.rc-dots", el("i"), el("i"), el("i"));
  const status = el("p.rc-status");
  const youEl = el("p.rc-you", { dir: "auto" });
  const himEl = el("p.rc-him", { dir: "auto" });
  const tag = el("span.rc-tag");
  const lines = el("div.rc-lines", youEl, el("div.rc-says", tag, himEl));
  const note = el("p.rc-note", { dir: "auto" });
  const voiceBtn = el("button.rc-voice", { type: "button", title: "The voice of the call" }, el("span.rc-bars", el("i"), el("i"), el("i"), el("i")), el("b", "Live voice"), el("em"));
  const muteBtn = el("button.rc-btn.rc-mute", { type: "button", title: "Mute" }, el("i.rc-meter"), el("span", { html: IC.mic }), el("small", "Mute"));
  const endBtn = el("button.rc-btn.rc-end", { type: "button", title: "Hang up (Esc)" }, el("span", { html: IC.hang }), el("small", "Cancel"));
  const sideBtn = el("button.rc-btn.rc-side", { type: "button", title: "Voice" }, el("span", { html: IC.voice }), el("small", "Voice"));
  const voices = el("div.rc-voices", { hidden: true });
  const view = el("div.rc", { dataset: { phase, sub } },
    el("i.rc-bg"), el("header.rc-top", voiceBtn),
    el("div.rc-stage", rings, halo, bodyBox),
    el("div.rc-text", nameEl, status, lines, note),
    voices,
    el("footer.rc-keys", muteBtn, endBtn, sideBtn));
  host.paint(view, L);
  const r = host.from?.getBoundingClientRect();
  view.style.setProperty("--ox", (r?.width ? r.left + r.width / 2 : innerWidth - 80) + "px");
  view.style.setProperty("--oy", (r?.width ? r.top + r.height / 2 : 40) + "px");
  host.root.append(view);
  void view.offsetWidth;
  view.classList.add("on");

  // him, on the call
  const c3 = el("canvas");
  bodyBox.append(c3);
  body = !L.avatar ? createRafiq(c3, { floor: false, zoom: 1.06, max: 560 }) : null;
  if (body) body.style(L, true);
  else bodyBox.replaceChildren(host.flat(L));
  const onMove = (e) => { const b = bodyBox.getBoundingClientRect(); if (b.width && body && moving) body.look((e.clientX - b.left - b.width / 2) / 520, (e.clientY - b.top - b.height / 2) / 420); };
  view.addEventListener("pointermove", onMove, { passive: true });

  const paint = () => {
    view.dataset.phase = phase;
    view.dataset.sub = task ? "working" : sub;
    view.dataset.muted = muted ? "1" : "";
    view.dataset.task = task ? "1" : "";
    const word = phase === "ringing" ? `Calling ${name}` : phase === "ended" ? "Call ended" : task ? `${name} is on it` : muted ? "Muted" : sub === "speaking" ? "Speaking" : sub === "thinking" ? "Thinking" : "Listening";
    status.replaceChildren(phase === "live" ? el("b", clock((Date.now() - connectedAt) / 1000)) : null, el("span", word), phase === "ringing" || task ? dots : null);
    endBtn.querySelector("small").textContent = phase === "ringing" ? "Cancel" : "Hang up";
    muteBtn.querySelector("span").innerHTML = muted ? IC.micOff : IC.mic;
    muteBtn.querySelector("small").textContent = muted ? "Unmute" : "Mute";
    sideBtn.querySelector("span").innerHTML = task ? IC.stop : IC.voice;
    sideBtn.querySelector("small").textContent = task ? "Stop" : "Voice";
    sideBtn.title = task ? `Stop what ${name} is doing` : "Pick the voice";
    tag.textContent = fresh ? `${name} · result` : name;
    tag.classList.toggle("fresh", fresh);
    if (body) { body.state(task ? "working" : sub === "thinking" ? "thinking" : "awake"); body.talk(phase === "live" && sub === "speaking" && moving); }
  };
  const setNote = (t) => { note.textContent = t || ""; note.classList.toggle("on", !!t); };
  const line = (node, text) => {
    if (node.textContent === text) return;
    node.textContent = text;
    node.classList.toggle("on", !!text);
    node.parentElement?.classList.toggle("on", !!text);
  };

  // ---- sounds: the ringback while it rings, a note when he picks up, a low one when it ends ----
  const audio = el("audio", { autoplay: true });
  const tone = (freqs, at, len, vol = 0.05, to = null) => {
    if (!actx) return;
    const g = actx.createGain();
    g.gain.setValueAtTime(0, at);
    g.gain.linearRampToValueAtTime(vol, at + 0.03);
    g.gain.setValueAtTime(vol, at + len - 0.06);
    g.gain.linearRampToValueAtTime(0, at + len);
    g.connect(to || actx.destination);
    for (const f of freqs) { const o = actx.createOscillator(); o.type = "sine"; o.frequency.value = f; o.connect(g); o.start(at); o.stop(at + len + 0.02); }
  };
  const ring = () => {
    if (phase !== "ringing" || over) return;
    tone([440, 480], actx.currentTime + 0.02, 1.5, 0.045, ringGain);
    if (body && moving) { body.nod(); setTimeout(() => phase === "ringing" && body?.hop(0.35), 420); }
    ringTimer = setTimeout(ring, 3200);
  };
  const startRing = () => {
    try {
      actx = new (window.AudioContext || window.webkitAudioContext)();
      ringGain = actx.createGain();
      ringGain.connect(actx.destination);
      ring();
    } catch { actx = null; }
  };
  const stopRing = () => {
    clearTimeout(ringTimer);
    if (ringGain && actx) { ringGain.gain.cancelScheduledValues(actx.currentTime); ringGain.gain.setTargetAtTime(0, actx.currentTime, 0.04); }
  };

  // ---- how loud he and you are: the halo and the ring round the microphone ----
  const meterOf = (stream) => {
    if (!actx || !stream) return null;
    try {
      const an = actx.createAnalyser();
      an.fftSize = 256;
      actx.createMediaStreamSource(stream).connect(an);
      const buf = new Uint8Array(an.fftSize);
      return () => { an.getByteTimeDomainData(buf); let s = 0; for (const v of buf) s += (v - 128) * (v - 128); return Math.min(1, Math.sqrt(s / buf.length) / 42); };
    } catch { return null; }
  };
  let lv = 0, mv = 0;
  const frame = () => {
    raf = 0;
    if (over || phase !== "live") return;
    lv += ((inMeter ? inMeter() : 0) - lv) * 0.35;
    mv += ((outMeter && !muted ? outMeter() : 0) - mv) * 0.4;
    halo.style.transform = `scale(${(1 + lv * 0.55).toFixed(3)})`;
    halo.style.opacity = (0.35 + lv * 0.65).toFixed(3);
    muteBtn.firstElementChild.style.transform = `scale(${(1 + mv * 0.5).toFixed(3)})`;
    raf = requestAnimationFrame(frame);
  };

  // ---- what was said is kept in his conversation (while he is idle: a spoken line never cuts into his work) ----
  const keep = async (force = false) => {
    if (!said.length || (task && !force)) return;
    const batch = said.splice(0);
    try { const c = await api.post("/api/agent/chat/call", { said: batch }); if (c?.messages) host.chat(c); } catch { said.unshift(...batch); }
  };
  const callSaid = (who, text) => { if (text.trim()) said.push({ who, text: text.trim() }); };

  // ---- the connection ----
  const send = (type, payload) => { if (dc?.readyState === "open") try { dc.send(JSON.stringify({ type: "data_message", data: JSON.stringify({ type, payload }) })); } catch { /* closing */ } };
  const track = () => send("track_state", { type: "track_state", track_id: "microphone", media_type: "audio", media_source: "microphone", state: muted ? "muted" : "live" });
  const textOf = (m) => (Array.isArray(m?.content?.parts) ? m.content.parts.filter((p) => typeof p === "string").join("") : "");
  const spoken = () => curRole === "assistant" && !given.has(curId);

  const onLine = (who, text, done) => {
    if (over) return;
    setNote("");
    if (who === "user") {
      if (mine != null && mine !== text) callSaid("user", mine); // what was said before this got no answer: kept as it is
      mine = text;
      line(youEl, text);
      if (handNext) { handNext = false; handOff(); }
    } else {
      fresh = false;
      line(himEl, text);
      if (done) {
        if (handsOver(text)) { if (mine == null) handNext = true; else handOff(); }
        else { if (mine != null) callSaid("user", mine); mine = null; callSaid("agent", text); }
      }
    }
    paint();
  };
  const op = (o) => {
    const v = o.v, path = String(o.p || "");
    if (v && typeof v === "object" && v.message) {
      curId = String(v.message.id || ""); curRole = String(v.message.author?.role || ""); cur = textOf(v.message);
      if (spoken() && cur) onLine("agent", cur, false);
    } else if (path.endsWith("/text") && (o.o === "append" || o.o == null) && typeof v === "string") {
      cur += v;
      if (spoken()) onLine("agent", cur, false);
    } else if (path === "/message/status" && v === "finished_successfully") {
      if (spoken() && cur.trim()) { given.add(curId); onLine("agent", cur.trim(), true); }
    }
  };
  const usedUp = (p) => {
    const limits = p.limits && typeof p.limits === "object" ? p.limits : {};
    const notes = ["audio", "session"].map((k) => limits[k]?.message).filter(Boolean);
    if (!notes.length) notes.push(p.rate_limit_message);
    let title = null;
    for (const n of notes) { const t = n?.exceed_limit_message?.title; if (t && String(t).trim()) title = String(t).trim(); }
    const hang = p.instructions && typeof p.instructions === "object" ? p.instructions.hang_up === true : title != null;
    return hang ? title || "" : null;
  };
  const onFrame = (raw) => {
    if (over) return;
    let m;
    try { m = JSON.parse(raw); if (m.type === "data_message") m = JSON.parse(m.data); } catch { return; }
    const p = m.payload && typeof m.payload === "object" ? m.payload : {};
    if (m.type === "state_update") {
      const s = String(p.new_state || p.state || "");
      const next = s.includes("speak") ? "speaking" : s.includes("listen") ? "listening" : s.includes("think") || s.includes("process") ? "thinking" : sub;
      if (next !== sub) { sub = next; paint(); }
    } else if (m.type === "user_transcription_text") {
      const t = String(p.text || "").trim();
      if (t) onLine("user", t, true);
    } else if (m.type === "chat_message_delta") {
      const d = p.delta;
      if (d && typeof d === "object") for (const o of Array.isArray(d.v) ? d.v : [d]) if (o && typeof o === "object") op(o);
    } else if (m.type === "full_chat_message") {
      const msg = p.message, id = String(msg?.id || ""), t = textOf(msg).trim();
      if (msg?.author?.role === "assistant" && t && (msg.status || "finished_successfully") === "finished_successfully" && !given.has(id)) { given.add(id); onLine("agent", t, true); }
    } else if (m.type === "conversation_update") {
      if (p.conversation_id) chatId = String(p.conversation_id);
      if (p.parent_message_id) parent = String(p.parent_message_id);
    } else if (m.type === "usage_update") {
      const n = usedUp(p);
      if (n != null) dropped("limit", n || "ChatGPT's live voice is used up on this account for now.");
    } else if (m.type === "error") {
      dropped(String(p.code || m.code || "").includes("limit") ? "limit" : "dropped", String(p.message || "").trim());
    } else if (m.type === "goodbye" || m.type === "close_request") dropped("closed", "");
  };

  const shut = () => {
    try { dc?.close(); } catch { /* gone */ }
    try { pc?.close(); } catch { /* gone */ }
    pc = dc = null;
    audio.srcObject = null;
    inMeter = null;
  };
  /** The call's chat leaves the ChatGPT history (after a result that is still on its way in). */
  const release = (id) => { if (id) telling.catch(() => {}).then(() => api.post("/api/agent/call/end", { id }).catch(() => {})); };

  const connect = async (mine_) => {
    const is = () => !over && mine_ === turn;
    if (!mic && local("afh-call-bench")) mic = actx?.createMediaStreamDestination().stream || null; // a test bench without a microphone: silence goes up
    if (!mic) {
      try { mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: false }); }
      catch { throw new Error("The microphone isn't allowed. Allow it for AFH in Windows Settings → Privacy → Microphone."); }
      if (!is()) return;
      outMeter = meterOf(mic);
    }
    const conn = pc = new RTCPeerConnection({ bundlePolicy: "max-bundle" });
    const chan = dc = conn.createDataChannel("", { negotiated: true, id: 0 });
    chan.onopen = track;
    chan.onmessage = (e) => { if (typeof e.data === "string" && conn === pc) onFrame(e.data); };
    conn.addTransceiver(mic.getAudioTracks()[0], { direction: "sendrecv", streams: [mic] });
    conn.addTransceiver("video", { direction: "sendonly" });
    conn.ontrack = (e) => {
      if (conn !== pc || e.track.kind !== "audio") return;
      const stream = e.streams[0] || new MediaStream([e.track]);
      audio.srcObject = stream;
      audio.play().catch(() => {});
      inMeter = meterOf(stream);
    };
    let lost = 0;
    conn.onconnectionstatechange = () => {
      if (conn !== pc || over) return;
      const s = conn.connectionState;
      if (s === "connected") { clearTimeout(lost); lost = 0; }
      else if ((s === "failed" || s === "disconnected") && !lost) lost = setTimeout(() => conn === pc && dropped("dropped", ""), s === "failed" ? 1000 : 8000); // a short gap heals by itself
    };
    await conn.setLocalDescription(await conn.createOffer());
    // this computer's own addresses are found in a moment; the offer goes out with them
    await new Promise((done) => {
      if (conn.iceGatheringState === "complete") return done();
      const t = setTimeout(done, 900);
      conn.onicegatheringstatechange = () => { if (conn.iceGatheringState === "complete") { clearTimeout(t); done(); } };
    });
    if (!is()) return;
    // a call that is already on (its connection dropped, or another voice was picked) goes on in the same chat
    const got = await api.post("/api/agent/call/start", {
      sdp: conn.localDescription.sdp, voice: local("afh-agent-voice"), locale: navigator.language || "en-US",
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC", offset: new Date().getTimezoneOffset(),
      ...(call ? { again: call, chat: chatId, parent } : {}),
    });
    if (!is() || conn !== pc) { release(got?.id); return; }
    call = got.id; chatId = got.chat; parent = got.parent;
    voiceBtn.querySelector("em").textContent = cap(got.voice);
    await conn.setRemoteDescription({ type: "answer", sdp: got.sdp });
  };

  const goLive = () => {
    if (over) return;
    stopRing();
    phase = "live"; sub = "listening"; connectedAt = connectedAt || Date.now();
    if (actx) { const t = actx.currentTime; tone([660], t + 0.02, 0.14, 0.05); tone([880], t + 0.17, 0.22, 0.05); }
    if (body && moving) { body.joy(900); }
    view.classList.add("picked");
    setTimeout(() => view.classList.remove("picked"), 900);
    clearInterval(tick);
    tick = setInterval(paint, 1000);
    clearInterval(keepTimer);
    keepTimer = setInterval(() => keep(), 2000);
    if (!raf) raf = requestAnimationFrame(frame);
    paint();
    const bench = local("afh-call-bench");
    if (bench.length > 1 && !benched) { // the test bench says a request and the voice's "On it" (no microphone there)
      benched = true;
      setTimeout(() => { onLine("user", bench, true); onLine("agent", /[؀-ۿ]/.test(bench) ? "حاضر، ثواني وأقولك." : "On it, one moment.", true); }, 1500);
    }
  };

  /** Rings (again): the first time with the tone, after a drop or a new voice quietly. */
  const dial = async (quiet = false) => {
    const mine_ = ++turn;
    const at = Date.now();
    phase = quiet && connectedAt ? "live" : "ringing";
    if (quiet) setNote("Connecting again…");
    paint();
    try {
      await connect(mine_);
      if (over || mine_ !== turn) return;
      // a call that is answered before it rang once does not feel like a call
      const wait = quiet ? 0 : Math.max(0, 1900 - (Date.now() - at));
      setTimeout(() => { if (!over && mine_ === turn) { setNote(""); goLive(); } }, wait);
    } catch (e) {
      if (over || mine_ !== turn) return;
      shut();
      if (e.message && /over|That call/.test(e.message) && call) { call = null; dial(quiet); return; } // the computer forgot the call (it was restarted): a new one
      finish(e.message || "The call couldn't be made.", true);
    }
  };

  /** The live voice stopped by itself: the connection is made again a few times, then the call ends with the reason. */
  function dropped(why, words) {
    if (over) return;
    shut();
    if (why === "dropped" && drops++ < 3) { dial(true); return; }
    finish(words || (why === "limit" ? "ChatGPT's live voice is used up on this account for now." : why === "closed" ? "" : "The connection to the live voice was lost."), why !== "closed");
  }

  // ---- real work: what you asked goes to Rafiq himself, his answer comes back into the call ----
  async function handOff() {
    const ask = mine;
    if (ask == null) return;
    mine = null;
    if (task) { api.post("/api/agent/chat/send", { text: ask, voice: true }).catch(() => {}); return; } // he is already on something: this joins it
    const j = ++job;
    task = true; fresh = false;
    paint();
    const is = () => !over && j === job;
    let result = "";
    try {
      await keep(true);
      const sent = await api.post("/api/agent/chat/send", { text: ask, voice: true });
      if (sent?.messages) host.chat(sent);
      let all = sent?.messages || [];
      const mineAt = (list) => { for (let i = list.length - 1; i >= 0; i--) if (list[i].role === "user" && String(list[i].text || "").trim() === ask.trim()) return i; return -1; };
      const after = all[mineAt(all)]?.id || all[all.length - 1]?.id || "";
      let idle = 0, started = false, asked = false, failed = "";
      const since = Date.now();
      for (;;) {
        await new Promise((d) => setTimeout(d, 600));
        if (!is()) return;
        let c;
        try { c = await api.get("/api/agent/chat"); } catch { continue; }
        if (!is()) return;
        if (c?.messages) { host.chat(c); all = c.messages; }
        const busy = c?.state === "working" || c?.state === "waiting";
        if (c?.state === "waiting" && !asked) {
          // he asks something only the chat can answer (a choice, a yes or no to a step)
          asked = true;
          tell(`[Result] ${name} needs my answer in the chat before it can go on. Tell me that in one sentence.`);
          setNote(`${name} needs your answer in the chat.`);
        }
        failed = String(all[all.length - 1]?.error || "");
        if (busy) { started = true; idle = 0; } else if (++idle >= (started ? 2 : 14)) break;
        if (!started && Date.now() - since > 25000) break;
      }
      const from = all.findIndex((m) => m.id === after);
      const words = all.slice(from + 1).filter((m) => m.role === "agent" && String(m.text || "").trim() && !m.live).map((m) => String(m.text).trim());
      result = words.length ? words[words.length - 1] : failed || `${name} didn't answer. Say it again.`;
    } catch (e) {
      if (!is()) return;
      result = e.message || String(e);
    }
    if (!is()) return;
    let words = plain(result);
    if (words.length > 1600) words = words.slice(0, 1600) + "…";
    task = false; fresh = true;
    line(himEl, words);
    setNote("");
    if (body && moving) body.joy(900);
    paint();
    tell(`[Result] ${words}`);
  }
  /** A written message into the call's chat: the voice knows it from its next turn on. One at a time, in order. */
  function tell(text) {
    telling = telling.catch(() => {}).then(async () => {
      if (over || !call) return;
      const got = await api.post("/api/agent/call/tell", { id: call, text, chat: chatId, parent });
      if (got?.parent) parent = got.parent;
      if (!over && sub === "thinking") { sub = "listening"; paint(); }
    });
    return telling.catch(() => {});
  }

  // ---- the keys ----
  const mute = (on) => {
    muted = on;
    for (const t of mic?.getAudioTracks() || []) t.enabled = !on;
    track();
    paint();
  };
  muteBtn.addEventListener("click", () => phase === "live" && mute(!muted));
  endBtn.addEventListener("click", () => finish("", false));
  const pickVoice = async () => {
    if (!voices.hidden) { voices.hidden = true; return; }
    let list = [];
    try { list = (await api.get(`/api/agent/call?lang=${encodeURIComponent((navigator.language || "en").split("-")[0])}`))?.voices || []; } catch { /* below */ }
    if (over) return;
    if (!list.length) { toast("ChatGPT didn't give its voices. Try again in a moment.", "err", 4000); return; }
    const now = local("afh-agent-voice") || voiceBtn.querySelector("em").textContent.toLowerCase();
    voices.replaceChildren(
      el("p", "The voices of your ChatGPT account. The call connects again with the one you pick."),
      el("div.rc-chips", ...list.map((v, i) => el(`button${v === now || (!now && i === 0) ? ".on" : ""}`, { type: "button", on: { click: () => {
        voices.hidden = true;
        if (v === now) return;
        local("afh-agent-voice", v);
        shut();
        dial(true);
      } } }, el("span", { html: IC.voice }), cap(v)))));
    voices.hidden = false;
  };
  voiceBtn.addEventListener("click", () => phase === "live" && !task && pickVoice());
  sideBtn.addEventListener("click", () => {
    if (phase !== "live") return;
    if (!task) { pickVoice(); return; }
    job++; task = false; // stop what he is doing: the call goes on
    api.post("/api/agent/chat/stop", {}).catch(() => {});
    paint();
  });
  const onKey = (e) => {
    if (e.key !== "Escape") return;
    e.stopImmediatePropagation();
    if (!voices.hidden) voices.hidden = true; else finish("", false);
  };
  window.addEventListener("keydown", onKey, true);

  /** Hangs up: the connection closes, the microphone is let go, what was said is kept, and the screen leaves. */
  function finish(words, failed) {
    if (over) return;
    over = true;
    turn++; job++;
    stopRing();
    clearInterval(tick); clearInterval(keepTimer);
    cancelAnimationFrame(raf);
    const lasted = connectedAt ? (Date.now() - connectedAt) / 1000 : 0;
    if (mine != null) callSaid("user", mine);
    const old = call;
    call = null;
    shut();
    for (const t of mic?.getTracks() || []) t.stop();
    mic = null;
    release(old);
    task = false;
    keep(true).finally(() => host.done?.());
    if (actx) { const t = actx.currentTime; tone([520], t + 0.02, 0.16, 0.045); tone([390], t + 0.2, 0.3, 0.045); }
    phase = "ended";
    setNote("");
    paint();
    status.replaceChildren(el("span", connectedAt ? `Call ended · ${clock(lasted)}` : failed ? "The call didn't go through" : "Cancelled"));
    if (words) setNote(words);
    if (body) { body.talk(false); body.state(failed ? "asleep" : "awake"); }
    view.classList.add("bye");
    setTimeout(() => {
      window.removeEventListener("keydown", onKey, true);
      view.classList.remove("on");
      setTimeout(() => { body?.destroy(); body = null; view.remove(); try { actx?.close(); } catch { /* closed */ } open = null; }, 460);
    }, words ? 3600 : 1100);
  }

  paint();
  startRing();
  dial();
  open = { end: () => finish("", false) };
  return open;
}
