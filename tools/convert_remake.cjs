// Converts the Switch 2 Ocarina of Time exports (NUP Explorer .glb) into the picker's "Remake"
// models: object_link_child_remake.glb and object_link_boy_remake.glb.
//
//   node tools/extract_remake_maps.cjs <game.nup> <dir with Player_*.glb> <maps dir>
//   node tools/convert_remake.cjs <dir with Player_*.glb> <maps dir> [<out dir>]
//     then open the http://127.0.0.1:... link it prints in a browser (it only compresses images)
//   node tools/sync_b64.cjs
//
// The exports are only read. No npm packages. The bind pose is an A-pose; the arms are first lowered
// to the game's idle stance (see POSE), then the skin is baked and the skeleton dropped. Output: static mesh,
// y up, facing +Z, feet on y=0, scaled to the N64 heights, one primitive per material (source names
// kept). Per material: albedo, normal map, AO (red) / roughness (green) / metalness (blue), as WebP
// (EXT_texture_webp). Positions/normals/uvs are quantized (KHR_mesh_quantization). Cloth tiling and
// colour tints come from the game's material settings (params.json from the extractor). A second
// normal map (garment folds on cloth, pores on skin) is named in material extras.detail for app3d.js.
const fs = require('fs'), path = require('path'), http = require('http');
const { decode } = require('./png.cjs');

const [SRC, MAPS, OUT = path.join(__dirname, '..')] = process.argv.slice(2);
if (!MAPS) { console.error('usage: node tools/convert_remake.cjs <glb dir> <maps dir> [<out dir>]'); process.exit(1); }
const PARAMS = JSON.parse(fs.readFileSync(path.join(MAPS, 'params.json')));
const MODELS = [
  { src: 'Player_Child.Player_Child.glb', out: 'object_link_child_remake.glb', height: 3.0 },
  { src: 'Player_Adult.Player_Adult.glb', out: 'object_link_boy_remake.glb', height: 3.56 }
];
// invisible in the export (alpha 0 glass/shadow layers that need the game's shaders)
const DROP = ['Mt_EyeShadow_test', 'Mt_Eyeshadow', 'Mt_Eye_Outer'];
// largest side of albedo+normal; everything else is at most 512
const SIZES = [[/^(Mt_Vest_Player|Mt_Leather_Player|Mt_Leater_Upper_Player)/, 1024], [/Face|Hairs_Player|Cloth_Parts|Angin_Acs|Boots|Glove|Inner_Player|Skin_Alb|Skin_Nrm/, 768]];
// strand textures that carry their shape in brightness, not alpha: [dark colour to paint them]
const LUMA_MASK = { 'Eyebrow_CmnTex_Chara_Alb': [92, 62, 22], 'Eyelash_CmnTex_Chara_Alb': [70, 48, 24],
  'Player_Child_Eyelashes_01_Alb': [60, 42, 22], 'Player_Child_Eyelashes_02_Alb': [60, 42, 22] };
const BLACK_KEY = /Feather/; // cut-out on pure black
// roughness where the game has no map we can read
const ROUGH = [[/Hair/, 0.5], [/Eye_Inner/, 0.25], [/Eyebrow|Eyelash/, 0.7], [/Skin|Hand/, 0.55], [/Feather/, 0.9], [/Teeth/, 0.35]];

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

// Where the arm bones point in the game's idle stance, judged from front and side screenshots:
// degrees outward from straight down, and degrees forward.
const POSE = { upper: { out: 14, fwd: -2 }, fore: { out: 8, fwd: 12 } };

// Rotate the arm bones (and everything below them) in world space.
function pose(j, world) {
  const find = (name) => j.nodes.findIndex(n => n.name === name);
  const at = (i) => world[i].slice(12, 15);
  const unit = (v) => { const l = Math.hypot(...v); return v.map(x => x / l); };
  const dirTo = (a, b) => unit(at(b).map((x, k) => x - at(a)[k]));
  // shortest rotation taking direction a to b, about point p, as a 4x4 matrix
  const turn = (a, b, p) => {
    const [x, y, z] = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    const c = a[0] * b[0] + a[1] * b[1] + a[2] * b[2], k = 1 / (1 + c);
    const r = [c + x * x * k, x * y * k + z, x * z * k - y, 0, x * y * k - z, c + y * y * k, y * z * k + x, 0, x * z * k + y, y * z * k - x, c + z * z * k, 0, 0, 0, 0, 1];
    for (let i = 0; i < 3; i++) r[12 + i] = p[i] - (r[i] * p[0] + r[4 + i] * p[1] + r[8 + i] * p[2]);
    return r;
  };
  const apply = (i, m) => { world[i] = mul(m, world[i]); (j.nodes[i].children || []).forEach(c => apply(c, m)); };
  for (const side of ['L', 'R']) {
    const [upper, fore, wrist] = ['Arm_1_', 'Arm_2_', 'Wrist_'].map(n => find(n + side));
    if (upper < 0 || fore < 0 || wrist < 0) throw new Error('arm bones not found');
    const sx = Math.sign(at(wrist)[0]);
    const target = ({ out, fwd }) => { const o = out * Math.PI / 180, f = fwd * Math.PI / 180; return unit([sx * Math.sin(o), -Math.cos(o) * Math.cos(f), Math.sin(f)]); };
    apply(upper, turn(dirTo(upper, fore), target(POSE.upper), at(upper)));
    apply(fore, turn(dirTo(fore, wrist), target(POSE.fore), at(fore)));
  }
}

// every primitive with its skin applied: { mat, pos, nrm, uv, idx }
function skinned(g) {
  const { j } = g, world = [];
  const walk = (i, p) => { world[i] = mul(p, trs(j.nodes[i])); (j.nodes[i].children || []).forEach(c => walk(c, world[i])); };
  const I = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  j.scenes[j.scene || 0].nodes.forEach(r => walk(r, I));
  pose(j, world);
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
      const uv1 = p.attributes.TEXCOORD_1 !== undefined ? acc(g, p.attributes.TEXCOORD_1) : new Float64Array(uv);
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
      prims.push({ mat: p.material, node: node.name, pos: op, nrm: on, uv, uv1, idx: Uint32Array.from(acc(g, p.indices)) });
    }
  });
  return prims;
}

function merge(list) {
  const m = { pos: [], nrm: [], uv: [], uv1: [], idx: [] };
  for (const p of list) {
    const base = m.pos.length / 3;
    for (const k of ['pos', 'nrm', 'uv', 'uv1']) for (const x of p[k]) m[k].push(x);
    for (const i of p.idx) m.idx.push(i + base);
  }
  return m;
}

// ---- images: composed here as raw RGBA, compressed to WebP by the browser page below ----
const jobs = [], jobByKey = new Map(), cache = new Map();
const readPng = (key, load) => { if (!cache.has(key)) cache.set(key, decode(load())); return cache.get(key); };

// area-averaging resize of one RGBA image
function resize(img, w, h) {
  if (img.w === w && img.h === h) return Buffer.from(img.px);
  const pass = (src, sw, sh, dw) => { // shrink or stretch rows, then transpose
    const out = Buffer.alloc(dw * sh * 4), step = sw / dw;
    for (let y = 0; y < sh; y++) for (let x = 0; x < dw; x++) {
      const x0 = x * step, x1 = x0 + step, sum = [0, 0, 0, 0]; let tot = 0;
      for (let i = Math.floor(x0); i < Math.ceil(x1 - 1e-9); i++) {
        const k = Math.min(i + 1, x1) - Math.max(i, x0), o = (y * sw + Math.min(i, sw - 1)) * 4;
        for (let c = 0; c < 4; c++) sum[c] += src[o + c] * k;
        tot += k;
      }
      const d = (x * sh + y) * 4;
      for (let c = 0; c < 4; c++) out[d + c] = Math.round(sum[c] / tot);
    }
    return out;
  };
  return pass(pass(img.px, img.w, img.h, w), img.h, w, h);
}

const addJob = (key, name, make) => {
  if (!jobByKey.has(key)) { jobByKey.set(key, jobs.length); jobs.push({ name, ...make() }); }
  return jobByKey.get(key);
};

const maxSide = (name) => (SIZES.find(([re]) => re.test(name)) || [0, 512])[1];

function sourceImage(g, texIndex) {
  const image = g.j.textures[texIndex].source, im = g.j.images[image], v = g.j.bufferViews[im.bufferView];
  return { name: im.name, ...readPng(im.name, () => g.bin.slice(v.byteOffset || 0, (v.byteOffset || 0) + v.byteLength)) };
}

function colourJob(img, masked, isNormal) {
  return addJob(img.name + (masked ? 'm' : ''), img.name, () => {
    const max = maxSide(img.name), w = Math.min(max, img.w), h = Math.min(max, img.h), px = resize(img, w, h), paint = LUMA_MASK[img.name];
    for (let i = 0; i < w * h * 4; i += 4) {
      if (!masked) { px[i + 3] = 255; continue; }
      if (paint) { px[i + 3] = Math.min(255, px[i] * 2); px[i] = paint[0]; px[i + 1] = paint[1]; px[i + 2] = paint[2]; }
      else if (BLACK_KEY.test(img.name)) px[i + 3] = Math.max(px[i], px[i + 1], px[i + 2]) < 12 ? 0 : 255;
    }
    return { w, h, px, quality: isNormal ? 0.9 : 0.86 };
  });
}

const mapFile = (name) => name && fs.existsSync(path.join(MAPS, name + '.png')) ? path.join(MAPS, name + '.png') : null;

// grey maps packed into one image: [red, green, blue], each a map file or a constant
function packJob(channels, label, max) {
  return addJob('pack:' + channels.join(), label, () => {
    const imgs = channels.map(c => typeof c === 'string' ? readPng(c, () => c) : null);
    const w = Math.min(max, Math.max(4, ...imgs.map(i => i ? i.w : 0))), h = Math.min(max, Math.max(4, ...imgs.map(i => i ? i.h : 0)));
    const px = Buffer.alloc(w * h * 4, 255);
    channels.forEach((c, k) => {
      const src = imgs[k] ? resize(imgs[k], w, h) : null;
      for (let i = 0; i < w * h; i++) px[i * 4 + k] = src ? src[i * 4] : c;
    });
    return { w, h, px, quality: 0.86 };
  });
}

// the game stores a normal map's x in red/green/blue and its y in alpha
function detailJob(name, max) {
  return addJob('detail:' + name, name, () => {
    const img = readPng(mapFile(name), () => mapFile(name)), w = Math.min(max, img.w), h = Math.min(max, img.h), px = resize(img, w, h);
    for (let i = 0; i < w * h * 4; i += 4) {
      const x = px[i] / 127.5 - 1, y = px[i + 3] / 127.5 - 1;
      px[i + 1] = px[i + 3]; px[i + 2] = Math.round((Math.sqrt(Math.max(0, 1 - x * x - y * y)) + 1) * 127.5); px[i + 3] = 255;
    }
    return { w, h, px, quality: 0.9 };
  });
}

// ---- one model: geometry and materials; images stay job numbers until they are encoded ----
function prepare(model) {
  const g = readGlb(path.join(SRC, model.src));
  const params = PARAMS[/Child/.test(model.src) ? 'Child' : 'Adult'];
  const prims = skinned(g).filter(p => !DROP.includes(g.j.materials[p.mat].name));
  const mn = [1e9, 1e9, 1e9], mx = [-1e9, -1e9, -1e9];
  for (const p of prims) for (let i = 0; i < p.pos.length; i++) { mn[i % 3] = Math.min(mn[i % 3], p.pos[i]); mx[i % 3] = Math.max(mx[i % 3], p.pos[i]); }
  const scale = model.height / (mx[1] - mn[1]), shift = [(mn[0] + mx[0]) / 2, mn[1], (mn[2] + mx[2]) / 2];
  for (const p of prims) for (let i = 0; i < p.pos.length; i++) p.pos[i] = (p.pos[i] - shift[i % 3]) * scale;

  const byMat = new Map();
  for (const p of prims) { if (!byMat.has(p.mat)) byMat.set(p.mat, []); byMat.get(p.mat).push(p); }
  const parts = [];
  for (const [mi, list] of byMat) {
    const src = g.j.materials[mi], pbr = src.pbrMetallicRoughness || {}, x = src.extras;
    const slot = (s) => { const i = x.samplers.indexOf(s); return i < 0 ? null : x.textures[i]; };
    const masked = src.alphaMode === 'MASK', hasColour = !!pbr.baseColorTexture;
    const tiled = x.samplers.includes('_ao1'); // woven cloth: tiled weave on uv0, the garment's AO on uv1
    const set = params[src.name] || {};
    const part = { name: src.name, doubleSided: !!src.doubleSided, factor: pbr.baseColorFactor, masked, mesh: merge(list), tex: {}, tiled };
    if (/Hair/.test(src.name) && !hasColour && set.tint) part.factor = [...set.tint, 1]; // the game colours this hair itself
    if (tiled) {
      part.mesh.uv = part.mesh.uv.map((x, i) => x * set.tile[i % 2]);
      if (hasColour && set.tint) part.factor = [...set.tint, 1];
    }
    const detail = slot('_n1');
    if (detail && mapFile(detail)) {
      const skin = /^Skin_Detail/.test(detail);
      part.detail = { job: detailJob(detail, skin ? 128 : 512), uv: skin ? 0 : 1, scale: skin ? set.tile : [1, 1] };
    }
    if (hasColour) part.tex.colour = colourJob(sourceImage(g, pbr.baseColorTexture.index), masked, false);
    if (src.normalTexture) part.tex.normal = colourJob(sourceImage(g, src.normalTexture.index), false, true);
    const rough = mapFile(slot('_rgh0')), metal = mapFile(slot('_mt0')), ao = mapFile(slot(tiled ? '_ao1' : '_ao0'));
    const isMetal = /Metal/.test(src.name);
    part.roughness = rough ? 1 : (ROUGH.find(([re]) => re.test(src.name)) || [0, 0.8])[1];
    part.metalness = metal ? 1 : isMetal ? 0.9 : 0;
    if (tiled) {
      if (rough) part.tex.surface = packJob([255, rough, 0], slot('_rgh0'), 512);
      if (ao) part.tex.ao = packJob([ao, 255, 255], slot('_ao1'), 512);
    } else if (rough || metal || ao) {
      const job = packJob([ao || 255, rough || 255, metal || (isMetal ? 255 : 0)], 'surface_' + src.name, maxSide(slot('_a0') || src.name) >= 1024 ? 768 : 512);
      if (rough || metal) part.tex.surface = job;
      if (ao) part.tex.ao = job;
    }
    parts.push(part);
  }
  return { model, parts };
}

// ---- GLB writer ----
function write({ model, parts }, encoded) {
  const bufs = []; let len = 0;
  const ext = ['KHR_mesh_quantization', 'EXT_texture_webp'];
  const j = { asset: { version: '2.0', generator: 'tools/convert_remake.cjs' }, extensionsUsed: ext, extensionsRequired: ext,
    scene: 0, scenes: [{ nodes: [0] }], nodes: [{ name: 'linkRemake', mesh: 0 }], meshes: [{ name: 'linkRemake', primitives: [] }], materials: [], textures: [], images: [],
    samplers: [{ magFilter: 9729, minFilter: 9987, wrapS: 10497, wrapT: 10497 }], accessors: [], bufferViews: [], buffers: [{ byteLength: 0 }] };
  const view = (data, target, stride) => {
    const pad = (4 - len % 4) % 4; if (pad) { bufs.push(Buffer.alloc(pad)); len += pad; }
    const v = { buffer: 0, byteOffset: len, byteLength: data.length }; if (target) v.target = target; if (stride) v.byteStride = stride;
    bufs.push(data); len += data.length; return j.bufferViews.push(v) - 1;
  };
  const accessor = (a) => j.accessors.push(a) - 1;
  const textures = new Map();
  const texture = (job) => {
    if (!textures.has(job)) {
      j.images.push({ bufferView: view(encoded[job]), mimeType: 'image/webp', name: jobs[job].name });
      textures.set(job, j.textures.push({ sampler: 0, extensions: { EXT_texture_webp: { source: j.images.length - 1 } } }) - 1);
    }
    return textures.get(job);
  };

  // One uniform position scale for the whole model, applied on the node, so shared seams stay shut.
  const extent = Math.max(model.height, ...parts.map(p => p.mesh.pos.reduce((m, x) => Math.max(m, Math.abs(x)), 0)));
  const q = extent / 32767;
  j.nodes[0].scale = [q, q, q]; // un-normalized int16 positions, node scale restores scene units
  let tris = 0;
  for (const part of parts) {
    const p = part.mesh, n = p.pos.length / 3, t = part.tex;
    tris += p.idx.length / 3;
    const mat = { name: part.name, doubleSided: part.doubleSided, pbrMetallicRoughness: { metallicFactor: part.metalness, roughnessFactor: part.roughness } };
    if (part.factor) mat.pbrMetallicRoughness.baseColorFactor = part.factor;
    if (t.colour !== undefined) mat.pbrMetallicRoughness.baseColorTexture = { index: texture(t.colour) };
    if (t.normal !== undefined) mat.normalTexture = { index: texture(t.normal) };
    if (t.surface !== undefined) mat.pbrMetallicRoughness.metallicRoughnessTexture = { index: texture(t.surface) };
    if (t.ao !== undefined) mat.occlusionTexture = { index: texture(t.ao), texCoord: part.tiled ? 1 : 0 };
    if (part.detail) mat.extras = { detail: { texture: texture(part.detail.job), uv: part.detail.uv, scale: part.detail.scale } };
    if (part.masked) { mat.alphaMode = 'MASK'; mat.alphaCutoff = /Hair|Eyelash|Eyebrow/.test(part.name) ? 0.3 : 0.5; }

    const pos = Buffer.alloc(n * 8), nrm = Buffer.alloc(n * 4), lo = [32767, 32767, 32767], hi = [-32767, -32767, -32767];
    for (let v = 0; v < n; v++) for (let k = 0; k < 3; k++) {
      const x = Math.round(p.pos[v * 3 + k] / q); pos.writeInt16LE(x, v * 8 + k * 2); lo[k] = Math.min(lo[k], x); hi[k] = Math.max(hi[k], x);
      nrm.writeInt8(Math.round(Math.max(-1, Math.min(1, p.nrm[v * 3 + k])) * 127), v * 4 + k);
    }
    const attributes = {
      POSITION: accessor({ bufferView: view(pos, 34962, 8), componentType: 5122, count: n, type: 'VEC3', min: lo, max: hi }),
      NORMAL: accessor({ bufferView: view(nrm, 34962, 4), componentType: 5120, normalized: true, count: n, type: 'VEC3' })
    };
    const uvSet = (data) => {
      // wrap-safe: uint16 only when every uv is inside 0..1, else floats
      const unit = data.every(x => x >= 0 && x <= 1);
      const uv = unit ? Buffer.from(Uint16Array.from(data, x => Math.round(x * 65535)).buffer) : Buffer.from(Float32Array.from(data).buffer);
      return accessor({ bufferView: view(uv, 34962), componentType: unit ? 5123 : 5126, normalized: unit, count: n, type: 'VEC2' });
    };
    if (Object.keys(t).length || /Hair/.test(part.name)) attributes.TEXCOORD_0 = uvSet(p.uv);
    if (part.tiled) attributes.TEXCOORD_1 = uvSet(p.uv1);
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

// ---- local image-compression page ----
const PAGE = `<!doctype html><title>encoding</title><p id=s>encoding...</p><script>
(async()=>{const list=await (await fetch('/jobs')).json();
for(let i=0;i<list.length;i++){const {w,h,quality}=list[i];
 const px=new Uint8ClampedArray(await (await fetch('/raw/'+i)).arrayBuffer());
 const c=new OffscreenCanvas(w,h);c.getContext('2d').putImageData(new ImageData(px,w,h),0,0);
 await fetch('/out/'+i,{method:'POST',body:await c.convertToBlob({type:'image/webp',quality})});
 document.getElementById('s').textContent=(i+1)+' / '+list.length;}
document.title='done';})();
</script>`;

const prepared = MODELS.map(prepare), encoded = [];
let left = jobs.length;
const server = http.createServer((req, res) => {
  const [, what, i] = req.url.split('/');
  if (what === 'jobs') return res.end(JSON.stringify(jobs.map(({ w, h, quality }) => ({ w, h, quality }))));
  if (what === 'raw') return res.end(jobs[i].px);
  if (what === 'out') {
    const body = [];
    req.on('data', d => body.push(d));
    return req.on('end', () => {
      const data = Buffer.concat(body);
      if (data.toString('latin1', 8, 12) !== 'WEBP') throw new Error('this browser cannot write WebP');
      if (!encoded[i]) left--;
      encoded[i] = data; res.end();
      if (!left) { prepared.forEach(p => write(p, encoded)); server.close(); server.closeAllConnections(); }
    });
  }
  res.setHeader('content-type', 'text/html'); res.end(PAGE);
});
server.listen(0, '127.0.0.1', () => console.log('open http://127.0.0.1:' + server.address().port + '/ to compress', jobs.length, 'images'));
