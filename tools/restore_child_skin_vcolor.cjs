// TP-32: undo tools/strip_child_skin_vcolor.cjs. Dropping COLOR_0 from the Young Link skin also dropped
// the N64 shading, so face/arms/legs rendered flat and much too pale. The blotches are fixed by the UV
// flattening (flatten_child_limb_skin.cjs) and the mirrored wrap, not by vertex colors, so give the skin
// primitives their COLOR_0 back (the accessors are still in the file), lifted toward white (c' = 0.7 + 0.3c)
// so the skin keeps a little shading but reads as the warm tan of the N64 reference instead of dark olive.
// Child only. Idempotent (only touches primitives that have no COLOR_0 yet).
// Run tools/sync_b64.cjs afterwards.
const fs = require('fs'), path = require('path');
const p = path.join(__dirname, '..', 'object_link_child.glb'), b = fs.readFileSync(p);
const jl = b.readUInt32LE(12), j = JSON.parse(b.slice(20, 20 + jl).toString());
const bin = b.slice(20 + jl); // BIN chunk incl. its 8-byte header (data starts at +8)
const SKIN = { mtl_08000000: 0, mtl_06006380: 10, mtl_09000000: 15, mtl_06005A80: 20, mtl_06006480: 35 }; // COLOR_0 accessor per material
for (const m of j.meshes) for (const pr of m.primitives) {
  const n = j.materials[pr.material].name;
  if (n in SKIN && pr.attributes.COLOR_0 === undefined) {
    pr.attributes.COLOR_0 = SKIN[n];
    const a = j.accessors[SKIN[n]], bv = j.bufferViews[a.bufferView];
    const st = bv.byteStride || 8, o0 = 8 + (bv.byteOffset || 0) + (a.byteOffset || 0); // VEC4 uint16 normalized
    for (let k = 0; k < a.count; k++) for (let c = 0; c < 3; c++) {
      const o = o0 + k * st + c * 2;
      bin.writeUInt16LE(Math.round(65535 * (0.7 + 0.3 * bin.readUInt16LE(o) / 65535)), o);
    }
  }
}
let js = Buffer.from(JSON.stringify(j)); js = Buffer.concat([js, Buffer.alloc((4 - js.length % 4) % 4, 0x20)]);
const head = Buffer.alloc(12); head.write('glTF'); head.writeUInt32LE(2, 4); head.writeUInt32LE(12 + 8 + js.length + bin.length, 8);
const h1 = Buffer.alloc(8); h1.writeUInt32LE(js.length, 0); h1.write('JSON', 4);
fs.writeFileSync(p, Buffer.concat([head, h1, js, bin]));
