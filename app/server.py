"""The bridge core (the bridge/ package, used unchanged) run in-process, plus the app's own routes."""
import json, os, socket, sys, threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import bridge
from app import settings

HOST = '127.0.0.1'
PAGE = Path(__file__).resolve().parent / 'ui' / 'index.html'
LOCAL_NAMES = ('127.0.0.1', 'localhost')


def make_app_handler(core, path, active):
    """The core handler with GET / and GET/POST /settings added; every other request goes to the core."""
    lock = threading.Lock()

    class H(bridge.http_api.make_handler(core.ra, core.sail, core)):
        def _reply(self, code, body, kind='application/json'):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Frame-Options', 'DENY')
            self.end_headers()
            self.wfile.write(body)

        def _own_request(self):
            """Settings are for the app's own page only: stricter than the core, which allows any localhost page.
            The Host check stops DNS rebinding (a foreign name pointed at 127.0.0.1)."""
            port = self.server.server_address[1]
            hosts = ['%s:%d' % (n, port) for n in LOCAL_NAMES] + (list(LOCAL_NAMES) if port == 80 else [])
            origin = self.headers.get('Origin')
            return self.headers.get('Host') in hosts and (origin is None or origin in ['http://' + h for h in hosts])

        def _state(self, saved):
            return {'settings': saved, 'defaults': settings.DEFAULTS,
                    # the servers read their ports once, at start
                    'restart_required': any(saved[k] != active[k] for k in ('http_port', 'sail_port', 'retroarch'))}

        def do_GET(self):
            route = urlparse(self.path).path
            if route not in ('/', '/settings'):
                return super().do_GET()
            if not self._own_request():
                return self._reply(403, {'error': 'not allowed'})
            if route == '/':
                return self._reply(200, PAGE.read_bytes(), 'text/html; charset=utf-8')
            self._reply(200, self._state(settings.load(path)))

        def do_POST(self):
            if urlparse(self.path).path != '/settings':
                return super().do_POST()
            # Read the body before any refusal: closing with it unread resets the connection on Windows.
            try:
                n = int(self.headers.get('Content-Length', ''))
            except ValueError:
                n = -1
            raw = self.rfile.read(min(n, 65536)) if n > 0 else b''
            if not self._own_request():
                return self._reply(403, {'error': 'not allowed'})
            if self.headers.get_content_type() != 'application/json':
                return self._reply(415, {'error': 'send application/json'})
            try:
                if not 0 < n <= 4096:
                    raise ValueError
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise ValueError
            except (ValueError, RecursionError):
                return self._reply(400, {'error': 'expected a JSON object of settings'})
            errors = {k: p for k, p in ((k, settings.problem(k, v)) for k, v in data.items()) if p}
            if errors:
                return self._reply(400, {'error': 'invalid settings', 'fields': errors})
            with lock:
                saved = dict(settings.load(path), **data)
                try:
                    settings.save(saved, path)
                except OSError as e:
                    return self._reply(500, {'error': 'could not save: %s' % e})
            self._reply(200, self._state(saved))
    return H


class HTTPServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets two programs listen on one port; refuse that, so a busy port is reported.
    allow_reuse_address = os.name != 'nt'


class Bridge:
    """HTTP server + Sail + RetroArch client, as tools/live_bridge.py main() sets them up.

    `core` and `state` are the shared bridge.Core and bridge.state.State, for other parts of the app."""

    def __init__(self, config, path=None):
        """Raises OSError if the HTTP port is not available. A busy Sail port only turns Sail off."""
        host, port = settings.split_hostport(config['retroarch'])
        self.ra = bridge.outputs.RetroArch(host, port)
        self.sail = None
        if config['sail_port']:
            try:
                self.sail = bridge.outputs.Sail(HOST, config['sail_port'])
            except OSError as e:
                print('Sail port %d not available (%s): Ship of Harkinian live update is off'
                      % (config['sail_port'], e), file=sys.stderr)
        self.state = bridge.state.State()
        self.core = bridge.Core(self.ra, self.sail, self.state)
        try:
            handler = make_app_handler(self.core, path or settings.settings_path(), dict(config))
            self.http = HTTPServer((HOST, config['http_port']), handler)
        except OSError:
            self._close_sail()
            raise
        self.url = 'http://%s:%d/' % (HOST, self.http.server_address[1])
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self.http.serve_forever, kwargs={'poll_interval': 0.1}, daemon=True)
        self.thread.start()

    def stop(self):
        if self.thread:
            self.http.shutdown()
            self.thread.join()
            self.thread = None
        self.http.server_close()
        self._close_sail()

    def _close_sail(self):
        """The core has no close(): shut its sockets from here. shutdown() is what wakes a blocked accept()."""
        if not self.sail:
            return
        with self.sail.lock:
            conn = self.sail.conn
        for s in (self.sail.srv, conn):
            if s:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                s.close()
