// node tools/test_picker_link.cjs  — the picker's live panel: the app download link, and the Azahar, Project64 and RetroArch targets.
// Runs live_ui.js (the page's "Live update" script) against a fake page and a fake fetch.
const assert = require('assert');
const fs = require('fs'), path = require('path'), vm = require('vm');
const html = ['index.html', 'apply_ui.js'].map((f) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8')).join('\n');   // markup + the code moved out of it
const script = fs.readFileSync(path.join(__dirname, '..', 'live_ui.js'), 'utf8');   // moved out of index.html (CSP: no inline script)
assert.ok(script, 'live update script');

const tag = html.match(/<p[^>]*id="liveGet"[^>]*>.*?<\/p>/)[0];
assert.ok(/ hidden>/.test(tag), 'hidden until needed');
assert.ok(tag.includes('href="https://github.com/tunic-tuner/tunic-tuner/releases/latest"'));

function page(reply, target) {
  const el = (extra) => Object.assign({ listeners: {}, addEventListener(n, f) { this.listeners[n] = f; } }, extra);
  const els = {
    liveOn: el({ checked: false }), liveStatus: el(), liveUrl: el({ value: 'http://127.0.0.1:8814' }),
    liveTarget: el({ value: target }), liveGet: el({ hidden: true }), liveRestore: el(),
  };
  const state = { reply, posts: [], refuse: null };   // refuse: the bridge's 501 message
  vm.runInNewContext(script, {
    window: { TunicExport: { tunicHexes: () => ({}) }, tunicColors: el() },
    document: { getElementById: (id) => els[id] },
    localStorage: { getItem: () => null, setItem() {} },
    fetch: async (url, opts) => {
      if (url.endsWith('/state')) throw new TypeError('not under test');
      if (!state.reply) throw new TypeError('Failed to fetch');
      if (opts && opts.method === 'POST') {
        state.posts.push(url.replace('http://127.0.0.1:8814', ''));
        if (state.refuse) return { ok: false, status: 501, json: async () => ({ error: state.refuse }) };
      }
      return { ok: true, status: 200, json: async () => state.reply };
    },
    // keep the status poll's timer, not the color follower's
    setTimeout: (f) => { if (f.name === 'poll') state.next = f; return 1; }, clearTimeout() {},
  });
  const settle = () => new Promise((r) => setTimeout(r, 5));
  return {
    els, state,
    async tick(on) { els.liveOn.checked = on; els.liveOn.listeners.change(); await settle(); },
    async poll() { state.next(); await settle(); },
    async restore() { els.liveRestore.listeners.click(); await settle(); },
  };
}

(async () => {
  for (const target of ['soh', 'retroarch', 'pj64', 'azahar']) {
    const p = page(null, target);
    await p.tick(true);
    assert.strictEqual(p.els.liveStatus.textContent, 'Bridge not found (start the Tunic Bridge app)');
    assert.strictEqual(p.els.liveGet.hidden, false, 'shown with no bridge');
    p.state.reply = { bridge: true, sail: true, soh: false, retroarch: false };   // bridge there, game not
    await p.poll();
    assert.strictEqual(p.els.liveGet.hidden, true, 'hidden once the bridge answers');
    p.state.reply = null;
    await p.poll();
    assert.strictEqual(p.els.liveGet.hidden, false);
    await p.tick(false);
    assert.strictEqual(p.els.liveGet.hidden, true, 'hidden when Live is off');
  }
  const ok = page({ bridge: true, sail: true, soh: true, retroarch: true }, 'soh');
  await ok.tick(true);
  assert.strictEqual(ok.els.liveGet.hidden, true);
  console.log('ok: picker download link');
  await azahar();
  console.log('ok: picker Azahar target');
  await pj64();
  console.log('ok: picker Project64 target');
  await retroarch();
  console.log('ok: picker RetroArch status');
})().catch((e) => { console.error(e); process.exit(1); });

async function pj64() {
  assert.ok(html.includes('<option value="pj64">Project64</option>'));
  assert.ok(/n64:\['soh','ra','pj64',/.test(html), 'the N64 version offers Project64');
  assert.ok(!/'3ds':\[[^\]]*'pj64'/.test(html), 'the 3DS version does not');
  const p = page({ bridge: true, pj64: false, retroarch: true }, 'pj64');
  const status = () => p.els.liveStatus.textContent;
  await p.tick(true);
  assert.strictEqual(status(), 'Project64 not found (in 4.x: Debugger > Scripts, run tunic-bridge.js)');
  assert.deepStrictEqual(p.state.posts, [], 'nothing sent with no Project64');
  p.state.reply = { bridge: true, pj64: true };
  await p.poll();
  assert.strictEqual(status(), 'Connected to Project64');
  assert.strictEqual(p.els.liveStatus.className, 'ok');
  await p.poll();
  assert.deepStrictEqual(p.state.posts, ['/colors?target=pj64'], 'sent once');
  p.state.reply = { bridge: true };
  await p.poll();
  assert.strictEqual(status(), 'This bridge has no Project64 support (update it)');

  // unticking Live restores, and so does the button
  p.state.reply = { bridge: true, pj64: true };
  p.state.posts.length = 0;
  await p.tick(false);
  assert.deepStrictEqual(p.state.posts, ['/restore?target=pj64']);
  await p.tick(true);
  p.state.posts.length = 0;
  await p.restore();
  assert.strictEqual(p.els.liveOn.checked, false);
  assert.deepStrictEqual(p.state.posts, ['/restore?target=pj64']);
  assert.strictEqual(status(), "Off. The game's own colors are back");

  // switching game while Live is on restores the one being left
  const change = async (to) => { p.els.liveTarget.value = to; p.els.liveTarget.listeners.change(); await new Promise((r) => setTimeout(r, 5)); };
  await p.tick(true);
  p.state.posts.length = 0;
  await change('retroarch');
  assert.ok(p.state.posts.includes('/restore?target=pj64'), p.state.posts.join());
  p.state.posts.length = 0;
  await change('pj64');
  assert.ok(!p.state.posts.some((u) => u.startsWith('/restore')), 'RetroArch has nothing to restore');
}

async function azahar() {
  assert.ok(html.includes('<option value="azahar">Azahar (3DS)</option>'));
  assert.ok(/'3ds':\['azahar',/.test(html), 'the 3DS version offers Azahar first');
  const game = (state, message) => ({ bridge: true, azahar: state !== null, azahar_game: state && { state, message } });
  const p = page(game(null), 'azahar');
  const status = () => p.els.liveStatus.textContent;
  await p.tick(true);
  assert.strictEqual(status(), 'Azahar: game not found (RPC server on? game running?)');
  assert.deepStrictEqual(p.state.posts, [], 'nothing sent with no Azahar');
  p.state.reply = game('unsupported', 'Only the Europe version is supported');
  await p.poll();
  assert.strictEqual(status(), 'Azahar: unsupported version. Only the Europe version is supported');
  assert.deepStrictEqual(p.state.posts, []);
  p.state.reply = game('waiting');
  await p.poll();
  assert.strictEqual(status(), 'Azahar: waiting for Link (load a save)');
  assert.deepStrictEqual(p.state.posts, ['/colors?target=azahar'], 'the bridge paints once Link is there');
  p.state.reply = game('ready');
  await p.poll();
  assert.strictEqual(status(), 'Azahar: connected');
  assert.strictEqual(p.els.liveStatus.className, 'ok');
  assert.strictEqual(p.state.posts.length, 1, 'same color is not sent twice');
  p.state.reply = { bridge: true };
  await p.poll();
  assert.strictEqual(status(), 'This bridge has no Azahar support (update it)');

  // a 501 shows the bridge's own message, and the next poll doesn't cover it with "connected"
  p.state.reply = game('ready');
  p.state.refuse = 'Only the Europe version of Ocarina of Time 3D is supported';
  await p.poll();
  assert.strictEqual(status(), p.state.refuse);
  await p.poll();
  assert.strictEqual(status(), p.state.refuse);
  p.state.refuse = null;
  await p.poll();   // sends again and it works
  await p.poll();
  assert.strictEqual(status(), 'Azahar: connected');

  // unticking Live restores
  p.state.posts.length = 0;
  await p.tick(false);
  assert.deepStrictEqual(p.state.posts, ['/restore?target=azahar']);

  // the button turns Live off and restores
  await p.tick(true);
  p.state.posts.length = 0;
  await p.restore();
  assert.strictEqual(p.els.liveOn.checked, false);
  assert.deepStrictEqual(p.state.posts, ['/restore?target=azahar']);
  assert.strictEqual(status(), "Off. The game's own colors are back");
  p.state.refuse = 'Only the Europe version';
  await p.restore();
  assert.strictEqual(status(), 'Only the Europe version');
  p.state.reply = null;
  await p.restore();
  assert.strictEqual(status(), 'Bridge not found (start the Tunic Bridge app)');

  // RetroArch has nothing to restore
  const ra = page({ bridge: true, retroarch: true }, 'retroarch');
  await ra.tick(true);
  ra.state.posts.length = 0;
  await ra.tick(false);
  assert.deepStrictEqual(ra.state.posts, []);
}

async function retroarch() {
  const game = (state, message) => ({ bridge: true, retroarch: true, retroarch_game: { state, message } });
  const unsupported = 'unsupported game version: PAL 1.0, whose tunic color address is not known.';
  const p = page(game('unsupported', unsupported), 'retroarch');
  const status = () => p.els.liveStatus.textContent;
  await p.tick(true);
  assert.strictEqual(status(), 'RetroArch: ' + unsupported);
  assert.strictEqual(p.els.liveStatus.className, 'bad');
  assert.deepStrictEqual(p.state.posts, [], 'nothing sent to an unsupported game');
  p.state.reply = game('waiting');
  await p.poll();
  assert.strictEqual(status(), 'RetroArch connected, no game yet (start Ocarina of Time)');
  assert.deepStrictEqual(p.state.posts, []);
  p.state.reply = game('ready', 'Ocarina of Time NTSC 1.2');
  await p.poll();
  assert.strictEqual(status(), 'RetroArch connected: OoT NTSC 1.2');
  assert.strictEqual(p.els.liveStatus.className, 'ok');
  assert.deepStrictEqual(p.state.posts, ['/colors?target=retroarch']);
  p.state.reply = { bridge: true, retroarch: true };   // an older bridge
  await p.poll();
  assert.strictEqual(status(), 'Connected');
  p.state.reply = { bridge: true, retroarch: false };
  await p.poll();
  assert.strictEqual(status(), 'RetroArch not found (network commands on? game running?)');
}
