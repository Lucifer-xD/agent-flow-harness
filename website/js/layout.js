// Every page's header, phone menu and footer, written once here. Pages hold <header data-nav>
// and <footer data-footer> placeholders and set <body data-page="…"> to mark their nav link.
// It also runs the entrances ([data-reveal]), section menus (.subnav) and card glows, and
// fills in the current release from downloads/latest.yml (the file the app's updater
// reads), so the version, size, date and checksum shown anywhere are always the real ones.
(() => {
  const page = document.body.dataset.page || "";
  const LINKS = [["features", "Product"], ["cli", "Terminal"], ["models", "Models"], ["docs", "Docs"], ["api", "API"], ["changelog", "Changelog"]];
  const link = ([id, label]) => `<a href="/${id}"${page === id ? ' class="active" aria-current="page"' : ""}>${label}</a>`;
  // the app's own logo, at work (the animation is in styles.css, the same as AFH's)
  let uid = 0;
  const STRANDS = [
    [28, "#ffb11f", "#ff7a3d", "M46 28 C104 28 108 74 134 74 C160 74 164 28 194 28"],
    [70, "#ff7747", "#ff4a68", "M46 70 C92 70 98 58 120 60 C150 63 152 82 194 70"],
    [112, "#ff3d8a", "#e0169a", "M46 112 C108 112 116 66 146 66 C172 66 170 112 194 112"],
  ];
  const markSvg = (w = 34) => {
    const id = `afhm${++uid}`;
    const defs = STRANDS.map(([, a, b], i) => `<linearGradient id="${id}g${i}" x1="0" x2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient>`).join("");
    const body = [2, 1, 0].map((i) => { const [y, a, b, d] = STRANDS[i]; return `<path class="strand s${i}" d="${d}" pathLength="100" stroke="url(#${id}g${i})"/><circle class="dot d${i} l" cx="46" cy="${y}" r="15" fill="${a}"/><circle class="dot d${i} r" cx="194" cy="${y}" r="15" fill="${b}"/>`; }).join("");
    return `<svg class="afh-mark working" width="${w}" height="${Math.round((w * 140) / 240)}" viewBox="0 0 240 140" fill="none" aria-hidden="true"><defs>${defs}</defs>${body}</svg>`;
  };
  window.afhMarkSvg = markSvg;
  const MARK = markSvg(34);

  if (!document.querySelector(".wash")) {
    const wash = document.createElement("div");
    wash.className = "wash";
    wash.setAttribute("aria-hidden", "true");
    document.body.prepend(wash);
  }

  const nav = document.querySelector("[data-nav]");
  if (nav) {
    nav.className = "nav";
    nav.innerHTML = `
      <a class="brand" href="/">${MARK}<span>Agent Flow Harness</span></a>
      <nav class="nav-links" aria-label="Main">${LINKS.map(link).join("")}</nav>
      <span class="nav-auth" data-auth>
        <a class="nav-signin" href="/account">Sign in</a>
      </span>
      <button class="theme-btn" type="button" aria-label="Switch between light and dark">
        <svg class="moon" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M20.6 14.4A8.6 8.6 0 0 1 9.6 3.4a.6.6 0 0 0-.8-.7 9.8 9.8 0 1 0 12.5 12.5.6.6 0 0 0-.7-.8Z"/></svg>
        <svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4.2" fill="currentColor" stroke="none"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>
      </button>
      <a class="btn btn-small nav-cta${page === "download" ? " active" : ""}" href="/download">Download</a>
      <button class="burger" type="button" aria-label="Menu" aria-expanded="false" aria-controls="menu"><i></i><i></i></button>`;
    const menu = document.createElement("div");
    menu.className = "menu";
    menu.id = "menu";
    menu.innerHTML = `<nav aria-label="Menu">${[["", "Home"], ...LINKS, ["download", "Download"]].map(([id, label], i) =>
      `<a href="/${id}" style="--i:${i}"${page === (id || "home") ? ' class="active"' : ""}>${label}</a>`).join("")}</nav>
      <div class="menu-auth" data-auth-menu><a class="btn btn-ghost" href="/account">Sign in</a><a class="btn btn-primary" href="/account?signup">Create account</a></div>
      <p class="menu-foot">AFH <span data-version>1.39.2</span> · the desktop app for Windows</p>`;
    nav.after(menu);
    nav.querySelector(".theme-btn").addEventListener("click", () => window.afhTheme.set(window.afhTheme.get() === "dark" ? "light" : "dark"));
    const burger = nav.querySelector(".burger");
    const toggle = (open) => {
      document.documentElement.classList.toggle("menu-open", open);
      burger.setAttribute("aria-expanded", String(open));
    };
    burger.addEventListener("click", () => toggle(!document.documentElement.classList.contains("menu-open")));
    menu.addEventListener("click", (e) => { if (e.target.closest("a")) toggle(false); });
    addEventListener("keydown", (e) => { if (e.key === "Escape") toggle(false); });
    // signed in to the AFH account (an HttpOnly cookie this page can't read): ask the relay
    if (!document.body.hasAttribute("data-no-auth")) {
      fetch("/relay/api/me", { credentials: "same-origin" })
        .then((r) => (r.ok ? r.json() : null))
        .then((me) => {
          if (!me?.user) return;
          window.afhMe = me;
          const email = me.user.email || "";
          const initial = (email[0] || "A").toUpperCase();
          const online = (me.computers || []).filter((c) => c.online).length;
          nav.querySelector("[data-auth]").innerHTML = `
            <a class="nav-me${page === "chat" ? " active" : ""}" href="/chat" title="${email.replace(/"/g, "&quot;")}">
              <span class="nav-avatar">${initial}</span><span class="nav-me-label">Open chat</span>${online ? `<span class="nav-online" title="${online} online"></span>` : ""}
            </a>`;
          menu.querySelector("[data-auth-menu]").innerHTML = `<a class="btn btn-primary" href="/chat">Open chat</a>`;
          document.documentElement.classList.add("signed-in");
          document.dispatchEvent(new CustomEvent("afh:me", { detail: me }));
        })
        .catch(() => {});
    }
    const onScroll = () => nav.classList.toggle("scrolled", scrollY > 40);
    addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  const footer = document.querySelector("[data-footer]");
  if (footer) {
    footer.className = "footer";
    footer.innerHTML = `
      <div class="footer-top">
        <div class="footer-brand">
          <a class="brand" href="/">${markSvg(40)}<span>Agent Flow Harness</span></a>
          <p>A coding agent that plans, delegates and writes code on your own computer, with the models you choose. A desktop app for Windows, also on Mac.</p>
          <a class="footer-release" href="/changelog"><span class="dot"></span>Version <span data-version>1.39.2</span> · <span data-date>Nov 25, 2026</span></a>
          <div class="footer-maker"><span>Made by <a href="https://www.facebook.com/Mostafaadel.xD/" target="_blank" rel="noopener me">Mostafa Adel</a></span><span class="footer-social"><a href="https://www.facebook.com/Mostafaadel.xD/" target="_blank" rel="noopener me" aria-label="Facebook" title="Facebook"><svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M13.5 21.5v-8h2.7l.4-3.2h-3.1V8.3c0-.9.3-1.5 1.6-1.5h1.7V4c-.3 0-1.3-.1-2.5-.1-2.4 0-4.1 1.5-4.1 4.2v2.3H7.5v3.2h2.7v8h3.3Z"/></svg></a><a href="https://t.me/LuciferxxD" target="_blank" rel="noopener me" aria-label="Telegram" title="Telegram"><svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21.9 4.3 18.6 19.8c-.2 1.1-.9 1.4-1.8.9l-5-3.7-2.4 2.3c-.3.3-.5.5-1 .5l.4-5.1 9.2-8.3c.4-.4-.1-.6-.6-.2L6 13.4l-4.9-1.5c-1.1-.3-1.1-1.1.2-1.6L20.5 2.9c.9-.3 1.7.2 1.4 1.4Z"/></svg></a><a href="https://github.com/Lucifer-xD" target="_blank" rel="noopener me" aria-label="GitHub" title="GitHub"><svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8Z"/></svg></a></span></div>
        </div>
        <nav class="footer-cols" aria-label="Footer">
          <div><h4>Product</h4><a href="/features">Features</a><a href="/features#modes">Modes</a><a href="/cli">Terminal</a><a href="/models">Models</a><a href="/download">Download</a><a href="/changelog">Changelog</a></div>
          <div><h4>Use it</h4><a href="/docs">Getting started</a><a href="/docs#providers">Add a provider</a><a href="/chat">Web chat</a><a href="/computers">Your computers</a><a href="/account?signup">Create account</a></div>
          <div><h4>Developers</h4><a href="/api">API reference</a><a href="/sdk/afh_sdk.py" download>Python SDK</a><a href="/sdk/afh.mjs" download>JavaScript SDK</a><a href="/api#events">Live events</a><a href="/docs#faq">FAQ</a></div>
        </nav>
      </div>
      <div class="footer-word" aria-hidden="true">Agent Flow Harness</div>
      <div class="footer-bottom">
        <p>© 2026 Mostafa Adel · Agent Flow Harness</p>
        <p>Runs on your computer · no account needed · no tracking scripts</p>
      </div>`;
  }

  // the download button speaks to the system you're on: <a data-os-cta>, words in data-os-label
  const RELEASES = "https://github.com/Lucifer-xD/agent-flow-harness/releases/latest/download";
  const ICONS = {
    windows: "M3 5.5 10.5 4.4v7.1H3zm0 13 7.5 1.1v-7H3zm8.4 1.2L21 21v-8.5h-9.6zm0-15.4v7.2H21V3z",
    mac: "M16.4 12.6c0-2.2 1.8-3.3 1.9-3.3-1-1.5-2.6-1.7-3.2-1.7-1.3-.1-2.6.8-3.3.8-.7 0-1.7-.8-2.8-.8-1.4 0-2.8.8-3.5 2.1-1.5 2.6-.4 6.5 1.1 8.6.7 1 1.6 2.2 2.7 2.1 1.1 0 1.5-.7 2.8-.7s1.7.7 2.8.7c1.2 0 1.9-1 2.6-2.1.8-1.2 1.2-2.4 1.2-2.4s-2.3-.9-2.3-3.3ZM14.300 6.100c.6-.7 1-1.700.9-2.700-.9 0-1.900.6-2.600 1.300-.5.700-1 1.700-.9 2.600 1 .1 2-.5 2.600-1.200Z",
    terminal: "M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1Zm2.300 3.300L5 9.600 7.400 12 5 14.400l1.300 1.300L10 12 6.300 8.300ZM11 15v1.800h6V15h-6Z",
    phone: "M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2Zm0 3v13h8V5H8Zm4 14.200a.9.9 0 1 0 0 1.800.9.9 0 0 0 0-1.800Z",
  };
  const ua = navigator.userAgent;
  const system = /Android|iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1) ? "phone" : /Mac OS X|Macintosh/.test(ua) ? "mac" : /Windows/.test(ua) ? "windows" : /Linux|X11|CrOS/.test(ua) ? "linux" : "other";
  const dress = (a, icon, label, href) => {
    a.innerHTML = `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="${ICONS[icon]}"/></svg>${label}`;
    a.href = href;
  };
  const buttons = document.querySelectorAll("[data-os-cta]");
  buttons.forEach((a) => {
    if (system === "windows") dress(a, "windows", "Download for Windows", "/download");
    else if (system === "mac") dress(a, "mac", "Download for Mac", "/download#desktop");
    else if (system === "linux") dress(a, "terminal", "Install in your terminal", "/cli");
    else if (system === "phone") dress(a, "phone", "Get the app", "/download#phone");
  });
  document.documentElement.dataset.os = system;
  if (system === "mac" && navigator.userAgentData?.getHighEntropyValues) {
    navigator.userAgentData.getHighEntropyValues(["architecture"]).then(({ architecture }) => {
      const chip = architecture === "arm" ? "arm64" : architecture === "x86" ? "x64" : "";
      if (chip) buttons.forEach((a) => { a.href = `${RELEASES}/AFH-mac-${chip}.dmg`; });
    }).catch(() => {});
  }

  // the one-line install, with a tab per system: <div data-install></div>
  const INSTALL = [
    ["windows", "Windows", "irm https://agentflowharness.com/install.ps1 | iex", "PowerShell"],
    ["cmd", "CMD", "curl -fsSL https://agentflowharness.com/install.cmd -o install.cmd && .\\install.cmd && del install.cmd", "Command Prompt"],
    ["mac", "macOS", "curl -fsSL https://agentflowharness.com/install.sh | bash", "Terminal"],
    ["linux", "Linux", "curl -fsSL https://agentflowharness.com/install.sh | bash", "Terminal"],
  ];
  document.querySelectorAll("[data-install]").forEach((box) => {
    box.className = "install";
    box.innerHTML = `<div class="install-tabs" role="tablist" aria-label="Your system">${INSTALL.map(([id, label]) => `<button type="button" role="tab" data-tab="${id}">${label}</button>`).join("")}</div>
      <div class="install-line"><span class="install-prompt" aria-hidden="true">&gt;</span><code></code><button class="install-copy" type="button">Copy</button></div>`;
    const code = box.querySelector("code");
    const show = (id) => {
      const row = INSTALL.find((x) => x[0] === id) || INSTALL[0];
      code.textContent = row[2];
      box.querySelectorAll("[data-tab]").forEach((b) => { const on = b.dataset.tab === row[0]; b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on)); });
    };
    show(system);
    box.addEventListener("click", (e) => {
      const tab = e.target.closest("[data-tab]");
      if (tab) show(tab.dataset.tab);
      const copy = e.target.closest(".install-copy");
      if (copy) navigator.clipboard.writeText(code.textContent).then(() => { copy.textContent = "Copied"; setTimeout(() => { copy.textContent = "Copy"; }, 1400); }, () => { copy.textContent = "Select it"; });
    });
  });

  // pictures of the app match the theme: <img src="light" data-dark="dark">
  const themed = () => document.querySelectorAll("img[data-dark]").forEach((img) => {
    img.dataset.light ||= img.getAttribute("src");
    const src = window.afhTheme.get() === "dark" ? img.dataset.dark : img.dataset.light;
    if (img.getAttribute("src") !== src) img.src = src;
  });
  themed();
  document.addEventListener("afh:theme", themed);

  // ?shot-y=N: open scrolled to N with everything shown (for screenshots of the page)
  const shotY = new URLSearchParams(location.search).get("shot-y");
  if (shotY !== null) {
    document.documentElement.style.scrollBehavior = "auto";
    document.documentElement.classList.add("shot");
    const go = () => scrollTo(0, Number(shotY) || 0);
    go(); addEventListener("load", () => { go(); setTimeout(go, 300); });
  }

  // entrances
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
  }, { rootMargin: "0px 0px -8% 0px" });
  document.querySelectorAll("[data-reveal]").forEach((el) => io.observe(el));
  // belt and braces: whatever is on screen shows even if the observer is slow to report
  setTimeout(() => document.querySelectorAll("[data-reveal]:not(.in)").forEach((el) => {
    const r = el.getBoundingClientRect();
    if (r.top < innerHeight && r.bottom > 0) el.classList.add("in");
  }), 1200);

  // a section menu (.subnav) marks the section you're reading
  const sub = document.querySelector(".subnav");
  if (sub) {
    const items = new Map([...sub.querySelectorAll("a")].map((a) => [a.getAttribute("href").slice(1), a]));
    const spy = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) items.forEach((a, id) => {
        a.classList.toggle("on", id === e.target.id);
        if (id === e.target.id) sub.scrollTo({ left: a.offsetLeft - sub.clientWidth / 2 + a.clientWidth / 2, behavior: "smooth" });
      });
    }, { rootMargin: "-40% 0px -55% 0px" });
    items.forEach((_, id) => { const s = document.getElementById(id); if (s) spy.observe(s); });
  }

  // cards light up under the pointer
  document.addEventListener("pointermove", (e) => {
    const card = e.target.closest?.(".fcard, .tile, .glow-edge");
    if (!card) return;
    const r = card.getBoundingClientRect();
    card.style.setProperty("--mx", `${e.clientX - r.left}px`);
    card.style.setProperty("--my", `${e.clientY - r.top}px`);
  }, { passive: true });

  // ---- the current release, from the updater's own feed ----
  const fmtSize = (b) => `${Math.round(b / 1048576)} MB`;
  const fmtDate = (d) => new Date(d).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  fetch("/downloads/latest.yml", { cache: "no-cache" })
    .then((r) => (r.ok ? r.text() : Promise.reject(r.status)))
    .then((yml) => {
      const get = (k) => (yml.match(new RegExp(`^${k}:\\s*'?([^'\\n]+)'?`, "m")) || [])[1];
      const size = Number((yml.match(/^\s+size:\s*(\d+)/m) || [])[1]);
      const rel = { version: get("version"), file: get("path"), sha: get("sha512"), date: get("releaseDate") };
      if (!rel.version || !rel.file) return;
      const set = (sel, text) => document.querySelectorAll(sel).forEach((el) => { el.textContent = text; });
      set("[data-version]", rel.version);
      set("[data-file]", rel.file);
      if (size) set("[data-size]", fmtSize(size));
      if (rel.date) set("[data-date]", fmtDate(rel.date));
      if (rel.sha) set("[data-sha]", rel.sha);
      document.querySelectorAll("[data-download]").forEach((a) => { a.href = `/downloads/${rel.file}`; });
      window.afhRelease = { ...rel, size }; // for scripts that load later
      document.dispatchEvent(new CustomEvent("afh:release", { detail: window.afhRelease }));
    })
    .catch(() => {});
})();

// WebMCP (document.modelContext, a W3C community draft): tools an AI agent working in this browser
// tab can call instead of scraping the page. All of them only read public files of this site.
(() => {
  const mc = document.modelContext || navigator.modelContext;
  if (!mc || typeof mc.registerTool !== "function") return;
  const site = location.origin;
  const PAGES = ["index", "features", "download", "cli", "models", "docs", "api", "changelog"];
  const get = async (path) => {
    const r = await fetch(path, { cache: "no-cache" });
    if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
    return r;
  };
  const field = (yml, key) => ((yml.match(new RegExp(`^${key}: '?([^'\n]+)'?$`, "m")) || [])[1] || "").trim();
  const tools = [
    {
      name: "afh_latest_release",
      title: "Latest AFH release",
      description: "The newest version of Agent Flow Harness, when it came out, and how to get it: the Windows installer (with its SHA-512), the Mac DMGs, and the one-line terminal installs with their SHA-256 checksums.",
      inputSchema: { type: "object", properties: {} },
      annotations: { readOnlyHint: true },
      async execute() {
        const yml = await (await get("/downloads/latest.yml")).text();
        const cli = await (await get("/cli.json")).json().catch(() => ({}));
        const gh = "https://github.com/Lucifer-xD/agent-flow-harness/releases/latest/download/";
        return {
          version: field(yml, "version"),
          released: field(yml, "releaseDate"),
          windows: { installer: `${site}/downloads/${field(yml, "path")}`, sha512Base64: field(yml, "sha512"), note: "Not code-signed yet: SmartScreen may ask, choose More info → Run anyway." },
          mac: { appleSilicon: gh + "AFH-mac-arm64.dmg", intel: gh + "AFH-mac-x64.dmg" },
          terminal: {
            windows: `irm ${site}/install.ps1 | iex`,
            macAndLinux: `curl -fsSL ${site}/install.sh | bash`,
            version: cli.version, sha256: cli.sha256,
          },
          source: "https://github.com/Lucifer-xD/agent-flow-harness",
        };
      },
    },
    {
      name: "afh_search_providers",
      title: "Search AFH's model providers",
      description: "Search the 230+ model providers Agent Flow Harness supports by name. Each result says how many models it has, whether you sign in instead of pasting a key, and whether it runs on your own PC. Use \"local\" to list providers that run on your PC, or \"sign in\" for the ones you sign in to.",
      inputSchema: { type: "object", properties: { query: { type: "string", description: "Part of a provider's name, like \"deepseek\" or \"openrouter\"; or \"local\" or \"sign in\"." } }, required: ["query"] },
      annotations: { readOnlyHint: true },
      async execute({ query = "" } = {}) {
        const { providers } = await (await get("/data/providers.json")).json();
        const q = String(query).trim().toLowerCase();
        const hits = providers.filter((p) => (q === "local" ? p.local : q === "sign in" ? p.login : `${p.id} ${p.name}`.toLowerCase().includes(q)));
        return {
          total: providers.length,
          matches: hits.length,
          providers: hits.slice(0, 30).map((p) => ({ name: p.name, id: p.id, models: p.models, signIn: !!p.login, runsOnYourPC: !!p.local, docs: p.docs || undefined })),
        };
      },
    },
    {
      name: "afh_read_page",
      title: "Read a page of this site",
      description: "Read a page of agentflowharness.com as Markdown: the home page, features, download, the terminal app, models, the getting-started docs, the local API reference, or the changelog.",
      inputSchema: { type: "object", properties: { page: { type: "string", enum: PAGES } }, required: ["page"] },
      annotations: { readOnlyHint: true },
      async execute({ page = "index" } = {}) {
        if (!PAGES.includes(page)) throw new Error(`page must be one of: ${PAGES.join(", ")}`);
        return (await get(`/md/${page}.md`)).text();
      },
    },
  ];
  for (const tool of tools) {
    try {
      Promise.resolve(mc.registerTool(tool)).catch(() => {});
    } catch {}
  }
})();
