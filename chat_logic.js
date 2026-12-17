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
    var v = { kind: 'off', text: '', who: '', code: null, buttons: [], reply: null, events: null, tips: null };
    if (reach === 'down') { v.text = 'Bridge not found. Start the Tunic Bridge app (or: python tools/live_bridge.py)'; v.kind = 'bad'; return v; }
    if (reach === 'old') { v.text = 'This bridge has no Twitch chat. Update the app folder and restart the bridge.'; v.kind = 'bad'; return v; }
    if (!s) { v.text = 'Checking…'; return v; }
    if (s.signed_in) {
      v.who = 'Signed in as ' + (s.login || '(unknown)') + (s.channel ? ' · channel #' + s.channel : '');
    }
    v.reply = replyView(s);
    v.events = eventsView(s);
    v.tips = tipsView(s);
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
    /* an old sign-in: get the new permission */
    if (s.signed_in && (s.can_reply === false || (v.events && s.eventsub.notice))) v.buttons.unshift('login');
    return v;
  }

  /* Whether the bridge can answer in chat -> {text, bad}, or null (signed out, or an older bridge) */
  function replyView(s) {
    if (!s.signed_in || typeof s.can_reply !== 'boolean') return null;
    if (!s.can_reply) return { text: String(s.reply_notice || 'Sign in again to let the bridge reply in chat'), bad: true };
    if (s.last_send_error) return { text: 'Last reply was not sent: ' + s.last_send_error, bad: true };
    return { text: 'The bridge can reply in chat.', bad: false };
  }

  /* Channel points and bits (the bridge's EventSub connection) -> {text, bad}, or null
     (signed out, both turned off, or an older bridge) */
  function eventsView(s) {
    var e = s.eventsub;
    var on = [['redemptions_enabled', 'channel points', 'channel.channel_points_custom_reward_redemption.add'],
              ['bits_enabled', 'bits', 'channel.cheer']].filter(function (k) { return s[k[0]]; });
    if (!s.signed_in || !e || !on.length) return null;
    var names = function (list) { return list.map(function (k) { return k[1]; }).join(' and '); };
    var listening = on.filter(function (k) {
      return e.connected && (e.subscriptions || []).some(function (x) { return x.type === k[2] && x.status === 'enabled'; });
    });
    var heard = listening.length ? 'Listening for ' + names(listening) + '.' : '';
    if (e.notice) return { text: String(e.notice) + (heard ? '. ' + heard : ''), bad: true };
    if (listening.length === on.length) return { text: heard, bad: false };
    var missing = names(on.filter(function (k) { return listening.indexOf(k) < 0; }));
    var text = (heard ? heard + ' ' : '') + 'Not listening for ' + missing;
    if (e.last_error) return { text: text + ': ' + e.last_error, bad: true };
    if (e.running) return { text: e.connected ? text + '.' : 'Connecting to ' + missing + '…', bad: e.connected };
    return { text: text + (s.running ? '.' : ' until you press Connect.'), bad: false };
  }

  /* StreamElements tips -> {text, bad}, or null (signed out of Twitch, turned off, or an older bridge) */
  function tipsView(s) {
    var t = s.tips;
    if (!s.signed_in || !t || !s.tips_enabled) return null;
    if (!t.has_token) return { text: 'Tips need your StreamElements token: paste your token in the settings of the Tunic Bridge app (or run: python tools/live_bridge.py --streamelements-login)', bad: true };
    if (t.connected) return { text: 'Listening for StreamElements tips.', bad: false };
    if (t.last_error) return { text: 'Not listening for tips: ' + t.last_error, bad: true };
    if (t.running) return { text: 'Connecting to StreamElements…', bad: false };
    return { text: 'Not listening for tips. Press ' + (s.running ? 'Disconnect, then Connect.' : 'Connect.'), bad: false };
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
      enabled: !!c.enabled,
      reply_on_errors: !!c.reply_on_errors,
      reply_on_success: !!c.reply_on_success,
      kinds: kinds,
      prefix: String(c.prefix),
      mods_only: !!c.mods_only,
      user_cooldown: String(c.user_cooldown),
      global_cooldown: String(c.global_cooldown),
      max_per_minute: String(c.max_per_minute),
      tunics: tunics,
      block_dark: c.min_luminance > 0,
      redemptions_enabled: !!c.redemptions_enabled,
      redemption_rewards: (c.redemption_rewards || []).join('\n'),
      bits_enabled: !!c.bits_enabled,
      bits_min: c.bits_min === undefined ? '' : String(c.bits_min),
      tips_enabled: !!c.tips_enabled,
      tips_min: c.tips_min === undefined ? '' : String(c.tips_min),
      hype_train_rainbow: !!c.hype_train_rainbow,
      hype_train_speed: c.hype_train_speed === undefined ? '' : String(c.hype_train_speed),
      hype_train_offset: c.hype_train_offset === undefined ? '' : String(c.hype_train_offset),
      hype_train_during: c.hype_train_during === 'ignore' ? 'ignore' : 'after'
    };
  }

  var NUMBERS = { user_cooldown: false, global_cooldown: false, max_per_minute: true };   /* true = whole numbers only */
  /* one saveable setting each: a control, or a group of checkboxes that is one setting */
  var FIELDS = ['enabled', 'prefix', 'user_cooldown', 'global_cooldown', 'max_per_minute', 'tunics', 'mods_only',
                'block_dark', 'reply_on_errors', 'reply_on_success', 'kinds',
                'redemptions_enabled', 'redemption_rewards', 'bits_enabled', 'bits_min', 'tips_enabled', 'tips_min',
                'hype_train_rainbow', 'hype_train_speed', 'hype_train_offset', 'hype_train_during'];
  var HYPE_FIELDS = ['hype_train_rainbow', 'hype_train_speed', 'hype_train_offset', 'hype_train_during'];
  /* the bridge's limits (chat_rules.py) */
  var HYPE_RANGE = { hype_train_speed: [0.05, 1.5, 'Must be a number from 0.05 to 1.5.'], hype_train_offset: [0, 360, 'Must be a number from 0 to 360.'] };
  var EVENT_FIELDS = ['redemptions_enabled', 'redemption_rewards', 'bits_enabled', 'bits_min', 'tips_enabled', 'tips_min'];

  /* "one, two\nthree" -> ['one', 'two', 'three'] */
  function rewardList(text) {
    return String(text).split(/[,\r\n]/).map(function (r) { return r.trim(); }).filter(Boolean);
  }

  /* -> why this field's value can't be sent, or null */
  function fieldError(form, field) {
    if (field === 'prefix') {
      var prefix = String(form.prefix).trim();
      return !prefix || /\s/.test(prefix) ? 'Must be one word.' : null;
    }
    if (field === 'bits_min') {
      var bits = Number(String(form.bits_min).trim());
      return isFinite(bits) && bits >= 1 && Math.floor(bits) === bits ? null : 'Must be a whole number, 1 or more.';
    }
    if (field === 'tips_min') {
      var tip = Number(String(form.tips_min).trim());
      return isFinite(tip) && tip > 0 ? null : 'Must be a number above 0.';
    }
    if (field in HYPE_RANGE) {
      var r = HYPE_RANGE[field], raw0 = String(form[field]).trim(), h = Number(raw0);
      return raw0 && isFinite(h) && h >= r[0] && h <= r[1] ? null : r[2];
    }
    if (!(field in NUMBERS)) return null;
    var whole = NUMBERS[field];
    var raw = String(form[field]).trim(), n = Number(raw);
    if (raw && isFinite(n) && n >= 0 && (!whole || Math.floor(n) === n)) return null;
    /* short: the field's label names it, and one line doesn't push the page around */
    return whole ? 'Must be a whole number, 0 or more.' : 'Must be a number, 0 or more.';
  }

  /* Only these (valid) fields of the editor over the bridge's config: PUT replaces everything, so the rest is
     kept as the bridge has it. -> a new config */
  function applyFields(base, form, fields) {
    var c = {};
    Object.keys(base).forEach(function (k) { c[k] = base[k]; });
    fields.forEach(function (f) {
      if (f === 'prefix') c.prefix = String(form.prefix).trim();
      else if (f in NUMBERS) c[f] = Number(String(form[f]).trim());
      else if (f === 'enabled' || f === 'mods_only') c[f] = !!form[f];
      else if (f === 'tunics') c.allowed_tunics = TUNICS.filter(function (t) { return form.tunics[t]; });
      else if (f === 'block_dark') c.min_luminance = form.block_dark ? (base.min_luminance > 0 ? base.min_luminance : DARK) : 0;
      else if (HYPE_FIELDS.indexOf(f) >= 0) {
        if (!(f in base)) return;   /* a bridge without the hype train */
        if (f === 'hype_train_rainbow') c[f] = !!form[f];
        else if (f === 'hype_train_during') c[f] = form[f] === 'ignore' ? 'ignore' : 'after';
        else c[f] = Number(String(form[f]).trim());
      }
      else if (EVENT_FIELDS.indexOf(f) >= 0) {
        if (!(f in base)) return;   /* an older bridge, as below */
        if (f === 'redemption_rewards') c[f] = rewardList(form[f]);
        else if (f === 'bits_min' || f === 'tips_min') c[f] = Number(String(form[f]).trim());
        else c[f] = !!form[f];
      }
      else if (!base.reply_kinds) return;   /* an older bridge would refuse settings it doesn't know */
      else if (f === 'kinds') c.reply_kinds = REPLY_KINDS.map(function (k) { return k[0]; }).filter(function (k) { return form.kinds[k]; });
      else c[f] = !!form[f];
    });
    return c;
  }

  /* Saves the editor's fields as they change.
     o: read() -> the form; load() -> Promise(config); save(config) -> Promise(saved config);
        state(field, 'saving'|'saved'|'error', message); saved(config); delay (ms), setTimeout, clearTimeout.
     A rejection with .status 0 (no answer) is tried again on retry(); any other waits for another edit. */
  function autosave(o) {
    var delay = o.delay === undefined ? 500 : o.delay;
    var later = o.setTimeout || function (f, ms) { return setTimeout(f, ms); };
    var cancel = o.clearTimeout || function (t) { clearTimeout(t); };
    var dirty = {}, busy = false, stopped = false, saves = 0;   /* dirty[field] = {version, timer, ready, stuck} */

    function edit(field, now) {
      var d = dirty[field] || (dirty[field] = { version: 0 });
      d.version++; d.ready = false; d.stuck = false;
      cancel(d.timer); d.timer = null;
      o.state(field, null);
      if (now) flush(field); else d.timer = later(function () { flush(field); }, delay);
    }

    function flush(field) {
      var d = dirty[field];
      cancel(d.timer); d.timer = null;
      var error = fieldError(o.read(), field);
      if (error) { o.state(field, 'error', error); return; }
      d.ready = true;
      o.state(field, 'saving');
      run();
    }

    /* blur or Enter: don't wait out the pause */
    function commit(field) {
      if (dirty[field] && dirty[field].timer !== null) flush(field);
    }

    /* the bridge answers again */
    function retry() {
      var any = false;
      Object.keys(dirty).forEach(function (f) { if (dirty[f].stuck) { dirty[f].stuck = false; dirty[f].ready = true; any = true; } });
      if (any) run();
    }

    /* one PUT at a time; what changes meanwhile goes in the next */
    function run() {
      if (busy || stopped) return;
      var fields = Object.keys(dirty).filter(function (f) { return dirty[f].ready; });
      if (!fields.length) return;
      var form = o.read(), versions = {};
      fields.forEach(function (f) { versions[f] = dirty[f].version; dirty[f].ready = false; o.state(f, 'saving'); });
      busy = true;
      var unchanged = function (f) { return dirty[f] && dirty[f].version === versions[f]; };
      o.load().then(function (base) {
        return stopped ? null : o.save(applyFields(base, form, fields));
      }).then(function (saved) {
        if (stopped) return;
        var done = fields.filter(unchanged);
        done.forEach(function (f) { delete dirty[f]; });
        busy = false; saves++;
        o.saved(saved);
        done.forEach(function (f) { o.state(f, 'saved'); });
        run();
      }, function (err) {
        if (stopped) return;
        busy = false;
        var failed = fields.filter(unchanged);
        /* the bridge's message starts with the setting's name: blame that one, and send the others again */
        var named = String(err.message).split(/[ :]/)[0];
        named = { allowed_tunics: 'tunics', reply_kinds: 'kinds', min_luminance: 'block_dark' }[named] || named;
        var blamed = failed.indexOf(named) >= 0;
        failed.forEach(function (f) {
          if (blamed && f !== named) { dirty[f].ready = true; return; }
          dirty[f].stuck = err.status === 0;
          o.state(f, 'error', 'Not saved: ' + err.message);
        });
        run();
      });
    }

    return {
      edit: edit, commit: commit, retry: retry,
      isDirty: function (field) { return !!dirty[field]; },
      busy: function () { return busy; },
      saves: function () { return saves; },
      stop: function () { stopped = true; Object.keys(dirty).forEach(function (f) { cancel(dirty[f].timer); }); }
    };
  }

  /* where a request came from; an older bridge only had chat */
  function sourceLabel(e) {
    if (e.source === 'redemption') return 'Channel points' + (e.reward ? ': ' + e.reward : '');
    if (e.source === 'bits') return 'Bits' + (e.bits ? ': ' + e.bits : '');
    if (e.source === 'tip') return 'Tip' + (e.amount ? ': ' + e.amount + (e.currency ? ' ' + e.currency : '') : '');
    return 'Chat';
  }

  /* One GET /chat/recent entry -> {who, source, what, outcome, ok, colors: ['#rrggbb'], time} (all plain text) */
  function describeEntry(e) {
    var colors = [], names = Object.keys(e.colors || {});
    names.forEach(function (t) { var h = '#' + e.colors[t]; if (colors.indexOf(h) < 0) colors.push(h); });
    var outcome;
    if (e.result === 'set') outcome = 'Applied to ' + (names.length === TUNICS.length ? 'all tunics' : names.join(', '));
    else if (e.result === 'reset') outcome = 'Applied: back to the game’s colors';
    else outcome = 'Refused: ' + (e.reason || e.result);
    if (e.reply === 'sent') outcome += ' · Reply sent';
    else if (e.reply) outcome += ' · No reply (' + String(e.reply).replace(/^(skipped|failed): /, '') + ')';
    return { who: String(e.display_name || e.user), source: sourceLabel(e), what: String(e.text), outcome: outcome,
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

  /* GET /twitch/status -> the hype train line: {kind: 'off'|'wait'|'active'|'test', text, test: can the test button be used} */
  function hypeView(s) {
    var r = s && s.hype_rainbow, t = s && s.hype_train;
    if (!s || !r) return { kind: 'off', text: '', test: false, show: false };   /* an older bridge */
    var lvl = r.level ? ' · level ' + r.level : '';
    if (r.running && r.test) return { kind: 'test', text: 'Test hype train running' + lvl, test: true, show: true };
    if (r.running) return { kind: 'active', text: 'Hype train rainbow running' + lvl, test: false, show: true };
    if (t && t.active) return { kind: 'wait', text: 'Hype train running' + (t.level ? ' · level ' + t.level : '') + ', rainbow is off', test: false, show: true };
    return { kind: 'off', text: s.hype_train_enabled === false ? 'Hype train events are off' : 'No hype train', test: true, show: true };
  }

  /* hue (degrees) -> '#rrggbb' at full saturation and value, as the bridge's hue_colors does for the first tunic */
  function hueHex(hue) {
    var h = (((hue % 360) + 360) % 360) / 60, x = 1 - Math.abs(h % 2 - 1), i = Math.floor(h);
    var rgb = [[1, x, 0], [x, 1, 0], [0, 1, x], [0, x, 1], [x, 0, 1], [1, 0, x]][i % 6];
    return '#' + rgb.map(function (v) { var n = Math.round(v * 255).toString(16); return n.length < 2 ? '0' + n : n; }).join('');
  }

  /* The preview's rainbow color between two polls: the status's hue moved on by speed (cycles a second).
     status.hype_rainbow, taken at `at` (ms); -> '#rrggbb', or null when no rainbow runs. */
  function rainbowHex(r, at, now) {
    if (!r || !r.running || typeof r.hue !== 'number') return null;
    var dt = Math.max(0, Math.min(now - at, 5000)) / 1000;   /* a stale sample doesn't spin on forever */
    return hueHex(r.hue + (Number(r.speed) || 0) * 360 * dt);
  }

  return { hypeView: hypeView, hueHex: hueHex, rainbowHex: rainbowHex, TUNICS: TUNICS, VANILLA: VANILLA, DARK: DARK, REPLY_KINDS: REPLY_KINDS, statusView: statusView, safeUrl: safeUrl,
           formFromConfig: formFromConfig, FIELDS: FIELDS, fieldError: fieldError,
           applyFields: applyFields, rewardList: rewardList, autosave: autosave, describeEntry: describeEntry,
           recentRows: recentRows, stateChanges: stateChanges, followPicker: followPicker };
})();
