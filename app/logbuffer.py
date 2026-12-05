"""The last few bridge/app log lines, in memory, for the settings page. Thread safe."""
import threading, time
from collections import deque


class LogBuffer:
    def __init__(self, size=200, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.entries = deque(maxlen=size)   # (when, key, text)

    def add(self, text, key=None):
        """A line with the same `key` as the last one, less than a second after it, replaces it
        (dragging the picker's color wheel sends many requests a second)."""
        now = self.clock()
        with self.lock:
            if key and self.entries and self.entries[-1][1] == key and now - self.entries[-1][0] < 1:
                self.entries.pop()
            self.entries.append((now, key, str(text)))

    def lines(self):
        """Oldest first: [{'time': 'HH:MM:SS', 'text': ...}]."""
        with self.lock:
            entries = list(self.entries)
        return [{'time': time.strftime('%H:%M:%S', time.localtime(t)), 'text': text} for t, _, text in entries]
