"""Tests for how a tagged plan/report .md renders for a Slack --file post
(run: python3 -m unittest discover tests)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/skills/journaling/scripts"))
from status_render import render_markdown_post  # noqa: E402

PLAN = """# Plan · Tue 17 Nov

## ⭐ Priority
- Ship retry backoff https://github.com/acme/api/pull/12 🟢 approved — with Alice
- Billing webhooks https://github.com/acme/billing/pull/80 🟡 in review 🟠 CI failing `needs-qa`

## 🔨 Next
- Flaky export https://github.com/acme/api/issues/41 🔵 open
- Untagged idea
"""


class PlanPostRenderTest(unittest.TestCase):
    def test_links_carry_emoji_only_and_legend_follows_the_list(self):
        self.assertEqual(
            render_markdown_post(PLAN),
            "*Plan · Tue 17 Nov*\n"
            "\n"
            "*⭐ Priority*\n"
            "- Ship retry backoff <https://github.com/acme/api/pull/12|api#12> 🟢 — with Alice\n"
            "- Billing webhooks <https://github.com/acme/billing/pull/80|billing#80> 🟡 🟠 `needs-qa`\n"
            "\n"
            "*🔨 Next*\n"
            "- Flaky export <https://github.com/acme/api/issues/41|api#41> 🔵\n"
            "- Untagged idea\n"
            "\n"
            "🟢 approved   🟡 in review   🔵 open   🟠 CI failing",
        )

    def test_shared_circle_states_share_one_legend_entry(self):
        md = ("- A https://github.com/acme/api/pull/3 🟣 merged\n"
              "- B https://github.com/acme/api/issues/4 🟣 completed\n")
        self.assertTrue(render_markdown_post(md).endswith("\n\n🟣 merged/completed"))

    def test_untagged_report_renders_without_legend(self):
        md = "# Report\n\n- Did **things** https://github.com/acme/api/pull/9\n"
        self.assertEqual(
            render_markdown_post(md),
            "*Report*\n\n- Did *things* <https://github.com/acme/api/pull/9|api#9>",
        )


if __name__ == "__main__":
    unittest.main()
