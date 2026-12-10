"""Twitch chat and channel point rewards -> rules -> game: what the command line, the HTTP API and the app share."""
import json, os, sys, threading, time

from .chat_rules import ChatRules, Config, ConfigError, Message
from .replies import ReplyGate, compose, refusal_key
from .twitch_auth import (BITS_SCOPE, CLIENT_ID, REDEMPTIONS_SCOPE, AuthError, TokenStore, TwitchAuth,
                          default_config_dir, write_private_json)
from .twitch_chat import TwitchChat
from .twitch_eventsub import REDEMPTION, TwitchEventSub

# The game's own NTSC-U 1.2 tunic colors: RetroArch has no "restore", so reset writes these.
SIGN_IN_AGAIN = 'Sign in again to let the bridge reply in chat'
VANILLA = {'kokiri': '1e691b', 'goron': '641400', 'zora': '003c64'}


class TwitchService:
    """Chat settings live in <config_dir>/chat.json, the sign-in in <config_dir>/twitch_token.json."""

    def __init__(self, core, config_dir=None, client_id=CLIENT_ID, channel=None, auth=None, chat=None, clock=time.monotonic,
                 events=None):
        self.core = core
        config_dir = config_dir or default_config_dir()
        self.config_path = os.path.join(config_dir, 'chat.json')
        self.auth = auth or TwitchAuth(TokenStore(os.path.join(config_dir, 'twitch_token.json')), client_id)
        self.rules = ChatRules(self._load_config())
        self.config_lock = threading.Lock()
        self.chat = chat or TwitchChat(self.auth, self.handle, channel)
        self.events = events or TwitchEventSub(self.auth, self.handle_event, [(REDEMPTION, '1', {})])
        self.link_lock = threading.RLock()   # chat and events start and stop together
        self.gate = ReplyGate(clock)
        self.auth.on_login = self._signed_in_again

    def _signed_in_again(self):
        """A new sign-in while chat is being read: reconnect, so the connection gets its permissions."""
        with self.link_lock:
            if self.chat.status()['running']:
                self.disconnect()
                self.connect()

    def _sync_events(self):
        """Channel points are listened to while chat is, if the settings and the sign-in allow."""
        with self.link_lock:
            if (self.chat.status()['running'] and self.rules.config.redemptions_enabled
                    and self.auth.can_read_redemptions()):
                self.events.connect()
            else:
                self.events.disconnect()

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
        self._sync_events()
        return config

    def live_target(self):
        """The game colors go to now: the last one used if still there, else whichever answers. None = no game."""
        core = self.core
        reachable = {'soh': lambda: bool(core.sail and core.sail.connected()),
                     'retroarch': lambda: core.ra.status() is not None,
                     'azahar': lambda: bool(core.azahar) and core.azahar.game_status()['state'] in ('ready', 'waiting')}
        last = core.state.snapshot()['target']
        for target in sorted(reachable, key=lambda t: t != last):   # stable: soh first when there is no last
            if reachable[target]():
                return target
        return None

    def handle_event(self, kind, event):
        """One EventSub notification. A redemption of a listed reward is a command; anything else is ignored."""
        config, reward, login = self.rules.config, event.get('reward'), event.get('user_login')
        if kind != REDEMPTION or not config.redemptions_enabled or not isinstance(reward, dict):
            return None
        if not config.counts_reward(reward.get('title'), reward.get('id')) or not isinstance(login, str) or not login:
            return None
        user_id, typed = str(event.get('user_id') or ''), event.get('user_input')
        # Twitch doesn't say whether the redeemer is a mod, so only the broadcaster is more than a viewer
        message = Message(user=login.lower(), display_name=str(event.get('user_name') or login),
                          is_broadcaster=bool(user_id) and user_id == event.get('broadcaster_user_id'),
                          text=typed if isinstance(typed, str) else '', timestamp=time.time(), user_id=user_id)
        return self.handle(message, reward=str(reward.get('title') or ''))

    def handle(self, message, reward=None):
        """One chat message, or with `reward` one redemption: the rules decide, an accepted command goes to the
        game."""
        found = []

        def unavailable():
            found.append(self.live_target())
            return None if found[0] else 'no game is connected'

        action = self.rules.handle(message, unavailable=unavailable, reward=reward)
        if action.kind == 'set':
            self.core.apply(action.colors, found[0])
        elif action.kind == 'reset':
            if found[0] in ('soh', 'azahar'):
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
        # redemptions are always the signed-in account's own: don't answer them in someone else's chat
        if (action.entry['source'] == 'redemption'
                and self.chat.status()['channel'] != (self.auth.login_name() or '').lower()):
            return 'skipped: other channel'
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
        missing = [s for s in (REDEMPTIONS_SCOPE, BITS_SCOPE) if not self.auth.has_scope(s)] if signed_in else None
        return {'can_reply': can_reply, 'reply_notice': SIGN_IN_AGAIN if can_reply is False else None,
                'redemptions_enabled': self.rules.config.redemptions_enabled,
                'missing_scopes': missing, 'eventsub': self.events.status(),
                'last_send_error': self.chat.send_error,
                'signed_in': signed_in, 'login': self.auth.login_name(), 'channel': chat['channel'],
                'connected': chat['connected'], 'running': chat['running'],
                'last_error': chat['last_error'] or self.auth.error, 'pending': self.auth.pending()}

    def login(self):
        return self.auth.start_login()

    def logout(self):
        self.disconnect()
        self.auth.logout()

    def connect(self):
        if not self.auth.signed_in():
            raise AuthError('not signed in')
        with self.link_lock:
            self.chat.connect()
            self._sync_events()

    def disconnect(self):
        with self.link_lock:
            self.chat.disconnect()
            self.events.disconnect()
