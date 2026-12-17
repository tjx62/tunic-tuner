"""The app starts what tools/live_bridge.py starts: the Project64 listener and the Twitch service (fakes, no network)."""
import json, os, socket, tempfile, time, unittest
from pathlib import Path

from app import server, settings
from app.test_server import free_port, request
from bridge import TwitchService
from bridge.twitch_auth import CLIENT_ID


class FakeAuth:
    def __init__(self, signed_in):
        self.on = signed_in

    def signed_in(self):
        return self.on


class FakeTwitch:
    """Stands in for bridge.TwitchService: no network; the sign-in is a flag."""
    signed_in = False
    made = []

    def __init__(self, core, config_dir=None, client_id=None, channel=None):
        self.core, self.config_dir, self.client_id, self.channel = core, config_dir, client_id, channel
        self.auth = FakeAuth(FakeTwitch.signed_in)
        self.chat = self
        self.joined, self.calls = False, []
        FakeTwitch.made.append(self)

    def status(self):      # both TwitchService.status() and TwitchChat.status(), as far as the app reads them
        return {'signed_in': self.auth.on, 'connected': self.joined, 'channel': self.channel or 'streamer'}

    def connect(self):
        self.calls.append('connect')
        self.joined = True

    def disconnect(self):
        self.calls.append('disconnect')
        self.joined = False


class Base(unittest.TestCase):
    factory = FakeTwitch

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        FakeTwitch.made.clear()
        FakeTwitch.signed_in = False
        self.config = dict(settings.DEFAULTS, http_port=free_port(), sail_port=free_port(), pj64_port=free_port(),
                           retroarch='127.0.0.1:%d' % free_port(), azahar='127.0.0.1:%d' % free_port())

    def start(self, **changes):
        self.config.update(changes)
        b = server.Bridge(self.config, Path(self.dir) / 'settings.json', config_dir=self.dir, twitch_factory=self.factory)
        b.start()
        self.addCleanup(b.stop)
        self.bridge, self.url = b, b.url
        return b

    def log_texts(self):
        return [line['text'] for line in json.loads(request(self.url + 'log')[1])['lines']]

    def wait_for_log(self, text):
        for _ in range(100):
            if text in self.log_texts():
                return
            time.sleep(0.05)
        self.fail('%r not in %r' % (text, self.log_texts()))


class Project64Tests(Base):
    def test_listens_logs_and_closes(self):
        b = self.start()
        self.assertIn('Waiting for the Project64 script on 127.0.0.1:%d' % self.config['pj64_port'], self.log_texts())
        script = socket.create_connection(('127.0.0.1', self.config['pj64_port']), timeout=5)
        self.addCleanup(script.close)
        self.wait_for_log('Project64 connected')
        self.assertTrue(json.loads(request(self.url + 'status')[1])['pj64'])
        self.assertEqual(request(self.url + 'colors?target=pj64', {'kokiri': '#010203'})[0], 200)
        self.assertEqual(script.recv(100), b'set kokiri 010203\n')
        script.close()
        self.wait_for_log('Project64 disconnected')
        b.stop()
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1', self.config['pj64_port']), timeout=2).close()

    def test_port_0_is_off(self):
        b = self.start(pj64_port=0)
        self.assertIsNone(b.pj64)
        self.assertEqual(request(self.url + 'colors?target=pj64', {'kokiri': '#010203'})[0], 400)

    def test_busy_port_only_turns_it_off(self):
        with socket.socket() as busy:
            busy.bind(('127.0.0.1', 0))
            busy.listen()
            b = self.start(pj64_port=busy.getsockname()[1])
        self.assertIsNone(b.pj64)
        self.assertIsNotNone(b.sail)
        self.assertTrue(any(t.startswith('PJ64 port') and 'Project64 live update is off' in t for t in self.log_texts()))
        self.assertEqual(request(self.url + 'status')[0], 200)


class TwitchTests(Base):
    def test_settings_reach_the_service(self):
        self.start(twitch_channel='SomeOne', twitch_client_id='abcdefghij0123')
        t = FakeTwitch.made[0]
        self.assertEqual((t.channel, t.client_id, t.config_dir), ('someone', 'abcdefghij0123', self.dir))
        self.assertIs(t.core, self.bridge.core)

    def test_empty_channel_means_the_signed_in_account(self):
        self.start()
        self.assertIsNone(FakeTwitch.made[0].channel)

    def test_no_auto_connect_by_default(self):
        FakeTwitch.signed_in = True
        self.start()
        self.assertEqual(FakeTwitch.made[0].calls, [])

    def test_auto_connect_when_signed_in(self):
        FakeTwitch.signed_in = True
        self.start(twitch_connect_on_start=True)
        self.assertEqual(FakeTwitch.made[0].calls, ['connect'])
        self.assertIn('Reading Twitch chat of #streamer', self.log_texts())
        self.wait_for_log('Twitch chat connected (#streamer)')
        self.bridge.stop()
        self.assertEqual(FakeTwitch.made[0].calls, ['connect', 'disconnect'])

    def test_no_auto_connect_when_not_signed_in(self):
        self.start(twitch_connect_on_start=True)
        self.assertEqual(FakeTwitch.made[0].calls, [])
        self.assertIn('Twitch: not signed in yet, so chat is not read', self.log_texts())

    def test_new_settings_need_a_restart_except_auto_connect(self):
        self.start()
        path = Path(self.dir) / 'settings.json'
        settings.save(self.config, path)
        for key, value, restart in (('twitch_connect_on_start', True, False), ('pj64_port', 1234, True),
                                    ('bind', '0.0.0.0', True), ('twitch_channel', 'abc', True)):
            body = json.loads(request(self.url + 'settings', {key: value})[1])
            self.assertEqual(body['restart_required'], restart, key)
            request(self.url + 'settings', {key: self.config[key]})
        self.assertEqual(request(self.url + 'settings', {'bind': 'localhost'})[0], 400)


class RealServiceTests(Base):
    """The real TwitchService inside the app: the core handler's routes, with the same protections."""
    factory = TwitchService

    def test_status_answers_without_signing_in(self):
        self.start()
        code, body = request(self.url + 'twitch/status')
        status = json.loads(body)
        self.assertEqual((code, status['signed_in'], status['connected']), (200, False, False))
        self.assertEqual(request(self.url + 'chat/config')[0], 200)
        self.assertEqual(request(self.url + 'chat/recent')[0], 200)
        self.assertEqual(request(self.url + 'twitch/connect', b'')[0], 409)     # not signed in

    def test_protections(self):
        self.start()
        for headers in ({'Origin': 'http://evil.example'}, {'Host': 'evil.example'}):
            self.assertEqual(request(self.url + 'twitch/status', headers=headers)[0], 403, headers)
            self.assertEqual(request(self.url + 'chat/recent', headers=headers)[0], 403, headers)
            self.assertEqual(request(self.url + 'twitch/login', b'', headers)[0], 403, headers)
        # a picker page on another localhost port is allowed, as with the CLI
        self.assertEqual(request(self.url + 'twitch/status', headers={'Origin': 'http://localhost:8812'})[0], 200)

    def test_tokens_never_leave(self):
        secrets = ('ACCESS-SECRET-1', 'REFRESH-SECRET-1')
        os.makedirs(self.dir, exist_ok=True)
        Path(self.dir, 'twitch_token.json').write_text(json.dumps(
            {'access_token': secrets[0], 'refresh_token': secrets[1], 'client_id': CLIENT_ID, 'login': 'streamer',
             'user_id': '1', 'scopes': ['chat:read']}), encoding='utf-8')
        self.start()
        seen = [request(self.url + r)[1].decode() for r in ('twitch/status', 'chat/config', 'chat/recent', 'log', 'settings')]
        seen += self.log_texts()
        self.assertEqual(json.loads(seen[0])['signed_in'], True)
        for text in seen:
            for secret in secrets:
                self.assertNotIn(secret, text)


if __name__ == '__main__':
    unittest.main()
