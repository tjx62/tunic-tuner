/* Settings page: DOM wiring only; the logic is in logic.js. */
(function () {
  'use strict';
  var U = window.BridgeUI;
  var $ = function (id) { return document.getElementById(id); };
  var api = U.makeApi(function (url, options) {
    return fetch(url, Object.assign({ signal: AbortSignal.timeout(8000) }, options));
  });
  var FIELDS = ['sail_port', 'retroarch', 'azahar'];
  var target = null, lastStatus, loaded = false;

  function show(prefix, s) {
    $(prefix).dataset.level = s.level;
    // only on a change, so screen readers are not told the same thing every poll
    if ($(prefix + 'Text').textContent !== s.text) $(prefix + 'Text').textContent = s.text;
    if ($(prefix + 'Hint').textContent !== s.hint) $(prefix + 'Hint').textContent = s.hint;
  }

  function showGame() {
    if (target && lastStatus !== undefined) show('game', U.gameStatus(target, lastStatus));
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
    setTarget(state.settings.game_target);
    var auto = state.autostart;
    $('startWithOs').checked = state.settings.start_with_os;
    $('startWithOs').disabled = !auto.supported;
    $('startLabel').textContent = auto.supported ? auto.label : 'Start at sign-in (not available on this system)';
  }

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
    Promise.all(jobs).finally(function () { setTimeout(poll, 2000); });
  }
  poll();
})();
