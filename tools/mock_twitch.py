#!/usr/bin/env python3
"""Dev only: runs the live bridge against the Twitch CLI's mock EventSub server, with no real Twitch sign-in.

  twitch event websocket start-server -p 8791 -S          # terminal 1: the mock server
  python3 tools/mock_twitch.py --mock 127.0.0.1:8791      # terminal 2: the bridge, on --port (default 8814)
  twitch event trigger channel.hype_train.begin --transport=websocket --version=2 ...   # terminal 3

It makes a throwaway config folder holding a FAKE sign-in (all scopes, user id 12826), serves the token check
on a local port instead of id.twitch.tv, points EventSub at the mock server (TUNIC_TWITCH_MOCK_EVENTSUB) and
runs tools/live_bridge.py with --twitch. Nothing here talks to Twitch; the fake token is worthless.
Other arguments go to live_bridge.py. Details: the README's "Rainbow during a hype train".
"""
import argparse, json, os, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from bridge import twitch_auth   # noqa: E402

USER_ID, LOGIN = '12826', 'mockstreamer'


class Validate(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({'client_id': twitch_auth.CLIENT_ID, 'login': LOGIN, 'user_id': USER_ID,
                           'scopes': twitch_auth.SCOPES.split()}).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--mock', default='127.0.0.1:8791', help="the Twitch CLI mock server's host:port (default %(default)s)")
    a, rest = p.parse_known_args()
    os.environ['TUNIC_TWITCH_MOCK_EVENTSUB'] = a.mock
    check = ThreadingHTTPServer(('127.0.0.1', 0), Validate)
    threading.Thread(target=check.serve_forever, daemon=True).start()
    twitch_auth.VALIDATE_URL = 'http://127.0.0.1:%d/validate' % check.server_port
    config = tempfile.mkdtemp(prefix='tunic-mock-twitch-')
    twitch_auth.TokenStore(os.path.join(config, 'twitch_token.json')).save({
        'client_id': twitch_auth.CLIENT_ID, 'access_token': 'mock', 'refresh_token': 'mock', 'login': LOGIN,
        'user_id': USER_ID, 'scopes': twitch_auth.SCOPES.split()})
    print('Mock Twitch run: EventSub at %s, fake sign-in in %s' % (a.mock, config))
    import live_bridge
    sys.argv = ['live_bridge.py', '--twitch', '--config-dir', config] + rest
    live_bridge.main()


if __name__ == '__main__':
    main()
