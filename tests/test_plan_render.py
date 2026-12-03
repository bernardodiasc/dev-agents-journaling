"""Tests for how a tagged plan/report .md renders for a Slack --file post
(run: python3 -m unittest discover tests)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/skills/journaling/scripts"))
from github_status import ItemStatus  # noqa: E402
from status_render import plan_subtitle, render_markdown_payload, render_markdown_post  # noqa: E402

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


LIVE = {
    "https://github.com/acme/api/pull/12": ItemStatus("pr", "api#12", "🟣", "merged"),
    "https://github.com/acme/billing/pull/80": ItemStatus("pr", "billing#80", "🟡", "in review"),
    "https://github.com/acme/api/issues/41": ItemStatus("issue", "api#41", "🔵", "open"),
}


class PlanBlocksTest(unittest.TestCase):
    """A plan .md posts as the same Block Kit message a status update does."""

    def payload(self, md, **kw):
        return render_markdown_payload(md, statuses=LIVE, **kw)

    def test_header_subtitle_list_and_legend_like_a_status_update(self):
        md = PLAN.replace("# Plan · Tue 17 Nov\n", "# Plan · Tue 17 Nov\n_Continuing billing webhooks_\n")
        blocks = self.payload(md)["blocks"]
        self.assertEqual([b["type"] for b in blocks], ["header", "context", "rich_text", "context"])
        self.assertEqual(blocks[0]["text"]["text"], "Plan · Tue 17 Nov")
        self.assertEqual(blocks[1]["elements"][0]["text"], "Continuing billing webhooks")
        self.assertEqual(blocks[-1]["elements"][0]["text"], "🟣 merged   🟡 in review   🔵 open")

    def test_context_flag_overrides_the_subtitle_line(self):
        blocks = self.payload("# Plan\n_From the file_\n\n## Next\n- Item\n", context="From the flag")["blocks"]
        self.assertEqual(blocks[1]["elements"][0]["text"], "From the flag")
        self.assertNotIn("From the file", str(blocks))

    def test_live_status_replaces_the_saved_tag(self):
        blocks = self.payload(PLAN)["blocks"]
        first = blocks[1]["elements"][1]["elements"][0]["elements"]
        self.assertEqual(first[1:3], [{"type": "link", "url": "https://github.com/acme/api/pull/12", "text": "api#12"},
                                      {"type": "text", "text": " 🟣"}])

    def test_fallback_text_is_the_compact_post_with_live_circles(self):
        text = self.payload(PLAN)["text"]
        self.assertIn("<https://github.com/acme/api/pull/12|api#12> 🟣 — with Alice", text)
        self.assertTrue(text.endswith("🟣 merged   🟡 in review   🔵 open"))


GROUPED = """# Plan · Thu 3 Dec

## <#C0123456789|team-dev>
Billing webhooks and the export job.
### 🔨 Next
- Flaky export https://github.com/acme/api/issues/41 🔵 open

---

## Others
### 🙋 On me
- Review the docs PR
"""


class PlanShapeTest(unittest.TestCase):
    """Other shapes the user asks for (scope groups…) render from the same pieces."""

    def test_a_rule_line_splits_the_list_with_a_divider(self):
        blocks = render_markdown_payload(GROUPED, statuses=LIVE, context="c")["blocks"]
        self.assertEqual([b["type"] for b in blocks],
                         ["header", "context", "rich_text", "divider", "rich_text", "context"])

    def test_group_heading_keeps_its_channel_link_and_scope_paragraph(self):
        blocks = render_markdown_payload(GROUPED, statuses=LIVE, context="c")["blocks"]
        first = blocks[2]["elements"]
        self.assertEqual(first[0]["elements"],
                         [{"type": "channel", "channel_id": "C0123456789", "style": {"bold": True}}])
        self.assertIn({"type": "text", "text": "Billing webhooks and the export job."}, first[1]["elements"])

    def test_fallback_text_drops_the_rule_line(self):
        text = render_markdown_payload(GROUPED, statuses=LIVE)["text"]
        self.assertNotIn("---", text)
        self.assertIn("*<#C0123456789|team-dev>*", text)


class PlanSubtitleTest(unittest.TestCase):
    def test_counts_items_per_section_like_a_status_update_context_line(self):
        self.assertEqual(plan_subtitle(PLAN), "2 priority · 2 next")

    def test_sections_repeated_across_groups_add_up_in_first_seen_order(self):
        md = ("# Plan · Thu 3 Dec\n\n## Team\nScope.\n### 🙋 On me\n- A\n### 🔨 Next\n- B\n- C\n"
              "\n---\n\n## Others\n### 🙋 On me\n- D\n### ⏳ Waiting on review\n- E\n")
        self.assertEqual(plan_subtitle(md), "2 on me · 2 next · 1 waiting on review")

    def test_a_written_subtitle_wins(self):
        self.assertIsNone(plan_subtitle("# Plan\n_Hand-written_\n\n## Next\n- A\n"))


if __name__ == "__main__":
    unittest.main()
