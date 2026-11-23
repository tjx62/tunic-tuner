// Young Link skin fix: the exporter turned the N64 per-vertex lighting values (grey 0.05..0.5)
// into COLOR_0, and three.js multiplies base color by it, so skin renders dark olive and
// blotchy instead of the pale texture colour (compare the N64 reference render, which ignores
// them). Drop COLOR_0 from the skin primitives only (limbs/hands, legs, face). Child only;
// tunic, hat, boots, hair etc. keep theirs. Idempotent. Run tools/sync_b64.cjs afterwards.
const fs = require('fs'), path = require('path');
const p = path.join(__dirname, '..', 'object_link_child.glb'), b = fs.readFileSync(p);
const jl = b.readUInt32LE(12), j = JSON.parse(b.slice(20, 20 + jl).toString());
const bin = b.slice(20 + jl);
const SKIN = ['mtl_06005A80', 'mtl_06006480', 'mtl_06006380', 'mtl_08000000', 'mtl_09000000'];
for (const m of j.meshes) for (const pr of m.primitives)
  if (SKIN.includes(j.materials[pr.material].name)) delete pr.attributes.COLOR_0;
let js = Buffer.from(JSON.stringify(j)); js = Buffer.concat([js, Buffer.alloc((4 - js.length % 4) % 4, 0x20)]);
const head = Buffer.alloc(12); head.write('glTF'); head.writeUInt32LE(2, 4); head.writeUInt32LE(12 + 8 + js.length + bin.length, 8);
const h1 = Buffer.alloc(8); h1.writeUInt32LE(js.length, 0); h1.write('JSON', 4);
fs.writeFileSync(p, Buffer.concat([head, h1, js, bin]));
