"""The tunic mod (mods/oot3d/) and the bridge's side of it. No emulator and no game data."""
import ctypes, itertools, os, random, shutil, struct, subprocess, tempfile, unittest

from bridge import etc1, oot3d
from tests.test_oot3d import KOKIRI, SLOTS, FakeGame, OoT3DTunicWriter

MOD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'mods', 'oot3d')
BOX = oot3d.MAILBOX


class ModGame(FakeGame):
    """A game with the tunic mod: the mailbox exists in memory."""

    def __init__(self, title=oot3d.EUR_TITLE):
        super().__init__(title)
        self.memory[BOX] = bytearray(0x40)
        self.start_mod()

    def start_mod(self):
        """What the mod does on its first frame after the game starts."""
        self.memory[BOX][:] = bytes(0x40)
        self.put(BOX, oot3d.MAILBOX_MAGIC)

    def colors(self):
        """(mask, {tunic number: 'rrggbb'}, changed counter)."""
        box = bytes(self.memory[BOX])
        return box[0x10], [box[0x11 + 3 * i:0x14 + 3 * i].hex() for i in range(3)], struct.unpack_from('<I', box, 8)[0]


class MailboxTests(unittest.TestCase):
    def setUp(self):
        self.game = ModGame()
        self.game.load_adult()
        self.writer = OoT3DTunicWriter()
        self.writer._run = lambda azahar: None     # the tests take each look themselves

    def look(self):
        del self.game.writes[:]
        self.writer.apply(self.game)

    def test_status_says_which_mode(self):
        self.assertEqual(self.writer.status(self.game)['mode'], 'mod')
        self.assertIn('tunic mod', self.writer.status(self.game)['message'])
        plain = FakeGame()
        plain.load_adult()
        self.assertEqual(self.writer.status(plain)['mode'], 'repaint')

    def test_only_the_mailbox_is_written(self):
        self.writer.write(self.game, {'kokiri': 'D01818', 'zora': 'e040e0'})
        self.look()
        self.assertEqual(self.game.colors(), (0b101, ['d01818', '000000', 'e040e0'], 1))
        self.assertEqual(self.game.writes, [BOX + 0x10, BOX + 8])
        self.assertEqual(self.game.get(SLOTS[0]), KOKIRI)       # painting is the mod's job

    def test_nothing_to_do_after_a_scene_load(self):
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        self.game.load_adult(frames=3)
        self.look()
        self.assertEqual(self.game.writes, [])

    def test_colors_set_earlier_are_kept(self):
        self.writer.write(self.game, {'goron': 'ffd000'})
        self.look()
        other = OoT3DTunicWriter()                              # a restarted bridge
        other._run = lambda azahar: None
        other.write(self.game, {'kokiri': 'd01818'})
        other.apply(self.game)
        self.assertEqual(self.game.colors(), (0b011, ['d01818', 'ffd000', '000000'], 2))

    def test_a_restarted_game_gets_the_colors_again(self):
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        self.game.start_mod()
        self.look()
        self.assertEqual(self.game.colors()[:2], (1, ['d01818', '000000', '000000']))

    def test_restore_clears_the_mask(self):
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        self.writer.restore(self.game)
        self.assertEqual(self.game.colors()[0], 0)
        self.look()
        self.assertEqual(self.game.writes, [])

    def test_without_the_magic_the_bridge_paints_itself(self):
        self.game.put(BOX, bytes(5))
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        self.assertEqual(self.game.get(SLOTS[0]), oot3d.recolor(KOKIRI, 'd01818'))
        self.assertEqual(self.game.colors()[0], 0)

    def test_the_layout_matches_the_mod(self):
        with open(os.path.join(MOD, 'src', 'mailbox.h')) as f:
            header = f.read()
        self.assertIn('MAILBOX_ADDRESS 0x%08Xu' % oot3d.MAILBOX, header)
        self.assertIn('MAILBOX_MAGIC 0x%08Xu' % struct.unpack('<I', oot3d.MAILBOX_MAGIC[:4])[0], header)
        self.assertIn('MAILBOX_VERSION %d' % oot3d.MAILBOX_MAGIC[4], header)


@unittest.skipUnless(shutil.which('cc') and os.name == 'posix', 'needs a C compiler')
class RecolorMatchesTheBridgeTests(unittest.TestCase):
    """mods/oot3d/src/recolor.c, built for this computer, against bridge/oot3d.py."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        library = os.path.join(tmp.name, 'recolor.so')
        subprocess.run(['cc', '-shared', '-fPIC', '-O1', '-Wall', '-Werror', '-o', library,
                        os.path.join(MOD, 'src', 'recolor.c')], check=True)
        cls.c = ctypes.CDLL(library)
        cls.c.recolor_block.restype = ctypes.c_uint64
        cls.c.recolor_block.argtypes = [ctypes.c_uint64, ctypes.c_char_p]
        cls.c.has_tunic_green.argtypes = [ctypes.c_uint64]

    def check(self, block, color):
        want = struct.unpack('<Q', oot3d.recolor(struct.pack('<Q', block), color))[0]
        self.assertEqual(self.c.recolor_block(block, bytes.fromhex(color)), want, '%016x %s' % (block, color))
        self.assertEqual(bool(self.c.has_tunic_green(block)), any(map(oot3d.is_tunic_green, etc1.bases(block))),
                         '%016x' % block)

    def test_random_blocks_and_colors(self):
        rng = random.Random(85)
        for _ in range(20000):
            self.check(rng.getrandbits(64), '%06x' % rng.getrandbits(24))

    def test_green_blocks_with_extreme_colors(self):
        rng = random.Random(3)
        extremes = [''.join(p) for p in itertools.product(('00', '01', '7f', 'fe', 'ff'), repeat=3)]
        for color in extremes:
            for green in range(32):
                # differential block: little red and blue, this much green, a random step and shading
                step = rng.randrange(8)
                block = 1 << 33 | 1 << 59 | green << 51 | step << 48 | 1 << 43 | rng.getrandbits(32)
                self.check(block, color)


class ShippedPatchTests(unittest.TestCase):
    """The built patches change one instruction and otherwise write only into the code's unused end."""

    def records(self, title):
        with open(os.path.join(MOD, 'patch', '%016X' % title, 'code.ips'), 'rb') as f:
            data = f.read()
        self.assertEqual((data[:5], data[-3:]), (b'PATCH', b'EOF'))
        at, out = 5, []
        while at < len(data) - 3:
            address = 0x100000 + int.from_bytes(data[at:at + 3], 'big')
            size = int.from_bytes(data[at + 3:at + 5], 'big')
            out.append((address, data[at + 5:at + 5 + size]))
            at += 5 + size
        return out

    def test_each_version(self):
        for title, hook in ((oot3d.EUR_TITLE, 0x4523B0), (oot3d.USA_TITLE, 0x452390)):
            (at, call), (start, code) = self.records(title)
            self.assertEqual((at, len(call), call[3]), (hook, 4, 0xEB))       # an ARM "bl"
            offset = int.from_bytes(call[:3], 'little')
            self.assertEqual(hook + 8 + offset * 4, start)                     # ... to our code
            self.assertEqual(start, 0x4C99A8)
            self.assertLessEqual(start + len(code), 0x4CA000)


if __name__ == '__main__':
    unittest.main()
