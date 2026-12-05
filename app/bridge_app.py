#!/usr/bin/env python3
"""Tunic Bridge app: the live bridge, a settings page and a tray icon in one process.

  python app/bridge_app.py              # tray icon (needs app/requirements.txt)
  python app/bridge_app.py --no-tray    # headless, standard library only; Ctrl+C to stop
"""
import argparse, signal, sys, threading, webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # so `python app/bridge_app.py` finds `app`
from app import server, settings, single_instance, tray


def main(argv=None, opener=webbrowser.open, stop=None):
    """`opener` and `stop` (an Event that ends a --no-tray run) are there for tests."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--no-tray', action='store_true', help='run without a tray icon')
    a = p.parse_args(argv)
    path = settings.settings_path()

    instance = single_instance.Instance(path.parent)
    if not instance.acquire():
        url = instance.running_url() or 'http://%s:%d/' % (server.HOST, settings.load(path)['http_port'])
        print('Tunic Bridge is already running: %s' % url)
        opener(url)
        return 0

    try:
        config = settings.load(path)
        try:
            bridge = server.Bridge(config, path)
        except OSError as e:
            print('Port %d not available (%s). Is tools/live_bridge.py already running? Settings: %s'
                  % (config['http_port'], e, path), file=sys.stderr)
            return 1
        try:
            bridge.start()
            instance.publish(bridge.url)
            print('Tunic Bridge on %s -> RetroArch %s:%d' % (bridge.url, *bridge.ra.addr))
            if bridge.sail:
                print('Waiting for Ship of Harkinian (Sail) on %s:%d' % (server.HOST, bridge.sail.port))
            sys.stdout.flush()
            return _wait(a.no_tray, bridge.url, opener, stop or threading.Event())
        finally:
            bridge.stop()
    finally:
        instance.release()


def _wait(no_tray, url, opener, stop):
    """Block until Quit, Ctrl+C or SIGTERM."""
    icon = None
    if not no_tray:
        try:
            icon = tray.make_icon(lambda: opener(url), stop.set)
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
    try:
        if icon:
            icon.run()
        else:
            while not stop.wait(0.2):   # a timeout keeps Ctrl+C working on Windows
                pass
    finally:
        for s, handler in previous.items():
            signal.signal(s, handler)
    return 0


if __name__ == '__main__':
    sys.exit(main())
