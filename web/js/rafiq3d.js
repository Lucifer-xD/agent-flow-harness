// Rafiq in real 3D: one solid glossy character drawn by a ray-marched shader (no library, no model file).
// It turns its head, squashes, hops, blinks, and shows what it feels on its visor. Its shape, eyes, mouth and what it
// wears on top come from the Look. It draws only while something moves: an idle Rafiq costs nothing.

const VERT = `attribute vec2 p; void main(){ gl_Position = vec4(p, 0.0, 1.0); }`;
const FRAG = `
precision highp float;
uniform vec2 uRes; uniform float uT;
uniform vec3 uC1; uniform vec3 uC2;
uniform vec4 uHead;   // -, -, -, hop
uniform vec4 uFace;   // eye x, eye y, blink, happy
uniform vec4 uFx;     // dots (thinking), sleep, talk, squash
uniform vec4 uMore;   // scan (working), floor, flash, -
uniform vec4 uShape;  // half width, half height, half depth, roundness
uniform vec4 uOpt;    // eyes (pill, round, dot, happy), mouth (smile, open, none), on top (tuft, antenna, halo, none), visor
uniform float uZoom;
uniform mat3 uRot;    // how its head is turned, worked out once a frame
const float FLOOR = -0.84;

float smin(float a, float b, float k){ float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0); return mix(b, a, h) - k * h * (1.0 - h); }
float sdRB(vec3 p, vec3 b, float r){ vec3 q = abs(p) - b; return length(max(q, 0.0)) + min(max(q.x, max(q.y, q.z)), 0.0) - r; }
float sdCap(vec3 p, vec3 a, vec3 b, float r){ vec3 pa = p - a, ba = b - a; float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0); return length(pa - ba * h) - r; }

vec3 toHead(vec3 p){
  p.y -= uHead.w;
  float s = uFx.w;
  p.y = (p.y - FLOOR) / (1.0 - s) + FLOOR;
  p.xz /= (1.0 + s * 0.55);
  return uRot * p;
}
// the body is lifted so that its underside stays on its feet, whatever its shape
float lift(){ return uShape.y + uShape.w - 0.66; }
float body(vec3 q){
  float cy = lift(), top = cy + uShape.y + uShape.w;
  float d = sdRB(q - vec3(0.0, cy, 0.0), uShape.xyz, uShape.w);
  if (uOpt.z < 0.5) {
    vec3 t0 = q - vec3(0.0, top - 0.66, 0.0);
    float t = sdCap(t0, vec3(-0.02, 0.60, 0.0), vec3(0.10, 0.86, 0.0), 0.075);
    t = smin(t, sdCap(t0, vec3(0.10, 0.86, 0.0), vec3(0.30, 0.89, 0.0), 0.068), 0.05);
    d = smin(d, t, 0.08);
  } else if (uOpt.z < 1.5) {
    float t = sdCap(q, vec3(0.0, top - 0.05, 0.0), vec3(0.0, top + 0.20, 0.0), 0.034);
    t = smin(t, length(q - vec3(0.0, top + 0.28, 0.0)) - 0.105, 0.03);
    d = smin(d, t, 0.05);
  } else if (uOpt.z < 2.5) {
    vec3 h = q - vec3(0.0, top + 0.15, 0.0);
    d = min(d, length(vec2(length(h.xz) - 0.34, h.y)) - 0.048);
  }
  float f = min(length(q - vec3(-0.30, -0.64, 0.10)) - 0.18, length(q - vec3(0.30, -0.64, 0.10)) - 0.18);
  d = smin(d, f, 0.07);
  // little arms that lift when it is happy
  float ax = uShape.x + uShape.w + 0.04, up = cy - 0.10 + uFace.w * 0.22;
  float a = min(length(q - vec3(-ax, up, 0.10)) - 0.13, length(q - vec3(ax, up, 0.10)) - 0.13);
  return smin(d, a, 0.09);
}
float visor(vec3 q){ vec2 v = abs(q.xy - vec2(0.0, 0.05 + lift())) - vec2(0.30, 0.06); return length(max(v, 0.0)) + min(max(v.x, v.y), 0.0) - 0.215; }
float map(vec3 p){
  vec3 q = toHead(p);
  float d = body(q);
  // the visor sits a hair into the body
  if (uOpt.w > 0.5 && q.z > 0.2) d += 0.022 * smoothstep(0.03, -0.03, visor(q));
  return d * 0.82;
}
vec3 normalAt(vec3 p){
  const vec2 k = vec2(1.0, -1.0);
  const float h = 0.0015;
  return normalize(k.xyy * map(p + k.xyy * h) + k.yyx * map(p + k.yyx * h) + k.yxy * map(p + k.yxy * h) + k.xxx * map(p + k.xxx * h));
}
float march(vec3 ro, vec3 rd, out float near){
  near = 1e3;
  // nothing of it is outside this ball, so most rays stop here
  vec3 oc = ro - vec3(0.0, 0.06 + uHead.w, 0.0);
  float b = dot(oc, rd), c = dot(oc, oc) - 1.9;
  float h = b * b - c;
  if (h < 0.0) return -1.0;
  h = sqrt(h);
  float t = max(0.0, -b - h), end = -b + h;
  for (int i = 0; i < 56; i++) {
    float d = map(ro + rd * t);
    near = min(near, d);
    if (d < 0.0012) return t;
    t += d;
    if (t > end) break;
  }
  return -1.0;
}
float eyeAt(vec2 d, float open){
  float sh;
  if (uOpt.x < 0.5) { float hy = mix(0.006, 0.085, open); sh = length(vec2(d.x, max(abs(d.y) - hy, 0.0))) - 0.056; }
  else if (uOpt.x < 1.5) sh = length(d * vec2(1.0, 1.0 / max(open, 0.1))) - 0.085;
  else if (uOpt.x < 2.5) sh = length(d * vec2(1.0, 1.0 / max(open, 0.1))) - 0.052;
  else sh = 1.0;
  vec2 a = d - vec2(0.0, -0.045);
  float arc = max(abs(length(a) - 0.085) - 0.026, -a.y - 0.01);
  return mix(sh, arc, uOpt.x > 2.5 ? 1.0 : uFace.w);
}
// how much of the face is lit at this point of the visor: eyes, mouth, or the three dots of a thought
float face(vec2 e){
  vec2 o = uFace.xy * vec2(0.085, 0.05);
  float open = 1.0 - uFace.z;
  float lit = 0.0;
  for (int i = 0; i < 2; i++) {
    float sx = i == 0 ? -1.0 : 1.0;
    float sh = eyeAt(e - (vec2(sx * 0.205, 0.015) + o), open);
    lit = max(lit, smoothstep(0.012, -0.012, sh) + 0.22 * exp(-max(sh, 0.0) * 26.0));
  }
  vec2 m = e - vec2(o.x * 0.6, -0.125);
  float rest = 1.0;
  if (uOpt.y < 0.5) rest = max(abs(length(m - vec2(0.0, 0.055)) - 0.06) - 0.012, m.y - 0.018);
  else if (uOpt.y < 1.5) rest = length(m * vec2(1.0, 1.2)) - 0.034;
  float openm = length(m * vec2(1.0, 1.25)) - 0.012 - 0.05 * uFx.z;
  float mouth = smoothstep(0.01, -0.01, mix(rest, openm, clamp(uFx.z * 3.0, 0.0, 1.0)));
  lit = max(lit, mouth * 0.95) * (1.0 - uFx.y * 0.85);
  float dots = 0.0;
  for (int i = 0; i < 3; i++) {
    float fi = float(i);
    float ph = 0.5 + 0.5 * sin(uT * 5.2 - fi * 0.9);
    vec2 c = vec2((fi - 1.0) * 0.20, 0.035 * ph);
    dots = max(dots, (0.35 + 0.65 * ph) * smoothstep(0.012, -0.012, length(e - c) - 0.052));
  }
  return mix(lit, dots, uFx.x);
}
vec3 shade(vec3 p, vec3 rd){
  vec3 n = normalAt(p);
  vec3 q = toHead(p);
  float v = visor(q);
  bool front = q.z > 0.2;
  bool glass = uOpt.w > 0.5 && front && v < 0.0;
  vec3 L = normalize(vec3(0.45, 0.8, 0.62));
  float dif = clamp(dot(n, L), 0.0, 1.0);
  vec3 h = normalize(L - rd);
  float ndh = clamp(dot(n, h), 0.0, 1.0);
  float fre = pow(1.0 - clamp(dot(n, -rd), 0.0, 1.0), 3.0);
  float ao = clamp(0.55 + 0.45 * (map(p + n * 0.16) / 0.16 / 0.82), 0.0, 1.0);
  vec3 r = reflect(rd, n);
  float sky = smoothstep(0.1, 0.95, r.y);
  float window = smoothstep(0.06, 0.0, abs(r.x - 0.35) - 0.16) * smoothstep(0.08, 0.0, abs(r.y - 0.52) - 0.2);
  vec2 e = q.xy - vec2(0.0, 0.05 + lift());
  vec3 col;
  if (glass) {
    col = vec3(0.004, 0.005, 0.007) + 0.03 * sky + 0.22 * window + pow(ndh, 90.0) * 1.1 + fre * 0.3 * uC1;
    // working: a band of light sweeps the visor
    col += uMore.x * 0.10 * uC1 * smoothstep(0.16, 0.0, abs(e.x - (fract(uT * 0.55) * 1.6 - 0.8)));
    col += face(e) * mix(vec3(1.0), uC1, 0.3) * 1.5;
    col += uMore.z * uC1 * 0.9;
  } else {
    float tone = smoothstep(-0.45, 0.55, dot(n, normalize(vec3(-0.45, 0.65, 0.55))));
    float top = smoothstep(-0.75, 0.7, q.y);
    vec3 alb = mix(uC2, uC1, clamp(tone * 0.55 + top * 0.6, 0.0, 1.0));
    float crown = q.y - (lift() + uShape.y + uShape.w);
    float glow = 0.0;
    if (uOpt.z > 1.5 && uOpt.z < 2.5 && crown > 0.06) { alb = mix(uC1, vec3(1.0, 0.93, 0.62), 0.75); glow = 0.3; }   // the halo is its own light
    if (uOpt.z > 0.5 && uOpt.z < 1.5 && crown > 0.17) alb = uC2;                                                       // the ball on the antenna
    col = alb * (0.26 + 0.9 * dif) * ao + alb * glow;
    col += alb * 0.22 * clamp(-n.y, 0.0, 1.0);                                  // its own colour, back off the floor
    col += pow(ndh, 70.0) * 0.9 + 0.09 * window + 0.05 * sky;
    col += pow(clamp(dot(n, normalize(vec3(-0.75, 0.3, -0.55))), 0.0, 1.0), 2.0) * 0.5 * mix(uC1, vec3(1.0), 0.65);   // a light behind it
    col += fre * 0.30 * mix(uC1, vec3(1.0), 0.6);
    if (uOpt.w > 0.5) col *= 1.0 - 0.5 * smoothstep(0.035, 0.0, abs(v)) * step(0.2, q.z);   // the seam around the visor
    else if (front) col = mix(col, vec3(0.012, 0.014, 0.018), clamp(face(e), 0.0, 1.0) * 0.94);   // no visor: its face is drawn on its colour
    col += uMore.z * uC1 * 0.35;
  }
  return col * mix(1.0, 0.42, uFx.y);
}
void main(){
  vec2 uv = (gl_FragCoord.xy * 2.0 - uRes) / min(uRes.x, uRes.y);
  vec3 ro = vec3(0.0, 0.22, 4.1);
  vec3 ta = vec3(0.0, mix(0.02, -0.16, uMore.y), 0.0);
  vec3 f = normalize(ta - ro), rt = normalize(cross(f, vec3(0.0, 1.0, 0.0))), up = cross(rt, f);
  vec3 rd = normalize(f * 3.0 * uZoom + uv.x * rt + uv.y * up);
  float near;
  float t = march(ro, rd, near);
  vec4 outc = vec4(0.0);
  float px = 2.6 / min(uRes.x, uRes.y);
  if (t > 0.0) {
    outc = vec4(shade(ro + rd * t, rd), 1.0);
  } else {
    // a soft edge where the ray only just missed
    float edge = smoothstep(px * 1.6, 0.0, near);
    if (uMore.y > 0.5 && rd.y < 0.0) {
      float tf = (FLOOR - ro.y) / rd.y;
      vec3 fp = ro + rd * tf;
      float fade = smoothstep(2.3, 0.7, length(fp.xz));
      float sh = smoothstep(1.25, 0.15, length((fp.xz - vec2(0.0, 0.05)) * vec2(1.0, 1.7))) * (1.0 - clamp(uHead.w * 1.6, 0.0, 0.7));
      vec3 col = uC1 * 0.10 * sh;
      float alpha = sh * 0.62;
      // the floor is polished: it shows the character upside down, fading with height
      vec3 r2 = vec3(rd.x, -rd.y, rd.z);
      float n2; float t2 = march(fp + vec3(0.0, 0.002, 0.0), r2, n2);
      if (t2 > 0.0) {
        vec3 hp = fp + r2 * t2;
        float k = 0.34 * exp(-(hp.y - FLOOR) * 1.5);
        col += shade(hp, r2) * k;
        alpha = max(alpha, k * 1.6);
      }
      outc = vec4(col, clamp(alpha, 0.0, 1.0)) * fade;
    }
    if (edge > 0.0) { vec3 ec = mix(uC2, uC1, 0.5) * 0.8; outc = mix(outc, vec4(ec, 1.0), edge * 0.85); }
  }
  gl_FragColor = vec4(pow(outc.rgb / (1.0 + 0.18 * outc.rgb), vec3(0.4545)), outc.a);
}`;

const hex = (h) => { const n = parseInt(String(h || "#3fcf8e").slice(1), 16) || 0; return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255].map((v) => Math.pow(v, 2.2)); };
const SHAPES = { pebble: [0.34, 0.24, 0.22, 0.42], round: [0.14, 0.12, 0.10, 0.60], square: [0.50, 0.42, 0.30, 0.22] };
const EYES = ["pill", "round", "dot", "happy"], MOUTHS = ["smile", "open", "none"], TOPS = ["tuft", "antenna", "halo", "none"];
const at = (list, v) => Math.max(0, list.indexOf(v));

/**
 * A live Rafiq on `canvas`, or null when this computer cannot draw it (no WebGL): the caller shows the flat face then.
 * `floor`: a polished floor under it. `max`: the most pixels across it is drawn at.
 */
export function createRafiq(canvas, { floor = true, zoom = 1, max = 760 } = {}) {
  let gl = null, prog = null;
  try {
    gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: false, antialias: false, preserveDrawingBuffer: true, powerPreference: "low-power" });
    if (!gl) return null;
    const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
    prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG)); gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
  } catch (e) { console.warn("Rafiq 3D is off:", e?.message || e); return null; }
  gl.useProgram(prog);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(prog, "p"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  const U = {}; for (const n of ["uRes", "uT", "uC1", "uC2", "uHead", "uFace", "uFx", "uMore", "uShape", "uOpt", "uZoom", "uRot"]) U[n] = gl.getUniformLocation(prog, n);
  gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

  // every value is a spring: set a target and it gets there with a little life
  const S = {};
  for (const [n, k, d] of [["yaw", 120, 16], ["pitch", 120, 16], ["roll", 90, 12], ["hop", 260, 13], ["eyeX", 220, 22], ["eyeY", 220, 22], ["blink", 900, 50],
    ["happy", 160, 20], ["dots", 140, 22], ["sleep", 40, 12], ["talk", 500, 32], ["squash", 320, 11], ["scan", 100, 20], ["flash", 60, 14], ["spin", 46, 9.5]]) S[n] = { v: 0, vel: 0, to: 0, k, d };
  let c1 = hex("#3fcf8e"), c2 = hex("#1f9d6b"), shape = SHAPES.pebble, opt = [0, 0, 0, 1];
  let state = "awake", raf = 0, last = 0, look = [0, 0], talking = false, alive = true, lost = false;
  const t0 = performance.now();

  // roll, then pitch, then yaw: the three turns as one matrix
  const turn = () => {
    const f = (x, y, z) => {
      let c = Math.cos(S.roll.v), n = Math.sin(S.roll.v); [x, y] = [c * x - n * y, n * x + c * y];
      c = Math.cos(S.pitch.v); n = Math.sin(S.pitch.v); [y, z] = [c * y - n * z, n * y + c * z];
      c = Math.cos(S.yaw.v + S.spin.v); n = Math.sin(S.yaw.v + S.spin.v); [x, z] = [c * x - n * z, n * x + c * z];
      return [x, y, z];
    };
    return [...f(1, 0, 0), ...f(0, 1, 0), ...f(0, 0, 1)];
  };
  const size = () => {
    const r = canvas.getBoundingClientRect(), dpr = Math.min(2, (window.devicePixelRatio || 1) * 1.15);
    // a smooth solid needs no more than this many pixels across; past it the cost climbs and the eye sees nothing new
    const fit = Math.min(1, max / Math.max(1, Math.max(r.width, r.height) * dpr));
    const w = Math.max(2, Math.round(r.width * dpr * fit)), h = Math.max(2, Math.round(r.height * dpr * fit));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, canvas.width, canvas.height);
  };
  const clamp01 = (v) => Math.min(1, Math.max(0, v));
  const draw = (time) => {
    if (!alive || lost) return;
    size();
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(U.uRes, canvas.width, canvas.height);
    gl.uniform1f(U.uT, (time - t0) / 1000);
    gl.uniform3fv(U.uC1, c1); gl.uniform3fv(U.uC2, c2);
    gl.uniform4f(U.uHead, 0, 0, 0, Math.max(0, S.hop.v));
    gl.uniform4f(U.uFace, S.eyeX.v, S.eyeY.v, clamp01(S.blink.v), clamp01(S.happy.v));
    gl.uniform4f(U.uFx, clamp01(S.dots.v), clamp01(S.sleep.v), Math.max(0, S.talk.v), S.squash.v);
    gl.uniform4f(U.uMore, clamp01(S.scan.v), floor ? 1 : 0, Math.max(0, S.flash.v), 0);
    gl.uniform4fv(U.uShape, shape); gl.uniform4fv(U.uOpt, opt);
    gl.uniform1f(U.uZoom, zoom);
    gl.uniformMatrix3fv(U.uRot, false, turn());
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
  const busy = () => state === "thinking" || state === "working" || talking;
  const tick = (time) => {
    raf = 0;
    if (!alive) return;
    const dt = Math.min(0.033, (time - last) / 1000 || 0.016); last = time;
    if (state === "working") { S.squash.to = 0.03 * Math.sin(time / 380); S.eyeX.to = 0.55 * Math.sin(time / 520); }
    if (talking) S.talk.to = 0.55 + 0.45 * Math.sin(time / 70) * Math.sin(time / 190);
    let moving = busy() && !document.hidden;
    for (const s of Object.values(S)) {
      s.vel += ((s.to - s.v) * s.k - s.vel * s.d) * dt; s.v += s.vel * dt;
      if (Math.abs(s.to - s.v) > 0.0006 || Math.abs(s.vel) > 0.004) moving = true;
    }
    draw(time);
    if (moving) raf = requestAnimationFrame(tick);
  };
  const wake = () => { if (!raf && alive) { last = performance.now(); raf = requestAnimationFrame(tick); } };
  const pose = () => {
    const awake = state === "awake";
    S.dots.to = state === "thinking" ? 1 : 0;
    S.scan.to = state === "working" ? 1 : 0;
    S.sleep.to = state === "asleep" ? 1 : 0;
    S.blink.to = state === "asleep" ? 1 : state === "working" ? 0.3 : 0;
    S.roll.to = state === "waiting" ? 0.2 : state === "thinking" ? -0.07 : 0;
    S.yaw.to = awake ? look[0] * 0.55 : state === "working" ? -0.12 : 0;
    S.pitch.to = state === "asleep" ? 0.2 : state === "thinking" ? -0.16 : state === "working" ? 0.12 : awake ? look[1] * 0.3 : 0;
    S.eyeX.to = awake ? look[0] : 0;
    S.eyeY.to = awake ? -look[1] : state === "working" ? -0.6 : 0;
    if (state !== "working") S.squash.to = 0;
    wake();
  };
  const style = (L) => {
    if (!L) return;
    c1 = hex(L.body); c2 = hex(L.body2);
    shape = SHAPES[L.shape] || SHAPES.pebble;
    opt = [at(EYES, L.eyes), at(MOUTHS, L.mouth), at(TOPS, L.extra), L.face === "bare" ? 0 : 1];
  };
  const onLost = (e) => { e.preventDefault(); lost = true; };
  const onBack = () => { lost = false; };   // the page is redrawn by whoever owns it; nothing is kept on the card
  canvas.addEventListener("webglcontextlost", onLost);
  canvas.addEventListener("webglcontextrestored", onBack);
  const ro = new ResizeObserver(() => wake());
  ro.observe(canvas);
  const onShow = () => { if (!document.hidden && busy()) wake(); };
  document.addEventListener("visibilitychange", onShow);

  const api = {
    canvas,
    get lost() { return lost; },
    floor: (on) => { floor = on; wake(); },
    zoom: (z) => { zoom = z; wake(); },
    /** Its shape, face and colours, from the Look. `quiet`: no flash (a colour being dragged). */
    style: (L, quiet = true) => { style(L); if (!quiet) { S.flash.v = 0.5; S.squash.vel = 2.2; } wake(); },
    state: (s) => { if (s !== state) { state = s; pose(); } return api; },
    get current() { return state; },
    look: (x, y) => { look = [Math.max(-1, Math.min(1, x)), Math.max(-1, Math.min(1, y))]; if (state === "awake") pose(); },
    blink: () => { if (state !== "awake") return; S.blink.to = 1; wake(); setTimeout(() => { if (state === "awake") { S.blink.to = 0; wake(); } }, 110); },
    hop: (p = 1) => { S.hop.vel = 5.2 * p; S.squash.vel = -2.6 * p; wake(); },
    poke: () => { S.squash.vel = 4.6; S.blink.to = 1; wake(); setTimeout(() => { S.blink.to = state === "asleep" ? 1 : state === "working" ? 0.3 : 0; wake(); }, 240); },
    nod: () => { S.pitch.vel = 2.4; wake(); },
    joy: (ms = 1100) => { S.happy.to = 1; api.hop(1); setTimeout(() => api.hop(0.7), 330); wake(); setTimeout(() => { S.happy.to = 0; wake(); }, ms); },
    spin: (turns = 1) => { S.spin.to += Math.PI * 2 * turns; wake(); },
    flash: () => { S.flash.v = 0.9; wake(); },
    talk: (on) => { if (talking === !!on) return; talking = !!on; if (!on) S.talk.to = 0; wake(); },
    draw: () => draw(performance.now()),
    /** A still picture of it at rest, turned a little, as any Look. */
    portrait: (L, yaw = -0.32) => {
      const keep = {}, was = [c1, c2, shape, opt];
      for (const n in S) { keep[n] = S[n].v; S[n].v = 0; }
      S.yaw.v = yaw; S.pitch.v = 0.06; S.eyeX.v = yaw < 0 ? -0.5 : 0.5;
      style(L);
      draw(performance.now());
      let url = "";
      try { url = canvas.toDataURL("image/png"); } catch { url = ""; }
      [c1, c2, shape, opt] = was;
      for (const n in S) S[n].v = keep[n];
      return url;
    },
    destroy: () => {
      alive = false; cancelAnimationFrame(raf); ro.disconnect();
      document.removeEventListener("visibilitychange", onShow);
      canvas.removeEventListener("webglcontextlost", onLost); canvas.removeEventListener("webglcontextrestored", onBack);
      try { gl.getExtension("WEBGL_lose_context")?.loseContext(); } catch { /* already gone */ }
    },
  };
  pose();
  return api;
}
