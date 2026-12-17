"""Game outputs: RetroArch (UDP network commands), Ship of Harkinian (Sail, TCP), Project64 (a script, TCP)
and Azahar (UDP RPC)."""
import json, random, socket, struct, threading, time

from . import n64_versions
from .colors import TUNICS, VANILLA
from .oot3d import NotSupported, OoT3DTunicWriter

# NTSC-U 1.2's tunic colors, confirmed in emulation (TP-35). Every build's address: n64_versions.py.
BASE = n64_versions.BY_ID['ntsc-1.2'].tunics


class RetroArch:
    def __init__(self, host, port):
        self.addr = (host, port)
        self.build = None    # the n64_versions.Build seen last, looked for first next time

    def _sock(self, wait):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(wait)
        return s

    def command(self, text, wait=0.4):
        """Send one command, return the reply text or None if RetroArch did not answer."""
        s = self._sock(wait)
        try:
            s.sendto(text.encode(), self.addr)
            return s.recvfrom(4096)[0].decode(errors='replace').strip()
        except OSError:
            return None
        finally:
            s.close()

    def status(self):
        r = self.command('GET_STATUS')
        return r if r and r.startswith('GET_STATUS') else None

    def read_memory(self, addr, size):
        """`size` bytes of N64 memory at `addr` (both multiples of 4), b'' if RetroArch could not read there,
        or None if it did not answer. Mupen64Plus-Next memory is word-swapped: N64 byte a lives at a ^ 3."""
        reply = self.command('READ_CORE_MEMORY %x %d' % (addr, size))
        if reply is None:
            return None
        parts = reply.split()      # READ_CORE_MEMORY <address> <byte>... , or ... -1 <reason>
        try:
            if parts[0] != 'READ_CORE_MEMORY' or int(parts[1], 16) != addr or len(parts) != size + 2:
                return b''
            raw = bytes(int(p, 16) for p in parts[2:])
        except (ValueError, IndexError):
            return b''
        return bytes(raw[i ^ 3] for i in range(size))

    def game_status(self):
        """The running game as an n64_versions.Game. Asks every time, so a changed game is noticed."""
        game = n64_versions.detect(self.read_memory, self.build)
        self.build = game.build
        return game

    def write_colors(self, colors):
        """colors: {tunic: 'rrggbb'}. Raises NotSupported, writing nothing, unless the running game is a build
        whose tunic color address is known. N64 byte a is written at a ^ 3."""
        game = self.game_status()
        if game.state != 'ready':
            raise NotSupported(game.message)
        s = self._sock(0.05)
        try:
            for addr, byte in n64_versions.addresses(game.build, colors):
                s.sendto(('WRITE_CORE_MEMORY %x %02X' % (addr ^ 3, byte)).encode(), self.addr)
        finally:
            s.close()


class TunicServer:
    """TCP server a game connects to (the game side is the client). One connection; the newest wins.

    Colors are coalesced: the latest wanted value per tunic is stored, a sender thread pushes only what changed, at
    most every `interval` seconds. A newly connected (or reconnected) game gets the current values straight away.
    Subclasses say what a value is and turn the changed ones into bytes (_encode)."""

    def __init__(self, host, port, interval=0.05):
        self.interval = interval
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.conn = None
        self.wanted = {}      # tunic -> the value _encode() takes
        self.sent = {}        # what the current connection has been sent
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.srv.bind((host, port))
        except OSError:
            self.srv.close()      # a busy port must not leak the socket
            raise
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()
        threading.Thread(target=self._sender, daemon=True).start()

    def connected(self):
        with self.lock:
            return self.conn is not None

    def _accept(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self.lock:
                old, self.conn, self.sent = self.conn, c, {}   # reconnect: resend everything
            if old:
                try: old.close()
                except OSError: pass
            threading.Thread(target=self._reader, args=(c,), daemon=True).start()
            self.wake.set()

    def _reader(self, c):
        try:
            while c.recv(4096):   # nothing the game says is needed; detect close
                pass
        except OSError:
            pass
        self._drop(c)

    def _drop(self, c):
        with self.lock:
            if self.conn is c:
                self.conn = None
        try: c.close()
        except OSError: pass

    def _sender(self):
        while True:
            self.wake.wait()
            self.wake.clear()
            with self.lock:
                c = self.conn
                todo = [(t, v) for t, v in self.wanted.items() if c and self.sent.get(t, 'unset') != v]
            if todo:
                try:
                    c.sendall(self._encode(todo))
                    with self.lock:
                        if self.conn is c:
                            self.sent.update(dict(todo))
                except OSError:
                    self._drop(c)
            time.sleep(self.interval)   # throttle; the next change is picked up with the latest values


SOH_NAMES = {'kokiri': 'KokiriTunic', 'goron': 'GoronTunic', 'zora': 'ZoraTunic'}
SAIL_PORT = 43384


class Sail(TunicServer):
    """TCP server for Ship of Harkinian's Sail remote (SoH is the client). NUL-terminated JSON both ways.

    A value is 'rrggbb', or None = restore vanilla. Replies ({"type":"result",...}) are not read."""

    def __init__(self, host='127.0.0.1', port=SAIL_PORT, interval=0.05):
        self.nid = 0
        super().__init__(host, port, interval)

    def set(self, colors):
        with self.lock:
            self.wanted.update(colors)
        self.wake.set()

    def restore(self):
        with self.lock:
            self.wanted = {t: None for t in set(self.wanted) | set(self.sent)}
        self.wake.set()

    def _msg(self, text):
        self.nid += 1
        return json.dumps({'id': self.nid, 'type': 'command', 'command': text}, separators=(',', ':')).encode() + b'\0'

    def _encode(self, todo):
        out = b''
        for t, v in todo:
            n = 'gCosmetics.Link.%s' % SOH_NAMES[t]
            if v is not None:
                out += self._msg('set %s.Value #%sFF' % (n, v.upper())) + self._msg('set %s.Changed 1' % n)
            else:
                out += self._msg('set %s.Changed 0' % n)
        return out


PJ64_PORT = 8815


class Pj64(TunicServer):
    """TCP server for the Project64 script mods/project64/tunic-bridge.js (the script is the client).

    One ASCII line per tunic, bridge to script only:
      set <kokiri|goron|zora> <rrggbb>      write the color and keep it there (the game reloads its own on reset)
      restore <kokiri|goron|zora> <rrggbb>  write the game's own color once, then leave that tunic alone"""

    def __init__(self, host='127.0.0.1', port=PJ64_PORT, interval=0.05):
        super().__init__(host, port, interval)

    def set(self, colors):
        with self.lock:
            self.wanted.update((t, ('set', h.lower())) for t, h in colors.items())
        self.wake.set()

    def restore(self):
        """All three tunics, whatever this bridge sent before: the script may hold colors from an earlier run."""
        with self.lock:
            self.wanted = {t: ('restore', VANILLA[t]) for t in TUNICS}
            self.sent = {}
        self.wake.set()

    def _encode(self, todo):
        return ''.join('%s %s %s\n' % (verb, t, h) for t, (verb, h) in todo).encode('ascii')


AZAHAR_PORT = 45987
# Azahar's RPC protocol (src/core/rpc/packet.h): a little-endian header of four u32 (version, request id,
# packet type, data size), then the data. Both memory requests start their data with u32 address, u32 size.
AZAHAR_HEADER = struct.Struct('<IIII')
AZAHAR_VERSION = 2
AZAHAR_READ, AZAHAR_WRITE, AZAHAR_PROCESS_LIST = 1, 2, 3
AZAHAR_MAX_DATA = 32 * 1024               # data bytes in one packet, either way
AZAHAR_MAX_WRITE = AZAHAR_MAX_DATA - 8    # a write's data also holds the address and size
AZAHAR_PROBE = 0x00100000                 # where every 3DS program's code starts; status() reads 4 bytes there


class Azahar:
    """Client of the Azahar (3DS emulator) RPC server: reads and writes the running game's virtual memory.

    The server is off by default (Emulation > Configure > Debug > Enable RPC server)."""

    def __init__(self, host='127.0.0.1', port=AZAHAR_PORT, timeout=0.4, tunics=None):
        self.addr = (host, port)
        self.timeout = timeout
        self.tunics = tunics or OoT3DTunicWriter()

    def _request(self, kind, data):
        """Send one request, return the reply's data (empty = Azahar refused it) or None if nothing answered."""
        rid = random.getrandbits(32)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(self.addr)
            s.send(AZAHAR_HEADER.pack(AZAHAR_VERSION, rid, kind, len(data)) + data)
            end = time.monotonic() + self.timeout
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                s.settimeout(left)
                reply = s.recv(AZAHAR_HEADER.size + AZAHAR_MAX_DATA)
                if len(reply) < AZAHAR_HEADER.size:
                    continue
                version, got_id, got_kind, size = AZAHAR_HEADER.unpack_from(reply)
                body = reply[AZAHAR_HEADER.size:]
                if (version, got_id, got_kind, size) == (AZAHAR_VERSION, rid, kind, len(body)):
                    return body
        except OSError:
            return None
        finally:
            s.close()

    def read_memory(self, addr, size):
        """`size` bytes at guest address `addr`, or None if Azahar did not answer or refused."""
        out = bytearray()
        while len(out) < size:
            n = min(size - len(out), AZAHAR_MAX_DATA)
            body = self._request(AZAHAR_READ, struct.pack('<II', addr + len(out), n))
            if body is None or len(body) != n:
                return None
            out += body
        return bytes(out)

    def write_memory(self, addr, data):
        """Write `data` at guest address `addr`; True if Azahar answered every packet.

        Azahar answers the same way when it ignores a write outside the game's memory regions,
        so read the bytes back if you need to be sure."""
        for i in range(0, len(data), AZAHAR_MAX_WRITE):
            chunk = data[i:i + AZAHAR_MAX_WRITE]
            if self._request(AZAHAR_WRITE, struct.pack('<II', addr + i, len(chunk)) + chunk) is None:
                return False
        return True

    def title_ids(self):
        """The title ids of the running programs (the game's among them), or None if Azahar did not answer."""
        body = self._request(AZAHAR_PROCESS_LIST, struct.pack('<II', 0, 0x7FFFFFFF))
        if body is None:
            return None
        # u32 count, then per process: u32 id, u64 title id, 8 bytes of name
        count = struct.unpack_from('<I', body)[0] if len(body) >= 4 else 0
        return [struct.unpack_from('<Q', body, 8 + i * 0x14)[0] for i in range(min(count, (len(body) - 4) // 0x14))]

    def status(self):
        """True if the RPC server answers a small memory read (it only runs while a game does)."""
        return self.read_memory(AZAHAR_PROBE, 4) is not None

    def game_status(self):
        """Whether the running game can take colors: {'state': ..., 'message': ...} (see OoT3DTunicWriter)."""
        return self.tunics.status(self)

    def write_colors(self, colors):
        """colors: {tunic: 'rrggbb'}. Raises NotSupported for a game other than OoT3D (Europe or USA)."""
        self.tunics.write(self, colors)

    def restore(self):
        """The game's own tunic colors again."""
        self.tunics.restore(self)
