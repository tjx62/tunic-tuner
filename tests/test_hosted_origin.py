"""The hosted picker's origin (and extra configured ones) may reach the bridge: exact match only."""
import json, os, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

from bridge import Core, clean_origin, make_handler, origins_from_env
from bridge.http_api import HOSTED_ORIGIN
from bridge.twitch_service import TwitchService
from tests.twitch_fakes import Game

EXTRA = 'https://picker.example.test:8443'
LOOKALIKES = ('https://tjx62.github.io.evil.com', 'http://tjx62.github.io', 'https://evil.github.io', 'null',
              'https://tjx62.github.io:8443', 'https://tjx62.github.io/', 'https://TJX62.github.io.evil.com',
              'https://picker.example.test', 'https://picker.example.test:8443.evil.com', 'http://picker.example.test:8443', '*', '')


class Hosted(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        game = Game()
        core = Core(game, game)
        service = TwitchService(core, config_dir=tmp.name)
        srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(game, game, core=core, twitch=service, extra_origins=[EXTRA]))
        self.url = 'http://127.0.0.1:%d' % srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        self.core = core

    def call(self, method, path, body=None, origin=None):
        r = urllib.request.Request(self.url + path, method=method, data=None if body is None else json.dumps(body).encode())
        if origin is not None:
            r.add_header('Origin', origin)
        try:
            with urllib.request.urlopen(r, timeout=5) as f:
                return f.status, f.headers, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_allowed_origins_on_every_method(self):
        for o in (HOSTED_ORIGIN, EXTRA, 'http://localhost:8812'):
            for method, path, body in (('GET', '/status', None), ('GET', '/state', None), ('GET', '/chat/config', None),
                                       ('POST', '/colors', {'kokiri': '#102030'}), ('PUT', '/chat/config', {'prefix': '!tt'}),
                                       ('POST', '/twitch/hype-test', None)):
                code, headers, _ = self.call(method, path, body, o)
                self.assertNotEqual(code, 403, (o, method, path))
                self.assertEqual(headers['Access-Control-Allow-Origin'], o)
                self.assertEqual(headers['Vary'], 'Origin')

    def test_preflight(self):
        for o in (HOSTED_ORIGIN, EXTRA):
            code, h, _ = self.call('OPTIONS', '/colors', origin=o)
            self.assertEqual(code, 204)
            self.assertEqual(h['Access-Control-Allow-Origin'], o)
            self.assertEqual(h['Access-Control-Allow-Private-Network'], 'true')
            self.assertIn('PUT', h['Access-Control-Allow-Methods'])
            self.assertEqual(h['Access-Control-Allow-Headers'], 'Content-Type')

    def test_lookalikes_refused_everywhere(self):
        for o in LOOKALIKES:
            for method, path, body in (('GET', '/status', None), ('GET', '/state', None), ('GET', '/chat/config', None),
                                       ('GET', '/twitch/status', None), ('POST', '/colors', {'kokiri': '#102030'}),
                                       ('POST', '/twitch/login', None), ('PUT', '/chat/config', {'prefix': '!x'}),
                                       ('OPTIONS', '/colors', None)):
                if o == '' and method != 'OPTIONS':
                    continue            # an empty Origin header counts as none, as before
                code, headers, _ = self.call(method, path, body, o)
                self.assertEqual(code, 403, (o, method, path))
                self.assertIsNone(headers['Access-Control-Allow-Origin'], (o, method, path))
        self.assertEqual(self.core.state.snapshot()['colors'], {})

    def test_extra_origin_only_when_configured(self):
        game = Game()
        srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(game, game))
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        r = urllib.request.Request('http://127.0.0.1:%d/status' % srv.server_address[1], headers={'Origin': EXTRA})
        with self.assertRaises(urllib.error.HTTPError) as c:
            urllib.request.urlopen(r, timeout=5)
        self.assertEqual(c.exception.code, 403)


class Parsing(unittest.TestCase):
    def test_clean_origin(self):
        self.assertEqual(clean_origin(' HTTPS://Example.com:8443 '), 'https://example.com:8443')
        self.assertEqual(clean_origin('http://localhost:3000'), 'http://localhost:3000')
        for bad in ('*', 'https://*.github.io', 'http://example.com', 'https://example.com/', 'https://example.com/x',
                    'example.com', 'null', '', None, 'https://', 'https://a b.com'):
            with self.assertRaises(ValueError, msg=bad):
                clean_origin(bad)

    def test_env(self):
        self.assertEqual(origins_from_env({}), [])
        self.assertEqual(origins_from_env({'TUNIC_BRIDGE_ORIGINS': 'https://a.test, https://b.test:8443,'}),
                         ['https://a.test', 'https://b.test:8443'])
        with self.assertRaises(ValueError):
            origins_from_env({'TUNIC_BRIDGE_ORIGINS': 'https://a.test,*'})


if __name__ == '__main__':
    unittest.main()
