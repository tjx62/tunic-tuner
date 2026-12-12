"""StreamElements tips over its Astro WebSocket gateway. Standard library only.

    client = StreamElementsTips(TipTokenStore(path), on_tip)
    client.connect()          # on_tip(Tip) runs on the reader thread, once per paid, approved tip

The streamer pastes their StreamElements overlay token or JWT (live_bridge.py --streamelements-login). It stays
in a private file and is only ever sent to astro.streamelements.com. Nothing here logs it or puts it in an error.

StreamElements docs, read 2026-12:
  gateway  https://docs.streamelements.com/websockets             (subscribe, token types, ping every 30 s and
           closed after 70 s without a pong, `reconnect` before a server shuts down)
  tips     https://docs.streamelements.com/websockets/topics/channel-tips
They promise nothing about duplicates or replay, so tips are remembered by id and missed ones are not fetched.
docs/Stream-tips-design.md says why StreamElements and not Streamlabs.
"""
import collections, dataclasses, json, math, os, re, threading, time

from .twitch_auth import write_private_json
from .twitch_eventsub import BACKOFF, TEXT, WebSocket, _close, _GiveUp, _Retry, tls_connector

HOST, PORT = 'astro.streamelements.com', 443
TOPIC = 'channel.tips'
NONCE = 'tips'
ANSWER_LIMIT = 15      # seconds to get the answer to the subscribe
QUIET_LIMIT = 75       # the server pings every 30 s
SEEN_IDS = 1000        # tip ids remembered, to drop repeats


@dataclasses.dataclass(frozen=True)
class Tip:
    id: str
    name: str          # whatever the tipper typed: not a verified account. '' = none given
    amount: float
    currency: str      # 'USD', or '' if unknown
    message: str


def token_type(token):
    """A JWT is three dot-separated base64 parts; anything else is taken for an overlay token."""
    return 'jwt' if re.fullmatch(r'eyJ[\w-]+\.[\w-]+\.[\w-]+', token) else 'apikey'


class TipTokenStore:
    def __init__(self, path):
        self.path = path

    def load(self):
        """The saved token, or None if there is none or it is unreadable."""
        try:
            with open(self.path, encoding='utf-8') as f:
                token = json.load(f).get('token')
        except (OSError, ValueError, AttributeError):
            return None
        return token if isinstance(token, str) and token else None

    def save(self, token):
        """Raises ValueError (which never quotes the token) for something that can't be one."""
        token = token.strip()
        if not re.fullmatch(r'[!-~]{10,4096}', token):
            raise ValueError("that doesn't look like a StreamElements token (one word, no spaces)")
        write_private_json(self.path, {'token': token})

    def delete(self):
        try:
            os.remove(self.path)
        except FileNotFoundError:
            pass


def parse_tip(data):
    """The `data` of a channel.tips message -> Tip, or None unless it is a paid, approved tip."""
    if not isinstance(data, dict) or data.get('status') != 'success' or data.get('approved') != 'allowed':
        return None
    donation, tip_id = data.get('donation'), data.get('_id')
    if not isinstance(donation, dict) or not isinstance(tip_id, str) or not tip_id:
        return None
    amount = donation.get('amount')
    if type(amount) not in (int, float) or not 0 < amount < math.inf:
        return None
    user = donation.get('user')
    name = user.get('username') if isinstance(user, dict) else None
    currency, message = donation.get('currency'), donation.get('message')
    return Tip(tip_id, name.strip()[:50] if isinstance(name, str) else '', amount,
               currency if isinstance(currency, str) and re.fullmatch(r'[A-Z]{3}', currency) else '',
               message if isinstance(message, str) else '')


def _parse(text):
    try:
        obj = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    return obj if isinstance(obj, dict) else {}


class StreamElementsTips:
    """A background reader that reconnects until disconnect() or until StreamElements refuses the token.

    `connector(host, port)` returns a connected socket, `clock` times silences, `wait(event, seconds)` is the
    pause between attempts.
    """

    def __init__(self, store, on_tip, connector=tls_connector, clock=time.monotonic, wait=None, read_timeout=1.0):
        self.store, self.on_tip, self.connector, self.clock = store, on_tip, connector, clock
        self.wait = wait or (lambda event, seconds: event.wait(seconds))
        self.read_timeout = read_timeout
        self.lock = threading.Lock()
        self.stop = None          # the running reader's stop Event; None = not running
        self.sock = None
        self.token = None         # the one the running reader was started with
        self.connected = False    # subscribed
        self.error = None
        self.seen = collections.OrderedDict()   # tip ids already handled; kept across reconnects

    def status(self):
        has_token = self.store.load() is not None
        with self.lock:
            return {'has_token': has_token, 'running': self.stop is not None, 'connected': self.connected,
                    'last_error': self.error}

    def connect(self):
        """Starts listening if a token is saved. A running reader with an older token is replaced."""
        token = self.store.load()
        with self.lock:
            if self.stop is not None and self.token == token:
                return
        self.disconnect()
        if token is None:
            return
        with self.lock:
            if self.stop is not None:
                return
            stop = self.stop = threading.Event()
            self.token, self.error = token, None
        threading.Thread(target=self._run, args=(stop, token), daemon=True).start()

    def disconnect(self):
        with self.lock:
            stop, sock = self.stop, self.sock
            self.stop = self.sock = self.token = None
            self.connected, self.error = False, None
            if stop:
                stop.set()
        _close(sock)

    def _set(self, stop, **values):
        """State changes from a reader; ignored once that reader has been told to stop."""
        with self.lock:
            if self.stop is stop:
                for key, value in values.items():
                    setattr(self, key, value)

    def _run(self, stop, token):
        delay = BACKOFF[0]
        while not stop.is_set():
            session = {'subscribed': False}
            try:
                self._session(stop, token, session)
            except _GiveUp as e:
                self._set(stop, error=str(e))
                break
            except _Retry as e:
                self._set(stop, error=str(e))
            except OSError as e:
                self._set(stop, error='connection problem: %s' % (e.strerror or type(e).__name__))
            except Exception as e:   # the type only: a message could quote the request, token included
                self._set(stop, error='StreamElements error (%s)' % type(e).__name__)
            finally:
                with self.lock:
                    sock = None
                    if self.stop is stop:
                        sock, self.sock, self.connected = self.sock, None, False
                _close(sock)
            if session['subscribed']:
                delay = BACKOFF[0]
            if self.wait(stop, delay):
                break
            delay = min(delay * 2, BACKOFF[1])
        with self.lock:
            if self.stop is stop:
                self.stop = None

    def _session(self, stop, token, session):
        """One connection: handshake, subscribe, read until it breaks."""
        sock = self.connector(HOST, PORT)
        with self.lock:
            running = self.stop is stop
            if running:
                self.sock = sock
        if not running:
            _close(sock)
            return
        sock.settimeout(15)
        ws = WebSocket(sock, 'StreamElements')
        ws.handshake(HOST, '/')
        sock.settimeout(self.read_timeout)
        # no `room`: the token says whose tips these are
        ws.send(TEXT, json.dumps({'type': 'subscribe', 'nonce': NONCE, 'data': {
            'topic': TOPIC, 'token': token, 'token_type': token_type(token)}}).encode())
        heard = started = self.clock()
        reads, room = ws.reads, None
        while not stop.is_set():
            text = ws.receive()
            if ws.reads != reads:
                reads, heard = ws.reads, self.clock()
            message = _parse(text) if text is not None else {}
            kind = message.get('type')
            if kind == 'response':
                error = message.get('error')
                if error:
                    # only the error code: the server's text might quote what was sent
                    code = str(error) if re.fullmatch(r'[a-z_]{1,40}', str(error)) else 'unknown error'
                    if code == 'err_unauthorized':
                        raise _GiveUp('StreamElements refused the token: save a new one')
                    raise _Retry('StreamElements did not accept the subscription (%s)' % code)
                if message.get('nonce') == NONCE:
                    data = message.get('data')
                    room = data.get('room') if isinstance(data, dict) else None
                    session['subscribed'] = True
                    self._set(stop, connected=True, error=None)
            elif kind == 'reconnect':
                raise _Retry('StreamElements asked to reconnect')
            elif kind == 'message' and session['subscribed'] and message.get('topic') == TOPIC:
                if not room or message.get('room') == room:
                    self._tip(stop, message.get('data'))
            if not session['subscribed'] and self.clock() - started >= ANSWER_LIMIT:
                raise _Retry('StreamElements did not answer: reconnecting')
            if self.clock() - heard >= QUIET_LIMIT:
                raise _Retry('StreamElements went quiet: reconnecting')

    def _tip(self, stop, data):
        tip = parse_tip(data)
        if tip is None or tip.id in self.seen or stop.is_set():
            return
        self.seen[tip.id] = True
        if len(self.seen) > SEEN_IDS:
            self.seen.popitem(last=False)
        try:
            self.on_tip(tip)
        except Exception as e:   # one failed tip must not drop the connection
            self._set(stop, error='could not handle a tip (%s)' % type(e).__name__)
