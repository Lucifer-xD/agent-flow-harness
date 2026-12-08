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
const air = { uMoon: { value: MOON }, uNear0: tone("#2f3384"), uNear1: tone("#14163f"), uFar0: tone("#090b20"), uFar1: tone("#050714"), uZenith: tone("#02030a"), uGlow: tone("#93a8ff"), uDeep: tone("#03040b"), uRing: { value: [0, 1, 2, 3].map(() => new THREE.Vector4(0, 0, 0, 0)) }, uDisc: { value: new THREE.Vector3(1.12, 1.14, 1.22) }, uT: { value: 0 } };
const SKY = `uniform vec3 uMoon, uNear0, uNear1, uFar0, uFar1, uZenith, uGlow, uDisc; uniform float uT;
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
float star(vec3 d, float n) { vec3 p = d * n, i = floor(p), f = fract(p) - 0.5; float k = fract(sin(dot(i, vec3(127.1, 311.7, 74.7))) * 43758.5453); return smoothstep(0.2, 0.0, length(f)) * smoothstep(0.986, 1.0, k) * (0.6 + 0.4 * sin(uT * (1.3 + fract(k * 977.0) * 2.6) + k * 5000.0)); }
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
uniform vec3 uDeep; uniform vec4 uRing[4]; varying vec3 vW;
void main() {
  vec3 V = vW - cameraPosition; float dist = length(V); V /= dist; vec2 p = vW.xz; float near = 1.0 / (1.0 + dist * 0.05);
  vec2 n = vec2(1.0, 0.3) * cos(dot(p, vec2(1.0, 0.3)) * 0.55 + uT * 0.8) * 0.03 + vec2(-0.4, 1.0) * cos(dot(p, vec2(-0.4, 1.0)) * 1.3 - uT * 1.2) * 0.028
    + (vec2(0.7, -0.7) * cos(dot(p, vec2(0.7, -0.7)) * 2.9 + uT * 1.9) * 0.022 + vec2(0.2, 0.9) * cos(dot(p, vec2(0.2, 0.9)) * 6.1 - uT * 2.7) * 0.014) * near;
  for (int i = 0; i < 4; i++) { vec2 q = p - uRing[i].xy; float r = length(q) + 1e-4, k = max(0.0, 1.0 - abs(r - uRing[i].z) * 0.75); n += q / r * (sin((r - uRing[i].z) * 5.0) * k * k * uRing[i].w); }     // rings: where something touched the water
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
const rings = air.uRing.value.map((v) => ({ v, t0: -99, amp: 0 })); let ringAt = 0;
const drop = (x, z, amp, t) => { const r = rings[ringAt++ % 4]; r.v.set(x, z, 0, 0); r.t0 = t; r.amp = amp; };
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
const dots = [], packets = [], tubes = [], ca = new THREE.Color(), cb = new THREE.Color(), cc = new THREE.Color(), ball = new THREE.SphereGeometry(DOT, 48, 32);
const strands = STRANDS.map((s, k) => {
  const curve = new Strand(s), geo = new THREE.TubeGeometry(curve, 220, R, 20, false), uv = geo.attributes.uv, col = new Float32Array(uv.count * 3);
  ca.set(s.c[0]); cb.set(s.c[1]); for (let i = 0; i < uv.count; i++) { cc.copy(ca).lerp(cb, uv.getX(i)); col[i * 3] = cc.r; col[i * 3 + 1] = cc.g; col[i * 3 + 2] = cc.b; }
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const mat = new THREE.MeshPhysicalMaterial({ vertexColors: true, roughness: 0.18, clearcoat: 1, clearcoatRoughness: 0.05, envMapIntensity: 1 });
  mat.onBeforeCompile = (sh) => { sh.fragmentShader = sh.fragmentShader.replace("#include <emissivemap_fragment>", "#include <emissivemap_fragment>\n totalEmissiveRadiance += diffuseColor.rgb * 0.3;"); };
  mark.add(new THREE.Mesh(geo, mat)); reflect(geo, mirror()); tubes.push(geo);
  [0, 1].forEach((side) => {
    const m = vivid(s.c[side], 0.34), sphere = new THREE.Mesh(ball, m), halo = glow(s.c[side], DOT * 5, 0.12);
    sphere.position.copy(curve.getPoint(side)); halo.position.copy(sphere.position); mark.add(sphere, halo); dots.push({ sphere, halo, mat: m, k, side, mir: reflect(ball, mirror(s.c[side]), sphere.position) });
  });
  const head = new THREE.Mesh(new THREE.SphereGeometry(R * 0.26, 16, 12), new THREE.MeshBasicMaterial({ color: "#fff7ec" })); head.add(glow("#fff1dc", R * 5, 0.85)); mark.add(head); packets.push({ head, curve, k, boost: 0, pos: k / 3 });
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
document.getElementById("oh-yes")?.addEventListener("click", () => { btn.down = 1; btn.flash = 1; btn.ok = 1; packets.forEach((p) => (p.boost = 1)); drop(button.position.x, button.position.z, 0.16, air.uT.value); });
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

// ---- a shooting star now and then: one streak that rides with the camera, high over the horizon
const shoot = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, map: paint(256, 16, (c) => { const g = c.createLinearGradient(0, 0, 256, 0); g.addColorStop(0, "rgba(255,255,255,0)"); g.addColorStop(0.85, "rgba(200,215,255,.5)"); g.addColorStop(1, "rgba(255,255,255,1)"); c.fillStyle = g; c.beginPath(); c.moveTo(0, 8); c.lineTo(256, 2); c.lineTo(256, 14); c.fill(); }) }));
shoot.visible = false; camera.add(shoot); scene.add(camera);
const star = { next: 3.2, t0: -9, x: 0, y: 0, dx: 0, dy: 0 };

// ---- Rafiq, the guide: he lives in the sea too. His own small canvas is the picture on a card that stands on a raft, with its
// rippled reflection under it. He keeps his corner of the view by riding the water while the camera flies, leans into the ride and
// leaves a wake, dives and comes up again when he has to cross to the other side, and jumps when he has something to say.
const FOOT = 0.184, TALLNESS = 0.666;     // where his feet are in his own picture (from its bottom), and how much of its height he fills
let rq = null;
function guide(cv, pin) {
  if (banner || rq) return rq;
  const tex = new THREE.CanvasTexture(cv); tex.flipY = false; tex.generateMipmaps = false; tex.minFilter = THREE.LinearFilter;     // taken as it is (no flip, no colour conversion): the copy stays on the graphics card
  const his = cv.getContext("webgl");
  if (his) { const d = his.drawArrays.bind(his); his.drawArrays = (...a) => { d(...a); tex.needsUpdate = true; }; }     // the card is repainted only when he really redraws
  const card = new THREE.PlaneGeometry(1, 1), rider = new THREE.Group(), raft = new THREE.Group(), GREEN = "#3fcf8e";
  const body = new THREE.Mesh(card, new THREE.ShaderMaterial({ uniforms: { map: { value: tex } }, transparent: true, depthWrite: false,
    vertexShader: "varying vec2 vUv; varying float vY; void main() { vUv = vec2(uv.x, 1.0 - uv.y); vec4 w = modelMatrix * vec4(position, 1.0); vY = w.y; gl_Position = projectionMatrix * viewMatrix * w; }",
    fragmentShader: "uniform sampler2D map; varying vec2 vUv; varying float vY; void main() { if (vY < 0.0) discard; vec4 c = texture2D(map, vUv); gl_FragColor = vec4(c.rgb * 1.22, c.a); }" })); body.position.y = 0.5 - FOOT; body.renderOrder = 3; rider.add(body);     // drawn a little over full: the page lays a shade over the bottom of the picture
  const refl = new THREE.Mesh(card, new THREE.ShaderMaterial({ uniforms: { map: { value: tex }, uT: air.uT, uK: { value: 0 } }, transparent: true, depthWrite: false, depthTest: false, side: THREE.DoubleSide,
    vertexShader: "varying vec2 vUv; void main() { vUv = vec2(uv.x, 1.0 - uv.y); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
    fragmentShader: `uniform sampler2D map; uniform float uT, uK; varying vec2 vUv;
void main() { float h = max(0.0, 1.0 - vUv.y - ${FOOT}); vec2 u = vUv; u.x += sin(vUv.y * 44.0 + uT * 2.6) * (0.005 + h * 0.035);
  vec4 c = texture2D(map, u); gl_FragColor = vec4(c.rgb * vec3(0.55, 0.7, 0.86), c.a * uK * 0.6 * exp(-h * 2.4));
}` })); refl.renderOrder = -1; refl.frustumCulled = false;
  const ringMat2 = new THREE.MeshBasicMaterial({ color: GREEN }), puck = new THREE.Mesh(new THREE.CylinderGeometry(0.33, 0.36, 0.07, 48), dark()), rim = new THREE.Mesh(new THREE.TorusGeometry(0.335, 0.016, 8, 64), ringMat2);
  puck.position.y = 0.035; rim.rotation.x = Math.PI / 2; rim.position.y = 0.072; raft.add(puck, rim); wet(raft);
  const pool = new THREE.Mesh(card, new THREE.MeshBasicMaterial({ map: glowTex, color: GREEN, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false })); pool.rotation.x = -Math.PI / 2; pool.position.y = 0.02; pool.renderOrder = -1;
  scene.add(rider, raft, refl, pool); rider.visible = raft.visible = refl.visible = pool.visible = false;
  const P = new THREE.Vector3(), V = new THREE.Vector3(), T = new THREE.Vector3(), q = new THREE.Vector3(), rightV = new THREE.Vector3();
  const st = { mode: "wait", go: false, u: 0, y: 0, size: 1, to: 1, right: false, wantRight: false, moving: false, wake: 0, roll: 0, j0: -9, jh: 0, jd: 0.6, landed: true, dip: -9, side: "" };
  const box = { x: 0, y: 0, h: 0, on: false }, on = {};
  /** Where he should stand: the water under his corner of the picture, read from the camera before it sways. */
  function aim() {
    const c = caps[chapterNow]; let sx, sy, tallpx;
    if (tall) { sx = 0.84; sy = free - 0.058; tallpx = clamp(W * 0.25, 76, 112); }
    else { st.wantRight = !!(c && c.right); tallpx = clamp(Math.min(H * 0.21, W * 0.125), 104, 190); sx = Math.max(0.1, (tallpx * 0.62 + 18) / W); if (!st.wantRight) sx = 1 - sx; sy = 0.85; }
    ndc.set(sx * 2 - 1, 1 - sy * 2); ray.setFromCamera(ndc, camera);
    const o = ray.ray.origin, d = ray.ray.direction, far = Math.min(d.y < -0.004 ? -o.y / d.y : 1e9, camera.position.distanceTo(look) * 0.9);
    T.copy(o).addScaledVector(d, far); T.y = 0;
    camera.getWorldDirection(q); st.to = tallpx / TALLNESS * 2 * Math.max(1, q.dot(T.clone().sub(o))) * Math.tan(camera.fov * Math.PI / 360) / H;
  }
  /** Every frame, with the camera where it will be drawn from. */
  function ride(dt, t) {
    if (st.mode === "wait") { if (!st.go || (intro < 0.86 && !reduced)) return; P.copy(T); st.size = st.to; st.right = st.wantRight; st.mode = reduced ? "ride" : "rise"; st.u = 0; drop(P.x, P.z, 0.15, t); on.rise?.(); }
    rider.visible = raft.visible = refl.visible = pool.visible = true;
    const far = P.distanceTo(T) > st.size * 7;
    if (st.mode === "ride" && !reduced && (st.right !== st.wantRight || far)) { st.mode = "dive"; st.u = 0; drop(P.x, P.z, 0.13, t); on.dive?.(); }
    if (st.mode === "dive") { st.u += dt / 0.34; st.y = -smooth(st.u) * 1.12; if (st.u >= 1) { P.copy(T); V.set(0, 0, 0); st.size = st.to; st.right = st.wantRight; st.mode = "rise"; st.u = 0; drop(P.x, P.z, 0.15, t); } }
    else if (st.mode === "rise") { st.u += dt / 0.8; st.y = -(1 - pop(st.u)) * 1.12; P.copy(T); if (st.u >= 1) { st.y = 0; st.mode = "ride"; st.dip = t; on.land?.(); } }
    else if (reduced) { P.copy(T); st.size = st.to; }
    else {     // a spring holds him to his spot: he lags a little behind the camera and swings back in
      V.x += ((T.x - P.x) * 38 - V.x * 9.5) * dt; V.z += ((T.z - P.z) * 38 - V.z * 9.5) * dt; P.x += V.x * dt; P.z += V.z * dt;
      st.size += (st.to - st.size) * (1 - Math.exp(-dt * 6));
    }
    const S = st.size, speed = V.length() / S; rightV.set(1, 0, 0).applyQuaternion(camera.quaternion); const across = V.dot(rightV) / S;
    if (speed > 1 && !st.moving) { st.moving = true; on.move?.(Math.sign(across) || 1); } else if (speed < 0.25 && st.moving) { st.moving = false; on.stop?.(); }
    if (speed > 1.5 && t - st.wake > 0.3 && st.mode === "ride") { st.wake = t; drop(P.x, P.z, 0.055, t); }
    st.roll += (clamp(-across * 0.1, -0.42, 0.42) - st.roll) * (1 - Math.exp(-dt * 9));
    // the jump: up and down again, the raft dips as he lands and the sea answers
    const ju = (t - st.j0) / st.jd, jy = ju > 0 && ju < 1 ? 4 * ju * (1 - ju) * st.jh : 0;
    if (ju >= 1 && !st.landed) { st.landed = true; st.dip = t; drop(P.x, P.z, 0.1, t); on.land?.(); }
    const a = t - st.dip, dip = a < 2 ? -0.07 * Math.exp(-a * 3.2) * Math.cos(a * 13) : 0, bob = reduced ? 0 : Math.sin(t * 1.25) * 0.022, tilt = reduced ? 0 : Math.sin(t * 0.9 + 1) * 0.03;
    const yaw = Math.atan2(camera.position.x - P.x, camera.position.z - P.z), feet = (0.075 + bob + dip + st.y + jy) * S, under = clamp(1 + st.y * 2.2);
    raft.position.set(P.x, (bob + dip + Math.min(0, st.y)) * S, P.z); raft.scale.setScalar(S); raft.rotation.set(tilt * 0.6, yaw, tilt + st.roll * 0.5, "YXZ");
    rider.position.set(P.x, feet, P.z); rider.scale.setScalar(S); rider.rotation.set(0, yaw, tilt + st.roll, "YXZ");
    refl.position.set(P.x, -(feet + (0.5 - FOOT) * S), P.z); refl.scale.set(S, -S, 1); refl.rotation.set(0, yaw, -(tilt + st.roll), "YXZ"); refl.material.uniforms.uK.value = under;
    pool.position.x = P.x; pool.position.z = P.z; pool.scale.setScalar(S * 2.6); pool.material.opacity = 0.3 * under;
    // where he is on the page: his words hang beside him, and the page knows where to find him
    camera.updateMatrixWorld(); q.set(P.x, feet, P.z).project(camera); box.x = (q.x * 0.5 + 0.5) * W; box.y = (0.5 - q.y * 0.5) * H;
    q.set(P.x, feet + TALLNESS * S, P.z).project(camera); box.h = Math.max(1, box.y - (0.5 - q.y * 0.5) * H); box.on = st.mode === "ride" || st.mode === "rise" && st.u > 0.5;
    if (pin) {
      const side = tall ? "t" : box.x > W / 2 ? "r" : "l"; if (side !== st.side) { st.side = side; pin.dataset.side = side; }
      const ax = side === "l" ? box.x + box.h * 0.46 : box.x - box.h * 0.46, ay = box.y - box.h * 0.46;
      pin.style.transform = `translate3d(${ax.toFixed(1)}px,${ay.toFixed(1)}px,0)`; pin.classList.toggle("off", !box.on);
    }
  }
  rq = {
    aim, ride, on, box, start: () => { st.go = true; },
    /** He jumps: `h` in his own heights. */
    jump: (h = 0.5, d = 0.6) => { if (reduced || st.mode !== "ride") return; st.j0 = clock.elapsedTime; st.jh = h; st.jd = d; st.landed = false; },
    /** Whether a point of the page (client x, y) is on him. */
    hit: (x, y) => { if (!box.on) return false; const b = canvas.getBoundingClientRect(), dx = (x - b.left - box.x) / (box.h * 0.5), dy = (y - b.top - (box.y - box.h * 0.5)) / (box.h * 0.62); return dx * dx + dy * dy < 1; },
    get riding() { return st.mode === "ride"; }, get tall() { return tall; },
  };
  return rq;
}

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
// an inner page looks at one thing: where its middle is, half its width and half its height (with a little of its reflection), and the side the camera stands on
const VIEWS = {
  features: { at: [-0.5, 3.7, 30.2], rx: 5.7, ry: 4.3, from: [-0.22, 0, 1] }, docs: { at: [-4, 2, 9], rx: 4.2, ry: 1.9, from: [-0.2, 0.03, 1] }, cli: { at: [-4, 2, 9], rx: 4.2, ry: 1.9, from: [0.25, 0.05, 1] },
  download: { at: [0, 4.8, 0], rx: 7.7, ry: 6.3, from: [0.02, -0.03, 1], low: true }, changelog: { at: [0, 4.8, 0], rx: 7.7, ry: 6.3, from: [0.2, -0.04, 1] }, api: { at: [0, 4.8, 0], rx: 7.7, ry: 6.3, from: [-0.24, -0.02, 1] },
  models: { at: [-9.4, 4.7, 0], rx: 5.8, ry: 4.9, from: [0, 0, 1] }, plugins: { at: [-9.6, 0.9, 7], rx: 2.9, ry: 1.9, from: [0.5, 0.26, 1] }, lost: { at: [0, 4.8, 0], rx: 7.7, ry: 6.3, from: [0, -0.03, 1], low: true },
};
const caps = [...document.querySelectorAll(".w-cap")].map((el) => ({ el, a: +el.dataset.a, b: +el.dataset.b, right: el.classList.contains("w-right") }));
const rail = document.getElementById("rail"), count = document.getElementById("count"), hint = document.getElementById("hint");
const sec = document.getElementById("world-sec") || document.querySelector(".world.w-banner"), banner = sec.classList.contains("w-banner"), page = sec.dataset.view;
if (banner && page === "features") { panel.position.set(0, 0, 30); panel.rotation.y = -0.18; }     // on its own page the window stands in front of the mark, so nothing lies behind the words
const view = VIEWS[page] || VIEWS.changelog, side = new THREE.Vector3().fromArray(view.from).normalize(), fit = { d: 30, k: 20, sx: 0, sy: 0 };
let target = 0, prog = 0, px = 0, py = 0, tx = 0, ty = 0, W = 1, H = 1, tall = false;
const readScroll = () => { if (banner) return; const max = sec.offsetHeight - innerHeight; target = max > 0 ? clamp(-sec.getBoundingClientRect().top / max) : 0; };
addEventListener("scroll", readScroll, { passive: true });
const ptr = { x: 0, y: 0, moved: false, last: 0 }, ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
addEventListener("pointermove", (e) => { tx = e.clientX / innerWidth - 0.5; ty = e.clientY / innerHeight - 0.5; ptr.x = e.clientX; ptr.y = e.clientY; ptr.moved = true; }, { passive: true });
function resize() {
  W = canvas.clientWidth || innerWidth; H = canvas.clientHeight || innerHeight; tall = W / H < 0.9;
  renderer.setSize(W, H, false); camera.aspect = W / H; camera.fov = tall ? 48 : 36; camera.updateProjectionMatrix(); readScroll();
  caps.forEach((c) => (c.top = c.el.offsetTop / H));
  if (banner) place();
}
/** An inner page: find where its words are, take the largest clear part of the picture beside or above them, and stand the camera so the subject fills that part. */
function place() {
  const b = canvas.getBoundingClientRect(), rg = document.createRange(); let right = 0, top = 1e9;
  sec.querySelectorAll(":scope > section :is(h1, .lead, .kicker, .eyebrow, .cta-row, [data-install], .dl-card)").forEach((el) => {
    let q = el; if (!el.matches(".dl-card")) { rg.selectNodeContents(el); q = rg; } q = q.getBoundingClientRect(); if (!q.width || !q.height) return;
    right = Math.max(right, q.right - b.left); top = Math.min(top, q.top - b.top);
  });
  const head = 70, pad = 14, strip = b.height < sec.offsetHeight - 2;     // on a narrow screen the picture is a strip above the words
  const spots = strip ? [[pad, head, W - pad, H * 0.74]] : [[Math.max(pad, right + 30), head, W - pad, H - pad], [pad, head, W - pad, Math.min(H, top) - 12]];
  let k = 0, g = spots[0];
  for (const q of spots) { const kq = Math.min((q[2] - q[0]) / (2 * view.rx), (q[3] - q[1]) / (2 * view.ry)); if (kq > k) { k = kq; g = q; } }
  k = Math.max(k, 14 / view.ry);     // never smaller than a thumbnail
  fit.k = k; fit.d = Math.max(5, H / 2 / Math.tan(camera.fov * Math.PI / 360) / (k * 0.94)); fit.sx = ((g[0] + g[2]) / 2 - W / 2) / W; fit.sy = (H / 2 - (g[1] + g[3]) / 2) / H;
  // a banner lays a shade over the scene: a brighter disc stays a moon under it instead of a grey coin; a strip has no shade
  if (strip) air.uDisc.value.set(1.12, 1.14, 1.22); else air.uDisc.value.set(1.45, 1.47, 1.58);
}
if (banner) { setTimeout(place, 1400); new ResizeObserver(() => resize()).observe(sec); }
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
let arrive = reduced ? 1 : 0, intro = reduced ? 1 : 0, risen = reduced ? 1 : 0, shown = -1, frames = 0, fpsT = 0, drawn = false, was = [0, 0, 0];
const pop = (x) => { x = clamp(x); const u = x - 1; return 1 + 2.70158 * u * u * u + 1.70158 * u * u; };
if (!reduced) { tubes.forEach((g) => g.setDrawRange(0, 0)); MOON.set(0, 0.04, -1).normalize(); }
const fpsEl = new URLSearchParams(location.search).has("fps") ? document.body.appendChild(Object.assign(document.createElement("div"), { style: "position:fixed;right:12px;top:80px;z-index:20;font:12px ui-monospace,monospace;color:#9f9" })) : null;
const rises = (g, y, drop, k) => { g.visible = k > 0.002; g.position.y = y - drop * (1 - smooth(k)); };
function frame() {
  const dt = Math.min(0.05, clock.getDelta()), t = clock.elapsedTime;
  // below the tour nothing is drawn: the rest of the page costs no GPU time
  if (sec.getBoundingClientRect().bottom < -40) { requestAnimationFrame(frame); return; }
  prog += (target - prog) * (reduced ? 1 : 1 - Math.exp(-dt * 4.2));
  px += (tx - px) * 0.06; py += (ty - py) * 0.06; arrive = reduced ? 1 : Math.min(1, arrive + dt * 0.6);
  air.uT.value = reduced ? 0 : t;
  // the opening: the moon comes up, the mark draws itself cable by cable and its spheres pop in as the line reaches them
  if (risen < 1 && drawn) { risen = Math.min(1, risen + dt * 0.3); const e = 1 - Math.pow(1 - risen, 3); MOON.set(0, lerp(0.04, 0.17, e), -1).normalize(); moon.position.copy(MOON).multiplyScalar(60); }
  if (intro < 1 && drawn) {
    intro = Math.min(1, intro + dt * 0.5);
    tubes.forEach((g, k) => { const e = smooth((intro - k * 0.09) / 0.72); g.setDrawRange(0, e >= 1 ? Infinity : Math.floor(g.index.count * e / 6) * 6); });
  }
  for (const r of rings) { const age = t - r.t0, f = Math.max(0, 1 - age / 3.4); r.v.z = 0.3 + age * 2.4; r.v.w = r.amp * f * f * Math.min(1, age * 5); }
  if (ptr.moved && t - ptr.last > 0.5 && !reduced) {     // the pointer touches the water where it passes over it
    ptr.moved = false; const b = canvas.getBoundingClientRect(); ndc.set((ptr.x - b.left) / b.width * 2 - 1, -(ptr.y - b.top) / b.height * 2 + 1);
    if (Math.abs(ndc.x) <= 1 && Math.abs(ndc.y) <= 1) { camera.updateMatrixWorld(); ray.setFromCamera(ndc, camera); const o = ray.ray.origin, d = ray.ray.direction, far = d.y < -0.01 ? -o.y / d.y : 1e9; if (far < 70) { drop(o.x + d.x * far, o.z + d.z * far, 0.07, t); ptr.last = t; } }
  }
  if (!reduced && t > star.next) { const left = Math.random() < 0.5 ? -1 : 1; star.t0 = t; star.next = t + 7 + Math.random() * 8; star.x = (Math.random() * 1.2 - 0.6) * W / H; star.y = 0.55 + Math.random() * 0.35; star.dx = left * (0.55 + Math.random() * 0.25); star.dy = -0.2 - Math.random() * 0.12; shoot.material.rotation = Math.atan2(star.dy, star.dx); rq?.on.star?.(star.x); }
  { const u = (t - star.t0) / 0.75; shoot.visible = u >= 0 && u < 1; if (shoot.visible) { const hh = 300 * Math.tan(camera.fov * Math.PI / 360); shoot.position.set((star.x + star.dx * u) * hh, (star.y + star.dy * u) * hh, -300); shoot.scale.set(hh * 0.5 * Math.sin(u * Math.PI), hh * 0.012, 1); shoot.material.opacity = Math.sin(u * Math.PI) * 0.9; } }

  if (banner) {
    const s = clamp(-sec.getBoundingClientRect().top / Math.max(1, sec.offsetHeight)), drift = Math.sin(t * 0.07) * Math.min(0.8, 10 / fit.k);     // a slow drift, never more than a few pixels of the picture
    look.fromArray(view.at); camera.position.copy(look).addScaledVector(side, fit.d * (1 + s * 0.2));
    if (view.low) camera.position.y = 0.9;     // from just over the water, so the moon stands behind the mark however far the camera is
    camera.position.x += drift; camera.position.y += s * 1.6; shiftX = fit.sx; shiftY = fit.sy;
  } else pose(prog);
  if (rq) { camera.lookAt(look); camera.setViewOffset(W, H, -shiftX * W, shiftY * H, W, H); camera.updateMatrixWorld(); rq.aim(); }
  if (arrive < 1) { const e = 1 - Math.pow(1 - arrive, 3); away.subVectors(camera.position, look).multiplyScalar(0.22 * (1 - e)); camera.position.add(away); camera.position.y += 1.6 * (1 - e); }
  const sway = banner ? clamp(fit.d / 30, 0.2, 1) : 1 - 0.7 * smooth((prog - 0.9) / 0.08);
  camera.position.x += (Math.sin(t * 0.21) * 0.12 + px * 0.9) * sway; camera.position.y = Math.max(0.5, camera.position.y + (Math.sin(t * 0.17 + 1.3) * 0.06 - py * 0.4) * sway);
  camera.lookAt(look);
  camera.setViewOffset(W, H, -shiftX * W, shiftY * H, W, H); sky.position.copy(camera.position);

  // the mark: light runs along each cable, and the sphere it reaches answers
  const rush = banner ? 0 : Math.min(1, Math.abs(target - prog) * 16);     // scrolling sends the light faster down the cables
  for (const p of packets) {
    p.boost = Math.max(0, p.boost - dt * 0.5); const head = (p.pos + dt * (0.1 + p.boost * 0.5 + rush * 0.4)) % 1;
    if (head < p.pos && p.k === 2 && intro >= 1) { const a = dots[4].sphere.position, b = dots[5].sphere.position; drop(a.x, a.z, 0.05, t); drop(b.x, b.z, 0.05, t + 0.01); }     // the lowest cable hangs just over the sea: its light stirs the water at both ends
    p.pos = head; p.curve.getPoint(head, p.head.position); p.head.position.z += R * 0.9; p.head.scale.setScalar(intro < 1 ? 0.0001 : (1 + p.boost) * Math.min(1, head * 12, (1 - head) * 12));
  }
  for (const d of dots) {
    const h = packets[d.k].pos, near = d.side ? 1 - h : h, pulse = intro < 1 ? 0 : Math.exp(-near * near * 90), on = intro >= 1 ? 1 : pop((intro - d.k * 0.09 - d.side * 0.62) / 0.2);
    d.mat.emissiveIntensity = 0.3 + pulse * 0.9 + btn.flash * 0.8; d.sphere.scale.setScalar(Math.max(0.0001, on) * (1 + pulse * 0.04)); d.mir.scale.copy(d.sphere.scale); d.halo.material.opacity = (0.06 + pulse * 0.12) * clamp(on);
  }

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

  [[asking, bubble], [working, panel], [here, button]].forEach(([k, g], i) => { if (k > 0.25 && was[i] <= 0.25 && !banner) drop(g.position.x, g.position.z, 0.11, t); was[i] = k; });     // what comes up out of the sea leaves a ring on it

  if (rq) rq.ride(dt, t);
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
    if (chapter !== shown) { shown = chapter; canvas.parentElement.classList.toggle("cap-right", !!caps[chapter].right); if (count) count.textContent = String(chapter + 1).padStart(2, "0"); }
    if (rail) rail.style.transform = `scaleX(${prog.toFixed(4)})`;
    hint?.classList.toggle("w-off", prog > 0.03);
  }
  if (fpsEl) { frames++; fpsT += dt; if (fpsT > 0.5) { fpsEl.textContent = `${Math.round(frames / fpsT)} fps`; frames = 0; fpsT = 0; } }
  requestAnimationFrame(frame);
}

/** Sharpest pixel ratio this GPU draws in under ~8 ms a frame, measured low over the water (the widest view of it). */
function calibrate() {
  const gl = renderer.getContext(), best = Math.min(devicePixelRatio || 1, 1.5);
  if (banner) { look.fromArray(view.at); camera.position.copy(look).addScaledVector(side, 30); } else pose(0);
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
  ratio: () => renderer.getPixelRatio(), guide, keys: KEYS, views: VIEWS, fit, camera, air, renderer, scene,
};
// the version on the last screen comes from the installer the site is serving, like every other page
fetch("/downloads/latest.yml", { cache: "no-cache" }).then((r) => (r.ok ? r.text() : "")).then((t) => {
  const v = /^version:\s*([\w.-]+)/m.exec(t)?.[1];
  if (v) document.querySelectorAll("[data-version]").forEach((el) => { el.textContent = v; });
}).catch(() => {});
