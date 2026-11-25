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

// cheat codes (NTSC-U 1.2: Kokiri 0x800F8128, Goron +3, Zora +6)
assert.deepStrictEqual(X.gamesharkLines('kokiri', diff), ['800F8128 00FE', '800F8129 0001', '800F812A 0001']);
assert.deepStrictEqual(X.gamesharkLines('goron', diff), ['800F812B 0080', '800F812C 0080', '800F812D 0080']);
assert.deepStrictEqual(X.gamesharkLines('zora', diff), ['800F812E 0027', '800F812F 0062', '800F8130 00C4']);
assert.deepStrictEqual(X.gamesharkLines('zora', same), ['800F812E 003B', '800F812F 009B', '800F8130 0024']);
assert.throws(() => X.gamesharkLines('nope', diff), /Unknown tunic/);
assert.strictEqual(X.gamesharkText(diff).split('\n').filter(l => !l.startsWith('//')).length, 9);
assert.strictEqual(X.retroarchCht(diff), [
  'cheats = 3', '',
  'cheat0_desc = "Kokiri Tunic #FE0101"', 'cheat0_code = "800F8128 00FE+800F8129 0001+800F812A 0001"', 'cheat0_enable = true', '',
  'cheat1_desc = "Goron Tunic #808080"', 'cheat1_code = "800F812B 0080+800F812C 0080+800F812D 0080"', 'cheat1_enable = true', '',
  'cheat2_desc = "Zora Tunic #2762C4"', 'cheat2_code = "800F812E 0027+800F812F 0062+800F8130 00C4"', 'cheat2_enable = true', ''].join('\n'));
assert.strictEqual(X.project64Cht(diff), [
  '[693BA2AE-B7F14E9F-C:45]', 'Name=Zelda no Densetsu - Toki no Ocarina (NTSC-U 1.2)',
  'Cheat0="Kokiri Tunic #FE0101",800F8128 00FE,800F8129 0001,800F812A 0001',
  'Cheat1="Goron Tunic #808080",800F812B 0080,800F812C 0080,800F812D 0080',
  'Cheat2="Zora Tunic #2762C4",800F812E 0027,800F812F 0062,800F8130 00C4', ''].join('\n'));
assert.throws(() => X.retroarchCht({ mode: 'same', kokiri: 'nope' }));
console.log('cosmetics tests passed');
