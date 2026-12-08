// Preload for the AFH window. Runs sandboxed with context isolation: the page only
// ever sees the `window.afh` object built here, never Node or Electron internals.
"use strict";

const { contextBridge, ipcRenderer, webUtils } = require("electron");

const EVENT_CHANNEL = "afh:event";

// Fetched once, synchronously, so `window.afh.version` is a plain string (not a promise).
const info = ipcRenderer.sendSync("afh:info") || {};

contextBridge.exposeInMainWorld("afh", {
  version: String(info.version || ""),
  platform: String(info.platform || process.platform || ""),

  /** Native folder picker. Resolves to the chosen path, or null when cancelled. */
  pickFolder: () => ipcRenderer.invoke("afh:pick-folder"),

  /** Native multi-select file picker. Resolves to an array of paths (empty when cancelled). */
  pickFiles: () => ipcRenderer.invoke("afh:pick-files"),

  /** The path on disk of a dropped File ("" for things with no file behind them, like a pasted image). */
  pathForFile: (file) => {
    try {
      return webUtils.getPathForFile(file) || "";
    } catch {
      return "";
    }
  },

  /** The afh://plugin/<id> or afh://connector/<id> link that opened the app, once ({ kind, id } or null). */
  takeLink: () => ipcRenderer.invoke("afh:link:take"),

  /** Opens an http(s) URL in the user's default browser. Other schemes are rejected. */
  openExternal: (url) => ipcRenderer.invoke("afh:open-external", String(url)),

  /** The Agent page's "Stay awake" switch: start with the computer, in the tray, and keep running when the window closes. */
  agentAwake: {
    get: () => ipcRenderer.invoke("afh:agent-awake:get"),
    set: (on) => ipcRenderer.invoke("afh:agent-awake:set", !!on),
  },

  /** App updates (see main.js): state(), check(), download(), install() → restarts into the new version. */
  updates: {
    state: () => ipcRenderer.invoke("afh:update:state"),
    check: () => ipcRenderer.invoke("afh:update:check"),
    download: () => ipcRenderer.invoke("afh:update:download"),
    install: () => ipcRenderer.invoke("afh:update:install"),
  },

  /**
   * The built-in browser panel (see browser-main.js). `id` is a <webview>'s getWebContentsId().
   * attach(id) connects the DevTools Protocol, send(id, method, params) runs a command, shot(id, width)
   * resolves to { data (base64 JPEG), width, height } in CSS pixels, and onEvent(cb) gets
   * { id, method, params } protocol events, { id, detached } and { id, newTab: url }.
   */
  /**
   * Claude's own dictation for voice notes (see claude-voice.js): sign in to claude.ai once in a window of
   * its own, then start(), send 16 kHz mono PCM16 with chunk(), and stop(). onEvent gets
   * { type: "text", text } with the whole text so far, then { type: "end", text } (or { type: "error", reason }).
   */
  claudeVoice: {
    state: () => ipcRenderer.invoke("afh:cv:state"),
    signIn: () => ipcRenderer.invoke("afh:cv:sign-in"),
    signOut: () => ipcRenderer.invoke("afh:cv:sign-out"),
    start: (language) => ipcRenderer.invoke("afh:cv:start", { language: String(language || "") }),
    chunk: (buf) => ipcRenderer.send("afh:cv:chunk", buf),
    stop: (cancel) => ipcRenderer.invoke("afh:cv:stop", !!cancel),
    onEvent: (cb) => {
      if (typeof cb !== "function") return () => {};
      const handler = (_event, ev) => cb(ev);
      ipcRenderer.on("afh:cv:event", handler);
      return () => ipcRenderer.removeListener("afh:cv:event", handler);
    },
  },
  browser: {
    partition: "persist:afh-browser",
    attach: (id) => ipcRenderer.invoke("afh:browser:attach", Number(id)),
    send: (id, method, params) => ipcRenderer.invoke("afh:browser:send", Number(id), String(method), params || {}),
    shot: (id, width) => ipcRenderer.invoke("afh:browser:shot", Number(id), Number(width) || 0),
    detach: (id) => ipcRenderer.invoke("afh:browser:detach", Number(id)),
    onEvent: (cb) => {
      if (typeof cb !== "function") return () => {};
      const handler = (_event, payload) => {
        try {
          cb(payload);
        } catch (err) {
          console.error("[afh] browser event callback failed", err);
        }
      };
      ipcRenderer.on("afh:browser:event", handler);
      return () => ipcRenderer.removeListener("afh:browser:event", handler);
    },
  },

  window: {
    minimize: () => ipcRenderer.invoke("afh:window:minimize"),
    maximize: () => ipcRenderer.invoke("afh:window:maximize"),
    close: () => ipcRenderer.invoke("afh:window:close"),
    isMaximized: () => ipcRenderer.invoke("afh:window:is-maximized"),
    /**
     * Re-tint the native window-control overlay (Windows/Linux) to match the page theme.
     * `color` / `symbolColor` are hex strings (#rgb, #rrggbb, #rrggbbaa); the height is fixed
     * at 38px by the main process. Resolves to true when applied, false when unsupported.
     */
    setTitleBarOverlay: (opts) => {
      const o = opts && typeof opts === "object" ? opts : {};
      return ipcRenderer.invoke("afh:window:set-title-bar-overlay", {
        color: o.color == null ? undefined : String(o.color),
        symbolColor: o.symbolColor == null ? undefined : String(o.symbolColor),
      });
    },
  },

  /**
   * Subscribe to main-process events such as `{ type: "maximized", value: true }`.
   * Returns an unsubscribe function.
   */
  onEvent: (cb) => {
    if (typeof cb !== "function") return () => {};
    const handler = (_event, payload) => {
      try {
        cb(payload);
      } catch (err) {
        console.error("[afh] onEvent callback failed", err);
      }
    };
    ipcRenderer.on(EVENT_CHANNEL, handler);
    return () => ipcRenderer.removeListener(EVENT_CHANNEL, handler);
  },
});
