import os
import shutil
import ssl
import tempfile
import threading
import unittest
import urllib.request

from tools import build_pages, serve_https


class RemoteUrlCheck(unittest.TestCase):
    def kinds(self, text):
        return [u for _, u in build_pages.find_remote(text)]

    def test_flags_loaded_remote_urls(self):
        for text in [
            '<script src="https://cdn.example.com/a.js"></script>',
            '<link rel="stylesheet" href="//fonts.example.com/x.css">',
            '<img src=http://x.example/a.png>',
            'a{background:url(https://x.example/a.png)}',
            '@import "https://x.example/a.css";',
            "import * as T from 'https://unpkg.com/three';",
            "const m = await import('https://x.example/m.js')",
            "fetch('https://api.example.com/x')",
            "new Worker('https://x.example/w.js')",
        ]:
            self.assertTrue(self.kinds(text), text)

    def test_allows_links_bridge_and_local(self):
        for text in [
            '<a href="https://github.com/x">x</a>',
            "fetch('http://127.0.0.1:8814/state')",
            "fetch('http://localhost:8814/state')",
            '<script src="app3d.js"></script>',
            "import * as T from './vendor/three.module.js';",
            '// see https://en.wikipedia.org/wiki/Euler_angles',
            "fetch(url)",
        ]:
            self.assertEqual(self.kinds(text), [], text)


class BuildAndCheck(unittest.TestCase):
    def test_real_site_builds_clean(self):
        out = tempfile.mkdtemp()
        try:
            self.assertEqual(build_pages.main(['--out', out]), 0)
            for f in build_pages.FILES + ['.nojekyll']:
                self.assertTrue(os.path.isfile(os.path.join(out, f)), f)
            self.assertFalse(os.path.exists(os.path.join(out, 'bridge')))
        finally:
            shutil.rmtree(out)

    def test_every_built_page_has_the_csp(self):
        out = tempfile.mkdtemp()
        try:
            self.assertEqual(build_pages.main(['--out', out]), 0)
            html = open(os.path.join(out, 'index.html'), encoding='utf-8').read()
            self.assertEqual(build_pages.check_security_meta(html), [])
            self.assertIn('connect-src \'self\' blob: http://127.0.0.1:8814 http://localhost:8814;', html)
            self.assertNotIn('unsafe-inline', html)
            self.assertNotIn('frame-ancestors', html)
            self.assertLess(html.index('Content-Security-Policy'), html.index('<script'))
            # a page without it fails the check
            with open(os.path.join(out, 'index.html'), 'w', encoding='utf-8') as f:
                f.write(html.replace('http-equiv="Content-Security-Policy"', 'http-equiv="x"'))
            self.assertTrue(any('Content-Security-Policy' in p for p in build_pages.check(out)[2]))
            with open(os.path.join(out, 'index.html'), 'w', encoding='utf-8') as f:
                f.write(html.replace('</body>', '<script>alert(1)</script></body>'))
            self.assertTrue(any('inline <script>' in p for p in build_pages.check(out)[2]))
        finally:
            shutil.rmtree(out)

    def test_extra_bridge_port(self):
        self.assertIn('http://localhost:9999', build_pages.csp((8814, 9999)))

    def test_check_fails_on_cdn_missing_file_and_size(self):
        out = tempfile.mkdtemp()
        try:
            with open(os.path.join(out, 'index.html'), 'w') as f:
                f.write('<script src="https://cdn.example.com/a.js"></script><script src="gone.js"></script>'
                        '<script src="/abs.js"></script>')
            with open(os.path.join(out, 'big.js'), 'wb') as f:
                f.truncate(build_pages.MAX_FILE + 1)
            _, _, problems = build_pages.check(out)
            text = '\n'.join(problems)
            self.assertIn('remote URL', text)
            self.assertIn('gone.js', text)
            self.assertIn('absolute path', text)
            self.assertIn('per-file limit', text)
        finally:
            shutil.rmtree(out)


@unittest.skipUnless(serve_https.find_openssl(), 'openssl not installed')
class HttpsServer(unittest.TestCase):
    def test_serves_over_https(self):
        site, certs = tempfile.mkdtemp(), tempfile.mkdtemp()
        try:
            with open(os.path.join(site, 'index.html'), 'w') as f:
                f.write('hello')
            cert, key = serve_https.make_cert('tunic.test', certs)
            self.assertTrue(serve_https.spki_hash(cert))
            srv = serve_https.make_server(site, 0, cert, key)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            ctx = ssl.create_default_context(cafile=cert)
            ctx.check_hostname = False
            body = urllib.request.urlopen('https://127.0.0.1:%d/index.html' % srv.server_address[1], context=ctx).read()
            srv.shutdown()
            self.assertEqual(body, b'hello')
        finally:
            shutil.rmtree(site)
            shutil.rmtree(certs)


if __name__ == '__main__':
    unittest.main()
