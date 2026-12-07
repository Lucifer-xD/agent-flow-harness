// Voice typing, one recorder for every message box (a thread's and the agent's): click the mic and speak, click again
// and the words are written down by /api/transcribe (ChatGPT's own dictation when ChatGPT (chat) is signed in, else a
// Whisper endpoint) and handed to onText. The button carries .rec while it listens and .busy while the words come back.
import { api } from "./api.js";
import { toast } from "./ui.js";

const IDLE = "Speak — your words are typed here";
const live = new WeakMap();

export async function dictate(btn, onText) {
  const cur = live.get(btn);
  if (cur) return cur.stop();
  if (btn.classList.contains("busy")) return;
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch {
    return toast("AFH can't use the microphone — check Windows Settings → Privacy → Microphone", "err", 5000);
  }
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
      onText(text);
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
