"""What the bridge answers in chat, and how often. All reply wording is in this file: edit it here.

Twitch docs, read 2026-12:
  limits  https://dev.twitch.tv/docs/chat/  (an account that is not broadcaster, mod or VIP: 20 messages per 30 s
          and 1 per second per channel; going over gets its messages ignored)
"""
import re, threading, time
from collections import deque

SEND_INTERVAL = 2.0       # seconds between any two replies: at most 16 in 30 s. Extra replies are dropped, not queued.
VALUE_LIMIT = 16          # characters of the viewer's own text that may be echoed
MESSAGE_LIMIT = 480       # Twitch messages are short; keep replies to one line well under the cap

# By Action.code (the refusal kinds of chat_rules.REFUSALS). Every reply starts with "@name ".
TEXTS = {
    'usage': 'try {prefix} [tunic] <color>, e.g. {prefix} red',
    'bad_color': "that's not a color: '{value}' (use #rgb or #rrggbb)",
    'tunic_not_allowed': '{tunic} is not open to chat',
    'color_blocked': 'that color is blocked, pick another',
    'color_too_dark': 'that color is too dark, pick a lighter one',
    'mods_only': 'only mods can do that right now',
    'cooldown': "you're on cooldown, try again in {seconds} s",
    'global_cooldown': 'the tunics just changed, try again in {seconds} s',
    'rate_limit': 'too many color changes right now, try again in a minute',
    'off': 'chat color control is off right now',
    'no_game': 'no game is connected right now',
}
BAD_COLOR_PLAIN = "that's not a color (use #rgb or #rrggbb)"   # nothing of the value is safe to echo
SET_TEXT = '{tunic} set to #{color}'
RESET_TEXT = "tunics are back to the game's colors"


def safe_value(text):
    """The viewer's offending value, cut down to what can't ping, link or run a command."""
    kept = re.sub(r'[^A-Za-z0-9#_-]', '', str(text)).lstrip('-_')
    return kept if len(kept) <= VALUE_LIMIT else kept[:VALUE_LIMIT] + '...'


def safe_name(message):
    return re.sub(r'\W', '', message.display_name)[:25] or re.sub(r'\W', '', message.user)[:25]


def compose(action, message, config):
    """The reply to this command's Action, or None if the settings say to stay quiet."""
    if action.kind in ('set', 'reset'):
        if not config.reply_on_success:
            return None
        if action.kind == 'reset':
            body = RESET_TEXT
        else:
            names = list(action.colors)
            tunic = 'all tunics' if len(names) > 1 else '%s tunic' % names[0].title()
            body = SET_TEXT.format(tunic=tunic, color=action.colors[names[0]].upper())
    else:
        code = action.code
        if not config.reply_on_errors or code not in config.reply_kinds or code not in TEXTS:
            return None
        detail = dict(action.detail)
        value = safe_value(detail.get('value', ''))
        tunic = detail.get('tunic')
        detail.update(value=value, prefix=config.prefix,
                      tunic='the %s tunic' % tunic.title() if tunic else 'that tunic')
        body = BAD_COLOR_PLAIN if code == 'bad_color' and not value else TEXTS[code].format(**detail)
    return ('@%s %s' % (safe_name(message), body))[:MESSAGE_LIMIT]


class ReplyGate:
    """One reply per viewer per `user_cooldown` seconds, and one in all per SEND_INTERVAL."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.users = {}                 # user -> time of their last reply
        self.last = None
        self.sent = deque(maxlen=20)    # recent reply texts, to know our own if they come back

    def allow(self, user, text, user_cooldown):
        """True = send it now (and it is counted)."""
        with self.lock:
            now, user = self.clock(), user.lower()
            if self.last is not None and now - self.last < SEND_INTERVAL:
                return False
            if user in self.users and now - self.users[user] < user_cooldown:
                return False
            self.users = {u: t for u, t in self.users.items() if now - t < user_cooldown}
            self.users[user] = self.last = now
            self.sent.append(text)
            return True

    def is_ours(self, text):
        with self.lock:
            return text in self.sent
