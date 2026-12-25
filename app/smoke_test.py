#!/usr/bin/env python3
"""Smoke test of a built (or source) bridge app: start it, GET /status and /, quit it cleanly.

  python app/smoke_test.py dist/TunicBridge          # headless (--no-tray); a one-folder build's folder works too
  python app/smoke_test.py --tray dist/TunicBridge   # with the tray icon; needs a desktop or xvfb-run
  python app/smoke_test.py python app/bridge_app.py  # from source

The app gets its own temporary settings folder and free ports, so a running copy is not disturbed.
"""
import argparse, json, os, random, signal, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import settings

# no proxy: the app is on localhost
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


class SmokeError(Exception):
    pass


_handed_out = set()


def free_port():
    """A port that is free now, never handed out twice in this process, and below the OS ephemeral range
    (so an outgoing connection from another test or program cannot be given it before the bridge binds)."""
    while True:
        port = random.randrange(20000, 30000)
        if port in _handed_out:
            continue
        with socket.socket() as s:
            try:
                s.bind(('127.0.0.1', port))
            except OSError:
                continue
        _handed_out.add(port)
        return port


def isolated_env(folder, base=None):
    """The environment that makes the app keep its settings under `folder`."""
    env = dict(os.environ if base is None else base)
    env['APPDATA'] = env['XDG_CONFIG_HOME'] = str(folder)
    return env


def write_settings(env, platform=None):
    """Free ports for the app under test; returns (settings folder, HTTP port)."""
    folder = settings.config_dir(platform, env)
    ports = []
    while len(ports) < 3:
        p = free_port()
        if p not in ports:
            ports.append(p)
    port, sail, pj64 = ports
    settings.save(dict(settings.DEFAULTS, http_port=port, sail_port=sail, pj64_port=pj64), folder / 'settings.json')
    return folder, port


def get(url):
    with _open(url, timeout=5) as r:
        return r.read()


def check_status(body):
    try:
        data = json.loads(body)
    except ValueError:
        raise SmokeError('/status is not JSON: %r' % body[:200])
    if not isinstance(data, dict) or data.get('bridge') is not True:
        raise SmokeError('/status does not say bridge:true: %r' % data)
    return data


def wait_for_status(url, proc, timeout):
    end = time.monotonic() + timeout
    while True:
        if proc.poll() is not None:
            raise SmokeError('the app exited early with code %s' % proc.returncode)
        try:
            return check_status(get(url + 'status'))
        except OSError as e:
            if time.monotonic() >= end:
                raise SmokeError('no answer from %sstatus after %ss: %s' % (url, timeout, e))
            time.sleep(0.2)


def check_pj64(port):
    """The Project64 script's port must accept a connection."""
    try:
        socket.create_connection(('127.0.0.1', port), timeout=5).close()
    except OSError as e:
        raise SmokeError('nothing listens on the Project64 port %d: %s' % (port, e))


def check_twitch_status(body):
    """Answers without a sign-in, and shows no token."""
    try:
        data = json.loads(body)
    except ValueError:
        raise SmokeError('/twitch/status is not JSON: %r' % body[:200])
    if not isinstance(data, dict) or data.get('signed_in') is not False or 'connected' not in data:
        raise SmokeError('/twitch/status is not the signed-out status: %r' % data)
    return data


def check_picker(url):
    """The picker the app serves: the page, and two .js files (app3d.js carries the .glb models inside, base64, so
    no .glb file is served), each with the right content type and the CSP; and traversal attempts refused.
    Returns a one-line summary."""
    def fetch(route):
        try:
            with _open(url + route, timeout=15) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, b''
    code, h, body = fetch('picker/index.html?mode=3d')
    if code != 200 or not h.get('Content-Type', '').startswith('text/html') or b'Content-Security-Policy' not in body:
        raise SmokeError('/picker/index.html is not the picker page with a CSP: %s %s' % (code, h.get('Content-Type')))
    if 'connect-src' not in (h.get('Content-Security-Policy') or ''):
        raise SmokeError('/picker/ has no CSP header')
    code, h, js = fetch('picker/app3d.js')
    if code != 200 or not h.get('Content-Type', '').startswith('text/javascript') or b'GLB_B64' not in js:
        raise SmokeError('/picker/app3d.js (the .js with the embedded .glb models) is wrong: %s %s' % (code, h.get('Content-Type')))
    code, h, _ = fetch('picker/vendor/addons/loaders/GLTFLoader.js')
    if code != 200 or not h.get('Content-Type', '').startswith('text/javascript'):
        raise SmokeError('/picker/vendor/... is not served as JavaScript: %s %s' % (code, h.get('Content-Type')))
    for bad in ('picker/../README.md', 'picker/%2e%2e/README.md', 'picker/..%5cREADME.md', 'picker/object_link_child.glb', 'picker/vendor/'):
        if fetch(bad)[0] != 404:
            raise SmokeError('GET /%s was not refused' % bad)
    return 'picker page %d bytes, app3d.js %d bytes' % (len(body), len(js))


def kill_tree(proc):
    """A one-file exe is two processes (unpacker and app), a console launcher may have children: end the tree."""
    if os.name == 'nt':
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait(10)


def run(command, tray=False, timeout=60, settle=3):
    """Raises SmokeError on the first thing that is wrong."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = isolated_env(tmp)
        folder, port = write_settings(env)
        url = 'http://127.0.0.1:%d/' % port
        quit_file = Path(tmp) / 'quit'
        args = list(command) + ([] if tray else ['--no-tray']) + ['--quit-file', str(quit_file)]
        print('Starting: %s' % ' '.join(args), flush=True)
        output = Path(tmp) / 'output.txt'
        with open(output, 'wb') as out:
            proc = subprocess.Popen(args, env=env, stdout=out, stderr=subprocess.STDOUT,
                                    start_new_session=os.name != 'nt')
        try:
            status = wait_for_status(url, proc, timeout)
            print('GET %sstatus -> %s' % (url, json.dumps(status)))
            page = get(url)
            if b'<html' not in page.lower():
                raise SmokeError('GET / is not the settings page: %r' % page[:200])
            print('GET %s -> settings page, %d bytes' % (url, len(page)))
            print('GET %spicker/... -> %s' % (url, check_picker(url)))
            pj64 = settings.load(folder / 'settings.json')['pj64_port']
            check_pj64(pj64)
            print('Project64 port %d accepts connections' % pj64)
            twitch = check_twitch_status(get(url + 'twitch/status'))
            print('GET %stwitch/status -> signed_in %s, connected %s' % (url, twitch['signed_in'], twitch['connected']))
            if tray:        # a tray that cannot start ends the app right after the server is up
                time.sleep(settle)
                if proc.poll() is not None:
                    raise SmokeError('the app with a tray exited with code %s' % proc.returncode)
                print('Still running with the tray after %ss' % settle)
            quit_file.touch()
            try:
                code = proc.wait(timeout)
            except subprocess.TimeoutExpired:
                raise SmokeError('did not quit within %ss' % timeout)
            if code != 0:
                raise SmokeError('quit with exit code %s' % code)
            if (folder / 'instance.json').exists():
                raise SmokeError('quit left instance.json behind')
            print('Quit cleanly, exit code 0')
        except Exception:
            if proc.poll() is None:
                kill_tree(proc)
            for f in (output, folder / 'app.log'):       # a windowed exe only has the log
                if f.is_file():
                    print('--- %s\n%s' % (f.name, f.read_text(errors='replace')), file=sys.stderr)
            raise


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--tray', action='store_true', help='start with the tray icon instead of --no-tray')
    p.add_argument('--timeout', type=float, default=60, help='seconds to wait for start and for quit')
    p.add_argument('command', nargs=argparse.REMAINDER, help='the app: an executable, or python and a script')
    a = p.parse_args(argv)
    if not a.command:
        p.error('say what to run')
    command = list(a.command)
    if os.path.isdir(command[0]):      # a one-folder build: the exe inside it, named like the folder
        exe = Path(command[0]) / (Path(command[0]).name + ('.exe' if os.name == 'nt' else ''))
        command[0] = str(exe)
    if os.path.isfile(command[0]):
        command[0] = os.path.abspath(command[0])
    try:
        run(command, a.tray, a.timeout)
    except (SmokeError, OSError) as e:
        print('SMOKE TEST FAILED: %s' % e, file=sys.stderr)
        return 1
    print('SMOKE TEST PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
