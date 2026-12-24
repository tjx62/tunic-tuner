"""Build the static picker site (what GitHub Pages serves) and check it.

    python3 tools/build_pages.py [--out _site]

Copies only the files the page loads, then fails (exit 1) if
  * the page loads anything from a remote URL (CDN script, font, image, import...);
  * a loaded file is missing, a page lacks the CSP/referrer meta or has an inline script, or an absolute path ("/x.js") would break under /tunic-tuner/;
  * a file or the whole site is over the size limits.
Links to other pages (<a href>) and the local bridge (127.0.0.1 / localhost) are fine.
Standard library only; runs the same on WSL, Windows and CI.
"""
import argparse
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# What index.html loads. The .glb models are embedded in app3d.js (CHILD_GLB_B64 etc.),
# so the object_link_*.glb files are not needed by the page and are not published.
FILES = ['index.html', 'picker.css', 'picker.js', 'export_ui.js', 'live_ui.js', 'apply_ui.js',
         'app3d.js', 'chat.js', 'chat_logic.js', 'cosmetics.js']
DIRS = ['vendor']

MAX_FILE = 20 * 1024 * 1024    # app3d.js is ~13 MiB because it embeds the models
MAX_TOTAL = 40 * 1024 * 1024   # Pages itself allows far more; this catches accidents

# Pages cannot send headers, so every built page gets these as <meta> tags (docker/security-headers.conf is the
# header version for the container; frame-ancestors is left out because a meta tag ignores it).
# No 'unsafe-inline' anywhere: the page has no inline script or style. The picker talks to the Tunic Bridge
# (default port 8814, see app/settings.py) on this computer; --bridge-port adds a port for tests.
BRIDGE_PORTS = (8814,)


def csp(bridge_ports=BRIDGE_PORTS):
    bridges = ' '.join('http://%s:%d' % (h, p) for p in bridge_ports for h in ('127.0.0.1', 'localhost'))
    return ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
            "font-src 'self' data:; connect-src 'self' blob: %s; worker-src 'self' blob:; object-src 'none'; "
            "base-uri 'self'; form-action 'self'" % bridges)


def security_meta(bridge_ports=BRIDGE_PORTS):
    return ('<meta http-equiv="Content-Security-Policy" content="%s">\n'
            '<meta name="referrer" content="no-referrer">\n' % csp(bridge_ports))


def add_security_meta(html, bridge_ports=BRIDGE_PORTS):
    """Insert the tags first in <head>, before anything that loads."""
    new, n = re.subn(r'(<head\b[^>]*>\s*)', lambda m: m.group(1) + security_meta(bridge_ports), html, count=1, flags=re.I)
    if n != 1:
        raise ValueError('page has no <head>')
    return new


TEXT_EXT = ('.html', '.js', '.mjs', '.css')
LOCAL_HOST = re.compile(r'^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?(/|$)')
REMOTE = r'(?:https?:)?//'
# Things that make the browser fetch something (not <a href>, not comments/strings that merely mention a URL).
LOADERS = [
    ('tag src/href', re.compile(r'<(?:script|link|img|source|iframe|video|audio|embed|object|track|input)\b[^>]*?\b(?:src|href|data)\s*=\s*["\']?(' + REMOTE + r'[^"\'\s>]+)', re.I)),
    ('css url()', re.compile(r'url\(\s*["\']?(' + REMOTE + r'[^"\')\s]+)', re.I)),
    ('css @import', re.compile(r'@import\s+["\'](' + REMOTE + r'[^"\']+)', re.I)),
    ('js import', re.compile(r'\b(?:import|export)\b[^;\n]*?\bfrom\s*["\'](' + REMOTE + r'[^"\']+)')),
    ('js import()', re.compile(r'\bimport\s*\(\s*["\'](' + REMOTE + r'[^"\']+)')),
    ('js fetch/Worker/XHR', re.compile(r'\b(?:fetch|Worker|SharedWorker|EventSource|WebSocket|importScripts)\s*\(\s*["\'`]((?:https?|wss?):)?(' + r'//[^"\'`]+)')),
    ('js .open()', re.compile(r'\.open\(\s*["\'][A-Z]+["\']\s*,\s*["\'](' + REMOTE + r'[^"\']+)')),
]


def fmt(n):
    return '%.1f MiB' % (n / 1048576) if n >= 1048576 else '%.1f KiB' % (n / 1024)


def copy_site(out, root=ROOT, bridge_ports=BRIDGE_PORTS):
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    for f in FILES:
        shutil.copy2(os.path.join(root, f), os.path.join(out, f))
    for d in DIRS:
        shutil.copytree(os.path.join(root, d), os.path.join(out, d))
    for p, rel in site_files(out):
        if rel.endswith('.html'):
            text = open(p, encoding='utf-8').read()
            with open(p, 'w', encoding='utf-8', newline='') as f:
                f.write(add_security_meta(text, bridge_ports))
    # No Jekyll processing: serve files as they are.
    open(os.path.join(out, '.nojekyll'), 'w').close()


def site_files(out):
    for base, _, names in os.walk(out):
        for n in sorted(names):
            p = os.path.join(base, n)
            yield p, os.path.relpath(p, out).replace(os.sep, '/')


def find_remote(text):
    """Remote URLs the page would load (bridge on loopback excluded). Returns [(kind, url)]."""
    found = []
    for kind, rx in LOADERS:
        for m in rx.finditer(text):
            url = ''.join(g for g in m.groups() if g) if kind.startswith('js fetch') else m.group(1)
            if url.startswith('//'):
                url = 'https:' + url
            if not LOCAL_HOST.match(url):
                found.append((kind, url))
    return found


def find_absolute(text):
    """Root-absolute loads ("/app.js") break under a project path like /tunic-tuner/."""
    rx = re.compile(r'<(?:script|link|img|source)\b[^>]*?\b(?:src|href)\s*=\s*["\'](/(?!/)[^"\']*)', re.I)
    return [m.group(1) for m in rx.finditer(text)]


def check_local_refs(out):
    """Every local file index.html and the JS modules load must exist in the output."""
    problems = []
    html = open(os.path.join(out, 'index.html'), encoding='utf-8').read()
    refs = [(os.path.join(out, 'index.html'), r) for r in re.findall(
        r'<(?:script|link|img)\b[^>]*?\b(?:src|href)\s*=\s*["\']([^"\'#:]+\.(?:js|mjs|css|png|svg|ico|glb|json))["\']', html, re.I)]
    for p, _ in list(site_files(out)):
        if p.endswith(('.js', '.mjs')):
            src = open(p, encoding='utf-8', errors='replace').read()
            refs += [(p, r) for r in re.findall(r'\bfrom\s*["\'](\.{1,2}/[^"\']+)["\']', src)]
            refs += [(p, r) for r in re.findall(r'\bimport\s*\(\s*["\'](\.{1,2}/[^"\']+)["\']', src)]
    for owner, ref in refs:
        target = os.path.normpath(os.path.join(os.path.dirname(owner), ref.split('?')[0]))
        if not os.path.isfile(target):
            problems.append('%s loads %s, which is not in the site' % (os.path.relpath(owner, out), ref))
    return problems


def check_security_meta(html):
    """What a built page must carry: the CSP meta (no 'unsafe-inline', no frame-ancestors) and the referrer meta."""
    problems = []
    m = re.search(r'<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]*)"', html, re.I)
    if not m:
        problems.append('no Content-Security-Policy meta tag')
    else:
        if 'unsafe-inline' in m.group(1) or 'unsafe-eval' in m.group(1):
            problems.append("the CSP allows 'unsafe-inline' or 'unsafe-eval'")
        if "script-src 'self'" not in m.group(1) or "object-src 'none'" not in m.group(1):
            problems.append("the CSP lacks script-src 'self' or object-src 'none'")
        if 'frame-ancestors' in m.group(1):
            problems.append('the CSP has frame-ancestors, which a meta tag ignores')
    if not re.search(r'<meta\s+name="referrer"\s+content="no-referrer"', html, re.I):
        problems.append('no referrer meta tag')
    if re.search(r'<script\b(?![^>]*\bsrc=)[^>]*>\s*\S', html, re.I):
        problems.append('an inline <script> (the CSP would block it)')
    return problems


def check(out):
    problems = []
    total = 0
    rows = []
    for p, rel in site_files(out):
        size = os.path.getsize(p)
        total += size
        rows.append((rel, size))
        if size > MAX_FILE:
            problems.append('%s is %s, over the %s per-file limit' % (rel, fmt(size), fmt(MAX_FILE)))
        if rel.endswith(TEXT_EXT):
            text = open(p, encoding='utf-8', errors='replace').read()
            for kind, url in find_remote(text):
                problems.append('%s loads a remote URL (%s): %s' % (rel, kind, url))
            if rel.endswith('.html'):
                problems += ['%s: %s' % (rel, m) for m in check_security_meta(text)]
                for a in find_absolute(text):
                    problems.append('%s uses the absolute path %s (breaks under /tunic-tuner/)' % (rel, a))
    if total > MAX_TOTAL:
        problems.append('site is %s, over the %s total limit' % (fmt(total), fmt(MAX_TOTAL)))
    problems += check_local_refs(out)
    return rows, total, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--bridge-port', type=int, action='append', default=None,
                    help='extra bridge port for connect-src (tests); default only %d' % BRIDGE_PORTS[0])
    ap.add_argument('--out', default=os.path.join(ROOT, '_site'), help='output folder (default _site)')
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out)
    copy_site(out, bridge_ports=BRIDGE_PORTS + tuple(args.bridge_port or ()))
    rows, total, problems = check(out)
    print('Built %s' % out)
    for rel, size in sorted(rows, key=lambda r: -r[1])[:12]:
        print('  %10s  %s' % (fmt(size), rel))
    if len(rows) > 12:
        print('  ... %d more files' % (len(rows) - 12))
    print('Total: %d files, %s (limits: %s per file, %s total)' % (len(rows), fmt(total), fmt(MAX_FILE), fmt(MAX_TOTAL)))
    if problems:
        print('\nFAILED:')
        for p in problems:
            print('  - ' + p)
        return 1
    print('OK: no remote URLs, no missing files, sizes within limits.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
