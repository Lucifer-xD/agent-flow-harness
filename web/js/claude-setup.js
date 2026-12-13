// The Claude subscription on a machine, set up from here a step at a time: Anthropic's own installer, Claude Code's own
// sign-in, then the plan's models in AFH. On a machine with a screen the sign-in opens in Claude Code's own window. On
// one without (a server) AFH runs the same sign-in there, shows its link here, and hands it the code its page gives:
// the code goes to Claude Code on that machine and nowhere else. Data: engine/claudecode.py setup(), reached as
// POST /api/claude-code/setup (this computer) or the agent's `login` request with plan "claude" (where Rafiq lives).

import { api, native } from "./api.js";
import { copyText, el, ico, modal } from "./ui.js";

/** How to reach the set-up: this computer, or the machine Rafiq lives on. */
export const claudeHere = (body) => api.post("/api/claude-code/setup", body || {});
export const claudeAtAgent = async (body) => (await api.post("/api/agent/chat/login", { plan: "claude", ...(body || {}) })).claude;

/** The steps, drawn from the machine's own answer and kept current. `call(body)` reaches it; `name` is how the machine
 *  is called in the text; `onReady` runs once when the plan's models are in AFH. Returns {el, stop}. */
export function claudeSetupBox({ call, name = "this computer", onReady }) {
  const box = el("div.cc-setup");
  let st = null, timer = 0, stopped = false, busy = "", error = "", told = false, typed = "";

  const step = (n, title, done, ...more) => el(`div.cc-step${done ? ".done" : ""}`,
    el("span.cc-num", done ? ico("check") : String(n)), el("div.cc-body", el("b", title), ...more));
  const wait = (text) => el("div.signin-status", el("span.spinner"), ` ${text}`);

  const run = async (body, label) => {
    if (busy) return;
    busy = label || "…"; error = ""; draw();
    try { st = await call(body); } catch (e) { error = e.message; }
    busy = ""; draw(); plan();
  };
  const plan = () => {
    clearTimeout(timer);
    if (stopped || !st) return;
    const lg = st.login?.state;
    const fast = st.installing || st.window || lg === "starting" || lg === "checking";
    const slow = lg === "link" || (st.installed && !st.signedIn && !lg);
    if (!fast && !slow) return;
    timer = setTimeout(async () => {
      if (stopped) return;
      if (!busy) { try { st = await call({ op: "status" }); error = ""; } catch { /* the next look */ } draw(); }
      plan();
    }, fast ? 1500 : 4000);
  };

  const draw = () => {
    if (!st) { box.replaceChildren(error ? el("div.ag-error", error) : wait(`Looking at ${name}…`),
      error ? el("button.btn.sm", { type: "button", on: { click: () => run({ op: "status" }) } }, "Try again") : null); return; }
    const installed = !!st.installed, signed = installed && !!st.signedIn, ready = signed && !!st.connected;
    const lg = st.login || null;
    const one = installed ? step(1, `Claude Code ${st.version || ""} is on ${name}`.trim(), true)
      : step(1, "Put Claude Code there", false,
        el("div.help", "Anthropic's own installer, straight from claude.ai. Nothing is changed in it."),
        st.installing || busy === "install" ? wait("Installing Claude Code. A minute or two…")
          : el("button.btn.primary.sm", { type: "button", on: { click: () => run({ op: "install" }, "install") } }, ico("download"), "Install Claude Code"),
        st.installError ? el("div.ag-error", st.installError) : null);
    let two;
    if (signed) two = step(2, `Signed in${st.plan ? ` · ${st.plan} plan` : ""}`, true,
      st.subscription ? null : el("div.help", "Signed in with an API key: your Console account pays, not a plan."));
    else if (!installed) two = step(2, "Sign in to Claude", false);
    else if (lg?.state === "link" || lg?.state === "checking") {
      const code = el("input.inp", { placeholder: "Paste the code here", spellcheck: false, autocomplete: "off", value: typed, disabled: lg.state === "checking" });
      const send = () => { const v = code.value.trim(); if (v) { typed = ""; run({ op: "code", code: v }, "code"); } };
      code.addEventListener("input", () => { typed = code.value; });
      code.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); send(); } });
      two = step(2, "Sign in to Claude", false,
        el("div.cc-sub", el("span.cc-n", "1"), el("div", "Open Claude's sign-in page and sign in with your own account.",
          el("div.cc-row", el("button.btn.primary.sm", { type: "button", on: { click: () => native.openExternal(lg.url) } }, ico("external"), "Open the sign-in page"),
            el("button.btn.ghost.sm", { type: "button", on: { click: () => copyText(lg.url) } }, ico("copy"), "Copy the link")))),
        el("div.cc-sub", el("span.cc-n", "2"), el("div", "The page shows a code. Paste it here:",
          el("div.cc-row", code, el("button.btn.primary.sm", { type: "button", disabled: lg.state === "checking", on: { click: send } }, "Finish")))),
        lg.state === "checking" || busy === "code" ? wait("Claude Code is checking the code…") : null,
        lg.error ? el("div.ag-error", lg.error) : null,
        el("div.help", `The code goes to Claude Code on ${name} and nowhere else. AFH doesn't keep it.`));
    } else if (lg?.state === "starting" || busy === "start") two = step(2, "Sign in to Claude", false, wait("Starting Claude Code's sign-in…"));
    else if (st.window) two = step(2, "Sign in to Claude", false, wait(`Finish signing in in Claude Code's window on ${name}. AFH goes on by itself.`));
    else two = step(2, "Sign in to Claude", false,
      el("div.help", st.headless ? "You get a link to Claude's own sign-in page, and bring back the code it shows." : "Claude Code's own sign-in opens in its window, then Anthropic's page in your browser."),
      lg?.state === "failed" && lg.error ? el("div.ag-error", lg.error) : null,
      el("button.btn.primary.sm", { type: "button", on: { click: () => run({ op: "start" }, "start") } }, ico("external"), lg?.state === "failed" ? "Start again" : "Sign in"));
    const three = ready ? step(3, "The Claude models are in the model list", true)
      : step(3, "Add the Claude models to AFH", false,
        signed ? (busy === "connect" ? wait("Adding the Claude models…")
          : el("button.btn.primary.sm", { type: "button", on: { click: () => run({ op: "connect" }, "connect") } }, ico("check"), "Add them")) : null);
    box.replaceChildren(one, two, three, error ? el("div.ag-error", error) : null);
    if (ready && !told) { told = true; onReady?.(st); }
  };

  draw();
  run({ op: "status" });
  return { el: box, stop: () => { stopped = true; clearTimeout(timer); } };
}

/** The set-up in a window of its own. `agent: true` sets up the machine Rafiq lives on. */
export function openClaudeSetup({ agent = false, name, onReady } = {}) {
  const where = name || (agent ? "Rafiq's machine" : "this computer");
  const setup = claudeSetupBox({ call: agent ? claudeAtAgent : claudeHere, name: where, onReady });
  const dlg = modal(el("div.m-body.signin", { style: { padding: "24px" } },
    el("h2", agent ? "Claude subscription for Rafiq" : "Connect your Claude subscription"),
    el("p.lead", `AFH runs the official Claude Code program on ${where} and shows everything it writes, reads, runs and asks right in the thread. `
      + "You sign in on Anthropic's own page with your own account, and every message is billed to your own plan. Each computer or server uses its own Claude Code, signed in there."),
    setup.el,
    el("p.help", { style: { marginTop: "12px" } }, "Anthropic's own terms apply to your account: one person, your own plan, ordinary use. AFH does not change Claude Code."),
    el("div.actions", el("span", { style: { flex: 1 } }), el("button.btn.ghost", { on: { click: () => dlg.close() } }, "Close"))),
  { small: true, onClose: () => setup.stop() });
  return dlg;
}
