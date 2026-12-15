import json, threading, unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

from bridge import Core, make_handler
from bridge.chat_rules import Config, ConfigError, Message
from bridge.hype_train import MAX_WRITES_PER_SECOND, TEST_SECONDS, HypeTrain, hue_colors, speed_factor
from bridge.n64_versions import ORIGINAL_COLORS
from bridge.twitch_eventsub import HYPE_BEGIN, HYPE_END, HYPE_PROGRESS
from bridge.twitch_service import subscriptions
from tests.test_redemptions import NO_HYPE, Base
from tests.twitch_fakes import hype_train


class Handling(Base):
    def setUp(self):
        super().setUp()
        self.service.rules.configure(Config())
        self.told = []
        self.service.on_hype_train = self.told.append

    def test_begin_progress_end_are_recorded_and_announced(self):
        self.assertFalse(self.service.status()['hype_train']['active'])
        self.service.handle_event(HYPE_BEGIN, hype_train('begin'))
        state = self.service.status()['hype_train']
        self.assertEqual((state['active'], state['level'], state['progress'], state['goal'], state['total'],
                          state['type']), (True, 1, 200, 500, 200, 'regular'))
        self.assertTrue(state['started_at'] and state['expires_at'])
        self.service.handle_event(HYPE_PROGRESS, hype_train('progress', level=2, progress=50, total=550,
                                                            train='golden_kappa'))
        state = self.service.status()['hype_train']
        self.assertEqual((state['level'], state['progress'], state['type']), (2, 50, 'golden_kappa'))
        self.service.handle_event(HYPE_END, hype_train('end', level=2, total=900))
        state = self.service.status()['hype_train']
        self.assertEqual((state['active'], state['level'], state['total'], state['goal'], state['expires_at']),
                         (False, 2, 900, None, None))
        self.assertEqual([t['active'] for t in self.told], [True, True, False])

    def test_bad_values_are_not_kept(self):
        self.service.handle_event(HYPE_BEGIN, {'level': '3', 'total': -5, 'progress': True, 'goal': 1.5,
                                               'started_at': 7})
        state = self.service.status()['hype_train']
        self.assertEqual((state['active'], state['level'], state['total'], state['progress'], state['goal'],
                          state['started_at']), (True, None, None, None, None, None))

    def test_a_lost_session_ends_the_train_and_tells_the_hook(self):
        self.service.handle_event(HYPE_BEGIN, hype_train('begin'))
        self.service.events_lost()
        self.assertFalse(self.service.status()['hype_train']['active'])
        self.assertEqual([t['active'] for t in self.told], [True, False])
        self.service.events_lost()   # nothing was running: nothing to tell
        self.assertEqual(len(self.told), 2)

    def test_a_failing_hook_is_survived(self):
        def boom(state):
            raise RuntimeError('x')
        self.service.on_hype_train = boom
        self.service.handle_event(HYPE_BEGIN, hype_train('begin'))
        self.assertTrue(self.service.status()['hype_train']['active'])

    def test_off_ignores_events(self):
        self.service.rules.configure(Config(**NO_HYPE))
        self.assertIsNone(self.service.handle_event(HYPE_BEGIN, hype_train('begin')))
        self.assertFalse(self.service.status()['hype_train']['active'])
        self.assertEqual(self.told, [])


class Settings(unittest.TestCase):
    def test_default_on_and_validated(self):
        self.assertTrue(Config().hype_train_enabled)
        self.assertEqual(Config.from_dict(Config(hype_train_enabled=False).to_dict()).hype_train_enabled, False)
        with self.assertRaises(ConfigError):
            Config.from_dict({'hype_train_enabled': 'yes'})

    def test_subscriptions_follow_the_setting(self):
        self.assertEqual([(k, v) for k, v, _ in subscriptions(Config())],
                         [(HYPE_BEGIN, '2'), (HYPE_PROGRESS, '2'), (HYPE_END, '2')])
        self.assertEqual(subscriptions(Config(**NO_HYPE)), [])
        self.assertEqual([v for _, v, _ in subscriptions(Config(bits_enabled=True))][0], '1')


REDS = {t: 'ff0000' for t in ('kokiri', 'goron', 'zora')}


class Rainbow(Base):
    """The rainbow loop, stepped by hand on a fake clock, against a fake game (Sail/SoH unless said)."""

    def setUp(self):
        super().setUp()
        self.service.rules.configure(Config(user_cooldown=0, global_cooldown=0, reply_on_success=True))
        self.ctl = self.service.hype_ctl
        self.ctl.clock = lambda: self.now
        self.writes = lambda: [c for c in self.game.calls if c[0] == 'soh']

    def run_for(self, seconds, step=1 / 12):
        end = self.now + seconds
        while self.now < end:
            self.ctl.tick()
            self.now += step

    def begin(self, **kw):
        self.service.handle_event(HYPE_BEGIN, hype_train('begin', **kw))

    def test_colors_cycle_and_the_offset_spreads_the_tunics(self):
        self.assertEqual(set(hue_colors(0).values()), {'ff0000'})
        self.assertEqual(hue_colors(0, 120), {'kokiri': 'ff0000', 'goron': '00ff00', 'zora': '0000ff'})
        self.assertEqual(hue_colors(360, 120)['kokiri'], 'ff0000')

    def test_a_train_cycles_the_tunics_and_end_restores_the_game_colors(self):
        self.begin()
        self.assertTrue(self.service.status()['hype_rainbow']['running'])
        self.run_for(2)
        seen = {c[1]['kokiri'] for c in self.writes()}
        self.assertGreater(len(seen), 5)   # the hue moved
        self.service.handle_event(HYPE_END, hype_train('end'))
        self.assertEqual(self.game.calls[-1], ('soh restore',))
        self.assertFalse(self.service.status()['hype_rainbow']['running'])

    def test_end_restores_a_pj64_game_with_its_own_restore(self):
        calls = []
        class PJ64:
            def set(self, c): calls.append(('set', c))
            def restore(self): calls.append(('restore',))
        ctl = HypeTrain(Core(self.game, self.game, pj64=PJ64()), self.ctl.config, lambda: 'pj64',
                        self.service._run, {}, threaded=False)
        ctl.written = 'pj64'
        ctl._restore()
        self.assertEqual(calls, [('restore',)])

    def test_end_puts_back_the_colors_from_before_the_train(self):
        self.service.core.apply({'zora': '123456'}, 'soh')
        self.game.calls.clear()
        self.begin()
        self.run_for(1)
        self.service.handle_event(HYPE_END, hype_train('end'))
        self.assertEqual(self.game.calls[-2:], [('soh restore',), ('soh', {'zora': '123456'})])
        self.assertEqual(self.service.core.state.snapshot()['colors'], {'zora': '123456'})

    def test_retroarch_gets_the_vanilla_colors_where_none_were_set(self):
        self.game.soh, self.game.retroarch = False, True
        self.service.core.apply({'goron': '00ff00'}, 'retroarch')
        self.begin()
        self.run_for(1)
        self.service.handle_event(HYPE_END, hype_train('end'))
        self.assertEqual(self.game.calls[-1], ('retroarch', dict(ORIGINAL_COLORS, goron='00ff00')))

    def test_a_session_lost_restores(self):
        self.begin()
        self.run_for(1)
        self.service.events_lost()
        self.assertEqual(self.game.calls[-1], ('soh restore',))
        self.assertFalse(self.ctl.active)

    def test_turning_the_setting_off_restores_and_turning_it_on_joins_a_running_train(self):
        self.begin()
        self.run_for(1)
        self.service.set_config(Config(hype_train_rainbow=False).to_dict())
        self.assertEqual(self.game.calls[-1], ('soh restore',))
        n = len(self.game.calls)
        self.run_for(1)
        self.assertEqual(len(self.game.calls), n)
        self.service.set_config(Config().to_dict())   # the train is still on
        self.assertTrue(self.ctl.active)

    def test_nothing_is_written_when_the_setting_is_off(self):
        self.service.rules.configure(Config(hype_train_rainbow=False))
        self.begin()
        self.run_for(1)
        self.assertEqual(self.game.calls, [])
        self.assertFalse(self.ctl.active)

    def test_speed_rises_with_the_level_and_is_capped(self):
        self.assertEqual(speed_factor(None), 1.0)
        self.assertLess(speed_factor(1, 0, 500), speed_factor(1, 400, 500))
        self.assertLess(speed_factor(1, 400, 500), speed_factor(3, 0, 500))
        self.assertEqual(speed_factor(5), speed_factor(50, 500, 500))
        self.begin(level=1, progress=0)
        self.run_for(0.2)
        slow = self.ctl.status()['speed']
        self.service.handle_event(HYPE_PROGRESS, hype_train('progress', level=4, progress=250))
        self.run_for(0.2)
        self.assertGreater(self.ctl.status()['speed'], slow * 1.5)

    def test_the_write_rate_stays_within_the_cap(self):
        self.begin()
        self.run_for(10, step=0.01)   # a loop waking far too often
        self.assertLessEqual(len(self.writes()), MAX_WRITES_PER_SECOND * 10 + 1)
        self.assertGreater(len(self.writes()), 100)

    def test_the_loop_thread_runs_on_the_injected_sleep(self):
        ticks = []

        def sleep(seconds):
            ticks.append(seconds)
            self.now += seconds
            if len(ticks) == 60:
                self.ctl.stop.set()
        self.ctl.sleep = sleep
        self.ctl.threaded = True
        self.begin()
        self.ctl.thread.join(5)
        self.assertEqual(len(ticks), 60)
        self.assertLessEqual(len(self.writes()), 5 * MAX_WRITES_PER_SECOND + 1)
        self.assertGreater(len(self.writes()), 40)
        self.service.events_lost()

    def test_the_latest_command_applies_after_the_train(self):
        self.begin()
        self.run_for(0.5)
        n = len(self.writes())
        a = self.chat('!tunic red')
        b = self.chat('!tunic zora blue', user='other')
        self.assertEqual((a.kind, b.kind), ('set', 'set'))
        self.assertEqual(len(self.writes()), n)   # held back
        self.service.handle_event(HYPE_END, hype_train('end'))
        self.assertEqual(self.game.calls[-2:], [('soh restore',), ('soh', {'zora': '0000ff'})])

    def test_commands_are_dropped_in_ignore_mode(self):
        self.service.rules.configure(Config(user_cooldown=0, global_cooldown=0, hype_train_during='ignore'))
        self.begin()
        self.run_for(0.5)
        self.chat('!tunic ffffff')
        self.service.handle_event(HYPE_END, hype_train('end'))
        self.assertEqual(self.game.calls[-1], ('soh restore',))
        self.assertNotIn(('soh', {t: 'ffffff' for t in REDS}), self.game.calls)

    def test_a_reset_during_a_train_waits_too(self):
        self.begin()
        self.run_for(0.5)
        self.chat('!tunic red')
        self.chat('!tunic reset', user='mod', is_broadcaster=True)
        self.service.handle_event(HYPE_END, hype_train('end'))
        self.assertEqual(self.game.calls[-2:], [('soh restore',), ('soh restore',)])

    def test_replies_say_the_command_is_held(self):
        from bridge.replies import compose
        action = self.chat('!tunic red')   # no train: applied now
        self.assertIn('set to #FF0000', compose(action, Message('v', 'v'), Config(reply_on_success=True)))
        self.assertIn('after the hype train', compose(action, Message('v', 'v'), Config(reply_on_success=True), 'after'))
        self.assertIn('until it ends', compose(action, Message('v', 'v'), Config(reply_on_success=True), 'ignore'))

    def test_commands_apply_at_once_without_a_train(self):
        self.chat('!tunic red')
        self.assertEqual(self.game.calls[-1], ('soh', REDS))

    def test_the_test_runs_about_20_seconds_and_restores(self):
        self.assertIsNone(self.service.hype_test())
        status = self.service.status()['hype_rainbow']
        self.assertTrue(status['running'] and status['test'])
        self.run_for(TEST_SECONDS / 2)
        self.assertTrue(self.ctl.active)
        mid = self.ctl.status()
        self.assertEqual(set(mid['colors']), {'kokiri', 'goron', 'zora'})
        self.run_for(TEST_SECONDS)
        self.assertFalse(self.ctl.active)
        self.assertEqual(self.game.calls[-1], ('soh restore',))

    def test_the_test_restarts_and_is_refused_during_a_real_train(self):
        self.service.hype_test()
        self.run_for(15)
        self.service.hype_test()   # restart: another 20 s from now
        self.run_for(15)
        self.assertTrue(self.ctl.active)
        self.run_for(10)
        self.assertFalse(self.ctl.active)
        self.begin()
        self.assertIn('running', self.service.hype_test())

    def test_the_test_needs_a_game_and_the_setting(self):
        self.game.soh = False
        self.assertEqual(self.service.hype_test(), 'no game is connected')
        self.service.rules.configure(Config(hype_train_rainbow=False))
        self.assertIn('off', self.service.hype_test())

    def test_a_real_train_takes_a_test_over(self):
        self.service.hype_test()
        self.begin()
        self.assertFalse(self.ctl.status()['test'])
        self.run_for(TEST_SECONDS + 5)
        self.assertTrue(self.ctl.active)

    def test_a_failing_game_does_not_stop_the_loop(self):
        self.begin()
        self.game.set = lambda c: (_ for _ in ()).throw(OSError('gone'))
        self.run_for(1)
        self.assertEqual(self.ctl.status()['error'], 'OSError')
        self.assertTrue(self.ctl.active)
        self.service.events_lost()
        self.assertFalse(self.ctl.active)


class Settings2(unittest.TestCase):
    def test_validation(self):
        c = Config.from_dict({'hype_train_speed': 1, 'hype_train_offset': 120, 'hype_train_during': 'ignore'})
        self.assertEqual((c.hype_train_speed, c.hype_train_offset, c.hype_train_during), (1, 120, 'ignore'))
        for bad in ({'hype_train_speed': 0}, {'hype_train_speed': 9}, {'hype_train_offset': -1},
                    {'hype_train_offset': 361}, {'hype_train_during': 'later'}, {'hype_train_rainbow': 1}):
            with self.assertRaises(ConfigError, msg=bad):
                Config.from_dict(bad)


class Http(Base):
    def setUp(self):
        super().setUp()
        self.service.rules.configure(Config())
        srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(self.game, self.game, core=self.service.core,
                                                                 twitch=self.service))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.base = 'http://127.0.0.1:%d' % srv.server_port

    def call(self, method, path, origin='http://localhost:8812'):
        from urllib.error import HTTPError
        req = Request(self.base + path, method=method, data=b'' if method == 'POST' else None,
                      headers={'Origin': origin})
        try:
            with urlopen(req) as r:
                return r.status, json.loads(r.read()), r.headers
        except HTTPError as e:
            return e.code, json.loads(e.read()), e.headers

    def test_hype_test_and_status(self):
        code, body, headers = self.call('POST', '/twitch/hype-test')
        self.assertEqual((code, body), (200, {'ok': True}))
        self.assertEqual(headers['Access-Control-Allow-Origin'], 'http://localhost:8812')
        self.service.hype_ctl.tick()
        self.service.hype_ctl.tick()
        _, status, _ = self.call('GET', '/twitch/status')
        rainbow = status['hype_rainbow']
        self.assertTrue(rainbow['running'] and rainbow['test'])
        self.assertEqual(rainbow['target'], 'soh')
        self.assertTrue(all(c.startswith('#') for c in rainbow['colors'].values()))
        self.assertEqual(self.call('POST', '/twitch/hype-test')[0], 200)   # restart
        self.service.hype_ctl.end()

    def test_refused_cases(self):
        self.game.soh = False
        code, body, _ = self.call('POST', '/twitch/hype-test')
        self.assertEqual((code, body), (409, {'error': 'no game is connected'}))
        self.assertEqual(self.call('POST', '/twitch/hype-test', origin='https://evil.example')[0], 403)
        self.assertFalse(self.service.hype_ctl.active)


if __name__ == '__main__':
    unittest.main()
