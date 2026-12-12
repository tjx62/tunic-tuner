"""Twitch sign-in with the Device Code Grant Flow, and the saved token. Public client: there is no client secret.

Twitch docs, read 2026-12:
  device flow  https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/#device-code-grant-flow
  validate     https://dev.twitch.tv/docs/authentication/validate-tokens/   (on start, then hourly)
  scopes       https://dev.twitch.tv/docs/authentication/scopes/   (IRC: chat:read to read, chat:edit to send;
               EventSub: channel:read:redemptions for channel points, bits:read for bits)
  refresh      https://dev.twitch.tv/docs/authentication/refresh-tokens/
               (public clients send no secret; their refresh tokens work once and expire after 30 days)

Network trouble raises OSError; a refused or missing sign-in raises AuthError. No message holds a token.
"""
import json, os, sys, threading, time, urllib.error, urllib.parse, urllib.request

CLIENT_ID = 'pial8t7cv37ylynt64sliv2p3sxv6u'   # the app's public Client ID, not a secret
SCOPES = 'chat:read chat:edit channel:read:redemptions bits:read channel:read:hype_train'
POST_SCOPE = 'chat:edit'   # sign-ins made before replies existed lack it: they can only read
REDEMPTIONS_SCOPE = 'channel:read:redemptions'   # older sign-ins lack these two: chat still works
BITS_SCOPE = 'bits:read'
HYPE_TRAIN_SCOPE = 'channel:read:hype_train'   # sign-ins made before hype trains lack it
DEVICE_URL = 'https://id.twitch.tv/oauth2/device'
TOKEN_URL = 'https://id.twitch.tv/oauth2/token'
VALIDATE_URL = 'https://id.twitch.tv/oauth2/validate'
DEVICE_GRANT = 'urn:ietf:params:oauth:grant-type:device_code'


class AuthError(Exception):
    pass


def http_json(method, url, form=None, headers=None, json_body=None):
    """-> (status, dict). `form` is sent x-www-form-urlencoded, `json_body` as JSON.
    Network trouble raises OSError."""
    data = None if form is None else urllib.parse.urlencode(form).encode()
    headers = dict(headers or {})
    if json_body is not None:
        data = json.dumps(json_body).encode()
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            status, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read()
    except OSError:
        raise
    except Exception as e:   # http.client errors (a cut-off reply) are network trouble too
        raise OSError('bad reply from Twitch (%s)' % type(e).__name__)
    try:
        obj = json.loads(body)
    except ValueError:
        obj = {}
    return status, obj if isinstance(obj, dict) else {}


def default_config_dir(env=None, windows=None):
    """%APPDATA%\\tunic-picker-bridge on Windows, else $XDG_CONFIG_HOME or ~/.config/tunic-picker-bridge."""
    env = os.environ if env is None else env
    windows = sys.platform == 'win32' if windows is None else windows
    base = env.get('APPDATA') if windows else env.get('XDG_CONFIG_HOME')
    if not base or not os.path.isabs(base):
        home = os.path.expanduser('~')
        base = os.path.join(home, 'AppData', 'Roaming') if windows else os.path.join(home, '.config')
    return os.path.join(base, 'tunic-picker-bridge')


def write_private_json(path, obj):
    """Replaces `path` in one step, readable by its owner only (where the system has file modes)."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), mode=0o700, exist_ok=True)
    tmp = path + '.tmp'
    if os.path.exists(tmp):
        os.remove(tmp)   # a leftover could carry wider permissions
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(obj, f)
    os.replace(tmp, path)


class TokenStore:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()   # Windows can't replace or delete the file while a thread is reading it

    def load(self):
        """The saved dict, or None if there is none or it is unreadable."""
        try:
            with self.lock, open(self.path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        ok = isinstance(data, dict) and all(isinstance(data.get(k), str) and data[k]
                                            for k in ('access_token', 'refresh_token'))
        return data if ok else None

    def save(self, data):
        with self.lock:
            write_private_json(self.path, data)

    def delete(self):
        with self.lock:
            try:
                os.remove(self.path)
            except FileNotFoundError:
                pass


class TwitchAuth:
    """Thread-safe: one lock covers every use of the saved token, so a refresh token is never spent twice."""

    def __init__(self, store, client_id=CLIENT_ID, http=http_json, clock=time.monotonic, wait=None):
        self.store, self.client_id, self.http, self.clock = store, client_id, http, clock
        self.wait = wait or (lambda event, seconds: event.wait(seconds))   # True = cancelled
        self.lock = threading.RLock()
        self._flow = threading.Lock()   # guards _pending / _cancel / error without waiting on a request
        self._cancel = threading.Event()
        self._pending = None            # {user_code, verification_uri, expires_in} while a sign-in waits
        self.error = None               # why the last sign-in failed
        self.on_login = None            # called after a sign-in started by start_login() succeeds

    # -- state, no network --

    def tokens(self):
        data = self.store.load()
        return data if data and data.get('client_id') == self.client_id else None

    def signed_in(self):
        return self.tokens() is not None

    def login_name(self):
        return (self.tokens() or {}).get('login')

    def user_id(self):
        """The signed-in account's numeric id, or None until session() has checked an older sign-in."""
        return (self.tokens() or {}).get('user_id')

    def has_scope(self, scope):
        """Does the saved sign-in include `scope`? A file without 'scopes' has only chat:read."""
        scopes = (self.tokens() or {}).get('scopes')
        return isinstance(scopes, list) and scope in scopes

    def can_post(self):
        """Does the saved sign-in allow sending chat messages? A file without 'scopes' predates chat:edit."""
        return self.has_scope(POST_SCOPE)

    def can_read_redemptions(self):
        return self.has_scope(REDEMPTIONS_SCOPE)

    def can_read_bits(self):
        return self.has_scope(BITS_SCOPE)

    def pending(self):
        with self._flow:
            return dict(self._pending) if self._pending else None

    # -- device flow --

    def request_code(self):
        status, body = self.http('POST', DEVICE_URL, form={'client_id': self.client_id, 'scopes': SCOPES})
        if status != 200 or not all(k in body for k in ('device_code', 'user_code', 'verification_uri')):
            raise AuthError('Twitch refused to start a sign-in (%s)' % _why(status, body))
        return body

    def start_login(self):
        """Gets a code and waits for it in a thread. -> what to show the user. Replaces an earlier attempt."""
        device = self.request_code()
        shown = {'user_code': device['user_code'], 'verification_uri': device['verification_uri'],
                 'expires_in': int(device.get('expires_in', 1800))}
        with self._flow:
            self._cancel.set()
            cancel = self._cancel = threading.Event()
            self._pending, self.error = shown, None
        threading.Thread(target=self._finish_login, args=(device, cancel), daemon=True).start()
        return dict(shown)

    def _finish_login(self, device, cancel):
        error, login = None, None
        try:
            login = self.poll(device, cancel)
        except (AuthError, OSError) as e:
            error = str(e)
        except Exception as e:
            error = 'sign-in failed (%s)' % type(e).__name__
        with self._flow:
            if cancel is self._cancel:
                self._pending, self.error = None, error
        if login and self.on_login:
            self.on_login()

    def poll(self, device, cancel=None):
        """Waits until the user enters the code, then saves the token. -> login, or None if cancelled."""
        cancel = cancel or threading.Event()
        interval = max(1, int(device.get('interval', 5)))
        deadline = self.clock() + int(device.get('expires_in', 1800))
        form = {'client_id': self.client_id, 'scopes': SCOPES, 'device_code': device['device_code'],
                'grant_type': DEVICE_GRANT}
        while True:
            if self.wait(cancel, interval):
                return None
            if self.clock() >= deadline:
                raise AuthError('the code expired: sign in again')
            try:
                status, body = self.http('POST', TOKEN_URL, form=form)
            except OSError:
                continue   # a blip: keep trying until the code expires
            if status == 200:
                break
            # Twitch puts the reason in "message"; "error" is the RFC 8628 field, accepted too
            reason = str(body.get('message') or body.get('error') or '')
            if reason == 'authorization_pending' or status >= 500:
                continue
            if reason == 'slow_down':   # RFC 8628 3.5: add 5 s (Twitch's page does not list it)
                interval += 5
                continue
            if reason in ('expired_token', 'invalid device code'):
                raise AuthError('the code expired: sign in again')
            raise AuthError('sign-in was refused (%s)' % _why(status, body))
        tokens = self._tokens_from(body)
        tokens.update(self._validate(tokens['access_token']) or {})
        if not tokens.get('login'):
            raise AuthError('Twitch did not accept the new token')
        with self.lock:
            if cancel.is_set():
                return None
            self.store.save(tokens)
        return tokens['login']

    def _tokens_from(self, body):
        if not all(isinstance(body.get(k), str) and body[k] for k in ('access_token', 'refresh_token')):
            raise AuthError('unexpected token reply from Twitch')
        return {'client_id': self.client_id, 'access_token': body['access_token'],
                'refresh_token': body['refresh_token']}

    # -- using the saved token --

    def _validate(self, access_token):
        """-> {login, scopes, user_id (if given)}, or None if the token is not valid."""
        status, body = self.http('GET', VALIDATE_URL, headers={'Authorization': 'OAuth ' + access_token})
        if status == 401:
            return None
        if status != 200:
            raise OSError('Twitch token check failed (%s)' % _why(status, body))
        login = body.get('login')
        if body.get('client_id') != self.client_id or not isinstance(login, str) or not login:
            return None
        scopes, user_id = body.get('scopes'), body.get('user_id')
        info = {'login': login,
                'scopes': [x for x in scopes if isinstance(x, str)] if isinstance(scopes, list) else []}
        if isinstance(user_id, str) and user_id:
            info['user_id'] = user_id
        return info

    def session(self):
        """-> (access_token, login), checked with Twitch and refreshed if it no longer works."""
        with self.lock:
            tokens = self.tokens()
            if not tokens:
                raise AuthError('not signed in')
            info = self._validate(tokens['access_token'])
            if not info:
                tokens = self._refresh(tokens)
                info = self._validate(tokens['access_token'])
                if not info:
                    raise AuthError('Twitch rejected the token: sign in again')
            if any(tokens.get(k) != v for k, v in info.items()):
                tokens.update(info)
                self.store.save(tokens)
            return tokens['access_token'], info['login']

    def refresh(self, stale):
        """Replace access token `stale` (if another caller already did, nothing is spent)."""
        with self.lock:
            tokens = self.tokens()
            if not tokens:
                raise AuthError('not signed in')
            if tokens['access_token'] == stale:
                self._refresh(tokens)

    def _refresh(self, old):
        status, body = self.http('POST', TOKEN_URL, form={
            'client_id': self.client_id, 'grant_type': 'refresh_token', 'refresh_token': old['refresh_token']})
        if status in (400, 401):
            self.store.delete()   # dead for good: show "signed out"
            raise AuthError('the Twitch sign-in expired: sign in again')
        if status != 200:
            raise OSError('Twitch token refresh failed (%s)' % _why(status, body))
        new = self._tokens_from(body)
        new['login'] = old.get('login')
        for key in ('scopes', 'user_id'):
            if key in old:
                new[key] = old[key]
        self.store.save(new)      # at once: the old refresh token is spent
        return new

    def cancel_login(self):
        with self._flow:
            self._cancel.set()
            self._pending, self.error = None, None

    def logout(self):
        self.cancel_login()
        with self.lock:
            self.store.delete()


def _why(status, body):
    """Twitch's own short reason. Only the message field: other fields can hold codes and tokens."""
    message = body.get('message')
    return 'HTTP %s%s' % (status, ': %s' % message[:80] if isinstance(message, str) else '')
