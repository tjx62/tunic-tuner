// node tools/test_cosmetics.cjs  — tests for the pure export helpers in cosmetics.js
const assert = require('assert');
require('vm').runInThisContext(require('fs').readFileSync(require('path').join(__dirname, '..', 'cosmetics.js'), 'utf8'));
const X = globalThis.TunicExport;

assert.strictEqual(X.normalizeHex('#3b9b24'), '#3B9B24');
assert.strictEqual(X.normalizeHex('3B9B24'), '#3B9B24');
assert.strictEqual(X.normalizeHex(' #3b2 '), '#33BB22');
for (const bad of ['', '#12345', '#1234567', 'gggggg', null, undefined, 12]) assert.strictEqual(X.normalizeHex(bad), null, String(bad));

// per-tunic mode: each tunic keeps its own hex, unchanged (identity, no 5-bit snapping)
const diff = { mode: 'different', kokiri: '#fe0101', goron: '#808080', zora: '#2762c4' };
assert.deepStrictEqual(X.tunicHexes(diff), { kokiri: '#FE0101', goron: '#808080', zora: '#2762C4' });

// same mode: all three equal, even if stale per-slot values are present
const same = { mode: 'same', kokiri: '#3b9b24', goron: '#b02818', zora: '#2762c4' };
assert.deepStrictEqual(X.tunicHexes(same), { kokiri: '#3B9B24', goron: '#3B9B24', zora: '#3B9B24' });

// cosmetics JSON shape the randomizer's plando loader reads
assert.deepStrictEqual(X.cosmeticsObject(diff), { equipment_colors: {
  'Kokiri Tunic': { ':option': 'Custom', color: '#FE0101' },
  'Goron Tunic': { ':option': 'Custom', color: '#808080' },
  'Zora Tunic': { ':option': 'Custom', color: '#2762C4' } } });
assert.deepStrictEqual(JSON.parse(X.cosmeticsJson(same)), X.cosmeticsObject(same));
assert.ok(X.cosmeticsJson(same).includes('\n  "equipment_colors"'));

assert.deepStrictEqual(X.hexBytes('#1E691B'), [0x1e, 0x69, 0x1b]);
assert.throws(() => X.tunicHexes({ mode: 'different', kokiri: 'nope', goron: '#000000', zora: '#000000' }), /Kokiri Tunic/);
assert.throws(() => X.hexBytes('zz'));

// ---- Ship of Harkinian: check against ports of libultraship's own code (kenix3/libultraship da6daf1, as used by SoH 9.3.1) ----
// ConsoleWindow::SetCommand + CheckVarType: '#...' -> stoul(hex) as RRGGBBAA; anything else a plain integer here.
function sohSet(cvars, line) {
  const a = line.split(' ');                       // Console.cpp splits on single spaces
  assert.strictEqual(a[0], 'set'); assert.strictEqual(a.length, 3);
  if (a[2][0] === '#') {
    const val = parseInt(a[2].slice(1), 16) >>> 0;  // std::stoul(&args[2][1], nullptr, 16)
    cvars[a[1]] = { r: (val >>> 24) & 255, g: (val >>> 16) & 255, b: (val >>> 8) & 255, a: val & 255, type: 'RGBA' };
  } else cvars[a[1]] = parseInt(a[2], 10);
}
// ConsoleVariable::LoadFromPath: nested object with Type RGBA/RGB is a colour, other objects recurse, numbers are ints.
function sohLoad(cvars, path, obj) {
  for (const k of Object.keys(obj)) {
    const p = path ? path + '.' + k : k, v = obj[k];
    if (v && typeof v === 'object') {
      if (v.Type === 'RGBA') cvars[p] = { r: v.R, g: v.G, b: v.B, a: v.A, type: 'RGBA' };
      else if (v.Type === 'RGB') cvars[p] = { r: v.R, g: v.G, b: v.B, type: 'RGB' };
      else sohLoad(cvars, p, v);
    } else cvars[p] = v;
  }
}
// z_player_lib.c: tunic used only if .Changed != 0; colour read as 24-bit RGB (CVarGetColor24 accepts RGBA too)
function sohTunicInGame(cvars, id) {
  if (!cvars['gCosmetics.Link.' + id + '.Changed']) return null;
  const c = cvars['gCosmetics.Link.' + id + '.Value'];
  return c ? '#' + [c.r, c.g, c.b].map(n => n.toString(16).padStart(2, '0')).join('').toUpperCase() : null;
}
const IDS = { kokiri: 'KokiriTunic', goron: 'GoronTunic', zora: 'ZoraTunic' };
for (const st of [diff, same, { mode: 'different', kokiri: '#000000', goron: '#FFFFFF', zora: '#010203' }]) {
  const want = X.tunicHexes(st);
  // 1) file route: parse our JSON, load like the game does
  const fromFile = {}; sohLoad(fromFile, '', JSON.parse(X.sohConfigJson(st)).CVars);
  // 2) console route
  const fromCmd = {}; X.sohCommands(st).split('\n').forEach(l => sohSet(fromCmd, l));
  for (const k of Object.keys(IDS)) {
    assert.strictEqual(sohTunicInGame(fromFile, IDS[k]), want[k], 'file ' + k);
    assert.strictEqual(sohTunicInGame(fromCmd, IDS[k]), want[k], 'cmd ' + k);
  }
  assert.deepStrictEqual(fromFile, fromCmd);       // both routes give identical CVars (incl. alpha 255)
}
// serialization: Save() writes R,G,B,A,Type under the Value object, Changed as int; nlohmann dump(4) sorts keys
assert.strictEqual(X.sohConfigJson({ mode: 'different', kokiri: '#FF8800', goron: '#641400', zora: '#003C64' }, ['kokiri']),
`{
    "CVars": {
        "gCosmetics": {
            "Link": {
                "KokiriTunic": {
                    "Changed": 1,
                    "Value": {
                        "A": 255,
                        "B": 0,
                        "G": 136,
                        "R": 255,
                        "Type": "RGBA"
                    }
                }
            }
        }
    }
}`);
assert.deepStrictEqual(Object.keys(JSON.parse(X.sohConfigJson(diff)).CVars.gCosmetics.Link), ['GoronTunic', 'KokiriTunic', 'ZoraTunic']);
assert.strictEqual(X.sohCommands(diff, ['zora']), 'set gCosmetics.Link.ZoraTunic.Value #2762C4FF\nset gCosmetics.Link.ZoraTunic.Changed 1');
assert.ok(!/ .* .* /.test(X.sohName('kokiri', 'Value')));   // no spaces in names (console splits on spaces)
assert.throws(() => X.sohCommands({ mode: 'different', kokiri: 'x', goron: '#000000', zora: '#000000' }), /Kokiri/);
console.log('cosmetics tests passed');
