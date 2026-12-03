"""Which kind of post went out last: the morning catch-up skips its status update
when the last post already was one (run: python3 -m unittest discover tests)."""

import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/skills/journaling/scripts"))
from status_context import last_post  # noqa: E402


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


class LastPostTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        (self.home / "updates").mkdir()
        (self.home / "plans").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def plan_receipt(self, name: str, posted: str):
        p = self.home / "plans" / name
        p.write_text("posted")
        os.utime(p, (_ts(posted), _ts(posted)))

    def test_nothing_posted_yet(self):
        self.assertIsNone(last_post(self.home))

    def test_a_plan_posted_after_the_last_status_update(self):
        (self.home / "updates" / "status-2026-12-01T234448Z.slack.txt").write_text("posted")
        self.plan_receipt("plan-2026-12-02.slack.txt", "2026-12-02T13:00:00+00:00")
        self.assertEqual(last_post(self.home),
                         ("plan", datetime(2026, 12, 2, 13, 0, tzinfo=timezone.utc)))

    def test_a_status_update_posted_after_the_last_plan(self):
        self.plan_receipt("plan-2026-12-02.slack.txt", "2026-12-02T13:00:00+00:00")
        (self.home / "updates" / "status-2026-12-02T220000Z.slack.txt").write_text("posted")
        self.assertEqual(last_post(self.home),
                         ("status update", datetime(2026, 12, 2, 22, 0, tzinfo=timezone.utc)))

    def test_saved_but_unposted_plans_and_handoffs_dont_count(self):
        self.plan_receipt("handoff-2026-12-03.slack.txt", "2026-12-03T09:00:00+00:00")
        (self.home / "plans" / "plan-2026-12-03.md").write_text("draft")
        self.assertIsNone(last_post(self.home))


if __name__ == "__main__":
    unittest.main()
