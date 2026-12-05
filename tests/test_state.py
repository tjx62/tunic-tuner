import contextlib, io, json, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

from bridge import Core, State, make_handler


class Out:
    """Stands in for both outputs: records the calls."""
    def __init__(self): self.calls = []
    def write_colors(self, c): self.calls.append(('write', c))
    def set(self, c): self.calls.append(('set', c))
    def restore(self): self.calls.append(('restore',))


class StateTests(unittest.TestCase):
    def test_changes(self):
        table = (  # name, steps, final colors, final target, notifications
            ('empty', [], {}, None, 0),
            ('one', [('update', {'kokiri': 'AA0000'}, 'soh')], {'kokiri': 'aa0000'}, 'soh', 1),
            ('latest wins', [('update', {'kokiri': '000001'}, 'soh'), ('update', {'kokiri': '000002'}, 'soh')],
             {'kokiri': '000002'}, 'soh', 2),
            ('merges tunics', [('update', {'kokiri': '000001'}, 'soh'), ('update', {'zora': '000002'}, 'retroarch')],
             {'kokiri': '000001', 'zora': '000002'}, 'retroarch', 2),
            ('same again is quiet', [('update', {'goron': 'abcdef'}, 'soh'), ('update', {'goron': 'ABCDEF'}, 'soh')],
             {'goron': 'abcdef'}, 'soh', 1),
            ('restore clears', [('update', {'goron': '000001'}, 'soh'), ('restore', 'soh')], {}, 'soh', 2),
            ('restore of another game', [('update', {'goron': '000001'}, 'retroarch'), ('restore', 'soh')],
             {'goron': '000001'}, 'retroarch', 1),
        )
        for name, steps, colors, target, count in table:
            with self.subTest(name):
                state, seen = State(), []
                state.subscribe(seen.append)
                for method, *args in steps:
                    getattr(state, method)(*args)
                self.assertEqual(state.snapshot(), {'target': target, 'colors': colors})
                self.assertEqual(len(seen), count)
                if seen:
                    self.assertEqual(seen[-1], state.snapshot())

    def test_unsubscribe_and_snapshot_is_a_copy(self):
        state, seen = State(), []
        off = state.subscribe(seen.append)
        state.snapshot()['colors']['kokiri'] = 'ffffff'
        self.assertEqual(state.colors, {})
        off(); off()
        state.update({'kokiri': 'ffffff'}, 'soh')
        self.assertEqual(seen, [])

    def test_broken_listener_does_not_stop_others(self):
        state, seen = State(), []
        state.subscribe(lambda s: 1 / 0)
        state.subscribe(seen.append)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            state.update({'kokiri': 'ffffff'}, 'soh')
        self.assertIn('ZeroDivisionError', err.getvalue())
        self.assertEqual(len(seen), 1)


class CoreTests(unittest.TestCase):
    def test_routes_and_records(self):
        ra, sail = Out(), Out()
        core = Core(ra, sail)
        core.apply({'kokiri': '000001'}, 'retroarch')
        core.apply({'zora': '000002'}, 'soh')
        core.restore('soh')
        self.assertEqual(ra.calls, [('write', {'kokiri': '000001'})])
        self.assertEqual(sail.calls, [('set', {'zora': '000002'}), ('restore',)])
        self.assertEqual(core.state.snapshot(), {'target': 'soh', 'colors': {}})

    def test_rejects(self):
        for sail, call in ((Out(), lambda c: c.apply({'zora': '000000'}, 'nope')),
                           (None, lambda c: c.apply({'zora': '000000'}, 'soh')),
                           (Out(), lambda c: c.restore('retroarch')),
                           (None, lambda c: c.restore('soh'))):
            core = Core(Out(), sail)
            with self.assertRaises(ValueError):
                call(core)
            self.assertEqual(core.state.snapshot(), {'target': None, 'colors': {}})


class StateEndpointTests(unittest.TestCase):
    def setUp(self):
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(Out()))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = 'http://127.0.0.1:%d' % self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()

    def req(self, path, body=None, origin=None):
        r = urllib.request.Request(self.url + path, data=None if body is None else json.dumps(body).encode())
        if origin: r.add_header('Origin', origin)
        try:
            with urllib.request.urlopen(r) as f: return f.status, json.loads(f.read())
        except urllib.error.HTTPError as e:
            with e: return e.code, json.loads(e.read())

    def test_state_follows_posts(self):
        self.assertEqual(self.req('/state'), (200, {'target': None, 'colors': {}}))
        self.assertEqual(self.req('/colors', {'goron': 'AABBCC'}), (200, {'ok': True, 'written': {'goron': '#AABBCC'}}))
        self.assertEqual(self.req('/state'), (200, {'target': 'retroarch', 'colors': {'goron': '#aabbcc'}}))
        self.req('/colors', {'goron': 'nope'})
        self.assertEqual(self.req('/state')[1]['colors'], {'goron': '#aabbcc'})

    def test_state_refuses_foreign_origin(self):
        self.assertEqual(self.req('/state', origin='http://evil.example'), (403, {'error': 'origin not allowed'}))


if __name__ == '__main__':
    unittest.main()
