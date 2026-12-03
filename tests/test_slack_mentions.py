"""Slack mention tokens (<#C…>, <@U…>, <!here>) post as real links, not literal text
(run: python3 -m unittest discover tests)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/skills/journaling/scripts"))
from status_render import annotate, build_blocks, render_markdown_post  # noqa: E402

DRAFT = (
    "*Status update · Thu Dec 3*\n"
    "*✅ Done*\n"
    "• Guide sent for comments in <#C0123456789> and <#C0987654321|team-dev>\n"
    "• Asked <@U0123456789> and <!subteam^S0123456789> <!here>\n"
)


def _list_items(blocks):
    rich = [b for b in blocks if b["type"] == "rich_text"][0]
    lst = [e for e in rich["elements"] if e["type"] == "rich_text_list"][0]
    return [item["elements"] for item in lst["elements"]]


class MentionBlocksTest(unittest.TestCase):
    def test_channel_mentions_become_channel_elements(self):
        first, _ = _list_items(build_blocks(DRAFT, {}))
        self.assertEqual(first, [
            {"type": "text", "text": "Guide sent for comments in "},
            {"type": "channel", "channel_id": "C0123456789"},
            {"type": "text", "text": " and "},
            {"type": "channel", "channel_id": "C0987654321"},
        ])

    def test_user_group_and_broadcast_mentions_become_their_elements(self):
        _, second = _list_items(build_blocks(DRAFT, {}))
        self.assertEqual(second, [
            {"type": "text", "text": "Asked "},
            {"type": "user", "user_id": "U0123456789"},
            {"type": "text", "text": " and "},
            {"type": "usergroup", "usergroup_id": "S0123456789"},
            {"type": "text", "text": " "},
            {"type": "broadcast", "range": "here"},
        ])

    def test_channel_mention_in_a_section_title(self):
        blocks = build_blocks("*Plan · Thu 3 Dec*\n*<#C0123456789|team-dev>*\n- Item\n", {})
        rich = [b for b in blocks if b["type"] == "rich_text"][0]
        self.assertEqual(rich["elements"][0]["elements"],
                         [{"type": "channel", "channel_id": "C0123456789", "style": {"bold": True}}])


class MentionFallbackTest(unittest.TestCase):
    def test_mrkdwn_fallback_keeps_mentions_unescaped(self):
        self.assertIn("<#C0987654321|team-dev>", annotate(DRAFT, {}, style="slack"))
        self.assertIn("<@U0123456789>", annotate(DRAFT, {}, style="slack"))

    def test_markdown_post_keeps_channel_mentions_in_headings(self):
        self.assertEqual(render_markdown_post("## <#C0123456789|team-dev>\n- Item\n"),
                         "*<#C0123456789|team-dev>*\n- Item")


if __name__ == "__main__":
    unittest.main()
