"""Reads one channel's chat over Twitch IRC (TLS), and posts replies on the same connection. Standard library only.

Twitch docs, read 2026-12: https://dev.twitch.tv/docs/chat/irc/ (address, CAP, PASS before NICK, PING/PONG,
RECONNECT, "Login authentication failed", tags).
Sending:  https://dev.twitch.tv/docs/chat/send-receive-messages/  (PRIVMSG; a reply carries the tag
          reply-parent-msg-id=<the id tag of the message answered>; needs the chat:edit scope)
Refusals: https://dev.twitch.tv/docs/irc/msg-id/  (NOTICE msg-id msg_ratelimit, msg_duplicate, msg_banned, ...)
"""
import re, socket, ssl, threading, time

from .chat_rules import Message
from .twitch_auth import AuthError

HOST, PORT = 'irc.chat.twitch.tv', 6697
CHANNEL = re.compile(r'^[a-z0-9_]{1,25}$')
MSG_ID = re.compile(r'^[A-Za-z0-9-]{1,64}$')
VALIDATE_EVERY = 3600     # Twitch requires an hourly token check
SILENCE_LIMIT = 360       # Twitch pings about every 5 minutes; longer quiet = a dead connection
BACKOFF = (1, 60)         # seconds: first retry, longest
AUTH_FAILURES = ('Login authentication failed', 'Improperly formatted auth', 'Login unsuccessful')


def clean_channel(name):
    """'#SomeName' -> 'somename'; None / '' -> None (the signed-in account's own channel)."""
    if not name:
        return None
    channel = name.strip().lstrip('#').lower()
    if not CHANNEL.match(channel):
        raise ValueError('not a Twitch channel name: %r' % name)
    return channel


def tls_connector():
    raw = socket.create_connection((HOST, PORT), timeout=15)
    try:
        return ssl.create_default_context().wrap_socket(raw, server_hostname=HOST)
    except OSError:
        raw.close()
        raise


_ESCAPES = {':': ';', 's': ' ', '\\': '\\', 'r': '\r', 'n': '\n'}


def parse_line(line):
    """One IRC line -> (tags, nick, command, params)."""
    tags, nick = {}, ''
    if line.startswith('@'):
        raw, _, line = line[1:].partition(' ')
        for item in raw.split(';'):
            key, _, value = item.partition('=')
            tags[key] = re.sub(r'\\(.?)', lambda m: _ESCAPES.get(m.group(1), m.group(1)), value)
    if line.startswith(':'):
        prefix, _, line = line[1:].partition(' ')
        nick = prefix.partition('!')[0]
    head, sep, trailing = line.partition(' :')
    words = head.split()
    if sep:
        words.append(trailing)
    return tags, nick, words[0].upper() if words else '', words[1:]


def _count(value):
    return int(value) if value and value.isascii() and value.isdigit() and len(value) < 12 else 0


def to_message(tags, nick, text, timestamp):
    badges = {b.partition('/')[0] for b in tags.get('badges', '').split(',')}
    return Message(user=nick.lower(), display_name=tags.get('display-name') or nick,
                   is_mod=tags.get('mod') == '1' or 'moderator' in badges,
                   is_broadcaster='broadcaster' in badges, text=text, timestamp=timestamp,
                   user_id=tags.get('user-id', ''), id=tags.get('id', ''), bits=_count(tags.get('bits')))


class _Retry(Exception):
    def __init__(self, reason, now=False):
        super().__init__(reason)
        self.now = now


class TwitchChat:
    """A background reader that reconnects until disconnect() or until the sign-in stops working."""

    def __init__(self, auth, on_message, channel=None, connector=tls_connector, clock=time.monotonic, wait=None):
        self.auth, self.on_message, self.connector, self.clock = auth, on_message, connector, clock
        self.channel = clean_channel(channel)
        self.wait = wait or (lambda event, seconds: event.wait(seconds))
        self.lock = threading.Lock()
        self.stop = None          # the running reader's stop Event; None = not running
        self.sock = None
        self.joined = False
        self.error = None
        self.posting = False      # this connection's sign-in may send (has chat:edit)
        self.send_error = None    # why the last reply did not go out
        self.target = None        # the channel joined
        self._write = threading.Lock()

    def can_post(self):
        with self.lock:
            return self.joined and self.posting and self.sock is not None

    def say(self, text, reply_to=''):
        """Posts one line, threaded under message `reply_to`. -> False if it could not be sent."""
        with self.lock:
            sock, channel = self.sock, self.target
            if not (self.joined and self.posting and sock):
                return False
        tag = '@reply-parent-msg-id=%s ' % reply_to if MSG_ID.match(reply_to) else ''
        line = '%sPRIVMSG #%s :%s' % (tag, channel, ' '.join(text.splitlines()))
        try:
            self._send(sock, line)
        except OSError as e:
            self.send_error = 'could not send: %s' % (e.strerror or type(e).__name__)
            return False
        self.send_error = None
        return True

    def _send(self, sock, line):
        with self._write:
            sock.sendall((line + '\r\n').encode())

    def status(self):
        with self.lock:
            return {'running': self.stop is not None, 'connected': self.joined, 'last_error': self.error,
                    'channel': self.channel or self.auth.login_name()}

    def connect(self):
        with self.lock:
            if self.stop is not None:
                return
            stop = self.stop = threading.Event()
            self.error = self.send_error = None
        threading.Thread(target=self._run, args=(stop,), daemon=True).start()

    def disconnect(self):
        with self.lock:
            stop, sock = self.stop, self.sock
            self.stop, self.sock, self.joined = None, None, False
            if stop:
                stop.set()
        _close(sock)

    def _set(self, stop, **values):
        """State changes from a reader; ignored once that reader has been told to stop."""
        with self.lock:
            if self.stop is stop:
                for key, value in values.items():
                    setattr(self, key, value)

    def _run(self, stop):
        delay, refreshed = BACKOFF[0], False
        while not stop.is_set():
            token, sock, session = None, None, {'joined': False, 'welcomed': False}
            try:
                token, login = self.auth.session()
                sock = self.connector()
                self._set(stop, sock=sock)
                if stop.is_set():
                    break
                self._read(stop, sock, token, login, session)
            except AuthError as e:
                self._set(stop, error=str(e))
                break
            except _AuthFailed:
                if refreshed:
                    self._set(stop, error='Twitch chat rejected the sign-in: sign in again')
                    break
                refreshed = True
                try:
                    self.auth.refresh(token)
                    continue
                except AuthError as e:
                    self._set(stop, error=str(e))
                    break
                except OSError:
                    refreshed = False   # not refreshed after all: try again later
                    self._set(stop, error='could not reach Twitch to renew the sign-in')
            except _Retry as e:
                self._set(stop, error=str(e))
                if e.now:
                    delay = BACKOFF[0]
            except OSError as e:
                self._set(stop, error='connection problem: %s' % (e.strerror or type(e).__name__))
            except Exception as e:   # keep reading chat whatever one connection did
                self._set(stop, error='chat error (%s)' % type(e).__name__)
            finally:
                _close(sock)
                self._set(stop, sock=None, joined=False)
            if session['welcomed']:
                refreshed = False
            if session['joined']:
                delay = BACKOFF[0]
            if self.wait(stop, delay):
                break
            delay = min(delay * 2, BACKOFF[1])
        with self.lock:
            if self.stop is stop:
                self.stop = None

    def _read(self, stop, sock, token, login, session):
        channel = self.channel or login
        sock.settimeout(30)

        def send(line):
            self._send(sock, line)

        self._set(stop, target=channel, posting=self.auth.can_post())

        send('CAP REQ :twitch.tv/tags twitch.tv/commands')
        send('PASS oauth:' + token)
        send('NICK ' + login)
        send('JOIN #' + channel)
        buffer, heard = b'', self.clock()
        checked = heard
        while not stop.is_set():
            if self.clock() - checked >= VALIDATE_EVERY:
                checked = self.clock()
                try:
                    self.auth.session()   # AuthError ends the chat
                    # never turns posting on: this connection signed in with the token it started with
                    if not self.auth.can_post():
                        self._set(stop, posting=False)
                except OSError:
                    pass                  # checked again in an hour
            try:
                data = sock.recv(4096)
            except socket.timeout:
                if self.clock() - heard >= SILENCE_LIMIT:
                    raise _Retry('Twitch went quiet: reconnecting')
                continue
            if not data:
                raise _Retry('Twitch closed the connection')
            heard = self.clock()
            *lines, buffer = (buffer + data).split(b'\n')
            if len(buffer) > 65536:
                raise _Retry('oversized line from Twitch')
            for raw in lines:
                if stop.is_set():
                    return
                tags, nick, command, params = parse_line(raw.decode('utf-8', 'replace').rstrip('\r'))
                if command == 'PING':
                    send('PONG :%s' % (params[-1] if params else 'tmi.twitch.tv'))
                elif command == 'RECONNECT':
                    raise _Retry('Twitch asked to reconnect', now=True)
                elif command == '001':
                    session['welcomed'] = True
                elif command == 'NOTICE' and params:
                    if params[-1].startswith(AUTH_FAILURES):
                        raise _AuthFailed()
                    if tags.get('msg-id', '').startswith('msg_'):   # a message of ours was refused
                        self.send_error = params[-1][:200]
                    if tags.get('msg-id', '').startswith(('msg_channel', 'msg_banned')):
                        self._set(stop, error=params[-1][:200])
                elif command in ('ROOMSTATE', '366') or (command == 'JOIN' and nick == login):
                    if not session['joined']:
                        session['joined'] = True
                        self._set(stop, joined=True, error=None)
                elif command == 'PRIVMSG' and len(params) >= 2 and params[0].lower() == '#' + channel:
                    try:
                        self.on_message(to_message(tags, nick, params[1], time.time()))
                    except Exception as e:   # one failed color change must not drop the chat
                        self._set(stop, error='could not apply a command (%s)' % type(e).__name__)


class _AuthFailed(Exception):
    pass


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
