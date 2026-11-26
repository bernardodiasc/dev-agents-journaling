# Setup and troubleshooting

## Journaling home

Scripts store data, preferences and `.env` in the *journaling home*, resolved as:

1. `$JOURNALING_HOME` if set;
2. the repo this skill is symlinked from (`<repo>/src/skills/journaling`);
3. `~/.journaling`.

Data dirs (created automatically, gitignored): `entries/`, `plans/`, `reports/`,
`context/`, `updates/`. `.env` is read **only** from the home — never searched for
in parent directories.

Every setting that isn't a secret goes in `context/preferences.md` (gitignored):
Slack channels and user ID, GitHub owners, Jira URL, plus the workflow keys
(review/implement skill, tracking issues, people to review for; format in
`references/workload.md`). `.env` holds only the Slack bot token.

## Install (Claude Code, user-level)

```bash
bash scripts/install-user-skill.sh   # from the repo root: symlinks ~/.claude/skills/journaling
```

## `.env` (in the journaling home; `chmod 600 .env`)

```bash
JOURNALING_SLACK_BOT_TOKEN=xoxb-…                # bot token (the only key read from .env)
```

## Settings in `context/preferences.md`

```markdown
- Slack channel: C0123456789                      # "my channel" — default post target
- Slack channels: team=C0123456780, dev-qa=C0123456781   # optional: --channel-name team
- Slack user ID: U0123456789                      # optional, for <@you> mentions
- GitHub owners: my-org, another-org              # optional: scope GitHub activity
- Jira base URL: https://your-org.atlassian.net   # optional
```

Set one with `python3 $SKILL/scripts/preferences.py --set "Slack channel" C0123456789`.
These are read only from this file: values left in `.env` or in environment
variables are ignored.

Slack app scopes: `chat:write` (post), `channels:history` / `groups:history`
(fetch). Invite the bot to each channel (`/invite @your-bot`).

GitHub: `gh auth status` must show the account that owns the work.

## Common errors

| Error | Fix |
|---|---|
| `no .env in the journaling home` | Create `.env` from `.env.example` in the repo root |
| `set \`Slack channel:\` in context/preferences.md` | Add the default channel (Settings above) or pass `--channel` |
| `not_in_channel` / `channel_not_found` | `/invite @your-bot` in that channel; check the ID |
| `invalid_auth` / `token_revoked` | Regenerate the bot token and update `.env` |
| `missing_scope` | Add the scope in the Slack app config and reinstall it |
| `gh search failed` | `gh auth login`, or pass `--no-github` |
| Wrong period | `status_context.py --since 7d` / `--since 2026-11-03` |
