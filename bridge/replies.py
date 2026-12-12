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
REFUSALS_PER_WINDOW = 3   # different refusals one viewer can be told within reply_refusal_cooldown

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
REDEMPTION_USAGE = "type [tunic] <color> in the reward's text box, e.g. red or zora blue"
BITS_USAGE = 'put [tunic] <color> in your cheer message, e.g. red or zora blue'
BAD_COLOR_PLAIN = "that's not a color (use #rgb or #rrggbb)"   # nothing of the value is safe to echo
SET_TEXT = '{tunic} set to #{color}'
RESET_TEXT = "tunics are back to the game's colors"
# a command sent during a hype train rainbow, by hype_train_during
HELD_TEXTS = {'after': '{tunic} will be set to #{color} after the hype train',
              'ignore': 'hype train rainbow is on, no color changes until it ends'}
HELD_RESET = {'after': "tunics will go back to the game's colors after the hype train",
              'ignore': HELD_TEXTS['ignore']}


def safe_value(text):
    """The viewer's offending value, cut down to what can't ping, link or run a command."""
    kept = re.sub(r'[^A-Za-z0-9#_-]', '', str(text)).lstrip('-_')
    return kept if len(kept) <= VALUE_LIMIT else kept[:VALUE_LIMIT] + '...'


def safe_name(message):
    return re.sub(r'\W', '', message.display_name)[:25] or re.sub(r'\W', '', message.user)[:25]


def compose(action, message, config, held=None):
    """The reply to this command's Action, or None if the settings say to stay quiet.
    `held`: hype_train_during, when the command was held back by a hype train."""
    if action.kind in ('set', 'reset'):
        if not config.reply_on_success:
            return None
        if action.kind == 'reset':
            body = HELD_RESET[held] if held else RESET_TEXT
        else:
            names = list(action.colors)
            tunic = 'all tunics' if len(names) > 1 else '%s tunic' % names[0].title()
            body = (HELD_TEXTS[held] if held else SET_TEXT).format(tunic=tunic, color=action.colors[names[0]].upper())
    else:
        code = action.code
        if not config.reply_on_errors or code not in config.reply_kinds or code not in TEXTS:
            return None
        detail = dict(action.detail)
        value = safe_value(detail.get('value', ''))
        tunic = detail.get('tunic')
        detail.update(value=value, prefix=config.prefix,
                      tunic='the %s tunic' % tunic.title() if tunic else 'that tunic')
        source = (action.entry or {}).get('source')
        if code == 'usage' and source == 'redemption':
            body = REDEMPTION_USAGE      # they filled in a reward, not a chat command
        elif code == 'usage' and source == 'bits':
            body = BITS_USAGE
        elif code == 'bad_color' and not value:
            body = BAD_COLOR_PLAIN
        else:
            body = TEXTS[code].format(**detail)
    return ('@%s %s' % (safe_name(message), body))[:MESSAGE_LIMIT]


class ReplyGate:
    """Who gets a reply: one in all per SEND_INTERVAL, and per viewer two separate budgets.
    Success: one per `cooldown` seconds. Refusals: within `cooldown` seconds the same one only once, and at
    most REFUSALS_PER_WINDOW different ones, so a viewer still learns of a new mistake."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.successes = {}             # user -> time of their last success reply
        self.refusals = {}              # user -> [(time, what), ...] of their recent refusal replies
        self.last = None
        self.sent = deque(maxlen=20)    # recent reply texts, to know our own if they come back

    def allow(self, user, text, cooldown, refusal=None):
        """`refusal`: what was refused (see refusal_key), or None for a success reply.
        -> None = send it now (and it is counted), else 'viewer limit' or 'send limit'."""
        with self.lock:
            now, user = self.clock(), user.lower()
            if refusal is None:
                held = user in self.successes and now - self.successes[user] < cooldown
            else:
                recent = [r for r in self.refusals.get(user, ()) if now - r[0] < cooldown]
                held = len(recent) >= REFUSALS_PER_WINDOW or any(what == refusal for _, what in recent)
            if held:
                return 'viewer limit'
            if self.last is not None and now - self.last < SEND_INTERVAL:
                return 'send limit'
            if refusal is None:
                self.successes = {u: t for u, t in self.successes.items() if now - t < cooldown}
                self.successes[user] = now
            else:
                self.refusals = {u: r for u, r in self.refusals.items() if now - r[-1][0] < cooldown}
                self.refusals[user] = recent + [(now, refusal)]
            self.last = now
            self.sent.append(text)
            return None

    def is_ours(self, text):
        with self.lock:
            return text in self.sent


def refusal_key(action, text):
    """What makes two refusal replies the same one. A cooldown's seconds count down, so only its kind counts."""
    return action.code if action.code in ('cooldown', 'global_cooldown') else text
