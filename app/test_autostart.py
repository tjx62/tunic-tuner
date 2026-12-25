"""Autostart against a fake registry and a temporary folder: nothing real is touched."""
import tempfile, unittest
from pathlib import Path

from app import autostart


class FakeRegistry(dict):
    def set(self, name, value):
        self[name] = value

    def delete(self, name):
        self.pop(name, None)


class WindowsTests(unittest.TestCase):
    def setUp(self):
        self.registry = FakeRegistry(Other='keep')
        self.auto = autostart.WindowsAutostart([r'C:\Users\Tunic Fan\Documents\TunicBridge\TunicBridge.exe'], self.registry)

    def test_enable_disable(self):
        self.assertIsNone(self.auto.command())
        self.auto.enable()
        self.assertEqual(self.registry['TunicBridge'], r'"C:\Users\Tunic Fan\Documents\TunicBridge\TunicBridge.exe"')
        self.auto.disable()
        self.auto.disable()     # twice is fine
        self.assertEqual(self.registry, {'Other': 'keep'})

    def test_sync(self):
        self.registry.set('TunicBridge', 'old.exe')
        autostart.sync(self.auto, False)            # another copy's entry stays
        self.assertEqual(self.auto.command(), 'old.exe')
        autostart.sync(self.auto, True)             # a moved exe is picked up
        self.assertEqual(self.auto.command(), self.auto.mine)
        autostart.sync(self.auto, False)
        self.assertIsNone(self.auto.command())
        autostart.sync(None, True)


class LinuxTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / 'autostart'

    def test_enable_disable(self):
        auto = autostart.XdgAutostart(['/opt/my apps/TunicBridge'], self.folder)
        self.assertIsNone(auto.command())
        auto.enable()
        text = (self.folder / 'tunic-bridge.desktop').read_text(encoding='utf-8')
        self.assertTrue(text.startswith('[Desktop Entry]\nType=Application\n'))
        self.assertIn('\nExec="/opt/my apps/TunicBridge"\n', text)
        self.assertEqual(auto.command(), auto.mine)
        auto.disable()
        auto.disable()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_exec_quoting(self):
        auto = autostart.XdgAutostart(['/a/$b/50%/q"q'], self.folder)
        self.assertEqual(auto.mine, r'"/a/\\$b/50%%/q\\"q"')
        with self.assertRaises(OSError):
            autostart.XdgAutostart(['a\nExec=evil'], self.folder).enable()


class DefaultTests(unittest.TestCase):
    def test_per_platform(self):
        linux = autostart.default('linux', {'XDG_CONFIG_HOME': '/x'})
        self.assertEqual(linux.path, Path('/x/autostart/tunic-bridge.desktop'))
        self.assertIsInstance(autostart.default('win32'), autostart.WindowsAutostart)
        self.assertIsNone(autostart.default('darwin'))

    def test_launch_args(self):
        # the one-folder Windows build: sys.executable is the exe inside the unzipped folder
        exe = r'C:\Users\Tunic Fan\Documents\TunicBridge\TunicBridge.exe'
        self.assertEqual(autostart.launch_args('win32', True, exe), [exe])
        self.assertEqual(autostart.launch_args('linux', True, '/opt/TunicBridge'), ['/opt/TunicBridge'])
        self.assertEqual(autostart.launch_args('linux', False, '/usr/bin/python3'),
                         ['/usr/bin/python3', str(autostart.SCRIPT)])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'pythonw.exe').touch()
            self.assertEqual(autostart.launch_args('win32', False, str(Path(tmp) / 'python.exe'))[0],
                             str(Path(tmp) / 'pythonw.exe'))


if __name__ == '__main__':
    unittest.main()
