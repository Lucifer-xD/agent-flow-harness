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

  // the guide: he lives in the tour's own sea (js/world.js stands him on the water). He comes up out of it when the mark is
  // drawn, rides beside you as you scroll, says each chapter's line as the tour reaches it, dives across when a chapter
  // stands on his side, and when you allow the command in "Stay in control" the session runs, ends, and he tells you.
  const guide = $("#guide"), gcan = $("#guide-canvas"), gsay = $("#guide-say"), gpin = $("#guide-pin");
  const sea = guide && !document.documentElement.classList.contains("no3d") && window.afhWorld?.guide;
  const G = sea && createRafiq(gcan, { floor: false, zoom: 1, max: 320 });
  if (G) {
    const me = asLook(CHARACTERS[0]);
    G.style(me);
    const ride = window.afhWorld.guide(gcan, gpin);
    const caps = $$(".world .w-cap[data-say]");
    let now = null, typing = 0, hiding = 0, line = "";
    // his words: the bubble springs out of him and the line types itself while his mouth moves
    const speak = (text) => {
      if (text === line && gpin.classList.contains("show")) return;
      line = text; clearInterval(typing); clearTimeout(hiding);
      gpin.classList.remove("show");
      setTimeout(() => {
        if (line !== text) return;
        let n = reduced ? text.length : 0;
        gsay.textContent = text.slice(0, n); gpin.classList.add("show");
        const end = () => { clearInterval(typing); G.talk(false); if (ride.tall) hiding = setTimeout(() => gpin.classList.remove("show"), 3000); };
        if (n) return end();
        G.talk(true);
        typing = setInterval(() => { n++; gsay.textContent = text.slice(0, n); if (n >= text.length) end(); }, 26);
      }, reduced ? 0 : 190);
    };
    // what he does as each chapter arrives: [how he feels, how high he jumps]
    const ACTS = [["wave", 0.2], ["agree", 0.24], ["think", 0.18], ["wink", 0.32], ["hype", 0.42], ["love", 0.36]];
    const act = (i) => {
      const [what, high] = ACTS[i] || ACTS[1];
      if (what === "wave") G.idle("wave"); else G.feel(what, 1700);
      G.hop(0.5); ride.jump(high);
    };
    const tick = () => {
      const cap = caps.find((c) => c.classList.contains("w-on"));
      if (!cap || cap === now || !ride.box.on) return;
      now = cap;
      speak(ride.tall && cap.dataset.sayShort || cap.dataset.say);
      if (ride.riding) act(caps.indexOf(cap));
    };
    ride.on.rise = () => { gpin.classList.remove("show"); line = ""; if (reduced) setTimeout(tick, 80); };
    ride.on.dive = () => { gpin.classList.remove("show"); line = ""; G.feel("surprise", 500); now = null; };
    ride.on.land = () => { G.hop(0.45); G.poke(); setTimeout(tick, 120); };
    ride.on.move = (dir) => G.watch(true, dir * 0.9, 0.1);
    ride.on.stop = () => { G.watch(false); G.hop(0.3); };
    // a shooting star: he looks up at it. And now and then, left alone, he does a little something of his own
    ride.on.star = (x) => { if (!ride.riding || document.hidden) return; G.look(x > 0 ? 0.7 : -0.7, -1); setTimeout(() => G.look(0, 0), 1300); };
    const mine = PERSONAS.cheerful.idle;
    setInterval(() => {
      if (!ride.riding || document.hidden || reduced || $("#world-sec").getBoundingClientRect().bottom < 0) return;
      const move = mine[Math.floor(Math.random() * mine.length)];
      G.idle(move); if (move === "bounce") ride.jump(0.14, 0.4);
    }, 7000);
    new MutationObserver(tick).observe($(".world-pin"), { attributes: true, attributeFilter: ["class"], subtree: true });
    G.ready(me).then(() => { G.draw(); ride.start(); });
    // he watches the pointer, perks up when it comes close, and laughs when you touch him
    let near = false;
    addEventListener("pointermove", (e) => {
      const b = ride.box; if (!b.on || scrollY > innerHeight * 7) return;
      if (!ride.riding) return;
      G.look((e.clientX - b.x) / 620, (e.clientY - (b.y - b.h * 0.5)) / 620);
      const close = ride.hit(e.clientX, e.clientY);
      if (close !== near) { near = close; guide.parentElement.classList.toggle("rq-near", close); if (close) { G.idle("wiggle"); ride.jump(0.16, 0.34); } }
    }, { passive: true });
    addEventListener("click", (e) => {
      if (!ride.hit(e.clientX, e.clientY) || e.target.closest("a, button, input, .w-cap.w-on")) return;
      G.feel("laugh"); G.spin(1); ride.jump(0.55, 0.7);
      speak("Hey! That tickles.");
      setTimeout(() => { if (now) speak(now.dataset.say); }, 2600);
    });
    const live = $("#oh-live"), ask = $("#oh-ask"), sub = $("#oh-live-sub"), title = $("#oh-ask-t");
    let ran = false;
    const answer = (yes) => {
      if (ran || !ask) return;
      ran = true;
      ask.classList.add("done");
      if (!yes) { title.textContent = "Rejected. It will find another way."; sub.textContent = "This PC \u00b7 thinking again"; G.feel("think", 1600); speak("No problem. Your call."); return; }
      title.textContent = "Allowed";
      sub.textContent = "This PC \u00b7 running npm run build";
      live.classList.add("run");
      G.feel("think", 2400); ride.jump(0.3);
      speak("On it.");
      setTimeout(() => {
        live.classList.remove("run");
        live.classList.add("ok");
        sub.textContent = "This PC \u00b7 build passed, 42 tests";
        G.feel("hype", 1800); G.hop(0.6); ride.jump(0.6, 0.75);
        speak("Done. I told you I finish the job.");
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
  // the section takes his colour: his crest's over a body with no colour of its own (ink, graphite), else his body's
  // (the same rule as the app's: web/js/agent.js pageColours)
  const pageColour = (c) => {
    const n = parseInt(String(c.body || "#000000").slice(1), 16) || 0, v = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
    return c.extra === "strands" && (Math.max(...v) - Math.min(...v)) / 255 < 0.12 ? "#ff5f4e" : c.body;
  };
  const pick = (c, quiet) => {
    who = c;
    R.style(asLook(c), !!quiet);
    sec.style.setProperty("--k", pageColour(c));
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
