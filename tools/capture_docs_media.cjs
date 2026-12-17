/* Regenerates the screenshots and GIFs in docs/images/.

     npm i --no-save playwright   (or set NODE_PATH to an install; CHROME=/path/to/chrome to use your own)
     node tools/capture_docs_media.cjs [name ...]     # names: hero versions recolor orbit focus live chat app

   Needs ffmpeg. Everything is served from the repo through request interception, and the bridge's answers
   are made up here, so no server, game, Twitch account or port is used. */
'use strict';
const fs = require('fs'), path = require('path'), os = require('os'), { execFileSync } = require('child_process');
const { chromium } = require('playwright');

const ROOT = path.dirname(__dirname), OUT = path.join(ROOT, 'docs', 'images');
const PICKER = 'http://localhost:8899', BRIDGE = 'http://127.0.0.1:8814';
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.glb': 'model/gltf-binary' };
const DITHER = process.env.GIF_DITHER || 'sierra2_4a';   // error diffusion with a full 255-color palette keeps the hue wheel smooth (a palette per frame looks the same but is ~7x bigger)
const only = process.argv.slice(2);
const want = (n) => !only.length || only.includes(n);

/* ---------- made-up bridge ---------- */
const now = Math.floor(Date.now() / 1000);
const CONFIG = {
  enabled: true, prefix: '!tunic', mode: 'same', default_tunic: 'kokiri', mods_only: false, reset_mods_only: true,
  user_cooldown: 30, global_cooldown: 5, max_per_minute: 20, allowed_tunics: ['kokiri', 'goron', 'zora'],
  blocked_colors: [], min_luminance: 0, names: {}, log_size: 50, reply_on_errors: true, reply_on_success: false,
  reply_kinds: ['usage', 'bad_color', 'tunic_not_allowed', 'color_blocked', 'color_too_dark', 'mods_only', 'cooldown', 'global_cooldown', 'rate_limit', 'off', 'no_game'],
  reply_user_cooldown: 30, reply_refusal_cooldown: 10, redemptions_enabled: true, redemption_rewards: ['Change tunic color'],
  bits_enabled: true, bits_min: 100, tips_enabled: false, tips_min: 5, hype_train_enabled: true,
  hype_train_rainbow: true, hype_train_speed: 0.2, hype_train_offset: 0, hype_train_during: 'after'
};
const all = (hex) => ({ kokiri: hex, goron: hex, zora: hex });
const RECENT = [
  { user: 'example_viewer', display_name: 'ExampleViewer', source: 'chat', text: '!tunic purple', result: 'set', colors: all('800080'), time: now - 240 },
  { user: 'demo_fan', display_name: 'DemoFan', source: 'redemption', reward: 'Change tunic color', text: 'zora blue', result: 'set', colors: { zora: '2762c4' }, time: now - 130 },
  { user: 'test_cheerer', display_name: 'TestCheerer', source: 'bits', bits: 100, text: 'gold', result: 'set', colors: all('ffd700'), time: now - 40 }
];
const TWITCH = {
  signed_in: true, login: 'demo_streamer', channel: 'demo_streamer', connected: true, running: true, can_reply: true,
  reply_notice: null, last_send_error: null, last_error: null, pending: null, missing_scopes: [],
  redemptions_enabled: true, bits_enabled: true, tips_enabled: false,
  tips: { has_token: false, running: false, connected: false, last_error: null },
  eventsub: { running: true, connected: true, last_error: null, notice: null, subscriptions: [
    { type: 'channel.channel_points_custom_reward_redemption.add', status: 'enabled' }, { type: 'channel.cheer', status: 'enabled' }] },
  hype_train_enabled: true, hype_train: { active: false }, hype_rainbow: { running: false, test: false }
};
const STATUS = { bridge: true, retroarch: true, soh: false, azahar: false, pj64: false, sail: true, info: '',
  retroarch_game: { state: 'ready', version: 'ntsc-1.2', message: 'Ocarina of Time NTSC-U 1.2' } };

function mockBridge(url) {
  const p = url.pathname;
  if (p === '/status') return STATUS;
  if (p === '/state') return { target: null, colors: {} };
  if (p === '/twitch/status') return TWITCH;
  if (p === '/chat/config') return CONFIG;
  if (p === '/chat/recent') return { recent: RECENT };
  return { ok: true };
}

/* the Tunic Bridge app's settings page and its routes */
function mockApp(url) {
  const p = url.pathname;
  const file = { '/': 'index.html', '/style.css': 'style.css', '/logic.js': 'logic.js', '/page.js': 'page.js' }[p];
  if (file) return { path: path.join(ROOT, 'app', 'ui', file), contentType: TYPES[path.extname(file)] };
  const settings = { game_target: 'retroarch', http_port: 8814, sail_port: 43384, retroarch: '127.0.0.1:55355', azahar: '127.0.0.1:45987', start_with_os: false };
  const version = fs.readFileSync(path.join(ROOT, 'app', 'version.py'), 'utf8').match(/['"]([\d.]+)['"]/)[1];
  if (p === '/settings') return { json: { settings, defaults: settings, restart_required: false, autostart: { supported: true, label: 'Start with Windows' } } };
  if (p === '/update') return { json: { current: version, latest: version, available: false, url: null } };
  if (p === '/log') return { json: { link: { origin: 'http://localhost:8813', seen_ago: 1 }, lines: [
    { time: '19:02:11', text: 'Tunic Bridge started on http://127.0.0.1:8814' },
    { time: '19:02:14', text: 'Picker page connected from http://localhost:8813' },
    { time: '19:02:20', text: 'RetroArch: Ocarina of Time NTSC-U 1.2' }] } };
  return { json: STATUS };
}

/* ---------- helpers ---------- */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let browser, tmp;

async function open(url, { width = 1280, height = 800 } = {}) {
  const context = await browser.newContext({ viewport: { width, height }, reducedMotion: 'reduce', deviceScaleFactor: 1 });
  await context.route('**/*', async (route) => {
    const u = new URL(route.request().url());
    const headers = { 'Access-Control-Allow-Origin': PICKER, 'Access-Control-Allow-Methods': 'GET, POST, PUT', 'Access-Control-Allow-Headers': 'Content-Type' };
    if (u.origin === BRIDGE) return route.fulfill({ headers, json: mockBridge(u) });
    if (u.port === '8898') return route.fulfill(mockApp(u));
    if (u.origin === PICKER) {
      const file = path.join(ROOT, path.normalize(decodeURIComponent(u.pathname)));
      if (file.startsWith(ROOT + path.sep) && fs.existsSync(file)) return route.fulfill({ path: file, contentType: TYPES[path.extname(file)] });
      return route.fulfill({ status: 404 });
    }
    return route.abort();   // nothing leaves the machine
  });
  const page = await context.newPage();
  page.on('pageerror', (e) => console.error('page error:', e.message));
  await page.goto(url);
  return page;
}

/* the color goes in through the hex field: the picker's own start color would replace a ?hex= one */
async function picker(hex, query = '', size) {
  const page = await open(PICKER + '/index.html?mode=3d&' + query, size);
  await page.waitForFunction('window.__tunic3dReady', null, { timeout: 120000 });
  await page.fill('#hex', hex);
  await page.locator('#hex').blur();
  await sleep(1500);
  return page;
}

/* The box around the elements matched by the selectors, padded, in page coordinates. */
async function box(page, selectors, pad = 0) {
  const boxes = [];
  for (const s of selectors) boxes.push(await page.locator(s).first().evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height };
  }));
  const x = Math.max(0, Math.min(...boxes.map((b) => b.x)) - pad), y = Math.max(0, Math.min(...boxes.map((b) => b.y)) - pad);
  return { x, y, width: Math.max(...boxes.map((b) => b.x + b.w)) + pad - x, height: Math.max(...boxes.map((b) => b.y + b.h)) + pad - y };
}

/* a PNG cut down to a 256 colour palette: much smaller, no visible difference */
function still(page, name, clip) {
  const raw = path.join(tmp, name);
  return page.screenshot({ path: raw, clip, fullPage: true }).then(() => quantize(raw, path.join(OUT, name)));
}
function quantize(from, to) {
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', from, '-vf', 'split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=new=1:dither=sierra2_4a', to]);
}

/* Records a GIF one screenshot per step, so its timing does not depend on how fast this machine draws. */
function recorder(page, name, clip, { fps = 10, width = 800 } = {}) {
  const dir = fs.mkdtempSync(path.join(tmp, name + '-'));
  let n = 0;
  return {
    async shot(times = 1) {
      const file = path.join(dir, 'f' + String(n++).padStart(4, '0') + '.png');
      await page.screenshot({ path: file, clip, fullPage: true });
      for (let i = 1; i < times; i++) fs.copyFileSync(file, path.join(dir, 'f' + String(n++).padStart(4, '0') + '.png'));
    },
    save() {
      execFileSync('ffmpeg', ['-v', 'error', '-y', '-framerate', String(fps), '-i', path.join(dir, 'f%04d.png'), '-vf',
        `scale='min(${width},iw)':-1:flags=lanczos,split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=${DITHER}:diff_mode=rectangle`,
        '-loop', '0', path.join(OUT, name + '.gif')]);
    }
  };
}

const models = () => ['.controls', '.rightcol'];

/* ---------- the media ---------- */
const MEDIA = {
  async hero() {
    const page = await picker('7b3fd1');
    await still(page, 'hero.png', await box(page, ['header', ...models()], 12));
  },

  async versions() {
    const page = await picker('b02818');
    const rec = recorder(page, 'versions', await box(page, ['.rightcol'], 0), { width: 700 });
    for (const v of ['n64', '3ds', 'remake']) {
      await page.click('#ver-' + v);
      await page.waitForFunction((v) => v === 'n64' || /models loaded/.test(document.getElementById('mstatus').textContent) &&
        document.getElementById('mstatus').textContent.toLowerCase().startsWith(v), v, { timeout: 120000 });
      await sleep(1500);
      await rec.shot(18);
      await still(page, 'version-' + v + '.png', await box(page, ['.rightcol']));
    }
    rec.save();
  },

  async recolor() {
    const page = await picker('3b9b24');
    const rec = recorder(page, 'recolor', await box(page, models(), 6));
    await rec.shot(8);
    for (const name of ['Goron', 'Zora', 'Gold']) {
      await page.click('#presets >> text=' + name);
      await sleep(150);
      await rec.shot(7);
    }
    // drag around the wheel
    const w = await page.locator('#wheel').boundingBox();
    const cx = w.x + w.width / 2, cy = w.y + w.height / 2, r = w.width * 0.36;
    const at = (deg) => [cx + r * Math.cos(deg * Math.PI / 180), cy + r * Math.sin(deg * Math.PI / 180)];
    await page.mouse.move(...at(40));
    await page.mouse.down();
    for (let d = 40; d <= 400; d += 10) { await page.mouse.move(...at(d)); await sleep(60); await rec.shot(); }
    await page.mouse.up();
    await rec.shot(8);
    rec.save();
  },

  async orbit() {
    const page = await picker('2762c4');
    const rec = recorder(page, 'orbit', await box(page, ['.rightcol']), { width: 700 });
    const v = await page.locator('#view-child canvas').boundingBox();
    const y = v.y + v.height / 2;
    let x = v.x + 20;
    await rec.shot(4);
    await page.mouse.move(x, y);
    await page.mouse.down();
    // one full turn: OrbitControls turns once per canvas height of drag
    for (let i = 1; i <= 40; i++) { await page.mouse.move(x + v.height * i / 40, y); await sleep(120); await rec.shot(); }
    await page.mouse.up();
    await sleep(800);
    await rec.shot(6);
    rec.save();
  },

  async focus() {
    const parts = [];
    for (const who of ['child', 'adult']) {
      const page = await picker('c9a227', 'version=3ds&focus=' + who);
      const file = path.join(tmp, 'focus-' + who + '.png'), b = await box(page, ['.rightcol']);
      await page.screenshot({ path: file, clip: b, fullPage: true });
      parts.push(file);
    }
    const joined = path.join(tmp, 'focus.png');
    execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', parts[0], '-i', parts[1], '-filter_complex', 'hstack,scale=1400:-1:flags=lanczos', joined]);
    quantize(joined, path.join(OUT, 'focus.png'));
  },

  async live() {
    const page = await picker('7b3fd1');
    await page.click('#gameseg [data-game=ra]');
    await page.check('#liveOn');
    await page.waitForSelector('#liveStatus.ok');
    // the Twitch section has its own picture
    await page.evaluate(() => { document.getElementById('chat').style.display = 'none'; });
    await still(page, 'live-update.png', await box(page, ['#apply']));
  },

  async chat() {
    const page = await picker('7b3fd1');
    await page.click('#gameseg [data-game=ra]');
    await page.check('#liveOn');
    await page.waitForSelector('#chatLog li');
    await still(page, 'twitch-chat.png', await box(page, ['#chat'], 14));
    await page.click('#chatRules summary');
    await page.click('#chatPoints summary');
    await sleep(500);
    await still(page, 'twitch-settings.png', await box(page, ['#chatForm'], 4));
  },

  async app() {
    const page = await open('http://127.0.0.1:8898/', { width: 900, height: 800 });
    await page.waitForFunction(() => /connected/i.test(document.getElementById('gameText').textContent) && document.getElementById('log').textContent);
    await page.evaluate(() => { document.getElementById('chat').hidden = true; });
    await sleep(500);
    await still(page, 'bridge-app.png', await box(page, ['header', 'main'], 12));
  }
};

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'tunic-media-'));
  browser = await chromium.launch({ executablePath: process.env.CHROME || undefined, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  try {
    for (const [name, make] of Object.entries(MEDIA)) {
      if (!want(name)) continue;
      console.log(name);
      await make();
      for (const c of browser.contexts()) await c.close();
    }
  } finally {
    await browser.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
})();
