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
                                             'azahar': '127.0.0.1:%d' % bridge.outputs.AZAHAR_PORT, 'start_with_os': False})

    def test_missing_file(self):
        self.assertEqual(settings.load(self.path), settings.DEFAULTS)

    def test_save_load(self):
        want = {'game_target': 'soh', 'http_port': 9000, 'sail_port': 0, 'retroarch': '10.0.0.2:1234',
                'azahar': '10.0.0.3:45987', 'start_with_os': True}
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

    def test_validation(self):
        for key, value in (('http_port', 0), ('http_port', 65536), ('http_port', '80'), ('sail_port', -1),
                           ('retroarch', ':1'), ('retroarch', 'h:0'), ('retroarch', 'h:x'), ('retroarch', 5),
                           ('azahar', 'nohost'), ('azahar', None),
                           ('game_target', []), ('start_with_os', 1), ('nope', 1)):
            self.assertIsNotNone(settings.problem(key, value), (key, value))

    def test_windows_path(self):
        self.assertEqual(settings.config_dir('win32', {'APPDATA': '/roaming'}), Path('/roaming') / 'TunicBridge')
        self.assertEqual(settings.config_dir('win32', {}).name, 'TunicBridge')

    def test_linux_paths(self):
        self.assertEqual(settings.config_dir('linux', {'XDG_CONFIG_HOME': '/x'}), Path('/x/tunic-bridge'))
        for env in ({'HOME': '/home/u'}, {'HOME': '/home/u', 'XDG_CONFIG_HOME': 'relative'}):
            self.assertEqual(settings.config_dir('linux', env), Path('/home/u/.config/tunic-bridge'))


if __name__ == '__main__':
    unittest.main()
