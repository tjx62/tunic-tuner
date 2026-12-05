"""The HTTP API the picker page talks to (CORS only for pages served from localhost / 127.0.0.1).

  GET  /status, GET /state, POST /colors?target=retroarch|soh, POST /restore?target=soh
"""
import json, re
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from .colors import parse_body
from .core import Core

ORIGIN = re.compile(r'^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$')


def make_handler(ra, sail=None, core=None):
    """The page's HTTP API. Pass `core` to share one state with other color sources (chat, the app)."""
    core = core or Core(ra, sail)
    ra, sail = core.ra, core.sail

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
            path = urlparse(self.path).path
            if path not in ('/status', '/state'):
                return self._send(404, {'error': 'not found'})
            if self.headers.get('Origin') and not ORIGIN.match(self.headers['Origin']):
                return self._send(403, {})
            if path == '/state':
                s = core.state.snapshot()
                return self._send(200, {'target': s['target'], 'colors': {k: '#' + v for k, v in s['colors'].items()}})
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
                core.restore(target)
                return self._send(200, {'ok': True})
            try:
                n = int(self.headers.get('Content-Length', '0'))
                data = json.loads(self.rfile.read(min(n, 4096)))
                colors = parse_body(data)
            except ValueError:   # ColorError, bad JSON, bad Content-Length
                return self._send(400, {'error': 'expected {"kokiri":"#rrggbb", ...}'})
            core.apply(colors, target)
            self._send(200, {'ok': True, 'written': {k: '#' + v for k, v in colors.items()}})
    return H
