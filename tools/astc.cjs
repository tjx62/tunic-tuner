// ASTC LDR 2D decoder to RGBA8, written from the Khronos Data Format Specification (ASTC chapter).
// decode(blocks, width, height, blockW, blockH, srgb) -> Buffer of width*height*4 bytes.

// largest value of each weight range, by [high-precision bit][R]
const WEIGHT_RANGE = [[0, 0, 1, 2, 3, 4, 5, 7], [0, 0, 9, 11, 15, 19, 23, 31]];
const COLOR_RANGE = [5, 7, 9, 11, 15, 19, 23, 31, 39, 47, 63, 79, 95, 127, 159, 191, 255];

// how a range 0..max is coded: { bits, trit, quint }
function coding(max) {
  const levels = max + 1;
  if (levels % 3 === 0) return { bits: Math.log2(levels / 3), trit: true };
  if (levels % 5 === 0) return { bits: Math.log2(levels / 5), quint: true };
  return { bits: Math.log2(levels) };
}
const iseBits = (c, n) => c.bits * n + (c.trit ? Math.ceil(8 * n / 5) : 0) + (c.quint ? Math.ceil(7 * n / 3) : 0);

function getBits(buf, pos, n) {
  let v = 0;
  for (let i = 0; i < n; i++) v |= ((buf[(pos + i) >> 3] >> ((pos + i) & 7)) & 1) << i;
  return v >>> 0;
}

function trits(T) {
  const bit = (v, i) => (v >> i) & 1;
  let C, t0, t1, t2, t3, t4;
  if (((T >> 2) & 7) === 7) { C = (((T >> 5) & 7) << 2) | (T & 3); t4 = 2; t3 = 2; }
  else { C = T & 31; if (((T >> 5) & 3) === 3) { t4 = 2; t3 = bit(T, 7); } else { t4 = bit(T, 7); t3 = (T >> 5) & 3; } }
  if ((C & 3) === 3) { t2 = 2; t1 = bit(C, 4); t0 = (bit(C, 3) << 1) | (bit(C, 2) & (1 - bit(C, 3))); }
  else if (((C >> 2) & 3) === 3) { t2 = 2; t1 = 2; t0 = C & 3; }
  else { t2 = bit(C, 4); t1 = (C >> 2) & 3; t0 = (bit(C, 1) << 1) | (bit(C, 0) & (1 - bit(C, 1))); }
  return [t0, t1, t2, t3, t4];
}
function quints(Q) {
  const bit = (v, i) => (v >> i) & 1;
  let q0, q1, q2, C;
  if (((Q >> 1) & 3) === 3 && ((Q >> 5) & 3) === 0) {
    q2 = (bit(Q, 0) << 2) | ((bit(Q, 4) & (1 - bit(Q, 0))) << 1) | (bit(Q, 3) & (1 - bit(Q, 0)));
    q1 = 4; q0 = 4;
  } else {
    if (((Q >> 1) & 3) === 3) { q2 = 4; C = (((Q >> 3) & 3) << 3) | ((~(Q >> 5) & 3) << 1) | (Q & 1); }
    else { q2 = (Q >> 5) & 3; C = Q & 31; }
    if ((C & 7) === 5) { q1 = 4; q0 = (C >> 3) & 3; } else { q1 = (C >> 3) & 3; q0 = C & 7; }
  }
  return [q0, q1, q2];
}

// integer sequence encoding: n values as { m: low bits, d: trit or quint }
function ise(buf, start, n, c) {
  const out = [], end = start + iseBits(c, n);
  let p = start;
  const read = (k) => { const take = Math.max(0, Math.min(k, end - p)); const v = getBits(buf, p, take); p += k; return v; };
  const group = c.trit ? [2, 2, 1, 2, 1] : c.quint ? [3, 2, 2] : [0];
  while (out.length < n) {
    const m = []; let packed = 0, shift = 0;
    for (const k of group) { m.push(read(c.bits)); packed |= read(k) << shift; shift += k; }
    const d = c.trit ? trits(packed) : c.quint ? quints(packed) : [0];
    m.forEach((x, i) => { if (out.length < n) out.push({ m: x, d: d[i] }); });
  }
  return out;
}

const replicate = (v, from, to) => { let r = 0; for (let s = to - from; s > -from; s -= from) r |= s >= 0 ? v << s : v >> -s; return r; };

// bit patterns of the B term, most significant first ('0' or a letter: b = bit 1 of m, c = bit 2, ...)
const COLOR_T = { 1: ['000000000', 204], 2: ['b000b0bb0', 93], 3: ['cb000cbcb', 44], 4: ['dcb000dcb', 22], 5: ['edcb000ed', 11], 6: ['fedcb000f', 5] };
const COLOR_Q = { 1: ['000000000', 113], 2: ['b0000bb00', 54], 3: ['cb0000cbc', 26], 4: ['dcb0000dc', 13], 5: ['edcb0000e', 6] };
const WEIGHT_T = { 1: ['0000000', 50], 2: ['b000b0b', 23], 3: ['cb000cb', 11] };
const WEIGHT_Q = { 1: ['0000000', 28], 2: ['b0000b0', 13] };
const pattern = (p, m) => [...p].reduce((v, ch) => (v << 1) | (ch === '0' ? 0 : (m >> (ch.charCodeAt(0) - 97)) & 1), 0);

function unquantColor({ m, d }, c) {
  if (!c.trit && !c.quint) return replicate(m, c.bits, 8);
  const [pat, C] = (c.trit ? COLOR_T : COLOR_Q)[c.bits];
  const A = (m & 1) ? 0x1ff : 0;
  const T = (d * C + pattern(pat, m)) ^ A;
  return (A & 0x80) | (T >> 2);
}
function unquantWeight({ m, d }, c) {
  let w;
  if (!c.trit && !c.quint) w = replicate(m, c.bits, 6);
  else if (c.bits === 0) w = c.trit ? [0, 32, 63][d] : [0, 16, 32, 47, 63][d];
  else {
    const [pat, C] = (c.trit ? WEIGHT_T : WEIGHT_Q)[c.bits];
    const A = (m & 1) ? 0x7f : 0;
    w = (A & 0x20) | (((d * C + pattern(pat, m)) ^ A) >> 2);
  }
  return w > 32 ? w + 1 : w;
}

function blockMode(mode) {
  const b = (i) => (mode >> i) & 1, A = (mode >> 5) & 3;
  let W, H, R, D = b(10), P = b(9);
  if (mode & 3) {
    R = b(4) | (b(0) << 1) | (b(1) << 2);
    const B = (mode >> 7) & 3, k = (mode >> 2) & 3;
    if (k === 0) { W = B + 4; H = A + 2; }
    else if (k === 1) { W = B + 8; H = A + 2; }
    else if (k === 2) { W = A + 2; H = B + 8; }
    else if (!b(8)) { W = A + 2; H = b(7) + 6; }
    else { W = b(7) + 2; H = A + 2; }
  } else {
    R = b(4) | (b(2) << 1) | (b(3) << 2);
    const k = (mode >> 7) & 3;
    if (k === 0) { W = 12; H = A + 2; }
    else if (k === 1) { W = A + 2; H = 12; }
    else if (k === 2) { W = A + 6; H = ((mode >> 9) & 3) + 6; D = 0; P = 0; }
    else if (A === 0) { W = 6; H = 10; }
    else if (A === 1) { W = 10; H = 6; }
    else return null;
  }
  if (R < 2) return null;
  return { W, H, D, max: WEIGHT_RANGE[P][R] };
}

function partitionOf(seed, x, y, count, small) {
  if (small) { x <<= 1; y <<= 1; }
  seed += (count - 1) * 1024;
  let p = seed >>> 0;
  p ^= p >>> 15; p = (p - (p << 17)) >>> 0; p = (p + (p << 7)) >>> 0; p = (p + (p << 4)) >>> 0; p ^= p >>> 5;
  p = (p + (p << 16)) >>> 0; p ^= p >>> 7; p ^= p >>> 3; p = (p ^ (p << 6)) >>> 0; p = (p ^ (p >>> 17)) >>> 0;
  const s = [0, 4, 8, 12, 16, 20, 24, 28].map(k => (p >>> k) & 15).map(v => v * v);
  let sh1, sh2;
  if (seed & 1) { sh1 = seed & 2 ? 4 : 5; sh2 = count === 3 ? 6 : 5; }
  else { sh1 = count === 3 ? 6 : 5; sh2 = seed & 2 ? 4 : 5; }
  s.forEach((v, i) => { s[i] = v >> (i & 1 ? sh2 : sh1); });
  const a = (s[0] * x + s[1] * y + (p >>> 14)) & 63, b = (s[2] * x + s[3] * y + (p >>> 10)) & 63;
  const c = count < 3 ? 0 : (s[4] * x + s[5] * y + (p >>> 6)) & 63, d = count < 4 ? 0 : (s[6] * x + s[7] * y + (p >>> 2)) & 63;
  return a >= b && a >= c && a >= d ? 0 : b >= c && b >= d ? 1 : c >= d ? 2 : 3;
}

const clamp = (v) => v < 0 ? 0 : v > 255 ? 255 : v;
function endpoints(cem, v) {
  const bts = (i, j) => { v[j] = (v[j] >> 1) | (v[i] & 0x80); v[i] = (v[i] >> 1) & 0x3f; if (v[i] & 0x20) v[i] -= 0x40; };
  const bc = (r, g, b, a) => [(r + b) >> 1, (g + b) >> 1, b, a];
  const lum = (l, a) => [l, l, l, a];
  let e0, e1;
  switch (cem) {
    case 0: e0 = lum(v[0], 255); e1 = lum(v[1], 255); break;
    case 1: { const l = (v[0] >> 2) | (v[1] & 0xc0); e0 = lum(l, 255); e1 = lum(Math.min(255, l + (v[1] & 0x3f)), 255); break; }
    case 4: e0 = lum(v[0], v[2]); e1 = lum(v[1], v[3]); break;
    case 5: bts(1, 0); bts(3, 2); e0 = lum(v[0], v[2]); e1 = lum(v[0] + v[1], v[2] + v[3]); break;
    case 6: e0 = [(v[0] * v[3]) >> 8, (v[1] * v[3]) >> 8, (v[2] * v[3]) >> 8, 255]; e1 = [v[0], v[1], v[2], 255]; break;
    case 10: e0 = [(v[0] * v[3]) >> 8, (v[1] * v[3]) >> 8, (v[2] * v[3]) >> 8, v[4]]; e1 = [v[0], v[1], v[2], v[5]]; break;
    case 8: case 12: {
      const a0 = cem === 12 ? v[6] : 255, a1 = cem === 12 ? v[7] : 255;
      if (v[1] + v[3] + v[5] >= v[0] + v[2] + v[4]) { e0 = [v[0], v[2], v[4], a0]; e1 = [v[1], v[3], v[5], a1]; }
      else { e0 = bc(v[1], v[3], v[5], a1); e1 = bc(v[0], v[2], v[4], a0); }
      break;
    }
    case 9: case 13: {
      bts(1, 0); bts(3, 2); bts(5, 4);
      if (cem === 13) bts(7, 6);
      const a = cem === 13 ? v[6] : 255, b = cem === 13 ? v[6] + v[7] : 255;
      if (v[1] + v[3] + v[5] >= 0) { e0 = [v[0], v[2], v[4], a]; e1 = [v[0] + v[1], v[2] + v[3], v[4] + v[5], b]; }
      else { e0 = bc(v[0] + v[1], v[2] + v[3], v[4] + v[5], b); e1 = bc(v[0], v[2], v[4], a); }
      break;
    }
    default: return null; // HDR modes
  }
  return [e0.map(clamp), e1.map(clamp)];
}

const ERROR = [255, 0, 255, 255];

// one block into px (blockW*blockH*4); returns false for an illegal block
function block(buf, bw, bh, srgb, px) {
  const fill = (c) => { for (let i = 0; i < bw * bh; i++) px.set(c, i * 4); };
  const mode = getBits(buf, 0, 11);
  if ((mode & 0x1ff) === 0x1fc) { fill([buf[9], buf[11], buf[13], buf[15]]); return true; }
  const bm = blockMode(mode);
  if (!bm || bm.W > bw || bm.H > bh) return false;
  const parts = getBits(buf, 11, 2) + 1, planes = bm.D ? 2 : 1;
  const nWeights = bm.W * bm.H * planes, wc = coding(bm.max), wBits = iseBits(wc, nWeights);
  if (nWeights > 64 || wBits < 24 || wBits > 96 || (parts === 4 && bm.D)) return false;

  let below = 128 - wBits; // fields that sit under the weight data, top down
  const cems = []; let colorStart = 17, seed = 0;
  if (parts === 1) cems.push(getBits(buf, 13, 4));
  else {
    seed = getBits(buf, 13, 10); colorStart = 29;
    const field = getBits(buf, 23, 6);
    if ((field & 3) === 0) for (let i = 0; i < parts; i++) cems.push(field >> 2);
    else {
      const extra = 3 * parts - 4;
      below -= extra;
      const v = (field >> 2) | (getBits(buf, below, extra) << 4);
      for (let i = 0; i < parts; i++) cems.push((((field & 3) - 1 + ((v >> i) & 1)) << 2) | ((v >> (parts + 2 * i)) & 3));
    }
  }
  let ccs = -1;
  if (bm.D) { below -= 2; ccs = getBits(buf, below, 2); }

  const nColor = cems.reduce((s, c) => s + ((c >> 2) + 1) * 2, 0), room = below - colorStart;
  if (nColor > 18) return false;
  let cc = null;
  for (const max of COLOR_RANGE) { const c = coding(max); if (iseBits(c, nColor) <= room) cc = c; }
  if (!cc) return false;
  const colors = ise(buf, colorStart, nColor, cc).map(x => unquantColor(x, cc));
  const ends = [];
  let at = 0;
  for (const cem of cems) {
    const n = ((cem >> 2) + 1) * 2, e = endpoints(cem, colors.slice(at, at + n));
    if (!e) return false;
    ends.push(e); at += n;
  }

  const rev = new Uint8Array(16); // weights are read from the top of the block, bit-reversed
  for (let i = 0; i < 128; i++) rev[i >> 3] |= ((buf[(127 - i) >> 3] >> ((127 - i) & 7)) & 1) << (i & 7);
  const grid = ise(rev, 0, nWeights, wc).map(x => unquantWeight(x, wc));

  const ds = Math.floor((1024 + (bw >> 1)) / (bw - 1)), dt = Math.floor((1024 + (bh >> 1)) / (bh - 1));
  const small = bw * bh < 31, w = [0, 0];
  for (let t = 0; t < bh; t++) for (let s = 0; s < bw; s++) {
    const gs = (ds * s * (bm.W - 1) + 32) >> 6, gt = (dt * t * (bm.H - 1) + 32) >> 6;
    const js = gs >> 4, fs = gs & 15, jt = gt >> 4, ft = gt & 15;
    const w11 = (fs * ft + 8) >> 4, w10 = ft - w11, w01 = fs - w11, w00 = 16 - fs - ft + w11;
    const v0 = js + jt * bm.W;
    for (let p = 0; p < planes; p++) {
      const at = (i, k) => k ? grid[i * planes + p] * k : 0;
      w[p] = (at(v0, w00) + at(v0 + 1, w01) + at(v0 + bm.W, w10) + at(v0 + bm.W + 1, w11) + 8) >> 4;
    }
    const [e0, e1] = ends[parts === 1 ? 0 : partitionOf(seed, s, t, parts, small)];
    const o = (t * bw + s) * 4;
    for (let c = 0; c < 4; c++) {
      const k = w[c === ccs ? 1 : 0];
      const a = (e0[c] << 8) | (srgb ? 0x80 : e0[c]), b = (e1[c] << 8) | (srgb ? 0x80 : e1[c]);
      px[o + c] = (Math.floor((a * (64 - k) + b * k + 32) / 64)) >> 8;
    }
  }
  return true;
}

exports.decode = function (src, width, height, bw, bh, srgb) {
  const out = Buffer.alloc(width * height * 4), px = new Uint8Array(bw * bh * 4);
  const across = Math.ceil(width / bw);
  let bad = 0;
  for (let b = 0; b < across * Math.ceil(height / bh); b++) {
    if (!block(src.subarray(b * 16, b * 16 + 16), bw, bh, srgb, px)) { bad++; for (let i = 0; i < bw * bh; i++) px.set(ERROR, i * 4); }
    const x0 = (b % across) * bw, y0 = Math.floor(b / across) * bh;
    for (let y = 0; y < bh && y0 + y < height; y++)
      out.set(px.subarray(y * bw * 4, (y * bw + Math.min(bw, width - x0)) * 4), ((y0 + y) * width + x0) * 4);
  }
  exports.lastBad = bad;
  return out;
};
