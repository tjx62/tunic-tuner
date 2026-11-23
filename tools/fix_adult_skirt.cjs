// TP-30: makes the adult 3DS tunic body/skirt material (material1_001__link_01g) single-sided in
// object_link_boy_3ds.glb. Its skirt has an inner lining layer at the same positions as the outer
// surface (same verts, opposite winding, dark texture row); double-sided it z-fights and the lining
// shows as a dark band at the hem. Single-sided hides the lining. Same effect as
// `convert_3ds.cjs ... --single-sided material1_001__link_01g`. Idempotent.
//   node tools/fix_adult_skirt.cjs [glb]
const fs = require('fs');
const f = process.argv[2] || 'object_link_boy_3ds.glb';
const b = fs.readFileSync(f);
const jl = b.readUInt32LE(12);
const j = JSON.parse(b.slice(20, 20 + jl).toString());
let n = 0;
for (const m of j.materials) if (m.name === 'material1_001__link_01g' && m.doubleSided) { delete m.doubleSided; n++; }
let js = Buffer.from(JSON.stringify(j)); while (js.length % 4) js = Buffer.concat([js, Buffer.from(' ')]);
const rest = b.slice(20 + jl);
const hdr = Buffer.from(b.slice(0, 12)); hdr.writeUInt32LE(12 + 8 + js.length + rest.length, 8);
const ch = Buffer.alloc(8); ch.writeUInt32LE(js.length, 0); ch.write('JSON', 4, 'latin1');
fs.writeFileSync(f, Buffer.concat([hdr, ch, js, rest]));
console.error(n ? 'patched' : 'already single-sided', f);
