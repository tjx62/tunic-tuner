import os, tempfile, unittest, unittest.mock

from bridge import Core
from bridge.chat_rules import Message
from bridge.twitch_auth import TokenStore, TwitchAuth
from bridge.twitch_chat import TwitchChat, clean_channel, parse_line, to_message
from bridge.twitch_service import VANILLA, TwitchService
from tests.twitch_fakes import FakeIRC, FakeOAuth, Game, tick, until

RED = {t: 'ff0000' for t in ('kokiri', 'goron', 'zora')}


class Parsing(unittest.TestCase):
    def test_tags_and_badges(self):
        tags, nick, command, params = parse_line(
            r'@badges=moderator/1;display-name=A\sB\:;user-id=7;mod=1 :ab!ab@ab.tmi.twitch.tv PRIVMSG #c :!tunic :) x')
        self.assertEqual((nick, command, params), ('ab', 'PRIVMSG', ['#c', '!tunic :) x']))
        m = to_message(tags, nick, params[1], 1.0)
        self.assertEqual((m.user, m.display_name, m.user_id, m.is_mod, m.is_broadcaster), ('ab', 'A B;', '7', True, False))
        m = to_message({'badges': 'broadcaster/1,subscriber/6', 'display-name': ''}, 'me', 'hi', 0)
        self.assertEqual((m.display_name, m.is_mod, m.is_broadcaster), ('me', False, True))
        self.assertEqual(parse_line('PING :tmi.twitch.tv')[2:], ('PING', ['tmi.twitch.tv']))
        self.assertEqual(parse_line('')[2], '')

    def test_channel_names(self):
        self.assertEqual(clean_channel(' #Some_Name1 '), 'some_name1')
        self.assertIsNone(clean_channel(None))
        for bad in ('a b', 'x\r\nQUIT', 'a,#b', 'x' * 26):
            with self.assertRaises(ValueError):
                clean_channel(bad)


class Chat(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.twitch, self.irc, self.game = FakeOAuth(), FakeIRC(), Game()
        auth = TwitchAuth(TokenStore(os.path.join(tmp.name, 'twitch_token.json')), http=self.twitch,
                          wait=lambda cancel, s: cancel.is_set())
        auth.poll(auth.request_code())
        self.core = Core(self.game, self.game)
        self.service = TwitchService(self.core, config_dir=tmp.name, auth=auth)
        self.chat = self.service.chat = TwitchChat(auth, self.service.handle, connector=self.irc.connector, wait=tick)
        self.addCleanup(self.irc.close)
        self.addCleanup(self.chat.disconnect)
        self.config(user_cooldown=0, global_cooldown=0)

    def config(self, **settings):
        self.service.set_config(settings)

    def join(self):
        self.chat.connect()
        client = self.irc.accept()
        lines = client.welcome()
        until(lambda: self.chat.status()['connected'])
        return client, lines

    def handled(self, n):
        until(lambda: len(self.service.rules.log()) >= n)
        return self.service.rules.log()

    def calls(self, n):
        until(lambda: len(self.game.calls) >= n)
        return self.game.calls

    def test_handshake(self):
        client, lines = self.join()
        self.assertEqual(lines, ['CAP REQ :twitch.tv/tags twitch.tv/commands', 'PASS oauth:access-SECRET-1',
                                 'NICK streamer', 'JOIN #streamer'])
        self.assertEqual(self.chat.status(), {'running': True, 'connected': True, 'last_error': None,
                                              'channel': 'streamer'})

    def test_ping(self):
        client, _ = self.join()
        client.send('PING :tmi.twitch.tv')
        self.assertEqual(client.read(1), ['PONG :tmi.twitch.tv'])

    def test_message_reaches_the_game(self):
        client, _ = self.join()
        client.say('viewer', 'hello')
        client.say('viewer', '!tunic red')
        client.say('viewer', '!tunic zora #00f')
        self.assertEqual(self.calls(2), [('soh', RED), ('soh', {'zora': '0000ff'})])
        self.assertEqual(self.core.state.snapshot()['target'], 'soh')
        self.assertEqual(self.handled(2)[0]['display_name'], 'Viewer')

    def test_a_line_split_across_packets(self):
        client, _ = self.join()
        client.conn.sendall(b':v!v@v PRIVMSG #streamer :!tunic ')
        client.conn.sendall(b'red\r\n')
        self.assertEqual(self.calls(1), [('soh', RED)])

    def test_reset_needs_a_mod_on_soh(self):
        client, _ = self.join()
        client.say('viewer', '!tunic reset')
        client.say('helper', '!tunic reset', badges='moderator/1')
        self.assertEqual(self.calls(1), [('soh restore',)])
        self.assertEqual([e['result'] for e in self.handled(2)], ['rejected', 'reset'])

    def test_reset_on_pj64_restores_the_game_colors(self):
        class PJ64:
            def __init__(self): self.calls = []
            def connected(self): return True
            def set(self, c): self.calls.append(('pj64', c))
            def restore(self): self.calls.append(('pj64 restore',))
        pj64 = PJ64()
        self.service.core = Core(self.game, self.game, pj64=pj64)
        action = self.service.rules.handle(Message('streamer', is_broadcaster=True, text='!tunic reset'),
                                           unavailable=lambda: None)
        self.assertEqual(action.kind, 'reset')
        self.service._run(action, 'pj64')
        self.assertEqual(pj64.calls, [('pj64 restore',)])
        self.assertEqual(self.game.calls, [])

    def test_retroarch_target_and_reset(self):
        self.game.soh, self.game.retroarch = False, True
        client, _ = self.join()
        client.say('streamer', '!tunic red', badges='broadcaster/1')
        client.say('streamer', '!tunic reset', badges='broadcaster/1')
        self.assertEqual(self.calls(2), [('retroarch', RED), ('retroarch', VANILLA)])

    def test_last_used_game_wins_while_it_answers(self):
        self.game.retroarch = True
        self.assertEqual(self.service.live_target(), 'soh')
        self.core.apply({'zora': '000001'}, 'retroarch')
        self.assertEqual(self.service.live_target(), 'retroarch')
        self.game.retroarch = False
        self.assertEqual(self.service.live_target(), 'soh')

    def test_no_game_and_chat_disabled(self):
        client, _ = self.join()
        self.config(user_cooldown=100, global_cooldown=0)
        self.game.soh = False
        client.say('viewer', '!tunic red')
        self.assertEqual(self.handled(1)[0]['reason'], 'no game is connected')
        self.config(enabled=False)
        self.game.soh = True
        client.say('viewer', '!tunic red')
        self.assertEqual(self.handled(2)[1]['reason'], 'chat control is off')
        self.assertEqual(self.game.calls, [])
        self.config(user_cooldown=100)          # the ignored commands started no cooldown
        client.say('viewer', '!tunic red')
        self.assertEqual(self.calls(1), [('soh', RED)])

    def test_reconnect_when_asked_and_when_dropped(self):
        client, _ = self.join()
        client.send(':tmi.twitch.tv RECONNECT')
        second = self.irc.accept()
        self.assertEqual(second.welcome()[3], 'JOIN #streamer')
        second.file.close()
        second.conn.close()
        third = self.irc.accept()
        third.welcome()
        third.say('viewer', '!tunic red')
        self.assertEqual(self.calls(1), [('soh', RED)])

    def test_auth_failure_refreshes_once(self):
        self.chat.connect()
        first = self.irc.accept()
        first.read(4)
        first.send(':tmi.twitch.tv NOTICE * :Login authentication failed')
        second = self.irc.accept()
        self.assertEqual(second.read(4)[1], 'PASS oauth:access-SECRET-2')
        second.send(':tmi.twitch.tv NOTICE * :Login authentication failed')
        until(lambda: not self.chat.status()['running'])
        self.assertIn('rejected the sign-in', self.chat.status()['last_error'])
        self.assertEqual(self.twitch.n, 2)

    def test_dead_sign_in_stops(self):
        self.twitch.valid.clear()
        self.twitch.refresh_tokens.clear()
        self.chat.connect()
        until(lambda: not self.chat.status()['running'])
        self.assertIn('sign in again', self.chat.status()['last_error'])

    def test_a_failed_apply_keeps_reading(self):
        client, _ = self.join()
        real = self.game.set

        def broken(colors):
            self.game.set = real
            raise OSError('boom')
        self.game.set = broken
        client.say('viewer', '!tunic blue')
        client.say('viewer', '!tunic red')
        self.assertEqual(self.calls(1), [('soh', RED)])

    def test_disconnect(self):
        client, _ = self.join()
        self.chat.disconnect()
        self.assertEqual(client.file.readline(), b'')
        self.assertFalse(self.chat.status()['connected'])

    def test_settings_are_kept_and_a_broken_file_turns_chat_off(self):
        again = TwitchService(self.core, config_dir=os.path.dirname(self.service.config_path))
        self.assertEqual(again.rules.config.user_cooldown, 0)
        with open(self.service.config_path, 'w') as f:
            f.write('{"nope": 1}')
        with unittest.mock.patch('sys.stderr'):
            again = TwitchService(self.core, config_dir=os.path.dirname(self.service.config_path))
        self.assertFalse(again.rules.config.enabled)
