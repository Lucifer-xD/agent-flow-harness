// The Agent: the user's own always-on AFH, as someone to talk to.
//
// One conversation with a character that has a name and a state, the way every product of this kind works:
// you write in your own words, it says in a line what it is about to do, does it on its own computer and
// tells you what came of it. Its replies grow on screen as it writes them. It lives on this computer (which
// can stay awake in the tray and start with Windows) or on a server it was put on with one button
// (engine/agent_install.py); the page is the same either way and talks to it through /api/agent/*.
// Beside the chat: where it lives, its browser's screen, what it remembers (yours to fix), its routines and
// the daily check-in, its name and standing instructions, what it did lately. A second tab keeps the tasks
// threads sent to other computers with the `agent` tool. While the page is closed, a new message from it
// lights the sidebar button and comes as a notification.

import { api } from "./api.js";
import { openAccount } from "./settings-remote.js";
import { ago, confirmDialog, el, ico, icon, markdownDone, modal, promptDialog, toast } from "./ui.js";

const ENDED = ["done", "failed", "stopped"];
const WORD = { working: "Working", waiting: "Waiting for you", done: "Done", failed: "Failed", stopped: "Stopped" };
const STEP = { shell: "ran a command", read: "read a file", write: "wrote a file", edit: "edited a file", patch: "edited files", grep: "searched files", glob: "looked for files",
  list: "listed a folder", webfetch: "opened a page", websearch: "searched the web", browser: "used the browser", memory: "used its memory", question: "asked you", todo: "updated its list",
  routine: "set a routine" };
const AREAS = [["About", "About you"], ["Preference", "How you like things"], ["Person", "People"], ["Routine", "Routines"], ["Lesson", "Lessons"]];

let over = null; // /api/agent: the account's computers, where the agent lives, sent tasks
let chat = null; // /api/agent/chat: the agent's conversation
let page = null; // the open page: { load, close }
let lastCtx = null;
let notifyFn = null;
let pulseTimer = 0;

const others = () => (over?.computers || []);
const ready = (c) => !!(c.online && c.info?.accept);
const running = () => (over?.sent || []).filter((t) => !ENDED.includes(t.state)).length;
const homeName = () => (over?.home && over.home !== "self" ? others().find((c) => c.id === over.home)?.name : over?.self?.name) || "this computer";
const local = (k, v) => { try { if (v === undefined) return localStorage.getItem(k) || ""; localStorage.setItem(k, v); } catch { /* private mode */ } return ""; };
const savedName = () => local("afh-agent-name");

/** The sidebar's Agent button: its name, and whether it is there, thinking, asleep, or has something new for you. */
export async function refreshAgentButton(fresh = false) {
  const btn = document.getElementById("btn-agent");
  if (!btn) return;
  try { over = await api.get("/api/agent" + (fresh ? "?fresh=true" : "")); } catch { return; }
  paintButton();
}

function paintButton(p) {
  const btn = document.getElementById("btn-agent");
  if (!btn || !over) return;
  const remote = over.home && over.home !== "self" ? others().find((c) => c.id === over.home) : null;
  const state = p?.state || chat?.state;
  const busy = state === "working" || state === "waiting";
  const asleep = remote && !remote.online, closed = remote && remote.online && !ready(remote);
  btn.dataset.state = asleep ? "off" : closed ? "closed" : busy || running() ? "busy" : "on";
  btn.querySelector(".ag-name").textContent = p?.name || chat?.profile?.name || savedName() || "Agent";
  btn.querySelector(".ag-sub").textContent = asleep ? `Asleep · ${remote.name}` : closed ? `${remote.name} is closed to this computer`
    : state === "waiting" ? "Waiting for you" : busy ? "Working…" : btn.dataset.unread === "1" ? "New message" : remote ? `On ${remote.name}` : "On this computer";
  btn.title = "Your agent: an AFH that stays on for you";
}

/** Every little while: has the agent written something new? Lights the button and notifies while the page is closed. */
export function startAgentPulse(notify) {
  notifyFn = notify || notifyFn;
  clearTimeout(pulseTimer);
  const tick = async () => {
    let p = null;
    if (!document.getElementById("btn-agent")) return;
    try { p = await api.get("/api/agent/pulse"); } catch { p = null; }
    if (p && !p.error) {
      const seen = local("afh-agent-seen");
      const id = p.last?.id || "";
      if (id && id !== seen) {
        if (page || !seen) local("afh-agent-seen", id); // the first look ever, or the page is open: nothing to announce
        else {
          document.getElementById("btn-agent").dataset.unread = "1";
          if (local("afh-agent-told") !== id) {
            local("afh-agent-told", id);
            toast(`${p.name}: ${p.last.text.slice(0, 140)}`, "info", 8000);
            notifyFn?.("done", p.name, p.last.text.slice(0, 200), () => openAgent(lastCtx));
          }
        }
      }
      if (p.state === "waiting" && local("afh-agent-asked") !== String(p.last?.id || p.waiting) && !page) {
        local("afh-agent-asked", String(p.last?.id || p.waiting));
        notifyFn?.("error", p.name, "is waiting for your answer", () => openAgent(lastCtx));
      }
      paintButton(p);
    }
    const busy = p?.state === "working" || p?.state === "waiting";
    pulseTimer = setTimeout(tick, document.hidden ? 60000 : busy ? 6000 : 25000);
  };
  pulseTimer = setTimeout(tick, 1500);
}

/** A task a thread sent changed state, or the agent's routines or install moved: the button and the open page follow. */
export function onAgentEvent(ev, notify) {
  const t = ev.data?.task;
  if (t && ENDED.includes(t.state) && !t.thread) {
    toast(`${t.name} ${t.state === "done" ? "finished" : t.state === "failed" ? "could not finish" : "stopped"}: ${t.title}`, t.state === "done" ? "ok" : "err", 7000);
    notify?.(t.state === "done" ? "done" : "error", t.name, t.title, () => openAgent(lastCtx));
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
const copy = async (text) => {
  try { await navigator.clipboard.writeText(text); toast("Copied", "ok", 1600); } catch { toast("Couldn't copy: select it and press Ctrl+C", "err"); }
};
const areaOf = (fact) => {
  const m = /^(About|Preference|Person|Routine|Lesson)s?\s*:\s*/i.exec(fact);
  return m ? [m[1][0].toUpperCase() + m[1].slice(1).toLowerCase(), fact.slice(m[0].length)] : ["", fact];
};

export function openAgent(ctx) {
  if (ctx) lastCtx = ctx;
  if (page) return;
  const open = new Set(), drafts = { text: "", replies: {}, fact: "" };
  let tab = "chat", timer = 0, shotTimer = 0, drawn = "", atBottom = true, sending = false, picked = {}, shot = null, awake = null;
  const root = el("div.m-body.agent-page");
  const m = modal(root, { onClose: () => { clearTimeout(timer); clearTimeout(shotTimer); page = null; refreshAgentButton(); } });
  m.box.classList.add("wide", "agent-modal");
  const btn = document.getElementById("btn-agent");
  if (btn) { btn.dataset.unread = ""; paintButton(); }
  window.afh?.agentAwake?.get().then((v) => { awake = !!v; drawn = ""; draw(); }).catch(() => {});

  const load = async (fresh = false) => {
    clearTimeout(timer);
    try { over = await api.get("/api/agent" + (fresh ? "?fresh=true" : "")); } catch (e) { over = over || { computers: [], sent: [], incoming: [], home: "self" }; }
    try { chat = await api.get("/api/agent/chat"); } catch (e) { chat = { error: e.message, messages: [], waiting: [], state: "idle", profile: { name: "Agent" } }; }
    if (chat?.profile?.name) local("afh-agent-name", chat.profile.name);
    const newest = [...(chat?.messages || [])].reverse().find((b) => b.role === "agent" && b.text && !b.live);
    if (newest) local("afh-agent-seen", newest.id);
    if (!root.isConnected) return;
    const now = JSON.stringify([over, chat, tab, awake]);
    if (now !== drawn) { drawn = now; draw(); }
    const busy = chat.state === "working" || chat.state === "waiting" || running();
    const remote = over?.home && over.home !== "self";
    timer = setTimeout(() => load(), busy ? (remote ? 1500 : 900) : 7000); // only while the page is open
    if (chat?.browser && !shotTimer) watchScreen();
  };
  page = { load, close: m.close };

  // ---- its browser's screen, while it has one open ----
  const watchScreen = async () => {
    clearTimeout(shotTimer);
    if (!root.isConnected) return;
    try { shot = await api.get("/api/agent/screen"); } catch { shot = null; }
    const img = root.querySelector(".ag-screen img");
    if (img && shot?.image) { img.src = shot.image; root.querySelector(".ag-screen small").textContent = shot.url || ""; }
    else if (!!shot?.open !== !!root.querySelector(".ag-screen")) draw();
    shotTimer = shot?.open ? setTimeout(watchScreen, chat?.state === "working" ? 1800 : 6000) : 0;
  };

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
    if (b.role === "note") return el(`div.ag-note-line${b.kind ? "." + b.kind : ""}`, b.kind ? ico("clock") : null, b.text);
    if (b.role === "user") return el("div.ag-row.me", el("div.ag-bubble", { dir: "auto" }, b.text));
    return el("div.ag-row", el("div.ag-turn",
      b.text ? el(`div.ag-bubble.md${b.live ? ".live" : ""}`, { html: markdownDone(b.text), dir: "auto" }) : null,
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
        el("div.ag-bubble", "Tell me what you need in your own words. I do it on my own computer, with my own files, commands, browser and network, and tell you what came of it. I keep what you tell me about yourself, and I can remind you or do something every day."),
        el("div.ag-bubble", "Want to give me a name? Use Rename on the right. What's on your mind?"))),
      el("div.ag-ideas",
        el("button", { type: "button", on: { click: () => say("How much disk space and memory are free on your computer?") } }, "How much space is free on your computer?"),
        el("button", { type: "button", on: { click: () => say("Every morning at 9, check that https://agentflowharness.com loads and tell me if anything is wrong.") } }, "Check my site every morning"),
        el("button", { type: "button", on: { click: () => say("Remind me in 30 minutes to ") } }, "Remind me in 30 minutes…"),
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
        el("div.ag-opts", (q.options || []).map((o) => el(`button${mine[i].includes(o.label) ? ".on" : ""}`, { type: "button", title: o.description || "", dir: "auto", on: { click: () => {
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
    const writing = msgs.length && msgs[msgs.length - 1].live;
    const list = el("div.ag-chat", msgs.length ? msgs.map(bubble) : hello(), (chat?.waiting || []).map(waitingCard),
      chat?.state === "working" && !writing && !(chat.waiting || []).length ? el("div.ag-row", el("div.ag-typing", el("i"), el("i"), el("i"))) : null);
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
        t.thread && lastCtx?.openThread ? el("button.btn.sm.ghost", { type: "button", on: { click: () => { m.close(); lastCtx.openThread(t.thread); } } }, "Open the thread") : null,
        !live ? el("button.btn.sm.ghost", { type: "button", title: "Remove from this list", on: { click: () => act(() => api.del(`/api/agent/tasks/${t.id}`)) } }, ico("trash")) : null)));
    return row;
  };
  const incomingRow = (t) => el("button.ag-task-head.ag-in", { type: "button", dataset: { state: t.waiting ? "waiting" : t.running ? "working" : "done" },
    on: { click: () => { m.close(); lastCtx?.openThread?.(t.id, over.workspace); } } },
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

  // ---- beside the chat ----
  const setHome = (id) => act(async () => { over = await api.put("/api/agent", { agent: id }); chat = null; shot = null; drawn = ""; });
  const homeRow = (id, name, state, text) => el(`button.ag-home${(over?.home || "self") === id ? ".on" : ""}`, { type: "button", dataset: { state }, on: { click: () => setHome(id) } },
    el("i.ag-dot"), el("span", el("b", name), el("small", text)), (over?.home || "self") === id ? el("span.ag-check", { html: icon("check") }) : null);
  const livesCard = () => {
    const here = (over?.home || "self") === "self";
    const awakeRow = window.afh?.agentAwake && here && awake !== null ? el("label.ag-switch",
      el("input", { type: "checkbox", checked: !!awake, on: { change: async (e) => {
        awake = await window.afh.agentAwake.set(e.target.checked);
        toast(awake ? "It stays awake: AFH starts with the computer and keeps running in the tray" : "It sleeps when AFH closes", "ok", 5000);
        drawn = ""; draw();
      } } }),
      el("span", el("b", "Stay awake"), el("small", "Start with the computer and keep running in the tray"))) : null;
    return el("div.ag-card",
      el("h4", "Lives on"),
      homeRow("self", over?.self?.name || "This computer", "on", awake ? "This computer · stays awake" : "This computer · while AFH is open"),
      awakeRow,
      others().map((c) => { const [st, tx] = stateOf(c); return homeRow(c.id, c.name, st, [tx, c.info?.os].filter(Boolean).join(" · ")); }),
      over?.signedIn ? el("button.ag-link", { type: "button", on: { click: () => openInstall(() => { drawn = ""; load(true); }) } }, ico("download"), "Put it on a server")
        : el("button.ag-link", { type: "button", on: { click: () => { m.close(); openAccount(); } } }, ico("user"), "Sign in to put it on a server"));
  };
  const screenCard = () => {
    if (!shot?.open) return null;
    return el("div.ag-card",
      el("h4", "Its screen", chat?.state === "working" ? el("i.ag-live", "Live") : null),
      el("button.ag-screen", { type: "button", title: "Bigger", on: { click: () => {
        const big = el("img", { src: shot?.image || "", alt: "" });
        const d = modal(el("div.m-body.ag-screen-big", el("div.ag-screen-bar", el("small", shot?.url || ""), el("button.icon-btn", { html: icon("x"), on: { click: () => d.close() } })), big), { small: true });
        d.box.classList.add("ag-screen-modal");
        const again = setInterval(async () => { if (!big.isConnected) return clearInterval(again); try { const s = await api.get("/api/agent/screen"); if (s.image) big.src = s.image; } catch { /* next time */ } }, 1500);
      } } }, shot.image ? el("img", { src: shot.image, alt: "" }) : el("div.ag-fine", shot.error || "…"), el("small", shot.url || "")));
  };
  const memoryCard = () => {
    const facts = chat?.memory || [];
    const groups = new Map();
    for (const f of facts) { const [a, text] = areaOf(f); if (!groups.has(a)) groups.set(a, []); groups.get(a).push([f, text]); }
    const order = [...AREAS.map(([k]) => k), ""];
    const add = el("input.inp.ag-fact-in", { placeholder: "About: I live in Cairo", dir: "auto" });
    add.value = drafts.fact;
    add.addEventListener("input", () => { drafts.fact = add.value; });
    add.addEventListener("keydown", (e) => { if (e.key === "Enter" && add.value.trim()) { const text = add.value.trim(); drafts.fact = ""; act(() => api.post("/api/agent/chat/memory", { action: "add", text })); } });
    return el("div.ag-card",
      el("h4", "What it remembers", facts.length ? el("i", String(facts.length)) : null),
      facts.length ? order.filter((k) => groups.has(k)).map((k) => el("div.ag-mem",
        el("small", (AREAS.find(([a]) => a === k) || [, "Other"])[1]),
        groups.get(k).map(([full, text]) => el("div.ag-fact", el("span", { dir: "auto" }, text),
          el("button.icon-btn", { type: "button", title: "Forget this", html: icon("x"), on: { click: () => act(() => api.post("/api/agent/chat/memory", { action: "remove", old: full })) } })))))
        : el("p.ag-fine", "What you tell it about yourself shows up here, by kind. Remove anything it got wrong."),
      add);
  };
  const routinesCard = () => {
    const rows = chat?.routines || [];
    const checkin = chat?.checkin || "";
    const time = el("input.inp.ag-time", { type: "time", value: checkin || "09:00" });
    const setCheckin = (on) => act(() => api.post("/api/agent/chat/routine", { action: "checkin", time: on ? time.value || "09:00" : "" }));
    time.addEventListener("change", () => checkin && setCheckin(true));
    return el("div.ag-card",
      el("h4", "Routines", rows.length ? el("i", String(rows.length)) : null),
      rows.length ? rows.map((r) => el(`div.ag-rt${r.enabled ? "" : ".off"}`,
        el("span", el("b", { dir: "auto" }, r.name), el("small", r.enabled ? `${r.when}${r.nextRun && r.every !== "once" ? ` · next ${new Date(r.nextRun).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}` : ""}` : r.every === "once" && r.lastRun ? "Done" : "Off")),
        el("button.icon-btn", { type: "button", title: "Run now", html: icon("zap"), on: { click: () => act(() => api.post("/api/agent/chat/routine", { action: "run", id: r.id })) } }),
        el("button.icon-btn", { type: "button", title: "Remove", html: icon("trash"), on: { click: async () => {
          if (await confirmDialog({ title: "Remove this routine?", body: `“${r.name}” (${r.when}) won't run again.`, confirm: "Remove", danger: true })) act(() => api.post("/api/agent/chat/routine", { action: "remove", id: r.id }));
        } } })))
        : el("p.ag-fine", "Ask it to remind you, or to do something every day or hour: “every morning at 8, tell me the weather in Cairo”."),
      el("label.ag-switch",
        el("input", { type: "checkbox", checked: !!checkin, on: { change: (e) => setCheckin(e.target.checked) } }),
        el("span", el("b", "Daily check-in"), el("small", "Once a day it looks at what it knows and tells you if something needs you"), checkin ? time : null)));
  };
  const profileCard = () => {
    const instr = chat?.profile?.instructions || "";
    return el("div.ag-card",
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
      } } }, ico("scroll"), instr ? "Standing instructions" : "Add standing instructions"));
  };
  const activityCard = () => {
    const recent = (chat?.messages || []).filter((b) => b.role === "agent" && b.steps?.length).slice(-4).reverse();
    return el("div.ag-card",
      el("h4", "Recent activity"),
      recent.length ? recent.map((b) => el("div.ag-act", el("small", b.at ? ago(b.at) : ""), el("span", [...new Set(b.steps)].map((s) => STEP[s] || s).join(", ")), el("i", String(b.steps.length))))
        : el("p.ag-fine", "What it does on its computer shows up here: commands, files, pages."));
  };
  const side = () => el("div.ag-side", livesCard(), screenCard(), memoryCard(), routinesCard(), profileCard(), activityCard());

  const draw = () => {
    const list = root.querySelector(".ag-chat, .ag-list"), keep = list?.scrollTop || 0;
    const sideKeep = root.querySelector(".ag-side")?.scrollTop || 0;
    const active = document.activeElement;
    const focused = active?.classList?.contains("ag-input"), caret = focused ? active.selectionStart : 0;
    const replying = active?.classList?.contains("ag-reply") ? active.dataset.task : "";
    const facting = active?.classList?.contains("ag-fact-in");
    root.replaceChildren(el("div.ag-body", head(), el("div.ag-cols", tab === "chat" ? chatColumn() : tasksColumn(), side())));
    const now = root.querySelector(".ag-chat, .ag-list");
    if (now) now.scrollTop = tab === "chat" && atBottom ? now.scrollHeight : keep;
    const sideNow = root.querySelector(".ag-side");
    if (sideNow) sideNow.scrollTop = sideKeep;
    if (focused) { const ta = root.querySelector(".ag-input"); ta?.focus(); ta?.setSelectionRange(caret, caret); }
    if (replying) root.querySelector(`.ag-reply[data-task="${replying}"]`)?.focus();
    if (facting) root.querySelector(".ag-fact-in")?.focus();
  };

  draw();
  root.querySelector(".ag-input")?.focus();
  load(true);
}

// ---- putting the agent on a server (engine/agent_install.py) ----------------------------------------

async function openInstall(onDone) {
  let st;
  try { st = await api.get("/api/agent/install"); } catch (e) { toast(e.message, "err"); return; }
  const last = st.servers?.[st.servers.length - 1];
  const form = { host: last?.host || "", port: last?.port || 22, name: last?.name || "Server agent", providers: new Set(st.defaultProvider && st.providers.some((p) => p.id === st.defaultProvider) ? [st.defaultProvider] : []) };
  let checked = null, checking = false, timer = 0;
  const body = el("div.m-body.ag-install");
  const d = modal(body, { small: true, onClose: () => clearTimeout(timer) });
  d.box.classList.add("ag-install-modal");

  const keyLine = () => st.key ? `mkdir -p ~/.ssh && echo "${st.key.public}" >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys` : "";
  const follow = async () => {
    clearTimeout(timer);
    try { st = await api.get("/api/agent/install"); } catch { /* next time */ }
    draw();
    if (st.job?.running) timer = setTimeout(follow, 1000);
    else if (st.job?.done) onDone?.();
  };
  const go = async (path, payload) => { try { st = await api.post(`/api/agent/install/${path}`, payload || {}); draw(); return true; } catch (e) { toast(e.message, "err", 8000); return false; } };

  const progress = () => {
    const j = st.job;
    const steps = j.steps || [];
    return el("div.ag-inst-run",
      el("h2", j.done ? "Your agent is on the server" : j.error ? "The install stopped" : `Putting it on ${j.host}…`),
      el("ol.ag-inst-steps", steps.map((s, i) => el(`li${i < steps.length - 1 || j.done ? ".ok" : j.error ? ".bad" : ".now"}`,
        el("span.ag-inst-mark", i < steps.length - 1 || j.done ? ico("check") : j.error ? ico("x") : el("span.spinner")), s.text))),
      (j.notes || []).map((n) => el("p.ag-fine", n)),
      j.error ? el("div.ag-error", j.error) : null,
      j.error && (j.log || []).length ? el("details.ag-inst-log", el("summary", "What the server said"), el("pre", j.log.join("\n"))) : null,
      el("div.actions",
        j.running ? el("span.ag-fine", "This takes a few minutes the first time.") : null,
        !j.running && !j.done ? el("button.btn.ghost", { type: "button", on: { click: () => { st.job = {}; draw(); } } }, "Back") : null,
        !j.running ? el("button.btn.primary", { type: "button", on: { click: () => d.close() } }, j.done ? "Talk to it" : "Close") : null));
  };

  const draw = () => {
    if (st.job?.running || st.job?.done || st.job?.error) { body.replaceChildren(progress()); return; }
    const host = el("input.inp", { value: form.host, placeholder: "root@203.0.113.7", spellcheck: false });
    const port = el("input.inp.ag-port", { value: String(form.port), inputmode: "numeric" });
    const name = el("input.inp", { value: form.name, placeholder: "Server agent" });
    host.addEventListener("input", () => { form.host = host.value.trim(); checked = null; });
    port.addEventListener("input", () => { form.port = Number(port.value) || 22; checked = null; });
    name.addEventListener("input", () => { form.name = name.value; });
    const check = async () => {
      if (!form.host || checking) return;
      checking = true; draw();
      try { checked = await api.post("/api/agent/install/check", { host: form.host, port: form.port }); } catch (e) { checked = { ok: false, error: e.message }; }
      checking = false; draw();
    };
    const install = async () => {
      if (!checked?.ok) return check();
      if (await go("start", { host: form.host, port: form.port, name: form.name, providers: [...form.providers] })) follow();
    };
    body.replaceChildren(
      el("div.ag-inst-head", mascot(), el("div", el("h2", "Put your agent on a server"),
        el("p.lead", "It stays on day and night there, with its own browser, and you talk to it from here and from your phone. Any Linux server works (Ubuntu or Debian is best, 2 GB of memory or more).")),
        el("button.icon-btn.m-close", { title: "Close (Esc)", html: icon("x"), on: { click: () => d.close() } })),
      !st.signedIn ? el("div.ag-error", "Sign in to your AFH account first: the agent joins it to talk to you.") : null,
      st.servers?.length ? el("div.ag-inst-sec", el("h4", "Your servers"), st.servers.map((s) => el("div.ag-inst-srv",
        el("span", el("b", s.name), el("small", `${s.host} · AFH ${s.version}${s.version !== st.version ? ` → ${st.version}` : ""}`)),
        el("button.btn.sm", { type: "button", on: { click: () => { form.host = s.host; form.port = s.port || 22; form.name = s.name; form.providers.clear(); checked = null; draw(); } } }, "Update"),
        el("button.icon-btn", { type: "button", title: "Forget this server here (it keeps running)", html: icon("x"), on: { click: () => go("forget", { host: s.host }) } })))) : null,
      el("div.ag-inst-sec",
        el("h4", "1 · Let this computer in"),
        !st.ssh ? el("div.ag-error", "This computer has no SSH client. On Windows: Settings → System → Optional features → add “OpenSSH Client”.")
          : !st.key ? el("div", el("p.ag-fine", "This computer has no SSH key yet. Make one; it stays on this computer."),
            el("button.btn.sm", { type: "button", on: { click: () => go("key") } }, ico("key"), "Make a key"))
          : el("div", el("p.ag-fine", "Run this once on the server (its web console works), or paste the key where your host asks for an SSH key when you create the server:"),
            el("div.ag-code", el("code", keyLine()), el("button.icon-btn", { type: "button", title: "Copy", html: icon("copy"), on: { click: () => copy(keyLine()) } })))),
      el("div.ag-inst-sec",
        el("h4", "2 · The server"),
        el("div.ag-inst-row", host, port, el("button.btn.sm", { type: "button", disabled: checking, on: { click: check } }, checking ? "Checking…" : "Check")),
        checked ? (checked.ok
          ? el("p.ag-ok", ico("check"), [checked.os, checked.arch, checked.memory ? `${(checked.memory / 1024).toFixed(1)} GB` : "", checked.installed ? "has an agent already: it will be updated" : "ready"].filter(Boolean).join(" · "))
          : el("div.ag-error", checked.error)) : el("p.ag-fine", "root@address, or a user with passwordless sudo. The key above is the only way in; no password is asked or kept.")),
      el("div.ag-inst-sec",
        el("h4", "3 · Its name"), name),
      el("div.ag-inst-sec",
        el("h4", "4 · Give it a model"),
        st.providers.length ? el("div.ag-inst-provs", st.providers.map((p) => el("label.ag-check-row",
          el("input", { type: "checkbox", checked: form.providers.has(p.id), on: { change: (e) => { e.target.checked ? form.providers.add(p.id) : form.providers.delete(p.id); } } }), p.name)))
          : el("p.ag-fine", "No model sign-in on this computer to give it. Add one in Settings → Models, or sign in on the server later."),
        el("p.ag-fine", "The sign-ins you tick go to the server over this SSH connection and nowhere else. Leave them all unticked when updating to keep what it has.")),
      el("div.actions",
        el("button.btn.ghost", { type: "button", on: { click: () => d.close() } }, "Cancel"),
        el("button.btn.primary", { type: "button", disabled: !st.signedIn || !st.key, on: { click: install } }, checked?.ok ? (checked.installed ? "Update it" : "Install") : "Check and install")));
  };
  draw();
  if (st.job?.running) follow();
}
