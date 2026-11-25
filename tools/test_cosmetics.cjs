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
console.log('cosmetics tests passed');
