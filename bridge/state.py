"""The colors currently applied, per tunic, and the game they went to. Latest wins."""
import sys, threading, traceback


class State:
    def __init__(self):
        self.lock = threading.RLock()   # held while notifying, so listeners see changes in order
        self.colors = {}                # tunic -> 'rrggbb' (lower case); absent = not set by us
        self.target = None              # 'retroarch' | 'soh' | 'azahar' | 'pj64' | None
        self.listeners = []

    def snapshot(self):
        with self.lock:
            return {'target': self.target, 'colors': dict(self.colors)}

    def subscribe(self, listener):
        """listener(snapshot) runs after every change, on the changing thread: keep it quick.

        Returns a function that unsubscribes."""
        with self.lock:
            self.listeners.append(listener)

        def unsubscribe():
            with self.lock:
                if listener in self.listeners:
                    self.listeners.remove(listener)
        return unsubscribe

    def update(self, colors, target):
        with self.lock:
            new = dict(self.colors, **{k: v.lower() for k, v in colors.items()})
            self._set(new, target)

    def restore(self, target):
        """`target` went back to its own colors. Colors that went to another game stay."""
        with self.lock:
            if self.target == target:
                self._set({}, target)

    def _set(self, colors, target):
        if colors == self.colors and target == self.target:
            return
        self.colors, self.target = colors, target
        for listener in list(self.listeners):
            try:
                listener(self.snapshot())
            except Exception:   # a broken listener must not fail the color request
                traceback.print_exc(file=sys.stderr)
