// The home as a place: a calm sea at night. The AFH mark stands in it as a sculpture, three glossy cables arching
// between six spheres that glow in the dark, a full moon behind it and its light lying on the water. Scrolling is a flight around it: a
// request is typed on a slab that comes up out of the sea, the real app rises beside it, a button waits for your
// "Allow", the models are named beside the mark's own dots, and it ends face to face with the logo, the moon right behind it.
// Inner pages show the same sea from one still angle. Everything is drawn in one plain pass: no post-processing, no
// second render for the reflections (the sky is a formula the water evaluates, the mark's reflection is its own geometry).
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

// The logo (viewBox 240×140), the same paths as the 2D mark: each strand is two cubic segments.
const STRANDS = [
  { p: [[46, 28], [104, 28], [108, 74], [134, 74], [160, 74], [164, 28], [194, 28]], c: ["#ffb11f", "#ff7a3d"], lift: 0.5 },
  { p: [[46, 70], [92, 70], [98, 58], [120, 60], [150, 63], [152, 82], [194, 70]], c: ["#ff7747", "#ff4a68"], lift: 0 },
  { p: [[46, 112], [108, 112], [116, 66], [146, 66], [172, 66], [170, 112], [194, 112]], c: ["#ff3d8a", "#e0169a"], lift: -0.5 },
];
const K = 1 / 12, R = 7 * K, DOT = 15 * K, BASE = DOT * 1.15, MID = BASE + 42 * K;     // logo units → sea units; the stroke and the dots to scale; the mark stands upright, its lowest dots just clear of the water
const canvas = document.getElementById("world");
const mobile = matchMedia("(max-width: 760px)").matches, reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), smooth = (t) => { t = clamp(t); return t * t * (3 - 2 * t); }, lerp = (a, b, t) => a + (b - a) * t;
const bell = (p, a, b, e = 0.05) => smooth((p - a) / e) * (1 - smooth((p - b) / e));

// Without WebGL the page is still a page: the words lay themselves out one under another (html.no3d in world.css).
let renderer;
try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" }); }
catch (e) { document.documentElement.classList.add("no3d"); throw e; }
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05; renderer.localClippingEnabled = true;
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(36, 1, 0.1, 1200);

// ---- the sky is a formula: near black overhead, indigo where the moon hangs, stars above the haze
const MOON = new THREE.Vector3(0, 0.17, -1).normalize();
const tone = (hex) => ({ value: new THREE.Color(hex) });
const air = { uMoon: { value: MOON }, uNear0: tone("#2f3384"), uNear1: tone("#14163f"), uFar0: tone("#090b20"), uFar1: tone("#050714"), uZenith: tone("#02030a"), uGlow: tone("#93a8ff"), uDeep: tone("#03040b"), uDisc: { value: new THREE.Vector3(1.12, 1.14, 1.22) }, uT: { value: 0 } };
const SKY = `uniform vec3 uMoon, uNear0, uNear1, uFar0, uFar1, uZenith, uGlow, uDisc;
vec3 sky(vec3 d) {
  float h = clamp(d.y, 0.0, 1.0), w = pow(clamp(dot(normalize(d.xz + 1e-5), normalize(uMoon.xz)) * 0.5 + 0.5, 0.0, 1.0), 9.0);
  vec3 c = mix(mix(uFar0, uNear0, w), mix(uFar1, uNear1, w), smoothstep(0.0, 0.22, h));
  c = mix(c, uZenith, smoothstep(0.06, 0.55, h));
  float s = clamp(dot(d, uMoon), 0.0, 1.0);
  float s2 = s * s, s6 = s2 * s2 * s2, s24 = s6 * s6; s24 *= s24; float s192 = s24 * s24; s192 *= s192; s192 *= s192;
  c += uGlow * (s192 * 0.5 + s24 * 0.22 + s6 * 0.06);
  if (s > 0.9985) {     // the disc, with its seas and a darker limb; only the few pixels that look at it pay for it
    vec3 rt = normalize(cross(vec3(0.0, 1.0, 0.0), uMoon)), up = cross(uMoon, rt); vec2 q = vec2(dot(d, rt), dot(d, up)) / 0.05;
    float r = dot(q, q), seas = smoothstep(0.34, 0.0, length(q - vec2(-0.3, 0.28))) * 0.5 + smoothstep(0.26, 0.0, length(q - vec2(0.24, 0.36))) * 0.4 + smoothstep(0.3, 0.0, length(q - vec2(0.12, -0.3))) * 0.35 + smoothstep(0.16, 0.0, length(q - vec2(-0.46, -0.22))) * 0.3;
    c = mix(c, uDisc * (1.0 - 0.5 * seas) * (0.72 + 0.28 * sqrt(clamp(1.0 - r, 0.0, 1.0))), smoothstep(1.0, 0.93, r));
  }
  return c;
}`;
const skyMat = new THREE.ShaderMaterial({ uniforms: air, side: THREE.BackSide, depthWrite: false, depthTest: false,
  vertexShader: `varying vec3 vDir; void main() { vDir = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: `${SKY}
varying vec3 vDir;
float star(vec3 d, float n) { vec3 p = d * n, i = floor(p), f = fract(p) - 0.5; float k = fract(sin(dot(i, vec3(127.1, 311.7, 74.7))) * 43758.5453); return smoothstep(0.2, 0.0, length(f)) * smoothstep(0.986, 1.0, k); }
void main() { vec3 d = normalize(vDir); float clear = smoothstep(0.03, 0.4, d.y) * (1.0 - smoothstep(0.985, 0.999, dot(d, uMoon)));     // none in the haze, none beside the moon
  vec3 c = sky(d); if (clear > 0.0) c += vec3(0.8, 0.86, 1.0) * (star(d, 150.0) * 1.5 + star(d, 90.0) * 2.4) * clear;
  gl_FragColor = vec4(c, 1.0);
  #include <colorspace_fragment>
}` });
const sky = new THREE.Mesh(new THREE.SphereGeometry(500, 48, 24), skyMat); sky.renderOrder = -3; sky.frustumCulled = false; scene.add(sky);
{ const pm = new THREE.PMREMGenerator(renderer), box = new THREE.Scene(); box.add(new THREE.Mesh(sky.geometry, skyMat)); scene.environment = pm.fromScene(box, 0.02, 1, 1000).texture; pm.dispose(); }

// ---- the sea: every point reflects the sky formula along its own rippled mirror direction, so the moon lays its path by itself
const water = new THREE.Mesh(new THREE.PlaneGeometry(2400, 2400), new THREE.ShaderMaterial({ uniforms: air, depthWrite: false,
  vertexShader: `varying vec3 vW; void main() { vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`,
  fragmentShader: `${SKY}
uniform vec3 uDeep; uniform float uT; varying vec3 vW;
void main() {
  vec3 V = vW - cameraPosition; float dist = length(V); V /= dist; vec2 p = vW.xz; float near = 1.0 / (1.0 + dist * 0.05);
  vec2 n = vec2(1.0, 0.3) * cos(dot(p, vec2(1.0, 0.3)) * 0.55 + uT * 0.8) * 0.03 + vec2(-0.4, 1.0) * cos(dot(p, vec2(-0.4, 1.0)) * 1.3 - uT * 1.2) * 0.028
    + (vec2(0.7, -0.7) * cos(dot(p, vec2(0.7, -0.7)) * 2.9 + uT * 1.9) * 0.022 + vec2(0.2, 0.9) * cos(dot(p, vec2(0.2, 0.9)) * 6.1 - uT * 2.7) * 0.014) * near;
  vec3 N = normalize(vec3(-n.x, 1.0, -n.y)), Rf = reflect(V, N); Rf.y = abs(Rf.y) + 0.002;
  float F = pow(1.0 - clamp(dot(-V, N), 0.0, 1.0), 3.0);
  Rf = normalize(Rf); float lit = clamp(dot(Rf, uMoon), 0.0, 1.0), l4 = lit * lit * lit * lit, l12 = l4 * l4 * l4, l48 = l12 * l12; l48 *= l48; float l384 = l48 * l48; l384 *= l384; l384 *= l384;     // the moon's path: its light caught on every ripple that faces it
  gl_FragColor = vec4(mix(uDeep, sky(Rf), 0.2 + 0.8 * F) + uGlow * (l384 * 1.3 + l48 * 0.4 + l12 * 0.08), 1.0);
  #include <colorspace_fragment>
}` }));
water.rotation.x = -Math.PI / 2; water.renderOrder = -2; water.frustumCulled = false; scene.add(water);
// what stands in the sea shows in it: the same geometry drawn upside down under the surface, wobbling, fading with depth
const mirror = (tint) => new THREE.ShaderMaterial({ uniforms: { uT: air.uT, uTint: { value: new THREE.Color(tint || "#ffffff") } }, vertexColors: !tint, side: THREE.BackSide, depthWrite: false, depthTest: false,
  blending: THREE.CustomBlending, blendSrc: THREE.SrcAlphaFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
  vertexShader: `uniform float uT; varying vec3 vC; varying float vD;
void main() { vec4 w = modelMatrix * vec4(position, 1.0); vD = w.y; w.y = -w.y; w.x += sin(w.y * 1.9 + uT * 1.5) * 0.1 * min(1.0, vD * 0.4);
  #ifdef USE_COLOR
  vC = color;
  #else
  vC = vec3(1.0);
  #endif
  gl_Position = projectionMatrix * viewMatrix * w; }`,
  fragmentShader: `uniform vec3 uTint; varying vec3 vC; varying float vD;
void main() { gl_FragColor = vec4(vC * uTint, 0.62 * exp(-vD * 0.12));
  #include <colorspace_fragment>
}` });
const reflect = (geo, mat, at) => { const m = new THREE.Mesh(geo, mat); if (at) m.position.copy(at); m.renderOrder = -1; m.frustumCulled = false; scene.add(m); return m; };
const waterline = [new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)];
const wet = (g) => { g.traverse((o) => { if (o.material && !o.isSprite) o.material.clippingPlanes = waterline; }); return g; };     // what comes up out of the sea is cut at its surface

// ---- small makers
const gloss = (color, o = {}) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.24, metalness: 0, clearcoat: 1, clearcoatRoughness: 0.1, envMapIntensity: 1, ...o });
const vivid = (color, k = 0.5, o = {}) => gloss(color, { emissive: color, emissiveIntensity: k, ...o });
const dark = (o = {}) => gloss("#17131d", { roughness: 0.2, ...o });
const slab = (w, h, d, r, mat) => new THREE.Mesh(new RoundedBoxGeometry(w, h, d, 5, r), mat);
const paint = (w, h, draw) => { const c = document.createElement("canvas"); c.width = w; c.height = h; draw(c.getContext("2d"), w, h); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t; };
const picture = (url) => { const t = new THREE.TextureLoader().load(url); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t; };
const glowTex = paint(128, 128, (c) => { const g = c.createRadialGradient(64, 64, 0, 64, 64, 64); g.addColorStop(0, "rgba(255,255,255,1)"); g.addColorStop(0.25, "rgba(255,255,255,.42)"); g.addColorStop(1, "rgba(255,255,255,0)"); c.fillStyle = g; c.fillRect(0, 0, 128, 128); });
const glow = (color, size, opacity) => { const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex, color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false })); s.scale.setScalar(size); return s; };
const screen = (w, h, map) => new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map, toneMapped: false }));
const SANS = '"Geist", system-ui, sans-serif', MONO = '"Geist Mono", ui-monospace, Consolas, monospace';
const bezier = (s, t) => { const i = t < 0.5 ? 0 : 3, u = t < 0.5 ? t * 2 : (t - 0.5) * 2, v = 1 - u, P = s.p; return [v * v * v * P[i][0] + 3 * v * v * u * P[i + 1][0] + 3 * v * u * u * P[i + 2][0] + u * u * u * P[i + 3][0], v * v * v * P[i][1] + 3 * v * v * u * P[i + 1][1] + 3 * v * u * u * P[i + 2][1] + u * u * u * P[i + 3][1]]; };

// ---- the mark: it stands upright in the sea, three cables between six spheres, so it reads as the logo from the front and again in the water
class Strand extends THREE.Curve { constructor(s) { super(); this.s = s; } getPoint(t, o = new THREE.Vector3()) { const [x, y] = bezier(this.s, t); return o.set((x - 120) * K, BASE + (112 - y) * K, this.s.lift * Math.sin(Math.PI * t)); } }
const mark = new THREE.Group(); scene.add(mark);
const dots = [], packets = [], ca = new THREE.Color(), cb = new THREE.Color(), cc = new THREE.Color(), ball = new THREE.SphereGeometry(DOT, 48, 32);
const strands = STRANDS.map((s, k) => {
  const curve = new Strand(s), geo = new THREE.TubeGeometry(curve, 220, R, 20, false), uv = geo.attributes.uv, col = new Float32Array(uv.count * 3);
  ca.set(s.c[0]); cb.set(s.c[1]); for (let i = 0; i < uv.count; i++) { cc.copy(ca).lerp(cb, uv.getX(i)); col[i * 3] = cc.r; col[i * 3 + 1] = cc.g; col[i * 3 + 2] = cc.b; }
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const mat = new THREE.MeshPhysicalMaterial({ vertexColors: true, roughness: 0.18, clearcoat: 1, clearcoatRoughness: 0.05, envMapIntensity: 1 });
  mat.onBeforeCompile = (sh) => { sh.fragmentShader = sh.fragmentShader.replace("#include <emissivemap_fragment>", "#include <emissivemap_fragment>\n totalEmissiveRadiance += diffuseColor.rgb * 0.3;"); };
  mark.add(new THREE.Mesh(geo, mat)); reflect(geo, mirror());
  [0, 1].forEach((side) => {
    const m = vivid(s.c[side], 0.34), sphere = new THREE.Mesh(ball, m), halo = glow(s.c[side], DOT * 5, 0.12);
    sphere.position.copy(curve.getPoint(side)); halo.position.copy(sphere.position); mark.add(sphere, halo); reflect(ball, mirror(s.c[side]), sphere.position); dots.push({ sphere, halo, mat: m, k, side });
  });
  const head = new THREE.Mesh(new THREE.SphereGeometry(R * 0.26, 16, 12), new THREE.MeshBasicMaterial({ color: "#fff7ec" })); head.add(glow("#fff1dc", R * 5, 0.85)); mark.add(head); packets.push({ head, curve, k, boost: 0 });
  return curve;
});

// ---- the real window, and a file being written beside it: they come up out of the sea when their moment comes
const panel = new THREE.Group(); panel.position.set(8.6, 0, 6.6); panel.rotation.y = -0.5; scene.add(panel);
const CODE = [["#ff7a3d", "export function "], ["#7ab7ff", "book"], ["#d9d4cc", "(slot, patient) {\n"], ["#ff7a3d", "  if "], ["#d9d4cc", "(!slot.free) "], ["#ff7a3d", "return "], ["#3fcf8e", '"taken"'], ["#d9d4cc", ";\n  slot.free = "], ["#ff4a68", "false"], ["#d9d4cc", ";\n  "], ["#7ab7ff", "notify"], ["#d9d4cc", "(patient, slot.time);\n"], ["#ff7a3d", "  return "], ["#7ab7ff", "confirm"], ["#d9d4cc", "(patient);\n}"]];
const codeN = CODE.reduce((n, x) => n + x[1].length, 0);
const fileCv = document.createElement("canvas"); fileCv.width = 640; fileCv.height = 400; const fileTex = new THREE.CanvasTexture(fileCv); fileTex.colorSpace = THREE.SRGBColorSpace; fileTex.generateMipmaps = false; fileTex.minFilter = THREE.LinearFilter;     // redrawn as it types: no mip chain to rebuild each time
{ const w = 9.2, h = w * 773 / 1568, body = slab(w + 0.28, h + 0.28, 0.2, 0.1, dark()), scr = screen(w, h, picture("/assets/shot-one.webp")); body.position.y = 3.5; scr.position.set(0, 3.5, 0.105);
  const file = new THREE.Group(), fb = slab(4.3, 2.76, 0.14, 0.09, dark()), fs = screen(4.1, 2.56, fileTex); fs.position.z = 0.075; file.add(fb, fs); file.position.set(-3.7, 5.5, 0.9); file.rotation.y = 0.16;
  panel.add(body, scr, file); wet(panel); }
let fileShown = -1;
function drawFile(t) {
  const n = Math.min(codeN, Math.floor((t % 8.5) * 10) * 3); if (n === fileShown) return; fileShown = n;     // three letters at a time, ten times a second
  const c = fileCv.getContext("2d"); c.fillStyle = "#0c0b10"; c.fillRect(0, 0, 640, 400); c.fillStyle = "#16141c"; c.fillRect(0, 0, 640, 54);
  c.font = `600 20px ${MONO}`; c.fillStyle = "#a39da8"; c.fillText("booking.js", 22, 35); c.fillStyle = "#ff4a68"; c.beginPath(); c.arc(548, 28, 6, 0, 7); c.fill(); c.fillStyle = "#ff9aa8"; c.fillText("LIVE", 562, 35);
  c.font = `500 23px ${MONO}`; let x = 60, y = 102, left = n, row = 1; const gut = () => { c.fillStyle = "#4d4955"; c.fillText(String(row), 18, y); c.fillStyle = "#3fcf8e"; c.fillRect(46, y - 21, 4, 28); }; gut();
  for (const [col, s] of CODE) { for (const ch of s) { if (left-- <= 0) break; if (ch === "\n") { y += 37; x = 60; row++; gut(); continue; } c.fillStyle = col; c.fillText(ch, x, y); x += 13.9; } if (left <= 0) break; }
  if (n < codeN) { c.fillStyle = "#fff"; c.fillRect(x + 2, y - 20, 9, 26); } fileTex.needsUpdate = true;
}

// ---- the request: a slab that comes up out of the water and types itself
const ASKS = ["Build a booking page for my clinic", "Fix the login bug and run the tests", "Make the menu work on phones"];
const bubble = new THREE.Group(); bubble.position.set(-4, 0, 9); bubble.rotation.y = 0.14; bubble.scale.setScalar(1.6); scene.add(bubble);
const askCv = document.createElement("canvas"); askCv.width = 1024; askCv.height = 200; const askTex = new THREE.CanvasTexture(askCv); askTex.colorSpace = THREE.SRGBColorSpace; askTex.generateMipmaps = false; askTex.minFilter = THREE.LinearFilter;
{ const body = slab(4.6, 0.92, 0.09, 0.3, dark()), scr = new THREE.Mesh(new THREE.PlaneGeometry(4.5, 0.88), new THREE.MeshBasicMaterial({ map: askTex, transparent: true, toneMapped: false })); scr.position.z = 0.05; bubble.add(body, scr); wet(bubble); }
let askShown = "";
function drawAsk(t) {
  const cyc = t % 6.4, which = ASKS[Math.floor(t / 6.4) % ASKS.length], n = Math.min(which.length, Math.floor(cyc * 11)), s = which.slice(0, n), key = s + (Math.floor(t * 2.4) % 2); if (key === askShown) return; askShown = key;
  const c = askCv.getContext("2d"); c.clearRect(0, 0, 1024, 200); const g = c.createLinearGradient(40, 0, 130, 0); g.addColorStop(0, "#ffb11f"); g.addColorStop(0.5, "#ff4a68"); g.addColorStop(1, "#e0169a");
  c.fillStyle = g; c.beginPath(); c.arc(86, 100, 30, 0, 7); c.fill(); c.strokeStyle = "#14090a"; c.lineWidth = 7; c.lineCap = "round"; c.beginPath(); c.moveTo(86, 114); c.lineTo(86, 86); c.moveTo(74, 97); c.lineTo(86, 85); c.lineTo(98, 97); c.stroke();
  c.font = `500 46px ${SANS}`; c.fillStyle = "#f6f3f0"; c.fillText(s, 146, 116); if (key.endsWith("0") || n < which.length) { c.fillStyle = "#ffb11f"; c.fillRect(152 + c.measureText(s).width, 78, 5, 50); }
  askTex.needsUpdate = true;
}

// ---- the button: it floats, and waits for you
const button = new THREE.Group(); button.position.set(-9.6, 0, 7); button.scale.setScalar(1.7); scene.add(button);
const ringMat = new THREE.MeshBasicMaterial({ color: "#ffb11f" }), domeMat = vivid("#ff4a68", 0.4), dome = new THREE.Mesh(new THREE.SphereGeometry(0.74, 48, 28, 0, Math.PI * 2, 0, Math.PI / 2), domeMat), btnHalo = glow("#ff6a3d", 6, 0.3);
{ const puck = new THREE.Mesh(new THREE.CylinderGeometry(1.08, 1.16, 0.5, 64), dark()); puck.position.y = 0.05;
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.9, 0.035, 10, 80), ringMat); ring.rotation.x = Math.PI / 2; ring.position.y = 0.305;
  dome.scale.y = 0.62; dome.position.y = 0.3; btnHalo.position.y = 0.6; button.add(puck, ring, dome, btnHalo); wet(button); }
const btn = { down: 0, flash: 0, shake: 0, ok: 0 };
document.getElementById("oh-yes")?.addEventListener("click", () => { btn.down = 1; btn.flash = 1; btn.ok = 1; packets.forEach((p) => (p.boost = 1)); });
document.getElementById("oh-no")?.addEventListener("click", () => { btn.shake = 1; btn.ok = 0; });

// ---- the models: each is named over its own dot of the mark
const plate = (text, color) => { const s = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthWrite: false, toneMapped: false, map: paint(360, 96, (c) => { c.fillStyle = "rgba(14,11,19,.96)"; c.beginPath(); c.roundRect(2, 2, 356, 92, 46); c.fill(); c.strokeStyle = "rgba(255,255,255,.18)"; c.lineWidth = 2; c.stroke(); c.fillStyle = color; c.beginPath(); c.arc(48, 48, 11, 0, 7); c.fill(); c.font = `600 38px ${SANS}`; c.fillStyle = "#fff"; c.fillText(text, 76, 61); }) })); return s; };
const NAMES = ["ChatGPT", "Gemini", "Claude"], TAG = 3.9;
const models = NAMES.map((name, k) => {
  const g = new THREE.Group(), c = STRANDS[k].c[0], home = strands[k].getPoint(0), len = 1.5 + (2 - k) * 0.7;
  const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 1, 10), new THREE.MeshBasicMaterial({ color: c })); stem.rotation.z = Math.PI / 2; stem.scale.y = len; stem.position.x = -DOT - len / 2;
  const tip = new THREE.Mesh(new THREE.SphereGeometry(0.15, 16, 12), new THREE.MeshBasicMaterial({ color: "#fff7ec" })); tip.position.x = -DOT - len;
  const tag = plate(name, c); tag.scale.set(TAG, TAG * 0.267, 1); tag.position.x = -DOT - len - TAG / 2 - 0.1;
  g.add(stem, tip, tag); g.position.copy(home); scene.add(g); return { g, tag, k };
});
function relabel() { fileShown = -1; askShown = ""; models.forEach((m) => { const t = plate(NAMES[m.k], STRANDS[m.k].c[0]); m.tag.material.map.dispose(); m.tag.material.map = t.material.map; }); }
document.fonts?.ready.then(() => { relabel(); resize(); });

// ---- lights: the moon from where it hangs, the night sky itself, and a soft fill from the viewer's side so the mark keeps its colours
scene.add(new THREE.HemisphereLight(0x7f8dff, 0x05060e, 0.55));
const moon = new THREE.DirectionalLight(0xc3d2ff, 2.6); moon.position.copy(MOON).multiplyScalar(60); scene.add(moon);
const fill = new THREE.DirectionalLight(0xffe4f0, 1.0); fill.position.set(-8, 9, 16); scene.add(fill);

// ---- the flight: where the camera is for each part of the story (and on a tall screen), and where the subject sits
const KEYS = [
  { t: 0, pos: [7, 2.8, 35], look: [-1.5, 4.7, 0], shift: [0.2, 0], tpos: [3, 3.2, 46], tlook: [0, 4.6, 0], tshift: [0, 0.2] },
  { t: 0.28, pos: [3.6, 2.2, 23.5], look: [-4, 2.6, 9], shift: [0.22, 0.02], tpos: [1.6, 2.8, 30], tlook: [-4, 2.3, 9], tshift: [0, 0.22] },
  { t: 0.485, pos: [-2.5, 2.9, 20], look: [7.2, 3.3, 6.6], shift: [0.2, 0], tpos: [1, 3.8, 38], tlook: [7.6, 3.8, 6.6], tshift: [0, 0.2] },
  { t: 0.685, pos: [-5.4, 3.2, 16], look: [-10.4, 0.9, 7], shift: [-0.2, 0.02], tpos: [-6.4, 4.6, 20], tlook: [-9.6, 1, 7], tshift: [0, 0.22] },
  { t: 0.85, pos: [-9, 5.2, 25], look: [-9, 5, 0], shift: [0.2, 0], tpos: [-10, 5.5, 31], tlook: [-9.6, 5, 0], tshift: [0, 0.22] },
  { t: 1, pos: [0, 2.2, 34], look: [0, MID, 0], shift: [0, 0.12], tpos: [0, 2.4, 48], tlook: [0, MID, 0], tshift: [0, 0.16] },
];
const VIEWS = {
  features: [[-2.5, 2.9, 20], [7.2, 3.3, 6.6]], docs: [[-10, 2.2, 20], [-7.4, 2.2, 9]], download: [[9, 3.4, 27], [-1.5, 4.6, 0]], changelog: [[11, 2.8, 32], [-2, 4.6, 0]],
  models: [[-9, 5.2, 25], [-9, 5, 0]], plugins: [[-5.4, 3.2, 16], [-10.4, 0.9, 7]], cli: [[-7.5, 1.7, 22], [-9.8, 2, 9]], api: [[6.5, 4, 14], [-0.5, 5, 0]], lost: [[0, 2.4, 70], [0, 12, 0]],
};
const caps = [...document.querySelectorAll(".w-cap")].map((el) => ({ el, a: +el.dataset.a, b: +el.dataset.b }));
const rail = document.getElementById("rail"), count = document.getElementById("count"), hint = document.getElementById("hint");
const sec = document.getElementById("world-sec") || document.querySelector(".world.w-banner"), banner = sec.classList.contains("w-banner"), page = sec.dataset.view;
const view = VIEWS[page] || VIEWS.changelog;
if (banner) air.uDisc.value.set(1.3, 1.32, 1.42);     // a banner lays a shade over the scene: a brighter disc stays a moon under it instead of a grey coin
let target = 0, prog = 0, px = 0, py = 0, tx = 0, ty = 0, W = 1, H = 1, tall = false;
const readScroll = () => { if (banner) return; const max = sec.offsetHeight - innerHeight; target = max > 0 ? clamp(-sec.getBoundingClientRect().top / max) : 0; };
addEventListener("scroll", readScroll, { passive: true });
addEventListener("pointermove", (e) => { tx = e.clientX / innerWidth - 0.5; ty = e.clientY / innerHeight - 0.5; }, { passive: true });
function resize() {
  W = canvas.clientWidth || innerWidth; H = canvas.clientHeight || innerHeight; tall = W / H < 0.9;
  renderer.setSize(W, H, false); camera.aspect = W / H; camera.fov = tall ? 48 : 36; camera.updateProjectionMatrix(); readScroll();
  caps.forEach((c) => (c.top = c.el.offsetTop / H));
}
addEventListener("resize", resize);
const A = new THREE.Vector3(), B = new THREE.Vector3(), look = new THREE.Vector3(), away = new THREE.Vector3();
const pick = (k, f) => KEYS[k][(tall ? "t" : "") + f];
let shiftX = 0, shiftY = 0, free = 0.5, chapterNow = 0;
function pose(p) {
  let i = 1; while (i < KEYS.length - 1 && p > KEYS[i].t) i++;
  const a = KEYS[i - 1], b = KEYS[i], u = smooth(clamp(((p - a.t) / (b.t - a.t) - 0.2) / 0.6));
  camera.position.lerpVectors(A.fromArray(pick(i - 1, "pos")), B.fromArray(pick(i, "pos")), u);
  camera.position.y += Math.sin(u * Math.PI) * 1.4;          // a small rise between stops
  look.lerpVectors(A.fromArray(pick(i - 1, "look")), B.fromArray(pick(i, "look")), u);
  const s0 = pick(i - 1, "shift"), s1 = pick(i, "shift"); shiftX = lerp(s0[0], s1[0], u); shiftY = lerp(s0[1], s1[1], u);
  // on a narrow desktop the first headline takes more of the width: the mark steps back and further aside, so the words never lie on it
  if (!tall && i === 1) { const k = clamp(1.92 / (W / H), 1, 1.7), w = (1 - u) * (k - 1); camera.position.sub(look).multiplyScalar(1 + w).add(look); shiftX += w * 0.12; }
  // on a tall screen the words are a card at the bottom: the subject sits in the middle of what is left above it, and steps back when that is little
  if (tall && caps.length) {
    free += (clamp(caps[chapterNow].top ?? 0.5, 0.24, 0.7) - free) * 0.08; shiftY = 0.5 - (0.07 + free) / 2;
    camera.position.sub(look).multiplyScalar(clamp(0.43 / (free - 0.07), 1, 1.9)).add(look);
  }
}

// ---- every frame
const clock = new THREE.Clock();
let arrive = reduced ? 1 : 0, shown = -1, frames = 0, fpsT = 0, drawn = false;
const fpsEl = new URLSearchParams(location.search).has("fps") ? document.body.appendChild(Object.assign(document.createElement("div"), { style: "position:fixed;right:12px;top:80px;z-index:20;font:12px ui-monospace,monospace;color:#9f9" })) : null;
const rises = (g, y, drop, k) => { g.visible = k > 0.002; g.position.y = y - drop * (1 - smooth(k)); };
function frame() {
  const dt = Math.min(0.05, clock.getDelta()), t = clock.elapsedTime;
  // below the tour nothing is drawn: the rest of the page costs no GPU time
  if (sec.getBoundingClientRect().bottom < -40) { requestAnimationFrame(frame); return; }
  prog += (target - prog) * (reduced ? 1 : 1 - Math.exp(-dt * 4.2));
  px += (tx - px) * 0.06; py += (ty - py) * 0.06; arrive = reduced ? 1 : Math.min(1, arrive + dt * 0.6);
  air.uT.value = reduced ? 0 : t;

  if (banner) {
    const s = clamp(-sec.getBoundingClientRect().top / Math.max(1, sec.offsetHeight)), drift = Math.sin(t * 0.07) * 0.8;
    look.fromArray(view[1]); camera.position.fromArray(view[0]); away.subVectors(camera.position, look).multiplyScalar((tall ? 0.55 : 0) + s * 0.2); camera.position.add(away);
    camera.position.x += drift; camera.position.y += s * 1.6; shiftX = tall ? 0 : 0.16; shiftY = tall ? 0.2 : 0.08;
  } else pose(prog);
  if (arrive < 1) { const e = 1 - Math.pow(1 - arrive, 3); away.subVectors(camera.position, look).multiplyScalar(0.22 * (1 - e)); camera.position.add(away); camera.position.y += 1.6 * (1 - e); }
  const top = 0, sway = banner ? 1 : 1 - 0.7 * smooth((prog - 0.9) / 0.08);
  camera.position.x += (Math.sin(t * 0.21) * 0.12 + px * 0.9) * sway; camera.position.y = Math.max(0.5, camera.position.y + (Math.sin(t * 0.17 + 1.3) * 0.06 - py * 0.4) * sway);
  camera.lookAt(look);
  camera.setViewOffset(W, H, -shiftX * W, shiftY * H, W, H); sky.position.copy(camera.position);

  // the mark: light runs along each cable, and the sphere it reaches answers
  for (const p of packets) {
    p.boost = Math.max(0, p.boost - dt * 0.5); const head = (t * (0.1 + p.boost * 0.5) + p.k / 3) % 1; p.pos = head;
    p.curve.getPoint(head, p.head.position); p.head.position.z += R * 0.9; p.head.scale.setScalar((1 + p.boost) * Math.min(1, head * 12, (1 - head) * 12));
  }
  for (const d of dots) { const h = packets[d.k].pos, near = d.side ? 1 - h : h, pulse = Math.exp(-near * near * 90); d.mat.emissiveIntensity = 0.3 + pulse * 0.9 + btn.flash * 0.8; d.sphere.scale.setScalar(1 + pulse * 0.04); d.halo.material.opacity = 0.06 + pulse * 0.12; }

  // the request, the window and its file, the button, the names: each comes up when its part of the story does
  const asking = banner ? (page === "docs" || page === "cli" ? 1 : 0) : bell(prog, 0.16, 0.4);
  rises(bubble, 2.1 + Math.sin(t * 1.1) * 0.06, 5, asking); if (asking > 0.01) drawAsk(t);
  const working = banner ? (page === "features" ? 1 : 0) : bell(prog, 0.36, 0.6, 0.07);
  rises(panel, 0, 8.6, working); if (working > 0.01) drawFile(t);
  btn.down = Math.max(0, btn.down - dt * 2.4); btn.flash = Math.max(0, btn.flash - dt * 0.9); btn.shake = Math.max(0, btn.shake - dt * 2);
  const wait = 0.5 + 0.5 * Math.sin(t * 3.2), here = banner ? (page === "plugins" ? 1 : 0) : bell(prog, 0.55, 0.77, 0.05);
  rises(button, 0.08 + Math.sin(t * 1.2) * 0.05, 2.4, here); btnHalo.material.opacity = (0.2 + wait * 0.16 + btn.flash * 0.6) * here;
  dome.position.y = 0.3 - Math.sin(btn.down * Math.PI) * 0.16; button.position.x = -9.6 + Math.sin(btn.shake * 22) * 0.12 * btn.shake;
  domeMat.emissiveIntensity = 0.32 + wait * 0.3 + btn.flash * 1.6; ringMat.color.set(btn.ok ? "#ffffff" : "#ffb11f").multiplyScalar(0.55 + wait * 0.45 + btn.flash);
  const rise = banner ? (page === "models" ? 1 : 0) : bell(prog, 0.76, 0.92, 0.06);
  for (const m of models) {
    const r = smooth(clamp(rise * 1.5 - m.k * 0.22)); m.g.visible = r > 0.002; if (!m.g.visible) continue;
    m.g.scale.set(Math.max(0.001, r), 1, 1); m.tag.material.opacity = smooth((r - 0.5) / 0.5); m.tag.scale.set(TAG / Math.max(0.3, r) * (0.7 + 0.3 * r), TAG * 0.267 * (0.7 + 0.3 * r), 1);
  }

  renderer.render(scene, camera);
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

/** Sharpest pixel ratio this GPU draws in under ~8 ms a frame, measured low over the water (the widest view of it). */
function calibrate() {
  const gl = renderer.getContext(), best = Math.min(devicePixelRatio || 1, 1.5);
  if (banner) { camera.position.fromArray(view[0]); look.fromArray(view[1]); } else pose(0);
  camera.lookAt(look); sky.position.copy(camera.position);
  for (const r of [best, 1.25, 1, 0.85, 0.7].filter((x, i, a) => x <= best && a.indexOf(x) === i)) {
    renderer.setPixelRatio(r); resize(); renderer.render(scene, camera); gl.finish();
    const t0 = performance.now(); for (let i = 0; i < 4; i++) { renderer.render(scene, camera); gl.finish(); }
    if ((performance.now() - t0) / 4 <= 8) break;
  }
}
drawFile(1); drawAsk(1);
calibrate(); readScroll(); prog = target;
requestAnimationFrame(frame);
window.afhWorld = {
  seek: (p) => { scrollTo(0, scrollY + sec.getBoundingClientRect().top + p * (sec.offsetHeight - innerHeight)); target = prog = p; },
  /** Milliseconds a frame really costs on this GPU (render + wait for the GPU), averaged over n frames. */
  bench: (n = 30) => { const gl = renderer.getContext(), t0 = performance.now(); for (let i = 0; i < n; i++) { renderer.render(scene, camera); gl.finish(); } return +((performance.now() - t0) / n).toFixed(2); },
  /** Frames the browser really shows a second, counted over ms of real time. */
  fps: (ms = 2000) => new Promise((done) => { let n = 0; const t0 = performance.now(), tick = () => { n++; performance.now() - t0 < ms ? requestAnimationFrame(tick) : done(Math.round(n * 1000 / (performance.now() - t0))); }; requestAnimationFrame(tick); }),
  ratio: () => renderer.getPixelRatio(), keys: KEYS, views: VIEWS, air, renderer, scene,
};
// the version on the last screen comes from the installer the site is serving, like every other page
fetch("/downloads/latest.yml", { cache: "no-cache" }).then((r) => (r.ok ? r.text() : "")).then((t) => {
  const v = /^version:\s*([\w.-]+)/m.exec(t)?.[1];
  if (v) document.querySelectorAll("[data-version]").forEach((el) => { el.textContent = v; });
}).catch(() => {});
