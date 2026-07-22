# GitHub Activity Report

A command-line tool that pulls a GitHub user's public activity and turns it
into a quick, readable summary: repo count, most active repo, top languages,
a 30-day commit chart, and the longest current commit streak.

I built this to get a fast read on a GitHub profile's recent activity without
clicking through the repo list and contribution graph by hand — useful for
checking in on my own activity, or getting a quick sense of a collaborator's
or contributor's recent work before a code review or hiring conversation.

It's also a kickstart for me personally: I want to get back into committing
regularly on GitHub, and having a tool that shows my own streak and commit
chart in plain terms is an easy way to keep that honest and top of mind.

## What it does

Given a GitHub username, it:

1. Fetches the user's public repos, recent commits (last 30 days), and
   language usage via the GitHub REST API (no auth required for public data).
2. Aggregates that into:
   - Total public repos
   - Most active repo by commit count
   - Top 3 languages used, by percentage of code
   - A text-based bar chart of commits per day
   - Longest streak of consecutive days with at least one commit
3. Prints the report to the terminal and saves it as `report.md`.

## Install

```bash
pip install -r requirements.txt
```

Requires Python 3.9+ and the `requests` library (the only dependency).

## Run

```bash
python report.py <github-username>
```

```bash
python report.py --help
```

### Optional: avoid rate limits

Unauthenticated requests to the GitHub API are capped at 60/hour, which is
easy to hit for a user with a lot of repos. Set a `GITHUB_TOKEN` environment
variable (any [personal access token](https://github.com/settings/tokens),
no special scopes needed for public data) to raise that to 5000/hour:

```bash
# macOS/Linux
export GITHUB_TOKEN=ghp_yourtokenhere

# Windows PowerShell
$env:GITHUB_TOKEN = "ghp_yourtokenhere"
```

## Example output

Two real runs, chosen to show both ends of the activity spectrum.

### A quiet account: my own (`DarrelJackson`)

```
============================================================
GitHub Activity Report - @DarrelJackson
Window: last 30 days
============================================================

Total public repos: 1
Most active repo:   no commit activity in the last 30 days

Top languages:
  JavaScript       75.1%
  HTML             15.5%
  CSS               9.4%

Longest commit streak: 0 day(s)
Total commits in window: 0

Commits per day (last 30 days):
Jun 23 Tue |  0
Jun 24 Wed |  0
...
Jul 20 Mon |  0
Jul 21 Tue |  0
Jul 22 Wed |  0

============================================================

Report saved to report.md
```

Quiet month — no commits in the window, so the chart is flat and the streak
is 0. The tool reports that honestly rather than hiding it.

### A very active account: `torvalds`

```
============================================================
GitHub Activity Report - Linus Torvalds (@torvalds)
Window: last 30 days
============================================================

Total public repos: 12
Most active repo:   linux (178 commits in last 30d)

Top languages:
  C                97.6%
  Assembly          0.7%
  Shell             0.4%

Longest commit streak: 21 day(s)
Total commits in window: 182

Commits per day (last 30 days):
Jun 23 Tue | ████████████████████████████████████████ 19
Jun 24 Wed | ████████████████████████████████ 15
Jun 25 Thu | █████████████████████████████ 14
Jun 26 Fri | ██████████████████████████████████ 16
Jun 27 Sat | █████████████████ 8
Jun 28 Sun | ██████ 3
Jun 29 Mon |  0
Jun 30 Tue |  0
Jul 01 Wed | ██ 1
Jul 02 Thu | ████████ 4
Jul 03 Fri | █████████████████ 8
Jul 04 Sat | ███████████████ 7
Jul 05 Sun | █████████████ 6
Jul 06 Mon | ██ 1
Jul 07 Tue | ██ 1
Jul 08 Wed | ████ 2
Jul 09 Thu | ████ 2
Jul 10 Fri | ███████████ 5
Jul 11 Sat | ███████████████████████████ 13
Jul 12 Sun | ███████████████████ 9
Jul 13 Mon | █████████████ 6
Jul 14 Tue | ████ 2
Jul 15 Wed | ██████ 3
Jul 16 Thu | ███████████████ 7
Jul 17 Fri | ███████████████████ 9
Jul 18 Sat | █████████████ 6
Jul 19 Sun | ███████████████ 7
Jul 20 Mon | ██████ 3
Jul 21 Tue | ███████████ 5
Jul 22 Wed |  0

============================================================

Report saved to report.md
```

Shows the bar chart actually scaling, a real most-active-repo pick (`linux`,
178 commits), and a 21-day commit streak — the busy end of what the tool can
display.

## What I'd add next

- **Contribution graph parity**: the GitHub REST API's commit endpoint only
  counts commits authored by the user on the default branch of repos they
  own; it misses commits to repos they don't own (forks, org repos,
  contributions elsewhere) that show up on their public contribution graph.
  Switching to the GraphQL API's `contributionsCollection` would give a more
  complete picture.
- **Caching**: cache API responses locally (e.g. by ETag) so re-running the
  report for the same user doesn't burn rate-limit budget on unchanged data.
- **Historical comparison**: store past reports and diff against them (e.g.
  "5 more commits than last week").
- **Configurable window**: a `--days` flag instead of a hardcoded 30.
- **Org/team mode**: run the report across every member of a GitHub org and
  roll up a team-level summary.
- **Tests**: unit tests for the aggregation logic (streak calculation,
  language percentages) using recorded API fixtures instead of live calls.
