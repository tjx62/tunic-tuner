"""Version compare and the update check against fake HTTP: GitHub is never called."""
import io, json, unittest, urllib.error

from app import update
from app.version import VERSION


def releases(*tags):
    return [{'tag_name': t} for t in tags]


class VersionTests(unittest.TestCase):
    def test_compare(self):
        self.assertLess(update.parse('v0.9.0'), update.parse('v0.10.0'))
        self.assertLess(update.parse('1.2'), update.parse('1.2.1'))
        self.assertEqual(update.parse('v1.2.0'), update.parse('1.2'))
        for bad in ('', 'v', 'latest', 'v1.2-rc1', 'v1..2', 'v1.2\n', None, 3):
            self.assertIsNone(update.parse(bad), bad)
        self.assertIsNotNone(update.parse(VERSION))

    def test_newest_tag(self):
        data = releases('v0.9.0', 'v0.10.0', 'nightly', '2.0') + [
            {'tag_name': 'v9.0.0', 'draft': True}, {'tag_name': 'v8.0.0', 'prerelease': True}, 'junk', {}]
        self.assertEqual(update.newest_tag(data), 'v0.10.0')
        self.assertIsNone(update.newest_tag([]))


class CheckTests(unittest.TestCase):
    def checker(self, reply, current='0.1.0'):
        self.requests = []

        def opener(request, timeout):
            self.requests.append(request)
            if isinstance(reply, Exception):
                raise reply
            return io.BytesIO(reply if isinstance(reply, bytes) else json.dumps(reply).encode())
        return update.UpdateChecker(current, lambda: update.fetch_releases(opener))

    def test_newer(self):
        c = self.checker(releases('v0.2.0'))
        self.assertTrue(c.check())
        self.assertEqual(c.snapshot(), {'current': '0.1.0', 'latest': 'v0.2.0', 'available': True,
                                        'url': 'https://github.com/tunic-tuner/tunic-tuner/releases/tag/v0.2.0'})
        self.assertEqual(self.requests[0].full_url,
                         'https://api.github.com/repos/tunic-tuner/tunic-tuner/releases?per_page=30')
        self.assertEqual(self.requests[0].get_header('User-agent'), 'TunicBridge')

    def test_same_older_or_none(self):
        for data in (releases('v0.1.0'), releases('v0.0.9'), []):
            c = self.checker(data)
            self.assertTrue(c.check())
            self.assertFalse(c.snapshot()['available'], data)

    def test_failures_are_silent(self):
        for reply in (urllib.error.URLError('offline'), urllib.error.HTTPError('u', 404, 'private', {}, None),
                      TimeoutError(), b'<html>', {'message': 'rate limit'}):
            c = self.checker(reply)
            self.assertFalse(c.check(), reply)
            self.assertEqual((c.snapshot()['latest'], c.snapshot()['available']), (None, False))


if __name__ == '__main__':
    unittest.main()
