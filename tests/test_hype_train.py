import unittest

from bridge.chat_rules import Config, ConfigError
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


if __name__ == '__main__':
    unittest.main()
