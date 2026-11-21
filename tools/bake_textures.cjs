// Embeds the extracted OoT Link textures (PNG files named by segment address,
// e.g. from the Models Resource "High Poly" rips) into the flat-colour GLBs.
// Usage: node tools/bake_textures.js <young-link-png-dir> <adult-link-png-dir>
// Run it on the ORIGINAL (untextured) GLBs from git; it is not idempotent.
// Rewrites object_link_child.glb / object_link_boy.glb in place, then run
// tools/sync_b64.cjs to refresh the base64 constants in app3d.js.
const fs = require('fs'), path = require('path');
const { decode } = require('./png.cjs');

// GLB material prefix -> rip texture file (matched by triangle count + UV range).
const CHILD = {
  '04001A40':'04001a40','04001C40':'04001c40','04001D40':'04001d40','04001F40':'04001f40',
  '08000000':'08000000','09000000':'09000000',
  '06005000':'06006400','06005A80':'06005200','06006380':'06005000','06006480':'0600a1f0',
  '06006608':'0600a2f0','06005F80':'06005c00','06005B80':'06006000','06005680':'06006880','06005600':'06006800',
};
const ADULT = {
  '04001A40':'04001A40','04001C40':'04001C40','04001D40':'04001D40','04001F40':'04001F40',
  '08000000':'08000000','09000000':'09000000',
  '06005200':'06006F00','06005280':'06006700','06005A80':'06006F80','06005E80':'06006100',
  '06006080':'06006300','06006280':'06006500','06006480':'06006000','06006580':'06007980',
  '06006980':'06007180','06007180':'06005000','06007280':'06005100','06007380':'06005200',
  '06007480':'06009580','06007880':'06007F80','06007C80':'0600D2B8','06008080':'0600D538',
  '06008280':'0600D738','060086E8':'0600DC38','06008CE8':'0600E838','06008EE8':'06009380',
};

function bake(glbPath, dir, map) {
  const b = fs.readFileSync(glbPath);
  const jl = b.readUInt32LE(12);
  const j = JSON.parse(b.slice(20, 20 + jl).toString());
  let bin = b.slice(20 + jl + 8);
  // UV extents per material
  const ext = {};
  for (const m of j.meshes) for (const p of m.primitives) {
    const a = j.accessors[p.attributes.TEXCOORD_0], bv = j.bufferViews[a.bufferView];
    const o = (bv.byteOffset || 0) + (a.byteOffset || 0), s = bv.byteStride || 8;
    const e = ext[p.material] = ext[p.material] || [1e9, -1e9, 1e9, -1e9];
    for (let i = 0; i < a.count; i++) {
      const u = bin.readFloatLE(o + i * s), v = bin.readFloatLE(o + i * s + 4);
      e[0] = Math.min(e[0], u); e[1] = Math.max(e[1], u); e[2] = Math.min(e[2], v); e[3] = Math.max(e[3], v);
    }
  }
  // The ZZENV (tunic) meshes have the game's green env colour baked into COLOR_0
  // (G only, R/B ~0), which would multiply with any picked tint and turn it black.
  // Rewrite them to neutral grey shading so texture * tint * shading works.
  let gmax = 0; const zz = [];
  for (const m of j.meshes) for (const p of m.primitives) {
    if (!/ZZENV|^Collar/.test(j.materials[p.material].name)) continue;
    const a = j.accessors[p.attributes.COLOR_0], bv = j.bufferViews[a.bufferView];
    const o = (bv.byteOffset || 0) + (a.byteOffset || 0);
    zz.push([a, o]);
    for (let i = 0; i < a.count; i++) gmax = Math.max(gmax, bin.readUInt16LE(o + i * 8 + 2));
  }
  for (const [a, o] of zz) for (let i = 0; i < a.count; i++) {
    const g = Math.round(Math.min(1, bin.readUInt16LE(o + i * 8 + 2) / gmax) * 0.6 * 65535);
    bin.writeUInt16LE(g, o + i * 8); bin.writeUInt16LE(g, o + i * 8 + 2); bin.writeUInt16LE(g, o + i * 8 + 4);
  }
  for (const m of j.materials) if (/ZZENV|^Collar/.test(m.name)) m.pbrMetallicRoughness.baseColorFactor = [1, 1, 1, 1];
  const wrap = (lo, hi) => (lo >= -0.08 && hi <= 1.1) ? 33071 : (lo < -1 && hi > 1 && Math.abs(lo + hi) < 0.1 ? 33648 : 10497);
  j.images = []; j.textures = []; j.samplers = [];
  const bufs = [bin]; let len = bin.length;
  const imgIdx = {}, sampIdx = {};
  j.materials.forEach((m, mi) => {
    const key = (m.name.match(/^mtl_([0-9A-Fa-f]{8})/) || [])[1];
    const file = key && map[key.toUpperCase()];
    if (!file) return;
    const fp = path.join(dir, file + '.png');
    if (!imgIdx[file]) {
      const png = fs.readFileSync(fp);
      const pad = (4 - len % 4) % 4; if (pad) { bufs.push(Buffer.alloc(pad)); len += pad; }
      j.bufferViews.push({ buffer: 0, byteOffset: len, byteLength: png.length });
      bufs.push(png); len += png.length;
      j.images.push({ bufferView: j.bufferViews.length - 1, mimeType: 'image/png', name: file });
      imgIdx[file] = { i: j.images.length - 1, alpha: (() => { const d = decode(fp).px; for (let k = 3; k < d.length; k += 4) if (d[k] < 255) return true; return false; })() };
    }
    const e = ext[mi] || [0, 1, 0, 1];
    const sk = wrap(e[0], e[1]) + ',' + wrap(e[2], e[3]);
    if (sampIdx[sk] === undefined) {
      j.samplers.push({ magFilter: 9729, minFilter: 9987, wrapS: wrap(e[0], e[1]), wrapT: wrap(e[2], e[3]) });
      sampIdx[sk] = j.samplers.length - 1;
    }
    j.textures.push({ source: imgIdx[file].i, sampler: sampIdx[sk] });
    m.pbrMetallicRoughness.baseColorTexture = { index: j.textures.length - 1 };
    if (imgIdx[file].alpha) { m.alphaMode = 'MASK'; m.alphaCutoff = 0.5; }
  });
  const tail = (4 - len % 4) % 4; if (tail) { bufs.push(Buffer.alloc(tail)); len += tail; }
  j.buffers[0].byteLength = len;
  const nb = Buffer.concat(bufs);
  let js = Buffer.from(JSON.stringify(j)); const jp = (4 - js.length % 4) % 4; js = Buffer.concat([js, Buffer.alloc(jp, 0x20)]);
  const head = Buffer.alloc(12); head.write('glTF'); head.writeUInt32LE(2, 4); head.writeUInt32LE(12 + 8 + js.length + 8 + nb.length, 8);
  const h1 = Buffer.alloc(8); h1.writeUInt32LE(js.length, 0); h1.write('JSON', 4);
  const h2 = Buffer.alloc(8); h2.writeUInt32LE(nb.length, 0); h2.writeUInt32LE(0x004E4942, 4);
  fs.writeFileSync(glbPath, Buffer.concat([head, h1, js, h2, nb]));
  const missing = j.materials.filter(m => !m.pbrMetallicRoughness.baseColorTexture).map(m => m.name);
  console.log(path.basename(glbPath), 'textured', j.textures.length, 'untextured:', missing.join(', '), 'bytes', fs.statSync(glbPath).size);
}
const root = path.join(__dirname, '..');
bake(path.join(root, 'object_link_child.glb'), process.argv[2], CHILD);
bake(path.join(root, 'object_link_boy.glb'), process.argv[3], ADULT);
