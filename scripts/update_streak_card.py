#!/usr/bin/env python3
"""Generate a repository-hosted GitHub contribution and streak SVG."""

import datetime as dt
import html
import json
import os
from pathlib import Path
import urllib.error
import urllib.request

GRAPHQL_URL = "https://api.github.com/graphql"
PROFILE_QUERY = """
query($login: String!) {
  user(login: $login) {
    createdAt
  }
}
"""
CONTRIBUTIONS_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""


def graphql(token, query, variables):
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    request = urllib.request.Request(
        GRAPHQL_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"GitHub GraphQL request failed with HTTP {error.code}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Could not reach the GitHub GraphQL API: {error.reason}") from error

    if result.get("errors"):
        messages = "; ".join(item.get("message", "Unknown GraphQL error") for item in result["errors"])
        raise RuntimeError(f"GitHub GraphQL query failed: {messages}")
    return result["data"]["user"]


def get_contribution_days(token, login, today):
    profile = graphql(token, PROFILE_QUERY, {"login": login})
    if profile is None:
        raise RuntimeError(f"GitHub user {login!r} was not found")

    created = dt.datetime.fromisoformat(profile["createdAt"].replace("Z", "+00:00")).date()
    contributions = {}
    start_date = created
    while start_date <= today:
        end_date = min(start_date + dt.timedelta(days=364), today)
        calendar = graphql(
            token,
            CONTRIBUTIONS_QUERY,
            {
                "login": login,
                "from": dt.datetime.combine(
                    start_date, dt.time.min, tzinfo=dt.timezone.utc
                ).isoformat().replace("+00:00", "Z"),
                "to": dt.datetime.combine(
                    end_date, dt.time.max, tzinfo=dt.timezone.utc
                ).isoformat().replace("+00:00", "Z"),
            },
        )["contributionsCollection"]["contributionCalendar"]
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                contribution_date = dt.date.fromisoformat(day["date"])
                if start_date <= contribution_date <= end_date:
                    contributions[contribution_date] = day["contributionCount"]
        start_date = end_date + dt.timedelta(days=1)
    return contributions


def streak_lengths(contributions, today):
    days = sorted(day for day, count in contributions.items() if count > 0)
    longest = current = 0
    previous = None
    run = 0
    for day in days:
        run = run + 1 if previous and day == previous + dt.timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day

    last_active_day = today if today in days else today - dt.timedelta(days=1)
    if last_active_day in days:
        current_day = last_active_day
        while current_day in days:
            current += 1
            current_day -= dt.timedelta(days=1)
    return current, longest


def render_svg(total, current, longest):
    stats = [
        ("Total Contributions", f"{total:,}"),
        ("Current Streak", f"{current} days"),
        ("Longest Streak", f"{longest} days"),
    ]
    cards = []
    for index, (label, value) in enumerate(stats):
        x = 20 + index * 190
        cards.append(
            f'<text x="{x + 80}" y="54" class="value">{html.escape(value)}</text>'
            f'<text x="{x + 80}" y="86" class="label">{html.escape(label)}</text>'
        )
    return """<svg xmlns="http://www.w3.org/2000/svg" width="600" height="120" viewBox="0 0 600 120" role="img" aria-labelledby="title desc">
<title id="title">GitHub contribution streak statistics</title>
<desc id="desc">Total contributions, current consecutive-day streak, and longest consecutive-day streak.</desc>
<style>
.card { fill: #0d1117; stroke: #30363d; }
.value { fill: #58a6ff; font: 700 25px Arial, sans-serif; text-anchor: middle; }
.label { fill: #c9d1d9; font: 13px Arial, sans-serif; text-anchor: middle; }
.divider { stroke: #30363d; }
</style>
<rect class="card" x="1" y="1" width="598" height="118" rx="12"/>
<line class="divider" x1="200" y1="24" x2="200" y2="96"/>
<line class="divider" x1="400" y1="24" x2="400" y2="96"/>
""" + "\n".join(cards) + "\n</svg>\n"


def main():
    token = os.environ.get("GH_TOKEN")
    login = os.environ.get("GITHUB_USERNAME")
    if not token or not login:
        raise RuntimeError("GH_TOKEN and GITHUB_USERNAME must be set")

    today = dt.datetime.now(dt.timezone.utc).date()
    contributions = get_contribution_days(token, login, today)
    current, longest = streak_lengths(contributions, today)
    total = sum(contributions.values())

    output = Path("profile/github-streak.svg")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_svg(total, current, longest), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, RuntimeError) as error:
        raise SystemExit(str(error)) from error
