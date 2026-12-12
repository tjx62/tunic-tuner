"""Bits cheers -> chat rules -> game. Fake Twitch (HTTP, IRC, EventSub) and a fake game."""
import json, unittest

from bridge.chat_rules import Config, ConfigError, strip_cheermotes
from bridge.twitch_auth import SCOPES
from bridge.twitch_eventsub import CHEER, REDEMPTION
from tests.test_redemptions import NO_HYPE, ON as REDEMPTIONS_ON, Base
from tests.twitch_fakes import cheer, redemption, until

ON = dict(NO_HYPE, bits_enabled=True)
ALL_RED = {'kokiri': 'ff0000', 'goron': 'ff0000', 'zora': 'ff0000'}


class Stripping(unittest.TestCase):
    def test_cheermotes_go(self):
        for text, left in (('Cheer100 red', 'red'), ('red BibleThump50 cheer1', 'red'),
                           ('4Head100 zora Kappa10 blue uni1', 'zora blue'),
                           ('SomeChannelEmote500 red', 'red'),      # not a known one: the generic pattern
                           ('Cheer100\U000e0000 red', 'red'), ('Cheer100', ''), ('', '')):
            self.assertEqual(strip_cheermotes(text), left, text)

    def test_colors_that_look_like_cheermotes_stay(self):
        for text in ('ff0000', 'f00', 'abc123', 'FF8800', '#ff0000', 'red', 'cheer', '100'):
            self.assertEqual(strip_cheermotes(text), text)
        self.assertEqual(strip_cheermotes('Cheer100 team2', {'team2': '0000ff'}), 'team2')


class Settings(unittest.TestCase):
    def test_defaults_and_old_files(self):
        old = Config.from_dict({'prefix': '!color', 'redemptions_enabled': True})
        self.assertEqual((old.bits_enabled, old.bits_min), (False, 100))

    def test_bad_values(self):
        for bad in ({'bits_enabled': 'yes'}, {'bits_min': 0}, {'bits_min': -5}, {'bits_min': 1.5},
                    {'bits_min': '100'}, {'bits_min': True}):
            with self.assertRaises(ConfigError, msg=bad):
                Config.from_dict(bad)


class Rules(Base):
    def setUp(self):
        super().setUp()
        self.service.set_config(ON)

    def cheer(self, message, **kw):
        return self.service.handle_event(CHEER, cheer(message, **kw))

    def test_the_minimum(self):
        low = self.cheer('Cheer99 red', bits=99)
        self.assertEqual((low.kind, low.reason), ('ignored', 'below the minimum of 100 bits'))
        entry = self.service.rules.log()[0]
        self.assertEqual((entry['source'], entry['bits'], entry['reply'], self.game.calls),
                         ('bits', 99, 'skipped: off', []))
        self.assertEqual(self.cheer('Cheer100 red', bits=100).kind, 'set')   # and the low one started no cooldown
        self.assertEqual(self.game.calls, [('soh', ALL_RED)])
        self.service.set_config(dict(ON, bits_min=1, user_cooldown=0, global_cooldown=0))
        self.assertEqual(self.cheer('Cheer1 blue', bits=1).kind, 'set')

    def test_with_or_without_the_prefix(self):
        self.service.set_config(dict(ON, user_cooldown=0, global_cooldown=0))
        for message in ('Cheer100 zora blue', 'Cheer100 !tunic zora blue', '!TUNIC Cheer50 zora Cheer50 blue',
                        'zora blue Cheer100'):
            self.assertEqual(self.cheer(message).colors, {'zora': '0000ff'}, message)
        self.assertEqual(self.cheer('Cheer100 ff0000').colors, ALL_RED)
        self.assertEqual(self.cheer('Cheer100').code, 'usage')
        self.assertEqual(self.cheer('Cheer100 great stream').code, 'usage')

    def test_the_same_rules_as_chat(self):
        self.service.set_config(dict(ON, user_cooldown=0, global_cooldown=0, allowed_tunics=['kokiri'],
                                     blocked_colors=['black'], min_luminance=0.05))
        for message, code in (('goron red', 'tunic_not_allowed'), ('black', 'color_blocked'),
                              ('#000011', 'color_too_dark'), ('reset', 'mods_only')):
            self.assertEqual(self.cheer('Cheer100 ' + message).code, code, message)
        self.service.set_config(dict(ON, enabled=False))
        self.assertEqual(self.cheer('Cheer100 red').code, 'off')
        self.service.set_config(ON)
        self.game.soh = False
        self.assertEqual(self.cheer('Cheer100 red').code, 'no_game')
        self.assertEqual(self.game.calls, [])

    def test_cooldowns_are_shared_with_chat_and_rewards(self):
        self.service.set_config(dict(ON, **REDEMPTIONS_ON))
        self.assertEqual(self.chat('!tunic red').kind, 'set')
        self.now = 10
        self.assertEqual(self.cheer('Cheer100 blue').code, 'cooldown')
        self.now = 40
        self.assertEqual(self.cheer('Cheer100 blue').kind, 'set')
        self.now = 42
        self.assertEqual(self.redeem('red', user='other').code, 'global_cooldown')
        self.now = 50
        self.assertEqual(self.chat('!tunic red').code, 'cooldown')

    def test_the_per_minute_limit_is_shared(self):
        self.service.set_config(dict(ON, user_cooldown=0, global_cooldown=0, max_per_minute=1))
        self.chat('!tunic red')
        self.assertEqual(self.cheer('Cheer100 blue').code, 'rate_limit')

    def test_anonymous_cheers_are_one_viewer_and_are_not_answered(self):
        self.service.set_config(dict(ON, global_cooldown=0))
        self.assertEqual(self.cheer('Cheer100 red', user=None).kind, 'set')
        self.assertEqual(self.cheer('Cheer100 blue', user=None).code, 'cooldown')
        self.assertEqual(self.cheer('Cheer100 blue', user='anonymous').kind, 'set')
        first, second, _ = self.service.rules.log()
        self.assertEqual((first['user'], first['source'], second['reply']),
                         ('anonymous', 'bits', 'skipped: anonymous'))

    def test_disabled(self):
        self.service.set_config(NO_HYPE)
        self.assertIsNone(self.cheer('Cheer100 red'))
        self.assertEqual((self.game.calls, self.service.rules.log()), ([], []))

    def test_ordinary_chat_creates_no_log_entry_or_reply(self):
        self.assertEqual(self.chat('hello').kind, 'ignored')
        self.assertEqual(self.service.rules.log(), [])

    def test_broken_events_are_ignored(self):
        for broken in ({}, cheer('red', bits=None), cheer('red', bits='100'), cheer('red', bits=0),
                       dict(cheer('red'), user_login=None)):
            self.assertIsNone(self.service.handle_event(CHEER, broken))
        self.assertEqual(self.game.calls, [])


class Connection(Base):
    def subscribed(self):
        return [b['type'] for _, b in self.helix.subscribed]

    def test_listens_answers_and_does_not_handle_the_chat_copy(self):
        self.service.set_config(ON)
        client = self.join()
        peer = self.listen()
        self.assertEqual([(b['type'], b['version'], b['condition']) for _, b in self.helix.subscribed],
                         [(CHEER, '1', {'broadcaster_user_id': '1234'})])
        client.say('viewer', '!tunic red Cheer100', tags=';bits=100')       # the cheer, as chat shows it
        peer.notify(CHEER, cheer('Cheer100'))
        self.assertEqual(client.read(1), [
            'PRIVMSG #streamer :@Viewer put [tunic] <color> in your cheer message, e.g. red or zora blue'])
        peer.notify(CHEER, cheer('!tunic red Cheer100'))
        until(lambda: self.game.calls)
        self.assertEqual([e['source'] for e in self.service.rules.log()], ['bits', 'bits'])
        status = self.service.status()
        self.assertEqual((status['bits_enabled'], status['missing_scopes'], status['eventsub']['notice']),
                         (True, [], None))
        self.assertNotIn('SECRET', json.dumps(status))

    def test_turning_it_on_while_listening_to_rewards_subscribes_again(self):
        self.service.set_config(REDEMPTIONS_ON)
        self.join()
        self.listen()
        self.assertEqual(self.subscribed(), [REDEMPTION])
        self.service.set_config(dict(REDEMPTIONS_ON, **ON))
        peer = self.listen()
        self.assertEqual(self.subscribed(), [REDEMPTION, REDEMPTION, CHEER])
        peer.notify(CHEER, cheer('Cheer100 red'))
        peer.notify(REDEMPTION, redemption('blue', user='other'))
        until(lambda: len(self.service.rules.log()) == 2)

    def test_off_means_no_subscription(self):
        self.join()
        self.assertFalse(self.running())
        self.service.set_config(ON)
        self.listen()
        self.service.set_config(NO_HYPE)
        self.assertFalse(self.running())


class NoBitsScope(Base):
    scopes = [s for s in SCOPES.split() if s != 'bits:read']

    def test_status_says_sign_in_again(self):
        self.service.set_config(ON)
        client = self.join()
        self.assertFalse(self.running())
        status = self.service.status()
        self.assertEqual((status['missing_scopes'], status['eventsub']['notice']),
                         (['bits:read'], 'Sign in again to enable bits'))
        client.say('viewer', '!tunic red', tags=';bits=100')    # nobody else will hear it: chat still reads it
        until(lambda: self.game.calls)
        self.assertEqual(self.helix.subscribed, [])

    def test_rewards_still_work(self):
        self.service.set_config(dict(REDEMPTIONS_ON, **ON))
        self.join()
        self.listen()
        self.assertEqual([b['type'] for _, b in self.helix.subscribed], [REDEMPTION])
        self.assertEqual(self.service.status()['eventsub']['notice'], 'Sign in again to enable bits')


if __name__ == '__main__':
    unittest.main()
