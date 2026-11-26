"""python tools/test_live_bridge.py: the bridge against a fake RetroArch UDP socket (no emulator needed)."""
import json, os, time, socket, sys, threading, unittest, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_bridge as lb


class Fake(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.s.bind(('127.0.0.1', 0))
        self.got = []; self.status = True
    def run(self):
        while True:
            try: d, a = self.s.recvfrom(4096)
            except OSError: return
            t = d.decode(); self.got.append(t)
            if t == 'GET_STATUS' and self.status: self.s.sendto(b'GET_STATUS PLAYING Mupen64Plus-Next,oot', a)


class FakeSail:
    """Plays Ship of Harkinian: TCP client of the bridge, reads NUL-framed JSON, answers success."""
    def __init__(self, port):
        self.s = socket.create_connection(('127.0.0.1', port)); self.s.settimeout(2); self.buf = b''
    def read(self, n):
        out = []
        while len(out) < n:
            while b'\0' not in self.buf: self.buf += self.s.recv(4096)
            raw, self.buf = self.buf.split(b'\0', 1)
            m = json.loads(raw); out.append(m)
            self.s.sendall(json.dumps({'type': 'result', 'id': m['id'], 'status': 'success'}).encode() + b'\0')
        return out
    def close(self): self.s.close()


def cmds(msgs):
    for m in msgs: assert m['type'] == 'command' and isinstance(m['id'], int)
    return [m['command'] for m in msgs]


class SailTests(unittest.TestCase):
    def setUp(self):
        self.fake = Fake(); self.fake.start()
        self.sail = lb.Sail('127.0.0.1', 0, interval=0.02)
        ra = lb.RetroArch('127.0.0.1', self.fake.s.getsockname()[1])
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), lb.make_handler(ra, self.sail))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = 'http://127.0.0.1:%d' % self.srv.server_address[1]
        self.clients = []
    def tearDown(self):
        for c in self.clients: c.close()
        self.srv.shutdown(); self.sail.srv.close(); self.fake.s.close()
    def client(self):
        c = FakeSail(self.sail.port); self.clients.append(c); time.sleep(0.1); return c
    def post(self, path, body=None):
        r = urllib.request.Request(self.url + path, data=json.dumps(body or {}).encode(), method='POST')
        try:
            with urllib.request.urlopen(r) as f: return f.status, json.loads(f.read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
    def status(self):
        with urllib.request.urlopen(self.url + '/status') as f: return json.loads(f.read())

    def test_same_mode_all_three(self):
        c = self.client()
        self.assertEqual(self.post('/colors?target=soh', {'kokiri': '#12ab34', 'goron': '#12ab34', 'zora': '#12ab34'})[0], 200)
        got = cmds(c.read(6))
        want = []
        for n in ('KokiriTunic', 'GoronTunic', 'ZoraTunic'):
            want += ['set gCosmetics.Link.%s.Value #12AB34FF' % n, 'set gCosmetics.Link.%s.Changed 1' % n]
        self.assertEqual(got, want)

    def test_per_tunic_mode_and_only_changes(self):
        c = self.client()
        self.post('/colors?target=soh', {'kokiri': '#010203', 'goron': '#040506', 'zora': '#0708ff'})
        got = cmds(c.read(6))
        self.assertEqual(got[0], 'set gCosmetics.Link.KokiriTunic.Value #010203FF')
        self.assertEqual(got[2], 'set gCosmetics.Link.GoronTunic.Value #040506FF')
        self.assertEqual(got[4], 'set gCosmetics.Link.ZoraTunic.Value #0708FFFF')
        self.post('/colors?target=soh', {'kokiri': '#010203', 'goron': '#040506', 'zora': '#aa0000'})   # only Zora changed
        self.assertEqual(cmds(c.read(2)), ['set gCosmetics.Link.ZoraTunic.Value #AA0000FF', 'set gCosmetics.Link.ZoraTunic.Changed 1'])

    def test_ids_increase_and_nul_framing(self):
        c = self.client(); self.post('/colors?target=soh', {'kokiri': '#ffffff'})
        ids = [m['id'] for m in c.read(2)]; self.assertEqual(ids, sorted(set(ids)))

    def test_status_and_reconnect_resends(self):
        self.assertEqual((self.status()['soh'], self.status()['sail']), (False, True))
        self.post('/colors?target=soh', {'kokiri': '#102030'})          # nobody connected yet: kept
        c = self.client(); self.assertTrue(self.status()['soh'])
        self.assertEqual(cmds(c.read(2))[0], 'set gCosmetics.Link.KokiriTunic.Value #102030FF')   # sent on connect
        c.close(); time.sleep(0.2); self.assertFalse(self.status()['soh'])
        c2 = self.client(); self.assertTrue(self.status()['soh'])        # SoH restarted: gets colors again
        self.assertEqual(cmds(c2.read(2))[0], 'set gCosmetics.Link.KokiriTunic.Value #102030FF')

    def test_throttle_coalesces_to_latest(self):
        c = self.client()
        for i in range(40): self.post('/colors?target=soh', {'kokiri': '#%02x0000' % i})
        time.sleep(0.3)
        msgs = []; c.s.settimeout(0.3)
        try:
            while True:
                msgs += cmds(c.read(1))
        except OSError: pass
        vals = [m for m in msgs if m.endswith('FF') and '.Value' in m]
        self.assertEqual(vals[-1], 'set gCosmetics.Link.KokiriTunic.Value #270000FF')
        self.assertLess(len(vals), 40)

    def test_restore_sends_changed_0(self):
        c = self.client(); self.post('/colors?target=soh', {'goron': '#112233'}); c.read(2)
        self.assertEqual(self.post('/restore?target=soh')[0], 200)
        self.assertEqual(cmds(c.read(1)), ['set gCosmetics.Link.GoronTunic.Changed 0'])

    def test_soh_does_not_touch_retroarch(self):
        self.fake.got.clear(); self.post('/colors?target=soh', {'kokiri': '#ffffff'}); time.sleep(0.1)
        self.assertEqual(self.fake.got, [])
        self.assertEqual(self.post('/colors?target=nope', {'kokiri': '#ffffff'})[0], 400)


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = Fake(); cls.fake.start()
        ra = lb.RetroArch('127.0.0.1', cls.fake.s.getsockname()[1])
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), lb.make_handler(ra))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = 'http://127.0.0.1:%d' % cls.srv.server_address[1]
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown(); cls.fake.s.close()

    def req(self, path, body=None, origin=None):
        r = urllib.request.Request(self.url + path, data=None if body is None else json.dumps(body).encode(), method='GET' if body is None else 'POST')
        if origin: r.add_header('Origin', origin)
        try:
            with urllib.request.urlopen(r) as f: return f.status, json.loads(f.read()), f.headers
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read()), e.headers

    def test_status(self):
        self.fake.status = True
        c, j, h = self.req('/status', origin='http://localhost:8812')
        self.assertEqual((c, j['retroarch']), (200, True)); self.assertEqual(h['Access-Control-Allow-Origin'], 'http://localhost:8812')
        self.fake.status = False
        self.assertFalse(self.req('/status')[1]['retroarch']); self.fake.status = True

    def test_write_word_swapped_addresses(self):
        self.fake.got.clear()
        c, j, _ = self.req('/colors', {'kokiri': '#12ab34', 'goron': '#FF00ff', 'zora': '00FFC0'})
        self.assertEqual(c, 200)
        import time; time.sleep(0.2)
        want = {}
        for n, hx in (('kokiri', '12ab34'), ('goron', 'ff00ff'), ('zora', '00ffc0')):
            for i in range(3): want[(lb.BASE + lb.TUNICS.index(n) * 3 + i) ^ 3] = int(hx[i*2:i*2+2], 16)
        got = {}
        for t in self.fake.got:
            p = t.split(); self.assertEqual(p[0], 'WRITE_CORE_MEMORY'); got[int(p[1], 16)] = int(p[2], 16)
        self.assertEqual(got, want)
        self.assertEqual(lb.BASE, 0x800F8128)

    def test_subset_and_rejects(self):
        self.fake.got.clear()
        self.assertEqual(self.req('/colors', {'goron': '#010203'})[0], 200)
        import time; time.sleep(0.2); self.assertEqual(len(self.fake.got), 3)
        for bad in ({'kokiri': 'zz'}, {'kokiri': '#12345'}, {'mario': '#ffffff'}, {'kokiri': 5}):
            self.assertEqual(self.req('/colors', bad)[0], 400, bad)
        self.assertEqual(self.req('/nope')[0], 404)

    def test_foreign_origin_refused(self):
        self.fake.got.clear()
        self.assertEqual(self.req('/colors', {'kokiri': '#ffffff'}, origin='http://evil.example')[0], 403)
        self.assertEqual(self.req('/status', origin='https://evil.example')[0], 403)
        self.assertEqual(self.fake.got, [])


if __name__ == '__main__':
    unittest.main()
