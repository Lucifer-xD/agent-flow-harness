// Theme engine. Presets are full, hand-tuned palettes; "custom" derives surfaces from the
// chosen background and text colors in CSS. A preset may name the two ends of its accent gradient
// (accent0 → accent → accent2); the others get ends worked out from the accent itself.

const dark = (bg, side, panel, panel2, panel3, border, border2, text, text2, text3, code) => ({ bg, side, panel, panel2, panel3, border, border2, text, text2, text3, code, dark: true });
const light = (bg, side, panel, panel2, panel3, border, border2, text, text2, text3, code) => ({ bg, side, panel, panel2, panel3, border, border2, text, text2, text3, code, dark: false });

export const PRESETS = {
  sunset: { name: "Sunset", accent: "#ff6a2a", accent0: "#ffa21f", accent2: "#ff3d71", ...dark("#0e0d0d", "#121010", "#171515", "#1e1b1a", "#292524", "#2a2625", "#3a3533", "#f2efec", "#b4ada6", "#7e776f", "#0b0a0a") },
  midnight: { name: "Midnight", accent: "#7c8cff", accent0: "#9cc0ff", accent2: "#b07cff", ...dark("#0b0d14", "#0e1019", "#13161f", "#191d28", "#222735", "#242936", "#343a4b", "#e9ecf5", "#aab0c2", "#737a8e", "#080a10") },
  forest: { name: "Forest", accent: "#2fbf71", accent0: "#8fe07a", accent2: "#19a8a0", ...dark("#0b110e", "#0e1511", "#121a15", "#17211b", "#1f2c24", "#213026", "#2f4236", "#e6efe9", "#a8b8ad", "#6f8276", "#080d0a") },
  ocean: { name: "Ocean", accent: "#22b8cf", ...dark("#0a1016", "#0d141b", "#111922", "#16202a", "#1d2a36", "#1f2d3a", "#2d4050", "#e4eef5", "#a4b6c4", "#6b8090", "#070c11") },
  rose: { name: "Rose", accent: "#ff3d71", ...dark("#120d10", "#160f13", "#1b1318", "#22181e", "#2c2027", "#2d2129", "#3f2f38", "#f3e9ee", "#bdaab4", "#85737c", "#0d090b") },
  aurora: { name: "Aurora", accent: "#5eead4", ...dark("#0a0f12", "#0c1317", "#10181d", "#152027", "#1c2a32", "#1d2b33", "#2b3e48", "#e5f3f2", "#a2bcbd", "#6a8486", "#070b0d") },
  nebula: { name: "Nebula", accent: "#b38cff", ...dark("#0e0b14", "#120e19", "#17121f", "#1d1727", "#272033", "#272035", "#382e4a", "#efe9f8", "#b6aac8", "#7e7391", "#0a080f") },
  ember: { name: "Ember", accent: "#ff5544", ...dark("#110b0a", "#150d0c", "#1a1110", "#221615", "#2d1e1c", "#2e1f1d", "#42302d", "#f6ebe8", "#c0aaa5", "#88736e", "#0c0807") },
  graphite: { name: "Graphite", accent: "#b6f35c", ...dark("#0d0e0f", "#111213", "#16171a", "#1c1e21", "#25282c", "#26292d", "#363a40", "#ebedef", "#a9adb3", "#73787f", "#0a0a0b") },
  slate: { name: "Slate", accent: "#5aa9ff", ...dark("#0f1318", "#12171d", "#171d24", "#1d242d", "#262f3a", "#28313c", "#38434f", "#e8edf3", "#a9b4c0", "#717d8a", "#0b0e12") },
  abyss: { name: "Abyss", accent: "#46c8ff", ...dark("#070a10", "#090d15", "#0d121c", "#121926", "#1a2333", "#1b2434", "#2a3648", "#e4ecf8", "#9fb0c8", "#66778f", "#05070b") },
  velvet: { name: "Velvet", accent: "#ff4f8b", ...dark("#100a10", "#140c14", "#1a111a", "#211622", "#2c1e2d", "#2d1f2e", "#412e43", "#f6eaf4", "#c1a9bd", "#8a7286", "#0b070b") },
  copper: { name: "Copper", accent: "#f2994a", ...dark("#100d0a", "#14100c", "#1a1510", "#221b15", "#2d241c", "#2e251d", "#43372b", "#f5ede4", "#c2b19f", "#8b7a68", "#0b0907") },
  matrix: { name: "Terminal", accent: "#39e58c", ...dark("#060908", "#08100c", "#0b1410", "#0f1b15", "#16261d", "#17271e", "#22382b", "#d9f5e4", "#93b8a2", "#5c8069", "#040705") },
  mono: { name: "Mono", accent: "#ffffff", ...dark("#0c0c0d", "#101011", "#151517", "#1b1b1e", "#242428", "#252529", "#343438", "#ededf0", "#a9a9b2", "#737380", "#09090a") },
  paper: { name: "Paper", accent: "#e85a1a", accent0: "#f7a02e", accent2: "#e23d63", ...light("#f6f3ef", "#efebe6", "#fffdfb", "#f3efea", "#e9e3dc", "#e4ddd5", "#d3cabf", "#1b1715", "#5a534d", "#8c847c", "#f1ede8") },
  snow: { name: "Snow", accent: "#3b6cff", accent0: "#5aa2ff", accent2: "#7a4dff", ...light("#f4f6fa", "#eceff5", "#ffffff", "#f1f3f8", "#e6e9f0", "#e1e5ec", "#cdd3dd", "#141821", "#525968", "#8a909c", "#eef1f6") },
  sand: { name: "Sand", accent: "#c26a1b", ...light("#f7f2ea", "#efe8dd", "#fffcf7", "#f3ece2", "#e8dfd2", "#e2d8ca", "#d0c3b2", "#211a12", "#5e5446", "#928775", "#f2ebe1") },
  lilac: { name: "Lilac", accent: "#7a4dff", ...light("#f6f4fb", "#eeebf6", "#ffffff", "#f2eff9", "#e6e1f1", "#e2ddee", "#cec7e0", "#1a1625", "#575068", "#8c859d", "#efecf6") },
  dawn: { name: "Dawn", accent: "#e8436b", ...light("#fbf4f3", "#f4eae9", "#fffbfb", "#f7eeed", "#eddfde", "#e9dad9", "#d8c4c3", "#241517", "#62494c", "#977d80", "#f5ebea") },
  peach: { name: "Peach", accent: "#f2643a", ...light("#fdf5f1", "#f7ebe5", "#fffcfa", "#faefe9", "#f1e1d9", "#eedcd3", "#dfc6ba", "#2a1912", "#6b5248", "#9d857a", "#f9eee8") },
  arctic: { name: "Arctic", accent: "#0b8fd6", ...light("#f2f7fb", "#e8f0f6", "#ffffff", "#eef4f9", "#e0eaf2", "#dbe6ef", "#c3d3e0", "#0f1b26", "#4a5d6e", "#8193a3", "#ebf2f8") },
  matcha: { name: "Matcha", accent: "#4d8a2a", ...light("#f5f7ef", "#ecf0e3", "#fdfef9", "#f1f4ea", "#e5eadb", "#e1e7d5", "#ccd5bd", "#1b2213", "#56604a", "#8a947d", "#eef2e6") },
  ivory: { name: "Ivory", accent: "#9b5de5", ...light("#faf8f3", "#f2efe7", "#fffefb", "#f5f2ea", "#ebe7dc", "#e7e2d6", "#d6cfbf", "#1f1c16", "#5b564b", "#8f8a7e", "#f4f1e9") },
  mint: { name: "Mint", accent: "#1f9d5f", ...light("#f3f9f5", "#eaf3ed", "#ffffff", "#eff6f1", "#e2ece6", "#dde8e1", "#c7d6cc", "#13201a", "#4f5f56", "#86958c", "#ecf3ee") },
  // Signature themes: each has its own two-colour accent, not only a hue.
  obsidian: { name: "Obsidian", accent: "#8f7dff", accent0: "#b9a8ff", accent2: "#5fb0ff", ...dark("#0b0b0e", "#0e0e12", "#141419", "#1a1a21", "#23232c", "#25252e", "#353541", "#eeeef3", "#adadba", "#767684", "#08080b") },
  espresso: { name: "Espresso", accent: "#e0a15e", accent0: "#f3cf8e", accent2: "#d9734a", ...dark("#110e0c", "#15110e", "#1b1612", "#231c17", "#2e251e", "#30261f", "#45382d", "#f3ebe2", "#c2b3a2", "#8a7b6b", "#0d0a08") },
  fjord: { name: "Fjord", accent: "#7cc0f0", accent0: "#a8e0f5", accent2: "#6ee7c8", ...dark("#0c1114", "#0f1518", "#141b1f", "#1a2328", "#232e34", "#253036", "#35434b", "#e6eef1", "#a6b6bd", "#6e8088", "#090d0f") },
  mulberry: { name: "Mulberry", accent: "#d98bd1", accent0: "#f2b5d8", accent2: "#9a7dff", ...dark("#120d14", "#160f18", "#1c141f", "#241a28", "#2f2334", "#302435", "#44344a", "#f3eaf4", "#bfadc2", "#88758b", "#0d090f") },
  moss: { name: "Moss", accent: "#b8d05a", accent0: "#e2ea8a", accent2: "#5fc48a", ...dark("#0e100b", "#12140e", "#171a12", "#1e2218", "#282d20", "#2a2f21", "#3b4230", "#eef0e4", "#b3b8a2", "#7c826b", "#0a0c08") },
  dusk: { name: "Dusk", accent: "#ff9e7a", accent0: "#ffc88f", accent2: "#c77dff", ...dark("#0f0f17", "#12121c", "#181824", "#1f1f2e", "#29293b", "#2a2a3d", "#3b3b54", "#ececf6", "#adaec6", "#76778f", "#0b0b12") },
  linen: { name: "Linen", accent: "#0f766e", accent0: "#2bb3a3", accent2: "#0b5ea8", ...light("#f7f5f0", "#efece5", "#fffefb", "#f3f0e9", "#e8e4da", "#e3ded3", "#d0c9bb", "#1a1d1c", "#54595a", "#878c8a", "#f1eee7") },
  cloud: { name: "Cloud", accent: "#5b5bf0", accent0: "#7f9bff", accent2: "#c05cf0", ...light("#f6f7fb", "#eef0f6", "#ffffff", "#f2f4f9", "#e7eaf2", "#e2e5ee", "#cdd2e0", "#151826", "#50566b", "#878da1", "#eff1f7") },
  ink: { name: "Ink", accent: "#18181b", accent0: "#52525b", accent2: "#09090b", ...light("#fdfdfc", "#f4f4f2", "#ffffff", "#f3f3f1", "#e9e9e6", "#e4e4e0", "#d1d1cc", "#111113", "#52525a", "#8a8a92", "#f4f4f2") },
  // Editor classics, tuned for AFH's surfaces.
  catppuccin: { name: "Catppuccin Mocha", accent: "#cba6f7", ...dark("#1e1e2e", "#181825", "#232336", "#2a2a3d", "#313244", "#313244", "#45475a", "#cdd6f4", "#a6adc8", "#7f849c", "#11111b") },
  dracula: { name: "Dracula", accent: "#bd93f9", ...dark("#282a36", "#21222c", "#2d2f3d", "#343746", "#3c3f52", "#383a4a", "#4a4d63", "#f8f8f2", "#c4c6d4", "#7d84a8", "#1e1f29") },
  nord: { name: "Nord", accent: "#88c0d0", ...dark("#2e3440", "#292e39", "#333a47", "#3b4252", "#434c5e", "#3b4252", "#4c566a", "#eceff4", "#d8dee9", "#8e98ab", "#272c36") },
  tokyonight: { name: "Tokyo Night", accent: "#7aa2f7", ...dark("#1a1b26", "#16161e", "#1f2030", "#24283b", "#2c3048", "#292e42", "#3b4261", "#c0caf5", "#a9b1d6", "#737aa2", "#13141c") },
  gruvbox: { name: "Gruvbox", accent: "#fe8019", ...dark("#282828", "#1d2021", "#2e2c2b", "#32302f", "#3c3836", "#3c3836", "#504945", "#ebdbb2", "#bdae93", "#928374", "#1d2021") },
  rosepine: { name: "Rosé Pine", accent: "#ebbcba", ...dark("#191724", "#16141f", "#1f1d2e", "#26233a", "#2e2a45", "#26233a", "#403d52", "#e0def4", "#c4c0dc", "#908caa", "#13111c") },
  solarized: { name: "Solarized", accent: "#268bd2", ...dark("#002b36", "#00252f", "#073642", "#0a3d4a", "#0f4654", "#0d4250", "#1b5664", "#eee8d5", "#b3bdbd", "#6f8789", "#00212b") },
  githubdark: { name: "GitHub Dark", accent: "#2f81f7", ...dark("#0d1117", "#010409", "#161b22", "#1c2128", "#262c36", "#21262d", "#30363d", "#e6edf3", "#9da7b3", "#6e7681", "#090c10") },
  onedark: { name: "One Dark", accent: "#61afef", ...dark("#282c34", "#21252b", "#2c313a", "#323842", "#3a404b", "#333842", "#454b57", "#dcdfe4", "#abb2bf", "#7f848e", "#1e2227") },
  monokai: { name: "Monokai", accent: "#a6e22e", ...dark("#272822", "#1f201b", "#2d2e27", "#34352d", "#3e3f37", "#3a3b33", "#4f5045", "#f8f8f2", "#cfcfc2", "#8f908a", "#1b1c17") },
  everforest: { name: "Everforest", accent: "#a7c080", ...dark("#2d353b", "#272e33", "#323c41", "#374247", "#404c51", "#3d484d", "#4f5b58", "#d3c6aa", "#b4ab95", "#859289", "#232a2e") },
  kanagawa: { name: "Kanagawa", accent: "#7e9cd8", ...dark("#1f1f28", "#16161d", "#252530", "#2a2a37", "#363646", "#2a2a37", "#54546d", "#dcd7ba", "#c8c093", "#727169", "#16161d") },
  synthwave: { name: "Synthwave", accent: "#ff7edb", ...dark("#1e1631", "#191229", "#241b3a", "#2b2145", "#352a54", "#33284f", "#4a3b70", "#f4eefe", "#c6b8e3", "#8e7fb0", "#150f24") },
  contrast: { name: "High Contrast", accent: "#ffd400", ...dark("#000000", "#000000", "#0a0a0a", "#121212", "#1e1e1e", "#5a5a5a", "#8a8a8a", "#ffffff", "#e6e6e6", "#bdbdbd", "#000000") },
  latte: { name: "Catppuccin Latte", accent: "#8839ef", ...light("#eff1f5", "#e6e9ef", "#f7f8fb", "#e9ecf2", "#dfe3ea", "#dce0e8", "#bcc0cc", "#4c4f69", "#5c5f77", "#8c8fa1", "#e6e9ef") },
  githublight: { name: "GitHub Light", accent: "#0969da", ...light("#ffffff", "#f6f8fa", "#ffffff", "#f6f8fa", "#eaeef2", "#d0d7de", "#afb8c1", "#1f2328", "#59636e", "#818b98", "#f6f8fa") },
  solarizedlight: { name: "Solarized Light", accent: "#268bd2", ...light("#fdf6e3", "#f5efdc", "#fffbef", "#f3ecd7", "#eae2ca", "#e6dec6", "#d3cbb2", "#073642", "#586e75", "#8a9a9a", "#f2ebd5") },
  rosepinedawn: { name: "Rosé Pine Dawn", accent: "#d7827e", ...light("#faf4ed", "#f2e9e1", "#fffaf3", "#f4ede8", "#ebe2da", "#e4dcd4", "#cecacd", "#575279", "#797593", "#9893a5", "#f2e9e1") },
  gruvboxlight: { name: "Gruvbox Light", accent: "#d65d0e", ...light("#fbf1c7", "#f2e5bc", "#fdf6d8", "#f2e5bc", "#ebdbb2", "#e5d5ad", "#d5c4a1", "#3c3836", "#665c54", "#928374", "#f2e5bc") },
  nordlight: { name: "Nord Light", accent: "#5e81ac", ...light("#eceff4", "#e5e9f0", "#f8f9fb", "#e9edf2", "#dfe4ec", "#d8dee9", "#c2cad8", "#2e3440", "#4c566a", "#7b869a", "#e5e9f0") },
  contrastlight: { name: "High Contrast Light", accent: "#0047ff", ...light("#ffffff", "#ffffff", "#ffffff", "#f2f2f2", "#e6e6e6", "#6b6b6b", "#3d3d3d", "#000000", "#1a1a1a", "#404040", "#f2f2f2") },
  // Pebble's own themes: soft graphite (or warm paper), round pills, the AFH orange
  pebble: { name: "Pebble", accent: "#ff7a3d", accent0: "#ffb11f", accent2: "#ff3d8a", ...dark("#0b0b0d", "#0b0b0d", "#16161a", "#1c1c21", "#26262c", "#1f1f24", "#2a2a31", "#f4f3f6", "#b8b7c0", "#7a7984", "#060607") },
  "pebble-day": { name: "Pebble Day", accent: "#f0561d", accent0: "#ff9d1f", accent2: "#e8366f", ...light("#f4f3f1", "#f4f3f1", "#ffffff", "#ebeae6", "#dedcd8", "#e4e3df", "#d6d5d0", "#18171c", "#55545c", "#8f8e96", "#ecebe7") },
  // Onyx's own themes: a near-black card on a slightly lighter shell (or white on off-white), one quiet blue, the rest monochrome
  onyx: { name: "Onyx", accent: "#2f71e3", accent0: "#2f71e3", accent2: "#2f71e3", ...dark("#070708", "#111114", "#131317", "#15151a", "#1f1f24", "#1b1b1c", "#272728", "#ffffff", "#bcbdc6", "#87888f", "#0d0d11") },
  "onyx-day": { name: "Onyx Day", accent: "#2b6fd9", accent0: "#2b6fd9", accent2: "#2b6fd9", ...light("#ffffff", "#f3f3f5", "#ffffff", "#f6f6f8", "#ececef", "#e9e9ec", "#dcdce1", "#0a0a0c", "#3a3a41", "#6b6b74", "#f6f6f8") },
  // AFH One's own themes: the phone app's greys, your accent (ember by default), and the logo's strand colours at the two ends
  one: { name: "AFH One", accent: "#ff6a45", accent0: "#ffb11f", accent2: "#ff3d8a", ...dark("#121215", "#0a0a0c", "#19191d", "#1e1e23", "#26262c", "#222226", "#2f2f36", "#f4f4f6", "#a6a6b1", "#73737f", "#0c0c0e") },
  "one-day": { name: "AFH One Day", accent: "#e8482a", accent0: "#ff9d1f", accent2: "#e8366f", ...light("#ffffff", "#f4f4f1", "#ffffff", "#f4f4f1", "#eaeae6", "#e6e6e2", "#d9d9d4", "#161618", "#5c5c64", "#8e8e97", "#f6f6f3") },
};

/** The signature themes, listed first in Settings. */
export const SIGNATURE = ["obsidian", "espresso", "fjord", "mulberry", "moss", "dusk", "linen", "cloud", "ink"];

/** How the screen changes when the theme does. */
export const THEME_TRANSITIONS = [["circle", "Circle"], ["diamond", "Diamond"], ["wipe", "Wipe"], ["fade", "Fade"], ["blur", "Blur"], ["none", "None"]];
/** How new messages arrive. */
export const MESSAGE_ANIMS = [["rise", "Rise"], ["fade", "Fade"], ["slide", "Slide"], ["pop", "Pop"], ["blur", "Focus"], ["none", "None"]];

/** Run `apply` (which changes the colors) with the chosen screen effect, spreading from `origin`. */
export function themeTransition(ui, apply, origin) {
  const style = ui.themeTransition || "circle";
  if (!document.startViewTransition || ui.animations === false || style === "none" || matchMedia("(prefers-reduced-motion: reduce)").matches) {
    apply();
    return;
  }
  const root = document.documentElement;
  const r = origin?.getBoundingClientRect?.();
  const x = r ? r.left + r.width / 2 : innerWidth / 2, y = r ? r.top + r.height / 2 : innerHeight / 2;
  const reach = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  root.style.setProperty("--vt-x", `${x}px`);
  root.style.setProperty("--vt-y", `${y}px`);
  root.style.setProperty("--vt-r", `${reach}px`);
  root.style.setProperty("--vt-d", `${reach * 1.45}px`);
  root.dataset.vt = style;
  root.dataset.vtDir = x > innerWidth / 2 ? "rtl" : "ltr";
  const t = document.startViewTransition(apply);
  t.finished.finally(() => { delete root.dataset.vt; delete root.dataset.vtDir; });
}

const hex = (c) => c.replace("#", "").match(/.{2}/g).map((x) => parseInt(x, 16) / 255);
export function luminance(color) {
  try {
    const [r, g, b] = hex(color).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  } catch {
    return 0;
  }
}

/** The palette in effect for these settings (honours "follow system"). */
export function resolveTheme(ui) {
  const systemDark = matchMedia("(prefers-color-scheme: dark)").matches;
  const wantDark = ui.theme === "dark" ? true : ui.theme === "light" ? false : systemDark;
  if (ui.preset === "custom") {
    const bg = ui.bg || "#0e0d0d";
    const isDark = luminance(bg) <= 0.4;
    return { custom: true, bg, text: ui.text || (isDark ? "#f2efec" : "#1b1715"), accent: ui.accent || "#ff6a2a", dark: isDark };
  }
  let p = PRESETS[ui.preset] || PRESETS.sunset;
  if (p.dark !== wantDark) {
    // The other mode uses your favourite theme of that mode (remembered when you pick one).
    const fav = PRESETS[wantDark ? ui.darkPreset : ui.lightPreset];
    const own = INTERFACE_LOOKS[ui.interface] || INTERFACE_LOOKS.studio;
    p = fav && fav.dark === wantDark ? fav : PRESETS[wantDark ? own.dark : own.light];
  }
  return { ...p, accent: ui.accentOverride && ui.accent ? ui.accent : p.accent };
}

let styleTag = null;

/** Interfaces: the layout and treatment of the whole app. Each one has its own themes and starts in
 *  its own look (light or dark); the classic themes, custom colors, light and dark work with all of them. */
export const INTERFACES = [
  { id: "one", name: "AFH One", sub: "AFH's own look, the same on Windows, the phone and the website: glass cards, a white key for the main action, your accent only where something needs you, and the logo's three colours as a thin line on whatever is working. It stands on Onyx's layout." },
  { id: "pebble", name: "Pebble", sub: "A calm chat: your message is a bubble, the model talks in full sentences, and what it did between two sentences is a row of pebbles. Tap one and it opens into a sheet. Soft and round, dark first." },
  { id: "onyx", name: "Onyx", sub: "Dense and monochrome: the conversation is a near-black card on a dark shell, set in Google Sans, with a glass message box, pill buttons and one quiet blue. Light is the same design on white." },
  { id: "studio", name: "Studio", sub: "The classic AFH layout: a sidebar of threads, a reading column and a floating composer." },
];

/** Each interface's look: the mode it starts in, its dark and light themes, and the themes made for it
 *  (shown first in Settings; other interfaces don't list them). */
export const INTERFACE_LOOKS = {
  one: { mode: "dark", dark: "one", light: "one-day", own: ["one", "one-day"] },
  pebble: { mode: "dark", dark: "pebble", light: "pebble-day", own: ["pebble", "pebble-day"] },
  onyx: { mode: "dark", dark: "onyx", light: "onyx-day", own: ["onyx", "onyx-day"] },
  studio: { mode: "dark", dark: "sunset", light: "paper", own: [], show: ["sunset", "midnight", "forest", "paper"] },
};
/** An interface that is a skin over another one's layout: html[data-ui] is the layout's, html[data-skin] its own. */
export const INTERFACE_BASE = { one: "onyx" };
const OWN = new Set(Object.values(INTERFACE_LOOKS).flatMap((l) => l.own));

/** A theme from a plugin: {id, name, accent, dark, colors: {bg, side, panel, panel2, panel3, border, border2, text, text2, text3, code}, accent0?, accent2?}. */
export function registerTheme(t, plugin) {
  if (!t?.id || !t.colors || !t.accent) throw new Error("A theme needs an id, an accent and its colors");
  if (PRESETS[t.id] && !PRESETS[t.id].plugin) throw new Error(`${t.id} is one of AFH's own themes`);
  const c = t.colors;
  PRESETS[t.id] = { name: t.name || t.id, accent: t.accent, ...(t.accent0 ? { accent0: t.accent0 } : {}), ...(t.accent2 ? { accent2: t.accent2 } : {}),
    bg: c.bg, side: c.side, panel: c.panel, panel2: c.panel2, panel3: c.panel3, border: c.border, border2: c.border2, text: c.text, text2: c.text2, text3: c.text3, code: c.code,
    dark: t.dark !== false, plugin };
}

/** An interface from a plugin: {id, name, sub, mode, dark, light}. Its CSS styles html[data-ui="<id>"]; `own` are the themes made for it. */
export function registerInterface(f, plugin, own = []) {
  if (!f?.id) throw new Error("An interface needs an id");
  if (INTERFACES.some((x) => x.id === f.id && !x.plugin)) throw new Error(`${f.id} is one of AFH's own interfaces`);
  const i = INTERFACES.findIndex((x) => x.id === f.id);
  const entry = { id: f.id, name: f.name || f.id, sub: f.sub || "", plugin };
  if (i >= 0) INTERFACES[i] = entry;
  else INTERFACES.push(entry);
  const mode = f.mode === "light" ? "light" : "dark";
  const dark = PRESETS[f.dark] ? f.dark : own.find((id) => PRESETS[id]?.dark) || "sunset";
  const light = PRESETS[f.light] ? f.light : own.find((id) => PRESETS[id] && !PRESETS[id].dark) || "paper";
  INTERFACE_LOOKS[f.id] = { mode, dark, light, own: own.filter((id) => PRESETS[id]) };
  for (const id of INTERFACE_LOOKS[f.id].own) OWN.add(id);
}
/** The themes to offer in this interface: its own, then the classic ones. */
export function themesFor(iface) {
  const own = (INTERFACE_LOOKS[iface] || INTERFACE_LOOKS.studio).own;
  return { own, classic: Object.keys(PRESETS).filter((id) => !OWN.has(id)) };
}
const LOOK_KEYS = ["theme", "preset", "darkPreset", "lightPreset", "accent", "accentOverride", "bg", "text"];
/** Text size and shape, also kept per interface. Studio was drawn for these values (they are the app's defaults),
 *  so it opens with them the first time; another interface keeps the sizes in use until it has its own. */
const SIZE_KEYS = ["font", "fontSize", "radius", "density", "bubbles", "chatWidth"];
const STUDIO_SIZES = { font: "inter", fontSize: 14, radius: 12, density: "comfortable", bubbles: "bubbles", chatWidth: 820 };
/** The look an interface starts with the first time you pick it. */
export function defaultLook(iface) {
  const l = INTERFACE_LOOKS[iface] || INTERFACE_LOOKS.studio;
  const preset = l.mode === "dark" ? l.dark : l.light, p = PRESETS[preset];
  return { theme: l.mode, preset, darkPreset: l.dark, lightPreset: l.light, accentOverride: false, accent: p.accent, bg: p.bg, text: p.text };
}
/** The settings patch that switches to another interface: the current look is kept for this interface,
 *  and the other one comes back the way you left it (or in its own default look). */
export function interfacePatch(ui, iface) {
  const from = ui.interface || "studio";
  const looks = { ...(ui.looks || {}) };
  looks[from] = Object.fromEntries([...LOOK_KEYS, ...SIZE_KEYS].map((k) => [k, ui[k]]));
  const saved = looks[iface];
  const next = saved && (saved.preset === "custom" || PRESETS[saved.preset]) ? saved : defaultLook(iface);
  const sizes = Object.fromEntries(SIZE_KEYS.map((k) => [k, saved?.[k] ?? (iface === "studio" ? STUDIO_SIZES[k] : ui[k])]).filter(([, v]) => v !== undefined));
  return { interface: iface, looks, ...next, ...sizes };
}

export function applyAppearance(ui) {
  const root = document.documentElement;
  const t = resolveTheme(ui);
  const set = (k, v) => root.style.setProperty(k, v);
  root.dataset.theme = t.dark ? "dark" : "light";
  if (t.custom) {
    root.dataset.custom = "";
    for (const k of ["--bg-side", "--panel", "--panel-2", "--panel-3", "--border", "--border-2", "--text-2", "--text-3", "--code-bg"]) root.style.removeProperty(k);
  } else {
    delete root.dataset.custom;
    set("--bg-side", t.side); set("--panel", t.panel); set("--panel-2", t.panel2); set("--panel-3", t.panel3);
    set("--border", t.border); set("--border-2", t.border2); set("--text-2", t.text2); set("--text-3", t.text3); set("--code-bg", t.code);
  }
  set("--bg", t.bg);
  set("--text", t.text);
  set("--accent", t.accent);
  set("--accent-ink", luminance(t.accent) > 0.5 ? "#111" : "#fff");
  // The accent gradient runs accent0 → accent → accent2. A theme's own ends hold while its own accent is in use;
  // any other accent gets a lighter start and an end turned a little toward violet.
  const own = !t.custom && !(ui.accentOverride && ui.accent);
  // Studio is the 1.32 look, whose two own themes ended in a softer red than they do elsewhere.
  if ((ui.interface || "studio") === "studio" && own && (t.accent === "#ff6a2a" || t.accent === "#e85a1a")) {
    t.accent0 = "#ffa21f";
    t.accent2 = `color-mix(in srgb, ${t.accent} 70%, #ff3d71)`;
  }
  set("--accent-0", own && t.accent0 ? t.accent0 : `color-mix(in oklch, ${t.accent} 80%, #fff)`);
  set("--accent-2", t.accent === "#ffffff" ? "#c9c9d2" : own && t.accent2 ? t.accent2 : `color-mix(in oklch, ${t.accent} 76%, #7a5cff)`);
  set("--fs", `${ui.fontSize || 14}px`);
  set("--radius", `${ui.radius ?? 12}px`);
  set("--radius-lg", `${(ui.radius ?? 12) + 6}px`);
  set("--anim-speed", String(ui.animSpeed || 1));
  root.dataset.density = ui.density || "comfortable";
  root.dataset.font = ui.font || "inter";
  root.dataset.bubbles = ui.bubbles || "bubbles";
  root.dataset.msgAnim = ui.msgAnim || "rise";
  root.dataset.meta = ui.showMeta ? "on" : "off";
  const iface = INTERFACES.some((x) => x.id === ui.interface) ? ui.interface : "studio";
  const base = INTERFACE_BASE[iface] || iface, skin = INTERFACE_BASE[iface] ? iface : "";
  if (root.dataset.ui !== base || (root.dataset.skin || "") !== skin) {
    const from = root.dataset.skin || root.dataset.ui || null;
    root.dataset.ui = base;
    if (skin) root.dataset.skin = skin;
    else delete root.dataset.skin;
    dispatchEvent(new CustomEvent("afh-interface", { detail: { id: iface, from } }));
  }
  document.body.classList.toggle("no-anim", ui.animations === false);
  document.body.classList.toggle("no-logo-anim", ui.logoAnim === false);
  document.body.classList.toggle("glass", ui.glass !== false);
  if (!styleTag) {
    styleTag = document.createElement("style");
    styleTag.id = "custom-css";
    document.head.append(styleTag);
  }
  styleTag.textContent = ui.customCss || "";
  return t;
}
