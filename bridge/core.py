"""Applies color requests: writes to the game, then records them in the state."""
import threading

from .state import State


class Core:
    def __init__(self, ra, sail=None, state=None, azahar=None):
        self.ra, self.sail, self.azahar = ra, sail, azahar
        self.state = state or State()
        self.lock = threading.Lock()   # keeps the state in the same order as the writes

    def has_target(self, target):
        return (target == 'retroarch' or (target == 'soh' and bool(self.sail))
                or (target == 'azahar' and bool(self.azahar)))

    def apply(self, colors, target='retroarch'):
        """colors: {tunic: 'rrggbb'} from bridge.colors; target: 'retroarch', 'soh' (needs Sail) or 'azahar'.

        Raises oot3d.NotSupported (nothing recorded) when Azahar or RetroArch runs a game that cannot take
        colors, or RetroArch cannot be asked which game it runs."""
        if not self.has_target(target):
            raise ValueError('unknown target: %r' % target)
        if not colors:
            return
        with self.lock:
            if target == 'soh':
                self.sail.set(colors)
            elif target == 'azahar':
                self.azahar.write_colors(colors)
            else:
                self.ra.write_colors(colors)
            self.state.update(colors, target)

    def restore(self, target='soh'):
        """The game's own colors again: 'soh' or 'azahar' (RetroArch has no way to ask for that)."""
        if target not in ('soh', 'azahar') or not self.has_target(target):
            raise ValueError('restore is for target=soh or azahar')
        with self.lock:
            (self.sail if target == 'soh' else self.azahar).restore()
            self.state.restore(target)
