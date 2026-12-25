"""The bridge started in-process on spare ports: the settings API, the page and the core endpoints."""
import json, random, re, socket, tempfile, time, unittest, urllib.error, urllib.request
from pathlib import Path

from app import server, settings
from app.update import UpdateChecker


_handed_out = set()


def free_port():
    """A port that is free now, never handed out twice in this process, and below the OS ephemeral range
    (so an outgoing connection from another test or program cannot be given it before the bridge binds)."""
    while True:
        port = random.randrange(20000, 30000)
        if port in _handed_out:
            continue
        with socket.socket() as s:
            try:
                s.bind(('127.0.0.1', port))
            except OSError:
                continue
        _handed_out.add(port)
        return port


def request(url, body=None, headers=None):
    """(status, bytes); a dict body is sent as JSON."""
    headers = dict(headers or {})
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    if body is not None:
        headers.setdefault('Content-Type', 'application/json')
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=5) as f:
            return f.status, f.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.read()


class FakeAutostart:
    label = 'Fake start'
    on, error = False, None

    def enable(self):
        if self.error:
            raise self.error
        self.on = True

    def disable(self):
        if self.error:
            raise self.error
        self.on = False


class ServerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config_dir = tmp.name
        self.path = Path(tmp.name) / 'settings.json'
        self.config = dict(settings.DEFAULTS, http_port=free_port(), sail_port=free_port(), pj64_port=free_port(),
                           retroarch='127.0.0.1:%d' % free_port(), azahar='127.0.0.1:%d' % free_port())
        settings.save(self.config, self.path)
        self.auto = FakeAutostart()
        self.releases = []
        self.bridge = server.Bridge(self.config, self.path, self.auto,
                                    UpdateChecker('1.0.0', lambda: self.releases.pop(0)), config_dir=tmp.name)
        self.bridge.start()
        self.addCleanup(self.bridge.stop)
        self.url = self.bridge.url

    def get_json(self, route):
        code, body = request(self.url + route)
        self.assertEqual(code, 200)
        return json.loads(body)

    def test_page_and_status(self):
        code, body = request(self.url)
        self.assertEqual(code, 200)
        self.assertIn(b'<title>Tunic Bridge</title>', body)
        status = self.get_json('status')
        self.assertEqual((status['bridge'], status['sail'], status['soh'], status['azahar']), (True, True, False, False))

    def test_core_endpoints_still_work(self):
        self.assertEqual(request(self.url + 'colors?target=soh', {'kokiri': '#010203'})[0], 200)
        self.assertEqual(request(self.url + 'restore?target=soh', b'')[0], 200)
        self.assertEqual(request(self.url + 'nope')[0], 404)
        self.assertEqual(request(self.url + 'nope', b'')[0], 404)

    def test_colors_reach_the_shared_state(self):
        seen = []
        self.bridge.state.subscribe(seen.append)
        request(self.url + 'colors?target=soh', {'goron': '#AABBCC'})
        want = {'target': 'soh', 'colors': {'goron': 'aabbcc'}}
        self.assertEqual((self.bridge.state.snapshot(), seen), (want, [want]))
        self.assertEqual(self.get_json('state'), {'target': 'soh', 'colors': {'goron': '#aabbcc'}})
        self.bridge.core.restore('soh')
        self.assertEqual(self.get_json('state')['colors'], {})

    def test_azahar_target(self):
        # nothing listens on the test's Azahar port: the color is kept for when the game shows up
        self.addCleanup(self.bridge.azahar.tunics.stop)
        self.assertEqual(request(self.url + 'colors?target=azahar', {'kokiri': '#010203'})[0], 200)
        self.assertEqual(self.get_json('state')['target'], 'azahar')
        self.assertEqual(request(self.url + 'settings', {'game_target': 'azahar'})[0], 200)
        code, body = request(self.url + 'settings', {'azahar': '127.0.0.1:1'})
        self.assertEqual((code, json.loads(body)['restart_required']), (200, True))

    def test_get_settings(self):
        self.assertEqual(self.get_json('settings'),
                         {'settings': self.config, 'defaults': settings.DEFAULTS, 'restart_required': False,
                          'autostart': {'supported': True, 'label': 'Fake start'}})

    def test_post_pj64_target(self):
        code, _ = request(self.url + 'settings', {'game_target': 'pj64'})
        self.assertEqual(code, 200)
        self.assertEqual(settings.load(self.path)['game_target'], 'pj64')

    def test_every_page_target_is_accepted(self):
        html = (Path(server.__file__).parent / 'ui' / 'index.html').read_text(encoding='utf-8')
        targets = re.findall(r'data-target="([^"]+)"', html)
        self.assertTrue(targets)
        for target in targets:
            self.assertIn(target, server.GAMES)
            self.assertIsNone(settings.problem('game_target', target), target)

    def test_post_valid(self):
        code, body = request(self.url + 'settings', {'game_target': 'soh'})
        self.assertEqual((code, json.loads(body)['restart_required']), (200, False))
        code, body = request(self.url + 'settings', {'sail_port': 0})
        self.assertEqual((code, json.loads(body)['restart_required']), (200, True))
        want = dict(self.config, game_target='soh', sail_port=0)
        self.assertEqual(settings.load(self.path), want)
        self.assertEqual(self.get_json('settings')['settings'], want)

    def test_post_invalid_saves_nothing(self):
        for bad in ({'http_port': 'x'}, {'game_target': 'soh', 'retroarch': 'bad'}, {'nope': 1},
                    b'{not json', b'[1]', b'', b'{"a":"' + b'x' * 5000 + b'"}'):
            self.assertEqual(request(self.url + 'settings', bad)[0], 400, bad)
        self.assertEqual(settings.load(self.path), self.config)

    def test_only_the_apps_own_page_may_use_settings(self):
        change = {'game_target': 'soh'}
        for headers in ({'Origin': 'http://evil.example'}, {'Origin': 'http://localhost:8812'},
                        {'Host': 'evil.example'}):
            self.assertEqual(request(self.url + 'settings', change, headers)[0], 403, headers)
            self.assertEqual(request(self.url + 'settings', headers=headers)[0], 403, headers)
        self.assertEqual(request(self.url + 'settings', change, {'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(settings.load(self.path), self.config)
        self.assertEqual(request(self.url + 'settings', change, {'Origin': self.url.rstrip('/')})[0], 200)

    def test_hosted_picker_origin_reaches_the_picker_routes_but_not_settings(self):
        hosted = {'Origin': 'https://tunic-tuner.github.io'}
        code, _ = request(self.url + 'status', headers=hosted)
        self.assertEqual(code, 200)
        self.assertEqual(request(self.url + 'status', headers={'Origin': 'https://tunic-tuner.github.io.evil.com'})[0], 403)
        for route, body in (('settings', {'game_target': 'soh'}), ('streamelements/token', {'token': 'x'}), ('update', {})):
            self.assertEqual(request(self.url + route, body, hosted)[0], 403, route)
        self.assertEqual(request(self.url + 'settings', headers=hosted)[0], 403)
        self.assertEqual(settings.load(self.path), self.config)

    def test_picker_address_validated_over_http(self):
        self.assertEqual(self.get_json('settings')['settings']['picker_url'], settings.HOSTED_PICKER_URL)
        for bad in ('http://example.com/', 'https://u:p@example.com/', 'javascript:alert(1)', 'https://a b/', '', 5):
            code, body = request(self.url + 'settings', {'picker_url': bad})
            self.assertEqual(code, 400, bad)
            self.assertIn('Picker address', json.loads(body)['fields']['picker_url'])
        self.assertEqual(settings.load(self.path), self.config)

    def test_picker_origin_applies_at_once_and_only_to_colour_routes(self):
        mine = {'Origin': 'https://me.example:8443'}
        self.assertEqual(request(self.url + 'status', headers=mine)[0], 403)
        code, body = request(self.url + 'settings', {'picker_url': 'https://me.example:8443/tunic/index.html'})
        self.assertEqual((code, json.loads(body)['restart_required']), (200, False))    # no restart
        for route in ('status', 'state'):
            self.assertEqual(request(self.url + route, headers=mine)[0], 200, route)
        self.assertEqual(request(self.url + 'colors?target=soh', {'goron': '#AABBCC'}, mine)[0], 200)
        self.assertEqual(request(self.url + 'restore?target=soh', b'', mine)[0], 200)
        # never Twitch or chat, never the app's own routes
        for route in ('twitch/status', 'chat/config'):
            self.assertEqual(request(self.url + route, headers=mine)[0], 403, route)
        for route in ('twitch/login', 'twitch/logout', 'chat/config'):
            self.assertEqual(request(self.url + route, {}, mine)[0], 403, route)
        self.assertEqual(request(self.url + 'chat/config', {}, dict(mine, **{'Content-Type': 'application/json'}))[0], 403)
        for route, body in (('settings', {'picker_url': 'https://evil.example/'}), ('streamelements/token', {'token': 'x'}),
                            ('update', {})):
            self.assertEqual(request(self.url + route, body, mine)[0], 403, route)
        self.assertEqual(request(self.url + 'settings', headers=mine)[0], 403)
        # another origin on the same host, or a lookalike, is still refused
        for other in ('https://me.example', 'https://me.example:8444', 'http://me.example:8443',
                      'https://me.example:8443.evil.com', 'https://evil.example'):
            self.assertEqual(request(self.url + 'status', headers={'Origin': other})[0], 403, other)
        # only one extra origin at a time: a new address replaces the old origin
        request(self.url + 'settings', {'picker_url': 'https://other.example/'})
        self.assertEqual(request(self.url + 'status', headers=mine)[0], 403)
        self.assertEqual(request(self.url + 'status', headers={'Origin': 'https://other.example'})[0], 200)
        # a loopback address (or the hosted reset) needs nothing, and the extra origin is gone
        request(self.url + 'settings', {'picker_url': 'http://localhost:8813/index.html'})
        self.assertEqual(request(self.url + 'status', headers={'Origin': 'https://other.example'})[0], 403)
        self.assertEqual(request(self.url + 'status', headers={'Origin': 'http://localhost:8813'})[0], 200)
        request(self.url + 'settings', {'picker_url': settings.HOSTED_PICKER_URL})
        self.assertEqual(request(self.url + 'status', headers={'Origin': 'https://tunic-tuner.github.io'})[0], 200)

    def test_saved_picker_origin_is_accepted_after_a_restart(self):
        settings.save(dict(self.config, picker_url='https://me.example/x'), self.path)
        h = server.make_app_handler(self.bridge.core, self.path, dict(self.config))
        self.assertTrue(h.origin_ok('https://me.example'))
        self.assertFalse(h.origin_ok('https://evil.example'))

    def test_only_the_apps_own_page_can_change_the_picker_address(self):
        change = {'picker_url': 'https://evil.example/'}
        for headers in ({'Origin': 'https://evil.example'}, {'Origin': 'http://localhost:8813'},
                        {'Origin': 'http://127.0.0.1:9'}, {'Origin': 'https://tunic-tuner.github.io'},
                        {'Origin': 'null'}, {'Host': 'evil.example'}):
            self.assertEqual(request(self.url + 'settings', change, headers)[0], 403, headers)
        self.assertEqual(settings.load(self.path)['picker_url'], settings.HOSTED_PICKER_URL)
        self.assertEqual(request(self.url + 'status', headers={'Origin': 'https://evil.example'})[0], 403)

    def test_start_with_os(self):
        for on in (True, False):
            code, body = request(self.url + 'settings', {'start_with_os': on})
            self.assertEqual((code, json.loads(body)['restart_required']), (200, False))
            self.assertEqual((self.auto.on, settings.load(self.path)['start_with_os']), (on, on))
        self.assertEqual(request(self.url + 'settings', {'start_with_os': 'yes'})[0], 400)
        self.auto.error = PermissionError('denied')
        code, body = request(self.url + 'settings', {'start_with_os': True})
        self.assertEqual(code, 500)
        self.assertIn('denied', json.loads(body)['error'])
        self.assertFalse(settings.load(self.path)['start_with_os'])

    def test_update_routes(self):
        self.assertEqual(self.get_json('update'),
                         {'current': '1.0.0', 'latest': None, 'available': False, 'url': None})
        self.releases.append([{'tag_name': 'v1.1.0'}])
        code, body = request(self.url + 'update', b'')
        data = json.loads(body)
        self.assertEqual((code, data['checked'], data['available'], data['latest']), (200, True, True, 'v1.1.0'))
        code, body = request(self.url + 'update', b'')       # nothing left: the fake fetch fails
        self.assertEqual((code, json.loads(body)['checked'], json.loads(body)['latest']), (200, False, 'v1.1.0'))
        for headers in ({'Origin': 'http://localhost:8812'}, {'Host': 'evil.example'}):
            self.assertEqual(request(self.url + 'update', headers=headers)[0], 403)
            self.assertEqual(request(self.url + 'update', b'', headers)[0], 403)

    def test_stop_frees_all_ports(self):
        game = socket.create_connection(('127.0.0.1', self.config['sail_port']), timeout=5)
        self.addCleanup(game.close)
        script = socket.create_connection(('127.0.0.1', self.config['pj64_port']), timeout=5)
        self.addCleanup(script.close)
        self.bridge.stop()
        for port in (self.config['http_port'], self.config['sail_port'], self.config['pj64_port']):
            with self.assertRaises(OSError):
                socket.create_connection(('127.0.0.1', port), timeout=2).close()
        again = server.Bridge(self.config, self.path, config_dir=self.config_dir)
        self.assertIsNotNone(again.sail)
        self.assertIsNotNone(again.pj64)
        again.stop()

    def test_busy_ports(self):
        with socket.socket() as busy:
            busy.bind(('127.0.0.1', 0))
            busy.listen()
            port = busy.getsockname()[1]
            with self.assertRaises(OSError):
                server.Bridge(dict(self.config, http_port=port, sail_port=0, pj64_port=0), self.path, config_dir=self.config_dir)


    def log_texts(self):
        return [line['text'] for line in self.get_json('log')['lines']]

    def wait_for_log(self, text):
        for _ in range(100):
            if text in self.log_texts():
                return
            time.sleep(0.05)
        self.fail('%r not in %r' % (text, self.log_texts()))

    def test_page_files(self):
        for route, (name, kind) in server.FILES.items():
            with urllib.request.urlopen(self.url + route.lstrip('/'), timeout=5) as f:
                self.assertEqual((f.headers['Content-Type'], f.read()), (kind, (server.UI / name).read_bytes()))
        for route in ('test_logic.cjs', 'ui/logic.js', '../settings.py', '%2e%2e/settings.py'):
            self.assertEqual(request(self.url + route)[0], 404, route)

    def test_log(self):
        self.assertTrue(any(t.startswith('Bridge started on ' + self.url) for t in self.log_texts()))
        request(self.url + 'settings', {'game_target': 'soh'})
        request(self.url + 'settings', {'game_target': 'soh'})    # unchanged: no second line
        request(self.url + 'colors?target=soh', {'kokiri': '#010203'})
        request(self.url + 'restore?target=soh', b'')
        request(self.url + 'colors?target=soh', b'nonsense')
        texts = self.log_texts()
        self.assertEqual(texts.count('Settings saved: game_target = soh'), 1)
        for want in ('Colors for Ship of Harkinian: kokiri #010203', 'Original colors restored (Ship of Harkinian)',
                     'Refused POST /colors (400)'):
            self.assertIn(want, texts)

    def test_log_sail_connection(self):
        game = socket.create_connection(('127.0.0.1', self.config['sail_port']), timeout=5)
        self.wait_for_log('Ship of Harkinian connected')
        game.close()
        self.wait_for_log('Ship of Harkinian disconnected')

    def test_log_is_for_the_apps_own_page_only(self):
        for headers in ({'Origin': 'http://localhost:8812'}, {'Host': 'evil.example'}):
            self.assertEqual(request(self.url + 'log', headers=headers)[0], 403, headers)

    def test_browser_link(self):
        self.assertEqual(self.get_json('log')['link'], {'origin': None, 'seen_ago': None})
        # the app's own page and a foreign site are not the picker
        request(self.url + 'status')
        request(self.url + 'status', headers={'Origin': self.url.rstrip('/')})
        request(self.url + 'status', headers={'Origin': 'http://evil.example'})
        self.assertIsNone(self.get_json('log')['link']['origin'])
        for _ in range(2):
            request(self.url + 'status', headers={'Origin': 'http://localhost:8812'})
        link = self.get_json('log')['link']
        self.assertEqual(link['origin'], 'http://localhost:8812')
        self.assertLess(link['seen_ago'], 5)
        self.assertEqual(self.log_texts().count('Picker page connected from http://localhost:8812'), 1)


if __name__ == '__main__':
    unittest.main()
