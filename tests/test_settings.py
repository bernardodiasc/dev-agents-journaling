"""Tests for non-secret settings read from context/preferences.md
(run: python3 -m unittest discover tests)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/skills/journaling/scripts"))
from _shared.script_utils import list_channel_aliases, resolve_channel_by_name, setting  # noqa: E402

PREFS = """# Journaling preferences
- Slack channel: C0123456789
- Slack channels: team=C0123456780, dev-qa=C0123456781
- Slack user ID: U0123456789
- GitHub owners: acme, beta-co
- Jira base URL: https://acme.atlassian.net
"""

OLD_ENV = """JOURNALING_SLACK_BOT_TOKEN=xoxb-0000-fake-test-token
JOURNALING_SLACK_CHANNEL_ID=C0999999999
JOURNALING_SLACK_CHANNEL_ID_OPS=C0999999998
JOURNALING_GITHUB_OWNERS=old-org
"""


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self._old = os.environ.get("JOURNALING_HOME")
        os.environ["JOURNALING_HOME"] = str(self.home)
        (self.home / "context").mkdir()

    def tearDown(self):
        if self._old is None:
            os.environ.pop("JOURNALING_HOME", None)
        else:
            os.environ["JOURNALING_HOME"] = self._old
        for k in ("JOURNALING_GITHUB_OWNERS", "JOURNALING_SLACK_CHANNEL_ID"):
            os.environ.pop(k, None)

    def write(self, prefs=PREFS, env=""):
        (self.home / "context" / "preferences.md").write_text(prefs)
        (self.home / ".env").write_text(env)

    def test_settings_come_from_preferences(self):
        self.write()
        self.assertEqual(setting("Slack channel"), "C0123456789")
        self.assertEqual(setting("Slack user ID"), "U0123456789")
        self.assertEqual(setting("GitHub owners"), "acme, beta-co")
        self.assertEqual(setting("Jira base URL"), "https://acme.atlassian.net")

    def test_unset_setting_is_none(self):
        self.write(prefs="- Review for: alice\n")
        self.assertIsNone(setting("Slack channel"))

    def test_env_file_and_variables_are_not_read(self):
        self.write(prefs="- Review for: alice\n", env=OLD_ENV)
        os.environ["JOURNALING_GITHUB_OWNERS"] = "env-org"
        os.environ["JOURNALING_SLACK_CHANNEL_ID"] = "C0888888888"
        self.assertIsNone(setting("GitHub owners"))
        self.assertIsNone(setting("Slack channel"))
        self.assertEqual(list_channel_aliases(), [])

    def test_channel_aliases_resolve_case_and_dash_insensitively(self):
        self.write()
        self.assertEqual(resolve_channel_by_name("Team"), "C0123456780")
        self.assertEqual(resolve_channel_by_name("dev_qa"), "C0123456781")
        self.assertIsNone(resolve_channel_by_name("ops"))
        self.assertEqual(list_channel_aliases(), ["DEV_QA", "TEAM"])

    def test_unknown_setting_name_is_rejected(self):
        self.write()
        with self.assertRaises(ValueError):
            setting("Slack bot token")


if __name__ == "__main__":
    unittest.main()
