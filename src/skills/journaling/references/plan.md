# Daily plan

A plan is a draft like any post (`references/draft.md`): catch up, show the plan,
save it on the user's yes, post it now or later.

A session that opens the day with "plan my day" starts at `references/workload.md`
→ First steps, which run this flow as their step 4. Come here directly only to plan
ahead or to re-draft inside today's coordinator.

1. **Catch-up** (no files written). Run without `--save`, plus `status_context.py
   --notifications` for open PRs/issues and unread GitHub notifications; they are
   usually today's work.
   - **Channel notes.** Read the user's own journal channel since the last saved
     plan: `fetch_slack_messages.py --since <last plan date>` (full text by
     default; `--format json` for the raw messages). Lines marked `(bot)` are this
     skill's earlier posts. The rest are notes the user left for themselves
     (direction, priorities, "drop X"): treat them as the user's input, the same
     as something said in this conversation.
   - **Today's notes.** Read `context/*-<today>*` (Slack pulls, ticket links saved
     this morning) as the user's input, like channel notes.
   - **GitHub notifications.** "On me" items (review requests, re-reviews,
     mentions, assignments, activity on the user's threads) go to 🙋 On me. A
     re-review is 🙋 even when the PR shows approved: the user's earlier review was
     dismissed or a new round was asked for. "Watching" items enter the plan only
     when they touch today's priority; `[other org: …]` ones stay out.
   - **The day's priority.** If neither the user nor a channel note states one,
     ask once: "What's today's priority?" Put the answer in a `⭐ Priority`
     section at the top of the plan, and mark that item's session ⭐
     (`references/workload.md`).
   - **Reviews waiting on me.** `status_context.py` prints "PRs waiting on my
     review", whatever their age (`--since` doesn't apply): open PRs requesting the
     user, plus every open non-draft PR by the logins in `Review for:` or in the
     `Review repos:` (`context/preferences.md`) that the user hasn't reviewed or
     commented on yet; teammates often request no reviewer. `Review for:` PRs
     count only in the GitHub owners (`GitHub owners:` or `--owner`, else
     the owners of the `Review repos:`), so personal forks and other orgs stay out;
     archived repos never count. Suggest each in 🙋 On me as a review; the user
     drops what isn't their concern.
   ```bash
   python3 $SKILL/scripts/generate_daily_plan.py                 # last 7 days of entries
   python3 $SKILL/scripts/generate_daily_plan.py --lookback 3 --context-file context/slack-C0123456789-2026-11-10-to-2026-11-11.txt
   ```
   Show the plan as a draft ("What a plan says" below), then ask the one question
   from `references/draft.md`.
2. **Save** on confirmation, always through the script:
   - the generated brief: same command plus `--save` → `plans/plan-YYYY-MM-DD.md`;
   - a plan you wrote (from a handoff, or edited with the user): pipe it in with
     `--stdin --save`, tagged first ("What a plan says" below).
   Planning ahead ("plan tomorrow", the evening before): add `--date next` (the
   next working day, so Friday plans Monday) or `--date YYYY-MM-DD`. Without it the
   file is dated by the local clock, which is still the earlier day. Saving never
   overwrites an existing file unless you pass `--replace`; use it only to replace
   that same day's plan.

## What a plan says

A saved plan is the text that gets posted. Its lines follow the status update's
post rules (`references/slack-format.md` → Writing a post): one line per item, outcome
first, ≤ ~3 bare links at the end, state from the script's tags. Only the sections
and what goes in them differ:

- **Only actions.** Sections `⭐ Priority` / `🙋 On me` / `⏳ Waiting on review` /
  `🔨 Next`, the same emoji as the session titles. Drop any that would be empty.
- **🙋 starts with the action**: `Answer review on`, `Re-review`, `Review`,
  `Decide`. Add an em dash for what GitHub can't show: `— your review was dismissed`.
- **⏳ one line per feature**, like any other section: what it is, then its links,
  plus, when the tag doesn't show it, who holds it by team or role
  (`— with security`).
- **Check-ins go in 🙋.** Work stalled on someone else becomes the user's action:
  `Check in on <what> (one message)`. When the user picks it, draft the message
  by `references/slack-format.md` → Writing to colleagues.
- **Audit Next.** Walk every open follow-up the user filed or is assigned (while
  merging, or split out of a review), plus the open children of the tracking or
  map issues (`preferences.md`), and add what's missing, linked. An issue's text
  doesn't show the PRs already working on it, so check every issue first:
  `python3 $SKILL/scripts/github_status.py --closing-prs <issue URL>...` prints each
  with the open PRs linked to it or closing it, or `no PR`. Where one has a PR, list
  the PR (with the issue link) instead of planning the issue as unstarted. Mark each
  blocker with an em dash: `— waiting on an owner`, `— after repo#12 merges`.
- **Focus on the ⭐.** When the day has a priority, Next carries only that
  priority's follow-ups: the open children of its map or tracking issue and the
  follow-ups filed from it. Other scopes wait until the user asks for them; 🙋 On
  me and reviews stay. Without a priority, Next covers every front.
- **No history.** Earlier posts in the channel already carry what happened and why:
  no "where things stand", no recap of yesterday, no reasons, no counts. The post's
  grey line under the header (item counts per section) comes from the script.
- **After a status update.** When the plan follows a status update (the morning
  catch-up), an item carrying on something it reported starts with `Continue` and
  reuses that line's name and links: status `Billing webhooks billing#80` → plan
  `Continue billing webhooks: retries billing#80`. What it reported as done
  stays in the status update.
- **Nothing internal.** Session ids, workflow notes, archive lists and the
  coordinator's tracking tables go in `plans/handoff-YYYY-MM-DD.md`
  (`references/workload.md`), never in the plan.

**Other shapes, on request.** The sections above are the default. When the user asks
for a different shape for a day (scope groups, say: one per workgroup channel plus
`Others`), build that one plan from the same pieces and keep the line rules. Each
piece renders in the Block Kit post: `##` / `###` headings (bold; a channel written
`<#C0123456789|team-dev>` becomes a link), a short paragraph (a group's scope),
bullets, and a `---` line (a divider between groups). The default shape returns
with the next plan.

```markdown
## <#C0123456789|team-dev>
Billing webhooks and the export job.
### 🙋 On me
- Answer review on the export job https://github.com/acme/billing/pull/77

---

## Others
### 🔨 Next
- Cache invalidation for v2 (follow-up) https://github.com/acme/docs/issues/41
```

Tag it before showing and before saving, so every link carries its live state
(`🟢 approved`, `🔴 changes requested`, `🟠 CI failing`…). Re-tagging refreshes old
tags instead of doubling them, so re-run it on a plan saved the evening before.
The saved plan keeps the words; the Slack post shows circles plus a legend:

```bash
python3 $SKILL/scripts/status_render.py --no-save < draft.md \
  | python3 $SKILL/scripts/generate_daily_plan.py --stdin --save
```

Draft (what you write; the tags come from the script):

```markdown
# Plan · Tue 17 Nov

## ⭐ Priority
- Invoice export job https://github.com/acme/billing/issues/5

## 🙋 On me
- Answer review on the billing agents https://github.com/acme/agents/pull/12 https://github.com/acme/agents/pull/13
- Re-review search ranking brief https://github.com/acme/docs/pull/89 — your review was dismissed
- Check in on the risk sign-off (one message) https://github.com/acme/billing/pull/70

## ⏳ Waiting on review
- Per-service database users https://github.com/acme/infra/pull/79
- Billing webhooks (retries, idempotency) https://github.com/acme/billing/pull/76 https://github.com/acme/billing/pull/36 — with security

## 🔨 Next
- Cache invalidation for v2 (follow-up) https://github.com/acme/docs/issues/41
```

The script resolves the journaling home itself, which may be a different checkout
from the session's working directory. In a git worktree, direct file writes to the
main checkout are blocked; the script still reaches it. Run it from `$SKILL` (the
installed path): a copy inside a worktree of this repo treats that worktree as home.

| Flag | Purpose |
|------|---------|
| `--lookback DAYS` | Days of entries to include (default 7) |
| `--context-file PATH` | Embed a context file (Slack dump, link notes) |
| `--stdin` | Save the Markdown piped in, as-is, instead of generating the brief |
| `--save` / `--output PATH` | Write to `plans/plan-YYYY-MM-DD.md` / an explicit path in the journaling home (e.g. `plans/handoff-YYYY-MM-DD.md`) |
| `--date DAY` | Day the plan is for: `today` (default), `next` (next working day) or `YYYY-MM-DD` |
| `--replace` | Allow overwriting an existing file (refused by default) |

Posting a saved plan: `references/post.md`.

Running the day as a coordinator with subsessions, and the daily handoff:
`references/workload.md`.
