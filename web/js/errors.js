// Errors in AFH's own pages go to the backend, which keeps them as error reports only if the user
// turned reports on (afh/reports.py). A classic script, loaded before the modules, so it also hears
// a module that fails to load.
(() => {
  if (/^\/r\/[\w-]+/.test(location.pathname)) return; // opened from the phone: the computer's own window reports
  const token = () => {
    const fromHash = new URLSearchParams(location.hash.slice(1)).get("token");
    if (fromHash) return fromHash;
    try { return sessionStorage.getItem("afh-token"); } catch { return null; }
  };
  const seen = new Set();
  let sent = 0;
  const send = (d) => {
    const key = `${d.message}|${d.source || ""}|${d.line || ""}`;
    if (sent >= 20 || seen.has(key)) return; // a broken loop must not send the same thing a thousand times
    seen.add(key);
    sent++;
    const tk = token();
    if (!tk) return;
    const view = document.body?.dataset?.view || document.querySelector(".settings-pane[data-tab]")?.dataset.tab || "";
    fetch("/api/reports/client", {
      method: "POST",
      headers: { "content-type": "application/json", "x-afh-token": tk },
      body: JSON.stringify({ ...d, view, userAgent: navigator.userAgent }),
    }).catch(() => {});
  };
  window.addEventListener("error", (e) => {
    if (!e.message || e.message === "Script error.") return; // an image that didn't load, or a page we don't own
    send({ type: e.error?.name || "Error", message: String(e.message), source: e.filename || "", line: e.lineno, column: e.colno, stack: e.error?.stack || "" });
  });
  window.addEventListener("unhandledrejection", (e) => {
    const r = e.reason;
    const text = String((r && r.message) || r || "");
    if (r?.name === "AbortError" || /Failed to fetch|NetworkError|Load failed|The engine is restarting/i.test(text)) return; // not bugs
    send({ type: r?.name || "UnhandledRejection", message: text, stack: r?.stack || "" });
  });
})();
