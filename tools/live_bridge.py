#!/usr/bin/env python3
"""Tunic Tint live bridge: browser (HTTP, localhost) -> RetroArch network commands (UDP 55355).

Writes the three tunic colors of Ocarina of Time NTSC-U 1.2 into the running game
(RetroArch + Mupen64Plus-Next) with WRITE_CORE_MEMORY. Python 3 standard library only.

  python tools/live_bridge.py                      # listens on 127.0.0.1:8814, RetroArch on 127.0.0.1:55355
  python tools/live_bridge.py --retroarch 172.20.0.1:55355 --port 8814

Ship of Harkinian: the bridge also LISTENS on 127.0.0.1:43384 (--sail-port). SoH's built-in remote "Sail"
(Network > Sail > Enable) is a TCP client that connects there; messages are JSON, each ended by a NUL byte.
Per tunic the bridge sends `set gCosmetics.Link.<Kokiri|Goron|Zora>Tunic.Value #RRGGBBFF` and `... .Changed 1`.

HTTP API (CORS only for pages served from localhost / 127.0.0.1):
  GET  /status   -> {"bridge": true, "retroarch": true|false, "soh": true|false, "info": "GET_STATUS PLAYING ..."}
  POST /colors   -> body {"kokiri":"#rrggbb","goron":"#rrggbb","zora":"#rrggbb"}  (any subset)
                    ?target=retroarch (default) or ?target=soh
  POST /restore?target=soh -> vanilla tunic colors again (Changed 0)
"""
import argparse, json, re, socket, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

# NTSC-U 1.2, confirmed in emulation (TP-35): 3 bytes R,G,B per tunic, game uses the hex exactly.
BASE = 0x800F8128
TUNICS = ('kokiri', 'goron', 'zora')
HEX = re.compile(r'^#?([0-9a-fA-F]{6})$')
ORIGIN = re.compile(r'^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$')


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


def make_handler(ra, sail=None):
    class H(BaseHTTPRequestHandler):
        server_version = 'TunicBridge'

        def log_message(self, *a):
            pass

        def _cors(self):
            o = self.headers.get('Origin')
            if o is None:
                return True
            if not ORIGIN.match(o):
                return False
            self.send_header('Access-Control-Allow-Origin', o)
            self.send_header('Vary', 'Origin')
            return True

        def _send(self, code, obj):
            if self.headers.get('Origin') and not ORIGIN.match(self.headers['Origin']):
                code, obj = 403, {'error': 'origin not allowed'}
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self._cors()
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            if not ORIGIN.match(self.headers.get('Origin', '')):
                self.send_response(403); self.end_headers(); return
            self.send_response(204)
            self._cors()
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.send_header('Access-Control-Allow-Private-Network', 'true')
            self.send_header('Access-Control-Max-Age', '600')
            self.end_headers()

        def do_GET(self):
            if urlparse(self.path).path != '/status':
                return self._send(404, {'error': 'not found'})
            if self.headers.get('Origin') and not ORIGIN.match(self.headers['Origin']):
                return self._send(403, {})
            info = ra.status()
            self._send(200, {'bridge': True, 'retroarch': info is not None, 'info': info,
                             'soh': bool(sail and sail.connected()), 'sail': sail is not None})

        def do_POST(self):
            u = urlparse(self.path)
            if u.path not in ('/colors', '/restore'):
                return self._send(404, {'error': 'not found'})
            target = (parse_qs(u.query).get('target') or ['retroarch'])[0]
            if target not in ('retroarch', 'soh') or (target == 'soh' and not sail):
                return self._send(400, {'error': 'unknown target'})
            if self.headers.get('Origin') and not ORIGIN.match(self.headers['Origin']):
                return self._send(403, {'error': 'origin not allowed'})
            if u.path == '/restore':
                if target != 'soh':
                    return self._send(400, {'error': 'restore is for target=soh'})
                sail.restore()
                return self._send(200, {'ok': True})
            try:
                n = int(self.headers.get('Content-Length', '0'))
                data = json.loads(self.rfile.read(min(n, 4096)))
                colors = {}
                for k, v in data.items():
                    m = HEX.match(v) if isinstance(v, str) else None
                    if k not in TUNICS or not m:
                        raise ValueError('bad entry: %r' % k)
                    colors[k] = m.group(1)
            except (ValueError, AttributeError):
                return self._send(400, {'error': 'expected {"kokiri":"#rrggbb", ...}'})
            if target == 'soh':
                sail.set(colors)
            else:
                ra.write_colors(colors)
            self._send(200, {'ok': True, 'written': {k: '#' + v for k, v in colors.items()}})
    return H


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--port', type=int, default=8814, help='HTTP port for the browser (default 8814)')
    p.add_argument('--bind', default='127.0.0.1', help='address to listen on (default 127.0.0.1)')
    p.add_argument('--retroarch', default='127.0.0.1:55355', help='RetroArch network command host:port')
    p.add_argument('--sail-port', type=int, default=SAIL_PORT, help='TCP port Ship of Harkinian connects to (default 43384; 0 = off)')
    a = p.parse_args()
    host, _, port = a.retroarch.partition(':')
    ra = RetroArch(host or '127.0.0.1', int(port or 55355))
    sail = None
    if a.sail_port:
        try:
            sail = Sail(a.bind, a.sail_port)
        except OSError as e:
            print('Sail port %d not available (%s): Ship of Harkinian live update is off' % (a.sail_port, e), file=sys.stderr)
    srv = ThreadingHTTPServer((a.bind, a.port), make_handler(ra, sail))
    print('Tunic Tint bridge on http://%s:%d -> RetroArch %s:%d (Ctrl+C to stop)' % (a.bind, a.port, ra.addr[0], ra.addr[1]))
    if sail:
        print('Waiting for Ship of Harkinian (Sail) on %s:%d' % (a.bind, sail.port))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
