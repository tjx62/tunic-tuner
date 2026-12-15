/* Settings page logic: pure functions and the API calls (fetch is passed in). No DOM here, so
   `node app/ui/test_logic.cjs` can test it. */
(function (root) {
  'use strict';
  var LINK_FRESH = 5;   // seconds; the picker polls every 1-2 s while "Live" is on

  function parsePort(text) {
    var t = String(text).trim();
    return /^\d+$/.test(t) && Number(t) <= 65535 ? Number(t) : null;
  }

  /* The same rules as app/settings.py: {values, errors}, errors keyed by setting name. */
  function validateForm(form) {
    var errors = {}, values = {};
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
  function gameStatus(target, status) {
    if (!status) return view('bad', 'Bridge not reachable', 'Is Tunic Bridge still running?');
    if (target === 'soh') {
      if (!status.sail) return view('bad', 'Sail is off', 'Set a Sail port other than 0 that is free, then restart Tunic Bridge.');
      if (status.soh) return view('ok', 'Ship of Harkinian connected', '');
      return view('wait', 'Waiting for Ship of Harkinian', 'In the game: Network > Sail > Enable.');
    }
    if (target === 'pj64') {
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
      save: function (values) {
        return call('/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                   body: JSON.stringify(values) });
      }
    };
  }

  root.BridgeUI = { validateForm: validateForm, gameStatus: gameStatus, linkStatus: linkStatus,
                    logText: logText, atBottom: atBottom, makeApi: makeApi,
                    updateNotice: updateNotice, checkMessage: checkMessage };
})(typeof globalThis !== 'undefined' ? globalThis : this);
