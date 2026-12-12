"""Channel point rewards -> chat rules -> game. Fake Twitch (HTTP, IRC, EventSub) and a fake game."""
import json, os, tempfile, unittest

from bridge import Core
from bridge.chat_rules import Config, ConfigError, Message
from bridge.twitch_auth import SCOPES, TokenStore, TwitchAuth
from bridge.twitch_chat import TwitchChat
from bridge.twitch_eventsub import REDEMPTION, TwitchEventSub
from bridge.twitch_service import VANILLA, TwitchService
from tests.twitch_fakes import FakeEventSub, FakeHelix, FakeIRC, FakeOAuth, Game, redemption, tick, until

NO_HYPE = {'hype_train_enabled': False}   # these tests are about channel points and bits
ON = dict(NO_HYPE, redemptions_enabled=True, redemption_rewards=['Change Tunic', 'reward-id-2'])


class Base(unittest.TestCase):
    scopes = SCOPES.split()
    channel = None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.twitch, self.irc, self.server, self.game, self.now = FakeOAuth(), FakeIRC(), FakeEventSub(), Game(), 0.0
        self.twitch.scopes = list(self.scopes)
        helix = FakeHelix(self.twitch)
        self.helix = helix
        self.auth = TwitchAuth(TokenStore(os.path.join(tmp.name, 't.json')), http=helix,
                               wait=lambda cancel, s: cancel.is_set())
        self.auth.poll(self.auth.request_code())
        self.service = TwitchService(Core(self.game, self.game), config_dir=tmp.name, auth=self.auth,
                                     clock=lambda: self.now)
        self.service.rules.clock = lambda: self.now
        self.service.hype_ctl.threaded = False   # a train in these tests is stepped by hand, not by a thread
        self.service.rules.configure(Config(**NO_HYPE))
        self.service.chat = TwitchChat(self.auth, self.service.handle, self.channel, connector=self.irc.connector,
                                       wait=tick)
        self.service.events = TwitchEventSub(self.auth, self.service.handle_event, [(REDEMPTION, '1', {})],
                                             connector=self.server.connector, http=helix, wait=tick, read_timeout=0.02)
        for cleanup in (self.irc.close, self.server.close, self.service.disconnect):
            self.addCleanup(cleanup)

    def redeem(self, typed, **kw):
        return self.service.handle_event(REDEMPTION, redemption(typed, **kw))

    def chat(self, text, user='viewer', **kw):
        return self.service.handle(Message(user, text=text, **kw))

    def join(self):
        self.service.connect()
        client = self.irc.accept()
        client.welcome()
        until(lambda: self.service.chat.status()['connected'])
        return client

    def listen(self):
        peer = self.server.accept()
        peer.welcome()
        until(lambda: self.service.events.status()['connected'])
        return peer

    def running(self):
        return self.service.events.status()['running']


class Rules(Base):
    def setUp(self):
        super().setUp()
        self.service.set_config(ON)

    def test_a_listed_reward_by_title_any_case_or_by_id(self):
        self.assertEqual(self.redeem('red', title='CHANGE tunic').kind, 'set')
        self.now = 60
        self.assertEqual(self.redeem('zora blue', title='Other', reward_id='REWARD-ID-2').kind, 'set')
        self.assertEqual(self.game.calls, [('soh', {'kokiri': 'ff0000', 'goron': 'ff0000', 'zora': 'ff0000'}),
                                           ('soh', {'zora': '0000ff'})])

    def test_other_rewards_and_events_are_ignored(self):
        self.assertIsNone(self.redeem('red', title='Hydrate'))
        self.assertIsNone(self.service.handle_event('channel.cheer', redemption('red')))
        for broken in ({}, {'reward': 'x'}, dict(redemption('red'), user_login=None)):
            self.assertIsNone(self.service.handle_event(REDEMPTION, broken))
        self.assertEqual((self.game.calls, self.service.rules.log()), ([], []))

    def test_no_rewards_listed_means_none_count(self):
        self.service.set_config({'redemptions_enabled': True})
        self.assertIsNone(self.redeem('red'))
        self.assertEqual(self.game.calls, [])

    def test_disabled(self):
        self.service.set_config(dict(ON, redemptions_enabled=False))
        self.assertIsNone(self.redeem('red'))
        self.assertEqual((self.game.calls, self.service.rules.log()), ([], []))

    def test_chat_control_off_turns_rewards_off_too(self):
        self.service.set_config(dict(ON, enabled=False))
        self.assertEqual(self.redeem('red').code, 'off')
        self.assertEqual(self.game.calls, [])

    def test_parsed_like_the_command_with_any_prefix(self):
        self.service.set_config(dict(ON, prefix='!color', user_cooldown=0, global_cooldown=0,
                                     allowed_tunics=['kokiri', 'zora'], blocked_colors=['black'],
                                     min_luminance=0.05))
        for typed, code in (('', 'usage'), ('!color red', 'usage'), ('dark red please', 'usage'),
                            ('nope', 'bad_color'), ('goron red', 'tunic_not_allowed'), ('black', 'color_blocked'),
                            ('#000011', 'color_too_dark')):
            self.assertEqual(self.redeem(typed).code, code, typed)
        self.assertEqual(self.redeem('  KOKIRI   #F00 ').colors, {'kokiri': 'ff0000'})

    def test_cooldowns_are_shared_with_chat_both_ways(self):
        self.assertEqual(self.chat('!tunic red').kind, 'set')
        self.now = 10
        self.assertEqual(self.redeem('blue').code, 'cooldown')                      # same viewer
        self.now = 40
        self.assertEqual(self.redeem('blue').kind, 'set')
        self.now = 42
        self.assertEqual(self.chat('!tunic red', user='other').code, 'global_cooldown')
        self.now = 50
        self.assertEqual(self.chat('!tunic red').code, 'cooldown')

    def test_the_per_minute_limit_is_shared(self):
        self.service.set_config(dict(ON, user_cooldown=0, global_cooldown=0, max_per_minute=1))
        self.chat('!tunic red')
        self.assertEqual(self.redeem('blue').code, 'rate_limit')

    def test_no_game_ignores_and_starts_no_cooldown(self):
        self.game.soh = False
        self.assertEqual(self.redeem('red').code, 'no_game')
        self.game.soh = True
        self.assertEqual(self.redeem('red').kind, 'set')

    def test_reset_is_for_the_broadcaster_only_by_default(self):
        self.assertEqual(self.redeem('reset').code, 'mods_only')
        self.assertEqual(self.redeem('reset', user='streamer', user_id='1234').kind, 'reset')
        self.assertEqual(self.game.calls, [('soh restore',)])
        self.service.set_config(dict(ON, reset_mods_only=False))
        self.assertEqual(self.redeem('reset').kind, 'reset')

    def test_reset_on_retroarch_writes_the_games_colors(self):
        self.game.soh, self.game.retroarch = False, True
        self.redeem('reset', user='streamer', user_id='1234')
        self.assertEqual(self.game.calls, [('retroarch', VANILLA)])

    def test_mods_only_leaves_only_the_broadcaster(self):
        self.service.set_config(dict(ON, mods_only=True))
        self.assertEqual(self.redeem('red').code, 'mods_only')
        self.assertEqual(self.redeem('red', user='streamer', user_id='1234').kind, 'set')

    def test_the_log_says_where_each_command_came_from(self):
        self.chat('!tunic red')
        self.redeem('blue', user='other')
        first, second = self.service.rules.log()
        self.assertEqual((first['source'], 'reward' in first), ('chat', False))
        self.assertEqual((second['source'], second['reward'], second['text'], second['display_name']),
                         ('redemption', 'Change Tunic', '!tunic blue', 'Other'))


class Settings(unittest.TestCase):
    def test_defaults_and_old_files(self):
        old = Config.from_dict({'prefix': '!color'})
        self.assertEqual((old.redemptions_enabled, old.redemption_rewards), (False, []))
        self.assertEqual(Config.from_dict({'redemption_rewards': [' My Reward ']}).redemption_rewards, ['My Reward'])

    def test_bad_values(self):
        for bad in ({'redemptions_enabled': 'yes'}, {'redemption_rewards': 'My Reward'},
                    {'redemption_rewards': [1]}, {'redemption_rewards': ['  ']}):
            with self.assertRaises(ConfigError, msg=bad):
                Config.from_dict(bad)


class Connection(Base):
    def test_starts_and_stops_with_chat_and_answers_a_refusal(self):
        self.service.set_config(ON)
        self.assertFalse(self.running())                     # chat isn't connected
        client = self.join()
        peer = self.listen()
        self.assertEqual([(b['type'], b['version'], b['condition']) for _, b in self.helix.subscribed],
                         [(REDEMPTION, '1', {'broadcaster_user_id': '1234'})])
        peer.notify(REDEMPTION, redemption(''))
        self.assertEqual(client.read(1), [
            "PRIVMSG #streamer :@Viewer type [tunic] <color> in the reward's text box, e.g. red or zora blue"])
        peer.notify(REDEMPTION, redemption('red'))
        until(lambda: self.game.calls)
        status = self.service.status()
        self.assertEqual((status['redemptions_enabled'], status['missing_scopes'], status['eventsub']['connected'],
                          status['eventsub']['notice']), (True, [], True, None))
        self.assertNotIn('SECRET', json.dumps(status))
        self.service.disconnect()
        self.assertFalse(self.running())

    def test_changing_the_setting_while_connected(self):
        self.join()
        self.assertFalse(self.running())                     # off by default
        self.service.set_config(ON)
        self.listen()
        self.service.set_config(NO_HYPE)
        self.assertFalse(self.running())

    def test_logout_stops_it(self):
        self.service.set_config(ON)
        self.join()
        self.listen()
        self.service.logout()
        self.assertFalse(self.running())
        self.assertIsNone(self.service.status()['missing_scopes'])


class OldSignIn(Base):
    """A sign-in from before channel points."""
    scopes = ['chat:read', 'chat:edit']

    def test_chat_works_and_status_says_sign_in_again(self):
        self.service.set_config(ON)
        client = self.join()
        self.assertFalse(self.running())
        client.say('viewer', '!tunic red')
        until(lambda: self.game.calls)
        status = self.service.status()
        self.assertEqual(status['missing_scopes'], ['channel:read:redemptions', 'bits:read'])
        self.assertEqual(status['eventsub']['notice'], 'Sign in again to enable channel points')
        self.assertEqual(self.helix.subscribed, [])

    def test_signing_in_again_starts_listening(self):
        self.service.set_config(ON)
        self.join()
        self.twitch.scopes = SCOPES.split()
        self.auth.wait = lambda cancel, s: cancel.wait(0.01)
        self.service.login()
        self.irc.accept().welcome()
        self.listen()


class SomeoneElsesChannel(Base):
    channel = 'friend'

    def test_redemptions_apply_but_are_not_answered_there(self):
        self.service.set_config(ON)
        self.service.connect()
        client = self.irc.accept()
        client.welcome()
        client.send(':tmi.twitch.tv ROOMSTATE #friend')
        until(self.service.chat.can_post)
        self.redeem('nope')
        self.assertEqual(self.service.rules.log()[0]['reply'], 'skipped: other channel')


if __name__ == '__main__':
    unittest.main()
