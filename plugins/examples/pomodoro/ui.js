// Pomodoro: 25-minute focus timer button next to the message box and /pomodoro command.
export function activate(afh) {
  const { el, icon } = afh.ui;
  const DURATION_MS = 25 * 60 * 1000;

  let endsAt = null;
  let tick = null;
  let lastRunning = null;

  const remainingMs = () => (endsAt == null ? 0 : Math.max(0, endsAt - Date.now()));
  const minsLeft = (ms) => Math.max(1, Math.ceil(ms / 60000));
  const formatClock = (ms) => {
    const s = Math.ceil(ms / 1000);
    return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  };

  afh.css(`
    .pomo-btn { font-variant-numeric: tabular-nums; gap: 5px; }
    .pomo-btn .pomo-time { font-size: 12px; font-weight: 600; }
    .pomo-btn.is-running {
      color: var(--accent);
      background: color-mix(in srgb, var(--accent) 12%, transparent);
      box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 35%, transparent);
    }
    .pomo-btn.is-running:hover {
      background: color-mix(in srgb, var(--accent) 18%, transparent);
      color: var(--accent);
    }
  `);

  const icoEl = el("span.ico", { html: icon("clock") });
  const timeEl = el("span.pomo-time", "25m");
  const btn = el(
    "button.pill.pomo-btn",
    {
      type: "button",
      title: "Start 25-minute Pomodoro timer",
      "aria-pressed": "false",
      onclick: () => (endsAt != null ? stop() : start()),
    },
    icoEl,
    timeEl
  );

  function sync() {
    const running = endsAt != null;
    const rem = running ? remainingMs() : DURATION_MS;
    const mins = running ? minsLeft(rem) : 25;
    if (running !== lastRunning) {
      lastRunning = running;
      icoEl.innerHTML = icon(running ? "stop" : "clock");
      btn.classList.toggle("is-running", running);
      btn.setAttribute("aria-pressed", String(running));
    }
    const label = `${mins}m`;
    if (timeEl.textContent !== label) timeEl.textContent = label;
    btn.title = running
      ? `Pomodoro running (${formatClock(rem)} left) — click to stop`
      : "Start 25-minute Pomodoro timer";
  }

  function onTick() {
    if (endsAt == null) return;
    if (remainingMs() <= 0) {
      endsAt = null;
      if (tick) {
        clearInterval(tick);
        tick = null;
      }
      sync();
      afh.toast("Pomodoro complete — 25 minutes done!", "ok", 8000);
      return;
    }
    sync();
  }

  function start() {
    if (endsAt != null) {
      afh.toast(`Pomodoro already running (${minsLeft(remainingMs())}m left)`, "info");
      return;
    }
    endsAt = Date.now() + DURATION_MS;
    if (!tick) tick = setInterval(onTick, 1000);
    sync();
    afh.toast("Pomodoro started — 25m focus", "ok");
  }

  function stop() {
    if (endsAt == null) return;
    endsAt = null;
    if (tick) {
      clearInterval(tick);
      tick = null;
    }
    sync();
    afh.toast("Pomodoro stopped", "info");
  }

  afh.slot("composer-right", (box) => {
    if (!btn.isConnected) box.replaceChildren(btn);
    sync();
  });

  afh.command("pomodoro", {
    description: "Start a 25-minute Pomodoro focus timer",
    run: (args) => {
      if (String(args || "").trim().toLowerCase() === "stop") stop();
      else start();
    },
  });

  afh.onUnload(() => {
    if (tick) {
      clearInterval(tick);
      tick = null;
    }
  });
}
