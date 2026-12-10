// The vault, in the message box: the lock under it (or /vault) opens everything there is to it.
// Hand a thread a secret, add one, change one, remove one, and decide whether what you type is kept out of the
// model's sight. A value goes in and never comes back: the dialog shows names, what they hold and where they belong.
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
        value: f.value.value, otp: kind === "login" ? f.otp.value.trim() : "", ask }, where);
      onSaved(out, out.saved || item?.name);
    } catch (e) { toast(e.message, "err"); save.disabled = false; }
  });
  return el("div.inline-form.vault-form",
    el("b.vault-form-title", item ? `Change “${item.label}”` : "A new secret"),
    field("What is it", kinds),
    el("div.grid2", field("Name", f.label), field("Site or service", f.site)),
    userField, field(kind === "note" ? "The text" : "The secret", f.value, "Encrypted on this computer. No model ever reads it, and nothing shows it again."), otpField,
    el("div.row", el("div.rl", el("b", "Ask me before each use"), el("span", "Otherwise this project's threads use it without asking")), toggle(ask, (v) => { ask = v; })),
    el("div.actions", el("button.btn.ghost", { type: "button", on: { click: onCancel } }, "Cancel"), save));
}

function itemRow(it, actions) {
  const has = [it.hasUser && "user name", it.hasValue && (it.kind === "note" ? "text" : it.kind === "key" ? "key" : "password"), it.hasOtp && "two-step key"].filter(Boolean).join(", ");
  return el("div.list-item.vault-row", ico(it.kind === "key" ? "code" : it.kind === "login" ? "user" : "lock"),
    el("div.li-main",
      el("div.li-title", it.label, el("span.pill-tag", kindName(it.kind)), it.ask ? el("span.pill-tag", "asks every time") : null),
      el("div.li-sub", [it.site, has && `holds: ${has}`, it.uses ? `used ${it.uses} time${it.uses === 1 ? "" : "s"}` : "not used yet"].filter(Boolean).join(" · "))),
    ...actions);
}

/**
 * The vault, opened from the message box. `onPick(reference)` writes a secret's name into the message.
 * `catchOn()` / `setCatch(v)`: the switch that keeps typed passwords out of the model's sight.
 */
export async function vaultDialog({ sessionID, directory, onPick, catchOn, setCatch }) {
  const where = sessionID ? { sessionID } : { directory };
  const body = el("div.vault-dialog");
  const m = modal(body, { small: true });
  const pick = (name) => { m.close(); onPick(vaultRef(name)); };
  let items = [], here = [];
  const took = (out) => { items = out.items || []; here = out.here || []; };
  const remove = async (it) => {
    if (!(await confirmDialog({ title: `Remove "${it.label}"?`, body: "The agent can no longer use it. This cannot be undone.", confirm: "Remove", danger: true }))) return;
    try { took(await call({ action: "remove", name: it.name }, where)); draw(); } catch (e) { toast(e.message, "err"); }
  };
  const draw = (editing) => {
    const mine = items.filter((i) => here.includes(i.name)), others = items.filter((i) => !here.includes(i.name));
    const rows = (group) => group.map((it) => itemRow(it, [
      el("button.btn.ghost.sm", { type: "button", title: "Change", on: { click: () => draw(it) } }, ico("edit")),
      el("button.btn.ghost.sm.danger", { type: "button", title: "Remove", on: { click: () => remove(it) } }, ico("trash")),
      el("button.btn.sm.vault-use", { type: "button", title: "Write its name into your message", on: { click: () => pick(it.name) } }, "Use")]));
    const form = editing === undefined ? null : secretForm(editing, { where, onCancel: () => (items.length ? draw() : m.close()),
      onSaved: (out, name) => { took(out); toast(editing ? "Saved" : "It is in the vault", "ok", 1500); if (editing) draw(); else pick(name); } });
    body.replaceChildren(
      el("div.vault-head", el("span.vault-mark", ico("lock")), el("div", el("h3", "Vault"),
        el("p.lead", "Accounts, passwords and keys for the agent. Encrypted on this computer; the model works with them by name and never reads one."))),
      form || el("div.vault-list",
        mine.length ? el("div.vault-group", el("div.vault-cap", "This project's"), ...rows(mine)) : null,
        others.length ? el("div.vault-group", el("div.vault-cap", "Your other secrets (you are asked once in this thread)"), ...rows(others)) : null,
        !items.length ? el("div.empty-row", "Nothing here yet. Add an account, or just write one in your message.") : null,
        el("div.row.vault-catch", el("div.rl", el("b", "Keep what I type out of the model's sight"),
          el("span", "A password or key you write in a message goes in here first, and the message keeps only its name.")),
          toggle(catchOn?.() !== false, (v) => Promise.resolve(setCatch?.(v)).catch((e) => toast(e.message, "err")))),
        el("div.actions", el("button.btn.ghost", { type: "button", on: { click: () => m.close() } }, "Close"),
          el("button.btn.primary", { type: "button", on: { click: () => draw(null) } }, ico("plus"), "A new secret"))));
  };
  try { took(await call({ action: "list" }, where)); } catch (e) { toast(e.message, "err"); }
  draw(items.length ? undefined : null);
}
