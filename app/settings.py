"""App settings: a small JSON file in the user's app-data folder. Standard library only."""
import ipaddress, json, os, re, sys
from pathlib import Path

from urllib.parse import urlsplit

from bridge import PJ64_PORT, clean_channel, clean_origin
from bridge.twitch_auth import CLIENT_ID

HOSTED_PICKER_URL = 'https://tunic-tuner.github.io/tunic-tuner/index.html?mode=3d'
PICKER_URL_MAX = 300
LOOPBACK_HOSTS = ('localhost', '127.0.0.1', '::1')

DEFAULTS = {
    'game_target': 'retroarch',          # the bridge API's default target
    'http_port': 8814,                   # the rest mirror tools/live_bridge.py's CLI defaults
    'sail_port': 43384,                  # 0 = Sail off
    'retroarch': '127.0.0.1:55355',
    'azahar': '127.0.0.1:45987',         # Azahar's RPC server
    'start_with_os': False,              # start when the user signs in
    'pj64_port': PJ64_PORT,              # Project64 script connects here; 0 = off
    'bind': '127.0.0.1',                 # address the HTTP port and the game ports listen on
    'twitch_connect_on_start': False,    # read Twitch chat at start (when signed in)
    'twitch_channel': '',                # '' = the signed-in account's channel
    'twitch_client_id': CLIENT_ID,       # your own Twitch app (public client)
    'picker_url': HOSTED_PICKER_URL,     # what "Open picker" opens; its origin is accepted by the bridge
}
TARGETS = ('soh', 'retroarch', 'azahar', 'pj64')


def config_dir(platform=None, env=None):
    platform = platform or sys.platform
    env = os.environ if env is None else env
    if platform == 'win32':
        base = env.get('APPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming')
        return Path(base) / 'TunicBridge'
    base = env.get('XDG_CONFIG_HOME')
    if not base or not base.startswith('/'):       # the XDG spec says to ignore relative paths
        base = os.path.join(env.get('HOME') or os.path.expanduser('~'), '.config')
    return Path(base) / 'tunic-bridge'


def settings_path():
    return config_dir() / 'settings.json'


def _port(value, lowest):
    return type(value) is int and lowest <= value <= 65535


def split_hostport(text):
    """'host:port' -> (host, port); ValueError when it is not one."""
    host, sep, port = text.partition(':')
    if not (sep and host and host.strip() == host and port.isascii() and port.isdigit() and 0 < int(port) <= 65535):
        raise ValueError('expected host:port')
    return host, int(port)


def picker_check(value):
    """(origin, None) for a good Picker address (origin is None for loopback: already allowed), else (None, why)."""
    if type(value) is not str or not value:
        return None, 'must be a web address such as https://example.com/index.html'
    if len(value) > PICKER_URL_MAX:
        return None, 'is too long (at most %d characters)' % PICKER_URL_MAX
    if any(c.isspace() or not c.isprintable() or c == '\\' for c in value):
        return None, 'must not contain spaces, control characters or backslashes'
    try:
        u = urlsplit(value)
        host, port = u.hostname, u.port
    except ValueError:
        return None, 'is not a valid web address'
    if u.scheme not in ('http', 'https') or not host:
        return None, 'must start with https:// (or http:// for localhost)'
    if u.username is not None or u.password is not None or '@' in u.netloc:
        return None, 'must not contain a user name or password'
    if port == 0:
        return None, 'has an invalid port'
    if host in LOOPBACK_HOSTS:
        return None, None
    if u.scheme != 'https':
        return None, 'must use https:// unless it is on localhost, 127.0.0.1 or [::1]'
    origin = 'https://' + host + (':%d' % port if port not in (None, 443) else '')
    try:
        return clean_origin(origin), None
    except ValueError:
        return None, 'has a host name the bridge cannot accept as an origin'


def picker_origin(value):
    """The extra origin the bridge must accept for this Picker address (None: nothing new needed or invalid)."""
    return picker_check(value)[0]


def problem(key, value):
    """Why `value` is not valid for setting `key`, or None when it is."""
    if key == 'game_target':
        return None if value in TARGETS else 'must be "soh", "retroarch", "azahar" or "pj64"'
    if key == 'http_port':
        return None if _port(value, 1) else 'must be a whole number from 1 to 65535'
    if key == 'sail_port':
        return None if _port(value, 0) else 'must be a whole number from 0 to 65535 (0 = off)'
    if key in ('retroarch', 'azahar'):
        try:
            split_hostport(value)
            return None
        except (ValueError, AttributeError):
            return 'must be host:port'
    if key in ('start_with_os', 'twitch_connect_on_start'):
        return None if type(value) is bool else 'must be true or false'
    if key == 'pj64_port':
        return None if _port(value, 0) else 'must be a whole number from 0 to 65535 (0 = off)'
    if key == 'bind':
        try:
            if type(value) is not str:
                raise ValueError
            ipaddress.IPv4Address(value)      # the servers are IPv4 sockets
            return None
        except ValueError:
            return 'must be an IPv4 address such as 127.0.0.1'
    if key == 'twitch_channel':
        if type(value) is not str:
            return 'must be a channel name (empty = your own)'
        try:
            clean_channel(value)
            return None
        except ValueError as e:
            return str(e)
    if key == 'twitch_client_id':
        return None if type(value) is str and re.fullmatch(r'[A-Za-z0-9]{10,64}', value) else 'must be a Twitch Client ID (letters and digits)'
    if key == 'picker_url':
        why = picker_check(value)[1]
        return None if why is None else 'Picker address ' + why
    return 'unknown setting'


def load(path=None):
    """Always returns a full, valid settings dict: anything missing or broken falls back to its default."""
    out = dict(DEFAULTS)
    try:
        data = json.loads(Path(path or settings_path()).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError, RecursionError):
        return out
    if isinstance(data, dict):
        out.update({k: v for k, v in data.items() if k in DEFAULTS and not problem(k, v)})
    return out


def save(values, path=None):
    """Write atomically, so a crash cannot leave half a file."""
    path = Path(path or settings_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(values, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, path)
