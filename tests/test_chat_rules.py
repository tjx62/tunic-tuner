import json, unittest

from bridge import TUNICS
from bridge.chat_rules import NAMED_COLORS, Action, ChatRules, Config, ConfigError, Message, luminance


class Clock:
    def __init__(self): self.now = 1000.0
    def __call__(self): return self.now


def msg(text, user='viewer', **kw):
    return Message(user, user.title(), text=text, **kw)


def every(color):
    return dict.fromkeys(TUNICS, color)


def rules(clock=None, **config):
    """No cooldowns or limit unless the test asks for them."""
    base = {'user_cooldown': 0, 'global_cooldown': 0, 'max_per_minute': 0}
    return ChatRules(Config(**dict(base, **config)), clock or Clock())


class CommandTests(unittest.TestCase):
    def check(self, table, **config):
        for text, want in table:
            with self.subTest(text=text, **config):
                self.assertEqual(rules(**config).handle(msg(text)), want)

    def test_set(self):
        self.check((
            ('!tunic ff0000', Action('set', every('ff0000'))),
            ('!tunic #f00', Action('set', every('ff0000'))),
            ('!tunic F00', Action('set', every('ff0000'))),
            ('!tunic #3B9B24', Action('set', every('3b9b24'))),
            ('!tunic red', Action('set', every('ff0000'))),
            ('!TUNIC ReD', Action('set', every('ff0000'))),
            ('!tunic zora blue', Action('set', {'zora': '0000ff'})),
            ('!Tunic ZORA Blue', Action('set', {'zora': '0000ff'})),
            ('!tunic kokiri 3b9b24', Action('set', {'kokiri': '3b9b24'})),
            ('!tunic goron #fff', Action('set', {'goron': 'ffffff'})),
            ('!tunic all teal', Action('set', every('008080'))),
            ('  !tunic    zora\t blue  ', Action('set', {'zora': '0000ff'})),
            ('!tunic red \U000e0000', Action('set', every('ff0000'))),
        ))

    def test_not_a_command(self):
        self.check(tuple((text, Action('ignored', reason='not a command')) for text in (
            '', '   ', 'hello', 'tunic red', '!tunics red', '!tunicred', 'say !tunic red', '!color red')))

    def test_bad_input(self):
        for text, reason in (
                ('!tunic', 'use !tunic [tunic] <color>'),
                ('!tunic zora', 'use !tunic [tunic] <color>'),
                ('!tunic red blue', 'use !tunic [tunic] <color>'),
                ('!tunic zora blue please', 'use !tunic [tunic] <color>'),
                ('!tunic blue zora', 'use !tunic [tunic] <color>'),
                ('!tunic reset now', 'use !tunic reset on its own'),
                ('!tunic #ff00', 'not a color'),
                ('!tunic gggggg', 'not a color'),
                ('!tunic mario red', 'use !tunic [tunic] <color>'),
                ('!tunic notacolor', 'not a color'),
        ):
            with self.subTest(text=text):
                action = rules().handle(msg(text))
                self.assertEqual((action.kind, action.colors), ('rejected', {}))
                self.assertIn(reason, action.reason)

    def test_long_input_is_cut(self):
        r = rules()
        action = r.handle(msg('!tunic ' + 'x' * 500))
        self.assertLess(len(action.reason), 160)
        self.assertEqual(len(r.log()[0]['text']), 100)

    def test_prefix(self):
        self.check((('!Color red', Action('set', every('ff0000'))),
                    ('!tunic red', Action('ignored', reason='not a command'))), prefix='!COLOR')

    def test_names(self):
        self.assertTrue(20 <= len(NAMED_COLORS) <= 40)
        for name, color in NAMED_COLORS.items():
            with self.subTest(name):
                self.assertEqual(rules().handle(msg('!tunic ' + name)), Action('set', every(color)))
        self.check((('!tunic HYLIA', Action('set', every('1122ff'))),
                    ('!tunic red', Action('set', every('aa0000'))),
                    ('!tunic blue', Action('set', every('0000ff')))),
                   names={'Hylia': '#12F', 'red': 'AA0000'})

    def test_per_tunic_mode(self):
        self.check((('!tunic red', Action('set', {'goron': 'ff0000'})),
                    ('!tunic zora red', Action('set', {'zora': 'ff0000'})),
                    ('!tunic all red', Action('set', every('ff0000')))),
                   mode='per-tunic', default_tunic='goron')


class RuleTests(unittest.TestCase):
    def test_off(self):
        r = rules(enabled=False)
        for text in ('!tunic red', '!tunic reset'):
            self.assertEqual(r.handle(msg(text, is_broadcaster=True)), Action('ignored', reason='chat control is off'))

    def test_permissions(self):
        who = {'viewer': {}, 'mod': {'is_mod': True}, 'broadcaster': {'is_broadcaster': True}}
        table = (  # config, text, kind per viewer / mod / broadcaster
            ({}, '!tunic red', ('set', 'set', 'set')),
            ({'mods_only': True}, '!tunic red', ('rejected', 'set', 'set')),
            ({}, '!tunic reset', ('rejected', 'reset', 'reset')),
            ({}, '!TUNIC Reset', ('rejected', 'reset', 'reset')),
            ({'reset_mods_only': False}, '!tunic reset', ('reset', 'reset', 'reset')),
            ({'reset_mods_only': False, 'mods_only': True}, '!tunic reset', ('rejected', 'reset', 'reset')),
        )
        for config, text, kinds in table:
            for (name, flags), kind in zip(who.items(), kinds):
                with self.subTest(text=text, who=name, **config):
                    self.assertEqual(rules(**config).handle(msg(text, **flags)).kind, kind)

    def test_allowed_tunics(self):
        table = (  # config, text, colors or None (refused)
            ({'allowed_tunics': ['zora', 'kokiri']}, '!tunic red', {'kokiri': 'ff0000', 'zora': 'ff0000'}),
            ({'allowed_tunics': ['zora']}, '!tunic zora red', {'zora': 'ff0000'}),
            ({'allowed_tunics': ['zora']}, '!tunic goron red', None),
            ({'allowed_tunics': ['zora'], 'mode': 'per-tunic'}, '!tunic red', None),
            ({'allowed_tunics': []}, '!tunic red', None),
        )
        for config, text, colors in table:
            with self.subTest(text=text, **config):
                action = rules(**config).handle(msg(text))
                self.assertEqual((action.kind, action.colors), ('set', colors) if colors else ('rejected', {}))

    def test_blocked_and_dark_colors(self):
        table = (  # config, color, reason ('' = accepted)
            ({'blocked_colors': ['#000', 'pink']}, '000000', 'that color is blocked'),
            ({'blocked_colors': ['#000', 'pink']}, 'black', 'that color is blocked'),
            ({'blocked_colors': ['#000', 'pink']}, '#FF69B4', 'that color is blocked'),
            ({'blocked_colors': ['#000', 'pink']}, '000001', ''),
            ({'min_luminance': 0.1}, 'black', 'that color is too dark'),
            ({'min_luminance': 0.1}, 'navy', 'that color is too dark'),
            ({'min_luminance': 0.1}, 'red', ''),
            ({'min_luminance': 1}, 'white', ''),
            ({}, 'black', ''),
        )
        for config, color, reason in table:
            with self.subTest(color=color, **config):
                self.assertEqual(rules(**config).handle(msg('!tunic ' + color)).reason, reason)
        self.assertEqual((luminance('000000'), luminance('ffffff')), (0, 1))


class CooldownTests(unittest.TestCase):
    def run_steps(self, steps, **config):
        """steps: (seconds from the start, user, text, expected kind, part of the reason)."""
        clock = Clock()
        r = rules(clock, **config)
        for i, (at, user, text, kind, reason) in enumerate(steps):
            with self.subTest(step=i, at=at, user=user):
                clock.now = 1000 + at
                action = r.handle(msg(text, user, is_mod=user.startswith('mod')))
                self.assertEqual(action.kind, kind)
                self.assertIn(reason, action.reason)

    def test_user_cooldown(self):
        self.run_steps((
            (0, 'ann', '!tunic red', 'set', ''),
            (1, 'ann', '!tunic blue', 'rejected', 'your cooldown: wait 29 s'),
            (1, 'ANN', '!tunic blue', 'rejected', 'your cooldown'),
            (1, 'bob', '!tunic blue', 'set', ''),
            (29.5, 'ann', '!tunic blue', 'rejected', 'wait 1 s'),
            (30, 'ann', '!tunic blue', 'set', ''),   # refusals didn't restart it
        ), user_cooldown=30)

    def test_global_cooldown(self):
        self.run_steps((
            (0, 'ann', '!tunic red', 'set', ''),
            (2, 'bob', '!tunic red', 'rejected', 'cooldown: wait 3 s'),
            (2, 'mod', '!tunic red', 'rejected', 'cooldown'),
            (5, 'bob', '!tunic red', 'set', ''),
        ), global_cooldown=5)

    def test_bad_commands_cost_nothing(self):
        self.run_steps((
            (0, 'ann', '!tunic nope', 'rejected', 'not a color'),
            (0, 'ann', '!tunic reset', 'rejected', 'only mods'),
            (0, 'ann', '!tunic red', 'set', ''),
        ), user_cooldown=30, global_cooldown=5, max_per_minute=1)

    def test_max_per_minute(self):
        self.run_steps((
            (0, 'a', '!tunic red', 'set', ''),
            (10, 'b', '!tunic red', 'set', ''),
            (20, 'c', '!tunic red', 'rejected', 'too many'),
            (59.9, 'c', '!tunic red', 'rejected', 'too many'),
            (60, 'c', '!tunic red', 'set', ''),
            (61, 'd', '!tunic red', 'rejected', 'too many'),
            (70, 'd', '!tunic red', 'set', ''),
        ), max_per_minute=2)

    def test_mod_reset_is_never_held_back(self):
        self.run_steps((
            (0, 'mod', '!tunic red', 'set', ''),
            (0, 'mod', '!tunic reset', 'reset', ''),
            (0, 'mod', '!tunic reset', 'reset', ''),
        ), user_cooldown=30, global_cooldown=5, max_per_minute=1)

    def test_viewer_reset_waits_like_any_command(self):
        self.run_steps((
            (0, 'ann', '!tunic red', 'set', ''),
            (1, 'ann', '!tunic reset', 'rejected', 'your cooldown'),
            (30, 'ann', '!tunic reset', 'reset', ''),
            (31, 'ann', '!tunic red', 'rejected', 'your cooldown'),
        ), user_cooldown=30, reset_mods_only=False)

    def test_defaults(self):
        clock = Clock()
        r = ChatRules(clock=clock)
        self.assertEqual(r.handle(msg('!tunic red', 'ann')).kind, 'set')
        self.assertEqual(r.handle(msg('!tunic red', 'bob')).kind, 'rejected')
        clock.now += 5
        self.assertEqual(r.handle(msg('!tunic red', 'bob')).kind, 'set')
        self.assertEqual(r.handle(msg('!tunic red', 'ann')).kind, 'rejected')


class LogTests(unittest.TestCase):
    def test_records_who_what_result(self):
        r = rules()
        r.handle(msg('hello', timestamp=1))
        r.handle(msg('!tunic zora red', 'ann', timestamp=2))
        r.handle(Message('bob', text='!tunic reset', timestamp=3))
        self.assertEqual(r.log(), [
            {'time': 2, 'user': 'ann', 'display_name': 'Ann', 'text': '!tunic zora red', 'result': 'set',
             'colors': {'zora': 'ff0000'}, 'reason': '', 'source': 'chat'},
            {'time': 3, 'user': 'bob', 'display_name': 'bob', 'text': '!tunic reset', 'result': 'rejected',
             'colors': {}, 'reason': 'only mods can reset', 'source': 'chat'}])
        json.dumps(r.log())
        r.log()[0]['colors'].clear()
        self.assertEqual(r.log()[0]['colors'], {'zora': 'ff0000'})

    def test_bound(self):
        for size, kept in ((3, [7, 8, 9]), (0, [])):
            with self.subTest(size=size):
                r = rules(log_size=size)
                for i in range(10):
                    r.handle(msg('!tunic red', timestamp=i))
                self.assertEqual([e['time'] for e in r.log()], kept)

    def test_configure_while_running(self):
        clock = Clock()
        r = rules(clock, user_cooldown=30)
        for i in range(3):
            r.handle(msg('!tunic red', 'u%d' % i, timestamp=i))
        r.configure(Config(user_cooldown=30, global_cooldown=0, log_size=2))
        self.assertEqual([e['time'] for e in r.log()], [1, 2])
        self.assertIn('your cooldown', r.handle(msg('!tunic red', 'u2')).reason)


class ConfigTests(unittest.TestCase):
    def test_json_round_trip(self):
        config = Config(prefix='!c', blocked_colors=['black'], names={'x': '#abc'}, allowed_tunics=['zora'])
        self.assertEqual(Config.from_dict(json.loads(json.dumps(config.to_dict()))), config)
        self.assertEqual(Config.from_dict({}), Config())
        self.assertEqual((config.blocked_colors, config.names), (['000000'], {'x': 'aabbcc'}))

    def test_rejects(self):
        for bad in (None, [], {'colour': 1}, {'enabled': 'yes'}, {'prefix': ''}, {'prefix': '! tunic'}, {'prefix': 5},
                    {'mode': 'each'}, {'default_tunic': 'all'}, {'user_cooldown': -1}, {'global_cooldown': '5'},
                    {'global_cooldown': float('nan')}, {'max_per_minute': 1.5}, {'log_size': -1},
                    {'min_luminance': 2}, {'allowed_tunics': 'zora'}, {'allowed_tunics': ['mario']},
                    {'blocked_colors': 'black'}, {'blocked_colors': ['nope']}, {'names': []},
                    {'names': {'reset': '#fff'}}, {'names': {'zora': '#fff'}}, {'names': {'two words': '#fff'}},
                    {'names': {'x': 'red'}}):
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                Config.from_dict(bad)


if __name__ == '__main__':
    unittest.main()
