"""Every option of tools/live_bridge.py has an app setting (or is listed below with the reason)."""
import sys, unittest
from pathlib import Path

from app import settings

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import live_bridge   # noqa: E402

# CLI option (argparse dest) -> app setting
MAPPED = {'port': 'http_port', 'bind': 'bind', 'retroarch': 'retroarch', 'azahar': 'azahar',
          'sail_port': 'sail_port', 'pj64_port': 'pj64_port', 'twitch': 'twitch_connect_on_start',
          'twitch_channel': 'twitch_channel', 'twitch_client_id': 'twitch_client_id'}
# Options with no setting, and why. Add to this only with a reason.
ALLOWED = {
    'help': 'argparse',
    # settings page, TP next task: the app gets token routes there (the CLI asks in the terminal)
    'streamelements_login': 'settings page, TP next task',
    'streamelements_logout': 'settings page, TP next task',
    # the app always uses the CLI's default folder, so a sign-in made with the CLI is already there (app/README.md)
    'config_dir': 'the app shares the CLI default folder',
}
# Where an unset CLI option means "empty" in the settings
EMPTY = {'twitch_channel': ''}


class ParityTests(unittest.TestCase):
    def options(self):
        return {a.dest: a for a in live_bridge.build_parser()._actions}

    def test_every_option_has_a_setting_or_a_reason(self):
        missing = sorted(set(self.options()) - set(MAPPED) - set(ALLOWED))
        self.assertEqual(missing, [], 'live_bridge.py options without an app setting: add the setting, or allow it '
                                      'above with a reason')

    def test_the_lists_do_not_go_stale(self):
        self.assertEqual(sorted((set(MAPPED) | set(ALLOWED)) - set(self.options())), [])
        self.assertEqual(sorted(set(MAPPED.values()) - set(settings.DEFAULTS)), [])
        self.assertEqual(set(MAPPED) & set(ALLOWED), set())

    def test_defaults_agree(self):
        options = self.options()
        for dest, key in MAPPED.items():
            default = options[dest].default
            if default is None:
                default = EMPTY[dest]
            self.assertEqual(settings.DEFAULTS[key], default, '%s vs %s' % (dest, key))

    def test_the_apps_values_are_valid_for_the_cli_too(self):
        for key in MAPPED.values():
            self.assertIsNone(settings.problem(key, settings.DEFAULTS[key]), key)


if __name__ == '__main__':
    unittest.main()
