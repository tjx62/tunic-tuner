// Young Link skin patches fix: the limb pieces sample detailed parts of skin textures instead of
// the flat skin area. mtl_06005A80 is the ear texture (dark gold ear shape on flat f8d888) but its
// arm and shin vertices carry UVs that land on the ear pattern; mtl_06006480 is the hand/finger
// texture (brown border + finger shading) but the whole hand mesh samples it. The N64 reference
// shows all of that as flat pale cream. Point those vertices' UVs at a flat cream texel of the same
// texture (materials/names untouched, so repostLegs and the picker keep working). Ears (y > 1.95 in
// mtl_06005A80) keep their pattern. Child only. Idempotent. Run tools/sync_b64.cjs afterwards.
const fs = require('fs'), path = require('path');
const p = path.join(__dirname, '..', 'object_link_child.glb'), b = fs.readFileSync(p);
const jl = b.readUInt32LE(12), j = JSON.parse(b.slice(20, 20 + jl).toString());
const bin = b.slice(20 + jl + 8); // view into b: edits write straight through
const acc = i => { const a = j.accessors[i], bv = j.bufferViews[a.bufferView];
  return { n: a.count, o: (bv.byteOffset || 0) + (a.byteOffset || 0), st: bv.byteStride || 8 }; };
const fix = (matName, u, v, keep) => {
  const pr = j.meshes[0].primitives.find(q => j.materials[q.material].name === matName);
  const P = acc(pr.attributes.POSITION), U = acc(pr.attributes.TEXCOORD_0);
  let n = 0;
  for (let k = 0; k < P.n; k++) {
    if (keep && keep(bin.readFloatLE(P.o + k * 12 + 4))) continue;
    bin.writeFloatLE(u, U.o + k * U.st); bin.writeFloatLE(v, U.o + k * U.st + 4); n++;
  }
  console.log(matName, 'flattened', n, 'of', P.n);
};
fix('mtl_06005A80', 0.06, 0.03, y => y > 1.95);   // arms + shins -> flat f8d888 corner
fix('mtl_06006480', 0.5, 0.97, null);             // hands -> flat f8e090 strip at the bottom
fs.writeFileSync(p, b);
