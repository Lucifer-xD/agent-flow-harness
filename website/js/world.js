// The home as a place: a desk at night, seen up close. On it, the AFH mark is three glossy cables lying between six
// lit dots; behind it the real app glows on a monitor, in front a keyboard types by itself, to the left a button waits
// for your "Allow", to the right your phone. Scrolling is a camera move across the desk, and it ends straight above,
// where the cables read as the logo. Inner pages show one corner of the same desk as their banner.
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { Reflector } from "three/addons/objects/Reflector.js";

// The logo (viewBox 240×140), the same paths as the 2D mark: each strand is two cubic segments.
const STRANDS = [
  { p: [[46, 28], [104, 28], [108, 74], [134, 74], [160, 74], [164, 28], [194, 28]], c: ["#ffb11f", "#ff7a3d"], lift: 0.24 },
  { p: [[46, 70], [92, 70], [98, 58], [120, 60], [150, 63], [152, 82], [194, 70]], c: ["#ff7747", "#ff4a68"], lift: 0.02 },
  { p: [[46, 112], [108, 112], [116, 66], [146, 66], [172, 66], [170, 112], [194, 112]], c: ["#ff3d8a", "#e0169a"], lift: -0.2 },
];
const K = 1 / 25, R = 7 * K, DOT = 15 * K, DOT_Y = DOT;     // logo units → desk units; the stroke and the dots to scale
const NIGHT = new THREE.Color("#0b0810");
const canvas = document.getElementById("world");
const mobile = matchMedia("(max-width: 760px)").matches, reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), smooth = (t) => { t = clamp(t); return t * t * (3 - 2 * t); }, lerp = (a, b, t) => a + (b - a) * t;
const bell = (p, a, b, e = 0.05) => smooth((p - a) / e) * (1 - smooth((p - b) / e));

// Without WebGL the page is still a page: the words lay themselves out one under another (html.no3d in world.css).
let renderer;
try { renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: "high-performance" }); }
catch (e) { document.documentElement.classList.add("no3d"); throw e; }
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.08;
const scene = new THREE.Scene(); scene.background = NIGHT; scene.fog = new THREE.Fog(NIGHT, 22, 58);
const pm = new THREE.PMREMGenerator(renderer); scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture; pm.dispose();
const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 200); camera.layers.enable(1);
const target0 = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: mobile ? 2 : 4 });
const composer = new EffectComposer(renderer, target0), bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.42, 0.6, 0.95);
composer.addPass(new RenderPass(scene, camera)); composer.addPass(bloom); composer.addPass(new OutputPass());

// ---- small makers
const gloss = (color, o = {}) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.28, metalness: 0, clearcoat: 1, clearcoatRoughness: 0.12, envMapIntensity: 0.9, ...o });
const vivid = (color, k = 0.5, o = {}) => gloss(color, { emissive: color, emissiveIntensity: k, envMapIntensity: 0.5, ...o });
const dark = (o = {}) => gloss("#17131d", { roughness: 0.2, envMapIntensity: 1.15, ...o });
const metal = (color = "#8d8a96") => new THREE.MeshStandardMaterial({ color, roughness: 0.3, metalness: 1, envMapIntensity: 1.2 });
const slab = (w, h, d, r, mat) => new THREE.Mesh(new RoundedBoxGeometry(w, h, d, 5, r), mat);
const paint = (w, h, draw) => { const c = document.createElement("canvas"); c.width = w; c.height = h; draw(c.getContext("2d"), w, h); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t; };
const picture = (url) => { const t = new THREE.TextureLoader().load(url); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t; };
const glowTex = paint(128, 128, (c) => { const g = c.createRadialGradient(64, 64, 0, 64, 64, 64); g.addColorStop(0, "rgba(255,255,255,1)"); g.addColorStop(0.25, "rgba(255,255,255,.42)"); g.addColorStop(1, "rgba(255,255,255,0)"); c.fillStyle = g; c.fillRect(0, 0, 128, 128); });
const glow = (color, size, opacity) => { const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex, color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false, fog: false })); s.scale.setScalar(size); return s; };
const screen = (w, h, map) => new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map, toneMapped: false }));
const SANS = '"Geist", system-ui, sans-serif', MONO = '"Geist Mono", ui-monospace, Consolas, monospace';

// ---- the desk, and the light behind it
const desk = slab(30, 0.5, 17, 0.22, gloss("#14101b", { roughness: 0.16, clearcoatRoughness: 0.06, envMapIntensity: 0.55 })); desk.position.set(0, -0.25, 0.5); scene.add(desk);
// the desk top is black glass: it shows everything standing on it again, softly
const glass = new Reflector(new THREE.PlaneGeometry(29.5, 16.5), { clipBias: 0.002, textureWidth: 1024, textureHeight: 640, color: "#0d0a13", multisample: 0 });
glass.material.fragmentShader = `uniform vec3 color; uniform sampler2D tDiffuse; varying vec4 vUv;
void main() { vec2 uv = vUv.xy / vUv.w; vec3 c = texture2D(tDiffuse, uv).rgb * 0.36; float r = 0.0045;
  c += (texture2D(tDiffuse, uv + vec2(r, 0.)).rgb + texture2D(tDiffuse, uv - vec2(r, 0.)).rgb + texture2D(tDiffuse, uv + vec2(0., r * 1.7)).rgb + texture2D(tDiffuse, uv - vec2(0., r * 1.7)).rgb) * 0.16;
  gl_FragColor = vec4(color + min(c, vec3(1.6)) * 0.7, 1.0); }`;
glass.rotation.x = -Math.PI / 2; glass.position.set(0, 0.004, 0.5); scene.add(glass);
for (const [c, x, y, s, o] of [["#ff5a3c", 1, 5, 44, 0.34], ["#e0169a", -12, 3, 34, 0.24], ["#ffb11f", 13, 2, 30, 0.2]]) { const g = glow(c, s, o); g.position.set(x, y, -22); scene.add(g); }
// what the mark and the screen throw on the desk: their own light, blurred, laid on the wood
const bezier = (s, t) => { const i = t < 0.5 ? 0 : 3, u = t < 0.5 ? t * 2 : (t - 0.5) * 2, v = 1 - u, P = s.p; return [v * v * v * P[i][0] + 3 * v * v * u * P[i + 1][0] + 3 * v * u * u * P[i + 2][0] + u * u * u * P[i + 3][0], v * v * v * P[i][1] + 3 * v * v * u * P[i + 1][1] + 3 * v * u * u * P[i + 2][1] + u * u * u * P[i + 3][1]]; };
const spill = new THREE.Mesh(new THREE.PlaneGeometry(240 * K * 1.6, 140 * K * 1.6), new THREE.MeshBasicMaterial({ transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.5, map: paint(512, 300, (c, w, h) => {
  c.filter = "blur(16px)"; c.lineCap = "round"; c.translate(w / 2, h / 2); c.scale(w / 240 / 1.6, w / 240 / 1.6); c.translate(-120, -70);
  for (const s of STRANDS) { const g = c.createLinearGradient(46, 0, 194, 0); g.addColorStop(0, s.c[0]); g.addColorStop(1, s.c[1]); c.strokeStyle = g; c.lineWidth = 20; c.beginPath(); for (let i = 0; i <= 60; i++) { const [x, y] = bezier(s, i / 60); i ? c.lineTo(x, y) : c.moveTo(x, y); } c.stroke(); }
}) }));
spill.rotation.x = -Math.PI / 2; spill.position.y = 0.012; scene.add(spill);
const pool = new THREE.Mesh(new THREE.PlaneGeometry(11, 5.5), new THREE.MeshBasicMaterial({ map: glowTex, color: "#7f8cff", transparent: true, opacity: 0.13, blending: THREE.AdditiveBlending, depthWrite: false }));
pool.rotation.x = -Math.PI / 2; pool.position.set(0, 0.011, -2.6); scene.add(pool);

// ---- the mark: three cables between six dots, lying on the desk
class Strand extends THREE.Curve { constructor(s) { super(); this.s = s; } getPoint(t, o = new THREE.Vector3()) { const [x, y] = bezier(this.s, t); return o.set((x - 120) * K, DOT_Y + this.s.lift * Math.sin(Math.PI * t), (y - 70) * K); } }
const mark = new THREE.Group(); scene.add(mark);
const dots = [], packets = [], ca = new THREE.Color(), cb = new THREE.Color(), cc = new THREE.Color();
const strands = STRANDS.map((s, k) => {
  const curve = new Strand(s), geo = new THREE.TubeGeometry(curve, 200, R, 18, false), uv = geo.attributes.uv, col = new Float32Array(uv.count * 3);
  ca.set(s.c[0]); cb.set(s.c[1]); for (let i = 0; i < uv.count; i++) { cc.copy(ca).lerp(cb, uv.getX(i)); col[i * 3] = cc.r; col[i * 3 + 1] = cc.g; col[i * 3 + 2] = cc.b; }
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const mat = new THREE.MeshPhysicalMaterial({ vertexColors: true, roughness: 0.2, clearcoat: 1, clearcoatRoughness: 0.05, envMapIntensity: 0.45 });
  mat.onBeforeCompile = (sh) => { sh.fragmentShader = sh.fragmentShader.replace("#include <emissivemap_fragment>", "#include <emissivemap_fragment>\n totalEmissiveRadiance += diffuseColor.rgb * 0.2;"); };
  mark.add(new THREE.Mesh(geo, mat));
  [0, 1].forEach((side) => {
    const m = vivid(s.c[side], 0.36), sphere = new THREE.Mesh(new THREE.SphereGeometry(DOT, 48, 32), m), halo = glow(s.c[side], DOT * 6, 0.14);
    sphere.position.copy(curve.getPoint(side)); halo.position.copy(sphere.position); mark.add(sphere, halo); dots.push({ sphere, halo, mat: m, k, side });
  });
  const head = new THREE.Mesh(new THREE.SphereGeometry(R * 0.62, 16, 12), new THREE.MeshBasicMaterial({ color: "#fff7ec" })); head.add(glow(s.c[1], R * 9, 0.9)); mark.add(head); packets.push({ head, curve, k, boost: 0 });
  return curve;
});

// ---- the monitor, with the real window on it, and a file being written beside it
const monitor = new THREE.Group(); monitor.position.set(0, 0, -4.4); monitor.rotation.x = -0.05; scene.add(monitor);
{ const base = new THREE.Mesh(new THREE.CylinderGeometry(1.25, 1.32, 0.09, 56), metal("#57535f")); base.position.y = 0.045;
  const neck = slab(0.34, 1.5, 0.14, 0.06, metal("#57535f")); neck.position.set(0, 0.8, -0.12);
  const panel = slab(7.62, 3.92, 0.17, 0.08, dark()); panel.position.y = 3.3;
  const scr = screen(7.36, 7.36 * 773 / 1568, picture("/assets/shot-one.webp")); scr.position.set(0, 3.3, 0.09);
  monitor.add(base, neck, panel, scr); monitor.traverse((o) => o.layers.set(1)); }     // layer 1: seen by the camera, left out of the glass (a dark slab mirrored reads as a ghost)
const CODE = [["#ff7a3d", "export function "], ["#7ab7ff", "book"], ["#d9d4cc", "(slot, patient) {\n"], ["#ff7a3d", "  if "], ["#d9d4cc", "(!slot.free) "], ["#ff7a3d", "return "], ["#3fcf8e", '"taken"'], ["#d9d4cc", ";\n  slot.free = "], ["#ff4a68", "false"], ["#d9d4cc", ";\n  "], ["#7ab7ff", "notify"], ["#d9d4cc", "(patient, slot.time);\n"], ["#ff7a3d", "  return "], ["#7ab7ff", "confirm"], ["#d9d4cc", "(patient);\n}"]];
const codeN = CODE.reduce((n, x) => n + x[1].length, 0);
const file = new THREE.Group(); file.position.set(5.2, 2.5, -3.2); file.rotation.y = -0.5; scene.add(file);
const fileCv = document.createElement("canvas"); fileCv.width = 640; fileCv.height = 400; const fileTex = new THREE.CanvasTexture(fileCv); fileTex.colorSpace = THREE.SRGBColorSpace; fileTex.anisotropy = 8;
{ const body = slab(3.0, 1.92, 0.1, 0.07, dark()), scr = screen(2.86, 1.79, fileTex); scr.position.z = 0.052; file.add(body, scr); file.traverse((o) => o.layers.set(1)); }
let fileShown = -1;
function drawFile(t) {
  const n = Math.min(codeN, Math.floor((t % 8.5) * 30)); if (n === fileShown) return; fileShown = n;
  const c = fileCv.getContext("2d"); c.fillStyle = "#0c0b10"; c.fillRect(0, 0, 640, 400); c.fillStyle = "#16141c"; c.fillRect(0, 0, 640, 54);
  c.font = `600 20px ${MONO}`; c.fillStyle = "#a39da8"; c.fillText("booking.js", 22, 35); c.fillStyle = "#ff4a68"; c.beginPath(); c.arc(548, 28, 6, 0, 7); c.fill(); c.fillStyle = "#ff9aa8"; c.fillText("LIVE", 562, 35);
  c.font = `500 23px ${MONO}`; let x = 60, y = 102, left = n, row = 1; const gut = () => { c.fillStyle = "#4d4955"; c.fillText(String(row), 18, y); c.fillStyle = "#3fcf8e"; c.fillRect(46, y - 21, 4, 28); }; gut();
  for (const [col, s] of CODE) { for (const ch of s) { if (left-- <= 0) break; if (ch === "\n") { y += 37; x = 60; row++; gut(); continue; } c.fillStyle = col; c.fillText(ch, x, y); x += 13.9; } if (left <= 0) break; }
  if (n < codeN) { c.fillStyle = "#fff"; c.fillRect(x + 2, y - 20, 9, 26); } fileTex.needsUpdate = true;
}

// ---- the keyboard, typing by itself, and what it is typing
const kb = new THREE.Group(); kb.position.set(0, 0, 4.5); scene.add(kb);
const COLS = 14, ROWS = 4, PITCH = 0.44, keyGeo = new RoundedBoxGeometry(0.37, 0.15, 0.37, 3, 0.05);
const keys = new THREE.InstancedMesh(keyGeo, gloss("#ffffff", { roughness: 0.34 }), COLS * ROWS), press = new Float32Array(COLS * ROWS), M4 = new THREE.Matrix4();
{ const plate = slab(COLS * PITCH + 0.34, 0.2, (ROWS + 1) * PITCH + 0.34, 0.1, dark({ roughness: 0.3 })); plate.position.set(0, 0.1, PITCH / 2); kb.add(plate);
  const tint = { 0: "#ffb11f", 13: "#ff4a68", 41: "#ff3d8a" };
  for (let i = 0; i < COLS * ROWS; i++) keys.setColorAt(i, cc.set(tint[i] || (i % COLS === 0 || i % COLS === COLS - 1 ? "#2a2533" : "#211d29")));
  kb.add(keys);
  const under = new THREE.Mesh(new THREE.PlaneGeometry(COLS * PITCH + 0.06, ROWS * PITCH + 0.06), new THREE.MeshBasicMaterial({ map: paint(64, 8, (c) => { const g = c.createLinearGradient(0, 0, 64, 0); g.addColorStop(0, "#ffb11f"); g.addColorStop(0.5, "#ff4a68"); g.addColorStop(1, "#e0169a"); c.fillStyle = g; c.fillRect(0, 0, 64, 8); }) }));
  under.rotation.x = -Math.PI / 2; under.position.set(0, 0.204, 0); under.material.color.setScalar(1.5); kb.add(under); kb.userData.under = under;
  const space = slab(PITCH * 6.4, 0.15, 0.37, 0.05, gloss("#211d29", { roughness: 0.34 })); space.position.set(0, 0.275, ROWS * PITCH - PITCH * 1.5 + PITCH / 2 + 0.66); kb.add(space); kb.userData.space = space; }
const keyAt = (i, d) => M4.makeTranslation((i % COLS - (COLS - 1) / 2) * PITCH, 0.275 - d * 0.07, (Math.floor(i / COLS) - (ROWS - 1) / 2) * PITCH - PITCH / 2 + 0.22);
for (let i = 0; i < COLS * ROWS; i++) keys.setMatrixAt(i, keyAt(i, 0));
const ASKS = ["Build a booking page for my clinic", "Fix the login bug and run the tests", "Make the menu work on phones"];
const bubble = new THREE.Group(); bubble.position.set(0, 1.55, 4.15); bubble.rotation.x = -0.32; scene.add(bubble);
const askCv = document.createElement("canvas"); askCv.width = 1024; askCv.height = 200; const askTex = new THREE.CanvasTexture(askCv); askTex.colorSpace = THREE.SRGBColorSpace; askTex.anisotropy = 8;
{ const body = slab(4.6, 0.92, 0.09, 0.3, dark()), scr = new THREE.Mesh(new THREE.PlaneGeometry(4.5, 0.88), new THREE.MeshBasicMaterial({ map: askTex, transparent: true, toneMapped: false })); scr.position.z = 0.05; bubble.add(body, scr); bubble.traverse((o) => o.layers.set(1)); }
let askShown = "";
function drawAsk(t) {
  const cyc = t % 6.4, which = ASKS[Math.floor(t / 6.4) % ASKS.length], n = Math.min(which.length, Math.floor(cyc * 11)), s = which.slice(0, n), key = s + (Math.floor(t * 2.4) % 2); if (key === askShown) return false; const typed = s.length !== askShown.length - 1; askShown = key;
  const c = askCv.getContext("2d"); c.clearRect(0, 0, 1024, 200); const g = c.createLinearGradient(40, 0, 130, 0); g.addColorStop(0, "#ffb11f"); g.addColorStop(0.5, "#ff4a68"); g.addColorStop(1, "#e0169a");
  c.fillStyle = g; c.beginPath(); c.arc(86, 100, 30, 0, 7); c.fill(); c.strokeStyle = "#14090a"; c.lineWidth = 7; c.lineCap = "round"; c.beginPath(); c.moveTo(86, 114); c.lineTo(86, 86); c.moveTo(74, 97); c.lineTo(86, 85); c.lineTo(98, 97); c.stroke();
  c.font = `500 46px ${SANS}`; c.fillStyle = "#f6f3f0"; c.fillText(s, 146, 116); if (key.endsWith("0") || n < which.length) { c.fillStyle = "#ffb11f"; c.fillRect(152 + c.measureText(s).width, 78, 5, 50); }
  askTex.needsUpdate = true; return typed && n > 0 && n < which.length;
}

// ---- the button: it waits for you
const button = new THREE.Group(); button.position.set(-6.1, 0, 0.9); scene.add(button);
const ringMat = new THREE.MeshBasicMaterial({ color: "#ffb11f" }), domeMat = vivid("#ff4a68", 0.4), dome = new THREE.Mesh(new THREE.SphereGeometry(0.74, 48, 28, 0, Math.PI * 2, 0, Math.PI / 2), domeMat), btnHalo = glow("#ff6a3d", 6, 0.3);
{ const puck = new THREE.Mesh(new THREE.CylinderGeometry(1.08, 1.16, 0.3, 64), dark()); puck.position.y = 0.15;
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.9, 0.035, 10, 80), ringMat); ring.rotation.x = Math.PI / 2; ring.position.y = 0.305;
  dome.scale.y = 0.62; dome.position.y = 0.3; btnHalo.position.y = 0.6; button.add(puck, ring, dome, btnHalo); }
const btn = { down: 0, flash: 0, shake: 0, ok: 0 };
document.getElementById("oh-yes")?.addEventListener("click", () => { btn.down = 1; btn.flash = 1; btn.ok = 1; packets.forEach((p) => (p.boost = 1)); });
document.getElementById("oh-no")?.addEventListener("click", () => { btn.shake = 1; btn.ok = 0; });

// ---- your phone, and the models (they rise out of the mark's own dots)
const phone = new THREE.Group(); phone.position.set(6.2, 0, 1.5); phone.rotation.y = -0.55; scene.add(phone);
{ const wedge = slab(1.3, 0.5, 0.9, 0.12, dark()); wedge.position.set(0, 0.25, -0.2);
  const body = slab(1.14, 2.34, 0.1, 0.1, dark()), scr = screen(1.04, 2.24, picture("/assets/phone-notify.webp")); scr.position.z = 0.052;
  const tilt = new THREE.Group(); tilt.add(body, scr); tilt.position.set(0, 1.26, 0.16); tilt.rotation.x = -0.36; phone.add(wedge, tilt); }
const plate = (text, color) => { const s = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthWrite: false, toneMapped: false, map: paint(360, 96, (c) => { c.fillStyle = "rgba(14,11,19,.96)"; c.beginPath(); c.roundRect(2, 2, 356, 92, 46); c.fill(); c.strokeStyle = "rgba(255,255,255,.18)"; c.lineWidth = 2; c.stroke(); c.fillStyle = color; c.beginPath(); c.arc(48, 48, 11, 0, 7); c.fill(); c.font = `600 38px ${SANS}`; c.fillStyle = "#fff"; c.fillText(text, 76, 61); }) })); s.scale.set(1.5, 0.4, 1); return s; };
const NAMES = ["ChatGPT", "Gemini", "Claude"];
const models = NAMES.map((name, k) => {
  const g = new THREE.Group(), c = STRANDS[k].c[0], home = strands[k].getPoint(0), h = 2.5 - k * 0.55;
  const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.022, 1, 10), new THREE.MeshBasicMaterial({ color: c })); stem.scale.y = h - DOT; stem.position.y = DOT + (h - DOT) / 2;
  const tip = new THREE.Mesh(new THREE.SphereGeometry(0.075, 16, 12), new THREE.MeshBasicMaterial({ color: "#fff7ec" })); tip.position.y = h;
  const tag = plate(name, c); tag.scale.set(1.86, 0.5, 1); tag.position.y = h + 0.36;
  g.add(stem, tip, tag); g.traverse((o) => o.layers.set(1)); g.position.set(home.x, 0, home.z); scene.add(g); return { g, tag, k };
});
function relabel() { fileShown = -1; askShown = ""; models.forEach((m) => { const t = plate(NAMES[m.k], STRANDS[m.k].c[0]); m.tag.material.map.dispose(); m.tag.material.map = t.material.map; }); }
document.fonts?.ready.then(() => { relabel(); resize(); });

// ---- lights
scene.add(new THREE.HemisphereLight(0x9aa0c8, 0x120a10, 0.5));
const key = new THREE.DirectionalLight(0xffe9d2, 1.25); key.position.set(-5, 9, 7); scene.add(key);
const rim = new THREE.DirectionalLight(0xff4a78, 1.3); rim.position.set(7, 3, -8); scene.add(rim);
const lamp = new THREE.PointLight(0xa9b4ff, 26, 16, 2); lamp.position.set(0, 3.2, -2.6); scene.add(lamp);

// ---- the move: where the camera stands for each part of the story (and on a tall screen), and where the subject sits
const KEYS = [
  { t: 0, pos: [-4.2, 6.3, 14.6], look: [-1.5, 1.7, -1.2], shift: [0.21, 0], tpos: [5.2, 7.4, 19], tlook: [0, 1.6, -0.6], tshift: [0, 0.2] },
  { t: 0.28, pos: [3.9, 2.5, 9.4], look: [0, 0.75, 4.05], shift: [0.23, 0.02], tpos: [3.2, 4.6, 13.6], tlook: [0, 0.8, 4], tshift: [0, 0.22] },
  { t: 0.485, pos: [4.8, 3.4, 7.8], look: [2.5, 2.9, -4.0], shift: [0.2, 0], tpos: [0.6, 5.2, 14.4], tlook: [0.2, 2.6, -4.2], tshift: [0, 0.2] },
  { t: 0.685, pos: [-5.2, 3.2, 7.8], look: [-6.4, 0.5, 0.9], shift: [-0.2, 0.02], tpos: [-4.4, 3.6, 9.2], tlook: [-6.1, 0.6, 0.9], tshift: [0, 0.22] },
  { t: 0.85, pos: [-8.2, 3.6, 7.8], look: [-1.6, 1.3, -0.4], shift: [0.2, 0], tpos: [-9.6, 6.2, 12.6], tlook: [-2.6, 1.7, -0.2], tshift: [0, 0.22] },
  { t: 1, pos: [0, 12.2, 0.02], look: [0, 0, 0], shift: [0, 0.13], tpos: [0, 21, 0.02], tlook: [0, 0, 0], tshift: [0, 0.16] },
];
const VIEWS = {
  features: [[4.8, 3.5, 5.6], [0.4, 2.7, -3.8]], docs: [[-5.6, 2.7, 9.8], [-3.4, 0.6, 4.1]], download: [[3.6, 6.4, 7.6], [0, 0.4, 0]], changelog: [[-8.6, 4.3, 9.8], [0, 1.5, -1]],
  models: [[-8.2, 3.6, 7.8], [-1.6, 1.3, -0.4]], plugins: [[-2.4, 2.5, 6.2], [-6.1, 0.6, 0.9]], cli: [[2.5, 2.6, 10], [-3.4, 0.4, 4.2]], api: [[8.8, 2.5, 5.2], [4.4, 1.2, 0.6]], lost: [[0, 10.5, 23], [0, 9, 0]],
};
const caps = [...document.querySelectorAll(".w-cap")].map((el) => ({ el, a: +el.dataset.a, b: +el.dataset.b }));
const rail = document.getElementById("rail"), count = document.getElementById("count"), hint = document.getElementById("hint");
const sec = document.getElementById("world-sec") || document.querySelector(".world.w-banner"), banner = sec.classList.contains("w-banner");
const view = VIEWS[sec.dataset.view] || VIEWS.changelog;
let target = 0, prog = 0, px = 0, py = 0, tx = 0, ty = 0, W = 1, H = 1, tall = false;
const readScroll = () => { if (banner) return; const max = sec.offsetHeight - innerHeight; target = max > 0 ? clamp(-sec.getBoundingClientRect().top / max) : 0; };
addEventListener("scroll", readScroll, { passive: true });
addEventListener("pointermove", (e) => { tx = e.clientX / innerWidth - 0.5; ty = e.clientY / innerHeight - 0.5; }, { passive: true });
function resize() {
  W = canvas.clientWidth || innerWidth; H = canvas.clientHeight || innerHeight; tall = W / H < 0.9;
  renderer.setSize(W, H, false); composer.setSize(W, H); camera.aspect = W / H; camera.fov = tall ? 48 : 36; camera.updateProjectionMatrix(); readScroll();
  caps.forEach((c) => (c.top = c.el.offsetTop / H));
}
addEventListener("resize", resize);
const A = new THREE.Vector3(), B = new THREE.Vector3(), look = new THREE.Vector3(), up = new THREE.Vector3(), UP_Y = new THREE.Vector3(0, 1, 0), UP_TOP = new THREE.Vector3(0, 0, -1), away = new THREE.Vector3();
const pick = (k, f) => KEYS[k][(tall ? "t" : "") + f];
let shiftX = 0, shiftY = 0, free = 0.5, chapterNow = 0;
function pose(p) {
  let i = 1; while (i < KEYS.length - 1 && p > KEYS[i].t) i++;
  const a = KEYS[i - 1], b = KEYS[i], u = smooth(clamp(((p - a.t) / (b.t - a.t) - 0.2) / 0.6));
  camera.position.lerpVectors(A.fromArray(pick(i - 1, "pos")), B.fromArray(pick(i, "pos")), u);
  camera.position.y += Math.sin(u * Math.PI) * (i === KEYS.length - 1 ? 0 : 0.9);          // a small rise between stops, so it never skims the things on the desk
  look.lerpVectors(A.fromArray(pick(i - 1, "look")), B.fromArray(pick(i, "look")), u);
  const s0 = pick(i - 1, "shift"), s1 = pick(i, "shift"); shiftX = lerp(s0[0], s1[0], u); shiftY = lerp(s0[1], s1[1], u);
  // on a tall screen the words are a card at the bottom: the subject sits in the middle of what is left above it, and steps back when that is little
  if (tall && caps.length) {
    free += (clamp(caps[chapterNow].top ?? 0.5, 0.24, 0.7) - free) * 0.08; shiftY = 0.5 - (0.07 + free) / 2;
    camera.position.sub(look).multiplyScalar(clamp(0.43 / (free - 0.07), 1, 1.9)).add(look);
  }
}

// ---- every frame
const clock = new THREE.Clock();
let arrive = reduced ? 1 : 0, shown = -1, frames = 0, fpsT = 0, nextKey = 0, drawn = false;
const fpsEl = new URLSearchParams(location.search).has("fps") ? document.body.appendChild(Object.assign(document.createElement("div"), { style: "position:fixed;right:12px;top:80px;z-index:20;font:12px ui-monospace,monospace;color:#9f9" })) : null;
function frame() {
  const dt = Math.min(0.05, clock.getDelta()), t = clock.elapsedTime;
  // below the tour nothing is drawn: the rest of the page costs no GPU time
  if (sec.getBoundingClientRect().bottom < -40) { requestAnimationFrame(frame); return; }
  prog += (target - prog) * (reduced ? 1 : 1 - Math.exp(-dt * 4.2));
  px += (tx - px) * 0.06; py += (ty - py) * 0.06; arrive = reduced ? 1 : Math.min(1, arrive + dt * 0.6);

  if (banner) {
    const s = clamp(-sec.getBoundingClientRect().top / Math.max(1, sec.offsetHeight)), drift = Math.sin(t * 0.07) * 0.5;
    look.fromArray(view[1]); camera.position.fromArray(view[0]); away.subVectors(camera.position, look).multiplyScalar((tall ? 0.55 : 0) + s * 0.2); camera.position.add(away);
    camera.position.x += drift; camera.position.y += s * 1.2; shiftX = tall ? 0 : 0.16; shiftY = tall ? 0.2 : 0.08;
  } else pose(prog);
  if (arrive < 1) { const e = 1 - Math.pow(1 - arrive, 3); away.subVectors(camera.position, look).multiplyScalar(0.2 * (1 - e)); camera.position.add(away); camera.position.y += 1.2 * (1 - e); }
  const top = banner ? 0 : smooth((prog - 0.88) / 0.1), sway = 1 - top;
  camera.position.x += (Math.sin(t * 0.21) * 0.07 + px * 0.5) * sway; camera.position.y += (Math.sin(t * 0.17 + 1.3) * 0.04 - py * 0.25) * sway;
  up.copy(UP_Y).lerp(UP_TOP, top).normalize(); camera.up.copy(up); camera.lookAt(look);
  camera.setViewOffset(W, H, -shiftX * W, shiftY * H, W, H);

  // the mark: light runs along each cable, and the dot it reaches answers
  for (const p of packets) {
    p.boost = Math.max(0, p.boost - dt * 0.5); const head = (t * (0.11 + p.boost * 0.5) + p.k / 3) % 1; p.pos = head;
    p.curve.getPoint(head, p.head.position); p.head.position.y += R * 0.72; p.head.scale.setScalar((1 + p.boost) * Math.min(1, head * 12, (1 - head) * 12) * (1 - top * 0.6));
  }
  for (const d of dots) { const h = packets[d.k].pos, near = d.side ? 1 - h : h, pulse = Math.exp(-near * near * 90); d.mat.emissiveIntensity = 0.22 + pulse * 0.9 + btn.flash * 0.8; d.sphere.scale.setScalar(1 + pulse * 0.05); d.halo.material.opacity = (0.1 + pulse * 0.34) * (1 - top * 0.6); }
  spill.material.opacity = 0.3 + btn.flash * 0.4 + Math.sin(t * 0.9) * 0.04;

  // the keyboard and its sentence
  const typing = banner ? (sec.dataset.view === "docs" || sec.dataset.view === "cli" ? 1 : 0) : bell(prog, 0.1, 0.42, 0.08);
  bubble.scale.setScalar(Math.max(0.001, banner ? typing : bell(prog, 0.17, 0.4)));
  bubble.position.y = 1.55 + Math.sin(t * 1.2) * 0.04;
  if (bubble.scale.x > 0.01 && drawAsk(t) && !reduced) { const i = Math.floor(Math.random() * COLS * ROWS); press[i] = 1; }
  else if (!reduced && t > nextKey && (typing > 0.05 || prog < 0.1)) { nextKey = t + 0.35 + Math.random() * 0.9; press[Math.floor(Math.random() * COLS * ROWS)] = 1; }
  let moved = false; for (let i = 0; i < press.length; i++) if (press[i] > 0) { press[i] = Math.max(0, press[i] - dt * 7); keys.setMatrixAt(i, keyAt(i, Math.sin(press[i] * Math.PI))); moved = true; }
  if (moved) keys.instanceMatrix.needsUpdate = true;

  // the file being written
  const writing = banner ? (sec.dataset.view === "features" ? 1 : 0) : bell(prog, 0.34, 0.6); file.scale.setScalar(Math.max(0.001, writing));
  if (writing > 0.01) { drawFile(t); file.position.y = 2.5 + Math.sin(t * 0.9) * 0.05; }

  // the button
  btn.down = Math.max(0, btn.down - dt * 2.4); btn.flash = Math.max(0, btn.flash - dt * 0.9); btn.shake = Math.max(0, btn.shake - dt * 2);
  const wait = 0.5 + 0.5 * Math.sin(t * 3.2), here = banner ? (sec.dataset.view === "plugins" ? 1 : 0) : bell(prog, 0.55, 0.8, 0.07);
  button.visible = here > 0.002; button.scale.setScalar(Math.max(0.001, here));          // it comes up out of the desk when its moment comes
  dome.position.y = 0.3 - Math.sin(btn.down * Math.PI) * 0.16; button.position.x = -6.1 + Math.sin(btn.shake * 22) * 0.07 * btn.shake;
  domeMat.emissiveIntensity = 0.32 + wait * 0.3 + btn.flash * 1.6; btnHalo.material.opacity = 0.2 + wait * 0.16 + btn.flash * 0.6;
  ringMat.color.set(btn.ok ? "#ffffff" : "#ffb11f").multiplyScalar(0.55 + wait * 0.45 + btn.flash);

  // the models
  const rise = banner ? (sec.dataset.view === "models" ? 1 : 0) : bell(prog, 0.76, 0.92, 0.06);
  for (const m of models) {
    const r = smooth(clamp(rise * 1.5 - m.k * 0.22)); m.g.visible = r > 0.002; if (!m.g.visible) continue;
    m.g.scale.set(1, Math.max(0.001, r), 1); m.tag.material.opacity = smooth((r - 0.5) / 0.5); m.tag.scale.set(1.86 * (0.7 + 0.3 * r), 0.5 / Math.max(0.2, r) * (0.7 + 0.3 * r), 1);
  }

  composer.render();
  if (!drawn) { drawn = true; canvas.classList.add("w-in"); }

  // the words and the corners
  let chapter = 0;
  caps.forEach((c, i) => {
    const fadeIn = c.el.hasAttribute("data-first") ? 1 : smooth((prog - c.a) / 0.035), o = fadeIn * (1 - smooth((prog - c.b) / 0.035));
    c.el.style.opacity = o.toFixed(3); c.el.style.transform = `translateY(${((1 - o) * (prog < c.a + 0.02 ? 18 : -18)).toFixed(1)}px)`;
    c.el.classList.toggle("w-on", o > 0.5); if (prog >= c.a - 0.02) chapter = i;
  });
  chapterNow = chapter;
  if (!banner) {
    if (chapter !== shown) { shown = chapter; if (count) count.textContent = String(chapter + 1).padStart(2, "0"); }
    if (rail) rail.style.transform = `scaleX(${prog.toFixed(4)})`;
    hint?.classList.toggle("w-off", prog > 0.03);
  }
  if (fpsEl) { frames++; fpsT += dt; if (fpsT > 0.5) { fpsEl.textContent = `${Math.round(frames / fpsT)} fps`; frames = 0; fpsT = 0; } }
  requestAnimationFrame(frame);
}

/** Sharpest pixel ratio this GPU draws in under ~11 ms a frame, measured at a heavy view (close to the cables). */
function calibrate() {
  const gl = renderer.getContext(), best = Math.min(devicePixelRatio || 1, mobile ? 1.5 : 1.75);
  if (banner) { camera.position.fromArray(view[0]); look.fromArray(view[1]); } else pose(0.85);
  camera.up.copy(UP_Y); camera.lookAt(look);
  for (const r of [best, 1.25, 1, 0.85, 0.7].filter((x, i, a) => x <= best && a.indexOf(x) === i)) {
    renderer.setPixelRatio(r); composer.setPixelRatio(r); resize(); composer.render(); gl.finish();
    const t0 = performance.now(); for (let i = 0; i < 4; i++) { composer.render(); gl.finish(); }
    if ((performance.now() - t0) / 4 <= 11) break;
  }
}
models.forEach((m) => (m.g.visible = true)); drawFile(1); drawAsk(1);
calibrate(); readScroll(); prog = target;
requestAnimationFrame(frame);
window.afhWorld = {
  seek: (p) => { scrollTo(0, scrollY + sec.getBoundingClientRect().top + p * (sec.offsetHeight - innerHeight)); target = prog = p; },
  /** Milliseconds a frame really costs on this GPU (render + wait for the GPU), averaged over n frames. */
  bench: (n = 30) => { const gl = renderer.getContext(), t0 = performance.now(); for (let i = 0; i < n; i++) { composer.render(); gl.finish(); } return +((performance.now() - t0) / n).toFixed(2); },
  ratio: () => renderer.getPixelRatio(), keys: KEYS, views: VIEWS, bloom, renderer, scene,
};
// the version on the last screen comes from the installer the site is serving, like every other page
fetch("/downloads/latest.yml", { cache: "no-cache" }).then((r) => (r.ok ? r.text() : "")).then((t) => {
  const v = /^version:\s*([\w.-]+)/m.exec(t)?.[1];
  if (v) document.querySelectorAll("[data-version]").forEach((el) => { el.textContent = v; });
}).catch(() => {});
