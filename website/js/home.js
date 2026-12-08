// The home page: Rafiq as the tour's guide, the window that stands up, the flow board, the live file, the
// modes, Rafiq's stage and the phone. Everything that loops runs only while its section is on screen.
import { CODE } from "./code-sample.js";

const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const onSight = (el, fn, margin = "0px 0px -15% 0px") => {
  if (!el) return;
  const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { io.disconnect(); fn(); } }, { rootMargin: margin });
  io.observe(el);
};
/** `on(true)` while `el` is on screen, `on(false)` when it leaves. */
const whileSeen = (el, on) => {
  if (!el) return;
  new IntersectionObserver((es) => es.forEach((e) => on(e.isIntersecting)), { rootMargin: "80px 0px" }).observe(el);
};

$$("[data-mark-big]").forEach((el) => { el.innerHTML = window.afhMarkSvg?.(240) || ""; });
$$("[data-mark-svg]").forEach((el) => { el.innerHTML = window.afhMarkSvg?.(26) || ""; });

// ---- loops run only in sight ----
$$(".flow-board, .mq, .bento").forEach((el) => whileSeen(el, (seen) => el.classList.toggle("run", seen && !reduced)));
// the marquee: each row holds its names twice, so the loop has no seam
$$(".mq-track").forEach((t) => { t.append(...[...t.children].map((c) => { const k = c.cloneNode(true); k.setAttribute("aria-hidden", "true"); return k; })); });

// ---- the window stands up as you reach it; its tabs change the interface ----
const tilt = $(".show-tilt");
if (tilt && !reduced) {
  let queued = false;
  const update = () => {
    queued = false;
    const r = tilt.getBoundingClientRect(), vh = innerHeight;
    const t = Math.min(1, Math.max(0, (r.top - vh * 0.22) / (vh * 0.62)));
    tilt.style.setProperty("--t", t.toFixed(3));
  };
  const ask = () => { if (!queued) { queued = true; requestAnimationFrame(update); } };
  addEventListener("scroll", ask, { passive: true });
  addEventListener("resize", ask);
  update();
}
const shot = $("#show-img");
$$(".show-tabs button").forEach((b) => b.addEventListener("click", () => {
  $$(".show-tabs button").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-selected", String(x === b)); });
  const dark = window.afhTheme?.get() === "dark";
  shot.classList.add("swap");
  setTimeout(() => {
    shot.dataset.light = b.dataset.shot;
    shot.dataset.dark = b.dataset.shotDark;
    shot.src = dark ? b.dataset.shotDark : b.dataset.shot;
    shot.onload = () => shot.classList.remove("swap");
    setTimeout(() => shot.classList.remove("swap"), 600);
  }, 200);
}));

// ---- the live file: the agent types a login form ----
function streamCode(el, speed = 18) {
  if (!el) return;
  if (reduced) { el.innerHTML = CODE.map(([k, t]) => `<span class="${k}">${t.replace(/</g, "&lt;")}</span>`).join(""); return; }
  let part = 0, ch = 0, span = null, seen = true;
  const caret = document.createElement("span");
  caret.className = "caret";
  const pre = el.parentElement;
  whileSeen(pre, (s) => { const was = seen; seen = s; if (s && !was) step(); });
  const step = () => {
    if (!seen) return; // waits until it is back on screen
    if (part >= CODE.length) { setTimeout(() => { el.textContent = ""; part = 0; ch = 0; span = null; step(); }, 2600); return; }
    const [kind, text] = CODE[part];
    if (!span) { span = document.createElement("span"); span.className = kind; el.append(span); }
    span.textContent = text.slice(0, ++ch);
    el.append(caret);
    pre.scrollTop = pre.scrollHeight;
    if (ch >= text.length) { part++; ch = 0; span = null; }
    setTimeout(step, text[ch - 1] === "\n" ? speed * 5 : speed + Math.random() * speed);
  };
  step();
}
onSight($("[data-live]"), () => streamCode($("[data-live]"), 22));

// ---- modes ----
$$(".mode-tabs button").forEach((b) => b.addEventListener("click", () => {
  $$(".mode-tabs button").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-selected", String(x === b)); });
  $$(".mode-pane").forEach((p) => p.classList.toggle("on", p.dataset.mode === b.dataset.mode));
}));

// ---- provider logos (Lobe Icons, MIT), loaded when the first of them comes near ----
onSight($("[data-logos]"), async () => {
  try {
    const { providerLogo } = await import("./provider-logos.js");
    $$("[data-logos] [data-p]").forEach((el) => {
      const svg = providerLogo(el.dataset.p, el.textContent);
      if (!svg) return;
      const box = document.createElement("span");
      box.className = "lg";
      box.setAttribute("aria-hidden", "true");
      box.innerHTML = svg;
      el.prepend(box);
    });
  } catch { /* the names alone are fine */ }
}, "0px 0px 400px 0px");

// ---- counters ----
$$("[data-count]").forEach((el) => {
  const to = Number(el.dataset.count);
  if (reduced || !to) return;
  el.textContent = "0";
  onSight(el, () => {
    const t0 = performance.now(), dur = 1400;
    const run = () => {
      const k = Math.min(1, (performance.now() - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = Math.round(to * e).toLocaleString("en-US");
      if (k < 1) requestAnimationFrame(run);
    };
    run();
  });
});

// ---- the phone's notification drops in ----
onSight($("#ph-note"), () => setTimeout(() => $("#ph-note").classList.add("in"), 900), "0px 0px -30% 0px");

// ---- Rafiq: the guide in the tour, and himself on his stage ----
const say = (el, text) => {
  if (!el || el.dataset.now === text) return;
  el.dataset.now = text;
  el.classList.add("swap");
  setTimeout(() => { el.textContent = text; el.classList.remove("swap"); }, 220);
};
(async () => {
  // he waits for the tour's own scene to be up: two things asking the graphics card to build at once slow both
  await new Promise((go) => {
    const place = $("#world"), t0 = Date.now();
    const check = () => (!place || place.classList.contains("w-in") || Date.now() - t0 > 6000 || document.documentElement.classList.contains("no3d") ? setTimeout(go, 600) : setTimeout(check, 200));
    check();
  });
  let mod, cast;
  try { [mod, cast] = await Promise.all([import("./rafiq3d.js"), import("./rafiq-cast.js")]); } catch { return; }
  const { createRafiq } = mod, { CHARACTERS, PERSONAS, asLook } = cast;
  const lookAt = (R, box, e, reach = 520) => {
    const r = box.getBoundingClientRect();
    if (r.width) R.look((e.clientX - r.left - r.width / 2) / reach, (e.clientY - r.top - r.height / 2) / reach);
  };

  // the guide: he says each chapter's line as the tour reaches it, steps aside when a chapter stands on his side,
  // and when you allow the command in "Stay in control" the session runs, ends, and he tells you.
  const guide = $("#guide"), gcan = $("#guide-canvas"), gsay = $("#guide-say");
  const G = guide && createRafiq(gcan, { floor: false, zoom: 1, max: 320 });
  if (G) {
    G.style(asLook(CHARACTERS[0]));
    guide.classList.add("on");
    const caps = $$(".world .w-cap[data-say]");
    let now = null, side = false;
    const FEEL = ["wave", "think", "agree", "wink", "hype", "love"];
    const tick = () => {
      const cap = caps.find((c) => c.classList.contains("w-on"));
      if (cap && cap !== now) {
        now = cap;
        const left = cap.classList.contains("w-right");
        if (left !== side) {
          side = left;
          guide.classList.add("away");
          setTimeout(() => { guide.classList.toggle("left", left); guide.classList.remove("away"); }, reduced ? 0 : 260);
        }
        say(gsay, cap.dataset.say);
        const what = FEEL[caps.indexOf(cap)] || "agree";
        if (what === "wave") G.idle("wave"); else G.feel(what, 1600);
        G.hop(0.5);
      }
    };
    new MutationObserver(tick).observe($(".world-pin"), { attributes: true, attributeFilter: ["class"], subtree: true });
    tick();
    if (!gsay.textContent) say(gsay, caps[0]?.dataset.say || "Hi, I'm Rafiq.");
    addEventListener("pointermove", (e) => { if (scrollY < innerHeight * 7) lookAt(G, gcan, e, 700); }, { passive: true });
    gcan.addEventListener("click", () => { G.feel("laugh"); say(gsay, "Hey! That tickles."); setTimeout(() => { now = null; tick(); }, 2400); });
    const live = $("#oh-live"), ask = $("#oh-ask"), sub = $("#oh-live-sub"), title = $("#oh-ask-t");
    let ran = false;
    const answer = (yes) => {
      if (ran || !ask) return;
      ran = true;
      ask.classList.add("done");
      if (!yes) { title.textContent = "Rejected. It will find another way."; sub.textContent = "This PC \u00b7 thinking again"; G.feel("think", 1600); say(gsay, "No problem. Your call."); return; }
      title.textContent = "Allowed";
      sub.textContent = "This PC \u00b7 running npm run build";
      live.classList.add("run");
      G.feel("think", 2400);
      say(gsay, "On it.");
      setTimeout(() => {
        live.classList.remove("run");
        live.classList.add("ok");
        sub.textContent = "This PC \u00b7 build passed, 42 tests";
        G.feel("hype", 1800); G.hop(0.6);
        say(gsay, "Done. I told you I finish the job.");
      }, reduced ? 300 : 3200);
    };
    $("#oh-yes")?.addEventListener("click", () => answer(true));
    $("#oh-no")?.addEventListener("click", () => answer(false));
  } else if (guide) guide.remove();

  // the stage
  const stage = $("#rq-stage"), can = $("#rq-canvas"), sec = $("#rafiq");
  if (!stage) return;
  await new Promise((go) => onSight(stage, go, "0px 0px 900px 0px")); // built when the page gets near him
  const R = createRafiq(can, { floor: true, zoom: 1, max: 620 });
  if (!R) { stage?.classList.add("flat"); return; }
  let who = CHARACTERS[0], seen = false, idleT = 0;
  const bubble = $("#rq-say"), name = $("#rq-name"), castBox = $("#rq-cast");
  const pick = (c, quiet) => {
    who = c;
    R.style(asLook(c), !!quiet);
    sec.style.setProperty("--k", c.body);
    name.textContent = c.name;
    $$("button", castBox).forEach((b) => b.classList.toggle("on", b.dataset.id === c.id));
    if (!quiet) { say(bubble, `${c.name}. ${c.sub}.`); R.joy(900); }
  };
  castBox.append(...CHARACTERS.map((c) => {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.id = c.id;
    b.innerHTML = `<i style="--a:${c.body};--b:${c.body2}"></i>${c.name}`;
    b.addEventListener("click", () => pick(c));
    return b;
  }));
  pick(who, true);
  can.addEventListener("click", () => { R.poke(); R.feel(["laugh", "surprise", "wink", "love"][Math.floor(Math.random() * 4)]); });
  stage.addEventListener("pointermove", (e) => lookAt(R, can, e, 420), { passive: true });
  stage.addEventListener("pointerleave", () => R.look(0, 0));

  // a short chat plays beside him while he is on screen
  const steps = $$("[data-rq-step]");
  let chatT = [];
  const play = () => {
    chatT.forEach(clearTimeout);
    steps.forEach((s) => s.classList.remove("in"));
    const at = (ms, f) => chatT.push(setTimeout(() => { if (seen) f(); }, ms));
    at(900, () => { steps[0].classList.add("in"); R.watch(true, 0.8, 0.5); });
    at(1900, () => { R.watch(false); R.feel("love", 1400); });
    at(3300, () => { steps[1].classList.add("in"); R.talk(true); });
    at(5200, () => R.talk(false));
    at(6200, () => { steps[2].classList.add("in"); R.feel("agree"); });
    at(8200, () => { steps[3].classList.add("in"); R.hop(0.8); });
    at(14000, play);
  };
  whileSeen(stage, (s) => {
    seen = s;
    clearInterval(idleT);
    if (!s || reduced) { chatT.forEach(clearTimeout); return; }
    play();
    idleT = setInterval(() => { const p = PERSONAS[who.persona] || PERSONAS.cheerful; R.idle(p.idle[Math.floor(Math.random() * p.idle.length)]); }, 5200);
  });
})();
