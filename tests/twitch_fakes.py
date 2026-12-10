"""Local stand-ins for Twitch: the OAuth endpoints (an HTTP function) and a plain-socket IRC server."""
import queue, socket, time

from bridge.n64_versions import Game as Running
from bridge.twitch_auth import CLIENT_ID, DEVICE_URL, TOKEN_URL, VALIDATE_URL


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
            return 200, {'client_id': CLIENT_ID, 'login': self.valid[token], 'scopes': list(self.scopes)}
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
