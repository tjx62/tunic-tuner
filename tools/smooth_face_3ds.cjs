// TP-31: smooths the shading of the 3DS faces. The face skin is split over three materials (eyes/brows
// "e00"/"c_eye01", mouth "m00"/"c_mouth01", forehead+cheeks+ears+neck "f00") and each half of the
// mirrored face is its own set of verts. The OBJ normals were per-piece: at the nose/center line the two
// halves had mirrored sideways normals (a crease) and at the seams between the three materials the
// normals disagreed by tens of degrees, which lit as a hard light/dark band under the eyes.
// This welds the skin prims by position and rewrites their normals as the area-weighted average of the
// triangles meeting at each point, in place (same sizes). Idempotent.
//   node tools/smooth_face_3ds.cjs <glb> [<glb> ...]
const fs = require('fs');
const SKIN = /(__link_e00|__link_m00|__link_f00|__c_eye01|__c_mouth01|__childlink_f00)$/, EXCL = /_00\d__/; // _001 etc. = small double-sided flaps, left alone
for (const f of process.argv.slice(2)) {
  const b = fs.readFileSync(f), jl = b.readUInt32LE(12);
  const j = JSON.parse(b.slice(20, 20 + jl).toString()), base = 20 + jl + 8;
  const acc = (i) => { const a = j.accessors[i], v = j.bufferViews[a.bufferView]; return { n: a.count, o: base + (v.byteOffset || 0) + (a.byteOffset || 0) }; };
  const prims = j.meshes[0].primitives.filter(p => SKIN.test(j.materials[p.material].name) && !EXCL.test(j.materials[p.material].name));
  const sum = new Map(), key = (x, y, z) => [x, y, z].map(v => Math.round(v * 1e4)).join(',');
  const data = prims.map(p => {
    const pa = acc(p.attributes.POSITION), ia = acc(p.indices);
    const P = new Float32Array(pa.n * 3); for (let i = 0; i < P.length; i++) P[i] = b.readFloatLE(pa.o + i * 4);
    const I = new Uint32Array(ia.n); for (let i = 0; i < ia.n; i++) I[i] = b.readUInt32LE(ia.o + i * 4);
    const ks = []; for (let i = 0; i < pa.n; i++) { const k = key(P[3 * i], P[3 * i + 1], P[3 * i + 2]); ks.push(k); if (!sum.has(k)) sum.set(k, [0, 0, 0]); }
    for (let t = 0; t < I.length; t += 3) {
      const [a, c, d] = [I[t], I[t + 1], I[t + 2]];
      const e1 = [0, 1, 2].map(k => P[3 * c + k] - P[3 * a + k]), e2 = [0, 1, 2].map(k => P[3 * d + k] - P[3 * a + k]);
      const n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]]; // |n| = 2*area
      for (const v of [a, c, d]) { const s = sum.get(ks[v]); for (let k = 0; k < 3; k++) s[k] += n[k]; }
    }
    return { p, ks };
  });
  for (const { p, ks } of data) {
    const na = acc(p.attributes.NORMAL);
    ks.forEach((k, i) => { const s = sum.get(k), l = Math.hypot(...s) || 1; for (let c = 0; c < 3; c++) b.writeFloatLE(s[c] / l, na.o + (i * 3 + c) * 4); });
  }
  fs.writeFileSync(f, b);
  console.error('smoothed', prims.length, 'face prims,', sum.size, 'welded points in', f);
}
