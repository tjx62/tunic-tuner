/* Settings page logic: pure functions and the API calls (fetch is passed in). No DOM here, so
   `node app/ui/test_logic.cjs` can test it. */
(function (root) {
  'use strict';
  var LINK_FRESH = 5;   // seconds; the picker polls every 1-2 s while "Live" is on

  function parsePort(text) {
    var t = String(text).trim();
    return /^\d+$/.test(t) && Number(t) <= 65535 ? Number(t) : null;
  }

  var LOCAL_BINDS = ['127.0.0.1', 'localhost'];
  /* The same words as SECURITY.md: shown when the game ports and the API listen beyond this computer. null = no warning. */
  function bindWarning(bind) {
    var b = String(bind).trim().toLowerCase();
    if (!b || LOCAL_BINDS.indexOf(b) >= 0) return null;
    return 'Anyone on your network can then change your colors and chat settings: there is no password. ' +
      'Only do this on a network you trust.';
  }

  function isIPv4(text) {
    var m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(text);
    return !!m && m.slice(1).every(function (p) { return Number(p) <= 255; });
  }

  /* The same rules as app/settings.py: {values, errors}, errors keyed by setting name.
     The Project64, bind and Twitch fields are checked only when the form has them. */
  function validateForm(form) {
    var errors = {}, values = {};
    if ('pj64_port' in form) {
      var pj = parsePort(form.pj64_port);
      if (pj === null) errors.pj64_port = 'Enter a whole number from 0 to 65535 (0 = off).';
      else values.pj64_port = pj;
    }
    if ('bind' in form) {
      var bind = String(form.bind).trim();
      if (bind.toLowerCase() === 'localhost') bind = '127.0.0.1';
      if (!isIPv4(bind)) errors.bind = 'Enter an IPv4 address, like 127.0.0.1.';
      else values.bind = bind;
    }
    if ('twitch_channel' in form) {
      var ch = String(form.twitch_channel).trim();
      if (ch && !/^#?[A-Za-z0-9_]{1,25}$/.test(ch)) errors.twitch_channel = 'Enter a Twitch channel name, or leave it empty for your own.';
      else values.twitch_channel = ch;
    }
    if ('twitch_client_id' in form) {
      var id = String(form.twitch_client_id).trim();
      if (!/^[A-Za-z0-9]{10,64}$/.test(id)) errors.twitch_client_id = 'A Twitch Client ID is 10 to 64 letters and digits.';
      else values.twitch_client_id = id;
    }
    var sail = parsePort(form.sail_port);
    if (sail === null) errors.sail_port = 'Enter a whole number from 0 to 65535 (0 = off).';
    else values.sail_port = sail;
    [['retroarch', 55355], ['azahar', 45987]].forEach(function (field) {
      var key = field[0], text = String(form[key]).trim();
      var m = /^([^:\s](?:[^:]*[^:\s])?):(\d+)$/.exec(text);
      if (!m || !(Number(m[2]) > 0 && Number(m[2]) <= 65535)) errors[key] = 'Enter host:port, like 127.0.0.1:' + field[1] + '.';
      else values[key] = text;
    });
    return { values: values, errors: errors };
  }

  /* status: the GET /status reply, or null when the bridge did not answer. -> {level, text, hint} */
  function gameStatus(target, status, pj64Port) {
    if (!status) return view('bad', 'Bridge not reachable', 'Is Tunic Bridge still running?');
    if (target === 'soh') {
      if (!status.sail) return view('bad', 'Sail is off', 'Set a Sail port other than 0 that is free, then restart Tunic Bridge.');
      if (status.soh) return view('ok', 'Ship of Harkinian connected', '');
      return view('wait', 'Waiting for Ship of Harkinian', 'In the game: Network > Sail > Enable.');
    }
    if (target === 'pj64') {
      if (pj64Port === 0) return view('bad', 'Project64 is off', 'Set a Project64 port other than 0 that is free, then restart Tunic Bridge.');
      if (status.pj64) return view('ok', 'Project64 connected', '');
      return view('wait', 'Project64 not found', 'In Project64 4.x open Debugger > Scripts and run tunic-bridge.js.');
    }
    if (target === 'azahar') {
      var game = status.azahar && status.azahar_game;
      if (game && game.state === 'unsupported') return view('bad', 'Game not supported', game.message);
      if (game && game.state === 'waiting') return view('wait', 'Waiting for Link', 'Load a save in Ocarina of Time 3D.');
      if (status.azahar) return view('ok', 'Azahar connected', 'Ocarina of Time 3D, Europe or USA (Rev 1). After an area change the color comes back within a moment.');
      return view('wait', 'Azahar not found', 'In Azahar: Emulation > Configure > Debug > Enable RPC server, then start the game.');
    }
    if (!status.retroarch) return view('wait', 'RetroArch not found', 'Start the game and turn on Network Commands in RetroArch.');
    return retroarchStatus(status);
  }

  /* retroarch_game: which build the bridge found in memory (absent from an older bridge). */
  function retroarchStatus(status) {
    var game = status.retroarch_game, state = game && game.state;
    if (state === 'ready') return view('ok', 'RetroArch connected: ' + game.message.replace('Ocarina of Time', 'OoT'), status.info || '');
    if (state === 'unsupported') return view('bad', 'Unsupported game version', sentence(game.message.replace(/^unsupported game version: /, '')));
    if (state === 'waiting') return view('wait', 'RetroArch connected, no game yet', 'Start Ocarina of Time in RetroArch.');
    return view('ok', 'RetroArch connected', status.info || '');
  }

  function sentence(text) { return text.charAt(0).toUpperCase() + text.slice(1); }

  /* link: {origin, seen_ago} from GET /log, or null when unknown. */
  function linkStatus(link) {
    if (!link) return view('bad', 'Unknown', 'The bridge did not answer.');
    if (link.seen_ago === null) return view('wait', 'No picker page yet', 'Open the picker and turn on its live link.');
    if (link.seen_ago <= LINK_FRESH) return view('ok', 'Picker connected', link.origin);
    return view('wait', 'Picker quiet', link.origin + ', last seen ' + ago(link.seen_ago) + ' ago.');
  }

  function view(level, text, hint) { return { level: level, text: text, hint: hint }; }

  function ago(seconds) {
    if (seconds < 60) return Math.round(seconds) + ' s';
    if (seconds < 3600) return Math.floor(seconds / 60) + ' min';
    return Math.floor(seconds / 3600) + ' h';
  }

  function logText(lines) {
    return lines.map(function (l) { return l.time + '  ' + l.text; }).join('\n');
  }

  /* update: the GET or POST /update reply. -> {show, text, url} for the "update available" notice. */
  function updateNotice(update) {
    if (!update || !update.available || !update.url) return { show: false, text: '', url: '' };
    return { show: true, text: 'Update available: ' + update.latest + ' (you have ' + update.current + ').', url: update.url };
  }

  /* What to say after the button: nothing when GitHub did not answer, or when the notice already says it. */
  function checkMessage(update) {
    return update && update.checked && !update.available ? 'No newer version found.' : '';
  }

  /* Follow the log only while the reader is already at its end. */
  function atBottom(el) { return el.scrollHeight - el.scrollTop - el.clientHeight < 8; }

  /* only a Twitch https page may become a link (same rule as the picker's chat_logic.js) */
  function safeUrl(u) {
    return /^https:\/\/(www\.|id\.)?twitch\.tv\//.test(String(u)) ? String(u) : null;
  }

  /* GET /twitch/status (null: the bridge did not answer) -> what the Twitch section shows:
     {level, text, who, code, url, buttons} where buttons lists what can be pressed. */
  function twitchView(s) {
    var v = { level: 'wait', text: '', who: '', code: null, url: null, buttons: [] };
    if (!s) { v.level = 'bad'; v.text = 'Bridge not reachable'; return v; }
    if (s.signed_in) v.who = 'Signed in as ' + (s.login || '(unknown)') + (s.channel ? ' · channel #' + s.channel : '');
    if (s.pending) {
      v.text = 'Waiting for you to approve the sign-in on Twitch…';
      v.code = String(s.pending.user_code);
      v.url = safeUrl(s.pending.verification_uri);
      v.buttons = s.signed_in ? [s.running ? 'disconnect' : 'connect', 'logout'] : ['cancel'];
      return v;
    }
    if (!s.signed_in) {
      v.buttons = ['login'];
      if (s.last_error) { v.level = 'bad'; v.text = 'Sign-in failed: ' + s.last_error; }
      else v.text = 'Not signed in';
      return v;
    }
    v.buttons = [s.running ? 'disconnect' : 'connect', 'logout'];
    if (s.connected) { v.level = 'ok'; v.text = 'Connected'; }
    else if (s.last_error) { v.level = 'bad'; v.text = 'Error: ' + s.last_error; }
    else if (s.running) v.text = 'Connecting…';
    else v.text = 'Signed in, not connected';
    return v;
  }

  /* The StreamElements line under the token field: has_token comes from GET /twitch/status (tips.has_token). */
  function tokenView(s) {
    var t = s && s.tips;
    if (!t) return { text: '', has: false };
    if (!t.has_token) return { text: 'No token saved.', has: false };
    if (t.connected) return { text: 'Token saved. Listening for tips.', has: true };
    if (t.last_error) return { text: 'Token saved. Not listening: ' + t.last_error, has: true };
    return { text: 'Token saved.', has: true };
  }

  /* StreamElements tips, from GET /twitch/status -> {text, next, bad}. `text` is the status line (the picker's
     wording, chat_logic.js tipsView); `next` is what to do now, '' when nothing is left. */
  function tipsView(s) {
    var t = s && s.tips;
    if (!t) return { text: '', next: '', bad: false };
    var chatStep = 'press Connect in the Twitch chat section above';
    var tickStep = 'tick "StreamElements tips change colors", press Save chat rules';
    var next = '';
    if (!s.signed_in) next = 'Sign in with Twitch above first: tips are read while the bridge is connected to your chat.';
    else if (!s.tips_enabled) next = s.running ? 'Tick "StreamElements tips change colors" and press Save chat rules: chat is connected, so tips start at once.'
      : 'Next: ' + tickStep + ', then ' + chatStep + '.';
    else if (!s.running) next = 'Next: ' + chatStep + '. Tips are read while the bridge is connected to your chat.';
    if (!t.has_token) return { text: 'No token saved', next: next, bad: false };
    if (!s.tips_enabled) return { text: 'Tips off', next: next, bad: false };
    if (t.connected) return { text: 'Listening for StreamElements tips', next: '', bad: false };
    if (t.last_error) return { text: 'Not connected: ' + t.last_error, next: next, bad: true };
    if (t.running) return { text: 'Connecting to StreamElements…', next: '', bad: false };
    return { text: 'Not listening yet', next: next || 'Press Disconnect, then Connect in the Twitch chat section above.', bad: false };
  }

  /* The message after saving the token: what is left to do, or that tips are on. */
  function tokenSavedMessage(s) {
    var v = tipsView(s);
    if (!s || !s.tips) return 'Saved.';
    if (v.next) return 'Saved. ' + v.next;
    return 'Saved. ' + (s.tips.connected ? 'Listening for StreamElements tips.' : 'Connecting to StreamElements…');
  }

  /* Channel points and bits ride on the chat connection too -> a line for under their switches, or ''. */
  function eventsView(s) {
    if (!s || !s.signed_in || !(s.redemptions_enabled || s.bits_enabled)) return '';
    var e = s.eventsub;
    if (!s.running) return 'Channel points and bits are read while chat is connected: press Connect in the Twitch chat section above.';
    if (e && e.notice) return String(e.notice);
    if (e && e.last_error) return 'Not connected to channel points / bits: ' + e.last_error;
    if (e && e.connected) return 'Listening for channel points / bits';
    return 'Connecting to channel points / bits…';
  }

  /* The token field: one word of 10 to 4096 printable characters (bridge/stream_tips.py TipTokenStore.save). */
  function tokenProblem(text) {
    return /^[!-~]{10,4096}$/.test(String(text).trim()) ? null : "That doesn't look like a StreamElements token (one word, no spaces).";
  }

  var CHAT_TEXT = ['prefix'];
  var CHAT_BOOLS = ['enabled', 'mods_only', 'redemptions_enabled', 'bits_enabled', 'tips_enabled', 'hype_train_enabled', 'hype_train_rainbow'];
  var CHAT_NUMS = [['user_cooldown', 0, false], ['global_cooldown', 0, false], ['max_per_minute', 0, true],
                   ['bits_min', 1, true], ['tips_min', 0.01, false]];

  /* GET /chat/config -> the form's values (rewards as one line, comma separated) */
  function chatForm(c) {
    var f = { prefix: c.prefix, redemption_rewards: (c.redemption_rewards || []).join(', ') };
    CHAT_BOOLS.forEach(function (k) { f[k] = !!c[k]; });
    CHAT_NUMS.forEach(function (n) { f[n[0]] = c[n[0]]; });
    return f;
  }

  /* The form over the config GET /chat/config returned (PUT replaces the whole config, so the fields this page
     does not show are sent back as they were). -> {config, errors} */
  function chatConfig(current, form) {
    var config = Object.assign({}, current), errors = {};
    var prefix = String(form.prefix).trim();
    if (!prefix || /\s/.test(prefix)) errors.prefix = 'One word, like !tunic.';
    else config.prefix = prefix;
    CHAT_BOOLS.forEach(function (k) { config[k] = !!form[k]; });
    CHAT_NUMS.forEach(function (n) {
      var t = String(form[n[0]]).trim(), v = Number(t);
      if (!/^\d+(\.\d+)?$/.test(t) || !isFinite(v) || v < n[1] || (n[2] && Math.floor(v) !== v)) {
        errors[n[0]] = n[2] ? 'A whole number, ' + n[1] + ' or more.' : 'A number, ' + n[1] + ' or more.';
      } else config[n[0]] = v;
    });
    config.redemption_rewards = String(form.redemption_rewards).split(',').map(function (r) { return r.trim(); })
      .filter(function (r) { return r; });
    return { config: config, errors: errors };
  }

  function makeApi(fetchFn) {
    function call(url, options) {
      return fetchFn(url, Object.assign({ cache: 'no-store' }, options)).then(function (r) {
        return r.json().then(function (body) {
          if (r.ok) return body;
          var e = new Error(body.error || 'HTTP ' + r.status);
          e.fields = body.fields || {};
          throw e;
        });
      });
    }
    return {
      status: function () { return call('/status'); },
      log: function () { return call('/log'); },
      settings: function () { return call('/settings'); },
      update: function () { return call('/update'); },
      checkUpdate: function () { return call('/update', { method: 'POST' }); },
      twitchStatus: function () { return call('/twitch/status'); },
      twitchAct: function (name) { return call('/twitch/' + name, { method: 'POST' }); },   // login logout connect disconnect
      chatConfig: function () { return call('/chat/config'); },
      saveChatConfig: function (config) {
        return call('/chat/config', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
                                      body: JSON.stringify(config) });
      },
      saveToken: function (token) {
        return call('/streamelements/token', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                               body: JSON.stringify({ token: token }) });
      },
      deleteToken: function () { return call('/streamelements/token', { method: 'DELETE' }); },
      save: function (values) {
        return call('/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                   body: JSON.stringify(values) });
      }
    };
  }

  root.BridgeUI = { validateForm: validateForm, gameStatus: gameStatus, linkStatus: linkStatus,
                    logText: logText, atBottom: atBottom, makeApi: makeApi,
                    updateNotice: updateNotice, checkMessage: checkMessage, bindWarning: bindWarning,
                    twitchView: twitchView, tokenView: tokenView, tipsView: tipsView, tokenSavedMessage: tokenSavedMessage, eventsView: eventsView, tokenProblem: tokenProblem, chatForm: chatForm,
                    chatConfig: chatConfig, safeUrl: safeUrl };
})(typeof globalThis !== 'undefined' ? globalThis : this);
