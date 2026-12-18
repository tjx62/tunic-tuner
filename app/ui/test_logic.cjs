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
assert.strictEqual(U.gameStatus('pj64', s({}), 0).text, 'Project64 is off');
assert.strictEqual(U.gameStatus('pj64', s({ pj64: true }), 0).level, 'bad');
assert.strictEqual(U.gameStatus('pj64', s({}), 5000).text, 'Project64 not found');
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

// the new connection fields (only checked when the form has them)
const base = { sail_port: '1', retroarch: 'a:1', azahar: 'a:1' };
assert.deepStrictEqual(U.validateForm(Object.assign({}, base, { pj64_port: '0', bind: ' localhost ', twitch_channel: '#Me_1', twitch_client_id: 'abcdefghij1' })).errors, {});
assert.strictEqual(U.validateForm(Object.assign({}, base, { bind: 'localhost' })).values.bind, '127.0.0.1');
assert.strictEqual(U.validateForm(Object.assign({}, base, { twitch_channel: '' })).values.twitch_channel, '');
for (const bad of ['', '65536', 'x']) assert.ok(U.validateForm(Object.assign({}, base, { pj64_port: bad })).errors.pj64_port, 'pj64 ' + bad);
for (const bad of ['', '1.2.3', '256.0.0.1', 'my-pc', '::1']) assert.ok(U.validateForm(Object.assign({}, base, { bind: bad })).errors.bind, 'bind ' + bad);
assert.ok(U.validateForm(Object.assign({}, base, { twitch_channel: 'a b' })).errors.twitch_channel);
assert.ok(U.validateForm(Object.assign({}, base, { twitch_client_id: 'short' })).errors.twitch_client_id);

// the bind warning (SECURITY.md: no password on the network)
assert.strictEqual(U.bindWarning('127.0.0.1'), null);
assert.strictEqual(U.bindWarning(' Localhost '), null);
assert.match(U.bindWarning('0.0.0.0'), /no password/);
assert.match(U.bindWarning('192.168.1.5'), /network you trust/);

// Twitch section state
assert.strictEqual(U.twitchView(null).level, 'bad');
let v = U.twitchView({ signed_in: false });
assert.deepStrictEqual([v.text, v.buttons, v.code], ['Not signed in', ['login'], null]);
v = U.twitchView({ signed_in: false, last_error: 'denied' });
assert.deepStrictEqual([v.level, v.buttons], ['bad', ['login']]);
v = U.twitchView({ signed_in: false, pending: { user_code: 'ABCD-EFGH', verification_uri: 'https://www.twitch.tv/activate' } });
assert.deepStrictEqual([v.code, v.url, v.buttons], ['ABCD-EFGH', 'https://www.twitch.tv/activate', ['cancel']]);
v = U.twitchView({ signed_in: false, pending: { user_code: 'X', verification_uri: 'https://evil.example/' } });
assert.strictEqual(v.url, null);   // only a Twitch page becomes a link
v = U.twitchView({ signed_in: true, login: 'me', channel: 'me', running: false });
assert.deepStrictEqual([v.who, v.text, v.buttons], ['Signed in as me · channel #me', 'Signed in, not connected', ['connect', 'logout']]);
v = U.twitchView({ signed_in: true, login: 'me', running: true, connected: true });
assert.deepStrictEqual([v.level, v.buttons], ['ok', ['disconnect', 'logout']]);
assert.strictEqual(U.twitchView({ signed_in: true, running: true, connected: false }).text, 'Connecting…');
assert.match(U.twitchView({ signed_in: true, last_error: 'boom' }).text, /boom/);

// StreamElements token
assert.deepStrictEqual(U.tokenView({ tips: { has_token: false } }), { text: 'No token saved.', has: false });
assert.strictEqual(U.tokenView({ tips: { has_token: true, connected: true } }).has, true);
assert.strictEqual(U.tokenView(null).has, false);
assert.strictEqual(U.tokenProblem('abcdefghij'), null);
for (const bad of ['', 'short', 'two words here!!', 'x'.repeat(4097)]) assert.ok(U.tokenProblem(bad), bad);

// chat rules
const cfg = { enabled: true, prefix: '!tunic', mods_only: false, user_cooldown: 30, global_cooldown: 5, max_per_minute: 20,
  redemptions_enabled: false, redemption_rewards: ['Hat'], bits_enabled: false, bits_min: 100, tips_enabled: false,
  tips_min: 5, hype_train_enabled: true, hype_train_rainbow: true, blocked_colors: ['ff0000'], allowed_tunics: ['kokiri'] };
const form = U.chatForm(cfg);
assert.strictEqual(form.redemption_rewards, 'Hat');
let out = U.chatConfig(cfg, form);
assert.deepStrictEqual(out.errors, {});
assert.deepStrictEqual(out.config, cfg);   // unchanged form = unchanged config; hidden fields kept
out = U.chatConfig(cfg, Object.assign({}, form, { prefix: '!c', bits_enabled: true, bits_min: '50', tips_min: '2.5', redemption_rewards: ' A , ,B ' }));
assert.deepStrictEqual([out.config.prefix, out.config.bits_enabled, out.config.bits_min, out.config.tips_min, out.config.redemption_rewards,
  out.config.blocked_colors], ['!c', true, 50, 2.5, ['A', 'B'], ['ff0000']]);
out = U.chatConfig(cfg, Object.assign({}, form, { prefix: 'two words', user_cooldown: '-1', max_per_minute: '1.5', bits_min: '0', tips_min: '0' }));
assert.deepStrictEqual(Object.keys(out.errors).sort(), ['bits_min', 'max_per_minute', 'prefix', 'tips_min', 'user_cooldown']);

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

  await api.twitchAct('login');
  assert.deepStrictEqual(calls.pop(), ['/twitch/login', { cache: 'no-store', method: 'POST' }]);
  await api.saveToken('tok-123456789');
  let [turl, to] = calls.pop();
  assert.deepStrictEqual([turl, to.method, to.body], ['/streamelements/token', 'POST', '{"token":"tok-123456789"}']);
  await api.deleteToken();
  assert.deepStrictEqual(calls.pop(), ['/streamelements/token', { cache: 'no-store', method: 'DELETE' }]);
  await api.saveChatConfig({ a: 1 });
  [turl, to] = calls.pop();
  assert.deepStrictEqual([turl, to.method], ['/chat/config', 'PUT']);

  reply = { ok: false, status: 400, body: { error: 'invalid settings', fields: { retroarch: 'must be host:port' } } };
  await assert.rejects(api.save({}), (e) => e.message === 'invalid settings' && e.fields.retroarch === 'must be host:port');
  reply = { ok: false, status: 403, body: {} };
  await assert.rejects(api.log(), (e) => e.message === 'HTTP 403');
  console.log('ok: settings page logic');
})().catch((e) => { console.error(e); process.exit(1); });

// StreamElements status and guidance
const tv = (o) => U.tipsView(Object.assign({ signed_in: true, running: false, tips_enabled: true,
  tips: { has_token: true, running: false, connected: false, last_error: null } }, o));
assert.strictEqual(tv({ tips: { has_token: false } }).text, 'No token saved');
assert.match(tv({ signed_in: false }).next, /^Sign in with Twitch above first: tips are read while the bridge is connected to your chat\.$/);
assert.strictEqual(tv({ tips_enabled: false }).text, 'Tips off');
assert.match(tv({ tips_enabled: false }).next, /tick "StreamElements tips change colors", press Save chat rules, then press Connect in the Twitch chat section above/);
assert.match(tv({}).next, /press Connect in the Twitch chat section above/);
assert.strictEqual(tv({ running: true, tips: { has_token: true, running: true, connected: true } }).text, 'Listening for StreamElements tips');
assert.strictEqual(tv({ running: true, tips: { has_token: true, running: true, connected: true } }).next, '');
assert.deepStrictEqual([tv({ running: true, tips: { has_token: true, connected: false, last_error: 'login refused' } }).text,
  tv({ running: true, tips: { has_token: true, connected: false, last_error: 'x' } }).bad], ['Not connected: login refused', true]);
assert.strictEqual(tv({ running: true }).text, 'Not listening yet');
assert.match(tv({ running: true }).next, /^Press Disconnect, then Connect in the Twitch chat section/);
assert.strictEqual(U.tipsView(null).text, '');
assert.match(U.tokenSavedMessage({ signed_in: false, tips: { has_token: true } }), /^Saved\. Sign in with Twitch above first/);
assert.match(U.tokenSavedMessage({ signed_in: true, tips_enabled: true, running: false, tips: { has_token: true } }), /^Saved\. Next: press Connect/);
assert.strictEqual(U.tokenSavedMessage({ signed_in: true, tips_enabled: true, running: true, tips: { has_token: true, running: true, connected: true } }), 'Saved. Listening for StreamElements tips.');
assert.strictEqual(U.eventsView({ signed_in: true, bits_enabled: true, running: false }).slice(0, 29), 'Channel points and bits are r');
assert.strictEqual(U.eventsView({ signed_in: true, bits_enabled: false, redemptions_enabled: false }), '');
assert.strictEqual(U.eventsView({ signed_in: true, bits_enabled: true, running: true, eventsub: { connected: true } }), 'Listening for channel points / bits');
assert.match(U.eventsView({ signed_in: true, bits_enabled: true, running: true, eventsub: { last_error: 'boom' } }), /boom/);
