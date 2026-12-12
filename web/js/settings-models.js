// Settings → Models & accounts. An overview (default model, your providers, the rules for several
// accounts), a page per provider (Accounts · Models · Connection) and one Connect dialog for every
// way in: sign in with a plan, paste an API key, models on this computer, or a custom endpoint.

import { api, native } from "./api.js";
import { modelFacts, modelPicker, providerMark } from "./model-picker.js";
import { familyLogo, modelLogo, providerLogo } from "./provider-logos.js";
import { confirmDialog, copyText, el, fmtTokens, ico, icon, modal, modalityBadges, popover, toast, toggle } from "./ui.js";

const field = (label, input, help) => el("div.field", el("label", label), input, help ? el("div.help", help) : null);

export const SIGN_INS = [
  { method: "claude-code", provider: "claude-code", name: "Claude subscription", sub: "Your Pro or Max plan through the official Claude Code on this computer. You sign in in Claude Code's own window; AFH never sees the sign-in", icon: "sparkle", custom: true },
  { method: "antigravity-app", provider: "antigravity-app", name: "Antigravity app", sub: "Your Google AI plan through Google's own Antigravity on this computer. You sign in in Antigravity's window; AFH never sees the sign-in", icon: "sparkle", custom: true },
  { method: "chatgpt-plan", provider: "chatgpt-plan", name: "ChatGPT plan (official)", sub: "OpenAI's own sign-in for apps like AFH: your Go, Plus, Pro or Business plan pays. Best for Rafiq", icon: "sparkle", site: "OpenAI" },
  { method: "chatgpt", provider: "chatgpt", name: "ChatGPT (Codex)", sub: "Use your Plus, Pro or Team plan — no API key", icon: "sparkle", alt: "chatgpt-device" },
  { method: "chatgpt-web", provider: "chatgpt-chat", name: "ChatGPT (chat)", sub: "The real GPT-6 family (Astra, Sol, Terra…) from your browser login — uses your ChatGPT plan, not your Codex credits", icon: "sparkle", custom: true },
  { method: "gemini-web", provider: "gemini-chat", name: "Gemini (web)", sub: "Gemini's own chat models from your browser login (gemini.google.com); Gemini's sandbox is cut off, every step runs in AFH", icon: "globe", custom: true,
    warning: "This uses your Google login from the browser the way the Gemini website does, which Google's terms don't allow for other apps. "
      + "Google could stop it working, or limit or ban the Google account, without warning. AFH keeps it to temporary chats (nothing in your Gemini history) "
      + "and turns Gemini's own sandbox off so every step runs on your computer. Use an account you can afford to lose, if you accept that risk." },
  { method: "muse-web", provider: "muse-chat", name: "Muse (web)", sub: "Muse Spark, Meta's agent model, from your muse.ai login. Muse's own tools are cut off: it works on your computer only through AFH", icon: "sparkle", custom: true,
    warning: "This uses your muse.ai login from the browser the way the muse.ai website does, which Meta's terms may not allow for other apps. "
      + "Meta could stop it working, or limit or ban the account, without warning. AFH keeps every conversation in a side chat of its own (never your Main chat) "
      + "and joins your Muse as a device named AFH, so Muse works on your computer only through AFH. Use an account you can afford to lose, if you accept that risk." },
  { method: "copilot", provider: "github-copilot", name: "GitHub Copilot", sub: "Claude, GPT and Gemini through your Copilot plan", icon: "github", site: "GitHub" },
  { method: "xai", provider: "xai", name: "Grok (xAI)", sub: "Use your SuperGrok or X Premium+ plan — no API key", icon: "zap", site: "xAI",
    warning: "xAI lets your SuperGrok or X Premium+ plan pay only for its own Grok CLI, so AFH tells xAI it is the Grok CLI. xAI could stop this from working, or act on your account. Use it only if you accept that risk. An xAI API key has no such risk." },
  { method: "antigravity", provider: "antigravity", name: "Google Antigravity", sub: "Gemini and Claude on your Google account's Antigravity quota", icon: "globe",
    warning: "Google's terms allow Antigravity only inside Antigravity itself, and Google turns Antigravity off for accounts that use it from other apps "
      + "(OpenCode, OpenClaw, AFH), sometimes after a few messages; a second time can be permanent. Your other Google services were not reported affected. "
      + "Rafiq can use it too if you choose it for Rafiq, and an agent that works all day makes this likelier. AFH stops at once if Google turns the account off. Use an account you can afford to lose Antigravity on, "
      + "or the ChatGPT plan (official) instead." },
  { method: "openrouter", provider: "openrouter", name: "OpenRouter", sub: "Hundreds of models on one account; creates a key for you", icon: "globe" },
  { method: "minimax", provider: "minimax-coding-plan", name: "MiniMax Token Plan", sub: "MiniMax models on your Token Plan (minimax.io); the China site is under Add a provider", icon: "cpu", site: "MiniMax" },
  { method: "poe", provider: "poe", name: "Poe", sub: "GPT, Claude, Gemini, Grok and more on your Poe points; creates a key for you", icon: "bot" },
  { method: "digitalocean", provider: "digitalocean", name: "DigitalOcean", sub: "Serverless inference on your DigitalOcean account", icon: "globe" },
];
// Sign-ins that only appear inside another one's dialog, or in Add a provider.
const OTHER_SIGN_INS = [
  { method: "chatgpt-device", provider: "chatgpt", name: "ChatGPT (Codex)", site: "OpenAI" },
  { method: "minimax-cn", provider: "minimax-cn-coding-plan", name: "MiniMax Token Plan (China)", site: "MiniMax" },
];

/** Sign-in dialog: opens the provider's page (or shows GitHub's device code) and waits for it. */
/** `via`: where the sign-in runs ("/api/agent/home-login": on the machine Rafiq lives on, its page opened here). */
export async function signIn(method, { onDone, another = false, via = "/api/auth/login" } = {}) {
  const meta = [...SIGN_INS, ...OTHER_SIGN_INS].find((x) => x.method === method) || { name: method };
  if (meta.warning && !(await confirmDialog({ title: `Sign in to ${meta.name}?`, body: meta.warning, confirm: "I understand, sign in", danger: true }))) return;
  const status = el("div.signin-status", el("span.spinner"), " Starting…");
  const bodyBox = el("div.signin-body");
  let login = null;
  let timer = null;
  let finished = false;
  const dlg = modal(el("div.m-body.signin", { style: { padding: "24px" } },
    el("h2", another ? `Add another ${meta.name} account` : `Sign in to ${meta.name}`),
    another ? el("p.lead", "Pick a different account in the browser. AFH adds it to the list and keeps using the one you have now.") : null,
    bodyBox, status,
    el("div.actions", el("span", { style: { flex: 1 } }), el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Cancel"))),
  { small: true, onClose: () => { clearTimeout(timer); if (login && !finished) api.del(`${via}/${login.id}`).catch(() => {}); } });
  try {
    login = await api.post(via, { method, another });
  } catch (e) {
    status.replaceChildren(el("span.err-text", e.message));
    return;
  }
  const open = () => login.url && native.openExternal(login.url);
  const site = meta.site || meta.name;
  if (login.userCode) {
    bodyBox.replaceChildren(el("p.lead", `Enter this code on ${site} to connect your plan. You can do it on any device.`), el("div.device-code", login.userCode),
      el("button.btn.primary", { on: { click: async () => { await copyText(login.userCode); open(); } } }, ico("copy"), `Copy code & open ${site}`),
      login.url ? el("p.help", { style: { marginTop: "10px", wordBreak: "break-all" } }, login.url) : null);
    status.replaceChildren(el("span.spinner"), ` Waiting for ${site}…`);
  } else if (login.url) {
    const alt = meta.alt && [...SIGN_INS, ...OTHER_SIGN_INS].find((x) => x.method === meta.alt);
    bodyBox.replaceChildren(el("p.lead", "Finish signing in in your browser. AFH continues on its own when you are done."),
      el("button.btn", { on: { click: open } }, ico("external"), "Open the sign-in page again"),
      alt ? el("button.btn.ghost.sm", { style: { marginLeft: "8px" }, title: "For a browser on another device, or when this one can't reach AFH", on: { click: () => { dlg.close(); signIn(alt.method, { onDone }); } } }, "Use a code instead") : null);
    status.replaceChildren(el("span.spinner"), " Waiting for the browser…");
    open();
  }
  const poll = async () => {
    let v;
    try { v = await api.get(`${via}/${login.id}`); } catch { v = login; }
    if (v.status === "pending") { timer = setTimeout(poll, 1500); return; }
    finished = true;
    if (v.status === "done") {
      dlg.close();
      toast(another ? `Added ${v.account || "the account"} to ${meta.name}` : `Signed in to ${meta.name}${v.account ? ` as ${v.account}` : ""}`, "ok");
      onDone?.(v);
    } else if (v.status === "error") {
      status.replaceChildren(el("div.err-text", (v.error || "Sign-in failed").split("\n").map((line) => el("div", line))));
    }
  };
  if (login.status !== "pending") poll(); else timer = setTimeout(poll, 1500);
}

/** A sign-in that reads the browser's login (ChatGPT (chat), Gemini (web)). */
export function connectBrowserLogin(method, onDone) {
  if (method === "claude-code") return connectClaudeCode(onDone);
  if (method === "antigravity-app") return connectAntigravityApp(onDone);
  if (method === "muse-web") return connectMuseWeb(onDone);
  return method === "gemini-web" ? connectGeminiWeb(onDone) : connectChatGPTWeb(onDone);
}

/** Claude subscription: the official Claude Code on this computer, signed in by the user in Claude Code's own window.
 *  AFH only asks Claude Code whether it is installed and signed in; the sign-in itself never passes through AFH. */
export function connectClaudeCode(onDone) {
  const steps = el("div.cc-steps");
  const status = el("div.signin-status");
  const main = el("button.btn.primary", { hidden: true });
  let timer = null;
  let closed = false;
  const dlg = modal(el("div.m-body.signin", { style: { padding: "24px" } },
    el("h2", "Connect your Claude subscription"),
    el("p.lead", "AFH runs the official Claude Code program on this computer for your threads, and shows everything it writes, reads, runs and asks "
      + "right in the thread. You sign in in Claude Code's own window on Anthropic's own page: AFH never sees, keeps or passes on your sign-in, "
      + "and every message is billed to your own plan. Your other computers and servers get it too: each one uses its own Claude Code, signed in there."),
    steps, status,
    el("p.help", { style: { marginTop: "12px" } }, "Anthropic's own terms apply to your account: one person, your own plan, ordinary use. "
      + "AFH does not change Claude Code or how it signs in."),
    el("div.actions", el("span", { style: { flex: 1 } }), el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Close"), main)),
  { small: true, onClose: () => { closed = true; clearTimeout(timer); } });

  const step = (n, title, done, help) => el(`div.cc-step${done ? ".done" : ""}`,
    el("span.cc-num", done ? ico("check") : String(n)), el("div", el("b", title), help ? el("div.help", help) : null));

  const draw = (st) => {
    const installed = !!st.installed;
    const signed = installed && !!st.signedIn;
    steps.replaceChildren(
      step(1, installed ? `Claude Code ${st.version || ""} is installed`.trim() : "Install Claude Code", installed,
        installed ? null : "Anthropic's own installer runs in a window of its own."),
      step(2, signed ? `Signed in${st.plan ? ` (${st.plan} plan)` : ""}` : "Sign in to Claude", signed,
        signed ? (st.subscription ? null : "Signed in with an API key: your Console account pays, not a plan.")
          : st.headless ? "This computer has no screen. Run this in its terminal, then come back:" : "A window opens with Claude Code's own sign-in, then Anthropic's sign-in page in your browser."),
      st.headless && installed && !signed ? el("code.mv-code", st.signIn || "claude auth login") : null,
      step(3, st.connected ? "Connected: the Claude models are in the model picker" : "Add the Claude models to AFH", !!st.connected && signed));
    main.hidden = false;
    main.disabled = false;
    if (!installed) { main.replaceChildren(ico("download"), "Install Claude Code"); main.onclick = install; }
    else if (!signed) { main.replaceChildren(ico("external"), "Sign in"); main.onclick = signInNow; main.hidden = !!st.headless; }
    else if (!st.connected) { main.replaceChildren(ico("check"), "Connect"); main.onclick = connect; }
    else { main.replaceChildren(ico("check"), "Done"); main.onclick = () => dlg.close(); }
  };

  const check = async (quiet) => {
    if (!quiet) status.replaceChildren(el("span.spinner"), " Checking Claude Code…");
    try {
      const st = await api.get("/api/claude-code/status");
      if (closed) return null;
      draw(st);
      status.replaceChildren();
      return st;
    } catch (e) {
      status.replaceChildren(el("span.err-text", e.message));
      return null;
    }
  };
  // after a window opens, look again every few seconds until the step is done
  const waitFor = (ok, label) => {
    status.replaceChildren(el("span.spinner"), ` ${label}`);
    const tick = async () => {
      const st = await check(true);
      if (closed) return;
      if (st && ok(st)) { if (st.signedIn && !st.connected) connect(); return; }
      status.replaceChildren(el("span.spinner"), ` ${label}`);
      timer = setTimeout(tick, 3000);
    };
    timer = setTimeout(tick, 3000);
  };
  async function install() {
    main.disabled = true;
    try {
      const r = await api.post("/api/claude-code/install");
      if (r.window) waitFor((st) => st.installed, "Waiting for the installer to finish…");
      else { status.replaceChildren(el("span.help", r.code ? "The installer stopped with an error" : "Installed")); check(true); }
    } catch (e) { status.replaceChildren(el("span.err-text", e.message)); main.disabled = false; }
  }
  async function signInNow() {
    main.disabled = true;
    try {
      const r = await api.post("/api/claude-code/sign-in");
      if (r.window) waitFor((st) => st.signedIn, "Finish signing in in Claude Code's window. AFH continues on its own…");
      else status.replaceChildren(el("span.help", `Run ${r.command} in this computer's terminal, then press Check again.`));
    } catch (e) { status.replaceChildren(el("span.err-text", e.message)); main.disabled = false; }
  }
  async function connect() {
    main.disabled = true;
    status.replaceChildren(el("span.spinner"), " Adding the Claude models…");
    try {
      await api.post("/api/claude-code/connect");
      toast("Claude subscription connected. Pick a Claude model for a thread", "ok");
      dlg.close();
      onDone?.({ providerID: "claude-code" });
    } catch (e) { status.replaceChildren(el("span.err-text", e.message)); main.disabled = false; }
  }
  check(false);
}

/** Antigravity app: Google's own Antigravity on this computer, signed in by the user in its own window. AFH runs
 *  Antigravity's agent for a thread and shows every step; the sign-in never passes through AFH. */
export function connectAntigravityApp(onDone) {
  const steps = el("div.cc-steps");
  const status = el("div.signin-status");
  const main = el("button.btn.primary", { hidden: true });
  let timer = null;
  let closed = false;
  const dlg = modal(el("div.m-body.signin", { style: { padding: "24px" } },
    el("h2", "Connect Antigravity"),
    el("p.lead", "AFH runs Google's own Antigravity on this computer for your threads, and shows everything it writes, reads, runs and asks "
      + "right in the thread. You sign in in Antigravity's own window on Google's own page: AFH never sees, keeps or passes on your sign-in, "
      + "and every message counts against your own Google AI plan. Other computers connect their own Antigravity."),
    steps, status,
    el("p.help", { style: { marginTop: "12px" } }, "Google's own terms apply to your account. AFH does not change Antigravity, its files or its settings. "
      + "With Antigravity's window open it asks you here before each command; with the window closed it follows its own permission setting."),
    el("div.actions", el("span", { style: { flex: 1 } }), el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Close"), main)),
  { small: true, onClose: () => { closed = true; clearTimeout(timer); } });

  const step = (n, title, done, help) => el(`div.cc-step${done ? ".done" : ""}`,
    el("span.cc-num", done ? ico("check") : String(n)), el("div", el("b", title), help ? el("div.help", help) : null));

  const draw = (st) => {
    const installed = !!st.installed;
    const signed = installed && !!st.signedIn;
    steps.replaceChildren(
      step(1, installed ? `Antigravity ${st.version || ""} is installed`.trim() : "Get Antigravity", installed,
        installed ? null : "Download it from Google's own page, install it, then come back."),
      step(2, signed ? "Signed in" : "Sign in to Antigravity", signed,
        signed ? (st.quotaLine || null) : "Antigravity's window opens. Sign in there with your Google account, then close it or leave it open."),
      step(3, st.connected ? "Connected: the Antigravity models are in the model picker" : "Add the Antigravity models to AFH", !!st.connected && signed));
    main.hidden = false;
    main.disabled = false;
    if (!installed) { main.replaceChildren(ico("external"), "Get Antigravity"); main.onclick = download; }
    else if (!signed) { main.replaceChildren(ico("external"), "Open Antigravity"); main.onclick = openApp; }
    else if (!st.connected) { main.replaceChildren(ico("check"), "Connect"); main.onclick = connect; }
    else { main.replaceChildren(ico("check"), "Done"); main.onclick = () => dlg.close(); }
  };

  const check = async (quiet) => {
    if (!quiet) status.replaceChildren(el("span.spinner"), " Checking Antigravity…");
    try {
      const st = await api.get("/api/antigravity-app/status");
      if (closed) return null;
      draw(st);
      status.replaceChildren();
      return st;
    } catch (e) {
      status.replaceChildren(el("span.err-text", e.message));
      return null;
    }
  };
  const waitFor = (ok, label) => {
    status.replaceChildren(el("span.spinner"), ` ${label}`);
    const tick = async () => {
      const st = await check(true);
      if (closed) return;
      if (st && ok(st)) { if (st.signedIn && !st.connected) connect(); return; }
      status.replaceChildren(el("span.spinner"), ` ${label}`);
      timer = setTimeout(tick, 3000);
    };
    timer = setTimeout(tick, 3000);
  };
  function download() {
    window.open("https://antigravity.google/download", "_blank", "noopener");
    waitFor((st) => st.installed, "Waiting for Antigravity to be installed…");
  }
  async function openApp() {
    main.disabled = true;
    try {
      const r = await api.post("/api/antigravity-app/open");
      if (r.window) waitFor((st) => st.signedIn, "Sign in in Antigravity's window. AFH continues on its own…");
      else { status.replaceChildren(el("span.err-text", "Couldn't open Antigravity. Open it yourself, sign in, then press the button again.")); main.disabled = false; }
    } catch (e) { status.replaceChildren(el("span.err-text", e.message)); main.disabled = false; }
  }
  async function connect() {
    main.disabled = true;
    status.replaceChildren(el("span.spinner"), " Adding the Antigravity models…");
    try {
      await api.post("/api/antigravity-app/connect");
      toast("Antigravity connected. Pick an Antigravity model for a thread", "ok");
      dlg.close();
      onDone?.({ providerID: "antigravity-app" });
    } catch (e) { status.replaceChildren(el("span.err-text", e.message)); main.disabled = false; }
  }
  check(false);
}

/** Connect the Muse lane (muse.ai): the warning first, then the browser's muse.ai login, else a paste. */
export async function connectMuseWeb(onDone, { warned = false } = {}) {
  const meta = SIGN_INS.find((x) => x.method === "muse-web");
  if (!warned && !(await confirmDialog({ title: "Connect Muse (web)?", body: meta.warning, confirm: "I understand, connect", danger: true }))) return;
  const status = el("div.signin-status");
  const paste = el("textarea.q-other", { rows: 4, placeholder: "Paste the muse.ai cookies (hatch_sess at least; a whole Cookie line works too)" });
  const pasteBox = el("div", { hidden: true, style: { marginTop: "12px" } },
    el("p.lead", "AFH couldn't read your browser login automatically. In your browser, open ",
      el("a", { href: "#", on: { click: (e) => { e.preventDefault(); native.openExternal("https://muse.ai"); } } }, "muse.ai"),
      ", then DevTools → Application → Cookies → https://muse.ai. Copy its cookies as name=value lines (hatch_sess at least)."),
    paste,
    el("div.actions", { style: { marginTop: "10px" } }, el("span", { style: { flex: 1 } }),
      el("button.btn.primary", { on: { click: () => submit("paste") } }, ico("check"), "Connect")));
  const retry = el("button.btn", { hidden: true, on: { click: () => submit("chrome") } }, ico("refresh"), "Try the browser again");
  const dlg = modal(el("div.m-body.signin", { style: { padding: "24px" } },
    el("h2", "Connect Muse (web)"),
    el("p.lead", "Uses the muse.ai login in your browser for Muse Spark. Every conversation gets a side chat of its own, never your Main chat, and Muse works on your computer only through AFH."),
    status, pasteBox,
    el("div.actions", el("span", { style: { flex: 1 } }), retry, el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Cancel"))),
    { small: true });

  async function submit(mode) {
    retry.hidden = true;
    status.replaceChildren(el("span.spinner"), mode === "chrome" ? " Reading your browser login…" : " Connecting…");
    let r;
    try {
      r = await api.post("/api/muse-web/connect", mode === "paste" ? { mode, text: paste.value } : { mode });
    } catch (e) {
      status.replaceChildren(el("span.err-text", e.message));
      return;
    }
    if (r.ok) {
      dlg.close();
      toast(`Connected Muse (web)${r.source ? ` (from ${r.source})` : ""}`, "ok");
      if (r.warning) toast(r.warning, "err", 8000);
      onDone?.({ providerID: "muse-chat" });
      return;
    }
    status.replaceChildren(el("span.err-text", r.error || "Couldn't connect"));
    pasteBox.hidden = false;
    if (r.reason === "locked") retry.hidden = false;
  }
  submit("chrome");
}

/** Connect the Gemini normal-chat lane: the warning first, then the browser's Google login, else a paste. */
export async function connectGeminiWeb(onDone, { warned = false } = {}) {
  const meta = SIGN_INS.find((x) => x.method === "gemini-web");
  if (!warned && !(await confirmDialog({ title: "Connect Gemini (web)?", body: meta.warning, confirm: "I understand, connect", danger: true }))) return;
  const status = el("div.signin-status");
  const paste = el("textarea.q-other", { rows: 4, placeholder: "Paste the gemini.google.com cookies: __Secure-1PSID and __Secure-1PSIDTS (a whole Cookie line works too)" });
  const pasteBox = el("div", { hidden: true, style: { marginTop: "12px" } },
    el("p.lead", "AFH couldn't read your browser login automatically. In your browser, open ",
      el("a", { href: "#", on: { click: (e) => { e.preventDefault(); native.openExternal("https://gemini.google.com"); } } }, "gemini.google.com"),
      ", then DevTools → Application → Cookies → https://gemini.google.com. Copy __Secure-1PSID and __Secure-1PSIDTS as name=value lines."),
    paste,
    el("div.actions", { style: { marginTop: "10px" } }, el("span", { style: { flex: 1 } }),
      el("button.btn.primary", { on: { click: () => submit("paste") } }, ico("check"), "Connect")));
  const retry = el("button.btn", { hidden: true, on: { click: () => submit("chrome") } }, ico("refresh"), "Try the browser again");
  const chooser = el("div.gw-accounts", { hidden: true });
  const dlg = modal(el("div.m-body.signin", { style: { padding: "24px" } },
    el("h2", "Connect Gemini (web)"),
    el("p.lead", "Uses the Google login in your browser for Gemini's chat models. Every chat is temporary, and Gemini's own sandbox is cut off: what it does runs in AFH."),
    status, chooser, pasteBox,
    el("div.actions", el("span", { style: { flex: 1 } }), retry, el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Cancel"))),
    { small: true });

  const body = (mode) => (mode === "paste" ? { mode, text: paste.value } : { mode });

  // The browser can be signed in to several Google accounts (/u/0 … /u/7). Each one becomes its own account of
  // Gemini (web), and AFH moves to the next when one runs out: sign in all of them, or only the ones ticked.
  function choose(mode, list) {
    const boxes = list.map((a) => el("input", { type: "checkbox", checked: !a.added, dataset: { index: a.index } }));
    const count = () => boxes.filter((b) => b.checked).length;
    const some = el("button.btn", { on: { click: () => connect(mode, boxes.filter((b) => b.checked).map((b) => Number(b.dataset.index))) } }, "Sign in the ticked ones");
    const sync = () => { some.disabled = !count(); };
    boxes.forEach((b) => b.addEventListener("change", sync));
    sync();
    status.replaceChildren(el("span", `Your browser is signed in to ${list.length} Google accounts that open Gemini.`));
    chooser.replaceChildren(
      el("div.gw-list", list.map((a, i) => el("label.gw-row", boxes[i],
        el("span.gw-n", `/u/${a.index}`), el("span.gw-mail", a.account || `Account ${a.index + 1}`),
        a.added ? el("span.pill-tag", "added") : null))),
      el("div.actions", { style: { marginTop: "12px" } }, el("span", { style: { flex: 1 } }), some,
        el("button.btn.primary", { on: { click: () => connect(mode, "all") } }, ico("check"), `Sign in all ${list.length}`)));
    chooser.hidden = false;
  }

  async function connect(mode, accounts) {
    chooser.hidden = true;
    status.replaceChildren(el("span.spinner"), " Connecting…");
    let r;
    try {
      r = await api.post("/api/gemini-web/connect", { ...body(mode), accounts });
    } catch (e) {
      status.replaceChildren(el("span.err-text", e.message));
      return;
    }
    if (r.ok) {
      dlg.close();
      const n = (r.accounts || []).length;
      toast(n > 1 ? `Connected ${n} Google accounts to Gemini (web)` : `Connected Gemini (web)${r.source ? ` (from ${r.source})` : ""}`, "ok");
      if (r.warning) toast(r.warning, "err", 8000);
      onDone?.({ providerID: "gemini-chat" });
      return;
    }
    status.replaceChildren(el("span.err-text", r.error || "Couldn't connect"));
    pasteBox.hidden = false;
    if (r.reason === "locked") retry.hidden = false;
  }

  async function submit(mode) {
    retry.hidden = true;
    chooser.hidden = true;
    status.replaceChildren(el("span.spinner"), mode === "chrome" ? " Reading your browser login…" : " Looking for your Google accounts…");
    let r;
    try {
      r = await api.post("/api/gemini-web/accounts", body(mode));
    } catch (e) {
      status.replaceChildren(el("span.err-text", e.message));
      return;
    }
    if (!r.ok) {
      status.replaceChildren(el("span.err-text", r.error || "Couldn't connect"));
      pasteBox.hidden = false;
      if (r.reason === "locked") retry.hidden = false;
      return;
    }
    if ((r.accounts || []).length > 1) return choose(mode, r.accounts);
    return connect(mode, "all");
  }
  submit("chrome");
}

/** Connect the ChatGPT normal-chat lane: try the browser's saved login, fall back to pasting the token. */
export async function connectChatGPTWeb(onDone) {
  const status = el("div.signin-status");
  const paste = el("textarea.q-other", { rows: 4, placeholder: "Paste the chatgpt.com cookies, or the session token (both parts if it has .0 and .1)" });
  const pasteBox = el("div", { hidden: true, style: { marginTop: "12px" } },
    el("p.lead", "AFH couldn't read your browser login automatically. In your browser, open ",
      el("a", { href: "#", on: { click: (e) => { e.preventDefault(); native.openExternal("https://chatgpt.com"); } } }, "chatgpt.com"),
      ", then DevTools → Application → Cookies → chatgpt.com. Copy __Secure-next-auth.session-token, or both __Secure-next-auth.session-token.0 and .1 when it's split in two. A whole Cookie line works too."),
    paste,
    el("div.actions", { style: { marginTop: "10px" } }, el("span", { style: { flex: 1 } }),
      el("button.btn.primary", { on: { click: () => submit("paste") } }, ico("check"), "Connect")));
  const retry = el("button.btn", { hidden: true, on: { click: () => submit("chrome") } }, ico("refresh"), "Try the browser again");
  const dlg = modal(el("div.m-body.signin", { style: { padding: "24px" } },
    el("h2", "Connect ChatGPT (chat)"),
    el("p.lead", "Uses your existing ChatGPT login from your browser for the normal chat models. These don't use your Codex/work credits."),
    status, pasteBox,
    el("div.actions", el("span", { style: { flex: 1 } }), retry, el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Cancel"))),
    { small: true });

  async function submit(mode) {
    retry.hidden = true;
    status.replaceChildren(el("span.spinner"), mode === "chrome" ? " Reading your browser login…" : " Connecting…");
    let r;
    try {
      r = await api.post("/api/chatgpt-web/connect", mode === "paste" ? { mode, text: paste.value } : { mode });
    } catch (e) {
      status.replaceChildren(el("span.err-text", e.message));
      return;
    }
    if (r.ok) {
      dlg.close();
      toast(`Connected ChatGPT chat${r.account ? ` · ${r.account}` : ""}${r.source ? ` (from ${r.source})` : ""}`, "ok");
      if (r.warning) toast(r.warning, "err", 8000);
      onDone?.({ providerID: "chatgpt-chat" });
      return;
    }
    status.replaceChildren(el("span.err-text", r.error || "Couldn't connect"));
    pasteBox.hidden = false;         // offer the reliable path
    if (r.reason === "locked") retry.hidden = false;  // closing the browser may fix it
  }
  submit("chrome");
}

async function guard(fn, okMsg) {
  try {
    const out = await fn();
    if (okMsg) toast(okMsg, "ok");
    return out ?? true;
  } catch (e) {
    toast(e.message, "err", 6000);
    return null;
  }
}

const hue = (s) => { let h = 7; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
const initials = (label) => { const w = String(label).replace(/[()]/g, "").split(/[\s\-_.]+/).filter(Boolean); return ((w[0]?.[0] || "?") + (w[1]?.[0] || "")).toUpperCase(); };
// A provider's mark: its real logo, the same one the model picker shows; two letters on the
// provider's own colour when there is none.
const mono = (label, id, size = "", url = "", fallback = "") => {
  const m = providerMark(id, label, size === "lg" ? 46 : 30, url, fallback);
  m.classList.add("pv-slot");
  if (size) m.classList.add(size);
  return m;
};
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
// the models a provider shows in the picker (all of them when every one is hidden)
const shownModels = (p) => { const on = (p.models || []).filter((m) => !m.hidden); return on.length ? on : p.models || []; };
const timeOf = (ms) => new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const LOCAL_IDS = new Set(["ollama", "lmstudio", "vllm", "llamacpp", "llama-cpp", "jan"]);

/** How a provider is connected, in a few words. */
function howConnected(p) {
  const n = p.accounts?.length || 0;
  if (p.signedIn && p.login !== "openrouter") return n > 1 ? `${plural(n, "account")} signed in` : p.account ? `Signed in as ${p.account}` : "Signed in";
  if (p.keyFromEnv) return "Key from your environment";
  if (n > 1) return `${plural(n, "key")}`;
  if (p.hasKey) return `API key ${p.keyHint || ""}`.trim();
  if (LOCAL_IDS.has(p.catalog || p.id) || /localhost|127\.0\.0\.1/.test(p.base_url || "")) return "On this computer";
  if (p.free) return "Free models, no key";
  return p.catalog ? "No key yet" : "Custom endpoint";
}
function statusOf(p) {
  if (p.enabled === false) return ["off", "Off"];
  if (!p.connected) return ["bad", "Needs attention"];
  return ["ok", "Connected"];
}

export async function modelsPane(pane, ctx, opts = {}) {
  const S = ctx.S;
  let data = await api.get("/api/providers");
  let view = opts.open && opts.open !== "__new__" ? { provider: opts.open, tab: opts.tab || "accounts" } : { provider: null };
  const root = el("div.mv");
  pane.append(root);

  const reload = async (o = {}) => {
    await ctx.reloadCatalog();
    data = await api.get("/api/providers");
    if (o.provider !== undefined) view = { provider: o.provider, tab: o.tab || "accounts" };
    if (view.provider && !data.configured.some((p) => p.id === view.provider)) view = { provider: null };
    draw("none");
  };
  const go = (next, dir) => { view = next; draw(dir); pane.closest(".m-scroll")?.scrollTo({ top: 0 }); };
  const afterSignIn = async (v) => reload({ provider: v.providerID || null });

  // ---- one set: the same providers, models and choices on every device of the account (engine/sync.py)
  ctx.onSync = () => { if (pane.isConnected) reload(); else ctx.onSync = null; };
  function syncStrip() {
    const box = el("div.sync-strip", { dataset: { state: "loading" } }, el("span.sync-ico", ico("refresh")), el("div.sync-text", el("b", "One set on all your devices"), el("small", "Checking…")));
    const fill = (st) => {
      const others = (st.devices || []).filter((d) => !d.me);
      const ready = (st.devices || []).filter((d) => d.ready || d.me).length;
      const words = {
        signedOut: ["The same on all your devices", "Sign in to your AFH account, and the providers, models and model choices you set here are on your phone and your other computers by themselves. Nothing to press."],
        off: ["Sync is off for your account", "Each device keeps its own providers. Turn Sync on in your AFH account to make them one set."],
        waiting: ["Waiting for one of your devices", "This computer joined your account's set. It is locked with a key only your devices hold: open AFH on a device that already has it once, and everything arrives here."],
        error: ["Couldn't sync just now", st.error || "AFH tries again by itself in a few seconds."],
        synced: [others.length ? `The same on ${ready} of your devices` : "Ready for your other devices", others.length
          ? "Add, remove, switch off or sign in anywhere: every device follows in seconds. Keys travel locked; the AFH server never sees them."
          : "Sign in to the same AFH account on your phone or another computer: these providers and models are there by themselves."],
      }[st.status] || ["One set on all your devices", "Starting…"];
      box.dataset.state = st.status;
      const chips = el("div.sync-devices", (st.devices || []).slice(0, 8).map((d) =>
        el(`span.sync-dev${d.me ? ".me" : ""}${d.ready || d.me ? "" : ".wait"}`, { title: d.me ? "This computer" : d.ready ? "In sync" : "Waiting for the key" }, ico(d.kind === "phone" ? "phone" : "monitor"), el("span", d.name))));
      const act = st.status === "signedOut"
        ? el("button.btn.sm.primary", { on: { click: () => document.getElementById("btn-account")?.click() } }, "Sign in")
        : el("button.btn.sm.ghost", { title: "Everything that is in sync, in one place", on: { click: () => document.getElementById("btn-account")?.click() } }, st.status === "off" ? "Open the account" : "What's in sync");
      box.replaceChildren(el("span.sync-ico", ico(st.status === "synced" ? "check" : st.status === "waiting" ? "clock" : st.status === "error" ? "alert" : "refresh")),
        el("div.sync-text", el("b", words[0]), el("small", words[1]), st.devices?.length ? chips : null), act);
    };
    api.get("/api/sync").then(fill).catch(() => box.remove());
    return box;
  }

  function draw(dir = "none") {
    const page = view.provider ? providerPage(data.configured.find((p) => p.id === view.provider)) : overview();
    page.classList.add("mv-page", `in-${dir}`);
    root.replaceChildren(page);
  }

  // ======================================================================================
  // Overview: default model, your providers, connect, account rules
  // ======================================================================================

  function overview() {
    const page = el("div");
    const configured = data.configured;
    if (opts.onboarding || !configured.length) {
      page.append(el("div.mv-welcome", logoMark(), el("div",
        el("h2", "Welcome to Agent Flow Harness"),
        el("p.lead", "Connect one model provider to start. Sign in with a plan you already pay for, start with free models (no account, no key), paste an API key, or use a model running on this computer."))));
    } else {
      page.append(el("h2", "Models & accounts"),
        el("p.lead", "The services AFH talks to, the accounts it uses for each, and which models show in the picker."));
    }
    page.append(syncStrip());

    // ---- OpenCode migration (one-time offer)
    const mig = S.migration || {};
    if (mig.db && !mig.done) {
      const status = el("div.help", { style: { padding: "0 20px 14px", color: "var(--text-3)" } });
      page.append(el("div.card", el("div.card-head", el("div", el("h3", "Import from OpenCode"), el("p", "AFH found an OpenCode install on this computer. Bring over its API keys, custom endpoints, MCP servers and threads.")),
        el("button.btn.primary.sm", { on: { click: async (e) => {
          e.currentTarget.disabled = true;
          status.replaceChildren(el("span.spinner"), " Importing…");
          const out = await guard(() => api.post("/api/migrate/opencode", { sessions: true }));
          if (out) {
            S.migration = { ...mig, done: true };
            status.textContent = `Imported ${out.providers?.added?.length || 0} providers, ${out.mcp?.length || 0} MCP servers and ${out.sessions?.imported || 0} threads.`;
            toast("OpenCode data imported", "ok");
            setTimeout(() => reload(), 1200);
          } else e.currentTarget.disabled = false;
        } } }, ico("arrow-down"), "Import")), status));
    }

    if (!configured.length) {
      // first run: the connect choices right here, no extra click
      const box = el("div.card.cn-inline");
      page.append(box);
      connectView(box, { inline: true });
      return page;
    }

    // ---- default model
    if (S.models.length) {
      const has = (r) => r && S.models.some((m) => m.id === r.id && m.providerID === r.providerID);
      const def = [S.settings.defaultModel, S.defaultModel].find(has);
      const m = def && S.models.find((x) => x.id === def.id && x.providerID === def.providerID);
      const change = el("button.btn.sm", { type: "button" }, ico("refresh"), "Change");
      change.addEventListener("click", () => modelPicker(change, {
        getModels: () => S.models, current: def, providerName: (pid) => S.providerNames?.[pid] || pid, align: "right", placeholder: "Search for the default model",
        onPick: (ref) => ctx.saveSettings({ defaultModel: { providerID: ref.providerID, id: ref.id } }).then(() => { toast("Default model saved", "ok", 1400); reload(); }),
      }));
      page.append(el("div.card.dm-card",
        m ? mono(S.providerNames?.[m.providerID] || m.providerID, m.providerID, "", "", modelLogo(m.id, m.name)) : el("div.dm-icon", ico("cpu")),
        el("div.dm-text", el("span.dm-label", "Default model"),
          el("b.dm-name", m ? m.name : "None chosen"),
          el("span.dm-sub", m ? [S.providerNames?.[m.providerID] || m.providerID, modelFacts(m)].filter(Boolean).join("  ·  ") : "Pick the model new threads start with")),
        el("div.dm-side", el("span.dm-count", `${S.models.length} in the picker`), change)));
    }

    // ---- providers
    const grid = el("div.pv-grid");
    for (const p of configured) grid.append(providerTile(p));
    grid.append(el("button.pv-tile.pv-new", { type: "button", on: { click: () => openConnect() } },
      el("span.pv-new-icon", ico("plus")), el("b", "Connect a provider"), el("span", "Sign in, paste a key, or find models on this computer")));
    const refreshAll = el("button.btn.ghost.sm", { type: "button", title: "Ask every provider for its current model list", on: { click: async (e) => {
      const b = e.currentTarget; b.disabled = true; b.replaceChildren(el("span.spinner"), "Refreshing…");
      if (await guard(() => api.post("/api/models/refresh"), "Model lists refreshed")) await reload();
      b.disabled = false; b.replaceChildren(ico("refresh"), "Refresh models");
    } } }, ico("refresh"), "Refresh models");
    page.append(el("div.mv-section", el("div.mv-section-text", el("h3", "Your providers"), el("p", `${plural(configured.length, "provider")} · open one to manage its accounts and models`)),
      refreshAll, el("button.btn.ghost.sm", { type: "button", title: "Add a provider someone shared with you", on: { click: () => openPaste() } }, ico("clipboard"), "Paste"),
      el("button.btn.primary.sm", { type: "button", on: { click: () => openConnect() } }, ico("plus"), "Connect")), grid);

    page.append(rulesCard(configured));
    return page;
  }

  function providerTile(p) {
    const [st, stText] = statusOf(p);
    const shown = p.models.filter((m) => !m.hidden).length;
    const usage = el("div.pv-usage");
    const tile = el(`button.pv-tile${p.enabled === false ? ".off" : ""}`, { type: "button", on: { click: () => go({ provider: p.id, tab: "accounts" }, "fwd") } },
      el("div.pv-top", mono(p.name, p.id, "", p.base_url, familyLogo(shownModels(p))), el("div.pv-name", el("b", p.name), el("span", howConnected(p))), el(`span.pv-state.${st}`, { title: stText }, el("i"), stText)),
      usage,
      el("div.pv-meta",
        el("span", ico("cpu"), `${shown} of ${p.models.length} models`),
        (p.accounts?.length || 0) > 1 ? el("span", ico("user"), plural(p.accounts.length, "account")) : null,
        el("span.pv-go", { html: icon("chev") })));
    if (p.accounts?.length && p.enabled !== false) {
      api.get(`/api/providers/${p.id}/accounts`).then((a) => {
        const act = (a.accounts || []).find((x) => x.state === "active") || (a.accounts || [])[0];
        const w = (act?.windows || []).filter((x) => x.usedPercent != null).sort((x, y) => y.usedPercent - x.usedPercent)[0];
        if (!w) return;
        const pct = Math.round(w.usedPercent);
        usage.replaceChildren(el("span.pv-u-label", `${act.label} · ${w.label}`), el(`span.pv-u-track${pct >= (a.prefs?.threshold || 90) ? ".hot" : pct >= 70 ? ".warm" : ""}`, el("i", { style: { width: `${Math.min(100, pct)}%` } })), el("span.pv-u-pct", `${pct}%`));
        usage.classList.add("on");
      }).catch(() => {});
    }
    return tile;
  }

  function rulesCard(configured) {
    const ap = { threshold: 90, order: "fill", whenAllUsed: "wait", ...(S.settings.accounts || {}) };
    const save = (patch) => { Object.assign(ap, patch); ctx.saveSettings({ accounts: { ...ap } }).then(() => toast("Saved", "ok", 1100)); };
    const thr = el("select.sel", { style: { width: "190px" }, on: { change: (e) => save({ threshold: Number(e.target.value) }) } },
      [70, 80, 85, 90, 95, 100].map((v) => el("option", { value: v, selected: Number(ap.threshold) === v }, v === 100 ? "Only when refused" : `At ${v}% of a limit`)));
    const seg = (key, options) => el("div.seg", options.map(([v, l]) => el(`button${ap[key] === v ? ".on" : ""}`, { type: "button", on: { click: (e) => {
      e.currentTarget.parentElement.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget)); save({ [key]: v });
    } } }, l)));
    const multi = configured.filter((p) => (p.accounts?.length || 0) > 1).length;
    return el("div.card",
      el("div.card-head", el("div", el("h3", "Several accounts"),
        el("p", multi ? `${multi === 1 ? "One provider has" : `${multi} providers have`} more than one account. AFH moves a running task to the next account, between steps, before the one in use runs out.`
          : "Give a provider a second key or sign-in and AFH moves to it before the first one runs out, between steps, without stopping the task."))),
      row("Switch", "When the account in use reaches this share of its 5-hour, weekly or other plan limit. A refused request switches at once.", thr),
      row("Order", "One after another uses each account fully and keeps the prompt cache warm.", seg("order", [["fill", "One after another"], ["least", "Least used first"]])),
      row("When every account is used up", null, seg("whenAllUsed", [["wait", "Wait, then continue"], ["stop", "Stop the task"]])),
      el("div.card-foot", ico("info"), el("span", "Google, OpenAI and xAI don't allow getting around their limits, and Kimi and Z.ai don't allow sharing accounts. Use accounts that are yours, at your own risk.")));
  }

  // ======================================================================================
  // One provider: Accounts · Models · Connection
  // ======================================================================================

  function providerPage(p) {
    const page = el("div.pv-page");
    const [st, stText] = statusOf(p);
    const back = el("button.mv-back", { type: "button", on: { click: () => go({ provider: null }, "back") } }, el("span", { html: icon("chev") }), "Models & accounts");
    const testBtn = el("button.btn.sm", { type: "button", title: "Send a tiny request to check the key and the address", on: { click: async (e) => {
      const b = e.currentTarget; b.disabled = true; b.replaceChildren(el("span.spinner"), "Testing…");
      const out = await guard(() => api.post(`/api/providers/${p.id}/test`));
      b.disabled = false; b.replaceChildren(ico("check"), "Test");
      if (out) out.ok ? toast(`${p.name} works (${out.model})`, "ok") : toast(`${p.name}: ${out.error || "failed"}`, "err", 8000);
    } } }, ico("check"), "Test");
    const copyBtn = p.hasKey ? el("button.btn.sm", { type: "button", title: p.keyFromEnv ? "Copy the API key AFH reads from your environment" : "Copy the API key AFH is using now",
      on: { click: () => copyKey(p) } }, ico("copy"), "Copy key") : null;
    const more = el("button.icon-btn", { type: "button", title: "More", html: icon("more") });
    more.addEventListener("click", () => popover(more, [
      { title: "Refresh models", sub: "Ask the provider for its list again", icon: "refresh", onSelect: async () => { if (await guard(() => api.post(`/api/providers/${p.id}/refresh`), "Models refreshed")) reload(); } },
      { title: p.enabled === false ? "Turn on" : "Turn off", sub: p.enabled === false ? "Show its models in the picker again" : "Keep it, but hide its models", icon: p.enabled === false ? "zap" : "eye", onSelect: async () => {
        if (await guard(() => api.post(`/api/providers/${p.id}/enabled`, { enabled: p.enabled === false }), p.enabled === false ? `${p.name} is on` : `${p.name} is off`)) reload();
      } },
      { sep: true },
      { title: p.signedIn && p.login && p.login !== "openrouter" ? "Sign out and remove" : "Remove provider", icon: "trash", danger: true, onSelect: () => removeProvider(p) },
    ], { align: "right", width: 250 }));

    const tabsDef = [["accounts", "Accounts", p.accounts?.length || 0], ["models", "Models", `${p.models.filter((m) => !m.hidden).length}/${p.models.length}`], ["connection", "Connection", null]];
    if (!tabsDef.some((t) => t[0] === view.tab)) view.tab = "accounts";
    const body = el("div.pv-body");
    const tabs = el("div.seg.pv-tabs", tabsDef.map(([id, label, n]) => el(`button${view.tab === id ? ".on" : ""}`, { type: "button", dataset: { tab: id }, on: { click: () => {
      if (view.tab === id) return;
      const from = tabsDef.findIndex((t) => t[0] === view.tab), to = tabsDef.findIndex((t) => t[0] === id);
      view.tab = id;
      tabs.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.tab === id));
      drawTab(to > from ? "fwd" : "back");
    } } }, label, n !== null && n !== "" ? el("span.pv-tab-n", String(n)) : null)));
    const drawTab = (dir = "none") => {
      const inner = view.tab === "models" ? modelsTab(p) : view.tab === "connection" ? connectionTab(p) : accountsTab(p);
      inner.classList.add("pv-tab-body", `in-${dir}`);
      body.replaceChildren(inner);
    };
    page.append(back,
      el("div.pv-hero", mono(p.name, p.id, "lg", p.base_url, familyLogo(shownModels(p))),
        el("div.pv-hero-text", el("h2", p.name), el("div.pv-hero-sub", el(`span.pv-state.${st}`, el("i"), stText), el("span", howConnected(p)), el("code", p.base_url || ""))),
        el("div.pv-hero-actions",
          p.kind === "claude-code" || p.id === "claude-code" ? el("button.btn.sm", { type: "button", title: "Pick Claude Code sessions from the terminal or the Claude app to carry on in AFH",
            on: { click: () => document.dispatchEvent(new CustomEvent("afh:claude-import")) } }, ico("arrow-down"), "Bring sessions") : null,
          el("button.btn.sm", { type: "button", title: "Copy one code that adds this provider, with its settings and accounts, to another AFH", on: { click: () => shareProvider(p) } }, ico("share"), "Share"), copyBtn, testBtn, more)),
      tabs, body);
    drawTab();
    return page;
  }

  async function removeProvider(p) {
    const n = p.accounts?.length || 1;
    const signin = p.signedIn && p.login && p.login !== "openrouter";
    if (!(await confirmDialog({ title: `${signin ? "Sign out of" : "Remove"} ${p.name}?`,
      body: n > 1 ? `AFH forgets all ${n} accounts and removes the provider. Threads that used it keep their history.` : "AFH forgets its key or sign-in and removes it. Threads that used it keep their history. You can connect it again any time.",
      confirm: signin ? "Sign out" : "Remove", danger: true }))) return;
    const ok = await guard(() => (signin ? api.post(`/api/providers/${p.id}/logout`) : api.del(`/api/providers/${p.id}`)), `${p.name} removed`);
    if (ok) { view = { provider: null }; await reload(); }
  }

  // ---- Accounts ------------------------------------------------------------------------

  function accountsTab(p) {
    const wrap = el("div");
    const signInMethod = p.login && !["openrouter", "poe", "digitalocean", "chatgpt-web", "gemini-web", "muse-web", "claude-code", "antigravity-app"].includes(p.login) ? p.login : null;
    const known = data.catalog.find((c) => c.id === p.catalog);
    const takesKey = !p.login || (known && known.needsKey !== false && known.login !== p.login) || p.accounts?.some((a) => a.kind === "key");
    const n = p.accounts?.length || 0;
    const list = el("div.ac-list");
    const autoRow = n > 1 ? row("Switch automatically", "Move to the next account before the one in use runs out. The rules are on the Models & accounts page.",
      toggle(p.rotation !== false, async (on) => { await guard(() => api.post(`/api/providers/${p.id}/rotation`, { enabled: on }), on ? "Automatic switching on" : "Automatic switching off"); p.rotation = on; })) : null;
    wrap.append(el("div.card",
      el("div.card-head", el("div", el("h3", n > 1 ? `${plural(n, "account")}` : "Account"),
        el("p", n > 1 ? "AFH uses one at a time, top first. Use, rename, reorder or turn off any of them." : p.free && !n ? "Its free models need no key. Add one only to open its paid models too." : "Add a second key or sign-in and AFH switches to it when this one nears its limit.")),
        el("div.ac-adds",
          signInMethod ? el("button.btn.sm", { type: "button", on: { click: () => signIn(signInMethod, { another: true, onDone: () => reload() }) } }, ico("plus"), "Sign in another") : null,
          // the browser can hold up to eight Google accounts (/u/0 … /u/7): sign in all of them, or the ones ticked
          p.login === "gemini-web" ? el("button.btn.sm", { type: "button", on: { click: () => connectGeminiWeb(() => reload(), { warned: true }) } }, ico("plus"), "Add Google accounts") : null,
          p.login === "muse-web" ? el("button.btn.sm", { type: "button", on: { click: () => connectMuseWeb(() => reload(), { warned: true }) } }, ico("plus"), "Add muse.ai account") : null,
          takesKey ? el("button.btn.sm", { type: "button", on: { click: () => addKey(p) } }, ico("key"), "Add key") : null)),
      list, autoRow));

    const drawList = (acc) => {
      const items = acc?.accounts || (p.accounts || []).map((a) => ({ ...a, state: a.active ? "active" : a.enabled ? "ready" : "off", windows: [] }));
      if (!items.length) { list.replaceChildren(el("div.empty-row", p.free ? p.notice || "Free models, no key." : "No key or sign-in yet. Add one above.")); return; }
      const thr = acc?.prefs?.threshold || 90;
      list.replaceChildren(...items.map((a, i) => {
        const stateText = a.state === "active" ? "In use" : a.state === "resting" ? `Resting until ${timeOf(a.restUntil)}` : a.state === "off" ? "Off" : "Ready";
        const bars = (a.windows || []).filter((w) => w.usedPercent != null).slice(0, 3).map((w) => {
          const pct = Math.round(w.usedPercent);
          return el(`div.ac-bar${pct >= thr ? ".hot" : pct >= 70 ? ".warm" : ""}`, { title: w.resetsAt ? `Resets ${new Date(w.resetsAt).toLocaleString()}` : "" },
            el("span.ab-label", w.label), el("span.ab-track", el("i", { style: { width: `${Math.min(100, pct)}%` } })), el("span.ab-pct", `${pct}%`));
        });
        const patch = (body, msg) => guard(() => api.patch(`/api/providers/${p.id}/accounts/${a.id}`, body), msg).then((ok) => ok && load());
        const menu = el("button.icon-btn.sm", { type: "button", title: "More", html: icon("more") });
        menu.addEventListener("click", () => popover(menu, [
          a.kind === "key" && a.keyHint ? { title: "Copy key", sub: `The full key ending ${a.keyHint.replace(/•/g, "")}`, icon: "copy", onSelect: () => copyKey(p, a) } : null,
          { title: "Rename", icon: "edit", onSelect: () => renameAccount(p, a, load) },
          i > 0 ? { title: "Move up", icon: "arrow-up", onSelect: () => patch({ move: -1 }) } : null,
          i < items.length - 1 ? { title: "Move down", icon: "arrow-down", onSelect: () => patch({ move: 1 }) } : null,
          { title: a.state === "off" ? "Turn on" : "Turn off", sub: a.state === "off" ? "AFH may use it again" : "AFH skips it until you turn it on", icon: a.state === "off" ? "zap" : "eye", onSelect: () => patch({ enabled: a.state === "off" }) },
          { sep: true },
          { title: "Remove", icon: "trash", danger: true, onSelect: async () => {
            if (!(await confirmDialog({ title: `Remove ${a.label}?`, body: items.length === 1 ? "This is the provider's only account. AFH can't use the provider until you add a key or sign in again." : "AFH forgets this key or sign-in. The other accounts stay.", confirm: "Remove", danger: true }))) return;
            if (await guard(() => api.del(`/api/providers/${p.id}/accounts/${a.id}`), "Account removed")) reload();
          } },
        ].filter(Boolean), { align: "right", width: 230 }));
        return el(`div.ac-row.${a.state}`,
          el("span.ac-avatar", { style: { "--h": String(hue(a.label + a.id)) } }, initials(a.label), el("i.ac-dot")),
          el("div.ac-main",
            el("div.ac-title", el("b", a.label), el("span.ac-kind", a.kind === "signin" ? "sign-in" : a.keyHint ? `key ${a.keyHint}` : "key"), el(`span.ac-state.${a.state}`, stateText)),
            a.state === "resting" && a.restWhy ? el("div.ac-sub", a.restWhy) : a.usageError ? el("div.ac-sub", `Usage: ${a.usageError}`) : null,
            bars.length ? el("div.ac-bars", bars) : null),
          a.state !== "active" && a.state !== "off" ? el("button.btn.ghost.sm", { type: "button", title: "Use this account now", on: { click: () => patch({ active: true }, `Now using ${a.label}`) } }, "Use") : null,
          menu);
      }));
    };
    const load = async () => { try { drawList(await api.get(`/api/providers/${p.id}/accounts`)); } catch { drawList(null); } };
    drawList(null);
    if (n) load();
    return wrap;
  }

  function addKey(p) {
    const keyIn = el("input.inp", { type: "password", placeholder: "Paste another API key", autocomplete: "off" });
    const nameIn = el("input.inp", { placeholder: "Work account" });
    const go2 = async () => { if (await guard(() => api.post(`/api/providers/${p.id}/accounts`, { apiKey: keyIn.value, label: nameIn.value }), "Key added")) { dlg.close(); reload(); } };
    keyIn.addEventListener("keydown", (e) => e.key === "Enter" && go2());
    const dlg = modal(el("div.m-body.dlg", el("div.dlg-icon", ico("key")),
      el("h2", `Add a key to ${p.name}`),
      el("p.lead", "Use a key from a different account or project. Keys from the same account share one limit, so switching between them gains nothing."),
      field("API key", keyIn), field("Name (optional)", nameIn),
      el("div.actions", el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Cancel"), el("button.btn.primary", { on: { click: go2 } }, ico("plus"), "Add key"))), { small: true });
    setTimeout(() => keyIn.focus(), 30);
  }

  /** Put a provider's API key on the clipboard: the one in use now, or one account's. The key is
   *  fetched only when asked for, and never shown on screen. */
  async function copyKey(p, a = null) {
    const out = await guard(() => api.post(`/api/providers/${p.id}/key`, a ? { account: a.id } : {}));
    if (!out?.key) return;
    await copyText(out.key);
    const which = a ? a.label : (p.accounts?.length || 0) > 1 ? out.label : "";
    toast(out.source === "environment" ? `Copied the ${p.name} API key from your environment` : `Copied the ${p.name} API key${which ? ` (${which})` : ""}`, "ok", 1800);
  }

  function renameAccount(p, a, done) {
    const inp = el("input.inp", { value: a.named ? a.label : "", placeholder: a.label });
    const save = async () => { if (await guard(() => api.patch(`/api/providers/${p.id}/accounts/${a.id}`, { label: inp.value }))) { dlg.close(); done(); } };
    inp.addEventListener("keydown", (e) => e.key === "Enter" && save());
    const dlg = modal(el("div.m-body.dlg", el("h2", "Rename account"), field("Name", inp),
      el("div.actions", el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Cancel"), el("button.btn.primary", { on: { click: save } }, "Save"))), { small: true });
    setTimeout(() => { inp.focus(); inp.select(); }, 30);
  }

  // ---- Models ---------------------------------------------------------------------------

  function modelsTab(p) {
    const wrap = el("div");
    const pending = new Map();
    let timer = 0;
    const status = el("span.mt-status");
    const count = el("span.mt-count");
    const q = el("input.inp.mt-q", { placeholder: `Filter ${p.models.length} models`, spellcheck: false });
    const list = el("div.mt-list");
    const shownNow = () => p.models.filter((m) => !(pending.has(m.id) ? pending.get(m.id) : m.hidden)).length;
    const setCount = () => (count.textContent = `${shownNow()} of ${p.models.length} in the picker`);
    // changes save on their own a moment after the last click
    const queue = (m, hidden) => {
      if (hidden === m.hidden) pending.delete(m.id); else pending.set(m.id, hidden);
      setCount();
      clearTimeout(timer);
      if (!pending.size) { status.replaceChildren(); return; }
      status.replaceChildren(el("span.spinner"), "Saving…");
      timer = setTimeout(async () => {
        const changes = [...pending.entries()].map(([id, h]) => ({ providerID: p.id, id, hidden: h }));
        const ok = await guard(() => api.post("/api/models/visibility", { changes }));
        if (!ok) { status.replaceChildren(); return; }
        for (const [id, h] of pending) { const m = p.models.find((x) => x.id === id); if (m) m.hidden = h; }
        pending.clear();
        status.replaceChildren(ico("check"), "Saved");
        ctx.reloadCatalog().catch(() => {});
        setTimeout(() => status.classList.add("fade"), 1400);
        status.classList.remove("fade");
      }, 650);
    };
    const drawModels = () => {
      const needle = q.value.trim().toLowerCase();
      const items = p.models.filter((m) => !needle || `${m.name} ${m.id}`.toLowerCase().includes(needle));
      if (!items.length) { list.replaceChildren(el("div.empty-row", p.models.length ? "No model matches." : "No models yet. Refresh the list from the ⋯ menu, or add model ids under Connection.")); return; }
      list.replaceChildren(...items.map((m) => {
        const hidden = pending.has(m.id) ? pending.get(m.id) : m.hidden;
        const r = el(`div.mt-row${hidden ? ".hidden" : ""}`,
          el("div.mt-main",
            el("div.mt-name", el("b", m.name), modalityBadges(m.input), m.reasoning ? el("span.mp-tag", "thinks") : null, m.tools === false ? el("span.mp-tag.warn", "no tools") : null, m.overridden ? el("span.mp-tag.acc", "edited") : null),
            el("div.mt-sub", [m.id !== m.name ? m.id : null, m.context ? `${fmtTokens(m.context)} context` : null, m.output ? `${fmtTokens(m.output)} out` : null, m.variants?.length ? `effort ${m.variants.join(" · ")}` : null].filter(Boolean).join("  ·  "))),
          el("button.icon-btn.sm", { type: "button", title: "Correct this model's context, effort levels or inputs", html: icon("edit"), on: { click: () => editModel(p, m) } }),
          toggle(!hidden, (on) => { r.classList.toggle("hidden", !on); queue(m, !on); }));
        return r;
      }));
    };
    const bulk = (hide) => { for (const m of p.models) queue(m, hide); drawModels(); };
    q.addEventListener("input", drawModels);
    wrap.append(el("div.card",
      el("div.mt-tools", el("label.mt-search", ico("search"), q), count, status, el("span.mp-grow"),
        el("button.btn.ghost.sm", { type: "button", on: { click: () => bulk(false) } }, "Show all"),
        el("button.btn.ghost.sm", { type: "button", on: { click: () => bulk(true) } }, "Hide all")),
      list));
    setCount();
    drawModels();
    return wrap;
  }

  /** Hand corrections for one model: AFH uses them over models.dev and the provider's own list. */
  function editModel(p, m) {
    const nameIn = el("input.inp", { value: m.name || m.id, placeholder: m.id, maxLength: 80 });
    const ctxIn = el("input.inp", { type: "number", min: 1000, value: m.context || "" });
    const outIn = el("input.inp", { type: "number", min: 256, value: m.output || "" });
    const effIn = el("input.inp", { value: (m.variants || []).join(", "), placeholder: "low, high, max" });
    const kinds = new Set(m.input || ["text"]);
    const checks = el("div.chk-row", ["image", "video", "audio", "pdf"].map((k) => {
      const box = el("input", { type: "checkbox", checked: kinds.has(k), on: { change: (e) => (e.target.checked ? kinds.add(k) : kinds.delete(k)) } });
      return el("label.chk", box, el("span", k));
    }));
    const save = async (reset) => {
      const body = reset ? {} : { name: nameIn.value.trim() && nameIn.value.trim() !== m.id ? nameIn.value.trim() : null, context: Number(ctxIn.value) || null, output: Number(outIn.value) || null, variants: effIn.value.split(",").map((v) => v.trim()).filter(Boolean), input: ["text", ...[...kinds].filter((k) => k !== "text")] };
      if (await guard(() => api.put(`/api/providers/${p.id}/models/${encodeURIComponent(m.id)}`, body), reset ? "Back to the catalog's facts" : "Saved")) { dlg.close(); reload(); }
    };
    const dlg = modal(el("div.m-body.dlg",
      el("h2", `Edit ${m.name}`),
      el("p.lead", "AFH reads these from models.dev and the provider. Correct them here if they are wrong; your values win."),
      field("Name", nameIn, m.name !== m.id ? `What AFH calls it. The provider still gets its id: ${m.id}` : "What AFH calls it in the chat and the picker. The provider still gets the id."),
      el("div.grid2", field("Context window (tokens)", ctxIn), field("Max output (tokens)", outIn)),
      field("Effort levels", effIn, "Comma-separated, as the API names them. “default” (no effort sent) is always offered."),
      field("Takes in besides text", checks),
      el("div.actions", m.overridden ? el("button.btn.ghost", { on: { click: () => save(true) } }, "Reset") : null, el("span", { style: { flex: 1 } }),
        el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Cancel"), el("button.btn.primary", { on: { click: () => save(false) } }, "Save"))), { small: true });
  }

  // ---- Connection -----------------------------------------------------------------------

  /** The Claude subscription: Claude Code's version and plan, the sign-in, and whether AFH's tool servers and skills go along. */
  function claudeCodeCard(p) {
    const head = el("p", "Asking Claude Code…");
    const tools = el("span");
    const card = el("div.card",
      el("div.card-head", el("div", el("h3", "Claude Code on this computer"), head)),
      row("Sign in again", "Claude Code's own sign-in opens in its own window.", el("button.btn.sm", { type: "button", on: { click: () => connectBrowserLogin("claude-code", afterSignIn) } }, ico("refresh"), "Sign in again")),
      row("Bring AFH's tool servers and skills", "Claude Code uses the MCP servers, connectors and skills you have in AFH, as well as its own. AFH stays connected to them; Claude Code only gets a local address.", tools),
      row("Bring Claude Code sessions", "Pick sessions from the terminal or the Claude app and carry them on here.", el("button.btn.sm", { type: "button", on: { click: () => document.dispatchEvent(new CustomEvent("afh:claude-import")) } }, ico("arrow-down"), "Pick sessions")));
    api.get("/api/claude-code/status").then((st) => {
      const plan = st.plan ? `${st.plan[0].toUpperCase()}${st.plan.slice(1)} plan` : "";
      head.textContent = st.signedIn ? [`Signed in${plan ? ` · ${plan}` : ""}`, st.version ? `Claude Code ${st.version}` : ""].filter(Boolean).join(" · ")
        : st.installed ? "Installed, not signed in. Sign in again to go on." : "Claude Code is not installed on this computer.";
      tools.replaceChildren(toggle(st.afhTools !== false, async (on) => { await guard(() => api.post("/api/claude-code/afh-tools", { enabled: on }), on ? "Claude Code gets AFH's tools" : "Claude Code uses only its own tools"); }));
    }).catch(() => { head.textContent = "Couldn't ask Claude Code."; });
    return card;
  }

  /** Antigravity on this computer: its version, the sign-in, the plan's quota, and opening its window. */
  function antigravityCard(p) {
    const head = el("p", "Asking Antigravity…");
    const quota = el("span.help");
    const card = el("div.card",
      el("div.card-head", el("div", el("h3", "Antigravity on this computer"), head)),
      row("Quota left", "What your Google AI plan has left for these models, as Antigravity reports it.", quota),
      row("Open Antigravity", "Sign in again there, or keep it open so it asks you here before each command.", el("button.btn.sm", { type: "button", on: { click: () => connectBrowserLogin("antigravity-app", afterSignIn) } }, ico("external"), "Open")));
    api.get("/api/antigravity-app/status").then((st) => {
      head.textContent = st.signedIn ? ["Signed in", st.version ? `Antigravity ${st.version}` : "", st.window ? "window open: it asks you here first" : "window closed"].filter(Boolean).join(" · ")
        : st.installed ? "Installed, not signed in. Open Antigravity to sign in." : "Antigravity is not installed on this computer.";
      quota.textContent = st.quotaLine || "—";
    }).catch(() => { head.textContent = "Couldn't ask Antigravity."; });
    return card;
  }

  function connectionTab(p) {
    const wrap = el("div");
    const signedIn = p.signedIn && p.login && p.login !== "openrouter";
    if (p.kind === "claude-code" || p.id === "claude-code") {
      wrap.append(claudeCodeCard(p));
    } else if (p.kind === "antigravity-app" || p.id === "antigravity-app") {
      wrap.append(antigravityCard(p));
    } else if (signedIn) {
      wrap.append(el("div.card",
        el("div.card-head", el("div", el("h3", "Sign-in"), el("p", p.account ? `Signed in as ${p.account}${(p.accounts?.length || 0) > 1 ? `, plus ${plural(p.accounts.length - 1, "more account")}` : ""}.` : "Signed in."))),
        row("Sign in again", "If the sign-in stopped working or expired.", el("button.btn.sm", { type: "button", on: { click: () => (["chatgpt-web", "gemini-web", "muse-web", "claude-code"].includes(p.login) ? connectBrowserLogin(p.login, afterSignIn) : signIn(p.login, { onDone: afterSignIn })) } }, ico("refresh"), "Sign in again")),
        row("Address", null, el("code.mv-code", p.base_url || ""))));
    } else {
      const box = el("div.card");
      wrap.append(box);
      providerForm(box, { existing: p });
    }
    wrap.append(el("div.card.danger-zone",
      row(p.enabled === false ? "Turned off" : "Turned on", p.enabled === false ? "Its models are hidden from the picker." : "Turn off to hide its models without removing it.",
        toggle(p.enabled !== false, async (on) => { if (await guard(() => api.post(`/api/providers/${p.id}/enabled`, { enabled: on }))) reload(); })),
      row(signedIn ? "Sign out and remove" : "Remove this provider", "Its keys, sign-ins and settings are deleted from AFH. Threads keep their history.",
        el("button.btn.sm.danger", { type: "button", on: { click: () => removeProvider(p) } }, ico("trash"), signedIn ? "Sign out" : "Remove"))));
    return wrap;
  }

  /** One form for a catalog provider, editing a configured one, or a custom endpoint. `done(out)` after saving. */
  function providerForm(box, { existing = null, cat = null, onCancel = null, done = null } = {}) {
    const isCustom = !cat && !(existing && existing.catalog);
    const catalogId = cat?.id || existing?.catalog || null;
    const known = catalogId ? data.catalog.find((c) => c.id === catalogId) : null;
    const f = {
      id: el("input.inp", { placeholder: "my-gateway", value: existing?.id || "", disabled: !!existing }),
      name: el("input.inp", { placeholder: "My gateway", value: existing?.name || known?.name || "" }),
      base_url: el("input.inp", { placeholder: known?.base_url || "http://localhost:11434/v1", value: existing?.base_url || (known?.params?.length ? "" : known?.base_url) || "" }),
      api_key: el("input.inp", { type: "password", placeholder: existing?.hasKey ? `Unchanged (${existing.keyHint})` : known && !known.needsKey ? "Optional" : "Paste your API key", autocomplete: "off" }),
      models: el("textarea.ta", { rows: 2, placeholder: "qwen3-coder:30b, llama4:scout — optional when the endpoint lists its models", value: (existing?.models || []).filter((m) => !m.fetched).map((m) => m.id).join(", ") }),
    };
    const paramFields = known?.params || [];
    const paramIns = Object.fromEntries(paramFields.map((x) => [x.name, el("input.inp", { placeholder: x.default || x.name, value: existing?.params?.[x.name] || x.default || "" })]));
    let kind = existing?.kind || known?.kind || "openai";
    const kindSeg = el("div.seg", [["openai", "OpenAI-compatible"], ["anthropic", "Anthropic"], ["gemini", "Gemini"]].map(([v, l]) => el(`button${v === kind ? ".on" : ""}`, { type: "button", on: { click: (e) => {
      kind = v; kindSeg.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget));
    } } }, l)));
    const advanced = !!known && !known.customUrl && !existing;
    const urlField = field(known && !known.customUrl ? "Base URL" : "Base URL", f.base_url, known && !known.customUrl ? "Only change this for a proxy or a regional address." : null);
    const more = advanced ? el("details.pf-more", el("summary", "Advanced: address and model ids"), urlField, field("Model ids", f.models, "Comma-separated, exactly as the endpoint names them. Empty uses the list the endpoint reports.")) : null;
    const submit = el("button.btn.primary", { type: "button" }, existing ? "Save changes" : "Connect");
    submit.addEventListener("click", async () => {
      submit.disabled = true;
      const body = { id: existing?.id || (isCustom ? f.id.value.trim() : catalogId), catalog: isCustom ? null : catalogId, kind, name: f.name.value, base_url: f.base_url.value, api_key: f.api_key.value, models: f.models.value,
        params: Object.fromEntries(Object.entries(paramIns).map(([k, inp]) => [k, inp.value.trim()])) };
      const out = await guard(() => api.post("/api/providers", body), existing ? "Saved" : `${body.name || body.id} connected`);
      submit.disabled = false;
      if (!out) return;
      if (done) done(out); else reload({ provider: out.id, tab: "accounts" });
    });
    box.replaceChildren(
      el("div.card-head", el("div", el("h3", existing ? "Connection" : known ? `Connect ${known.name}` : "Custom endpoint"),
        el("p", existing ? "Change the key, address or model list." : known?.hint || (isCustom ? "Any server that speaks the OpenAI, Anthropic or Gemini API." : "Your key is stored only on this computer, in ~/.afh/providers.json."))),
        known?.docs ? el("button.btn.ghost.sm", { type: "button", on: { click: () => native.openExternal(known.docs) } }, ico("external"), "Get a key") : null),
      el("div.card-body.pf",
        known?.login && !existing ? el("div.pf-signin", ico("user"), el("span", "Have an account with a plan?"), el("button.btn.sm.primary", { type: "button", on: { click: () => signIn(known.login, { onDone: afterSignIn }) } }, "Sign in instead")) : null,
        isCustom ? field("API format", kindSeg) : null,
        isCustom ? el("div.grid2", field("Name", f.name), field("Id", f.id, "Lowercase letters and dashes")) : null,
        paramFields.length ? el("div.grid2", paramFields.map((x) => field(x.label, paramIns[x.name], `Also read from ${x.name}.`))) : null,
        field(existing ? "API key of the account in use" : "API key", f.api_key, known?.env?.[0] ? `AFH also reads ${known.env[0]} from your environment.` : null),
        advanced ? more : urlField,
        advanced ? null : field("Model ids", f.models, "Comma-separated, exactly as the endpoint names them. Empty uses the list the endpoint reports."),
        el("div.actions", onCancel ? el("button.btn.ghost", { type: "button", on: { click: onCancel } }, "Back") : null, submit)));
    setTimeout(() => (isCustom && !existing ? f.id : paramFields.length && !existing ? Object.values(paramIns)[0] : f.api_key).focus(), 60);
  }

  // ======================================================================================
  // Connect: sign-ins, API keys, this computer and custom endpoints in one place
  // ======================================================================================

  function openConnect(start = "signin") {
    const shell = el("div.cn-modal");
    const dlg = modal(shell, { small: true });
    dlg.box.classList.add("cn-box");
    connectView(shell, { start, close: () => dlg.close() });
  }

  function connectView(host, { inline = false, start = "signin", close = null } = {}) {
    const byId = Object.fromEntries(data.configured.map((p) => [p.id, p]));
    const available = data.catalog.filter((c) => !c.configured);
    const FEATURED = ["openai", "anthropic", "gemini", "openrouter", "kimi", "zai-coding", "deepseek", "qwen", "xai", "mistral", "groq", "azure", "amazon-bedrock", "ollama", "lmstudio"];
    const keyed = available.filter((c) => c.needsKey !== false && !LOCAL_IDS.has(c.id))
      .sort((a, b) => (FEATURED.indexOf(a.id) + 1 || 99) - (FEATURED.indexOf(b.id) + 1 || 99) || a.name.localeCompare(b.name));
    let cat = start;
    let query = "";
    const free = data.catalog.filter((c) => c.free);
    const CATS = [["signin", "Sign in", "user", "With a plan you pay for"], free.length ? ["free", "Free models", "sparkle", "No account, no key"] : null, ["key", "API key", "key", `${keyed.length} providers`], ["local", "This computer", "monitor", "Free and private"], ["custom", "Custom endpoint", "code", "Any compatible server"], ["shared", "Share code", "clipboard", "From another AFH"]].filter(Boolean);
    const q = el("input.cn-q", { placeholder: "Search providers: OpenAI, Gemini, Kimi, Ollama…", spellcheck: false, autocomplete: "off" });
    const rail = el("div.cn-rail");
    const list = el("div.cn-list");
    const stage = el("div.cn-stage", list);
    const finish = (out) => { close?.(); reload({ provider: out?.id || null, tab: "accounts" }); };
    const doSignIn = (x) => { close?.(); x.custom ? connectBrowserLogin(x.method, afterSignIn) : signIn(x.method, { onDone: afterSignIn }); };
    const keyForm = (c) => {
      const box = el("div.card.cn-form");
      stage.replaceChildren(box);
      box.classList.add("in-fwd");
      providerForm(box, { cat: c, onCancel: () => { stage.replaceChildren(list); drawList(); }, done: finish });
    };
    const entry = (opts2) => el(`button.cn-item${opts2.on ? ".on" : ""}`, { type: "button", disabled: !!opts2.on, on: { click: opts2.click } },
      opts2.icon && !providerLogo(opts2.id, opts2.title, opts2.url) ? el("span.cn-ic", ico(opts2.icon)) : mono(opts2.title, opts2.id || opts2.title, "", opts2.url),
      el("span.cn-text", el("b", opts2.title, opts2.tag ? el("span.cn-tag", opts2.tag) : null), el("span", opts2.sub)),
      el("span.cn-go", opts2.on ? el("span.cn-done", ico("check"), "Connected") : { html: icon("chev") }));
    const signInItems = () => SIGN_INS.map((x) => {
      const have = byId[x.provider];
      const on = have && (have.signedIn || (x.method === "openrouter" && have.hasKey));
      return entry({ id: x.provider, icon: x.icon, title: x.name, sub: on ? (have.account ? `Signed in as ${have.account}` : "Connected") : x.sub, on, tag: x.warning ? "read first" : null, click: () => doSignIn(x) });
    });
    const keyItems = (pool) => pool.map((c) => entry({ id: c.id, title: c.name, sub: [c.params?.length ? `needs ${c.params.map((x) => x.label.toLowerCase()).join(", ")}` : null, c.models ? plural(c.models, "model") : null, c.kind !== "openai" ? c.kind : null].filter(Boolean).join(" · ") || "API key",
      tag: c.login ? "or sign in" : null, click: () => keyForm(c) }));
    // A gateway that gives models away: what it is, what it costs you (nothing, but it may be logged), what is free
    // right now, and one button. The list is asked for without a key, exactly as it will be used.
    const freeCard = (c) => {
      const have = byId[c.id];
      const now = el("div.cf-now", el("div.cn-scan", el("span.spinner"), "Asking what is free right now…"));
      const go = el("button.btn.primary", { type: "button", disabled: !!have }, have ? ico("check") : ico("plug"), have ? "Connected" : "Connect, no key");
      go.addEventListener("click", async () => {
        go.disabled = true;
        const out = await guard(() => api.post("/api/providers", { catalog: c.id, id: c.id }), `${c.name} connected`);
        if (out) finish(out); else go.disabled = false;
      });
      api.get(`/api/providers/free-models?catalog=${encodeURIComponent(c.id)}`).then((r) => {
        if (!r.models?.length) { now.replaceChildren(el("div.cf-none", ico("alert"), r.error ? `Couldn't ask right now: ${r.error}` : "Nothing is free there at the moment.")); return; }
        now.replaceChildren(el("div.cf-lbl", "Free right now"), el("div.cf-models", r.models.map((m, i) => el("span.cf-model", { style: `--i:${Math.min(i, 16)}`, title: m.id },
          modelLogo(m.id, m.name) ? el("span.cf-logo", { html: modelLogo(m.id, m.name) }) : null, el("b", m.name.replace(/\s*\(free\)\s*$/i, "")),
          el("small", [m.context ? fmtTokens(m.context) : null, m.image ? "images" : null, m.reasoning ? "thinks" : null].filter(Boolean).join(" · "))))));
      }).catch((e) => now.replaceChildren(el("div.cf-none", ico("alert"), `Couldn't ask right now: ${e.message}`)));
      return el("div.cn-free",
        el("div.cf-head", mono(c.name, c.id, "", c.base_url), el("div.cf-title", el("b", c.name), el("span", have && !have.hasKey ? "Connected without a key" : "Free models, straight from its gateway")), go),
        el("div.cf-facts", el("span", ico("user"), "No account"), el("span", ico("key"), "No key"), el("span", ico("clock"), "About 200 requests an hour"), el("span.warn", ico("eye"), "May be logged")),
        el("p.cf-note", c.notice || ""),
        now,
        el("p.cf-foot", "Have a key for it? Connect, then add the key on its page to open its paid models too."));
    };
    const drawList = () => {
      rail.querySelectorAll(".cn-cat").forEach((b) => b.classList.toggle("on", !query && b.dataset.cat === cat));
      const parts = [];
      if (query) {
        const words = query.split(/\s+/);
        const hit = (s) => words.every((w) => s.toLowerCase().includes(w));
        const s = SIGN_INS.filter((x) => hit(`${x.name} ${x.provider} ${x.sub}`));
        const k = keyed.filter((c) => hit(`${c.name} ${c.id}`)).slice(0, 60);
        if (s.length) parts.push(el("div.cn-group", "Sign in"), ...signInItems().filter((_, i) => s.includes(SIGN_INS[i])));
        if (k.length) parts.push(el("div.cn-group", "API key"), ...keyItems(k));
        const fr = free.filter((c) => hit(`${c.name} ${c.id} free`));
        if (fr.length) parts.push(el("div.cn-group", "Free models"), ...fr.map((c) => entry({ id: c.id, title: c.name, url: c.base_url, sub: "Free models · no account, no key", on: !!byId[c.id],
          click: () => { q.value = ""; query = ""; cat = "free"; drawList(); } })));
        if (!parts.length) parts.push(el("div.cn-empty", ico("search"), el("b", "No provider by that name"), el("span", "Add it as a custom endpoint if it speaks the OpenAI, Anthropic or Gemini API."),
          el("button.btn.sm", { type: "button", on: { click: () => { q.value = ""; query = ""; cat = "custom"; drawList(); } } }, ico("code"), "Custom endpoint")));
      } else if (cat === "signin") {
        parts.push(el("p.cn-lead", "Use a plan you already pay for, no API key. Anthropic doesn't allow Claude Pro or Max in other apps: use an API key for Claude, or Claude through Copilot."), ...signInItems());
      } else if (cat === "free") {
        parts.push(el("p.cn-lead", "Models you can use right now without an account, a plan or a key. Good for trying AFH and for everyday work that isn't private."), ...free.map(freeCard));
      } else if (cat === "key") {
        parts.push(el("p.cn-lead", "Paste a key from the provider's website. Keys stay on this computer."), ...keyItems(keyed.slice(0, 80)));
        if (keyed.length > 80) parts.push(el("div.cn-more", `${keyed.length - 80} more. Search to find them.`));
      } else if (cat === "local") {
        const box = el("div.cn-local", el("div.cn-scan", el("span.spinner"), "Looking for Ollama, LM Studio, vLLM, llama.cpp and Jan…"));
        parts.push(el("p.cn-lead", "Models running on this computer: free, private, no key."), box);
        api.get("/api/providers/detect-local").then((found) => {
          box.replaceChildren(...(found.length ? found.map((srv) => entry({ id: srv.catalog || srv.id || srv.name, icon: "monitor", title: srv.name, on: srv.configured,
            sub: `${plural(srv.models.length, "model")} · ${srv.base_url}`, click: async (e) => {
              e.currentTarget.disabled = true;
              const body = srv.catalog ? { catalog: srv.catalog, id: srv.catalog } : { id: srv.id, name: srv.name, kind: "openai", base_url: srv.base_url };
              const out = await guard(() => api.post("/api/providers", body), `${srv.name} added with ${plural(srv.models.length, "model")}`);
              if (out) finish(out); else e.currentTarget.disabled = false;
            } })) : [el("div.cn-empty", ico("monitor"), el("b", "Nothing running right now"), el("span", "Start Ollama, LM Studio, vLLM, llama.cpp or Jan, then look again."),
            el("button.btn.sm", { type: "button", on: { click: () => drawList() } }, ico("refresh"), "Look again"))]));
        }).catch((e) => box.replaceChildren(el("div.cn-empty", ico("alert"), el("b", "Couldn't look"), el("span", e.message))));
      } else if (cat === "custom") {
        const box = el("div.card.cn-form");
        parts.push(box);
        providerForm(box, { done: finish });
      } else if (cat === "shared") {
        const box = el("div.sh-inline");
        parts.push(el("p.cn-lead", "Someone shared a provider with you from their AFH: its address, models, effort levels and, if they chose, its accounts. Paste their code."), box);
        pasteView(box, { done: finish });
      }
      list.replaceChildren(...parts);
      list.scrollTop = 0;
    };
    rail.append(...CATS.map(([id, label, ic, sub]) => el("button.cn-cat", { type: "button", dataset: { cat: id }, on: { click: () => { cat = id; q.value = ""; query = ""; stage.replaceChildren(list); drawList(); } } },
      ico(ic), el("span", el("b", label), el("small", sub)))));
    q.addEventListener("input", () => { query = q.value.trim().toLowerCase(); stage.replaceChildren(list); drawList(); });
    host.append(
      inline ? null : el("div.cn-head", el("div", el("h2", "Connect a provider"), el("p", "Pick how you want to connect. You can add more accounts to it afterwards.")),
        el("button.icon-btn", { type: "button", title: "Close", html: icon("x"), on: { click: () => close?.() } })),
      el("label.cn-search", ico("search"), q),
      el("div.cn-cols", rail, stage));
    drawList();
    if (!inline) setTimeout(() => q.focus(), 40);
  }

  // ======================================================================================
  // Share a provider, and add one someone shared (engine/share.py)
  // ======================================================================================

  function shareProvider(p) {
    const n = p.accounts?.length || 0;
    const shown = p.models.filter((m) => !m.hidden);
    const efforts = shown.filter((m) => m.variants?.length).length;
    const custom = p.models.filter((m) => m.overridden).length;
    // The Claude subscription: AFH has no Claude sign-in to give, and a plan is for one person, so the code carries
    // only the settings and is made only after the user has read what sharing an account can cost
    const claude = p.kind === "claude-code" || p.login === "claude-code" || p.id === "claude-code";
    const bridged = claude || p.kind === "antigravity-app" || p.id === "antigravity-app";
    let secrets = n > 0 && !bridged;
    let accepted = !claude;
    const pw = el("input.inp", { type: "password", placeholder: "No password", autocomplete: "new-password" });
    const accLine = el("span");
    const drawAcc = () => accLine.replaceChildren(claude ? "Never included: the other computer signs in to its own Claude Code"
      : bridged ? "Never included: the other computer signs in to its own Antigravity"
      : n ? (secrets ? `${plural(n, "account")}, keys and sign-ins included` : `${plural(n, "account")} left out: they add their own`) : "No account: they add their own key");
    drawAcc();
    const warn = el("div.sh-warn", { hidden: !secrets }, ico("alert"),
      el("span", "Anyone with this code can use these accounts as you do, until you remove the key or sign out. Send it only to people you trust, and lock it with a password when it goes through a chat app."));
    const what = el("div.sh-what",
      el("div.sh-what-row", ico("globe"), el("b", "Connection"), el("span", p.base_url || "Built in")),
      el("div.sh-what-row", ico("cpu"), el("b", "Models"), el("span", [`${shown.length} in the picker`, p.models.length > shown.length ? `${p.models.length - shown.length} hidden` : null,
        efforts ? `${efforts} with effort levels` : null, custom ? `${custom} you changed` : null].filter(Boolean).join(" · "))),
      el("div.sh-what-row", ico("key"), el("b", "Accounts"), accLine));
    const result = el("div.sh-done", { hidden: true });
    const copyBtn = el("button.btn.primary", { type: "button", disabled: !accepted }, ico("copy"), "Copy share code");
    const risk = claude ? el("div.sh-bad.sh-risk", ico("alert"), el("div",
      el("b", "A Claude plan is for one person"),
      el("span", "If someone else signs in with your Claude account, that is account sharing. Anthropic's terms forbid it, and the account can be limited or banned. Share this only with a computer of your own, or with someone who signs in with their own Claude account."),
      el("label.sh-accept", el("input", { type: "checkbox", on: { change: (e) => { accepted = e.target.checked; copyBtn.disabled = !accepted; } } }),
        el("span", "I understand. Only I use my Claude account")))) : null;
    let last = "";
    const reset = () => { if (last) { last = ""; result.hidden = true; copyBtn.replaceChildren(ico("copy"), "Copy share code"); } };
    pw.addEventListener("input", reset);
    copyBtn.addEventListener("click", async () => {
      copyBtn.disabled = true;
      if (!accepted) return;
      const out = await guard(() => api.post(`/api/providers/${p.id}/share`, { secrets, password: pw.value, ...(claude ? { acceptRisk: true } : {}) }));
      copyBtn.disabled = false;
      if (!out?.code) return;
      last = out.code;
      await copyText(out.code);
      result.hidden = false;
      result.replaceChildren(ico("check"), el("div",
        el("b", out.locked ? "Copied, locked with your password" : "Copied"),
        el("span", `Send it to them${out.locked ? ", and the password separately" : ""}. In AFH they open Settings → Models & accounts → Paste, and ${p.name} is ready in one click.`)));
      copyBtn.replaceChildren(ico("copy"), "Copy again");
      toast(`${p.name} share code copied`, "ok", 1800);
    });
    const dlg = modal(el("div.m-body.dlg.sh-dlg",
      el("div.sh-head", mono(p.name, p.id, "lg", p.base_url, familyLogo(shownModels(p))), el("div", el("h2", `Share ${p.name}`),
        el("p.lead", "One code that adds this provider to another AFH exactly as you have it: the logo, the address, the models, the effort levels and every setting."))),
      what,
      risk,
      n && !bridged ? el("div.sh-opt", el("div", el("b", "Include keys and sign-ins"), el("span", "Off shares only the settings.")),
        toggle(secrets, (v) => { secrets = v; warn.hidden = !v; drawAcc(); reset(); })) : null,
      el("div.sh-opt", el("div", el("b", ico("lock"), "Password"), el("span", "Optional. They type it when they paste the code.")), pw),
      warn, result,
      el("div.actions", el("button.btn.ghost", { type: "button", on: { click: () => dlg.close() } }, "Close"), copyBtn)), { small: true });
    dlg.box.classList.add("sh-box");
  }

  function openPaste() {
    const host = el("div.m-body.dlg.sh-dlg");
    const dlg = modal(host, { small: true });
    dlg.box.classList.add("sh-box");
    host.append(el("div.sh-head", el("span.sh-icon", ico("clipboard")), el("div", el("h2", "Add a shared provider"),
      el("p.lead", "Paste the code someone copied with Share. AFH adds the provider with their settings, and their accounts if they included them."))));
    const box = el("div");
    host.append(box);
    pasteView(box, { done: (out) => { dlg.close(); reload({ provider: out?.id || null, tab: "accounts" }); }, onCancel: () => dlg.close() });
  }

  function pasteView(host, { done, onCancel = null }) {
    const ta = el("textarea.inp.sh-code", { rows: 3, spellcheck: false, autocomplete: "off", placeholder: "AFH-PROVIDER-1:…" });
    const pw = el("input.inp", { type: "password", placeholder: "Password", autocomplete: "off" });
    const pwMsg = el("div.help.sh-pw-msg");
    const pwBox = el("div.sh-pw", { hidden: true }, el("label", ico("lock"), "This code is locked"), pw, pwMsg);
    const out = el("div.sh-preview");
    const go = el("button.btn.primary", { type: "button", disabled: true }, ico("plus"), "Add");
    let pre = null, mode = "replace", makeDefault = false, seq = 0, timer = 0;

    const read = async () => {
      const code = ta.value.trim();
      const mine = ++seq;
      pre = null;
      go.disabled = true;
      if (!code) { out.replaceChildren(); pwBox.hidden = true; return; }
      out.replaceChildren(el("div.sh-reading", el("span.spinner"), "Reading the code…"));
      let r;
      try { r = await api.post("/api/provider-share/read", { code, password: pw.value }); } catch (e) { if (mine === seq) out.replaceChildren(el("div.sh-bad", ico("alert"), el("span", e.message))); return; }
      if (mine !== seq) return;
      if (r.needsPassword) {
        pwBox.hidden = false;
        pwMsg.textContent = r.wrongPassword ? "That password doesn't open it." : "Ask the person who shared it for the password.";
        pwBox.classList.toggle("bad", !!r.wrongPassword);
        out.replaceChildren();
        if (!r.wrongPassword) setTimeout(() => pw.focus(), 30);
        return;
      }
      pwBox.hidden = !pw.value;
      pwBox.classList.remove("bad");
      pwMsg.textContent = pw.value ? "Unlocked." : "";
      pre = r;
      mode = r.exists ? "replace" : "new";
      makeDefault = !!r.defaultModel && !S.settings.defaultModel;
      draw();
    };
    const later = () => { clearTimeout(timer); timer = setTimeout(read, 250); };
    ta.addEventListener("input", later);
    pw.addEventListener("input", later);
    pw.addEventListener("keydown", (e) => e.key === "Enter" && read());

    const draw = () => {
      const r = pre;
      const n = r.accounts.length;
      const label = { new: `Add ${r.name}`, replace: `Replace ${r.existingName || r.name}`, accounts: `Add ${plural(n, "account")}`, copy: "Add as a second provider" }[mode];
      go.replaceChildren(ico(mode === "replace" ? "refresh" : "plus"), label);
      go.disabled = mode === "accounts" && !n;
      const defModel = r.defaultModel && r.models.find((m) => m.id === r.defaultModel.id);
      out.replaceChildren(el("div.sh-card",
        el("div.sh-card-top", mono(r.name, r.id, "lg", r.base_url, familyLogo(r.models)),
          el("div.sh-card-text", el("b", r.name), el("code", r.base_url || "Built in"))),
        el("div.sh-facts",
          el("span", ico("cpu"), `${r.shownCount} models`),
          r.effortModels ? el("span", ico("sliders"), `${r.effortModels} with effort levels`) : null,
          el("span", ico("key"), n ? plural(n, "account") : "No account"),
          r.secrets ? null : el("span.dim", "Settings only")),
        n ? el("div.sh-accs", r.accounts.map((a) => el("span.sh-acc", el("span.sh-av", { style: { "--h": String(hue(a.label)) } }, initials(a.label)), el("i", a.label), el("small", a.kind === "signin" ? "sign-in" : "key")))) : null,
        !n ? el("div.sh-note", ico("info"), el("span", "Add your own key or sign in after it's added.")) : null,
        r.local ? el("div.sh-note.warn", ico("alert"), el("span", `Its address (${r.local}) is on the sharer's own computer or network. It works only where ${r.local} can be reached.`)) : null,
        r.signInNote ? el("div.sh-note", ico("info"), el("span", r.signInNote)) : null,
        r.exists ? el("div.sh-mode", el("b", `You already have ${r.existingName || r.name}`),
          el("div.seg", [["replace", "Replace mine"], n ? ["accounts", "Add only its accounts"] : null, ["copy", "Keep both"]].filter(Boolean).map(([v, l]) =>
            el(`button${mode === v ? ".on" : ""}`, { type: "button", on: { click: () => { mode = v; draw(); } } }, l))),
          el("span.help", mode === "replace" ? "Your settings and accounts for it are replaced with the shared ones."
            : mode === "accounts" ? "Your settings stay. Its accounts join yours; ones you already have aren't added twice."
              : `The shared one is added next to yours as "${r.name} (shared)".`)) : null,
        defModel && mode !== "accounts" ? el("label.sh-check", el("input", { type: "checkbox", checked: makeDefault, on: { change: (e) => { makeDefault = e.target.checked; } } }),
          el("span", `Make ${defModel.name}${r.defaultModel.variant ? ` (${r.defaultModel.variant})` : ""} my default model`)) : null));
    };

    go.addEventListener("click", async () => {
      if (!pre) return;
      go.disabled = true;
      const res = await guard(() => api.post("/api/provider-share/apply", { code: ta.value, password: pw.value, mode: pre.exists ? mode : "replace", makeDefault }));
      go.disabled = false;
      if (!res) return;
      toast(res.mode === "accounts" ? `${plural(res.added, "account")} added to ${res.name}` : `${res.name} is ready`, "ok", 2200);
      done?.({ id: res.providerID });
    });

    host.append(field("Share code", ta), pwBox, out,
      el("div.actions", onCancel ? el("button.btn.ghost", { type: "button", on: { click: onCancel } }, "Cancel") : null, go));
    // the code is usually already on the clipboard: take it from there
    setTimeout(() => ta.focus(), 30);
    (async () => {
      try {
        const clip = await navigator.clipboard.readText();
        if (clip && clip.includes("AFH-PROVIDER-1") && !ta.value) { ta.value = clip.trim(); read(); }
      } catch { /* no clipboard access: they paste it */ }
    })();
  }

  function logoMark() { return el("span.mv-logo", ico("sparkle")); }

  if (opts.connect || opts.open === "__new__") setTimeout(() => openConnect(opts.open === "__new__" ? "custom" : "signin"), 120);
  draw();
}

const row = (title, sub, control) => el("div.row", el("div.rl", el("b", title), sub ? el("span", sub) : null), control);
