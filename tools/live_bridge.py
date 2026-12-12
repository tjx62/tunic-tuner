#!/usr/bin/env python3
"""Tunic Tuner live bridge: browser (HTTP, localhost) -> RetroArch network commands (UDP 55355).

Writes the three tunic colors of Ocarina of Time into the running game
(RetroArch + Mupen64Plus-Next) with WRITE_CORE_MEMORY, after detecting a supported NTSC, PAL or GameCube
build from bridge/n64_versions.py. Python 3 standard library only.

  python tools/live_bridge.py                      # listens on 127.0.0.1:8814, RetroArch on 127.0.0.1:55355
  python tools/live_bridge.py --retroarch 172.20.0.1:55355 --port 8814

Ship of Harkinian: the bridge also LISTENS on 127.0.0.1:43384 (--sail-port). SoH's built-in remote "Sail"
(Network > Sail > Enable) is a TCP client that connects there; messages are JSON, each ended by a NUL byte.
Per tunic the bridge sends `set gCosmetics.Link.<Kokiri|Goron|Zora>Tunic.Value #RRGGBBFF` and `... .Changed 1`.

Azahar (3DS emulator): the bridge talks to its RPC server (--azahar, UDP 45987; in Azahar turn on
Emulation > Configure > Debug > Enable RPC server). It repaints Link's tunic in Ocarina of Time 3D, Europe or
USA (Rev 1), and paints it again after each area change (bridge/oot3d.py). With the tunic mod installed
(mods/oot3d/) it only tells the mod the colors.

Project64 4.x (Windows): the bridge also LISTENS on 127.0.0.1:8815 (--pj64-port). The script
mods/project64/tunic-bridge.js, run inside Project64 (Debugger > Scripts), is a TCP client that connects there and
writes the colors into Ocarina of Time NTSC-U 1.2. Lines like `set kokiri d01818` (see bridge/outputs.py, Pj64).

HTTP API (CORS only for pages served from localhost / 127.0.0.1):
  GET  /status   -> {"bridge": true, "retroarch": true|false, "soh": true|false, "azahar": true|false, "pj64": true|false, "info": "GET_STATUS PLAYING ...",
                    "retroarch_game": {"state": "ready"|"unsupported"|"waiting"|"no_answer", "version": "ntsc-1.2", "message": ...}}
  POST /colors   -> body {"kokiri":"#rrggbb","goron":"#rrggbb","zora":"#rrggbb"}  (any subset)
                    ?target=retroarch (default), ?target=soh, ?target=pj64 or ?target=azahar
                    (501: retroarch, unsupported game version; azahar, not OoT3D Europe or USA)
  POST /restore?target=soh|azahar|pj64 -> the game's own tunic colors again
  GET  /state    -> {"target": "retroarch"|"soh"|"azahar"|"pj64"|null, "colors": {"kokiri": "#rrggbb", ...}}  (last colors applied)

Twitch chat (!tunic commands; sign-in and routes in the README's "Twitch chat" section):
  GET  /twitch/status, POST /twitch/login|logout|connect|disconnect, GET|PUT /chat/config, GET /chat/recent

StreamElements tips (README "Tips"): --streamelements-login asks for your token and saves it, then exits;
--streamelements-logout deletes it. No HTTP route takes or shows it.

The code is in the bridge/ package at the repo root; this file is its command line.
"""
import argparse, getpass, os, sys
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # repo root, for bridge/
from bridge import AZAHAR_PORT, BASE, PJ64_PORT, SAIL_PORT, TUNICS, Azahar, Core, Pj64, RetroArch, Sail, TwitchService, clean_channel, make_handler   # noqa: E402 (BASE, TUNICS: tests)
from bridge.stream_tips import TipTokenStore   # noqa: E402
from bridge.twitch_auth import CLIENT_ID, default_config_dir   # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--port', type=int, default=8814, help='HTTP port for the browser (default 8814)')
    p.add_argument('--bind', default='127.0.0.1', help='address to listen on (default 127.0.0.1)')
    p.add_argument('--retroarch', default='127.0.0.1:55355', help='RetroArch network command host:port')
    p.add_argument('--azahar', default='127.0.0.1:%d' % AZAHAR_PORT, help='Azahar RPC server host:port (default %(default)s)')
    p.add_argument('--sail-port', type=int, default=SAIL_PORT, help='TCP port Ship of Harkinian connects to (default 43384; 0 = off)')
    p.add_argument('--pj64-port', type=int, default=PJ64_PORT, help='TCP port the Project64 script connects to (default %(default)s; 0 = off)')
    p.add_argument('--twitch', action='store_true', help='read Twitch chat from the start (needs an earlier sign-in)')
    p.add_argument('--twitch-channel', help="channel whose chat to read (default: the signed-in account's)")
    p.add_argument('--twitch-client-id', default=CLIENT_ID, help='Client ID of your own Twitch app (public client)')
    p.add_argument('--streamelements-login', action='store_true', help='ask for your StreamElements token, save it and exit')
    p.add_argument('--streamelements-logout', action='store_true', help='delete the saved StreamElements token and exit')
    p.add_argument('--config-dir', help='folder for the sign-ins and chat settings '
                   '(default: %%APPDATA%%\\tunic-picker-bridge or ~/.config/tunic-picker-bridge)')
    a = p.parse_args()
    if a.streamelements_login or a.streamelements_logout:
        store = TipTokenStore(os.path.join(a.config_dir or default_config_dir(), 'streamelements_token.json'))
        if a.streamelements_logout:
            store.delete()
            print('StreamElements token deleted. Restart a running bridge to stop its tips connection.')
            return
        try:
            store.save(getpass.getpass('Paste your StreamElements overlay token or JWT (it stays hidden): '))
        except ValueError as e:
            p.error(str(e))
        print('Saved to %s. Turn on "Tips change colors" in the picker; if the bridge is already running, '
              'press Disconnect and Connect.' % store.path)
        return
    try:
        channel = clean_channel(a.twitch_channel)
    except ValueError as e:
        p.error(str(e))
    host, _, port = a.retroarch.partition(':')
    ra = RetroArch(host or '127.0.0.1', int(port or 55355))
    host, _, port = a.azahar.partition(':')
    azahar = Azahar(host or '127.0.0.1', int(port or AZAHAR_PORT))
    sail = None
    if a.sail_port:
        try:
            sail = Sail(a.bind, a.sail_port)
        except OSError as e:
            print('Sail port %d not available (%s): Ship of Harkinian live update is off' % (a.sail_port, e), file=sys.stderr)
    pj64 = None
    if a.pj64_port:
        try:
            pj64 = Pj64(a.bind, a.pj64_port)
        except OSError as e:
            print('PJ64 port %d not available (%s): Project64 live update is off' % (a.pj64_port, e), file=sys.stderr)
    core = Core(ra, sail, azahar=azahar, pj64=pj64)
    twitch = TwitchService(core, config_dir=a.config_dir, client_id=a.twitch_client_id, channel=channel)
    srv = ThreadingHTTPServer((a.bind, a.port), make_handler(ra, sail, core=core, twitch=twitch))
    print('Tunic Tuner bridge on http://%s:%d -> RetroArch %s:%d (Ctrl+C to stop)' % (a.bind, a.port, ra.addr[0], ra.addr[1]))
    if sail:
        print('Waiting for Ship of Harkinian (Sail) on %s:%d' % (a.bind, sail.port))
    if pj64:
        print('Waiting for the Project64 script on %s:%d' % (a.bind, pj64.port))
    if a.twitch:
        if twitch.auth.signed_in():
            twitch.connect()
            print('Reading Twitch chat of #%s' % twitch.status()['channel'])
        else:
            print('Twitch: not signed in yet. Start the sign-in with POST /twitch/login (see the README).')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
