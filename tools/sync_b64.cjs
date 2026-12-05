// Refreshes CHILD_GLB_B64 / ADULT_GLB_B64 / CHILD_3DS_GLB_B64 / ADULT_3DS_GLB_B64 /
// CHILD_REMAKE_GLB_B64 / ADULT_REMAKE_GLB_B64 in app3d.js from the .glb files.
const fs = require('fs'), path = require('path');
const root = path.join(__dirname, '..'), f = path.join(root, 'app3d.js');
let s = fs.readFileSync(f, 'utf8');
for (const [k, g] of [['CHILD_GLB_B64', 'object_link_child.glb'], ['ADULT_GLB_B64', 'object_link_boy.glb'], ['CHILD_3DS_GLB_B64', 'object_link_child_3ds.glb'], ['ADULT_3DS_GLB_B64', 'object_link_boy_3ds.glb'], ['CHILD_REMAKE_GLB_B64', 'object_link_child_remake.glb'], ['ADULT_REMAKE_GLB_B64', 'object_link_boy_remake.glb']])
  s = s.replace(new RegExp('const ' + k + '="[^"]*"'), () => 'const ' + k + '="' + fs.readFileSync(path.join(root, g)).toString('base64') + '"');
fs.writeFileSync(f, s);
