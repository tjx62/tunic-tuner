import json, sys, tempfile, unittest
from pathlib import Path

import bridge
from app import settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'sub' / 'settings.json'

    def test_defaults_match_the_core(self):
        self.assertEqual(settings.DEFAULTS, {'game_target': 'retroarch', 'http_port': 8814,
                                             'sail_port': bridge.outputs.SAIL_PORT, 'retroarch': '127.0.0.1:55355',
                                             'azahar': '127.0.0.1:%d' % bridge.outputs.AZAHAR_PORT, 'start_with_os': False,
                                             'pj64_port': bridge.PJ64_PORT, 'bind': '127.0.0.1',
                                             'twitch_connect_on_start': False, 'twitch_channel': '',
                                             'twitch_client_id': bridge.twitch_auth.CLIENT_ID,
                                             'picker_url': 'https://tunic-tuner.github.io/tunic-tuner/index.html?mode=3d'})

    def test_missing_file(self):
        self.assertEqual(settings.load(self.path), settings.DEFAULTS)

    def test_save_load(self):
        want = {'game_target': 'soh', 'http_port': 9000, 'sail_port': 0, 'retroarch': '10.0.0.2:1234',
                'azahar': '10.0.0.3:45987', 'start_with_os': True, 'pj64_port': 0, 'bind': '0.0.0.0',
                'twitch_connect_on_start': True, 'twitch_channel': 'somebody', 'twitch_client_id': 'abcDEF0123456789',
                'picker_url': 'https://me.example:8443/tunic/index.html?mode=3d'}
        settings.save(want, self.path)
        self.assertEqual(settings.load(self.path), want)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_corrupt_file(self):
        self.path.parent.mkdir(parents=True)
        for bad in (b'{nope', b'[1,2]', b'null', b'\xff\xfe\x00', b'', b'[' * 100000):
            self.path.write_bytes(bad)
            self.assertEqual(settings.load(self.path), settings.DEFAULTS, bad[:10])

    def test_bad_values_fall_back_one_by_one(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({'game_target': 'n64', 'http_port': True, 'sail_port': 5,
                                         'retroarch': 'nohost', 'extra': 1}), encoding='utf-8')
        self.assertEqual(settings.load(self.path), dict(settings.DEFAULTS, sail_port=5))

    def test_targets(self):
        for target in ('soh', 'retroarch', 'azahar', 'pj64'):
            self.assertIsNone(settings.problem('game_target', target), target)
        for bad in ('pj65', 'Project64', '', None):
            self.assertIsNotNone(settings.problem('game_target', bad), bad)

    def test_validation(self):
        for key, value in (('http_port', 0), ('http_port', 65536), ('http_port', '80'), ('sail_port', -1),
                           ('retroarch', ':1'), ('retroarch', 'h:0'), ('retroarch', 'h:x'), ('retroarch', 5),
                           ('azahar', 'nohost'), ('azahar', None),
                           ('game_target', []), ('start_with_os', 1), ('nope', 1)):
            self.assertIsNotNone(settings.problem(key, value), (key, value))

    def test_old_file_without_the_newer_keys_still_loads(self):
        self.path.parent.mkdir(parents=True)
        old = {'game_target': 'soh', 'http_port': 9000, 'sail_port': 1, 'retroarch': '10.0.0.2:1234',
               'azahar': '10.0.0.3:45987', 'start_with_os': True}
        self.path.write_text(json.dumps(old), encoding='utf-8')
        self.assertEqual(settings.load(self.path), dict(settings.DEFAULTS, **old))

    def test_new_settings_validation(self):
        good = (('pj64_port', 0), ('pj64_port', 65535), ('bind', '127.0.0.1'), ('bind', '0.0.0.0'),
                ('twitch_connect_on_start', True), ('twitch_channel', ''), ('twitch_channel', '#SomeName'),
                ('twitch_client_id', bridge.twitch_auth.CLIENT_ID))
        for key, value in good:
            self.assertIsNone(settings.problem(key, value), (key, value))
        bad = (('pj64_port', -1), ('pj64_port', 65536), ('pj64_port', '8815'), ('pj64_port', True),
               ('bind', 'localhost'), ('bind', ''), ('bind', 5), ('bind', None), ('bind', '::1'), ('bind', '1.2.3'),
               ('twitch_connect_on_start', 1), ('twitch_connect_on_start', 'yes'),
               ('twitch_channel', None), ('twitch_channel', 5), ('twitch_channel', 'no spaces here'),
               ('twitch_channel', 'x' * 60), ('twitch_client_id', ''), ('twitch_client_id', 'short'),
               ('twitch_client_id', 'has space in it!'), ('twitch_client_id', 5))
        for key, value in bad:
            self.assertIsNotNone(settings.problem(key, value), (key, value))

    def test_picker_url_good(self):
        for url in (settings.HOSTED_PICKER_URL, 'https://example.com', 'https://example.com:8443/a/b.html?x=1#y',
                    'http://localhost:8813/index.html?mode=3d', 'http://127.0.0.1/', 'http://[::1]:9/index.html',
                    'https://localhost:8443/', 'HTTPS://Example.COM/'):
            self.assertIsNone(settings.problem('picker_url', url), url)

    def test_picker_url_bad(self):
        bad = ('', None, 5, 'example.com', 'ftp://example.com/', 'javascript:alert(1)', 'file:///c:/x.html',
               'data:text/html,hi', 'http://example.com/', 'http://192.168.1.5:8813/', 'https://',
               'https://user:pw@example.com/', 'https://user@example.com/', 'https://example.com@evil.com/',
               'https://exa mple.com/', 'https://example.com/a b', ' https://example.com/', 'https://example.com/\n',
               'https://example.com/\t', 'https://example.com\\@evil.com/', 'https://example.com:99999/',
               'https://example.com:0/', 'https://example.com:abc/', 'https://[2001:db8::1]/', 'http://localhost@evil.com/',
               'https://example.com/' + 'a' * 300, 'https://exämple.com/', 'https://*.example.com/')
        for url in bad:
            self.assertIsNotNone(settings.problem('picker_url', url), repr(url))

    def test_picker_origin(self):
        self.assertEqual(settings.picker_origin(settings.HOSTED_PICKER_URL), 'https://tunic-tuner.github.io')
        self.assertEqual(settings.picker_origin('HTTPS://Me.Example:443/x/index.html?a=1'), 'https://me.example')
        self.assertEqual(settings.picker_origin('https://me.example:8443/x'), 'https://me.example:8443')
        for loopback in ('http://localhost:8813/', 'http://127.0.0.1/', 'http://[::1]:5/', 'https://localhost:8443/'):
            self.assertIsNone(settings.picker_origin(loopback))
        self.assertIsNone(settings.picker_origin('http://example.com/'))

    def test_windows_path(self):
        self.assertEqual(settings.config_dir('win32', {'APPDATA': '/roaming'}), Path('/roaming') / 'TunicBridge')
        self.assertEqual(settings.config_dir('win32', {}).name, 'TunicBridge')

    def test_linux_paths(self):
        self.assertEqual(settings.config_dir('linux', {'XDG_CONFIG_HOME': '/x'}), Path('/x/tunic-bridge'))
        for env in ({'HOME': '/home/u'}, {'HOME': '/home/u', 'XDG_CONFIG_HOME': 'relative'}):
            self.assertEqual(settings.config_dir('linux', env), Path('/home/u/.config/tunic-bridge'))


if __name__ == '__main__':
    unittest.main()
