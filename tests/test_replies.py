import os, tempfile, unittest

from bridge import Core
from bridge.chat_rules import REFUSALS, Action, ChatRules, Config, ConfigError, Message
from bridge.replies import SEND_INTERVAL, TEXTS, ReplyGate, compose, refusal_key, safe_value
from bridge.twitch_auth import TokenStore, TwitchAuth
from bridge.twitch_chat import TwitchChat
from bridge.twitch_service import SIGN_IN_AGAIN, TwitchService
from tests.twitch_fakes import FakeIRC, FakeOAuth, Game, tick, until


def say(text, user='viewer', **extra):
    return Message(user=user, display_name=extra.pop('display_name', user.title()), text=text, **extra)


class Wording(unittest.TestCase):
    def reply(self, text, mod=False, unavailable=None, rules=None, **settings):
        rules = rules or ChatRules(Config(**settings), clock=lambda: 100.0)
        m = say(text, is_mod=mod)
        return compose(rules.handle(m, unavailable=unavailable), m, rules.config)

    def test_every_refusal_has_wording(self):
        self.assertEqual(sorted(TEXTS), sorted(REFUSALS))

    def test_each_refusal(self):
        for want, got in (
                ("that's not a color: 'ff88' (use #rgb or #rrggbb)", self.reply('!tunic ff88')),
                ('try !tunic [tunic] <color>, e.g. !tunic red', self.reply('!tunic')),
                ('the Zora tunic is not open to chat', self.reply('!tunic zora red', allowed_tunics=['kokiri'])),
                ('that tunic is not open to chat', self.reply('!tunic red', allowed_tunics=[])),
                ('that color is blocked, pick another', self.reply('!tunic red', blocked_colors=['red'])),
                ('that color is too dark, pick a lighter one', self.reply('!tunic black', min_luminance=0.1)),
                ('only mods can do that right now', self.reply('!tunic red', mods_only=True)),
                ('only mods can do that right now', self.reply('!tunic reset')),
                ('chat color control is off right now', self.reply('!tunic red', enabled=False)),
                ('no game is connected right now', self.reply('!tunic red', unavailable=lambda: 'no game'))):
            self.assertEqual(got, '@Viewer ' + want)

    def test_cooldowns_say_the_seconds_left(self):
        now = [0.0]
        rules = ChatRules(Config(max_per_minute=2), clock=lambda: now[0])
        self.assertIsNone(self.reply('!tunic red', rules=rules))   # success replies are off by default
        now[0] = 1
        other = say('!tunic red', 'other')
        self.assertEqual(compose(rules.handle(other), other, rules.config),
                         '@Other the tunics just changed, try again in 4 s')
        now[0] = 14
        self.assertEqual(self.reply('!tunic blue', rules=rules), "@Viewer you're on cooldown, try again in 16 s")
        now[0] = 31
        self.reply('!tunic red', rules=rules)
        now[0] = 40
        self.assertIsNone(rules.handle(say('hello')).code or None)
        m = say('!tunic red', 'third')
        self.assertEqual(compose(rules.handle(m), m, rules.config),
                         '@Third too many color changes right now, try again in a minute')

    def test_success_and_the_switches(self):
        self.assertEqual(self.reply('!tunic kokiri red', reply_on_success=True), '@Viewer Kokiri tunic set to #FF0000')
        self.assertEqual(self.reply('!tunic red', reply_on_success=True), '@Viewer all tunics set to #FF0000')
        self.assertEqual(self.reply('!tunic reset', mod=True, reply_on_success=True),
                         "@Viewer tunics are back to the game's colors")
        self.assertIsNone(self.reply('!tunic ff88', reply_on_errors=False))
        self.assertIsNone(self.reply('!tunic ff88', reply_kinds=['cooldown']))
        m = say('hello')
        self.assertIsNone(compose(Action('ignored', reason='not a command'), m, Config()))

    def test_echoed_value_is_defused(self):
        self.assertEqual(safe_value('/ban'), 'ban')
        self.assertEqual(safe_value('.timeout'), 'timeout')
        self.assertEqual(safe_value('@someone'), 'someone')
        self.assertEqual(safe_value('http://evil.example/x'), 'httpevilexamplex')
        self.assertEqual(safe_value('a' * 99), 'a' * 16 + '...')
        self.assertEqual(self.reply('!tunic @@@'), "@Viewer that's not a color (use #rgb or #rrggbb)")
        self.assertEqual(self.reply('!tunic /me‮'), "@Viewer that's not a color: 'me' (use #rgb or #rrggbb)")
        m = say('!tunic', display_name='/x\r\ny')
        self.assertTrue(compose(Action('rejected', code='usage'), m, Config()).startswith('@xy try'))

    def test_settings(self):
        self.assertEqual(Config().reply_kinds, list(REFUSALS))
        for bad in ({'reply_kinds': ['nope']}, {'reply_kinds': 'usage'}, {'reply_on_errors': 1},
                    {'reply_user_cooldown': -1}):
            with self.assertRaises(ConfigError, msg=bad):
                Config.from_dict(bad)

    def test_gate(self):
        now = [0.0]
        gate = ReplyGate(lambda: now[0])
        self.assertIsNone(gate.allow('a', 'x', 30))
        self.assertEqual(gate.allow('b', 'x', 30), 'send limit')
        now[0] = SEND_INTERVAL
        self.assertIsNone(gate.allow('b', 'x', 30))              # the dropped one did not use b's turn
        now[0] = 29
        self.assertEqual(gate.allow('A', 'x', 30), 'viewer limit')
        now[0] = 30
        self.assertIsNone(gate.allow('a', 'x', 30))
        sent = 0
        for i in range(600):                                     # a flood: 10 viewers a second for a minute
            now[0] = 100 + i / 10
            sent += gate.allow('u%d' % i, 'x', 30) is None
        self.assertLessEqual(sent, 30)

    def test_gate_refusals(self):
        now = [0.0]
        gate = ReplyGate(lambda: now[0])

        def at(when, what, user='a'):
            now[0] = when
            return gate.allow(user, what or 'ok', 30 if what is None else 10, what)
        self.assertIsNone(at(0, None))                           # a success...
        self.assertIsNone(at(3, 'bad'))                          # ...never blocks the next refusal
        self.assertEqual(at(6, 'bad'), 'viewer limit')           # the same one again
        self.assertIsNone(at(9, 'cooldown'))                     # a different one is explained
        self.assertIsNone(at(11, 'usage'))
        self.assertEqual(at(12, 'mods_only'), 'viewer limit')    # but only 3 in the window
        self.assertIsNone(at(14, 'bad'))                         # 'bad' at 3 has aged out
        self.assertEqual(at(31, None, 'b'), None)
        self.assertEqual(at(32, 'bad', 'b'), 'send limit')
        self.assertIsNone(at(33, 'bad', 'b'))                    # a dropped refusal is not counted

    def test_cooldown_countdown_is_one_refusal(self):
        first, later = (Action('rejected', code='cooldown', detail={'seconds': s}) for s in (20, 15))
        self.assertEqual(refusal_key(first, 'wait 20'), refusal_key(later, 'wait 15'))

    def test_refusal_cooldown_setting(self):
        # a chat.json from before it: the old setting is kept and the new one gets its default
        old = Config.from_dict({'reply_user_cooldown': 30})
        self.assertEqual((old.reply_user_cooldown, old.reply_refusal_cooldown), (30, 10))
        with self.assertRaises(ConfigError):
            Config(reply_refusal_cooldown=-1)


class Posting(unittest.TestCase):
    scopes = ['chat:read', 'chat:edit']

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.twitch, self.irc, self.game, self.now = FakeOAuth(), FakeIRC(), Game(), 0.0
        self.twitch.scopes = list(self.scopes)
        self.auth = TwitchAuth(TokenStore(os.path.join(tmp.name, 't.json')), http=self.twitch,
                               wait=lambda cancel, s: cancel.is_set())
        self.auth.poll(self.auth.request_code())
        self.service = TwitchService(Core(self.game, self.game), config_dir=tmp.name, auth=self.auth,
                                     clock=lambda: self.now)
        self.chat = self.service.chat = TwitchChat(self.auth, self.service.handle, connector=self.irc.connector,
                                                   wait=tick)
        self.addCleanup(self.irc.close)
        self.addCleanup(self.chat.disconnect)

    def join(self):
        self.chat.connect()
        client = self.irc.accept()
        client.welcome()
        until(lambda: self.chat.status()['connected'])
        return client

    def handled(self, n):
        until(lambda: len(self.service.rules.log()) >= n)

    def next_lines(self, client, n=1):
        """What the bridge sends next. A PING is answered after everything before it, so nothing hides."""
        client.send('PING :end')
        lines = client.read(n + 1)
        self.assertEqual(lines[-1], 'PONG :end')
        return lines[:-1]

    def test_exact_lines_threaded_under_the_message(self):
        client = self.join()
        client.say('viewer', '!tunic ff88', tags=';id=abc-123')
        self.assertEqual(self.next_lines(client), [
            "@reply-parent-msg-id=abc-123 PRIVMSG #streamer :@Viewer that's not a color: 'ff88' (use #rgb or #rrggbb)"])
        self.now = 40
        client.say('viewer', '!tunic')       # no id tag: a plain message
        self.assertEqual(self.next_lines(client), [
            'PRIVMSG #streamer :@Viewer try !tunic [tunic] <color>, e.g. !tunic red'])

    def test_limits_per_viewer_and_overall(self):
        client = self.join()
        for when, user, sends in ((0, 'a', 1), (1, 'b', 0), (2, 'b', 1), (9, 'a', 0), (10, 'a', 1)):
            self.now = when
            client.say(user, '!tunic nope', tags=';id=m1')
            lines = self.next_lines(client, sends)
            self.assertEqual(len(lines), sends, (when, user))

    def test_a_refusal_right_after_a_success_is_answered(self):
        """The live bug: "!tunic green" answered, then "!tunic ff88" within 30 s got nothing."""
        self.service.set_config({'reply_on_success': True})
        client = self.join()
        client.say('viewer', '!tunic green')
        self.assertIn('set to #008000', self.next_lines(client)[0])
        self.now = 9
        client.say('viewer', '!tunic ff88')
        self.assertIn("not a color: 'ff88'", self.next_lines(client)[0])

    def test_the_log_says_what_became_of_each_reply(self):
        client = self.join()
        for when, text, sends in ((0, '!tunic ff88', 1), (3, '!tunic ff88', 0), (11, '!tunic nope', 1),
                                  (12, '!tunic', 0), (20, '!tunic red', 0)):
            self.now = when
            client.say('viewer', text)
            self.next_lines(client, sends)
        client.say('viewer', 'hello')
        self.next_lines(client, 0)
        self.assertEqual([e['reply'] for e in self.service.rules.log()],
                         ['sent', 'skipped: viewer limit', 'sent', 'skipped: send limit', 'skipped: off'])

    def test_off_and_success(self):
        client = self.join()
        self.service.set_config({'reply_on_errors': False})
        client.say('viewer', '!tunic nope')
        client.say('viewer', '!tunic red')
        self.handled(2)
        self.assertEqual(self.next_lines(client, 0), [])
        self.service.set_config({'reply_on_success': True, 'user_cooldown': 0, 'global_cooldown': 0})
        client.say('viewer', '!tunic zora blue', tags=';id=z')
        self.assertEqual(self.next_lines(client),
                         ['@reply-parent-msg-id=z PRIVMSG #streamer :@Viewer Zora tunic set to #0000FF'])

    def test_the_signed_in_account_is_answered_but_not_its_own_replies(self):
        self.service.set_config({'prefix': '@streamer', 'reply_refusal_cooldown': 0})
        client = self.join()
        client.say('streamer', '@streamer nope')
        sent = self.next_lines(client)[0].split(' :', 1)[1]
        self.now = 10
        client.say('streamer', sent)         # our reply comes back, and it even parses as a command
        self.handled(2)
        self.assertEqual(self.next_lines(client, 0), [])

    def test_a_refused_send_shows_in_status(self):
        client = self.join()
        client.send('@msg-id=msg_ratelimit :tmi.twitch.tv NOTICE #streamer :You are sending messages too quickly.')
        until(lambda: self.service.status()['last_send_error'])
        status = self.service.status()
        self.assertEqual((status['can_reply'], status['reply_notice'], status['last_send_error']),
                         (True, None, 'You are sending messages too quickly.'))

    def test_a_failed_send_is_reported(self):
        self.join()

        def broken(sock, line):
            raise BrokenPipeError(32, 'Broken pipe')
        self.chat._send = broken
        self.assertFalse(self.chat.say('hi'))
        self.assertEqual(self.service.status()['last_send_error'], 'could not send: Broken pipe')


class OldSignIn(unittest.TestCase):
    """A sign-in from before replies: chat:read only."""
    scopes = ['chat:read']
    join, handled, next_lines = Posting.join, Posting.handled, Posting.next_lines

    def setUp(self):
        Posting.setUp(self)
        data = self.auth.store.load()
        del data['scopes']                   # as an older bridge saved it
        self.auth.store.save(data)

    def test_reads_but_never_posts_and_asks_to_sign_in_again(self):
        status = self.service.status()
        self.assertEqual((status['can_reply'], status['reply_notice']), (False, SIGN_IN_AGAIN))
        client = self.join()
        client.say('viewer', '!tunic nope')
        client.say('viewer', '!tunic red')
        self.handled(2)
        self.assertEqual(self.next_lines(client, 0), [])
        self.assertEqual(self.service.rules.log()[0]['reply'], 'skipped: cannot post')
        self.assertEqual(self.game.calls[0][0], 'soh')
        self.assertFalse(self.service.status()['can_reply'])
        self.assertEqual(self.auth.tokens()['scopes'], ['chat:read'])   # learned from validate

    def test_signing_in_again_reconnects_and_can_reply(self):
        client = self.join()
        self.twitch.scopes = ['chat:read', 'chat:edit']
        self.auth.wait = lambda cancel, s: cancel.wait(0.01)
        self.service.login()
        second = self.irc.accept()
        self.assertEqual(second.welcome()[1], 'PASS oauth:access-SECRET-2')
        until(self.chat.can_post)
        self.assertTrue(self.service.status()['can_reply'])
        second.say('viewer', '!tunic nope')
        self.assertIn('PRIVMSG #streamer :@Viewer', self.next_lines(second)[0])


if __name__ == '__main__':
    unittest.main()
