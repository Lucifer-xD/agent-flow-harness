// The hidden claude.ai page's side of Claude's dictation (see claude-voice.js). It runs on
// https://claude.ai/api/organizations, says which organization the sign-in belongs to, and opens claude.ai's own
// speech-to-text stream from this page when the AFH window starts dictating: 16 kHz mono PCM in, the words so far out.
"use strict";

const { ipcRenderer } = require("electron");

const STREAM = "wss://claude.ai/api/ws/speech_to_text/voice_stream";

function report() {
  const title = document.title || "";
  if (/just a moment|attention required/i.test(title) || document.querySelector("#challenge-form, #cf-challenge-running, .cf-turnstile")) {
    // Cloudflare is checking the browser; a passed check reloads this page (and this script) by itself
    setTimeout(() => ipcRenderer.send("cv:page", { status: 403 }), 9000);
    return;
  }
  let orgs = null;
  try {
    orgs = JSON.parse(document.body ? document.body.innerText : "");
  } catch {}
  if (!Array.isArray(orgs) || !orgs.length) return ipcRenderer.send("cv:page", { status: 401 });
  const active = (document.cookie.match(/(?:^|;\s*)lastActiveOrg=([^;]+)/) || [])[1];
  const chat = orgs.find((o) => o && o.uuid === active) || orgs.find((o) => (o.capabilities || []).includes("chat")) || orgs[0];
  ipcRenderer.send("cv:page", { status: 200, org: String(chat.uuid || "") });
}
window.addEventListener("DOMContentLoaded", report);

let ws = null;
let queue = [];
let full = "";
let afterEndpoint = false;
let alive = null;
let closing = null;
let ended = true;

function emit(ev) {
  ipcRenderer.send("cv:event", ev);
}

function end(extra) {
  if (ended) return;
  ended = true;
  clearInterval(alive);
  clearTimeout(closing);
  try {
    if (ws && ws.readyState <= 1) ws.close();
  } catch {}
  ws = null;
  queue = [];
  emit({ type: "end", text: full, ...(extra || {}) });
}

ipcRenderer.on("cv:start", (_e, opts) => {
  if (ws) end({ cancelled: true });
  const p = new URLSearchParams({
    encoding: "linear16",
    sample_rate: "16000",
    channels: "1",
    endpointing_ms: "300",
    utterance_end_ms: "1000",
    language: String(opts.language || "en-US"),
    use_conversation_engine: "true",
    stt_provider: "deepgram-nova3",
    keepalive_ack: "true",
    client_platform: "web_claude_ai",
    organization_uuid: String(opts.org || ""),
  });
  full = "";
  afterEndpoint = false;
  ended = false;
  queue = [];
  const sock = new WebSocket(`${STREAM}?${p}`);
  ws = sock;
  sock.binaryType = "arraybuffer";
  sock.onopen = () => {
    if (ws !== sock) return;
    sock.send(JSON.stringify({ type: "KeepAlive" }));
    for (const b of queue) sock.send(b);
    queue = [];
    alive = setInterval(() => {
      if (sock.readyState === 1) sock.send(JSON.stringify({ type: "KeepAlive" }));
    }, 5000);
    emit({ type: "open" });
  };
  sock.onmessage = (m) => {
    if (ws !== sock || typeof m.data !== "string") return;
    let msg;
    try {
      msg = JSON.parse(m.data);
    } catch {
      return;
    }
    if (msg.type === "TranscriptText") {
      const d = String(msg.data || "");
      // the text usually grows from the start of the dictation; if a new sentence comes on its own, keep the old one
      if (afterEndpoint && full && !d.startsWith(full.slice(0, Math.min(full.length, 12)))) full = `${full} ${d}`.trim();
      else full = d;
      afterEndpoint = false;
      emit({ type: "text", text: full });
    } else if (msg.type === "TranscriptEndpoint") {
      afterEndpoint = true;
    } else if (msg.type === "TranscriptStreamEnd") {
      end({ outcome: String(msg.outcome || "") });
    } else if (msg.type === "Error" || msg.type === "error") {
      emit({ type: "error", reason: String(msg.message || msg.error || "Claude's dictation stopped") });
      end();
    }
  };
  sock.onerror = () => {
    if (ws !== sock) return;
    emit({ type: "error", reason: "Couldn't reach Claude's dictation" });
  };
  sock.onclose = (e) => {
    if (ws !== sock) return;
    if (!ended && e.code !== 1000 && !full) emit({ type: "error", reason: e.code === 1008 || e.code === 4001 || e.code === 4003 ? "signed-out" : `closed ${e.code}` });
    end();
  };
});

ipcRenderer.on("cv:chunk", (_e, buf) => {
  if (!ws || ended) return;
  const b = buf instanceof ArrayBuffer ? buf : buf && buf.buffer ? buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) : null;
  if (!b) return;
  if (ws.readyState === 1) ws.send(b);
  else if (ws.readyState === 0 && queue.length < 400) queue.push(b);
});

ipcRenderer.on("cv:stop", (_e, cancel) => {
  if (!ws || ended) return;
  if (cancel) return end({ cancelled: true });
  try {
    if (ws.readyState === 1) ws.send(JSON.stringify({ type: "CloseStream" }));
  } catch {}
  closing = setTimeout(() => end(), 4000); // the last words, then the stream ends by itself; don't wait forever
});
