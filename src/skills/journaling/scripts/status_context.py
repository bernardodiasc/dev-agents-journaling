"""Collect everything needed to write a status update, in one call (stdlib + ``gh``).

Prints a compact, model-friendly digest:

  1. The period (since → now) and *why* that start was chosen.
  2. GitHub activity for ``@me`` in that period (via the ``gh`` CLI, read-only):
     merged PRs, open PRs (draft / ready), PRs reviewed, issues closed, open issues
     assigned — each with title, ``owner/repo#N`` and URL.
  3. PRs waiting on my review, any age: open ones requesting me, plus open non-draft
     PRs by the GitHub logins in ``Review for:`` or in the ``Review repos:`` of
     ``context/preferences.md`` that I haven't reviewed or commented on yet
     (teammates often request no reviewer). ``Review for`` PRs count only in the
     owners (else the ``Review repos`` owners); archived repos never count.
  4. With ``--notifications``: unread GitHub notifications, split into "on me"
     (review requests, re-reviews, mentions, assignments, my threads) and "watching"
     (subscribed activity, answered requests), with repos outside the owners flagged.
  5. Journal entries (``entries/YYYY-MM-DD.md``) that fall inside the period.

The header also names the last post (``LAST POST: plan, Wed 02 Dec 07:01``): the
morning catch-up skips its status update when that was one and nothing moved since.

Period start (``--since auto``, the default):
  - the timestamp of the newest ``updates/status-*.slack.txt`` (last posted update), else
  - the start of the last working day (Friday when today is Monday).

Nothing is written; nothing is posted. ``gh`` is invoked with an argument list (no
shell), a timeout, and only read-only ``search`` and ``api`` GET calls.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shared.journaling_repo import find_journaling_repo_root
from _shared.path_guard import read_text_limited
from _shared.script_utils import setting
from github_status import canonical, fetch_engaged, fetch_statuses
from notifications import fetch_my_review_states, fetch_threads, html_url, notification_digest
from preferences import get_preference

GH_TIMEOUT_SECONDS = 30
GH_LIMIT = 50
_RECEIPT = re.compile(r"^status-(\d{4}-\d{2}-\d{2})T(\d{2})(\d{2})(\d{2})?Z\.slack\.txt$")
_OWNER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")
_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")
_ENTRY_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
_FIELDS = "number,title,url,repository,isDraft,updatedAt,closedAt"


# --------------------------------------------------------------------------- period

def last_posted_update(repo: Path) -> datetime | None:
    newest: datetime | None = None
    for f in (repo / "updates").glob("status-*.slack.txt"):
        m = _RECEIPT.match(f.name)
        if not m:
            continue
        d, hh, mm, ss = m.group(1), m.group(2), m.group(3), m.group(4) or "00"
        ts = datetime.fromisoformat(f"{d}T{hh}:{mm}:{ss}+00:00")
        if newest is None or ts > newest:
            newest = ts
    return newest


def last_post(repo: Path) -> tuple[str, datetime] | None:
    """``("status update" | "plan", when)`` for the newest post, from the receipts
    (``updates/status-*.slack.txt``; a plan's ``plans/plan-*.slack.txt``, written
    right after its post). None before the first post."""

    candidates: list[tuple[datetime, str]] = []
    status = last_posted_update(repo)
    if status:
        candidates.append((status, "status update"))
    for f in (repo / "plans").glob("plan-*.slack.txt"):
        candidates.append((datetime.fromtimestamp(f.stat().st_mtime, timezone.utc), "plan"))
    if not candidates:
        return None
    when, kind = max(candidates)
    return kind, when


def last_working_day_start(today: date) -> datetime:
    delta = 3 if today.weekday() == 0 else (2 if today.weekday() == 6 else 1)
    day = today - timedelta(days=delta)
    return datetime.combine(day, time.min).astimezone()


def resolve_since(raw: str, repo: Path) -> tuple[datetime, str]:
    if raw == "auto":
        last = last_posted_update(repo)
        if last is not None:
            return last, "last posted status update"
        return last_working_day_start(date.today()), "last working day (no posted update found)"
    m = re.fullmatch(r"(\d+)d", raw)
    if m:
        start = datetime.combine(date.today() - timedelta(days=int(m.group(1))), time.min).astimezone()
        return start, f"last {m.group(1)} days"
    try:
        if len(raw) == 10:
            return datetime.combine(date.fromisoformat(raw), time.min).astimezone(), "explicit date"
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return (dt if dt.tzinfo else dt.astimezone()), "explicit timestamp"
    except ValueError:
        sys.exit("ERROR: --since must be auto, Nd (e.g. 7d), YYYY-MM-DD, or an ISO timestamp.")


# --------------------------------------------------------------------------- github

def search_command(kind: str, args: list[str]) -> list[str]:
    """``gh search`` argv. Output flags go before a bare ``--``: anything after it is
    raw query text, so flags placed there turn into search terms and gh fails."""

    out = ["--json", _FIELDS, "--limit", str(GH_LIMIT)]
    if "--" in args:
        i = args.index("--")
        return ["gh", "search", kind, *args[:i], *out, *args[i:]]
    return ["gh", "search", kind, *args, *out]


def _gh_search(kind: str, args: list[str]) -> list[dict] | None:
    cmd = search_command(kind, args)
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=GH_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if res.returncode != 0:
        return None
    try:
        data = json.loads(res.stdout or "[]")
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, list) else None


def github_activity(since: datetime, owners: list[str]) -> dict[str, list[dict]] | str:
    if shutil.which("gh") is None:
        return "gh CLI not installed — skipping GitHub activity."
    stamp = since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    scope: list[str] = []
    for o in owners:
        scope += ["--owner", o]

    queries = {
        "merged_prs": ("prs", ["--author", "@me", "--merged", "--merged-at", f">={stamp}"]),
        "open_prs": ("prs", ["--author", "@me", "--state", "open", "--updated", f">={stamp}"]),
        "closed_issues": ("issues", ["--assignee", "@me", "--closed", f">={stamp}"]),
        "open_issues": ("issues", ["--assignee", "@me", "--state", "open", "--updated", f">={stamp}"]),
    }
    out: dict[str, list[dict]] = {}
    failures = 0
    for key, (kind, q) in queries.items():
        # owner flags must precede a bare "--" separator
        if "--" in q:
            i = q.index("--")
            args = q[:i] + scope + q[i:]
        else:
            args = q + scope
        items = _gh_search(kind, args)
        if items is None:
            failures += 1
            items = []
        out[key] = items
    if failures == len(queries):
        return "gh search failed (not authenticated? run `gh auth status`) — skipping GitHub activity."
    return out


def _fmt_item(it: dict, statuses: dict) -> str:
    repo = (it.get("repository") or {}).get("nameWithOwner", "?")
    title = " ".join(str(it.get("title", "")).split())
    st = statuses.get(canonical(str(it.get("url", ""))) or "")
    tag = f" [{st.tag()}]" if st and st.tag() else (" [draft]" if it.get("isDraft") else "")
    return f"- {title}{tag} — {repo}#{it.get('number')} — {it.get('url')}"


# --------------------------------------------------------------------------- reviews

_REVIEW_RANK = {"approved": 3, "changes_requested": 2, "commented": 1}
_REVIEW_TAG = {"approved": "✅ approved", "changes_requested": "🔁 changes requested", "commented": "💬 commented"}


def _gh_json(args: list[str]):
    try:
        res = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT_SECONDS, check=False)
        return json.loads(res.stdout) if res.returncode == 0 and res.stdout.strip() else None
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None


def my_reviews(since: datetime, owners: list[str]) -> list[dict]:
    """PRs by others that I reviewed in the period, with my strongest verdict.

    Combines the events feed (real time, has my verdict) with search (complete but
    lags a few minutes behind). Own PRs are excluded (replies in my own threads show
    up as review events too).
    """

    if shutil.which("gh") is None:
        return []
    me = _gh_json(["api", "user", "--jq", "{login: .login}"]) or {}
    login = me.get("login", "")
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", login or ""):
        return []
    found: dict[str, str] = {}  # url -> verdict

    for page in (1, 2, 3):
        events = _gh_json(["api", f"users/{login}/events?per_page=100&page={page}"]) or []
        if not isinstance(events, list) or not events:
            break
        stop = False
        for ev in events:
            ts = datetime.fromisoformat(str(ev.get("created_at", "1970-01-01T00:00:00Z")).replace("Z", "+00:00"))
            if ts < since:
                stop = True
                continue
            if ev.get("type") != "PullRequestReviewEvent":
                continue
            repo = str((ev.get("repo") or {}).get("name", ""))
            num = ((ev.get("payload") or {}).get("pull_request") or {}).get("number")
            verdict = str(((ev.get("payload") or {}).get("review") or {}).get("state", "")).lower()
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not isinstance(num, int):
                continue
            if owners and repo.split("/")[0].lower() not in {o.lower() for o in owners}:
                continue
            url = f"https://github.com/{repo}/pull/{num}"
            if _REVIEW_RANK.get(verdict, 0) >= _REVIEW_RANK.get(found.get(url, ""), 0):
                found[url] = verdict if verdict in _REVIEW_RANK else found.get(url, "")
        if stop:
            break

    stamp = since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    scope = [a for o in owners for a in ("--owner", o)]
    for it in _gh_search("prs", ["--reviewed-by", "@me", "--updated", f">={stamp}", *scope, "--", "-author:@me"]) or []:
        found.setdefault(str(it.get("url", "")), "")

    statuses = fetch_statuses(found)
    out = []
    for url, verdict in found.items():
        st = statuses.get(canonical(url) or "")
        if not st or st.author.lower() == login.lower():
            continue
        out.append({"url": url, "label": st.label, "title": st.title, "author": st.author,
                    "verdict": _REVIEW_TAG.get(verdict, "reviewed"), "status": st.tag()})
    return sorted(out, key=lambda r: r["label"])


def review_owners(owners: list[str], review_repos: list[str]) -> list[str]:
    """Where ``Review for`` people are searched: the configured owners, else the
    owners of the ``Review repos``. Never all of GitHub (personal forks, old orgs)."""

    if owners:
        return owners
    seen: dict[str, str] = {}
    for repo in review_repos:
        seen.setdefault(repo.split("/")[0].lower(), repo.split("/")[0])
    return list(seen.values())


def review_queries(owners: list[str], review_for: list[str],
                   review_repos: list[str]) -> list[tuple[str, list[str]]]:
    """``gh search prs`` arguments for each source of the review queue, with the reason
    shown for its PRs. None is limited to a period: an open PR waits on me whatever
    its age. Archived repos are skipped; ``Review for`` people are searched only in
    ``review_owners`` (and not at all when that is empty)."""

    base = ["--state", "open", "--archived=false"]
    scope = [a for o in owners for a in ("--owner", o)]
    people_scope = [a for o in review_owners(owners, review_repos) for a in ("--owner", o)]
    queries = [("review requested", ["--review-requested", "@me", *base, *scope])]
    if people_scope:
        queries += [(f"opened by @{login}", ["--author", login, *base, *people_scope, "--", "-author:@me"])
                    for login in review_for]
    queries += [(f"open in {repo}", ["--repo", repo, *base, "--", "-author:@me"])
                for repo in review_repos]
    return queries


def _repo_owner(item: dict) -> str:
    name = str((item.get("repository") or {}).get("nameWithOwner") or "")
    if not name:
        m = re.match(r"https://github\.com/([^/]+)/", str(item.get("url", "")))
        name = m.group(1) if m else ""
    return name.split("/")[0].lower()


def select_review_queue(results: list[tuple[str, list[dict]]], engaged: set[str],
                        owners: list[str] | None = None) -> dict[str, str]:
    """URL -> reason for the PRs waiting on me. A review request always counts (it may
    be a re-review); PRs from ``Review for`` people and ``Review repos`` count when
    they aren't drafts and I haven't reviewed or commented on them (``engaged``).
    ``Review for`` PRs outside ``owners`` (when given) are dropped. The first reason
    found wins."""

    allowed = {o.lower() for o in owners or []}
    found: dict[str, str] = {}
    for why, items in results:
        requested = why == "review requested"
        for it in items:
            url = str(it.get("url", ""))
            if not url or url in found:
                continue
            if not requested and (it.get("isDraft") or (canonical(url) or url) in engaged):
                continue
            if why.startswith("opened by @") and allowed and _repo_owner(it) not in allowed:
                continue
            found[url] = why
    return found


def review_queue(owners: list[str], review_for: list[str], review_repos: list[str]) -> list[dict]:
    """Open PRs waiting on my review: requested from me, or opened by people I review
    for or in repos I help review, any age, that I haven't reviewed or commented on."""

    if shutil.which("gh") is None:
        return []
    results = [(why, _gh_search("prs", q) or []) for why, q in review_queries(owners, review_for, review_repos)]
    login = str((_gh_json(["api", "user", "--jq", "{login: .login}"]) or {}).get("login", ""))
    engaged = fetch_engaged((str(it.get("url", "")) for _, items in results for it in items), login)
    found = select_review_queue(results, engaged, review_owners(owners, review_repos))

    statuses = fetch_statuses(found)
    out = []
    for url, why in found.items():
        st = statuses.get(canonical(url) or "")
        if st:
            out.append({"url": url, "label": st.label, "title": st.title, "author": st.author,
                        "why": why, "status": st.tag()})
    return sorted(out, key=lambda r: r["label"])


def notifications(owners: list[str]) -> dict | str:
    threads = fetch_threads()
    if threads is None:
        return "gh api notifications failed (not authenticated? run `gh auth status`) — skipped."
    login = str((_gh_json(["api", "user", "--jq", "{login: .login}"]) or {}).get("login", ""))
    requested = [u for t in threads if t.get("reason") == "review_requested"
                 for u in [html_url((t.get("subject") or {}).get("url"))] if u]
    mine = fetch_my_review_states(requested, login) if re.fullmatch(r"[A-Za-z0-9-]{1,39}", login) else {}
    return notification_digest(threads, owners, mine)


# --------------------------------------------------------------------------- journal

def journal_entries(repo: Path, since: datetime) -> list[tuple[str, str]]:
    first = since.astimezone().date()
    found: list[tuple[str, str]] = []
    for f in sorted((repo / "entries").glob("*.md")):
        m = _ENTRY_NAME.match(f.name)
        if not m or date.fromisoformat(m.group(1)) < first:
            continue
        found.append((m.group(1), read_text_limited(f, max_bytes=200_000).strip()))
    return found


# --------------------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser(description="Collect status-update context (period + GitHub + journal).")
    ap.add_argument("--since", default="auto", help="auto (default) | Nd | YYYY-MM-DD | ISO timestamp")
    ap.add_argument("--owner", action="append", default=None,
                    help="Limit GitHub to this org/user (repeatable). Default: the `GitHub owners` preference.")
    ap.add_argument("--no-github", action="store_true", help="Skip GitHub activity.")
    ap.add_argument("--notifications", action="store_true",
                    help="Add unread GitHub notifications (morning catch-up).")
    ap.add_argument("--json", action="store_true", help="Emit JSON instead of text.")
    args = ap.parse_args()

    repo = find_journaling_repo_root(Path(__file__))
    since, reason = resolve_since(args.since, repo)

    owners = args.owner
    if owners is None:
        cfg = setting("GitHub owners") or ""
        owners = [o.strip() for o in cfg.split(",") if o.strip()]
    for o in owners:
        if not _OWNER.fullmatch(o):
            sys.exit(f"ERROR: invalid GitHub owner {o!r}.")

    gh = "skipped (--no-github)" if args.no_github else github_activity(since, owners)
    entries = journal_entries(repo, since)
    reviews = None if args.no_github else my_reviews(since, owners)
    review_for = []
    for x in get_preference(repo, "Review for").split(","):
        login = x.strip().lstrip("@")
        if login and not _OWNER.fullmatch(login):
            print(f"WARNING: 'Review for' wants GitHub logins; skipping {login!r}.", file=sys.stderr)
        elif login:
            review_for.append(login)
    review_repos = []
    for x in get_preference(repo, "Review repos").split(","):
        name = x.strip()
        if name and not _REPO.fullmatch(name):
            print(f"WARNING: 'Review repos' wants owner/repo; skipping {name!r}.", file=sys.stderr)
        elif name:
            review_repos.append(name)
    queue = None if args.no_github else review_queue(owners, review_for, review_repos)
    notes = notifications(owners) if args.notifications and not args.no_github else None
    now = datetime.now().astimezone()
    last = last_post(repo)

    if args.json:
        print(json.dumps({
            "since": since.isoformat(), "until": now.isoformat(), "since_reason": reason,
            "owners": owners, "github": gh, "reviews": reviews, "review_queue": queue,
            "notifications": notes,
            "last_post": {"kind": last[0], "at": last[1].isoformat()} if last else None,
            "journal": [{"date": d, "text": t} for d, t in entries],
        }, indent=2))
        return

    print(f"PERIOD: {since.strftime('%Y-%m-%d %H:%M %Z')} → {now.strftime('%Y-%m-%d %H:%M %Z')} ({reason})")
    if last:
        print(f"LAST POST: {last[0]}, {last[1].astimezone().strftime('%a %d %b %H:%M %Z')}")
    if owners:
        print(f"GITHUB SCOPE: {', '.join(owners)}")
    print()
    if isinstance(gh, str):
        print(f"GITHUB: {gh}\n")
    else:
        labels = {
            "merged_prs": "Merged PRs (authored)",
            "open_prs": "Open PRs (authored, updated in period)",
            "closed_issues": "Issues closed (assigned)",
            "open_issues": "Open issues (assigned, updated in period)",
        }
        statuses = fetch_statuses(it.get("url", "") for items in gh.values() for it in items)
        for key, label in labels.items():
            items = gh.get(key, [])
            print(f"## {label}: {len(items)}")
            for it in items:
                print(_fmt_item(it, statuses))
            print()
    if reviews is not None:
        print(f"## PRs I reviewed (others'): {len(reviews)}")
        for r in reviews:
            print(f"- {r['title']} [my review: {r['verdict']}] [PR: {r['status']}] — @{r['author']} — {r['label']} — {r['url']}")
        print()
    if queue is not None:
        print(f"## PRs waiting on my review (open): {len(queue)}")
        for r in queue:
            print(f"- {r['title']} [{r['why']}] [PR: {r['status']}] — @{r['author']} — {r['label']} — {r['url']}")
        print()
    if notes is not None:
        if isinstance(notes, str):
            print(f"## GitHub notifications: {notes}\n")
        else:
            print(f"## GitHub notifications (unread): {len(notes['on_me'])} on me, {len(notes['watching'])} watching")
            for key, label in (("on_me", "On me"), ("watching", "Watching")):
                print(f"### {label}")
                for n in notes[key]:
                    flag = f" [other org: {n['repo'].split('/')[0]}]" if n["other_org"] else ""
                    print(f"- {n['title']} [{n['why']}]{flag} — {n['repo']} — {n['url'] or '(no link)'}")
            print()
    print(f"## Journal entries in period: {len(entries)}")
    for d, text in entries:
        print(f"\n### entries/{d}.md\n{text}")


if __name__ == "__main__":
    main()
