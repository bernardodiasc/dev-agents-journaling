"""Post a message to Slack using ``chat.postMessage`` (stdlib only).

If ``--file`` points to a ``.md`` (report or plan), posts it as the same Block Kit
message a status update gets: header, grey subtitle, rich-text list with live status
circles, legend. The subtitle is ``--context``, else an ``_italic_`` line under the
title, else (plans) the item counts per section. Compact mrkdwn is the fallback
text, saved as the ``.slack.txt`` sibling (+ ``.blocks.json``), left on disk as a
receipt: its presence indicates the file was posted.

Inline / stdin / non-``.md`` bodies are treated as Slack mrkdwn already; bare GitHub
PR/issue URLs are turned into short ``<url|repo#123>`` links before posting.

``--status-update`` posts a Block Kit message (header, sections, a status chip per
GitHub link, looked up live) with the tagged mrkdwn as notification fallback, and saves
it to ``updates/status-<UTC timestamp>.slack.txt`` (+ ``.blocks.json``) — the next
status update starts from there. ``--no-blocks`` posts the tagged text only.

Link previews (unfurls) are disabled: status updates are link-heavy and one preview
card per PR would bury the message.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shared.journaling_repo import find_journaling_repo_root
from _shared.path_guard import (
    MAX_READ_BYTES_FOR_SLACK_POST,
    read_text_limited,
    resolve_under_repo,
    resolve_write_path_under_repo,
    atomic_write_text,
)
from _shared.script_utils import (
    list_channel_aliases,
    setting,
    load_token,
    resolve_channel_by_name,
    validate_channel_id,
    validate_token_env_var,
)

from render_slack_from_markdown import slackify_links  # noqa: E402
from status_render import plan_subtitle, render_markdown_payload, render_markdown_post, render_payload, settle_saved_draft  # noqa: E402

SLACK_API_URL = "https://slack.com/api/chat.postMessage"
SLACK_PERMALINK_URL = "https://slack.com/api/chat.getPermalink"
DEFAULT_TOKEN_VAR = "JOURNALING_SLACK_BOT_TOKEN"
HTTP_TIMEOUT_SECONDS = 15
# https://api.slack.com/methods/chat.postMessage — text field size limit
SLACK_TEXT_MAX_CHARS = 40_000
_SLACK_USER_ID = re.compile(r"^U[A-Za-z0-9]{8,}$")
_SLACK_THREAD_TS = re.compile(r"^\d{8,20}\.\d{1,10}$")


def _validate_user_id(user_id: str) -> None:
    if not _SLACK_USER_ID.match(user_id):
        sys.exit(
            "ERROR: the `Slack user ID` preference must look like a Slack member ID "
            "(e.g. U0123456789).",
        )


def _validate_thread_ts(thread_ts: str | None) -> None:
    if thread_ts is None:
        return
    if not _SLACK_THREAD_TS.match(thread_ts):
        sys.exit(
            "ERROR: --thread-ts must look like a Slack message timestamp "
            "(e.g. 1711900000.000100).",
        )


def send_message(
    token: str,
    message: str,
    channel: str,
    thread_ts: str | None = None,
    blocks: list | None = None,
) -> dict:
    payload: dict[str, object] = {
        "channel": channel,
        "text": message,
        "unfurl_links": False,
        "unfurl_media": False,
    }
    if thread_ts:
        payload["thread_ts"] = thread_ts
    if blocks:
        payload["blocks"] = blocks

    data = json.dumps(payload).encode()
    req = Request(
        SLACK_API_URL,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            raw = resp.read()
    except (URLError, TimeoutError):
        sys.exit("ERROR: Slack API request failed (network or timeout).")

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        sys.exit("ERROR: Slack API returned a non-JSON response.")


def get_permalink(token: str, channel: str, ts: str) -> str | None:
    """Best-effort permalink for the posted message (None on any failure)."""

    url = f"{SLACK_PERMALINK_URL}?{urlencode({'channel': channel, 'message_ts': ts})}"
    req = Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            data = json.loads(resp.read())
    except (URLError, TimeoutError, json.JSONDecodeError):
        return None
    link = data.get("permalink") if data.get("ok") else None
    return link if isinstance(link, str) and link.startswith("https://") else None


def _resolve_body(repo_root: Path, args: argparse.Namespace) -> tuple[str, Path | None, list | None]:
    """Return (message text, *pending* slack-sibling path or None, blocks or None).

    The sibling is **not written here** — :func:`_write_sibling_receipt` writes it
    right before a successful post so the "exists ⇒ delivered" invariant holds.
    Dry-run renders in-memory and never writes.
    """

    if args.message:
        return slackify_links(args.message), None, None

    if args.file:
        src = resolve_under_repo(repo_root, args.file)
        if src.suffix.lower() == ".md":
            md_text = read_text_limited(src, max_bytes=MAX_READ_BYTES_FOR_SLACK_POST)
            sibling = resolve_write_path_under_repo(
                repo_root, str(src.with_suffix(".slack.txt").relative_to(repo_root)),
            )
            if args.no_blocks:
                return render_markdown_post(md_text), sibling, None
            context = args.context
            if context is None and src.name.startswith("plan-"):
                context = plan_subtitle(md_text)  # "2 on me · 4 next", unless the plan wrote one
            payload = render_markdown_payload(md_text, context=context)
            return payload["text"], sibling, payload["blocks"]
        # Already Slack text (.slack.txt or other) — label bare links, no receipt to write
        return slackify_links(read_text_limited(src, max_bytes=MAX_READ_BYTES_FOR_SLACK_POST)), None, None

    if not sys.stdin.isatty():
        data = sys.stdin.read()
        if len(data) > MAX_READ_BYTES_FOR_SLACK_POST:
            sys.exit(
                f"ERROR: stdin input exceeds max read size ({MAX_READ_BYTES_FOR_SLACK_POST} bytes).",
            )
        return slackify_links(data), None, None

    sys.exit("ERROR: provide a positional message, --file, or pipe stdin.")


def _write_sibling_receipt(sibling: Path, text: str) -> None:
    atomic_write_text(sibling, text)


def _resolve_channel(args: argparse.Namespace, repo: Path) -> str:
    if args.channel_name:
        resolved = resolve_channel_by_name(args.channel_name)
        if resolved:
            return resolved
        aliases = list_channel_aliases()
        hint = ", ".join(aliases) if aliases else "(none configured)"
        sys.exit(
            f"ERROR: --channel-name {args.channel_name!r} not found. "
            f"Available aliases: {hint}. Add them to `Slack channels:` in context/preferences.md (team=C0…, dev-qa=C0…).",
        )
    if args.channel:
        return args.channel
    default = setting("Slack channel")
    if default:
        return default
    sys.exit(
        "ERROR: pass --channel, --channel-name, or set `Slack channel:` in "
        "context/preferences.md (see references/setup.md).",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Post a Slack message (journaling)")
    parser.add_argument(
        "message",
        nargs="?",
        default=None,
        help="Message text (optional if --file or stdin)",
    )
    parser.add_argument(
        "--file",
        "-f",
        default=None,
        help="Read body from file. If a .md is passed, renders sibling .slack.txt first.",
    )
    parser.add_argument(
        "--channel",
        default=None,
        help="Slack channel ID (overrides --channel-name and the `Slack channel` preference)",
    )
    parser.add_argument(
        "--channel-name",
        default=None,
        help="Alias from the `Slack channels` preference (e.g. team, dev-qa, self)",
    )
    parser.add_argument(
        "--prepend-user-mention",
        action="store_true",
        help="Prepend <@USER_ID> using the `Slack user ID` preference",
    )
    parser.add_argument(
        "--thread-ts",
        default=None,
        help="Thread timestamp for threaded replies",
    )
    parser.add_argument(
        "--token-var",
        default=DEFAULT_TOKEN_VAR,
        help="Env var for bot token (SLACK_* or JOURNALING_SLACK_BOT_TOKEN)",
    )
    parser.add_argument(
        "--status-update",
        action="store_true",
        help="After a successful post, save the text to updates/status-<UTC>.slack.txt "
        "(marks the start of the next status update period).",
    )
    parser.add_argument(
        "--no-blocks",
        action="store_true",
        help="With --status-update or a .md --file: post mrkdwn text instead of Block Kit.",
    )
    parser.add_argument(
        "--context",
        default=None,
        help="With --status-update or a .md --file: small grey line under the header "
        "(e.g. period + counts). A .md can carry it as an _italic_ line under its title.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Render (if .md) but do not post; prints the body that would be sent.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print one JSON line with ok, channel, ts (or ok, dry_run for --dry-run)",
    )
    args = parser.parse_args()

    if args.channel and args.channel_name:
        sys.exit("ERROR: use --channel or --channel-name, not both.")

    validate_token_env_var(args.token_var)
    repo = find_journaling_repo_root(Path(__file__))

    if args.status_update and args.file and args.file.lower().endswith(".md"):
        sys.exit("ERROR: --status-update takes the draft as text/stdin, not a .md file.")
    if args.status_update and args.message:
        raw_draft = args.message
    elif args.status_update and not args.file and not sys.stdin.isatty():
        raw_draft = sys.stdin.read()
    else:
        raw_draft = None

    blocks = None
    if raw_draft is not None:
        if len(raw_draft) > MAX_READ_BYTES_FOR_SLACK_POST:
            sys.exit("ERROR: draft too large.")
        payload = render_payload(raw_draft, context=args.context)
        text, pending_sibling = payload["text"], None
        blocks = None if args.no_blocks else payload["blocks"]
    else:
        text, pending_sibling, blocks = _resolve_body(repo, args)

    posted_draft = raw_draft if raw_draft is not None else text  # before any mention
    user_id = setting("Slack user ID")
    if args.prepend_user_mention:
        if not user_id:
            sys.exit(
                "ERROR: --prepend-user-mention requires `Slack user ID:` in context/preferences.md.",
            )
        _validate_user_id(user_id)
        text = f"<@{user_id}>\n\n{text}"

    if not text.strip():
        sys.exit("ERROR: message is empty.")
    if len(text) > SLACK_TEXT_MAX_CHARS:
        sys.exit(
            f"ERROR: message is {len(text)} characters; Slack allows at most "
            f"{SLACK_TEXT_MAX_CHARS}. Post an excerpt or split into multiple messages.",
        )

    if args.dry_run:
        # Dry-run never writes a receipt — "exists ⇒ delivered."
        if args.json:
            payload = {"ok": True, "dry_run": True}
            if pending_sibling is not None:
                payload["would_render"] = str(pending_sibling.relative_to(repo))
            if blocks:
                payload["blocks"] = blocks
                payload["text"] = text
            print(json.dumps(payload, ensure_ascii=False))
        else:
            if pending_sibling is not None:
                print(
                    f"(dry-run) would render → {pending_sibling.relative_to(repo)}",
                    file=sys.stderr,
                )
            print(text)
            if blocks:
                print(f"(dry-run) + {len(blocks)} Block Kit blocks (use --json to see them)", file=sys.stderr)
        return

    channel = _resolve_channel(args, repo)
    validate_channel_id(channel)
    _validate_thread_ts(args.thread_ts)
    token = load_token(args.token_var)
    result = send_message(token, text, channel, args.thread_ts, blocks)

    if result.get("ok"):
        ts = result.get("ts", "")
        channel_out = result.get("channel", channel)
        # Write the receipt *after* a successful post.
        if pending_sibling is not None:
            _write_sibling_receipt(pending_sibling, text)
            if blocks:
                atomic_write_text(pending_sibling.with_name(pending_sibling.name.replace(".slack.txt", ".blocks.json")),
                                  json.dumps(blocks, ensure_ascii=False, indent=2))
        status_receipt = None
        draft_pending = False
        if args.status_update:
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")
            status_receipt = repo / "updates" / f"status-{stamp}.slack.txt"
            atomic_write_text(status_receipt, text)
            # Clear the saved draft only if this post *was* it; another session's
            # pending draft (or an earlier version of this one) stays put.
            draft_pending = settle_saved_draft(posted_draft)
            if blocks:
                atomic_write_text(status_receipt.with_name(status_receipt.name.replace(".slack.txt", ".blocks.json")),
                                  json.dumps(blocks, ensure_ascii=False, indent=2))
        permalink = get_permalink(token, channel_out, ts) if ts else None
        if args.json:
            payload = {"ok": True, "channel": channel_out, "ts": ts, "permalink": permalink}
            if pending_sibling is not None:
                payload["rendered"] = str(pending_sibling.relative_to(repo))
            if status_receipt is not None:
                payload["receipt"] = str(status_receipt.relative_to(repo))
            if draft_pending:
                payload["draft_pending"] = True
            print(json.dumps(payload))
        else:
            if pending_sibling is not None:
                print(f"Rendered → {pending_sibling.relative_to(repo)}")
            if status_receipt is not None:
                print(f"Saved → {status_receipt.relative_to(repo)}")
            print(f"Posted to <#{channel_out}> (ts={ts})")
            if permalink:
                print(f"Link: {permalink}")
            if draft_pending:
                print("Note: a different saved draft is still pending in updates/draft.txt "
                      "(status_render.py --saved shows it; --discard clears it).")
    else:
        error = result.get("error", "unknown")
        print(f"ERROR: Slack API returned error: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
