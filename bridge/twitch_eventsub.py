"""Twitch EventSub over WebSocket (channel points, bits), with a minimal RFC 6455 client. Standard library only.

TwitchService uses it for channel point rewards and bits cheers. The caller passes the subscriptions it wants and a callback:

    client = TwitchEventSub(auth, on_event, [('channel.cheer', '1', {})])
    client.connect()          # on_event(subscription_type, event_dict) runs on the reader thread

broadcaster_user_id is filled in with the signed-in account.

Twitch docs, read 2026-12:
  connection   https://dev.twitch.tv/docs/eventsub/handling-websocket-events/  (welcome, keepalive,
               reconnect, revocation; subscribe within 10 s of the welcome or be closed; never send anything
               but pongs; Twitch may send a message twice, with the same message_id)
  messages     https://dev.twitch.tv/docs/eventsub/websocket-reference/        (JSON shapes, close codes)
  subscribing  https://dev.twitch.tv/docs/eventsub/manage-subscriptions/
               https://dev.twitch.tv/docs/api/reference/eventsub   (Create: 202; 409 = already there)
  types        https://dev.twitch.tv/docs/eventsub/reference/channel
               https://dev.twitch.tv/docs/eventsub/reference/channel-points
  RFC 6455     https://www.rfc-editor.org/rfc/rfc6455
Ignoring events older than 10 minutes is our own replay limit; the WebSocket pages above set none.
"""
import base64, calendar, collections, hashlib, json, os, socket, ssl, struct, threading, time, urllib.parse

from .twitch_auth import BITS_SCOPE, HYPE_TRAIN_SCOPE, REDEMPTIONS_SCOPE, AuthError, http_json

URL = 'wss://eventsub.wss.twitch.tv/ws'
SUBSCRIBE_URL = 'https://api.twitch.tv/helix/eventsub/subscriptions'
# Dev only, never on by default: TUNIC_TWITCH_MOCK_EVENTSUB=127.0.0.1:8791 points EventSub at the Twitch CLI's mock
# server (`twitch event websocket start-server -p 8791 -S`), plain ws:// and http://. Loopback addresses only.
MOCK_ENV = 'TUNIC_TWITCH_MOCK_EVENTSUB'


def effective_version(kind, version, mock):
    """The Twitch CLI's mock server only knows hype train v1 (the fields the bridge reads are the same), so with
    the dev mock on, that is what is subscribed to and accepted. Real Twitch: always `version` (v2)."""
    return '1' if mock and kind in HYPE_TRAIN else version


def mock_server(env=None):
    """-> (host, port) from MOCK_ENV, or None when unset or not a loopback host:port."""
    value = (os.environ if env is None else env).get(MOCK_ENV, '').strip()
    host, _, port = value.rpartition(':')
    if host in ('127.0.0.1', 'localhost', '::1') and port.isdigit() and 0 < int(port) < 65536:
        return host, int(port)
    return None
REDEMPTION = 'channel.channel_points_custom_reward_redemption.add'
CHEER = 'channel.cheer'
# Hype train, read 2026-12 at https://dev.twitch.tv/docs/eventsub/reference/hype-train . Twitch deprecated v1 for
# version '2'; only v2 is subscribed to, and a notification of another version is ignored. Scope
# channel:read:hype_train, condition broadcaster_user_id. Event fields the bridge relies on:
#   begin     id, level, total, progress (points at this level), goal (points to the next level), started_at,
#             expires_at, type (regular | treasure | golden_kappa | mythic), is_shared_train
#   progress  the same as begin
#   end       id, level, total, started_at, ended_at, cooldown_ends_at, type, is_shared_train (no progress,
#             goal or expires_at)
# Times are RFC 3339 strings.
HYPE_BEGIN, HYPE_PROGRESS, HYPE_END = 'channel.hype_train.begin', 'channel.hype_train.progress', 'channel.hype_train.end'
HYPE_TRAIN = (HYPE_BEGIN, HYPE_PROGRESS, HYPE_END)
HYPE_VERSION = '2'
# subscription type -> (scope the sign-in needs, what to call it)
NEEDS = {REDEMPTION: (REDEMPTIONS_SCOPE, 'channel points'),
         CHEER: (BITS_SCOPE, 'bits'),
         'channel.bits.use': (BITS_SCOPE, 'bits'),
         **{kind: (HYPE_TRAIN_SCOPE, 'hype train') for kind in HYPE_TRAIN}}
VALIDATE_EVERY = 3600     # Twitch requires an hourly token check
WELCOME_LIMIT = 15        # seconds to get session_welcome on a new connection
KEEPALIVE_GRACE = 5       # slack over Twitch's keepalive_timeout_seconds
MAX_AGE = 600             # older events are ignored
SEEN_IDS = 1000           # message ids remembered, to drop repeats
BACKOFF = (1, 60)         # seconds: first retry, longest
MAX_MESSAGE = 1 << 20
GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'   # RFC 6455 1.3
CONTINUATION, TEXT, BINARY, CLOSE, PING, PONG = 0, 1, 2, 8, 9, 10


def tls_connector(host, port):
    raw = socket.create_connection((host, port), timeout=15)
    try:
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2   # older Pythons still allow 1.0 and 1.1
        return context.wrap_socket(raw, server_hostname=host)
    except OSError:
        raw.close()
        raise


class _Retry(Exception):
    def __init__(self, reason, now=False):
        super().__init__(reason)
        self.now = now


class _GiveUp(Exception):
    """Trying again would not help."""


class WebSocket:
    """The client side of one connection. One thread reads and writes it. `peer` names the server in errors."""

    def __init__(self, sock, peer='Twitch'):
        self.sock, self.peer = sock, peer
        self.reads = 0        # reads that brought data, pings included: shows the connection is alive
        self.buffer = b''
        self.parts = None     # the fragments so far of an unfinished text message

    def handshake(self, host, resource):
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(('GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                           'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n'
                           % (resource, host, key)).encode())
        data = b''
        while b'\r\n\r\n' not in data:
            chunk = self.sock.recv(4096)
            if not chunk or len(data) > 16384:
                raise _Retry('%s did not answer the WebSocket handshake' % self.peer)
            data += chunk
        head, _, self.buffer = data.partition(b'\r\n\r\n')
        status, *lines = head.decode('latin-1').split('\r\n')
        headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(':') for line in lines)}
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        if (status.split()[1:2] != ['101'] or headers.get('upgrade', '').lower() != 'websocket'
                or 'upgrade' not in headers.get('connection', '').lower()
                or headers.get('sec-websocket-accept') != accept):
            raise _Retry('%s refused the WebSocket handshake' % self.peer)

    def send(self, opcode, payload=b''):
        """One whole frame, masked as RFC 6455 requires of clients, under 64 KiB."""
        n = len(payload)
        assert n < 65536 and (opcode < CLOSE or n <= 125)
        length = bytes((0x80 | n,)) if n <= 125 else b'\xfe' + struct.pack('!H', n)
        mask = os.urandom(4)
        self.sock.sendall(bytes((0x80 | opcode,)) + length + mask
                          + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _frame(self):
        """-> (fin, opcode, payload) taken off the buffer, or None if a whole one isn't there yet."""
        data = self.buffer
        if len(data) < 2:
            return None
        fin, opcode, length, start = data[0] & 0x80, data[0] & 0x0F, data[1] & 0x7F, 2
        if data[0] & 0x70 or data[1] & 0x80:   # no extensions were asked for; servers never mask
            raise _Retry('bad WebSocket frame from %s' % self.peer)
        if opcode >= CLOSE and (not fin or length > 125):
            raise _Retry('bad WebSocket control frame from %s' % self.peer)
        if length >= 126:
            size = 2 if length == 126 else 8
            if len(data) < start + size:
                return None
            length = struct.unpack('!H' if size == 2 else '!Q', data[start:start + size])[0]
            start += size
        if length > MAX_MESSAGE:
            raise _Retry('oversized message from %s' % self.peer)
        if len(data) < start + length:
            return None
        self.buffer = data[start + length:]
        return bool(fin), opcode, data[start:start + length]

    def receive(self):
        """-> the next text message, or None if none is complete after one read (or the read timed out).
        Answers pings. A close frame, or the end of the connection, raises _Retry."""
        has_read = False
        while True:
            frame = self._frame()
            if frame is None:
                if has_read:
                    return None
                try:
                    chunk = self.sock.recv(4096)
                except socket.timeout:
                    return None
                if not chunk:
                    raise _Retry('%s closed the connection' % self.peer)
                self.buffer += chunk
                has_read = True
                self.reads += 1
                continue
            fin, opcode, payload = frame
            if opcode == PING:
                self.send(PONG, payload)
            elif opcode == CLOSE:
                try:
                    self.send(CLOSE, payload[:2])
                except OSError:
                    pass
                code = struct.unpack('!H', payload[:2])[0] if len(payload) >= 2 else None
                raise _Retry('%s closed the connection%s' % (self.peer, ' (code %d)' % code if code else ''))
            elif opcode in (TEXT, CONTINUATION):
                if (opcode == TEXT) != (self.parts is None):
                    raise _Retry('bad WebSocket fragment from %s' % self.peer)
                self.parts = (self.parts or b'') + payload
                if len(self.parts) > MAX_MESSAGE:
                    raise _Retry('oversized message from %s' % self.peer)
                if fin:
                    message, self.parts = self.parts, None
                    return message.decode('utf-8', 'replace')
            elif opcode != PONG:
                raise _Retry('unexpected WebSocket frame from %s' % self.peer)

    def close(self):
        """Says goodbye if it still can, then drops the connection."""
        try:
            self.send(CLOSE, struct.pack('!H', 1000))
        except OSError:
            pass
        _close(self.sock)


def _close(sock):
    if sock is None:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)   # wakes a blocked recv
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass


def parse_message(text):
    """-> (metadata, payload) dicts; anything malformed comes back empty."""
    try:
        obj = json.loads(text)
    except (ValueError, RecursionError):
        obj = None
    obj = obj if isinstance(obj, dict) else {}
    return tuple(obj[k] if isinstance(obj.get(k), dict) else {} for k in ('metadata', 'payload'))


def parse_time(stamp):
    """'2023-07-19T14:56:51.634234626Z' (always UTC) -> seconds since 1970, or None."""
    try:
        return calendar.timegm(time.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S'))
    except (TypeError, ValueError):
        return None


class TwitchEventSub:
    """A background reader that reconnects until disconnect() or until trying again would not help.

    `subscriptions` is a list of (type, version, condition). `connector(host, port)` returns a connected
    socket, `clock` times silences, `now` is the wall clock events are dated by, `wait(event, seconds)` is the
    pause between attempts, `http` is twitch_auth.http_json.
    """

    def __init__(self, auth, on_event, subscriptions, connector=tls_connector, clock=time.monotonic, wait=None,
                 http=http_json, now=time.time, read_timeout=1.0, on_lost=None):
        self.auth, self.on_event, self.connector, self.clock = auth, on_event, connector, clock
        self.on_lost = on_lost    # called, with no arguments, whenever a session ends (lost, given up, disconnect)
        self.wait = wait or (lambda event, seconds: event.wait(seconds))
        self.http, self.now, self.read_timeout = http, now, read_timeout
        self.wanted = [(kind, version, dict(condition)) for kind, version, condition in subscriptions]
        self.lock = threading.Lock()
        self.stop = None          # the running reader's stop Event; None = not running
        self.socks = []           # open connections: two while Twitch moves us to a new one
        self.session_id = None
        self.connected = False    # welcomed, with at least one subscription
        self.error = None
        self.states = {}          # index into wanted -> enabled / needs_sign_in / refused / failed / revocation
        self.seen = collections.OrderedDict()   # message ids already handled; kept across reconnects

    # -- control --

    def want(self, subscriptions):
        """Replaces the subscriptions. If they differ, a running reader is stopped: connect() again."""
        wanted = [(kind, version, dict(condition)) for kind, version, condition in subscriptions]
        if wanted == self.wanted:
            return
        self.disconnect()
        with self.lock:
            self.wanted, self.states = wanted, {}

    def status(self):
        with self.lock:
            states = dict(self.states)
            result = {'running': self.stop is not None, 'connected': self.connected, 'session': self.session_id,
                      'last_error': self.error}
        result['subscriptions'] = [{'type': kind, 'version': version, 'status': states.get(i, 'pending')}
                                   for i, (kind, version, _) in enumerate(self.wanted)]
        result['notice'] = self.sign_in_notice()
        return result

    def sign_in_notice(self):
        """'Sign in again to enable ...' if the saved sign-in lacks a scope a wanted subscription needs."""
        if not self.auth.signed_in():
            return None
        names = []
        for kind, _, _ in self.wanted:
            if self._lacks_scope(kind) and NEEDS[kind][1] not in names:
                names.append(NEEDS[kind][1])
        return 'Sign in again to enable ' + ' and '.join(names) if names else None

    def _lacks_scope(self, kind):
        return kind in NEEDS and not self.auth.has_scope(NEEDS[kind][0])

    def connect(self):
        with self.lock:
            if self.stop is not None:
                return
            stop = self.stop = threading.Event()
            self.error, self.states = None, {}
        threading.Thread(target=self._run, args=(stop,), daemon=True).start()

    def disconnect(self):
        with self.lock:
            stop, socks = self.stop, self.socks
            self.stop, self.socks, self.connected, self.session_id = None, [], False, None
            if stop:
                stop.set()
        for sock in socks:
            _close(sock)
        if stop:
            self._lost()

    def _lost(self):
        if self.on_lost:
            try:
                self.on_lost()
            except Exception as e:   # the hook must not break the reader
                self._set_error_unlocked('could not handle a lost session (%s)' % type(e).__name__)

    def _set_error_unlocked(self, text):
        with self.lock:
            self.error = text

    # -- the reader thread --

    def _set(self, stop, **values):
        """State changes from a reader; ignored once that reader has been told to stop."""
        with self.lock:
            if self.stop is stop:
                for key, value in values.items():
                    setattr(self, key, value)

    def _state(self, stop, index, state):
        with self.lock:
            if self.stop is stop:
                self.states[index] = state

    def _run(self, stop):
        delay = BACKOFF[0]
        while not stop.is_set():
            session = {'subscribed': False}
            try:
                self._session(stop, session)
            except (AuthError, _GiveUp) as e:
                self._set(stop, error=str(e))
                break
            except _Retry as e:
                self._set(stop, error=str(e))
                if e.now:
                    delay = BACKOFF[0]
            except OSError as e:
                self._set(stop, error='connection problem: %s' % (e.strerror or type(e).__name__))
            except Exception as e:   # the type only: a message could quote a request, token included
                self._set(stop, error='EventSub error (%s)' % type(e).__name__)
            finally:
                if self._drop_all(stop):
                    self._lost()
            if session['subscribed']:
                delay = BACKOFF[0]
            if self.wait(stop, delay):
                break
            delay = min(delay * 2, BACKOFF[1])
        with self.lock:
            if self.stop is stop:
                self.stop = None

    def _drop_all(self, stop):
        with self.lock:
            if self.stop is not stop:
                return False   # disconnect() closed them (and reported it)
            socks, self.socks, self.connected, self.session_id = self.socks, [], False, None
        for sock in socks:
            _close(sock)
        return True

    def _open(self, stop, url):
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ''
        resource = (parts.path or '/') + ('?' + parts.query if parts.query else '')
        # reconnect_url comes off the network: only ever TLS to Twitch, and nothing that could add headers
        mock = mock_server()
        if mock and parts.scheme == 'ws' and (host, parts.port) == mock and all('!' <= c <= '~' for c in resource):
            sock = socket.create_connection(mock, timeout=15)   # dev mock server: plain TCP
        elif parts.scheme != 'wss' or not host.endswith('.twitch.tv') or not all('!' <= c <= '~' for c in resource):
            raise _Retry('Twitch sent an unusable reconnect address')
        else:
            sock = self.connector(host, parts.port or 443)
        with self.lock:
            running = self.stop is stop
            if running:
                self.socks.append(sock)
        if not running:
            _close(sock)
            raise _Retry('disconnected')
        sock.settimeout(15)
        ws = WebSocket(sock)
        ws.handshake(host, resource)
        sock.settimeout(self.read_timeout)
        return ws

    def _welcome(self, stop, ws):
        """Waits for session_welcome. -> its session dict."""
        started = self.clock()
        while not stop.is_set():
            text = ws.receive()
            if text is not None:
                metadata, payload = parse_message(text)
                session = payload.get('session')
                if (metadata.get('message_type') == 'session_welcome' and isinstance(session, dict)
                        and isinstance(session.get('id'), str) and session['id']):
                    return session
                raise _Retry('Twitch did not start with a welcome')
            if self.clock() - started >= WELCOME_LIMIT:
                raise _Retry('no welcome from Twitch: reconnecting')
        raise _Retry('disconnected')

    def _session(self, stop, session):
        """One EventSub session: connect, subscribe, read until it breaks. Follows session_reconnect."""
        self.auth.session()   # fresh scopes and user id before deciding what to ask for
        allowed = []
        for index, (kind, _, _) in enumerate(self.wanted):
            if self._lacks_scope(kind):
                self._state(stop, index, 'needs_sign_in')
            else:
                allowed.append(index)
        if not allowed:   # Twitch closes a connection with no subscriptions, so don't open one
            raise _GiveUp(self.sign_in_notice() or 'nothing to subscribe to')
        mock = mock_server()
        ws = self._open(stop, 'ws://%s:%d/ws' % mock if mock else URL)
        welcome = self._welcome(stop, ws)
        self._set(stop, session_id=welcome['id'])
        problem = self._subscribe(stop, welcome['id'], allowed)
        session['subscribed'] = True
        self._set(stop, connected=True, error=problem)
        keepalive = _keepalive(welcome)
        heard = checked = self.clock()
        while not stop.is_set():
            if self.clock() - checked >= VALIDATE_EVERY:
                checked = self.clock()
                try:
                    self.auth.session()   # AuthError ends the connection
                except OSError:
                    pass                  # checked again in an hour
            text = ws.receive()
            if text is not None:
                heard = self.clock()      # pings don't count: only messages show the session is alive
                url = self._handle(stop, text)
                if url:
                    ws, welcome = self._move(stop, ws, url)
                    keepalive, heard = _keepalive(welcome), self.clock()
            if self.clock() - heard >= keepalive + KEEPALIVE_GRACE:
                raise _Retry('Twitch went quiet: reconnecting', now=True)

    def _move(self, stop, old, url):
        """session_reconnect: the subscriptions follow to `url`. The old connection stays open until the
        new one is welcomed. -> (new WebSocket, its welcome session)."""
        new = self._open(stop, url)
        welcome = self._welcome(stop, new)
        started = self.clock()
        try:   # events that reached the old connection in the meantime
            old.sock.settimeout(0.1)
            while not stop.is_set() and self.clock() - started < 2:
                text = old.receive()
                if text is None:
                    break
                self._handle(stop, text)
        except (_Retry, OSError):
            pass   # Twitch may close it first
        old.close()
        with self.lock:
            if old.sock in self.socks:
                self.socks.remove(old.sock)
        self._set(stop, session_id=welcome['id'])
        return new, welcome

    def _handle(self, stop, text):
        """One message after the welcome. -> the reconnect_url if Twitch asks us to move."""
        metadata, payload = parse_message(text)
        kind, message_id = metadata.get('message_type'), metadata.get('message_id')
        if kind == 'session_reconnect':
            session = payload.get('session')
            url = session.get('reconnect_url') if isinstance(session, dict) else None
            if not isinstance(url, str):
                raise _Retry('Twitch asked to reconnect', now=True)
            return url
        if kind not in ('notification', 'revocation') or not isinstance(message_id, str):
            return None   # keepalives, and types added later
        if message_id in self.seen:
            return None
        self.seen[message_id] = True
        if len(self.seen) > SEEN_IDS:
            self.seen.popitem(last=False)
        sent = parse_time(metadata.get('message_timestamp'))
        if sent is None or self.now() - sent > MAX_AGE:
            self._set(stop, error="ignored an old event: check this computer's clock")
            return None
        subscription = payload.get('subscription')
        subscription = subscription if isinstance(subscription, dict) else {}
        name = subscription.get('type') or metadata.get('subscription_type')
        version = subscription.get('version')
        if (kind == 'notification' and name in HYPE_TRAIN and version is not None
                and not any(w == name and effective_version(w, v, mock_server()) == version
                            for w, v, _ in self.wanted)):
            return None   # another version (v1 is deprecated) has other fields: don't guess
        if kind == 'revocation':
            reason = str(subscription.get('status') or 'revoked')[:60]
            for index, (wanted, _, _) in enumerate(self.wanted):
                if wanted == name:
                    self._state(stop, index, reason)
            self._set(stop, error='Twitch revoked %s (%s)' % (str(name)[:80], reason))
        elif isinstance(name, str) and isinstance(payload.get('event'), dict) and not stop.is_set():
            try:
                self.on_event(name, payload['event'])
            except Exception as e:   # one failed event must not drop the connection
                self._set(stop, error='could not handle an event (%s)' % type(e).__name__)
        return None

    # -- Helix --

    def _create(self, body):
        """POSTs one subscription; a 401 refreshes the token once. -> (status, reply)."""
        token = self.auth.session()[0]
        for attempt in (1, 2):
            status, reply = self.http('POST', self._subscribe_url(), json_body=body, headers={
                'Authorization': 'Bearer ' + token, 'Client-Id': self.auth.client_id})
            if status != 401:
                return status, reply
            if attempt == 1:
                self.auth.refresh(token)
                token = self.auth.session()[0]
        raise _GiveUp('Twitch rejected the sign-in: sign in again')

    @staticmethod
    def _subscribe_url():
        mock = mock_server()
        return 'http://%s:%d/eventsub/subscriptions' % mock if mock else SUBSCRIBE_URL

    def _subscribe(self, stop, session_id, indexes):
        """Creates the subscriptions. -> what to report if only some worked. Raises if none did."""
        enabled, problem, limited = 0, None, False
        for index in indexes:
            if stop.is_set():
                raise _Retry('disconnected')
            kind, version, condition = self.wanted[index]
            mock = mock_server()
            user_id = self.auth.user_id()
            if not user_id:
                raise _Retry('Twitch did not say which account is signed in')
            status, reply = self._create({
                'type': kind, 'version': effective_version(kind, version, mock), 'condition': dict(condition, broadcaster_user_id=user_id),
                'transport': {'method': 'websocket', 'session_id': session_id}})
            if status in (202, 409):   # 409: this session already has it
                enabled += 1
                self._state(stop, index, 'enabled')
                continue
            message = reply.get('message')
            problem = 'could not subscribe to %s (HTTP %s%s)' % (
                kind, status, ': %s' % message[:80] if isinstance(message, str) else '')
            self._state(stop, index, 'refused' if status == 403 else 'failed')
            limited = limited or status == 429
            if status >= 500:
                raise _Retry(problem)
        if not enabled:   # a limit can clear by itself (old sessions time out); a refusal won't
            raise (_Retry if limited else _GiveUp)(problem)
        return problem


def _keepalive(welcome):
    seconds = welcome.get('keepalive_timeout_seconds')
    return seconds if isinstance(seconds, (int, float)) and 0 < seconds <= 600 else 10
