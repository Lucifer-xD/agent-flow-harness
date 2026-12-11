// The vault, in the message box: the lock under it (or /vault) opens everything there is to it.
// Hand a thread a secret, add one, change one, remove one, and decide whether what you type is kept out of the
// model's sight. A value goes in and never comes back: the dialog shows names, what they hold and where they belong.
// The agent uses an item by its reference, {{vault:name}}, and AFH puts the value in only as a tool runs.

import { api } from "./api.js";
import { confirmDialog, el, ico, modal, toast } from "./ui.js";
import { vaultForm, vaultRow, vaultTypes, vdraw } from "./vault-kit.js";

const call = (body, where = {}) => api.post("/api/vault", { ...where, ...body });
const PART = { user: "user name", code: "code", exp: "expiry", cvv: "security code", holder: "name", pin: "PIN", month: "month", year: "year", year4: "year" };

/** The reference of an item as it is written in a message. */
export const vaultRef = (name) => `{{vault:${name}}}`;

/** A message with its vault references shown as what they are: a lock and the item's name. */
export function withVaultChips(text) {
  const parts = String(text || "").split(/(\{\{vault:[a-z0-9_-]+(?:\.[a-z][a-z0-9_]*)?\}\})/gi);
  if (parts.length === 1) return [text || ""];
  return parts.filter((p) => p !== "").map((p) => {
    const m = /^\{\{vault:([a-z0-9_-]+)(?:\.([a-z][a-z0-9_]*))?\}\}$/i.exec(p);
    if (!m) return p;
    const part = (m[2] || "").toLowerCase();
    const word = part && !["pass", "value", "number"].includes(part) ? PART[part] || part.replace(/_/g, " ") : "";
    return el("span.vault-chip", { title: "In your vault. The model works with it and never sees it." }, ico("lock"), el("span", m[1] + (word ? " · " + word : "")));
  });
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
  let items = [], here = [], types = vaultTypes();
  const took = (out) => { items = out.items || []; here = out.here || []; types = vaultTypes(out.types); };
  const remove = async (it) => {
    if (!(await confirmDialog({ title: `Remove "${it.label}"?`, body: "The agent can no longer use it. This cannot be undone.", confirm: "Remove", danger: true }))) return;
    try { took(await call({ action: "remove", name: it.name }, where)); draw(); } catch (e) { toast(e.message, "err"); }
  };
  const draw = (editing) => {
    const mine = items.filter((i) => here.includes(i.name)), others = items.filter((i) => !here.includes(i.name));
    const rows = (group) => group.map((it) => vaultRow(it, types, { actions: [
      el("button", { type: "button", title: "Change", on: { click: () => draw(it) } }, vdraw("edit")),
      el("button", { type: "button", title: "Remove", on: { click: () => remove(it) } }, vdraw("trash")),
      el("button.vk-use", { type: "button", title: "Write its name into your message", on: { click: () => pick(it.name) } }, "Use")] }));
    const form = editing === undefined ? null : vaultForm({ types, item: editing, who: "the agent", cancel: () => (items.length ? draw() : m.close()), fail: (msg) => toast(msg, "err"),
      save: async (b) => {
        const out = await call({ action: "save", was: editing?.name, name: editing?.name || b.label, ...b }, where);
        took(out);
        toast(editing ? "Saved" : "It is in the vault", "ok", 1500);
        if (editing) draw(); else pick(out.saved);
      } });
    body.replaceChildren(
      el("div.vault-head", el("span.vault-mark", ico("lock")), el("div", el("h3", "Vault"),
        el("p.lead", "Accounts, keys, cards and anything else private. Encrypted on this computer; the model works with them by name and never reads one."))),
      form || el("div.vk",
        el("div.vk-list",
          mine.length ? [el("div.vk-cap", "This project's"), ...rows(mine)] : null,
          others.length ? [el("div.vk-cap", mine.length ? "Your others (you are asked once in this thread)" : "Yours (you are asked once in this thread)"), ...rows(others)] : null,
          !items.length ? el("div.vk-empty", "Nothing here yet. Add an account, a key or a card, or just write one in your message.") : null),
        el("label.vk-ask.vault-catch", el("span", el("b", "Keep what I type out of the model's sight"),
          el("small", "A password, a key or a card number you write in a message goes in here first, and the message keeps only its name.")),
          el("input", { type: "checkbox", checked: catchOn?.() !== false, on: { change: (e) => Promise.resolve(setCatch?.(e.target.checked)).catch((err) => toast(err.message, "err")) } }), el("i.vk-tog")),
        el("div.vault-foot", el("button.vk-btn", { type: "button", on: { click: () => m.close() } }, "Close"),
          el("button.vk-btn.vk-go", { type: "button", on: { click: () => draw(null) } }, "Add to the vault"))));
  };
  try { took(await call({ action: "list" }, where)); } catch (e) { toast(e.message, "err"); }
  draw(items.length ? undefined : null);
}
