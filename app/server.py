"""The bridge core (the bridge/ package, used unchanged) run in-process, plus the app's own routes."""
import ipaddress, json, os, socket, sys, threading, time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import bridge
from bridge.services import build_services
from app import picker_site, settings
from app.logbuffer import LogBuffer
from app.update import UpdateChecker

HOST = '127.0.0.1'
UI = Path(__file__).resolve().parent / 'ui'
# the only files served: route -> (name in app/ui/, content type)
FILES = {'/': ('index.html', 'text/html; charset=utf-8'),
         '/style.css': ('style.css', 'text/css; charset=utf-8'),
         '/logic.js': ('logic.js', 'text/javascript; charset=utf-8'),
         '/page.js': ('page.js', 'text/javascript; charset=utf-8')}
TWITCH_ROUTES = ('/twitch/', '/chat/')
PICKER_ROUTES = ('/status', '/state', '/colors', '/restore')
GAMES = {'retroarch': 'RetroArch', 'soh': 'Ship of Harkinian', 'azahar': 'Azahar', 'pj64': 'Project64'}
# the servers read these once, at start
RESTART_KEYS = ('http_port', 'sail_port', 'retroarch', 'azahar', 'pj64_port', 'bind', 'twitch_channel', 'twitch_client_id')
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


TOKEN_ROUTE = '/streamelements/token'
SETTINGS_HEADER = 'X-Tunic-Settings'     # sent by the settings page's own requests (app/ui/page.js)


def make_app_handler(core, path, active, log=None, link=None, auto=None, updates=None, twitch=None, tip_store=None,
                     extra_origins=()):
    """The core handler with the settings page, GET/POST /settings, GET /log and GET/POST /update added; every
    other request goes to the core (with the /twitch/* and /chat/* routes when `twitch` is a TwitchService).
    `auto` is an app.autostart object (None: not supported here). `tip_store` is the StreamElements TipTokenStore:
    POST/DELETE /streamelements/token save and delete the token (app's own page only); nothing ever returns it."""
    lock = threading.Lock()
    site = picker_site.build_table()
    log = log or LogBuffer()
    link = link or BrowserLink(log)
    updates = updates or UpdateChecker()

    class H(bridge.http_api.make_handler(core.ra, core.sail, core, twitch, extra_origins=extra_origins,
                                         audit=lambda line: log.add(line))):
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
            return self._local_host() and (origin is None or origin in ['http://' + h for h in hosts])

        def _local_host(self):
            port = self.server.server_address[1]
            return self.headers.get('Host') in ['%s:%d' % (n, port) for n in LOCAL_NAMES] + (list(LOCAL_NAMES) if port == 80 else [])

        def _picker_file(self, route):
            """GET /picker/...: a file from the fixed table, read-only. Only for a page addressed as this computer
            (the Host check stops DNS rebinding); everything else is a plain 404."""
            if not self._local_host():
                return self._reply(403, {'error': 'not allowed'})
            found = picker_site.lookup(site, route)
            if found is None:
                return self._reply(404, {'error': 'not found'})
            try:
                body = found.read_bytes()
            except OSError:
                return self._reply(404, {'error': 'not found'})
            kind = picker_site.content_type(found)
            port = self.server.server_address[1]
            if found.suffix == '.html':
                body = picker_site.page(body.decode('utf-8'), port).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Content-Security-Policy', picker_site.csp(port))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
            self.end_headers()
            self.wfile.write(body)

        def _state(self, saved):
            return {'settings': saved, 'defaults': settings.DEFAULTS,
                    'autostart': {'supported': auto is not None, 'label': getattr(auto, 'label', None)},
                    'restart_required': any(saved[k] != active[k] for k in RESTART_KEYS)}

        def _note_picker(self):
            """Remember the page that calls the picker routes. The app's own settings page also calls /status, and says
            so with SETTINGS_HEADER. The picker the app serves is on the app's own origin: its same-origin GET carries
            no Origin, so a browser's Sec-Fetch-Site: same-origin stands in for it."""
            if urlparse(self.path).path not in PICKER_ROUTES or self.headers.get(SETTINGS_HEADER):
                return
            origin = self.headers.get('Origin')
            own = 'http://%s' % self.headers.get('Host')
            if origin is None and self.headers.get('Sec-Fetch-Site') == 'same-origin' and self._local_host():
                origin = own
            if origin and (origin == own and self._local_host() or (not self._own_request() and self.origin_ok(origin))):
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
            if route.startswith(picker_site.PREFIX):
                return self._picker_file(route)
            if route not in FILES and route not in ('/settings', '/log', '/update'):
                if route.startswith(TWITCH_ROUTES) and not self._local_host():     # DNS rebinding
                    return self._reply(403, {'error': 'not allowed'})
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

        def _save_token(self, raw, n):
            if tip_store is None:
                return self._reply(404, {'error': 'not found'})
            try:
                if not 0 < n <= 8192:
                    raise ValueError
                data = json.loads(raw)
                token = data['token']
                if not isinstance(token, str):
                    raise ValueError
            except (ValueError, RecursionError, KeyError, TypeError):
                return self._reply(400, {'error': 'expected {"token": "..."}'})
            try:
                tip_store.save(token)       # its error never quotes the token
            except ValueError as e:
                return self._reply(400, {'error': str(e)})
            except OSError:
                log.add('Could not save the StreamElements token')
                return self._reply(500, {'error': 'could not save the token'})
            log.add('StreamElements token saved')
            if twitch is not None:
                twitch.tips_token_changed()      # starts or restarts tips if chat runs and tips are on
            self._reply(200, {'has_token': True})

        def do_PUT(self):
            if not self._local_host():      # DNS rebinding, as for the other /chat/* routes
                return self._reply(403, {'error': 'not allowed'})
            return super().do_PUT()

        def do_DELETE(self):
            route = urlparse(self.path).path
            if route != TOKEN_ROUTE or tip_store is None:
                return self._reply(404, {'error': 'not found'})
            if not self._own_request():
                return self._reply(403, {'error': 'not allowed'})
            try:
                tip_store.delete()
            except OSError:
                log.add('Could not delete the StreamElements token')
                return self._reply(500, {'error': 'could not delete the token'})
            if twitch is not None:
                twitch.tips.disconnect()
            log.add('StreamElements token deleted')
            self._reply(200, {'has_token': False})

        def do_POST(self):
            self._note_picker()
            route = urlparse(self.path).path
            if route not in ('/settings', '/update', TOKEN_ROUTE):
                if route.startswith(TWITCH_ROUTES) and not self._local_host():
                    return self._reply(403, {'error': 'not allowed'})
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
            if route == TOKEN_ROUTE:
                return self._save_token(raw, n)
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


def event_state(status):
    """A tips / EventSub status dict -> 'listening', 'stopped' or the error. Never anything but the service's own words."""
    if status.get('connected'):
        return 'listening'
    if status.get('last_error'):
        return str(status['last_error'])
    return 'stopped'


class Bridge:
    """HTTP server + every service tools/live_bridge.py runs (bridge.services.build_services), as the app's settings say.

    `auto` is app.autostart.default() in the real app; without it the page cannot change autostart.
    `config_dir` is where the Twitch sign-in and chat files live (None: the CLI's own folder, see app/README.md);
    `twitch_factory` builds the TwitchService (a fake in tests).

    `core`, `state` and `twitch` are the shared bridge.Core, bridge.state.State and TwitchService, and `log` the
    LogBuffer the page shows, for other parts of the app."""

    def __init__(self, config, path=None, auto=None, updates=None, config_dir=None, twitch_factory=bridge.TwitchService,
                 extra_origins=()):
        """Raises OSError if the HTTP port is not available. A busy Sail or Project64 port only turns it off."""
        self.log = LogBuffer()
        self.state = bridge.state.State()
        bind = config['bind']
        svc = build_services(config['retroarch'], config['azahar'], bind, config['sail_port'], config['pj64_port'],
                             bridge.clean_channel(config['twitch_channel']), config['twitch_client_id'], config_dir,
                             self.state, twitch_factory)
        self.services = svc
        self.ra, self.azahar, self.sail, self.pj64, self.core, self.twitch = svc.ra, svc.azahar, svc.sail, svc.pj64, svc.core, svc.twitch
        for line in svc.warnings:
            self.log.add(line)
            print(line, file=sys.stderr)
        self.state.subscribe(self._log_colors)
        self.link = BrowserLink(self.log)
        self.updates = updates or UpdateChecker()
        self.connect_on_start = config['twitch_connect_on_start']
        try:
            handler = make_app_handler(self.core, path or settings.settings_path(), dict(config), self.log, self.link,
                                       auto, self.updates, self.twitch, getattr(getattr(self.twitch, 'tips', None), 'store', None), extra_origins)
            self.http = HTTPServer((bind, config['http_port']), handler)
        except OSError:
            self._close_outputs()
            raise
        self.http.log = self.log
        shown = HOST if ipaddress.IPv4Address(bind).is_unspecified else bind     # 0.0.0.0 is not an address to visit
        self.url = 'http://%s:%d/' % (shown, self.http.server_address[1])
        self.thread = None
        self.stopping = threading.Event()

    def start(self):
        self.thread = threading.Thread(target=self.http.serve_forever, kwargs={'poll_interval': 0.1}, daemon=True)
        self.thread.start()
        self.log.add('Bridge started on %s -> RetroArch %s:%d' % (self.url, *self.ra.addr))
        for line in self.services.waiting_lines():
            self.log.add(line)
        if self.connect_on_start:
            try:
                channel = self.services.connect_twitch()
            except (bridge.AuthError, OSError) as e:
                self.log.add('Twitch: could not start reading chat (%s)' % e)
            else:
                self.log.add('Reading Twitch chat of #%s' % channel if channel
                             else 'Twitch: not signed in yet, so chat is not read')
        threading.Thread(target=self._watch, daemon=True).start()

    def _log_colors(self, snapshot):
        game = GAMES.get(snapshot['target'], snapshot['target'])
        if not snapshot['colors']:
            return self.log.add('Original colors restored (%s)' % game)
        colors = ', '.join('%s #%s' % c for c in sorted(snapshot['colors'].items()))
        self.log.add('Colors for %s: %s' % (game, colors), key='colors')

    def _watch(self, every=0.5):
        """The core has no connect/disconnect hook: look now and then. Only names, never tokens, reach the log."""
        was, seen = {}, {}
        while not self.stopping.wait(every):
            chat = self.twitch.chat.status()
            for name, up in (('Ship of Harkinian', self.sail and self.sail.connected()),
                             ('Project64', self.pj64 and self.pj64.connected()),
                             ('Twitch chat', chat['connected'])):
                if up is None:
                    continue
                if up != was.get(name, False):
                    text = '%s %s' % (name, 'connected' if up else 'disconnected')
                    self.log.add(text + (' (#%s)' % chat['channel'] if name == 'Twitch chat' and up and chat['channel'] else ''))
                    was[name] = up
            self._watch_events(seen)

    def _watch_events(self, seen):
        """Logs StreamElements tips and Twitch channel points / bits when their state changes (`seen` holds the last)."""
        for key, name, part in (('tips', 'StreamElements tips', getattr(self.twitch, 'tips', None)),
                                ('events', 'Twitch channel points / bits', getattr(self.twitch, 'events', None))):
            if part is None:
                continue
            try:
                state = event_state(part.status())
            except Exception:       # a service that cannot say is not news
                continue
            if state != seen.get(key, 'stopped'):
                self.log.add('%s: %s' % (name, state))
            seen[key] = state

    def stop(self):
        self.stopping.set()
        if self.thread:
            self.http.shutdown()
            self.thread.join()
            self.thread = None
        self.http.server_close()
        try:
            self.twitch.disconnect()
        except OSError:
            pass
        self._close_outputs()

    def _close_outputs(self):
        for out in (self.sail, self.pj64):
            self._close_socket_server(out)

    @staticmethod
    def _close_socket_server(out):
        """The core has no close(): shut its sockets from here. shutdown() is what wakes a blocked accept()."""
        if not out:
            return
        with out.lock:
            conn = out.conn
        for s in (out.srv, conn):
            if s:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                s.close()
