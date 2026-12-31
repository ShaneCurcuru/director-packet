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
"""Roster changes: who chairs each PMC and since when, and who joined or left.

Self-contained: standard library only, and imports nothing from the other
modules. Reads public sources and writes

    cache/roster-changes/<project>.json   one file per project
    cache/roster-changes/_cache/          this module's own cache, with its roster snapshots

Sources, all public:
  - the per-project pages of the published Board minutes: chair appointments,
    Board decisions, and the additions each PMC reported
  - Whimsy's public committee-info.json: the PMC, its chair, and join dates
  - Whimsy's public LDAP files: committers

The minutes say when a chair was appointed, but run about a month behind. The
roster says who is chair now, but not since when. So both are kept, and the
output says when they disagree.

No public source records departures. This module finds them by comparing each
roster with the one from its previous run, so they are known only from the day
of the first run. committee-info.txt has them, but needs private access.

A source that fails keeps its old data and marks the project "degraded".
See README.md for the file format.
"""

import argparse
import hashlib
import html
import json
import os
import re
import sys
import unicodedata
import urllib.error
from datetime import UTC, date, datetime
from itertools import pairwise
from pathlib import Path

from asf_access import Access, add_robots_option
from cache_folder import add_cache_option, cache_folder
from due_projects import add_due_option, due_projects

MINUTES = "https://www.apache.org/foundation/board/minutes/"
COMMITTEE_INFO = "https://whimsy.apache.org/public/committee-info.json"
LDAP_PROJECTS = "https://whimsy.apache.org/public/public_ldap_projects.json"
LDAP_PEOPLE = "https://whimsy.apache.org/public/public_ldap_people.json"
COMMITTEE_PAGE = "https://projects.apache.org/committee.html?"
SCHEMA = 1  # format of the files other modules read
PARSER = 2  # bump when parse_page() changes: pages are read again
FIRST_CHAIR_DAYS = 45  # an appointment this soon after "Establish" is the first chair
DOUBTED_DROP = 60  # percent: a roster that loses this much is not believed at once
SAME_ADDITION_DAYS = 31  # two sources may date one addition this far apart
USER_AGENT = "asf-roster-changes/0.1"

# Index entries that are not project committees.
NOT_PROJECTS = {"Sponsor Relations", "Infrastructure Administrator"}
# Committee id -> page name, where the names do not match by themselves.
PAGE_FOR_ID = {
    "httpd": "HTTP Server",
    "apr": "Portable Runtime (APR)",
    "perl": "Perl",
    "ws": "Web Services",
    "logging": "Logging Services",
    "trafficserver": "Traffic Server",
    "xmlgraphics": "XML Graphics",
    "comdev": "Community Development",
    "empire-db": "Empire-db",
}
ID_FOR_PAGE = {name: cid for cid, name in PAGE_FOR_ID.items()}


# --- Names (pure functions) ---


def name_words(name: str) -> list[str]:
    """Words of a name in lower case, without accents."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).lower()
    plain = plain.translate(str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ß": "ss", "ı": "i"}))
    return re.findall(r"[^\W\d_]+", plain)


def same_person(a: str, b: str) -> bool:
    """Whether two spellings fit one person: "Matt Benson" and "Matthew Jason
    Benson", "J Pai" and "Jaikiran Pai", "Lei Wang" and "Wang Lei".

    They must share a full word, and every other word of the shorter name must
    start like a word of the longer one (three letters, or an initial)."""
    x, y = sorted((name_words(a), name_words(b)), key=len)
    if not {w for w in x if len(w) > 1} & {w for w in y if len(w) > 1}:
        return "".join(sorted(x)) == "".join(sorted(y)) != ""
    left = list(y)
    for w in sorted(x, key=len, reverse=True):
        hit = next((v for v in left if v == w), None) or next(
            (v for v in left if v[: min(3, len(v), len(w))] == w[: min(3, len(v), len(w))]), None
        )
        if not hit:
            return False
        left.remove(hit)
    return True


# --- Reading the minutes pages (pure functions) ---


def text_of(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def project_id(page_name: str) -> str:
    return ID_FOR_PAGE.get(page_name) or re.sub(r"[^a-z0-9]", "", page_name.lower())


def parse_index(page: str) -> dict[str, dict]:
    """{project id: {name, href}} for current committees."""
    start = page.find('id="committees"')
    end = page.find('id="podlings"', start)
    if start < 0 or end < 0:
        raise ValueError("the minutes index no longer has a Committees section")
    out = {}
    for href, name in re.findall(r'<a href="([^"#/]+\.html)">([^<]+)</a>', page[start:end]):
        name = html.unescape(name)
        if name not in NOT_PROJECTS:
            out[project_id(name)] = {"name": name, "href": href}
    return out


def _table(page: str, section: str) -> list[list[tuple[str, str | None]]]:
    start = page.find(f'<h2 id="{section}"')
    if start < 0:
        return []
    end = page.find("<h2", start + 4)
    rows = []
    for row in re.findall(r"<tr>(.*?)</tr>", page[start : end if end > 0 else None], re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if cells:
            rows.append([(text_of(c), (re.search(r'href="([^"]+)"', c) or [None, None])[1]) for c in cells])
    return rows


# The sentences of the usual report template.
# A list item can wrap over lines, and a name can hold a dash.
_ADDED = re.compile(
    r"^[ \t]*(?:[-*\u2022]+[ \t]+)?((?:[^\n]|\n(?![ \t]*(?:[-*\u2022]|\n))){2,80}?)\s+was\s+added\s+"
    r"(to\s+the\s+PMC|as\s+(?:a\s+)?PMC\s+member|as\s+(?:a\s+)?committer)\s+on\s+(\d{4}-\d\d-\d\d)",
    re.I | re.M,
)
_LAST = re.compile(r"No new (PMC members?|committers?)\. Last addition was (.{2,80}?) on (\d{4}-\d\d-\d\d)", re.I)
_SIZE = re.compile(r"There are currently (\d+) committers? and (\d+) PMC members?", re.I)


def is_date(text: str) -> bool:
    try:
        return bool(date.fromisoformat(text))
    except ValueError:
        return False


def parse_additions(text: str) -> list[dict]:
    """[{kind, name, date}] for the additions a report names. An impossible date, such as 2026-06-31, is left out."""
    flat = " ".join(text.split())
    found = [(role, name, day) for name, role, day in _ADDED.findall(text)] + _LAST.findall(flat)
    return [
        {"kind": "pmc" if "pmc" in role.lower() else "committer", "name": " ".join(name.split()), "date": day}
        for role, name, day in found
        if is_date(day)
    ]


def parse_page(page: str) -> dict:
    """The facts this module keeps from one project's page. No report text."""
    if not re.search(r'<h2 id="(?:reports|appointments|decisions)"', page):
        raise ValueError("the project page has none of the expected sections")
    reports = []
    start = page.find('<h2 id="reports"')
    if start >= 0:
        for day, head, body in re.findall(
            r'<h3 id="(\d{4}-\d\d-\d\d)[^"]*">(.*?)</h3>(.*?)(?=<h3|<h2|</main|<footer|$)', page[start:], re.S
        ):
            who = re.search(r"&mdash;\s*(.*?)<a class", head, re.S)
            who = text_of(who[1]) if who else None
            if who and "Incubator's report" in who.replace("\u2019", "'"):
                continue  # a podling has no chair and no PMC
            link = re.search(r'href="([^"#]+#[^"]+)"', head)
            text = "\n\n".join(text_of(p) for p in re.findall(r"<pre[^>]*>(.*?)</pre>", body, re.S))
            size = _SIZE.search(" ".join(text.split()))
            reports.append(
                {
                    "date": day,
                    "by": who,
                    "source": MINUTES + link[1] if link else None,
                    "additions": parse_additions(text),
                    "size": {"committers": int(size[1]), "pmc": int(size[2])} if size else None,
                }
            )
    return {
        "appointments": [
            {"date": r[0][0], "action": r[1][0], "source": MINUTES + r[1][1] if r[1][1] else None}
            for r in _table(page, "appointments")
            if len(r) >= 2
        ],
        "decisions": [
            {"date": r[0][0], "decision": r[1][0], "outcome": r[3][0], "source": MINUTES + r[1][1] if r[1][1] else None}
            for r in _table(page, "decisions")
            if len(r) >= 4
        ],
        "reports": reports,
    }


# --- The chair (pure functions) ---


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def appointments(minutes: dict, page_url: str) -> list[dict]:
    """[{name, date, source, minutes}] oldest first, one for each day and person.

    The page lists appointments in one table. The newest, whose minutes are not
    published yet, are only in the table of decisions: "New chair, Kim Lee" or
    "Established, Kim Lee as VP". ``minutes`` is False for those.
    """
    found = []
    for a in minutes["appointments"]:
        if m := re.match(r"Appointed (.+)$", a["action"]):
            found.append({"name": m[1], "date": a["date"], "source": a["source"] or page_url, "minutes": True})
    for d in minutes["decisions"]:
        m = re.match(r"New chair, (.+)$", d["decision"], re.I) or re.match(
            r"Established, (.+?) as (?:VP|Vice President|chair)", d["decision"], re.I
        )
        if m and d["outcome"].startswith("approved"):
            found.append(
                {
                    "name": m[1],
                    "date": d["date"],
                    "source": d["source"] or page_url,
                    "minutes": "pending" not in d["outcome"],
                }
            )
    # A resolution that changed the chair, where the page does not say to whom.
    # The next report shows who it was.
    for d in minutes["decisions"]:
        if (
            re.search(r"\b(?:change|alter)\b.*\bchair\b", d["decision"], re.I)
            and d["outcome"].startswith("approved")
            and not any(f["date"] == d["date"] for f in found)
        ):
            after = [r for r in minutes["reports"] if r["by"] and r["date"] > d["date"]]
            if after:
                found.append(
                    {
                        "name": min(after, key=lambda r: r["date"])["by"],
                        "date": d["date"],
                        "source": d["source"] or page_url,
                        "minutes": True,
                    }
                )
    out = []
    for a in sorted(found, key=lambda a: (a["date"], a["minutes"])):
        if not any(o["date"] == a["date"] and same_person(o["name"], a["name"]) for o in out):
            out.append(a)
    return out


def established(minutes: dict, page_url: str) -> dict | None:
    """The oldest approved decision to establish the project."""
    found = [
        {"date": d["date"], "source": d["source"] or page_url}
        for d in minutes["decisions"]
        if re.search(r"\b(?:re-?)?establish", d["decision"], re.I) and d["outcome"].startswith("approved")
    ]
    return min(found, key=lambda d: d["date"], default=None)


def chair_history(minutes: dict, page_url: str) -> dict:
    """Who chaired the PMC, and when that last changed.

    ``answer`` is "changed", "never" (still the first chair) or "unknown".
    ``since`` is the day the Board appointed the newest chair. An appointment of
    someone who is already chair is not a change; it is kept in "again".
    """
    terms = []
    for a in appointments(minutes, page_url):
        if terms and same_person(terms[-1]["name"], a["name"]):
            terms[-1]["again"].append({k: a[k] for k in ("date", "source")})
        else:
            terms.append(
                {"name": a["name"], "since": a["date"], "source": a["source"], "minutes": a["minutes"], "again": []}
            )
    start = established(minutes, page_url)
    if not terms:
        return {
            "answer": "unknown",
            "why": "The minutes page lists no chair appointment.",
            "established": start,
            "terms": [],
        }
    first = terms[0]
    previous = {"name": terms[-2]["name"], "basis": "minutes"} if len(terms) > 1 else None
    out = {
        "answer": "changed",
        "name": terms[-1]["name"],
        "since": terms[-1]["since"],
        "source": terms[-1]["source"],
        "minutes": terms[-1]["minutes"],
        "previous": previous,
        "established": start,
        "terms": terms[::-1],
    }
    if len(terms) > 1:
        return out
    # One known chair: the first, or one whose predecessors the page does not list?
    before = [
        r
        for r in minutes["reports"]
        if r["by"]
        and r["date"] < first["since"]
        and not same_person(r["by"], first["name"])
        and not re.search(r"vacant", r["by"], re.I)
    ]
    if before:
        out["previous"] = {"name": max(before, key=lambda r: r["date"])["by"], "basis": "reports"}
    elif start and _days(start["date"], first["since"]) <= FIRST_CHAIR_DAYS:
        out["answer"] = "never"
    elif not start:
        out["answer"] = "unknown"
        out["why"] = "The minutes page lists one appointment, and does not show if there was a chair before."
    return out


def compare_chair(history: dict, roster_chairs: list[str] | None) -> dict:
    """Whether the public roster names the same chair as the minutes."""
    if not roster_chairs:
        return {"result": "not-checked", "names": roster_chairs or []}
    if history["answer"] == "unknown" and not history["terms"]:
        return {"result": "only-roster", "names": roster_chairs}
    agree = any(same_person(history["name"], n) for n in roster_chairs)
    return {"result": "agree" if agree else "differ", "names": roster_chairs}


# --- People who joined or left (pure functions) ---

KINDS = {"pmc": "pmc-joined", "committer": "committer-joined"}


def clean_name(words: str) -> str | None:
    """The name alone, from what stood before "was added". None if it is no name."""
    words = re.sub(r"^#.*\? ", "", words)  # a question that some templates print
    if "##" in words:
        return None
    words = re.sub(r"^.*(?:: |\b\w{2,}\. |\d\. |\d{4}-\d\d-\d\d )", "", words)
    words = re.sub(r"^(?:(?:in|during) the (?:last|past) \w+|recently|we welcomed),? ", "", words, flags=re.I)
    words = re.sub(r"\s*\([^)]*\)$|, .*", "", words).strip(" -*+\u2022,")
    return words if re.search(r"[^\W\d_]", words) else None


def joined(minutes: dict | None, roster: dict | None) -> list[dict]:
    """Additions from the roster's join dates and from the PMC's own reports.

    The roster has a date for each current PMC member. Reports also name people
    who have left since, and committers, for whom no public list has dates."""
    out = [
        {"kind": "pmc-joined", "date": p["date"], "name": p["name"], "id": i, "basis": "roster"}
        for i, p in (roster or {}).get("pmc", {}).items()
        if p.get("date")
    ]
    seen = {}
    for r in sorted((minutes or {}).get("reports", []), key=lambda r: r["date"]):
        for a in r["additions"]:
            a = {**a, "name": clean_name(a["name"])}
            if a["name"] and a["date"] <= r["date"]:
                seen.setdefault(
                    (KINDS[a["kind"]], a["date"], " ".join(sorted(name_words(a["name"])))),
                    {
                        "kind": KINDS[a["kind"]],
                        "date": a["date"],
                        "name": a["name"],
                        "basis": "reports",
                        "source": r["source"],
                    },
                )
    for e in seen.values():
        if not any(
            o["kind"] == e["kind"]
            and abs(_days(o["date"], e["date"])) <= SAME_ADDITION_DAYS
            and same_person(o["name"], e["name"])
            for o in out
        ):
            out.append(e)
    return out


def snapshot_changes(old: dict, new: dict, names: dict) -> list[dict]:
    """What differs between two snapshots. The change happened after ``after``
    and was found on ``date``; a join date in the roster is used when given."""
    span = {"date": new["date"], "after": old["date"], "basis": "snapshot"}
    out = []
    for i in sorted(set(old["pmc"]) - set(new["pmc"])):
        out.append({"kind": "pmc-left", **span, "id": i, "name": old["pmc"][i]["name"]})
    if old.get("committers") is not None and new.get("committers") is not None:
        before, now = set(old["committers"]), set(new["committers"])
        for i in sorted(before ^ now):
            out.append(
                {"kind": "committer-joined" if i in now else "committer-left", **span, "id": i, "name": names.get(i, i)}
            )
    if old["chairs"] and new["chairs"] and set(old["chairs"]) != set(new["chairs"]):
        out.append(
            {
                "kind": "chair",
                **span,
                "id": ",".join(sorted(new["chairs"])),
                "name": ", ".join(new["chairs"][i] for i in sorted(new["chairs"])),
            }
        )
    return out


def collapsed(old: dict, new: dict) -> list[str]:
    """Which lists of people lost so many that the new one may be a broken file."""
    sizes = [(what, len(old.get(what) or ()), new.get(what)) for what in ("pmc", "committers")]
    return [
        what
        for what, before, people in sizes
        if before >= 4 and people is not None and (before - len(people)) * 100 >= before * DOUBTED_DROP
    ]


def confirms(old: dict, doubted: dict | None, new: dict) -> bool:
    """Whether a later roster lacks the same people as the one that was not believed."""
    if not doubted or doubted["date"] >= new["date"] or collapsed(doubted, new):
        return False
    for what in collapsed(old, new):
        if what not in collapsed(old, doubted) or (set(old[what]) - set(doubted[what])) & set(new[what]):
            return False
        # The date is that of the PMC file. The committers are in another one, which can stay broken for days.
        if what == "committers" and doubted.get("committers_file") == new.get("committers_file"):
            return False
    return True


def size_drops(minutes: dict | None) -> list[dict]:
    """Pairs of reports in a row where the PMC reported fewer people than before.
    They show that somebody left, but not who."""
    sized = sorted((r for r in (minutes or {}).get("reports", []) if r.get("size")), key=lambda r: r["date"])
    return [
        {
            "from": a["date"],
            "to": b["date"],
            "source": b["source"],
            "pmc": [a["size"]["pmc"], b["size"]["pmc"]],
            "committers": [a["size"]["committers"], b["size"]["committers"]],
        }
        for a, b in pairwise(sized)
        if b["size"]["pmc"] < a["size"]["pmc"] or b["size"]["committers"] < a["size"]["committers"]
    ][::-1]


def size_year_ago(sized: list[dict], day: str) -> dict | None:
    """The PMC size in the report closest to a year before ``day``, 9 to 15 months back."""
    near = [r for r in sized if 270 <= _days(r["date"], day) <= 460]
    r = min(near, key=lambda r: abs(_days(r["date"], day) - 365), default=None)
    return r and {"date": r["date"], "source": r["source"], **r["size"]}


def newest(events: list[dict], kind: str) -> dict | None:
    return max((e for e in events if e["kind"] == kind), key=lambda e: e["date"], default=None)


# --- Output ---


def build_output(pid: str, name: str, page_url: str | None, cache: dict, problems: list[str]) -> dict:
    minutes, roster = cache.get("minutes"), cache.get("roster")
    base = {"schema": SCHEMA, "module": "roster-changes", "project": pid, "name": name}
    if not minutes and not roster:
        detail = "; ".join(problems) or "nothing has been collected"
        return {**base, "status": "missing", "detail": detail, "failed": bool(problems)}
    page_url = page_url or MINUTES
    if minutes:
        chair = chair_history(minutes, page_url)
    else:
        chair = {"answer": "unknown", "why": "The published minutes were not read.", "established": None, "terms": []}
    # A chair change that a snapshot found is only a cross-check: the Board's
    # own date comes from the minutes.
    chair["roster"] = {
        **compare_chair(chair, list(roster["chairs"].values()) if roster else None),
        "date": roster["date"] if roster else None,
    }
    log = joined(minutes, roster) + (cache.get("log") or [])
    log += [
        {"kind": "chair", "date": t["since"], "name": t["name"], "basis": "minutes", "source": t["source"]}
        for t in chair["terms"]
    ]
    for d in (minutes or {}).get("decisions", []):
        if re.search(
            r"\bfrom\b.*\bPMC\b|Change .*(?:Management Committee|\bPMC\b)(?!.*chair)|reboot", d["decision"], re.I
        ) and d["outcome"].startswith("approved"):
            log.append(
                {
                    "kind": "board-decision",
                    "date": d["date"],
                    "name": d["decision"],
                    "basis": "minutes",
                    "source": d["source"] or page_url,
                }
            )
    for e in log:
        e.setdefault("source", COMMITTEE_PAGE + pid)
    # A committer found by a snapshot and then named in a report is one event.
    named = [e for e in log if e["kind"] == "committer-joined" and e["basis"] == "reports"]
    log = [
        e
        for e in log
        if not (
            e["kind"] == "committer-joined"
            and e["basis"] == "snapshot"
            and any(
                same_person(n["name"], e["name"])
                and 0
                <= _days(n["date"], e["date"]) + SAME_ADDITION_DAYS
                <= _days(e["after"], e["date"]) + 2 * SAME_ADDITION_DAYS
                for n in named
            )
        )
    ]
    # The same chair change, seen in the minutes and in a snapshot.
    log = [
        e
        for e in log
        if not (
            e["kind"] == "chair"
            and e["basis"] == "snapshot"
            and any(same_person(t["name"], e["name"]) and t["since"] <= e["date"] for t in chair["terms"][:1])
        )
    ]
    log.sort(key=lambda e: (e["date"], e["kind"], e["name"]), reverse=True)
    # Who is still away, each with the last time they left. The log also has those who came back.
    here = {"pmc-left": (roster or {}).get("pmc"), "committer-left": (roster or {}).get("committers")}
    away = {
        (e["kind"], e["id"]): e for e in reversed(log) if e["kind"] in here and e["id"] not in (here[e["kind"]] or ())
    }
    away = [e for e in log if e in away.values()]
    sized = [r for r in (minutes or {}).get("reports", []) if r.get("size")]
    since = cache.get("watching_since")
    reported = max((r["date"] for r in (minutes or {}).get("reports", [])), default=None)
    return {
        **base,
        "status": "degraded" if problems else "ok",
        "detail": "; ".join(problems) or None,
        "checked": max(filter(None, [cache.get("minutes_checked"), roster and roster["date"]]), default=None),
        "covers": {
            "from": min((e["date"] for e in log), default=None),
            "minutes": max((r["date"] for r in (minutes or {}).get("reports", [])), default=None),
            "roster": roster["date"] if roster else None,
        },
        "source": page_url,
        "chair": chair,
        "last_pmc_addition": newest(log, "pmc-joined"),
        "last_committer_addition": newest(log, "committer-joined"),
        "committers_known_to": max(
            filter(
                None,
                [
                    reported,
                    roster["date"]
                    if roster and roster.get("committers") is not None and since and since < roster["date"]
                    else None,
                ],
            ),
            default=None,
        ),
        "departures": {
            "watching_since": since,
            "found": away if since else None,
            "size_drops": size_drops(minutes),
        },
        "size": {
            "pmc": len(roster["pmc"]) if roster else None,
            "committers": len(roster["committers"]) if roster and roster.get("committers") is not None else None,
            "source": COMMITTEE_PAGE + pid,
            "year_ago": size_year_ago(sized, roster["date"]) if roster else None,
            "reported": {**max(sized, key=lambda r: r["date"])["size"], "date": max(r["date"] for r in sized)}
            if sized
            else None,
        },
        "log": log,
    }


def summary_row(doc: dict) -> dict:
    if doc["status"] == "missing":
        return {"name": doc["name"], "status": "missing"}
    c = doc["chair"]
    return {
        "name": doc["name"],
        "status": doc["status"],
        "chair": {
            "answer": c["answer"],
            "name": c.get("name"),
            "since": c.get("since"),
            "roster": c["roster"]["result"],
        },
        **{k: (doc[k] or {}).get("date") for k in ("last_pmc_addition", "last_committer_addition")},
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


def fetcher(access: Access):
    """fetch(url, etag) -> (status, body, etag). 304 means the cached copy is current."""

    def fetch(url: str, etag: str | None = None) -> tuple[int, str, str | None]:
        try:
            r = access.open(url, {"If-None-Match": etag} if etag else {})
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return 304, "", etag
            raise
        return r.status, r.body.decode("utf-8", "replace"), r.headers.get("etag")

    return fetch


def fetch_rosters(fetch, today: date, folder: Path | None = None) -> tuple[dict, dict, list[str]]:
    """({project id: snapshot}, {committer id: name}, problems).

    ``folder`` holds copies of the three Whimsy files, for a machine that
    cannot reach whimsy.apache.org. The snapshot has the date in the file."""
    problems = []

    def read(url, key):
        nonlocal today
        try:
            file = url.rsplit("/", 1)[1]
            doc = json.loads((folder / file).read_text(encoding="utf-8") if folder else fetch(url)[1])
            if key == "committees":
                today = date.fromisoformat(doc["last_updated"][:10])
            got = doc[key]
            if not isinstance(got, dict) or not got:
                raise ValueError(f"no {key}")
            return got
        except (OSError, ValueError, KeyError, TypeError) as e:
            problems.append(f"{url.rsplit('/', 1)[1]}: {e!r}")
            return {}

    committees = read(COMMITTEE_INFO, "committees")
    groups = read(LDAP_PROJECTS, "projects") if committees else {}
    people = read(LDAP_PEOPLE, "people") if groups else {}
    names = {i: p.get("name", i) for i, p in people.items()}
    version = hashlib.sha256(json.dumps(groups, sort_keys=True).encode()).hexdigest()[:16]
    out = {}
    for pid, c in committees.items():
        if c.get("roster"):
            out[pid] = {
                "date": today.isoformat(),
                "chairs": {i: p["name"] for i, p in (c.get("chair") or {}).items()},
                "pmc": {i: {"name": p["name"], "date": p.get("date")} for i, p in c["roster"].items()},
                "committers": sorted(groups[pid]["members"]) if (groups.get(pid) or {}).get("members") else None,
                "committers_file": version,  # changes when anything in that file does
            }
    return out, names, problems


def take_snapshot(cache: dict, new: dict, names: dict) -> str | None:
    """Put a new roster in the cache and log what changed. Returns why not, or None."""
    old = cache.get("roster")
    if old:
        if new["date"] < old["date"]:
            return f"the roster of {new['date']} is older than the one kept"
        if (fell := collapsed(old, new)) and not confirms(old, cache.get("doubted"), new):
            if new["date"] > (cache.get("doubted") or {}).get("date", ""):
                cache["doubted"] = new
            sizes = ", ".join(f"{what} from {len(old[what])} to {len(new[what])}" for what in fell)
            return f"the public roster fell ({sizes}), so a later one must show the same first"
        if new["committers"] is None:
            new = {**new, "committers": old.get("committers")}
        cache.setdefault("log", []).extend(snapshot_changes(old, new, names))
    cache.setdefault("watching_since", new["date"])
    cache["roster"] = new
    cache.pop("doubted", None)
    return None


def read_minutes(cache: dict, url: str, fetch) -> None:
    """Bring the minutes in the cache up to date. Raises when the page looks wrong."""
    old = cache.get("minutes") or {}
    current = old and cache.get("parser") == PARSER
    code, page, etag = fetch(url, cache.get("etag") if current else None)
    if code == 304:
        return
    fresh = parse_page(page)
    for part in ("appointments", "reports"):
        if old.get(part) and not fresh[part]:
            raise ValueError(f"the page lost all its {part}")
    cache.update(minutes=fresh, etag=etag, parser=PARSER)


def update_project(
    pid: str, entry: dict, rosters: dict, names: dict, roster_problems: list[str], data_dir: Path, fetch, today: date
) -> dict:
    """Refresh one project and write its file."""
    cache_path = data_dir / "_cache" / f"{pid}.json"
    cache = read_json(cache_path) or {}
    if cache_path.exists() and not cache:
        # It holds the only record of departures, so never write over it.
        raise SystemExit(f"{cache_path} cannot be read. Restore or remove it, then run again.")
    problems = list(roster_problems)
    url = MINUTES + entry["href"]
    try:
        read_minutes(cache, url, fetch)
        cache["minutes_checked"] = today.isoformat()
    except (OSError, ValueError) as e:
        problems.append(f"minutes: {e}")
    if pid in rosters:
        if why := take_snapshot(cache, rosters[pid], names):
            problems.append(why)
    elif not roster_problems:
        problems.append("not in the public roster")
    for p in problems[len(roster_problems) :]:
        print(f"  {pid}: {p}", file=sys.stderr)
    if cache.get("minutes") or cache.get("roster"):
        write_json(cache_path, cache)
    doc = build_output(pid, entry["name"], url, cache, problems)
    write_json(data_dir / f"{pid}.json", doc)
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    choice = ap.add_mutually_exclusive_group()
    choice.add_argument("--project", action="append", help="only this committee id (repeatable)")
    add_due_option(choice)
    add_cache_option(ap)
    add_robots_option(ap)
    ap.add_argument("--roster-dir", type=Path, help="read the three Whimsy files from this folder, not the network")
    ap.add_argument(
        "--rebuild", action="store_true", help="write the output again from stored facts, without the network"
    )
    args = ap.parse_args(argv)
    data_dir = cache_folder("roster-changes", args.cache_dir)
    today = datetime.now(UTC).date()
    index_path = data_dir / "index.json"
    index = read_json(index_path) or {}
    rows = index.get("projects", {})
    if args.rebuild:
        rosters, names, found = fetch_rosters(None, today, args.roster_dir) if args.roster_dir else ({}, {}, [])
        for p in found:
            print(f"roster: {p}", file=sys.stderr)
        for path in sorted((data_dir / "_cache").glob("*.json")):
            cache, old = read_json(path), read_json(data_dir / path.name)
            if cache and old:
                problems = [old["detail"]] if old.get("detail") else []
                if path.stem in rosters:
                    why = take_snapshot(cache, rosters[path.stem], names)
                    write_json(path, cache)
                    fresh = cache.get("minutes_checked") == today.isoformat()
                    problems = [why] if why else [] if fresh else ["the minutes were not read again"]
                doc = build_output(path.stem, old["name"], old.get("source"), cache, problems)
                write_json(data_dir / path.name, doc)
                rows[path.stem] = summary_row(doc)
        failed = sum(r["status"] != "ok" for r in rows.values())
        write_json(
            index_path, {**index, "status": "degraded" if failed else "ok", "projects": dict(sorted(rows.items()))}
        )
        print(f"{len(rows)} projects rebuilt, {failed} not complete")
        return 0
    access = Access(
        USER_AGENT, respect_disallow=args.respect_disallow
    )  # reads robots.txt first, and waits between requests
    fetch = fetcher(access)
    projects = parse_index(fetch(MINUTES)[1])
    wanted = due_projects(access.json, projects) if args.due else args.project or sorted(projects)
    unknown = [p for p in wanted if p not in projects]
    if unknown:
        print(f"not in the minutes index: {', '.join(unknown)}", file=sys.stderr)
    rosters, names, roster_problems = fetch_rosters(fetch, today, args.roster_dir)
    for p in roster_problems:
        print(f"roster: {p}", file=sys.stderr)
    rows = {p: r for p, r in rows.items() if p in projects}
    failed = 0
    wanted = [p for p in wanted if p in projects]
    for n, pid in enumerate(wanted, 1):
        doc = update_project(pid, projects[pid], rosters, names, roster_problems, data_dir, fetch, today)
        rows[pid] = summary_row(doc)
        failed += doc["status"] != "ok"
        print(f"{n}/{len(wanted)} {pid}", flush=True)
    write_json(
        index_path,
        {
            "schema": SCHEMA,
            "module": "roster-changes",
            "generated": today.isoformat(),
            "status": "degraded" if failed else "ok",
            "source": MINUTES,
            "projects": dict(sorted(rows.items())),
        },
    )
    print(f"{len(rows)} projects, {failed} failed")
    return 1 if failed or unknown else 0


if __name__ == "__main__":
    raise SystemExit(main())
