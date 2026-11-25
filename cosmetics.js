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

  /* ---------- cheat codes (NTSC-U 1.2 only, TP-38) ----------
     RAM (TP-35, confirmed in emulation): Kokiri tunic RGB at 0x800F8128, Goron +3, Zora +6; 3 bytes R,G,B each.
     NTSC-U 1.0/1.1 have other addresses, so these codes must not be used there. */
  var RAM_BASE = 0x800F8128;
  var ROM_NAME = 'Zelda no Densetsu - Toki no Ocarina (NTSC-U 1.2)';
  /* header CRCs of the NTSC-U 1.2 ROM, for the Project64 cheat section header */
  var PJ64_HEADER = '[693BA2AE-B7F14E9F-C:45]';

  function hex(n, w) { var s = n.toString(16).toUpperCase(); while (s.length < w) s = '0' + s; return s; }

  /* GameShark 8-bit constant writes ("80XXXXXX 00YY"), 3 lines for one tunic, as an array of strings */
  function gamesharkLines(tunicKey, state) {
    var idx = TUNICS.map(function (t) { return t.key; }).indexOf(tunicKey);
    if (idx < 0) throw new Error('Unknown tunic: ' + tunicKey);
    var bytes = hexBytes(tunicHexes(state)[tunicKey]), base = RAM_BASE + idx * 3;
    return bytes.map(function (b, i) { return hex(base + i, 8) + ' 00' + hex(b, 2); });
  }

  /* [{key, name, hex, lines:[...]}] for the three tunics */
  function cheatList(state) {
    var hx = tunicHexes(state);
    return TUNICS.map(function (t) { return { key: t.key, name: t.name, hex: hx[t.key], lines: gamesharkLines(t.key, state) }; });
  }

  /* plain GameShark text, one code per line, with a name comment per tunic */
  function gamesharkText(state) {
    return cheatList(state).map(function (c) { return '// ' + c.name + ' ' + c.hex + '\n' + c.lines.join('\n'); }).join('\n');
  }

  /* RetroArch .cht: one cheat per tunic, lines joined with "+" (Mupen64Plus-Next reads GameShark that way) */
  function retroarchCht(state) {
    var list = cheatList(state), out = ['cheats = ' + list.length, ''];
    list.forEach(function (c, i) {
      out.push('cheat' + i + '_desc = "' + c.name + ' ' + c.hex + '"');
      out.push('cheat' + i + '_code = "' + c.lines.join('+') + '"');
      out.push('cheat' + i + '_enable = true', '');
    });
    return out.join('\n');
  }

  /* Project64 (1.6 Cheats .cht / 2.x .cht) section: header with the ROM CRCs, then CheatN="name",code,code,code */
  function project64Cht(state) {
    var out = [PJ64_HEADER, 'Name=' + ROM_NAME];
    cheatList(state).forEach(function (c, i) {
      out.push('Cheat' + i + '="' + c.name + ' ' + c.hex + '",' + c.lines.join(','));
    });
    return out.join('\n') + '\n';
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

  return { TUNICS: TUNICS, sohConfigObject: sohConfigObject, sohConfigJson: sohConfigJson, sohCommands: sohCommands, sohName: sohName, normalizeHex: normalizeHex, tunicHexes: tunicHexes, cosmeticsObject: cosmeticsObject, cosmeticsJson: cosmeticsJson, hexBytes: hexBytes,
    RAM_BASE: RAM_BASE, gamesharkLines: gamesharkLines, cheatList: cheatList, gamesharkText: gamesharkText, retroarchCht: retroarchCht, project64Cht: project64Cht };
})();
