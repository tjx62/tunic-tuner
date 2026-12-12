"""Local stand-ins for Twitch: the OAuth and Helix endpoints (HTTP functions) and plain-socket IRC and
EventSub WebSocket servers."""
import base64, hashlib, json, queue, socket, struct, time

from bridge.n64_versions import Game as Running
from bridge.twitch_auth import CLIENT_ID, DEVICE_URL, TOKEN_URL, VALIDATE_URL
from bridge.twitch_eventsub import GUID, SUBSCRIBE_URL


class FakeOAuth:
    def __init__(self):
        self.calls = []
        self.polls = []                          # scripted (status, body) for device polls; then success
        self.valid = {}                          # access token -> login
        self.scopes = ['chat:read', 'chat:edit']
        self.refresh_tokens = set()
        self.n = 0
        self.device = {'device_code': 'DEVICE-SECRET', 'user_code': 'ABCD-EFGH', 'interval': 5, 'expires_in': 1800,
                       'verification_uri': 'https://www.twitch.tv/activate?device-code=ABCD-EFGH'}

    def issue(self):
        self.n += 1
        access, refresh = 'access-SECRET-%d' % self.n, 'refresh-SECRET-%d' % self.n
        self.valid[access] = 'streamer'
        self.refresh_tokens.add(refresh)
        return 200, {'access_token': access, 'refresh_token': refresh, 'token_type': 'bearer'}

    def __call__(self, method, url, form=None, headers=None):
        self.calls.append((method, url, dict(form or {})))
        assert 'client_secret' not in (form or {})
        if url == DEVICE_URL:
            return 200, dict(self.device)
        if url == VALIDATE_URL:
            token = headers['Authorization'].split(' ', 1)[1]
            if token not in self.valid:
                return 401, {'status': 401, 'message': 'invalid access token'}
            return 200, {'client_id': CLIENT_ID, 'login': self.valid[token], 'user_id': '1234',
                         'scopes': list(self.scopes)}
        assert url == TOKEN_URL
        if form['grant_type'] == 'refresh_token':
            if form['refresh_token'] not in self.refresh_tokens:
                return 400, {'status': 400, 'message': 'Invalid refresh token'}
            self.refresh_tokens.remove(form['refresh_token'])   # single use
            return self.issue()
        return self.polls.pop(0) if self.polls else self.issue()


class FakeIRC:
    """Listens on localhost; `connector` is what TwitchChat gets instead of TLS to Twitch."""
    def __init__(self):
        self.srv = socket.create_server(('127.0.0.1', 0))
        self.srv.settimeout(5)
        self.clients = []

    def connector(self):
        return socket.create_connection(self.srv.getsockname(), timeout=5)

    def accept(self):
        conn, _ = self.srv.accept()
        conn.settimeout(5)
        client = IRCClient(conn)
        self.clients.append(client)
        return client

    def close(self):
        for c in self.clients:
            c.conn.close()
        self.srv.close()


class IRCClient:
    def __init__(self, conn):
        self.conn, self.file = conn, conn.makefile('rb')

    def read(self, n):
        return [self.file.readline().decode().rstrip('\r\n') for _ in range(n)]

    def send(self, *lines):
        self.conn.sendall(''.join(line + '\r\n' for line in lines).encode())

    def welcome(self):
        lines = self.read(4)
        self.send(':tmi.twitch.tv 001 streamer :Welcome, GLHF!', ':tmi.twitch.tv ROOMSTATE #streamer')
        return lines

    def say(self, user, text, badges='', tags=''):
        self.send('@badges=%s;display-name=%s;user-id=42%s :%s!%s@%s.tmi.twitch.tv PRIVMSG #streamer :%s'
                  % (badges, user.title(), tags, user, user, user, text))


class FakeHelix:
    """FakeOAuth plus the subscribe endpoint. `replies` scripts (status, body); then 202."""
    def __init__(self, oauth):
        self.oauth, self.replies, self.subscribed = oauth, [], []

    def __call__(self, method, url, form=None, headers=None, json_body=None):
        if url != SUBSCRIBE_URL:
            return self.oauth(method, url, form=form, headers=headers)
        assert method == 'POST'
        self.subscribed.append((headers, json_body))
        if self.replies:
            return self.replies.pop(0)
        if headers['Authorization'].split(' ', 1)[1] not in self.oauth.valid:
            return 401, {'message': 'Invalid OAuth token'}
        return 202, {'data': [{'status': 'enabled'}]}


class FakeEventSub:
    """A WebSocket server on localhost; `connector` is what TwitchEventSub gets instead of TLS to Twitch."""
    def __init__(self):
        self.srv = socket.create_server(('127.0.0.1', 0))
        self.srv.settimeout(5)
        self.clients, self.hosts = [], []

    def connector(self, host, port):
        self.hosts.append((host, port))
        return socket.create_connection(self.srv.getsockname(), timeout=5)

    def accept(self, accept_key=None):
        """Takes the next connection and answers its handshake (with a wrong key if `accept_key`)."""
        conn, _ = self.srv.accept()
        conn.settimeout(5)
        client = WSPeer(conn)
        self.clients.append(client)
        client.request = client.file.readline().decode().rstrip('\r\n')
        while True:
            line = client.file.readline().decode().rstrip('\r\n')
            if not line:
                break
            name, _, value = line.partition(': ')
            client.headers[name.lower()] = value
        key = client.headers['sec-websocket-key']
        accept = accept_key or base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        conn.sendall(('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                      'Sec-WebSocket-Accept: %s\r\n\r\n' % accept).encode())
        return client

    def close(self):
        for c in self.clients:
            c.file.close()
            c.conn.close()
        self.srv.close()


def frame(opcode, payload, fin=True):
    """A server (unmasked) WebSocket frame."""
    n = len(payload)
    if n < 126:
        length = bytes((n,))
    elif n < 65536:
        length = b'\x7e' + struct.pack('!H', n)
    else:
        length = b'\x7f' + struct.pack('!Q', n)
    return bytes(((0x80 if fin else 0) | opcode,)) + length + payload


class WSPeer:
    def __init__(self, conn):
        self.conn, self.file = conn, conn.makefile('rb')
        self.request, self.headers = '', {}

    def read(self):
        """The client's next frame -> (opcode, payload); None once it has hung up. Checks the mask bit."""
        head = self.file.read(2)
        if len(head) < 2:
            return None
        assert head[1] & 0x80, 'client frames must be masked'
        length = head[1] & 0x7F
        if length == 126:
            length = struct.unpack('!H', self.file.read(2))[0]
        mask = self.file.read(4)
        payload = self.file.read(length)
        return head[0] & 0x0F, bytes(b ^ mask[i % 4] for i, b in enumerate(payload))

    def raw(self, data):
        self.conn.sendall(data)

    def send(self, kind, payload=None, message_id=None, timestamp=None, **metadata):
        self.raw(frame(1, self.message(kind, payload, message_id, timestamp, **metadata)))

    def message(self, kind, payload=None, message_id=None, timestamp=None, **metadata):
        WSPeer.count += 1
        metadata.update(message_type=kind, message_id=message_id or 'm%d' % WSPeer.count,
                        message_timestamp=timestamp or time.strftime('%Y-%m-%dT%H:%M:%S.123456789Z', time.gmtime()))
        return json.dumps({'metadata': metadata, 'payload': payload or {}}).encode()

    def welcome(self, session_id='session-1', keepalive=10):
        self.send('session_welcome', {'session': {'id': session_id, 'status': 'connected',
                                                  'keepalive_timeout_seconds': keepalive}})

    def notify(self, kind, event, version=None, **extra):
        subscription = {'type': kind} if version is None else {'type': kind, 'version': version}
        self.send('notification', {'subscription': subscription, 'event': event}, **extra)

    count = 0


def redemption(typed, title='Change Tunic', reward_id='reward-id-1', user='viewer', user_id='42'):
    """The event of channel.channel_points_custom_reward_redemption.add v1, as far as the bridge reads it."""
    return {'id': 'redemption-1', 'broadcaster_user_id': '1234', 'broadcaster_user_login': 'streamer',
            'user_id': user_id, 'user_login': user, 'user_name': user.title(), 'user_input': typed,
            'status': 'unfulfilled', 'reward': {'id': reward_id, 'title': title, 'cost': 100, 'prompt': ''}}


def cheer(message, bits=100, user='viewer', user_id='42'):
    """The event of channel.cheer v1. user=None makes it anonymous."""
    return {'is_anonymous': user is None, 'user_id': user and user_id, 'user_login': user,
            'user_name': user and user.title(), 'broadcaster_user_id': '1234', 'broadcaster_user_login': 'streamer',
            'message': message, 'bits': bits}


def hype_train(kind='begin', level=1, progress=200, goal=500, total=200, train='regular'):
    """The event of channel.hype_train.<kind> v2 (begin, progress or end), as far as the bridge reads it."""
    event = {'id': 'train-1', 'broadcaster_user_id': '1234', 'broadcaster_user_login': 'streamer', 'level': level,
             'total': total, 'started_at': '2026-12-01T10:00:00.000000000Z', 'type': train, 'is_shared_train': False}
    if kind == 'end':
        return dict(event, ended_at='2026-12-01T10:05:00.000000000Z', cooldown_ends_at='2026-12-01T11:05:00Z')
    return dict(event, progress=progress, goal=goal, expires_at='2026-12-01T10:05:00.000000000Z')


def astro_subscribed(peer, room='channel-1'):
    """StreamElements (a FakeEventSub connection): reads the subscribe, welcomes and confirms. -> what was sent."""
    sent = json.loads(peer.read()[1])
    astro_send(peer, {'type': 'welcome', 'data': {'client_id': 'c1'}})
    astro_send(peer, {'type': 'response', 'nonce': sent['nonce'],
                      'data': {'message': 'successfully subscribed to topic', 'topic': 'channel.tips', 'room': room}})
    return sent


def astro_send(peer, obj):
    peer.raw(frame(1, json.dumps(obj).encode()))


def tip(message, amount=10, name='Tipper', tip_id='tip-1', **data):
    """The `data` of a channel.tips message, as far as the bridge reads it."""
    return dict({'_id': tip_id, 'channel': 'channel-1', 'status': 'success', 'approved': 'allowed',
                 'donation': {'user': {'username': name, 'email': 'tipper@example.com'}, 'message': message,
                              'amount': amount, 'currency': 'USD'}}, **data)


def astro_tip(peer, data, room='channel-1'):
    astro_send(peer, {'type': 'message', 'topic': 'channel.tips', 'room': room, 'data': data})


class Game:
    """Both outputs: records writes; `soh` / `retroarch` say whether each answers."""
    def __init__(self, soh=True, retroarch=False):
        self.calls, self.soh, self.retroarch = [], soh, retroarch
    def connected(self): return self.soh
    def status(self): return 'GET_STATUS PLAYING' if self.retroarch else None
    def game_status(self): return Running('ready', None, '')
    def set(self, c): self.calls.append(('soh', c))
    def restore(self): self.calls.append(('soh restore',))
    def write_colors(self, c): self.calls.append(('retroarch', c))


def until(check, timeout=5):
    end = time.time() + timeout
    while not check():
        if time.time() > end:
            raise AssertionError('timed out')
        time.sleep(0.01)


def tick(event, seconds):
    """Stands in for waiting: backoff and poll delays pass almost at once."""
    return event.wait(0.01)
