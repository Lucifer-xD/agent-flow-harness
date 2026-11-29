// The owner's error reports (admin.html#errors). The apps send these only when their user turned
// "Send error reports" on; the relay groups them into issues (one fingerprint = one problem).
// Data: GET /relay/api/admin/errors (the list) and /relay/api/admin/errors/<fp> (one issue in full);
// PATCH changes an issue's status or note, DELETE forgets it. Both answer 404 to anyone but the owner.
(() => {
  const KINDS = {
    exception: { name: "Engine error", plural: "Engine errors", color: "var(--k-exception)" },
    provider: { name: "Model reply", plural: "Model replies", color: "var(--k-provider)" },
    client: { name: "App page", plural: "App pages", color: "var(--k-client)" },
    crash: { name: "Crash", plural: "Crashes", color: "var(--k-crash)" },
  };
  const STATUS = { open: "Open", resolved: "Resolved", ignored: "Ignored" };
  const SORTS = [["recent", "Latest"], ["events", "Most reports"], ["installs", "Most installs"], ["new", "Newest"]];
  const BASE = "/relay/api/admin/errors";

  let A = null;           // the helpers admin.js shares (h, svg, bars...)
  let data = null;        // the last list from the server
  let open = null;        // the issue shown in the drawer, in full
  let pick = 0;           // which of its reports is shown (0 = newest)
  let timer = 0;
  const f = read();       // the filters, kept for the next visit

  function read() {
    const d = { days: 14, status: "open", kind: "", version: "", q: "", sort: "recent" };
    try { Object.assign(d, JSON.parse(localStorage.getItem("afh-admin-errors") || "{}")); } catch {}
    d.q = "";
    return d;
  }
  function keep() {
    try { localStorage.setItem("afh-admin-errors", JSON.stringify({ ...f, q: "" })); } catch {}
  }

  const ago = (t) => {
    if (!t) return "—";
    const s = Math.max(0, Date.now() / 1000 - t);
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.floor(s / 60)} min ago`;
    if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
    if (s < 86400 * 30) return `${Math.floor(s / 86400)} d ago`;
    return when(t);
  };
  const when = (t) => (t ? new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");
  const short = (fp) => String(fp || "").slice(0, 8);

  async function call(path, opts = {}) {
    const res = await fetch(path, { credentials: "same-origin", headers: opts.body ? { "content-type": "application/json" } : {}, ...opts });
    if (!res.ok) {
      const e = new Error(`The server answered ${res.status}`);
      e.status = res.status;
      throw e;
    }
    return res.json();
  }

  // ---- loading -------------------------------------------------------------------------------
  async function load(api, quiet = false) {
    A = api;
    document.title = "Errors · AFH";
    if (!quiet && !data) A.root.replaceChildren(A.h("p.adm-loading", "Loading…"));
    const qs = new URLSearchParams({ days: f.days, status: f.status, kind: f.kind, version: f.version, q: f.q, sort: f.sort });
    try {
      data = await call(`${BASE}?${qs}`);
    } catch (e) {
      if (quiet) return;
      if (e.status === 404 || e.status === 401) {
        const me = await fetch("/relay/api/me", { credentials: "same-origin" }).catch(() => null);
        if (!me || me.status === 401) return A.message("Sign in with the site owner's account to see the error reports.", "/account?next=/admin%23errors", "Sign in");
        return A.message("This page is only for the site owner.");
      }
      return A.message(e.status ? `${e.message}. Try again in a minute.` : "Couldn't reach the server. Check your connection and reload.");
    }
    render();
    schedule();
  }

  // Fresh numbers every minute while the page is in front; never while the owner is typing a note.
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (location.hash !== "#errors") return;
      if (document.hidden || document.activeElement?.closest?.(".err-note, .err-tools")) return schedule();
      load(A, true);
    }, 60_000);
  }
  function stop() {
    clearTimeout(timer);
    closeDrawer();
    data = null;
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && data && location.hash === "#errors") load(A, true); });

  // ---- the page ------------------------------------------------------------------------------
  function render() {
    const { h } = A, s = data.summary;
    const updated = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    const range = h("div.adm-range", [1, 7, 14, 30, 90].map((n) => h(`button${n === f.days ? ".on" : ""}`, { type: "button", onclick: () => { f.days = n; keep(); load(A); } },
      n === 1 ? "24 h" : `${n} days`)));
    const days = data.chart.map((d) => d.day);
    const kinds = Object.keys(KINDS);
    const anyEvents = data.chart.some((d) => kinds.some((k) => d[k]));

    A.root.replaceChildren(
      A.tabs(),
      h("div.adm-head",
        h("div", h("h1", "Errors"), h("p", `${f.days === 1 ? "Last 24 hours" : `Last ${f.days} days`} · updated ${updated} · refreshes every minute`)),
        h("div.err-head-tools", range, h("button.err-icon", { type: "button", title: "Refresh now", "aria-label": "Refresh now", onclick: () => load(A) }, icon("refresh")))),
      h("div.adm-tiles.err-tiles",
        A.tile("Reports today", s.eventsToday, `${A.fmt(s.eventsPeriod)} in the period`),
        A.tile("Open issues", s.open, s.regressions ? h("span.err-warn", `${A.fmt(s.regressions)} came back after a fix`) : `${A.fmt(s.issues)} issues in all`),
        A.tile("New issues", s.newIssues, "First seen in the period"),
        A.tile("Installs affected", s.installs, "Apps that sent a report in the period"),
        A.tile("Model replies", data.byKind.provider || 0, "Unexpected answers from providers")),
      h("div.adm-grid",
        h("div.adm-card.adm-wide",
          h("div.err-card-head", h("div", h("h2", "Reports per day"), h("p.adm-note", "Each bar is every report that day, split by where it came from. Expected replies (rate limits, used-up quota, wrong keys, too-long prompts) are never sent.")),
            h("div.adm-legend", kinds.map((k) => h("span", A.key(KINDS[k].color), KINDS[k].plural)))),
          anyEvents ? A.bars(days, kinds.map((k) => ({ name: KINDS[k].plural, color: KINDS[k].color, values: data.chart.map((d) => d[k] || 0) })))
            : h("div.err-calm", icon("check"), h("b", "No reports in this period"), h("span", "Nothing went wrong, or nobody who turned reports on used the app."))),
        h("div.adm-card", h("h2", "Where they came from"), A.table(kinds.filter((k) => data.byKind[k]).map((k) => ({ key: k, n: data.byKind[k] })),
          (k) => h("span", A.key(KINDS[k].color), " ", KINDS[k].plural))),
        h("div.adm-card", h("h2", "Providers with odd replies"), h("p.adm-note", "Reports about model replies, by provider."),
          A.table(data.providers.map((p) => ({ key: p, n: p.n })), (p) => h("span", h("b.err-prov", p.name), h("span.err-dim", ` · ${p.issues} issue${p.issues === 1 ? "" : "s"}`)))),
        h("div.adm-card", h("h2", "By app version"), A.table(data.versions.map((v) => ({ key: v.name || "unknown", n: v.n })), (v) => h("span.mono", v))),
        h("div.adm-card", h("h2", "By system"), A.table(data.systems.map((v) => ({ key: v.name || "unknown", n: v.n }))))),
      issuesCard(),
      h("p.adm-foot", "Reports come only from apps whose user turned on “Send error reports”. Before anything leaves the computer, the app removes file paths, user names, e-mail addresses, keys and tokens; prompts, replies and code are never sent. ",
        "The newest 40 reports of each issue are kept, and anything older than 180 days is deleted."),
    );
    if (open) drawerBody();
  }

  function issuesCard() {
    const { h } = A;
    const search = h("input.err-search", { type: "search", placeholder: "Search titles, notes, providers or a fingerprint", value: f.q, "aria-label": "Search issues" });
    let wait = 0;
    search.addEventListener("input", () => { clearTimeout(wait); wait = setTimeout(() => { f.q = search.value.trim(); load(A, true); }, 280); });
    const select = (label, value, options, on) => h("label.err-select", h("span", label),
      h("select", { onchange: (e) => on(e.target.value) }, options.map(([v, t]) => h("option", { value: v, ...(v === value ? { selected: "" } : {}) }, t))));
    const statuses = [["open", "Open"], ["resolved", "Resolved"], ["ignored", "Ignored"], ["", "All"]];

    const tools = h("div.err-tools",
      h("div.adm-range.err-status", statuses.map(([v, t]) => h(`button${f.status === v ? ".on" : ""}`, { type: "button", onclick: () => { f.status = v; keep(); load(A, true); } }, t))),
      search,
      select("Kind", f.kind, [["", "All kinds"], ...Object.entries(KINDS).map(([k, v]) => [k, v.plural])], (v) => { f.kind = v; keep(); load(A, true); }),
      select("Version", f.version, [["", "All versions"], ...data.allVersions.map((v) => [v, v])], (v) => { f.version = v; keep(); load(A, true); }),
      select("Sort", f.sort, SORTS, (v) => { f.sort = v; keep(); load(A, true); }));

    const rows = data.issues;
    const list = rows.length
      ? h("div.err-list", { role: "list" }, rows.map((i) => row(i)))
      : h("div.err-calm", icon("check"), h("b", f.q || f.kind || f.version ? "No issues match these filters" : f.status === "open" ? "No open issues" : "No issues here"),
        h("span", f.status === "open" ? "Everything reported so far is resolved or ignored." : "Try another filter."));
    return h("section.adm-card.err-issues",
      h("div.err-card-head", h("div", h("h2", "Issues"), h("p.adm-note", `${rows.length}${rows.length === 300 ? "+" : ""} shown · same problem, same issue, however many times it happens. Press / to search, J and K to move, Esc to close.`))),
      tools, list);
  }

  function row(i) {
    const { h } = A, k = KINDS[i.kind] || KINDS.exception;
    const meta = [
      h("span.mono", short(i.fp)),
      i.kind === "provider" && i.provider ? h("span", i.provider) : null,
      i.statusCode ? h("span.err-code", `HTTP ${i.statusCode}`) : null,
      h("span", i.firstVersion === i.lastVersion ? `v${i.lastVersion || "?"}` : `v${i.firstVersion || "?"} → v${i.lastVersion || "?"}`),
      h("span", `first ${ago(i.firstSeen)}`),
      i.note ? h("span.err-has-note", { title: i.note }, icon("note"), "note") : null,
    ].filter(Boolean);
    return h(`button.err-row${open?.fp === i.fp ? ".on" : ""}`, { type: "button", role: "listitem", "data-fp": i.fp, onclick: () => show(i.fp) },
      h("span.err-kind", { style: `--c:${k.color}`, title: k.name }),
      h("span.err-main",
        h("span.err-title", i.regressed ? h("em.err-badge.err-back", "Came back") : null, i.status !== "open" ? h(`em.err-badge.err-${i.status}`, STATUS[i.status]) : null, i.title),
        h("span.err-meta", meta.flatMap((m, n) => (n ? [h("i.err-dot"), m] : [m])))),
      spark(i.spark, k.color),
      h("span.err-num", h("b", A.fmt(i.period)), h("small", "reports")),
      h("span.err-num", h("b", A.fmt(i.installs)), h("small", i.installs === 1 ? "install" : "installs")),
      h("span.err-when", ago(i.lastSeen)));
  }

  /** 14 days of one issue, as a small bar strip. */
  function spark(values, color) {
    const W = 84, H = 26, n = values.length, max = Math.max(1, ...values), bw = W / n - 1.5;
    const s = A.svg("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: "err-spark", "aria-hidden": "true" });
    values.forEach((v, i) => {
      const hgt = v ? Math.max(2, (v / max) * (H - 2)) : 1;
      s.append(A.svg("rect", { x: i * (W / n), y: H - hgt, width: bw, height: hgt, rx: 1, style: v ? `fill:${color}` : "", class: v ? "" : "zero" }));
    });
    return s;
  }

  // ---- one issue, in full --------------------------------------------------------------------
  async function show(fp, keepPick = false) {
    if (!keepPick) pick = 0;
    try {
      open = await call(`${BASE}/${fp}`);
    } catch (e) {
      return toast(e.status === 404 ? "That issue is gone." : "Couldn't load the issue.");
    }
    document.querySelectorAll(".err-row.on").forEach((r) => r.classList.remove("on"));
    document.querySelector(`.err-row[data-fp="${fp}"]`)?.classList.add("on");
    drawerBody();
  }

  function drawer() {
    let d = document.getElementById("err-drawer");
    if (d) return d;
    const { h } = A;
    d = h("div.err-drawer", { id: "err-drawer" },
      h("div.err-scrim", { onclick: closeDrawer }),
      h("aside.err-panel", { role: "dialog", "aria-modal": "true", "aria-label": "Issue details" }));
    document.body.append(d);
    requestAnimationFrame(() => d.classList.add("in"));
    document.documentElement.classList.add("err-locked");
    return d;
  }
  function closeDrawer() {
    const d = document.getElementById("err-drawer");
    open = null;
    document.querySelectorAll(".err-row.on").forEach((r) => r.classList.remove("on"));
    document.documentElement.classList.remove("err-locked");
    if (!d) return;
    d.classList.remove("in");
    setTimeout(() => d.remove(), 220);
  }

  function drawerBody() {
    const { h } = A, i = open, k = KINDS[i.kind] || KINDS.exception;
    const panel = drawer().querySelector(".err-panel");
    const scroll = panel.querySelector(".err-panel-body")?.scrollTop || 0;
    const reports = i.reports || [];
    pick = Math.min(pick, Math.max(0, reports.length - 1));
    const r = reports[pick];

    const act = (label, ico, onclick, cls = "") => h(`button.err-btn${cls}`, { type: "button", onclick }, icon(ico), label);
    const actions = [
      i.status !== "resolved" ? act("Resolve", "check", () => setStatus("resolved"), ".primary") : act("Reopen", "undo", () => setStatus("open")),
      i.status === "ignored" ? act("Stop ignoring", "undo", () => setStatus("open")) : i.status === "open" ? act("Ignore", "mute", () => setStatus("ignored")) : null,
      act("Copy for AI", "copy", () => copy(markdown(i, r), "Copied — paste it to your agent")),
      deleteButton(),
    ];

    const body = h("div.err-panel-body",
      h("div.err-facts",
        fact("Reports", A.fmt(i.events), "since first seen"),
        fact("Installs", A.fmt(i.installs), "different apps"),
        fact("First seen", ago(i.firstSeen), `v${i.firstVersion || "?"} · ${when(i.firstSeen)}`),
        fact("Last seen", ago(i.lastSeen), `v${i.lastVersion || "?"} · ${when(i.lastSeen)}`),
        i.resolvedAt ? fact("Resolved", ago(i.resolvedAt), i.resolvedVersion ? `while v${i.resolvedVersion} was newest` : "") : null),
      i.regressed ? h("div.err-callout", icon("alert"), h("span", h("b", "It came back. "), `This was marked resolved while v${i.resolvedVersion || "?"} was the newest version, and v${i.lastVersion} reported it again.`)) : null,
      h("section.err-sec", h("h3", "Last 30 days"), A.bars(i.daily.map((d) => d.day), [{ name: "Reports", color: k.color, values: i.daily.map((d) => d.n) }])),
      noteBox(i),
      h("div.err-split",
        h("section.err-sec", h("h3", "Versions"), A.table(i.versions.map((v) => ({ key: v.name || "unknown", n: v.n })), (v) => h("span.mono", v))),
        h("section.err-sec", h("h3", "Systems"), A.table(i.systems.map((v) => ({ key: v.name || "unknown", n: v.n }))))),
      r ? report(r, reports.length) : h("p.adm-empty", "The reports of this issue were cleared; only its counts are left."));

    panel.replaceChildren(
      h("header.err-panel-head",
        h("div.err-panel-top",
          h("span.err-pill", { style: `--c:${k.color}` }, k.name),
          h(`span.err-pill.err-st-${i.status}`, STATUS[i.status]),
          i.statusCode ? h("span.err-pill.err-code", `HTTP ${i.statusCode}`) : null,
          h("button.err-fp", { type: "button", title: "Copy the fingerprint", onclick: () => copy(i.fp, "Fingerprint copied") }, short(i.fp)),
          h("span.err-grow"),
          h("button.err-icon", { type: "button", title: "Previous issue (K)", "aria-label": "Previous issue", onclick: () => step(-1) }, icon("up")),
          h("button.err-icon", { type: "button", title: "Next issue (J)", "aria-label": "Next issue", onclick: () => step(1) }, icon("down")),
          h("button.err-icon", { type: "button", title: "Close (Esc)", "aria-label": "Close", onclick: closeDrawer }, icon("close"))),
        h("h2.err-panel-title", i.title),
        h("div.err-actions", actions.filter(Boolean))),
      body);
    body.scrollTop = scroll;
  }

  const fact = (label, value, sub) => A.h("div.err-fact", A.h("span", label), A.h("b", value), sub ? A.h("small", sub) : null);

  function deleteButton() {
    const { h } = A;
    const b = h("button.err-btn.danger", { type: "button" }, icon("trash"), "Delete");
    let armed = false;
    b.addEventListener("click", async () => {
      if (!armed) {
        armed = true;
        b.replaceChildren(icon("trash"), "Delete it and its reports?");
        b.classList.add("armed");
        setTimeout(() => { if (armed && b.isConnected) { armed = false; b.classList.remove("armed"); b.replaceChildren(icon("trash"), "Delete"); } }, 4000);
        return;
      }
      try {
        await call(`${BASE}/${open.fp}`, { method: "DELETE" });
      } catch {
        return toast("Couldn't delete it.");
      }
      closeDrawer();
      toast("Deleted. If it happens again it shows up as a new issue.");
      load(A, true);
    });
    return b;
  }

  function noteBox(i) {
    const { h } = A;
    const area = h("textarea", { rows: 2, placeholder: "What you found, the fix, the commit…", "aria-label": "Note" });
    area.value = i.note || "";
    const state = h("span.err-saved");
    const save = async () => {
      if (area.value === (open.note || "")) return;
      state.textContent = "Saving…";
      try {
        open = await call(`${BASE}/${open.fp}`, { method: "PATCH", body: JSON.stringify({ note: area.value }) });
        state.textContent = "Saved";
        const item = data?.issues.find((x) => x.fp === open.fp);
        if (item) item.note = open.note;
      } catch {
        state.textContent = "Not saved";
      }
    };
    area.addEventListener("blur", save);
    area.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); area.blur(); } });
    return h("section.err-sec.err-note", h("h3", "Note ", h("small", "only you see this · Ctrl+Enter saves")), area, state);
  }

  async function setStatus(status) {
    try {
      open = await call(`${BASE}/${open.fp}`, { method: "PATCH", body: JSON.stringify({ status }) });
    } catch {
      return toast("Couldn't change it.");
    }
    toast(status === "resolved" ? "Resolved. If a newer version reports it, it opens again." : status === "ignored" ? "Ignored. It stays out of the open list." : "Open again.");
    drawerBody();
    load(A, true);
  }

  function step(dir) {
    const list = data?.issues || [];
    const at = list.findIndex((x) => x.fp === open?.fp);
    const next = list[at < 0 ? 0 : at + dir];
    if (next) {
      show(next.fp);
      const el = document.querySelector(`.err-row[data-fp="${next.fp}"]`);
      el?.focus({ preventScroll: true });
      el?.scrollIntoView({ block: "nearest" });
    }
  }

  // ---- one report ----------------------------------------------------------------------------
  function report(r, total) {
    const { h } = A, app = r.app || {};
    const nav = h("div.err-pager",
      h("button.err-icon", { type: "button", title: "Older report", "aria-label": "Older report", onclick: () => { pick++; drawerBody(); } }, icon("left")),
      h("span", h("b", pick === 0 ? "Newest report" : `Report ${pick + 1} of ${total}`), h("small", ` · received ${when(r.received)}${r.count > 1 ? ` · happened ${r.count}× within the hour` : ""}`)),
      h("button.err-icon", { type: "button", title: "Newer report", "aria-label": "Newer report", onclick: () => { pick--; drawerBody(); } }, icon("right")));
    const [older, newer] = nav.querySelectorAll("button");
    older.disabled = pick >= total - 1;
    newer.disabled = pick === 0;

    return h("div.err-report", nav,
      r.exception ? exceptionView(r.exception) : null,
      r.provider ? providerView(r.provider) : null,
      r.client ? clientView(r.client) : null,
      r.crash ? crashView(r.crash) : null,
      r.context && Object.values(r.context).some(Boolean) ? h("section.err-sec", h("h3", "Where it happened"), kv(r.context)) : null,
      (r.breadcrumbs || []).length ? crumbs(r) : null,
      h("section.err-sec", h("h3", "The app"), kv({
        Version: app.version, Build: app.build, System: app.os, Chip: app.arch, Python: app.python, Electron: app.electron, Shell: app.shell,
        Language: app.language, Interface: app.interface, Install: r.install ? short(r.install) : "",
      })),
      h("details.err-raw", h("summary", "The report exactly as it arrived"), code(JSON.stringify(r, null, 2))));
  }

  function exceptionView(e) {
    const { h } = A;
    return h("section.err-sec",
      h("h3", "The error"),
      h("div.err-exc", h("b", e.type), h("span", e.message || "(no message)")),
      frames(e.stack || []),
      (e.causes || []).map((c) => h("div.err-cause", h("div.err-cause-label", "Raised while handling"), h("div.err-exc", h("b", c.type), h("span", c.message || "")), frames(c.stack || []))));
  }

  /** A traceback, oldest call first like Python prints it; AFH's own frames stand out, library frames fold. */
  function frames(list) {
    const { h } = A;
    if (!list.length) return h("p.err-dim", "No stack was recorded.");
    const box = h("ol.err-stack");
    let lib = [];
    const flush = () => {
      if (!lib.length) return;
      const group = lib;
      lib = [];
      const fold = h("li.err-fold", h("button", { type: "button", onclick: () => fold.replaceWith(...group.map(frame)) }, `${group.length} library frame${group.length === 1 ? "" : "s"}`));
      box.append(fold);
    };
    list.forEach((fr, n) => {
      const ours = String(fr.file).startsWith("afh/") || n === list.length - 1;
      if (ours) { flush(); box.append(frame(fr)); } else lib.push(fr);
    });
    flush();
    return box;
  }
  function frame(fr) {
    const { h } = A, ours = String(fr.file).startsWith("afh/");
    return h(`li.err-frame${ours ? ".ours" : ""}`,
      h("div", h("span.mono", fr.file), h("span.err-dim", ` line ${fr.line}`), h("span.err-fn", ` in ${fr.function}`)),
      fr.code ? h("code", fr.code) : null);
  }

  function providerView(p) {
    const { h } = A;
    const what = p.status ? `HTTP ${p.status}` : { stream: "Broken stream", empty: "Empty reply", network: "Connection" }[p.errorKind] || p.errorKind || "Error";
    const ids = Object.entries(p.headers || {});
    return h("section.err-sec.err-provider",
      h("h3", "What the model's server answered"),
      h("div.err-resp",
        h("div.err-resp-code", h("b", what), h("small", p.status === 200 ? "but the reply was empty" : p.errorKind && p.status ? p.errorKind : "")),
        h("div.err-resp-who", kv({
          Provider: p.kind, "Catalog id": p.id, Host: p.host, Model: p.model,
          Attempt: p.attempt ? `${p.attempt}${p.final ? " — the last one, the user saw the error" : " — AFH retried after this"}` : "",
          "Mid-reply": p.streamed ? "yes, after text had started" : "no, before any text",
          Took: p.elapsedMs != null ? `${(p.elapsedMs / 1000).toFixed(1)} s` : "",
        }))),
      p.message ? h("div.err-exc", h("span", p.message)) : null,
      p.response ? h("div.err-sub", h("h4", "Reply body"), code(pretty(p.response))) : null,
      ids.length ? h("div.err-sub", h("h4", "Request ids ", h("small", "give these to the provider's support")), kv(Object.fromEntries(ids), true)) : null);
  }

  function clientView(c) {
    const { h } = A;
    return h("section.err-sec",
      h("h3", "The error in the app's page"),
      h("div.err-exc", h("b", c.type || "Error"), h("span", c.message || "")),
      kv({ File: c.source ? `${c.source}${c.line ? `:${c.line}${c.column ? `:${c.column}` : ""}` : ""}` : "", View: c.view, Browser: c.userAgent }),
      (c.stack || []).length ? h("div.err-sub", h("h4", "Stack"), code(c.stack.join("\n"))) : null);
  }

  function crashView(c) {
    const { h } = A;
    return h("section.err-sec",
      h("h3", "The crash"),
      kv({ What: c.what, Reason: c.reason, "Exit code": c.exitCode != null ? String(c.exitCode) : "" }),
      c.message ? h("div.err-sub", h("h4", "The last lines it printed"), code(c.message)) : null);
  }

  function crumbs(r) {
    const { h } = A, list = r.breadcrumbs, end = r.time || list[list.length - 1].t;
    return h("section.err-sec", h("h3", "The steps before it ", h("small", "engine events, newest last")),
      h("ol.err-crumbs", list.map((c) => {
        const extra = Object.entries(c).filter(([k]) => k !== "t" && k !== "type").map(([k, v]) => `${k}: ${v}`).join(" · ");
        const secs = (c.t - end) / 1000;
        return h(`li${c.error || /error|fail/i.test(c.type) ? ".bad" : ""}`,
          h("span.err-crumb-t", secs > -0.05 ? "0 s" : `${secs > -60 ? secs.toFixed(1) : Math.round(secs)} s`), h("b", c.type), extra ? h("span.err-dim", extra) : null);
      })));
  }

  function kv(obj, mono = false) {
    const { h } = A;
    const rows = Object.entries(obj).filter(([, v]) => v !== undefined && v !== null && v !== "");
    if (!rows.length) return h("p.err-dim", "Nothing recorded.");
    return h("dl.err-kv", rows.flatMap(([k, v]) => [h("dt", k), h(`dd${mono ? ".mono" : ""}`, String(v))]));
  }
  function code(text) {
    const pre = A.h("pre.err-code-block", A.h("code", text));
    const b = A.h("button.err-copy", { type: "button", title: "Copy" }, icon("copy"));
    b.addEventListener("click", () => copy(text, "Copied"));
    return A.h("div.err-pre", pre, b);
  }
  function pretty(text) {
    try { return JSON.stringify(JSON.parse(text), null, 2); } catch { return text; }
  }

  // ---- "Copy for AI": the issue as Markdown, ready to paste to an agent working on AFH ------
  function markdown(i, r) {
    const out = [`# AFH error report: ${i.title}`, "",
      `- Kind: ${(KINDS[i.kind] || {}).name || i.kind} · status ${i.status}${i.regressed ? " (came back after a fix)" : ""}`,
      `- Fingerprint: ${i.fp}`,
      `- ${i.events} reports from ${i.installs} installs · first seen ${when(i.firstSeen)} (v${i.firstVersion}) · last seen ${when(i.lastSeen)} (v${i.lastVersion})`,
      `- Versions: ${i.versions.map((v) => `${v.name || "?"} ×${v.n}`).join(", ")}`,
      `- Systems: ${i.systems.map((v) => `${v.name || "?"} ×${v.n}`).join(", ")}`];
    if (i.note) out.push("", "## My note", i.note);
    if (!r) return out.join("\n");
    const fence = (t, lang = "") => ["```" + lang, t, "```"];
    const tb = (e) => [`${e.type}: ${e.message}`, ...(e.stack || []).map((s) => `  File "${s.file}", line ${s.line}, in ${s.function}${s.code ? `\n    ${s.code}` : ""}`)].join("\n");
    out.push("", "## Newest report", `Received ${when(r.received)}${r.count > 1 ? `, happened ${r.count}× within the hour` : ""}.`);
    if (r.exception) {
      out.push("", "### Traceback (most recent call last)", ...fence(tb(r.exception)));
      for (const c of r.exception.causes || []) out.push("", "Raised while handling:", ...fence(tb(c)));
    }
    if (r.provider) {
      const p = r.provider;
      out.push("", "### Model reply",
        `- Provider ${p.kind}${p.id ? ` (${p.id})` : ""} · host ${p.host || "?"} · model ${p.model || "?"}`,
        `- ${p.status ? `HTTP ${p.status}` : "no status"} · error kind ${p.errorKind || "?"} · attempt ${p.attempt}${p.final ? " (last)" : " (retried)"} · ${p.streamed ? "mid-reply" : "before any text"}${p.elapsedMs != null ? ` · ${(p.elapsedMs / 1000).toFixed(1)} s` : ""}`);
      if (p.message) out.push(`- Message: ${p.message}`);
      if (p.response) out.push("", "Reply body:", ...fence(pretty(p.response)));
      if (p.headers && Object.keys(p.headers).length) out.push("", "Request ids: " + Object.entries(p.headers).map(([k, v]) => `${k}=${v}`).join(", "));
    }
    if (r.client) {
      const c = r.client;
      out.push("", "### Web page error", `${c.type}: ${c.message}`, `At ${c.source}:${c.line}:${c.column} · view ${c.view || "?"}`);
      if ((c.stack || []).length) out.push(...fence(c.stack.join("\n")));
    }
    if (r.crash) {
      const c = r.crash;
      out.push("", "### Crash", `${c.what} · ${c.reason} · exit code ${c.exitCode}`);
      if (c.message) out.push(...fence(c.message));
    }
    if (r.context && Object.keys(r.context).length) out.push("", "### Context", ...Object.entries(r.context).map(([k, v]) => `- ${k}: ${v}`));
    if ((r.breadcrumbs || []).length) out.push("", "### Engine events before it (oldest first)", ...r.breadcrumbs.map((c) => `- ${Object.entries(c).filter(([k]) => k !== "t").map(([, v]) => v).join(" · ")}`));
    const app = r.app || {};
    out.push("", "### App", `AFH ${app.version} (${app.build}) · ${app.os} · ${app.arch} · Python ${app.python}${app.electron ? ` · Electron ${app.electron}` : ""} · interface ${app.interface || "?"} · language ${app.language || "?"}`,
      "", "Find the cause in the AFH source and fix it. Say what caused it and which versions it affects.");
    return out.join("\n");
  }

  // ---- small things ----------------------------------------------------------------------------
  async function copy(text, done) {
    try {
      await navigator.clipboard.writeText(text);
      toast(done);
    } catch {
      const t = A.h("textarea", { style: "position:fixed;opacity:0" });
      t.value = text;
      document.body.append(t);
      t.select();
      try { document.execCommand("copy"); toast(done); } catch { toast("Couldn't copy."); }
      t.remove();
    }
  }
  function toast(text) {
    document.querySelector(".err-toast")?.remove();
    const t = A.h("div.err-toast", { role: "status" }, text);
    document.body.append(t);
    setTimeout(() => t.classList.add("out"), 2600);
    setTimeout(() => t.remove(), 3000);
  }

  const PATHS = {
    refresh: "M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7",
    check: "M5 12.5l4.5 4.5L19 7.5",
    undo: "M9 14L4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11",
    mute: "M4 4l16 16M9.5 5.6A7.5 7.5 0 0 1 19.5 12M12 19.5A7.5 7.5 0 0 1 4.5 12",
    copy: "M9 9h10v10H9zM5 15V5h10",
    trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13",
    close: "M6 6l12 12M18 6L6 18",
    up: "M6 15l6-6 6 6",
    down: "M6 9l6 6 6-6",
    left: "M15 6l-6 6 6 6",
    right: "M9 6l6 6-6 6",
    alert: "M12 4l9 16H3zM12 10v4M12 17h.01",
    note: "M5 4h10l4 4v12H5zM14 4v5h5",
  };
  function icon(name) {
    const s = A.svg("svg", { viewBox: "0 0 24 24", width: 16, height: 16, fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", class: "err-ico" });
    s.append(A.svg("path", { d: PATHS[name] }));
    return s;
  }

  document.addEventListener("keydown", (e) => {
    if (location.hash !== "#errors" || !A) return;
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "");
    if (e.key === "Escape" && open) { e.preventDefault(); if (typing) document.activeElement.blur(); else closeDrawer(); return; }
    if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "/") { e.preventDefault(); document.querySelector(".err-search")?.focus(); }
    else if (e.key === "j" || e.key === "k") {
      e.preventDefault();
      if (open) return step(e.key === "j" ? 1 : -1);
      const first = data?.issues[0];
      if (first) show(first.fp);
    }
  });

  window.AFHErrors = { load: (api) => load(api), stop };
})();
