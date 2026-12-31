// Rafiq in real 3D: one solid glossy character drawn by a ray-marched shader (no library, no model file).
// It turns its head, squashes, hops, blinks, and shows what it feels with its face and its whole body. Its body (a box,
// a ball, a ghost, a robot…), shape, eyes, mouth, what it has on top and what it wears come from the Look. It draws only
// while something moves: an idle Rafiq costs nothing.
// Since 1.86 his own look is an ink stone with an open face, bone-white eyes and a crest: three strands in the colours of
// AFH's mark, each ending in a point. The crest is how he shows what he is doing: still when awake, pulsing while he
// thinks, lit along its length while he works, raised when he waits for you, down when he sleeps; one strand beats when
// a job of his ends. No dots and no scan line anywhere: on a look that keeps the visor, AFH's own mark works across it. Each body is its own small program, built in the background the
// first time it shows: one program holding every body took the graphics driver 7 to 14 seconds to build on Windows.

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
uniform vec4 uOpt;    // eyes (pill, round, dot, happy), mouth (smile, open, none), on top (tuft, antenna, halo, none, cat, bunny, bear, horns), visor
uniform vec4 uMood;   // mood (1 love, 2 surprise, 3 sad, 4 laugh, 5 wink), how much of it, -, -
uniform vec4 uKind;   // -, -, legs, how high it floats. KIND (its body) and WEAR (what it wears) are built into each program, so the
                      // graphics card only ever runs the code of the one body it shows
uniform vec3 uC3;     // the colour of what it wears
uniform float uZoom;
uniform mat3 uRot;    // how its head is turned, worked out once a frame
uniform vec4 uPl;     // its plume: how far it swings sideways, how far it is stretched, -, -
uniform vec3 uPa;     // the point at the tip of each strand: how much bigger it is right now
uniform vec3 uPr;     // the point at the root of each strand, the same
uniform vec3 uPt;     // where the light that runs along each strand is (0 its root, 1 its tip; below 0: none)
uniform vec3 uEye;    // the colour its eyes are lit in
uniform vec4 uMat;    // its finish: how strong the highlight is, how tight, the light behind it, how much of the room it mirrors
uniform float uLit;     // 1: with no visor, its eyes are lit in their own colour (a dark body)
uniform sampler2D uMk;   // the AFH mark, drawn fresh each frame while it thinks or works
uniform float uMkOn;     // how much of its visor the mark has taken
const float FLOOR = -0.84;
float sdEll(vec3 p, vec3 r){ float k0 = length(p / r), k1 = length(p / (r * r)); return k0 * (k0 - 1.0) / max(k1, 1e-4); }

float smin(float a, float b, float k){ float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0); return mix(b, a, h) - k * h * (1.0 - h); }
float sdRB(vec3 p, vec3 b, float r){ vec3 q = abs(p) - b; return length(max(q, 0.0)) + min(max(q.x, max(q.y, q.z)), 0.0) - r; }
float sdCap(vec3 p, vec3 a, vec3 b, float r){ vec3 pa = p - a, ba = b - a; float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0); return length(pa - ba * h) - r; }
// a cone with round ends standing up from p (its base radius r1, its tip r2, h tall)
float sdRCone(vec3 p, float r1, float r2, float h){
  vec2 q = vec2(length(p.xz), p.y);
  float b = (r1 - r2) / h, a = sqrt(1.0 - b * b), k = dot(q, vec2(-b, a));
  if (k < 0.0) return length(q) - r1;
  if (k > a * h) return length(q - vec2(0.0, h)) - r2;
  return dot(q, vec2(a, b)) - r1;
}
vec3 tilt(vec3 p, float a){ float c = cos(a), s = sin(a); return vec3(c * p.x - s * p.y, s * p.x + c * p.y, p.z); }
float dot2(vec2 v){ return dot(v, v); }
float sdHeart(vec2 p){
  p.x = abs(p.x);
  if (p.y + p.x > 1.0) return sqrt(dot2(p - vec2(0.25, 0.75))) - sqrt(2.0) / 4.0;
  return sqrt(min(dot2(p - vec2(0.0, 1.0)), dot2(p - 0.5 * max(p.x + p.y, 0.0)))) * sign(p.x - p.y);
}
float mood(float id){ return uMood.y * (1.0 - step(0.5, abs(uMood.x - id))); }
// ears and horns: a pair, one each side of its top
float ears(vec3 q, float top){
  float sad = mood(3.0);
  q.x = abs(q.x);                                    // both sides at once
  float ex = min(uShape.x + uShape.w * 0.35, 0.5);
#if TOP == 4
  return sdRCone(tilt(q - vec3(ex * 0.82, top - 0.12, 0.0), 0.32 + sad * 0.5), 0.15, 0.035, 0.27);
#elif TOP == 5
  return sdRCone(tilt(q - vec3(ex * 0.5, top - 0.08, -0.02), 0.12 + sad * 1.25), 0.085, 0.07, 0.5);
#elif TOP == 6
  return length(q - vec3(ex * 0.88, top - 0.02, -0.03)) - 0.14;
#else
  return sdRCone(tilt(q - vec3(ex * 0.62, top - 0.08, 0.0), 0.55), 0.075, 0.016, 0.25);
#endif
}

vec3 toHead(vec3 p){
  p.y -= uHead.w + uKind.w;
  float s = uFx.w;
  p.y = (p.y - FLOOR) / (1.0 - s) + FLOOR;
  p.xz /= (1.0 + s * 0.55);
  return uRot * p;
}
// the body is lifted so that its underside stays on its feet, whatever its shape
float lift(){ return uShape.y + uShape.w - 0.66 + uKind.z; }
float kind(float id){ return abs(float(KIND) - id) < 0.5 ? 1.0 : 0.0; }
vec3 radii(){ return uShape.xyz + uShape.w; }
// its body alone: only the code of its own kind is in this program
float core(vec3 q){
  vec3 c = q - vec3(0.0, lift(), 0.0), R = radii();
#if KIND == 1
  return sdEll(c, R);                                                               // ball
#elif KIND == 2
  float d = sdEll(c + vec3(0.0, R.y * 0.3, 0.0), vec3(R.x, R.y * 1.3, R.z) * 0.96);  // ghost: a bell, its hem in waves
  float hem = -R.y * 1.0 + 0.07 * sin(atan(c.z, c.x) * 7.0 + uT * 2.2);
  return max(d, hem - c.y);
#elif KIND == 3
  float s = 1.0 + 0.2 * clamp(c.y / R.y, -1.0, 1.0);                                // egg: narrow on top
  return sdEll(vec3(c.x * s, c.y, c.z * s), R) / s;
#elif KIND == 6
  float d = sdEll(c, R * vec3(0.8, 0.86, 0.86));                                    // cloud: puffs
  d = smin(d, length(c - vec3(-R.x * 0.78, -R.y * 0.22, 0.0)) - R.y * 0.6, 0.12);
  d = smin(d, length(c - vec3(R.x * 0.78, -R.y * 0.22, 0.0)) - R.y * 0.6, 0.12);
  d = smin(d, length(c - vec3(-R.x * 0.3, R.y * 0.5, -0.05)) - R.y * 0.56, 0.12);
  return smin(d, length(c - vec3(R.x * 0.34, R.y * 0.42, -0.05)) - R.y * 0.5, 0.12);
#elif KIND == 7
  float s = 1.0 - 0.24 * clamp(c.y / R.y, -1.0, 1.0);                               // pear
  return sdEll(vec3(c.x * s, c.y, c.z * s), R) / s;
#else
  return sdRB(c, uShape.xyz, uShape.w);                                             // box, robot, the mushroom's stem
#endif
}
float topOf(){ return lift() + uShape.y + uShape.w + kind(5.0) * 0.3 + kind(6.0) * 0.12; }
// the mushroom's cap
float cap(vec3 q){
#if KIND == 5
  vec3 R = radii(), c = q - vec3(0.0, lift() + uShape.y + uShape.w - 0.06, 0.0);
  return max(sdEll(c, vec3(R.x + 0.24, 0.38, R.z + 0.24)), -c.y - 0.02);
#else
  return 1e3;
#endif
}
// what it wears: only that one thing is in this program
float acc(vec3 q){
#if WEAR == 0
  return 1e3;
#else
  float cy = lift(), top = topOf();
  vec3 R = radii();
  float fz = R.z * mix(0.94, 1.0, kind(0.0) + kind(4.0) + kind(5.0)) + 0.03;
  vec3 f = q - vec3(0.0, 0.065 + cy, fz);
#if WEAR == 1 || WEAR == 2
  float d = sdCap(f, vec3(-0.08, 0.03, 0.0), vec3(0.08, 0.03, 0.0), 0.017);
  vec3 g = f; g.x = abs(g.x) - 0.205;                                               // both sides at once
  d = min(d, length(vec2(length(g.xy) - 0.125, g.z)) - 0.021);
#if WEAR == 2
  d = min(d, max(length(g.xy) - 0.125, abs(g.z) - 0.01));
#endif
  vec3 m = q; m.x = abs(m.x);
  return min(d, sdCap(m, vec3(0.33, 0.075 + cy, fz - 0.01), vec3(R.x + 0.02, 0.1 + cy, -0.1), 0.016));
#elif WEAR == 3
  vec3 c = q - vec3(0.0, top - 0.13, 0.0);
  float dome = max(sdEll(c, vec3(R.x * 0.9 + 0.02, 0.27, R.z * 0.9 + 0.02)), -c.y);
  float brim = max(sdEll(q - vec3(0.0, top - 0.11, R.z * 0.78), vec3(0.36, 0.026, 0.44)), R.z * 0.4 - q.z);
  return min(dome, brim);
#elif WEAR == 4
  float r0 = max(R.x, R.y) + 0.07;
  vec3 b = q - vec3(0.0, cy, 0.0);
  float d = max(length(vec2(length(b.xy) - r0, b.z)) - 0.032, -b.y);
  vec3 m = b; m.x = abs(m.x);
  return min(d, sdCap(m, vec3(R.x - 0.03, 0.0, 0.0), vec3(r0, 0.0, 0.0), 0.15));
#elif WEAR == 5
  vec3 g = q - vec3(0.0, cy - R.y * 0.62, fz * 0.9);
  vec3 m = g; m.x = abs(m.x);
  return min(length(g) - 0.045, sdRCone(tilt(m, 1.5708), 0.03, 0.085, 0.14));
#elif WEAR == 6
  vec3 c = q - vec3(0.0, top - 0.04, 0.0);
  float tri = abs(fract(atan(c.z, c.x) * 5.0 / 6.2832) - 0.5) * 2.0;
  float shell = abs(length(c.xz) - 0.27) - 0.028;
  return max(shell, max(-c.y, c.y - (0.1 + 0.15 * tri)));
#elif WEAR == 7
  vec3 t = tilt(q - vec3(0.08, top - 0.07, 0.0), -0.22);
  return min(sdRCone(t, 0.17, 0.012, 0.42), length(t - vec3(0.0, 0.45, 0.0)) - 0.05);
#else
  vec3 fc = vec3(R.x * 0.42, top + 0.07, 0.12), g = q - fc;                        // a flower
  float d = sdCap(q, vec3(R.x * 0.34, top - 0.1, 0.06), fc, 0.018);
  vec2 pp = g.xy; float an = atan(pp.y, pp.x), sec = 1.2566;                        // five petals, by folding the angle
  an = mod(an - 0.3 + sec * 0.5, sec) - sec * 0.5;
  vec2 pf = length(pp) * vec2(cos(an), sin(an));
  d = min(d, sdEll(vec3(pf - vec2(0.1, 0.0), g.z), vec3(0.075, 0.055, 0.03)));
  return min(d, length(g - vec3(0.0, 0.0, 0.02)) - 0.05);
#endif
#endif
}
float body(vec3 q){
  float cy = lift(), top = topOf();
#if KIND == 5
  float d = min(core(q), cap(q));
#else
  float d = core(q);
#endif
#if TOP == 0
  {
    vec3 t0 = q - vec3(0.0, top - 0.66, 0.0);
    float t = sdCap(t0, vec3(-0.02, 0.60, 0.0), vec3(0.10, 0.86, 0.0), 0.075);
    t = smin(t, sdCap(t0, vec3(0.10, 0.86, 0.0), vec3(0.30, 0.89, 0.0), 0.068), 0.05);
    d = smin(d, t, 0.08);
  }
#elif TOP == 1
  {
    float t = sdCap(q, vec3(0.0, top - 0.05, 0.0), vec3(0.0, top + 0.20, 0.0), 0.034);
    t = smin(t, length(q - vec3(0.0, top + 0.28, 0.0)) - 0.105, 0.03);
    d = smin(d, t, 0.05);
  }
#elif TOP == 2
  {
    vec3 h = q - vec3(0.0, top + 0.15, 0.0);
    d = min(d, length(vec2(length(h.xz) - 0.34, h.y)) - 0.048);
  }
#elif TOP >= 4 && TOP < 8
  d = smin(d, ears(q, top), TOP == 7 ? 0.03 : 0.06);
#endif
#if KIND == 4
  // a robot stands on two legs with flat feet
  vec3 m = q; m.x = abs(m.x);
  float bot = cy - uShape.y - uShape.w + 0.04;
  d = smin(d, sdCap(m, vec3(0.2, bot, 0.04), vec3(0.2, -0.74, 0.04), 0.055), 0.04);
  d = min(d, sdRB(m - vec3(0.21, -0.79, 0.09), vec3(0.08, 0.02, 0.12), 0.03));
#elif KIND != 2 && KIND != 6
  float f = min(length(q - vec3(-0.30, -0.64, 0.10)) - 0.18, length(q - vec3(0.30, -0.64, 0.10)) - 0.18);
  d = smin(d, f, 0.07);
#endif
  // little arms: up when it is happy or excited, down when it is sad
  float ax = uShape.x + uShape.w + 0.04 + kind(6.0) * 0.12, up = cy - 0.10 + max(uFace.w, uMore.w) * 0.24 - mood(3.0) * 0.12;
  float a = min(length(q - vec3(-ax, up, 0.10)) - 0.13, length(q - vec3(ax, up, 0.10)) - 0.13);
  return smin(d, a, 0.09);
}
#if TOP == 8
// its plume: three strands of the AFH mark planted in its head, each from a point to a point. They lean the way Arabic is read.
vec3 lin(vec3 c){ return pow(c, vec3(2.2)); }
// each strand has its own gesture, like the three in the mark: a tall arch, a soft S, a short flick
void plCtl(float i, out vec3 a, out vec3 b, out vec3 c, out vec3 d){
  float top = topOf(), k = 1.0 - 0.2 * i;
  if (i < 0.5)      { a = vec3( 0.105, top - 0.035, -0.02); b = vec3( 0.175, top + 0.300, -0.02); c = vec3( 0.000, top + 0.585, -0.02); d = vec3(-0.330, top + 0.470, -0.02); }
  else if (i < 1.5) { a = vec3(-0.045, top - 0.035,  0.05); b = vec3( 0.030, top + 0.215,  0.05); c = vec3(-0.250, top + 0.200,  0.05); d = vec3(-0.520, top + 0.305,  0.05); }
  else              { a = vec3(-0.195, top - 0.040,  0.00); b = vec3(-0.200, top + 0.115,  0.00); c = vec3(-0.420, top + 0.000,  0.00); d = vec3(-0.650, top + 0.105,  0.00); }
  b.x += uPl.x * 0.12 * k; c.x += uPl.x * 0.55 * k; d.x += uPl.x * k;
  b.y += uPl.y * 0.10 * k; c.y += uPl.y * 0.55 * k; d.y += uPl.y * k;
}
// how far q is from strand i, and how far along it (0 its root, 1 its tip) the nearest place is
float plOne(vec3 q, float i, out float along){
  vec3 a, b, c, d; plCtl(i, a, b, c, d);
  float dist = 1e3; vec3 p0 = a; along = 0.0;
  for (int k = 1; k <= 7; k++) {
    float t = float(k) / 7.0, u = 1.0 - t;
    vec3 p1 = u * u * u * a + 3.0 * u * u * t * b + 3.0 * u * t * t * c + t * t * t * d;
    vec3 pa = q - p0, ba = p1 - p0; float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0);
    float dk = length(pa - ba * h) - 0.050;
    if (dk < dist) { dist = dk; along = (float(k) - 1.0 + h) / 7.0; }
    p0 = p1;
  }
  float tip = length(q - d) - 0.088 * (1.0 + 0.30 * (i < 0.5 ? uPa.x : i < 1.5 ? uPa.y : uPa.z));
  if (tip < dist) { dist = tip; along = 1.0; }
  float root = length(q - a) - 0.068 * (1.0 + 0.25 * (i < 0.5 ? uPr.x : i < 1.5 ? uPr.y : uPr.z));
  if (root < dist) { dist = root; along = 0.0; }
  return dist;
}
float plume(vec3 q, out float id, out float along){
  id = 0.0; along = 0.0;
  if (q.y < topOf() - 0.13) return 1e3;
  float d = 1e3;
  for (int i = 0; i < 3; i++) { float al; float di = plOne(q, float(i), al); if (di < d) { d = di; id = float(i); along = al; } }
  return d;
}
// the mark's own colours: each strand runs from the colour of its first point to the colour of its last
vec3 plCol(float id, float along){
  vec3 a = id < 0.5 ? vec3(1.0, 0.694, 0.122) : id < 1.5 ? vec3(1.0, 0.467, 0.278) : vec3(1.0, 0.239, 0.541);
  vec3 b = id < 0.5 ? vec3(1.0, 0.478, 0.239) : id < 1.5 ? vec3(1.0, 0.290, 0.408) : vec3(0.878, 0.086, 0.604);
  return lin(mix(a, b, along));
}
#endif
float visor(vec3 q){ vec2 v = abs(q.xy - vec2(0.0, 0.05 + lift())) - vec2(0.30, 0.06); return length(max(v, 0.0)) + min(max(v.x, v.y), 0.0) - 0.215; }
float map(vec3 p){
  vec3 q = toHead(p);
  float d = body(q);
  // the visor sits a hair into the body
  if (uOpt.w > 0.5 && q.z > 0.2) d += 0.022 * smoothstep(0.03, -0.03, visor(q));
#if WEAR != 0
  d = min(d, acc(q));
#endif
#if TOP == 8
  { float pi, pa; d = min(d, plume(q, pi, pa)); }
#endif
  return d * 0.82;
}
// four samples in a loop, so the shader holds map() once here and not four times (that is what made it slow to build)
vec3 normalAt(vec3 p){
  vec3 n = vec3(0.0);
  for (int i = 0; i < 4; i++) {
    vec3 e = 0.5773 * (2.0 * vec3(float((i + 3) / 2 - 2 * ((i + 3) / 4)), float(i / 2 - 2 * (i / 4)), float(i - 2 * (i / 2))) - 1.0);
    n += e * map(p + e * 0.0015);
  }
  return normalize(n);
}
// its reflection in the floor only needs its rough shape
float mapLite(vec3 p){ return core(toHead(p)) * 0.82; }
float marchLite(vec3 ro, vec3 rd){
  float t = 0.0;
  for (int i = 0; i < 40; i++) {
    float d = mapLite(ro + rd * t);
    if (d < 0.004) return t;
    t += d;
    if (t > 2.6) break;
  }
  return -1.0;
}
float march(vec3 ro, vec3 rd, out float near, out vec3 np){
  near = 1e3; np = ro;
  // nothing of it is outside this ball, so most rays stop here
  vec3 oc = ro - vec3(0.0, 0.1 + uHead.w + uKind.w, 0.0);
  float b = dot(oc, rd), c = dot(oc, oc) - (TOP == 8 ? 2.9 : 2.1);
  float h = b * b - c;
  if (h < 0.0) return -1.0;
  h = sqrt(h);
  float t = max(0.0, -b - h), end = -b + h;
  for (int i = 0; i < 56; i++) {
    float d = map(ro + rd * t);
    if (d < near) { near = d; np = ro + rd * t; }
    if (d < 0.0012) return t;
    t += d;
    if (t > end) break;
  }
  return -1.0;
}
float eyeBase(vec2 d, float open){
  float sh;
  if (uOpt.x < 0.5) { float hy = mix(0.006, 0.085, open); sh = length(vec2(d.x, max(abs(d.y) - hy, 0.0))) - 0.056; }
  else if (uOpt.x < 1.5) sh = length(d * vec2(1.0, 1.0 / max(open, 0.1))) - 0.085;
  else if (uOpt.x < 2.5) sh = length(d * vec2(1.0, 1.0 / max(open, 0.1))) - 0.052;
  else sh = 1.0;
  vec2 a = d - vec2(0.0, -0.045);
  float arc = max(abs(length(a) - 0.085) - 0.026, -a.y - 0.01);
  return mix(sh, arc, uOpt.x > 2.5 ? 1.0 : uFace.w);
}
float eyeAt(vec2 d, float open, float sx){
  float e = eyeBase(d, open);
  if (uMood.y < 0.01) return e;
  vec2 a = d - vec2(0.0, -0.045);
  float closed = max(abs(length(a) - 0.085) - 0.026, -a.y - 0.01);   // ^ ^
  float alt = e;
  if (uMood.x < 1.5) { vec2 h = d / 0.16; h.y += 0.55; alt = sdHeart(h) * 0.16; }                  // love: hearts
  else if (uMood.x < 2.5) alt = length(d) - 0.1;                                                     // surprise: wide open
  else if (uMood.x < 3.5) alt = max(length(d) - 0.075, d.y - (0.012 - sx * d.x * 0.55));            // sad: the outer side droops
  else if (uMood.x < 4.5) alt = closed;                                                              // laugh
  else if (sx > 0.0) alt = closed;                                                                   // wink
  return mix(e, alt, uMood.y);
}
// how much of the face is lit at this point of the visor: eyes, mouth, or the three dots of a thought
float face(vec2 e){
  vec2 o = uFace.xy * vec2(0.085, 0.05);
  float open = 1.0 - uFace.z;
  float lit = 0.0;
  for (int i = 0; i < 2; i++) {
    float sx = i == 0 ? -1.0 : 1.0;
    float sh = eyeAt(e - (vec2(sx * 0.205, 0.015) + o), open, sx);
    lit = max(lit, smoothstep(0.012, -0.012, sh) + 0.22 * exp(-max(sh, 0.0) * 26.0));
  }
  vec2 m = e - vec2(o.x * 0.6, -0.125);
  float rest = 1.0;
  if (uOpt.y < 0.5) rest = max(abs(length(m - vec2(0.0, 0.055)) - 0.06) - 0.012, m.y - 0.018);
  else if (uOpt.y < 1.5) rest = length(m * vec2(1.0, 1.2)) - 0.034;
  if (uMood.y > 0.01) {
    float alt = rest;
    if (uMood.x > 1.5 && uMood.x < 2.5) alt = abs(length(m * vec2(1.0, 0.8)) - 0.05) - 0.016;                       // O
    else if (uMood.x > 2.5 && uMood.x < 3.5) alt = max(abs(length(m - vec2(0.0, -0.075)) - 0.06) - 0.012, -m.y - 0.028);   // frown
    else if (uMood.x > 3.5 && uMood.x < 4.5) alt = max(length(m - vec2(0.0, 0.012)) - 0.085, m.y - 0.012);           // a big laugh
    else alt = max(abs(length(m - vec2(0.0, 0.055)) - 0.07) - 0.014, m.y - 0.018);                                  // a wide smile
    rest = mix(rest, alt, uMood.y);
  }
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
#if KIND == 0
  if (uLit > 0.5) {
    vec3 nl = uRot * n; vec2 bq = q.xy - vec2(0.0, lift());
    float onBody = step(abs(bq.x), uShape.x + uShape.w) * step(abs(bq.y), uShape.y + uShape.w);
    nl.xy += 0.8 * bq * smoothstep(0.7, 1.0, abs(nl.z)) * onBody;
    n = normalize(nl) * uRot;
  }
#endif
  float v = visor(q);
  bool front = q.z > 0.2;
  float da = acc(q), dc = cap(q);
  bool worn = da < 0.006, capped = !worn && dc < 0.006;
  bool glass = uOpt.w > 0.5 && front && v < 0.0 && !worn && !capped;
  float pid = 0.0, pal = 0.0; bool onPl = false;
#if TOP == 8
  onPl = !worn && plume(q, pid, pal) < 0.012;
  if (onPl) glass = false;
#endif
  vec3 L = normalize(vec3(0.45, 0.8, 0.62));
  float dif = clamp(dot(n, L), 0.0, 1.0);
  vec3 h = normalize(L - rd);
  float ndh = clamp(dot(n, h), 0.0, 1.0);
  float fre = pow(1.0 - clamp(dot(n, -rd), 0.0, 1.0), 3.0);
  float ao = mix(0.62, 1.0, smoothstep(FLOOR, FLOOR + 0.5, p.y)) * mix(0.8, 1.0, clamp(n.y * 0.5 + 0.5, 0.0, 1.0));   // darker near the floor and underneath
  vec3 r = reflect(rd, n);
  float sky = smoothstep(0.1, 0.95, r.y);
  float window = smoothstep(0.06, 0.0, abs(r.x - 0.35) - 0.16) * smoothstep(0.08, 0.0, abs(r.y - 0.52) - 0.2);
  vec2 e = q.xy - vec2(0.0, 0.05 + lift());
  vec3 col;
  if (glass) {
    col = vec3(0.004, 0.005, 0.007) + 0.03 * sky + 0.22 * window + pow(ndh, 90.0) * 1.1 + fre * 0.3 * uC1;
    // working: a band of light sweeps the visor
    col += uMore.x * 0.10 * uC1 * smoothstep(0.16, 0.0, abs(e.x - (fract(uT * 0.55) * 1.6 - 0.8)));
    col += face(e) * uEye * 1.5 * (1.0 - uMkOn);
    if (uMkOn > 0.004) {                                                      // the mark, across the visor
      vec2 mu = vec2(e.x / 0.80 + 0.5, 0.5 - e.y / 0.4667);
      if (mu.x > 0.0 && mu.x < 1.0 && mu.y > 0.0 && mu.y < 1.0) { vec4 tx = texture2D(uMk, mu); col += pow(tx.rgb, vec3(2.2)) * tx.a * uMkOn * 2.0; }
    }
    float warm = max(mood(1.0), mood(4.0));
    if (warm > 0.0) {
      float ch = smoothstep(0.075, 0.0, length((vec2(abs(e.x), e.y) - vec2(0.3, -0.08)) * vec2(1.0, 1.6)));
      col += ch * warm * vec3(1.0, 0.32, 0.42) * 0.55;
    }
    float tear = mood(3.0);
    if (tear > 0.0) {
      float ty = -0.06 - fract(uT * 0.45) * 0.14;
      col += tear * smoothstep(0.024, 0.0, length((e - vec2(-0.26, ty)) * vec2(1.4, 1.0))) * vec3(0.45, 0.75, 1.0);
    }
    col += uMore.z * uC1 * 0.9;
  } else {
    float tone = smoothstep(-0.45, 0.55, dot(n, normalize(vec3(-0.45, 0.65, 0.55))));
    float top = smoothstep(-0.75, 0.7, q.y);
    vec3 alb = mix(uC2, uC1, clamp(tone * 0.55 + top * 0.6, 0.0, 1.0));
    float crown = q.y - topOf();
    float glow = 0.0, shine = 0.9;
    if (uOpt.z > 1.5 && uOpt.z < 2.5 && crown > 0.06) { alb = mix(uC1, vec3(1.0, 0.93, 0.62), 0.75); glow = 0.3; }   // the halo is its own light
    if (uOpt.z > 0.5 && uOpt.z < 1.5 && crown > 0.17) alb = uC2;                                                       // the ball on the antenna
    if (uOpt.z > 6.5 && uOpt.z < 7.5 && crown > -0.02) alb = mix(vec3(0.96, 0.92, 0.84), uC2, 0.15);                                 // horns
    if (uOpt.z > 3.5 && uOpt.z < 5.5 && crown > 0.02 && q.z > 0.0) alb = mix(alb, vec3(1.0, 0.7, 0.76), 0.45 * smoothstep(0.0, 0.08, q.z));   // pink inside the ears
#if KIND == 5
    if (capped) {                                                                // a red cap with white spots
      alb = mix(uC3 * 0.8, uC3, smoothstep(-0.2, 0.4, n.y));
      vec3 sp = normalize(q - vec3(0.0, lift() + uShape.y + uShape.w, 0.0));
      float dots = 0.0;
      for (int i = 0; i < 7; i++) { float fi = float(i); vec3 c = normalize(vec3(sin(fi * 2.4) * 0.8, 0.55 + 0.3 * cos(fi * 1.7), cos(fi * 2.4) * 0.8)); dots = max(dots, smoothstep(0.93, 0.95, dot(sp, c))); }
      alb = mix(alb, vec3(0.97, 0.95, 0.9), dots);
    }
#endif
#if WEAR != 0
    if (worn) {
      float a = float(WEAR);
      vec3 g = q - vec3(radii().x * 0.42, topOf() + 0.06, 0.12);
      if (a < 1.5) { alb = uC3; shine = 2.0; }                                                         // frames
      else if (a < 2.5) { alb = vec3(0.025, 0.026, 0.03); shine = 2.2; }                                // dark lenses
      else if (a < 3.5 || a > 4.5 && a < 5.5) alb = uC3;                                                // cap, bow tie
      else if (a < 4.5) alb = abs(q.x) > radii().x - 0.04 ? uC3 : vec3(0.04, 0.042, 0.05);             // headphones
      else if (a < 6.5) { alb = vec3(1.0, 0.72, 0.22); shine = 2.6; glow = 0.08; }                     // gold
      else if (a < 7.5) alb = mix(uC3, vec3(0.98, 0.96, 0.92), step(0.5, fract((q.y - topOf()) * 9.0)));   // stripes
      else alb = length(g - vec3(0.0, 0.0, 0.03)) < 0.05 ? vec3(1.0, 0.8, 0.2) : uC3;                // petals, a yellow middle
    }
#endif
    float gp = uMat.y, room = uMat.w;
    vec3 rim = uC1;
    if (onPl) {
#if TOP == 8
      alb = plCol(pid, pal); rim = alb;
      float lt = pid < 0.5 ? uPt.x : pid < 1.5 ? uPt.y : uPt.z;
      glow = 0.20 + 0.85 * smoothstep(0.24, 0.0, abs(pal - lt)) * step(0.0, lt);
      shine = 1.1; gp = 60.0; room = 1.0;
#endif
    } else shine *= uMat.x;
    col = alb * (0.26 + 0.9 * dif) * ao + alb * glow;
    col += alb * 0.22 * clamp(-n.y, 0.0, 1.0);                                  // its own colour, back off the floor
    // on a bare dark face a sharp window reads as a screen, so there it is a soft sheen
    float win = uLit > 0.5 && !onPl ? 0.62 * exp(-dot(r.xy - vec2(0.35, 0.52), r.xy - vec2(0.35, 0.52)) * 7.5) : window;
    col += pow(ndh, gp) * shine + (0.09 * win + 0.05 * sky) * room;
    col += pow(clamp(dot(n, normalize(vec3(-0.75, 0.3, -0.55))), 0.0, 1.0), 2.0) * (onPl ? 0.5 : uMat.z) * mix(rim, vec3(1.0), 0.65);   // a light behind it
    col += fre * 0.30 * mix(rim, vec3(1.0), 0.6);
    if (worn || capped || onPl) {}
    else if (uOpt.w > 0.5) {                                                   // the seam around the visor: a shade on a light body, a hairline of light on a dark one
      float sm = smoothstep(0.035, 0.0, abs(v)) * step(0.2, q.z);
      if (dot(uC1, vec3(0.3, 0.6, 0.1)) < 0.06) col += sm * vec3(0.075, 0.072, 0.07) * (0.55 + 0.45 * n.y); else col *= 1.0 - 0.5 * sm;
    }
    else if (front) { float fl = clamp(face(e), 0.0, 1.0); col = uLit > 0.5 ? mix(col, uEye * mix(1.15, 0.5, uFx.y), smoothstep(0.3, 0.9, fl / (1.0 - uFx.y * 0.85))) : mix(col, vec3(0.012, 0.014, 0.018), fl * 0.94);
      float warm = max(mood(1.0), mood(4.0));                                  // warm cheeks, and a tear, on a face with no visor
      if (warm > 0.0) col = mix(col, vec3(1.0, 0.22, 0.34) * 0.8, 0.6 * warm * smoothstep(0.075, 0.0, length((vec2(abs(e.x), e.y) - vec2(0.335, -0.075)) * vec2(1.0, 1.6))));
      float tear = mood(3.0);
      if (tear > 0.0) col = mix(col, vec3(0.45, 0.75, 1.0), tear * smoothstep(0.024, 0.0, length((e - vec2(-0.205, -0.10 - fract(uT * 0.45) * 0.14)) * vec2(1.4, 1.0))));
    }   // no visor: its face is drawn on its colour
    col += uMore.z * uC1 * 0.35;
  }
  return col * mix(1.0, 0.42, uFx.y);
}
void main(){
  vec2 uv = (gl_FragCoord.xy * 2.0 - uRes) / min(uRes.x, uRes.y);
  vec3 ro = vec3(0.0, 0.22, 4.1);
  vec3 ta = vec3(0.0, mix(0.02, -0.16, uMore.y), 0.0);
#if TOP == 8
  ro.y += 0.12; ta.y += 0.12;                                                  // room for the plume
#if KIND == 5
  ro.y += 0.15; ta.y += 0.15;                                                  // and more over the mushroom's cap
#endif
#endif
  vec3 f = normalize(ta - ro), rt = normalize(cross(f, vec3(0.0, 1.0, 0.0))), up = cross(rt, f);
  vec3 rd = normalize(f * 3.0 * uZoom + uv.x * rt + uv.y * up);
  float near; vec3 np;
  float t = march(ro, rd, near, np);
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
      float sh = smoothstep(1.25, 0.15, length((fp.xz - vec2(0.0, 0.05)) * vec2(1.0, 1.7))) * (1.0 - clamp((uHead.w + uKind.w) * 1.6, 0.0, 0.7));
      vec3 col = uC1 * 0.10 * sh;
      float alpha = sh * 0.62;
      // the floor is polished: it shows the character upside down, fading with height
      vec3 r2 = vec3(rd.x, -rd.y, rd.z);
      float t2 = marchLite(fp + vec3(0.0, 0.002, 0.0), r2);
      if (t2 > 0.0) {
        vec3 hp = fp + r2 * t2;
        float k = 0.34 * exp(-(hp.y - FLOOR) * 1.5);
        col += mix(uC2, uC1, smoothstep(FLOOR, FLOOR + 1.0, hp.y)) * 0.75 * k;
        alpha = max(alpha, k * 1.6);
      }
      outc = vec4(col, clamp(alpha, 0.0, 1.0)) * fade;
    }
    if (edge > 0.0) {
      vec3 ec = mix(uC2, uC1, 0.5) * 0.8;
#if TOP == 8
      { float ei, ea; if (plume(toHead(np), ei, ea) < near / 0.82 + 0.02) ec = plCol(ei, ea) * 0.95; }
#endif
      outc = mix(outc, vec4(ec, 1.0), edge * 0.85);
    }
  }
  gl_FragColor = vec4(pow(outc.rgb / (1.0 + 0.18 * outc.rgb), vec3(0.4545)), outc.a);
}`;

const CREST_ZOOM = 0.84, CREST_ZOOM_TALL = 0.74;
const hex = (h) => { const n = parseInt(String(h || "#34312f").slice(1), 16) || 0; return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255].map((v) => Math.pow(v, 2.2)); };
const SHAPES = { pebble: [0.34, 0.24, 0.22, 0.42], round: [0.14, 0.12, 0.10, 0.60], square: [0.50, 0.42, 0.30, 0.22],
  tall: [0.26, 0.40, 0.20, 0.36], wide: [0.52, 0.18, 0.24, 0.40],
  seed: [0.29, 0.33, 0.23, 0.38], stone: [0.27, 0.19, 0.19, 0.49] };
const KINDS = ["box", "ball", "ghost", "egg", "robot", "mushroom", "cloud", "pear"];
const WEARS = ["none", "glasses", "shades", "cap", "headphones", "bowtie", "crown", "partyhat", "flower"];
const EYES = ["pill", "round", "dot", "happy"], MOUTHS = ["smile", "open", "none"], TOPS = ["tuft", "antenna", "halo", "none", "cat", "bunny", "bear", "horns", "strands"];
/** What he feels when he reacts: the emoji he puts on your message → his face. */
export const MOODS = { love: 1, surprise: 2, sad: 3, laugh: 4, wink: 5 };
export const MOOD_OF = { "❤️": "love", "😍": "love", "🥰": "love", "😘": "love", "💖": "love", "😮": "surprise", "😲": "surprise", "🤯": "surprise", "😱": "surprise",
  "😢": "sad", "🥺": "sad", "😭": "sad", "💔": "sad", "😂": "laugh", "🤣": "laugh", "😆": "laugh", "😄": "laugh", "😉": "wink", "😏": "wink", "😎": "wink",
  "🔥": "hype", "🎉": "hype", "🥳": "hype", "🙏": "bow", "👍": "agree", "👌": "agree", "💯": "agree", "🤔": "think",
  "😹": "laugh", "😻": "love", "😼": "wink", "😿": "sad", "🙀": "surprise", "👀": "surprise", "😅": "laugh", "🫶": "love", "🤗": "love" };
export { KINDS, WEARS };
const at = (list, v) => Math.max(0, list.indexOf(v));

/**
 * A live Rafiq on `canvas`, or null when this computer cannot draw it (no WebGL): the caller shows the flat face then.
 * `floor`: a polished floor under it. `max`: the most pixels across it is drawn at.
 */
export function createRafiq(canvas, { floor = true, zoom = 1, max = 760 } = {}) {
  let gl = null, vs = null, prog = null, U = {};
  const progs = new Map();
  const NAMES = ["uRes", "uT", "uC1", "uC2", "uHead", "uFace", "uFx", "uMore", "uShape", "uOpt", "uZoom", "uRot", "uMood", "uKind", "uC3", "uPl", "uPa", "uPr", "uPt", "uEye", "uMat", "uMk", "uMkOn", "uLit"];
  const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  // one small program per body and thing it wears, built the first time it is needed. The graphics card builds it in
  // the background (KHR_parallel_shader_compile): the page never waits; he keeps his old body until the new one is ready.
  let par = null;
  const build = (kind, wear, top) => {
    const key = `${kind}-${wear}-${top}`;
    let P = progs.get(key);
    if (P) return P;
    const p = gl.createProgram();
    const fs = gl.createShader(gl.FRAGMENT_SHADER);
    gl.shaderSource(fs, FRAG.replace("precision highp float;", `precision highp float;
#define KIND ${kind}
#define WEAR ${wear}
#define TOP ${top}`));
    gl.compileShader(fs);
    gl.attachShader(p, vs); gl.attachShader(p, fs); gl.linkProgram(p);
    P = { p, fs, done: false, bad: false };
    progs.set(key, P);
    return P;
  };
  const ready = (P) => {
    if (P.done || P.bad) return P.done;
    if (par && !gl.getProgramParameter(P.p, par.COMPLETION_STATUS_KHR)) return false;
    if (!gl.getProgramParameter(P.p, gl.LINK_STATUS)) {
      P.bad = true;
      console.warn("Rafiq 3D:", gl.getShaderInfoLog(P.fs) || gl.getProgramInfoLog(P.p));
      return false;
    }
    P.u = {}; for (const n of NAMES) P.u[n] = gl.getUniformLocation(P.p, n);
    P.loc = gl.getAttribLocation(P.p, "p");
    P.done = true;
    return true;
  };
  let polling = 0;
  const use = (kind, wear, top) => {
    let P = build(kind, wear, top);
    if (!ready(P)) {
      if (P.bad) P = build(0, 0, 0);
      else if (!polling) polling = setTimeout(() => { polling = 0; wake(); }, 50);
      if (!ready(P)) return !!prog;
    }
    if (prog !== P.p) { prog = P.p; U = P.u; gl.useProgram(prog); gl.enableVertexAttribArray(P.loc); gl.vertexAttribPointer(P.loc, 2, gl.FLOAT, false, 0, 0); }
    return true;
  };
  try {
    gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: false, antialias: false, preserveDrawingBuffer: true, powerPreference: "low-power" });
    if (!gl) return null;
    vs = sh(gl.VERTEX_SHADER, VERT);
    par = gl.getExtension("KHR_parallel_shader_compile");
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    build(0, 0, 0);   // built in the background; he appears the moment it is ready
  } catch (e) { console.warn("Rafiq 3D is off:", e?.message || e); return null; }
  gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

  // every value is a spring: set a target and it gets there with a little life
  const S = {};
  for (const [n, k, d] of [["yaw", 120, 16], ["pitch", 120, 16], ["roll", 90, 12], ["hop", 260, 13], ["eyeX", 220, 22], ["eyeY", 220, 22], ["blink", 900, 50],
    ["happy", 160, 20], ["dots", 140, 22], ["sleep", 40, 12], ["talk", 500, 32], ["squash", 320, 11], ["scan", 100, 20], ["flash", 60, 14], ["spin", 46, 9.5], ["mood", 150, 17], ["arms", 180, 12], ["float", 30, 6], ["lean", 90, 15], ["plX", 30, 4.6], ["plY", 64, 7], ["mk", 90, 17]]) S[n] = { v: 0, vel: 0, to: 0, k, d };
  let moodId = 0, moodTimer = 0;
  let c1 = hex("#34312f"), c2 = hex("#161514"), c3 = hex("#ff4d5e"), shape = SHAPES.pebble, opt = [0, 0, 0, 1], kindv = [0, 0, 0, 0];
  let bounce = 1;   // how much of a jumper it is (its personality)
  let droop = 0;   // his crest hangs while he is sad
  let eye = null, mat = [1, 70, 0.5, 1], sign = "";   // the eyes' own colour, the finish, and "mark": the AFH mark is its thinking and working face
  const beats = [0, 0, 0]; let aliveSet = [false, false, false];   // a strand's one beat (when it began), and which strands run all the time
  const pulse = { a: [0, 0, 0], r: [0, 0, 0], t: [-1, -1, -1] };
  const mark = markPainter();
  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  let state = "awake", raf = 0, last = 0, look = [0, 0], talking = false, alive = true, lost = false;
  const t0 = performance.now();

  // roll, then pitch, then yaw: the three turns as one matrix
  const turn = () => {
    const f = (x, y, z) => {
      let c = Math.cos(S.roll.v), n = Math.sin(S.roll.v); [x, y] = [c * x - n * y, n * x + c * y];
      c = Math.cos(S.pitch.v + S.lean.v); n = Math.sin(S.pitch.v + S.lean.v); [y, z] = [c * y - n * z, n * y + c * z];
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
    if (!use(kindv[0], kindv[1], opt[2])) return;
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(U.uRes, canvas.width, canvas.height);
    gl.uniform1f(U.uT, (time - t0) / 1000);
    gl.uniform3fv(U.uC1, c1); gl.uniform3fv(U.uC2, c2);
    gl.uniform4f(U.uHead, 0, 0, 0, Math.max(0, S.hop.v));
    gl.uniform4f(U.uFace, S.eyeX.v, S.eyeY.v, clamp01(S.blink.v), clamp01(S.happy.v));
    gl.uniform4f(U.uFx, clamp01(S.dots.v), clamp01(S.sleep.v), Math.max(0, S.talk.v), S.squash.v);
    gl.uniform4f(U.uMore, clamp01(S.scan.v), floor ? 1 : 0, Math.max(0, S.flash.v), clamp01(S.arms.v));
    gl.uniform4f(U.uKind, kindv[0], kindv[1], kindv[2], Math.max(0, kindv[3] + S.float.v));
    gl.uniform3fv(U.uC3, c3);
    gl.uniform4fv(U.uShape, shape); gl.uniform4fv(U.uOpt, opt);
    gl.uniform4f(U.uMood, moodId, clamp01(S.mood.v), 0, 0);
    gl.uniform1f(U.uZoom, zoom * (opt[2] === 8 ? (kindv[0] === 5 ? CREST_ZOOM_TALL : CREST_ZOOM) : 1));   // with his crest he stands a little further back, so it stays in the picture
    gl.uniform4f(U.uPl, S.plX.v, S.plY.v, 0, 0);
    gl.uniform3fv(U.uPa, pulse.a); gl.uniform3fv(U.uPr, pulse.r); gl.uniform3fv(U.uPt, pulse.t);
    gl.uniform3fv(U.uEye, eye || c1.map((v) => 0.7 + 0.3 * v));
    gl.uniform4fv(U.uMat, mat); gl.uniform1f(U.uLit, eye && opt[3] < 0.5 ? 1 : 0);
    const mk = clamp01(S.mk.v);
    if (mk > 0.004) { gl.bindTexture(gl.TEXTURE_2D, tex); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, mark.draw(time / 1000)); }
    gl.uniform1i(U.uMk, 0); gl.uniform1f(U.uMkOn, mk);
    gl.uniformMatrix3fv(U.uRot, false, turn());
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
  const busy = () => state === "thinking" || state === "working" || talking || (moodId === MOODS.sad && S.mood.to > 0);
  const tick = (time) => {
    raf = 0;
    if (!alive) return;
    const dt = Math.min(0.033, (time - last) / 1000 || 0.016); last = time;
    if (state === "working") { S.squash.to = 0.03 * Math.sin(time / 380); S.eyeX.to = 0.55 * Math.sin(time / 520); }
    if (talking) S.talk.to = 0.55 + 0.45 * Math.sin(time / 70) * Math.sin(time / 190);
    let moving = busy() && !document.hidden;
    // the plume follows his head a beat late, like anything light on top of something that moves
    S.plX.vel += (S.roll.vel * 0.55 - S.yaw.vel * 0.30 - S.spin.vel * 0.06) * dt * 9;
    S.plY.vel += (-S.hop.vel * 0.10 + S.squash.vel * 0.35) * dt * 9;
    // each strand's beat is one turn of the mark's own motion: its first point swells, light runs along it, its last point swells
    const all = state === "thinking" || state === "working";
    for (let i = 0; i < 3; i++) {
      let ph = -1;
      if (all || aliveSet[i]) ph = (((time / 1000 + [2.1, 1.05, 0][i]) % 3.2) + 3.2) % 3.2 / 3.2;
      else if (beats[i]) { ph = (time - beats[i]) / 3200; if (ph >= 0.72) { beats[i] = 0; ph = -1; } }
      const k = ph < 0 ? null : markAt(ph);
      pulse.r[i] = k ? (k.sl - 1) / 0.25 : 0; pulse.a[i] = k ? Math.max(0, (k.sr - 1) / 0.3) : 0; pulse.t[i] = k && ph < 0.5 ? k.to : -1;
      if (ph >= 0 && !document.hidden) moving = true;
    }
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
    const ownSign = sign === "mark" || sign === "crest";   // crest: his strands alone say he thinks or works
    S.dots.to = state === "thinking" && !ownSign ? 1 : 0;
    S.scan.to = state === "working" && !ownSign ? 1 : 0;
    S.mk.to = sign === "mark" && (state === "thinking" || state === "working") ? 1 : 0;
    S.sleep.to = state === "asleep" ? 1 : 0;
    S.blink.to = state === "asleep" ? 1 : state === "working" ? 0.3 : 0;
    S.roll.to = state === "waiting" ? 0.2 : state === "thinking" ? -0.07 : 0;
    S.yaw.to = awake ? look[0] * 0.55 : state === "working" ? -0.42 : 0; // at work: turned to it, like a person at a desk
    S.pitch.to = state === "asleep" ? 0.2 : state === "thinking" ? -0.16 : state === "working" ? 0.12 : awake ? look[1] * 0.3 : 0;
    S.eyeX.to = awake ? look[0] : state === "working" ? -0.75 : 0;
    S.eyeY.to = awake ? -look[1] : state === "working" ? -0.6 : 0;
    if (state !== "working") S.squash.to = 0;
    // his crest: up when he waits for you (as a hoopoe raises its own when alert), down when he sleeps or is sad
    S.plY.to = (state === "asleep" ? -0.15 : state === "waiting" ? 0.07 : 0) - droop * 0.13;
    S.plX.to = (state === "asleep" ? -0.06 : state === "waiting" ? 0.2 : 0) - droop * 0.05;
    if (ownSign && state === "thinking") { S.eyeX.to = -0.45; S.eyeY.to = 0.9; }
    wake();
  };
  const style = (L) => {
    if (!L) return;
    c1 = hex(L.body); c2 = hex(L.body2);
    c3 = hex(L.wear2 || "#ff4d5e");
    shape = SHAPES[L.shape] || SHAPES.pebble;
    opt = [at(EYES, L.eyes), at(MOUTHS, L.mouth), at(TOPS, L.extra), L.face === "bare" ? 0 : 1];
    const k = at(KINDS, L.kind);
    kindv = [k, at(WEARS, L.wear), k === 4 ? 0.14 : 0, k === 2 || k === 6 ? 0.13 : 0];
    bounce = L.bounce ?? 1;
    // a face with no visor on a dark body: its eyes are lit in bone white (dark eyes would be lost on it), and its body
    // is a soft stone rather than a glossy toy. Nothing new is kept in the Look for this: it follows from the colours.
    const dark = opt[3] < 0.5 && 0.2126 * c1[0] + 0.7152 * c1[1] + 0.0722 * c1[2] < 0.17;
    eye = L.eye ? hex(L.eye) : dark ? hex("#fff1df") : null;
    mat = L.mat || (dark ? [0.55, 38, 0.9, 0.7] : [1, 70, 0.5, 1]);
    // no dots and no scan line on him any more (1.86): on a visor the AFH mark itself works while he thinks or works; with
    // no visor his eyes stay, look up, and his crest (when he wears it) says it
    sign = L.sign || (opt[3] < 0.5 ? "crest" : "mark");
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
    nod: (p = 1) => { S.pitch.vel = 2.4 * p; wake(); },
    joy: (ms = 1100) => { S.happy.to = 1; api.hop(1); setTimeout(() => api.hop(0.7), 330); wake(); setTimeout(() => { S.happy.to = 0; wake(); }, ms); },
    spin: (turns = 1) => { S.spin.to += Math.PI * 2 * turns; wake(); },
    flash: () => { S.flash.v = 0.9; wake(); },
    /**
     * He feels something for a moment, with his whole body: "love", "surprise", "sad", "laugh", "wink", "hype", "agree",
     * "bow", "think" (or the emoji he reacted with). `strength` below 1 is a hint of it (while you are still typing).
     */
    feel: (what, ms = 2200, strength = 1) => {
      const name = MOODS[what] || ["hype", "agree", "bow", "think"].includes(what) ? what : MOOD_OF[what];
      const p = strength * bounce;
      const arms = (v, hold) => { S.arms.to = v; setTimeout(() => { S.arms.to = 0; wake(); }, hold); };
      if (name === "surprise") { S.plY.vel += 2.6 * strength; S.plX.vel += 3.4 * strength; }
      if (name === "sad" && strength >= 1) { droop = 1; pose(); setTimeout(() => { droop = 0; pose(); }, ms); }
      if (name === "think") { S.roll.to = -0.16; S.eyeY.to = -0.7; S.roll.vel = -1.4 * strength; wake(); setTimeout(() => { S.roll.to = 0; pose(); }, ms); return; }
      if (name === "agree") { api.nod(1.1 * strength); setTimeout(() => api.nod(0.9 * strength), 260); api.hop(0.3 * p); arms(0.5 * strength, 500); wake(); return; }
      if (name === "bow") { S.lean.to = 0.5 * strength; arms(0.4, 900); wake(); setTimeout(() => { S.lean.to = 0; wake(); }, 900); }
      const mood = name === "hype" ? "laugh" : name === "bow" ? "love" : name;
      if (!MOODS[mood]) { api.nod(); return; }
      clearTimeout(moodTimer);
      if (moodId !== MOODS[mood]) S.mood.v = 0;
      moodId = MOODS[mood]; S.mood.to = strength;
      if (strength < 1) { wake(); moodTimer = setTimeout(() => { S.mood.to = 0; wake(); }, ms); return; }
      if (name === "laugh") { arms(1, 1000); [0, 240, 480, 720].forEach((t, i) => setTimeout(() => { api.hop((0.75 - i * 0.12) * p); S.roll.vel = (i % 2 ? -2.2 : 2.2); wake(); }, t)); }
      else if (name === "hype") { arms(1, 1400); api.spin(1); [0, 200, 400, 600, 800].forEach((t) => setTimeout(() => { api.hop(0.7 * p); S.squash.vel = -2.4; wake(); }, t)); }
      else if (name === "love") { arms(1, 1200); api.spin(1); api.hop(0.7 * p); S.squash.vel = -2.2; setTimeout(() => { S.roll.vel = -1.6; wake(); }, 500); }
      else if (name === "surprise") { arms(1, 600); S.squash.vel = 5.4; S.lean.vel = -3.2; S.hop.vel = 3.4 * p; }
      else if (name === "sad") { S.lean.to = 0.22; S.squash.to = 0.05; [0, 90, 180, 270, 360, 450, 540, 630].forEach((t, i) => setTimeout(() => { S.roll.vel = i % 2 ? -0.9 : 0.9; wake(); }, t + 300)); setTimeout(() => { S.lean.to = 0; S.squash.to = 0; wake(); }, ms); }
      else if (name === "wink") { S.roll.vel = 2.0; api.nod(); arms(0.6, 500); }
      wake();
      moodTimer = setTimeout(() => { S.mood.to = 0; wake(); }, ms);
    },
    /** A small thing he does on his own when nothing is going on: his personality shows in which ones. */
    idle: (move) => {
      if (state !== "awake" || moodId && S.mood.to > 0) return;
      const at = (t, f) => setTimeout(() => { f(); wake(); }, t);
      if (move === "bounce") { api.hop(0.45 * bounce); at(260, () => api.hop(0.3 * bounce)); }
      else if (move === "wiggle") [0, 150, 300, 450].forEach((t, i) => at(t, () => { S.roll.vel = i % 2 ? -1.8 : 1.8; }));
      else if (move === "spin") { api.spin(1); api.hop(0.4 * bounce); }
      else if (move === "lookaround") { S.yaw.to = -0.6; S.eyeX.to = -1; at(700, () => { S.yaw.to = 0.6; S.eyeX.to = 1; }); at(1500, () => pose()); }
      else if (move === "float") { S.float.to = 0.09; at(1300, () => { S.float.to = 0; }); }
      else if (move === "squish") { S.squash.vel = 3.4; at(300, () => { S.squash.vel = -2.6; }); }
      else if (move === "stretch") { S.squash.to = -0.08; S.arms.to = 1; S.blink.to = 1; at(900, () => { S.squash.to = 0; S.arms.to = 0; S.blink.to = 0; }); }
      else if (move === "doze") { S.blink.to = 0.8; S.lean.to = 0.18; at(1600, () => { S.blink.to = 0; S.lean.to = 0; api.poke(); }); }
      else if (move === "scan") { S.eyeX.to = -1; at(500, () => { S.eyeX.to = 1; }); at(1000, () => pose()); }
      else if (move === "proud") { S.pitch.to = -0.25; S.roll.to = 0.08; at(1200, () => pose()); }
      else if (move === "groove") [0, 220, 440, 660, 880].forEach((t, i) => at(t, () => { S.roll.vel = i % 2 ? -1.4 : 1.4; S.squash.vel = 1.6; }));
      else if (move === "wave") { S.arms.to = 1; at(700, () => { S.arms.to = 0; }); }
      wake();
    },
    /** He leans in toward what you write (`on`), and his eyes follow along the line (x from -1 to 1). */
    watch: (on, x = 0.8, y = 0.6) => {
      S.lean.to = on ? 0.16 : 0;
      if (on && state === "awake") { S.yaw.to = x * 0.55; S.eyeX.to = x; S.eyeY.to = -y; S.pitch.to = y * 0.25; }
      else pose();
      wake();
    },
    /** One beat of a strand (0 the tallest): something of its job just happened. */
    beat: (i = 0) => { beats[Math.max(0, Math.min(2, i))] = performance.now(); wake(); },
    /** Which strands run all the time: a count (the first n), or one yes/no each. A strand is a job he follows. */
    strands: (a = 0) => { aliveSet = Array.isArray(a) ? [0, 1, 2].map((i) => !!a[i]) : [0, 1, 2].map((i) => i < a); wake(); },
    talk: (on) => { if (talking === !!on) return; talking = !!on; if (!on) S.talk.to = 0; wake(); },
    draw: () => draw(performance.now()),
    /** Whether the body of this Look is built (a portrait of it can be taken now); asking starts the build. */
    isReady: (L) => ready(build(at(KINDS, L.kind), at(WEARS, L.wear), at(TOPS, L.extra))),
    /** Resolves when the body of this Look is built (true) or could not be (false). Build it before a portrait of it. */
    ready: (L) => new Promise((res) => {
      const P = build(at(KINDS, L.kind), at(WEARS, L.wear), at(TOPS, L.extra));
      const check = () => { if (ready(P)) return res(true); if (P.bad) return res(false); setTimeout(check, 30); };
      check();
    }),
    /** A still picture of it at rest, turned a little, as any Look. */
    portrait: (L, yaw = -0.32) => {
      const keep = {}, was = [c1, c2, c3, shape, opt, kindv, bounce];
      for (const n in S) { keep[n] = S[n].v; S[n].v = 0; }
      S.yaw.v = yaw; S.pitch.v = 0.06; S.eyeX.v = yaw < 0 ? -0.5 : 0.5;
      style(L);
      draw(performance.now());
      let url = "";
      try { url = canvas.toDataURL("image/png"); } catch { url = ""; }
      [c1, c2, c3, shape, opt, kindv, bounce] = was;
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

// ---- the AFH mark as a picture that moves: the same paths, colours and timing as the mark in the app (web/js/logo.js, app.css)
const MARK = [
  { y: 28, a: "#ffb11f", b: "#ff7a3d", d: "M46 28 C104 28 108 74 134 74 C160 74 164 28 194 28" },
  { y: 70, a: "#ff7747", b: "#ff4a68", d: "M46 70 C92 70 98 58 120 60 C150 63 152 82 194 70" },
  { y: 112, a: "#ff3d8a", b: "#e0169a", d: "M46 112 C108 112 116 66 146 66 C172 66 170 112 194 112" },
];
// a CSS cubic-bezier(x1, y1, x2, y2) as a function of time
function bez(x1, y1, x2, y2) {
  const f = (a, b, t) => 3 * a * (1 - t) * (1 - t) * t + 3 * b * (1 - t) * t * t + t * t * t;
  return (x) => { let lo = 0, hi = 1; for (let i = 0; i < 22; i++) { const m = (lo + hi) / 2; if (f(x1, x2, m) < x) lo = m; else hi = m; } return f(y1, y2, (lo + hi) / 2); };
}
const LINK = bez(0.65, 0, 0.35, 1), SOFT = bez(0.42, 0, 0.58, 1);
const key = (p, stops, ease) => {      // stops: [at, value] in order
  for (let i = 1; i < stops.length; i++) if (p <= stops[i][0]) { const [a, va] = stops[i - 1], [b, vb] = stops[i]; return b === a ? vb : va + (vb - va) * ease((p - a) / (b - a)); }
  return stops[stops.length - 1][1];
};
/** One strand of the mark at a moment of its 3.2 seconds (p from 0 to 1): what is drawn of it, and how big its two points are. */
function markAt(p) {
  const off = key(p, [[0, 100], [0.38, 0], [0.58, 0], [1, -100]], LINK);
  return { from: off < 0 ? -off / 100 : 0, to: off < 0 ? 1 : 1 - off / 100,
    sl: key(p, [[0, 1], [0.06, 1.25], [0.2, 1], [1, 1]], SOFT),
    sr: key(p, [[0, 0.85], [0.3, 0.85], [0.4, 1.3], [0.58, 1], [1, 0.85]], SOFT),
    or: key(p, [[0, 0.6], [0.3, 0.6], [0.4, 1], [0.58, 1], [1, 0.6]], SOFT) };
}
function markPainter() {
  const c = document.createElement("canvas"); c.width = 480; c.height = 280;
  const x = c.getContext("2d"); let len = null, paths = null;
  const measure = () => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.style.cssText = "position:absolute;width:0;height:0;visibility:hidden"; document.body.appendChild(svg);
    len = MARK.map((m) => { const p = document.createElementNS("http://www.w3.org/2000/svg", "path"); p.setAttribute("d", m.d); svg.appendChild(p); return p.getTotalLength(); });
    svg.remove(); paths = MARK.map((m) => new Path2D(m.d));
  };
  return { canvas: c, draw: (t, still = false) => {
    if (!len) measure();
    x.setTransform(2, 0, 0, 2, 0, 0); x.clearRect(0, 0, 240, 140);
    x.lineWidth = 18; x.lineCap = "round";
    for (const i of [2, 1, 0]) {
      const m = MARK[i], k = still ? { from: 0, to: 1, sl: 1, sr: 1, or: 1 } : markAt((((t + [2.1, 1.05, 0][i]) % 3.2) + 3.2) % 3.2 / 3.2);
      if (k.to - k.from > 0.004) {
        const g = x.createLinearGradient(46, 0, 194, 0); g.addColorStop(0, m.a); g.addColorStop(1, m.b);
        x.strokeStyle = g; x.globalAlpha = 0.92;
        x.setLineDash([(k.to - k.from) * len[i], len[i] * 3]); x.lineDashOffset = -k.from * len[i]; x.stroke(paths[i]);
      }
      x.setLineDash([]); x.globalAlpha = 1; x.fillStyle = m.a; x.beginPath(); x.arc(46, m.y, 15 * k.sl, 0, 7); x.fill();
      x.globalAlpha = k.or; x.fillStyle = m.b; x.beginPath(); x.arc(194, m.y, 15 * k.sr, 0, 7); x.fill(); x.globalAlpha = 1;
    }
    return c;
  } };
}
