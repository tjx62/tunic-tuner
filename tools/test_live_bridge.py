"""python tools/test_live_bridge.py: the bridge against a fake RetroArch UDP socket (no emulator needed)."""
import json, os, socket, sys, threading, unittest, urllib.request, urllib.error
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
