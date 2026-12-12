"""Rainbow tunics while a Twitch hype train runs.

While a train is active a thread cycles the hue and writes the three tunic colors through Core.apply to the
game that is connected (RetroArch, Sail/SoH or Azahar), at most MAX_WRITES_PER_SECOND times a second (the loop
wakes WRITE_HZ times a second and the next write only starts after the previous one returned, so a slow game
is never flooded). When the train ends, the EventSub session is lost or the setting is turned off, the colors
from before the train come back; then the latest command that chat, channel points, bits or a tip sent during
the train is applied (config.hype_train_during = 'after') or dropped ('ignore').

Ship of Harkinian: SoH's cosmetics editor has its own rainbow (CosmeticsEditor.cpp: the option's
`rainbowCvar`, e.g. gCosmetics.Link.KokiriTunic.Rainbow, run by CosmeticsUpdateTick). The Sail protocol
(outputs.py) sends arbitrary `set <cvar> <value>` commands, so it could be switched on. It is not used here:
SoH's rainbow has one global speed (gCosmetics.RainbowSpeed), a per-option offset it chooses itself (the
picker's offset setting could not be honored), no way to follow the train level, and it overwrites the
option's Value, so leaving it would need the old colors written back anyway. Streaming colors through the
same path as every other game gives the same result everywhere and restores through Sail's existing
restore(). Sail already coalesces and throttles to one send per 50 ms.
"""
import colorsys, threading, time

from .colors import TUNICS

WRITE_HZ = 12                       # how often the loop wakes
MAX_WRITES_PER_SECOND = 15          # hard cap for the writes to the game
TARGET_RETRY = 1.0                  # seconds between looks for a game when none was connected
TEST_SECONDS = 20.0
MAX_BOOST = 4.0                     # level steps that still speed the rainbow up
BOOST_PER_STEP = 0.25               # +25% speed per level step: at most 2x


def hue_colors(hue, offset=0.0):
    """Hue in degrees -> {tunic: 'rrggbb'}; the goron and zora tunics are `offset` and 2*offset degrees further on."""
    colors = {}
    for i, tunic in enumerate(TUNICS):
        r, g, b = colorsys.hsv_to_rgb(((hue + i * offset) % 360) / 360.0, 1.0, 1.0)
        colors[tunic] = '%02x%02x%02x' % (round(r * 255), round(g * 255), round(b * 255))
    return colors


def speed_factor(level, progress=None, goal=None):
    """1 at level 1 or unknown, up to 1 + MAX_BOOST * BOOST_PER_STEP; the progress to the next level counts."""
    if not isinstance(level, int) or level < 1:
        return 1.0
    steps = level - 1
    if isinstance(progress, int) and isinstance(goal, int) and goal > 0:
        steps += min(max(progress / goal, 0.0), 1.0)
    return 1.0 + min(steps, MAX_BOOST) * BOOST_PER_STEP


class HypeTrain:
    """config(): the current chat_rules.Config. target(): the game now ('retroarch'|'soh'|'azahar'|'pj64') or None.
    run(action, target): applies a chat Action to the game. vanilla: the game's own colors, for RetroArch."""

    def __init__(self, core, config, target, run, vanilla, clock=time.monotonic, sleep=time.sleep, threaded=True):
        self.core, self.config, self.find_target, self.run = core, config, target, run
        self.vanilla, self.clock, self.sleep, self.threaded = vanilla, clock, sleep, threaded
        self.lock = threading.Lock()
        self._reset()

    def _reset(self):
        self.active = self.ending = self.test = False
        self.level = self.progress = self.goal = None
        self.target = None            # the game being written to
        self.written = None           # the game the last write went to
        self.before = None             # state snapshot taken when the train began
        self.queued = None             # (Action, target): the latest command held back
        self.phase = 0.0               # cycles done
        self.hue, self.colors, self.speed = 0.0, {}, 0.0
        self.last_tick = self.last_write = self.last_look = self.test_until = None
        self.error = None
        self.stop = threading.Event()
        self.thread = None

    # -- events ---------------------------------------------------------------------------------------------------

    def on_state(self, state):
        """TwitchService's hype train state, after every change."""
        if not self._wanted():
            return self.end() if self.active else None
        if state.get('active'):
            self.begin(state.get('level'), state.get('progress'), state.get('goal'))
        elif self.active and not self.test:
            self.end()

    def sync(self, state):
        """The settings changed: stop when the rainbow was turned off, start when a train is on and it was turned on."""
        if not self._wanted():
            return self.end() if self.active else None
        if state.get('active') and not self.active:
            self.begin(state.get('level'), state.get('progress'), state.get('goal'))

    def _wanted(self):
        return self.config().hype_train_rainbow

    def begin(self, level, progress, goal, test=False):
        with self.lock:
            if self.ending:
                return False
            if self.test and not test:
                self.test, self.test_until = False, None   # a real train takes the test over
            elif self.active and test:
                self.test_until = self.clock() + TEST_SECONDS   # restart the test
                return True
            self.level, self.progress, self.goal = level, progress, goal
            if self.active:
                return True
            self._reset()
            self.active, self.test = True, test
            self.level, self.progress, self.goal = level, progress, goal
            self.before = self.core.state.snapshot()
            if test:
                self.test_until = self.clock() + TEST_SECONDS
            if self.threaded:
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()
            return True

    def start_test(self):
        """-> None when started (or restarted), else why not."""
        if not self.config().hype_train_rainbow:
            return 'the hype train rainbow is off'
        if self.active and not self.test:
            return 'a hype train is running'
        if not self.active and not self.find_target():
            return 'no game is connected'
        self.begin(1, 0, 1, test=True)
        return None

    def defer(self, action, target):
        """A command that arrived while a train runs. -> None to apply it now, else the setting that held it."""
        with self.lock:
            if not self.active:
                return None
            mode = self.config().hype_train_during
            if mode == 'after':
                self.queued = (action, target)
            return mode

    def end(self):
        """Stops the rainbow, puts the colors from before back, then applies the held command."""
        with self.lock:
            if not self.active or self.ending:
                return
            self.ending = True
            self.stop.set()
            thread = self.thread
        if thread and thread is not threading.current_thread():
            thread.join(2)
        try:
            self._restore()
        except Exception as e:
            self.error = type(e).__name__
        with self.lock:
            queued = self.queued
            try:
                if queued and self.config().hype_train_during == 'after':
                    self.run(*queued)
            except Exception as e:
                self.error = type(e).__name__
            finally:
                self._reset()

    def _restore(self):
        target, before = self.written, self.before or {'target': None, 'colors': {}}
        if target is None:
            return   # nothing was written
        had = before['colors'] if before['target'] == target else {}
        if target in ('soh', 'azahar', 'pj64'):
            self.core.restore(target)
            if had:
                self.core.apply(had, target)
        else:
            self.core.apply(dict(self.vanilla, **had), target)

    # -- the loop -------------------------------------------------------------------------------------------------

    def _loop(self):
        while not self.stop.is_set():
            self.tick()
            if self.stop.is_set():
                break
            self.sleep(1.0 / WRITE_HZ)

    def tick(self):
        """One step: moves the hue on and writes it, unless a write was made less than 1/15 s ago."""
        with self.lock:
            if not self.active or self.ending:
                return
            now, cfg = self.clock(), self.config()
            expired = self.test and self.test_until is not None and now >= self.test_until
            if not expired:
                level, progress, goal = self.level, self.progress, self.goal
                if self.test:   # the test ramps the level up so the speed-up can be seen
                    level, progress, goal = 1 + int(MAX_BOOST * max(0.0, 1 - (self.test_until - now) / TEST_SECONDS)), None, None
                self.speed = cfg.hype_train_speed * speed_factor(level, progress, goal)
                if self.last_tick is not None:
                    self.phase += self.speed * (now - self.last_tick)
                self.last_tick = now
                self.hue = (self.phase % 1.0) * 360
                self.colors = hue_colors(self.hue, cfg.hype_train_offset)
            target, colors = self.target, dict(self.colors)
            looking = target is None and (self.last_look is None or now - self.last_look >= TARGET_RETRY)
            if looking:
                self.last_look = now
        if expired:
            return self.end()
        if looking:   # asking which game answers takes a network round trip: not under the lock
            target = self.find_target()
            with self.lock:
                if self.active and not self.ending:
                    self.target = target
        with self.lock:
            if not target or self.ending or (self.last_write is not None
                                             and now - self.last_write < 1.0 / MAX_WRITES_PER_SECOND):
                return
        try:
            self.core.apply(colors, target)
            self.error = None
        except Exception as e:   # a game that went away or can't take colors must not kill the loop
            self.error = type(e).__name__
            with self.lock:
                self.target = None
            return
        with self.lock:
            self.last_write, self.written = now, target

    def status(self):
        with self.lock:
            return {'running': self.active and not self.ending, 'test': self.test, 'level': self.level,
                    'hue': round(self.hue, 1), 'speed': round(self.speed, 3), 'target': self.target,
                    'colors': {t: '#' + c for t, c in self.colors.items()} if self.active else {},
                    'queued': bool(self.queued), 'error': self.error}
