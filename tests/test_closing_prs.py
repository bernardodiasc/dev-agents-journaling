"""Tests for the linked/closing PR lookup the plan's Next audit uses
(run: python3 -m unittest discover tests)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/skills/journaling/scripts"))
from github_status import audit_line, open_closing_prs  # noqa: E402


def issue(*prs):
    return {"closedByPullRequestsReferences": {"nodes": [
        {"url": f"https://github.com/acme/api/pull/{n}", "state": s, "isDraft": d} for n, s, d in prs]}}


class OpenClosingPrsTest(unittest.TestCase):
    def test_open_and_draft_prs_are_listed(self):
        self.assertEqual(open_closing_prs(issue((34, "OPEN", False), (35, "OPEN", True))),
                         ["https://github.com/acme/api/pull/34", "https://github.com/acme/api/pull/35"])

    def test_closed_and_merged_prs_are_not(self):
        self.assertEqual(open_closing_prs(issue((34, "CLOSED", False), (35, "MERGED", False))), [])

    def test_issue_without_links_has_none(self):
        self.assertEqual(open_closing_prs({}), [])


class AuditLineTest(unittest.TestCase):
    def test_issue_with_open_pr_points_at_the_pr(self):
        line = audit_line("https://github.com/acme/api/issues/12", "Flaky export",
                          ["https://github.com/acme/api/pull/34"])
        self.assertEqual(line, "https://github.com/acme/api/issues/12 Flaky export"
                               " → PR https://github.com/acme/api/pull/34")

    def test_issue_without_pr_says_so(self):
        self.assertEqual(audit_line("https://github.com/acme/api/issues/12", "Flaky export", []),
                         "https://github.com/acme/api/issues/12 Flaky export → no PR")


if __name__ == "__main__":
    unittest.main()
