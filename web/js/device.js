// The agent's device: its browser, live. A small screen for the desk and a full window to watch it work,
// see its pointer, and take the wheel (engine/device.py: one long answer of records, kind + length + payload).
import { api } from "./api.js";
import { el, toast } from "./ui.js";

const S = 'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24"';
const I = {
  back: `<svg ${S}><path d="M14.5 6l-6 6 6 6"/></svg>`,
  fwd: `<svg ${S}><path d="M9.5 6l6 6-6 6"/></svg>`,
  reload: `<svg ${S}><path d="M19 12a7 7 0 1 1-2.050-4.950M19 5v4h-4"/></svg>`,
  x: `<svg ${S}><path d="M6 6l12 12M18 6L6 18"/></svg>`,
  globe: `<svg ${S}><circle cx="12" cy="12" r="8.500"/><path d="M3.500 12h17M12 3.500c2.600 2.400 2.600 14.600 0 17M12 3.500c-2.600 2.400-2.600 14.600 0 17"/></svg>`,
  wheel: `<svg ${S}><circle cx="12" cy="12" r="8.500"/><circle cx="12" cy="12" r="2.200"/><path d="M12 3.500v6.300M4.600 16.200l5.500-3.100M19.400 16.200l-5.500-3.100"/></svg>`,
  hand: `<svg ${S}><path d="M5 12.500l4.500 4.500L19 7.500"/></svg>`,
  cursor: `<svg viewBox="0 0 24 24"><path d="M5 3.200l13.200 7.900-5.900 1.500-2.900 5.600z" fill="var(--c1)" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>`,
};
const mods = (e) => (e.altKey ? 1 : 0) | (e.ctrlKey ? 2 : 0) | (e.metaKey ? 4 : 0) | (e.shiftKey ? 8 : 0);

export function createDevice({ root, name, homeName, onState }) {
  const st = { open: false, url: "", working: false, control: false, width: 1280, height: 800, error: "", painted: false, what: "", check: null, rec: null };
  let want = false, ctl = null, retry = 0, retryTimer = 0, bmp = null, decoding = false, pending = null, idleTimer = 0, big = null, live = false;
  const surfaces = new Set(); // { canvas, wrap, ptr }
  const tell = () => { onState?.({ ...st }); paintBig(); };

  // ---- the pictures ----
  const paint = (s) => {
    if (!bmp) return;
    if (s.canvas.width !== bmp.width || s.canvas.height !== bmp.height) { s.canvas.width = bmp.width; s.canvas.height = bmp.height; }
    s.canvas.getContext("2d").drawImage(bmp, 0, 0);
  };
  const frame = async (bytes) => {
    pending = bytes;
    if (decoding) return; // only the newest is drawn
    decoding = true;
    while (pending) {
      const b = pending; pending = null;
      try {
        const next = await createImageBitmap(new Blob([b], { type: "image/jpeg" }));
        bmp?.close?.();
        bmp = next;
        for (const s of surfaces) paint(s);
        if (!st.painted) { st.painted = true; tell(); }
      } catch { /* a broken picture: the next one comes */ }
    }
    decoding = false;
  };

  // ---- its pointer ----
  const place = (s, x, y) => {
    const r = s.wrap.getBoundingClientRect();
    s.ptr.style.transform = `translate(${(x / st.width) * r.width}px, ${(y / st.height) * r.height}px)`;
  };
  const ripple = (s, x, y, twice) => {
    const dot = el("span.rq-ripple" + (twice ? ".two" : ""), { style: { left: `${(x / st.width) * 100}%`, top: `${(y / st.height) * 100}%` } });
    s.wrap.append(dot);
    setTimeout(() => dot.remove(), 700);
  };
  let pos = null; // where its pointer is, in the page's own pixels; null until it has pointed at something
  const settle = (s) => {
    if (!pos) return;
    place(s, pos.x, pos.y);
    s.ptr.classList.add("on");
  };
  const act = (a) => {
    st.what = a.what || "";
    clearTimeout(idleTimer);
    if (a.x != null) pos = { x: a.x, y: a.y };
    for (const s of surfaces) {
      if (a.x != null) {
        settle(s);
        if (a.kind === "click") setTimeout(() => ripple(s, a.x, a.y, a.count === 2), 200); // when the pointer has arrived
        if (a.kind === "drag" && a.x2 != null) setTimeout(() => { pos = { x: a.x2, y: a.y2 }; settle(s); }, 320);
      }
      s.ptr.classList.remove("idle"); // a pointer with no place yet stays hidden: it has nowhere to be
      s.ptr.dataset.kind = a.kind || "";
    }
    idleTimer = setTimeout(() => { for (const s of surfaces) s.ptr.classList.add("idle"); st.what = ""; paintBig(); }, 3500);
    paintBig();
  };
  const resized = () => { for (const s of surfaces) settle(s); };
  window.addEventListener("resize", resized);

  // ---- the stream ----
  const got = (kind, body) => {
    if (kind === 70) return frame(body); // "F"
    let m;
    try { m = JSON.parse(new TextDecoder().decode(body)); } catch { return; }
    if (m.t === "state") {
      Object.assign(st, { open: !!m.open, url: m.url || "", working: !!m.working, control: !!m.control, width: m.width || 1280, height: m.height || 800, error: "",
        check: m.check || null, rec: m.rec || null });
      if (!st.open) { st.painted = false; bmp?.close?.(); bmp = null; pos = null; for (const s of surfaces) s.ptr.classList.remove("on"); }
      tell();
    } else if (m.t === "url") { st.url = m.url || ""; tell(); }
    else if (m.t === "act") act(m);
    else if (m.t === "control") {
      st.control = !!m.on;
      if (!m.on && m.away) toast(`${name()} has its browser back.`, "info");
      tell();
    } else if (m.t === "error") { st.error = m.error || "No picture right now"; tell(); }
    else if (m.t === "check") { st.check = m.check || null; tell(); }
    else if (m.t === "rec") { st.rec = m.rec || null; tell(); }
  };
  const run = async () => {
    const mine = (ctl = new AbortController());
    try {
      const res = await fetch(api.url("/api/agent/device/stream"), { signal: mine.signal, cache: "no-store" });
      if (!res.ok || !res.body) throw new Error(`${res.status}`);
      live = true; retry = 0;
      const reader = res.body.getReader();
      let buf = new Uint8Array(0);
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        if (buf.length) { const n = new Uint8Array(buf.length + value.length); n.set(buf); n.set(value, buf.length); buf = n; } else buf = value;
        let at = 0;
        while (buf.length - at >= 5) {
          const size = ((buf[at + 1] << 24) | (buf[at + 2] << 16) | (buf[at + 3] << 8) | buf[at + 4]) >>> 0;
          if (buf.length - at < 5 + size) break;
          got(buf[at], buf.slice(at + 5, at + 5 + size));
          at += 5 + size;
        }
        if (at) buf = buf.slice(at);
      }
    } catch { /* closed, or the connection dropped */ }
    live = false;
    if (ctl === mine) ctl = null;
    if (want && !ctl) { retry = Math.min(retry + 1, 6); clearTimeout(retryTimer); retryTimer = setTimeout(() => { if (want && !ctl) run(); }, 400 * 2 ** retry); }
  };
  const watch = (on) => {
    want = !!on || !!big;
    if (want && !ctl) { clearTimeout(retryTimer); run(); }
    else if (!want && ctl) { clearTimeout(retryTimer); ctl.abort(); ctl = null; }
  };

  // ---- a screen: the canvas, and the pointer over it ----
  const surface = (cls) => {
    const canvas = el("canvas", { width: 1280, height: 800 });
    const ptr = el("i.rq-ptr", { "aria-hidden": "true" }, el("span", { html: I.cursor }), el("em"));
    const wrap = el(cls, canvas, ptr);
    const s = { canvas, wrap, ptr };
    surfaces.add(s);
    paint(s);
    requestAnimationFrame(() => settle(s)); // once it is on the page and has a size
    return s;
  };
  const small = surface("span.rq-screen");
  const mini = el("button.rq-shot", { type: "button", title: "Open its browser", on: { click: () => open() } }, small.wrap);

  // ---- the user at the wheel ----
  const queue = [];
  let flying = false, failed = false;
  const pump = async () => {
    if (flying || !queue.length) return;
    flying = true;
    const events = queue.splice(0, 80);
    try { await api.post("/api/agent/device", { op: "input", events }); failed = false; }
    catch (e) { if (!failed) { failed = true; toast(e.message, "err", 5000); } queue.length = 0; }
    flying = false;
    if (queue.length) pump();
  };
  const push = (e) => {
    const last = queue[queue.length - 1];
    if (e.k === "m" && last?.k === "m") queue[queue.length - 1] = e; // only where the mouse is now
    else if (e.k === "w" && last?.k === "w") { last.dx += e.dx; last.dy += e.dy; }
    else queue.push(e);
    pump();
  };
  const ask = async (body, quiet) => {
    try { const r = await api.post("/api/agent/device", body); if (r && r.t === "state") got(74, new TextEncoder().encode(JSON.stringify(r))); return true; }
    catch (e) { if (!quiet) toast(e.message, "err", 6000); return false; }
  };
  const take = async () => { if (await ask({ op: "take" })) { st.control = true; tell(); big?.stage.focus({ preventScroll: true }); } };
  // show it once (engine/showme.py): what you do while it records becomes a task it knows, maybe a routine
  const record = async () => {
    if (!st.rec) { if (await ask({ op: "record", on: true })) { st.control = true; tell(); big?.stage.focus({ preventScroll: true }); } return; }
    saveForm();
  };
  const saveForm = () => {
    if (!big || big.win.querySelector(".rq-dev-save")) return;
    const n = name();
    const nameIn = el("input", { placeholder: "What is this task called? (e.g. Download my invoice)", maxlength: 80, required: true });
    const every = el("select", el("option", { value: "" }, "Only when I ask"), el("option", { value: "daily" }, "Every day"),
      el("option", { value: "weekdays" }, "Every weekday"), el("option", { value: "weekly" }, "Every week"), el("option", { value: "hourly" }, "Every hour"));
    const time = el("input", { type: "time", value: "09:00" });
    const day = el("select", ...["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((d, i) => el("option", { value: i }, d)));
    const when = () => { time.hidden = !["daily", "weekdays", "weekly"].includes(every.value); day.hidden = every.value !== "weekly"; };
    every.addEventListener("change", when);
    when();
    const shut = () => box.remove();
    const send = async (save) => {
      const body = { op: "record", on: false, save, name: nameIn.value.trim(), every: every.value, time: time.value, weekday: +day.value };
      try {
        const r = await api.post("/api/agent/device", body);
        st.rec = null; tell(); shut();
        if (save) toast(r.routine ? `${n} learned it, and will do it ${every.selectedOptions[0].textContent.toLowerCase()}.` : `${n} learned “${body.name}”. Ask for it by name any time.`, "ok", 6000);
      } catch (e) { toast(e.message, "err", 6000); }
    };
    const form = el("form", { on: { submit: (e) => { e.preventDefault(); send(true); } } },
      el("h4", `Teach ${n} this task`), el("p", `${st.rec?.steps || 0} steps recorded. ${n} gets them in your chat and remembers how to do it.`),
      nameIn, el("div.row", every, day, time),
      el("div.btns", el("button", { type: "button", on: { click: () => send(false) } }, "Discard"), el("button", { type: "button", on: { click: shut } }, "Keep recording"),
        el("button.go", { type: "submit" }, "Save")));
    const box = el("div.rq-dev-save", form);
    big.win.append(box);
    nameIn.focus();
  };
  const give = async (quiet) => { if (await ask({ op: "release" }, quiet)) { st.control = false; tell(); } };

  const open = (andTake) => {
    if (big) return;
    const s = surface("div.rq-dev-screen");
    const at = (e) => { const r = s.canvas.getBoundingClientRect(); return { x: Math.round(((e.clientX - r.left) / r.width) * st.width * 10) / 10, y: Math.round(((e.clientY - r.top) / r.height) * st.height * 10) / 10 }; };
    const stage = el("div.rq-dev-stage", { tabindex: "0" }, s.wrap);
    const mouse = (k) => (e) => {
      if (!st.control) return;
      e.preventDefault();
      if (k === "d") stage.focus({ preventScroll: true });
      push({ k, ...at(e), btn: e.button, n: Math.min(e.detail || 1, 3), b: e.buttons, mods: mods(e) });
    };
    s.wrap.addEventListener("mousedown", mouse("d"));
    s.wrap.addEventListener("mouseup", mouse("u"));
    s.wrap.addEventListener("mousemove", (e) => { if (st.control) push({ k: "m", ...at(e), b: e.buttons, mods: mods(e) }); });
    s.wrap.addEventListener("contextmenu", (e) => { if (st.control) e.preventDefault(); });
    s.wrap.addEventListener("wheel", (e) => { if (!st.control) return; e.preventDefault(); push({ k: "w", ...at(e), dx: e.deltaX, dy: e.deltaY, mods: mods(e) }); }, { passive: false });
    const key = (k) => (e) => {
      if (!st.control || e.isComposing) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "v") return; // the paste event carries the text
      e.preventDefault(); e.stopPropagation();
      push({ k, key: e.key, code: e.code, vk: e.keyCode, mods: mods(e) });
    };
    stage.addEventListener("keydown", key("kd"));
    stage.addEventListener("keyup", key("ku"));
    stage.addEventListener("paste", (e) => { if (!st.control) return; e.preventDefault(); const text = e.clipboardData?.getData("text/plain") || ""; if (text) push({ k: "t", text }); });

    const addr = el("input", { spellcheck: false, autocomplete: "off", placeholder: "Take control to go somewhere yourself" });
    const go = (where) => () => st.control && ask({ op: "nav", go: where });
    const navs = [el("button", { type: "button", title: "Back", html: I.back, on: { click: go("back") } }), el("button", { type: "button", title: "Forward", html: I.fwd, on: { click: go("forward") } }),
      el("button", { type: "button", title: "Reload", html: I.reload, on: { click: go("reload") } })];
    const form = el("form.rq-dev-addr", { on: { submit: (e) => { e.preventDefault(); if (st.control && addr.value.trim()) { ask({ op: "nav", go: addr.value.trim() }); stage.focus({ preventScroll: true }); } } } }, el("i", { html: I.globe }), addr);
    const who = el("span.rq-dev-who");
    const btn = el("button.rq-dev-take", { type: "button", on: { click: () => (st.control ? give() : take()) } });
    const rec = el("button.rq-dev-rec", { type: "button", on: { click: () => record() } });
    const check = el("div.rq-dev-check");
    s.wrap.append(check);
    const foot = el("p.rq-dev-foot");
    const empty = el("div.rq-dev-empty");
    const win = el("div.rq-dev-win",
      el("header.rq-dev-bar", el("div.rq-dev-nav", navs), form, who, rec, btn,
        el("button.rq-dev-x", { type: "button", title: "Close (Esc)", html: I.x, on: { click: () => close() } })),
      stage, empty, foot);
    win.style.position = win.style.position || "relative";
    const node = el("div.rq-dev", { on: { mousedown: (e) => { if (e.target === node) close(); } } }, win);
    big = { node, s, stage, addr, navs, who, btn, foot, empty, rec, check, win };
    root.append(node);
    requestAnimationFrame(() => node.classList.add("on"));
    watch(true);
    paintBig();
    if (andTake) take();
  };
  const close = () => {
    if (!big) return;
    const b = big;
    big = null;
    surfaces.delete(b.s);
    if (st.control) give(true); // closing the window hands the browser back
    b.node.classList.remove("on");
    setTimeout(() => b.node.remove(), 320);
    tell();
  };
  function paintBig() {
    if (!big) return;
    const b = big, n = name();
    b.node.dataset.mine = st.control ? "1" : "";
    b.node.dataset.open = st.open ? "1" : "";
    b.node.dataset.busy = st.working && !st.control ? "1" : "";
    for (const x of b.navs) x.disabled = !st.control;
    b.addr.readOnly = !st.control;
    if (document.activeElement !== b.addr) b.addr.value = st.url && st.url !== "about:blank" ? st.url : "";
    b.addr.placeholder = st.control ? "Type an address" : "Take control to go somewhere yourself";
    b.who.replaceChildren(el("i"), st.control ? "You're driving" : st.working ? `${n} is driving` : st.open ? `${n}'s browser` : "Closed");
    b.btn.replaceChildren(el("i", { html: st.control ? I.hand : I.wheel }), st.control ? `Hand back to ${n}` : "Take control");
    b.rec.classList.toggle("on", !!st.rec);
    b.rec.replaceChildren(el("i"), st.rec ? `Stop · ${st.rec.steps} step${st.rec.steps === 1 ? "" : "s"}` : `Show ${n} once`);
    b.rec.title = st.rec ? "Stop recording, name the task, and choose if it comes back" : `Do a task here while ${n} watches: it learns it, and can do it on a schedule`;
    b.rec.hidden = !st.open;
    b.check.hidden = !st.check;
    b.check.textContent = st.check ? `${st.check.kind[0].toUpperCase()}${st.check.kind.slice(1)} on ${st.check.site}: take control and pass it yourself. ${n} carries on by itself.` : "";
    b.foot.replaceChildren(st.error ? st.error : st.rec ? `Recording: do the task once, the way you want ${n} to do it. Sign in before you start: what you type is written down (password boxes are left out where the page can be read).` : st.control ? `Your mouse and keys go to ${n}'s browser on ${homeName()}. ${n} waits until you hand it back.`
      : st.what ? st.what : st.open ? (st.working ? `${n} is working…` : `Live from ${homeName()}. Take control to click and type in it yourself.`) : "");
    b.empty.replaceChildren(...(st.open ? [] : [el("b", `${n}'s browser is closed`), el("p", `It opens when ${n} needs a site. You can also open it yourself, to sign in somewhere for it or just to look around.`),
      el("button.rq-dev-take", { type: "button", on: { click: () => take() } }, el("i", { html: I.wheel }), "Open it and drive")]));
    for (const s of surfaces) s.ptr.querySelector("em").textContent = n;
  }

  return {
    mini, watch, open, close, take,
    state: () => ({ ...st }),
    shown: () => !!big,
    driving: () => !!big && st.control,
    destroy: () => { want = false; window.removeEventListener("resize", resized); clearTimeout(retryTimer); clearTimeout(idleTimer); ctl?.abort(); ctl = null; if (big) { if (st.control) give(true); big.node.remove(); big = null; } bmp?.close?.(); bmp = null; },
  };
}
