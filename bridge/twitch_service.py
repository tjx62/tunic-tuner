"""Twitch chat -> rules -> game: what the command line, the HTTP API and the app share."""
import json, os, sys, threading, time

from .chat_rules import ChatRules, Config, ConfigError
from .n64_versions import ORIGINAL_COLORS
from .replies import ReplyGate, compose, refusal_key
from .twitch_auth import CLIENT_ID, AuthError, TokenStore, TwitchAuth, default_config_dir, write_private_json
from .twitch_chat import TwitchChat

SIGN_IN_AGAIN = 'Sign in again to let the bridge reply in chat'
# The game's own tunic colors: RetroArch has no "restore", so reset writes these.
VANILLA = ORIGINAL_COLORS


class TwitchService:
    """Chat settings live in <config_dir>/chat.json, the sign-in in <config_dir>/twitch_token.json."""

    def __init__(self, core, config_dir=None, client_id=CLIENT_ID, channel=None, auth=None, chat=None, clock=time.monotonic):
        self.core = core
        config_dir = config_dir or default_config_dir()
        self.config_path = os.path.join(config_dir, 'chat.json')
        self.auth = auth or TwitchAuth(TokenStore(os.path.join(config_dir, 'twitch_token.json')), client_id)
        self.rules = ChatRules(self._load_config())
        self.config_lock = threading.Lock()
        self.chat = chat or TwitchChat(self.auth, self.handle, channel)
        self.gate = ReplyGate(clock)
        self.auth.on_login = self._signed_in_again

    def _signed_in_again(self):
        """A new sign-in while chat is being read: reconnect, so the connection gets its permissions."""
        if self.chat.status()['running']:
            self.chat.disconnect()
            self.chat.connect()

    def _load_config(self):
        try:
            with open(self.config_path, encoding='utf-8') as f:
                return Config.from_dict(json.load(f))
        except FileNotFoundError:
            return Config()
        except (OSError, ValueError, TypeError, OverflowError) as e:
            # the streamer's limits are unknown, so don't let chat in on the (looser) defaults
            print('Chat settings %s are unreadable (%s): chat control is off' % (self.config_path, e),
                  file=sys.stderr)
            return Config(enabled=False)

    def set_config(self, data):
        """Replaces the rules (left-out settings take their defaults). Raises ConfigError / OSError."""
        try:
            config = Config.from_dict(data)
        except ConfigError:
            raise
        except (ValueError, TypeError, OverflowError):
            raise ConfigError('bad setting value')
        with self.config_lock:
            write_private_json(self.config_path, config.to_dict())
            self.rules.configure(config)
        return config

    def live_target(self):
        """The game colors go to now: the last one used if still there, else whichever answers. None = no game."""
        core = self.core
        reachable = {'soh': lambda: bool(core.sail and core.sail.connected()),
                     'retroarch': lambda: core.ra.status() is not None and core.ra.game_status().state == 'ready',
                     'azahar': lambda: bool(core.azahar) and core.azahar.game_status()['state'] in ('ready', 'waiting'),
                     'pj64': lambda: bool(core.pj64 and core.pj64.connected())}
        last = core.state.snapshot()['target']
        for target in sorted(reachable, key=lambda t: t != last):   # stable: soh first when there is no last
            if reachable[target]():
                return target
        return None

    def handle(self, message):
        """One chat message: the rules decide, an accepted command goes to the game."""
        found = []

        def unavailable():
            found.append(self.live_target())
            return None if found[0] else 'no game is connected'

        action = self.rules.handle(message, unavailable=unavailable)
        if action.kind == 'set':
            self.core.apply(action.colors, found[0])
        elif action.kind == 'reset':
            if found[0] in ('soh', 'azahar', 'pj64'):
                self.core.restore(found[0])
            else:
                self.core.apply(dict(VANILLA), found[0])
        self.reply(message, action)
        return action

    def reply(self, message, action):
        """Answers in chat, if the settings, the sign-in and the send limits allow, and logs what happened."""
        self.rules.note_reply(action, self._reply(message, action))

    def _reply(self, message, action):
        """-> 'sent', 'skipped: ...' or 'failed: send error'."""
        config = self.rules.config
        # the bridge posts as the signed-in account: skip only its own replies, so the streamer is answered too
        if message.user == (self.auth.login_name() or '').lower() and self.gate.is_ours(message.text):
            return 'skipped: own reply'
        text = compose(action, message, config)
        if not text:
            return 'skipped: off'
        if not self.chat.can_post():
            return 'skipped: cannot post'
        if action.kind in ('set', 'reset'):
            held = self.gate.allow(message.user, text, config.reply_user_cooldown)
        else:
            held = self.gate.allow(message.user, text, config.reply_refusal_cooldown, refusal_key(action, text))
        if held:
            return 'skipped: ' + held
        return 'sent' if self.chat.say(text, message.id) else 'failed: send error'

    def status(self):
        chat = self.chat.status()
        signed_in = self.auth.signed_in()
        can_reply = self.auth.can_post() if signed_in else None
        return {'can_reply': can_reply, 'reply_notice': SIGN_IN_AGAIN if can_reply is False else None,
                'last_send_error': self.chat.send_error,
                'signed_in': signed_in, 'login': self.auth.login_name(), 'channel': chat['channel'],
                'connected': chat['connected'], 'running': chat['running'],
                'last_error': chat['last_error'] or self.auth.error, 'pending': self.auth.pending()}

    def login(self):
        return self.auth.start_login()

    def logout(self):
        self.chat.disconnect()
        self.auth.logout()

    def connect(self):
        if not self.auth.signed_in():
            raise AuthError('not signed in')
        self.chat.connect()

    def disconnect(self):
        self.chat.disconnect()
