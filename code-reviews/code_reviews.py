#!/usr/bin/env -S uv run --script
# Copyright 2026 Shane Curcuru
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Code reviews: how many different people review and merge changes.

Self-contained: standard library only, and imports nothing from the other
modules. Takes each project's repository names from comdev-metrics, asks GitHub
about pull requests merged in the last three full months, and writes

    cache/code-reviews/<project>.json          one file per project
    cache/code-reviews/_cache/<project>.json   this module's own cache

It reads public data only, but GitHub's search needs an account. Set
GITHUB_TOKEN to a token with no scopes, or sign in to the ``gh`` command line
tool. A finished month is asked for once. A failed request keeps the old data
and marks the project "degraded". See README.md for the file format.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from calendar import monthrange
from collections import Counter
from datetime import UTC, date, datetime
from http.client import HTTPException
from typing import TYPE_CHECKING

from asf_access import Access, add_robots_option
from cache_folder import add_cache_option, cache_folder
from due_projects import add_due_option, due_projects

if TYPE_CHECKING:
    from pathlib import Path

METRICS = "https://projects.apache.org/metrics/data/"
GRAPHQL = "https://api.github.com/graphql"
SCHEMA = 1  # format of the files other modules read
PARSER = 2  # bump when digest() changes: cached months are fetched again
MONTHS = 3  # full months to cover
MAX_REPOS = 10  # busiest repositories to read, per project
MAX_PULLS = 1000  # to read per repository and month; GitHub's search stops here too
USER_AGENT = "asf-code-reviews/0.1"

QUERY = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 50, after: $after) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest {
      number
      author { login __typename }
      mergedBy { login __typename }
      reviews(first: 50) { nodes { author { login __typename } } }
    } }
  }
}"""
# Review tools that GitHub reports as ordinary users.
BOTS = re.compile(
    r"\[bot\]$|-bot$|^bot-|^asf-?ci|^copilot|coderabbit|codecov|sonar|^github-actions|^gemini-code-assist"
    r"|^asfgit$|^asf-gitbox|^scala-steward|^renovate",
    re.I,
)


# What an answer in another form than usual leads to.
UNEXPECTED = (LookupError, TypeError, AttributeError, HTTPException)


class NothingToReadError(Exception):
    """The project has no pull requests on GitHub to read, which is not a failure."""


def is_bot(author: dict | None) -> bool:
    return not author or author.get("__typename") == "Bot" or bool(BOTS.search(author["login"]))


def digest(pulls: list[dict]) -> dict:
    """What the cache keeps: how many pull requests each person reviewed.

    A person counts once per pull request, and never on their own. Comments
    outside a review do not count. Merges count only for pull requests written
    and merged by people, so that updates from Dependabot do not add to them."""
    reviewers, mergers = Counter(), Counter()
    reviewed = by_people = by_people_reviewed = self_merged = self_unreviewed = 0
    for p in pulls:
        author = (p.get("author") or {}).get("login")
        people = {
            r["author"]["login"]
            for r in p["reviews"]["nodes"]
            if not is_bot(r["author"]) and r["author"]["login"] != author
        }
        reviewed += bool(people)
        reviewers.update(people)
        if not is_bot(p.get("author")):
            by_people += 1
            by_people_reviewed += bool(people)
        merger = p.get("mergedBy")
        if not merger or is_bot(merger) or is_bot(p.get("author")):
            continue
        mergers[merger["login"]] += 1
        if merger["login"] == author:
            self_merged += 1
            self_unreviewed += not people
    return {
        "merged_read": len(pulls),
        "reviewed": reviewed,
        "by_people": by_people,
        "by_people_reviewed": by_people_reviewed,
        "reviewers": dict(reviewers),
        "mergers": dict(mergers),
        "self_merged": self_merged,
        "self_unreviewed": self_unreviewed,
    }


def people_for_half(counts: Counter) -> int:
    """How few people it takes to make more than half of the total."""
    left, n = sum(counts.values()) / 2, 0
    for _, c in counts.most_common():
        if left < 0:
            break
        left, n = left - c, n + 1
    return n


def full_months(today: date, n: int = MONTHS) -> list[str]:
    i = today.year * 12 + today.month - 1
    return [f"{(i - k) // 12}-{(i - k) % 12 + 1:02d}" for k in range(n, 0, -1)]


def busiest_repos(metrics: dict) -> list[str]:
    rows = sorted(metrics.get("active_repos") or [], key=lambda r: -r.get("commits", 0))
    return [r["repo_name"] for r in rows if re.fullmatch(r"[\w.-]+", r["repo_name"])]


def build_output(pid: str, org: str, cache: dict, repos: list[str], skipped: int, status: str, today: date) -> dict:
    months = full_months(today)
    total, mergers, by_month = Counter(), Counter(), {}
    merged = read = reviewed = by_people = by_people_reviewed = self_merged = self_unreviewed = 0
    for ym in months:
        people = Counter()
        for repo in repos:
            m = cache["months"].get(f"{repo}|{ym}")
            if m:
                people.update(m["reviewers"])
                mergers.update(m["mergers"])
                self_merged, self_unreviewed = self_merged + m["self_merged"], self_unreviewed + m["self_unreviewed"]
                by_people += m["by_people"]
                by_people_reviewed += m["by_people_reviewed"]
                merged, read, reviewed = merged + m["merged"], read + m["merged_read"], reviewed + m["reviewed"]
        by_month[ym] = {"reviewers": len(people)}
        total.update(people)
    top = max(total.values(), default=0)
    return {
        "schema": SCHEMA,
        "module": "code-reviews",
        "project": pid,
        "status": status,
        "checked": cache.get("checked"),
        "covers": {"from": months[0], "to": months[-1]},
        "source": f"https://github.com/{org}/{repos[0]}/pulls?q=is%3Apr+is%3Amerged" if repos else None,
        "repos": repos,
        "repos_left_out": skipped,
        "merged": merged,
        "read": read,
        "reviewed": reviewed,
        "by_people": by_people,
        "by_people_reviewed": by_people_reviewed,
        "reviewers": len(total),
        "reviewers_of_two": sum(n >= 2 for n in total.values()),
        "busiest_share": round(top / reviewed, 2) if reviewed else None,
        "merges": {
            "by_people": sum(mergers.values()),
            "mergers": len(mergers),
            "mergers_for_half": people_for_half(mergers),
            "own": self_merged,
            "own_unreviewed": self_unreviewed,
        },
        "by_month": by_month,
    }


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None


# --- Network ---


def ask_github(q: str, after: str | None) -> dict:
    """One page of search results, through GITHUB_TOKEN or the gh tool."""
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        body = json.dumps({"query": QUERY, "variables": {"q": q, "after": after}}).encode()
        with urllib.request.urlopen(
            urllib.request.Request(GRAPHQL, body, {"Authorization": f"Bearer {token}", "User-Agent": USER_AGENT}),
            timeout=60,
        ) as r:
            doc = json.loads(r.read())
    else:
        args = ["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"q={q}"]
        done = subprocess.run(
            args + (["-f", f"after={after}"] if after else []), capture_output=True, text=True, timeout=90
        )
        if done.returncode:
            raise OSError(f"gh: {(done.stderr or done.stdout).strip()[:200]}")
        doc = json.loads(done.stdout)
    if doc.get("errors"):
        raise ValueError(f"GitHub: {doc['errors'][0].get('message', '')[:200]}")
    return doc["data"]["search"]


def fetch_month(ask, org: str, repo: str, ym: str) -> dict:
    last = monthrange(int(ym[:4]), int(ym[5:7]))[1]
    q = f"repo:{org}/{repo} is:pr is:merged merged:{ym}-01..{ym}-{last}"
    pulls, after = [], None
    while True:
        page = ask(q, after)
        if not isinstance(page["issueCount"], int):
            raise TypeError("no number of pull requests")
        pulls += [n for n in page["nodes"] if n]
        if not page["pageInfo"]["hasNextPage"] or len(pulls) >= MAX_PULLS:
            return {**digest(pulls), "merged": page["issueCount"]}
        after = page["pageInfo"]["endCursor"]


def read_months(cache: dict, ask, today: date) -> None:
    """Fill the cache with the months it does not have yet."""
    for repo in cache["repos"][:MAX_REPOS]:
        for ym in full_months(today):
            key = f"{repo}|{ym}"
            have = cache["months"].get(key)
            # Read again if an earlier run stopped at a lower limit.
            if not have or have["merged_read"] < min(have["merged"], MAX_PULLS):
                cache["months"][key] = fetch_month(ask, cache["org"], repo, ym)


def update_project(pid: str, data_dir: Path, get, ask, today: date) -> dict | None:
    """Refresh one project and write its file. Returns the document, or None."""
    cache_path = data_dir / "_cache" / f"{pid}.json"
    cache = read_json(cache_path)
    if not cache or cache.get("parser") != PARSER:
        cache = {"parser": PARSER, "months": {}}
    status, detail, metrics = "ok", None, None
    try:
        metrics = get(f"{METRICS}{pid}_git.json")
        if metrics.get("vcs") != "github":
            raise NothingToReadError("no GitHub repositories in the metrics")
        cache["org"], cache["repos"] = metrics.get("org") or "apache", busiest_repos(metrics)
        if not cache["repos"]:
            raise NothingToReadError("no repository with commits in the past 12 months")
        read_months(cache, ask, today)
        cache["checked"] = today.isoformat()
    except NothingToReadError as e:
        doc = {
            "schema": SCHEMA,
            "module": "code-reviews",
            "project": pid,
            "status": "missing",
            "detail": str(e),
            "checked": today.isoformat(),
        }
        write_json(data_dir / f"{pid}.json", doc)
        return doc
    except (OSError, ValueError, subprocess.SubprocessError, *UNEXPECTED) as e:
        print(f"  {pid}: {e}", file=sys.stderr)
        late = isinstance(e, subprocess.TimeoutExpired)  # its own text is the whole query
        why = f"no answer from GitHub in {e.timeout:g} seconds" if late else str(e)[:200]
        if isinstance(e, UNEXPECTED):  # their own text says little
            why = f"an unexpected answer, {e!r}"[:200]
        status, detail = "degraded", f"not all reviews could be read ({why})"
    write_json(cache_path, cache)
    if not cache.get("checked"):
        return None
    repos = cache["repos"][:MAX_REPOS]
    doc = build_output(pid, cache["org"], cache, repos, len(cache["repos"]) - len(repos), status, today)
    doc["detail"] = detail
    if doc["read"] < doc["merged"]:
        doc["status"] = "degraded"
        doc["detail"] = f"{detail + '; ' if detail else ''}read {doc['read']} of {doc['merged']} merged pull requests"
    write_json(data_dir / f"{pid}.json", doc)
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    choice = ap.add_mutually_exclusive_group()
    choice.add_argument("--project", action="append", help="only this committee id (repeatable)")
    add_due_option(choice)
    choice.add_argument(
        "--group", type=int, choices=(1, 2, 3), help="only projects on this reporting cycle: 1 is Jan, Apr, Jul, Oct"
    )
    add_cache_option(ap)
    add_robots_option(ap)
    args = ap.parse_args(argv)
    data_dir = cache_folder("code-reviews", args.cache_dir)
    today = datetime.now(UTC).date()
    get = Access(
        USER_AGENT, respect_disallow=args.respect_disallow
    ).json  # reads robots.txt first, and waits between requests
    committees = {c["id"]: c for c in get(f"{METRICS}_cache/committees.json")}
    wanted = args.project or (
        due_projects(get, committees)
        if args.due
        else [i for i, c in sorted(committees.items()) if not args.group or c.get("reporting") == args.group]
    )
    failed = 0
    for n, pid in enumerate(wanted, 1):
        if pid not in committees:
            print(f"not in the committee list: {pid}", file=sys.stderr)
            failed += 1
            continue
        doc = update_project(pid, data_dir, get, ask_github, today)
        failed += doc is None
        print(f"{n}/{len(wanted)} {pid}", flush=True)
    print(f"{len(wanted)} projects, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
