/* Regenerates docs/images/live-game.gif: the picker on top, the running game below.

     1. RetroArch (Mupen64Plus-Next, X11 video) running OoT with Network Commands on, Link on screen
     2. python3 tools/live_bridge.py
     3. python3 -m http.server 8813
     4. node tools/capture_live_gif.cjs       # env: PICKER, CHROME, CROP=w:h:x:y (part of the game window)

   Linux/X11 (WSLg works); needs Playwright, ffmpeg and xwininfo. Both windows are grabbed by one ffmpeg,
   so the timing is real, and the game's colors come only from the picker through the bridge.
   Also writes live-game.mp4 to OUT_MP4 (default: the temp folder).

   Encode only (no game, no browser): ENCODE_ONLY=1 OUT_MP4=/path/to/live-game.mp4 node tools/capture_live_gif.cjs
   re-makes the GIF from an existing recording; PICKER_H (picker height in the mp4, default 400) and GIF_FPS (10) tune it. */
'use strict';
const fs = require('fs'), path = require('path'), os = require('os'), { execFileSync, spawn } = require('child_process');
let chromium;   // loaded only when recording, so ENCODE_ONLY needs just ffmpeg

const PICKER = process.env.PICKER || 'http://localhost:8813';
const CROP = process.env.CROP || '1080:720:180:270';
const GIF = path.join(__dirname, '..', 'docs', 'images', 'live-game.gif');
const MP4 = process.env.OUT_MP4 || path.join(os.tmpdir(), 'live-game.mp4');
const DISPLAY = process.env.DISPLAY || ':0';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const windowId = (title) => {
  const line = execFileSync('xwininfo', ['-root', '-tree']).toString().split('\n').find((l) => l.includes(title));
  if (!line) throw new Error('No window titled ' + title);
  return line.trim().split(' ')[0];
};


/* MP4 -> GIF. A GIF frame holds 256 colors, and one global palette made from the whole clip gives the picker's
   hue wheel only a few of them (the game's greens and browns win). So the palette is built in two halves, the
   picker (top, PICKER_H px) and the game (bottom), 127 colors each + 1 transparent for unchanged pixels (what
   keeps the file small); each half is dithered on its own (Floyd-Steinberg for the picker so the wheel stays
   smooth, ordered bayer + a light temporal denoise for the game so still areas stay still), then joined.
   A palette per frame would look the same but makes every frame differ: ~25 MB instead of ~5. */
function encode() {
  const H = Number(process.env.PICKER_H || 400), fps = process.env.GIF_FPS || '10', dir = fs.mkdtempSync(path.join(os.tmpdir(), 'live-gif-'));
  const [top, bottom, pal] = ['top.png', 'bottom.png', 'pal.png'].map((n) => path.join(dir, n));
  const height = Number(execFileSync('ffprobe', ['-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=height', '-of', 'csv=p=0', MP4]).toString());
  const gameH = height - H, denoise = 'hqdn3d=0:0:6:6';
  const halfPalette = (y, h, vf, out) => execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', MP4, '-vf',
    `fps=${fps},crop=iw:${h}:0:${y},${vf}palettegen=max_colors=127:stats_mode=full`, out]);
  halfPalette(0, H, '', top);
  halfPalette(H, gameH, denoise + ',', bottom);
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', top, '-i', bottom, '-filter_complex', '[0]crop=16:8:0:0[a];[1]crop=16:8:0:0[b];[a][b]vstack', pal]);
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', MP4, ...[1, 2, 3].flatMap(() => ['-i', pal]), '-filter_complex',
    `[0]fps=${fps},split[t][u];[t]crop=iw:${H}:0:0[t2];[u]crop=iw:${gameH}:0:${H},${denoise}[u2];` +
    '[t2][1]paletteuse=dither=floyd_steinberg[t3];[u2][2]paletteuse=dither=bayer:bayer_scale=3[u3];' +
    '[t3][u3]vstack,format=rgb24[v];[v][3]paletteuse=dither=none:diff_mode=rectangle', '-loop', '0', GIF]);
  console.log(GIF);
}

(async () => {
  if (process.env.ENCODE_ONLY) return encode();    // no recording: just MP4 -> GIF
  ({ chromium } = require('playwright'));
  const game = windowId('"RetroArch');
  const env = { ...process.env, DISPLAY };
  delete env.WAYLAND_DISPLAY;
  const browser = await chromium.launch({ headless: false, executablePath: process.env.CHROME || undefined, env,
    args: ['--ozone-platform=x11', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--disable-gpu-compositing',
      '--force-device-scale-factor=1', '--window-size=1280,1000', '--window-position=0,0'] });
  try {
    const page = await (await browser.newContext({ viewport: { width: 1260, height: 860 } })).newPage();
    await page.goto(PICKER + '/index.html?mode=3d');
    await page.waitForFunction('window.__tunic3dReady', null, { timeout: 120000 });
    await page.click('#gameseg [data-game=ra]');
    await page.check('#liveOn');
    await page.waitForSelector('#liveStatus.ok');
    await page.click('#presets >> text=Kokiri');
    await page.evaluate(() => {
      document.title = 'tunic-capture';
      scrollTo(0, 0);
      const dot = document.body.appendChild(document.createElement('div'));   // shows where the pointer is
      dot.style.cssText = 'position:fixed;width:18px;height:18px;margin:-9px;border-radius:50%;background:#fff9;border:2px solid #000a;pointer-events:none;z-index:99999;left:-50px';
      addEventListener('mousemove', (e) => { dot.style.left = e.clientX + 'px'; dot.style.top = e.clientY + 'px'; }, true);
    });
    await sleep(1500);

    // the models and color controls, in window pixels
    const box = await page.evaluate(() => {
      const r = ['.controls', '.rightcol'].map((s) => document.querySelector(s).getBoundingClientRect());
      const x = Math.min(...r.map((b) => b.left)) - 6, y = Math.min(...r.map((b) => b.top)) - 6;
      return { x, y, w: Math.max(...r.map((b) => b.right)) + 6 - x, h: Math.min(innerHeight, Math.max(...r.map((b) => b.bottom)) + 6) - y };
    });
    const picker = windowId('tunic-capture');
    const size = execFileSync('xwininfo', ['-id', picker]).toString();
    const [winW, winH] = ['Width', 'Height'].map((k) => Number(size.match(new RegExp(k + ': (\\d+)'))[1]));
    const inner = await page.evaluate(() => ({ w: innerWidth, h: innerHeight }));
    const top = winH - inner.h, left = Math.round((winW - inner.w) / 2);    // the browser's own frame
    const even = (n) => Math.floor(n / 2) * 2;
    const crop = [even(box.w), even(box.h), Math.round(box.x + left), Math.round(box.y + top)].join(':');

    const grab = (id) => ['-f', 'x11grab', '-draw_mouse', '0', '-framerate', '15', '-window_id', id, '-thread_queue_size', '256', '-i', DISPLAY];
    const ff = spawn('ffmpeg', ['-v', 'error', '-y', ...grab(picker), ...grab(game), '-filter_complex',
      `[0]crop=${crop},scale=720:-2:flags=lanczos,setsar=1[a];[1]crop=${CROP},scale=720:-2:flags=lanczos,setsar=1[b];[a][b]vstack`,
      '-c:v', 'libx264', '-crf', '20', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', MP4], { stdio: ['pipe', 'inherit', 'inherit'] });
    const done = new Promise((r) => ff.on('exit', r));
    await sleep(1200);

    const center = async (loc) => { const b = await loc.boundingBox(); return [b.x + b.width / 2, b.y + b.height / 2]; };
    for (const name of ['Goron', 'Zora', 'Gold']) {
      const loc = page.locator('#presets >> text=' + name);
      await page.mouse.move(...await center(loc), { steps: 8 });
      await page.mouse.down();
      await page.mouse.up();
      await sleep(1300);
    }
    const w = await page.locator('#wheel').boundingBox();
    const at = (deg) => [w.x + w.width / 2 + w.width * 0.36 * Math.cos(deg * Math.PI / 180), w.y + w.height / 2 + w.width * 0.36 * Math.sin(deg * Math.PI / 180)];
    await page.mouse.move(...at(40), { steps: 8 });
    await page.mouse.down();
    for (let d = 40; d <= 340; d += 5) { await page.mouse.move(...at(d)); await sleep(50); }
    await page.mouse.up();
    await sleep(1500);
    ff.stdin.write('q');
    if (await done) throw new Error('ffmpeg failed');
    await page.click('#presets >> text=Kokiri');
    await sleep(500);
  } finally {
    await browser.close();
  }
  encode();
  console.log(GIF, MP4);
})().catch((e) => { console.error(e); process.exit(1); });
