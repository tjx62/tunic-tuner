"""Start the app when the user signs in. Standard library only.

Windows: a value under HKCU\\...\\CurrentVersion\\Run. Linux: an XDG autostart .desktop file. Both have the
same small interface (command() / enable() / disable()), and the registry is passed in, so tests use fakes."""
import os, subprocess, sys
from pathlib import Path

from app import settings

NAME = 'TunicBridge'
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
DESKTOP_NAME = 'tunic-bridge.desktop'
SCRIPT = Path(__file__).resolve().parent / 'bridge_app.py'


def launch_args(platform=None, frozen=None, executable=None):
    """The command that starts this app again: the exe itself, or Python and bridge_app.py."""
    platform = platform or sys.platform
    frozen = getattr(sys, 'frozen', False) if frozen is None else frozen
    executable = executable or sys.executable
    if frozen:
        return [executable]
    if platform == 'win32':         # pythonw opens no console window
        windowless = Path(executable).with_name('pythonw.exe')
        if windowless.exists():
            executable = str(windowless)
    return [executable, str(SCRIPT)]


class WinRegistry:
    """The user's Run key. winreg only exists on Windows, so it is imported when used."""

    def get(self, name):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                return winreg.QueryValueEx(key, name)[0]
        except FileNotFoundError:
            return None

    def set(self, name, value):
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    def delete(self, name):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass


class WindowsAutostart:
    label = 'Start with Windows'

    def __init__(self, args, registry=None):
        self.mine = subprocess.list2cmdline(args)
        self.registry = registry or WinRegistry()

    def command(self):
        """What is registered now, or None."""
        return self.registry.get(NAME)

    def enable(self):
        self.registry.set(NAME, self.mine)

    def disable(self):
        self.registry.delete(NAME)


def _exec_arg(arg):
    """One argument of a .desktop Exec line, quoted as the Desktop Entry spec says."""
    if '\n' in arg or '\r' in arg:
        raise OSError('cannot autostart from a path with a line break')
    for char in ('\\', '"', '`', '$'):      # inside quotes; the backslash first
        arg = arg.replace(char, '\\' + char)
    # then the file's own string escaping (backslashes again), and % starts a field code
    return '"%s"' % arg.replace('\\', '\\\\').replace('%', '%%')


class XdgAutostart:
    label = 'Start when I sign in'

    def __init__(self, args, folder):
        self.args = list(args)
        self.path = Path(folder) / DESKTOP_NAME

    @property
    def mine(self):
        return ' '.join(_exec_arg(a) for a in self.args)

    def command(self):
        try:
            text = self.path.read_text(encoding='utf-8')
        except (OSError, UnicodeError):
            return None
        return next((line[5:] for line in text.splitlines() if line.startswith('Exec=')), None)

    def enable(self):
        text = '[Desktop Entry]\nType=Application\nName=Tunic Bridge\nExec=%s\nTerminal=false\n' % self.mine
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding='utf-8')

    def disable(self):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def default(platform=None, env=None):
    """This system's autostart, or None where there is none."""
    platform = platform or sys.platform
    if platform == 'win32':
        return WindowsAutostart(launch_args(platform))
    if platform.startswith('linux'):
        # the same base folder as the settings: $XDG_CONFIG_HOME or ~/.config
        return XdgAutostart(launch_args(platform), settings.config_dir(platform, env).parent / 'autostart')
    return None


def sync(auto, wanted):
    """At start, make the system agree with the settings file; raises OSError.

    On: (re)register, so a moved exe is picked up. Off: remove only an entry that starts this very copy, so a
    second copy with its own settings does not undo the first one's."""
    if auto is None:
        return
    if wanted:
        auto.enable()
    elif auto.command() == auto.mine:
        auto.disable()
