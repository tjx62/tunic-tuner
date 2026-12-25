"""The smoke test's helpers, the whole smoke test against the source app, and what packaging added to the app."""
import io, json, os, socket, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

from app import bridge_app, settings, smoke_test
from app.test_bridge_app import Base, SCRIPT


class HelperTests(unittest.TestCase):
    def test_isolated_env_and_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = smoke_test.isolated_env(tmp, {'KEEP': '1'})
            self.assertEqual((env['KEEP'], env['APPDATA'], env['XDG_CONFIG_HOME']), ('1', tmp, tmp))
            folder, port = smoke_test.write_settings(env)
            self.assertEqual(folder.parent, Path(tmp))
            saved = settings.load(folder / 'settings.json')
            self.assertEqual(saved['http_port'], port)
            self.assertEqual(len({0, port, saved['sail_port'], saved['pj64_port']}), 4)   # all different, none off

    def test_check_status(self):
        self.assertTrue(smoke_test.check_status(b'{"bridge": true, "soh": false}')['bridge'])
        for bad in (b'nope', b'[]', b'{"bridge": false}', b'{"bridge": 1}'):
            with self.assertRaises(smoke_test.SmokeError):
                smoke_test.check_status(bad)

    def test_check_twitch_status(self):
        self.assertFalse(smoke_test.check_twitch_status(b'{"signed_in": false, "connected": false}')['signed_in'])
        for bad in (b'nope', b'[]', b'{"signed_in": true, "connected": false}', b'{"signed_in": false}'):
            with self.assertRaises(smoke_test.SmokeError):
                smoke_test.check_twitch_status(bad)

    def test_check_picker_setting(self):
        body = json.dumps({'settings': {'picker_url': settings.HOSTED_PICKER_URL}}).encode()
        self.assertEqual(smoke_test.check_picker_setting(body), settings.HOSTED_PICKER_URL)
        for bad in (b'nope', b'[]', b'{"settings": {"picker_url": "http://x/"}}', b'{"settings": {}}'):
            with self.assertRaises(smoke_test.SmokeError):
                smoke_test.check_picker_setting(bad)

    def test_check_pj64(self):
        with socket.create_server(('127.0.0.1', 0)) as srv:
            port = srv.getsockname()[1]
            smoke_test.check_pj64(port)
        with self.assertRaisesRegex(smoke_test.SmokeError, 'Project64 port'):
            smoke_test.check_pj64(port)

    def test_wait_for_status_gives_up(self):
        url = 'http://127.0.0.1:%d/' % smoke_test.free_port()
        with self.assertRaisesRegex(smoke_test.SmokeError, 'no answer'):
            smoke_test.wait_for_status(url, mock.Mock(poll=lambda: None), 0)
        with self.assertRaisesRegex(smoke_test.SmokeError, 'exited early'):
            smoke_test.wait_for_status(url, mock.Mock(poll=lambda: 3, returncode=3), 5)


class RunTests(unittest.TestCase):
    def main(self, argv):
        with mock.patch('sys.stdout', new_callable=io.StringIO) as out, \
                mock.patch('sys.stderr', new_callable=io.StringIO) as err:
            return smoke_test.main(argv), out.getvalue(), err.getvalue()

    def test_passes_on_the_source_app(self):
        code, out, err = self.main([sys.executable, SCRIPT])
        self.assertEqual(code, 0, out + err)
        self.assertIn('SMOKE TEST PASSED', out)

    def test_fails_on_an_app_that_dies(self):
        code, _, err = self.main([sys.executable, '-c', 'print("boom"); raise SystemExit(2)'])
        self.assertEqual(code, 1)
        self.assertIn('exited early with code 2', err)
        self.assertIn('boom', err)


class WindowedTests(Base):
    """A windowed exe has no stdout/stderr."""

    def test_no_streams_goes_to_the_log(self):
        with mock.patch('sys.stdout', None), mock.patch('sys.stderr', None):
            stop = threading.Event()
            stop.set()
            self.assertEqual(bridge_app.main(['--no-tray'], stop=stop), 0)
            sys.stdout.close()
        self.assertIn(self.url, (self.path.parent / 'app.log').read_text())

    def test_existing_streams_are_kept(self):
        before = sys.stdout, sys.stderr
        bridge_app.ensure_streams(self.path.parent)
        self.assertEqual((sys.stdout, sys.stderr), before)
        self.assertFalse((self.path.parent / 'app.log').exists())

    def test_quit_file_stops_the_tray(self):
        quit_file = self.path.parent / 'quit'
        quit_file.touch()
        stopped = threading.Event()
        icon = mock.Mock(run=lambda: stopped.wait(5), stop=stopped.set)
        with mock.patch.object(bridge_app.tray, 'make_icon', return_value=icon):
            self.assertEqual(bridge_app.main(['--quit-file', str(quit_file)]), 0)
        self.assertTrue(stopped.is_set())


if __name__ == '__main__':
    unittest.main()
