import contextlib, io, json, os, tempfile, time, unittest

from bridge.twitch_auth import CLIENT_ID, SCOPES, TokenStore, TwitchAuth
from bridge.twitch_eventsub import MOCK_ENV, PING, PONG, TwitchEventSub, effective_version, mock_server, parse_time
from tests.twitch_fakes import FakeEventSub, FakeHelix, FakeOAuth, frame, hype_train, until

REDEEM = 'channel.channel_points_custom_reward_redemption.add'
CHEER = 'channel.cheer'
BOTH = [(REDEEM, '1', {}), (CHEER, '1', {})]


class Base(unittest.TestCase):
    scopes = SCOPES.split()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.twitch, self.server, self.now, self.events, self.waits = FakeOAuth(), FakeEventSub(), 0.0, [], []
        self.twitch.scopes = list(self.scopes)
        self.helix = FakeHelix(self.twitch)
        self.auth = TwitchAuth(TokenStore(os.path.join(tmp.name, 't.json')), http=self.helix,
                               wait=lambda cancel, s: cancel.is_set())
        self.auth.poll(self.auth.request_code())
        self.client = self.make(BOTH)
        self.addCleanup(self.server.close)

    def make(self, subscriptions, on_event=None):
        client = TwitchEventSub(self.auth, on_event or (lambda kind, event: self.events.append((kind, event))),
                                subscriptions, connector=self.server.connector, clock=lambda: self.now,
                                wait=self.wait, http=self.helix, read_timeout=0.02)
        self.addCleanup(client.disconnect)
        return client

    def wait(self, stop, seconds):
        self.waits.append(seconds)
        return stop.wait(0.01)

    def start(self, **welcome):
        self.client.connect()
        peer = self.server.accept()
        peer.welcome(**welcome)
        until(lambda: self.client.status()['connected'])
        return peer

    def stopped(self):
        until(lambda: not self.client.status()['running'])
        return self.client.status()

    def error_has(self, text):
        until(lambda: text in (self.client.status()['last_error'] or ''))

    def states(self):
        return [s['status'] for s in self.client.status()['subscriptions']]


class Connecting(Base):
    def test_handshake_welcome_and_subscribe(self):
        peer = self.start()
        self.assertEqual(self.server.hosts, [('eventsub.wss.twitch.tv', 443)])
        self.assertEqual(peer.request, 'GET /ws HTTP/1.1')
        self.assertEqual((peer.headers['host'], peer.headers['upgrade'], peer.headers['sec-websocket-version']),
                         ('eventsub.wss.twitch.tv', 'websocket', '13'))
        self.assertEqual([body for _, body in self.helix.subscribed], [
            {'type': kind, 'version': '1', 'condition': {'broadcaster_user_id': '1234'},
             'transport': {'method': 'websocket', 'session_id': 'session-1'}} for kind in (REDEEM, CHEER)])
        self.assertEqual(self.helix.subscribed[0][0],
                         {'Authorization': 'Bearer access-SECRET-1', 'Client-Id': CLIENT_ID})
        self.assertEqual(self.client.status(), {
            'running': True, 'connected': True, 'session': 'session-1', 'last_error': None, 'notice': None,
            'subscriptions': [{'type': REDEEM, 'version': '1', 'status': 'enabled'},
                              {'type': CHEER, 'version': '1', 'status': 'enabled'}]})
        self.client.disconnect()
        self.assertEqual((self.client.status()['running'], self.client.status()['connected']), (False, False))
        self.assertIsNone(peer.read())

    def test_callers_condition_is_kept(self):
        self.client = self.make([(REDEEM, '1', {'reward_id': 'r1'})])
        self.start()
        self.assertEqual(self.helix.subscribed[0][1]['condition'],
                         {'reward_id': 'r1', 'broadcaster_user_id': '1234'})

    def test_a_wrong_accept_key_is_refused(self):
        self.client.connect()
        self.server.accept(accept_key='bm90IHRoZSBrZXk=')
        self.error_has('refused the WebSocket handshake')
        self.assertEqual(self.helix.subscribed, [])

    def test_401_refreshes_once(self):
        self.helix.replies = [(401, {'message': 'Invalid OAuth token'})]
        self.start()
        self.assertEqual([h['Authorization'] for h, _ in self.helix.subscribed],
                         ['Bearer access-SECRET-1', 'Bearer access-SECRET-2', 'Bearer access-SECRET-2'])
        self.assertEqual(self.twitch.n, 2)

    def test_a_second_401_gives_up(self):
        self.helix.replies = [(401, {})] * 2
        self.client.connect()
        self.server.accept().welcome()
        self.assertIn('sign in again', self.stopped()['last_error'])
        self.assertEqual((len(self.helix.subscribed), self.twitch.n), (2, 2))

    def test_one_refused_subscription_leaves_the_other(self):
        self.helix.replies = [(403, {'message': 'subscription missing proper authorization'})]
        self.start()
        self.assertEqual(self.states(), ['refused', 'enabled'])
        self.assertIn('HTTP 403', self.client.status()['last_error'])

    def test_all_refused_gives_up(self):
        self.helix.replies = [(403, {}), (403, {})]
        self.client.connect()
        self.server.accept().welcome()
        self.assertIn('HTTP 403', self.stopped()['last_error'])

    def test_already_subscribed_counts_and_a_server_error_retries(self):
        self.helix.replies = [(503, {})]
        self.client.connect()
        self.server.accept().welcome()
        second = self.server.accept()          # the 503 ended the first try
        self.helix.replies = [(409, {})]
        second.welcome('session-2')
        until(lambda: self.client.status()['connected'])
        self.assertEqual(self.states(), ['enabled', 'enabled'])


class OldSignIn(Base):
    scopes = ['chat:read', 'chat:edit']

    def test_says_to_sign_in_again_without_connecting(self):
        self.client.connect()
        status = self.stopped()
        self.assertEqual(status['notice'], 'Sign in again to enable channel points and bits')
        self.assertEqual(status['last_error'], status['notice'])
        self.assertEqual(self.states(), ['needs_sign_in', 'needs_sign_in'])
        self.assertEqual((self.server.hosts, self.helix.subscribed), ([], []))
        self.assertTrue(self.auth.can_post())   # chat is unaffected

    def test_only_what_is_allowed_is_asked_for(self):
        self.twitch.scopes = ['chat:read', 'bits:read']
        self.start()
        self.assertEqual([body['type'] for _, body in self.helix.subscribed], [CHEER])
        self.assertEqual(self.states(), ['needs_sign_in', 'enabled'])
        self.assertEqual(self.client.status()['notice'], 'Sign in again to enable channel points')


HYPE = [(kind, '2', {}) for kind in ('channel.hype_train.begin', 'channel.hype_train.progress',
                                      'channel.hype_train.end')]


class HypeTrain(Base):
    scopes = SCOPES.split()

    def setUp(self):
        super().setUp()
        self.lost = []
        self.client = self.make(HYPE)
        self.client.on_lost = lambda: self.lost.append(1)

    def test_subscribes_to_v2_of_all_three(self):
        self.start()
        self.assertEqual([(b['type'], b['version'], b['condition']) for _, b in self.helix.subscribed],
                         [(kind, '2', {'broadcaster_user_id': '1234'}) for kind, _, _ in HYPE])
        self.assertEqual(self.states(), ['enabled'] * 3)
        self.assertIn('channel:read:hype_train', SCOPES.split())

    def test_notifications_reach_the_callback_and_other_versions_do_not(self):
        peer = self.start()
        peer.notify(HYPE[0][0], hype_train('begin'), version='1')
        peer.notify(HYPE[0][0], hype_train('begin'), version='9')
        peer.notify(HYPE[0][0], hype_train('begin'), version='2')
        peer.notify(HYPE[2][0], hype_train('end'), version='2')
        until(lambda: len(self.events) == 2)
        self.assertEqual([kind for kind, _ in self.events], [HYPE[0][0], HYPE[2][0]])

    def test_a_lost_session_is_reported(self):
        peer = self.start()
        peer.raw(frame(8, b'\x0f\xa3'))   # Twitch closes the session
        until(lambda: self.lost)
        self.client.disconnect()

    def test_disconnect_is_reported_once(self):
        self.start()
        self.client.disconnect()
        time.sleep(0.1)
        self.assertEqual(self.lost, [1])


class HypeTrainOldSignIn(Base):
    scopes = ['chat:read', 'chat:edit', 'channel:read:redemptions', 'bits:read']

    def test_says_to_sign_in_again(self):
        self.client = self.make(HYPE)
        self.client.connect()
        status = self.stopped()
        self.assertEqual(status['notice'], 'Sign in again to enable hype train')
        self.assertEqual(self.states(), ['needs_sign_in'] * 3)
        self.assertEqual(self.helix.subscribed, [])


class Messages(Base):
    def test_notifications_reach_the_callback(self):
        peer = self.start()
        peer.send('session_keepalive')
        peer.notify(CHEER, {'bits': 100})
        peer.notify(REDEEM, {'user_input': 'x' * 70000})   # a 64-bit frame length
        until(lambda: len(self.events) == 2)
        self.assertEqual(self.events[0], (CHEER, {'bits': 100}))
        self.assertEqual(len(self.events[1][1]['user_input']), 70000)

    def test_fragments_with_a_ping_in_between(self):
        peer = self.start()
        data = peer.message('notification', {'subscription': {'type': CHEER}, 'event': {'message': 'é' * 200}})
        peer.raw(frame(1, data[:7], fin=False) + frame(PING, b'are you there') + frame(0, data[7:150], fin=False))
        self.assertEqual(peer.read(), (PONG, b'are you there'))
        rest = frame(0, data[150:])                         # the last one arrives in pieces
        for i in range(0, len(rest), 40):
            peer.raw(rest[i:i + 40])
            time.sleep(0.005)
        until(lambda: self.events)
        self.assertEqual(self.events, [(CHEER, {'message': 'é' * 200})])

    def test_duplicates_and_old_messages_are_dropped(self):
        peer = self.start()
        peer.notify(CHEER, {'n': 1}, message_id='same')
        peer.notify(CHEER, {'n': 1}, message_id='same')
        old = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 601))
        peer.notify(CHEER, {'n': 2}, timestamp=old)
        peer.notify(CHEER, {'n': 3}, timestamp='junk')
        recent = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 540))
        peer.notify(CHEER, {'n': 4}, timestamp=recent)
        until(lambda: len(self.events) == 2)
        self.assertEqual([e['n'] for _, e in self.events], [1, 4])

    def test_a_failing_callback_keeps_the_connection(self):
        def broken(kind, event):
            self.events.append(event)
            raise RuntimeError('boom')
        self.client = self.make(BOTH, broken)
        peer = self.start()
        peer.notify(CHEER, {})
        peer.notify(CHEER, {})
        until(lambda: len(self.events) == 2)
        self.error_has('could not handle an event (RuntimeError)')
        self.assertTrue(self.client.status()['connected'])

    def test_revocation_shows_in_status(self):
        peer = self.start()
        peer.send('revocation', {'subscription': {'type': CHEER, 'status': 'authorization_revoked'}})
        self.error_has('revoked channel.cheer')
        self.assertEqual(self.states(), ['enabled', 'authorization_revoked'])


class Reconnecting(Base):
    def test_keepalive_timeout(self):
        first = self.start(keepalive=10)
        self.now = 14
        first.send('session_keepalive')
        first.notify(CHEER, {})
        until(lambda: self.events)
        self.now = 28             # 14 s of quiet: still within 10 + the grace
        time.sleep(0.1)
        self.assertEqual(len(self.server.hosts), 1)
        first.raw(frame(PING, b''))   # a ping is not a sign of life
        self.assertEqual(first.read(), (PONG, b''))
        self.now = 30
        second = self.server.accept()
        second.welcome('session-2')
        until(lambda: self.client.status()['session'] == 'session-2')
        until(lambda: len(self.helix.subscribed) == 4)   # a new session subscribes again
        self.assertIsNone(first.read())

    def test_no_welcome(self):
        self.client.connect()
        self.server.accept()
        until(lambda: self.server.hosts)
        time.sleep(0.05)
        self.now = 16
        self.server.accept()
        self.error_has('no welcome')

    def test_close_frame_reconnects_with_backoff(self):
        self.client.connect()
        for _ in range(3):
            peer = self.server.accept()
            peer.raw(frame(8, b'\x0f\xa3'))
            self.assertEqual(peer.read(), (8, b'\x0f\xa3'))
        until(lambda: len(self.waits) >= 3)
        self.assertEqual(self.waits[:3], [1, 2, 4])
        self.error_has('code 4003')

    def test_session_reconnect_keeps_subscriptions(self):
        old = self.start()
        old.send('session_reconnect', {'session': {
            'id': 'session-1', 'reconnect_url': 'wss://other.wss.twitch.tv:443/ws?token=a%2Bb&x=1'}})
        new = self.server.accept()
        self.assertEqual(new.request, 'GET /ws?token=a%2Bb&x=1 HTTP/1.1')
        self.assertEqual(self.server.hosts[1], ('other.wss.twitch.tv', 443))
        old.notify(CHEER, {'n': 1}, message_id='both')     # still read before the new welcome
        new.welcome('session-1')
        self.assertEqual(old.read(), (8, b'\x03\xe8'))     # only now is the old one closed
        self.assertIsNone(old.read())
        new.notify(CHEER, {'n': 1}, message_id='both')
        new.notify(CHEER, {'n': 2})
        until(lambda: len(self.events) == 2)
        self.assertEqual([e['n'] for _, e in self.events], [1, 2])
        self.assertEqual(len(self.helix.subscribed), 2)    # not subscribed again
        self.assertEqual((self.client.status()['connected'], self.states()), (True, ['enabled', 'enabled']))

    def test_a_reconnect_address_elsewhere_is_not_followed(self):
        for url in ('wss://evil.example/ws', 'ws://eventsub.wss.twitch.tv/ws'):
            with self.subTest(url):
                self.server.hosts.clear()
                peer = self.start()
                peer.send('session_reconnect', {'session': {'reconnect_url': url}})
                self.server.accept()   # starts over at the usual address
                self.assertEqual({h for h, _ in self.server.hosts}, {'eventsub.wss.twitch.tv'})
                self.client.disconnect()


class Secrets(Base):
    def test_no_token_in_status_or_output(self):
        seen, output = [], io.StringIO()

        def check():
            seen.append(json.dumps(self.client.status()))

        def leaky(method, url, **k):
            if 'json_body' in k:
                raise ValueError('Invalid header value %r' % k['headers']['Authorization'])
            return self.helix(method, url, **k)

        self.client.wait = lambda stop, s: stop.wait(5)   # no retries to get in the way
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            self.client.http = leaky
            self.client.connect()
            self.server.accept().welcome()
            self.error_has('ValueError')
            check()
            self.client.disconnect()
            self.client.http = self.helix
            self.helix.replies = [(401, {})] * 2
            self.client.connect()
            self.server.accept().welcome()
            self.stopped()
            check()
            self.twitch.valid.clear()
            self.twitch.refresh_tokens.clear()
            self.client.connect()
            self.stopped()
            check()
        self.assertNotIn('SECRET', ''.join(seen) + output.getvalue())
        self.assertIn('sign in again', seen[-1])


class Times(unittest.TestCase):
    def test_twitch_timestamps(self):
        self.assertEqual(parse_time('1970-01-02T00:00:01.634234626Z'), 86401)
        self.assertIsNone(parse_time(None))
        self.assertIsNone(parse_time('soon'))


class MockServer(unittest.TestCase):
    def test_off_unless_a_loopback_host_and_port_is_given(self):
        self.assertIsNone(mock_server({}))
        for value in ('', '8791', 'eventsub.wss.twitch.tv:443', '10.0.0.5:8791', '127.0.0.1:0', '127.0.0.1:x'):
            self.assertIsNone(mock_server({MOCK_ENV: value}), value)
        self.assertEqual(mock_server({MOCK_ENV: '127.0.0.1:8791'}), ('127.0.0.1', 8791))
        self.assertEqual(mock_server({MOCK_ENV: ' localhost:9 '}), ('localhost', 9))

    def test_the_mock_gets_hype_train_v1_and_real_twitch_v2(self):
        mock = ('127.0.0.1', 8791)
        self.assertEqual(effective_version('channel.hype_train.begin', '2', mock), '1')
        self.assertEqual(effective_version('channel.hype_train.begin', '2', None), '2')
        self.assertEqual(effective_version('channel.cheer', '1', mock), '1')


if __name__ == '__main__':
    unittest.main()
