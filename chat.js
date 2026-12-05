/* The Twitch chat section of the Live panel: shows the bridge's /twitch/* and /chat/* routes.
   Logic that can be tested lives in chat_logic.js. Chat text is untrusted: only textContent. */
(function () {
  'use strict';
  var C = window.TunicChat, $ = function (id) { return document.getElementById(id); };
  var on = $('liveOn'), urlEl = $('liveUrl'), box = $('chat'), form = $('chatForm'), enabled = $('chatEnabled');
  var save = form.querySelector('button[type=submit]');
  var POLL_MS = 2000, run = 0, timer = null;
  C.REPLY_KINDS.forEach(function (k) {
    var label = document.createElement('label'), box = document.createElement('input');
    box.type = 'checkbox'; box.name = 'reply_' + k[0];
    label.appendChild(box); label.appendChild(document.createTextNode(' ' + k[1]));
    $('chatKinds').appendChild(label);
  });
  var config = null, dirty = false, saving = false, logKey = '';
  var PATHS = { login: '/twitch/login', cancel: '/twitch/logout', logout: '/twitch/logout',
                connect: '/twitch/connect', disconnect: '/twitch/disconnect' };

  /* -> the reply's JSON; rejects with .status (0 = no answer) and the bridge's own message */
  function call(method, path, body) {
    var opts = { method: method, cache: 'no-store' };
    if (body !== undefined) { opts.headers = { 'Content-Type': 'application/json' }; opts.body = JSON.stringify(body); }
    return fetch(urlEl.value.replace(/\/+$/, '') + path, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (r.ok) return j;
        var e = new Error(j.error || 'the bridge answered ' + r.status); e.status = r.status; throw e;
      });
    }, function () { var e = new Error('bridge not found'); e.status = 0; throw e; });
  }

  function showError(text) { $('chatErr').textContent = text || ''; $('chatErr').hidden = !text; }

  function paintStatus(reach, status) {
    var v = C.statusView(reach, status), s = $('chatState');
    if (s.textContent !== v.text) s.textContent = v.text;   /* a live region: only speak changes */
    s.className = v.kind === 'off' || v.kind === 'wait' ? '' : v.kind;
    $('chatBody').hidden = !status;
    $('chatWho').textContent = v.who; $('chatWho').hidden = !v.who;
    $('chatCode').hidden = !v.code;
    var r = $('chatReply'), rt = v.reply ? v.reply.text : '';
    if (r.textContent !== rt) r.textContent = rt;
    r.hidden = !v.reply; r.className = v.reply && v.reply.bad ? 'bad' : 'xsub';
    if (v.code) {
      $('chatUserCode').textContent = v.code.code;
      var a = $('chatLink');
      if (v.code.url) a.href = v.code.url; else a.removeAttribute('href');
    }
    [].forEach.call(box.querySelectorAll('[data-chat]'), function (b) { b.hidden = v.buttons.indexOf(b.dataset.chat) < 0; });
  }

  function paintConfig(c) {
    config = c;
    enabled.checked = c.enabled; enabled.disabled = false;
    $('chatCmd').textContent = c.prefix + ' red';
    if (dirty) return;   /* don't overwrite what's being typed */
    var f = C.formFromConfig(c), el = form.elements;
    ['prefix', 'user_cooldown', 'global_cooldown', 'max_per_minute'].forEach(function (k) {
      if (document.activeElement !== el[k]) el[k].value = f[k];
    });
    el.mods_only.checked = f.mods_only; el.block_dark.checked = f.block_dark;
    C.TUNICS.forEach(function (t) { el[t].checked = f.tunics[t]; });
    $('chatReplies').hidden = !c.reply_kinds;
    el.reply_on_errors.checked = f.reply_on_errors; el.reply_on_success.checked = f.reply_on_success;
    C.REPLY_KINDS.forEach(function (k) { el['reply_' + k[0]].checked = f.kinds[k[0]]; });
    save.disabled = false;
  }

  function readForm() {
    var el = form.elements, tunics = {};
    C.TUNICS.forEach(function (t) { tunics[t] = el[t].checked; });
    var kinds = {};
    C.REPLY_KINDS.forEach(function (k) { kinds[k[0]] = el['reply_' + k[0]].checked; });
    return { reply_on_errors: el.reply_on_errors.checked, reply_on_success: el.reply_on_success.checked, kinds: kinds,
             prefix: el.prefix.value, mods_only: el.mods_only.checked, user_cooldown: el.user_cooldown.value,
             global_cooldown: el.global_cooldown.value, max_per_minute: el.max_per_minute.value,
             tunics: tunics, block_dark: el.block_dark.checked };
  }

  function paintLog(list) {
    var rows = C.recentRows(list, 20), key = JSON.stringify(rows);
    if (key === logKey) return;
    logKey = key;
    var ul = $('chatLog'); ul.textContent = '';
    $('chatNone').hidden = rows.length > 0;
    rows.forEach(function (r) {
      var li = document.createElement('li'); li.className = r.ok ? 'ok' : '';
      var who = document.createElement('b'); who.textContent = r.who;
      var what = document.createElement('span'); what.textContent = ' ' + r.what;
      var out = document.createElement('div'); out.className = 'out';
      var when = r.time ? new Date(r.time * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) + ' · ' : '';
      out.textContent = when + r.outcome;
      r.colors.forEach(function (h) { var sw = document.createElement('span'); sw.className = 'sw'; sw.style.background = h; sw.title = h; out.appendChild(sw); });
      li.appendChild(who); li.appendChild(what); li.appendChild(out); ul.appendChild(li);
    });
  }

  function poll(mine) {
    clearTimeout(timer);
    if (mine !== run) return;
    call('GET', '/twitch/status').then(function (status) {
      if (mine !== run) return;
      paintStatus('ok', status);
      return Promise.all([call('GET', '/chat/recent'), call('GET', '/chat/config')]).then(function (r) {
        if (mine !== run) return;
        paintLog(r[0].recent);
        if (!saving) paintConfig(r[1]);
      });
    }).catch(function (e) {
      if (mine === run) paintStatus(e.status === 404 ? 'old' : 'down', null);
    }).then(function () {
      if (mine === run) { clearTimeout(timer); timer = setTimeout(function () { poll(mine); }, POLL_MS); }
    });
  }

  /* Live ticked or unticked, or another bridge address: start over */
  function restart() {
    run++; clearTimeout(timer);
    config = null; dirty = false; saving = false; logKey = '';
    enabled.disabled = true; save.disabled = true; formNote('');
    $('chatLog').textContent = ''; $('chatNone').hidden = false;
    showError('');
    box.hidden = !on.checked;
    paintStatus('ok', null);
    if (on.checked) poll(run);
  }

  box.addEventListener('click', function (e) {
    var b = e.target.closest('button[data-chat]');
    if (!b) return;
    var mine = run;
    b.disabled = true; showError('');
    call('POST', PATHS[b.dataset.chat]).catch(function (err) { if (mine === run) showError(err.message); })
      .then(function () { b.disabled = false; poll(mine); });
  });

  /* PUT replaces every setting, so start from what the bridge has now. change(base) -> {config} | {errors} */
  function put(change, report) {
    var mine = run;
    saving = true; save.disabled = true; enabled.disabled = true;
    showError('');
    return call('GET', '/chat/config').then(function (now) {
      var next = change(now);
      if (next.errors) throw new Error(next.errors.join(' '));
      return call('PUT', '/chat/config', next.config);
    }).then(function (saved) {
      if (mine !== run) return null;
      return saved;
    }, function (err) {
      if (mine === run) report('Not saved: ' + err.message);
      return null;
    }).then(function (saved) {
      if (mine !== run) return null;
      saving = false; save.disabled = !config; enabled.disabled = !config;
      return saved;
    });
  }

  enabled.addEventListener('change', function () {
    var want = enabled.checked;
    put(function (now) { return { config: Object.assign({}, now, { enabled: want }) }; }, showError).then(function (saved) {
      if (saved) paintConfig(saved); else if (config) enabled.checked = config.enabled;
    });
  });

  /* the Save button's own line: the outcome shows next to what was pressed */
  function formNote(text, bad) { var n = $('chatSaved'); n.textContent = text; n.className = bad ? 'bad' : ''; }

  form.addEventListener('input', function () { dirty = true; formNote(''); });
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var values = readForm(), sent = JSON.stringify(values);
    formNote('');
    put(function (now) { return C.configFromForm(now, values); }, function (text) { formNote(text, true); }).then(function (saved) {
      if (!saved) return;
      if (JSON.stringify(readForm()) === sent) dirty = false;
      paintConfig(saved);
      formNote('Saved ✓');
    });
  });

  on.addEventListener('change', restart);
  urlEl.addEventListener('change', restart);
  restart();
})();
