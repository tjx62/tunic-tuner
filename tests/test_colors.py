import unittest

from bridge.colors import TUNICS, ColorError, color_request, normalize_hex, parse_body, tunics_for

NAMES = {'blue': '0000ff'}


class ColorTests(unittest.TestCase):
    def test_normalize_hex(self):
        for given, want in (('#f00', 'ff0000'), ('f00', 'ff0000'), ('#AbC', 'aabbcc'), ('#12AB34', '12ab34'),
                            ('12ab34', '12ab34'), ('  #12ab34 \n', '12ab34')):
            with self.subTest(given=given):
                self.assertEqual(normalize_hex(given), want)

    def test_normalize_hex_rejects(self):
        for bad in ('', '#', 'zz', '#12', '#1234', '#12345', '#1234567', '##fff', 'blue', '#ff 000', None, 5, ['fff']):
            with self.subTest(bad=bad), self.assertRaisesRegex(ColorError, 'not a color'):
                normalize_hex(bad)

    def test_names_are_pluggable(self):
        for given, want in (('blue', '0000ff'), (' BLUE ', '0000ff'), ('#fff', 'ffffff')):
            with self.subTest(given=given):
                self.assertEqual(normalize_hex(given, NAMES), want)
        with self.assertRaises(ColorError):
            normalize_hex('red', NAMES)

    def test_tunics_for(self):
        for given, want in (('kokiri', ('kokiri',)), ('GORON', ('goron',)), (' zora ', ('zora',)),
                            ('all', TUNICS), (None, TUNICS)):
            with self.subTest(given=given):
                self.assertEqual(tunics_for(given), want)
        for bad in ('', 'mario', 3):
            with self.subTest(bad=bad), self.assertRaisesRegex(ColorError, 'unknown tunic'):
                tunics_for(bad)

    def test_color_request(self):
        for args, want in ((('#f00', 'zora'), {'zora': 'ff0000'}),
                           (('0F0',), dict.fromkeys(TUNICS, '00ff00')),
                           (('blue', 'goron', NAMES), {'goron': '0000ff'})):
            with self.subTest(args=args):
                self.assertEqual(color_request(*args), want)

    def test_parse_body(self):
        for given, want in (({}, {}), ({'goron': '#FF00ff'}, {'goron': 'FF00ff'}),
                            ({'kokiri': '010203', 'zora': '#040506'}, {'kokiri': '010203', 'zora': '040506'})):
            with self.subTest(given=given):
                self.assertEqual(parse_body(given), want)

    def test_parse_body_rejects(self):
        for bad in (None, [], 'fff', 5, {'kokiri': '#fff'}, {'kokiri': ' #ffffff'}, {'all': '#ffffff'},
                    {'Kokiri': '#ffffff'}, {'kokiri': None}, {'kokiri': '#ffffff', 'zora': 'x'}):
            with self.subTest(bad=bad), self.assertRaises(ColorError):
                parse_body(bad)


if __name__ == '__main__':
    unittest.main()
