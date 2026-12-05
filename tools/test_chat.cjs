// node tools/test_chat.cjs  — tests for the pure Chat panel helpers in chat_logic.js
const assert = require('assert');
require('vm').runInThisContext(require('fs').readFileSync(require('path').join(__dirname, '..', 'chat_logic.js'), 'utf8'));
const C = globalThis.TunicChat;

// ---- status mapping ----
const base = { signed_in: false, login: null, channel: null, connected: false, running: false, last_error: null, pending: null };
const view = (extra) => C.statusView('ok', Object.assign({}, base, extra));
assert.match(C.statusView('down').text, /live_bridge\.py/);
assert.match(C.statusView('old').text, /no Twitch chat/);
assert.strictEqual(C.statusView('ok', null).text, 'Checking…');
assert.deepStrictEqual([view({}).text, view({}).buttons], ['Not signed in', ['login']]);
assert.deepStrictEqual([view({ last_error: 'the code expired: sign in again' }).text, view({ last_error: 'x' }).kind],
  ['Error: the code expired: sign in again', 'bad']);
const signed = { signed_in: true, login: 'streamer', channel: 'streamer' };
assert.deepStrictEqual([view(signed).text, view(signed).buttons], ['Signed in, not connected', ['connect', 'logout']]);
assert.strictEqual(view(signed).who, 'Signed in as streamer · channel #streamer');
assert.strictEqual(view({ ...signed, running: true }).text, 'Connecting…');
assert.strictEqual(view({ ...signed, running: true, last_error: 'Twitch went quiet: reconnecting' }).kind, 'bad');
const on = view({ ...signed, running: true, connected: true });
assert.deepStrictEqual([on.text, on.kind, on.buttons], ['Connected', 'ok', ['disconnect', 'logout']]);
const url = 'https://www.twitch.tv/activate?device-code=ABCD-EFGH';
const wait = view({ pending: { user_code: 'ABCD-EFGH', verification_uri: url } });
assert.deepStrictEqual([wait.code, wait.buttons], [{ code: 'ABCD-EFGH', url }, ['cancel']]);
// signing in again must not offer "cancel", which would sign out
assert.ok(!view({ ...signed, pending: { user_code: 'A', verification_uri: url } }).buttons.includes('cancel'));
for (const bad of ['javascript:alert(1)', 'http://www.twitch.tv/activate', 'https://twitch.tv.evil.example/', undefined]) {
  assert.strictEqual(C.safeUrl(bad), null, String(bad));
}

// ---- config form <-> JSON ----
const config = { enabled: true, prefix: '!tunic', mode: 'per-tunic', default_tunic: 'zora', mods_only: false,
  reset_mods_only: true, user_cooldown: 30, global_cooldown: 5, max_per_minute: 20,
  allowed_tunics: ['kokiri', 'zora'], blocked_colors: ['000000'], min_luminance: 0, names: { hylia: '1e90ff' }, log_size: 50 };
const form = C.formFromConfig(config);
assert.deepStrictEqual(form.tunics, { kokiri: true, goron: false, zora: true });
assert.strictEqual(form.block_dark, false);
assert.deepStrictEqual(C.configFromForm(config, form), { config });          // round trip keeps everything
const edited = C.configFromForm(config, { ...form, prefix: ' !color ', mods_only: true, user_cooldown: '2.5',
  max_per_minute: '0', tunics: { kokiri: false, goron: true, zora: false }, block_dark: true }).config;
assert.deepStrictEqual([edited.prefix, edited.mods_only, edited.user_cooldown, edited.max_per_minute,
  edited.allowed_tunics, edited.min_luminance], ['!color', true, 2.5, 0, ['goron'], C.DARK]);
assert.deepStrictEqual([edited.mode, edited.names, edited.blocked_colors], ['per-tunic', { hylia: '1e90ff' }, ['000000']]);
// a hand-set darkness threshold survives
assert.strictEqual(C.configFromForm({ ...config, min_luminance: 0.3 }, { ...form, block_dark: true }).config.min_luminance, 0.3);
const bad = C.configFromForm(config, { ...form, prefix: 'two words', user_cooldown: '', global_cooldown: '-1', max_per_minute: '1.5' });
assert.strictEqual(bad.errors.length, 4);
assert.strictEqual(bad.config, undefined);

// ---- replies in chat ----
const old = view({ ...signed, running: true, connected: true, can_reply: false,
  reply_notice: 'Sign in again to let the bridge reply in chat', last_send_error: null });
assert.deepStrictEqual(old.reply, { text: 'Sign in again to let the bridge reply in chat', bad: true });
assert.deepStrictEqual([old.text, old.buttons], ['Connected', ['login', 'disconnect', 'logout']]);
assert.deepStrictEqual(view({ ...signed, can_reply: true }).reply, { text: 'The bridge can reply in chat.', bad: false });
assert.deepStrictEqual(view({ ...signed, can_reply: true, last_send_error: 'slow down' }).reply,
  { text: 'Last reply was not sent: slow down', bad: true });
assert.strictEqual(view({ can_reply: null }).reply, null);                    // signed out
assert.strictEqual(view(signed).reply, null);                                 // a bridge without replies
const replying = { ...config, reply_on_errors: true, reply_on_success: false, reply_kinds: ['cooldown', 'bad_color'],
  reply_user_cooldown: 30 };
const rf = C.formFromConfig(replying);
assert.deepStrictEqual([rf.reply_on_errors, rf.reply_on_success, rf.kinds.cooldown, rf.kinds.off], [true, false, true, false]);
assert.deepStrictEqual(C.configFromForm(replying, rf), { config: replying });
const changed = C.configFromForm(replying, { ...rf, reply_on_errors: false, reply_on_success: true,
  kinds: { ...rf.kinds, cooldown: false, off: true } }).config;
assert.deepStrictEqual([changed.reply_on_errors, changed.reply_on_success, changed.reply_kinds, changed.reply_user_cooldown],
  [false, true, ['bad_color', 'off'], 30]);
// the panel offers exactly the kinds the bridge knows
const py = require('fs').readFileSync(require('path').join(__dirname, '..', 'bridge', 'chat_rules.py'), 'utf8');
const known = py.match(/REFUSALS = \(([^)]*)\)/)[1].match(/\w+/g);
assert.deepStrictEqual(C.REPLY_KINDS.map(k => k[0]).sort(), known.sort());

// ---- recent requests ----
const entry = (e) => ({ time: 1, user: 'viewer', display_name: 'Viewer', text: '!tunic red', result: 'set', colors: {}, reason: '', ...e });
const rows = C.recentRows([
  entry({ colors: { kokiri: 'ff0000', goron: 'ff0000', zora: 'ff0000' } }),
  entry({ colors: { zora: '0000ff' } }),
  entry({ result: 'reset' }),
  entry({ result: 'rejected', reason: 'cooldown: wait 3 s' }),
  entry({ result: 'ignored', reason: 'no game is connected' })], 4);
assert.deepStrictEqual(rows.map(r => [r.outcome, r.ok]), [
  ['Refused: no game is connected', false], ['Refused: cooldown: wait 3 s', false],
  ['Applied: back to the game’s colors', true], ['Applied to zora', true]]);
assert.deepStrictEqual(rows[3].colors, ['#0000ff']);
assert.deepStrictEqual(C.describeEntry(entry({ colors: { kokiri: 'ff0000', goron: 'ff0000', zora: 'ff0000' } })),
  { who: 'Viewer', what: '!tunic red', outcome: 'Applied to all tunics', ok: true, colors: ['#ff0000'], time: 1 });

// ---- state diffing and following ----
const red = { kokiri: '#ff0000', goron: '#ff0000', zora: '#ff0000' };
assert.deepStrictEqual(C.stateChanges(null, red), {});                       // first look: only a baseline
assert.deepStrictEqual(C.stateChanges(red, { ...red, zora: '#FF0000' }), {});
assert.deepStrictEqual(C.stateChanges(red, { ...red, zora: '#0000ff' }), { zora: '#0000ff' });
assert.deepStrictEqual(C.stateChanges(red, {}), C.VANILLA);                  // SoH reset empties the state
assert.deepStrictEqual(C.stateChanges({}, {}), {});

const same = { mode: 'same', selected: null, ...red };
assert.strictEqual(C.followPicker(same, {}), null);
assert.strictEqual(C.followPicker(same, { zora: '#ff0000' }), null);
const blue = { kokiri: '#0000ff', goron: '#0000ff', zora: '#0000ff' };
assert.deepStrictEqual(C.followPicker(same, blue), { mode: 'same', selected: null, ...blue });
assert.deepStrictEqual(C.followPicker(same, { zora: '#0000ff' }),
  { mode: 'different', selected: 'zora', kokiri: '#ff0000', goron: '#ff0000', zora: '#0000ff' });
const diff = { mode: 'different', selected: 'goron', ...red };
assert.deepStrictEqual(C.followPicker(diff, blue), { mode: 'different', selected: 'goron', ...blue });

console.log('chat_logic: all tests passed');
