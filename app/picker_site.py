"""The picker's static files, served read-only by the app under /picker/ (so no Python or Docker is needed).

What is served is a fixed table built once: URL path -> file. A request is looked up in that table by exact
name, never turned into a file path, so `..`, `%2e%2e`, absolute paths and backslashes cannot reach anything else.
The file list is tools/build_pages.py's (FILES and DIRS), the one the hosted site is built from. From source the
files are read from the repo; in the exe they are bundled by app/bridge_app.spec under `picker/` in the bundle folder (sys._MEIPASS: _internal/ in the Windows one-folder build).
"""
import mimetypes
import os
import sys
from pathlib import Path
from urllib.parse import unquote

from tools import build_pages

PREFIX = '/picker/'
INDEX = 'index.html'
QUERY = '?mode=3d'
TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
         '.css': 'text/css; charset=utf-8', '.json': 'application/json', '.glb': 'model/gltf-binary',
         '.wasm': 'application/wasm', '.png': 'image/png', '.svg': 'image/svg+xml', '.ico': 'image/x-icon',
         '.txt': 'text/plain; charset=utf-8'}


def root():
    """Where the picker files are: the bundle's picker/ folder in the exe, the repo from source."""
    if getattr(sys, 'frozen', False):
        return Path(sys._MEIPASS) / 'picker'
    return Path(build_pages.ROOT)


def bundle_files(base=None):
    """(source path, folder inside picker/) pairs for the spec's `datas`: the same files build_pages puts in _site/."""
    base = Path(base or build_pages.ROOT)
    pairs = [(str(base / f), '.') for f in build_pages.FILES]
    for d in build_pages.DIRS:
        for dirpath, _, names in os.walk(base / d):
            rel = Path(dirpath).relative_to(base)
            pairs += [(str(Path(dirpath) / n), str(rel)) for n in sorted(names)]
    return pairs


def build_table(base=None):
    """{'index.html': Path, 'vendor/three.module.js': Path, ...}: every file the picker may load."""
    base = Path(base) if base else root()
    if getattr(sys, 'frozen', False) and base == root():
        names = [Path(p).relative_to(base).as_posix() for p in base.rglob('*') if p.is_file()]
    else:
        names = [Path(dst, Path(src).name).as_posix().removeprefix('./') for src, dst in bundle_files(base)]
    return {n: base / n for n in sorted(names) if (base / n).is_file()}


def lookup(table, route):
    """The file for a request path (no query), or None. Only exact names from `table` match."""
    if not route.startswith(PREFIX):
        return None
    raw = route[len(PREFIX):]
    name = unquote(raw)
    if name == '':
        name = INDEX
    if '\\' in name or '\x00' in name or name.startswith('/') or '%' in name:
        return None                     # a backslash, a NUL, an absolute path or a double-encoded name
    return table.get(name)


def content_type(path):
    ext = Path(path).suffix.lower()
    return TYPES.get(ext) or mimetypes.guess_type(str(path))[0] or 'application/octet-stream'


def csp(port):
    """The Pages CSP, with this app's own address as the bridge (connect-src), plus the header-only frame-ancestors."""
    return build_pages.csp(tuple(dict.fromkeys(build_pages.BRIDGE_PORTS + (port,)))) + "; frame-ancestors 'none'"


def page(html, port):
    """An HTML file as served: the same CSP/referrer meta tags the Pages build adds."""
    return build_pages.add_security_meta(html, tuple(dict.fromkeys(build_pages.BRIDGE_PORTS + (port,))))


def picker_url(bridge_url):
    return bridge_url.rstrip('/') + PREFIX + INDEX + QUERY
