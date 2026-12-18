"""The StreamElements token routes: app's own page only, and the token never leaves the file (fakes, no network)."""
import io, json, logging, os, time, unittest, unittest.mock
from pathlib import Path

from app import server
from app.test_server_services import Base, FakeTwitch
from app.test_server import request
from bridge.stream_tips import TipTokenStore

TOKEN = 'tok_SECRETVALUE123456'
OWN = {'Origin': None}


class FakeTips:
    def __init__(self, store):
        self.store, self.calls = store, []

    state = None

    def status(self):
        if self.state is not None:
            return dict(self.state)
        return {'has_token': self.store.load() is not None, 'running': 'connect' in self.calls and 'disconnect' not in self.calls[-1:]}

    def connect(self):
        self.calls.append('connect')

    def disconnect(self):
        self.calls.append('disconnect')


class FakeEvents:
    def __init__(self):
        self.state = {'running': False, 'connected': False, 'last_error': None}

    def status(self):
        return dict(self.state)


class TipTwitch(FakeTwitch):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.events = FakeEvents()
        self.tips = FakeTips(TipTokenStore(os.path.join(self.config_dir, 'streamelements_token.json')))
        self.tips_on = True

    def tips_token_changed(self):        # TwitchService's rule: tips follow chat and the tips switch
        if self.joined and self.tips_on:
            self.tips.connect()
        else:
            self.tips.disconnect()


class TokenTests(Base):
    factory = TipTwitch

    def setUp(self):
        super().setUp()
        self.start()
        self.file = Path(self.dir) / 'streamelements_token.json'
        self.tips = FakeTwitch.made[0].tips

    def delete(self, headers=None):
        import urllib.request, urllib.error
        req = urllib.request.Request(self.url + 'streamelements/token', method='DELETE', headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def test_save_and_delete(self):
        code, body = request(self.url + 'streamelements/token', {'token': ' ' + TOKEN + ' '})
        self.assertEqual((code, json.loads(body)), (200, {'has_token': True}))
        self.assertEqual(json.loads(self.file.read_text())['token'], TOKEN)
        code, body = self.delete()
        self.assertEqual((code, json.loads(body)), (200, {'has_token': False}))
        self.assertFalse(self.file.exists())
        self.assertEqual(self.delete()[0], 200)         # already gone is fine
        self.assertEqual(self.tips.calls[-1], 'disconnect')

    def test_first_token_starts_tips_when_chat_already_runs(self):
        self.bridge.twitch.joined = True
        self.assertFalse(self.tips.status()['has_token'])
        code, body = request(self.url + 'streamelements/token', {'token': TOKEN})
        self.assertEqual(code, 200)
        self.assertEqual(self.tips.calls, ['connect'])
        self.assertNotIn(TOKEN, body.decode())

    def test_saving_a_token_starts_nothing_when_chat_is_not_running(self):
        request(self.url + 'streamelements/token', {'token': TOKEN})
        self.assertNotIn('connect', self.tips.calls)

    def test_deleting_the_token_stops_tips(self):
        self.bridge.twitch.joined = True
        request(self.url + 'streamelements/token', {'token': TOKEN})
        self.delete()
        self.assertEqual(self.tips.calls, ['connect', 'disconnect'])

    def test_service_rule_starts_tips_only_with_chat_and_switch(self):
        from types import SimpleNamespace as NS
        from bridge.twitch_service import TwitchService
        for running, on, want in ((True, True, 'connect'), (True, False, 'disconnect'), (False, True, 'disconnect')):
            calls = []
            svc = NS(link_lock=__import__('threading').Lock(), chat=NS(status=lambda r=running: {'running': r}),
                     rules=NS(config=NS(tips_enabled=on)), tips=NS(connect=lambda: calls.append('connect'),
                     disconnect=lambda: calls.append('disconnect')), events=NS(want=lambda w: None, connect=lambda: None,
                     disconnect=lambda: None), auth=NS(has_scope=lambda s: False))
            with unittest.mock.patch('bridge.twitch_service.subscriptions', lambda c: []):
                TwitchService._sync_events(svc)
            self.assertEqual(calls, [want])

    def test_a_running_tips_reader_is_restarted_on_save(self):
        self.bridge.twitch.joined = True
        self.tips.calls.append('connect')
        request(self.url + 'streamelements/token', {'token': TOKEN})
        self.assertEqual(self.tips.calls, ['connect', 'connect'])

    def test_log_says_when_tips_and_events_change(self):
        tips, events = self.tips, FakeTwitch.made[0].events
        tips.state = {'has_token': True, 'running': True, 'connected': True, 'last_error': None}
        self.wait_for_log('StreamElements tips: listening')
        tips.state = {'has_token': True, 'running': True, 'connected': False, 'last_error': 'login refused'}
        self.wait_for_log('StreamElements tips: login refused')
        tips.state = {'has_token': True, 'running': False, 'connected': False, 'last_error': None}
        self.wait_for_log('StreamElements tips: stopped')
        events.state = {'running': True, 'connected': True, 'last_error': None}
        self.wait_for_log('Twitch channel points / bits: listening')
        events.state = {'running': False, 'connected': False, 'last_error': None}
        self.wait_for_log('Twitch channel points / bits: stopped')
        self.assertNotIn('SECRETVALUE', json.dumps(self.bridge.log.lines()))

    def test_nothing_logged_while_tips_never_ran(self):
        time.sleep(1.2)
        self.assertFalse([t for t in self.log_texts() if t.startswith('StreamElements tips')])

    def test_bad_input_saves_nothing(self):
        for bad in ({'token': 'short'}, {'token': 'has some spaces in it'}, {'token': 5}, {'nope': 1}, b'[1]',
                    b'{x', b'', {'token': 'x' * 9000}):
            code, body = request(self.url + 'streamelements/token', bad)
            self.assertEqual(code, 400, bad)
            self.assertNotIn(b'short', body if bad != {'token': 'short'} else b'')
        self.assertFalse(self.file.exists())
        self.assertEqual(request(self.url + 'streamelements/token', {'token': TOKEN}, {'Content-Type': 'text/plain'})[0], 415)

    def test_only_the_apps_own_page(self):
        for headers in ({'Origin': 'http://evil.example'}, {'Origin': 'http://localhost:8812'}, {'Host': 'evil.example'}):
            self.assertEqual(request(self.url + 'streamelements/token', {'token': TOKEN}, headers)[0], 403, headers)
            self.assertEqual(self.delete(headers)[0], 403, headers)
        self.assertFalse(self.file.exists())
        request(self.url + 'streamelements/token', {'token': TOKEN})
        self.assertEqual(self.delete({'Origin': 'http://evil.example'})[0], 403)
        self.assertTrue(self.file.exists())
        # GET has no such route at all
        self.assertEqual(request(self.url + 'streamelements/token')[0], 404)

    def test_the_token_is_never_returned_or_logged(self):
        seen = []
        for route, body in (('streamelements/token', {'token': TOKEN}), ('streamelements/token', {'token': TOKEN + ' x'}),
                            ('streamelements/token', {'token': 'bad ' + TOKEN}), ('settings', None), ('log', None),
                            ('twitch/status', None), ('status', None), ('state', None)):
            seen.append(request(self.url + route, body)[1])
        seen.append(self.delete({'Origin': 'http://evil.example'})[1])
        for blob in seen:
            self.assertNotIn(b'SECRETVALUE', blob)
        lines = json.dumps(self.bridge.log.lines())
        self.assertNotIn('SECRETVALUE', lines)
        self.assertIn('StreamElements token saved', lines)
        # a rejected save does not echo the token either
        code, body = request(self.url + 'streamelements/token', {'token': 'bad ' + TOKEN})
        self.assertEqual(code, 400)
        self.assertNotIn(TOKEN.encode(), body)

    def test_chat_config_put_refuses_a_foreign_host(self):
        import urllib.request, urllib.error
        req = urllib.request.Request(self.url + 'chat/config', data=b'{}', method='PUT',
                                     headers={'Host': 'evil.example', 'Content-Type': 'application/json'})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(cm.exception.code, 403)
        cm.exception.close()


if __name__ == '__main__':
    unittest.main()
