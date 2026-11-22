// Young Link arm fix: the skin material (mtl_06005A80) maps the fist texture onto the
// forearm/hand with U running outside 0..1 (left arm 1.1..2.1, right arm -1.4..1.6). In-game
// that tile is S-MIRRORed; the glTF export lost that and used REPEAT, so the dark fist/thumb
// pattern showed up as blotches on the forearms. Give that texture its own sampler with
// MIRRORED_REPEAT on S (T stays clamped). Child only; adult is untouched. Idempotent.
const fs = require('fs'), path = require('path');
const p = path.join(__dirname, '..', 'object_link_child.glb'), b = fs.readFileSync(p);
const jl = b.readUInt32LE(12), j = JSON.parse(b.slice(20, 20 + jl).toString());
const bin = b.slice(20 + jl);
let si = j.samplers.findIndex(s => s.wrapS === 33648 && s.wrapT === 33071);
if (si < 0) { j.samplers.push({ magFilter: 9729, minFilter: 9987, wrapS: 33648, wrapT: 33071 }); si = j.samplers.length - 1; }
const m = j.materials.find(m => m.name === 'mtl_06005A80');
j.textures[m.pbrMetallicRoughness.baseColorTexture.index].sampler = si;
let js = Buffer.from(JSON.stringify(j)); js = Buffer.concat([js, Buffer.alloc((4 - js.length % 4) % 4, 0x20)]);
const head = Buffer.alloc(12); head.write('glTF'); head.writeUInt32LE(2, 4); head.writeUInt32LE(12 + 8 + js.length + bin.length, 8);
const h1 = Buffer.alloc(8); h1.writeUInt32LE(js.length, 0); h1.write('JSON', 4);
fs.writeFileSync(p, Buffer.concat([head, h1, js, bin]));
