// node tools/test_picker_link.cjs  — the picker shows the app download link only when no bridge answers.
// Runs index.html's own "Live update" script against a fake page and a fake fetch.
const assert = require('assert');
const fs = require('fs'), path = require('path'), vm = require('vm');
const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]).find((s) => s.includes('Live update:'));
assert.ok(script, 'live update script');

const tag = html.match(/<p[^>]*id="liveGet"[^>]*>.*?<\/p>/)[0];
assert.ok(/ hidden>/.test(tag), 'hidden until needed');
assert.ok(tag.includes('href="https://github.com/tjx62/tunic-picker/releases/latest"'));

function page(reply, target) {
  const el = (extra) => Object.assign({ listeners: {}, addEventListener(n, f) { this.listeners[n] = f; } }, extra);
  const els = {
    liveOn: el({ checked: false }), liveStatus: el(), liveUrl: el({ value: 'http://127.0.0.1:8814' }),
    liveTarget: el({ value: target }), liveGet: el({ hidden: true }),
  };
  const state = { reply };
  vm.runInNewContext(script, {
    window: { TunicExport: { tunicHexes: () => ({}) }, tunicColors: el() },
    document: { getElementById: (id) => els[id] },
    localStorage: { getItem: () => null, setItem() {} },
    fetch: async (url) => {
      if (url.endsWith('/state')) throw new TypeError('not under test');
      if (!state.reply) throw new TypeError('Failed to fetch');
      return { ok: true, json: async () => state.reply };
    },
    // keep the status poll's timer, not the color follower's
    setTimeout: (f) => { if (f.name === 'poll') state.next = f; return 1; }, clearTimeout() {},
  });
  const settle = () => new Promise((r) => setImmediate(r));
  return {
    els, state,
    async tick(on) { els.liveOn.checked = on; els.liveOn.listeners.change(); await settle(); },
    async poll() { state.next(); await settle(); },
  };
}

(async () => {
  for (const target of ['soh', 'retroarch']) {
    const p = page(null, target);
    await p.tick(true);
    assert.strictEqual(p.els.liveStatus.textContent, 'Bridge not found (start tools/live_bridge.py)');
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
})().catch((e) => { console.error(e); process.exit(1); });
