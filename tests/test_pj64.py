"""The Project64 output against a fake PJ64 script: a TCP client reading the bridge's lines."""
import json, socket, threading, time, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

from bridge import VANILLA, Core, Pj64, RetroArch, TwitchService, make_handler
from bridge.chat_rules import Message


class FakeScript:
    """Plays mods/project64/tunic-bridge.js: connects to the bridge and reads one command per line."""
    def __init__(self, port):
        self.s = socket.create_connection(('127.0.0.1', port))
        self.buf = b''

    def read(self, n):
        self.s.settimeout(2)
        out = []
        while len(out) < n:
            while b'\n' not in self.buf:
                data = self.s.recv(4096)
                if not data:
                    raise OSError('closed')
                self.buf += data
            line, self.buf = self.buf.split(b'\n', 1)
            out.append(line.decode('ascii'))
        return out

    def rest(self):
        """Everything else that arrives until it is quiet."""
        self.s.settimeout(0.3)
        try:
            while True:
                data = self.s.recv(4096)
                if not data:
                    break
                self.buf += data
        except socket.timeout:
            pass
        lines, self.buf = self.buf.decode('ascii').splitlines(), b''
        return lines

    def close(self):
        self.s.close()


def wait_for(check):
    end = time.monotonic() + 2
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return check()


class Pj64Tests(unittest.TestCase):
    def setUp(self):
        self.pj64 = Pj64('127.0.0.1', 0, interval=0.02)
        self.addCleanup(self.pj64.srv.close)
        self.ra = RetroArch('127.0.0.1', 9)
        self.ra.status = lambda: None
        self.ra.write_colors = lambda colors: self.fail('pj64 colors went to RetroArch')
        self.core = Core(self.ra, pj64=self.pj64)
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(self.ra, core=self.core))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.url = 'http://127.0.0.1:%d' % self.srv.server_address[1]

    def script(self):
        s = FakeScript(self.pj64.port)
        self.addCleanup(s.close)
        self.assertTrue(wait_for(self.pj64.connected))
        return s

    def request(self, path, body=None, method='POST'):
        data = json.dumps(body or {}).encode() if method == 'POST' else None
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url + path, data=data, method=method)) as f:
                return f.status, json.loads(f.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def get(self, path):
        return self.request(path, method='GET')[1]

    def test_colors_arrive(self):
        s = self.script()
        code, body = self.request('/colors?target=pj64', {'kokiri': '#D01818', 'goron': '#ffd000', 'zora': '#e040e0'})
        self.assertEqual((code, body['ok']), (200, True))
        self.assertEqual(s.read(3), ['set kokiri d01818', 'set goron ffd000', 'set zora e040e0'])
        self.assertEqual(self.get('/state'), {'target': 'pj64', 'colors': {
            'kokiri': '#d01818', 'goron': '#ffd000', 'zora': '#e040e0'}})

    def test_only_changes_are_sent(self):
        s = self.script()
        self.request('/colors?target=pj64', {'kokiri': '#010203', 'zora': '#040506'})
        s.read(2)
        self.request('/colors?target=pj64', {'kokiri': '#010203', 'zora': '#aa0000'})
        self.assertEqual(s.rest(), ['set zora aa0000'])

    def test_coalesces_to_latest(self):
        s = self.script()
        for i in range(100):
            self.pj64.set({'kokiri': '%02x0000' % i})
            time.sleep(0.001)
        lines = s.rest()
        self.assertEqual(lines[-1], 'set kokiri 630000')
        self.assertLess(len(lines), 50)

    def test_status(self):
        self.assertIs(self.get('/status')['pj64'], False)
        s = self.script()
        self.assertIs(self.get('/status')['pj64'], True)
        s.close()
        self.assertTrue(wait_for(lambda: not self.pj64.connected()))
        self.assertIs(self.get('/status')['pj64'], False)

    def test_reconnect_resends(self):
        self.request('/colors?target=pj64', {'goron': '#102030'})       # nobody connected yet: kept
        s = self.script()
        self.assertEqual(s.read(1), ['set goron 102030'])
        s.close()
        self.assertTrue(wait_for(lambda: not self.pj64.connected()))
        self.assertEqual(self.script().read(1), ['set goron 102030'])    # Project64 restarted: gets it again

    def test_restore_writes_vanilla(self):
        self.assertEqual(VANILLA, {'kokiri': '1e691b', 'goron': '641400', 'zora': '003c64'})
        want = ['restore kokiri 1e691b', 'restore goron 641400', 'restore zora 003c64']
        s = self.script()
        self.request('/colors?target=pj64', {'goron': '#112233'})
        s.read(1)
        self.assertEqual(self.request('/restore?target=pj64'), (200, {'ok': True}))
        self.assertEqual(s.read(3), want)
        self.assertEqual(self.get('/state'), {'target': 'pj64', 'colors': {}})
        self.request('/restore?target=pj64')                               # asked again: sent again
        self.assertEqual(s.read(3), want)

    def test_restore_on_a_new_bridge_and_after_reconnect(self):
        self.request('/restore?target=pj64')      # nothing sent before; the script may still hold old colors
        self.assertEqual(len(self.script().read(3)), 3)
        self.request('/colors?target=pj64', {'zora': '#010101'})
        s = self.script()                          # a newer connection replaces the old one
        self.assertEqual(sorted(s.read(3)), ['restore goron 641400', 'restore kokiri 1e691b', 'set zora 010101'])

    def test_bad_color_sends_nothing(self):
        s = self.script()
        self.assertEqual(self.request('/colors?target=pj64', {'kokiri': 'zz'})[0], 400)
        self.assertEqual(s.rest(), [])

    def test_off(self):
        core = Core(self.ra)
        self.assertFalse(core.has_target('pj64'))
        for call in (lambda: core.apply({'zora': '000000'}, 'pj64'), lambda: core.restore('pj64')):
            self.assertRaises(ValueError, call)

    def test_chat_picks_pj64_and_reset_restores_it(self):
        sent = []
        chat = type('Chat', (), {'can_post': lambda _: False, 'say': lambda *a: sent.append(a),
                                 'status': lambda _: {'running': False}})()
        auth = type('Auth', (), {'login_name': lambda _: 'streamer'})()
        service = TwitchService(self.core, config_dir='/nonexistent', auth=auth, chat=chat)
        self.assertIsNone(service.live_target())           # no script, no game
        s = self.script()
        self.assertEqual(service.live_target(), 'pj64')
        mod = lambda text: Message(user='streamer', text=text, is_broadcaster=True)
        service.rules.configure(type(service.rules.config).from_dict({'user_cooldown': 0, 'global_cooldown': 0}))
        self.assertEqual(service.handle(mod('!tunic zora ff0000')).kind, 'set')
        self.assertEqual(s.read(1), ['set zora ff0000'])
        self.assertEqual(service.handle(mod('!tunic reset')).kind, 'reset')
        self.assertEqual(s.read(3)[2], 'restore zora 003c64')


if __name__ == '__main__':
    unittest.main()
