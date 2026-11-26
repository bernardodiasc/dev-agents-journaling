"""Shared helpers for journaling skill scripts.

Secrets (the Slack token) come from the environment or ``<journaling home>/.env``.
Every other setting (channels, Slack user ID, GitHub owners, Jira URL) lives in
``context/preferences.md`` only; ``.env`` and environment variables are not read
for them.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from _shared.journaling_repo import find_journaling_repo_root
from _shared.preferences_file import get_preference

# Slack token env vars: SLACK_* (team convention) or journaling-specific name.
# Max 256 chars total to prevent ReDoS attacks
_TOKEN_VAR_PATTERN = re.compile(r"^(SLACK_[A-Z0-9_]{1,120}|JOURNALING_SLACK_BOT_TOKEN)$", re.VERBOSE)

# Non-secret settings, read from context/preferences.md (never from .env).
SETTINGS = ("Slack channel", "Slack channels", "Slack user ID", "GitHub owners", "Jira base URL")

# Slack channel IDs are 9-11 characters long; cap at 20 to prevent ReDoS
_CHANNEL_ID_RE = re.compile(r"^[CGD][A-Za-z0-9]{8,19}$")


def validate_token_env_var(var_name: str) -> str:
    if not _TOKEN_VAR_PATTERN.fullmatch(var_name):
        sys.exit(
            "ERROR: --token-var must be SLACK_* or JOURNALING_SLACK_BOT_TOKEN.",
        )
    return var_name


def find_dotenv(start: Path | None = None) -> Path | None:
    """Return ``<journaling home>/.env`` if it exists.

    Deliberately does **not** walk up the directory tree: when the skill is installed
    under ``~/.claude/skills`` an upward search could pick up an unrelated ``.env``
    (e.g. one in the user's home directory) and leak its values into Slack calls.
    ``start`` is accepted for backwards compatibility and ignored.
    """

    candidate = find_journaling_repo_root() / ".env"
    return candidate if candidate.is_file() else None


def _iter_dotenv_pairs(env_path: Path):
    for raw_line in env_path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, value = line.partition("=")
        yield k.strip(), value.strip().strip("'\"")


def setting(name: str) -> str | None:
    """A non-secret setting from ``context/preferences.md``, or ``None`` when unset.

    ``name`` is one of ``SETTINGS``: ``Slack channel`` (default channel ID),
    ``Slack channels`` (``team=C0…, dev-qa=C0…`` aliases), ``Slack user ID``,
    ``GitHub owners`` (comma-separated) and ``Jira base URL``.
    """

    if name not in SETTINGS:
        raise ValueError(f"unsupported setting: {name!r}")
    return get_preference(find_journaling_repo_root(), name) or None


def _normalize_channel_name(name: str) -> str:
    """Normalize a channel alias to upper case with underscores (``dev-qa`` → ``DEV_QA``)."""

    cleaned = name.strip().upper().replace("-", "_").replace(" ", "_")
    # Strip any stray chars that aren't A-Z/0-9/_
    return re.sub(r"[^A-Z0-9_]", "", cleaned)


def load_named_channels() -> dict[str, str]:
    """``{NAME: channel_id}`` from the ``Slack channels:`` preference
    (``team=C0123456780, dev-qa=C0123456781``). Names are normalized to upper case
    with underscores; the default ``Slack channel`` is not included."""

    out: dict[str, str] = {}
    for part in (setting("Slack channels") or "").split(","):
        name, sep, cid = part.partition("=")
        key = _normalize_channel_name(name)
        if sep and key and cid.strip():
            out[key] = cid.strip()
    return out


def resolve_channel_by_name(user_name: str) -> str | None:
    """Look up a channel ID by human-provided alias (``dev-qa`` matches ``dev-qa=``
    or ``dev_qa=`` in ``Slack channels:``). ``None`` when there is no such alias."""

    normalized = _normalize_channel_name(user_name)
    if not normalized:
        return None
    channels = load_named_channels()
    return channels.get(normalized)


def list_channel_aliases() -> list[str]:
    """Sorted alias names from the ``Slack channels:`` preference."""

    return sorted(load_named_channels().keys())


def validate_channel_id(channel: str) -> None:
    """Exit with a helpful error if ``channel`` is not a Slack conversation ID."""

    if not _CHANNEL_ID_RE.match(channel):
        sys.exit(
            "ERROR: channel must be a Slack conversation ID (e.g. C0123456789), "
            "not a channel name.",
        )


def load_token(var_name: str) -> str:
    """Return token from environment or ``<journaling home>/.env``."""

    validate_token_env_var(var_name)
    v = os.environ.get(var_name, "").strip()
    if v:
        # Validate token is not suspiciously short
        if len(v) < 10:
            sys.exit(f"ERROR: {var_name} value is suspiciously short (< 10 chars); check .env or env var.")
        return v

    env_path = find_dotenv()
    if env_path is None:
        sys.exit("ERROR: no .env in the journaling home (see .env.example) and env var not set.")

    # Warn about world-readable .env file (contains secrets)
    try:
        stat_info = env_path.stat()
        if stat_info.st_mode & 0o004:  # Check if world-readable
            import warnings
            warnings.warn(
                f"WARNING: .env file {env_path} is world-readable and contains secrets; "
                "restrict permissions immediately (chmod 600).",
                stacklevel=2,
            )
    except (OSError, AttributeError):
        pass

    for k, value in _iter_dotenv_pairs(env_path):
        if k == var_name and value:
            if len(value) < 10:
                sys.exit(f"ERROR: {var_name} value is suspiciously short (< 10 chars); check .env.")
            return value

    sys.exit(
        f"ERROR: {var_name} not found or empty in .env / environment (see --token-var).",
    )
