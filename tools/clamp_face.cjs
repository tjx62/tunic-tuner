// Face fix: the eyes (mtl_08000000) and mouth (mtl_09000000) meshes cover the
// whole face with planar UVs well outside 0..1. In-game those textures are
// clamped (their borders are plain skin); REPEAT tiled the eyes over the
// chin and neck. Switch both materials to a CLAMP_TO_EDGE sampler. Idempotent.
const fs = require('fs'), path = require('path');
for (const f of ['object_link_child.glb', 'object_link_boy.glb']) {
  const p = path.join(__dirname, '..', f), b = fs.readFileSync(p);
  const jl = b.readUInt32LE(12), j = JSON.parse(b.slice(20, 20 + jl).toString());
  const bin = b.slice(20 + jl);
  let si = j.samplers.findIndex(s => s.wrapS === 33071 && s.wrapT === 33071);
  if (si < 0) { j.samplers.push({ magFilter: 9729, minFilter: 9987, wrapS: 33071, wrapT: 33071 }); si = j.samplers.length - 1; }
  for (const m of j.materials) if (/^mtl_0[89]000000$/.test(m.name)) j.textures[m.pbrMetallicRoughness.baseColorTexture.index].sampler = si;
  let js = Buffer.from(JSON.stringify(j)); js = Buffer.concat([js, Buffer.alloc((4 - js.length % 4) % 4, 0x20)]);
  const head = Buffer.alloc(12); head.write('glTF'); head.writeUInt32LE(2, 4); head.writeUInt32LE(12 + 8 + js.length + bin.length, 8);
  const h1 = Buffer.alloc(8); h1.writeUInt32LE(js.length, 0); h1.write('JSON', 4);
  fs.writeFileSync(p, Buffer.concat([head, h1, js, bin]));
}
