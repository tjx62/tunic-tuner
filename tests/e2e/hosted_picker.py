"""End-to-end browser test of the hosted picker (issue #145): https page on a "public" address -> bridge on 127.0.0.1.

    pip install -r tests/e2e/requirements.txt
    python -m playwright install chromium --no-shell
    python tests/e2e/hosted_picker.py -v

No game needed: the bridge (tools/live_bridge.py, a real process) talks to the fake RetroArch and fake
Ship of Harkinian of tools/test_live_bridge.py. Needs the `openssl` command (test certificate).

Chromium is told to treat the page as PUBLIC (--ip-address-space-overrides), so its Local Network Access
check applies as it would on GitHub Pages. The permission is answered BEFORE the first request with
context.grant_permissions(['local-network-access']) (the check itself stays on; Playwright has no
'loopback-network' name, and this one grants both). Contexts without the grant are refused by headless
Chromium, which cannot show the prompt: that is the "player said no" case.

Not named test_*.py, and tests/e2e has no __init__.py, so `python -m unittest discover` skips it.
"""
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'tools')]
import build_pages  # noqa: E402
import serve_https  # noqa: E402
from app.smoke_test import free_port  # noqa: E402
from test_live_bridge import Fake, FakeSail  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

PAGE_NAME = 'tunic.test'    # the allowed page (given to the bridge with --allow-origin)
OTHER_NAME = 'other.test'   # same files, an origin the bridge was not told about
PERMISSION = 'local-network-access'
TIMEOUT = 15000             # ms; generous for a slow CI runner


class RecordingSail(FakeSail):
    """The fake SoH, reading in the background so tests can wait for a command."""
    def __init__(self, port):
        super().__init__(port)
        self.got = []
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        while True:
            try:
                self.got += [m['command'] for m in self.read(1)]
            except socket.timeout:
                continue
            except OSError:
                return


def wait_for(check, what, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError('timed out waiting for ' + what)


class HostedPicker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = tmp.name
        site = os.path.join(cls.tmp, 'site')
        # the page's CSP only allows the bridge's port: tell the build which one the tests use
        cls.bridge_port = free_port()
        if build_pages.main(['--out', site, '--bridge-port', str(cls.bridge_port)]) != 0:
            raise RuntimeError('tools/build_pages.py failed')
        cert, key = serve_https.make_cert(PAGE_NAME, os.path.join(cls.tmp, 'cert'))
        http.server.SimpleHTTPRequestHandler.log_message = lambda *a: None
        web = serve_https.make_server(site, 0, cert, key)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        cls.addClassCleanup(web.server_close)
        cls.addClassCleanup(web.shutdown)
        port = web.server_address[1]
        cls.origin = 'https://%s:%d' % (PAGE_NAME, port)
        cls.other_origin = 'https://%s:%d' % (OTHER_NAME, port)

        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        # channel='chromium' is the full browser in headless mode, not the cut-down headless shell
        cls.browser = cls.pw.chromium.launch(channel='chromium', args=[
            '--host-resolver-rules=MAP %s 127.0.0.1, MAP %s 127.0.0.1' % (PAGE_NAME, OTHER_NAME),
            '--ip-address-space-overrides=127.0.0.1:%d=public' % port,
            '--ignore-certificate-errors-spki-list=' + serve_https.spki_hash(cert)])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        """A fresh bridge and fake games for every test."""
        ra = Fake()
        ra.start()
        self.addCleanup(ra.s.close)
        self.retroarch = ra
        http_port, sail_port = self.bridge_port, free_port()
        self.bridge = 'http://127.0.0.1:%d' % http_port
        log_path = os.path.join(self.tmp, 'bridge-%d.log' % http_port)
        log = open(log_path, 'w')
        self.addCleanup(log.close)
        proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, 'tools', 'live_bridge.py'), '--port', str(http_port),
             '--retroarch', '127.0.0.1:%d' % ra.s.getsockname()[1], '--azahar', '127.0.0.1:%d' % free_port(),
             '--sail-port', str(sail_port), '--pj64-port', '0', '--config-dir', os.path.join(self.tmp, 'config'),
             '--allow-origin', self.origin],
            stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ, TUNIC_BRIDGE_ORIGINS=''))
        self.addCleanup(proc.wait, 10)
        self.addCleanup(proc.terminate)

        def up():
            if proc.poll() is not None:
                with open(log_path) as f:
                    raise AssertionError('the bridge stopped:\n' + f.read())
            try:
                return self.get('/status')[0] == 200
            except OSError:
                return False
        wait_for(up, 'the bridge')
        self.soh = RecordingSail(sail_port)
        self.addCleanup(self.soh.close)

    def get(self, path, origin=None):
        """Ask the bridge directly (no browser): (status, JSON)."""
        req = urllib.request.Request(self.bridge + path, headers={'Origin': origin} if origin else {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def open_picker(self, origin, grant):
        """A new browser profile with the picker loaded: (page, console errors, requested URLs)."""
        context = self.browser.new_context()
        self.addCleanup(context.close)
        if grant:
            context.grant_permissions([PERMISSION], origin=origin)
        context.set_default_timeout(TIMEOUT)
        context.add_init_script('localStorage.setItem("tunicBridge", %s)' % json.dumps(self.bridge))
        errors, urls = [], []
        self.violations = violations = []
        context.on('request', lambda r: urls.append(r.url))
        page = context.new_page()

        def console(msg):
            # the site has no favicon, and the browser asks for one anyway
            if msg.type == 'error' and not msg.location.get('url', '').endswith('/favicon.ico'):
                errors.append(msg.text)
        page.on('console', console)
        # a blocked load is reported as a console error ("Refused to ...") and as a securitypolicyviolation event
        page.add_init_script('document.addEventListener("securitypolicyviolation", e => console.warn("CSPVIOLATION " + e.violatedDirective + " " + e.blockedURI))')
        page.on('console', lambda m: violations.append(m.text) if 'CSPVIOLATION' in m.text or 'Content Security Policy' in m.text else None)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(origin + '/index.html?mode=3d')
        expect(page.locator('#mstatus')).to_contain_text('real OoT models loaded', timeout=60000)
        return page, errors, urls

    def permission_state(self, page):
        return page.evaluate('async n => (await navigator.permissions.query({name: n})).state', PERMISSION)

    def assert_only_local(self, urls):
        allowed = {PAGE_NAME, OTHER_NAME, '127.0.0.1'}
        outside = [u for u in urls if urlsplit(u).scheme not in ('data', 'blob') and urlsplit(u).hostname not in allowed]
        self.assertEqual(outside, [], 'the page asked a host that is not this computer')

    def test_page_carries_the_csp_and_nothing_breaks_it(self):
        page, errors, urls = self.open_picker(self.origin, grant=True)
        meta = page.locator('meta[http-equiv="Content-Security-Policy"]')
        self.assertEqual(meta.count(), 1)
        csp = meta.get_attribute('content')
        self.assertIn("script-src 'self';", csp)
        self.assertNotIn('unsafe-inline', csp)
        self.assertNotIn('frame-ancestors', csp)
        self.assertIn('http://127.0.0.1:%d' % self.bridge_port, csp)
        self.assertEqual(page.locator('meta[name="referrer"]').get_attribute('content'), 'no-referrer')
        # Live talks to the bridge (status, colors, chat polling) under that policy
        page.locator('#liveOn').check()
        expect(page.locator('#liveStatus')).to_have_text('Connected to Ship of Harkinian')
        page.locator('#hex').fill('2244cc')
        wait_for(lambda: self.get('/state')[1]['colors'].get('kokiri') == '#2244cc', 'the color in GET /state')
        page.wait_for_timeout(2500)   # a chat poll or two
        self.assertEqual(self.violations, [], 'the page broke its own Content-Security-Policy')
        self.assertEqual(errors, [])

    def test_picker_loads(self):
        page, errors, urls = self.open_picker(self.origin, grant=True)
        for view in ('#view-child', '#view-adult'):
            canvas = page.locator(view + ' canvas')
            expect(canvas).to_be_visible()
            self.assertTrue(canvas.evaluate('c => c.width > 0 && !!c.getContext("webgl2")'), view + ' has no 3D context')
        self.assert_only_local(urls)
        self.assertEqual(errors, [])

    def test_live_connects_and_colors_reach_the_games(self):
        page, errors, urls = self.open_picker(self.origin, grant=True)
        status = page.locator('#liveStatus')
        page.locator('#liveOn').check()                       # default game: Ship of Harkinian
        expect(status).to_have_text('Connected to Ship of Harkinian')

        page.locator('#hex').fill('2244cc')
        wait_for(lambda: self.get('/state')[1]['colors'].get('kokiri') == '#2244cc', 'the color in GET /state')
        wait_for(lambda: 'set gCosmetics.Link.KokiriTunic.Value #2244CCFF' in self.soh.got, 'the color in fake SoH')

        page.locator('#gameseg [data-game="ra"]').click()     # RetroArch / emulator
        expect(status).to_contain_text('RetroArch connected: OoT')
        self.retroarch.got.clear()
        page.locator('#hex').fill('cc2244')
        wait_for(lambda: self.get('/state')[1] ==
                 {'target': 'retroarch', 'colors': dict.fromkeys(('kokiri', 'goron', 'zora'), '#cc2244')},
                 'the color in GET /state')
        wait_for(self.retroarch.writes, 'a memory write in fake RetroArch')
        self.assert_only_local(urls)
        self.assertEqual(errors, [])

    def test_without_the_permission_the_picker_says_what_to_allow(self):
        page, _, urls = self.open_picker(self.origin, grant=False)
        self.assertNotEqual(self.permission_state(page), 'granted')
        page.locator('#liveOn').check()
        expect(page.locator('#liveStatus')).to_contain_text('allow this site to reach apps on this device')
        page.locator('#hex').fill('2244cc')
        page.wait_for_timeout(500)
        self.assertEqual(self.get('/state')[1], {'target': None, 'colors': {}}, 'the bridge got colors anyway')
        self.assertEqual(self.soh.got, [])
        self.assert_only_local(urls)

    def test_origin_not_on_the_allow_list_is_refused(self):
        page, _, _ = self.open_picker(self.other_origin, grant=True)
        # permission granted, so it is the bridge's allow-list that stops this page
        self.assertEqual(self.permission_state(page), 'granted')
        page.locator('#liveOn').check()
        expect(page.locator('#liveStatus')).to_contain_text('Bridge not reachable')
        read = page.evaluate('async u => { try { return (await fetch(u)).status } catch (e) { return e.name } }',
                             self.bridge + '/status')
        self.assertEqual(read, 'TypeError')
        self.assertEqual(self.get('/status', origin=self.other_origin)[0], 403)
        self.assertEqual(self.get('/status', origin=self.origin)[0], 200)
        self.assertEqual(self.soh.got, [])

    def test_twitch_panel_is_for_the_local_picker(self):
        page, errors, urls = self.open_picker(self.origin, grant=True)
        page.locator('#liveOn').check()
        expect(page.locator('#chatState')).to_have_text(
            'The Twitch panel works from the local picker (Start.bat or Docker): open http://localhost:8812.')
        page.wait_for_timeout(2500)         # longer than one poll: nothing may ask the Twitch routes
        self.assertEqual([u for u in urls if '/twitch/' in u or '/chat/' in u], [])
        self.assertEqual(self.get('/chat/config', origin=self.origin)[0], 403)   # the bridge would refuse it too
        self.assertEqual(self.get('/twitch/status', origin=self.origin)[0], 403)
        self.assertEqual(self.get('/status', origin=self.origin)[0], 200)
        self.assertEqual(errors, [])


if __name__ == '__main__':
    unittest.main()
