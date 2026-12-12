"""Chat commands -> color requests, with a streamer's rules. Pure logic: no network, the caller applies the Action.

    rules = ChatRules(Config(), clock=time.monotonic)
    action = rules.handle(Message('someuser', 'SomeUser', text='!tunic zora blue'))
    # Action('set', {'zora': '0000ff'}) | Action('reset') | Action('ignored' | 'rejected', reason=...)

Cooldowns and the per-minute limit run on `clock`; Message.timestamp is only recorded in the log.
Only accepted commands start a cooldown. The README lists the commands and rules.

A channel point redemption goes through the same handle(), with the viewer's text as the command's arguments,
so it shares the rules, cooldowns and per-minute limit with chat. So does a bits cheer of at least bits_min:
its message, without the cheermotes, is the arguments (the prefix may be typed too). A tip of at least tips_min
(StreamElements) is the same: its message is the arguments.
"""
import dataclasses, math, re, threading, time
from collections import deque

from .colors import ALL, TUNICS, ColorError, normalize_hex, tunics_for

NAMED_COLORS = {
    'red': 'ff0000', 'crimson': 'dc143c', 'maroon': '800000', 'orange': 'ff8800', 'gold': 'ffd700',
    'yellow': 'ffff00', 'lime': '00ff00', 'green': '008000', 'forest': '228b22', 'olive': '808000',
    'mint': '98ff98', 'teal': '008080', 'cyan': '00ffff', 'aqua': '00ffff', 'sky': '87ceeb',
    'blue': '0000ff', 'navy': '000080', 'indigo': '4b0082', 'purple': '800080', 'violet': '8f00ff',
    'lavender': 'b57edc', 'magenta': 'ff00ff', 'pink': 'ff69b4', 'salmon': 'fa8072', 'coral': 'ff7f50',
    'brown': '8b4513', 'tan': 'd2b48c', 'beige': 'f5f5dc', 'white': 'ffffff', 'silver': 'c0c0c0',
    'gray': '808080', 'grey': '808080', 'black': '000000',
}
RESERVED = ('reset', ALL) + TUNICS   # command words: they can't be color names
MODES = ('same', 'per-tunic')
DURING = ('after', 'ignore')         # what a command sent during a hype train does
# why a command can be refused (Action.code); replies.py has the chat wording for each
REFUSALS = ('usage', 'bad_color', 'tunic_not_allowed', 'color_blocked', 'color_too_dark', 'mods_only',
            'cooldown', 'global_cooldown', 'rate_limit', 'off', 'no_game')
WINDOW = 60.0                        # seconds, for max_per_minute
TEXT_LIMIT = 100                     # characters of chat text kept in the log and in reasons
# Twitch's global cheermotes, lower case: each is cheered as the word + an amount, e.g. Cheer100
CHEERMOTES = frozenset((
    '4head anon bday biblethump bitboss cheer cheerwhal corgo dansgame doodlecheer elegiggle failfish frankerz '
    'heyguys kappa kreygasm mrdestructoid muxy notlikethis party pjsalt pride ripcheer seemsgood shamrock showlove '
    'streamlabs swiftrage trihard uni vohiyo').split())


class ConfigError(ValueError):
    pass


@dataclasses.dataclass
class Config:
    enabled: bool = True
    prefix: str = '!tunic'
    mode: str = 'same'               # a command naming no tunic: 'same' = all three, 'per-tunic' = default_tunic
    default_tunic: str = 'kokiri'
    mods_only: bool = False          # the broadcaster always counts as a mod
    reset_mods_only: bool = True
    user_cooldown: float = 30        # seconds; 0 = off
    global_cooldown: float = 5       # seconds; 0 = off
    max_per_minute: int = 20         # accepted commands in any 60 s; 0 = no limit
    allowed_tunics: list = dataclasses.field(default_factory=lambda: list(TUNICS))
    blocked_colors: list = dataclasses.field(default_factory=list)   # hex or color names
    min_luminance: float = 0         # 0..1; darker colors are refused; 0 = off
    names: dict = dataclasses.field(default_factory=dict)            # extra names: {'name': '#rrggbb'}
    log_size: int = 50
    reply_on_errors: bool = True     # answer in chat when a command is refused
    reply_on_success: bool = False   # and when it worked
    reply_kinds: list = dataclasses.field(default_factory=lambda: list(REFUSALS))   # which refusals get a reply
    reply_user_cooldown: float = 30  # seconds between success replies to one viewer; 0 = only the send limit
    reply_refusal_cooldown: float = 10   # the same for refusal replies, counted apart; 0 = only the send limit
    redemptions_enabled: bool = False    # channel point rewards change colors too
    redemption_rewards: list = dataclasses.field(default_factory=list)   # reward titles or ids; empty = none count
    bits_enabled: bool = False           # bits cheers change colors too
    bits_min: int = 100                  # bits a cheer needs to count
    tips_enabled: bool = False           # StreamElements tips change colors too
    hype_train_enabled: bool = True      # ask Twitch for hype train events (they need the hype train sign-in)
    hype_train_rainbow: bool = True      # a hype train cycles the tunics through a rainbow in the game
    hype_train_speed: float = 0.2        # rainbow cycles per second at level 1 (it speeds up with the level)
    hype_train_offset: float = 0         # degrees of hue between the tunics: 0 = all the same, e.g. 120 = apart
    hype_train_during: str = 'after'     # commands during a train: 'after' = the latest one applies when it ends
    tips_min: float = 5                  # the amount a tip needs to count, in the tip's own currency

    def __post_init__(self):
        """Checks every field and normalizes case and hex, so a bad edit fails here and not in chat."""
        for key in ('enabled', 'mods_only', 'reset_mods_only', 'reply_on_errors', 'reply_on_success',
                    'redemptions_enabled', 'bits_enabled', 'tips_enabled', 'hype_train_enabled', 'hype_train_rainbow'):
            _check(isinstance(getattr(self, key), bool), key, 'true or false')
        for key in ('user_cooldown', 'global_cooldown', 'min_luminance', 'reply_user_cooldown',
                    'reply_refusal_cooldown'):
            v = getattr(self, key)
            _check(type(v) in (int, float) and math.isfinite(v) and v >= 0, key, 'a number, 0 or more')
        for key, low, high in (('hype_train_speed', 0.05, 1.5), ('hype_train_offset', 0, 360)):
            v = getattr(self, key)
            _check(type(v) in (int, float) and math.isfinite(v) and low <= v <= high, key,
                   'a number from %g to %g' % (low, high))
        _check(self.hype_train_during in DURING, 'hype_train_during', ' or '.join(DURING))
        _check(self.min_luminance <= 1, 'min_luminance', 'between 0 and 1')
        for key in ('max_per_minute', 'log_size'):
            v = getattr(self, key)
            _check(type(v) is int and v >= 0, key, 'a whole number, 0 or more')
        _check(self.log_size <= 1000, 'log_size', '1000 or less')
        _check(type(self.bits_min) is int and self.bits_min >= 1, 'bits_min', 'a whole number, 1 or more')
        _check(type(self.tips_min) in (int, float) and math.isfinite(self.tips_min) and self.tips_min > 0,
               'tips_min', 'a number above 0')
        _check(isinstance(self.prefix, str) and len(self.prefix.split()) == 1, 'prefix', 'one word')
        self.prefix = self.prefix.strip().lower()
        _check(self.mode in MODES, 'mode', ' or '.join(MODES))
        _check(self.default_tunic in TUNICS, 'default_tunic', ', '.join(TUNICS))
        _check(isinstance(self.allowed_tunics, (list, tuple)) and all(t in TUNICS for t in self.allowed_tunics),
               'allowed_tunics', 'a list of ' + ', '.join(TUNICS))
        self.allowed_tunics = [t for t in TUNICS if t in self.allowed_tunics]

        _check(isinstance(self.reply_kinds, (list, tuple)) and all(k in REFUSALS for k in self.reply_kinds),
               'reply_kinds', 'a list of ' + ', '.join(REFUSALS))
        self.reply_kinds = [k for k in REFUSALS if k in self.reply_kinds]

        _check(isinstance(self.redemption_rewards, (list, tuple))
               and all(isinstance(r, str) and r.strip() for r in self.redemption_rewards),
               'redemption_rewards', 'a list of reward titles or ids')
        self.redemption_rewards = [r.strip() for r in self.redemption_rewards]

        _check(isinstance(self.names, dict), 'names', 'an object of name: color')
        names = {}
        for name, color in self.names.items():
            _check(isinstance(name, str) and len(name.split()) == 1 and name.strip().lower() not in RESERVED,
                   'names', 'single words other than ' + ', '.join(RESERVED))
            try:
                names[name.strip().lower()] = normalize_hex(color)
            except ColorError as e:
                raise ConfigError('names: %s' % e)
        self.names = names

        _check(isinstance(self.blocked_colors, (list, tuple)), 'blocked_colors', 'a list of colors')
        try:
            self.blocked_colors = [normalize_hex(c, self.color_names()) for c in self.blocked_colors]
        except ColorError as e:
            raise ConfigError('blocked_colors: %s' % e)

    def counts_reward(self, title, reward_id):
        """Is this channel point reward listed, by title or id? Case is ignored."""
        wanted = {r.casefold() for r in self.redemption_rewards}
        return any(isinstance(v, str) and v.strip().casefold() in wanted for v in (title, reward_id))

    def color_names(self):
        """Built-in names plus this config's (which win)."""
        return dict(NAMED_COLORS, **self.names)

    def to_dict(self):
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data):
        """Any subset of the fields; the rest keep their defaults."""
        if not isinstance(data, dict):
            raise ConfigError('expected an object')
        unknown = set(data) - {f.name for f in dataclasses.fields(cls)}
        if unknown:
            raise ConfigError('unknown setting: %s' % ', '.join(sorted(map(str, unknown))))
        return cls(**data)


def strip_cheermotes(text, names=None):
    """A cheer's message without its cheermotes: known ones, and any other word of letters then digits that
    isn't a color (ff0000, f00 and the color names stay)."""
    def is_cheermote(word):
        head = word.rstrip('0123456789')
        if head == word:
            return False
        if head.lower() in CHEERMOTES:
            return True
        if not re.fullmatch(r'[A-Za-z]+[0-9]+', word):
            return False
        try:
            normalize_hex(word, names)
        except ColorError:
            return True
        return False
    return ' '.join(w for w in text.replace('\U000e0000', ' ').split() if not is_cheermote(w))


def _check(ok, key, want):
    if not ok:
        raise ConfigError('%s must be %s' % (key, want))


@dataclasses.dataclass(frozen=True)
class Message:
    user: str                        # login name: what cooldowns are counted by
    display_name: str = ''
    is_mod: bool = False
    is_broadcaster: bool = False
    text: str = ''
    timestamp: float = 0.0
    user_id: str = ''
    id: str = ''                     # Twitch's message id: what a reply threads under
    bits: int = 0                    # a chat message that cheers: how many bits
    is_anonymous: bool = False       # anonymous cheers share a cooldown


@dataclasses.dataclass(frozen=True)
class Action:
    kind: str                        # 'set' | 'reset' | 'ignored' | 'rejected'
    colors: dict = dataclasses.field(default_factory=dict)   # 'set': {tunic: 'rrggbb'}, ready for Core.apply
    reason: str = ''                 # 'ignored' / 'rejected': why, fit to show
    code: str = dataclasses.field(default='', compare=False)       # the refusal kind, one of REFUSALS
    detail: dict = dataclasses.field(default_factory=dict, compare=False)   # for the reply: seconds, value, tunic
    entry: dict = dataclasses.field(default=None, compare=False, repr=False)   # its line in the log


def luminance(color):
    """Perceived brightness of 'rrggbb', 0 (black) to 1 (white)."""
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


class _Refused(Exception):
    def __init__(self, reason, code, **detail):
        super().__init__(reason)
        self.code, self.detail = code, detail


class ChatRules:
    def __init__(self, config=None, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()   # chat feeds messages while the app reads the log and edits the config
        self.user_last = {}            # user -> time of their last accepted command
        self.last = None               # time of the last accepted command
        self.recent = deque()          # times of accepted commands within WINDOW
        self._log = deque()
        self.configure(config or Config())

    def configure(self, config):
        """Swap the rules while running. Cooldowns already started and the log are kept."""
        with self.lock:
            self.config = config
            self._log = deque(self._log, maxlen=config.log_size)

    def log(self):
        """Recent commands, oldest first, as JSON-ready dicts. Ordinary chat is not recorded."""
        with self.lock:
            return [dict(e, colors=dict(e['colors'])) for e in self._log]

    def handle(self, message, unavailable=None, reward=None, bits=None, tip=None):
        """`unavailable()`, asked only for a command while chat is on, returns why it can't be applied now (or None).
        Such a command is ignored and starts no cooldown.
        `reward`: the title of the channel point reward redeemed. message.text is then what the viewer typed
        into it: only the arguments, without the prefix.
        `bits`: the amount cheered. message.text is then the cheer's message, cheermotes and all. Under bits_min it
        is ignored, with no code, so it gets no reply.
        `tip`: (amount, currency) of a tip. message.text is then the tip's message. Under tips_min it is ignored."""
        with self.lock:
            text = message.text
            if bits is not None:
                text = strip_cheermotes(text, self.config.color_names())
            if bits is not None or tip is not None:
                if text.lower().split()[:1] != [self.config.prefix]:   # the prefix is optional here
                    text = ('%s %s' % (self.config.prefix, text)).strip()
            elif reward is not None:
                text = ('%s %s' % (self.config.prefix, text)).strip()
            args = self._args(text)
            if args is None:
                return Action('ignored', reason='not a command')
            if bits is not None and bits < self.config.bits_min:
                action = Action('ignored', reason='below the minimum of %d bits' % self.config.bits_min)
            elif tip is not None and tip[0] < self.config.tips_min:
                action = Action('ignored', reason='below the minimum tip of %g' % self.config.tips_min)
            elif not self.config.enabled:
                action = Action('ignored', reason='chat control is off', code='off')
            elif unavailable and (why := unavailable()):
                action = Action('ignored', reason=why, code='no_game')
            else:
                try:
                    action = self._decide(message, args)
                except _Refused as e:
                    action = Action('rejected', reason=str(e), code=e.code, detail=e.detail)
            entry = {'time': message.timestamp, 'user': message.user,
                     'display_name': message.display_name or message.user,
                     'text': text[:TEXT_LIMIT], 'result': action.kind,
                     'colors': dict(action.colors), 'reason': action.reason,
                     'source': ('tip' if tip is not None else 'bits' if bits is not None
                                else 'chat' if reward is None else 'redemption')}
            if tip is not None:
                entry['amount'], entry['currency'] = tip
            if bits is not None:
                entry['bits'] = bits
            if reward is not None:
                entry['reward'] = reward[:TEXT_LIMIT]
            self._log.append(entry)
            return dataclasses.replace(action, entry=entry)

    def note_reply(self, action, outcome):
        """Records in the command's log entry what became of its chat reply."""
        with self.lock:
            if action.entry is not None:
                action.entry['reply'] = outcome

    def _args(self, text):
        """The words after the prefix, or None if this isn't our command."""
        # some chat extensions append the invisible U+E0000 to get repeated messages through
        words = text.replace('\U000e0000', ' ').split()
        if not words or words[0].lower() != self.config.prefix:
            return None
        return words[1:]

    def _decide(self, message, args):
        cfg = self.config
        mod = message.is_mod or message.is_broadcaster
        viewer = None if message.is_anonymous else message.user.lower()
        if cfg.mods_only and not mod:
            raise _Refused('only mods can change colors right now', 'mods_only')
        usage = 'use %s [tunic] <color>' % cfg.prefix
        if not args:
            raise _Refused(usage, 'usage')

        if args[0].lower() == 'reset':
            if len(args) > 1:
                raise _Refused('use %s reset on its own' % cfg.prefix, 'usage')
            if cfg.reset_mods_only and not mod:
                raise _Refused('only mods can reset', 'mods_only')
            if not mod:              # a mod's reset is the undo button: no cooldown or limit holds it back
                self._take_turn(viewer)
            return Action('reset')

        named = args[0].lower() if args[0].lower() in TUNICS + (ALL,) else None
        rest = args[1:] if named else args
        if len(rest) != 1:
            raise _Refused(usage, 'usage')
        tunics = self._tunics(named)
        try:
            color = normalize_hex(rest[0][:TEXT_LIMIT], cfg.color_names())
        except ColorError as e:
            raise _Refused(str(e), 'bad_color', value=rest[0][:TEXT_LIMIT])
        if color in cfg.blocked_colors:
            raise _Refused('that color is blocked', 'color_blocked')
        if luminance(color) < cfg.min_luminance:
            raise _Refused('that color is too dark', 'color_too_dark')
        self._take_turn(viewer)
        return Action('set', {t: color for t in tunics})

    def _tunics(self, named):
        """`named`: a tunic, 'all', or None when the command didn't say."""
        cfg = self.config
        if named is None:
            named = ALL if cfg.mode == 'same' else cfg.default_tunic
        tunics = tuple(t for t in tunics_for(named) if t in cfg.allowed_tunics)
        if not tunics:
            raise _Refused('the %s tunic is not open to chat' % named if named != ALL else 'no tunic is open to chat',
                           'tunic_not_allowed', tunic=named if named != ALL else None)
        return tunics

    def _take_turn(self, user):
        """Applies the cooldowns and the per-minute limit, and records the command if it passes."""
        cfg, now = self.config, self.clock()
        for since, cooldown, what, code in ((self.user_last.get(user), cfg.user_cooldown, 'your cooldown', 'cooldown'),
                                            (self.last, cfg.global_cooldown, 'cooldown', 'global_cooldown')):
            if since is not None and now - since < cooldown:
                seconds = math.ceil(cooldown - (now - since))
                raise _Refused('%s: wait %d s' % (what, seconds), code, seconds=seconds)
        while self.recent and now - self.recent[0] >= WINDOW:
            self.recent.popleft()
        if cfg.max_per_minute and len(self.recent) >= cfg.max_per_minute:
            raise _Refused('too many color changes this minute', 'rate_limit')
        self.user_last = {u: t for u, t in self.user_last.items() if now - t < cfg.user_cooldown}
        self.user_last[user] = self.last = now
        self.recent.append(now)
