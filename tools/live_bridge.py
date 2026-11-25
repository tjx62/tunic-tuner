#!/usr/bin/env python3
"""Tunic Tint live bridge: browser (HTTP, localhost) -> RetroArch network commands (UDP 55355).

Writes the three tunic colors of Ocarina of Time NTSC-U 1.2 into the running game
(RetroArch + Mupen64Plus-Next) with WRITE_CORE_MEMORY. Python 3 standard library only.

  python tools/live_bridge.py                      # listens on 127.0.0.1:8814, RetroArch on 127.0.0.1:55355
  python tools/live_bridge.py --retroarch 172.20.0.1:55355 --port 8814

HTTP API (CORS only for pages served from localhost / 127.0.0.1):
  GET  /status   -> {"bridge": true, "retroarch": true|false, "info": "GET_STATUS PLAYING ..."}
  POST /colors   -> body {"kokiri":"#rrggbb","goron":"#rrggbb","zora":"#rrggbb"}  (any subset)
"""
import argparse, json, re, socket, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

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


def make_handler(ra):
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
            self._send(200, {'bridge': True, 'retroarch': info is not None, 'info': info})

        def do_POST(self):
            if urlparse(self.path).path != '/colors':
                return self._send(404, {'error': 'not found'})
            if self.headers.get('Origin') and not ORIGIN.match(self.headers['Origin']):
                return self._send(403, {'error': 'origin not allowed'})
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
            ra.write_colors(colors)
            self._send(200, {'ok': True, 'written': {k: '#' + v for k, v in colors.items()}})
    return H


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--port', type=int, default=8814, help='HTTP port for the browser (default 8814)')
    p.add_argument('--bind', default='127.0.0.1', help='address to listen on (default 127.0.0.1)')
    p.add_argument('--retroarch', default='127.0.0.1:55355', help='RetroArch network command host:port')
    a = p.parse_args()
    host, _, port = a.retroarch.partition(':')
    ra = RetroArch(host or '127.0.0.1', int(port or 55355))
    srv = ThreadingHTTPServer((a.bind, a.port), make_handler(ra))
    print('Tunic Tint bridge on http://%s:%d -> RetroArch %s:%d (Ctrl+C to stop)' % (a.bind, a.port, ra.addr[0], ra.addr[1]))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
