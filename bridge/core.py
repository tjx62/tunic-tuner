"""Applies color requests: writes to the game, then records them in the state."""
import threading

from .state import State


class Core:
    def __init__(self, ra, sail=None, state=None, azahar=None, pj64=None):
        self.ra, self.sail, self.azahar, self.pj64 = ra, sail, azahar, pj64
        self.state = state or State()
        self.lock = threading.Lock()   # keeps the state in the same order as the writes

    def has_target(self, target):
        return (target == 'retroarch' or (target == 'soh' and bool(self.sail))
                or (target == 'azahar' and bool(self.azahar)) or (target == 'pj64' and bool(self.pj64)))

    def apply(self, colors, target='retroarch'):
        """colors: {tunic: 'rrggbb'} from bridge.colors; target: 'retroarch', 'soh' (needs Sail), 'azahar' or 'pj64'.

        Raises oot3d.NotSupported (nothing recorded) when Azahar or RetroArch runs a game that cannot take
        colors, or RetroArch cannot be asked which game it runs."""
        if not self.has_target(target):
            raise ValueError('unknown target: %r' % target)
        if not colors:
            return
        with self.lock:
            if target == 'soh':
                self.sail.set(colors)
            elif target == 'pj64':
                self.pj64.set(colors)
            elif target == 'azahar':
                self.azahar.write_colors(colors)
            else:
                self.ra.write_colors(colors)
            self.state.update(colors, target)

    def restore(self, target='soh'):
        """The game's own colors again: 'soh', 'azahar' or 'pj64' (RetroArch has no way to ask for that)."""
        if target not in ('soh', 'azahar', 'pj64') or not self.has_target(target):
            raise ValueError('restore is for target=soh, azahar or pj64')
        with self.lock:
            {'soh': self.sail, 'azahar': self.azahar, 'pj64': self.pj64}[target].restore()
            self.state.restore(target)
