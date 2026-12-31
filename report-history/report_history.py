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
"""Report history: what each PMC told the Board, from the published minutes.

Self-contained: standard library only, and imports nothing from the other
modules. Reads the public per-project pages under
https://www.apache.org/foundation/board/minutes/ and writes

    cache/report-history/<project>.json          one file per project
    cache/report-history/index.json              one summary row per project, for list pages
    cache/report-history/_cache/<project>.json   this module's own cache

The phrases it looks for in reports are in phrases.toml, not in this file.

Published minutes do not change, so each meeting is stored once. A page is
fetched again only if the server says it changed (ETag). A failed fetch keeps
the old data and marks the project "degraded"; it never writes an empty file.
See README.md for the file format.
"""

import argparse
import difflib
import hashlib
import html
import json
import os
import re
import sys
import tomllib
import urllib.error
from datetime import UTC, date, datetime
from functools import cache as once
from itertools import pairwise
from pathlib import Path

from asf_access import Access, add_robots_option
from cache_folder import add_cache_option, cache_folder
from due_projects import add_due_option, due_projects

BASE = "https://www.apache.org/foundation/board/minutes/"
CALENDAR = "https://www.apache.org/foundation/board/calendar.html"
SCHEMA = 1  # format of the files other modules read
PARSER = 2  # bump when parsing changes: cached meetings are rebuilt
KEEP_MONTHS = 36  # meetings older than this are left out of the output
RECENT_REPORTS = 4  # how many of the newest reports "recurring" looks at
SAME_SENTENCE = 0.75  # share of words two sentences need, to count as the same
MINUTES_MONTHS = 12  # how far back the minutes are read for follow-ups
PHRASES = Path(__file__).with_name("phrases.toml")
USER_AGENT = "asf-report-history/0.1"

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


# --- Parsing (pure functions) ---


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


def parse_calendar(page: str) -> list[str]:
    """The dates of all meetings with published minutes."""
    found = set(re.findall(r'href="[^"]*/board_minutes_(\d{4})_(\d\d)_(\d\d)\.', page))
    if not found:
        raise ValueError("the Board calendar no longer links to minutes")
    return sorted("-".join(d) for d in found)


FOLLOW_UP = re.compile(
    r"^ {2,6}\* (?P<owner>[^\n:]{2,50}): (?P<text>.*?)\n\s*\[ (?P<project>[^\]\n]*?) (?P<report>\d{4}-\d\d-\d\d)"
    r"(?: \([^)\n]*\))? \]\n\s*Status:(?P<status>.*?)(?=^ {2,6}\* |^ ?\d+\. |\Z)",
    re.S | re.M,
)


def parse_follow_ups(page: str) -> list[dict]:
    """The "outstanding action items" in the minutes of one meeting: [{project, owner, text, report, status}].
    ``report`` is the meeting whose report led to it."""
    text = text_of(page)
    start = text.rfind("Review Outstanding Action Items")
    if start < 0:
        return []
    found = [m.groupdict() for m in FOLLOW_UP.finditer(text[start:])]
    return [{**{k: " ".join(v.split()) for k, v in f.items()}, "project": project_id(f["project"])} for f in found]


def follow_ups(pid: str, minutes: dict, since: str) -> list[dict]:
    """The Board's follow-ups for one project, newest first, each as the newest minutes have it.
    ``minutes`` is {date: {source, items}}. An item without a word on its status can still be finished."""
    last = {}
    for day in sorted(d for d in minutes if d >= since):
        for f in minutes[day]["items"]:
            if f["project"] == pid:
                row = {k: f[k] for k in ("owner", "text", "report", "status")}
                last[f["owner"], f["text"], f["report"]] = {**row, "minutes": day, "source": minutes[day]["source"]}
    return sorted(last.values(), key=lambda f: (f["report"], f["minutes"]), reverse=True)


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


STATE_WORDS = [  # first match wins
    ("attic", r"\battic\b"),
    ("at-risk", r"\bat[ -]risk\b"),
    ("ongoing", r"\bongoing\b|\bhealthy\b|\bactive\b"),
    ("dormant", r"\bdormant\b"),
    ("new", r"\bnew\b"),
]


STATE_LABEL = r"(?:(?:current|overall) )?project (?:status|state)"
# The heading may be marked up: "## Project status:", "- Project state:", "**Project status:**".
STATE_HEADING = re.compile(rf"^[ \t#*-]*{STATE_LABEL}\b[ \t*]*(?::[ \t*]*(.*))?$", re.I | re.M)
STATE_AGAIN = re.compile(rf"^[\s#*-]*(?:{STATE_LABEL}|(?:current )?status)\b[ \t*]*(?::[ \t*]*|$)", re.I)
# Text below a heading counts only if it opens with a state, said about the whole project.
OPENS_WITH_STATE = re.compile(
    r"(?:(?:the |our )?(?:[\w.]+ ){0,2}project (?:is|remains) (?:\w+ )?)?"
    r"(?:ongoing|active|healthy|dormant|at[ -]risk|new)\b(?! \w+ (?:was|were|is|are)\b)",
    re.I,
)


def state_words(text: str) -> str | None:
    """The words after "Project status:", on that line or below that heading."""
    m = re.search(
        r"^[ \t]*(?:current )?project (?:status|state)[ \t]*:[ \t]*(\S.*(?:\n(?!\s*\n|#|\s*issues?\b).+)*)",
        text,
        re.I | re.M,
    )
    if m:
        return m[1]
    for m in STATE_HEADING.finditer(text):
        for line in [m[1] or "", *text[m.end() :].splitlines()]:
            words = line.strip()
            while (rest := STATE_AGAIN.sub("", words)) != words:
                words = rest
            words = words.strip("-* \t")
            if words:  # the first line that says something
                if OPENS_WITH_STATE.match(words):
                    return words
                break
    return None


def declared_state(text: str) -> dict | None:
    """The state the PMC declared: its own words, plus a normalised key.

    ``key`` is None when the words match no known state. Readers should show
    ``words``; the key is only for comparing one report with another.
    """
    found = state_words(text)
    if not found:
        return None
    words = " ".join(found.split())
    # Some reports run straight on into the next heading.
    words = re.split(r"\bissues? for the board\b", words, flags=re.I)[0].strip("[]. ")
    if not words or re.fullmatch(r"none|n/?a|insert your own data here", words, re.I):  # the template, not filled in
        return None
    for key, pattern in STATE_WORDS:
        if re.search(pattern, words[:60], re.I):
            break
    else:
        key = None
    level = re.search(r"\b(high|moderate|low)\b", words, re.I)
    return {"words": words[:300], "key": key, "level": level[1].lower() if level else None}


def _is_date(text: str) -> bool:
    try:
        return bool(date.fromisoformat(text))
    except ValueError:  # a report can say 2026-06-31
        return False


def _last_addition(text: str, kind: str, meeting: str) -> dict | None:
    """Reads the Reporter tool's standard sentences about additions. A wrong date is not used: see odd_dates()."""
    flat = " ".join(text.split())
    label = "PMC members?" if kind == "pmc" else "committers?"
    # The name is optional, and must not run on to a date further down the report.
    name = r"((?:(?! #+ |\. [-*\u2022] |\d{4}-\d\d).)+?)"
    none_new = re.search(rf"No new {label}\. (?:The )?Last addition was (?:made |{name} )?on {_DATE}", flat, re.I)
    if none_new:
        day = _iso(none_new[2])
        return {"name": none_new[1] or "Name not given", "date": day} if day and day <= meeting else None
    both = r"as (?:a )?(?:committer and (?:a )?PMC member|PMC member and (?:a )?committer)"
    if kind == "pmc":
        role = rf"(?:to the PMC(?: and as (?:a )?committer)?|{both}|as (?:a )?PMC(?: member)?)"
    else:
        role = rf"(?:{both}|(?:to the PMC and )?as (?:a )?committer)"
    # A name can hold a hyphen, but not the " - " or " * " that starts the next item.
    item = r"(?:^| )[-*\u2022] ((?:(?! [-*\u2022] ).){2,80}?)"
    found = re.findall(rf"{item} was added {role} on {_DATE}", flat, re.I)
    # The same without a list: the name opens a line that does not go on from the one before.
    found += re.findall(
        rf"(?:\A|(?<=[.:\d]\n)|(?<=\n\n))([^\W\d_][^\n:,()]{{1,50}}?) was added {role} on {_DATE}", text, re.I
    )
    # "Last PMC addition was NAME on DATE", "The latest committer was added on DATE". Not "committers or PPMC members".
    who = r"PMC(?: members?)?" if kind == "pmc" else r"committers?(?: members?)?"
    found += re.findall(
        rf"\b(?:last|latest|newest|most recent)(?: new)? {who}(?: additions?)?(?: added)?(?: was| were| is)?:?"
        rf"(?: (?!or )((?:(?! [-*\u2022] )[^\d#:?()]){{2,60}}?))??,?(?: \(?(?:added|elected))?(?: on)? \(?{_DATE}",
        flat,
        re.I,
    )
    added = []
    for words, day in found:
        words = re.sub(r"^(?:in|during) the (?:past|last) \w+, ", "", words, flags=re.I)
        words = re.sub(r",? (?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day$", "", words).strip("-*\u2022 ,")
        day = _iso(day)
        if (
            day
            and day <= meeting
            and not re.match(r"(?:the|removal|resignation|chair|meeting|vote|was|were)\b", words, re.I)
        ):
            added.append({"name": words or "Name not given", "date": day})
    return max(added, key=lambda a: a["date"], default=None)


def comparable_text(text: str) -> str:
    """The parts a PMC writes itself: no description or generated numbers."""
    out, skip = [], False
    for line in text.splitlines():
        if re.match(r"\s*#+ ", line):
            skip = bool(re.search(r"description|membership data", line, re.I))
            continue
        if not skip and line.strip():
            out.append(" ".join(line.split()))
    return "\n".join(out)


def similarity(a: str, b: str) -> float | None:
    """0 to 1 for how alike two reports are; None if there is too little text."""
    wa, wb = comparable_text(a).split(), comparable_text(b).split()
    if len(wa) < 40 or len(wb) < 40:
        return None
    return round(difflib.SequenceMatcher(None, wa, wb, autojunk=False).ratio(), 2)


def sentences(text: str, generated: bool = False) -> list[str]:
    """What the PMC wrote, one sentence or list item at a time.

    Headings are left out, and so are the questions that some report templates
    print. Generated sections are too, unless asked for with ``generated``."""
    out, para, skip = [], [], False

    def flush():
        joined = " ".join(" ".join(para).split())
        para.clear()
        out.extend(s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'(\[*-])", joined) if re.search(r"\w\w", s))

    for line in text.splitlines():
        if re.match(r"\s*#+ ", line):
            flush()
            skip = not generated and bool(re.search(r"description|membership data", line, re.I))
        elif skip:
            continue
        elif not line.strip() or re.fullmatch(r"\s*[=~-]{3,}\s*", line):
            flush()
        elif re.match(r"\s*(?:[-*\u2022+]|\d+[.)]|\[\d+\]) ?\S", line) or re.match(
            r"\s*(?:current )?project (?:status|state)\s*:|\s*issues? for (?:the )?board\b", line, re.I
        ):
            flush()
            para.append(line)
        else:
            para.append(line)
    flush()
    return [
        s for s in out if not s.endswith("?") and not re.match(r"(?:current )?project (?:status|state)\s*:", s, re.I)
    ]


@once
def phrases() -> dict:
    """phrases.toml, with its patterns compiled."""
    book = tomllib.loads(PHRASES.read_text(encoding="utf-8"))
    compiled = [
        {
            **t,
            "patterns": [re.compile(p, re.I) for p in t["patterns"]],
            "unless": re.compile(t["unless"], re.I) if t.get("unless") else None,
        }
        for t in book["theme"]
    ]
    return {
        "none": [re.compile(p, re.I) for p in book["board_issue"]["none"]],
        "themes": compiled,
        "skip": set(book["skip_projects"]),
    }


NEGATED = re.compile(r"\b(?:no|any|without|zero|nor|never)\s+(?:[\w-]+\s+){0,4}$", re.I)


BOARD_LABEL = re.compile(r"^\W*issues? for (?:the )?board\W+", re.I)


def theme_match(theme: dict, sentence: str) -> bool:
    if theme["unless"] and theme["unless"].search(sentence):
        return False
    return any(not NEGATED.search(sentence[: m.start()]) for p in theme["patterns"] for m in p.finditer(sentence))


def find_themes(pid: str, text: str) -> list[dict]:
    """[{id, quote}], one for each theme found, with the first sentence that matched."""
    if pid in phrases()["skip"]:
        return []
    lines = sentences(text)
    out = []
    for theme in phrases()["themes"]:
        quote = next((s for s in lines if theme_match(theme, s)), None)
        if quote:
            out.append({"id": theme["id"], "quote": BOARD_LABEL.sub("", quote).lstrip("-*\u2022+ ")[:400]})
    return out


_FOR_BOARD = (
    r"issues?[ \t]+(?:for|requiring|needing)[ \t]+(?:the[ \t]+)?board(?:['\u2019]s)?(?:[ \t]+attention)?[ \t*]*"
)
# In this order: a heading of its own, one that runs on from the project status, then a plain "Issues".
BOARD_HEADINGS = [
    re.compile(rf"^[ \t#*=\u2022-]*{_FOR_BOARD}(?::|$)[ \t]*(.*)$", re.I | re.M),
    re.compile(rf"(?<!\bno )(?<!\bany )\b{_FOR_BOARD}:[ \t]*(.*)$", re.I | re.M),
    re.compile(r"^(?:##?[ \t]*(?:board-level )?issues[ \t]*(?::|$)|(?:board-level )?issues:)[ \t]*(.*)$", re.I | re.M),
]


def board_issue(text: str) -> dict | None:
    """What the PMC wrote under "Issues for the Board".

    None if there is no such heading. Otherwise {raised, words}: ``raised`` is
    False when the words say there is nothing, as listed in phrases.toml.
    """
    m = next(filter(None, (h.search(text) for h in BOARD_HEADINGS)), None)
    if not m:
        return None
    lines = [m[1]]
    rest = text[m.end() :].splitlines()[1:]
    for i, line in enumerate(rest):
        under = rest[i + 1] if i + 1 < len(rest) else ""
        if (
            re.match(r"\s*#+ ?\S", line)
            or (line.strip() and re.fullmatch(r"\s*[=~-]{3,}\s*", under))
            or re.fullmatch(r"\s*[A-Z][A-Za-z /&]{2,40}:\s*", line)
            or re.match(r"[\s-]*(?:membership data|project (?:activity|status)|community health)\s*(?::|$)", line, re.I)
        ):
            break
        if not re.fullmatch(r"\s*[=~-]{3,}\s*", line):
            lines.append(line)
    words = " ".join(" ".join(lines).split())
    raised = not any(p.search(words) for p in phrases()["none"])
    return {"raised": raised, "words": words[:600] if raised else words[:120]}


MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_DATE = (
    r"(\d{4}-\d\d-\d\d|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2}(?:st|nd|rd|th)?,? \d{4}"
    r"|\d{1,2}(?:st|nd|rd|th)? (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?,? \d{4})"
)


def _iso(words: str) -> str | None:
    if re.fullmatch(r"\d{4}-\d\d-\d\d", words):
        try:
            return date.fromisoformat(words).isoformat()
        except ValueError:  # a report can say 2026-06-31
            return None
    month = re.search("|".join(MONTHS), words, re.I)
    day = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", words)
    if not month or not day:  # not possible for text that _DATE found
        return None
    try:
        return date(int(words[-4:]), MONTHS[month[0].lower()], int(day[1])).isoformat()
    except ValueError:
        return None


LONGEST_WORD = 200  # longer ones are addresses and the like, and slow to search
# These are written so that a long word cannot be split in many ways, which takes very long.
_STATED = [
    re.compile(
        rf"(?<!\S)((?:\S+ ){{0,4}}[^\s\d]*\d\S*)(?: \([^()]{{1,40}}\))? (?:was|were|got) released (?:on )?{_DATE}", re.I
    ),
    re.compile(rf"\breleased ((?:\S+ ){{0,4}}[^\s\d]*\d\S*) on {_DATE}", re.I),
    re.compile(
        r"((?:[A-Za-z][\w/-]* ){0,4}\S*\d\.\d\S*?)"
        r"[\"'`:,;)]*"
        rf"(?: ?[(\u2013\u2014:-]| was| released| on| -){{1,3}} ?(?:on )?{_DATE}",
        re.I,
    ),
]


def stated_release(text: str, meeting: str) -> dict | None:
    """The newest release the report names with a date, on or before the meeting.

    Reads "<name> was released on <date>", which the usual report template
    writes, "released <name> on <date>", and a version next to a date, such as
    "Foo 1.2 (2026-05-01)". The name must hold a number.
    """
    found = []
    for s in sentences(re.sub(r"^\s*#+.*releases?\b.*$", "", text, flags=re.I | re.M)):
        if not re.search(_DATE, s, re.I):  # most sentences have no date
            continue
        s = " ".join(w for w in s.split(" ") if len(w) <= LONGEST_WORD)
        for name, day in (found for pattern in _STATED for found in pattern.findall(s)):
            iso = _iso(day)
            name = re.sub(r"^.*(?:releases?:|\s[-*\u2022]|^[-*\u2022])\s*", "", name, flags=re.I).strip("-*\u2022 ,;:")
            name = re.sub(
                r"^.*\b(?:was|is|releases?|latest|last|recently|afterwards|version)\b[:,]? +(?=\S)",
                "",
                name,
                flags=re.I,
            )
            if iso and iso <= meeting and re.search(r"\d", name):
                found.append({"name": re.sub(r"^[^\w\"']+", "", name), "date": iso})
    return max(found, key=lambda r: r["date"], default=None)


# "Was released on <date>" can have a wrong date of both kinds. "Released <name> on <date>" is read more
# loosely, so it counts only if the date does not exist. "Will be released" is a plan.
_RELEASED = re.compile(
    r"(?<!\bbe )\b(?:(?P<past>(?:was|were|got) released (?:on )?(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? )?)"
    rf"|released (?:\S+ ){{0,5}}?(?:on )?){_DATE}(?!\d)",
    re.I,
)
_JOINED = re.compile(
    r"\b(?P<past>was added (?:to the PMC(?: and as (?:a )?committer)?|as (?:a )?(?:PMC member|committer))"
    rf"|Last addition was(?: [^\s,;]+){{1,8}}?) on {_DATE}(?!\d)",
    re.I,
)


def _quote(sentence: str, at: int) -> str:
    """The sentence, or if it is long the part around ``at``."""
    if len(sentence) <= 300:
        return sentence.lstrip("-*\u2022+ ")
    start = max(0, at - 150)
    end = start + 300
    return ("..." if start else "") + sentence[start:end].strip() + ("..." if end < len(sentence) else "")


def odd_dates(text: str, meeting: str, source: str | None) -> list[dict]:
    """[{what, text, did, date, source}] for each release or addition with a date that does not
    exist, or that is later than the report. Most are typing mistakes, so a person should see
    them. No correction is suggested, because the wrong part may be the day, month or year."""
    out = []
    for s in sentences(text, generated=True):
        for kind, pattern in (("release", _RELEASED), ("joining", _JOINED)):
            for m in pattern.finditer(s):
                iso = _iso(m[2])
                if iso is None:
                    wrong = "that does not exist"
                elif iso > meeting and m["past"]:
                    wrong = "later than the report"
                else:
                    continue
                odd = {
                    "what": f"A {kind} date {wrong}",
                    "text": _quote(s, m.start()),
                    "did": "This date is not used.",
                    "date": meeting,
                    "source": source,
                }
                if odd not in out:
                    out.append(odd)
    return out


def new_sentences(newer: str, older: str) -> list[str]:
    """Sentences in the newer report with no close match in the older one.

    Two sentences match if they share SAME_SENTENCE of their words. Numbers
    are ignored, so a line that only updates a count is not called new."""

    def words(s):
        return set(re.findall(r"[^\W\d_]{2,}", s.lower()))

    before = [w for w in map(words, sentences(older)) if w]
    out = []
    for s in sentences(newer):
        w = words(s)
        if (
            len(w) >= 3
            and not BOARD_HEADINGS[0].search(s)
            and not any(2 * len(w & b) / (len(w) + len(b)) >= SAME_SENTENCE for b in before)
        ):
            out.append(s.lstrip("-*\u2022+ "))
    return out


def _month(day: str) -> int:
    return int(day[:4]) * 12 + int(day[5:7]) - 1


def mark_late(meetings: list[dict]) -> dict[str, dict]:
    """{date: {late}} or {date: {filed}} for reports that came after a missed one.

    The minutes note each expected report that did not arrive. If the PMC then
    filed one or two meetings later, that report was late. After three months
    the next regular report is due, so it counts as missed, not late.
    """
    out = {}
    due = None
    for m in sorted(meetings, key=lambda m: m["date"]):
        if m["kind"] == "missing":
            if due is None or _month(m["date"]) - _month(due) >= 3:
                due = m["date"]
            out[m["date"]] = {"due": due}
        else:
            if due and _month(m["date"]) - _month(due) < 3:
                out[m["date"]] = {"late": {"due": due, "months": _month(m["date"]) - _month(due)}}
                for d, v in out.items():
                    if v.get("due") == due:
                        v["filed"] = m["date"]
            due = None
    return {d: {k: x for k, x in v.items() if k in ("late", "filed")} for d, v in out.items()}


def recurring(pid: str, reports: list[dict]) -> list[dict]:
    """Themes found in two or more of the newest reports, newest quote first."""
    labels = {t["id"]: t for t in phrases()["themes"]}
    seen = {}
    for m in reports[:RECENT_REPORTS]:
        for t in m["themes"]:
            seen.setdefault(t["id"], []).append({"date": m["date"], "quote": t["quote"], "source": m["source"]})
    return [
        {
            "id": i,
            "label": labels[i]["label"],
            "looks_for": labels[i]["looks_for"],
            "of": len(reports[:RECENT_REPORTS]),
            "reports": r,
        }
        for i, r in seen.items()
        if len(r) >= 2
    ]


PLAN = re.compile(
    r"\b(?:plan(?:s|ned|ning)?|hop(?:es?|ing)|expect(?:s|ed|ing)?|aim(?:s|ing)?|intend(?:s|ing)?|will|going to|should"
    r"|work(?:ing)? (?:is|has|on|towards?|continues)|continues to work|prepar(?:e|ing|ation)|soon|upcoming"
    r"|next (?:release|quarter|month)|in progress|under ?way)\b",
    re.I,
)
ALREADY_OUT = re.compile(
    r"\b(?:was|were|been|has|have|we|is) (?:now |just |successfully )?released\b"
    r"|\bshipped\b|\bis (?:now )?out\b|\breleased (?:on|in)\b|\bafter (?:the )?release\b",
    re.I,
)
_V = r"v?(\d+(?:\.\d+)+(?:[-.]?(?:alpha|beta|rc|m)[-.]?\d*)?)(?![\w.]*\d)"
# Next to "release" or "version", so that "the next release will need Java 17.0" does not plan a 17.0.
PLANNED_VERSION = re.compile(
    rf"\b(?:releas(?:e|es|ing)|version|ship(?:ping)?)\b\W+(?:[\w-]+\W+){{0,3}}?{_V}|(?<![\w.]){_V}\W+(?:\w+\W+)?(?:release|version)\b",
    re.I,
)
NOT_OURS = re.compile(
    r"\b(?:java|jdk|jre|scala|spring|python|node|go|rust|kotlin|gradle|maven|to|than|on top of)\W+v?$"
    r"|\b(?:requires?|supports?|drops?|dropping)\W+(?:\w+\W+)?v?$",
    re.I,
)
PROMISE_REPORTS = 6  # how many of the newest reports to compare


def promised_releases(reports: list[dict]) -> list[dict]:
    """Versions that the newest report still plans to release, and that earlier ones planned too.
    ``reports`` is newest first. Whether a version came out since is for the release catalog to say."""
    seen = {}
    for m in reports[:PROMISE_REPORTS]:
        for s in sentences(m["text"]):
            if PLAN.search(s) and re.search(r"\breleas|\bversion\b|\bship", s, re.I) and not ALREADY_OUT.search(s):
                for x in PLANNED_VERSION.finditer(s):
                    v = x[1] or x[2]
                    if NOT_OURS.search(s[: x.start(1 if x[1] else 2)]):
                        continue
                    quote = {"date": m["date"], "quote": s.lstrip("-*\u2022+ ")[:400], "source": m["source"]}
                    seen.setdefault(v.lower(), {}).setdefault(m["date"], quote)
    return [
        {"version": v, "of": len(reports[:PROMISE_REPORTS]), "reports": list(days.values())}
        for v, days in seen.items()
        if len(days) >= 2 and reports[0]["date"] in days
    ]


def parse_project(page: str) -> dict:
    """Everything this module keeps from one project's page."""
    start = page.find('<h2 id="reports"')
    if start < 0 and '<h2 id="appointments"' not in page and '<h2 id="decisions"' not in page:
        raise ValueError("the project page has none of the expected sections")
    meetings = {}
    if start >= 0:
        pattern = r'<h3 id="(\d{4}-\d\d-\d\d)[^"]*">(.*?)</h3>(.*?)(?=<h3|<h2|</main|<footer|$)'
        for day, head, body in re.findall(pattern, page[start:], re.S):
            text = "\n\n".join(text_of(p) for p in re.findall(r"<pre[^>]*>(.*?)</pre>", body, re.S))
            who = re.search(r"&mdash;\s*(.*?)<a class", head, re.S)
            link = re.search(r'href="([^"#]+#[^"]+)"', head)
            actions = [" ".join(a.split()) for a in re.findall(r"^(@[^\n:]{1,60}:.*(?:\n[ \t]*\S.*)*)", text, re.M)]
            missing = bool(re.match(r"\s*No report was submitted", text, re.I))
            meetings[day] = {
                "date": day,
                "kind": "missing" if missing else "report",
                "reporter": text_of(who[1]) if who else None,
                "source": BASE + link[1] if link else None,
                "actions": actions,
                **(
                    {}
                    if missing
                    else {
                        "state": declared_state(text),
                        "last_pmc_addition": _last_addition(text, "pmc", day),
                        "last_committer_addition": _last_addition(text, "committer", day),
                        "text": text,
                    }
                ),
            }
    decisions = [
        {"date": r[0][0], "decision": r[1][0], "outcome": r[3][0], "source": BASE + r[1][1] if r[1][1] else None}
        for r in _table(page, "decisions")
        if len(r) >= 4
    ]
    chairs = [
        {"date": r[0][0], "action": r[1][0], "source": BASE + r[1][1] if r[1][1] else None}
        for r in _table(page, "appointments")
        if len(r) >= 2
    ]
    # The source lists an appointment twice when two resolutions mention it.
    appointments = list({(c["date"], c["action"]): c for c in reversed(chairs)}.values())[::-1]
    return {"meetings": meetings, "decisions": decisions, "appointments": appointments}


# --- Cache and output ---


def merge(cached: dict, fresh: dict) -> dict:
    """Published meetings stay. A correction to one replaces it and is marked."""
    meetings = dict(cached.get("meetings", {}))
    for day, m in fresh["meetings"].items():
        old = meetings.get(day)
        if old and (old.get("revised") or _digest(old) != _digest(m)):
            m = {**m, "revised": True}
        meetings[day] = m
    return {**fresh, "meetings": meetings}


def _digest(meeting: dict) -> str:
    """Of what was published only. What our rules read in it can change with the rules."""
    body = {k: meeting.get(k) for k in ("kind", "reporter", "source", "text")}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _back(today: date, months: int) -> str:
    y, m = divmod(today.year * 12 + today.month - 1 - months, 12)
    return f"{y}-{m + 1:02d}-01"


def cutoff(today: date) -> str:
    return _back(today, KEEP_MONTHS)


def build_output(
    pid: str, name: str, page_url: str, cache: dict, status: str, today: date, minutes: dict | None = None
) -> dict:
    keep = sorted(
        (m for d, m in cache["meetings"].items() if d >= cutoff(today)), key=lambda m: m["date"], reverse=True
    )
    reports = [m for m in keep if m["kind"] == "report"]
    alike = {}
    for newer, older in pairwise(reports):
        score = similarity(newer["text"], older["text"])
        if score is not None:
            alike[newer["date"]] = {"to": older["date"], "ratio": score}
    late = mark_late(keep)
    out = []
    for m in keep:
        m = {**m, **late.get(m["date"], {})}
        if m["date"] in alike:
            m["similar"] = alike[m["date"]]
        if m["kind"] == "report":
            m["board_issue"] = board_issue(m["text"])
            m["themes"] = find_themes(pid, m["text"])
            m["stated_release"] = stated_release(m["text"], m["date"])
            # Again, so that new rules reach stored reports.
            m["state"] = declared_state(m["text"])
            m["last_pmc_addition"] = _last_addition(m["text"], "pmc", m["date"])
            m["last_committer_addition"] = _last_addition(m["text"], "committer", m["date"])
        out.append(m)
    filed = [m for m in out if m["kind"] == "report"]
    fresh = new_sentences(filed[0]["text"], filed[1]["text"]) if len(filed) > 1 else None
    return {
        "schema": SCHEMA,
        "module": "report-history",
        "project": pid,
        "name": name,
        "status": status,
        "checked": cache.get("checked"),
        "covers": {"from": cutoff(today), "to": keep[0]["date"] if keep else None},
        "source": page_url,
        "meetings": out,
        "recurring": recurring(pid, filed),
        "promised": promised_releases(filed),
        "changes": None
        if fresh is None
        else {
            "from": filed[1]["date"],
            "to": filed[0]["date"],
            "sentences": fresh,
            "of": len(sentences(filed[0]["text"])),
        },
        "follow_ups": None if minutes is None else follow_ups(pid, minutes, _back(today, MINUTES_MONTHS)),
        "decisions": cache["decisions"],
        "appointments": cache["appointments"],
        "mysteries": [o for m in filed[:RECENT_REPORTS] for o in odd_dates(m["text"], m["date"], m["source"])],
    }


def summary_row(doc: dict) -> dict:
    reports = [m for m in doc["meetings"] if m["kind"] == "report"]
    last = reports[0] if reports else None
    return {
        "name": doc["name"],
        "status": doc["status"],
        "checked": doc["checked"],
        "last_meeting": {k: doc["meetings"][0][k] for k in ("date", "kind")} if doc["meetings"] else None,
        "last_report": last["date"] if last else None,
        "state": last.get("state") if last else None,
        "last_committer_addition": last.get("last_committer_addition") if last else None,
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


def update_project(pid: str, entry: dict, data_dir: Path, fetch, today: date) -> dict | None:
    """Refresh one project and write its file. Returns the document, or None."""
    cache_path = data_dir / "_cache" / f"{pid}.json"
    cache = read_json(cache_path) or {}
    usable = cache.get("parser") == PARSER
    url = BASE + entry["href"]
    status, detail = "ok", None
    try:
        code, page, etag = fetch(url, cache.get("etag") if usable else None)
        if code == 304 and not usable:
            raise ValueError("the server says that nothing changed, but there is no copy")
        if code != 304:
            fresh = parse_project(page)
            if usable and cache["meetings"] and not fresh["meetings"]:
                raise ValueError("the page lost all its reports")
            cache = {**merge(cache if usable else {}, fresh), "etag": etag, "parser": PARSER}
        cache["checked"] = today.isoformat()
    except (OSError, ValueError) as e:
        print(f"  {pid}: {e}", file=sys.stderr)
        if not cache:
            return None
        status, detail = "degraded", f"the newest minutes could not be read ({e})"
    else:
        write_json(cache_path, cache)
    doc = {**build_output(pid, entry["name"], url, cache, status, today), "detail": detail}
    write_json(data_dir / f"{pid}.json", doc)
    return doc


def read_minutes(data_dir: Path, fetch, today: date) -> tuple[dict | None, bool]:
    """({date: {source, items}} of the past year, whether all of them could be read). The Board's calendar says when
    it met: a project's own page has only the months of its reports. Published minutes are read once."""
    path = data_dir / "_cache" / "_minutes.json"
    kept = read_json(path) or {}
    since = _back(today, MINUTES_MONTHS)
    minutes, complete, met = {d: m for d, m in kept.items() if d >= since}, True, []
    try:
        met = parse_calendar(fetch(CALENDAR)[1])
    except (OSError, ValueError) as e:
        print(f"  Board calendar: {e}", file=sys.stderr)
        complete = False
    for day in met:
        if day < since or day in minutes:
            continue
        url = f"{BASE}{day[:4]}/board_minutes_{day.replace('-', '_')}.html"
        try:
            minutes[day] = {"source": url, "items": parse_follow_ups(fetch(url)[1])}
        except (OSError, ValueError) as e:
            print(f"  minutes of {day}: {e}", file=sys.stderr)
            complete = False
    write_json(path, minutes)
    return minutes or None, complete


def add_follow_ups(data_dir: Path, minutes: dict | None, today: date) -> None:
    """Put the follow-ups in the files of all projects, also those that were not collected now."""
    for file in data_dir.glob("[!_]*.json"):
        if (doc := read_json(file)) and doc.get("project"):
            since = _back(today, MINUTES_MONTHS)
            found = None if minutes is None else follow_ups(doc["project"], minutes, since)
            if "follow_ups" not in doc or doc["follow_ups"] != found:  # the time of the file says when it was refreshed
                write_json(file, {**doc, "follow_ups": found})


def rebuild(data_dir: Path, today: date) -> int:
    """Write every output file again from the cache. No network."""
    index = read_json(data_dir / "index.json")
    if not index:
        print("nothing to rebuild: run without --rebuild first", file=sys.stderr)
        return 1
    minutes = read_json(data_dir / "_cache" / "_minutes.json")
    for pid in index["projects"]:
        old, cached = read_json(data_dir / f"{pid}.json"), read_json(data_dir / "_cache" / f"{pid}.json")
        if not old or not cached or cached.get("parser") != PARSER:
            print(f"  {pid}: no usable cache, left as it is", file=sys.stderr)
            continue
        doc = build_output(pid, old["name"], old["source"], cached, old["status"], today, minutes)
        doc["detail"] = old.get("detail")
        write_json(data_dir / f"{pid}.json", doc)
        index["projects"][pid] = summary_row(doc)
    write_json(data_dir / "index.json", index)
    print(f"{len(index['projects'])} projects rebuilt")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    choice = ap.add_mutually_exclusive_group()
    choice.add_argument("--project", action="append", help="only this committee id (repeatable)")
    add_due_option(choice)
    add_cache_option(ap)
    add_robots_option(ap)
    ap.add_argument(
        "--rebuild", action="store_true", help="apply changed rules to the stored reports, without the network"
    )
    args = ap.parse_args(argv)
    data_dir = cache_folder("report-history", args.cache_dir)
    if args.rebuild:
        return rebuild(data_dir, datetime.now(UTC).date())
    access = Access(
        USER_AGENT, respect_disallow=args.respect_disallow
    )  # reads robots.txt first, and waits between requests
    fetch = fetcher(access)
    today = datetime.now(UTC).date()

    projects = parse_index(fetch(BASE)[1])
    wanted = due_projects(access.json, projects) if args.due else args.project or sorted(projects)
    unknown = [p for p in wanted if p not in projects]
    if unknown:
        print(f"not in the minutes index: {', '.join(unknown)}", file=sys.stderr)
    index_path = data_dir / "index.json"
    rows = (read_json(index_path) or {}).get("projects", {})
    rows = {p: r for p, r in rows.items() if p in projects}
    failed = 0
    for n, pid in enumerate([p for p in wanted if p in projects], 1):
        doc = update_project(pid, projects[pid], data_dir, fetch, today)
        if doc:
            rows[pid] = summary_row(doc)
        failed += doc is None or doc["status"] != "ok"
        print(f"{n}/{len(wanted)} {pid}", flush=True)
    minutes, complete = read_minutes(data_dir, fetch, today)
    add_follow_ups(data_dir, minutes, today)
    failed += not complete
    meetings = [r["last_meeting"]["date"] for r in rows.values() if r["last_meeting"]]
    write_json(
        index_path,
        {
            "schema": SCHEMA,
            "module": "report-history",
            "generated": today.isoformat(),
            "status": "degraded" if failed else "ok",
            "latest_meeting": max(meetings, default=None),
            "source": BASE,
            "projects": dict(sorted(rows.items())),
        },
    )
    print(f"{len(rows)} projects, {failed} failed")
    return 1 if failed or unknown else 0


if __name__ == "__main__":
    raise SystemExit(main())
