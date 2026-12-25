#!/usr/bin/env python3
"""Tunic Bridge app: the live bridge, a settings page and a tray icon in one process.

  python app/bridge_app.py              # tray icon (needs app/requirements.txt)
  python app/bridge_app.py --no-tray    # headless, standard library only; Ctrl+C to stop
"""
import argparse, os, signal, sys, threading, webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # so `python app/bridge_app.py` finds `app`
import bridge as bridge_pkg
from app import autostart, server, settings, single_instance, tray
from app.version import VERSION

LOG_NAME = 'app.log'


def ensure_streams(folder):
    """A windowed exe has no stdout/stderr (they are None): send both to a log file in `folder` instead."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        folder.mkdir(parents=True, exist_ok=True)
        log = open(folder / LOG_NAME, 'w', encoding='utf-8', buffering=1)
    except OSError:             # e.g. a second launch while the first holds the file, or a read-only folder
        log = open(os.devnull, 'w')
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def open_picker(opener, path):
    """Open the saved Picker address in the default browser."""
    opener(settings.load(path)['picker_url'])


def main(argv=None, opener=webbrowser.open, stop=None):
    """`opener` and `stop` (an Event that ends a --no-tray run) are there for tests."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--no-tray', action='store_true', help='run without a tray icon')
    p.add_argument('--allow-origin', action='append', default=[], metavar='ORIGIN',
                   help='also accept this page origin, exactly, e.g. https://localhost:8443 (repeatable; https only; '
                        'the hosted picker and the saved Picker address are always accepted). Also: TUNIC_BRIDGE_ORIGINS, comma separated')
    p.add_argument('--quit-file', type=Path, help=argparse.SUPPRESS)   # quit once this file exists (smoke test)
    path = settings.settings_path()
    ensure_streams(path.parent)
    a = p.parse_args(argv)
    try:
        origins = [bridge_pkg.clean_origin(o) for o in a.allow_origin] + bridge_pkg.origins_from_env()
    except ValueError as e:
        p.error(str(e))

    instance = single_instance.Instance(path.parent)
    if not instance.acquire():
        url = instance.running_url() or 'http://%s:%d/' % (server.HOST, settings.load(path)['http_port'])
        print('Tunic Bridge is already running: %s' % url)
        opener(url)
        return 0

    try:
        config = settings.load(path)
        auto = autostart.default()
        try:
            bridge = server.Bridge(config, path, auto, extra_origins=origins)
        except OSError as e:
            print('Port %d not available (%s). Is tools/live_bridge.py already running? Settings: %s'
                  % (config['http_port'], e, path), file=sys.stderr)
            return 1
        try:
            bridge.start()
            instance.publish(bridge.url)
            if not a.quit_file:         # the smoke test leaves the system and GitHub alone
                try:
                    autostart.sync(auto, config['start_with_os'])
                except OSError as e:
                    bridge.log.add('Could not set up autostart: %s' % e)

            def ready():        # only now can a SIGTERM be answered cleanly, so only now say we are up
                print('Tunic Bridge on %s -> RetroArch %s:%d (version %s)' % (bridge.url, *bridge.ra.addr, VERSION))
                if bridge.sail:
                    print('Waiting for Ship of Harkinian (Sail) on %s:%d' % (server.HOST, bridge.sail.port))
                sys.stdout.flush()
                if not a.quit_file:
                    bridge.updates.check_async()

            return _wait(a.no_tray, bridge.url, opener, stop or threading.Event(), a.quit_file, ready,
                         lambda: open_picker(opener, path))
        finally:
            bridge.stop()
    finally:
        instance.release()


def _wait(no_tray, url, opener, stop, quit_file=None, ready=lambda: None, on_picker=lambda: None):
    """Block until Quit, Ctrl+C, SIGTERM or `quit_file` appearing. `ready` runs once those are listened for."""
    icon = None
    if not no_tray:
        try:
            icon = tray.make_icon(lambda: opener(url), stop.set, on_picker)
        except Exception as e:      # not installed, or no display: pystray raises various types
            print('No tray icon (%s). Install app/requirements.txt or use --no-tray.' % e, file=sys.stderr)
            return 1

    def on_signal(*_):
        stop.set()
        if icon:
            icon.stop()

    previous = {}
    if threading.current_thread() is threading.main_thread():
        previous = {s: signal.signal(s, on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
    done = threading.Event()

    def watch():        # Windows cannot signal a windowed exe from outside, so the smoke test uses a file
        while not done.wait(0.2):
            if quit_file.exists():
                on_signal()     # again on the next round, in case the icon was not running yet

    ready()
    if quit_file:
        threading.Thread(target=watch, daemon=True).start()
    try:
        if icon:
            icon.run()
        else:
            while not stop.wait(0.2):   # a timeout keeps Ctrl+C working on Windows
                pass
    finally:
        done.set()
        for s, handler in previous.items():
            signal.signal(s, handler)
    return 0


if __name__ == '__main__':
    sys.exit(main())
