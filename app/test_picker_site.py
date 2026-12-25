"""The picker the app serves under /picker/: what is served, with which types, and what never is."""
import http.client, json, tempfile, unittest, urllib.request
from pathlib import Path
from unittest import mock

from app import picker_site, server, settings
from app.test_server import free_port, request
from app.update import UpdateChecker
from tools import build_pages

ROOT = Path(build_pages.ROOT)


class TableTests(unittest.TestCase):
    def test_table_is_build_pagess_list(self):
        table = picker_site.build_table()
        for f in build_pages.FILES:
            self.assertEqual(table[f], ROOT / f)
        self.assertTrue(any(n.startswith('vendor/') for n in table))
        self.assertEqual(sorted(n for n in table if '/' not in n), sorted(build_pages.FILES))
        self.assertFalse([n for n in table if n.endswith('.glb')])        # the models are inside app3d.js: no second copy

    def test_bundle_files_match_the_table(self):
        pairs = picker_site.bundle_files()
        self.assertEqual(len(pairs), len(picker_site.build_table()))
        for src, dst in pairs:
            self.assertTrue(Path(src).is_file(), src)

    def test_lookup_only_exact_names(self):
        table = picker_site.build_table()
        self.assertEqual(picker_site.lookup(table, '/picker/'), ROOT / 'index.html')
        self.assertEqual(picker_site.lookup(table, '/picker/app3d.js'), ROOT / 'app3d.js')
        self.assertEqual(picker_site.lookup(table, '/picker/vendor/three.module.js'), ROOT / 'vendor/three.module.js')
        for bad in ('/picker/..', '/picker/../README.md', '/picker/%2e%2e/README.md', '/picker/%2E%2E%2fREADME.md',
                    '/picker/..%5cREADME.md', '/picker/..\\README.md', '/picker//etc/passwd', '/picker/%2fetc/passwd',
                    '/picker/C:/Windows/win.ini', '/picker/vendor/', '/picker/vendor', '/picker/vendor/../AGENTS.md',
                    '/picker/%252e%252e/README.md', '/picker/index.html%00.js', '/picker/object_link_child.glb',
                    '/picker/tools/build_pages.py', '/picker/app/server.py', '/picker/.git/config', '/picker/INDEX.HTML', '/other/index.html'):
            self.assertIsNone(picker_site.lookup(table, bad), bad)

    def test_content_types(self):
        for name, kind in (('a.js', 'text/javascript; charset=utf-8'), ('a.mjs', 'text/javascript; charset=utf-8'),
                           ('a.css', 'text/css; charset=utf-8'), ('a.html', 'text/html; charset=utf-8'),
                           ('a.glb', 'model/gltf-binary'), ('a.wasm', 'application/wasm'), ('a.GLB', 'model/gltf-binary')):
            self.assertEqual(picker_site.content_type(name), kind)

    def test_url(self):
        self.assertEqual(picker_site.picker_url('http://127.0.0.1:8814/'), 'http://127.0.0.1:8814/picker/index.html?mode=3d')

    def test_csp_names_the_apps_own_port(self):
        self.assertIn('http://127.0.0.1:9999', picker_site.csp(9999))
        self.assertIn('http://127.0.0.1:8814', picker_site.csp(9999))      # the hosted build's address stays
        self.assertNotIn('unsafe-inline', picker_site.csp(9999))
        self.assertIn("frame-ancestors 'none'", picker_site.csp(9999))


class RouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'settings.json'
        config = dict(settings.DEFAULTS, http_port=free_port(), sail_port=free_port(), pj64_port=free_port(),
                      retroarch='127.0.0.1:%d' % free_port(), azahar='127.0.0.1:%d' % free_port())
        settings.save(config, path)
        self.bridge = server.Bridge(config, path, None, UpdateChecker('1.0.0', lambda: None), config_dir=tmp.name)
        self.bridge.start()
        self.addCleanup(self.bridge.stop)
        self.url, self.port = self.bridge.url, config['http_port']

    def raw(self, target, host=None, method='GET', headers=None):
        """The request line as given (urllib would tidy `..` away)."""
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            c.putrequest(method, target, skip_host=True)
            c.putheader('Host', host or '127.0.0.1:%d' % self.port)
            for k, v in (headers or {}).items():
                c.putheader(k, v)
            c.endheaders()
            r = c.getresponse()
            return r.status, r, r.read()
        finally:
            c.close()

    def test_the_page_and_files(self):
        code, r, body = self.raw('/picker/index.html?mode=3d')
        self.assertEqual((code, r.getheader('Content-Type')), (200, 'text/html; charset=utf-8'))
        self.assertIn(b'http-equiv="Content-Security-Policy"', body)
        self.assertEqual(build_pages.check_security_meta(body.decode()), [])
        self.assertIn('http://127.0.0.1:%d' % self.port, r.getheader('Content-Security-Policy'))
        self.assertEqual(self.raw('/picker/')[2], body)
        code, r, js = self.raw('/picker/picker.js')
        self.assertEqual((code, r.getheader('Content-Type'), js), (200, 'text/javascript; charset=utf-8', (ROOT / 'picker.js').read_bytes()))
        code, r, js = self.raw('/picker/vendor/three.module.js')
        self.assertEqual((code, r.getheader('Content-Type')), (200, 'text/javascript; charset=utf-8'))
        self.assertEqual(r.getheader('X-Content-Type-Options'), 'nosniff')

    def test_every_listed_file_is_served_unchanged(self):
        for name, path in picker_site.build_table().items():
            code, _, body = self.raw('/picker/' + name)
            self.assertEqual(code, 200, name)
            if not name.endswith('.html'):
                self.assertEqual(body, path.read_bytes(), name)

    def test_traversal_and_other_files_are_404(self):
        for target in ('/picker/../README.md', '/picker/%2e%2e/README.md', '/picker/%2E%2E%2FREADME.md', '/picker/..%5cREADME.md',
                       '/picker/..\\README.md', '/picker//etc/passwd', '/picker/%2fetc/passwd', '/picker/vendor/', '/picker/vendor',
                       '/picker/vendor/../../README.md', '/picker/../app/server.py', '/picker/app/server.py',
                       '/picker/object_link_child.glb', '/picker/AGENTS.md', '/picker/.git/config', '/picker/%00',
                       '/picker/%252e%252e/README.md', '/picker/nope.js'):
            code, _, body = self.raw(target)
            self.assertEqual(code, 404, target)
            self.assertEqual(json.loads(body), {'error': 'not found'}, target)

    def test_read_only(self):
        for method in ('POST', 'PUT', 'DELETE'):
            self.assertNotEqual(self.raw('/picker/index.html', method=method, headers={'Content-Length': '0'})[0], 200, method)

    def test_foreign_host_name_is_refused(self):       # DNS rebinding
        self.assertEqual(self.raw('/picker/index.html', host='evil.example:%d' % self.port)[0], 403)
        self.assertEqual(self.raw('/picker/index.html', host='evil.example')[0], 403)

    def test_live_routes_work_from_the_served_page(self):
        origin = 'http://127.0.0.1:%d' % self.port
        headers = {'Origin': origin}
        code, r, body = self.raw('/status', headers=headers)
        self.assertEqual((code, json.loads(body)['bridge']), (200, True))
        self.assertEqual(r.getheader('Access-Control-Allow-Origin'), origin)
        code, body = request(self.url + 'colors?target=retroarch', {}, headers)
        self.assertNotEqual(code, 403)
        self.assertEqual(self.bridge.link.snapshot()['origin'], origin)       # the app sees the picker is connected

    def test_same_origin_get_without_an_origin_header_is_noticed(self):
        origin = 'http://127.0.0.1:%d' % self.port
        self.raw('/status')                                                   # curl, a script
        self.assertIsNone(self.bridge.link.snapshot()['origin'])
        self.raw('/status', headers={'Sec-Fetch-Site': 'same-origin'})        # the served picker in a browser
        self.assertEqual(self.bridge.link.snapshot()['origin'], origin)

    def test_settings_page_is_not_mistaken_for_the_picker(self):
        for extra in ({}, {'Origin': 'http://127.0.0.1:%d' % self.port}):
            self.raw('/status', headers=dict(extra, **{'Sec-Fetch-Site': 'same-origin', 'X-Tunic-Settings': '1'}))
        self.assertIsNone(self.bridge.link.snapshot()['origin'])

    def test_twitch_routes_are_not_part_of_the_picker_files(self):
        self.assertFalse([n for n in picker_site.build_table() if 'twitch' in n.lower()])
        self.assertEqual(self.raw('/picker/twitch/status')[0], 404)
