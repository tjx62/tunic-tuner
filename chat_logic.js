/* Pure helpers for the Chat panel and for the picker following the bridge. No DOM, no network.
   A classic <script> that sets globalThis.TunicChat (tools/test_chat.cjs evaluates it in node). */
globalThis.TunicChat = (function () {
  'use strict';
  var TUNICS = ['kokiri', 'goron', 'zora'];
  /* the game's own NTSC-U 1.2 colors (VANILLA in bridge/twitch_service.py): what a chat "reset" goes back to */
  var VANILLA = { kokiri: '#1e691b', goron: '#641400', zora: '#003c64' };
  /* "block too dark": what the box sets when the config has no threshold of its own (navy is about 0.04) */
  var DARK = 0.1;
  /* the refusal kinds that can get a chat reply (REFUSALS in bridge/chat_rules.py), with the editor's labels */
  var REPLY_KINDS = [['cooldown', 'Viewer on cooldown'], ['global_cooldown', 'Global cooldown'],
    ['rate_limit', 'Too many this minute'], ['bad_color', 'Not a color'], ['usage', 'Command typed wrong'],
    ['tunic_not_allowed', 'Tunic not allowed'], ['color_blocked', 'Color blocked'], ['color_too_dark', 'Color too dark'],
    ['mods_only', 'Mods only'], ['off', 'Chat control off'], ['no_game', 'No game connected']];

  /* GET /twitch/status -> what the panel shows.
     `reach`: 'ok' | 'down' (no bridge) | 'old' (a bridge without the Twitch routes). */
  function statusView(reach, s) {
    var v = { kind: 'off', text: '', who: '', code: null, buttons: [], reply: null };
    if (reach === 'down') { v.text = 'Bridge not found. Start it from the app folder: python tools/live_bridge.py'; v.kind = 'bad'; return v; }
    if (reach === 'old') { v.text = 'This bridge has no Twitch chat. Update the app folder and restart the bridge.'; v.kind = 'bad'; return v; }
    if (!s) { v.text = 'Checking…'; return v; }
    if (s.signed_in) {
      v.who = 'Signed in as ' + (s.login || '(unknown)') + (s.channel ? ' · channel #' + s.channel : '');
    }
    v.reply = replyView(s);
    if (s.pending) {
      v.kind = 'wait'; v.text = 'Waiting for you to approve the sign-in on Twitch…';
      v.code = { code: String(s.pending.user_code), url: safeUrl(s.pending.verification_uri) };
      if (!s.signed_in) v.buttons = ['cancel'];
      else v.buttons = s.running ? ['disconnect', 'logout'] : ['connect', 'logout'];
      return v;
    }
    if (s.connected) { v.kind = 'ok'; v.text = 'Connected'; }
    else if (s.last_error) { v.kind = 'bad'; v.text = 'Error: ' + s.last_error; }
    else if (!s.signed_in) { v.text = 'Not signed in'; }
    else if (s.running) { v.kind = 'wait'; v.text = 'Connecting…'; }
    else { v.text = 'Signed in, not connected'; }
    if (!s.signed_in) v.buttons = s.running ? ['login', 'disconnect'] : ['login'];
    else v.buttons = s.running ? ['disconnect', 'logout'] : ['connect', 'logout'];
    if (s.signed_in && s.can_reply === false) v.buttons.unshift('login');   /* an old sign-in: get the new permission */
    return v;
  }

  /* Whether the bridge can answer in chat -> {text, bad}, or null (signed out, or an older bridge) */
  function replyView(s) {
    if (!s.signed_in || typeof s.can_reply !== 'boolean') return null;
    if (!s.can_reply) return { text: String(s.reply_notice || 'Sign in again to let the bridge reply in chat'), bad: true };
    if (s.last_send_error) return { text: 'Last reply was not sent: ' + s.last_send_error, bad: true };
    return { text: 'The bridge can reply in chat.', bad: false };
  }

  /* only a Twitch https page may become a link */
  function safeUrl(u) {
    return /^https:\/\/(www\.|id\.)?twitch\.tv\//.test(String(u)) ? String(u) : null;
  }

  /* GET /chat/config -> the editor's fields */
  function formFromConfig(c) {
    var tunics = {};
    TUNICS.forEach(function (t) { tunics[t] = (c.allowed_tunics || []).indexOf(t) >= 0; });
    var kinds = {};
    REPLY_KINDS.forEach(function (k) { kinds[k[0]] = (c.reply_kinds || []).indexOf(k[0]) >= 0; });
    return {
      reply_on_errors: !!c.reply_on_errors,
      reply_on_success: !!c.reply_on_success,
      kinds: kinds,
      prefix: String(c.prefix),
      mods_only: !!c.mods_only,
      user_cooldown: String(c.user_cooldown),
      global_cooldown: String(c.global_cooldown),
      max_per_minute: String(c.max_per_minute),
      tunics: tunics,
      block_dark: c.min_luminance > 0
    };
  }

  /* The editor's fields over the bridge's config (PUT replaces everything, so fields without a control are kept).
     -> {config} or {errors: [...]}. The bridge checks again and its message is shown too. */
  function configFromForm(base, form) {
    var errors = [], c = {};
    Object.keys(base).forEach(function (k) { c[k] = base[k]; });
    var prefix = String(form.prefix).trim();
    if (!prefix || /\s/.test(prefix)) errors.push('Command prefix must be one word.');
    c.prefix = prefix;
    c.mods_only = !!form.mods_only;
    [['user_cooldown', 'Per-viewer cooldown', false], ['global_cooldown', 'Global cooldown', false],
     ['max_per_minute', 'Changes per minute', true]].forEach(function (f) {
      var raw = String(form[f[0]]).trim(), n = Number(raw);
      if (!raw || !isFinite(n) || n < 0 || (f[2] && Math.floor(n) !== n)) {
        errors.push(f[1] + (f[2] ? ' must be a whole number, 0 or more.' : ' must be a number, 0 or more.'));
      }
      c[f[0]] = n;
    });
    if (base.reply_kinds) {   /* an older bridge would refuse settings it doesn't know */
      c.reply_on_errors = !!form.reply_on_errors;
      c.reply_on_success = !!form.reply_on_success;
      c.reply_kinds = REPLY_KINDS.map(function (k) { return k[0]; }).filter(function (k) { return form.kinds[k]; });
    }
    c.allowed_tunics = TUNICS.filter(function (t) { return form.tunics[t]; });
    c.min_luminance = form.block_dark ? (base.min_luminance > 0 ? base.min_luminance : DARK) : 0;
    return errors.length ? { errors: errors } : { config: c };
  }

  /* One GET /chat/recent entry -> {who, what, outcome, ok, colors: ['#rrggbb'], time} (all plain text) */
  function describeEntry(e) {
    var colors = [], names = Object.keys(e.colors || {});
    names.forEach(function (t) { var h = '#' + e.colors[t]; if (colors.indexOf(h) < 0) colors.push(h); });
    var outcome;
    if (e.result === 'set') outcome = 'Applied to ' + (names.length === TUNICS.length ? 'all tunics' : names.join(', '));
    else if (e.result === 'reset') outcome = 'Applied: back to the game’s colors';
    else outcome = 'Refused: ' + (e.reason || e.result);
    return { who: String(e.display_name || e.user), what: String(e.text), outcome: outcome,
             ok: e.result === 'set' || e.result === 'reset', colors: colors, time: e.time };
  }

  /* /chat/recent is oldest first -> newest first, at most `max` */
  function recentRows(list, max) {
    return list.slice(-max).reverse().map(describeEntry);
  }

  /* What changed between two GET /state color maps. A color that went away means the game's own color is back.
     seen = null (first look) -> nothing changed. -> {tunic: '#rrggbb'} */
  function stateChanges(seen, colors) {
    var out = {};
    if (!seen) return out;
    TUNICS.forEach(function (t) {
      var a = seen[t] && seen[t].toLowerCase(), b = colors[t] && colors[t].toLowerCase();
      if (a !== b) out[t] = b || VANILLA[t];
    });
    return out;
  }

  /* The picker's colors after those changes. picker: {mode, selected, kokiri, goron, zora}.
     -> the same shape, or null if the picker already shows them. One tunic changed -> it gets selected,
     so the model shows it. */
  function followPicker(picker, changes) {
    var next = {}, differs = false, changed = [];
    TUNICS.forEach(function (t) {
      next[t] = picker[t].toLowerCase();
      if (changes[t] && changes[t] !== next[t]) { next[t] = changes[t]; differs = true; changed.push(t); }
    });
    if (!differs) return null;
    var equal = next.kokiri === next.goron && next.goron === next.zora;
    next.mode = picker.mode === 'same' && equal ? 'same' : 'different';
    next.selected = next.mode === 'same' ? null : (changed.length === 1 ? changed[0] : picker.selected || changed[0]);
    return next;
  }

  return { TUNICS: TUNICS, VANILLA: VANILLA, DARK: DARK, REPLY_KINDS: REPLY_KINDS, statusView: statusView, safeUrl: safeUrl,
           formFromConfig: formFromConfig, configFromForm: configFromForm, describeEntry: describeEntry,
           recentRows: recentRows, stateChanges: stateChanges, followPicker: followPicker };
})();
