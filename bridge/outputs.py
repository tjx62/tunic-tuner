"""Game outputs: RetroArch (UDP network commands) and Ship of Harkinian (Sail, TCP)."""
import json, socket, threading, time

from .colors import TUNICS

# NTSC-U 1.2, confirmed in emulation (TP-35): 3 bytes R,G,B per tunic, game uses the hex exactly.
BASE = 0x800F8128


class RetroArch:
    def __init__(self, host, port):
        self.addr = (host, port)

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

    def write_colors(self, colors):
        """colors: {tunic: 'rrggbb'}. Mupen64Plus-Next memory is word-swapped: N64 byte a lives at a ^ 3."""
        s = self._sock(0.05)
        try:
            for name, h in colors.items():
                base = BASE + TUNICS.index(name) * 3
                for i in range(3):
                    byte = int(h[i * 2:i * 2 + 2], 16)
                    s.sendto(('WRITE_CORE_MEMORY %x %02X' % ((base + i) ^ 3, byte)).encode(), self.addr)
        finally:
            s.close()


SOH_NAMES = {'kokiri': 'KokiriTunic', 'goron': 'GoronTunic', 'zora': 'ZoraTunic'}
SAIL_PORT = 43384


class Sail:
    """TCP server for Ship of Harkinian's Sail remote (SoH is the client). NUL-terminated JSON both ways.

    Colors are coalesced: set() stores the latest wanted colors, a sender thread pushes only what changed, at most
    every `interval` seconds. A newly connected (or reconnected) SoH gets the current colors straight away."""

    def __init__(self, host='127.0.0.1', port=SAIL_PORT, interval=0.05):
        self.interval = interval
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.conn = None
        self.wanted = {}      # tunic -> 'rrggbb' (or None = restore vanilla)
        self.sent = {}        # what the current connection has been sent
        self.nid = 0
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind((host, port))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()
        threading.Thread(target=self._sender, daemon=True).start()

    def connected(self):
        with self.lock:
            return self.conn is not None

    def set(self, colors):
        with self.lock:
            self.wanted.update(colors)
        self.wake.set()

    def restore(self):
        with self.lock:
            self.wanted = {t: None for t in set(self.wanted) | set(self.sent)}
        self.wake.set()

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
            while c.recv(4096):   # replies ({"type":"result",...}) are not needed; detect close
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

    def _msg(self, text):
        self.nid += 1
        return json.dumps({'id': self.nid, 'type': 'command', 'command': text}, separators=(',', ':')).encode() + b'\0'

    def _sender(self):
        while True:
            self.wake.wait()
            self.wake.clear()
            with self.lock:
                c = self.conn
                todo = [(t, v) for t, v in self.wanted.items() if c and self.sent.get(t, 'unset') != v]
            if todo:
                out = b''
                for t, v in todo:
                    n = 'gCosmetics.Link.%s' % SOH_NAMES[t]
                    if v is not None:
                        out += self._msg('set %s.Value #%sFF' % (n, v.upper())) + self._msg('set %s.Changed 1' % n)
                    else:
                        out += self._msg('set %s.Changed 0' % n)
                try:
                    c.sendall(out)
                    with self.lock:
                        if self.conn is c:
                            self.sent.update(dict(todo))
                except OSError:
                    self._drop(c)
            time.sleep(self.interval)   # throttle; the next change is picked up with the latest values
