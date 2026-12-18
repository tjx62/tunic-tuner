import socket, unittest

from bridge import Pj64, Sail
from bridge.services import build_services


class FakeTwitch:
    def __init__(self, core, config_dir=None, client_id=None, channel=None):
        self.core, self.config_dir, self.client_id, self.channel = core, config_dir, client_id, channel


def busy_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    s.listen()
    return s


class ServicesTests(unittest.TestCase):
    def build(self, **kw):
        kw.setdefault('sail_port', 0)
        kw.setdefault('pj64_port', 0)
        s = build_services(twitch_factory=FakeTwitch, **kw)
        for out in (s.sail, s.pj64):
            if out:
                self.addCleanup(out.srv.close)
        return s

    def test_everything_is_wired_to_one_core(self):
        s = self.build(retroarch='10.1.2.3:1111', azahar='10.1.2.4:2222', twitch_channel='abc',
                       twitch_client_id='cid', config_dir='/cfg')
        self.assertEqual((s.ra.addr, s.azahar.addr), (('10.1.2.3', 1111), ('10.1.2.4', 2222)))
        self.assertEqual((s.core.ra, s.core.sail, s.core.azahar, s.core.pj64), (s.ra, None, s.azahar, None))
        self.assertEqual((s.twitch.core, s.twitch.channel, s.twitch.client_id, s.twitch.config_dir), (s.core, 'abc', 'cid', '/cfg'))
        self.assertEqual((s.warnings, s.waiting_lines()), ([], []))

    def test_missing_host_or_port_take_defaults(self):
        s = self.build(retroarch=':', azahar='')
        self.assertEqual((s.ra.addr, s.azahar.addr[1]), (('127.0.0.1', 55355), 45987))

    def test_ports_listen_and_are_announced(self):
        a, b = socket.socket(), socket.socket()     # both held at once, so the two ports differ
        a.bind(('127.0.0.1', 0))
        b.bind(('127.0.0.1', 0))
        sail, pj64 = a.getsockname()[1], b.getsockname()[1]
        a.close()
        b.close()
        s = self.build(sail_port=sail, pj64_port=pj64)
        self.assertIsInstance(s.sail, Sail)
        self.assertIsInstance(s.pj64, Pj64)
        self.assertEqual(s.waiting_lines(), ['Waiting for Ship of Harkinian (Sail) on 127.0.0.1:%d' % s.sail.port,
                                             'Waiting for the Project64 script on 127.0.0.1:%d' % s.pj64.port])
        self.assertEqual((s.core.sail, s.core.pj64), (s.sail, s.pj64))

    def test_a_busy_port_only_turns_that_output_off(self):
        with busy_port() as sail, busy_port() as pj64:
            sail_port = sail.getsockname()[1]
            s = self.build(sail_port=sail_port, pj64_port=pj64.getsockname()[1])
        self.assertEqual((s.sail, s.pj64), (None, None))
        self.assertEqual(len(s.warnings), 2)
        self.assertTrue(s.warnings[0].startswith('Sail port %d not available' % sail_port))
        self.assertTrue(s.warnings[0].endswith('Ship of Harkinian live update is off'))
        self.assertTrue(s.warnings[1].endswith('Project64 live update is off'))
        self.assertIsNotNone(s.core.ra)

    def test_one_busy_port_leaves_the_other(self):
        with busy_port() as pj64:
            s = self.build(sail_port=0, pj64_port=pj64.getsockname()[1])
        self.assertEqual((s.pj64, len(s.warnings)), (None, 1))

    def test_connect_twitch_only_when_signed_in(self):
        s = self.build()
        calls = []

        class Auth:
            on = False
            def signed_in(self): return self.on

        s.twitch.auth = Auth()
        s.twitch.connect = lambda: calls.append('connect')
        s.twitch.status = lambda: {'channel': 'streamer'}
        self.assertIsNone(s.connect_twitch())
        self.assertEqual(calls, [])
        s.twitch.auth.on = True
        self.assertEqual(s.connect_twitch(), 'streamer')
        self.assertEqual(calls, ['connect'])


if __name__ == '__main__':
    unittest.main()
