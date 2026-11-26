"""Parse ``context/preferences.md`` (``- Key: value`` lines) in the journaling home."""

from __future__ import annotations

import re
from pathlib import Path

from _shared.path_guard import read_text_limited

REL_PATH = Path("context") / "preferences.md"
LINE = re.compile(r"^- ([^:]+):\s*(.*)$")


def parse(text: str) -> dict[str, str]:
    prefs: dict[str, str] = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if m:
            prefs[m.group(1).strip()] = m.group(2).strip()
    return prefs


def find_key(prefs: dict[str, str], key: str) -> str | None:
    return next((k for k in prefs if k.casefold() == key.casefold()), None)


def get_preference(repo: Path, key: str) -> str:
    """One key's value from the home's preferences file, or "" when unset."""

    path = repo / REL_PATH
    if not path.is_file():
        return ""
    prefs = parse(read_text_limited(path, max_bytes=200_000))
    k = find_key(prefs, key)
    return prefs[k] if k else ""
