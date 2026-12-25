/* Settings page: DOM wiring only; the logic is in logic.js. */
(function () {
  'use strict';
  var U = window.BridgeUI;
  var $ = function (id) { return document.getElementById(id); };
  var api = U.makeApi(function (url, options) {
    return fetch(url, Object.assign({ signal: AbortSignal.timeout(8000) }, options));
  });
  var FIELDS = ['sail_port', 'retroarch', 'azahar', 'pj64_port', 'bind'];
  var TW_FIELDS = ['twitch_channel', 'twitch_client_id'];
  var CHAT_IDS = ['prefix', 'user_cooldown', 'global_cooldown', 'max_per_minute', 'bits_min', 'tips_min'];
  var CHAT_BOXES = ['enabled', 'mods_only', 'redemptions_enabled', 'bits_enabled', 'tips_enabled', 'hype_train_enabled', 'hype_train_rainbow'];
  var HOSTED_PICKER = 'https://tunic-tuner.github.io/tunic-tuner/index.html?mode=3d';   // = app/settings.py
  var chatCurrent = null, twStatus, twBusy = false;
  var target = null, lastStatus, loaded = false;

  function show(prefix, s) {
    $(prefix).dataset.level = s.level;
    // only on a change, so screen readers are not told the same thing every poll
    if ($(prefix + 'Text').textContent !== s.text) $(prefix + 'Text').textContent = s.text;
    if ($(prefix + 'Hint').textContent !== s.hint) $(prefix + 'Hint').textContent = s.hint;
  }

  function parsePj64Port() {
    var v = String($('pj64_port').value).trim();
    return /^\d+$/.test(v) ? Number(v) : undefined;
  }

  function showGame() {
    if (target && lastStatus !== undefined) show('game', U.gameStatus(target, lastStatus, parsePj64Port()));
  }

  function setTarget(value) {
    target = value;
    document.querySelectorAll('[data-target]').forEach(function (b) {
      b.classList.toggle('on', b.dataset.target === value);
      b.setAttribute('aria-pressed', b.dataset.target === value);
      b.disabled = false;
    });
    showGame();
  }

  function fieldErrors(errors) {
    FIELDS.forEach(function (k) {
      $(k + 'Error').textContent = errors[k] || '';
      $(k).setAttribute('aria-invalid', !!errors[k]);
    });
  }

  function message(text, bad) {
    $('saveMessage').textContent = text;
    $('saveMessage').classList.toggle('bad', !!bad);
  }

  function loadSettings(state) {
    loaded = true;
    FIELDS.forEach(function (k) { $(k).value = state.settings[k]; });
    $('save').disabled = false;
    $('restart').hidden = !state.restart_required;
    $('twRestart').hidden = !state.restart_required;
    TW_FIELDS.forEach(function (k) { $(k).value = state.settings[k]; });
    $('twitch_connect_on_start').checked = state.settings.twitch_connect_on_start;
    $('twSave').disabled = false;
    $('picker_url').value = state.settings.picker_url;
    $('pickerSave').disabled = $('pickerReset').disabled = false;
    $('openPicker').href = state.settings.picker_url;      // the server only saves https:// or localhost addresses
    $('openPicker').hidden = false;
    showBind();
    setTarget(state.settings.game_target);
    var auto = state.autostart;
    $('startWithOs').checked = state.settings.start_with_os;
    $('startWithOs').disabled = !auto.supported;
    $('startLabel').textContent = auto.supported ? auto.label : 'Start at sign-in (not available on this system)';
  }

  function showBind() {
    var w = U.bindWarning($('bind').value);
    $('bindWarning').textContent = w || '';
    $('bindWarning').hidden = !w;
  }
  $('bind').addEventListener('input', showBind);

  /* Picker address */
  function pickerSave(url, done) {
    $('pickerMessage').classList.remove('bad');
    $('pickerMessage').textContent = 'Saving…';
    $('picker_urlError').textContent = '';
    api.save({ picker_url: url }).then(function (state) { loadSettings(state); $('pickerMessage').textContent = 'Saved.'; },
      function (e) {
        $('pickerMessage').classList.add('bad');
        $('pickerMessage').textContent = 'Not saved.';
        $('picker_urlError').textContent = (e.fields && e.fields.picker_url) || e.message;
      });
  }
  $('pickerForm').addEventListener('input', function () { $('pickerMessage').textContent = ''; });
  $('pickerForm').addEventListener('submit', function (event) {
    event.preventDefault();
    pickerSave($('picker_url').value.trim());
  });
  $('pickerReset').addEventListener('click', function () { pickerSave(HOSTED_PICKER); });

  /* Twitch section */
  function twMessage(text, bad) {
    $('twitchError').textContent = text || '';
  }

  function showTwitch() {
    var v = U.twitchView(twStatus);
    $('twitch').dataset.level = v.level;
    var hint = v.who;
    if ($('twitchText').textContent !== v.text) $('twitchText').textContent = v.text;
    if ($('twitchHint').textContent !== hint) $('twitchHint').textContent = hint;
    $('codeBox').hidden = !v.code;
    if (v.code) {
      if ($('code').textContent !== v.code) $('code').textContent = v.code;
      if (v.url) $('codeLink').href = v.url;
      $('codeLink').hidden = !v.url;
    }
    [['login', 'twLogin'], ['connect', 'twConnect'], ['disconnect', 'twDisconnect'], ['logout', 'twLogout'],
     ['cancel', 'twCancel']].forEach(function (p) {
      $(p[1]).hidden = v.buttons.indexOf(p[0]) < 0;
      $(p[1]).disabled = twBusy;
    });
    var t = U.tokenView(twStatus);
    var tv = U.tipsView(twStatus);
    var line = tv.text + (tv.next ? '. ' + tv.next : '');
    if ($('seStatus').textContent !== line) $('seStatus').textContent = line;
    $('seStatus').classList.toggle('bad', tv.bad);
    var ev = U.eventsView(twStatus);
    if ($('eventsStatus').textContent !== ev) $('eventsStatus').textContent = ev;
    $('eventsStatus').hidden = !ev;
    if ($('seMessage').dataset.keep !== '1') $('seMessage').textContent = t.has ? 'Token saved.' : '';
    $('seDelete').disabled = !t.has;
  }

  document.querySelectorAll('[data-tw]').forEach(function (b) {
    b.addEventListener('click', function () {
      var act = b.dataset.tw === 'cancel' ? 'logout' : b.dataset.tw;   // cancelling a sign-in = signing out of nothing
      twBusy = true; twMessage('');
      showTwitch();
      api.twitchAct(act).then(function () {}, function (e) { twMessage(e.message); })
        .then(refreshTwitch).finally(function () { twBusy = false; showTwitch(); });
    });
  });

  function refreshTwitch() {
    return api.twitchStatus().then(function (s) { twStatus = s; }, function () { twStatus = null; }).then(showTwitch);
  }

  $('twForm').addEventListener('input', function () { $('twMessage').textContent = ''; fieldErrors({}); });
  $('twForm').addEventListener('submit', function (event) {
    event.preventDefault();
    var form = { twitch_channel: $('twitch_channel').value, twitch_client_id: $('twitch_client_id').value };
    var checked = U.validateForm(Object.assign({ sail_port: '0', retroarch: 'a:1', azahar: 'a:1' }, form));
    TW_FIELDS.forEach(function (k) {
      $(k + 'Error').textContent = checked.errors[k] || '';
      $(k).setAttribute('aria-invalid', !!checked.errors[k]);
    });
    if (TW_FIELDS.some(function (k) { return checked.errors[k]; })) {
      $('twMessage').classList.add('bad'); return ($('twMessage').textContent = 'Not saved. Fix the marked fields.');
    }
    var values = { twitch_channel: checked.values.twitch_channel, twitch_client_id: checked.values.twitch_client_id,
                   twitch_connect_on_start: $('twitch_connect_on_start').checked };
    $('twMessage').classList.remove('bad');
    $('twMessage').textContent = 'Saving…';
    api.save(values).then(function (state) { loadSettings(state); $('twMessage').textContent = 'Saved.'; },
      function (e) {
        $('twMessage').classList.add('bad');
        $('twMessage').textContent = 'Not saved: ' + e.message;
        Object.keys(e.fields || {}).forEach(function (k) { if ($(k + 'Error')) $(k + 'Error').textContent = e.fields[k]; });
      });
  });

  /* Chat rules */
  function loadChat(config) {
    chatCurrent = config;
    var f = U.chatForm(config);
    CHAT_IDS.forEach(function (k) { $('c_' + k).value = f[k]; });
    CHAT_BOXES.forEach(function (k) { $('c_' + k).checked = f[k]; });
    $('c_redemption_rewards').value = f.redemption_rewards;
    $('chatSave').disabled = false;
  }

  $('chatForm').addEventListener('input', function () { $('chatMessage').textContent = ''; });
  $('chatForm').addEventListener('submit', function (event) {
    event.preventDefault();
    var form = { redemption_rewards: $('c_redemption_rewards').value };
    CHAT_IDS.forEach(function (k) { form[k] = $('c_' + k).value; });
    CHAT_BOXES.forEach(function (k) { form[k] = $('c_' + k).checked; });
    var checked = U.chatConfig(chatCurrent, form);
    CHAT_IDS.forEach(function (k) {
      $('c_' + k + 'Error').textContent = checked.errors[k] || '';
      $('c_' + k).setAttribute('aria-invalid', !!checked.errors[k]);
    });
    var bad = Object.keys(checked.errors).length > 0;
    $('chatMessage').classList.toggle('bad', bad);
    if (bad) return ($('chatMessage').textContent = 'Not saved. Fix the marked fields.');
    $('chatMessage').textContent = 'Saving…';
    api.saveChatConfig(checked.config).then(function (config) {
      loadChat(config);
      $('chatMessage').textContent = 'Saved.';
    }, function (e) {
      $('chatMessage').classList.add('bad');
      $('chatMessage').textContent = 'Not saved: ' + e.message;
    });
  });

  /* StreamElements token: the field is cleared as soon as it is sent; the page only ever learns has_token. */
  function seMessage(text, bad) {
    $('seMessage').dataset.keep = text ? '1' : '';
    $('seMessage').textContent = text || '';
    $('seMessage').classList.toggle('bad', !!bad);
  }

  $('seForm').addEventListener('input', function () { seMessage(''); $('seError').textContent = ''; });
  $('seForm').addEventListener('submit', function (event) {
    event.preventDefault();
    var token = $('seToken').value, problem = U.tokenProblem(token);
    $('seError').textContent = problem || '';
    if (problem) return;
    $('seToken').value = '';
    seMessage('Saving…');
    api.saveToken(token.trim()).then(function () {
      return refreshTwitch().then(function () { seMessage(U.tokenSavedMessage(twStatus)); });
    }, function (e) { seMessage('Not saved: ' + e.message, true); }).then(refreshTwitch);
  });
  $('seDelete').addEventListener('click', function () {
    api.deleteToken().then(function () { seMessage('Token deleted.'); },
      function (e) { seMessage('Not deleted: ' + e.message, true); }).then(refreshTwitch);
  });

  function showUpdate(update) {
    var n = U.updateNotice(update);
    $('version').textContent = 'Version ' + update.current;
    if ($('updateText').textContent !== n.text) $('updateText').textContent = n.text;
    if (n.url) $('updateLink').href = n.url;
    $('update').hidden = !n.show;
  }

  $('startWithOs').addEventListener('change', function () {
    var box = $('startWithOs'), on = box.checked;
    box.disabled = true;
    $('startError').textContent = '';
    api.save({ start_with_os: on }).catch(function (e) {
      box.checked = !on;
      $('startError').textContent = 'Not saved: ' + e.message;
    }).finally(function () { box.disabled = false; });
  });

  $('checkUpdate').addEventListener('click', function () {
    var button = $('checkUpdate');
    button.disabled = true;
    $('checkMessage').textContent = '';
    api.checkUpdate().then(function (u) {
      showUpdate(u);
      $('checkMessage').textContent = U.checkMessage(u);
    }, function () {}).finally(function () { button.disabled = false; });
  });

  document.querySelectorAll('[data-target]').forEach(function (b) {
    b.addEventListener('click', function () {
      var before = target;
      setTarget(b.dataset.target);
      $('targetError').textContent = '';
      api.save({ game_target: b.dataset.target }).catch(function (e) {
        setTarget(before);
        $('targetError').textContent = 'Not saved: ' + e.message;
      });
    });
  });

  $('form').addEventListener('input', function () { message(''); fieldErrors({}); });
  $('form').addEventListener('submit', function (event) {
    event.preventDefault();
    var form = {};
    FIELDS.forEach(function (k) { form[k] = $(k).value; });
    var checked = U.validateForm(form);
    fieldErrors(checked.errors);
    if (Object.keys(checked.errors).length) return message('Not saved. Fix the marked fields.', true);
    message('Saving…');
    api.save(checked.values).then(function (state) {
      loadSettings(state);
      message('Saved.');
    }, function (e) {
      fieldErrors(e.fields || {});
      message('Not saved: ' + e.message, true);
    });
  });

  function poll() {
    var jobs = [
      api.status().then(function (s) { lastStatus = s; }, function () { lastStatus = null; }).then(showGame),
      api.log().then(function (r) {
        show('link', U.linkStatus(r.link));
        var box = $('log'), text = U.logText(r.lines), follow = U.atBottom(box);
        if (box.textContent !== text) {   // leave a selection alone while nothing is new
          box.textContent = text;
          if (follow) box.scrollTop = box.scrollHeight;
        }
      }, function () { show('link', U.linkStatus(null)); })
    ];
    jobs.push(api.update().then(showUpdate, function () {}));
    if (!loaded) jobs.push(api.settings().then(loadSettings, function () {}));
    if (!twBusy) jobs.push(refreshTwitch());
    if (!chatCurrent) jobs.push(api.chatConfig().then(loadChat, function () {}));
    Promise.all(jobs).finally(function () { setTimeout(poll, 2000); });
  }
  poll();
})();
