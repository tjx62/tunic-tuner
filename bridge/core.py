"""Applies color requests: writes to the game, then records them in the state."""
import threading

from .state import State


class Core:
    def __init__(self, ra, sail=None, state=None):
        self.ra, self.sail = ra, sail
        self.state = state or State()
        self.lock = threading.Lock()   # keeps the state in the same order as the writes

    def apply(self, colors, target='retroarch'):
        """colors: {tunic: 'rrggbb'} from bridge.colors; target: 'retroarch' or 'soh' (needs Sail)."""
        if target not in ('retroarch', 'soh') or (target == 'soh' and not self.sail):
            raise ValueError('unknown target: %r' % target)
        if not colors:
            return
        with self.lock:
            if target == 'soh':
                self.sail.set(colors)
            else:
                self.ra.write_colors(colors)
            self.state.update(colors, target)

    def restore(self, target='soh'):
        if target != 'soh' or not self.sail:
            raise ValueError('restore is for target=soh')
        with self.lock:
            self.sail.restore()
            self.state.restore(target)
