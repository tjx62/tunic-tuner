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

  /* ---- Ship of Harkinian (TP-39). Names/format from TP-36, checked against libultraship's ConsoleVariable.cpp
     (Save/LoadFromPath) and ConsoleWindow.cpp (SetCommand) in tools/test_cosmetics.cjs. ---- */
  var SOH_ID = { kokiri: 'KokiriTunic', goron: 'GoronTunic', zora: 'ZoraTunic' };
  function sohName(key, field) { return 'gCosmetics.Link.' + SOH_ID[key] + '.' + field; }

  /* '#1E691B' -> {A,B,G,R,Type} (keys alphabetical, as the game writes them) */
  function sohColor(hex) {
    var b = hexBytes(hex);
    return { A: 255, B: b[2], G: b[1], R: b[0], Type: 'RGBA' };
  }

  /* Nested CVars object for the chosen tunics (default: all three), same shape the game saves in shipofharkinian.json. */
  function sohConfigObject(state, keys) {
    var hex = tunicHexes(state), link = {};
    (keys || TUNICS.map(function (t) { return t.key; })).forEach(function (k) {
      link[SOH_ID[k]] = { Changed: 1, Value: sohColor(hex[k]) };
    });
    return { CVars: { gCosmetics: { Link: link } } };
  }

  /* 4-space indent and alphabetical keys, like the game's own file (nlohmann dump(4)). */
  function sohConfigJson(state, keys) {
    var o = sohConfigObject(state, keys), link = o.CVars.gCosmetics.Link, sorted = {};
    Object.keys(link).sort().forEach(function (k) { sorted[k] = link[k]; });
    o.CVars.gCosmetics.Link = sorted;
    return JSON.stringify(o, null, 4);
  }

  /* In-game console lines (F1 / ~ console in SoH). 'set' needs 8 hex digits RRGGBBAA after '#'. */
  function sohCommands(state, keys) {
    var hex = tunicHexes(state), lines = [];
    (keys || TUNICS.map(function (t) { return t.key; })).forEach(function (k) {
      lines.push('set ' + sohName(k, 'Value') + ' ' + hex[k] + 'FF');
      lines.push('set ' + sohName(k, 'Changed') + ' 1');
    });
    return lines.join('\n');
  }

  return { TUNICS: TUNICS, sohConfigObject: sohConfigObject, sohConfigJson: sohConfigJson, sohCommands: sohCommands, sohName: sohName, normalizeHex: normalizeHex, tunicHexes: tunicHexes, cosmeticsObject: cosmeticsObject, cosmeticsJson: cosmeticsJson, hexBytes: hexBytes };
})();
