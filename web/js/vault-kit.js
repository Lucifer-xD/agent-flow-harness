// What the vault's two windows share (the lock under the message box, and Rafiq's Vault page): the kinds of thing
// it keeps, the form for one of them, and the row that shows one.
//
// A kind is a list of parts (engine/vault.py TYPES, sent with the list), so the form is drawn from that list and a new
// kind needs nothing here. A card gets what a card needs: its number in the groups it is printed in, the issuer named
// as you type, the expiry with its slash, and the card's own face filling in above the form.
// A value goes in and never comes back: when an item is changed, a part that is saved shows as saved and stays as it
// is unless something is typed over it.

import { el } from "./ui.js";

const DRAW = {
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 20c0-4 3.6-6 8-6s8 2 8 6"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3M14 9l2.5 2.5"/>',
  card: '<rect x="2.5" y="5" width="19" height="14" rx="2.5"/><path d="M2.5 10h19M6.5 15h4"/>',
  server: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  bank: '<path d="M3 10l9-6 9 6M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20.5h18"/>',
  id: '<rect x="2.5" y="5" width="19" height="14" rx="2.5"/><circle cx="8.5" cy="11" r="2"/><path d="M5.5 16c.6-1.6 1.7-2.2 3-2.2s2.4.6 3 2.2M14.5 10h4M14.5 14h3"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2.5"/><path d="M8 11V8a4 4 0 018 0v3"/>',
  note: '<path d="M7 3h7l5 5v11a2 2 0 01-2 2H7a2 2 0 01-2-2V5a2 2 0 012-2z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
  box: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
  eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  back: '<path d="M15 5l-7 7 7 7"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6a2 2 0 00-2-2H6a2 2 0 00-2 2v8a2 2 0 002 2h2"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  chip: '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3 10h5v4H3M21 10h-5v4h5M8 10h8M8 14h8M12 5v5M12 14v5"/>',
};
/** One of the vault's own drawings. */
export const vdraw = (name, cls = "") => {
  const s = el(`span.vk-ico${cls}`);
  s.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${DRAW[name] || DRAW.lock}</svg>`;
  return s;
};

// What a computer on an older AFH can keep (it sends no list of kinds): the three things it always could.
const OLD_TYPES = [
  { k: "login", label: "Account", icon: "user", site: "Site or app", about: "An e-mail, user name or ID with its password", fields: [
    { k: "user", label: "E-mail, user name or ID", type: "text", hint: "you@example.com" }, { k: "value", label: "Password", type: "secret", secret: true },
    { k: "otp", label: "Two-step key", type: "otp", secret: true, opt: true, hint: "Only if the account has one" }] },
  { k: "key", label: "API key or token", icon: "key", site: "Service", about: "An API key, an access token, a client secret", fields: [{ k: "value", label: "Key or token", type: "secret", secret: true }] },
  { k: "password", label: "Password or PIN", icon: "lock", site: "Where it is used", about: "One secret on its own", fields: [{ k: "value", label: "Password or PIN", type: "secret", secret: true }] },
  { k: "note", label: "Secure note", icon: "note", site: "", about: "Recovery codes, a private text", fields: [{ k: "value", label: "The text", type: "area", secret: true }] },
];
export const vaultTypes = (sent) => (Array.isArray(sent) && sent.length ? sent : OLD_TYPES);
export const typeOf = (types, k) => types.find((t) => t.k === k) || types.find((t) => t.k === "password") || types[0];

// who issued a card, from its first digits (the same list the engine keeps)
const BRANDS = [["Meeza", /^(?:507803|507808|507809|507810)/], ["American Express", /^3[47]/], ["Diners Club", /^3(?:0[0-5]|[689])/], ["JCB", /^35(?:2[89]|[3-8])/],
  ["Mir", /^220[0-4]/], ["Mastercard", /^(?:5[1-5]|2(?:2[2-9][1-9]|2[3-9]|[3-6]|7[01]|720))/], ["Discover", /^(?:6011|65|64[4-9])/], ["UnionPay", /^62/],
  ["RuPay", /^(?:60|6521|6522|81|82|508)/], ["Verve", /^(?:5060|5061|5078|5079|6500)/], ["Maestro", /^(?:5018|5020|5038|5893|6304|6759|676[1-3])/], ["Visa", /^4/]];
export const cardBrand = (number) => { const d = String(number || "").replace(/\D/g, ""); return d ? (BRANDS.find(([, rx]) => rx.test(d)) || [""])[0] : ""; };
const groups = (digits) => (/^3[47]/.test(digits) ? [digits.slice(0, 4), digits.slice(4, 10), digits.slice(10, 15)] : digits.match(/.{1,4}/g) || []).filter(Boolean).join(" ");
const expText = (raw) => { const d = raw.replace(/\D/g, "").slice(0, 4); return d.length > 2 ? d.slice(0, 2) + "/" + d.slice(2) : d.length === 2 && raw.endsWith("/") ? d + "/" : d; };

/** What an item holds, piece by piece: ["Visa ending 4242", "Debit"], ["E-mail, user name or ID", "Password"]. */
export function holds(item, types) {
  const t = typeOf(types, item.kind);
  if (item.kind === "card" && item.last4) return [`${item.brand || "Card"} ending ${item.last4}`, item.type].filter(Boolean);
  const has = item.has || [item.hasUser && "user", item.hasValue !== false && "value", item.hasOtp && "otp"].filter(Boolean);
  return has.map((k) => t.fields.find((f) => f.k === k)?.label || k.replace(/_/g, " "));
}

/** One item as a row: its drawing, its name, what it holds, and the keys given for it. */
export function vaultRow(item, types, { onOpen, actions = [], note = [] } = {}) {
  const t = typeOf(types, item.kind);
  const pieces = [...holds(item, types), item.site, ...[].concat(note)].filter(Boolean);
  return el(`div.vk-row${onOpen ? ".tap" : ""}`, { on: onOpen ? { click: (e) => { if (!e.target.closest("button")) onOpen(); } } : {} },
    el("span.vk-tile", vdraw(t.icon)),
    el("div.vk-row-t",
      el("b", { dir: "auto" }, el("span", item.label), item.ask ? el("i.vk-tag", "asks first") : null),
      el("small", pieces.length ? pieces.flatMap((x, n) => (n ? [" · ", el("span", x)] : [el("span", x)])) : el("span", t.label))),
    el("div.vk-row-a", actions));
}

// the face of a card, filling in as its parts are typed
function cardFace(state, item) {
  const face = el("div.vk-card"), brand = el("b.vk-card-brand"), number = el("div.vk-card-no", { dir: "ltr" }), holder = el("span", { dir: "auto" }), exp = el("span", { dir: "ltr" }), kind = el("i");
  const draw = () => {
    const digits = (state.value || "").replace(/\D/g, "");
    const shown = digits ? groups(digits) : item?.last4 ? `•••• •••• •••• ${item.last4}` : "•••• •••• •••• ••••";
    brand.textContent = cardBrand(digits) || (digits ? "" : item?.brand || "");
    number.textContent = shown;
    holder.textContent = (state.holder || "").toUpperCase() || (item?.has?.includes("holder") ? "••••• •••••" : "NAME ON THE CARD");
    holder.classList.toggle("dim", !state.holder);
    exp.textContent = state.exp || (item?.has?.includes("exp") ? "••/••" : "MM/YY");
    exp.classList.toggle("dim", !state.exp);
    kind.textContent = state.type || (digits ? "" : item?.type || "");
  };
  face.append(el("div.vk-card-top", vdraw("chip", ".vk-card-chip"), kind, brand), number, el("div.vk-card-foot", holder, exp));
  draw();
  return { face, draw };
}

/**
 * The form for one item.
 *   types   the kinds (vaultTypes(sent))
 *   item    the item being changed, or null for a new one
 *   who     who uses it, for the wording ("the agent", "Rafiq")
 *   save    (body) => Promise: sends {kind, label, site, user, value, otp, fields, clear, ask}
 *   fail    (message) => void: says what is wrong (a name is missing, the computer refused it)
 *   cancel  () => void
 *   again   () => void: the form's height changed (a kind was picked), for a window that follows it
 */
export function vaultForm({ types, item = null, who = "the agent", save, fail = () => {}, cancel, again }) {
  const box = el("div.vk.vk-form");
  let kind = item?.kind && types.some((t) => t.k === item.kind) ? item.kind : "";
  const state = {}; // what is typed, by part
  const extras = (item?.extra || []).map((k) => ({ k, v: "", was: true })); // parts the user named themselves
  let label = item?.label || "", site = item?.site || "", ask = item ? !!item.ask : null, more = false, busy = false;
  const held = (k) => !!item && (item.has ? item.has.includes(k) : { user: item.hasUser, value: item.hasValue !== false, otp: item.hasOtp }[k]);

  const input = (f, onType) => {
    const area = f.type === "area";
    const n = el(`${area ? "textarea" : "input"}.vk-in${f.type === "card" || f.digits || f.type === "exp" || f.type === "otp" || f.secret ? ".code" : ""}`, {
      dir: f.type === "text" && !f.digits ? "auto" : "ltr", spellcheck: false, autocomplete: f.secret ? "new-password" : "off", autocapitalize: "off",
      placeholder: held(f.k) ? "Saved. Type to change it" : f.hint || "", rows: area ? 4 : undefined,
      type: area ? undefined : f.type === "secret" || f.type === "otp" ? "password" : "text", inputmode: f.digits || f.type === "card" || f.type === "exp" ? "numeric" : undefined });
    n.value = state[f.k] || "";
    n.addEventListener("input", () => {
      if (f.type === "card") n.value = groups(n.value.replace(/\D/g, "").slice(0, 19));
      else if (f.type === "exp") n.value = expText(n.value);
      else if (f.digits) n.value = n.value.replace(/[^\d]/g, "");
      state[f.k] = n.value;
      onType?.();
    });
    return n;
  };
  const eye = (n) => el("button.vk-eye", { type: "button", title: "Show or hide", on: { click: () => { n.type = n.type === "password" ? "text" : "password"; n.focus(); } } }, vdraw("eye"));
  const wrap = (labelText, node, help, cls = "") => el(`label.vk-f${cls}`, el("span", labelText), node, help ? el("small", help) : null);

  const pickKind = () => el("div.vk-step",
    el("div.vk-h", el("b", "What do you want to keep?")),
    el("div.vk-kinds", types.map((t) => el("button.vk-kind", { type: "button", on: { click: () => { kind = t.k; if (ask === null) ask = !!t.ask; draw(); } } },
      el("span.vk-tile", vdraw(t.icon)), el("span", el("b", t.label), el("small", t.about || ""))))),
    el("div.vk-actions", el("button.vk-btn", { type: "button", on: { click: cancel } }, "Cancel")));

  const fields = () => {
    const t = typeOf(types, kind);
    const face = kind === "card" ? cardFace(state, item) : null;
    const one = (f) => {
      if (f.type === "pick") {
        const row = el("div.vk-pick");
        const paint = () => row.replaceChildren(...(f.options || []).map((o) => el(`button${(state[f.k] ?? (item?.[f.k] || "")) === o ? ".on" : ""}`, { type: "button", on: { click: () => {
          state[f.k] = (state[f.k] ?? (item?.[f.k] || "")) === o ? "" : o; paint(); face?.draw(); } } }, o)));
        paint();
        return wrap(f.label, row, "", f.half ? ".half" : "");
      }
      const n = input(f, () => face?.draw());
      const help = f.type === "otp" ? `The key the site shows when you add an authenticator app, or its otpauth:// link. With it, ${who} types the six-digit code itself.` : "";
      const node = f.type === "secret" || f.type === "otp" ? el("div.vk-in-w", n, eye(n)) : f.type === "card" ? el("div.vk-in-w", n, el("span.vk-brand")) : n;
      if (f.type === "card") n.addEventListener("input", () => { node.querySelector(".vk-brand").textContent = cardBrand(n.value); });
      return wrap(f.label, node, help, f.half ? ".half" : "");
    };
    const main = t.fields.filter((f) => !f.opt), rest = t.fields.filter((f) => f.opt);
    const open = more || rest.some((f) => held(f.k)) || extras.length > 0;
    const extraRow = (x) => {
      const name = el("input.vk-in", { placeholder: "What it is called", value: x.k.replace(/_/g, " "), disabled: !!x.was, dir: "auto" });
      const val = el("input.vk-in.code", { placeholder: x.was ? "Saved. Type to change it" : "Its value", type: "password", autocomplete: "new-password", dir: "ltr", value: x.v });
      name.addEventListener("input", () => { x.k = name.value; });
      val.addEventListener("input", () => { x.v = val.value; });
      return el("div.vk-extra", name, el("div.vk-in-w", val, eye(val)),
        el("button.vk-x", { type: "button", title: "Remove this part", on: { click: () => { x.gone = true; draw(); } } }, vdraw("x")));
    };
    const name = el("input.vk-in", { placeholder: kind === "card" ? "My everyday card" : kind === "key" ? "OpenAI key" : kind === "server" ? "The shop's server" : "My shop account", value: label, maxlength: 60, dir: "auto" });
    name.addEventListener("input", () => { label = name.value; });
    const where = el("input.vk-in", { placeholder: kind === "server" ? "203.0.113.7 or host.example.com" : "example.com", value: site, spellcheck: false, dir: "ltr" });
    where.addEventListener("input", () => { site = where.value; });
    const askBox = el("input", { type: "checkbox", checked: !!ask, on: { change: (e) => { ask = e.target.checked; } } });
    const go = el("button.vk-btn.vk-go", { type: "button" }, item ? "Save" : "Lock it away");
    go.addEventListener("click", async () => {
      if (busy) return;
      const shown = extras.filter((x) => !x.gone);
      const body = { kind, label: label.trim(), site: t.site ? site.trim() : "", ask: !!ask, fields: {}, clear: extras.filter((x) => x.gone && x.was).map((x) => x.k) };
      for (const f of t.fields) {
        const v = state[f.k];
        if (v === "" && f.type === "pick" && held(f.k)) body.clear.push(f.k);
        if (v == null || v === "") continue;
        if (["value", "user", "otp"].includes(f.k)) body[f.k] = f.type === "card" ? v.replace(/\D/g, "") : v;
        else body.fields[f.k] = v;
      }
      for (const x of shown) if (x.k.trim() && x.v) body.fields[x.k.trim()] = x.v;
      if (!body.label) { name.focus(); return fail("Give it a name"); }
      busy = true; go.disabled = true;
      try { await save(body); } catch (e) { fail(e.message || String(e)); } finally { busy = false; go.disabled = false; }
    });
    return el("div.vk-step",
      el("div.vk-h",
        item ? null : el("button.vk-back", { type: "button", title: "Pick another kind", on: { click: () => { kind = ""; draw(); } } }, vdraw("back")),
        el("span.vk-tile.sm", vdraw(t.icon)), el("b", item ? `Change “${item.label}”` : t.label)),
      face?.face,
      el("div.vk-grid", wrap("Name", name, "", t.site ? ".half" : ""), t.site ? wrap(t.site, where, "", ".half") : null,
        main.map(one)),
      el("div.vk-more",
        !open ? el("button.vk-link", { type: "button", on: { click: () => { more = true; draw(); } } }, vdraw("plus"), "More details") : null,
        open ? el("div.vk-grid", rest.map(one)) : null,
        open ? el("div.vk-extras", extras.filter((x) => !x.gone).map(extraRow),
          el("button.vk-link", { type: "button", on: { click: () => { extras.push({ k: "", v: "" }); draw(); } } }, vdraw("plus"), "A part of your own")) : null),
      el("label.vk-ask", el("span", el("b", "Ask me before each use"),
        el("small", kind === "card" || kind === "bank" || kind === "identity" ? `On: ${who} stops and asks you every time it is about to use this.` : `Off: ${who} uses it where it belongs without asking.`)),
        askBox, el("i.vk-tog")),
      el("small.vk-fine", vdraw("lock"), "Encrypted on this computer. No model ever reads it, and nothing shows it again."),
      el("div.vk-actions", el("button.vk-btn", { type: "button", on: { click: cancel } }, "Cancel"), go));
  };
  function draw() {
    box.replaceChildren(kind ? fields() : pickKind());
    again?.();
    if (kind) setTimeout(() => box.querySelector(item ? ".vk-in:not([disabled])" : ".vk-grid .vk-in")?.focus(), 40);
  }
  draw();
  return box;
}
