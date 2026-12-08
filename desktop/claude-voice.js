// Claude's own dictation for AFH's voice notes: the same live speech-to-text that claude.ai's mic button uses,
// with the user's own claude.ai sign-in. claude.ai is behind Cloudflare and refuses anything that is not a real
// browser, so nothing here talks to it from Node: a hidden window of AFH's browser profile (the built-in
// browser's partition, so a sign-in there counts here too) sits on a claude.ai page, and its preload
// (claude-voice-preload.js) opens the stream from that page as claude.ai itself would. The AFH window sends the
// microphone as 16 kHz PCM over IPC; the words come back live, the whole text so far each time.
// The user signs in themselves, in a window of their own; AFH never sees the password or the cookie values.
"use strict";

const path = require("path");
const { BrowserWindow, ipcMain, session } = require("electron");

const PARTITION = "persist:afh-browser";
const HOME = "https://claude.ai";
const PAGE = `${HOME}/api/organizations`; // a tiny same-origin page that also names the user's organization
const LOGIN = `${HOME}/login`;

let parentOf = () => null;
let hidden = null; // the window that holds the stream
let loading = null; // its load in progress: a promise of {ok, org} or {ok:false, reason}
let owner = null; // the webContents that started the current dictation (gets the words)
let signing = null; // the sign-in window, while it is open

const jar = () => session.fromPartition(PARTITION);

async function signedIn() {
  const got = await jar().cookies.get({ url: HOME, name: "sessionKey" });
  return got.length > 0;
}

function load() {
  if (hidden && !hidden.isDestroyed() && loading) return loading;
  if (!hidden || hidden.isDestroyed()) {
    hidden = new BrowserWindow({
      show: false,
      width: 480,
      height: 640,
      title: "Claude voice",
      webPreferences: {
        partition: PARTITION,
        preload: path.join(__dirname, "claude-voice-preload.js"),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        backgroundThrottling: false, // it streams while the window stays hidden
      },
    });
    hidden.on("closed", () => {
      hidden = null;
      loading = null;
    });
  }
  const wc = hidden.webContents;
  loading = new Promise((resolve) => {
    const done = (v) => {
      clearTimeout(timer);
      ipcMain.removeListener("cv:page", onPage);
      resolve(v);
    };
    const onPage = (event, info) => {
      if (event.sender !== wc) return;
      if (info && info.org) done({ ok: true, org: info.org });
      else done({ ok: false, reason: info && info.status === 403 ? "check" : "signed-out" });
    };
    const timer = setTimeout(() => done({ ok: false, reason: "timeout" }), 25000);
    ipcMain.on("cv:page", onPage);
    wc.loadURL(PAGE).catch(() => done({ ok: false, reason: "offline" }));
  }).then((v) => {
    if (!v.ok) loading = null; // try again next time
    return v;
  });
  return loading;
}

/** A visible claude.ai window: the user signs in (or passes Cloudflare's check) themselves; resolves when signed in. */
function openSignIn(reason) {
  if (signing && !signing.isDestroyed()) {
    signing.focus();
    return signing.result;
  }
  const parent = parentOf();
  const w = new BrowserWindow({
    parent: parent && !parent.isDestroyed() ? parent : undefined,
    width: 520,
    height: 720,
    title: "Sign in to Claude — for voice notes",
    autoHideMenuBar: true,
    webPreferences: { partition: PARTITION, contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  signing = w;
  w.webContents.setWindowOpenHandler(({ url }) => {
    // Sign-in pop-ups (Google, Apple) stay in this profile so their cookies land in the same place
    try {
      if (new URL(url).protocol === "https:") w.loadURL(url);
    } catch {}
    return { action: "deny" };
  });
  w.result = new Promise((resolve) => {
    let finished = false;
    const finish = (ok) => {
      if (finished) return;
      finished = true;
      clearInterval(poll);
      signing = null;
      if (!w.isDestroyed()) w.close();
      if (ok) {
        loading = null; // the hidden page reloads with the new sign-in
        if (hidden && !hidden.isDestroyed()) hidden.destroy();
      }
      resolve(ok);
    };
    const poll = setInterval(async () => {
      if (w.isDestroyed()) return finish(false);
      const url = w.webContents.getURL();
      if (!url.startsWith(HOME) || /\/(login|magic-link|onboarding)/.test(url)) return;
      if (await signedIn()) finish(true);
    }, 1200);
    w.on("closed", () => finish(false));
  });
  w.loadURL(reason === "check" ? `${HOME}/new` : LOGIN);
  return w.result;
}

function register(getParent) {
  parentOf = getParent;

  ipcMain.handle("afh:cv:state", async () => ({ signedIn: await signedIn() }));

  ipcMain.handle("afh:cv:sign-in", async () => ({ signedIn: await openSignIn("") }));

  ipcMain.handle("afh:cv:sign-out", async () => {
    // only the claude.ai sign-in leaves this profile; every other site in AFH's browser stays signed in
    const s = jar();
    for (const c of await s.cookies.get({ domain: "claude.ai" })) {
      const host = c.domain.replace(/^\./, "");
      await s.cookies.remove(`https://${host}${c.path || "/"}`, c.name).catch(() => {});
    }
    if (hidden && !hidden.isDestroyed()) hidden.destroy();
    return { signedIn: false };
  });

  ipcMain.handle("afh:cv:start", async (event, opts) => {
    if (!(await signedIn())) return { ok: false, reason: "signed-out" };
    let page = await load();
    if (!page.ok && page.reason === "check") {
      // Cloudflare wants to look at the browser once: the user passes it in a visible window, then we go on
      if (await openSignIn("check")) page = await load();
    }
    if (!page.ok) return page;
    owner = event.sender;
    const lang = String((opts && opts.language) || "en-US").slice(0, 12);
    hidden.webContents.send("cv:start", { org: page.org, language: lang });
    return { ok: true };
  });

  ipcMain.on("afh:cv:chunk", (event, buf) => {
    if (event.sender !== owner || !hidden || hidden.isDestroyed()) return;
    hidden.webContents.send("cv:chunk", buf);
  });

  ipcMain.handle("afh:cv:stop", async (event, cancel) => {
    if (event.sender !== owner || !hidden || hidden.isDestroyed()) return { ok: false };
    hidden.webContents.send("cv:stop", !!cancel);
    return { ok: true };
  });

  // the hidden page's stream events, passed on to the window that is dictating
  ipcMain.on("cv:event", (event, ev) => {
    if (!hidden || event.sender !== hidden.webContents) return;
    if (owner && !owner.isDestroyed()) owner.send("afh:cv:event", ev);
    if (ev && (ev.type === "end" || ev.type === "error")) owner = null;
  });
}

module.exports = { register };
