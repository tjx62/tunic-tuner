import json, os, stat, sys, tempfile, threading, unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from bridge.twitch_auth import (AuthError, TokenStore, TwitchAuth, default_config_dir, http_json,
                                CLIENT_ID, DEVICE_GRANT, SCOPES, TOKEN_URL)
from tests.twitch_fakes import FakeOAuth, until


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, 'sub', 'twitch_token.json')
        self.twitch, self.now, self.waits = FakeOAuth(), 0.0, []
        self.auth = TwitchAuth(TokenStore(self.path), http=self.twitch, clock=lambda: self.now, wait=self.wait)

    def wait(self, cancel, seconds):
        self.waits.append(seconds)
        self.now += seconds
        return cancel.is_set()

    def sign_in(self):
        return self.auth.poll(self.auth.request_code())


class DeviceFlow(Base):
    def test_success_saves_a_private_file(self):
        self.assertEqual(self.sign_in(), 'streamer')
        self.assertEqual(self.twitch.calls[0][2], {'client_id': CLIENT_ID,
                         'scopes': 'chat:read chat:edit channel:read:redemptions bits:read channel:read:hype_train'})
        poll = self.twitch.calls[1]
        self.assertEqual((poll[1], poll[2]['grant_type'], poll[2]['device_code']),
                         (TOKEN_URL, DEVICE_GRANT, 'DEVICE-SECRET'))
        self.assertEqual((self.auth.signed_in(), self.auth.login_name()), (True, 'streamer'))
        if sys.platform != 'win32':
            self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

    def test_pending_and_slow_down(self):
        self.twitch.polls = [(400, {'status': 400, 'message': 'authorization_pending'}),
                             (400, {'status': 400, 'message': 'slow_down'}),
                             (400, {'error': 'authorization_pending'}), (503, {})]
        self.assertEqual(self.sign_in(), 'streamer')
        self.assertEqual(self.waits, [5, 5, 10, 10, 10])

    def test_expired_and_refused(self):
        for message, want in (('expired_token', 'expired'), ('invalid device code', 'expired'),
                              ('access_denied', 'refused')):
            with self.subTest(message):
                self.twitch.polls = [(400, {'message': message})]
                with self.assertRaisesRegex(AuthError, want):
                    self.sign_in()
                self.assertFalse(self.auth.signed_in())

    def test_local_deadline(self):
        self.twitch.device['expires_in'] = 12
        self.twitch.polls = [(400, {'message': 'authorization_pending'})] * 10
        with self.assertRaisesRegex(AuthError, 'expired'):
            self.sign_in()
        self.assertEqual(len(self.waits), 3)

    def test_start_login_shows_the_code_and_finishes(self):
        self.auth.wait = lambda cancel, s: cancel.wait(0.01)
        shown = self.auth.start_login()
        self.assertEqual(sorted(shown), ['expires_in', 'user_code', 'verification_uri'])
        until(lambda: self.auth.pending() is None)
        self.assertEqual((self.auth.signed_in(), self.auth.error), (True, None))

    def test_logout_cancels_a_waiting_sign_in(self):
        gate = threading.Event()
        self.auth.wait = lambda cancel, s: gate.wait(5) and cancel.is_set()
        self.auth.start_login()
        self.auth.logout()
        gate.set()
        self.assertIsNone(self.auth.pending())
        self.assertFalse(os.path.exists(self.path))


class Session(Base):
    def test_not_signed_in(self):
        with self.assertRaisesRegex(AuthError, 'not signed in'):
            self.auth.session()

    def test_valid_then_refreshed(self):
        self.sign_in()
        self.assertEqual(self.auth.session(), ('access-SECRET-1', 'streamer'))
        del self.twitch.valid['access-SECRET-1']
        self.assertEqual(self.auth.session(), ('access-SECRET-2', 'streamer'))
        refresh = [c[2] for c in self.twitch.calls if c[2].get('grant_type') == 'refresh_token']
        self.assertEqual(refresh, [{'client_id': CLIENT_ID, 'grant_type': 'refresh_token',
                                    'refresh_token': 'refresh-SECRET-1'}])
        self.assertEqual(self.auth.tokens()['refresh_token'], 'refresh-SECRET-2')   # single use: new one kept

    def test_refresh_of_an_already_replaced_token_spends_nothing(self):
        self.sign_in()
        self.auth.refresh('access-SECRET-1')
        self.auth.refresh('access-SECRET-1')
        self.assertEqual(self.twitch.n, 2)

    def test_dead_refresh_token_signs_out(self):
        self.sign_in()
        self.twitch.valid.clear()
        self.twitch.refresh_tokens.clear()
        with self.assertRaisesRegex(AuthError, 'sign in again') as e:
            self.auth.session()
        self.assertNotIn('SECRET', str(e.exception))
        self.assertFalse(self.auth.signed_in())

    def test_validate_failure_keeps_the_sign_in(self):
        self.sign_in()
        self.auth.http = lambda *a, **k: (500, {})
        with self.assertRaises(OSError):
            self.auth.session()
        self.assertTrue(self.auth.signed_in())

    def test_token_still_invalid_after_refresh(self):
        self.sign_in()
        self.auth.http = lambda m, url, **k: self.twitch(m, url, **k) if url == TOKEN_URL else (401, {})
        with self.assertRaisesRegex(AuthError, 'rejected'):
            self.auth.session()

    def test_another_apps_token_and_junk_files_are_ignored(self):
        self.sign_in()
        self.assertFalse(TwitchAuth(self.auth.store, client_id='other').signed_in())
        for junk in ('nonsense', '[]', '{"access_token": 1}'):
            with open(self.path, 'w') as f:
                f.write(junk)
            self.assertFalse(self.auth.signed_in())


class Scopes(Base):
    def test_a_new_sign_in_has_everything_and_keeps_the_user_id(self):
        self.twitch.scopes = SCOPES.split()
        self.sign_in()
        self.assertEqual((self.auth.can_post(), self.auth.can_read_redemptions(), self.auth.can_read_bits()),
                         (True, True, True))
        self.assertEqual(self.auth.user_id(), '1234')
        self.auth.refresh('access-SECRET-1')   # a refresh keeps both
        self.assertEqual((self.auth.user_id(), self.auth.can_read_bits()), ('1234', True))

    def test_an_old_sign_in_still_works_without_the_new_scopes(self):
        self.sign_in()                         # the fake grants chat only
        data = self.auth.store.load()
        del data['user_id']                    # as an older bridge saved it
        self.auth.store.save(data)
        self.assertIsNone(self.auth.user_id())
        self.assertEqual(self.auth.session(), ('access-SECRET-1', 'streamer'))
        self.assertEqual((self.auth.can_post(), self.auth.can_read_redemptions(), self.auth.can_read_bits()),
                         (True, False, False))
        self.assertEqual(self.auth.user_id(), '1234')   # learned from validate

    def test_signed_out_has_no_scopes(self):
        self.assertEqual((self.auth.can_read_redemptions(), self.auth.can_read_bits(), self.auth.user_id()),
                         (False, False, None))


class Store(Base):
    def test_the_file_is_not_deleted_or_replaced_while_being_read(self):
        """Windows refuses both while the file is open, and status is read while the sign-in changes."""
        store = self.auth.store
        data = {'access_token': 'a', 'refresh_token': 'r'}
        for change, name in ((store.delete, 'remove'), (lambda: store.save(data), 'replace')):
            store.save(data)
            reading, finish, open_now = threading.Event(), threading.Event(), []
            load, real = json.load, getattr(os, name)

            def slow_load(f):
                open_now.append(1)
                reading.set()
                finish.wait(0.2)
                result = load(f)
                open_now.pop()
                return result

            def like_windows(*a):
                if open_now:
                    raise PermissionError(13, 'the file is in use')
                real(*a)

            with mock.patch('json.load', slow_load), mock.patch('os.' + name, like_windows):
                reader = threading.Thread(target=store.load)
                reader.start()
                self.assertTrue(reading.wait(5))
                try:
                    change()
                finally:
                    finish.set()
                    reader.join()


class Plumbing(unittest.TestCase):
    def test_config_dir(self):
        self.assertEqual(default_config_dir({'APPDATA': os.path.abspath('/a')}, windows=True),
                         os.path.join(os.path.abspath('/a'), 'tunic-picker-bridge'))
        self.assertEqual(default_config_dir({'XDG_CONFIG_HOME': os.path.abspath('/x')}, windows=False),
                         os.path.join(os.path.abspath('/x'), 'tunic-picker-bridge'))
        self.assertEqual(default_config_dir({}, windows=False),
                         os.path.join(os.path.expanduser('~'), '.config', 'tunic-picker-bridge'))

    def test_http_json_sends_json(self):
        seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                seen.append((self.headers['Content-Type'], self.headers['Client-Id'],
                             json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                self.send_response(202)
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'{}')

        srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        got = http_json('POST', 'http://127.0.0.1:%d/' % srv.server_address[1], headers={'Client-Id': 'c'},
                        json_body={'a': {'b': 1}})
        self.assertEqual(got, (202, {}))
        self.assertEqual(seen, [('application/json', 'c', {'a': {'b': 1}})])

    def test_http_json_against_a_local_server(self):
        seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                seen.append(parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode()))
                body = json.dumps({'message': 'authorization_pending'}).encode()
                self.send_response(400)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        got = http_json('POST', 'http://127.0.0.1:%d/' % srv.server_address[1], form={'scopes': 'chat:read'})
        self.assertEqual(got, (400, {'message': 'authorization_pending'}))
        self.assertEqual(seen, [{'scopes': ['chat:read']}])
