#!/usr/bin/env python3
"""Automatically updates dynamic sections in README.md using the GitHub API."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

USERNAME = "ABHIGYA0205"
GREEDYBEAR_REPO = "GreedyBear-Project/GreedyBear"
README_PATH = Path(__file__).resolve().parents[2] / "README.md"

ICON_PR = (
    '<img src="https://api.iconify.design/lucide/git-pull-request.svg'
    '?color=%237aa2f7&width=16&height=16" alt="" />'
)


def github_get(url: str, token: Optional[str] = None) -> Any:
    """Perform a GET request to the GitHub REST API and return parsed JSON."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-updater",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def replace_section(content: str, tag: str, new_body: str) -> str:
    """Replace content between <!-- DYNAMIC:<tag>:START --> and :END markers."""
    start_marker = f"<!-- DYNAMIC:{tag}:START -->"
    end_marker = f"<!-- DYNAMIC:{tag}:END -->"
    pattern = re.compile(
        rf"({re.escape(start_marker)})\s*.*?\s*({re.escape(end_marker)})",
        re.DOTALL,
    )
    replacement = f"{start_marker}\n{new_body.strip()}\n{end_marker}"
    updated, count = pattern.subn(replacement, content, count=1)
    if count == 0:
        raise ValueError(f"Markers for {tag} not found in README.md")
    return updated


def build_greedybear_line(token: Optional[str]) -> Optional[str]:
    """Fetch live merged and open PR counts for GreedyBear."""
    merged_q = urllib.parse.quote(
        f"is:pr author:{USERNAME} repo:{GREEDYBEAR_REPO} is:merged"
    )
    open_q = urllib.parse.quote(
        f"is:pr author:{USERNAME} repo:{GREEDYBEAR_REPO} is:open"
    )

    try:
        merged_data = github_get(
            f"https://api.github.com/search/issues?q={merged_q}&per_page=1", token
        )
        open_data = github_get(
            f"https://api.github.com/search/issues?q={open_q}&per_page=5", token
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[warn] Could not fetch GreedyBear PRs: {exc}", file=sys.stderr)
        return None

    merged_count = int(merged_data.get("total_count", 0))
    open_items = open_data.get("items", [])

    merged_url = (
        f"https://github.com/{GREEDYBEAR_REPO}/pulls"
        f"?q=is%3Apr+author%3A{USERNAME}+is%3Amerged"
    )
    pr_label = "merged PR" if merged_count == 1 else "merged PRs"

    base = (
        f"- {ICON_PR} **Open-source contributor to "
        f"[GreedyBear](https://github.com/{GREEDYBEAR_REPO})** — "
        f"a threat intelligence platform for honeypot (T-Pot) data: "
        f"[{merged_count} {pr_label}]({merged_url}) covering a TanStack Table v9 "
        f"migration, cached API responses, and feed-statistics fixes"
    )

    if open_items:
        open_links = ", ".join(
            f"[#{item['number']}]({item['html_url']})" for item in open_items[:3]
        )
        open_label = "open PR" if len(open_items) == 1 else "open PRs"
        return f"{base} — plus {len(open_items)} {open_label} ({open_links})"

    return base


def format_event(event: dict[str, Any]) -> Optional[str]:
    """Format a GitHub public event into a concise markdown list item."""
    etype = event.get("type")
    repo = event.get("repo", {}).get("name", "")
    repo_url = f"https://github.com/{repo}"
    payload = event.get("payload", {})
    date_str = event.get("created_at", "")[:10]

    if etype == "PullRequestEvent":
        action = payload.get("action", "")
        pr = payload.get("pull_request", {})
        if action not in {"opened", "closed", "reopened"}:
            return None
        if action == "closed" and pr.get("merged"):
            action = "merged"
        num = pr.get("number")
        title = pr.get("title", "").strip()
        url = pr.get("html_url", repo_url)
        return f"- `{date_str}` · {action.capitalize()} PR [#{num}]({url}) in [{repo}]({repo_url}) — {title}"

    if etype == "PushEvent":
        commits = payload.get("size", len(payload.get("commits", [])))
        if commits <= 0:
            return None
        branch = payload.get("ref", "").replace("refs/heads/", "")
        noun = "commit" if commits == 1 else "commits"
        return f"- `{date_str}` · Pushed {commits} {noun} to `{branch}` in [{repo}]({repo_url})"

    if etype == "IssuesEvent":
        action = payload.get("action", "")
        if action not in {"opened", "closed"}:
            return None
        issue = payload.get("issue", {})
        num = issue.get("number")
        title = issue.get("title", "").strip()
        url = issue.get("html_url", repo_url)
        return f"- `{date_str}` · {action.capitalize()} issue [#{num}]({url}) in [{repo}]({repo_url}) — {title}"

    if etype == "CreateEvent" and payload.get("ref_type") == "repository":
        return f"- `{date_str}` · Created repository [{repo}]({repo_url})"

    if etype == "ReleaseEvent" and payload.get("action") == "published":
        tag = payload.get("release", {}).get("tag_name", "")
        url = payload.get("release", {}).get("html_url", repo_url)
        return f"- `{date_str}` · Published release [{tag}]({url}) in [{repo}]({repo_url})"

    return None


def build_activity_section(token: Optional[str], limit: int = 5) -> Optional[str]:
    """Fetch recent public GitHub activity for USERNAME."""
    try:
        events = github_get(
            f"https://api.github.com/users/{USERNAME}/events/public?per_page=30",
            token,
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[warn] Could not fetch recent activity: {exc}", file=sys.stderr)
        return None

    lines: list[str] = []
    seen: set[str] = set()
    for event in events:
        formatted = format_event(event)
        if formatted and formatted not in seen:
            seen.add(formatted)
            lines.append(formatted)
        if len(lines) >= limit:
            break

    if not lines:
        return "_No recent public activity found._"
    return "\n".join(lines)


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    token = os.environ.get("GITHUB_TOKEN") or None

    if not README_PATH.exists():
        print(f"[error] README not found at {README_PATH}", file=sys.stderr)
        return 1

    original = README_PATH.read_text(encoding="utf-8")
    updated = original

    if dry_run:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        updated = replace_section(
            updated,
            "FOOTER",
            f'<p align="center"><sub>Auto-updated via GitHub Actions · Last synced: {now}</sub></p>',
        )
        print("[dry-run] Marker replacement check passed.")
        return 0

    greedybear_line = build_greedybear_line(token)
    if greedybear_line:
        updated = replace_section(updated, "GREEDYBEAR", greedybear_line)

    activity_section = build_activity_section(token)
    if activity_section:
        updated = replace_section(updated, "ACTIVITY", activity_section)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    updated = replace_section(
        updated,
        "FOOTER",
        f'<p align="center"><sub>Auto-updated via GitHub Actions · Last synced: {now}</sub></p>',
    )

    if updated != original:
        README_PATH.write_text(updated, encoding="utf-8")
        print("README.md updated.")
    else:
        print("README.md already up to date.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
