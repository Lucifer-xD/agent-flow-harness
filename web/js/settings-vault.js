// The vault for every thread: the Vault page of the settings, and the lock in the composer.
// A value goes in and never comes back: the pages show names, what they are for and where they belong.
// The agent uses an item by its reference, {{vault:name}}, and AFH puts the value in only as a tool runs.

import { api } from "./api.js";
import { confirmDialog, el, ico, modal, toast, toggle } from "./ui.js";

const KINDS = [["login", "Account"], ["password", "Password"], ["key", "Key or token"], ["card", "Card"], ["note", "Note"]];
const kindName = (k) => KINDS.find((x) => x[0] === k)?.[1] || k;
const field = (label, input, help) => el("div.field", el("label", label), input, help ? el("div.help", help) : null);
const call = (body, where = {}) => api.post("/api/vault", { ...where, ...body });

/** The reference of an item as it is written in a message. */
export const vaultRef = (name) => `{{vault:${name}}}`;

/** A message with its vault references shown as what they are: a lock and the item's name. */
export function withVaultChips(text) {
  const parts = String(text || "").split(/(\{\{vault:[a-z0-9-]+(?:\.(?:user|code))?\}\})/gi);
  if (parts.length === 1) return [text || ""];
  return parts.filter((p) => p !== "").map((p) => {
    const m = /^\{\{vault:([a-z0-9-]+)(?:\.(user|code))?\}\}$/i.exec(p);
    if (!m) return p;
    return el("span.vault-chip", { title: "In your vault. The model works with it and never sees it." }, ico("lock"),
      el("span", m[1] + (m[2] === "user" ? " · user name" : m[2] === "code" ? " · code" : "")));
  });
}

// The form for one secret. `item` when it changes one that exists (its values are never shown: empty means "keep").
function secretForm(item, { where, onSaved, onCancel }) {
  let kind = item?.kind || "login", ask = item ? !!item.ask : false;
  const f = {
    label: el("input.inp", { value: item?.label || "", placeholder: "My shop account" }),
    site: el("input.inp", { value: item?.site || "", placeholder: "example.com" }),
    user: el("input.inp", { placeholder: item?.hasUser ? "Saved. Type to change it" : "E-mail or user name", autocomplete: "off" }),
    value: el("input.inp", { type: "password", placeholder: item?.hasValue ? "Saved. Type to change it" : "Password or key", autocomplete: "new-password" }),
    otp: el("input.inp", { type: "password", placeholder: item?.hasOtp ? "Saved. Type to change it" : "Only if the account has one", autocomplete: "off" }),
  };
  const kinds = el("div.seg");
  const userField = field("User name", f.user), otpField = field("Two-step key", f.otp, "The key the site showed when two-step sign-in was set up, or its otpauth:// link. The agent then gets the code of the moment.");
  const drawKinds = () => {
    kinds.replaceChildren(...KINDS.map(([k, t]) => el(`button.seg-btn${k === kind ? ".on" : ""}`, { type: "button", on: { click: () => { kind = k; drawKinds(); } } }, t)));
    userField.hidden = otpField.hidden = kind !== "login";
  };
  drawKinds();
  const save = el("button.btn.primary", { type: "button" }, item ? "Save" : "Put it in the vault");
  save.addEventListener("click", async () => {
    const label = f.label.value.trim();
    if (!label) { f.label.focus(); return toast("Give it a name", "err"); }
    if (!item && !f.value.value && !f.otp.value) { f.value.focus(); return toast("The secret itself is empty", "err"); }
    save.disabled = true;
    try {
      const out = await call({ action: "save", was: item?.name, name: item?.name || label, label, kind, site: f.site.value.trim(), user: kind === "login" ? f.user.value.trim() : "",
        value: f.value.value, otp: kind === "login" ? f.otp.value.trim() : "", ask }, item ? {} : where);
      onSaved(out, out.saved || item?.name);
    } catch (e) { toast(e.message, "err"); save.disabled = false; }
  });
  return el("div.inline-form.vault-form",
    field("What is it", kinds),
    el("div.grid2", field("Name", f.label), field("Site or service", f.site)),
    userField, field(kind === "note" ? "The text" : "The secret", f.value, "Encrypted on this computer. No model ever reads it, and no page shows it again."), otpField,
    el("div.row", el("div.rl", el("b", "Ask me before each use"), el("span", "Otherwise this project's threads use it without asking")), toggle(ask, (v) => { ask = v; })),
    el("div.actions", el("button.btn.ghost", { type: "button", on: { click: onCancel } }, "Cancel"), save));
}

function itemRow(it, actions) {
  const has = [it.hasUser && "user name", it.hasValue && (it.kind === "note" ? "text" : it.kind === "key" ? "key" : "password"), it.hasOtp && "two-step key"].filter(Boolean).join(", ");
  return el("div.list-item.vault-row", ico(it.kind === "key" ? "code" : it.kind === "login" ? "user" : "lock"),
    el("div.li-main",
      el("div.li-title", it.label, el("span.pill-tag", kindName(it.kind)), it.project ? el("span.pill-tag", { title: "Threads of this project use it without asking" }, it.project) : el("span.pill-tag", { title: "A thread asks you before it uses it" }, "any project, asks first"),
        it.ask ? el("span.pill-tag", "asks every time") : null),
      el("div.li-sub", [it.site, has && `holds: ${has}`, it.uses ? `used ${it.uses} time${it.uses === 1 ? "" : "s"}` : "not used yet"].filter(Boolean).join(" · "))),
    ...actions);
}

/** Settings → Vault. */
export async function vaultPane(pane, ctx) {
  pane.append(el("h2", "Vault"), el("p.lead", "Accounts, passwords and keys the agent may work with. They are encrypted on this computer, the agent uses them by name, and no model ever sees one."));
  const ag = ctx.S.settings.agent || {};
  pane.append(el("div.card", el("div.card-head", el("div", el("h3", "In the chat"), el("p", "You can simply write an account in a message. AFH takes the password out and puts it here before the model reads anything.")), null),
    el("div.row", el("div.rl", el("b", "Keep what I type out of the model's sight"), el("span", "A password or key in your message goes into the vault first, and the message keeps only its name. The model works with the account and never reads it.")),
      toggle(ag.vaultCatch !== false, (v) => ctx.saveSettings({ agent: { ...(ctx.S.settings.agent || {}), vaultCatch: v } }).catch((e) => toast(e.message, "err"))))));
  const list = el("div"), formBox = el("div");
  const add = el("button.btn.primary.sm", { type: "button" }, ico("plus"), "Add a secret");
  pane.append(el("div.card", el("div.card-head", el("div", el("h3", "Your secrets"), el("p", "Write its name in a message to hand it to a thread, or press the lock under the message box.")), add), list, formBox));
  let items = [];
  const open = (it) => {
    formBox.replaceChildren(secretForm(it, { where: {}, onCancel: () => formBox.replaceChildren(),
      onSaved: (out) => { items = out.items; formBox.replaceChildren(); draw(); toast(it ? "Saved" : "It is in the vault", "ok", 1500); } }));
    formBox.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };
  const draw = () => {
    list.replaceChildren(...items.map((it) => itemRow(it, [
      el("button.btn.ghost.sm", { title: "Copy its name for a message", on: { click: async () => { await navigator.clipboard.writeText(vaultRef(it.name)).catch(() => {}); toast("Copied. Paste it in a message", "ok", 1600); } } }, ico("copy")),
      el("button.btn.ghost.sm", { title: "Change", on: { click: () => open(it) } }, ico("edit")),
      el("button.btn.ghost.sm.danger", { title: "Remove", on: { click: async () => {
        if (!(await confirmDialog({ title: `Remove "${it.label}"?`, body: "The agent can no longer use it. This cannot be undone.", confirm: "Remove", danger: true }))) return;
        try { items = (await call({ action: "remove", name: it.name })).items; draw(); } catch (e) { toast(e.message, "err"); }
      } } }, ico("trash"))])));
    if (!items.length) list.append(el("div.empty-row", "Nothing here yet. Add an account, or just write one in a message."));
  };
  add.addEventListener("click", () => open(null));
  try { items = (await call({ action: "list" })).items || []; } catch (e) { toast(e.message, "err"); }
  draw();
}

/** The lock in the composer: pick a secret this thread may use, or add one. `onPick(reference)` writes it into the message. */
export async function vaultDialog({ sessionID, directory, onPick }) {
  const where = sessionID ? { sessionID } : { directory };
  const body = el("div.vault-dialog");
  const m = modal(body, { small: true });
  const pick = (name) => { m.close(); onPick(vaultRef(name)); };
  let items = [], here = [];
  const draw = (adding) => {
    const mine = items.filter((i) => here.includes(i.name)), others = items.filter((i) => !here.includes(i.name));
    const rows = (group) => group.map((it) => itemRow(it, [el("button.btn.sm", { type: "button", on: { click: () => pick(it.name) } }, "Use")]));
    body.replaceChildren(
      el("h3", "Hand it a secret"),
      el("p.lead", "An account, a password or a key for this task. It goes into your vault, the message gets only its name, and the model works with it without ever reading it."),
      adding ? secretForm(null, { where, onCancel: () => (items.length ? draw(false) : m.close()), onSaved: (out, name) => { toast("It is in the vault", "ok", 1500); pick(name); } })
        : el("div", mine.length ? el("div.vault-group", el("div.vault-cap", "This project's"), ...rows(mine)) : null,
          others.length ? el("div.vault-group", el("div.vault-cap", "Your other secrets (you are asked once in this thread)"), ...rows(others)) : null,
          el("div.actions", el("button.btn.ghost", { type: "button", on: { click: () => m.close() } }, "Close"), el("button.btn.primary", { type: "button", on: { click: () => draw(true) } }, ico("plus"), "A new secret"))));
  };
  try { const out = await call({ action: "list" }, where); items = out.items || []; here = out.here || []; } catch (e) { toast(e.message, "err"); }
  draw(!items.length);
}
