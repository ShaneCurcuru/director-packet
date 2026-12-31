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
"""List activity: who and what is on each project's public discussion lists.

Self-contained: standard library only, and imports nothing from the other
modules. Reads the public archives at https://lists.apache.org/ and the public
PMC rosters published by comdev-metrics, and writes

    cache/list-activity/<project>.json          one file per project
    cache/list-activity/_cache/<project>.json   this module's own cache

It answers three questions:
  - How much of the mail is written by people, and how much by tools?
  - Which PMC members have been seen lately?
  - Has anyone started a thread about the Attic, a roll call, or the state of
    the project? The words it looks for are in topics.toml.

Private lists are never read. A finished month is downloaded once. A failed
download keeps the old data and marks the project "degraded".
See README.md for the file format.
"""

import argparse
import json
import os
import re
import sys
import tomllib
import unicodedata
import urllib.parse
from datetime import UTC, date, datetime
from functools import cache as once
from pathlib import Path

from asf_access import Access, add_robots_option
from cache_folder import add_cache_option, cache_folder
from due_projects import add_due_option, due_projects

ARCHIVE = "https://lists.apache.org/"
COMMITTEES = "https://projects.apache.org/metrics/data/_cache/committees.json"
SCHEMA = 1  # format of the files other modules read
PARSER = 1  # bump when classify() changes: cached months are fetched again
MONTHS = 12  # full months to cover, plus the current one
PMC_MONTHS = 6  # full months in which a PMC member counts as seen lately
SETTLED_DAYS = 2  # a month is final this many days after it ends
USER_AGENT = "asf-list-activity/0.1"
TOPICS = Path(__file__).with_name("topics.toml")

# Committee id -> mail domain, where the two differ.
DOMAIN_FOR_ID = {"httpcomponents": "hc", "whimsy": "whimsical"}
# Lists that carry tool mail or one-way news. The rest are discussion lists.
NOT_DISCUSSION = re.compile(
    r"commit|cvs|issue|notif|review|build|jira|bug|github|gitbox|gha|announce|news|scm|site-pub"
    r"|dependabot|artifact|jobs|ruleqa|blogspam|wiki|mirror|devnull|^(?:ro)?bots?$|^ci$|^pr$|^test|^private|^security"
)


# --- Who sent it (pure functions) ---

TOOL_NAMES = re.compile(
    r"jenkins|buildbot|\bbuildd?\b|git-?box|github-bot|git-site-role|bugzilla|\bjira\b|confluence|sonar|hudson"
    r"|dependabot|renovate|\[bot\]|\bbot\b|asfbot|no-?reply|codecov|travis|whimsy|\bcron\b|mailer|root\b"
    r"|asf (?:infra|subversion)|^security-role$|policy (?:bot|checker)|asf-?ci|ci-builds",
    re.I,
)
TOOL_SUBJECTS = [  # (kind, pattern): mail a tool sends in a person's name
    (
        "commits",
        re.compile(
            r"^(?:re: )?(?:\[?git\]?\s*)?\([\w./-]+\) (?:branch|tag|\d+/\d+|annotated tag)\b|^svn commit: r\d+", re.I
        ),
    ),
    ("issues", re.compile(r"^\[jira\]|^\[bug \d+\]|^\[confluence\]", re.I)),
    ("github", re.compile(r"^(?:re: )?\[(?:PR|I|D|GH|GitHub)\] ", re.I)),
    (
        "builds",
        re.compile(
            r"^(?:buildbot retry |build (?:failed|failure|success)|buildbot (?:failure|success)|"
            r"jenkins build|\[?build[ -]stats)|"
            r"^iam policy non-compliance",
            re.I,
        ),
    ),
    ("other", re.compile(r"^\[Automation\] |^(?:WARN(?:ING)?: |(?i:failed to parse) .*\.asf\.yaml)")),
]


def split_sender(sender: str) -> tuple[str, str]:
    """(display name, masked address). Undoes "via dev", which lists add when
    a sender's domain does not allow forwarding."""
    m = re.match(r"\s*(.*?)\s*<([^>]*)>\s*$", sender or "")
    name, address = (m[1], m[2]) if m else ("", (sender or "").strip())
    name = name.strip("\"' ")
    return re.sub(r"\s+via [\w.-]+$", "", name).strip("\"' "), address


def classify(sender: str, subject: str) -> str:
    """ "person", or the kind of tool: github, issues, commits, builds, other."""
    name, address = split_sender(sender)
    subject = " ".join((subject or "").split())
    if re.search(r"\(via GitHub\)$", name, re.I) or re.search(r"git-?box|github|dependabot|renovate", name, re.I):
        return "github"
    if re.search(r"\(jira\)$|\bjira\b|bugzilla|confluence", name, re.I):
        return "issues"
    # A person can reply to tool mail, so "Re:" to a commit or bug is theirs.
    reply = bool(re.match(r"(?:re|aw|sv|antw)\s*:", subject, re.I))
    for kind, pattern in TOOL_SUBJECTS:
        if pattern.search(subject) and not (reply and kind in ("commits", "issues", "github")):
            return kind
    if re.search(r"jenkins|buildbot|hudson|travis|ci-builds", name, re.I) or address.endswith("builds.apache.org"):
        return "builds"
    if TOOL_NAMES.search(name) or (
        not name and re.match(r"(?:no|root|cr|be|ma)\.\.\.@|ro\.\.\.@[\w-]+-vm\d*\.", address)
    ):
        return "other"
    return "person"


def kind_now(m: dict) -> str:
    """classify() again for a cached message, so that a changed rule applies to
    old mail. The cache has the name only, or the masked address if there was none."""
    name = m["name"]
    return classify(name if "...@" in name else f"{name} <>", m["subject"])


def acting_name(sender: str) -> str:
    """The person a GitHub or Jira notice names, such as "Kim Lee (Jira)"."""
    name, _ = split_sender(sender)
    m = re.match(r"(.*?)\s*\((?:via GitHub|Jira)\)$", name, re.I)
    return m[1] if m else ""


def name_key(name: str) -> tuple[str, ...]:
    """Words of a name without accents, case, order or single initials."""
    plain = unicodedata.normalize("NFKD", name)
    plain = "".join(c for c in plain if not unicodedata.combining(c)).lower()
    plain = plain.translate(str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ß": "ss", "ı": "i"}))
    words = re.findall(r"[^\W\d_]+", plain)
    return tuple(sorted(w for w in words if len(w) > 1) or words)


def match_roster(name: str, roster: dict) -> str | None:
    """The committer id behind a sender name, or None. ``roster`` is {id: name}.

    Matches the id itself ("kim.apache.org" or "kim"), or the same full name.
    A single word is never matched as a name, since many people share one.
    """
    bare = re.sub(r"(?:@|\.)apache\.org$", "", name.strip().lower())
    if bare in roster:
        return bare
    key = name_key(name)
    if len(key) < 2:
        return None
    hits = [i for i, n in roster.items() if name_key(n) == key]
    return hits[0] if len(hits) == 1 else None


# --- Threads about the project's future ---


@once
def topics() -> list[dict]:
    return tomllib.loads(TOPICS.read_text(encoding="utf-8"))["topic"]


def bare_subject(subject: str) -> str:
    """The subject without reply and forward marks."""
    s = " ".join((subject or "").split())
    while (t := re.sub(r"^(?:re|aw|fwd?|wg|sv|antw|回复|答复|回覆)\s*[:：]\s*", "", s, flags=re.I)) != s:
        s = t
    return s


def topic_of(subject: str, project: str) -> str | None:
    """The first topic in topics.toml that fits the subject, or None."""
    s = bare_subject(subject)
    name = re.escape(re.sub(r"^Apache ", "", project))
    for t in topics():
        if t["id"] == "attic" and name == "Attic":
            continue  # every thread there is about the Attic
        if t.get("unless") and re.search(t["unless"], s, re.I):
            continue
        if any(re.search(p.replace("{name}", name), s, re.I) for p in t["patterns"]):
            return t["id"]
    return None


def find_threads(messages: list[dict], project: str) -> list[dict]:
    """Threads whose subject fits a topic, newest first. Messages by people only."""
    labels = {t["id"]: t["label"] for t in topics()}
    found = {}
    for m in sorted(messages, key=lambda m: m["at"]):
        topic = topic_of(m["subject"], project)
        if not topic:
            continue
        subject = bare_subject(m["subject"])
        # [VOTE] and [RESULT] mails about one matter belong together.
        key = re.sub(r"^(?:\[[^\]]*\]\s*)+", "", subject).lower()
        t = found.setdefault(
            key,
            {
                "topic": topic,
                "label": labels[topic],
                "subject": subject,
                "first": m["at"][:10],
                "messages": 0,
                "names": set(),
                "list": m["list"],
                "source": f"{ARCHIVE}thread/{urllib.parse.quote(m['id'])}",
            },
        )
        t["messages"] += 1
        t["names"].add(name_key(m["name"]))
        t["last"] = m["at"][:10]
    out = [{**{k: v for k, v in t.items() if k != "names"}, "people": len(t["names"])} for t in found.values()]
    return sorted(out, key=lambda t: t["last"], reverse=True)


# --- Threads on user lists ---

USER_LIST = re.compile(r"^users?$")
# Mail that nobody is expected to answer.
NOTICE = re.compile(
    r"^\[(?:ann|announce(?:ment)?|advisory|security|vote|results?|cancel(?:led)?|newsletter|cfp)\b"
    r"|^announc(?:e(?:ment)?|ing)\b|\bCVE-\d{4}-\d+"
    r"|^(?:the )?(?:release of )?apache [^?]{2,80}\b(?:is |are )?(?:now )?(?:released|available)\W*$"
    r"|\bcall for (?:papers|presentations|speakers)\b",
    re.I,
)


def user_threads(messages: list[dict]) -> dict[str, dict]:
    """Threads that people started on user lists, by month: how many, how many nobody else
    has answered, and how many ``notices`` were left out of both, such as announcements."""
    threads = {}
    for m in sorted(messages, key=lambda m: m["at"]):
        if not USER_LIST.search(m["list"]):
            continue
        subject = bare_subject(m["subject"])
        reply = subject != " ".join(m["subject"].split())
        t = threads.get(subject.lower())
        if t:
            t["names"].add(name_key(m["name"]))
        else:  # a reply without its first mail belongs to an older thread, or another list
            threads[subject.lower()] = {
                "month": None if reply else m["at"][:7],
                "notice": bool(NOTICE.search(subject)),
                "names": {name_key(m["name"])},
            }
    out = {}
    for t in threads.values():
        if t["month"]:
            row = out.setdefault(t["month"], {"threads": 0, "unanswered": 0, "notices": 0})
            if t["notice"]:
                row["notices"] += 1
            else:
                row["threads"] += 1
                row["unanswered"] += len(t["names"]) == 1
    return out


# --- Months ---


def month_index(ym: str) -> int:
    return int(ym[:4]) * 12 + int(ym[5:7]) - 1


def months_back(today: date, n: int) -> list[str]:
    """The current month and the ``n`` before it, newest first."""
    i = month_index(today.isoformat())
    return [f"{(i - k) // 12}-{(i - k) % 12 + 1:02d}" for k in range(n + 1)]


def is_final(ym: str, today: date) -> bool:
    y, m = divmod(month_index(ym) + 1, 12)
    return (today - date(y, m + 1, 1)).days >= SETTLED_DAYS


def digest_month(emails: list[dict], list_name: str) -> dict:
    """What the cache keeps of one month: counts of tool mail, and for mail by
    people the sender's name, subject, time and id. Never bodies or addresses."""
    tools, people, acting = {}, [], set()
    for e in emails:
        kind = classify(e.get("from", ""), e.get("subject", ""))
        if kind == "person":
            name, address = split_sender(e.get("from", ""))
            people.append(
                {
                    "at": datetime.fromtimestamp(e["epoch"], UTC).isoformat(timespec="minutes")[:16],
                    "name": name or address,
                    "subject": " ".join((e.get("subject") or "").split())[:300],
                    "id": e.get("mid") or e.get("id") or "",
                    "list": list_name,
                }
            )
        else:
            tools[kind] = tools.get(kind, 0) + 1
            if who := acting_name(e.get("from", "")):
                acting.add(who)
    return {"tools": tools, "people": people, "acting": sorted(acting)}


# --- Output ---


def build_output(pid: str, committee: dict, cache: dict, status: str, today: date) -> dict:
    roster = {i: p.get("name", "") for i, p in committee.get("roster", {}).items()}
    window = months_back(today, MONTHS)
    # Six finished months. The current one counts too, or a reply sent today
    # would leave a member "not seen".
    lately = set(months_back(today, PMC_MONTHS))
    empty = {"people": 0, "automated": 0, "total": 0}
    by_month = {m: {**empty, "tools": {}} for m in reversed(window)}
    lists, messages = {}, []
    wrote, acted = set(), set()
    for key, month in cache["months"].items():
        name, ym = key.split("|")
        # A list may have been left out since it was cached.
        if ym not in by_month or NOT_DISCUSSION.search(name):
            continue
        # Mail that a newer rule knows to be from a tool moves over.
        kinds = dict(month["tools"])
        by_people = []
        for m in month["people"]:
            if (kind := kind_now(m)) == "person":
                by_people.append(m)
            else:
                kinds[kind] = kinds.get(kind, 0) + 1
        people, tools = len(by_people), sum(kinds.values())
        for row in (by_month[ym], lists.setdefault(name, dict(empty))):
            row["people"] += people
            row["automated"] += tools
            row["total"] += people + tools
        for kind, n in kinds.items():
            by_month[ym]["tools"][kind] = by_month[ym]["tools"].get(kind, 0) + n
        messages += by_people
        if ym in lately:
            wrote |= {match_roster(m["name"], roster) for m in by_people}
            acted |= {match_roster(n, roster) for n in month["acting"]}
    wrote.discard(None)
    acted = acted - wrote - {None}
    last = max(messages, key=lambda m: m["at"], default=None)
    return {
        "schema": SCHEMA,
        "module": "list-activity",
        "project": pid,
        "name": committee.get("name", pid),
        "status": status,
        "checked": cache.get("checked"),
        "domain": cache["domain"],
        "covers": {"from": window[-1], "to": window[0]},
        "source": f"{ARCHIVE}list.html?dev@{cache['domain']}",
        "by_month": by_month,
        "lists": [{"list": n, **v} for n, v in sorted(lists.items(), key=lambda x: -x[1]["total"]) if v["total"]],
        "last_person": last
        and {
            "date": last["at"][:10],
            "list": last["list"],
            "source": f"{ARCHIVE}thread/{urllib.parse.quote(last['id'])}",
        },
        "pmc_seen": {
            "from": min(lately),
            "to": max(lately),
            "roster": len(roster),
            "wrote": sorted(roster[i] for i in wrote),
            "tools_only": sorted(roster[i] for i in acted),
        }
        if roster
        else None,
        "threads": find_threads(messages, committee.get("name", pid)),
        "user_threads": user_threads(messages),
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


def stats_url(list_name: str, domain: str, ym: str) -> str:
    return f"{ARCHIVE}api/stats.lua?" + urllib.parse.urlencode({"list": list_name, "domain": domain, "d": ym})


def fetch_month(fetch, list_name: str, domain: str, ym: str) -> tuple[dict, dict]:
    """(digest, {month: message count} for the whole archive of the list)."""
    doc = fetch(stats_url(list_name, domain, ym))
    emails = doc.get("emails")
    # An empty Lua table arrives as {}.
    if emails == {}:
        emails = []
    if not isinstance(emails, list) or "active_months" not in doc:
        raise ValueError(f"unexpected answer for {list_name}@{domain} {ym}")
    if len(emails) < (doc.get("hits") or 0):
        raise ValueError(f"{list_name}@{domain} {ym}: {len(emails)} of {doc['hits']} messages sent")
    return digest_month(emails, list_name), doc["active_months"] or {}


def read_months(cache: dict, fetch, name: str, domain: str, today: date) -> None:
    """Read this month of one list again, and the earlier months that are not final in the cache."""
    newest, *earlier = months_back(today, MONTHS)
    cache["months"][f"{name}|{newest}"], active = fetch_month(fetch, name, domain, newest)
    for ym in earlier:
        key = f"{name}|{ym}"
        if key in cache["final"]:
            continue
        if active.get(ym):
            cache["months"][key] = fetch_month(fetch, name, domain, ym)[0]
        if is_final(ym, today):
            cache["final"].append(key)


def update_project(pid: str, committee: dict, archive: dict, data_dir: Path, fetch, today: date) -> dict | None:
    """Refresh one project and write its file. Returns the document, or None."""
    cache_path = data_dir / "_cache" / f"{pid}.json"
    cache = read_json(cache_path)
    domain = f"{DOMAIN_FOR_ID.get(pid, pid)}.apache.org"
    if not cache or cache.get("parser") != PARSER:
        cache = {"parser": PARSER, "domain": domain, "months": {}, "final": []}
    status, detail = "ok", None
    try:
        names = [n for n in archive.get(domain, {}) if not NOT_DISCUSSION.search(n)]
        if not names:
            raise ValueError(f"no public discussion list at {domain}")
        for name in sorted(names):
            read_months(cache, fetch, name, domain, today)
        cache["checked"] = today.isoformat()
    except (OSError, ValueError) as e:
        print(f"  {pid}: {e}", file=sys.stderr)
        status, detail = "degraded", f"not all list mail could be read ({e})"
    if not cache.get("checked"):
        # Never finished: keep what arrived for next time, but publish nothing.
        if cache["months"]:
            write_json(cache_path, cache)
        return None
    write_json(cache_path, cache)
    doc = {**build_output(pid, committee, cache, status, today), "detail": detail}
    write_json(data_dir / f"{pid}.json", doc)
    return doc


def rebuild(data_dir: Path, committees: dict, today: date) -> int:
    """Apply changed topics, tool rules or rosters to the cached mail. Does not read the archives."""
    for path in sorted((data_dir / "_cache").glob("*.json")):
        cache, old = read_json(path), read_json(data_dir / path.name)
        if cache and cache.get("parser") == PARSER and old and path.stem in committees:
            doc = build_output(path.stem, committees[path.stem], cache, old["status"], today)
            write_json(data_dir / path.name, {**doc, "detail": old.get("detail")})
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    choice = ap.add_mutually_exclusive_group()
    choice.add_argument("--project", action="append", help="only this committee id (repeatable)")
    add_due_option(choice)
    choice.add_argument(
        "--group", type=int, choices=(1, 2, 3), help="only projects on this reporting cycle: 1 is Jan, Apr, Jul, Oct"
    )
    ap.add_argument("--rebuild", action="store_true", help="apply changed rules to mail already cached")
    add_cache_option(ap)
    add_robots_option(ap)
    args = ap.parse_args(argv)
    data_dir = cache_folder("list-activity", args.cache_dir)
    fetch = Access(
        USER_AGENT, respect_disallow=args.respect_disallow
    ).json  # reads robots.txt first, and waits between requests
    today = datetime.now(UTC).date()
    committees = {c["id"]: c for c in fetch(COMMITTEES)}
    if args.rebuild:
        return rebuild(data_dir, committees, today)
    wanted = args.project or (
        due_projects(fetch, committees)
        if args.due
        else [i for i, c in sorted(committees.items()) if not args.group or c.get("reporting") == args.group]
    )
    unknown = [p for p in wanted if p not in committees]
    if unknown:
        print(f"not in the committee list: {', '.join(unknown)}", file=sys.stderr)
    archive = fetch(f"{ARCHIVE}api/preferences.lua")["lists"]
    failed = 0
    wanted = [p for p in wanted if p in committees]
    for n, pid in enumerate(wanted, 1):
        doc = update_project(pid, committees[pid], archive, data_dir, fetch, today)
        failed += doc is None or doc["status"] != "ok"
        print(f"{n}/{len(wanted)} {pid}", flush=True)
    print(f"{len(wanted)} projects, {failed} failed")
    return 1 if failed or unknown else 0


if __name__ == "__main__":
    raise SystemExit(main())
