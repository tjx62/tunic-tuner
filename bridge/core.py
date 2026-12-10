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

        Raises oot3d.NotSupported (nothing recorded) when the game cannot take colors yet."""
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
        if target != 'soh' or not self.sail:
            raise ValueError('restore is for target=soh')
        with self.lock:
            self.sail.restore()
            self.state.restore(target)
