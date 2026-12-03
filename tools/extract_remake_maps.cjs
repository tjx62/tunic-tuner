// Pulls the surface maps NUP Explorer does not export (roughness, AO, metalness) for Link's
// materials out of your own game package, as grey PNGs for tools/convert_remake.cjs.
//
//   node tools/extract_remake_maps.cjs <game.nup> <dir with Player_*.glb> <out dir outside the repo>
//
// Read-only on the game; the output is game data, so never commit it. Needs Node 22.15+ (zstd).
// Only BC4 textures are decoded (almost all of these maps); ASTC ones are listed and skipped.
// Container and swizzle layouts follow nx2kit's documentation of them (github.com/Santitub/nx2kit).
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const [NUP, SRC, OUT] = process.argv.slice(2);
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

const { grayPng } = require('./png.cjs');
const wanted = new Set();
for (const f of ['Player_Child.Player_Child.glb', 'Player_Adult.Player_Adult.glb']) {
  const b = fs.readFileSync(path.join(SRC, f));
  for (const m of JSON.parse(b.slice(20, 20 + b.readUInt32LE(12))).materials)
    for (const t of m.extras.textures) if (/_(Rgh|AO|Mtl)$/.test(t)) wanted.add(t);
}
fs.mkdirSync(OUT, { recursive: true });
for (const name of wanted) {
  const p = 'Tex/' + name + '.bntx.zs';
  if (!files.has(p)) { console.log('not in the game:', name); continue; }
  const b = load(p), i = b.indexOf('BRTI'), info = i + 0x10;
  const fmt = u32(b, info + 12), w = u32(b, info + 20), h = u32(b, info + 24);
  if (fmt !== 0x1d01) { console.log('skipped (format 0x' + fmt.toString(16) + '):', name); continue; }
  const start = u64(b, u64(b, i + 0x70));
  const blocks = deswizzle(b.subarray(start), Math.ceil(w / 4), Math.ceil(h / 4), 8, u32(b, info + 36));
  fs.writeFileSync(path.join(OUT, name + '.png'), grayPng(w, h, bc4(blocks, w, h)));
  console.log(name, w + 'x' + h);
}
