// AFH One's start page (1.87): the scene. Rafiq stands on top with his plate, which says what is going on. Under him:
// what waits on you (answered right here, without opening the thread), what runs now (the step it is on and for how
// long), and what ended today. The box you write in stays where it is in a thread, so a thread opens out of its row
// and nothing else moves. Rows are kept between redraws: a card you are typing an answer into is never rebuilt.
import { api } from "./api.js";
import { openAgentFrom, sceneHero } from "./agent.js";
import { describeTool, permissionCard } from "./chat.js";
import { logoNode } from "./logo.js";
import { ago, basename, el, ico } from "./ui.js";

// what a step is, in the words Rafiq's own page uses for the same thing
const NOW = { shell: "Running a command", bash: "Running a command", execute: "Running a command", read: "Reading a file", write: "Writing a file",
  edit: "Editing a file", multiedit: "Editing a file", patch: "Editing files", apply_patch: "Editing files", grep: "Searching files", glob: "Looking for files",
  list: "Looking in a folder", ls: "Looking in a folder", webfetch: "Reading a page", websearch: "Searching the web", browser: "Using its browser",
  chrome: "Using your Chrome", computer: "Using the screen", memory: "Remembering", question: "Asking you", todowrite: "Planning", todoread: "Planning",
  agent: "Handing off a task", skill: "Using a skill" };
const pad = (n) => String(n).padStart(2, "0");
const still = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/**
 * The scene, for main.js. `d` is what it needs from there: S, ctx, project(), threadState(s), threadStatus(s),
 * workingNow(), open(s) (opens a thread, in its own project), setInput(text), ideas, greeting().
 */
export function makeScene(d) {
  const asks = new Map();   // thread → its open asks (id → ask), for threads that are not open in this window
  const asked = new Set();  // threads whose asks were already fetched once
  const doing = new Map();  // thread → [what it is doing in words, on what]
  const since = new Map();  // thread → when this run began
  const nodes = new Map();  // row key → { sig, node }
  let page = null, parts = null, clock = 0;

  const on = () => !!page?.isConnected;
  const here = (s) => !s.project || s.project === d.project();
  const where = (s) => basename(here(s) ? d.project() : s.project);
  const name = (s) => s.title || "New thread";
  const asksOf = (s) => {
    const t = d.S.threads.get(s.id);
    return t?.loaded ? [...t.permissions.values()] : [...(asks.get(s.id)?.values() || [])];
  };

  /** What it asks to do is what it will be doing once you allow it: the row says so until its next step. */
  const noteAsk = (sid, p) => {
    const words = NOW[p?.action === "edit" ? "edit" : p?.action];
    if (words && !doing.has(sid)) doing.set(sid, [words, String(p.metadata?.command || "").split("\n")[0].replace(/\s+/g, " ").slice(0, 72)]);
  };

  function lists() {
    const work = d.workingNow(); // every thread at work, whatever project is open
    const wait = work.filter((s) => d.threadState(s) === "waiting");
    const run = work.filter((s) => d.threadState(s) !== "waiting");
    const busy = new Set(work.map((s) => s.id));
    const day = new Date();
    day.setHours(0, 0, 0, 0);
    const rest = d.S.sessions.filter((s) => !s.parentID && !busy.has(s.id));
    const done = rest.filter((s) => d.threadStatus(s) === "done" && (s.time?.updated || 0) >= +day).slice(0, 6);
    const shown = new Set(done.map((s) => s.id));
    return { wait, run, done, earlier: rest.filter((s) => !shown.has(s.id)).slice(0, 5) };
  }

  // ---- rows ----
  const keyed = (used, key, sig, make) => {
    used.add(key);
    const had = nodes.get(key);
    if (had && had.sig === sig) return had.node;
    const node = make();
    nodes.set(key, { sig, node });
    return node;
  };
  /** Makes `parent` hold exactly `want`, in order, moving only what is out of place (a row that stays is not touched). */
  const sync = (parent, want) => {
    want.forEach((n, i) => { if (parent.children[i] !== n) parent.insertBefore(n, parent.children[i] || null); });
    while (parent.children.length > want.length) parent.lastChild.remove();
  };
  const tag = (s) => el("span.sc-tag", { title: here(s) ? d.project() : s.project }, where(s));

  function askCard(s, p) {
    const card = el("div.sc-ask", { dataset: { sid: s.id } });
    const answered = (id) => { // the engine says so too, a moment later; the card leaves now
      asks.get(s.id)?.delete(id);
      d.S.threads.get(s.id)?.permissions?.delete(id);
      if (!asksOf(s).length) s.waiting = false;
      d.redraw();
    };
    card.append(
      el("div.sc-ask-top", tag(s), el("button.sc-open", { type: "button", title: "Open the thread", on: { click: () => d.open(s, card) } }, el("span", "Open it"), ico("chev"))),
      el("div.sc-ask-title", { dir: "auto" }, name(s)),
      p ? permissionCard(p, s.id, answered) : el("div.sc-ask-wait", "Needs your answer"));
    return card;
  }

  const clockOf = (s) => {
    const from = since.get(s.id) || s.since;
    if (!from) return "";
    const sec = Math.max(0, Math.floor((Date.now() - from) / 1000)), h = Math.floor(sec / 3600);
    return h ? `${h}:${pad(Math.floor((sec % 3600) / 60))}:${pad(sec % 60)}` : `${Math.floor(sec / 60)}:${pad(sec % 60)}`;
  };
  const sayDoing = (box, s) => {
    const [words, what] = doing.get(s.id) || ["Working…", ""];
    box.replaceChildren(el("span.sc-doing-w", words), what ? el("span.sc-doing-t", { dir: "ltr" }, what) : null);
  };
  function runRow(s) {
    const row = el("button.sc-row.run", { type: "button", dataset: { sid: s.id }, title: name(s), on: { click: () => d.open(s, row) } },
      el("span.sc-mark", logoNode({ size: 26, working: true })),
      el("span.sc-main",
        el("span.sc-l1", el("span.sc-name", { dir: "auto" }, name(s)), tag(s)),
        el("span.sc-l2", el("span.sc-doing"), el("span.sc-todo"))),
      el("span.sc-clock"));
    return row;
  }
  /** What changes while it runs, written into the row it already has: the step, the to-dos, the clock. */
  function fillRun(row, s) {
    const box = row.querySelector(".sc-doing");
    const key = (doing.get(s.id) || []).join("\n");
    if (box.dataset.k !== key) { box.dataset.k = key; sayDoing(box, s); }
    const todos = (s.metadata?.afh?.todos || []).filter((x) => x.status !== "cancelled");
    const txt = todos.length ? `${todos.filter((x) => x.status === "completed").length}/${todos.length}` : "";
    const todo = row.querySelector(".sc-todo");
    if (todo.textContent !== txt) todo.textContent = txt;
    todo.hidden = !txt;
    const c = row.querySelector(".sc-clock"), now = clockOf(s);
    if (c.textContent !== now) c.textContent = now;
  }
  const hour = (ms) => { const t = new Date(ms); return `${pad(t.getHours())}:${pad(t.getMinutes())}`; };
  function flatRow(s, done) {
    const at = s.time?.updated || s.time?.created;
    const row = el(`button.sc-row.flat${done ? ".done" : ""}`, { type: "button", dataset: { sid: s.id }, title: name(s), on: { click: () => d.open(s, row) } },
      el("span.sc-tick", done ? ico("check") : null),
      el("span.sc-name", { dir: "auto" }, name(s)), tag(s),
      el("span.sc-clock", at ? (done ? hour(at) : ago(at)) : ""));
    return row;
  }

  // ---- the plate under him: what is going on, in a few words ----
  function plateWords(wait, run) {
    const out = [];
    if (run) out.push(run === 1 ? "One at work" : `${run} at work`);
    if (wait) out.push(wait === 1 ? "One waiting on you" : `${wait} waiting on you`);
    return out.length ? out : ["All quiet"];
  }

  function draw() {
    if (!on()) return;
    const L = lists(), used = new Set();
    // asks of threads that are not open here: fetched once, then kept current by the events
    for (const s of L.wait) {
      if (d.S.threads.get(s.id)?.loaded || asks.get(s.id)?.size || asked.has(s.id)) continue;
      asked.add(s.id);
      api.get(`/api/sessions/${s.id}/permissions`).then((list) => {
        if (!Array.isArray(list) || !list.length) return;
        asks.set(s.id, new Map(list.map((p) => [p.id, p])));
        noteAsk(s.id, list[0]);
        draw();
      }).catch(() => asked.delete(s.id));
    }
    const words = plateWords(L.wait.length, L.run.length), sig = words.join("|");
    if (parts.plate.dataset.k !== sig) {
      parts.plate.dataset.k = sig;
      parts.plate.replaceChildren(el("span.sc-plate-mark", logoNode({ size: 18, working: L.run.length > 0 })),
        ...words.flatMap((w, i) => [i ? el("i.sc-dot", "·") : null, el("span", w)]));
    }
    parts.plate.dataset.wait = L.wait.length ? "1" : "";
    const quiet = !L.wait.length && !L.run.length; // nothing needs you and nothing runs: a line, and what to start from
    parts.hello.hidden = !quiet;
    const fill = (k, rows) => {
      const sec = parts[k];
      sec.hidden = !rows.length;
      sec.querySelector(".sc-n").textContent = k === "earlier" ? "" : String(rows.length);
      sync(sec.querySelector(".sc-list"), rows);
    };
    fill("wait", L.wait.flatMap((s) => {
      const list = asksOf(s);
      return list.length ? list.map((p) => keyed(used, `a:${s.id}:${p.id}`, name(s), () => askCard(s, p))) : [keyed(used, `a:${s.id}`, name(s), () => askCard(s, null))];
    }));
    fill("run", L.run.map((s) => { const row = keyed(used, `r:${s.id}`, `${name(s)}|${where(s)}`, () => runRow(s)); fillRun(row, s); return row; }));
    fill("done", L.done.map((s) => keyed(used, `d:${s.id}`, `${name(s)}|${s.time?.updated}`, () => flatRow(s, true))));
    fill("earlier", L.earlier.map((s) => keyed(used, `e:${s.id}`, `${name(s)}|${s.time?.updated}`, () => flatRow(s, false))));
    for (const k of [...nodes.keys()]) if (!used.has(k)) nodes.delete(k);
    // the clocks tick only while something runs and this page is on screen
    if (L.run.length && !clock) clock = setInterval(tick, 1000);
    else if (!L.run.length && clock) { clearInterval(clock); clock = 0; }
  }
  function tick() {
    if (!on()) { clearInterval(clock); clock = 0; return; }
    if (document.hidden) return;
    for (const row of parts.run.querySelectorAll(".sc-row")) {
      const s = d.workingNow().find((x) => x.id === row.dataset.sid);
      const c = row.querySelector(".sc-clock"), now = s ? clockOf(s) : "";
      if (c.textContent !== now) c.textContent = now;
    }
  }

  /** Builds the page into `root` (the thread's own column) and returns it. */
  function mount(root) {
    const head = (k, label) => el(`section.sc-sec.sc-${k}`, { hidden: true }, el("div.sc-h", el("span", label), el("span.sc-n")), el("div.sc-list"));
    const hero = el("button.sc-hero", { type: "button", title: "Your agent: an AFH that stays on for you", on: { click: () => openAgentFrom(hero, d.ctx) } }, sceneHero());
    const plate = el("button.sc-plate", { type: "button", on: { click: () => openAgentFrom(hero, d.ctx) } });
    parts = {
      plate,
      hello: el("div.sc-hello", { hidden: true },
        el("h2.sc-title", { dir: "auto" }, d.greeting()),
        el("div.sc-ideas", d.ideas.map(([icon, title, text]) => el("button.sc-idea", { type: "button", title: text, on: { click: () => d.setInput(text) } }, ico(icon), el("span", title))))),
      wait: head("wait", "Waiting on you"), run: head("run", "Running now"), done: head("done", "Done today"), earlier: head("earlier", "Earlier"),
    };
    page = el("div.scene#scene",
      el("div.sc-top", hero, el("div.sc-hang", el("i"), el("i")), plate),
      parts.hello, parts.wait, parts.run, parts.done, parts.earlier);
    nodes.clear();
    root.append(page);
    draw();
    return page;
  }

  /** One event of any thread. Only the row it belongs to changes; lists are redrawn by main.js when a thread starts, ends or asks. */
  function event(type, ev, sid) {
    if (!sid) return;
    if (type === "session.execution.started") since.set(sid, Date.now());
    else if (/^session\.execution\.(succeeded|failed|interrupted)$/.test(type)) { since.delete(sid); doing.delete(sid); asks.delete(sid); asked.delete(sid); }
    else if (type === "permission.asked" && ev.data?.id) {
      if (!asks.has(sid)) asks.set(sid, new Map());
      asks.get(sid).set(ev.data.id, ev.data);
      noteAsk(sid, ev.data);
    } else if (type === "permission.replied") {
      asks.get(sid)?.delete(ev.data?.id || ev.data?.permissionID || ev.data?.requestID);
      if (asks.get(sid)?.size) { const s = d.S.sessions.find((x) => x.id === sid); if (s) s.waiting = true; } // it still waits on another answer
    } else if (type === "session.tool.called") {
      const tool = String(ev.data?.name || "").toLowerCase();
      if (!tool) return;
      const what = String(describeTool({ name: tool, state: { input: ev.data.input || {} } })?.target || "").replace(/\s+/g, " ").slice(0, 72);
      doing.set(sid, [NOW[tool] || "Working…", what]);
      const row = on() && parts.run.querySelector(`.sc-row[data-sid="${CSS.escape(sid)}"]`);
      if (!row) return;
      const box = row.querySelector(".sc-doing"), s = { id: sid };
      box.dataset.k = doing.get(sid).join("\n");
      sayDoing(box, s);
      if (!still()) box.animate([{ transform: "translateY(7px)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 340, easing: "cubic-bezier(0.16, 1, 0.3, 1)" }); // the new step rolls in
    }
  }

  return { mount, draw, on, event, waits: (sid) => !!asks.get(sid)?.size, row: (sid) => (on() ? page.querySelector(`.sc-row[data-sid="${CSS.escape(sid)}"], .sc-ask[data-sid="${CSS.escape(sid)}"]`) : null) };
}
