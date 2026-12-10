"""App settings: a small JSON file in the user's app-data folder. Standard library only."""
import json, os, sys
from pathlib import Path

DEFAULTS = {
    'game_target': 'retroarch',          # the bridge API's default target
    'http_port': 8814,                   # the rest mirror tools/live_bridge.py's CLI defaults
    'sail_port': 43384,                  # 0 = Sail off
    'retroarch': '127.0.0.1:55355',
    'azahar': '127.0.0.1:45987',         # Azahar's RPC server
    'start_with_os': False,              # start when the user signs in
}
TARGETS = ('soh', 'retroarch', 'azahar')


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


def problem(key, value):
    """Why `value` is not valid for setting `key`, or None when it is."""
    if key == 'game_target':
        return None if value in TARGETS else 'must be "soh", "retroarch" or "azahar"'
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
    if key == 'start_with_os':
        return None if type(value) is bool else 'must be true or false'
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
