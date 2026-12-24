/* The Twitch chat section of the Live panel: shows the bridge's /twitch/* and /chat/* routes.
   Logic that can be tested lives in chat_logic.js. Chat text is untrusted: only textContent. */
(function () {
  'use strict';
  var C = window.TunicChat, $ = function (id) { return document.getElementById(id); };
  var on = $('liveOn'), urlEl = $('liveUrl'), box = $('chat'), form = $('chatForm'), enabled = $('chatEnabled');
  var LOCAL_PICKER = 'http://localhost:8812';
  /* The bridge answers /twitch/* and /chat/* only to pages from this computer (localhost, 127.0.0.1, [::1]) */
  var HOSTED = !/^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname);
  var POLL_MS = 2000, run = 0, timer = null;
  C.REPLY_KINDS.forEach(function (k) {
    var label = document.createElement('label'), box = document.createElement('input');
    box.type = 'checkbox'; box.name = 'reply_' + k[0];
    label.appendChild(box); label.appendChild(document.createTextNode(' ' + k[1]));
    $('chatKinds').appendChild(label);
  });
  var config = null, saver = null, logKey = '', fades = {};
  var TEXT = ['prefix', 'user_cooldown', 'global_cooldown', 'max_per_minute', 'redemption_rewards', 'bits_min', 'tips_min', 'hype_train_speed', 'hype_train_offset'];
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
    }, function () { var e = new Error(window.tunicBridgeDown ? window.tunicBridgeDown() : 'bridge not found'); e.status = 0; throw e; });
  }

  function showError(text) { $('chatErr').textContent = text || ''; $('chatErr').hidden = !text; }

  /* the hype train line, the test button, and the preview's rainbow */
  var rainbow = null, rainbowAt = 0, frame = 0, picked = false;
  function paintHype(status) {
    var h = C.hypeView(status), el = $('chatHypeState'), t = h.text;
    $('chatHype').hidden = !h.show;
    if (el.textContent !== t) el.textContent = t;
    el.className = 'xsub' + (h.kind === 'active' || h.kind === 'test' ? ' ok' : '');
    $('chatHypeTest').disabled = !h.test;
    rainbow = status && status.hype_rainbow && status.hype_rainbow.running ? status.hype_rainbow : null;
    rainbowAt = Date.now();
    if (rainbow && !frame) frame = requestAnimationFrame(spin);
    if (!rainbow) endPreview();
  }
  /* smooth: the last polled hue moved on by speed, about 20 times a second */
  var lastPaint = 0;
  function spin(ts) {
    frame = 0;
    if (!rainbow) return;
    if (ts - lastPaint >= 50 && window.__tunicApply) {
      lastPaint = ts; picked = true;
      window.__tunicApply(C.rainbowHex(rainbow, rainbowAt, Date.now()));
    }
    frame = requestAnimationFrame(spin);
  }
  /* back to the picked color */
  function endPreview() {
    if (!picked) return;
    picked = false;
    if (frame) { cancelAnimationFrame(frame); frame = 0; }
    if (window.__tunicApply && window.__pendingTunic) window.__tunicApply(window.__pendingTunic);
  }
  $('chatHypeTest').addEventListener('click', function () {
    var b = this, mine = run; b.disabled = true; showError('');
    call('POST', '/twitch/hype-test').catch(function (err) { if (mine === run) showError(err.message); })
      .then(function () { poll(mine); });
  });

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
    var ev = $('chatEvents'), evt = v.events ? v.events.text : '';
    if (ev.textContent !== evt) ev.textContent = evt;
    ev.hidden = !v.events; ev.className = v.events && v.events.bad ? 'bad' : 'xsub';
    var tp = $('chatTips'), tpt = v.tips ? v.tips.text : '';
    if (tp.textContent !== tpt) tp.textContent = tpt;
    tp.hidden = !v.tips; tp.className = v.tips && v.tips.bad ? 'bad' : 'xsub';
    if (v.code) {
      $('chatUserCode').textContent = v.code.code;
      var a = $('chatLink');
      if (v.code.url) a.href = v.code.url; else a.removeAttribute('href');
    }
    paintHype(status);
    [].forEach.call(box.querySelectorAll('[data-chat]'), function (b) { b.hidden = v.buttons.indexOf(b.dataset.chat) < 0; });
  }

  /* a control's name -> the setting it belongs to (chat_logic.js FIELDS) */
  function fieldOf(name) {
    if (C.TUNICS.indexOf(name) >= 0) return 'tunics';
    return C.REPLY_KINDS.some(function (k) { return name === 'reply_' + k[0]; }) ? 'kinds' : name;
  }

  /* what the user is changing or still typing in is left alone */
  function paintConfig(c) {
    enabled.disabled = false;
    var busy = function (field) { return saver.isDirty(field); };
    if (!busy('enabled')) enabled.checked = c.enabled;
    $('chatCmd').textContent = c.prefix + ' red';
    var f = C.formFromConfig(c), el = form.elements;
    [].forEach.call(el, function (input) { input.disabled = false; });
    TEXT.forEach(function (k) {
      if (!busy(k) && document.activeElement !== el[k]) el[k].value = f[k];
    });
    if (!busy('hype_train_rainbow')) el.hype_train_rainbow.checked = f.hype_train_rainbow;
    if (!busy('hype_train_during')) el.hype_train_during.value = f.hype_train_during;
    $('chatHypeRules').hidden = c.hype_train_speed === undefined;   /* an older bridge */
    ['mods_only', 'block_dark', 'reply_on_errors', 'reply_on_success', 'redemptions_enabled', 'bits_enabled', 'tips_enabled'].forEach(function (k) {
      if (!busy(k)) el[k].checked = f[k];
    });
    if (!busy('tunics')) C.TUNICS.forEach(function (t) { el[t].checked = f.tunics[t]; });
    $('chatReplies').hidden = !c.reply_kinds;
    $('chatPoints').hidden = !c.redemption_rewards;   /* an older bridge */
    $('chatTipRules').hidden = c.tips_min === undefined;
    if (!busy('kinds')) C.REPLY_KINDS.forEach(function (k) { el['reply_' + k[0]].checked = f.kinds[k[0]]; });
  }

  function readForm() {
    var el = form.elements, tunics = {};
    C.TUNICS.forEach(function (t) { tunics[t] = el[t].checked; });
    var kinds = {};
    C.REPLY_KINDS.forEach(function (k) { kinds[k[0]] = el['reply_' + k[0]].checked; });
    return { enabled: enabled.checked, reply_on_errors: el.reply_on_errors.checked, reply_on_success: el.reply_on_success.checked, kinds: kinds,
             prefix: el.prefix.value, mods_only: el.mods_only.checked, user_cooldown: el.user_cooldown.value,
             global_cooldown: el.global_cooldown.value, max_per_minute: el.max_per_minute.value,
             tunics: tunics, block_dark: el.block_dark.checked,
             redemptions_enabled: el.redemptions_enabled.checked, redemption_rewards: el.redemption_rewards.value,
             bits_enabled: el.bits_enabled.checked, bits_min: el.bits_min.value,
             tips_enabled: el.tips_enabled.checked, tips_min: el.tips_min.value,
             hype_train_rainbow: el.hype_train_rainbow.checked, hype_train_speed: el.hype_train_speed.value,
             hype_train_offset: el.hype_train_offset.value, hype_train_during: el.hype_train_during.value };
  }

  /* the line next to a setting: Saving…, Saved, or what is wrong */
  function fieldState(field, kind, message) {
    var note = box.querySelector('[data-state="' + field + '"]');
    clearTimeout(fades[field]);
    note.textContent = kind === 'saving' ? 'Saving…' : kind === 'saved' ? 'Saved ✓' : message || '';
    note.className = 'fstate' + (kind === 'error' ? ' bad' : '');
    if (kind === 'saved') fades[field] = setTimeout(function () { note.textContent = ''; }, 2500);
    if (TEXT.indexOf(field) >= 0) form.elements[field].setAttribute('aria-invalid', String(kind === 'error'));
  }

  function newSaver() {
    var mine = run;
    return C.autosave({
      read: readForm,
      load: function () { return call('GET', '/chat/config'); },
      save: function (next) { return call('PUT', '/chat/config', next); },
      state: function (field, kind, message) { if (mine === run) fieldState(field, kind, message); },
      saved: function (c) { if (mine === run) paintConfig(c); }
    });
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
      var from = document.createElement('span'); from.className = 'src'; from.textContent = r.source;
      var what = document.createElement('span'); what.textContent = ' ' + r.what;
      var out = document.createElement('div'); out.className = 'out';
      var when = r.time ? new Date(r.time * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) + ' · ' : '';
      out.textContent = when + r.outcome;
      r.colors.forEach(function (h) { var sw = document.createElement('span'); sw.className = 'sw'; sw.style.background = h; sw.title = h; out.appendChild(sw); });
      li.appendChild(who); li.appendChild(from); li.appendChild(what); li.appendChild(out); ul.appendChild(li);
    });
  }

  function poll(mine) {
    clearTimeout(timer);
    if (mine !== run) return;
    call('GET', '/twitch/status').then(function (status) {
      if (mine !== run) return;
      paintStatus('ok', status);
      var saves = saver.saves();
      return Promise.all([call('GET', '/chat/recent'), call('GET', '/chat/config')]).then(function (r) {
        if (mine !== run) return;
        paintLog(r[0].recent);
        /* a config asked for before or during a save may be the old one */
        if (!saver.busy() && saver.saves() === saves) paintConfig(r[1]);
        saver.retry();
      });
    }).catch(function (e) {
      if (mine === run) paintStatus(e.status === 404 ? 'old' : 'down', null);   /* also ends the preview's rainbow */
    }).then(function () {
      if (mine === run) { clearTimeout(timer); timer = setTimeout(function () { poll(mine); }, POLL_MS); }
    });
  }

  /* Live ticked or unticked, or another bridge address: start over */
  function restart() {
    run++; clearTimeout(timer);
    rainbow = null; endPreview();
    if (saver) saver.stop();
    logKey = ''; saver = newSaver();
    enabled.disabled = true;
    [].forEach.call(form.elements, function (input) { input.disabled = true; });
    C.FIELDS.forEach(function (f) { fieldState(f, null); });
    $('chatLog').textContent = ''; $('chatNone').hidden = false;
    showError('');
    box.hidden = !on.checked;
    paintStatus('ok', null);
    if (HOSTED) {   /* no calls to the Twitch routes from here: the bridge would refuse them */
      $('chatState').textContent = 'The Twitch panel works from the local picker (Start.bat or Docker): open ' + LOCAL_PICKER + '.';
      $('chatState').className = '';
      return;
    }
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

  /* every change saves itself: text and numbers after a pause, on leaving the field or Enter; the rest at once */
  enabled.addEventListener('change', function () { saver.edit('enabled', true); });
  form.addEventListener('input', function (e) {
    if (TEXT.indexOf(e.target.name) >= 0) saver.edit(e.target.name, false);
  });
  form.addEventListener('change', function (e) {
    if (TEXT.indexOf(e.target.name) >= 0) saver.commit(e.target.name);
    else saver.edit(fieldOf(e.target.name), true);
  });
  form.addEventListener('focusout', function (e) {
    if (TEXT.indexOf(e.target.name) >= 0) saver.commit(e.target.name);
  });
  form.addEventListener('keydown', function (e) {
    /* in the reward list Enter starts the next line */
    if (e.key === 'Enter' && e.target.tagName !== 'TEXTAREA' && TEXT.indexOf(e.target.name) >= 0) { e.preventDefault(); saver.commit(e.target.name); }
  });
  form.addEventListener('submit', function (e) { e.preventDefault(); });

  on.addEventListener('change', restart);
  urlEl.addEventListener('change', restart);
  restart();
})();
