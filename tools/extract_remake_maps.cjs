// Pulls the surface maps NUP Explorer does not export (roughness, AO, metalness) for Link's
// materials out of your own game package, as grey PNGs for tools/convert_remake.cjs.
//
//   node tools/extract_remake_maps.cjs <game.nup> <dir with Player_*.glb> <out dir outside the repo>
//
// Read-only on the game; the output is game data, so never commit it. Needs Node 22.15+ (zstd).
// BC4 and ASTC (tools/astc.cjs) textures are decoded; the few BC1/BC7 ones are listed and skipped.
// Pass --all to dump every texture of the materials, e.g. to check the decoder against the export's PNGs.
// Container and swizzle layouts follow nx2kit's documentation of them (github.com/Santitub/nx2kit).
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const [NUP, SRC, OUT] = process.argv.slice(2).filter(a => !a.startsWith('--'));
if (!OUT) { console.error('usage: node tools/extract_remake_maps.cjs <game.nup> <glb dir> <out dir>'); process.exit(1); }

const fd = fs.openSync(NUP, 'r');
const read = (o, n) => { const b = Buffer.alloc(n); fs.readSync(fd, b, 0, n, o); return b; };
const u32 = (b, o) => b.readUInt32LE(o), u64 = (b, o) => Number(b.readBigUInt64LE(o));

function openNup() {
  const sb = read(0, 0x80);
  if (sb.toString('latin1', 0, 3) !== 'NUP') throw new Error('not a NUP package');
  const toc = read(u64(sb, 8), u64(sb, 16));
  const np = u32(toc, 4), nd = u64(toc, 8), nf = u64(toc, 16), pool = u64(toc, 24);
  const str = (o) => toc.toString('utf8', pool + u32(toc, o), pool + u32(toc, o) + u32(toc, o + 4));
  let p = 0x30; const roots = [], dirs = [], files = [], children = [], map = new Map();
  for (let i = 0; i < np; i++, p += 0x40) roots.push(u32(toc, p + 16));
  for (let i = 0; i < nd; i++, p += 0x18) dirs.push({ name: str(p), first: u32(toc, p + 8), n: u32(toc, p + 12) });
  for (let i = 0; i < nf; i++, p += 0x50) files.push({ name: str(p), size: u64(toc, p + 8), off: u64(toc, p + 16), len: u64(toc, p + 24), codec: toc[p + 64] });
  for (; p + 4 <= pool; p += 4) children.push(u32(toc, p));
  const walk = (d, pre) => {
    for (let i = dirs[d].first; i < dirs[d].first + dirs[d].n; i++) {
      const c = children[i];
      if (c >= nd) map.set(pre + files[c - nd].name, files[c - nd]); else walk(c, pre + dirs[c].name + '/');
    }
  };
  roots.filter(r => r !== 0xffffffff).forEach(r => walk(r, ''));
  return map;
}

const files = openNup();
const unpack = (p) => { const f = files.get(p), raw = read(f.off, f.len || f.size); return f.codec === 1 ? zlib.zstdDecompressSync(raw) : raw; };

// the game's zstd dictionaries live in a SARC archive
function dictionaries() {
  let s = unpack('Pack/ZsDic.pack.zs');
  if (s.readUInt32LE(0) === 0xfd2fb528) s = zlib.zstdDecompressSync(s);
  const head = s.readUInt16LE(4), data = s.readUInt32LE(12), count = s.readUInt16LE(head + 6), out = [];
  for (let i = 0; i < count; i++) { const o = head + 12 + i * 16; out.push(s.subarray(data + s.readUInt32LE(o + 8), data + s.readUInt32LE(o + 12))); }
  return out;
}
const dicts = dictionaries();

function load(p) {
  const b = unpack(p);
  if (b.readUInt32LE(0) !== 0xfd2fb528) return b;
  const fhd = b[4], len = [0, 1, 2, 4][fhd & 3], id = len ? b.readUIntLE(fhd & 32 ? 5 : 6, len) : 0;
  const dictionary = dicts.find(d => d.readUInt32LE(4) === id);
  return zlib.zstdDecompressSync(b, dictionary ? { dictionary } : {});
}

// Switch 2 ("Ounc") block-linear layout to rows of blocks
function deswizzle(data, bw, bh, bpp, log2) {
  const row = bw * bpp, out = Buffer.alloc(row * bh), gh = 1 << log2, slab = 512 * gh * Math.ceil(row / 64);
  for (let y = 0; y < bh; y++) {
    const yp = Math.floor(y / (8 * gh)) * slab + Math.floor((y % (8 * gh)) / 8) * 512, v = y % 8;
    for (let x = 0; x < bw; x++) {
      const xb = x * bpp, m = xb % 64;
      const off = (((m >> 5) & 1) << 8) | (((v >> 2) & 1) << 7) | (((m >> 4) & 1) << 6) | (((v >> 1) & 1) << 5) | ((v & 1) << 4) | (m & 15);
      const a = yp + Math.floor(xb / 64) * 512 * gh + off;
      data.copy(out, y * row + xb, a, a + bpp);
    }
  }
  return out;
}

function bc4(src, w, h) {
  const bw = Math.ceil(w / 4), out = Buffer.alloc(w * h);
  for (let b = 0; b < bw * Math.ceil(h / 4); b++) {
    const o = b * 8, e0 = src[o], e1 = src[o + 1], p = [e0, e1];
    if (e0 > e1) for (let i = 1; i < 7; i++) p.push(Math.round(((7 - i) * e0 + i * e1) / 7));
    else { for (let i = 1; i < 5; i++) p.push(Math.round(((5 - i) * e0 + i * e1) / 5)); p.push(0, 255); }
    const bits = src.readBigUInt64LE(o) >> 16n;
    for (let i = 0; i < 16; i++) {
      const x = (b % bw) * 4 + (i & 3), y = Math.floor(b / bw) * 4 + (i >> 2);
      if (x < w && y < h) out[y * w + x] = p[Number((bits >> BigInt(3 * i)) & 7n)];
    }
  }
  return out;
}

const { grayPng, rgbaPng } = require('./png.cjs');
const astc = require('./astc.cjs');
// BNTX format type (high byte) -> ASTC block size; low byte 6 means sRGB
const ASTC = { 0x2d: [4, 4], 0x2e: [5, 4], 0x2f: [5, 5], 0x30: [6, 5], 0x31: [6, 6], 0x32: [8, 5], 0x33: [8, 6], 0x34: [8, 8],
  0x35: [10, 5], 0x36: [10, 6], 0x37: [10, 8], 0x38: [10, 10], 0x39: [12, 10], 0x3a: [12, 12] };
const wanted = new Set();
for (const f of ['Player_Child.Player_Child.glb', 'Player_Adult.Player_Adult.glb']) {
  const b = fs.readFileSync(path.join(SRC, f));
  for (const m of JSON.parse(b.slice(20, 20 + b.readUInt32LE(12))).materials)
    for (const t of m.extras.textures) if (/_(Rgh|AO|Mtl|Thc|Nrm|Gn0|Gn2|Gn3|Slt)$/.test(t) || process.argv.includes('--all')) wanted.add(t);
}
fs.mkdirSync(OUT, { recursive: true });
for (const name of wanted) {
  const p = 'Tex/' + name + '.bntx.zs';
  if (!files.has(p)) { console.log('not in the game:', name); continue; }
  const b = load(p), i = b.indexOf('BRTI'), info = i + 0x10;
  const fmt = u32(b, info + 12), w = u32(b, info + 20), h = u32(b, info + 24);
  const block = ASTC[fmt >> 8];
  if (fmt !== 0x1d01 && !block) { console.log('skipped (format 0x' + fmt.toString(16) + '):', name); continue; }
  const data = b.subarray(u64(b, u64(b, i + 0x70))), log2 = u32(b, info + 36);
  const [bw, bh] = block || [4, 4];
  const blocks = deswizzle(data, Math.ceil(w / bw), Math.ceil(h / bh), block ? 16 : 8, log2);
  const png = block ? rgbaPng(w, h, astc.decode(blocks, w, h, bw, bh, (fmt & 255) === 6)) : grayPng(w, h, bc4(blocks, w, h));
  fs.writeFileSync(path.join(OUT, name + '.png'), png);
  console.log(name, w + 'x' + h, block ? 'ASTC ' + bw + 'x' + bh + (astc.lastBad ? ' (' + astc.lastBad + ' bad blocks)' : '') : 'BC4');
}

// Per-material shader settings from Link's BFRES, written to params.json for the converter.
// Parameter names are stored only as hashes. The two used here were identified by their values:
//   TILE  a texture transform (mode, scale x/y, rotation, move x/y): 7x7 / 9x10 on the woven cloth
//         (its uv0 spans 0..1, the weave must repeat), 18x18 on skin (the pore detail normal)
//   TINT  a colour (linear): warm yellow on the cloth, gold on hair, red (scattering) on skin
const TILE = '2476eb9d', TINT = 'ad91cd2b';
function materialParams(b) {
  const u64 = (o) => Number(b.readBigUInt64LE(o)), str = (o) => b.toString('utf8', o + 2, o + 2 + b.readUInt16LE(o)), out = {};
  for (let m = b.indexOf('FMAT'); m >= 0; m = b.indexOf('FMAT', m + 4)) {
    const refl = u64(u64(m + 0x10)), params = u64(refl + 0x20), count = b.readUInt32LE(u64(refl + 0x28) + 4), data = u64(m + 0x58), p = {};
    for (let k = 0; k < count; k++) {
      const e = params + k * 24, hash = b.toString('hex', e + 8, e + 12), at = data + b.readUInt16LE(e + 16);
      const floats = (o, n) => Array.from({ length: n }, (_, i) => +b.readFloatLE(o + i * 4).toFixed(4));
      if (hash === TILE) p.tile = floats(at + 4, 2);
      if (hash === TINT) p.tint = floats(at, 3);
    }
    out[str(u64(m + 8))] = p;
  }
  return out;
}
const params = {};
for (const who of ['Child', 'Adult']) params[who] = materialParams(load('Model/Player_' + who + '.Player_' + who + '.bfres.zs'));
fs.writeFileSync(path.join(OUT, 'params.json'), JSON.stringify(params, null, 1));
console.log('params.json', Object.keys(params.Child).length, '+', Object.keys(params.Adult).length, 'materials');
