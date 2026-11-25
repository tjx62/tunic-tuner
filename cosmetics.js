/* Pure helpers for the "Connect to game" export (OoT Randomizer cosmetics).
   No DOM access. A classic <script> that sets globalThis.TunicExport (tools/test_cosmetics.cjs evaluates it in node).
   The game uses the tunic hex exactly (8 bits per channel, TP-35), so the picker hex is exported unchanged. */
globalThis.TunicExport = (function () {
  'use strict';

  /* order and the OoT Randomizer cosmetics names (Cosmetics.py: 'Kokiri Tunic' etc.) */
  var TUNICS = [
    { key: 'kokiri', name: 'Kokiri Tunic' },
    { key: 'goron', name: 'Goron Tunic' },
    { key: 'zora', name: 'Zora Tunic' }
  ];

  /* '#3b9b24' | '3B9B24' | '#3b2' -> '#3B9B24'; anything else -> null (the randomizer's own rule: 3 or 6 hex digits) */
  function normalizeHex(str) {
    if (typeof str !== 'string') return null;
    var s = str.trim().replace(/^#/, '');
    if (/^[0-9a-fA-F]{3}$/.test(s)) s = s.replace(/./g, '$&$&');
    return /^[0-9a-fA-F]{6}$/.test(s) ? '#' + s.toUpperCase() : null;
  }

  /* state = window.tunicColors (or its change detail): {mode, kokiri, goron, zora}.
     'same' mode: all three equal to the shared color. Returns {kokiri, goron, zora} as '#RRGGBB'. */
  function tunicHexes(state) {
    var out = {};
    TUNICS.forEach(function (t) {
      var src = state.mode === 'same' ? state.kokiri : state[t.key];
      var hex = normalizeHex(src);
      if (!hex) throw new Error('Invalid color for ' + t.name + ': ' + src);
      out[t.key] = hex;
    });
    return out;
  }

  /* The cosmetics plando object, shaped like the randomizer's own cosmetics log. */
  function cosmeticsObject(state) {
    var hex = tunicHexes(state), eq = {};
    TUNICS.forEach(function (t) { eq[t.name] = { ':option': 'Custom', color: hex[t.key] }; });
    return { equipment_colors: eq };
  }

  function cosmeticsJson(state) { return JSON.stringify(cosmeticsObject(state), null, 2); }

  /* The three N64 bytes the randomizer writes for a hex (Colors.hex_to_color), for checks and docs. */
  function hexBytes(hex) {
    var h = normalizeHex(hex);
    if (!h) throw new Error('Invalid color: ' + hex);
    return [1, 3, 5].map(function (i) { return parseInt(h.slice(i, i + 2), 16); });
  }

  return { TUNICS: TUNICS, normalizeHex: normalizeHex, tunicHexes: tunicHexes, cosmeticsObject: cosmeticsObject, cosmeticsJson: cosmeticsJson, hexBytes: hexBytes };
})();
