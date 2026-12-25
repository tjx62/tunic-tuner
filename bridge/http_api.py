"""The HTTP API the picker page talks to (CORS only for pages from localhost / 127.0.0.1, the hosted picker and configured extra origins).

  GET  /status, GET /state, POST /colors?target=retroarch|soh|azahar|pj64, POST /restore?target=soh|azahar|pj64
  (target=azahar answers 501 when Azahar runs a game other than Ocarina of Time 3D, Europe or USA;
   target=retroarch answers 501, writing nothing, unless it runs a known Ocarina of Time build: n64_versions.py.
   /status tells which, in retroarch_game: {state: ready|unsupported|waiting|no_answer, version, message})
  With a TwitchService:
  GET  /twitch/status, POST /twitch/login|logout|connect|disconnect, GET|PUT /chat/config, GET /chat/recent
  POST /twitch/hype-test: a ~20 s test rainbow without Twitch (again = restart); 409 + error when it can't run.
  /twitch/* and /chat/* answer pages from this computer only (localhost, 127.0.0.1, [::1]): never the hosted
  picker or extra origins. Every route answers only when the Host header names this computer (DNS rebinding).
  Sign-in changes and chat-rule changes print one line each (audit) with the request's Origin, never a token.
  /twitch/status: hype_train (Twitch's state) and hype_rainbow (running, test, level, hue, colors, target).
"""
import json, os, re
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from .chat_rules import ConfigError
from .colors import parse_body
from .core import Core
from .oot3d import NotSupported
from .twitch_auth import AuthError

ORIGIN = re.compile(r'^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$')
HOSTED_ORIGIN = 'https://tunic-tuner.github.io'      # the hosted picker (GitHub Pages)
ORIGINS_ENV = 'TUNIC_BRIDGE_ORIGINS'            # extra exact origins, comma separated
_HTTPS_ORIGIN = re.compile(r'^https://[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:\d{1,5})?$')


def clean_origin(text):
    """One extra allowed origin, exactly scheme://host[:port]: lowercase it, or ValueError.
    https only (http is for the loopback origins, always allowed); no wildcards, paths or `*`."""
    o = text.strip().lower() if isinstance(text, str) else ''
    if not (_HTTPS_ORIGIN.match(o) or ORIGIN.match(o)):
        raise ValueError('not an origin like https://example.com or https://localhost:8443: %r' % (text,))
    return o


def origins_from_env(env=None):
    """The extra origins in TUNIC_BRIDGE_ORIGINS (ValueError on a bad one)."""
    raw = (os.environ if env is None else env).get(ORIGINS_ENV, '')
    return [clean_origin(t) for t in raw.split(',') if t.strip()]


HOST = re.compile(r'^(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?$', re.I)
LOCAL_ONLY = ('/twitch/', '/chat/')              # routes only a loopback page may use


def describe_change(old, new):
    """One line naming the chat settings that differ, `name: old -> new` (nothing if none)."""
    def show(v):
        t = json.dumps(v) if not isinstance(v, str) else v
        return t if len(t) <= 60 else t[:57] + '...'
    parts = []
    for k in new:
        a, b = old.get(k), new[k]
        if a == b:
            continue
        hint = ''
        if isinstance(b, bool):
            hint = ' (turned on)' if b else ' (turned off)'
        elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
            hint = ' (raised)' if b > a else ' (lowered)'
        parts.append('%s: %s -> %s%s' % (k, show(a), show(b), hint))
    return '; '.join(parts)


def _print_audit(line):
    print(line, flush=True)


TWITCH_POSTS = ('/twitch/login', '/twitch/logout', '/twitch/connect', '/twitch/disconnect')


def make_handler(ra, sail=None, core=None, twitch=None, azahar=None, pj64=None, extra_origins=(), audit=None,
                 live_origins=None):
    """The page's HTTP API. Pass `core` to share one state with other color sources (chat, the app).
    `twitch` (a TwitchService) adds the /twitch/* and /chat/* routes.
    `audit(line)` gets one line per sensitive change (default: print it). Never a token.
    Allowed page origins: the loopback ones, HOSTED_ORIGIN, `extra_origins` and what `live_origins()` returns now
    (the app's saved Picker address; read on every request, so a change applies at once); exact match, never a wildcard."""
    allowed = {HOSTED_ORIGIN} | {clean_origin(o) for o in extra_origins}
    audit = audit or _print_audit
    core = core or Core(ra, sail, azahar=azahar, pj64=pj64)
    ra, sail, azahar, pj64 = core.ra, core.sail, core.azahar, core.pj64

    class H(BaseHTTPRequestHandler):
        server_version = 'TunicBridge'

        @staticmethod
        def origin_ok(o):
            return bool(o) and (o in allowed or bool(ORIGIN.match(o)) or (live_origins is not None and o in live_origins()))

        def log_message(self, *a):
            pass

        def _local_only(self):
            return urlparse(self.path).path.startswith(LOCAL_ONLY)

        def _origin_ok_here(self, o):
            """Is page origin `o` allowed on this route? /twitch/* and /chat/* take loopback pages only."""
            if self._local_only():
                return bool(o) and bool(ORIGIN.match(o))
            return self.origin_ok(o)

        def _host_ok(self):
            return bool(HOST.match(self.headers.get('Host') or ''))

        def _deny_host(self):
            body = b'{"error": "host not allowed"}'
            self.send_response(403)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(body)

        def _note(self, what):
            audit('Bridge: %s (from %s)' % (what, self.headers.get('Origin') or 'no Origin: not a web page'))

        def _cors(self):
            o = self.headers.get('Origin')
            if o is None:
                return True
            if not self._origin_ok_here(o):
                return False
            self.send_header('Access-Control-Allow-Origin', o)
            self.send_header('Vary', 'Origin')
            return True

        def _send(self, code, obj):
            if self.headers.get('Origin') and not self._origin_ok_here(self.headers['Origin']):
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
            if not self._host_ok():
                return self._deny_host()
            if not self._origin_ok_here(self.headers.get('Origin', '')):
                self.send_response(403); self.end_headers(); return
            self.send_response(204)
            self._cors()
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.send_header('Access-Control-Allow-Private-Network', 'true')
            self.send_header('Access-Control-Max-Age', '600')
            self.end_headers()

        def _foreign(self):
            """Another site's page: refuse before doing anything."""
            o = self.headers.get('Origin')
            return o is not None and not self._origin_ok_here(o)

        def _twitch_get(self, path):
            if self._foreign():
                return self._send(403, {})
            if path == '/twitch/status':
                return self._send(200, twitch.status())
            if path == '/chat/config':
                return self._send(200, twitch.rules.config.to_dict())
            self._send(200, {'recent': twitch.rules.log()})

        def _twitch_post(self, path):
            if self._foreign():
                return self._send(403, {'error': 'origin not allowed'})
            try:
                if path == '/twitch/login':
                    reply = twitch.login()
                    self._note('Twitch sign-in started')
                    return self._send(200, reply)
                getattr(twitch, path.rsplit('/', 1)[1])()
                self._note({'/twitch/logout': 'signed out of Twitch (or cancelled the sign-in)',
                            '/twitch/connect': 'Twitch chat connected',
                            '/twitch/disconnect': 'Twitch chat disconnected'}[path])
            except AuthError as e:
                return self._send(409 if path == '/twitch/connect' else 502, {'error': str(e)})
            except OSError:
                return self._send(502, {'error': 'could not reach Twitch' if path == '/twitch/login'
                                        else 'could not update the saved sign-in'})
            self._send(200, {'ok': True})

        def do_PUT(self):
            if not self._host_ok():
                return self._deny_host()
            if not twitch or urlparse(self.path).path != '/chat/config':
                return self._send(404, {'error': 'not found'})
            if self._foreign():
                return self._send(403, {'error': 'origin not allowed'})
            try:
                n = int(self.headers.get('Content-Length', '0'))
                if not 0 <= n <= 65536:
                    return self._send(400, {'error': 'settings too large'})
                old = twitch.rules.config.to_dict()
                config = twitch.set_config(json.loads(self.rfile.read(n)))
            except ConfigError as e:
                return self._send(400, {'error': str(e)})
            except (ValueError, RecursionError):
                return self._send(400, {'error': 'expected a JSON object of chat settings'})
            except OSError:
                return self._send(500, {'error': 'could not save the settings'})
            changed = describe_change(old, config.to_dict())
            self._note('chat rules saved, ' + (changed or 'nothing changed'))
            self._send(200, config.to_dict())

        def do_GET(self):
            if not self._host_ok():
                return self._deny_host()
            path = urlparse(self.path).path
            if twitch and path in ('/twitch/status', '/chat/config', '/chat/recent'):
                return self._twitch_get(path)
            if path not in ('/status', '/state'):
                return self._send(404, {'error': 'not found'})
            if self.headers.get('Origin') and not self.origin_ok(self.headers['Origin']):
                return self._send(403, {})
            if path == '/state':
                s = core.state.snapshot()
                return self._send(200, {'target': s['target'], 'colors': {k: '#' + v for k, v in s['colors'].items()}})
            info = ra.status()
            running = bool(azahar and azahar.status())
            game = ra.game_status() if info is not None else None
            self._send(200, {'bridge': True, 'retroarch': info is not None, 'info': info,
                             'retroarch_game': game and {'state': game.state, 'message': game.message,
                                                         'version': game.build and game.build.id},
                             'soh': bool(sail and sail.connected()), 'sail': sail is not None,
                             'azahar': running, 'azahar_game': azahar.game_status() if running else None,
                             'pj64': bool(pj64 and pj64.connected())})

        def do_POST(self):
            if not self._host_ok():
                return self._deny_host()
            u = urlparse(self.path)
            if twitch and u.path == '/twitch/hype-test':
                if self._foreign():
                    return self._send(403, {'error': 'origin not allowed'})
                why = twitch.hype_test()
                return self._send(409, {'error': why}) if why else self._send(200, {'ok': True})
            if twitch and u.path in TWITCH_POSTS:
                return self._twitch_post(u.path)
            if u.path not in ('/colors', '/restore'):
                return self._send(404, {'error': 'not found'})
            target = (parse_qs(u.query).get('target') or ['retroarch'])[0]
            if not core.has_target(target):
                return self._send(400, {'error': 'unknown target'})
            if self.headers.get('Origin') and not self.origin_ok(self.headers['Origin']):
                return self._send(403, {'error': 'origin not allowed'})
            if u.path == '/restore':
                if target == 'retroarch':
                    return self._send(400, {'error': 'restore is for target=soh, azahar or pj64'})
                try:
                    core.restore(target)
                except NotSupported as e:
                    return self._send(501, {'error': str(e)})
                return self._send(200, {'ok': True})
            try:
                n = int(self.headers.get('Content-Length', '0'))
                data = json.loads(self.rfile.read(min(n, 4096)))
                colors = parse_body(data)
            except ValueError:   # ColorError, bad JSON, bad Content-Length
                return self._send(400, {'error': 'expected {"kokiri":"#rrggbb", ...}'})
            try:
                core.apply(colors, target)
            except NotSupported as e:
                return self._send(501, {'error': str(e)})
            self._send(200, {'ok': True, 'written': {k: '#' + v for k, v in colors.items()}})
    return H
