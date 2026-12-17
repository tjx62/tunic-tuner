// node tools/test_chat.cjs  — tests for the pure Chat panel helpers in chat_logic.js
const assert = require('assert');
require('vm').runInThisContext(require('fs').readFileSync(require('path').join(__dirname, '..', 'chat_logic.js'), 'utf8'));
const C = globalThis.TunicChat;

// ---- status mapping ----
const base = { signed_in: false, login: null, channel: null, connected: false, running: false, last_error: null, pending: null };
const view = (extra) => C.statusView('ok', Object.assign({}, base, extra));
assert.match(C.statusView('down').text, /Tunic Bridge app/);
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
assert.deepStrictEqual(C.applyFields(config, form, C.FIELDS), config);        // round trip keeps everything
const edited = C.applyFields(config, { ...form, prefix: ' !color ', mods_only: true, user_cooldown: '2.5',
  max_per_minute: '0', tunics: { kokiri: false, goron: true, zora: false }, block_dark: true }, C.FIELDS);
assert.deepStrictEqual([edited.prefix, edited.mods_only, edited.user_cooldown, edited.max_per_minute,
  edited.allowed_tunics, edited.min_luminance], ['!color', true, 2.5, 0, ['goron'], C.DARK]);
assert.deepStrictEqual([edited.mode, edited.names, edited.blocked_colors], ['per-tunic', { hylia: '1e90ff' }, ['000000']]);
// a hand-set darkness threshold survives
assert.strictEqual(C.applyFields({ ...config, min_luminance: 0.3 }, { ...form, block_dark: true }, ['block_dark']).min_luminance, 0.3);
// only the named fields change
assert.deepStrictEqual(C.applyFields(config, { ...form, mods_only: true, prefix: '!x' }, ['mods_only']), { ...config, mods_only: true });
// a bridge without replies is never sent reply settings
assert.deepStrictEqual(C.applyFields(config, { ...form, reply_on_success: true }, ['reply_on_success', 'kinds']), config);
const bad = { ...form, prefix: 'two words', user_cooldown: '', global_cooldown: '-1', max_per_minute: '1.5' };
for (const f of ['prefix', 'user_cooldown', 'global_cooldown', 'max_per_minute']) {
  assert.ok(C.fieldError(bad, f), f);
  assert.strictEqual(C.fieldError(form, f), null, f);
}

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
assert.deepStrictEqual(C.applyFields(replying, rf, C.FIELDS), replying);
const changed = C.applyFields(replying, { ...rf, reply_on_errors: false, reply_on_success: true,
  kinds: { ...rf.kinds, cooldown: false, off: true } }, C.FIELDS);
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
  { who: 'Viewer', source: 'Chat', what: '!tunic red', outcome: 'Applied to all tunics', ok: true, colors: ['#ff0000'], time: 1 });

assert.deepStrictEqual([C.describeEntry(entry({ reply: 'sent' })).outcome.split(' · ')[1],
  C.describeEntry(entry({ reply: 'skipped: viewer limit' })).outcome.split(' · ')[1]], ['Reply sent', 'No reply (viewer limit)']);

assert.deepStrictEqual([{ source: 'chat' }, { source: 'redemption', reward: 'Change tunic color' },
  { source: 'bits', bits: 500 }].map((e) => C.describeEntry(entry(e)).source),
  ['Chat', 'Channel points: Change tunic color', 'Bits: 500']);

// ---- StreamElements tips ----
const tipped = { ...config, tips_enabled: false, tips_min: 5 };
const tf = C.formFromConfig(tipped);
assert.deepStrictEqual(C.applyFields(tipped, tf, C.FIELDS), tipped);
const tipsOn = C.applyFields(tipped, { ...tf, tips_enabled: true, tips_min: ' 2.5 ' }, C.FIELDS);
assert.deepStrictEqual([tipsOn.tips_enabled, tipsOn.tips_min], [true, 2.5]);
assert.deepStrictEqual(C.applyFields(config, { ...tf, tips_enabled: true }, C.FIELDS), config);   // an older bridge
for (const v of ['', '0', '-1', 'x']) assert.ok(C.fieldError({ ...tf, tips_min: v }, 'tips_min'), v);
assert.strictEqual(C.fieldError({ ...tf, tips_min: '0.5' }, 'tips_min'), null);
const tipView = (tips, extra) => C.statusView('ok', { signed_in: true, running: true, tips_enabled: true,
  tips: { has_token: true, running: false, connected: false, last_error: null, ...tips }, ...extra }).tips;
assert.match(tipView({ has_token: false }).text, /settings of the Tunic Bridge app/);
assert.match(tipView({ has_token: false }).text, /--streamelements-login/);
assert.deepStrictEqual(tipView({ running: true, connected: true }), { text: 'Listening for StreamElements tips.', bad: false });
assert.deepStrictEqual(tipView({ last_error: 'refused' }), { text: 'Not listening for tips: refused', bad: true });
assert.match(tipView({ running: true }).text, /Connecting/);
assert.match(tipView({}, { running: false }).text, /Press Connect/);
assert.strictEqual(tipView({}, { tips_enabled: false }), null);
assert.strictEqual(tipView({}, { signed_in: false }), null);
assert.strictEqual(C.describeEntry({ source: 'tip', amount: 10, currency: 'USD', user: 'a', text: '!tunic red', result: 'set', colors: {} }).source,
  'Tip: 10 USD');

// ---- channel points and bits ----
const points = { ...config, redemptions_enabled: false, redemption_rewards: ['Change tunic color', 'abc-123'],
  bits_enabled: false, bits_min: 100 };
const pf = C.formFromConfig(points);
assert.strictEqual(pf.redemption_rewards, 'Change tunic color\nabc-123');
assert.deepStrictEqual(C.applyFields(points, pf, C.FIELDS), points);
const on2 = C.applyFields(points, { ...pf, redemptions_enabled: true, redemption_rewards: ' Red, Blue tunic ,\r\n\nid-1,',
  bits_enabled: true, bits_min: ' 50 ' }, C.FIELDS);
assert.deepStrictEqual([on2.redemptions_enabled, on2.redemption_rewards, on2.bits_enabled, on2.bits_min],
  [true, ['Red', 'Blue tunic', 'id-1'], true, 50]);
// a bridge without them is never sent them
assert.deepStrictEqual(C.applyFields(config, { ...pf, bits_enabled: true }, C.FIELDS), config);
for (const v of ['', '0', '-1', '1.5', 'x']) assert.ok(C.fieldError({ ...pf, bits_min: v }, 'bits_min'), v);
assert.strictEqual(C.fieldError({ ...pf, bits_min: '1' }, 'bits_min'), null);

const REDEEM = 'channel.channel_points_custom_reward_redemption.add';
const live = { ...signed, running: true, connected: true, can_reply: true, redemptions_enabled: true, bits_enabled: true };
const es = (e) => ({ running: true, connected: true, last_error: null, notice: null,
  subscriptions: [{ type: REDEEM, status: 'enabled' }, { type: 'channel.cheer', status: 'enabled' }], ...e });
const ev = (e, extra) => view({ ...live, eventsub: es(e), ...extra }).events;
assert.deepStrictEqual(ev({}), { text: 'Listening for channel points and bits.', bad: false });
assert.deepStrictEqual(ev({}, { bits_enabled: false }), { text: 'Listening for channel points.', bad: false });
assert.strictEqual(ev({}, { bits_enabled: false, redemptions_enabled: false }), null);
assert.strictEqual(view(signed).events, null);                                // an older bridge
assert.strictEqual(view({ eventsub: es({}), bits_enabled: true }).events, null);   // signed out
// a missing permission: said clearly, with a button to sign in again
const scope = view({ ...live, eventsub: es({ notice: 'Sign in again to enable bits',
  subscriptions: [{ type: REDEEM, status: 'enabled' }, { type: 'channel.cheer', status: 'needs_sign_in' }] }) });
assert.deepStrictEqual(scope.events, { text: 'Sign in again to enable bits. Listening for channel points.', bad: true });
assert.deepStrictEqual(scope.buttons, ['login', 'disconnect', 'logout']);
assert.deepStrictEqual(view({ ...live, can_reply: false, eventsub: es({ notice: 'Sign in again to enable bits' }) }).buttons,
  ['login', 'disconnect', 'logout']);                                         // one button, not two
const off = { connected: false, subscriptions: [] };
assert.deepStrictEqual(ev({ ...off }), { text: 'Connecting to channel points and bits…', bad: false });
assert.deepStrictEqual(ev({ ...off, last_error: 'Twitch went quiet' }),
  { text: 'Not listening for channel points and bits: Twitch went quiet', bad: true });
assert.deepStrictEqual(ev({ ...off, running: false }, { running: false, connected: false }),
  { text: 'Not listening for channel points and bits until you press Connect.', bad: false });
assert.deepStrictEqual(ev({ subscriptions: [{ type: REDEEM, status: 'enabled' }, { type: 'channel.cheer', status: 'refused' }],
  last_error: 'bits: refused' }), { text: 'Listening for channel points. Not listening for bits: bits: refused', bad: true });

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

// ---- autosave ----
function rig(start) {
  const r = { form: C.formFromConfig(replying), stored: { ...replying, ...start }, puts: [], states: [], timers: [], fail: null, hold: null };
  r.saver = C.autosave({
    read: () => ({ ...r.form }),
    load: () => Promise.resolve({ ...r.stored }),
    save: (c) => {
      r.puts.push(c);
      const answer = () => { if (r.fail) throw r.fail; r.stored = c; return c; };
      return (r.hold ? new Promise((done) => { r.release = done; }) : Promise.resolve()).then(answer);
    },
    state: (f, kind, message) => r.states.push([f, kind, message].filter(Boolean).join(' ')),
    saved: () => {},
    setTimeout: (fn, ms) => { const t = { fn, ms }; r.timers.push(t); return t; },
    clearTimeout: (t) => { r.timers = r.timers.filter((x) => x !== t); },
  });
  r.type = (field, value) => { r.form[field] = value; r.saver.edit(field, false); };
  r.click = (field, value) => { r.form[field] = value; r.saver.edit(field, true); };
  r.elapse = () => r.timers.splice(0).forEach((t) => t.fn());
  return r;
}
const settle = () => new Promise((done) => setImmediate(done));
const fail = (message, status) => Object.assign(new Error(message), { status });

(async () => {
  let r = rig();                                                 // typing: one save, after the pause
  r.type('prefix', '!c'); r.type('prefix', '!color');
  await settle();
  assert.deepStrictEqual([r.puts.length, r.timers.length, r.timers[0].ms], [0, 1, 500]);
  r.elapse(); await settle();
  assert.deepStrictEqual([r.puts.length, r.stored.prefix, r.saver.isDirty('prefix')], [1, '!color', false]);
  assert.deepStrictEqual(r.states.slice(-2), ['prefix saving', 'prefix saved']);

  r = rig();                                                     // blur / Enter doesn't wait; checkboxes neither
  r.type('user_cooldown', '12'); r.saver.commit('user_cooldown'); await settle();
  r.saver.commit('user_cooldown'); r.click('mods_only', true); await settle();
  assert.deepStrictEqual([r.puts.length, r.timers.length, r.stored.user_cooldown, r.stored.mods_only], [2, 0, 12, true]);

  r = rig();                                                     // invalid: shown, not sent, others still save
  r.type('global_cooldown', '-1'); r.elapse(); await settle();
  assert.deepStrictEqual([r.puts.length, r.saver.isDirty('global_cooldown')], [0, true]);
  assert.strictEqual(r.states.at(-1), 'global_cooldown error Must be a number, 0 or more.');
  r.click('mods_only', true); await settle();
  assert.deepStrictEqual([r.stored.global_cooldown, r.stored.mods_only], [replying.global_cooldown, true]);
  r.type('global_cooldown', '8'); r.elapse(); await settle();
  assert.deepStrictEqual([r.stored.global_cooldown, r.saver.isDirty('global_cooldown')], [8, false]);

  r = rig(); r.hold = true;                                      // edits during a save go in the next one
  r.click('mods_only', true); await settle();
  r.click('mods_only', false); r.click('block_dark', true); await settle();
  assert.deepStrictEqual([r.puts.length, r.saver.busy()], [1, true]);
  r.hold = false; r.release(); await settle(); await settle();
  assert.deepStrictEqual([r.puts.length, r.stored.mods_only, r.stored.min_luminance, r.saver.busy()], [2, false, C.DARK, false]);

  r = rig(); r.fail = fail('prefix must be one word', 400);      // the bridge says no: shown, not retried
  r.type('prefix', '!x'); r.elapse(); await settle();
  assert.strictEqual(r.states.at(-1), 'prefix error Not saved: prefix must be one word');
  r.saver.retry(); await settle();
  assert.deepStrictEqual([r.puts.length, r.stored.prefix, r.saver.isDirty('prefix')], [1, '!tunic', true]);

  r = rig(); r.fail = fail('bridge not found', 0);               // no answer: kept, and sent when it's back
  r.click('mods_only', true); await settle();
  assert.strictEqual(r.states.at(-1), 'mods_only error Not saved: bridge not found');
  r.fail = null; r.saver.retry(); await settle();
  assert.deepStrictEqual([r.stored.mods_only, r.saver.isDirty('mods_only')], [true, false]);

  r = rig(); r.type('prefix', '!z'); r.saver.stop(); r.elapse(); await settle();   // panel restarted
  assert.strictEqual(r.puts.length, 0);
  console.log('chat_logic: all tests passed');
})().catch((e) => { console.error(e); process.exit(1); });

// ---- hype train settings, status line and preview rainbow ----
{
  const hc = { ...config, hype_train_rainbow: true, hype_train_speed: 0.2, hype_train_offset: 0, hype_train_during: 'after' };
  const hf = C.formFromConfig(hc);
  assert.deepStrictEqual([hf.hype_train_rainbow, hf.hype_train_speed, hf.hype_train_offset, hf.hype_train_during], [true, '0.2', '0', 'after']);
  const out = C.applyFields(hc, { ...hf, hype_train_rainbow: false, hype_train_speed: ' 0.5 ', hype_train_offset: '120', hype_train_during: 'ignore' }, C.FIELDS);
  assert.deepStrictEqual([out.hype_train_rainbow, out.hype_train_speed, out.hype_train_offset, out.hype_train_during], [false, 0.5, 120, 'ignore']);
  assert.strictEqual(C.applyFields(hc, { ...hf, hype_train_during: 'x' }, ['hype_train_during']).hype_train_during, 'after');
  // an older bridge does not get settings it doesn't know
  assert.ok(!('hype_train_speed' in C.applyFields(config, { ...hf, hype_train_speed: '0.5' }, ['hype_train_speed'])));
  for (const v of ['', 'x', '0.01', '2']) assert.ok(C.fieldError({ ...hf, hype_train_speed: v }, 'hype_train_speed'), v);
  for (const v of ['0.05', '1.5', '1']) assert.strictEqual(C.fieldError({ ...hf, hype_train_speed: v }, 'hype_train_speed'), null, v);
  for (const v of ['-1', '361', '']) assert.ok(C.fieldError({ ...hf, hype_train_offset: v }, 'hype_train_offset'), v);
  assert.strictEqual(C.fieldError({ ...hf, hype_train_offset: '360' }, 'hype_train_offset'), null);

  const hv = (r, t, extra) => C.hypeView({ hype_rainbow: r, hype_train: t || { active: false }, ...extra });
  assert.strictEqual(C.hypeView({}).show, false);
  assert.deepStrictEqual([hv({ running: false }).kind, hv({ running: false }).test], ['off', true]);
  assert.deepStrictEqual([hv({ running: true, test: false, level: 3 }).text, hv({ running: true, test: false, level: 3 }).test], ['Hype train rainbow running · level 3', false]);
  assert.deepStrictEqual([hv({ running: true, test: true, level: 2 }).kind, hv({ running: true, test: true }).test], ['test', true]);
  assert.strictEqual(hv({ running: false }, { active: true, level: 4 }).kind, 'wait');

  assert.strictEqual(C.hueHex(0), '#ff0000');
  assert.strictEqual(C.hueHex(120), '#00ff00');
  assert.strictEqual(C.hueHex(240), '#0000ff');
  assert.strictEqual(C.hueHex(-120), '#0000ff');
  assert.strictEqual(C.hueHex(60), '#ffff00');
  assert.strictEqual(C.hueHex(360), '#ff0000');
  // 0.25 cycles a second for one second = 90 degrees
  assert.strictEqual(C.rainbowHex({ running: true, hue: 30, speed: 0.25 }, 1000, 2000), C.hueHex(120));
  assert.strictEqual(C.rainbowHex({ running: true, hue: 0, speed: 1 }, 1000, 1000), '#ff0000');
  assert.strictEqual(C.rainbowHex({ running: false, hue: 0, speed: 1 }, 0, 0), null);
  assert.strictEqual(C.rainbowHex(null, 0, 0), null);
  // a stale sample stops moving after 5 s
  assert.strictEqual(C.rainbowHex({ running: true, hue: 0, speed: 0.05 }, 0, 5000), C.rainbowHex({ running: true, hue: 0, speed: 0.05 }, 0, 99000));
}
