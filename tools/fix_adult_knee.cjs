// Cleans Adult Link's knees in object_link_boy.glb (run once, then `node tools/sync_b64.cjs`).
//
// The N64 thigh piece (mtl_06005E80, welded island below y=1.4) ends in a "mitre": its bottom ring (shared
// with the top of the shin, mtl_06006280) is tilted ~14 degrees, and between that ring and the straight tube above
// there is an extra, narrower ring (the pinch) plus an inner vertex. Together they make a roof-shaped peak
// of stray triangles that sticks out over the shin and a pinched waist just above it.
// Fix (positions, normals and the collapsed vertices' colours only; topology and UVs untouched, nothing blended between pieces; run once on the original file):
//   1. level the shared knee ring (all its vertices to its mean height),
//   2. collapse every other vertex of the thigh (the pinch ring, the inner vertex) onto the nearest knee-ring vertex
//      (their triangles become zero-area, so the thigh is one straight tube straight down to the shin),
//   3. give collapsed vertices the colour of the knee vertex they land on, and point the normals of the moved vertices and of the shin's top ring radially out from the leg axis.
// Works per leg (x>0 and x<0), finding the rings from the geometry.
const fs = require('fs'), path = require('path');
const file = path.join(__dirname, '..', 'object_link_boy.glb');
const buf = fs.readFileSync(file);
const jl = buf.readUInt32LE(12);
const j = JSON.parse(buf.slice(20, 20 + jl).toString());
const binOff = 20 + jl + 8;
const f32 = (i) => { const a = j.accessors[i], bv = j.bufferViews[a.bufferView]; return new Float32Array(buf.buffer, buf.byteOffset + binOff + (bv.byteOffset || 0) + (a.byteOffset || 0), a.count * (a.type === 'VEC3' ? 3 : 1)); };
const idx = (i) => { const a = j.accessors[i], bv = j.bufferViews[a.bufferView]; return new Uint16Array(buf.buffer, buf.byteOffset + binOff + (bv.byteOffset || 0) + (a.byteOffset || 0), a.count); };
const key = (P, i) => [0, 1, 2].map(c => P[i * 3 + c].toFixed(3)).join();

function islands(P, I) {
  const n = P.length / 3, ids = new Map(), w = [];
  for (let i = 0; i < n; i++) { const k = key(P, i); if (!ids.has(k)) ids.set(k, ids.size); w[i] = ids.get(k); }
  const par = [...Array(ids.size).keys()], f = (x) => { while (par[x] !== x) { par[x] = par[par[x]]; x = par[x]; } return x; };
  for (let i = 0; i + 2 < I.length; i += 3) { par[f(w[I[i + 1]])] = f(w[I[i]]); par[f(w[I[i + 2]])] = f(w[I[i]]); }
  const g = new Map();
  for (let i = 0; i < n; i++) { const r = f(w[i]); if (!g.has(r)) g.set(r, []); g.get(r).push(i); }
  return [...g.values()];
}
const u16 = (i) => { const a = j.accessors[i], bv = j.bufferViews[a.bufferView]; return new Uint16Array(buf.buffer, buf.byteOffset + binOff + (bv.byteOffset || 0) + (a.byteOffset || 0), a.count * 4); };
const prims = j.meshes[0].primitives.map(p => ({ p, mat: j.materials[p.material].name, P: f32(p.attributes.POSITION), N: f32(p.attributes.NORMAL), C: u16(p.attributes.COLOR_0), I: idx(p.indices) }));
const THIGH = 'mtl_06005E80', SHIN = 'mtl_06006280';
const pick = (mat, side, maxY) => {
  for (const q of prims) if (q.mat === mat) for (const v of islands(q.P, q.I)) {
    let top = -1e9, xs = 0; for (const i of v) { top = Math.max(top, q.P[i * 3 + 1]); xs += q.P[i * 3]; }
    if (top < maxY && xs * side > 0) return { q, v };
  }
};
const uniq = (isl, test) => { const m = new Map(); for (const i of isl.v) { const y = isl.q.P[i * 3 + 1]; if (test(y)) m.set(key(isl.q.P, i), [isl.q.P[i * 3], y, isl.q.P[i * 3 + 2]]); } return [...m.values()]; };
const ang = (p, c) => Math.atan2(p[2] - c[1], p[0] - c[0]);
const angd = (a, b) => { let d = Math.abs(a - b) % (2 * Math.PI); return d > Math.PI ? 2 * Math.PI - d : d; };

for (const side of [1, -1]) {
  const th = pick(THIGH, side, 1.45), sh = pick(SHIN, side, 1.45);
  if (!th || !sh) throw new Error('leg pieces not found for side ' + side);
  const top = uniq(th, y => y > 1.3);
  const shinTop = uniq(sh, y => y > 0.85);
  const shinKeys = new Set(shinTop.map(p => p.map(v => v.toFixed(3)).join()));
  const knee = uniq(th, y => y < 1.0).filter(p => shinKeys.has(p.map(v => v.toFixed(3)).join()));
  const mid = uniq(th, y => y <= 1.3).filter(p => !shinKeys.has(p.map(v => v.toFixed(3)).join()));
  if (top.length < 4 || knee.length < 4) throw new Error('rings not found');
  const c = [knee.reduce((s, p) => s + p[0], 0) / knee.length, knee.reduce((s, p) => s + p[2], 0) / knee.length];
  const yk = knee.reduce((s, p) => s + p[1], 0) / knee.length;
  const nearest = (list, a) => list.reduce((b, p) => angd(ang(p, c), a) < angd(ang(b, c), a) ? p : b);
  const kneeColor = new Map(); // knee-ring position key -> its vertex colour (RGBA)
  for (const i of th.v) kneeColor.set(key(th.q.P, i), Array.from(th.q.C.slice(i * 4, i * 4 + 4)));
  const colorOf = new Map();
  const target = new Map(); // old position key -> new position
  for (const p of knee) target.set(p.map(v => v.toFixed(3)).join(), [p[0], yk, p[2]]);
  for (const p of mid) { // collapse the pinch + mitre onto the knee ring: those triangles become zero-area, the tube runs straight to the shin
    const t = nearest(top, ang(p, c)), k = nearest(knee, ang(t, c));
    target.set(p.map(v => v.toFixed(3)).join(), [k[0], yk, k[2]]);
    colorOf.set(p.map(v => v.toFixed(3)).join(), kneeColor.get(k.map(v => v.toFixed(3)).join()));
  }
  const touch = new Set([...target.keys()]);
  for (const isl of [th, sh]) for (const i of isl.v) {
    const k = key(isl.q.P, i);
    if (!touch.has(k)) continue;
    const np = target.get(k), P = isl.q.P, N = isl.q.N;
    P[i * 3] = np[0]; P[i * 3 + 1] = np[1]; P[i * 3 + 2] = np[2];
    const dx = np[0] - c[0], dz = np[2] - c[1], l = Math.hypot(dx, dz) || 1;
    if (colorOf.has(k)) for (let c = 0; c < 4; c++) isl.q.C[i * 4 + c] = colorOf.get(k)[c];
    N[i * 3] = dx / l; N[i * 3 + 1] = 0; N[i * 3 + 2] = dz / l;
  }
}
// refresh accessor bounds
for (const q of prims) {
  const a = j.accessors[q.p.attributes.POSITION], mn = [1e9, 1e9, 1e9], mx = [-1e9, -1e9, -1e9];
  for (let i = 0; i < q.P.length; i += 3) for (let c = 0; c < 3; c++) { mn[c] = Math.min(mn[c], q.P[i + c]); mx[c] = Math.max(mx[c], q.P[i + c]); }
  a.min = mn; a.max = mx;
}
const js = Buffer.from(JSON.stringify(j)); const pad = (4 - js.length % 4) % 4;
const jsonChunk = Buffer.concat([js, Buffer.alloc(pad, 0x20)]);
const bin = buf.slice(binOff - 8);
const head = Buffer.alloc(12); buf.copy(head, 0, 0, 12);
const jh = Buffer.alloc(8); jh.writeUInt32LE(jsonChunk.length, 0); jh.writeUInt32LE(0x4E4F534A, 4);
const out = Buffer.concat([head, jh, jsonChunk, bin]); out.writeUInt32LE(out.length, 8);
fs.writeFileSync(file, out);
console.log('wrote', file, out.length);
