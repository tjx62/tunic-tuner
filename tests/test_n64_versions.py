"""Version detection and writing, against a fake RetroArch UDP socket holding word-swapped N64 memory."""
import json, socket, threading, time, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from bridge import Core, NotSupported, RetroArch, make_handler, n64_versions as v

# written out on purpose, so a typo in the table fails here
EXPECTED = {
    'ntsc-1.0': 0x800F7AD8,
    'ntsc-1.1': 0x800F7C98,
    'ntsc-1.2': 0x800F8128,
    'pal-1.0': 0x800F5A38,
    'pal-1.1': 0x800F5A78,
    'gc-jp': 0x800F6FF8,
    'gc-jp-mq': 0x800F6FD8,
    'gc-us': 0x800F6FD8,
    'gc-us-mq': 0x800F6FB8,
    'gc-eu': 0x800F4958,
    'gc-eu-mq': 0x800F4938,
    'gc-jp-ce': 0x800F6FD8,
}
RED = {'kokiri': '112233', 'goron': '445566', 'zora': '778899'}


class FakeRetroArch(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(('127.0.0.1', 0))
        self.memory, self.got, self.answer, self.loaded = {}, [], True, True
        self.start()

    def load(self, build=None, strings=None, modified=False):
        """The memory of a game: `build`'s strings where that build keeps them."""
        self.memory = {}
        if build:
            self.poke(v.window(build)[0] + 0x10,
                      strings or build.creator.encode().ljust(16 if len(build.creator) > 11 else 12, b'\0')
                      + build.date.encode() + b'\0')
            if build.code:
                self.poke(build.code[0], b'\x3c\x19\x80\x40' + build.code[1][4:] if modified else build.code[1])

    def poke(self, addr, data):
        self.memory.update(((addr + i) ^ 3, b) for i, b in enumerate(data))

    def writes(self):
        time.sleep(0.1)
        return {int(p[1], 16): int(p[2], 16) for p in (t.split() for t in self.got) if p[0] == 'WRITE_CORE_MEMORY'}

    def run(self):
        while True:
            try:
                data, who = self.s.recvfrom(4096)
            except OSError:
                return
            text = data.decode()
            self.got.append(text)
            p = text.split()
            if not self.answer:
                continue
            if p[0] == 'GET_STATUS':
                self.s.sendto(b'GET_STATUS PLAYING nintendo_64,oot', who)
            elif p[0] == 'READ_CORE_MEMORY':
                a, n = int(p[1], 16), int(p[2])
                body = ' '.join('%02x' % self.memory.get(a + i, 0) for i in range(n)) if self.loaded \
                    else '-1 no memory map defined'
                self.s.sendto(('READ_CORE_MEMORY %x %s\n' % (a, body)).encode(), who)


class Base(unittest.TestCase):
    def setUp(self):
        self.fake = FakeRetroArch()
        self.ra = RetroArch('127.0.0.1', self.fake.s.getsockname()[1])

    def tearDown(self):
        self.fake.s.close()

    def assert_written(self, base):
        want = {(base + i) ^ 3: b for i, b in enumerate(bytes.fromhex(''.join(RED.values())))}
        self.assertEqual(self.fake.writes(), want)

    def assert_refused(self, state):
        with self.assertRaises(NotSupported) as e:
            self.ra.write_colors(RED)
        self.assertIn('unsupported game version', str(e.exception))
        self.assertEqual(self.ra.game_status().state, state)
        self.assertEqual(self.fake.writes(), {})


class VersionTests(Base):
    def test_table(self):
        self.assertEqual({b.id: b.tunics for b in v.BUILDS if b.tunics}, EXPECTED)
        self.assertEqual(len({(b.creator, b.date) for b in v.BUILDS}), len(v.BUILDS))
        for b in v.BUILDS:
            self.assertEqual(b.originals, {'kokiri': '1e691b', 'goron': '641400', 'zora': '003c64'})

    def test_ntsc_12_strings_are_where_the_rom_has_them(self):
        address, size = v.window(v.BY_ID['ntsc-1.2'])
        self.assertTrue(address <= 0x80006D30 and 0x80006D30 + 0x20 <= address + size)

    def test_each_build_is_detected_and_written_at_its_address(self):
        for id, base in EXPECTED.items():
            with self.subTest(id):
                self.fake.load(v.BY_ID[id])
                self.ra = RetroArch(*self.ra.addr)
                game = self.ra.game_status()
                self.assertEqual((game.state, game.build.id), ('ready', id))
                self.fake.got.clear()
                self.ra.write_colors(RED)
                self.assert_written(base)

    def test_known_builds_without_an_address_are_refused_by_name(self):
        build = v.BY_ID['pal-1.0']._replace(tunics=None)
        with patch.object(v, 'BUILDS', (build,)):
            self.fake.load(build)
            self.assert_refused('unsupported')
            self.assertIn(build.name, self.ra.game_status().message)

    def test_unknown_game(self):
        self.fake.load()
        self.assert_refused('unsupported')

    def test_unknown_build_date(self):
        b = v.BY_ID['ntsc-1.2']
        self.fake.load(b, strings=b'zelda@srd44\x0099-01-01 00:00:00\x00')
        self.assert_refused('unsupported')

    def test_randomizer_is_refused(self):
        self.fake.load(v.BY_ID['ntsc-1.0'], modified=True)
        self.assert_refused('unsupported')
        self.assertIn('Randomizer', self.ra.game_status().message)

    def test_no_answer(self):
        self.fake.answer = False
        self.assert_refused('no_answer')

    def test_no_game_memory(self):
        self.fake.loaded = False
        self.assert_refused('waiting')

    def test_a_changed_game_is_noticed(self):
        self.fake.load(v.BY_ID['ntsc-1.2'])
        self.ra.write_colors(RED)
        self.fake.writes()
        self.fake.got.clear()
        self.ra.write_colors(RED)
        self.assertEqual(sum(t.startswith('READ') for t in self.fake.got), 1)   # cached: one read to confirm
        self.fake.load(v.BY_ID['ntsc-1.1'])
        self.fake.writes()
        self.fake.got.clear()
        self.ra.write_colors(RED)
        self.assert_written(EXPECTED['ntsc-1.1'])
        self.fake.load()
        self.fake.got.clear()
        self.assert_refused('unsupported')

    def test_vanilla_10_swapped_for_the_randomizer(self):
        self.fake.load(v.BY_ID['ntsc-1.0'])
        self.assertEqual(self.ra.game_status().state, 'ready')
        self.fake.load(v.BY_ID['ntsc-1.0'], modified=True)
        self.fake.got.clear()
        self.assert_refused('unsupported')


class HttpTests(Base):
    def setUp(self):
        super().setUp()
        self.core = Core(self.ra)
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(self.ra, core=self.core))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = 'http://127.0.0.1:%d' % self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def req(self, path, body=None):
        r = urllib.request.Request(self.url + path, data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(r) as f:
                return f.status, json.loads(f.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_supported(self):
        self.fake.load(v.BY_ID['ntsc-1.2'])
        status = self.req('/status')[1]
        self.assertEqual(status['retroarch'], True)
        self.assertEqual(status['retroarch_game'],
                         {'state': 'ready', 'version': 'ntsc-1.2', 'message': 'Ocarina of Time NTSC 1.2'})
        self.assertEqual(self.req('/colors?target=retroarch', {'kokiri': '#112233'})[0], 200)

    def test_unsupported(self):
        self.fake.load(v.BY_ID['ntsc-1.0'], modified=True)
        game = self.req('/status')[1]['retroarch_game']
        self.assertEqual((game['state'], game['version']), ('unsupported', 'ntsc-1.0'))
        code, body = self.req('/colors?target=retroarch', {'kokiri': '#112233'})
        self.assertEqual(code, 501)
        self.assertIn('unsupported game version', body['error'])
        self.assertEqual(self.req('/state')[1], {'target': None, 'colors': {}})
        self.assertEqual(self.fake.writes(), {})

    def test_status_without_retroarch(self):
        self.fake.answer = False
        status = self.req('/status')[1]
        self.assertEqual((status['retroarch'], status['retroarch_game']), (False, None))
        self.assertEqual(self.req('/colors', {'kokiri': '#112233'})[0], 501)


if __name__ == '__main__':
    unittest.main()
