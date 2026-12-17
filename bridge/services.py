"""The services a bridge runs, set up in one place: tools/live_bridge.py and the Tunic Bridge app both call this.

build_services() takes plain options (what the CLI's flags and the app's settings hold) and returns the game
outputs, the Core and the Twitch service. A busy Sail or Project64 port only turns that output off; the reason
comes back in `warnings`. Nothing here prints or logs: the caller decides where the lines go.
"""
from .core import Core
from .outputs import AZAHAR_PORT, PJ64_PORT, SAIL_PORT, Azahar, Pj64, RetroArch, Sail
from .twitch_auth import CLIENT_ID
from .twitch_service import TwitchService


class Services:
    """ra, azahar, sail (None = off), pj64 (None = off), core, twitch, bind, warnings (lines for stderr or the log)."""

    def __init__(self, bind):
        self.bind = bind
        self.ra = self.azahar = self.sail = self.pj64 = self.core = self.twitch = None
        self.warnings = []

    def waiting_lines(self):
        """What the bridge says once it listens (the HTTP line is the caller's)."""
        lines = []
        if self.sail:
            lines.append('Waiting for Ship of Harkinian (Sail) on %s:%d' % (self.bind, self.sail.port))
        if self.pj64:
            lines.append('Waiting for the Project64 script on %s:%d' % (self.bind, self.pj64.port))
        return lines

    def connect_twitch(self):
        """Start reading chat when a sign-in is saved: the channel read, or None when not signed in."""
        if not self.twitch.auth.signed_in():
            return None
        self.twitch.connect()
        return self.twitch.status()['channel']


def build_services(retroarch='127.0.0.1:55355', azahar='127.0.0.1:%d' % AZAHAR_PORT, bind='127.0.0.1',
                   sail_port=SAIL_PORT, pj64_port=PJ64_PORT, twitch_channel=None, twitch_client_id=CLIENT_ID,
                   config_dir=None, state=None, twitch_factory=TwitchService):
    """`retroarch` and `azahar` are host:port text (a missing part takes the default). Port 0 = off.
    `twitch_channel` is already cleaned (bridge.clean_channel). `config_dir` None = the shared default folder."""
    s = Services(bind)
    host, _, port = retroarch.partition(':')
    s.ra = RetroArch(host or '127.0.0.1', int(port or 55355))
    host, _, port = azahar.partition(':')
    s.azahar = Azahar(host or '127.0.0.1', int(port or AZAHAR_PORT))
    if sail_port:
        try:
            s.sail = Sail(bind, sail_port)
        except OSError as e:
            s.warnings.append('Sail port %d not available (%s): Ship of Harkinian live update is off' % (sail_port, e))
    if pj64_port:
        try:
            s.pj64 = Pj64(bind, pj64_port)
        except OSError as e:
            s.warnings.append('PJ64 port %d not available (%s): Project64 live update is off' % (pj64_port, e))
    s.core = Core(s.ra, s.sail, state, azahar=s.azahar, pj64=s.pj64)
    s.twitch = twitch_factory(s.core, config_dir=config_dir, client_id=twitch_client_id, channel=twitch_channel)
    return s
