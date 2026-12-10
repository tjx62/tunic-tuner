"""ETC1, the green rule and the OoT3D writer against a made-up game memory (no emulator, no game data)."""
import struct, time, unittest

from bridge import Core, NotSupported, OoT3DTunicWriter, State, TwitchService, etc1, oot3d

H, L = oot3d.HEAP, oot3d.LINEAR
SIZE = 0x100000                      # the fake's heap and linear memory; the writer's 64 MB is patched to this
PLAY, PLAYER, MANAGER, MODEL = H + 0x1000, H + 0x10000, H + 0x20000, H + 0x30000
ANIM, CMAB, SOURCES = H + 0x50000, H + 0x51000, H + 0x60000
SLOTS = [L + 0x10000, L + 0x12000, L + 0x14000]
VIDEO = oot3d.VRAM + 0x46AB00


def diff_block(first, step=(0, 0, 0), shading=0x25_9999_6666):
    """A differential ETC1 block from a 5-bit color, a 3-bit step and some shading bits."""
    block = (shading & etc1.SHADING) | etc1.DIFF
    for a, d, shift in zip(first, step, (59, 51, 43)):
        block |= a << shift | (d & 7) << (shift - 3)
    return block


GREEN = diff_block((3, 13, 3))               # (24, 107, 24)
BELT = diff_block((16, 9, 4))                # brown
MIXED = diff_block((7, 13, 3), (3, 0, 0))    # green half, brownish half


def texture(*blocks):
    return b''.join(struct.pack('<Q', b) for b in blocks) * (0x2000 // 8 // len(blocks))


KOKIRI = texture(BELT, GREEN, MIXED, GREEN)
GORON = texture(BELT, diff_block((20, 3, 2)))
ZORA = texture(BELT, diff_block((2, 6, 20)))


JAPAN_TITLE = 0x0004000000033400    # not supported


class FakeGame:
    """What the writer sees of Azahar: memory, the running title, and writes to video memory ignored."""

    def __init__(self, title=oot3d.EUR_TITLE):
        self.titles = [title]
        self.version = oot3d.VERSIONS[title]
        self.memory = {0x500000: bytearray(0x90000), H: bytearray(SIZE), L: bytearray(SIZE),
                       oot3d.VRAM: bytearray(SIZE)}
        self.writes = []

    def _at(self, addr, size):
        for base, data in self.memory.items():
            if base <= addr and addr + size <= base + len(data):
                return data, addr - base
        return None, 0

    def title_ids(self):
        return self.titles

    def read_memory(self, addr, size):
        data, at = self._at(addr, size)
        return None if self.titles is None or data is None else bytes(data[at:at + size])

    def write_memory(self, addr, new):
        data, at = self._at(addr, len(new))
        if self.titles is None or data is None:
            return False
        self.writes.append(addr)
        if addr < oot3d.VRAM:
            data[at:at + len(new)] = new
        return True

    def put(self, addr, data):
        """The game itself changing memory."""
        d, at = self._at(addr, len(data))
        d[at:at + len(data)] = data

    def word(self, addr, value=None):
        if value is None:
            return struct.unpack('<I', self.read_memory(addr, 4))[0]
        self.put(addr, struct.pack('<I', value))

    # -- scenes

    def load(self, child, frames=100):
        """A freshly loaded scene: everything is the game's own again."""
        self.word(self.version.play_ptr, PLAY)
        self.word(self.version.link_age, 1 if child else 0)
        self.word(PLAY + oot3d.PLAY_PLAYER, PLAYER)
        self.word(PLAY + oot3d.PLAY_FRAMES, frames)
        self.word(PLAYER + oot3d.PLAYER_MODEL, MANAGER)
        self.word(MANAGER, MODEL)

    def load_adult(self, frames=100):
        self.load(False, frames)
        self.word(PLAYER + oot3d.PLAYER_TUNIC_ANIM, ANIM)
        self.word(ANIM, CMAB)
        self.put(CMAB, b'cmab')
        self.word(ANIM + oot3d.ANIM_SOURCES, SOURCES)
        self.put(SOURCES, KOKIRI + GORON + ZORA)
        for i, (slot, original) in enumerate(zip(SLOTS, (KOKIRI, GORON, ZORA))):
            self.word(ANIM + oot3d.ANIM_SLOTS + 4 * i, slot)
            self.put(slot, original)

    def load_child(self, copy=L + 0x68000, frames=100, model=MODEL):
        self.load(True, frames)
        self.word(MANAGER, model)
        self.put(H + 0x80000, bytes(0x1000))               # old draw commands are gone
        self.put(model, b'cmb ')
        self.put(model + 0x10, b'childlink_v2\0')
        self.word(model + 0x40, 0x1000)                    # where texture data starts
        self.put(model + 0x100, b'tex ')
        self.word(model + 0x108, 2)
        for i, (name, offset) in enumerate(((b'childlink_00', 0x2000), (b'childlink_01', 0))):
            entry = model + 0x10C + i * 0x24
            self.word(entry, 0x2000)
            self.word(entry + 0x10, offset)
            self.put(entry + 0x14, name)
        data = model + 0x1000
        self.put(data, KOKIRI)
        self.put(copy, KOKIRI)
        self.put(L + 0x100, struct.pack('<III', VIDEO, copy, data))
        self.copy = copy
        self.commands = [H + 0x80010, H + 0x80110, H + 0x80210]
        self.original_word = (VIDEO - oot3d.VRAM + oot3d.VRAM_PHYSICAL) >> 3
        self.copy_word = (copy - L + oot3d.LINEAR_PHYSICAL) >> 3
        for command in self.commands:
            self.word(command - 16, oot3d.TEXTURE_UNIT_0)
            self.word(command, self.original_word)

    def get(self, addr):
        return self.read_memory(addr, 0x2000)


class Etc1Tests(unittest.TestCase):
    def test_bases_of_both_forms(self):
        self.assertEqual(etc1.bases(diff_block((31, 0, 16), (-4, 3, 0))), ((255, 0, 132), (222, 24, 132)))
        individual = 0xF << 60 | 0x1 << 56 | 0x8 << 52 | 0x2 << 48 | 0x0 << 44 | 0x3 << 40
        self.assertEqual(etc1.bases(individual), ((255, 136, 0), (17, 34, 51)))

    def test_encoding_keeps_shading_and_round_trips(self):
        for block in (GREEN, MIXED, BELT, 0x12_34_56_25_9999_6666 & ~etc1.DIFF):
            again = etc1.with_bases(block, *etc1.bases(block))
            self.assertEqual(etc1.bases(again), etc1.bases(block))
            self.assertEqual(again & etc1.SHADING, block & etc1.SHADING)

    def test_far_apart_colors_use_two_4_bit_ones(self):
        block = etc1.with_bases(GREEN, (255, 0, 0), (0, 0, 255))
        self.assertFalse(block & etc1.DIFF)
        self.assertEqual(etc1.bases(block), ((255, 0, 0), (0, 0, 255)))

    def test_close_colors_use_the_finer_form(self):
        block = etc1.with_bases(GREEN, (132, 66, 33), (140, 66, 33))
        self.assertTrue(block & etc1.DIFF)
        self.assertEqual(etc1.bases(block), ((132, 66, 33), (140, 66, 33)))

    def test_pixels(self):
        # table 0, no flip: every pixel takes the large step up (index bit set, sign bit clear)
        block = diff_block((31, 0, 16), shading=0x0000_FFFF)
        px = etc1.pixels(block)
        self.assertEqual(len(px), 16)
        self.assertEqual(px[0, 0], (255, 8, 140))       # clamped at 255


class GreenRuleTests(unittest.TestCase):
    def test_what_counts_as_tunic_green(self):
        for rgb in ((24, 107, 24), (10, 40, 5), (80, 200, 100)):
            self.assertTrue(oot3d.is_tunic_green(rgb), rgb)
        for rgb in ((132, 74, 33), (200, 200, 200), (0, 12, 0), (90, 110, 30), (30, 110, 90), (255, 220, 180)):
            self.assertFalse(oot3d.is_tunic_green(rgb), rgb)

    def test_green_is_repainted_and_the_belt_survives(self):
        out = oot3d.recolor(KOKIRI, 'd01818')
        old = [b for (b,) in struct.iter_unpack('<Q', KOKIRI)]
        new = [b for (b,) in struct.iter_unpack('<Q', out)]
        self.assertEqual(len(out), len(KOKIRI))
        self.assertEqual(new[0], old[0])                                   # belt: not a bit changed
        r, g, b = etc1.bases(new[1])[0]
        self.assertTrue(r > 150 and g < 40 and b < 40, (r, g, b))          # about d01818 x 107/110
        first, second = etc1.bases(new[2])
        self.assertTrue(first[0] > 150 and first[1] < 40)                  # the green half turned red
        for got, want in zip(second, etc1.bases(MIXED)[1]):
            self.assertLessEqual(abs(got - want), 8)                       # the other half stayed
        for a, b_ in zip(old, new):
            self.assertEqual(a & etc1.SHADING, b_ & etc1.SHADING)


class WriterTests(unittest.TestCase):
    title = oot3d.EUR_TITLE

    def setUp(self):
        self.addCleanup(setattr, oot3d, 'REGION', oot3d.REGION)
        oot3d.REGION = SIZE
        self.game = FakeGame(self.title)
        self.writer = OoT3DTunicWriter()
        self.writer._run = lambda azahar: None     # the tests take each look themselves

    def look(self):
        del self.game.writes[:]
        self.writer.apply(self.game)

    def assert_child_painted(self, color):
        self.assertEqual(self.game.get(self.game.copy), oot3d.recolor(KOKIRI, color))
        self.assertEqual([self.game.word(c) for c in self.game.commands], [self.game.copy_word] * 3)

    # -- adult

    def test_adult_each_tunic_its_color_all_built_from_green(self):
        self.game.load_adult()
        self.writer.write(self.game, {'kokiri': 'D01818', 'goron': 'ffd000'})
        self.look()
        self.assertEqual(self.game.get(SLOTS[0]), oot3d.recolor(KOKIRI, 'd01818'))
        self.assertEqual(self.game.get(SLOTS[1]), oot3d.recolor(KOKIRI, 'ffd000'))
        self.assertEqual(self.game.get(SLOTS[2]), ZORA)                     # not asked for: left alone
        self.assertEqual(self.game.get(SOURCES), KOKIRI)

    def test_nothing_is_written_while_the_paint_is_there(self):
        self.game.load_adult()
        self.writer.write(self.game, {'zora': 'e040e0'})
        self.look()
        self.assertEqual(self.game.writes, [SLOTS[2]])
        self.look()
        self.assertEqual(self.game.writes, [])
        self.writer.write(self.game, {'zora': '2050e0'})
        self.look()
        self.assertEqual(self.game.writes, [SLOTS[2]])

    def test_adult_comes_back_after_a_scene_load(self):
        self.game.load_adult(frames=500)
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        self.game.word(PLAY + oot3d.PLAY_PLAYER, 0)       # loading: no Link
        self.look()
        self.assertEqual(self.game.writes, [])
        self.game.load_adult(frames=2)                    # too fresh, wait
        self.look()
        self.assertEqual(self.game.writes, [])
        self.game.word(PLAY + oot3d.PLAY_FRAMES, 30)
        self.look()
        self.assertEqual(self.game.get(SLOTS[0]), oot3d.recolor(KOKIRI, 'd01818'))

    def test_adult_restore(self):
        self.game.load_adult()
        self.writer.write(self.game, {'kokiri': 'd01818', 'goron': 'd01818', 'zora': 'd01818'})
        self.look()
        self.writer.restore(self.game)
        self.assertEqual([self.game.get(s) for s in SLOTS], [KOKIRI, GORON, ZORA])
        self.look()
        self.assertEqual(self.game.writes, [])            # and it stays that way

    # -- child

    def test_child_paints_the_copy_and_repoints_the_model(self):
        self.game.load_child()
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        self.assert_child_painted('d01818')
        self.assertEqual(self.game.writes[0], self.game.copy)    # painted before the model points at it
        self.assertFalse([a for a in self.game.writes if a >= oot3d.VRAM])
        self.look()
        self.assertEqual(self.game.writes, [])
        self.writer.write(self.game, {'kokiri': '2050e0'})
        self.look()
        self.assertEqual(self.game.writes, [self.game.copy])     # no new search, one write
        self.assert_child_painted('2050e0')

    def test_child_ignores_tunics_they_cannot_wear(self):
        self.game.load_child()
        self.writer.write(self.game, {'goron': 'd01818'})
        self.look()
        self.assertEqual(self.game.writes, [])

    def test_child_is_found_again_after_a_scene_load(self):
        self.game.load_child(frames=500)
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        old = self.game.copy
        self.game.put(old, bytes(0x2000))
        self.game.load_child(copy=L + 0x70000, frames=20, model=H + 0x38000)
        self.look()
        self.assert_child_painted('d01818')
        self.assertNotIn(old, self.game.writes)

    def test_same_addresses_but_fewer_frames_is_a_load(self):
        self.game.load_child(frames=500)
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        self.game.load_child(frames=20)
        self.look()
        self.assert_child_painted('d01818')

    def test_reused_memory_is_not_written(self):
        for commands_still_point_there in (False, True):
            self.setUp()
            self.game.load_child()
            self.writer.write(self.game, {'kokiri': 'd01818'})
            self.look()
            self.game.put(self.game.copy, b'\x55' * 0x2000)       # something else moved in
            if not commands_still_point_there:
                for command in self.game.commands:
                    self.game.word(command, self.game.original_word)
            self.look()
            self.assertEqual(self.game.writes, [])
            self.assertEqual(self.game.get(self.game.copy), b'\x55' * 0x2000)

    def test_child_restore(self):
        self.game.load_child()
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        self.writer.restore(self.game)
        self.assertEqual(self.game.get(self.game.copy), KOKIRI)
        self.assertEqual([self.game.word(c) for c in self.game.commands], [self.game.original_word] * 3)

    def test_a_restarted_bridge_can_still_restore(self):
        self.game.load_child()
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        OoT3DTunicWriter().restore(self.game)
        self.assertEqual(self.game.get(self.game.copy), KOKIRI)
        self.assertEqual([self.game.word(c) for c in self.game.commands], [self.game.original_word] * 3)

    def test_growing_up_and_back(self):
        self.game.load_child()
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.look()
        self.game.load_adult()
        self.look()
        self.assertEqual(self.game.get(SLOTS[0]), oot3d.recolor(KOKIRI, 'd01818'))
        self.game.load_child()
        self.look()
        self.assert_child_painted('d01818')

    # -- which game, and when

    def test_another_game_is_refused(self):
        self.game.titles = [JAPAN_TITLE]
        with self.assertRaises(NotSupported) as e:
            self.writer.write(self.game, {'kokiri': 'd01818'})
        self.assertIn('0004000000033400', str(e.exception))
        self.assertIn('Europe and USA (Rev 1)', str(e.exception))
        with self.assertRaises(NotSupported):
            self.writer.restore(self.game)
        self.assertEqual(self.writer.status(self.game)['state'], 'unsupported')
        self.assertEqual(self.game.writes, [])

    def test_switching_to_another_game_stops_the_writing(self):
        self.game.load_adult()
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.game.titles = [JAPAN_TITLE]
        self.look()
        self.assertEqual(self.game.writes, [])

    def test_colors_asked_before_the_game_is_there_are_kept(self):
        self.game.titles = None                            # Azahar closed
        self.writer.write(self.game, {'kokiri': 'd01818'})
        self.assertEqual(self.writer.status(self.game)['state'], 'offline')
        self.look()
        self.game.titles = [self.title]
        self.assertEqual(self.writer.status(self.game)['state'], 'waiting')
        self.look()                                        # title screen: no Link yet
        self.assertEqual(self.game.writes, [])
        self.game.load_adult()
        self.assertEqual(self.writer.status(self.game)['state'], 'ready')
        self.look()
        self.assertEqual(self.game.get(SLOTS[0]), oot3d.recolor(KOKIRI, 'd01818'))

    def test_the_thread_paints_again_by_itself(self):
        writer = OoT3DTunicWriter(interval=0.01)
        self.addCleanup(writer.stop)
        self.game.load_adult()
        want = oot3d.recolor(KOKIRI, 'd01818')

        def painted():
            end = time.monotonic() + 2
            while self.game.get(SLOTS[0]) != want and time.monotonic() < end:
                time.sleep(0.01)
            return self.game.get(SLOTS[0]) == want
        writer.write(self.game, {'kokiri': 'd01818'})
        self.assertTrue(painted())
        self.game.put(SLOTS[0], KOKIRI)                    # a scene load
        self.assertTrue(painted())

    def test_chat_picks_azahar_and_reset_restores_it(self):
        self.game.load_adult()
        self.game.game_status = lambda: self.writer.status(self.game)
        self.game.write_colors = lambda colors: self.writer.write(self.game, colors)
        self.game.restore = lambda: self.writer.restore(self.game)
        nothing = type('Off', (), {'status': lambda _: None})()
        core = Core(nothing, state=State(), azahar=self.game)
        service = type('Service', (), {'core': core})()
        self.assertEqual(TwitchService.live_target(service), 'azahar')
        core.apply({'kokiri': 'd01818'}, 'azahar')
        self.look()
        core.restore('azahar')
        self.assertEqual(self.game.get(SLOTS[0]), KOKIRI)
        self.assertEqual(core.state.snapshot()['colors'], {})
        self.game.titles = None
        self.assertIsNone(TwitchService.live_target(service))


class UsaWriterTests(WriterTests):
    """Every writer test again, as the USA game."""
    title = oot3d.USA_TITLE


class VersionTests(unittest.TestCase):
    def test_each_title_gets_its_table(self):
        self.assertEqual(oot3d.version_of([0x0004000000033600]).name, 'Europe')
        self.assertEqual(oot3d.version_of([0x0004000000033500]).name, 'USA (Rev 1)')
        # other processes may run beside the game
        self.assertEqual(oot3d.version_of([0x0004013000003202, 0x0004000000033500]).name, 'USA (Rev 1)')

    def test_unknown_titles_have_none(self):
        for titles in ([], [JAPAN_TITLE], [0x0004000000030800]):
            self.assertIsNone(oot3d.version_of(titles), titles)

    def test_usa_table(self):
        usa = oot3d.VERSIONS[oot3d.USA_TITLE]
        self.assertEqual((usa.play_ptr, usa.link_age), (0x005043E0, 0x0058795C))

    def test_status_names_the_version(self):
        for title, name in ((oot3d.EUR_TITLE, 'Europe'), (oot3d.USA_TITLE, 'USA (Rev 1)')):
            status = OoT3DTunicWriter().status(FakeGame(title))
            self.assertEqual(status['state'], 'waiting')
            self.assertIn(name, status['message'])


if __name__ == '__main__':
    unittest.main()
