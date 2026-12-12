"""StreamElements tips -> chat rules -> game. Fake StreamElements (a WebSocket server), fake Twitch and game."""
import json, os, stat, tempfile, unittest

from bridge.chat_rules import Config, ConfigError
from bridge.stream_tips import QUIET_LIMIT, StreamElementsTips, Tip, TipTokenStore, parse_tip, token_type
from tests.test_redemptions import Base
from tests.twitch_fakes import FakeEventSub, astro_send, astro_subscribed, astro_tip, tick, tip, until

ON = {'tips_enabled': True}
ALL_RED = {'kokiri': 'ff0000', 'goron': 'ff0000', 'zora': 'ff0000'}
TOKEN = 'overlay-SECRET-token-123'
JWT = 'eyJhbGciOiJIUzI1NiJ9.eyJTRUNSRVQiOjF9.' + 'sig' * 100


class Token(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = TipTokenStore(os.path.join(tmp.name, 'new', 'streamelements_token.json'))

    def test_saved_privately_and_deleted(self):
        self.assertIsNone(self.store.load())
        self.store.save('  %s\n' % TOKEN)
        self.assertEqual(self.store.load(), TOKEN)
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(self.store.path).st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.store.path)).st_mode), 0o700)
        self.store.delete()
        self.store.delete()
        self.assertIsNone(self.store.load())

    def test_refused_without_quoting_it(self):
        for bad in ('', 'short', 'two SECRET words here', 'SECRET\x00' * 3):
            with self.assertRaises(ValueError) as caught:
                self.store.save(bad)
            self.assertNotIn('SECRET', str(caught.exception))
        self.assertIsNone(self.store.load())

    def test_unreadable_file(self):
        os.makedirs(os.path.dirname(self.store.path))
        for content in ('nope', '[]', '{"token": 5}'):
            with open(self.store.path, 'w') as f:
                f.write(content)
            self.assertIsNone(self.store.load(), content)

    def test_which_kind(self):
        self.assertEqual((token_type(JWT), token_type(TOKEN)), ('jwt', 'apikey'))


class Parsing(unittest.TestCase):
    def test_a_paid_tip(self):
        self.assertEqual(parse_tip(tip('red', amount=4.2)), Tip('tip-1', 'Tipper', 4.2, 'USD', 'red'))

    def test_only_paid_and_approved(self):
        for data in (tip('red', status='pending'), tip('red', approved='pending'), tip('red', approved='rejected'),
                     tip('red', amount='10'), tip('red', amount=0), tip('red', amount=True),
                     tip('red', amount=float('inf')), tip('red', tip_id=''), tip('red', donation=None), None, []):
            self.assertIsNone(parse_tip(data), data)


class Settings(unittest.TestCase):
    def test_off_by_default(self):
        old = Config.from_dict({'bits_enabled': True})
        self.assertEqual((old.tips_enabled, old.tips_min), (False, 5))

    def test_bad_values(self):
        for bad in ({'tips_enabled': 1}, {'tips_min': 0}, {'tips_min': -1}, {'tips_min': '5'}, {'tips_min': True},
                    {'tips_min': float('nan')}):
            with self.assertRaises(ConfigError, msg=bad):
                Config.from_dict(bad)


class TipBase(Base):
    def setUp(self):
        super().setUp()
        self.astro = FakeEventSub()
        self.addCleanup(self.astro.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = TipTokenStore(os.path.join(tmp.name, 'streamelements_token.json'))
        self.tip_time = 0
        self.tips = self.service.tips = StreamElementsTips(
            self.store, self.service.handle_tip, connector=self.astro.connector, clock=lambda: self.tip_time,
            wait=tick, read_timeout=0.02)
        self.addCleanup(self.tips.disconnect)

    def listen_for_tips(self, **kw):
        peer = self.astro.accept()
        sent = astro_subscribed(peer, **kw)
        until(lambda: self.tips.status()['connected'])
        return peer, sent


class Rules(TipBase):
    def setUp(self):
        super().setUp()
        self.service.set_config(ON)

    def tip(self, message, amount=10, name='Tipper'):
        return self.service.handle_tip(Tip('id', name, amount, 'USD', message))

    def test_the_minimum(self):
        low = self.tip('red', amount=4.99)
        self.assertEqual((low.kind, low.reason, self.game.calls), ('ignored', 'below the minimum tip of 5', []))
        self.assertEqual(self.tip('red', amount=5).kind, 'set')   # and the low one started no cooldown

    def test_the_message_is_read_like_the_command(self):
        self.service.set_config(dict(ON, user_cooldown=0, global_cooldown=0))
        self.assertEqual(self.tip('#ff0000').colors, ALL_RED)
        self.assertEqual(self.tip('zora blue').colors, {'zora': '0000ff'})
        self.assertEqual(self.tip('!tunic zora 00f').colors, {'zora': '0000ff'})
        self.assertEqual(self.tip('love the stream').code, 'usage')
        self.assertEqual(self.tip('').code, 'usage')

    def test_the_log_entry_and_no_chat_reply(self):
        self.tip('red')
        entry = self.service.rules.log()[0]
        self.assertEqual((entry['source'], entry['user'], entry['amount'], entry['currency'], entry['reply']),
                         ('tip', 'tipper', 10, 'USD', 'skipped: tip'))

    def test_a_tipper_is_never_a_mod(self):
        self.assertEqual(self.tip('reset', name='streamer').code, 'mods_only')
        self.service.set_config(dict(ON, mods_only=True))
        self.assertEqual(self.tip('red', name='streamer').code, 'mods_only')
        self.assertEqual(self.game.calls, [])

    def test_the_same_rules_as_chat(self):
        self.service.set_config(dict(ON, user_cooldown=0, global_cooldown=0, allowed_tunics=['kokiri'],
                                     blocked_colors=['black'], min_luminance=0.05))
        for message, code in (('goron red', 'tunic_not_allowed'), ('black', 'color_blocked'),
                              ('#000011', 'color_too_dark')):
            self.assertEqual(self.tip(message).code, code, message)
        self.service.set_config(dict(ON, enabled=False))
        self.assertEqual(self.tip('red').code, 'off')
        self.service.set_config(ON)
        self.game.soh = False
        self.assertEqual(self.tip('red').code, 'no_game')
        self.assertEqual(self.game.calls, [])

    def test_cooldowns_and_the_limit_are_shared_with_chat(self):
        self.assertEqual(self.chat('!tunic red').kind, 'set')   # chat user "viewer"
        self.now = 10
        self.assertEqual(self.tip('blue', name='Viewer').code, 'cooldown')
        self.assertEqual(self.tip('blue').kind, 'set')
        self.service.set_config(dict(ON, user_cooldown=0, global_cooldown=0, max_per_minute=2))
        self.assertEqual(self.tip('red').code, 'rate_limit')

    def test_nameless_tips_are_one_viewer(self):
        self.service.set_config(dict(ON, global_cooldown=0))
        self.assertEqual(self.tip('red', name='').kind, 'set')
        self.assertEqual(self.tip('blue', name='').code, 'cooldown')
        self.assertEqual(self.service.rules.log()[0]['user'], 'anonymous')

    def test_turned_off(self):
        self.service.set_config({})
        self.assertIsNone(self.tip('red'))
        self.assertEqual((self.game.calls, self.service.rules.log()), ([], []))


class Connection(TipBase):
    def running(self):
        return self.tips.status()['running']

    def test_subscribes_and_changes_the_tunic_once(self):
        self.store.save(TOKEN)
        self.service.set_config(ON)
        self.join()
        peer, sent = self.listen_for_tips()
        self.assertEqual(self.astro.hosts, [('astro.streamelements.com', 443)])
        self.assertEqual((sent['type'], sent['data']),
                         ('subscribe', {'topic': 'channel.tips', 'token': TOKEN, 'token_type': 'apikey'}))
        astro_tip(peer, tip('red'), room='someone-else')
        astro_tip(peer, tip('red', approved='pending', tip_id='held'))
        astro_tip(peer, tip('red'))
        astro_tip(peer, tip('red'))                            # a repeat
        astro_tip(peer, tip('goron blue', name='Other', tip_id='tip-2'))
        until(lambda: len(self.service.rules.log()) == 2)
        self.assertEqual([e['text'] for e in self.service.rules.log()], ['!tunic red', '!tunic goron blue'])
        self.assertEqual(self.game.calls, [('soh', ALL_RED)])   # the second hit the global cooldown
        status = json.dumps(self.service.status())
        self.assertNotIn('SECRET', status)
        self.assertNotIn('example.com', json.dumps(self.service.rules.log()))

    def test_a_long_jwt_is_sent_whole(self):
        self.store.save(JWT)
        self.service.set_config(ON)
        self.join()
        _, sent = self.listen_for_tips()
        self.assertEqual((sent['data']['token'], sent['data']['token_type']), (JWT, 'jwt'))

    def test_needs_the_setting_a_token_and_connect(self):
        self.store.save(TOKEN)
        self.service.set_config(ON)
        self.assertFalse(self.running())          # not connected yet
        self.service.set_config({})
        self.join()
        self.assertFalse(self.running())          # setting off
        self.store.delete()
        self.service.set_config(ON)
        self.assertFalse(self.running())          # no token
        self.assertFalse(self.service.status()['tips']['has_token'])
        self.store.save(TOKEN)
        self.service.set_config(ON)
        self.listen_for_tips()
        self.service.disconnect()
        self.assertFalse(self.running())

    def test_turning_it_off_stops_listening(self):
        self.store.save(TOKEN)
        self.service.set_config(ON)
        self.join()
        self.listen_for_tips()
        self.service.set_config({})
        self.assertFalse(self.running())

    def test_a_refused_token_is_not_retried_or_echoed(self):
        self.store.save(TOKEN)
        self.service.set_config(ON)
        self.join()
        peer = self.astro.accept()
        peer.read()
        astro_send(peer, {'type': 'response', 'nonce': 'tips', 'error': 'err_unauthorized',
                          'data': {'message': 'bad token ' + TOKEN}})
        until(lambda: not self.running())
        status = self.tips.status()
        self.assertEqual(status['last_error'], 'StreamElements refused the token: save a new one')
        self.assertNotIn('SECRET', json.dumps(status))

    def test_reconnects(self):
        self.store.save(TOKEN)
        self.service.set_config(ON)
        self.join()
        peer, _ = self.listen_for_tips()
        astro_send(peer, {'type': 'reconnect', 'data': {'reconnect_token': 'r'}})
        peer, _ = self.listen_for_tips()
        peer.conn.shutdown(2)                          # dropped
        peer = self.astro.accept()
        astro_subscribed(peer)
        until(lambda: self.tips.status()['connected'])
        self.tip_time += QUIET_LIMIT                   # silence
        peer = self.astro.accept()
        astro_subscribed(peer)
        until(lambda: self.tips.status()['connected'])

    def test_other_errors_are_retried(self):
        self.store.save(TOKEN)
        self.service.set_config(ON)
        self.join()
        peer = self.astro.accept()
        peer.read()
        astro_send(peer, {'type': 'response', 'error': 'rate_limit_exceeded', 'data': {}})
        self.listen_for_tips()


if __name__ == '__main__':
    unittest.main()
