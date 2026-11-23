// Converts a Models Resource OoT3D model (unzipped folder with the "(No Texture Mirroring)"
// OBJ + MTL + PNGs) into one binary GLB with the PNG textures embedded as-is (original 3DS size).
//
//   node tools/convert_3ds.cjs <unzipped dir> <out.glb> [--obj "<file.obj>"] [--height 3] [--yaw deg]
//
// Source zips are NOT committed (download from
// https://models.spriters-resource.com/3ds/thelegendofzeldaocarinaoftime3d/ ).
// Output: y up, feet on y=0, centered on x/z, scaled to --height scene units (default matches
// the N64 models: adult ~3.5, child ~3.0 incl. hat), glTF materials named "<mtl>__<texture>".
const fs = require('fs'), path = require('path');
const png = require('./png.cjs');

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf('--' + k); return i >= 0 ? args[i + 1] : d; };
const pos = args.filter((a, i) => !a.startsWith('--') && !(i > 0 && args[i - 1].startsWith('--')));
const dir = pos[0], out = pos[1];
if (!dir || !out) { console.error('usage: convert_3ds.cjs <dir> <out.glb> [--obj file] [--height h] [--keep i,j,k] [--yaw deg] [--up y|z] [--single-sided mtl,mtl]'); process.exit(1); }
const objName = opt('obj', fs.readdirSync(dir).find(f => /\(No Texture Mirroring\)\.obj$/.test(f)));
const H = parseFloat(opt('height', '3'));
const yaw = parseFloat(opt('yaw', '0')) * Math.PI / 180;
const up = opt('up', 'y');
// materials (substring match) rendered single-sided: the adult skirt (material1_001) has a coincident inner
// lining layer that z-fights the outer surface and shows as a dark hem band when double-sided (TP-30).
const single = opt('single-sided', '').split(',').filter(Boolean);

const lines = fs.readFileSync(path.join(dir, objName), 'utf8').split('\n');
const mtlFile = (lines.find(l => l.startsWith('mtllib ')) || '').slice(7).trim();
const mtls = {}; let cur = null;
for (const l of fs.readFileSync(path.join(dir, mtlFile), 'utf8').split('\n')) {
  const t = l.trim().split(/\s+/);
  if (t[0] === 'newmtl') { cur = mtls[t.slice(1).join(' ')] = {}; }
  else if (t[0] === 'map_Kd') cur.tex = t.slice(1).join(' ');
}

const V = [], VT = [], VN = [];
const prims = []; let P = null, objN = '';
const key = new Map();
for (const l of lines) {
  const t = l.trim().split(/\s+/);
  if (t[0] === 'v') V.push(t.slice(1, 4).map(Number));
  else if (t[0] === 'vt') VT.push([+t[1], +t[2]]);
  else if (t[0] === 'vn') VN.push(t.slice(1, 4).map(Number));
  else if (t[0] === 'o' || t[0] === 'g') objN = t.slice(1).join(' ');
  else if (t[0] === 'usemtl') { P = { mtl: t[1], obj: objN, pos: [], nrm: [], uv: [], idx: [], map: new Map() }; prims.push(P); }
  else if (t[0] === 'f') {
    const ids = t.slice(1).map(s => {
      const k = s.split('/').map(x => x === '' ? NaN : parseInt(x));
      const vi = k[0] < 0 ? V.length + k[0] : k[0] - 1;
      const ti = isNaN(k[1]) ? -1 : (k[1] < 0 ? VT.length + k[1] : k[1] - 1);
      const ni = isNaN(k[2]) ? -1 : (k[2] < 0 ? VN.length + k[2] : k[2] - 1);
      const kk = vi + '/' + ti + '/' + ni;
      let id = P.map.get(kk);
      if (id === undefined) {
        id = P.pos.length / 3; P.map.set(kk, id);
        P.pos.push(...V[vi]);
        P.nrm.push(...(ni >= 0 ? VN[ni] : [0, 1, 0]));
        const uv = ti >= 0 ? VT[ti] : [0, 0]; P.uv.push(uv[0], 1 - uv[1]);
      }
      return id;
    });
    for (let i = 1; i + 1 < ids.length; i++) P.idx.push(ids[0], ids[i], ids[i + 1]);
  }
}

// keep only the listed primitive indices (file order): the OBJ also holds every held item,
// shield, sword and spare hand pose, which the picker does not want.
const keep = opt('keep', '');
if (keep) { const k = new Set(keep.split(',').map(Number)); const all = prims.splice(0); all.forEach((p, i) => { if (k.has(i)) prims.push(p); }); }

// axis fix (z-up -> y-up), yaw about y, then feet on y=0, center x/z, scale to height
const rot = (p) => {
  let [x, y, z] = p;
  if (up === 'z') [x, y, z] = [x, z, -y];
  const c = Math.cos(yaw), s = Math.sin(yaw);
  return [x * c + z * s, y, -x * s + z * c];
};
let mn = [1e30, 1e30, 1e30], mx = [-1e30, -1e30, -1e30];
for (const p of prims) for (let i = 0; i < p.pos.length; i += 3) {
  const r = rot(p.pos.slice(i, i + 3)); p.pos[i] = r[0]; p.pos[i + 1] = r[1]; p.pos[i + 2] = r[2];
  for (let k = 0; k < 3; k++) { mn[k] = Math.min(mn[k], r[k]); mx[k] = Math.max(mx[k], r[k]); }
  const n = rot(p.nrm.slice(i, i + 3)); p.nrm[i] = n[0]; p.nrm[i + 1] = n[1]; p.nrm[i + 2] = n[2];
}
const scale = H / (mx[1] - mn[1]);
const cx = (mn[0] + mx[0]) / 2, cz = (mn[2] + mx[2]) / 2;
for (const p of prims) for (let i = 0; i < p.pos.length; i += 3) {
  p.pos[i] = (p.pos[i] - cx) * scale; p.pos[i + 1] = (p.pos[i + 1] - mn[1]) * scale; p.pos[i + 2] = (p.pos[i + 2] - cz) * scale;
}
console.error('raw bbox', mn.map(v => v.toFixed(1)), mx.map(v => v.toFixed(1)), 'scale', scale);

// ---- glTF assembly
const bufs = []; let blen = 0;
const view = (b, target) => { const pad = (4 - blen % 4) % 4; if (pad) { bufs.push(Buffer.alloc(pad)); blen += pad; } const v = { buffer: 0, byteOffset: blen, byteLength: b.length }; if (target) v.target = target; bufs.push(b); blen += b.length; return v; };
const j = { asset: { version: '2.0', generator: 'tools/convert_3ds.cjs' }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ name: 'link3ds', mesh: 0 }], meshes: [{ name: 'link3ds', primitives: [] }], materials: [], textures: [], images: [], samplers: [{ magFilter: 9729, minFilter: 9987, wrapS: 10497, wrapT: 10497 }], accessors: [], bufferViews: [], buffers: [{ byteLength: 0 }] };
const imgIdx = {}, matIdx = {};
const addAcc = (arr, ctor, type, comp, target, minmax) => {
  const b = Buffer.from(new ctor(arr).buffer);
  j.bufferViews.push(view(b, target));
  const a = { bufferView: j.bufferViews.length - 1, componentType: comp, count: arr.length / ({ SCALAR: 1, VEC2: 2, VEC3: 3 }[type]), type };
  if (minmax) { const m = [[1e30, 1e30, 1e30], [-1e30, -1e30, -1e30]]; for (let i = 0; i < arr.length; i += 3) for (let k = 0; k < 3; k++) { m[0][k] = Math.min(m[0][k], arr[i + k]); m[1][k] = Math.max(m[1][k], arr[i + k]); } a.min = m[0]; a.max = m[1]; }
  j.accessors.push(a); return j.accessors.length - 1;
};
const info = {};
for (const p of prims) {
  const tex = mtls[p.mtl] && mtls[p.mtl].tex;
  const mname = p.mtl + '__' + (tex || 'none').replace(/\.png$/, '');
  if (!(mname in matIdx)) {
    const m = { name: mname, doubleSided: !single.some(x => mname.includes(x)), pbrMetallicRoughness: { baseColorFactor: [1, 1, 1, 1], metallicFactor: 0, roughnessFactor: 0.8 } };
    if (tex) {
      if (!(tex in imgIdx)) {
        const f = path.join(dir, tex); const d = png.decode(f);
        let a = false; for (let i = 3; i < d.px.length; i += 4) if (d.px[i] < 255) { a = true; break; }
        j.images.push({ bufferView: j.bufferViews.push(view(fs.readFileSync(f))) - 1, mimeType: 'image/png', name: tex });
        j.textures.push({ source: j.images.length - 1, sampler: 0 });
        imgIdx[tex] = { t: j.textures.length - 1, alpha: a, w: d.w, h: d.h };
      }
      m.pbrMetallicRoughness.baseColorTexture = { index: imgIdx[tex].t };
      if (imgIdx[tex].alpha) { m.alphaMode = 'MASK'; m.alphaCutoff = 0.5; }
    }
    j.materials.push(m); matIdx[mname] = j.materials.length - 1;
  }
  const prim = { attributes: {
    POSITION: addAcc(p.pos, Float32Array, 'VEC3', 5126, 34962, true),
    NORMAL: addAcc(p.nrm, Float32Array, 'VEC3', 5126, 34962),
    TEXCOORD_0: addAcc(p.uv, Float32Array, 'VEC2', 5126, 34962) },
    indices: addAcc(p.idx, Uint32Array, 'SCALAR', 5125, 34963), material: matIdx[mname] };
  j.meshes[0].primitives.push(prim);
  (info[mname] = info[mname] || []).push(p.obj);
}
let bin = Buffer.concat(bufs); if (bin.length % 4) bin = Buffer.concat([bin, Buffer.alloc(4 - bin.length % 4)]);
j.buffers[0].byteLength = bin.length;
let js = Buffer.from(JSON.stringify(j)); if (js.length % 4) js = Buffer.concat([js, Buffer.alloc(4 - js.length % 4, 0x20)]);
const hdr = Buffer.alloc(12); hdr.write('glTF'); hdr.writeUInt32LE(2, 4); hdr.writeUInt32LE(12 + 8 + js.length + 8 + bin.length, 8);
const ch = (len, type) => { const b = Buffer.alloc(8); b.writeUInt32LE(len, 0); b.write(type, 4, 'latin1'); return b; };
fs.writeFileSync(out, Buffer.concat([hdr, ch(js.length, 'JSON'), js, ch(bin.length, 'BIN\0'), bin]));
console.error('wrote', out, fs.statSync(out).size, 'bytes;', j.materials.length, 'materials,', j.images.length, 'images');
