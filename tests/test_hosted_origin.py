"""The hosted picker's origin (and extra configured ones) may reach the bridge: exact match only."""
import contextlib, io, json, os, socket, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

from bridge import Core, clean_origin, make_handler, origins_from_env
from bridge.http_api import HOSTED_ORIGIN, describe_change
from bridge.twitch_service import TwitchService
from tests.twitch_fakes import Game

EXTRA = 'https://picker.example.test:8443'
LOOKALIKES = ('https://tjx62.github.io', 'https://tunic-tuner.github.io.evil.com', 'http://tunic-tuner.github.io', 'https://evil.github.io', 'null',
              'https://tunic-tuner.github.io:8443', 'https://tunic-tuner.github.io/', 'https://TUNIC-TUNER.github.io.evil.com',
              'https://picker.example.test', 'https://picker.example.test:8443.evil.com', 'http://picker.example.test:8443', '*', '')


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        game = Game()
        core = Core(game, game)
        service = TwitchService(core, config_dir=tmp.name)
        srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(game, game, core=core, twitch=service, extra_origins=[EXTRA], audit=lambda line: None))
        self.url = 'http://127.0.0.1:%d' % srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        self.core = core

    SHARED = (('GET', '/status', None), ('GET', '/state', None), ('POST', '/colors', {'kokiri': '#102030'}),
              ('POST', '/restore?target=soh', None))
    LOCAL_ONLY = (('GET', '/twitch/status', None), ('GET', '/chat/config', None), ('GET', '/chat/recent', None),
                  ('PUT', '/chat/config', {'prefix': '!tt'}), ('POST', '/twitch/hype-test', None),
                  ('POST', '/twitch/login', None), ('POST', '/twitch/logout', None),
                  ('POST', '/twitch/connect', None), ('POST', '/twitch/disconnect', None))

    def call(self, method, path, body=None, origin=None, host=None):
        r = urllib.request.Request(self.url + path, method=method, data=None if body is None else json.dumps(body).encode())
        if origin is not None:
            r.add_header('Origin', origin)
        if host is not None:
            r.add_header('Host', host)
        try:
            with urllib.request.urlopen(r, timeout=5) as f:
                return f.status, f.headers, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()



class Hosted(Base):
    def test_shared_routes_accept_hosted_extra_and_loopback_origins(self):
        for o in (HOSTED_ORIGIN, EXTRA, 'http://localhost:8812', 'http://127.0.0.1:8812', 'http://[::1]:8812'):
            for method, path, body in self.SHARED:
                code, headers, _ = self.call(method, path, body, o)
                self.assertNotEqual(code, 403, (o, method, path))
                self.assertEqual(headers['Access-Control-Allow-Origin'], o)
                self.assertEqual(headers['Vary'], 'Origin')

    def test_twitch_and_chat_routes_take_loopback_origins_only(self):
        for o in ('http://localhost:8812', 'http://127.0.0.1:8812', 'http://[::1]:8812'):
            for method, path, body in self.LOCAL_ONLY:
                code, headers, _ = self.call(method, path, body, o)
                self.assertNotEqual(code, 403, (o, method, path))
                self.assertEqual(headers['Access-Control-Allow-Origin'], o)
        for o in (HOSTED_ORIGIN, EXTRA, 'null') + LOOKALIKES[:-1]:
            for method, path, body in self.LOCAL_ONLY + (('OPTIONS', '/twitch/status', None), ('OPTIONS', '/chat/config', None)):
                code, headers, _ = self.call(method, path, body, o)
                self.assertEqual(code, 403, (o, method, path))
                self.assertIsNone(headers['Access-Control-Allow-Origin'], (o, method, path))
        code, headers, _ = self.call('OPTIONS', '/chat/config', origin='http://localhost:8812')
        self.assertEqual(code, 204)
        # no Origin (the desktop app, curl): still allowed
        self.assertEqual(self.call('GET', '/chat/config')[0], 200)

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

    def test_hosted_preflight_refused_on_twitch_routes(self):
        for o in (HOSTED_ORIGIN, EXTRA):
            self.assertEqual(self.call('OPTIONS', '/chat/config', origin=o)[0], 403)
            self.assertEqual(self.call('OPTIONS', '/colors', origin=o)[0], 204)

    def test_extra_origin_only_when_configured(self):
        game = Game()
        srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(game, game))
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        r = urllib.request.Request('http://127.0.0.1:%d/status' % srv.server_address[1], headers={'Origin': EXTRA})
        with self.assertRaises(urllib.error.HTTPError) as c:
            urllib.request.urlopen(r, timeout=5)
        self.assertEqual(c.exception.code, 403)


class HostHeader(Base):
    GOOD = ('127.0.0.1', '127.0.0.1:8814', 'localhost', 'localhost:8812', 'LOCALHOST:80', '[::1]', '[::1]:8814')
    BAD = ('evil.example', 'evil.example:8814', '127.0.0.1.evil.com', 'localhost.evil.com:80', 'localhost:evil',
           '127.0.0.1:', '::1', '[::1', 'example.com:127.0.0.1', '', 'localhost, evil.example', '127.0.0.2')

    def test_good_hosts(self):
        for h in self.GOOD:
            for method, path, body in self.SHARED[:2] + self.LOCAL_ONLY[:3]:
                self.assertEqual(self.call(method, path, body, host=h)[0], 200, (h, method, path))
            self.assertEqual(self.call('OPTIONS', '/colors', origin=HOSTED_ORIGIN, host=h)[0], 204)

    def test_bad_hosts_refused_before_anything_runs(self):
        for h in self.BAD:
            for method, path, body in self.SHARED + self.LOCAL_ONLY + (('GET', '/nothing', None), ('OPTIONS', '/colors', None)):
                code, headers, data = self.call(method, path, body, origin=None if method != 'OPTIONS' else HOSTED_ORIGIN, host=h)
                self.assertEqual(code, 403, (h, method, path))
                self.assertIsNone(headers['Access-Control-Allow-Origin'])
                if method != 'OPTIONS':
                    self.assertEqual(json.loads(data), {'error': 'host not allowed'})
        self.assertEqual(self.core.state.snapshot()['colors'], {})
        self.assertEqual(self.core.state.snapshot()['target'], None)

    def test_no_host_header(self):
        s = socket.create_connection((self.url.split('//')[1].split(':')[0], int(self.url.rsplit(':', 1)[1])), timeout=5)
        with s:
            s.sendall(b'GET /status HTTP/1.0\r\n\r\n')
            data = b''
            while chunk := s.recv(4096):
                data += chunk
        self.assertTrue(data.startswith(b'HTTP/1.0 403'), data[:40])


class AuditLog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        game = Game()
        core = Core(game, game)
        self.service = TwitchService(core, config_dir=tmp.name)
        self.lines = []
        srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(game, game, core=core, twitch=self.service,
                                                                 extra_origins=[EXTRA], audit=self.lines.append))
        self.url = 'http://127.0.0.1:%d' % srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)

    def call(self, method, path, body=None, origin='http://localhost:8812'):
        r = urllib.request.Request(self.url + path, method=method, data=None if body is None else json.dumps(body).encode())
        if origin:
            r.add_header('Origin', origin)
        try:
            with urllib.request.urlopen(r, timeout=5) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_chat_config_change_names_fields_and_origin(self):
        self.assertEqual(self.call('PUT', '/chat/config', {'tips_enabled': True, 'tips_min': 5, 'user_cooldown': 30})[0], 200)
        self.assertEqual(len(self.lines), 1)
        line = self.lines[0]
        self.assertIn('tips_enabled: false -> true (turned on)', line)
        self.assertNotIn('tips_min', line)
        self.assertIn('(from http://localhost:8812)', line)
        self.assertEqual(self.call('PUT', '/chat/config', {'tips_enabled': True, 'tips_min': 1, 'user_cooldown': 10})[0], 200)
        self.assertIn('tips_min: 5 -> 1 (lowered)', self.lines[1])
        self.assertIn('user_cooldown: 30 -> 10 (lowered)', self.lines[1])
        self.assertEqual(self.call('PUT', '/chat/config', {'tips_enabled': True, 'tips_min': 1, 'user_cooldown': 10}, origin=None)[0], 200)
        self.assertIn('nothing changed', self.lines[2])
        self.assertIn('no Origin', self.lines[2])

    def test_refused_and_bad_requests_log_nothing(self):
        self.assertEqual(self.call('PUT', '/chat/config', {'tips_enabled': True}, origin=HOSTED_ORIGIN)[0], 403)
        self.assertEqual(self.call('PUT', '/chat/config', {'nonsense': 1})[0], 400)
        self.assertEqual(self.call('POST', '/twitch/logout', origin=EXTRA)[0], 403)
        self.assertEqual(self.lines, [])

    def test_sign_in_connect_disconnect_log_lines(self):
        self.call('POST', '/twitch/logout')
        self.call('POST', '/twitch/connect')              # not signed in: 409, nothing happened
        self.call('POST', '/twitch/disconnect')
        text = '\n'.join(self.lines)
        self.assertIn('signed out of Twitch', text)
        self.assertIn('Twitch chat disconnected', text)
        self.assertNotIn('connected (from', text.replace('disconnected', ''))
        self.assertTrue(all('(from http://localhost:8812)' in l for l in self.lines), self.lines)

    def test_no_token_in_lines(self):
        secret = 'oauth:SECRETTOKEN123'
        self.service.auth.logout()
        self.call('PUT', '/chat/config', {'prefix': '!x'})
        self.call('POST', '/twitch/logout')
        self.assertTrue(self.lines)
        self.assertFalse([l for l in self.lines if secret in l or 'token' in l.lower()])

    def test_default_audit_prints(self):
        game = Game()
        with tempfile.TemporaryDirectory() as d:
            service = TwitchService(Core(game, game), config_dir=d)
            srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(game, game, twitch=service))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                r = urllib.request.Request('http://127.0.0.1:%d/twitch/disconnect' % srv.server_address[1], method='POST')
                urllib.request.urlopen(r, timeout=5).read()
        self.assertIn('Twitch chat disconnected (from no Origin', out.getvalue())

    def test_describe_change(self):
        self.assertEqual(describe_change({'a': 1, 'b': True, 'c': 'x'}, {'a': 2, 'b': False, 'c': 'x'}),
                         'a: 1 -> 2 (raised); b: true -> false (turned off)')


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
