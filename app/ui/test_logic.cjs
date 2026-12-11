// node app/ui/test_logic.cjs  — tests for the settings page logic in logic.js
const assert = require('assert');
require('vm').runInThisContext(require('fs').readFileSync(require('path').join(__dirname, 'logic.js'), 'utf8'));
const U = globalThis.BridgeUI;

// form validation, matching app/settings.py
const A = '127.0.0.1:45987';
assert.deepStrictEqual(U.validateForm({ sail_port: ' 43384 ', retroarch: ' 127.0.0.1:55355 ', azahar: ' ' + A }),
  { values: { sail_port: 43384, retroarch: '127.0.0.1:55355', azahar: A }, errors: {} });
assert.strictEqual(U.validateForm({ sail_port: '0', retroarch: 'pc:1', azahar: A }).values.sail_port, 0);
for (const bad of ['', '-1', '65536', '4.5', '1e3', 'abc'])
  assert.ok(U.validateForm({ sail_port: bad, retroarch: 'a:1', azahar: A }).errors.sail_port, 'sail ' + bad);
for (const bad of ['', 'host', ':5', 'host:', 'host:0', 'host:65536', 'a:b:1', 'host :5', 'host:x'])
{
  assert.ok(U.validateForm({ sail_port: '1', retroarch: bad, azahar: A }).errors.retroarch, 'retroarch ' + bad);
  assert.ok(U.validateForm({ sail_port: '1', retroarch: A, azahar: bad }).errors.azahar, 'azahar ' + bad);
}

// game status per target
const s = (o) => Object.assign({ bridge: true, retroarch: false, info: null, soh: false, sail: true }, o);
const level = (t, st) => U.gameStatus(t, st).level;
assert.strictEqual(level('soh', null), 'bad');
assert.strictEqual(level('soh', s({ sail: false })), 'bad');
assert.strictEqual(level('soh', s({})), 'wait');
assert.strictEqual(level('soh', s({ soh: true })), 'ok');
assert.strictEqual(level('soh', s({ retroarch: true })), 'wait');   // the other game does not count
assert.strictEqual(level('retroarch', s({ soh: true })), 'wait');
assert.strictEqual(U.gameStatus('retroarch', s({ retroarch: true, info: 'GET_STATUS PLAYING x' })).hint, 'GET_STATUS PLAYING x');
assert.strictEqual(level('pj64', null), 'bad');
assert.strictEqual(level('pj64', s({ pj64: false, retroarch: true })), 'wait');   // the other game does not count
assert.strictEqual(level('pj64', s({ pj64: true })), 'ok');
assert.strictEqual(U.gameStatus('pj64', s({ pj64: true })).text, 'Project64 connected');
assert.ok(U.gameStatus('pj64', s({})).hint.includes('tunic-bridge.js'));
assert.ok(require('fs').readFileSync(__dirname + '/index.html', 'utf8').includes('data-target="pj64"'));

// RetroArch: the detected build, or why nothing is written
const ra = (game) => U.gameStatus('retroarch', s({ retroarch: true, info: 'GET_STATUS PLAYING x', retroarch_game: game }));
assert.deepStrictEqual(ra({ state: 'ready', version: 'ntsc-1.2', message: 'Ocarina of Time NTSC 1.2' }),
  { level: 'ok', text: 'RetroArch connected: OoT NTSC 1.2', hint: 'GET_STATUS PLAYING x' });
assert.deepStrictEqual(ra({ state: 'unsupported', version: 'pal-1.0',
  message: 'unsupported game version: PAL 1.0, whose tunic color address is not known.' }),
  { level: 'bad', text: 'Unsupported game version', hint: 'PAL 1.0, whose tunic color address is not known.' });
assert.strictEqual(ra({ state: 'unsupported', message: 'unsupported game version: this is not a build' }).hint, 'This is not a build');
assert.deepStrictEqual(ra({ state: 'waiting', message: 'unsupported game version: no game memory to read' }),
  { level: 'wait', text: 'RetroArch connected, no game yet', hint: 'Start Ocarina of Time in RetroArch.' });
assert.strictEqual(ra({ state: 'no_answer' }).text, 'RetroArch connected');   // one lost reply is not a verdict
assert.strictEqual(ra(null).text, 'RetroArch connected');                     // an older bridge

assert.strictEqual(level('azahar', s({ azahar: false, retroarch: true })), 'wait');
assert.strictEqual(level('azahar', s({ azahar: true })), 'ok');
assert.ok(U.gameStatus('azahar', s({ azahar: true })).hint.includes('Europe or USA (Rev 1)'));
assert.strictEqual(level('azahar', s({ azahar: true, azahar_game: { state: 'ready' } })), 'ok');
assert.strictEqual(level('azahar', s({ azahar: true, azahar_game: { state: 'waiting' } })), 'wait');
assert.strictEqual(U.gameStatus('azahar', s({ azahar: true, azahar_game: { state: 'unsupported', message: 'USA' } })).hint, 'USA');

// browser link
assert.strictEqual(U.linkStatus(null).level, 'bad');
assert.strictEqual(U.linkStatus({ origin: null, seen_ago: null }).text, 'No picker page yet');
assert.strictEqual(U.linkStatus({ origin: 'http://localhost:8812', seen_ago: 0 }).level, 'ok');
assert.strictEqual(U.linkStatus({ origin: 'o', seen_ago: 30 }).hint, 'o, last seen 30 s ago.');
assert.strictEqual(U.linkStatus({ origin: 'o', seen_ago: 150 }).hint, 'o, last seen 2 min ago.');
assert.strictEqual(U.linkStatus({ origin: 'o', seen_ago: 7300 }).level, 'wait');

// log panel
assert.strictEqual(U.logText([{ time: '10:00:00', text: 'a' }, { time: '10:00:01', text: '<b>' }]), '10:00:00  a\n10:00:01  <b>');
assert.strictEqual(U.logText([]), '');
assert.strictEqual(U.atBottom({ scrollHeight: 500, scrollTop: 280, clientHeight: 220 }), true);
assert.strictEqual(U.atBottom({ scrollHeight: 500, scrollTop: 100, clientHeight: 220 }), false);

// update notice
const up = { current: '0.1.0', latest: 'v0.2.0', available: true, url: 'https://example/v0.2.0' };
assert.deepStrictEqual(U.updateNotice(up),
  { show: true, text: 'Update available: v0.2.0 (you have 0.1.0).', url: up.url });
assert.strictEqual(U.updateNotice(null).show, false);
assert.strictEqual(U.updateNotice({ current: '0.1.0', latest: null, available: false, url: null }).show, false);
assert.strictEqual(U.checkMessage({ checked: true, available: false }), 'No newer version found.');
assert.strictEqual(U.checkMessage({ checked: false, available: false }), '');   // failures are silent
assert.strictEqual(U.checkMessage({ checked: true, available: true }), '');

// API calls
(async () => {
  const calls = [];
  let reply = { ok: true, status: 200, body: { x: 1 } };
  const api = U.makeApi(async (url, options) => {
    calls.push([url, options]);
    return { ok: reply.ok, status: reply.status, json: async () => reply.body };
  });
  for (const name of ['status', 'log', 'settings', 'update']) {
    assert.deepStrictEqual(await api[name](), { x: 1 });
    assert.deepStrictEqual(calls.pop(), ['/' + name, { cache: 'no-store' }]);
  }
  await api.checkUpdate();
  assert.deepStrictEqual(calls.pop(), ['/update', { cache: 'no-store', method: 'POST' }]);
  await api.save({ sail_port: 0 });
  const [url, o] = calls.pop();
  assert.deepStrictEqual([url, o.method, o.headers['Content-Type'], o.body],
    ['/settings', 'POST', 'application/json', '{"sail_port":0}']);

  reply = { ok: false, status: 400, body: { error: 'invalid settings', fields: { retroarch: 'must be host:port' } } };
  await assert.rejects(api.save({}), (e) => e.message === 'invalid settings' && e.fields.retroarch === 'must be host:port');
  reply = { ok: false, status: 403, body: {} };
  await assert.rejects(api.log(), (e) => e.message === 'HTTP 403');
  console.log('ok: settings page logic');
})().catch((e) => { console.error(e); process.exit(1); });
