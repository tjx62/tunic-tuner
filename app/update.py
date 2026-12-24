"""Is there a newer release on GitHub? Standard library only; every failure is silent."""
import json, re, threading, urllib.request

from app.version import VERSION

REPO = 'tunic-tuner/tunic-tuner'
API = 'https://api.github.com/repos/%s/releases?per_page=30' % REPO
RELEASE_PAGE = 'https://github.com/%s/releases/tag/' % REPO
TAG = re.compile(r'v?(\d+(?:\.\d+){0,3})\Z', re.ASCII)


def parse(version):
    """'v1.2.0' -> (1, 2), comparable; None for anything else (pre-releases included)."""
    m = TAG.match(version) if isinstance(version, str) else None
    if not m:
        return None
    parts = [int(p) for p in m.group(1).split('.')]
    while len(parts) > 1 and not parts[-1]:     # so 1.2 == 1.2.0
        parts.pop()
    return tuple(parts)


def newest_tag(releases):
    """The highest v* tag among published releases (GitHub's list is by date, not by version)."""
    tags = [r.get('tag_name') for r in releases
            if isinstance(r, dict) and not r.get('draft') and not r.get('prerelease')]
    tags = [t for t in tags if isinstance(t, str) and t.startswith('v') and parse(t)]
    return max(tags, key=parse, default=None)


def fetch_releases(opener=urllib.request.urlopen):
    request = urllib.request.Request(API, headers={'Accept': 'application/vnd.github+json',
                                                   'User-Agent': 'TunicBridge'})
    with opener(request, timeout=5) as r:
        return json.loads(r.read(2000000))


class UpdateChecker:
    def __init__(self, current=VERSION, fetch=fetch_releases):
        self.current, self.fetch = current, fetch
        self.lock = threading.Lock()
        self.latest = None      # the newest tag, once GitHub has answered

    def check(self):
        """Ask GitHub now. True if it answered; on False the last answer is kept."""
        try:
            releases = self.fetch()
            if not isinstance(releases, list):
                return False
            tag = newest_tag(releases)
        except Exception:       # offline, rate limit, private repo, odd reply: none of it is the user's problem
            return False
        with self.lock:
            self.latest = tag
        return True

    def check_async(self):
        threading.Thread(target=self.check, daemon=True).start()

    def snapshot(self):
        with self.lock:
            tag = self.latest
        available = bool(tag) and parse(tag) > parse(self.current)
        return {'current': self.current, 'latest': tag, 'available': available,
                'url': RELEASE_PAGE + tag if available else None}
