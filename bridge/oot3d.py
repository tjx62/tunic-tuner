"""Tunic colors in Ocarina of Time 3D, written into a running Azahar. EUROPE and USA (Rev 1).

The color is not a number in RAM: it is painted into Link's 128x128 ETC1 texture (8 KB). So the green
pixels of the original texture are repainted and the result is written where the game draws from.

Adult Link: three textures (Kokiri, Goron, Zora) in writable memory, reached by pointers, with untouched
copies of all three next to them.

Child Link: the texture is drawn from video memory, which Azahar silently refuses to write. A copy of it
is left in writable memory, so the model's draw commands are pointed at that copy instead. Finding the
copy and the commands takes a search of the game's memory (about a second).

A scene load puts everything back, so a background thread looks a few times a second and paints again.

With the tunic mod installed (mods/oot3d/) none of that is needed: the game paints its own textures, and
the bridge only writes the colors into the mod's mailbox. The mod is noticed by the mailbox's magic."""
import struct, sys, threading, time, traceback
from collections import namedtuple

from . import etc1
from .colors import TUNICS

EUR_TITLE = 0x0004000000033600
USA_TITLE = 0x0004000000033500

# The static addresses, per version. Everything past them (the offsets below) is the same in both.
#   play_ptr  -> GlobalContext, the running scene
#   link_age     0 adult, 1 child
Version = namedtuple('Version', 'name play_ptr link_age')
VERSIONS = {
    EUR_TITLE: Version('Europe', play_ptr=0x005043E0, link_age=0x0058795C),
    # checked in the running game (TP-86): the same addresses as Europe. Rev 0 has the same title id
    # and has not been tried; the checks on everything read below keep us from writing if it differs.
    USA_TITLE: Version('USA (Rev 1)', play_ptr=0x005043E0, link_age=0x0058795C),
}
SUPPORTED = ' and '.join(v.name for v in VERSIONS.values())

# offsets in GlobalContext
PLAY_PLAYER = 0x20AC         # -> the Player actor (0 while a scene loads)
PLAY_FRAMES = 0x5BF4         # frames since the scene loaded: going back down means it loaded again
# offsets in Player
PLAYER_MODEL = 0x24DC        # -> model manager -> the model file ("cmb ")
PLAYER_TUNIC_ANIM = 0x2708   # -> adult tunic texture animation: [0] "cmab" file, then the pointers below
ANIM_SOURCES = 0x0C          # -> untouched textures, one after another: green, red (Goron), blue (Zora)
ANIM_SLOTS = 0x48            # three pointers to the textures that are drawn: Kokiri, Goron, Zora

HEAP, LINEAR = 0x08000000, 0x14000000
REGION = 0x04000000          # 64 MB of each is searched
VRAM, VRAM_SIZE = 0x1F000000, 0x00600000
VRAM_PHYSICAL, LINEAR_PHYSICAL = 0x18000000, 0x20000000
TEXTURE_UNIT_0 = 0x809F0081  # GPU command header; the texture's address / 8 is 16 bytes after it

CHILD_MODEL, CHILD_TEXTURE = b'childlink_v2', b'childlink_01'
TEXTURE_BYTES = 0x2000
SETTLE_FRAMES = 5            # give a new scene a moment to set up its draw commands
SEARCH_AGAIN = 2.0           # seconds before searching again after a search that found nothing

GREEN_REFERENCE = 110.0      # a typical green value of the original tunic: that bright becomes the exact color

# The tunic mod's mailbox; the layout is mods/oot3d/src/mailbox.h
MAILBOX = 0x005C6F00
MAILBOX_MAGIC = b'TNIC\x01'    # magic, then the version of the layout
MAILBOX_CHANGED = MAILBOX + 0x08
MAILBOX_COLORS = MAILBOX + 0x10  # u8 mask of the tunics to paint, then R, G, B for each tunic
MAILBOX_SIZE = 0x10 + 1 + 3 * len(TUNICS)


class NotSupported(Exception):
    """The game cannot take tunic colors; the message is shown to the user (HTTP 501)."""


class Lost(Exception):
    """The game stopped answering, or memory does not look as expected (a scene is loading)."""


def is_tunic_green(rgb):
    """The tunic's green, as opposed to the belt, trim and everything else on the texture."""
    r, g, b = rgb
    return g > 20 and g * 5 > r * 7 and g * 5 > b * 7     # more than 1.4 times, in whole numbers like the mod


def recolor(texture, color):
    """`texture` (ETC1 bytes of the green tunic) with its green painted `color` ('rrggbb'), shading kept."""
    target = bytes.fromhex(color)
    out = bytearray()
    for (block,) in struct.iter_unpack('<Q', texture):
        old = etc1.bases(block)
        if any(is_tunic_green(b) for b in old):
            new = [tuple(min(255, int(t * b[1] / GREEN_REFERENCE + 0.5)) for t in target) if is_tunic_green(b) else b
                   for b in old]
            block = etc1.with_bases(block, *new)
        out += struct.pack('<Q', block)
    return bytes(out)


def _same_texture(found, original):
    """True if `found` is `original`, painted or not: painting never touches a block without tunic green."""
    for i in range(0, len(original), 8):
        block = original[i:i + 8]
        if found[i:i + 8] != block and not any(map(is_tunic_green, etc1.bases(struct.unpack('<Q', block)[0]))):
            return False
    return True


def _probe(painted, original):
    """Offset of an 8-byte block that painting changes: reading it back tells if the paint is still there."""
    for i in range(0, len(painted), 8):
        if painted[i:i + 8] != original[i:i + 8]:
            return i
    return 0


def _read(azahar, addr, size):
    data = azahar.read_memory(addr, size)
    if data is None:
        raise Lost('no answer reading 0x%08x' % addr)
    return data


def _u32(azahar, addr):
    return struct.unpack('<I', _read(azahar, addr, 4))[0]


def _write(azahar, addr, data):
    if not azahar.write_memory(addr, data):
        raise Lost('no answer writing 0x%08x' % addr)


def _pointer(azahar, addr):
    """The pointer stored at `addr`, which has to point into the game's memory."""
    value = _u32(azahar, addr)
    if not HEAP <= value < LINEAR + REGION:
        raise Lost('no pointer at 0x%08x' % addr)
    return value


def _words(memory, value):
    """Offsets in `memory` where the 32-bit word `value` is stored."""
    key = struct.pack('<I', value)
    at = memory.find(key)
    while at >= 0:
        if at % 4 == 0:
            yield at
        at = memory.find(key, at + 1)


def version_of(titles):
    """The Version of OoT3D among the running title ids, or None."""
    return next((VERSIONS[t] for t in titles if t in VERSIONS), None)


def read_mailbox(azahar):
    """The tunic mod's mailbox, or None if the mod is not running (or has not had a frame of play yet)."""
    data = azahar.read_memory(MAILBOX, MAILBOX_SIZE)
    return data if data and data.startswith(MAILBOX_MAGIC) else None


def post_colors(azahar, mailbox, colors):
    """Put `colors` ({tunic: 'rrggbb'}) in the mailbox, keeping the tunics not named. None clears all.

    Writes only when the mailbox says something else; the mod does the rest, also after scene loads."""
    old = mailbox[MAILBOX_COLORS - MAILBOX:]
    new = bytearray(old)
    if colors is None:
        new[0] = 0
    else:
        for tunic, color in colors.items():
            i = TUNICS.index(tunic)
            new[0] |= 1 << i
            new[1 + 3 * i:4 + 3 * i] = bytes.fromhex(color)
    if new != old:
        _write(azahar, MAILBOX_COLORS, bytes(new))
        changed = struct.unpack_from('<I', mailbox, MAILBOX_CHANGED - MAILBOX)[0]
        _write(azahar, MAILBOX_CHANGED, struct.pack('<I', (changed + 1) & 0xFFFFFFFF))


class Scene:
    """Where Link is right now. `key` changes when anything we found earlier may have moved."""

    def __init__(self, azahar, version):
        self.play = _pointer(azahar, version.play_ptr)
        self.player = _pointer(azahar, self.play + PLAY_PLAYER)
        self.frames = _u32(azahar, self.play + PLAY_FRAMES)
        self.child = _u32(azahar, version.link_age) == 1
        self.model = _pointer(azahar, _pointer(azahar, self.player + PLAYER_MODEL))
        self.version = version
        self.key = (version, self.play, self.player, self.model, self.child)


class OoT3DTunicWriter:
    """The one place that knows where OoT3D keeps its tunic colors.

    write() and restore() are called by the bridge. After the first write() a background thread keeps
    the wanted colors on Link, through scene loads and age changes, until restore(). With the tunic mod
    the thread only has to see that the mailbox still holds them (the game may have been restarted)."""

    def __init__(self, interval=0.3):
        self.interval = interval
        self.lock = threading.RLock()     # one at a time works on the game's memory
        self.wanted = {}                  # tunic -> 'rrggbb'
        self.wake = threading.Event()
        self.stopped = threading.Event()
        self.thread = None
        self._forget()

    # -- what the bridge calls

    def write(self, azahar, colors):
        """colors: {tunic: 'rrggbb'} from bridge.colors (hex digits in either case).

        Returns at once; the thread paints within a moment, or as soon as the game is in a scene.
        Raises NotSupported if Azahar is running something else."""
        self._check_game(azahar)
        with self.lock:
            self.wanted.update({t: c.lower() for t, c in colors.items()})
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, args=(azahar,), daemon=True)
                self.thread.start()
        self.wake.set()

    def restore(self, azahar):
        """Put the game's own colors back and stop painting.

        If Link is not on screen there is nothing to undo: the next scene load brings the originals."""
        version = self._check_game(azahar)
        with self.lock:
            self.wanted = {}
            mailbox = read_mailbox(azahar) if version else None
            if mailbox:
                try:
                    post_colors(azahar, mailbox, None)
                except Lost:
                    pass
            elif version:
                try:
                    scene = Scene(azahar, version)
                    if scene.child:
                        self._restore_child(azahar, scene)
                    else:
                        self._restore_adult(azahar, scene)
                except Lost:
                    pass
            self._forget()

    def status(self, azahar):
        """{'state': 'offline' | 'unsupported' | 'waiting' | 'ready', 'message': text to show}.

        When ready, also 'mode': 'mod' (the tunic mod paints) or 'repaint' (the bridge does)."""
        titles = azahar.title_ids()
        if titles is None:
            return {'state': 'offline', 'message': 'Azahar is not answering'}
        version = version_of(titles)
        if version is None:
            return {'state': 'unsupported', 'message': self._unsupported(titles)}
        found = 'Ocarina of Time 3D, %s, found' % version.name
        mod = read_mailbox(azahar) is not None
        if mod:
            found += ', with the tunic mod'
        try:
            Scene(azahar, version)
        except Lost:
            return {'state': 'waiting', 'message': found + '; waiting for Link (load a save)'}
        return {'state': 'ready', 'mode': 'mod' if mod else 'repaint', 'message': found}

    def stop(self):
        """End the background thread (for tests)."""
        self.stopped.set()
        self.wake.set()
        if self.thread:
            self.thread.join(5)

    # -- the thread

    def _run(self, azahar):
        while not self.stopped.is_set():
            self.wake.wait(self.interval)
            self.wake.clear()
            if self.stopped.is_set():
                return
            try:
                self.apply(azahar)
            except Exception:   # a surprise in the game's memory must not end the thread
                traceback.print_exc(file=sys.stderr)
                self.stopped.wait(SEARCH_AGAIN)

    def apply(self, azahar):
        """One look at the game: paint whatever is wanted and not there. Cheap when all is in place."""
        with self.lock:
            if not self.wanted:
                return
            titles = azahar.title_ids()
            version = version_of(titles or [])
            if version is None:
                self._forget()
                return
            try:
                mailbox = read_mailbox(azahar)
                if mailbox:
                    self._forget()
                    post_colors(azahar, mailbox, self.wanted)
                    return
                scene = Scene(azahar, version)
                if scene.key != self.key or scene.frames < self.frames:
                    self._forget()          # a scene loaded (or the age changed): look again
                    self.key = scene.key
                self.frames = scene.frames
                if scene.frames < SETTLE_FRAMES:
                    return
                if scene.child:
                    self._paint_child(azahar, scene)
                else:
                    self._paint_adult(azahar, scene)
            except Lost:
                self._forget()

    def _forget(self):
        """Drop every address found: after a scene load that memory holds something else."""
        self.key, self.frames = None, 0
        self.copies = None          # child: the writable texture copies found by the search
        self.searched = None        # child: when a search last found nothing
        self.sources = None         # adult: (address, the three untouched textures)
        self.painted = {}           # texture address -> (color, probe offset, the 8 bytes written there)

    # -- painting

    def _paint(self, azahar, addr, original, color):
        """Make the texture at `addr` the `color` version of `original`; writes only when it is not."""
        done = self.painted.get(addr)
        if done and done[0] == color and _read(azahar, addr + done[1], 8) == done[2]:
            return
        texture = recolor(original[0], color)
        at = _probe(texture, original[1])
        _write(azahar, addr, texture)
        self.painted[addr] = (color, at, texture[at:at + 8])

    # -- adult

    def _adult(self, azahar, scene):
        """(the three untouched textures, the three drawn textures' addresses)."""
        anim = _pointer(azahar, scene.player + PLAYER_TUNIC_ANIM)
        if _read(azahar, _pointer(azahar, anim), 4) != b'cmab':
            raise Lost('no tunic textures')
        green = _pointer(azahar, anim + ANIM_SOURCES)
        slots = [_pointer(azahar, anim + ANIM_SLOTS + 4 * i) for i in range(len(TUNICS))]
        if not self.sources or self.sources[0] != green:
            data = _read(azahar, green, TEXTURE_BYTES * len(TUNICS))
            self.sources = (green, [data[i:i + TEXTURE_BYTES] for i in range(0, len(data), TEXTURE_BYTES)])
        return self.sources[1], slots

    def _paint_adult(self, azahar, scene):
        originals, slots = self._adult(azahar, scene)
        for tunic, original, slot in zip(TUNICS, originals, slots):
            if tunic in self.wanted:
                # every tunic is painted from the green one, so one rule finds the cloth on all three
                self._paint(azahar, slot, (originals[0], original), self.wanted[tunic])

    def _restore_adult(self, azahar, scene):
        originals, slots = self._adult(azahar, scene)
        for original, slot in zip(originals, slots):
            _write(azahar, slot, original)

    # -- child (wears only the Kokiri tunic)

    def _paint_child(self, azahar, scene):
        color = self.wanted.get('kokiri')
        if color is None:
            return
        if self.copies is not None and not all(self._still_there(azahar, c) for c in self.copies):
            self._forget()          # the game reused that memory: never write there without finding it again
            self.key, self.frames = scene.key, scene.frames
        if self.copies is None:
            if self.searched is not None and time.monotonic() - self.searched < SEARCH_AGAIN:
                return
            found = self._search_child(azahar, scene)
            now = Scene(azahar, scene.version)    # the search takes a while: did the scene change under it?
            if now.key != scene.key or now.frames < scene.frames:
                raise Lost('the scene changed during the search')
            if not found:
                self.searched = time.monotonic()
                return
            self.copies = found
        for copy in self.copies:
            new = copy['linear'] not in self.painted
            self._paint(azahar, copy['linear'], (copy['original'], copy['original']), color)
            if new:                 # paint first, then point the model at the painted copy
                for command in copy['commands']:
                    _write(azahar, command, struct.pack('<I', copy['new_word']))

    def _still_there(self, azahar, copy):
        done = self.painted.get(copy['linear'])
        if done and _read(azahar, copy['linear'] + done[1], 8) != done[2]:
            return False
        return all(_u32(azahar, c) == copy['new_word'] for c in copy['commands']) if done else True

    def _restore_child(self, azahar, scene):
        copies = self.copies
        if copies is None or scene.key != self.key or not all(self._still_there(azahar, c) for c in copies):
            copies = self._search_child(azahar, scene)     # also finds paint left by an earlier run
        for copy in copies:
            for command in copy['commands']:
                _write(azahar, command, struct.pack('<I', copy['orig_word']))
            _write(azahar, copy['linear'], copy['original'])

    def _search_child(self, azahar, scene):
        """The writable copies of child Link's tunic texture and the draw commands that could use them."""
        model = _read(azahar, scene.model, 0x10000)
        if model[:4] != b'cmb ' or model[0x10:0x20].split(b'\0')[0] != CHILD_MODEL:
            raise Lost('not the child model')
        textures = model.find(b'tex ')
        if textures < 0:
            raise Lost('no textures in the child model')
        count = struct.unpack_from('<I', model, textures + 8)[0]
        for i in range(min(count, 64)):
            entry = textures + 0x0C + i * 0x24
            if model[entry + 0x14:entry + 0x24].split(b'\0')[0] == CHILD_TEXTURE:
                size = struct.unpack_from('<I', model, entry)[0]
                offset = struct.unpack_from('<I', model, entry + 0x10)[0]
                break
        else:
            raise Lost('no tunic texture in the child model')
        if size != TEXTURE_BYTES:
            raise Lost('unexpected tunic texture size %d' % size)
        data = scene.model + struct.unpack_from('<I', model, 0x40)[0] + offset
        original = _read(azahar, data, size)

        # the record of the upload to video memory: [video address, linear copy, source in the model]
        linear = _read(azahar, LINEAR, REGION)
        uploads = set()
        for at in _words(linear, data):
            if at >= 8:
                video, copy = struct.unpack_from('<II', linear, at - 8)
                if VRAM <= video < VRAM + VRAM_SIZE and LINEAR <= copy <= LINEAR + REGION - size:
                    uploads.add((video, copy))
        if not uploads:
            return []
        heap = _read(azahar, HEAP, REGION)
        found = []
        for video, copy in sorted(uploads):
            orig_word = (video - VRAM + VRAM_PHYSICAL) >> 3
            new_word = (copy - LINEAR + LINEAR_PHYSICAL) >> 3
            # new_word too: an earlier run of the bridge may have repointed them already
            commands = [HEAP + at for word in (orig_word, new_word) for at in _words(heap, word)
                        if at >= 16 and struct.unpack_from('<I', heap, at - 16)[0] == TEXTURE_UNIT_0]
            # the copy must still hold this texture, or that memory is something else by now
            if commands and _same_texture(linear[copy - LINEAR:copy - LINEAR + size], original):
                found.append({'linear': copy, 'original': original, 'commands': sorted(commands),
                              'orig_word': orig_word, 'new_word': new_word})
        return found

    # -- which game

    def _check_game(self, azahar):
        """The running game's Version, or None if Azahar does not answer. NotSupported for any other game."""
        titles = azahar.title_ids()
        if titles is None:
            return None
        version = version_of(titles)
        if version is None:
            raise NotSupported(self._unsupported(titles))
        return version

    @staticmethod
    def _unsupported(titles):
        running = ', '.join('%016x' % t for t in titles) or 'no game it will name'
        return ('Only the %s versions of Ocarina of Time 3D (titles %s) are supported; Azahar is running %s'
                % (SUPPORTED, ', '.join('%016x' % t for t in VERSIONS), running))
