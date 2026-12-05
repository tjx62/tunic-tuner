import json, os, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

from bridge import Core, make_handler
from bridge.twitch_auth import TokenStore, TwitchAuth
from bridge.twitch_chat import TwitchChat
from bridge.twitch_service import TwitchService
from tests.twitch_fakes import FakeIRC, FakeOAuth, Game, tick, until


class Routes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.twitch, self.irc, game = FakeOAuth(), FakeIRC(), Game()
        self.approve = threading.Event()
        auth = TwitchAuth(TokenStore(os.path.join(tmp.name, 't.json')), http=self.twitch,
                          wait=lambda cancel, s: not self.approve.wait(5) or cancel.is_set())
        core = Core(game, game)
        self.service = TwitchService(core, config_dir=tmp.name, auth=auth)
        self.service.chat = TwitchChat(auth, self.service.handle, connector=self.irc.connector, wait=tick)
        srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(game, game, core=core, twitch=self.service))
        self.url = 'http://127.0.0.1:%d' % srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        for cleanup in (self.irc.close, srv.server_close, srv.shutdown, self.service.disconnect):
            self.addCleanup(cleanup)
        self.seen = []

    def call(self, method, path, body=None, origin='http://localhost:8812'):
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        r = urllib.request.Request(self.url + path, data=data, method=method,
                                   headers={'Origin': origin} if origin else {})
        try:
            with urllib.request.urlopen(r, timeout=5) as f:
                code, headers, raw = f.status, f.headers, f.read()
        except urllib.error.HTTPError as e:
            code, headers, raw = e.code, e.headers, e.read()
        self.seen.append(str(headers) + raw.decode())
        return code, json.loads(raw) if raw else None

    def test_sign_in_connect_logout_without_leaking_tokens(self):
        code, status = self.call('GET', '/twitch/status')
        self.assertEqual((code, status['signed_in'], status['connected']), (200, False, False))
        self.assertEqual(self.call('POST', '/twitch/connect')[0], 409)
        code, shown = self.call('POST', '/twitch/login')
        self.assertEqual((code, shown['user_code'], shown['expires_in']), (200, 'ABCD-EFGH', 1800))
        self.assertIn('twitch.tv/activate', shown['verification_uri'])
        self.assertEqual(self.call('GET', '/twitch/status')[1]['pending'], shown)
        self.approve.set()
        until(lambda: self.service.auth.signed_in() and not self.service.auth.pending())
        self.assertEqual(self.call('POST', '/twitch/connect'), (200, {'ok': True}))
        client = self.irc.accept()
        client.welcome()
        until(lambda: self.service.chat.status()['connected'])
        status = self.call('GET', '/twitch/status')[1]
        self.assertEqual((status['signed_in'], status['login'], status['channel'], status['connected']),
                         (True, 'streamer', 'streamer', True))
        client.say('viewer', '!tunic red')
        until(lambda: self.service.rules.log())
        self.assertEqual(self.call('GET', '/chat/recent')[1]['recent'][0]['result'], 'set')
        self.assertEqual(self.call('GET', '/state')[1]['colors']['kokiri'], '#ff0000')
        self.assertEqual(self.call('POST', '/twitch/disconnect')[0], 200)
        self.assertFalse(self.call('GET', '/twitch/status')[1]['connected'])
        self.assertEqual(self.call('POST', '/twitch/logout')[0], 200)
        self.assertFalse(self.call('GET', '/twitch/status')[1]['signed_in'])
        self.assertNotIn('SECRET', ''.join(self.seen))   # access, refresh and device codes

    def test_login_when_twitch_is_unreachable(self):
        def down(*a, **k):
            raise urllib.error.URLError('no route')
        self.service.auth.http = down
        self.assertEqual(self.call('POST', '/twitch/login'), (502, {'error': 'could not reach Twitch'}))

    def test_config(self):
        self.assertEqual(self.call('GET', '/chat/config')[1]['prefix'], '!tunic')
        code, saved = self.call('PUT', '/chat/config', {'mods_only': True, 'blocked_colors': ['black']})
        self.assertEqual((code, saved['mods_only'], saved['blocked_colors']), (200, True, ['000000']))
        for bad in (b'nope', b'[]', {'mode': 'x'}, {'what': 1}, {'log_size': 10 ** 30}, b'[' * 60000):
            self.assertEqual(self.call('PUT', '/chat/config', bad)[0], 400, str(bad)[:40])
        self.assertTrue(self.call('GET', '/chat/config')[1]['mods_only'])
        self.assertEqual(self.call('PUT', '/colors', {})[0], 404)

    def test_other_sites_are_refused_before_anything_happens(self):
        evil = 'http://evil.example'
        for method, path in (('GET', '/twitch/status'), ('GET', '/chat/config'), ('GET', '/chat/recent'),
                             ('POST', '/twitch/login'), ('POST', '/twitch/logout'), ('POST', '/twitch/connect'),
                             ('POST', '/twitch/disconnect'), ('PUT', '/chat/config'), ('OPTIONS', '/chat/config')):
            body = {'enabled': False} if method == 'PUT' else None
            self.assertEqual(self.call(method, path, body, origin=evil)[0] if method != 'OPTIONS'
                             else self.call(method, path, origin=evil)[0], 403, path)
        self.assertEqual(self.twitch.calls, [])
        self.assertTrue(self.service.rules.config.enabled)

    def test_preflight_allows_put(self):
        r = urllib.request.Request(self.url + '/chat/config', method='OPTIONS',
                                   headers={'Origin': 'http://localhost:8812'})
        with urllib.request.urlopen(r) as f:
            self.assertIn('PUT', f.headers['Access-Control-Allow-Methods'])

    def test_without_a_service_the_routes_do_not_exist(self):
        srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(Game(), None))
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.url = 'http://127.0.0.1:%d' % srv.server_address[1]
        for method, path in (('GET', '/twitch/status'), ('POST', '/twitch/login'), ('PUT', '/chat/config')):
            self.assertEqual(self.call(method, path)[0], 404, path)
