"""Which Ocarina of Time (N64) build is running, and where it keeps the tunic colors.

The colors are `Color_RGB8 sTunicColors[3]` (src/code/z_player_lib.c in zeldaret/oot): R,G,B for Kokiri,
Goron, Zora. Its address differs per build. A build is listed with an address only if a published source gives
that address; the others are recognised but refused, so nothing is ever written blind.

Detection: every build stores who compiled it and when (gBuildCreator, gBuildDate in src/boot/build.c) just
before the file table. The strings per build are in zeldaret/oot's Makefile (BUILD_CREATOR, BUILD_DATE,
BUILD_TIME); the file table's ROM offset is `dmadata_start` in baseroms/<version>/config.yml; the boot code is
loaded from ROM 0x1060 to RAM 0x80000460 (segments.csv), so RAM = ROM + 0x7FFFF400. Checked against an
NTSC 1.2 ROM: "zelda@srd44", "98-11-12 18:17:03" at 0x80006D30.
zeldaret/oot at 9c488d1fc73b1706eeabaf6cda76798161ca1ede.

OoT Randomizer is built on NTSC 1.0 and keeps its build strings, but NOT its tunic table: ASM/src/hacks.asm
("Update tunic color code to point to new table", `.orga 0xAEFFD0`, `li T9, CFG_TUNIC_COLORS`) makes the game
read the colors from the randomizer's own CFG_TUNIC_COLORS (ASM/src/config.asm), which Cosmetics.py
patch_tunic_colors fills; 0x00B6DA38, the vanilla 1.0 table, is only its fallback for old patch versions.
CFG_TUNIC_COLORS moves between releases, so the randomizer is refused: for 1.0 the instructions that load the
table's address must still be the original ones.
github.com/OoTRandomizer/OoT-Randomizer at ba29ca6a9196deece067d8d0a3aad12d0ba8056b.
"""
import re, struct
from collections import namedtuple

from .colors import TUNICS

# The game's own colors, the same in every build (sTunicColors in src/code/z_player_lib.c).
ORIGINAL_COLORS = {'kokiri': '1e691b', 'goron': '641400', 'zora': '003c64'}

#   id          zeldaret/oot's name for the build
#   tunics      RAM address of sTunicColors (Goron +3, Zora +6), or None: no source, so never written
#   file_table  ROM offset of the file table (dmadata_start); the build strings sit just before it
#   code        (address, bytes) that must also be in RAM, or None: how a modified game is told apart
Build = namedtuple('Build', 'id name creator date file_table tunics originals code')


def _build(id, name, date, file_table, tunics=None, creator='zelda@srd44', code=None):
    return Build(id, name, creator, date, file_table, tunics, ORIGINAL_COLORS, code)


def _gc(id, name, date, tunics=None):
    return _build(id, name, date, 0x7170, tunics, creator='zelda@srd022j')


# lui t9, 0x800F; addiu t9, t9, 0x7AD8 in Player_DrawImpl: the NTSC 1.0 code loading sTunicColors.
# Address: OoT-Randomizer hacks.asm `.orga 0xAEFFD0` with `.headersize (0x800110A0 - 0xA87000)`.
# Original instructions: github.com/shawlucas/oot_src_1.0 asm/code/z_player_lib.s (8007A074 27397AD8).
NTSC_10_CODE = (0x8007A070, struct.pack('>II', 0x3C19800F, 0x27397AD8))

BUILDS = (
    # 0x800F7AD8, two sources that agree:
    #  - github.com/LuigiBlood/zelda_dawn_dusk doc/addresses.txt at 0f76ab461d18, "_ddhook_setup_tunic_colors"
    #  - OoT-Randomizer Cosmetics.py patch_tunic_colors: ROM 0x00B6DA38; with the code file at ROM 0xA87000 and
    #    RAM 0x800110A0 (ASM/src/hacks.asm .headersize) that is 0x800F7AD8
    _build('ntsc-1.0', 'NTSC 1.0', '98-10-21 04:56:31', 0x7430, 0x800F7AD8, code=NTSC_10_CODE),
    # 0x800F7C98: LuigiBlood/zelda_dawn_dusk doc/addresses.txt at 0f76ab461d18, "_ddhook_setup_tunic_colors"
    _build('ntsc-1.1', 'NTSC 1.1', '98-10-26 10:58:45', 0x7430, 0x800F7C98),
    # 0x800F8128, three that agree:
    #  - confirmed in the running game (TP-35)
    #  - LuigiBlood/zelda_dawn_dusk doc/addresses.txt at 0f76ab461d18, "_ddhook_setup_tunic_colors"
    #  - wiki.cloudmodding.com/oot/Code_(File): "Tunic Colors" ROM 0xB6DA48; code file ROM 0xA87000, RAM 0x800116E0
    _build('ntsc-1.2', 'NTSC 1.2', '98-11-12 18:17:03', 0x7960, 0x800F8128),
    # zeldaret/oot at 9c488d1fc73b1706eeabaf6cda76798161ca1ede, CI run 48378015808.
    # Map downloads: https://nightly.link/zeldaret/oot/actions/runs/48378015808
    # The same sTunicColors lookup gives 0x800F7AD8, 0x800F7C98, 0x800F8128 and 0x800F4938
    # for NTSC 1.0, NTSC 1.1, NTSC 1.2 and GameCube Europe Master Quest, respectively.
    # oot-pal-1.0.map:21877, sTunicColors
    _build('pal-1.0', 'PAL 1.0', '98-11-10 14:34:22', 0x7950, 0x800F5A38),
    # oot-pal-1.1.map:21877, sTunicColors
    _build('pal-1.1', 'PAL 1.1', '98-11-18 17:36:49', 0x7950, 0x800F5A78),
    # oot-gc-jp.map:23443, sTunicColors
    _gc('gc-jp', 'GameCube (Japan)', '02-10-29 23:49:53', 0x800F6FF8),
    # oot-gc-jp-mq.map:23443, sTunicColors
    _gc('gc-jp-mq', 'GameCube Master Quest (Japan)', '02-10-30 00:15:15', 0x800F6FD8),
    # oot-gc-us.map:23444, sTunicColors
    _gc('gc-us', 'GameCube (USA)', '02-12-19 13:28:09', 0x800F6FD8),
    # oot-gc-us-mq.map:23444, sTunicColors
    _gc('gc-us-mq', 'GameCube Master Quest (USA)', '02-12-19 14:05:42', 0x800F6FB8),
    # oot-gc-eu.map:21876, sTunicColors
    _gc('gc-eu', 'GameCube (Europe)', '03-02-21 20:12:23', 0x800F4958),
    # 0x800F4938: zeldaret/oot at d59ca6cea2c0, tools/disasm/gc-eu-mq/variables.txt,
    # `sTunicColors = 0x800F4938; // size:0x9` (the file was removed in 681f276f8)
    _gc('gc-eu-mq', 'GameCube Master Quest (Europe)', '03-02-21 20:37:19', 0x800F4938),
    # oot-gc-jp-ce.map:23444, sTunicColors
    _gc('gc-jp-ce', "GameCube Collector's Edition (Japan)", '03-10-08 21:53:00', 0x800F6FD8),
)
BY_ID = {b.id: b for b in BUILDS}
SUPPORTED = ', '.join(b.name for b in BUILDS if b.tunics)

RAM_FROM_ROM = 0x7FFFF400
WINDOW = 0x40                # bytes read before the file table
BUILD_STRINGS = re.compile(rb'(zelda@srd[0-9a-z]+)\0+(\d\d-\d\d-\d\d \d\d:\d\d:\d\d)')

#   state    'ready' (colors can be written), 'unsupported' (a game we must not write to),
#            'waiting' (RetroArch answers but there is no game memory) or 'no_answer'
#   build    the recognised Build, or None
Game = namedtuple('Game', 'state build message')


def window(build):
    """(address, size) of the memory that holds `build`'s strings."""
    return build.file_table + RAM_FROM_ROM - WINDOW, WINDOW


def _unsupported(what, build=None):
    return Game('unsupported', build, 'unsupported game version: %s. Live colors work with Ocarina of Time %s.'
                % (what, SUPPORTED))


def detect(read, last=None):
    """The running Game. `read(address, size)` returns that N64 memory, b'' if the emulator refused, or None
    if it did not answer. `last` is the Build seen before: it is looked for first, so that confirming it
    takes one read."""
    places = list(dict.fromkeys(window(b) for b in ((last,) if last else ()) + BUILDS))
    readable = False
    for address, size in places:
        data = read(address, size)
        if data is None:
            return Game('no_answer', None, 'unsupported game version: could not read it, RetroArch did not answer')
        readable = readable or bool(data)
        found = BUILD_STRINGS.search(data)
        if not found:
            continue
        creator, date = (s.decode() for s in found.groups())
        build = next((b for b in BUILDS if (b.creator, b.date) == (creator, date)
                      and window(b) == (address, size)), None)
        if build:
            return _check(read, build)
    if not readable:
        return Game('waiting', None, 'unsupported game version: no game memory to read, is a game running?')
    return _unsupported('this is not a build of Ocarina of Time that the bridge knows')


def _check(read, build):
    if not build.tunics:
        return _unsupported('%s, whose tunic color address is not known' % build.name, build)
    if build.code:
        address, original = build.code
        found = read(address, len(original))
        if found is None:
            return Game('no_answer', None, 'unsupported game version: could not read it, RetroArch did not answer')
        if found != original:
            return _unsupported('a modified %s (such as OoT Randomizer), which keeps its tunic colors '
                                'somewhere else' % build.name, build)
    return Game('ready', build, 'Ocarina of Time %s' % build.name)


def addresses(build, colors):
    """colors: {tunic: 'rrggbb'} -> [(N64 address, byte)] for `build`."""
    return [(build.tunics + TUNICS.index(name) * 3 + i, byte)
            for name, h in colors.items() for i, byte in enumerate(bytes.fromhex(h))]
