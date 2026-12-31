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
"""Release channels: which versions a project published on GitHub, PyPI, npm and crates.io.

Self-contained: standard library only, and imports nothing from the other modules.
Takes each project's repository names from comdev-metrics, looks for packages with
those names, and keeps a package only if the registry says that it belongs to an
Apache repository or address. It writes

    cache/release-channels/<project>.json

It does not judge: questions.js compares the versions with release votes and the
release catalog. A failed request keeps the old data and marks the project
"degraded". See README.md for the file format.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING
from urllib.error import HTTPError

from asf_access import Access, add_robots_option
from cache_folder import add_cache_option, cache_folder
from due_projects import add_due_option, due_projects

if TYPE_CHECKING:
    from pathlib import Path

METRICS = "https://projects.apache.org/metrics/data/"
GRAPHQL = "https://api.github.com/graphql"
SCHEMA = 1  # format of the files other modules read
DAYS = 365  # how far back versions are kept
MAX_REPOS = 6  # busiest repositories whose names are looked for
USER_AGENT = "asf-release-channels/0.1"
DELAYS = {"crates.io": 1.0}  # its crawler policy

# Only plain versions. Candidates, betas and test builds have more after the number, in many spellings.
VERSION = re.compile(r"(?<![\d.])(\d+(?:\.\d+)+)(?:[-._]?(?:incubating|final|release|ga))?$", re.I)
NOT_RELEASED = re.compile(r"snapshot|nightly|preview|canary|candidate|test|alpha|beta|\brc|\bdev\b", re.I)

WEBSITE = re.compile(r"(?:^|[-_.])(?:site|website|www)$", re.I)  # its builds are not releases

QUERY = "query { %s }"
REPO = """r%d: repository(owner: "%s", name: "%s") {
  releases(first: 50, orderBy: {field: CREATED_AT, direction: DESC}) {
    nodes { tagName publishedAt isDraft isPrerelease } } }"""


# --- Reading answers (pure functions) ---


def plain_version(text: str) -> str | None:
    """The version in a tag or package version. None for candidates, betas, test builds and other tags."""
    if NOT_RELEASED.search(text):
        return None
    m = VERSION.search(text.strip())
    return m[1].lower() if m else None


def from_github(repo: dict | None) -> list[tuple[str, str]]:
    nodes = ((repo or {}).get("releases") or {}).get("nodes") or []
    return [
        (n["tagName"], n["publishedAt"])
        for n in nodes
        if n["publishedAt"] and not n["isDraft"] and not n["isPrerelease"]
    ]


def is_ours(repository: str | None, homepage: str | None) -> bool:
    """The repository decides. Other people's tools for a project can have its website as their homepage."""
    if repository:
        return bool(re.search(r"github(?:\.com[/:]|:)apache/|\bgitbox\.apache\.org|^apache/", repository, re.I))
    return bool(re.search(r"^https?://(?:[\w-]+\.)*apache\.org(?:[/?#]|$)", homepage or "", re.I))


def from_npm(doc: dict) -> list[tuple[str, str]] | None:
    """None if the package is not ours."""
    repo = doc.get("repository")
    if not is_ours(repo.get("url") if isinstance(repo, dict) else repo, doc.get("homepage")):
        return None
    return [(v, at) for v, at in (doc.get("time") or {}).items() if v not in ("created", "modified")]


def from_crates(doc: dict) -> list[tuple[str, str]] | None:
    crate = doc.get("crate") or {}
    if not is_ours(crate.get("repository"), crate.get("homepage")):
        return None
    return [(v["num"], v["created_at"]) for v in doc.get("versions") or [] if not v.get("yanked")]


def from_pypi(feed: bytes) -> list[tuple[str, str]] | None:
    """The feed names no repository. It is ours if an author has an apache.org address."""
    items = ET.fromstring(feed).findall("channel/item")
    said = " ".join(i.findtext("author") or "" for i in items)
    if not re.search(r"@(?:[\w-]+\.)*apache\.org\b", said, re.I):
        return None
    return [(i.findtext("title") or "", parsedate_to_datetime(i.findtext("pubDate") or "").isoformat()) for i in items]


def versions(found: list[tuple[str, str]], today: date) -> list[dict]:
    """[{version, date}] of the past year, newest first. The first day counts if a version comes up twice."""
    first = (today - timedelta(days=DAYS)).isoformat()
    out = {}
    for tag, at in found:
        v = plain_version(tag)
        if v and at[:10] >= first:
            out[v] = min(out.get(v, "9999"), at[:10])
    return sorted(
        ({"version": v, "date": d} for v, d in out.items()), key=lambda x: (x["date"], x["version"]), reverse=True
    )


REGISTRIES = {  # name -> (address to read, page for people, reader)
    "PyPI": ("https://pypi.org/rss/project/%s/releases.xml", "https://pypi.org/project/%s/#history", from_pypi),
    "npm": ("https://registry.npmjs.org/%s", "https://www.npmjs.com/package/%s", lambda b: from_npm(json.loads(b))),
    "crates.io": (
        "https://crates.io/api/v1/crates/%s",
        "https://crates.io/crates/%s",
        lambda b: from_crates(json.loads(b)),
    ),
}


# --- Network ---


def ask_github(query: str) -> dict:
    """The data of a GraphQL answer, through GITHUB_TOKEN or the gh tool."""
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers = {"Authorization": f"Bearer {token}", "User-Agent": USER_AGENT}
        body = json.dumps({"query": query}).encode()
        with urllib.request.urlopen(urllib.request.Request(GRAPHQL, body, headers), timeout=60) as r:
            doc = json.loads(r.read())
    else:
        done = subprocess.run(
            ["gh", "api", "graphql", "-f", f"query={query}"], capture_output=True, text=True, timeout=90
        )
        # A repository that is gone is an error next to the data of the others.
        if not done.stdout.startswith("{"):
            raise OSError(f"gh: {(done.stderr or done.stdout).strip()[:200]}")
        doc = json.loads(done.stdout)
    if not doc.get("data"):
        raise ValueError(f"GitHub: {str(doc.get('errors') or doc.get('message'))[:200]}")
    return doc["data"]


def registry(read, address: str, get) -> list[tuple[str, str]] | None:
    try:
        return read(get(address))
    except HTTPError as e:
        if e.code == 404:  # no such package
            return None
        raise


def look(channel: str, names: list[str], get) -> tuple[list[tuple], str | None]:
    """[(channel, name, source, versions)] in one registry, and why it could not be read further."""
    address, page, read = REGISTRIES[channel]
    found = []
    for n in names:
        try:
            found.append((channel, n, page % n, registry(read, address % n, get)))
        except (OSError, ValueError, KeyError, TypeError, ET.ParseError) as e:
            return found, f"{channel}: {e}"
    return found, None


def look_on_github(org: str, repos: list[str], github) -> tuple[list[tuple], str | None]:
    if not repos:
        return [], None
    try:
        data = github(QUERY % " ".join(REPO % (i, org, r) for i, r in enumerate(repos)))
        pages = [(f"{org}/{r}", from_github(data.get(f"r{i}"))) for i, r in enumerate(repos)]
        return [("GitHub", name, f"https://github.com/{name}/releases", found) for name, found in pages], None
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        return [], f"GitHub: {e}"


def find_packages(pid: str, org: str, repos: list[str], get: dict, github, today: date) -> tuple[list[dict], list[str]]:
    """The packages found, and what could not be read. ``get`` has a function for each registry."""
    names = list(dict.fromkeys(n for base in (pid, *(r.lower() for r in repos)) for n in (base, f"apache-{base}")))
    # Each registry has its own waits, so they are read side by side.
    with ThreadPoolExecutor(len(REGISTRIES)) as pool:
        answers = [look_on_github(org, repos, github), *pool.map(lambda c: look(c, names, get[c]), REGISTRIES)]
    packages = [
        {"channel": channel, "name": name, "source": source, "versions": kept}
        for rows, _ in answers
        for channel, name, source, found in rows
        if found and (kept := versions(found, today))
    ]
    return packages, [problem for _, problem in answers if problem]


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


def update_project(pid: str, data_dir: Path, access: Access, get: dict, github, today: date) -> dict:
    """Refresh one project and write its file."""
    path = data_dir / f"{pid}.json"
    old, unknown = read_json(path), None
    first = (today - timedelta(days=DAYS)).isoformat()
    try:
        metrics = access.json(f"{METRICS}{pid}_git.json")
        rows = sorted(metrics.get("active_repos") or [], key=lambda r: -r.get("commits", 0))
        names = [r["repo_name"] for r in rows]
        repos = [n for n in names if re.fullmatch(r"[\w.-]+", n) and not WEBSITE.search(n)][:MAX_REPOS]
        org = metrics.get("org") or "apache"
    except (OSError, ValueError, KeyError, TypeError) as e:
        repos, org, unknown = [], "apache", f"repositories: {e}"
    packages, problems = find_packages(pid, org, repos, get, github, today)
    if unknown:
        problems.insert(0, unknown)
    for p in problems:
        print(f"  {pid}: {p}", file=sys.stderr)
    if problems and old:  # what was found before, for the channels that failed now
        failed = {p.partition(":")[0] for p in problems}
        have = {(p["channel"], p["name"]) for p in packages}
        for p in old["packages"]:
            kept = [v for v in p["versions"] if v["date"] >= first]
            if (unknown or p["channel"] in failed) and (p["channel"], p["name"]) not in have and kept:
                packages.append({**p, "versions": kept})
    doc = {
        "schema": SCHEMA,
        "module": "release-channels",
        "project": pid,
        "status": "degraded" if problems else "ok",
        "detail": "; ".join(problems) or None,
        "checked": today.isoformat(),
        "covers": {"from": first, "to": today.isoformat()},
        "packages": packages,
    }
    write_json(path, doc)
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
    data_dir = cache_folder("release-channels", args.cache_dir)
    today = datetime.now(UTC).date()
    access = Access(USER_AGENT, respect_disallow=args.respect_disallow)
    # One Access for each registry: an Access takes one request at a time.
    own = {name: Access(USER_AGENT, DELAYS, respect_disallow=args.respect_disallow) for name in REGISTRIES}
    get = {name: (lambda url, a=a: a.open(url).body) for name, a in own.items()}
    committees = {c["id"]: c for c in access.json(f"{METRICS}_cache/committees.json")}
    wanted = args.project or (
        due_projects(access.json, committees)
        if args.due
        else [i for i, c in sorted(committees.items()) if not args.group or c.get("reporting") == args.group]
    )
    failed = 0
    for n, pid in enumerate(wanted, 1):
        if pid not in committees:
            print(f"not in the committee list: {pid}", file=sys.stderr)
            failed += 1
            continue
        doc = update_project(pid, data_dir, access, get, ask_github, today)
        failed += doc["status"] != "ok"
        print(f"{n}/{len(wanted)} {pid}", flush=True)
    print(f"{len(wanted)} projects, {failed} incomplete")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
