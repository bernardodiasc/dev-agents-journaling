"""Tests for the "PRs waiting on my review" queue in scripts/status_context.py
(run: python3 -m unittest discover tests)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/skills/journaling/scripts"))
from github_status import has_engaged  # noqa: E402
from status_context import review_queries, search_command, select_review_queue  # noqa: E402


def pr(num, repo="acme/api", draft=False):
    return {"url": f"https://github.com/{repo}/pull/{num}", "isDraft": draft,
            "repository": {"nameWithOwner": repo}}


class ReviewQueriesTest(unittest.TestCase):
    def test_no_query_is_limited_to_a_period(self):
        queries = review_queries(["acme"], ["alice"], ["acme/api"])
        for _why, args in queries:
            self.assertFalse(any(a.startswith(("--created", "--updated")) for a in args), args)
            self.assertFalse(any(">=" in a for a in args), args)

    def test_one_query_per_source(self):
        whys = [why for why, _ in review_queries(["acme"], ["alice", "bob"], ["acme/api"])]
        self.assertEqual(whys, ["review requested", "opened by @alice", "opened by @bob", "open in acme/api"])

    def test_people_and_repos_skip_my_own_prs(self):
        for why, args in review_queries(["acme"], ["alice"], ["acme/api"])[1:]:
            self.assertIn("-author:@me", args, why)


class ReviewForScopeTest(unittest.TestCase):
    def test_people_are_searched_only_in_the_configured_owners(self):
        [(_, args)] = [q for q in review_queries(["acme"], ["alice"], []) if q[0] == "opened by @alice"]
        self.assertEqual(args[args.index("--owner") + 1], "acme")

    def test_without_owners_people_are_searched_in_the_review_repos_owners(self):
        queries = dict(review_queries([], ["alice"], ["acme/api", "acme/docs", "beta-co/site"]))
        args = queries["opened by @alice"]
        owners = [args[i + 1] for i, a in enumerate(args) if a == "--owner"]
        self.assertEqual(owners, ["acme", "beta-co"])

    def test_without_any_owner_people_are_not_searched(self):
        whys = [why for why, _ in review_queries([], ["alice"], [])]
        self.assertEqual(whys, ["review requested"])

    def test_archived_repos_are_excluded_from_every_query(self):
        for why, args in review_queries(["acme"], ["alice"], ["acme/api"]):
            self.assertIn("--archived=false", args[:args.index("--")] if "--" in args else args, why)

    def test_people_prs_outside_the_owners_are_dropped(self):
        found = select_review_queue([("opened by @alice", [pr(1, repo="alice/fork"), pr(12)])],
                                    engaged=set(), owners=["ACME"])
        self.assertEqual(list(found), [pr(12)["url"]])

    def test_review_repos_are_kept_even_outside_the_owners(self):
        found = select_review_queue([("open in beta-co/site", [pr(3, repo="beta-co/site")])],
                                    engaged=set(), owners=["acme"])
        self.assertEqual(list(found), [pr(3, repo="beta-co/site")["url"]])


class SearchCommandTest(unittest.TestCase):
    def test_output_flags_come_before_the_raw_query(self):
        cmd = search_command("prs", ["--repo", "acme/api", "--state", "open", "--", "-author:@me"])
        sep = cmd.index("--")
        self.assertEqual(cmd[sep:], ["--", "-author:@me"])
        self.assertIn("--json", cmd[:sep])
        self.assertIn("--limit", cmd[:sep])

    def test_query_without_separator_keeps_flags_at_the_end(self):
        cmd = search_command("prs", ["--author", "alice"])
        self.assertNotIn("--", cmd)
        self.assertEqual(cmd[:5], ["gh", "search", "prs", "--author", "alice"])


class SelectReviewQueueTest(unittest.TestCase):
    def test_every_open_pr_in_a_watched_repo_is_listed(self):
        found = select_review_queue([("open in acme/api", [pr(12), pr(13)])], engaged=set())
        self.assertEqual(found, {pr(12)["url"]: "open in acme/api", pr(13)["url"]: "open in acme/api"})

    def test_pr_i_reviewed_or_commented_on_is_dropped(self):
        found = select_review_queue([("open in acme/api", [pr(12), pr(13)])], engaged={pr(12)["url"]})
        self.assertEqual(list(found), [pr(13)["url"]])

    def test_drafts_are_dropped_from_people_and_repos(self):
        found = select_review_queue([("opened by @alice", [pr(12, draft=True)]),
                                     ("open in acme/api", [pr(13, draft=True)])], engaged=set())
        self.assertEqual(found, {})

    def test_review_request_stays_even_when_engaged(self):
        found = select_review_queue([("review requested", [pr(12)]), ("open in acme/api", [pr(12)])],
                                    engaged={pr(12)["url"]})
        self.assertEqual(found, {pr(12)["url"]: "review requested"})

    def test_first_reason_wins(self):
        found = select_review_queue([("opened by @alice", [pr(12)]), ("open in acme/api", [pr(12)])],
                                    engaged=set())
        self.assertEqual(found, {pr(12)["url"]: "opened by @alice"})


def node(reviews=(), comments=()):
    return {"reviews": {"nodes": [{"author": {"login": x}} for x in reviews]},
            "comments": {"nodes": [{"author": {"login": x}} for x in comments]}}


class HasEngagedTest(unittest.TestCase):
    def test_review_counts(self):
        self.assertTrue(has_engaged(node(reviews=["bob", "Me-Dev"]), "me-dev"))

    def test_plain_comment_counts(self):
        self.assertTrue(has_engaged(node(comments=["me-dev"]), "me-dev"))

    def test_others_activity_does_not_count(self):
        self.assertFalse(has_engaged(node(reviews=["bob"], comments=["alice"]), "me-dev"))

    def test_missing_data_does_not_count(self):
        self.assertFalse(has_engaged({}, "me-dev"))
        self.assertFalse(has_engaged({"reviews": {"nodes": [{"author": None}]}}, "me-dev"))


if __name__ == "__main__":
    unittest.main()
