// The Agent: the user's other computers on the AFH account, and the always-on one they hand work to.
// A button in the sidebar says who the agent is and whether it is awake; the page lets the user give it
// a task in their own words (no thread, no model on this side), follow every task sent to it (by them or
// by a model with the `agent` tool), and see the tasks this computer is doing for the others.

import { api } from "./api.js";
import { openAccount } from "./settings-remote.js";
import { ago, el, ico, icon, markdownDone, modal, toast } from "./ui.js";

const ENDED = ["done", "failed", "stopped"];
const WORD = { working: "Working", waiting: "Waiting for you", done: "Done", failed: "Failed", stopped: "Stopped" };

let data = null; // the last overview from /api/agent
let page = null; // the open page: { load, close }

const others = () => (data?.computers || []);
const ready = (c) => !!(c.online && c.info?.accept);
/** The computer a task goes to when none is named: the one the user picked, else the only one that can take it. */
function agentOf() {
  const list = others();
  return list.find((c) => c.id === data?.agent) || (list.filter(ready).length === 1 ? list.find(ready) : null) || (list.length === 1 ? list[0] : null);
}
const running = () => (data?.sent || []).filter((t) => !ENDED.includes(t.state)).length;

/** The sidebar's Agent button: who it is, and whether it is awake or busy. */
export async function refreshAgentButton(fresh = false) {
  const btn = document.getElementById("btn-agent");
  if (!btn) return;
  try { data = await api.get("/api/agent" + (fresh ? "?fresh=true" : "")); } catch { return; }
  const a = agentOf(), n = running();
  btn.dataset.state = !data.signedIn ? "out" : !a ? "none" : !a.online ? "off" : n ? "busy" : ready(a) ? "on" : "closed";
  btn.querySelector(".ag-name").textContent = a ? a.name : "Agent";
  btn.querySelector(".ag-sub").textContent = !data.signedIn ? "Set up your agent" : !a ? (others().length ? "Choose your agent" : "Add a computer")
    : !a.online ? "Asleep" : n ? `${n} task${n === 1 ? "" : "s"} running` : ready(a) ? "Awake · ready" : "Not taking tasks";
  btn.title = a ? `Your agent: ${a.name}` : "Your agent: an always-on AFH on another computer of yours";
}

/** A task changed state (the engine says so): the button and the open page follow, and a finished one is announced. */
export function onAgentEvent(ev, notify) {
  const t = ev.data?.task;
  if (t && ENDED.includes(t.state) && !t.thread) {
    const text = `${t.name} ${t.state === "done" ? "finished" : t.state === "failed" ? "could not finish" : "stopped"}: ${t.title}`;
    toast(text, t.state === "done" ? "ok" : "err", 7000);
    notify?.(t.state === "done" ? "done" : "error", t.name, t.title, () => openAgent());
  }
  refreshAgentButton();
  page?.load();
}

function stateOf(c) {
  if (!c.online) return ["off", c.lastSeen ? `Asleep · last seen ${ago(c.lastSeen * 1000)}` : "Asleep · never connected"];
  if (!c.info) return ["closed", "Awake · an older AFH"];
  if (!c.info.accept) return ["closed", "Awake · not taking tasks"];
  return ["on", c.info.mode === "full" ? "Awake · works on its own" : "Awake · asks its user before risky steps"];
}

export function openAgent(ctx) {
  if (page) return;
  const open = new Set(); // tasks whose report is unfolded
  let tab = "sent", timer = 0, drawn = "";
  const drafts = { task: "", replies: {} }; // what the user is typing survives a redraw
  const body = el("div.ag-body");
  const root = el("div.m-body.agent-page", body);
  const m = modal(root, { onClose: () => { clearTimeout(timer); page = null; refreshAgentButton(); } });
  m.box.classList.add("wide", "agent-modal");

  const load = async (fresh = false) => {
    clearTimeout(timer);
    try { data = await api.get("/api/agent" + (fresh ? "?fresh=true" : "")); } catch (e) { data = data || { signedIn: false, error: e.message, computers: [], sent: [], incoming: [] }; }
    if (!root.isConnected) return;
    const now = JSON.stringify(data);
    if (now !== drawn) { drawn = now; draw(); } // nothing new: leave the page (and what is being typed) alone
    const busy = running() || (data.incoming || []).some((t) => t.running);
    timer = setTimeout(() => load(), busy ? 3000 : 12000); // only while the page is open
  };
  page = { load, close: m.close };

  const head = () => el("div.ag-head",
    el("span.ag-mark", { html: icon("bot") }),
    el("div.ag-title", el("h2", "Agent"), el("p", "An AFH of yours that stays on. Give it work in your own words; it does it on its own computer and reports back.")),
    el("button.icon-btn.m-close", { title: "Close (Esc)", html: icon("x"), on: { click: () => m.close() } }));

  const steps = (...lines) => el("ol.ag-steps", lines.map((l, i) => el("li", el("i", String(i + 1)), el("span", l))));

  const setup = (title, text, list, button) => el("div.ag-empty",
    el("span.ag-empty-mark", { html: icon("bot") }), el("h3", title), el("p", text), list, button);

  const computerCard = (c) => {
    const [state, text] = stateOf(c);
    const mine = agentOf()?.id === c.id;
    return el(`button.ag-comp${mine ? ".mine" : ""}`, { type: "button", dataset: { state }, title: mine ? "Your agent" : "Make this one your agent",
      on: { click: async () => { try { data = await api.put("/api/agent", { agent: c.id }); draw(); refreshAgentButton(); } catch (e) { toast(e.message, "err"); } } } },
      el("span.ag-comp-top", el("i.ag-dot"), el("b", c.name), mine ? el("span.ag-tag", "Your agent") : null),
      el("span.ag-comp-state", text),
      c.info ? el("span.ag-comp-sys", [c.info.os, c.info.version ? `AFH ${c.info.version}` : ""].filter(Boolean).join(" · ")) : null);
  };

  const composer = (a) => {
    const can = a && ready(a);
    const ta = el("textarea.ag-input", { rows: 3, placeholder: a ? `What should ${a.name} do?` : "Choose your agent above", disabled: !can });
    ta.value = drafts.task;
    ta.addEventListener("input", () => { drafts.task = ta.value; });
    const why = !a ? "" : !a.online ? `${a.name} is asleep: a task can be sent while AFH is running there.`
      : !a.info?.accept ? `${a.name} is not taking tasks. Turn that on there: the account button → Take tasks from my other computers.` : "";
    const send = el("button.btn.primary", { type: "button", disabled: !can }, ico("send"), "Send to agent");
    const go = async () => {
      const text = ta.value.trim();
      if (!text || !can) return;
      send.disabled = true;
      try {
        const t = await api.post("/api/agent/tasks", { to: a.id, task: text });
        if (t.error) throw new Error(t.error);
        drafts.task = ""; tab = "sent"; open.add(t.id);
        await load();
        refreshAgentButton();
      } catch (e) { toast(e.message, "err", 7000); send.disabled = false; }
    };
    send.addEventListener("click", go);
    ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); go(); } });
    return el("div.ag-compose", ta,
      el("div.ag-compose-foot", el("span.ag-hint", why || "It runs there as a thread of its own, with that computer's model, files and browser. Ctrl+Enter sends."), send));
  };

  const sentRow = (t) => {
    const isOpen = open.has(t.id), live = !ENDED.includes(t.state);
    const row = el(`div.ag-task${isOpen ? ".open" : ""}`, { dataset: { state: t.state || "working" } });
    const headRow = el("button.ag-task-head", { type: "button", on: { click: () => { isOpen ? open.delete(t.id) : open.add(t.id); draw(); } } },
      el("span.ag-pill", el("i.ag-dot"), WORD[t.state] || "Working"),
      el("span.ag-task-title", t.title || "Task"),
      el("span.ag-task-meta", [t.name, t.thread ? "sent by a thread" : "", live && t.steps ? `${t.steps} step${t.steps === 1 ? "" : "s"}` : "", t.sent ? ago(t.sent) : ""].filter(Boolean).join(" · ")),
      el("span.ag-chev", { html: icon("chev") }));
    row.append(headRow);
    if (!isOpen) return row;
    const reply = el("input.inp.ag-reply", { placeholder: live ? "Tell it something while it works…" : "Ask a follow-up…", dataset: { task: t.id } });
    reply.value = drafts.replies[t.id] || "";
    reply.addEventListener("input", () => { drafts.replies[t.id] = reply.value; });
    const act = async (fn) => { try { await fn(); await load(); refreshAgentButton(); } catch (e) { toast(e.message, "err", 7000); } };
    const sendReply = () => { const text = reply.value.trim(); if (text) { drafts.replies[t.id] = ""; act(() => api.post(`/api/agent/tasks/${t.id}/reply`, { text })); } };
    reply.addEventListener("keydown", (e) => { if (e.key === "Enter") sendReply(); });
    row.append(el("div.ag-task-body",
      t.task ? el("div.ag-ask", el("small", "You asked"), el("div", t.task)) : null,
      t.state === "waiting" ? el("div.ag-wait", ico("user"), el("span", `${t.name} is waiting for you to allow a step (${(t.waiting || []).map((w) => w.action).join(", ") || "an action"}). Answer it on that computer or from the AFH app on your phone.`)) : null,
      live && t.state !== "waiting" ? el("div.ag-working", el("span.spinner"), el("span", t.doing ? `Working · last step: ${t.doing}` : "Working…")) : null,
      t.error ? el("div.ag-error", t.error) : null,
      t.answer ? el("div.ag-report.md", { html: markdownDone(t.answer) }) : !live && !t.error ? el("div.ag-report.none", "It ended without a report.") : null,
      t.answerCut ? el("div.ag-hint", "The report is longer than this. Ask it for the rest below.") : null,
      el("div.ag-task-foot", reply,
        el("button.btn.sm", { type: "button", on: { click: sendReply } }, live ? "Tell it" : "Ask"),
        live ? el("button.btn.sm.ghost", { type: "button", on: { click: () => act(() => api.post(`/api/agent/tasks/${t.id}/stop`, {})) } }, ico("stop"), "Stop") : null,
        t.thread && ctx?.openThread ? el("button.btn.sm.ghost", { type: "button", on: { click: () => { m.close(); ctx.openThread(t.thread); } } }, "Open the thread") : null,
        !live ? el("button.btn.sm.ghost", { type: "button", title: "Remove from this list (the thread stays on the agent)", on: { click: () => act(() => api.del(`/api/agent/tasks/${t.id}`)) } }, ico("trash")) : null)));
    return row;
  };

  const incomingRow = (t) => el("button.ag-task-head.ag-in", { type: "button", dataset: { state: t.waiting ? "waiting" : t.running ? "working" : "done" },
    on: { click: () => { m.close(); ctx?.openThread?.(t.id, data.workspace); } } },
    el("span.ag-pill", el("i.ag-dot"), t.waiting ? "Waiting for you" : t.running ? "Working" : "Done"),
    el("span.ag-task-title", t.title || "Task"),
    el("span.ag-task-meta", [t.from ? `for ${t.from}` : "", t.updated ? ago(t.updated) : ""].filter(Boolean).join(" · ")),
    el("span.ag-chev", { html: icon("chev") }));

  const draw = () => {
    const keep = root.querySelector(".ag-list")?.scrollTop || 0;
    const active = document.activeElement;
    const focused = active?.classList?.contains("ag-input");
    const replying = active?.classList?.contains("ag-reply") ? active.dataset.task : "";
    body.replaceChildren(head());
    if (!data?.signedIn) {
      body.append(setup("Set up your agent", "Your agent is simply AFH on another computer of yours, signed in to the same AFH account: a server, a spare PC, a Mac mini. It stays on, has its own files, browser and network address, and takes work from here.",
        steps("Sign in to your AFH account on this computer.", "Install AFH on the computer that will be your agent and sign in there with the same account.", "There, open the account window and turn on “Take tasks from my other computers”."),
        el("button.btn.primary", { type: "button", on: { click: () => { m.close(); openAccount(); } } }, ico("user"), "Sign in to your AFH account")));
      return;
    }
    if (data.error) body.append(el("div.note.ag-note", data.error));
    const list = others();
    if (!list.length) {
      body.append(setup("Add your agent", `This computer${data.me?.name ? ` (“${data.me.name}”)` : ""} is on your AFH account, and it is the only one. Your agent is AFH on a second computer.`,
        steps("Install AFH on the computer or server that will be your agent.", "Sign in there with the same AFH account.", "There, open the account window and turn on “Take tasks from my other computers”."),
        el("button.btn", { type: "button", on: { click: () => load(true) } }, "Look again")));
      if ((data.incoming || []).length) body.append(el("h3.ag-h", "Done here for your other computers"), el("div.ag-list", data.incoming.map(incomingRow)));
      return;
    }
    const a = agentOf();
    body.append(el("div.ag-comps", list.map(computerCard)), composer(a));
    const sent = data.sent || [], inc = data.incoming || [];
    body.append(el("div.ag-tabs",
      el(`button.ag-tab${tab === "sent" ? ".on" : ""}`, { type: "button", on: { click: () => { tab = "sent"; draw(); } } }, "Sent to your agent", el("i", String(sent.length))),
      el(`button.ag-tab${tab === "in" ? ".on" : ""}`, { type: "button", on: { click: () => { tab = "in"; draw(); } } }, "Done on this computer", el("i", String(inc.length))),
      el("span.ag-tabs-note", data.tasks?.accept ? "This computer takes tasks too" : "This computer takes no tasks")));
    const rows = tab === "sent" ? sent.map(sentRow) : inc.map(incomingRow);
    const listEl = el("div.ag-list", rows.length ? rows : el("div.ag-none", tab === "sent" ? "Nothing sent yet. Write a task above, or ask in any thread: “have my agent check that the site loads”." : "No other computer has given this one a task."));
    body.append(listEl);
    listEl.scrollTop = keep;
    if (focused) { const ta = root.querySelector(".ag-input"); ta?.focus(); ta?.setSelectionRange(ta.value.length, ta.value.length); }
    if (replying) root.querySelector(`.ag-reply[data-task="${replying}"]`)?.focus();
  };

  load(true);
}
