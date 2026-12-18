"""Twitch chat, channel point rewards, bits cheers and StreamElements tips -> rules -> game: what the command line, the HTTP API and the app share."""
import json, os, sys, threading, time

from .hype_train import HypeTrain
from .chat_rules import ChatRules, Config, ConfigError, Message
from .n64_versions import ORIGINAL_COLORS
from .replies import ReplyGate, compose, refusal_key
from .stream_tips import StreamElementsTips, TipTokenStore
from .twitch_auth import (BITS_SCOPE, CLIENT_ID, REDEMPTIONS_SCOPE, AuthError, TokenStore, TwitchAuth,
                          default_config_dir, write_private_json)
from .twitch_chat import TwitchChat
from .twitch_eventsub import (CHEER, HYPE_BEGIN, HYPE_END, HYPE_TRAIN, HYPE_VERSION, NEEDS, REDEMPTION,
                              TwitchEventSub)

SIGN_IN_AGAIN = 'Sign in again to let the bridge reply in chat'
# The game's own tunic colors: RetroArch has no "restore", so reset writes these.
VANILLA = ORIGINAL_COLORS
ANONYMOUS = 'anonymous'   # every anonymous cheer counts as this one viewer, and gets no reply


def subscriptions(config):
    """What to ask EventSub for: only what the settings turn on."""
    wanted = [(kind, '1', {}) for kind, on in ((REDEMPTION, config.redemptions_enabled), (CHEER, config.bits_enabled))
              if on]
    if config.hype_train_enabled:
        wanted += [(kind, HYPE_VERSION, {}) for kind in HYPE_TRAIN]
    return wanted


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _text(value):
    return value[:40] if isinstance(value, str) else None


class TwitchService:
    """Chat settings live in <config_dir>/chat.json, the sign-in in <config_dir>/twitch_token.json, the
    StreamElements token in <config_dir>/streamelements_token.json."""

    def __init__(self, core, config_dir=None, client_id=CLIENT_ID, channel=None, auth=None, chat=None, clock=time.monotonic,
                 events=None, tips=None):
        self.core = core
        config_dir = config_dir or default_config_dir()
        self.config_path = os.path.join(config_dir, 'chat.json')
        self.auth = auth or TwitchAuth(TokenStore(os.path.join(config_dir, 'twitch_token.json')), client_id)
        self.rules = ChatRules(self._load_config())
        self.config_lock = threading.Lock()
        self.chat = chat or TwitchChat(self.auth, self.handle, channel)
        self.hype = self._no_hype_train()
        self.hype_ctl = HypeTrain(core, lambda: self.rules.config, self.live_target, self._run, VANILLA)
        self.on_hype_train = None   # replaceable: called with the hype_train state dict on every change
        self.events = events or TwitchEventSub(self.auth, self.handle_event, subscriptions(self.rules.config),
                                               on_lost=self.events_lost)
        self.tips = tips or StreamElementsTips(TipTokenStore(os.path.join(config_dir, 'streamelements_token.json')),
                                               self.handle_tip)
        self.link_lock = threading.RLock()   # chat, events and tips start and stop together
        self.gate = ReplyGate(clock)
        self.auth.on_login = self._signed_in_again

    @staticmethod
    def _no_hype_train():
        return {'active': False, 'level': None, 'progress': None, 'goal': None, 'total': None,
                'started_at': None, 'expires_at': None, 'type': None}

    def hype_train(self, kind, event):
        """A hype train begin, progress or end event: records a small validated state and tells on_hype_train."""
        if kind not in HYPE_TRAIN or not self.rules.config.hype_train_enabled or not isinstance(event, dict):
            return None
        state = dict(self.hype, active=kind != HYPE_END)
        for key in ('level', 'progress', 'goal', 'total'):
            if key in event or kind == HYPE_BEGIN:
                state[key] = _count(event.get(key))
        state['started_at'] = _text(event.get('started_at')) or state['started_at']
        state['expires_at'] = _text(event.get('expires_at')) if kind != HYPE_END else None
        state['type'] = _text(event.get('type')) or state['type']
        if kind == HYPE_END:
            state['progress'] = state['goal'] = None
        self.hype = state
        self._tell_hype_train()
        return dict(state)

    def events_lost(self):
        """The EventSub session ended (lost, given up or disconnected): no hype train can be followed any more."""
        was = self.hype['active']
        self.hype = self._no_hype_train()
        if was:
            self._tell_hype_train()

    def hype_test(self):
        """Starts (or restarts) a short test rainbow without Twitch. -> None, or why it could not start."""
        return self.hype_ctl.start_test()

    def _tell_hype_train(self):
        try:
            self.hype_ctl.on_state(dict(self.hype))
        except Exception as e:
            print('hype train rainbow failed (%s)' % type(e).__name__, file=sys.stderr)
        if self.on_hype_train:
            try:
                self.on_hype_train(dict(self.hype))
            except Exception as e:   # a failing hook must not drop the EventSub connection
                print('hype train hook failed (%s)' % type(e).__name__, file=sys.stderr)

    def _signed_in_again(self):
        """A new sign-in while chat is being read: reconnect, so the connection gets its permissions."""
        with self.link_lock:
            if self.chat.status()['running']:
                self.disconnect()
                self.connect()

    def _sync_events(self):
        """Channel points, bits and tips are listened to while chat is, if the settings and the sign-ins allow."""
        with self.link_lock:
            if self.chat.status()['running'] and self.rules.config.tips_enabled:
                self.tips.connect()
            else:
                self.tips.disconnect()
            wanted = subscriptions(self.rules.config)
            self.events.want(wanted)
            if self.chat.status()['running'] and any(self.auth.has_scope(NEEDS[kind][0]) for kind, _, _ in wanted):
                self.events.connect()
            else:
                self.events.disconnect()

    def tips_token_changed(self):
        """A StreamElements token was saved: start (or restart) tips if chat is running and tips are on."""
        self._sync_events()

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
        self.hype_ctl.sync(dict(self.hype))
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

    def handle_event(self, kind, event):
        """One EventSub notification. A redemption of a listed reward or a cheer is a command; anything else is
        ignored."""
        if kind == CHEER:
            return self._cheer(event)
        if kind in HYPE_TRAIN:
            return self.hype_train(kind, event)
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

    def _cheer(self, event):
        """One channel.cheer event. An anonymous one has no user."""
        bits = event.get('bits')
        if not self.rules.config.bits_enabled or type(bits) is not int or bits < 1:
            return None
        anonymous = event.get('is_anonymous') is True
        if anonymous:
            login, name, user_id = ANONYMOUS, ANONYMOUS, ''
        else:
            login = event.get('user_login')
            if not isinstance(login, str) or not login:
                return None
            name, user_id = str(event.get('user_name') or login), str(event.get('user_id') or '')
        typed = event.get('message')
        message = Message(user=login.lower(), display_name=name,
                          is_broadcaster=bool(user_id) and user_id == event.get('broadcaster_user_id'),
                          text=typed if isinstance(typed, str) else '', timestamp=time.time(), user_id=user_id,
                          is_anonymous=anonymous)
        return self.handle(message, bits=bits)

    def handle_tip(self, tip):
        """One paid StreamElements tip (stream_tips.Tip)."""
        if not self.rules.config.tips_enabled:
            return None
        name = tip.name or ANONYMOUS
        # the name is whatever the tipper typed, so it never makes them a mod or the broadcaster
        message = Message(user=name.lower(), display_name=name, text=tip.message, timestamp=time.time(),
                          is_anonymous=not tip.name)
        return self.handle(message, tip=(tip.amount, tip.currency))

    def _heard_as_cheer(self):
        """Will EventSub report the cheers of the chat being read?"""
        events = self.events.status()
        return (events['connected'] and self.chat.status()['channel'] == (self.auth.login_name() or '').lower()
                and any(s['type'] == CHEER and s['status'] == 'enabled' for s in events['subscriptions']))

    def handle(self, message, reward=None, bits=None, tip=None):
        """One chat message, with `reward` one redemption, with `bits` one cheer, or with `tip` one tip: the rules
        decide, an accepted command goes to the game."""
        # a cheer is also a chat message: leave it to the cheer event, or it is handled (and answered) twice
        if message.bits and self.rules.config.bits_enabled and self._heard_as_cheer():
            return None
        found = []

        def unavailable():
            found.append(self.live_target())
            return None if found[0] else 'no game is connected'

        action = self.rules.handle(message, unavailable=unavailable, reward=reward, bits=bits, tip=tip)
        held = None
        if action.kind in ('set', 'reset'):
            held = self.hype_ctl.defer(action, found[0])   # a hype train rainbow holds the game
            if not held:
                self._run(action, found[0])
        self.reply(message, action, held)
        return action

    def _run(self, action, target):
        """Writes an accepted command to the game."""
        if action.kind == 'set':
            self.core.apply(action.colors, target)
        elif target in ('soh', 'azahar', 'pj64'):
            self.core.restore(target)
        else:
            self.core.apply(dict(VANILLA), target)

    def reply(self, message, action, held=None):
        """Answers in chat, if the settings, the sign-in and the send limits allow, and logs what happened."""
        if action.entry is not None:
            self.rules.note_reply(action, self._reply(message, action, held))

    def _reply(self, message, action, held=None):
        """-> 'sent', 'skipped: ...' or 'failed: send error'."""
        config = self.rules.config
        source = action.entry['source']
        if source == 'tip':
            return 'skipped: tip'   # the tipper's name need not be a Twitch account: "@name" could ping someone else
        if message.is_anonymous:
            return 'skipped: anonymous'   # nobody to answer, and "@anonymous" may be someone
        # the bridge posts as the signed-in account: skip only its own replies, so the streamer is answered too
        if message.user == (self.auth.login_name() or '').lower() and self.gate.is_ours(message.text):
            return 'skipped: own reply'
        text = compose(action, message, config, held)
        if not text:
            return 'skipped: off'
        if not self.chat.can_post():
            return 'skipped: cannot post'
        # redemptions and cheers are always the signed-in account's own: don't answer them in someone else's chat
        if (source != 'chat'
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
                'bits_enabled': self.rules.config.bits_enabled,
                'tips_enabled': self.rules.config.tips_enabled, 'tips': self.tips.status(),
                'hype_train_enabled': self.rules.config.hype_train_enabled, 'hype_train': dict(self.hype), 'hype_rainbow': self.hype_ctl.status(),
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
            self.tips.disconnect()
