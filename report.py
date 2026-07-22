"""GitHub Activity Report - fetch a user's public GitHub activity and summarize it.

Usage:
    python report.py <github-username>

Fetches a GitHub user's public repos, aggregates commit activity over the
last 30 days, and language usage across all repos, then prints a summary
report to the terminal and saves the same report as report.md.

An optional GITHUB_TOKEN environment variable is honored to raise the API
rate limit from 60 to 5000 requests/hour; the tool works without it.
"""

import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

import requests

API_ROOT = "https://api.github.com"
LOOKBACK_DAYS = 30
BAR_CHART_MAX_WIDTH = 40
BAR_CHART_CHAR = "█"  # █
REPORT_FILENAME = "report.md"


# ---------------------------------------------------------------------------
# GitHub API access layer
# ---------------------------------------------------------------------------

def build_session():
    """Create a requests.Session with GitHub's recommended headers.

    Attaches GITHUB_TOKEN from the environment if present, which raises the
    rate limit from 60/hr to 5000/hr per GitHub's docs. Auth is optional -
    the tool works without it, just with a lower ceiling.
    """
    session = requests.Session()
    session.headers.update({
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "github-activity-report",
    })
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        session.headers["Authorization"] = f"Bearer {token}"
    return session


def check_rate_limit_error(response):
    """Raise a clear, actionable error if GitHub's response indicates rate limiting.

    GitHub signals rate limiting with a 403/429 plus X-RateLimit-Remaining: 0,
    rather than a dedicated status code, so we have to check headers explicitly.
    """
    if response.status_code in (403, 429) and response.headers.get("X-RateLimit-Remaining") == "0":
        reset_epoch = int(response.headers.get("X-RateLimit-Reset", 0))
        reset_time = datetime.fromtimestamp(reset_epoch, tz=timezone.utc)
        raise RuntimeError(
            "GitHub API rate limit exceeded. "
            f"Limit resets at {reset_time.strftime('%Y-%m-%d %H:%M:%S UTC')}. "
            "Set a GITHUB_TOKEN environment variable to raise the limit from 60 to 5000 requests/hour."
        )


def get_user(session, username):
    """Fetch the GitHub user profile. Raises ValueError if the username doesn't exist."""
    response = session.get(f"{API_ROOT}/users/{username}")
    check_rate_limit_error(response)
    if response.status_code == 404:
        raise ValueError(f"GitHub user '{username}' does not exist.")
    response.raise_for_status()
    return response.json()


def get_public_repos(session, username):
    """Fetch all public repos owned by the user, following pagination.

    Uses type=owner so this lines up with the user profile's public_repos
    count (which includes forks the user owns).
    """
    repos = []
    url = f"{API_ROOT}/users/{username}/repos"
    params = {"type": "owner", "per_page": 100, "sort": "updated"}

    while url:
        response = session.get(url, params=params)
        check_rate_limit_error(response)
        response.raise_for_status()
        repos.extend(response.json())

        # After the first request, pagination is driven entirely by the Link
        # header (it already encodes page/per_page), so params must be dropped.
        url = response.links.get("next", {}).get("url")
        params = None

    return repos


def get_recent_commits(session, username, repo_name):
    """Fetch commits authored by `username` in `repo_name` within the lookback window.

    Uses the `since` param to let GitHub filter server-side, and `author` to
    restrict to this user's own commits (repos can have multiple contributors).
    """
    since = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).isoformat()
    commits = []
    url = f"{API_ROOT}/repos/{username}/{repo_name}/commits"
    params = {"since": since, "author": username, "per_page": 100}

    while url:
        response = session.get(url, params=params)
        check_rate_limit_error(response)

        # Empty repos return 409 Conflict from the commits endpoint; treat as no commits.
        if response.status_code == 409:
            break
        response.raise_for_status()
        commits.extend(response.json())

        url = response.links.get("next", {}).get("url")
        params = None

    return commits


def get_languages(session, username, repo_name):
    """Fetch the language byte-count breakdown for a single repo."""
    response = session.get(f"{API_ROOT}/repos/{username}/{repo_name}/languages")
    check_rate_limit_error(response)
    response.raise_for_status()
    return response.json()


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------

def get_commit_date(commit):
    """Extract the UTC calendar date a commit was authored on."""
    raw_date = commit["commit"]["author"]["date"]  # e.g. "2026-07-21T12:34:56Z"
    return datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date()


def compute_longest_streak(dates_in_window, daily_counts):
    """Find the longest run of consecutive days with at least one commit.

    `dates_in_window` must be sorted oldest-to-newest and contiguous (one
    entry per calendar day), which is guaranteed by build_date_window().
    """
    longest = current = 0
    for day in dates_in_window:
        if daily_counts[day] > 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def build_date_window():
    """Return the last LOOKBACK_DAYS calendar dates (UTC), oldest first, ending today."""
    today = datetime.now(timezone.utc).date()
    return [today - timedelta(days=offset) for offset in range(LOOKBACK_DAYS - 1, -1, -1)]


def build_report(username, session, progress=None):
    """Fetch and aggregate all data needed for the report into a single dict.

    `progress`, if given, is called with a status string before each repo's
    API calls - useful for giving feedback during slow, many-repo fetches.
    """
    user = get_user(session, username)
    repos = get_public_repos(session, username)

    dates_in_window = build_date_window()
    daily_counts = {day: 0 for day in dates_in_window}
    commits_per_repo = {}
    language_bytes = Counter()

    for index, repo in enumerate(repos, start=1):
        name = repo["name"]
        if progress:
            progress(f"Fetching activity for {name} ({index}/{len(repos)})...")

        commits = get_recent_commits(session, username, name)
        commits_per_repo[name] = len(commits)
        for commit in commits:
            commit_date = get_commit_date(commit)
            if commit_date in daily_counts:
                daily_counts[commit_date] += 1

        for language, byte_count in get_languages(session, username, name).items():
            language_bytes[language] += byte_count

    most_active_repo = None
    if commits_per_repo and max(commits_per_repo.values(), default=0) > 0:
        most_active_repo = max(commits_per_repo, key=commits_per_repo.get)

    total_language_bytes = sum(language_bytes.values())
    top_languages = []
    for language, byte_count in language_bytes.most_common(3):
        percentage = (byte_count / total_language_bytes * 100) if total_language_bytes else 0
        top_languages.append((language, percentage))

    return {
        "username": user["login"],
        "name": user.get("name"),
        "total_repos": user.get("public_repos", len(repos)),
        "most_active_repo": most_active_repo,
        "most_active_repo_commits": commits_per_repo.get(most_active_repo, 0),
        "top_languages": top_languages,
        "dates_in_window": dates_in_window,
        "daily_counts": daily_counts,
        "longest_streak": compute_longest_streak(dates_in_window, daily_counts),
        "total_commits": sum(daily_counts.values()),
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def render_bar_chart_lines(dates_in_window, daily_counts):
    """Render one line per day: date label, a proportional bar, and the count.

    Bar length is scaled so the busiest day fills BAR_CHART_MAX_WIDTH chars.
    All-zero windows still render (empty bars) rather than being skipped.
    """
    max_count = max(daily_counts.values(), default=0)
    lines = []
    for day in dates_in_window:
        count = daily_counts[day]
        bar_length = round((count / max_count) * BAR_CHART_MAX_WIDTH) if max_count else 0
        label = day.strftime("%b %d %a")
        bar = BAR_CHART_CHAR * bar_length
        lines.append(f"{label} | {bar} {count}")
    return lines


def render_terminal_report(data):
    """Render the report as plain text for terminal display."""
    lines = []
    display_name = f"{data['name']} (@{data['username']})" if data["name"] else f"@{data['username']}"
    lines.append("=" * 60)
    lines.append(f"GitHub Activity Report - {display_name}")
    lines.append(f"Window: last {LOOKBACK_DAYS} days")
    lines.append("=" * 60)
    lines.append("")

    lines.append(f"Total public repos: {data['total_repos']}")

    if data["most_active_repo"]:
        lines.append(
            f"Most active repo:   {data['most_active_repo']} "
            f"({data['most_active_repo_commits']} commits in last {LOOKBACK_DAYS}d)"
        )
    else:
        lines.append("Most active repo:   no commit activity in the last 30 days")

    lines.append("")
    lines.append("Top languages:")
    if data["top_languages"]:
        for language, percentage in data["top_languages"]:
            lines.append(f"  {language:<15} {percentage:5.1f}%")
    else:
        lines.append("  no language data available")

    lines.append("")
    lines.append(f"Longest commit streak: {data['longest_streak']} day(s)")
    lines.append(f"Total commits in window: {data['total_commits']}")

    lines.append("")
    lines.append(f"Commits per day (last {LOOKBACK_DAYS} days):")
    lines.extend(render_bar_chart_lines(data["dates_in_window"], data["daily_counts"]))

    lines.append("")
    lines.append("=" * 60)
    return "\n".join(lines)


def render_markdown_report(data):
    """Render the report as a markdown document, suitable for report.md."""
    display_name = f"{data['name']} (@{data['username']})" if data["name"] else f"@{data['username']}"
    lines = []
    lines.append(f"# GitHub Activity Report - {display_name}")
    lines.append("")
    lines.append(f"_Window: last {LOOKBACK_DAYS} days_")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- **Total public repos:** {data['total_repos']}")

    if data["most_active_repo"]:
        lines.append(
            f"- **Most active repo:** `{data['most_active_repo']}` "
            f"({data['most_active_repo_commits']} commits in last {LOOKBACK_DAYS}d)"
        )
    else:
        lines.append("- **Most active repo:** no commit activity in the last 30 days")

    lines.append(f"- **Longest commit streak:** {data['longest_streak']} day(s)")
    lines.append(f"- **Total commits in window:** {data['total_commits']}")
    lines.append("")

    lines.append("## Top Languages")
    lines.append("")
    if data["top_languages"]:
        for language, percentage in data["top_languages"]:
            lines.append(f"- {language}: {percentage:.1f}%")
    else:
        lines.append("_No language data available._")
    lines.append("")

    lines.append(f"## Commits Per Day (last {LOOKBACK_DAYS} days)")
    lines.append("")
    lines.append("```")
    lines.extend(render_bar_chart_lines(data["dates_in_window"], data["daily_counts"]))
    lines.append("```")
    lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="report.py",
        description="Generate a summary report of a GitHub user's public activity "
                     "(repos, recent commits, and languages used).",
        epilog="Set the GITHUB_TOKEN environment variable to raise the API rate "
               "limit from 60 to 5000 requests/hour. No token is required for "
               "public data.",
    )
    parser.add_argument("username", help="GitHub username to generate the report for")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    session = build_session()

    # Windows terminals often default stdout to a legacy codepage (e.g. cp1252)
    # that can't encode the block character used in the bar chart; force UTF-8.
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    def progress(message):
        print(message, file=sys.stderr)

    try:
        data = build_report(args.username, session, progress=progress)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except RuntimeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except requests.exceptions.ConnectionError:
        print("Error: could not connect to the GitHub API. Check your internet connection.", file=sys.stderr)
        return 1
    except requests.exceptions.RequestException as error:
        print(f"Error: unexpected error contacting the GitHub API: {error}", file=sys.stderr)
        return 1

    print(render_terminal_report(data))

    with open(REPORT_FILENAME, "w", encoding="utf-8") as report_file:
        report_file.write(render_markdown_report(data))
    print(f"\nReport saved to {REPORT_FILENAME}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
