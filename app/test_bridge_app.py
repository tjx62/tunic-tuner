"""Single instance, and the entry point run headless (also as a real process)."""
import json, os, signal, subprocess, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

from app import bridge_app, settings, single_instance
from app.test_server import free_port, request

SCRIPT = str(Path(bridge_app.__file__))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {'APPDATA': tmp.name, 'XDG_CONFIG_HOME': tmp.name})
        env.start()
        self.addCleanup(env.stop)
        # main() must not touch this computer's autostart or ask GitHub
        self.auto = mock.Mock(label='x', mine='me')
        self.auto.command.return_value = None
        for patch in (mock.patch.object(bridge_app.autostart, 'default', return_value=self.auto),
                      mock.patch.object(bridge_app.server.UpdateChecker, 'check_async')):
            patch.start()
            self.addCleanup(patch.stop)
        self.path = settings.settings_path()
        self.config = dict(settings.DEFAULTS, http_port=free_port(), sail_port=free_port(), pj64_port=free_port())
        settings.save(self.config, self.path)
        self.url = 'http://127.0.0.1:%d/' % self.config['http_port']


class SingleInstanceTests(Base):
    def test_lock_and_url(self):
        first, second = single_instance.Instance(self.path.parent), single_instance.Instance(self.path.parent)
        self.assertTrue(first.acquire())
        self.assertFalse(second.acquire())
        self.assertIsNone(second.running_url(wait=0))
        first.publish(self.url)
        self.assertEqual(second.running_url(), self.url)
        first.release()
        self.assertTrue(second.acquire())
        self.assertIsNone(second.running_url(wait=0))
        second.release()

    def test_second_launch_opens_the_running_page_and_exits(self):
        first = single_instance.Instance(self.path.parent)
        self.assertTrue(first.acquire())
        self.addCleanup(first.release)
        first.publish('http://127.0.0.1:1234/')          # the running one's URL, not what the settings now say
        opened = []
        with mock.patch.object(bridge_app.server, 'Bridge') as bridge:
            self.assertEqual(bridge_app.main(['--no-tray'], opener=opened.append), 0)
        bridge.assert_not_called()
        self.assertEqual(opened, ['http://127.0.0.1:1234/'])


class MainTests(Base):
    def test_start_status_shutdown(self):
        stop, result = threading.Event(), []
        thread = threading.Thread(target=lambda: result.append(bridge_app.main(['--no-tray'], stop=stop)))
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(stop.set)
        self.assertEqual(single_instance.Instance(self.path.parent).running_url(), self.url)
        code, body = request(self.url + 'status')
        self.assertEqual((code, json.loads(body)['bridge']), (200, True))
        stop.set()
        thread.join(5)
        self.assertEqual(result, [0])
        with self.assertRaises(OSError):
            request(self.url + 'status')
        lock = single_instance.Instance(self.path.parent)
        self.assertTrue(lock.acquire())
        lock.release()

    def test_real_process_and_a_crash_leaves_no_stale_lock(self):
        for _ in range(2):          # the second round starts after the first was killed
            proc = subprocess.Popen([sys.executable, SCRIPT, '--no-tray'], stdout=subprocess.PIPE, text=True)
            try:
                self.assertIn(self.url, proc.stdout.readline())
                self.assertEqual(request(self.url + 'status')[0], 200)
            finally:
                proc.kill()
                proc.communicate(timeout=10)

    @unittest.skipIf(os.name == 'nt', 'Windows cannot send SIGTERM to another process')
    def test_sigterm_is_a_clean_exit(self):
        proc = subprocess.Popen([sys.executable, SCRIPT, '--no-tray'], stdout=subprocess.PIPE, text=True)
        self.addCleanup(proc.kill)
        proc.stdout.readline()
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=10)
        self.assertEqual(proc.returncode, 0)
        self.assertFalse((self.path.parent / 'instance.json').exists())

    def test_start_syncs_autostart_and_checks_for_updates(self):
        settings.save(dict(self.config, start_with_os=True), self.path)
        stop = threading.Event()
        stop.set()
        self.assertEqual(bridge_app.main(['--no-tray'], stop=stop), 0)
        self.auto.enable.assert_called_once_with()
        bridge_app.server.UpdateChecker.check_async.assert_called_once_with()
        self.auto.enable.side_effect = PermissionError('denied')     # a refusal must not stop the app
        self.assertEqual(bridge_app.main(['--no-tray'], stop=stop), 0)

    def test_tray_open_and_quit(self):
        opened = []

        def make_icon(on_open, on_quit, on_picker):
            return mock.Mock(run=lambda: (on_open(), on_quit()))
        with mock.patch.object(bridge_app.tray, 'make_icon', make_icon):
            self.assertEqual(bridge_app.main([], opener=opened.append), 0)
        self.assertEqual(opened, [self.url])

    def test_open_picker_opens_the_saved_address(self):
        opened = []
        bridge_app.open_picker(opened.append, self.path)
        self.assertEqual(opened, [settings.HOSTED_PICKER_URL])
        settings.save(dict(self.config, picker_url='http://localhost:8813/index.html?mode=3d'), self.path)
        bridge_app.open_picker(opened.append, self.path)
        self.assertEqual(opened[-1], 'http://localhost:8813/index.html?mode=3d')

    def test_tray_open_picker_item(self):
        opened = []
        settings.save(dict(self.config, picker_url='https://me.example/p'), self.path)

        def make_icon(on_open, on_quit, on_picker):
            return mock.Mock(run=lambda: (on_picker(), on_quit()))
        with mock.patch.object(bridge_app.tray, 'make_icon', make_icon):
            self.assertEqual(bridge_app.main([], opener=opened.append), 0)
        self.assertEqual(opened, ['https://me.example/p'])

    def test_no_tray_available(self):
        with mock.patch.object(bridge_app.tray, 'make_icon', side_effect=ImportError('no pystray')):
            self.assertEqual(bridge_app.main([]), 1)


if __name__ == '__main__':
    unittest.main()
