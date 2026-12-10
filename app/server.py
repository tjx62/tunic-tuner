"""The bridge core (the bridge/ package, used unchanged) run in-process, plus the app's own routes."""
import json, os, socket, sys, threading, time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import bridge
from app import autostart, settings
from app.logbuffer import LogBuffer
from app.update import UpdateChecker

HOST = '127.0.0.1'
UI = Path(__file__).resolve().parent / 'ui'
# the only files served: route -> (name in app/ui/, content type)
FILES = {'/': ('index.html', 'text/html; charset=utf-8'),
         '/style.css': ('style.css', 'text/css; charset=utf-8'),
         '/logic.js': ('logic.js', 'text/javascript; charset=utf-8'),
         '/page.js': ('page.js', 'text/javascript; charset=utf-8')}
PICKER_ROUTES = ('/status', '/state', '/colors', '/restore')
GAMES = {'retroarch': 'RetroArch', 'soh': 'Ship of Harkinian', 'azahar': 'Azahar'}
LOCAL_NAMES = ('127.0.0.1', 'localhost')


class BrowserLink:
    """When a picker page (any other localhost page) last called the bridge."""

    def __init__(self, log, clock=time.monotonic):
        self.log, self.clock = log, clock
        self.lock = threading.Lock()
        self.origin = self.at = None

    def seen(self, origin):
        with self.lock:
            new = origin != self.origin
            self.origin, self.at = origin, self.clock()
        if new:
            self.log.add('Picker page connected from %s' % origin)

    def snapshot(self):
        with self.lock:
            if self.at is None:
                return {'origin': None, 'seen_ago': None}
            return {'origin': self.origin, 'seen_ago': round(self.clock() - self.at, 1)}


def make_app_handler(core, path, active, log=None, link=None, auto=None, updates=None):
    """The core handler with the settings page, GET/POST /settings, GET /log and GET/POST /update added; every
    other request goes to the core. `auto` is an app.autostart object (None: not supported here)."""
    lock = threading.Lock()
    log = log or LogBuffer()
    link = link or BrowserLink(log)
    updates = updates or UpdateChecker()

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
                    'autostart': {'supported': auto is not None, 'label': getattr(auto, 'label', None)},
                    # the servers read their ports once, at start
                    'restart_required': any(saved[k] != active[k] for k in ('http_port', 'sail_port', 'retroarch', 'azahar'))}

        def _note_picker(self):
            origin = self.headers.get('Origin')
            if (origin and urlparse(self.path).path in PICKER_ROUTES and not self._own_request()
                    and bridge.http_api.ORIGIN.match(origin)):
                link.seen(origin)

        def _autostart(self, on):
            if auto is None:
                if on:
                    raise OSError('not supported on this system')
            elif on:
                auto.enable()
            else:
                auto.disable()

        def log_request(self, code='-', size='-'):
            if self.command == 'POST' and isinstance(code, int) and code >= 400:
                log.add('Refused POST %s (%d)' % (urlparse(self.path).path[:80], code), key='refused')

        def do_GET(self):
            self._note_picker()
            route = urlparse(self.path).path
            if route not in FILES and route not in ('/settings', '/log', '/update'):
                return super().do_GET()
            if not self._own_request():
                return self._reply(403, {'error': 'not allowed'})
            if route in FILES:
                name, kind = FILES[route]
                return self._reply(200, (UI / name).read_bytes(), kind)
            if route == '/log':
                return self._reply(200, {'lines': log.lines(), 'link': link.snapshot()})
            if route == '/update':
                return self._reply(200, updates.snapshot())
            self._reply(200, self._state(settings.load(path)))

        def do_POST(self):
            self._note_picker()
            route = urlparse(self.path).path
            if route not in ('/settings', '/update'):
                return super().do_POST()
            # Read the body before any refusal: closing with it unread resets the connection on Windows.
            try:
                n = int(self.headers.get('Content-Length', ''))
            except ValueError:
                n = -1
            raw = self.rfile.read(min(n, 65536)) if n > 0 else b''
            if not self._own_request():
                return self._reply(403, {'error': 'not allowed'})
            if route == '/update':      # the "Check for updates" button
                checked = updates.check()
                return self._reply(200, dict(updates.snapshot(), checked=checked))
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
                before = settings.load(path)
                saved = dict(before, **data)
                # the system first: if it refuses, nothing is saved and the page keeps showing the truth
                apply = 'start_with_os' in data
                if apply:
                    try:
                        self._autostart(data['start_with_os'])
                    except OSError as e:
                        log.add('Could not change autostart: %s' % e)
                        return self._reply(500, {'error': 'could not change autostart: %s' % e})
                try:
                    settings.save(saved, path)
                except OSError as e:
                    log.add('Could not save settings: %s' % e)
                    if apply and saved['start_with_os'] != before['start_with_os']:
                        try:
                            self._autostart(before['start_with_os'])
                        except OSError:
                            pass
                    return self._reply(500, {'error': 'could not save: %s' % e})
                changed = ['%s = %s' % (k, saved[k]) for k in data if saved[k] != before[k]]
                if changed:
                    log.add('Settings saved: %s' % ', '.join(changed))
            self._reply(200, self._state(saved))
    return H


class HTTPServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets two programs listen on one port; refuse that, so a busy port is reported.
    allow_reuse_address = os.name != 'nt'
    log = None

    def handle_error(self, request, client_address):
        error = sys.exc_info()[1]
        if self.log and not isinstance(error, ConnectionError):   # a closed tab is not news
            self.log.add('Request failed: %s: %s' % (type(error).__name__, error))
        super().handle_error(request, client_address)


class Bridge:
    """HTTP server + Sail + RetroArch and Azahar clients, as tools/live_bridge.py main() sets them up.

    `auto` is app.autostart.default() in the real app; without it the page cannot change autostart.

    `core` and `state` are the shared bridge.Core and bridge.state.State, and `log` the LogBuffer the page
    shows, for other parts of the app."""

    def __init__(self, config, path=None, auto=None, updates=None):
        """Raises OSError if the HTTP port is not available. A busy Sail port only turns Sail off."""
        host, port = settings.split_hostport(config['retroarch'])
        self.ra = bridge.outputs.RetroArch(host, port)
        self.azahar = bridge.outputs.Azahar(*settings.split_hostport(config['azahar']))
        self.sail = None
        self.log = LogBuffer()
        if config['sail_port']:
            try:
                self.sail = bridge.outputs.Sail(HOST, config['sail_port'])
            except OSError as e:
                self.log.add('Sail port %d not available (%s): Ship of Harkinian live update is off'
                             % (config['sail_port'], e))
                print('Sail port %d not available (%s): Ship of Harkinian live update is off'
                      % (config['sail_port'], e), file=sys.stderr)
        self.state = bridge.state.State()
        self.core = bridge.Core(self.ra, self.sail, self.state, self.azahar)
        self.state.subscribe(self._log_colors)
        self.link = BrowserLink(self.log)
        self.updates = updates or UpdateChecker()
        try:
            handler = make_app_handler(self.core, path or settings.settings_path(), dict(config), self.log, self.link,
                                       auto, self.updates)
            self.http = HTTPServer((HOST, config['http_port']), handler)
        except OSError:
            self._close_sail()
            raise
        self.http.log = self.log
        self.url = 'http://%s:%d/' % (HOST, self.http.server_address[1])
        self.thread = None
        self.stopping = threading.Event()

    def start(self):
        self.thread = threading.Thread(target=self.http.serve_forever, kwargs={'poll_interval': 0.1}, daemon=True)
        self.thread.start()
        self.log.add('Bridge started on %s -> RetroArch %s:%d' % (self.url, *self.ra.addr))
        if self.sail:
            self.log.add('Waiting for Ship of Harkinian (Sail) on %s:%d' % (HOST, self.sail.port))
            threading.Thread(target=self._watch_sail, daemon=True).start()

    def _log_colors(self, snapshot):
        game = GAMES.get(snapshot['target'], snapshot['target'])
        if not snapshot['colors']:
            return self.log.add('Original colors restored (%s)' % game)
        colors = ', '.join('%s #%s' % c for c in sorted(snapshot['colors'].items()))
        self.log.add('Colors for %s: %s' % (game, colors), key='colors')

    def _watch_sail(self, every=0.5):
        """The core has no connect/disconnect hook: look now and then."""
        was = False
        while not self.stopping.wait(every):
            now = self.sail.connected()
            if now != was:
                self.log.add('Ship of Harkinian %s' % ('connected' if now else 'disconnected'))
                was = now

    def stop(self):
        self.stopping.set()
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
