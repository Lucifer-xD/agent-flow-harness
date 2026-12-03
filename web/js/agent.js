// The Agent: the user's own always-on AFH, as someone to talk to.
//
// One conversation with a character that has a name and a state, the way every product of this kind works:
// you write in your own words, it says in a line what it is about to do, does it on its own computer and
// tells you what came of it. It lives on this computer or on another one of the AFH account (a server);
// the page is the same either way and talks to it through /api/agent/chat. Beside the chat: where it lives,
// its name and standing instructions, and what it did lately. A second tab keeps the tasks threads sent to
// other computers with the `agent` tool.

import { api } from "./api.js";
import { openAccount } from "./settings-remote.js";
import { ago, el, ico, icon, markdownDone, modal, promptDialog, toast } from "./ui.js";

const ENDED = ["done", "failed", "stopped"];
const WORD = { working: "Working", waiting: "Waiting for you", done: "Done", failed: "Failed", stopped: "Stopped" };
const STEP = { shell: "ran a command", read: "read a file", write: "wrote a file", edit: "edited a file", patch: "edited files", grep: "searched files", glob: "looked for files",
  list: "listed a folder", webfetch: "opened a page", websearch: "searched the web", browser: "used the browser", memory: "used its memory", question: "asked you", todo: "updated its list" };

let over = null; // /api/agent: the account's computers, where the agent lives, sent tasks
let chat = null; // /api/agent/chat: the agent's conversation
let page = null; // the open page: { load, close }

const others = () => (over?.computers || []);
const ready = (c) => !!(c.online && c.info?.accept);
const running = () => (over?.sent || []).filter((t) => !ENDED.includes(t.state)).length;
const homeName = () => (over?.home && over.home !== "self" ? others().find((c) => c.id === over.home)?.name : over?.self?.name) || "this computer";
const savedName = () => { try { return localStorage.getItem("afh-agent-name") || ""; } catch { return ""; } };

/** The sidebar's Agent button: its name, and whether it is there, thinking or asleep. */
export async function refreshAgentButton(fresh = false) {
  const btn = document.getElementById("btn-agent");
  if (!btn) return;
  try { over = await api.get("/api/agent" + (fresh ? "?fresh=true" : "")); } catch { return; }
  const remote = over.home && over.home !== "self" ? others().find((c) => c.id === over.home) : null;
  const busy = chat?.state === "working" || chat?.state === "waiting";
  const asleep = remote && !remote.online, closed = remote && remote.online && !ready(remote);
  btn.dataset.state = asleep ? "off" : closed ? "closed" : busy || running() ? "busy" : "on";
  btn.querySelector(".ag-name").textContent = chat?.profile?.name || savedName() || "Agent";
  btn.querySelector(".ag-sub").textContent = asleep ? `Asleep · ${remote.name}` : closed ? `${remote.name} is closed to this computer`
    : chat?.state === "waiting" ? "Waiting for you" : busy ? "Working…" : remote ? `On ${remote.name}` : "On this computer";
  btn.title = "Your agent: an AFH that stays on for you";
}

/** A task a thread sent changed state: the button and the open page follow, and a finished page-sent one is announced. */
export function onAgentEvent(ev, notify) {
  const t = ev.data?.task;
  if (t && ENDED.includes(t.state) && !t.thread) {
    toast(`${t.name} ${t.state === "done" ? "finished" : t.state === "failed" ? "could not finish" : "stopped"}: ${t.title}`, t.state === "done" ? "ok" : "err", 7000);
    notify?.(t.state === "done" ? "done" : "error", t.name, t.title, () => openAgent());
  }
  refreshAgentButton();
  page?.load();
}

function stateOf(c) {
  if (!c.online) return ["off", c.lastSeen ? `Asleep · last seen ${ago(c.lastSeen * 1000)}` : "Asleep"];
  if (!c.info) return ["closed", "An older AFH"];
  if (!c.info.accept) return ["closed", "Closed to this computer"];
  return ["on", "Awake"];
}

const mascot = (cls = "") => el(`span.ag-face${cls}`, el("i"), el("i"));

export function openAgent(ctx) {
  if (page) return;
  const open = new Set(), drafts = { text: "", replies: {} };
  let tab = "chat", timer = 0, drawn = "", atBottom = true, sending = false, picked = {};
  const root = el("div.m-body.agent-page");
  const m = modal(root, { onClose: () => { clearTimeout(timer); page = null; refreshAgentButton(); } });
  m.box.classList.add("wide", "agent-modal");

  const load = async (fresh = false) => {
    clearTimeout(timer);
    try { over = await api.get("/api/agent" + (fresh ? "?fresh=true" : "")); } catch (e) { over = over || { computers: [], sent: [], incoming: [], home: "self" }; }
    try { chat = await api.get("/api/agent/chat"); } catch (e) { chat = { error: e.message, messages: [], waiting: [], state: "idle", profile: { name: "Agent" } }; }
    if (chat?.profile?.name) { try { localStorage.setItem("afh-agent-name", chat.profile.name); } catch { /* private mode */ } }
    if (!root.isConnected) return;
    const now = JSON.stringify([over, chat, tab]);
    if (now !== drawn) { drawn = now; draw(); }
    const busy = chat.state === "working" || chat.state === "waiting" || running();
    timer = setTimeout(() => load(), busy ? 1600 : 7000); // only while the page is open
  };
  page = { load, close: m.close };

  const act = async (fn) => { try { const r = await fn(); if (r && r.messages) chat = r; await load(); refreshAgentButton(); return true; } catch (e) { toast(e.message, "err", 7000); return false; } };

  // ---- the head: who it is and what it is doing ----
  const head = () => {
    const name = chat?.profile?.name || "Agent";
    const remote = over?.home && over.home !== "self" ? others().find((c) => c.id === over.home) : null;
    const status = chat?.error ? chat.error
      : remote && !remote.online ? `Asleep: ${remote.name} is offline`
      : chat?.state === "waiting" ? "Waiting for you"
      : chat?.state === "working" ? (chat.doing ? `Working · ${STEP[chat.doing] || chat.doing}` : "Thinking…")
      : `Awake · on ${homeName()}`;
    return el("div.ag-head", { dataset: { state: chat?.error || (remote && !remote.online) ? "off" : chat?.state || "idle" } },
      mascot(chat?.state === "working" ? ".busy" : ""),
      el("div.ag-title", el("h2", name), el("p", status)),
      el("div.ag-seg",
        el(`button${tab === "chat" ? ".on" : ""}`, { type: "button", on: { click: () => { tab = "chat"; atBottom = true; draw(); } } }, "Chat"),
        el(`button${tab === "tasks" ? ".on" : ""}`, { type: "button", on: { click: () => { tab = "tasks"; draw(); } } }, "Tasks", (over?.sent || []).length ? el("i", String(over.sent.length)) : null)),
      chat?.state === "working" || chat?.state === "waiting" ? el("button.btn.sm.ghost", { type: "button", on: { click: () => act(() => api.post("/api/agent/chat/stop", {})) } }, ico("stop"), "Stop") : null,
      el("button.icon-btn.m-close", { title: "Close (Esc)", html: icon("x"), on: { click: () => m.close() } }));
  };

  // ---- the conversation ----
  const stepsLine = (steps) => {
    if (!steps?.length) return null;
    const kinds = [...new Set(steps)].slice(0, 4).map((s) => STEP[s] || s);
    return el("div.ag-steps-line", `${steps.length} step${steps.length === 1 ? "" : "s"}: ${kinds.join(", ")}${new Set(steps).size > 4 ? "…" : ""}`);
  };
  const bubble = (b) => {
    if (b.role === "note") return el("div.ag-note-line", b.text);
    if (b.role === "user") return el("div.ag-row.me", el("div.ag-bubble", { dir: "auto" }, b.text));
    return el("div.ag-row", el("div.ag-turn",
      b.text ? el("div.ag-bubble.md", { html: markdownDone(b.text) }) : null,
      b.error ? el("div.ag-bubble.err", b.error) : null,
      b.stopped ? el("div.ag-steps-line", "Stopped") : null,
      stepsLine(b.steps)));
  };
  const hello = () => {
    const name = chat?.profile?.name || "Agent";
    const say = (t) => { drafts.text = t; draw(); root.querySelector(".ag-input")?.focus(); };
    return [
      el("div.ag-row", el("div.ag-turn",
        el("div.ag-bubble", `Hi! I'm ${name === "Agent" ? "your agent" : name}: an AFH that stays on for you, on ${homeName()}.`),
        el("div.ag-bubble", "Tell me what you need in your own words. I do it on my own computer, with my own files, commands and network, and tell you what came of it. I keep what you tell me about yourself and how you like things done."),
        el("div.ag-bubble", "Want to give me a name? Use Rename on the right. What's on your mind?"))),
      el("div.ag-ideas",
        el("button", { type: "button", on: { click: () => say("How much disk space and memory are free on your computer?") } }, "How much space is free on your computer?"),
        el("button", { type: "button", on: { click: () => say("Check that https://agentflowharness.com loads from where you are, and how long it takes.") } }, "Check that my site loads from where you are"),
        el("button", { type: "button", on: { click: () => say("Remember this about me: ") } }, "Remember something about me")),
    ];
  };
  const waitingCard = (w) => {
    const answer = (body) => act(() => api.post(`/api/agent/chat/answer/${w.id}`, body));
    if (w.action === "question") {
      const qs = w.metadata?.questions || [];
      const mine = (picked[w.id] ||= qs.map(() => []));
      const done = () => answer({ decision: "once", answers: qs.map((q, i) => ({ selected: mine[i] })) });
      return el("div.ag-ask-card", qs.map((q, i) => el("div.ag-q",
        el("b", { dir: "auto" }, q.question),
        el("div.ag-opts", q.options.map((o) => el(`button${mine[i].includes(o.label) ? ".on" : ""}`, { type: "button", title: o.description || "", dir: "auto", on: { click: () => {
          mine[i] = q.multiple ? (mine[i].includes(o.label) ? mine[i].filter((x) => x !== o.label) : [...mine[i], o.label]) : [o.label];
          if (qs.length === 1 && !q.multiple) done(); else draw();
        } } }, o.label))))),
        qs.length > 1 || qs.some((q) => q.multiple) ? el("div.ag-ask-foot", el("button.btn.sm.primary", { type: "button", on: { click: done } }, "Send answers")) : null,
        el("div.ag-steps-line", "Or just write your answer below."));
    }
    return el("div.ag-ask-card", el("b", `Allow this step? ${w.action}${w.resources?.length ? `: ${w.resources.join(", ")}` : ""}`),
      el("div.ag-ask-foot",
        el("button.btn.sm.primary", { type: "button", on: { click: () => answer({ decision: "once" }) } }, "Allow"),
        el("button.btn.sm", { type: "button", on: { click: () => answer({ decision: "always" }) } }, "Always"),
        el("button.btn.sm.ghost", { type: "button", on: { click: () => answer({ decision: "reject", message: "The user said no." }) } }, "No")));
  };
  const composer = () => {
    const name = chat?.profile?.name || "Agent";
    const ta = el("textarea.ag-input", { rows: 1, placeholder: `Message ${name === "Agent" ? "your agent" : name}`, dir: "auto" });
    ta.value = drafts.text;
    const fit = () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 132) + "px"; };
    const send = el("button.ag-send", { type: "button", title: "Send (Enter)", html: icon("send") });
    const go = async () => {
      const text = ta.value.trim();
      if (!text || sending) return;
      sending = true; drafts.text = ""; ta.value = ""; fit();
      // shown at once, as in any chat; the next load brings the real message
      chat = { ...chat, state: "working", messages: [...(chat?.messages || []), { id: "pending", role: "user", text }] };
      atBottom = true; drawn = ""; draw();
      const ok = await act(() => api.post("/api/agent/chat/send", { text }));
      sending = false;
      if (!ok) { drafts.text = text; drawn = ""; await load(); }
    };
    ta.addEventListener("input", () => { drafts.text = ta.value; fit(); });
    ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); go(); } });
    send.addEventListener("click", go);
    requestAnimationFrame(fit);
    return el("div.ag-compose", ta, send);
  };
  const chatColumn = () => {
    const msgs = chat?.messages || [];
    const list = el("div.ag-chat", msgs.length ? msgs.map(bubble) : hello(), (chat?.waiting || []).map(waitingCard),
      chat?.state === "working" && !(chat.waiting || []).length ? el("div.ag-row", el("div.ag-typing", el("i"), el("i"), el("i"))) : null);
    list.addEventListener("scroll", () => { atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 60; });
    return el("div.ag-main", list, composer());
  };

  // ---- the tasks threads sent with the `agent` tool, and the ones done here for other computers ----
  const sentRow = (t) => {
    const isOpen = open.has(t.id), live = !ENDED.includes(t.state);
    const row = el(`div.ag-task${isOpen ? ".open" : ""}`, { dataset: { state: t.state || "working" } });
    row.append(el("button.ag-task-head", { type: "button", on: { click: () => { isOpen ? open.delete(t.id) : open.add(t.id); draw(); } } },
      el("span.ag-pill", el("i.ag-dot"), WORD[t.state] || "Working"),
      el("span.ag-task-title", t.title || "Task"),
      el("span.ag-task-meta", [t.name, t.thread ? "sent by a thread" : "", t.sent ? ago(t.sent) : ""].filter(Boolean).join(" · ")),
      el("span.ag-chev", { html: icon("chev") })));
    if (!isOpen) return row;
    const reply = el("input.inp.ag-reply", { placeholder: live ? "Tell it something while it works…" : "Ask a follow-up…", dataset: { task: t.id } });
    reply.value = drafts.replies[t.id] || "";
    reply.addEventListener("input", () => { drafts.replies[t.id] = reply.value; });
    const sendReply = () => { const text = reply.value.trim(); if (text) { drafts.replies[t.id] = ""; act(() => api.post(`/api/agent/tasks/${t.id}/reply`, { text })); } };
    reply.addEventListener("keydown", (e) => { if (e.key === "Enter") sendReply(); });
    row.append(el("div.ag-task-body",
      t.task ? el("div.ag-ask", el("small", "Asked"), el("div", { dir: "auto" }, t.task)) : null,
      live ? el("div.ag-working", el("span.spinner"), el("span", t.state === "waiting" ? `${t.name} is waiting for a yes on that computer.` : t.doing ? `Working · ${STEP[t.doing] || t.doing}` : "Working…")) : null,
      t.error ? el("div.ag-error", t.error) : null,
      t.answer ? el("div.ag-report.md", { html: markdownDone(t.answer) }) : null,
      el("div.ag-task-foot", reply,
        el("button.btn.sm", { type: "button", on: { click: sendReply } }, live ? "Tell it" : "Ask"),
        live ? el("button.btn.sm.ghost", { type: "button", on: { click: () => act(() => api.post(`/api/agent/tasks/${t.id}/stop`, {})) } }, ico("stop"), "Stop") : null,
        t.thread && ctx?.openThread ? el("button.btn.sm.ghost", { type: "button", on: { click: () => { m.close(); ctx.openThread(t.thread); } } }, "Open the thread") : null,
        !live ? el("button.btn.sm.ghost", { type: "button", title: "Remove from this list", on: { click: () => act(() => api.del(`/api/agent/tasks/${t.id}`)) } }, ico("trash")) : null)));
    return row;
  };
  const incomingRow = (t) => el("button.ag-task-head.ag-in", { type: "button", dataset: { state: t.waiting ? "waiting" : t.running ? "working" : "done" },
    on: { click: () => { m.close(); ctx?.openThread?.(t.id, over.workspace); } } },
    el("span.ag-pill", el("i.ag-dot"), t.waiting ? "Waiting for you" : t.running ? "Working" : "Done"),
    el("span.ag-task-title", t.title || "Task"),
    el("span.ag-task-meta", [t.from ? `for ${t.from}` : "", t.updated ? ago(t.updated) : ""].filter(Boolean).join(" · ")),
    el("span.ag-chev", { html: icon("chev") }));
  const tasksColumn = () => {
    const sent = over?.sent || [], inc = over?.incoming || [];
    return el("div.ag-main", el("div.ag-list",
      el("h3.ag-h", "Sent to your other computers"),
      sent.length ? sent.map(sentRow) : el("div.ag-none", "Nothing yet. In any thread, ask the model to hand work to another computer of yours: “have my server wait for the deploy and tell me how it went”."),
      inc.length ? [el("h3.ag-h", "Done on this computer for the others"), inc.map(incomingRow)] : null));
  };

  // ---- beside the chat: where it lives, who it is, what it did ----
  const setHome = (id) => act(async () => { over = await api.put("/api/agent", { agent: id }); chat = null; drawn = ""; });
  const homeRow = (id, name, state, text) => el(`button.ag-home${(over?.home || "self") === id ? ".on" : ""}`, { type: "button", dataset: { state }, on: { click: () => setHome(id) } },
    el("i.ag-dot"), el("span", el("b", name), el("small", text)), (over?.home || "self") === id ? el("span.ag-check", { html: icon("check") }) : null);
  const side = () => {
    const recent = (chat?.messages || []).filter((b) => b.role === "agent" && b.steps?.length).slice(-4).reverse();
    const instr = chat?.profile?.instructions || "";
    return el("div.ag-side",
      el("div.ag-card",
        el("h4", "Lives on"),
        homeRow("self", over?.self?.name || "This computer", "on", "This computer · while AFH is open"),
        others().map((c) => { const [st, tx] = stateOf(c); return homeRow(c.id, c.name, st, [tx, c.info?.os].filter(Boolean).join(" · ")); }),
        !over?.signedIn ? el("button.ag-link", { type: "button", on: { click: () => { m.close(); openAccount(); } } }, "Sign in to put it on a server")
          : !others().length ? el("p.ag-fine", "To keep it on day and night, install AFH on a server, sign in there with this account and turn on “Take tasks from my other computers”. It then shows up here.") : null),
      el("div.ag-card",
        el("h4", "Profile"),
        el("button.ag-link", { type: "button", on: { click: async () => {
          const name = await promptDialog({ title: "Name your agent", label: "Name", value: chat?.profile?.name === "Agent" ? "" : chat?.profile?.name || "", placeholder: "Nova", confirm: "Save" });
          if (name != null && name.trim()) act(() => api.post("/api/agent/chat/profile", { name: name.trim() }));
        } } }, ico("edit"), "Rename"),
        el("button.ag-link", { type: "button", on: { click: () => {
          const ta = el("textarea.inp", { rows: 8, style: { width: "100%", resize: "vertical" }, placeholder: "How it should work for you, always: the language and tone you like, what to never touch, what to do first each morning…", dir: "auto" });
          ta.value = instr;
          const d = modal(el("div.m-body", { style: { padding: "22px 24px" } }, el("h2", "Standing instructions"), el("p.lead", "What your agent should keep in mind in everything it does. It reads them at the start of every turn."), ta,
            el("div", { style: { display: "flex", gap: "8px", justifyContent: "flex-end", marginTop: "14px" } },
              el("button.btn.ghost", { type: "button", on: { click: () => d.close() } }, "Cancel"),
              el("button.btn.primary", { type: "button", on: { click: async () => { if (await act(() => api.post("/api/agent/chat/profile", { instructions: ta.value }))) d.close(); } } }, "Save"))), { small: true });
          ta.focus();
        } } }, ico("scroll"), instr ? "Standing instructions" : "Add standing instructions")),
      el("div.ag-card.grow",
        el("h4", "Recent activity"),
        recent.length ? recent.map((b) => el("div.ag-act", el("small", b.at ? ago(b.at) : ""), el("span", [...new Set(b.steps)].map((s) => STEP[s] || s).join(", ")), el("i", String(b.steps.length))))
          : el("p.ag-fine", "What it does on its computer shows up here: commands, files, pages.")));
  };

  const draw = () => {
    const list = root.querySelector(".ag-chat, .ag-list"), keep = list?.scrollTop || 0;
    const active = document.activeElement;
    const focused = active?.classList?.contains("ag-input"), caret = focused ? active.selectionStart : 0;
    const replying = active?.classList?.contains("ag-reply") ? active.dataset.task : "";
    root.replaceChildren(el("div.ag-body", head(), el("div.ag-cols", tab === "chat" ? chatColumn() : tasksColumn(), side())));
    const now = root.querySelector(".ag-chat, .ag-list");
    if (now) now.scrollTop = tab === "chat" && atBottom ? now.scrollHeight : keep;
    if (focused) { const ta = root.querySelector(".ag-input"); ta?.focus(); ta?.setSelectionRange(caret, caret); }
    if (replying) root.querySelector(`.ag-reply[data-task="${replying}"]`)?.focus();
  };

  draw();
  root.querySelector(".ag-input")?.focus();
  load(true);
}
