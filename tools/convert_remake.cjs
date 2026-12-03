// Converts the Switch 2 Ocarina of Time exports (NUP Explorer .glb) into the picker's small
// "Remake" models: object_link_child_remake.glb and object_link_boy_remake.glb.
//
//   npm i --no-save sharp@0.35 meshoptimizer@1
//   node tools/convert_remake.cjs [<dir with Player_*.glb>] [<out dir>]
//   node tools/sync_b64.cjs
//
// The exports are only read. The bind pose is already the same standing A-pose as the N64/3DS
// models, so the skin is baked at bind and the skeleton dropped. Output: static mesh, y up, facing
// +Z, feet on y=0, scaled to the N64 heights, one primitive per material (source names kept),
// albedo textures only, positions/normals/uvs quantized (KHR_mesh_quantization, no decoder needed).
const fs = require('fs'), path = require('path');
const sharp = require('sharp');
const { MeshoptSimplifier } = require('meshoptimizer');

const SRC = process.argv[2] || '/mnt/c/Users/taylo/Desktop/Emulation/Switch2/Games/The Legend of Zelda Ocarina of Time/NUP_Export/romfs/Model';
const OUT = process.argv[3] || path.join(__dirname, '..');
const MODELS = [
  { src: 'Player_Child.Player_Child.glb', out: 'object_link_child_remake.glb', height: 3.0 },
  { src: 'Player_Adult.Player_Adult.glb', out: 'object_link_boy_remake.glb', height: 3.56 }
];
// invisible in the export (alpha 0 glass/shadow layers that need the game's shaders)
const DROP = ['Mt_EyeShadow_test', 'Mt_Eyeshadow', 'Mt_Eye_Outer'];
// textures kept at 1024; everything else is at most 512
const BIG = /^(Mt_Vest_Player|Mt_Leather_Player|Mt_Leater_Upper_Player)/;
// strand textures that carry their shape in brightness, not alpha: [dark colour to paint them]
const LUMA_MASK = { 'Eyebrow_CmnTex_Chara_Alb': [92, 62, 22], 'Eyelash_CmnTex_Chara_Alb': [70, 48, 24],
  'Player_Child_Eyelashes_01_Alb': [60, 42, 22], 'Player_Child_Eyelashes_02_Alb': [60, 42, 22] };
const BLACK_KEY = /Feather/; // cut-out on pure black
// triangle budget per material: keep this fraction (hair strands and cloth are far over-detailed)
const SIMPLIFY_OVER = 3000, SIMPLIFY_KEEP = 0.45;

function readGlb(f) {
  const b = fs.readFileSync(f), jl = b.readUInt32LE(12);
  return { j: JSON.parse(b.slice(20, 20 + jl)), bin: b.slice(28 + jl) };
}
const COMP = { 5121: [Uint8Array, 1, 255], 5123: [Uint16Array, 2, 65535], 5125: [Uint32Array, 4, 1], 5126: [Float32Array, 4, 1] };
const NUM = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };
function acc(g, i) {
  const a = g.j.accessors[i], v = g.j.bufferViews[a.bufferView], [T, size, max] = COMP[a.componentType], n = NUM[a.type];
  const stride = v.byteStride || size * n, base = (v.byteOffset || 0) + (a.byteOffset || 0);
  const out = new Float64Array(a.count * n);
  for (let e = 0; e < a.count; e++) for (let c = 0; c < n; c++) {
    const o = base + e * stride + c * size;
    const x = a.componentType === 5126 ? g.bin.readFloatLE(o) : g.bin.readUIntLE(o, size);
    out[e * n + c] = a.normalized ? x / max : x;
  }
  return out;
}
const mul = (a, b) => { const r = new Array(16).fill(0); for (let c = 0; c < 4; c++) for (let w = 0; w < 4; w++) for (let k = 0; k < 4; k++) r[c * 4 + w] += a[k * 4 + w] * b[c * 4 + k]; return r; };
function trs(n) {
  if (n.matrix) return n.matrix;
  const [x, y, z, w] = n.rotation || [0, 0, 0, 1], s = n.scale || [1, 1, 1], t = n.translation || [0, 0, 0];
  return [(1 - 2 * (y * y + z * z)) * s[0], 2 * (x * y + z * w) * s[0], 2 * (x * z - y * w) * s[0], 0,
    2 * (x * y - z * w) * s[1], (1 - 2 * (x * x + z * z)) * s[1], 2 * (y * z + x * w) * s[1], 0,
    2 * (x * z + y * w) * s[2], 2 * (y * z - x * w) * s[2], (1 - 2 * (x * x + y * y)) * s[2], 0,
    t[0], t[1], t[2], 1];
}

// every primitive with its skin applied: { mat, pos, nrm, uv, idx }
function skinned(g) {
  const { j } = g, world = [];
  const walk = (i, p) => { world[i] = mul(p, trs(j.nodes[i])); (j.nodes[i].children || []).forEach(c => walk(c, world[i])); };
  const I = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  j.scenes[j.scene || 0].nodes.forEach(r => walk(r, I));
  const prims = [];
  j.nodes.forEach((node, ni) => {
    if (node.mesh === undefined) return;
    let joints = null;
    if (node.skin !== undefined) {
      const sk = j.skins[node.skin], ibm = acc(g, sk.inverseBindMatrices);
      joints = sk.joints.map((n, k) => mul(world[n], Array.from(ibm.slice(k * 16, k * 16 + 16))));
    }
    for (const p of j.meshes[node.mesh].primitives) {
      const pos = acc(g, p.attributes.POSITION), nrm = acc(g, p.attributes.NORMAL);
      const uv = p.attributes.TEXCOORD_0 !== undefined ? acc(g, p.attributes.TEXCOORD_0) : new Float64Array(pos.length / 3 * 2);
      const J = joints && acc(g, p.attributes.JOINTS_0), W = joints && acc(g, p.attributes.WEIGHTS_0);
      const op = new Float64Array(pos.length), on = new Float64Array(nrm.length);
      for (let v = 0; v < pos.length / 3; v++) {
        let m = world[ni];
        if (joints) {
          m = new Array(16).fill(0); let sum = 0;
          for (let k = 0; k < 4; k++) { const w = W[v * 4 + k]; if (!w) continue; sum += w; const q = joints[J[v * 4 + k]]; for (let e = 0; e < 16; e++) m[e] += w * q[e]; }
          if (sum) for (let e = 0; e < 16; e++) m[e] /= sum;
        }
        const [x, y, z] = pos.slice(v * 3, v * 3 + 3), [a, b, c] = nrm.slice(v * 3, v * 3 + 3);
        const n = [0, 1, 2].map(r => m[r] * a + m[4 + r] * b + m[8 + r] * c), l = Math.hypot(...n) || 1;
        for (let r = 0; r < 3; r++) { op[v * 3 + r] = m[r] * x + m[4 + r] * y + m[8 + r] * z + m[12 + r]; on[v * 3 + r] = n[r] / l; }
      }
      prims.push({ mat: p.material, node: node.name, pos: op, nrm: on, uv, idx: Uint32Array.from(acc(g, p.indices)) });
    }
  });
  return prims;
}

function merge(list) {
  const m = { pos: [], nrm: [], uv: [], idx: [] };
  for (const p of list) {
    const base = m.pos.length / 3;
    for (const k of ['pos', 'nrm', 'uv']) for (const x of p[k]) m[k].push(x);
    for (const i of p.idx) m.idx.push(i + base);
  }
  return m;
}

// simplify (keeping UV/normal seams via attribute weights) and drop unreferenced vertices
function compact(p) {
  let idx = Uint32Array.from(p.idx);
  if (idx.length / 3 > SIMPLIFY_OVER) {
    const n = p.pos.length / 3, attrs = new Float32Array(n * 5);
    for (let v = 0; v < n; v++) attrs.set([p.nrm[v * 3], p.nrm[v * 3 + 1], p.nrm[v * 3 + 2], p.uv[v * 2], p.uv[v * 2 + 1]], v * 5);
    const target = Math.max(SIMPLIFY_OVER, Math.floor(idx.length / 3 * SIMPLIFY_KEEP)) * 3;
    idx = MeshoptSimplifier.simplifyWithAttributes(idx, Float32Array.from(p.pos), 3, attrs, 5, [0.3, 0.3, 0.3, 0.5, 0.5], null, target, 0.01)[0];
  }
  const map = new Map(), out = { pos: [], nrm: [], uv: [], idx: [] };
  for (const i of idx) {
    let k = map.get(i);
    if (k === undefined) {
      k = map.size; map.set(i, k);
      out.pos.push(p.pos[i * 3], p.pos[i * 3 + 1], p.pos[i * 3 + 2]); out.nrm.push(p.nrm[i * 3], p.nrm[i * 3 + 1], p.nrm[i * 3 + 2]); out.uv.push(p.uv[i * 2], p.uv[i * 2 + 1]);
    }
    out.idx.push(k);
  }
  return out;
}

async function texture(g, image, masked) {
  const im = g.j.images[image], v = g.j.bufferViews[im.bufferView];
  const data = g.bin.slice(v.byteOffset || 0, (v.byteOffset || 0) + v.byteLength);
  const max = BIG.test(im.name) ? 1024 : 512;
  const meta = await sharp(data).metadata();
  const w = Math.min(max, meta.width), h = Math.min(max, meta.height);
  // raw pixels first, so resizing never premultiplies the colour away under transparent texels
  const raw = await sharp(data).ensureAlpha().raw().toBuffer();
  const info = { width: meta.width, height: meta.height, channels: 4 };
  const rgb = await sharp(raw, { raw: info }).removeAlpha().resize(w, h, { fit: 'fill' }).raw().toBuffer();
  if (!masked) return { mime: 'image/jpeg', data: await sharp(rgb, { raw: { width: w, height: h, channels: 3 } }).jpeg({ quality: 86 }).toBuffer() };
  const alpha = await sharp(raw, { raw: info }).extractChannel(3).resize(w, h, { fit: 'fill' }).raw().toBuffer();
  const px = Buffer.alloc(w * h * 4), paint = LUMA_MASK[im.name];
  for (let i = 0; i < w * h; i++) {
    const c = rgb.subarray(i * 3, i * 3 + 3);
    let a = alpha[i];
    if (paint) a = Math.min(255, c[0] * 2);
    else if (BLACK_KEY.test(im.name)) a = Math.max(...c) < 12 ? 0 : 255;
    px.set(paint || c, i * 4); px[i * 4 + 3] = a;
  }
  return { mime: 'image/png', data: await sharp(px, { raw: { width: w, height: h, channels: 4 } }).png({ palette: true, quality: 90, effort: 8 }).toBuffer() };
}

async function convert(model) {
  const g = readGlb(path.join(SRC, model.src));
  const prims = skinned(g).filter(p => !DROP.includes(g.j.materials[p.mat].name));
  const mn = [1e9, 1e9, 1e9], mx = [-1e9, -1e9, -1e9];
  for (const p of prims) for (let i = 0; i < p.pos.length; i++) { mn[i % 3] = Math.min(mn[i % 3], p.pos[i]); mx[i % 3] = Math.max(mx[i % 3], p.pos[i]); }
  const scale = model.height / (mx[1] - mn[1]), shift = [(mn[0] + mx[0]) / 2, mn[1], (mn[2] + mx[2]) / 2];
  for (const p of prims) for (let i = 0; i < p.pos.length; i++) p.pos[i] = (p.pos[i] - shift[i % 3]) * scale;

  const bufs = []; let len = 0;
  const j = { asset: { version: '2.0', generator: 'tools/convert_remake.cjs' }, extensionsUsed: ['KHR_mesh_quantization'], extensionsRequired: ['KHR_mesh_quantization'],
    scene: 0, scenes: [{ nodes: [0] }], nodes: [{ name: 'linkRemake', mesh: 0 }], meshes: [{ name: 'linkRemake', primitives: [] }], materials: [], textures: [], images: [],
    samplers: [{ magFilter: 9729, minFilter: 9987, wrapS: 10497, wrapT: 10497 }], accessors: [], bufferViews: [], buffers: [{ byteLength: 0 }] };
  const view = (data, target, stride) => {
    const pad = (4 - len % 4) % 4; if (pad) { bufs.push(Buffer.alloc(pad)); len += pad; }
    const v = { buffer: 0, byteOffset: len, byteLength: data.length }; if (target) v.target = target; if (stride) v.byteStride = stride;
    bufs.push(data); len += data.length; return j.bufferViews.push(v) - 1;
  };
  const accessor = (a) => j.accessors.push(a) - 1;

  // One uniform position scale for the whole model, applied on the node, so shared seams stay shut.
  const ext = Math.max(model.height, ...prims.map(p => p.pos.reduce((m, x) => Math.max(m, Math.abs(x)), 0)));
  const q = ext / 32767;
  // KHR_mesh_quantization: un-normalized int16 positions, node scale restores scene units
  j.nodes[0].scale = [q, q, q];

  const textures = new Map();
  const byMat = new Map();
  for (const p of prims) { if (!byMat.has(p.mat)) byMat.set(p.mat, []); byMat.get(p.mat).push(p); }
  let tris = 0;
  for (const [mi, list] of byMat) {
    const src = g.j.materials[mi], pbr = src.pbrMetallicRoughness || {};
    const p = compact(merge(list)), n = p.pos.length / 3;
    tris += p.idx.length / 3;
    const mat = { name: src.name, doubleSided: !!src.doubleSided, pbrMetallicRoughness: { metallicFactor: 0, roughnessFactor: 0.85 } };
    if (pbr.baseColorFactor) mat.pbrMetallicRoughness.baseColorFactor = pbr.baseColorFactor;
    const masked = src.alphaMode === 'MASK';
    if (pbr.baseColorTexture) {
      const image = g.j.textures[pbr.baseColorTexture.index].source, key = image + (masked ? 'm' : '');
      if (!textures.has(key)) {
        const t = await texture(g, image, masked);
        j.images.push({ bufferView: view(t.data), mimeType: t.mime, name: g.j.images[image].name });
        textures.set(key, j.textures.push({ source: j.images.length - 1, sampler: 0 }) - 1);
      }
      mat.pbrMetallicRoughness.baseColorTexture = { index: textures.get(key) };
    }
    if (masked) { mat.alphaMode = 'MASK'; mat.alphaCutoff = /Hair|Eyelash|Eyebrow/.test(src.name) ? 0.3 : 0.5; }

    const pos = Buffer.alloc(n * 8), nrm = Buffer.alloc(n * 4), lo = [32767, 32767, 32767], hi = [-32767, -32767, -32767];
    for (let v = 0; v < n; v++) for (let k = 0; k < 3; k++) {
      const x = Math.round(p.pos[v * 3 + k] / q); pos.writeInt16LE(x, v * 8 + k * 2); lo[k] = Math.min(lo[k], x); hi[k] = Math.max(hi[k], x);
      nrm.writeInt8(Math.round(Math.max(-1, Math.min(1, p.nrm[v * 3 + k])) * 127), v * 4 + k);
    }
    const attributes = {
      POSITION: accessor({ bufferView: view(pos, 34962, 8), componentType: 5122, count: n, type: 'VEC3', min: lo, max: hi }),
      NORMAL: accessor({ bufferView: view(nrm, 34962, 4), componentType: 5120, normalized: true, count: n, type: 'VEC3' })
    };
    if (pbr.baseColorTexture) {
      // wrap-safe: uint16 only when every uv is inside 0..1, else floats
      const unit = p.uv.every(x => x >= 0 && x <= 1);
      const uv = unit ? Buffer.from(Uint16Array.from(p.uv, x => Math.round(x * 65535)).buffer) : Buffer.from(Float32Array.from(p.uv).buffer);
      attributes.TEXCOORD_0 = accessor({ bufferView: view(uv, 34962), componentType: unit ? 5123 : 5126, normalized: unit, count: n, type: 'VEC2' });
    }
    const wide = n > 65535, idx = Buffer.from((wide ? Uint32Array : Uint16Array).from(p.idx).buffer);
    j.meshes[0].primitives.push({ attributes, indices: accessor({ bufferView: view(idx, 34963), componentType: wide ? 5125 : 5123, count: p.idx.length, type: 'SCALAR' }), material: j.materials.push(mat) - 1 });
  }

  let bin = Buffer.concat(bufs); if (bin.length % 4) bin = Buffer.concat([bin, Buffer.alloc(4 - bin.length % 4)]);
  j.buffers[0].byteLength = bin.length;
  let js = Buffer.from(JSON.stringify(j)); if (js.length % 4) js = Buffer.concat([js, Buffer.alloc(4 - js.length % 4, 0x20)]);
  const head = Buffer.alloc(12); head.write('glTF'); head.writeUInt32LE(2, 4); head.writeUInt32LE(28 + js.length + bin.length, 8);
  const chunk = (n, type) => { const b = Buffer.alloc(8); b.writeUInt32LE(n, 0); b.write(type, 4, 'latin1'); return b; };
  const out = path.join(OUT, model.out);
  fs.writeFileSync(out, Buffer.concat([head, chunk(js.length, 'JSON'), js, chunk(bin.length, 'BIN\0'), bin]));
  console.log(model.out, fs.statSync(out).size, 'bytes,', tris, 'triangles,', j.materials.length, 'materials,', j.images.length, 'images');
}

(async () => { await MeshoptSimplifier.ready; for (const m of MODELS) await convert(m); })();
