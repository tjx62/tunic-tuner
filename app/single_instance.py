"""One running app per settings folder.

An OS file lock (released by the system even if the app crashes) says "someone is running"; a second file says
at which URL. The port cannot serve as the lock: on Windows two sockets can share one with SO_REUSEADDR."""
import json, os, time
from pathlib import Path

try:
    import msvcrt

    def _lock(f):
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
except ImportError:
    import fcntl

    def _lock(f):
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


class Instance:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.info = self.folder / 'instance.json'
        self.file = None

    def acquire(self):
        """True if we are now the only instance, False if another one holds the lock."""
        self.folder.mkdir(parents=True, exist_ok=True)
        f = open(self.folder / 'instance.lock', 'a+')
        try:
            _lock(f)
        except OSError:
            f.close()
            return False
        self.file = f
        self._forget()          # left over from a crash
        return True

    def publish(self, url):
        tmp = self.info.with_name(self.info.name + '.tmp')
        tmp.write_text(json.dumps({'url': url}), encoding='utf-8')
        os.replace(tmp, self.info)

    def running_url(self, wait=5.0):
        """The other instance's URL, waiting a moment in case it is still starting. None if it never appears."""
        end = time.monotonic() + wait
        while True:
            try:
                return json.loads(self.info.read_text(encoding='utf-8'))['url']
            except (OSError, ValueError, KeyError, TypeError):
                if time.monotonic() >= end:
                    return None
                time.sleep(0.1)

    def _forget(self):
        try:
            self.info.unlink()
        except OSError:
            pass

    def release(self):
        if self.file:
            self._forget()
            self.file.close()   # closing drops the lock
            self.file = None
