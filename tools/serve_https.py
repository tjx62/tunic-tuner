"""Serve the built picker site over https, to test the hosted setup without publishing.

    python3 tools/serve_https.py [--port 8443] [--name tunic.test]

Builds the site (tools/build_pages.py) into _site, makes a self-signed certificate
in .pages-test/ (needs the `openssl` command: WSL/Linux/macOS have it, on Windows it
ships with Git for Windows) and serves https://<name>:<port>/. Then prints the exact
Chrome/Edge and Firefox settings that make that address count as a PUBLIC website.
See docs/Testing-hosted.md. Stop with Ctrl+C.
"""
import argparse
import functools
import http.server
import os
import shutil
import ssl
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_pages  # noqa: E402

CERT_DIR = os.path.join(ROOT, '.pages-test')


def find_openssl():
    exe = shutil.which('openssl')
    if not exe:
        for p in (r'C:\Program Files\Git\usr\bin\openssl.exe', r'C:\Program Files\Git\mingw64\bin\openssl.exe'):
            if os.path.isfile(p):
                return p
    return exe


def make_cert(name, cert_dir=CERT_DIR):
    """Self-signed cert for <name>, localhost and 127.0.0.1 (reused while it exists). Returns (cert, key)."""
    cert, key = os.path.join(cert_dir, 'cert.pem'), os.path.join(cert_dir, 'key.pem')
    stamp = os.path.join(cert_dir, 'name.txt')
    if os.path.isfile(cert) and os.path.isfile(key) and os.path.isfile(stamp) and open(stamp).read() == name:
        return cert, key
    exe = find_openssl()
    if not exe:
        sys.exit('openssl not found. Install it (WSL: sudo apt install openssl; Windows: Git for Windows includes it).')
    os.makedirs(cert_dir, exist_ok=True)
    cfg = os.path.join(cert_dir, 'openssl.cnf')
    with open(cfg, 'w') as f:
        f.write('[req]\ndistinguished_name=dn\nx509_extensions=v3\nprompt=no\n[dn]\nCN=%s\n'
                '[v3]\nsubjectAltName=DNS:%s,DNS:localhost,IP:127.0.0.1\nbasicConstraints=CA:FALSE\n' % (name, name))
    subprocess.run([exe, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '30', '-keyout', key,
                    '-out', cert, '-config', cfg], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    open(stamp, 'w').write(name)
    return cert, key


def spki_hash(cert):
    """base64 sha256 of the cert's public key, for Chrome's --ignore-certificate-errors-spki-list."""
    exe = find_openssl()
    pub = subprocess.run([exe, 'x509', '-in', cert, '-pubkey', '-noout'], check=True, capture_output=True).stdout
    der = subprocess.run([exe, 'pkey', '-pubin', '-outform', 'der'], input=pub, check=True, capture_output=True).stdout
    import base64
    import hashlib
    return base64.b64encode(hashlib.sha256(der).digest()).decode()


def instructions(name, port, spki):
    origin = 'https://%s:%d' % (name, port)
    url = origin + '/index.html?mode=3d'
    return '''
Test page:  %(url)s
Origin to give the bridge as an extra allowed origin:  %(origin)s

Chrome / Edge (close all windows of that browser first, or use the fresh profile below):
  chrome --user-data-dir=%(tmp)s ^
    --host-resolver-rules="MAP %(name)s 127.0.0.1" ^
    --ip-address-space-overrides=127.0.0.1:%(port)d=public ^
    --ignore-certificate-errors-spki-list=%(spki)s ^
    %(url)s
  (on Linux/WSL use \\ instead of ^; Edge is msedge.exe / microsoft-edge.)

Firefox (about:config, in a throwaway profile: firefox -no-remote -P):
  network.dns.localDomains                 = %(name)s
  network.lna.address_space.public.override = 127.0.0.1:%(port)d
  then open %(url)s and accept the certificate warning once.

Details and what to expect: docs/Testing-hosted.md
''' % dict(url=url, origin=origin, name=name, port=port, spki=spki, tmp=os.path.join(tempfile.gettempdir(), 'tunic-hosted-chrome'))


def make_server(directory, port, cert, key, host='127.0.0.1'):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=directory)
    srv = http.server.ThreadingHTTPServer((host, port), handler)
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, key)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--port', type=int, default=8443)
    ap.add_argument('--name', default='tunic.test', help='host name of the test page (default tunic.test)')
    ap.add_argument('--out', default=os.path.join(ROOT, '_site'))
    ap.add_argument('--no-build', action='store_true', help='serve --out as it is')
    args = ap.parse_args(argv)
    if not args.no_build and build_pages.main(['--out', args.out]) != 0:
        return 1
    cert, key = make_cert(args.name)
    srv = make_server(args.out, args.port, cert, key)
    print(instructions(args.name, args.port, spki_hash(cert)))
    print('Serving %s on https://127.0.0.1:%d (Ctrl+C to stop)' % (args.out, args.port))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
