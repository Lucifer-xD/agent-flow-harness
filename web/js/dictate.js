// Voice typing, one recorder for every message box (a thread's and the agent's): click the mic and speak, click again.
// In the desktop app, with claude.ai signed in for voice notes (Settings → Voice), Claude's own dictation writes the
// words live while you talk: the mic streams 16 kHz PCM to a hidden claude.ai page (desktop/claude-voice.js) and the
// text so far comes back as you speak. Otherwise the recording goes to /api/transcribe when you stop (ChatGPT's own
// dictation when ChatGPT (chat) is signed in, else a Whisper endpoint).
// onText(text, done) gets the whole dictated text each time it grows; done is true once, at the end.
// The button carries .rec while it listens and .busy while the words come back.
import { api } from "./api.js";
import { toast } from "./ui.js";

const IDLE = "Speak — your words are typed here";
const live = new WeakMap();
const cv = () => window.afh?.claudeVoice;

/** Claude for this dictation? Signed in on this computer, and not switched off in Settings → Voice. */
async function useClaude(voice) {
  if (!cv() || voice.claude === false) return false;
  try {
    return !!(await cv().state()).signedIn;
  } catch {
    return false;
  }
}

/** The spoken language for Claude's dictation: the Voice setting, else the app's own language. */
function language(voice) {
  const l = String(voice.language || "").trim();
  if (l) return l === "en" ? "en-US" : l;
  return document.documentElement.lang === "ar" ? "ar" : "en-US";
}

async function mic() {
  try {
    return await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
  } catch {
    toast("AFH can't use the microphone — check Windows Settings → Privacy → Microphone", "err", 5000);
    return null;
  }
}

export async function dictate(btn, onText) {
  const cur = live.get(btn);
  if (cur) return cur.stop();
  if (btn.classList.contains("busy")) return;
  let voice = {};
  try {
    voice = (await api.get("/api/settings")).voice || {};
  } catch {}
  if (await useClaude(voice)) {
    const went = await withClaude(btn, onText, voice);
    if (went) return;
  }
  return recordWhole(btn, onText);
}

/** Claude's dictation: the words appear while you talk. False when it can't start (then the other way is used). */
async function withClaude(btn, onText, voice) {
  const stream = await mic();
  if (!stream) return true;
  btn.classList.add("busy");
  const ctx = new AudioContext({ sampleRate: 16000 });
  const src = ctx.createMediaStreamSource(stream);
  const proc = ctx.createScriptProcessor(2048, 1, 1);
  let held = []; // what was said while the stream was still opening
  let open = false;
  proc.onaudioprocess = (e) => {
    const f = e.inputBuffer.getChannelData(0);
    const pcm = new Int16Array(f.length);
    for (let i = 0; i < f.length; i++) pcm[i] = Math.max(-32768, Math.min(32767, Math.round(f[i] * 32767)));
    if (open) cv().chunk(pcm.buffer);
    else if (held.length < 120) held.push(pcm.buffer);
  };
  src.connect(proc);
  proc.connect(ctx.destination); // silent: nothing is copied to the output, but the node only runs when connected
  const quiet = () => {
    try {
      proc.disconnect();
      src.disconnect();
    } catch {}
    stream.getTracks().forEach((t) => t.stop());
    ctx.close().catch(() => {});
  };

  let started;
  try {
    started = await cv().start(language(voice));
  } catch (err) {
    started = { ok: false, reason: String(err?.message || err) };
  }
  btn.classList.remove("busy");
  if (!started?.ok) {
    quiet();
    const why = started?.reason === "signed-out" ? "Claude's sign-in for voice notes ended — sign in again in Settings → Voice"
      : started?.reason === "check" ? "claude.ai wants to check the browser first — try again after the check"
      : "Claude's dictation didn't start";
    toast(`${why}. Using the other dictation this time.`, "info", 6000);
    return false;
  }
  open = true;
  for (const b of held) cv().chunk(b);
  held = [];

  let last = "";
  let finished = false;
  const off = cv().onEvent((ev) => {
    if (!ev || finished) return;
    if (ev.type === "text") {
      last = String(ev.text || "");
      if (last) onText(last, false);
    } else if (ev.type === "error") {
      if (ev.reason === "signed-out") toast("Claude's sign-in for voice notes ended — sign in again in Settings → Voice", "err", 7000);
      else if (!last) toast(ev.reason || "Claude's dictation stopped", "err", 6000);
    } else if (ev.type === "end") {
      done(String(ev.text || last), !!ev.cancelled);
    }
  });
  const done = (text, cancelled) => {
    if (finished) return;
    finished = true;
    off();
    quiet();
    live.delete(btn);
    btn.classList.remove("rec", "busy");
    btn.title = IDLE;
    if (cancelled) return;
    if (text) onText(text, true);
    else toast("Didn't catch any words — try again", "info");
  };
  live.set(btn, {
    stop: () => {
      // the mic stops now; the last words still come back, then the stream ends
      quiet();
      btn.classList.remove("rec");
      btn.classList.add("busy");
      cv().stop(false);
      setTimeout(() => done(last, false), 6000);
    },
  });
  btn.classList.add("rec");
  btn.title = "Stop — Claude is writing it down";
  return true;
}

/** Record the whole thing, then have it written down when you stop. */
async function recordWhole(btn, onText) {
  const stream = await mic();
  if (!stream) return;
  const type = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg"].find((t) => window.MediaRecorder?.isTypeSupported(t)) || "";
  const rec = new MediaRecorder(stream, type ? { mimeType: type } : {});
  const chunks = [];
  const started = Date.now();
  rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  rec.onstop = async () => {
    stream.getTracks().forEach((t) => t.stop());
    live.delete(btn);
    btn.classList.remove("rec");
    btn.title = IDLE;
    if (Date.now() - started < 600) return;
    btn.classList.add("busy");
    try {
      const { text } = await api.raw("/api/transcribe", new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
      if (!text) return toast("Didn't catch any words — try again", "info");
      onText(text, true);
    } catch (err) {
      toast(err.message, "err", 6000);
    } finally {
      btn.classList.remove("busy");
    }
  };
  live.set(btn, rec);
  rec.start();
  btn.classList.add("rec");
  btn.title = "Stop and write it down";
}

/** What was already in a box, with the new words after it. */
export const addWords = (cur, text) => (cur.trim() ? `${cur.replace(/\s*$/, "")} ${text}` : text);

/**
 * For a message box: onText for dictate() that keeps what was in the box before the dictation began and puts the
 * dictated words after it, growing live. get/set read and write the box.
 */
export function intoBox(get, set) {
  let before = null;
  return (text, done) => {
    if (before === null) before = get();
    set(addWords(before, text));
    if (done) before = null;
  };
}
