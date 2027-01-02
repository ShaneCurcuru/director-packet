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
"""Release checks: release votes, release files, and the gap between releases.

Self-contained: standard library only, and imports nothing from the other
modules. Reads public sources only and writes

    cache/release-checks/<project>.json          one file per project
    cache/release-checks/_cache/<project>.json   this module's own cache

  - the API of Apache Trusted Releases (ATR), https://releases.apache.org/, for all
    release data. Does each current release file have a signature and a checksum?
    What is the usual gap between releases? Which votes ended there?
  - https://lists.apache.org/ for all other release votes, which ATR does not have:
    which have a result, were cancelled or replaced, or never got a result?
    How many PMC members voted for a version that was released?
  - downloads.apache.org, one list of all its files, for a version that passed a vote but is not in ATR.
  - https://whimsy.apache.org/public/ for the members of each PMC (from LDAP), and when they
    joined (from committee-info).
  - comdev-metrics, on https://projects.apache.org/, for the list of committees.

A vote is never counted as a release: only ATR says what was published.
Private lists are never read. A failed download keeps the old data and marks
that part "degraded"; a part that was never read is "missing", never zero.
See README.md for the file format.
"""

import argparse
import difflib
import gzip
import hashlib
import io
import json
import os
import re
import statistics
import sys
import unicodedata
import urllib.parse
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from typing import TYPE_CHECKING

from asf_access import Access, add_robots_option
from cache_folder import add_cache_option, cache_folder
from due_projects import add_due_option, due_projects

if TYPE_CHECKING:
    from pathlib import Path

ARCHIVE = "https://lists.apache.org/"
ATR = "https://releases.apache.org/"  # Apache Trusted Releases, the first source for all release data
CATALOG = "https://release-catalog.apache.org/"  # the same data as pages, for people. Only linked, never read
DOWNLOADS = "https://downloads.apache.org/zzz/find-ls2.txt.gz"  # every file that is in the download area now
COMMITTEES = "https://projects.apache.org/metrics/data/_cache/committees.json"
LDAP = "https://whimsy.apache.org/public/public_ldap_projects.json"
PEOPLE = "https://whimsy.apache.org/public/public_ldap_people.json"
COMMITTEE_INFO = "https://whimsy.apache.org/public/committee-info.json"
SCHEMA = 1  # format of the files other modules read
PARSER = 7  # bump when digest() changes: cached mail is fetched again
DELAYS = {"releases.apache.org": 7.2}  # its documentation allows 500 requests an hour
ATR_ROWS = 1000  # releases to ask for at a time
VOTE_DAYS = 365  # how far back votes are read
OVERLAP_DAYS = 5  # later runs read this many days again, for mail that arrived late
OPEN_DAYS = 14  # a vote without a result is "open" for this long
PUBLISH_DAYS = 90  # a release belongs to a vote if published within this many days of it
DOWNLOAD_DAYS = 14  # after a vote, before its version is looked for in the download area
STAGED_DAYS = 30  # a file moved from the dev area keeps its date, which can be this long before the vote
GAP_YEARS = 5  # releases considered for the usual gap
SAME_RELEASE_DAYS = 7  # releases this close together count as one
MIN_GAPS = 4  # fewer gaps than this give no "usual"
NEEDED_VOTES = 3  # by PMC members, for a release
RECHECK_DAYS = 20  # a run for many projects looks at files that lacked something again after this
WHOLE_DAYS = 30  # and reads the whole list of releases again after this
WHOLE_DAYS_ONE = 90  # the same for --project, so that a Refresh button is quick
FULL_MAILS = 5  # mails by the caller of an unfinished vote that are read in full
FILES_NAMED = 5  # files named for each release; the count covers all
USER_AGENT = "asf-release-checks/0.1"

# Committees that make no releases of their own.
NO_RELEASES = {"incubator", "attic"}
# Committee id -> mail domain, where the two differ.
DOMAIN_FOR_ID = {"httpcomponents": "hc", "whimsy": "whimsical"}
# Lists that carry tool mail. Votes are looked for on all the others.
TOOL_LIST = re.compile(
    r"commit|cvs|issue|notif|review|build|jira|bug|github|gitbox|gha|scm|jobs|^ci$|^private|^security"
)


# --- Reading a subject line (pure functions) ---

REPLY = re.compile(r"^\W{0,2}(?:was:?\s+)?(?:re|aw|wg|sv|antw|fwd?|回复|答复|回覆)\s*[:：]\s*", re.I)
TAG = re.compile(r"^(?:\[[^\[\]]*\]?|\w+\])\s*:?\s*")
VERSION = re.compile(
    r"(?<![\w.])v?(\d+(?:\.\d+)+(?:[-. ]?(?:alpha|beta|milestone|preview|m)[-. ]?\d*(?![a-z]))?)"
    r"(?:[-.]?(?:incubating|rc[-.]?\d+))*(?![\w]|\.\d)",
    re.I,
)
DATE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
CANDIDATE = re.compile(r"(?:(?<![a-z])rc|\brelease candidate|\bcandidate)\s*[-#.]?\s*(\d+)\b", re.I)
# Votes about something else, even when they name a version.
VERB = (
    r"\b(?:accept|add|adopt|change|deprecate|donate|drop|graduate|migrate|move|remove|require|retire|sunset|switch"
    r"|upgrade)(?:s|d|ed)?\b"
)
OTHER_VOTE = re.compile(
    r"\b[A-Z]{1,6}IP-?\d|\bip clearance\b|\b(?:adopting|adoption|backports?|bylaws|chair|committer|donation|dropping"
    r"|eol|extending|end of life|graduation|logo|moving|pmc|proposal|removing|retiring|upgrading)\b"
    r"|\brelease (?:plan|process|polic|schedul|manager|cadence|train|branch|cycle|line|preparation(?! date))",
    re.I,
)
NOISE = {
    "apache",
    "release",
    "version",
    "candidate",
    "based",
    "on",
    "from",
    "the",
    "of",
    "for",
    "as",
    "and",
    "a",
    "lts",
    "vote",
    "please",
    "result",
    "to",
    "passed",
    "passe",
    "cancelled",
    "canceled",
    "failed",
    "incubating",
    "v",
    "rc",
    "rerun",
    "second",
    "third",
    "fourth",
    "fifth",
    "attempt",
    "try",
    "take",
    "nd",
    "fixed",
    "again",
    "call",
    "round",
    "in",
    "is",
    "was",
}


def plain_version(version: str) -> str:
    """One spelling for "4.0.0 beta-4", "4.0.0-beta4" and "4.0.0-beta-4"."""
    return re.sub(r"[-. ]*(alpha|beta|milestone|preview|m)[-. ]*(?=\d|$)", r"-\1-", version.lower()).rstrip("-")


def strip_marks(text: str) -> tuple[str, str, bool]:
    """The subject without the marks around it, those marks in small letters, and whether it is a reply."""
    tags, reply = "", False
    while True:
        if m := re.match(r"(subject:|called off\W)\s*", text, re.I):
            tags += "cancel" if m[1][0] in "cC" else ""
        elif m := REPLY.match(text):
            reply = reply or "[" not in tags  # "[RESULT] Re: [VOTE] x" is not a reply
        elif not (m := TAG.match(text)):
            break
        else:
            tags += m[0].lower()
        text = text[m.end() :]
    if m := re.search(r"\s*\(Issue #\d+\)$", text):  # a copy of a vote in a GitHub issue
        text = text[: m.start()]
    if m := re.search(r"\s+\[(?!rc)[^\[\]]*\]$", text, re.I):  # a mark or a repository name at the end
        tags, text = tags + m[0].lower(), text[: m.start()]
    text = text.strip(" ()") if text.startswith(("(", ")")) else text.strip()
    return text, tags, reply or "reminder" in tags


def subject_kind(text: str, tags: str) -> str | None:
    """start, result or cancel, or None if it is not vote mail."""
    if re.search(r"jira|discuss|announce|draft|git", tags):
        return None
    if re.search(r"cance|withdr|abort|fail", tags):
        kind = "cancel"
    elif re.search(r"result|success|passed|closed", tags) or re.match(r"(?:vote )?results?\b(?: of)?", text, re.I):
        kind = "result"
    elif "vote" in tags or re.match(r"(?:please )?vote (?:for|on|to release)\b|(?:call for )?vote:", text, re.I):
        kind = "start"
    else:
        return None
    return "cancel" if re.search(r"\b(?:cancell?ed|failed|withdrawn|aborted)\W*$", text, re.I) else kind


def parse_subject(subject: str) -> dict | None:
    """What a subject says about a vote, or None if it is not vote mail.

    kind      start, result or cancel (cancel also covers a failed vote)
    reply     it answers another mail, so it cannot start a vote
    release   the vote is about a release, not about a proposal or a person
    versions, rc, names   what is being released
    """
    text, tags, reply = strip_marks(" ".join((subject or "").replace("`", "").split()))
    kind = subject_kind(text, tags)
    if not kind:
        return None
    rc = CANDIDATE.search(text)
    if not VERSION.search(text):  # "xslt3.0 alpha2"
        text = re.sub(r"(?<=[a-z]{3})(?=\d+\.\d)", " ", text)
    versions = {plain_version(v) for v in VERSION.findall(text)} or set(DATE.findall(text))
    rest = CANDIDATE.sub(" ", VERSION.sub(" ", DATE.sub(" ", text)))
    says_release = bool(re.search(r"\brelease\b", rest, re.I))
    if not versions and (says_release or rc):  # "Release Maven Shared Resources 7"
        versions = set(re.findall(r"(?<![\w.-])v?(\d+)(?![\w.-])", rest))
    names = {w.rstrip("s") for w in re.findall(r"[a-z][a-z0-9]*", rest.lower()) if w not in NOISE} - {""}
    about_other = OTHER_VOTE.search(text) or (not re.match(r"release\b", text, re.I) and re.search(VERB, text, re.I))
    if versions:
        release = bool(says_release or rc or len(names) <= 6)
    else:  # "Release parent pom and spi-fly"
        release = bool(names) and bool(re.match(r"release\b", text, re.I))
    release = release and not about_other
    return {
        "kind": kind,
        "reply": reply,
        "release": release,
        "text": text,
        "versions": sorted(versions),
        "rc": int(rc[1]) if rc else None,
        "names": sorted(names),
    }


PASSED = re.compile(
    r"\b(?:votes?|voting|release|candidate|rc-?\d*)\b[^.!?]{0,60}?\b(?:pass(?:es|ed)|succeed(?:s|ed)|successful)\b"
    r"|\bvote (?:for|on)\b(?:[^.!?]|(?<=\d)\.(?=\d)){0,60}?\b(?:passe[sd]|succeeded)\b"
    r"|\b(?:vote|motion) carries\b|\bhere(?:'s| is| are) (?:a |the )?(?:final )?(?:vot(?:e|ing) )?results?\b"
    r"|\b(?:[3-9]|\d\d) (?:x ?)?(?:\+1'?s? )?\(?bindings?\b"
    r"|\bcalling (?:this|it)\b[^.!?]{0,30}\b(?:early|passing|passed)\b",
    re.I,
)
CLOSED = re.compile(
    r"\b(?:votes?|voting|release|candidate|rc-?\d*)\b[^.!?]{0,60}?\b(?:is|was|has) (?:now |hereby )?closed\b"
    r"|\bvote (?:for|on)\b(?:[^.!?]|(?<=\d)\.(?=\d)){0,60}?\bis (?:now )?closed\b"
    r"|\bclos(?:e|ing) (?:this|the) vot(?:e|ing)\b",
    re.I,
)
CALLED_OFF = re.compile(
    r"\bI(?:'m| am) cancell?ing (?:this|it)\b|\bcancell?(?:ing|ed)?\b[^.!?]{0,40}\b(?:vote|release|candidate|rc-?\d*)\b"
    r"|\bvote (?:for|on)\b(?:[^.!?]|(?<=\d)\.(?=\d)){0,60}?\b(?:cancell?ed|called off|withdrawn)\b"
    r"|\b(?:vote|candidate|rc-?\d*)\b[^.!?]{0,40}?\b(?:cancell?ed|called off|withdrawn)\b",
    re.I,
)
FAILED = re.compile(
    r"\bvote (?:for|on)\b(?:[^.!?]|(?<=\d)\.(?=\d)){0,60}?\bhas failed\b"
    r"|\b(?:vote|candidate|rc-?\d*)\b[^.!?]{0,40}?\b(?:(?:fail(?:s|ed)|refused)\b|a non-starter\b)"
    r"|\b(?:will|I'll) re-?spin\b",
    re.I,
)
NOT_PASSED = re.compile(
    r"\b(?:vote|candidate|rc-?\d*)\b(?:[^.!?]|(?<=\d)\.(?=\d)){0,60}?\b(?:did|does|has) not pass(?:ed)?\b(?! yet)"
    r"|\bnot enough (?:\+1 |binding |\(?binding\)? )*votes were\b",
    re.I,
)
# Next to "I'm closing this vote", these mean that it did not pass.
NEXT_TRY = re.compile(
    r"\b(?:another|create an?|creating an?|raising the next|the next|working on|redo) (?:new )?"
    r"(?:release candidate|candidate|rc-?\d*|it)\b",
    re.I,
)
UNSURE = re.compile(r"\b(?:if|once|when|unless|until|tomorrow)\b|\?", re.I)
# These often describe the rules of a vote or a wish. They do not matter where they lead
# up to a decision: "after 72 hours, the vote passes", "it needs a fix, so I'm cancelling this vote".
RULES = re.compile(r"\b(?:after|before|needs?|require[sd]?|minimum|at least|able to|would|should|not)\b|n't\b", re.I)
DECIDED = re.compile(
    r"\bI(?:'m| am) (?:cancell?|clos)ing (?:this|the)\b"
    r"|\bvote (?:is|has) (?:now |hereby )?(?:cancell?ed|withdrawn|failed)\b",
    re.I,
)


def own_text(body: str | None) -> str:
    """A mail without the text it quotes. Each quote becomes a full stop."""
    own = re.split(
        r"^-+ ?(?:Original|Replied) Message|^From:\s",
        (body or "").replace("\u2019", "'").replace("\uff0b", "+"),
        maxsplit=1,
        flags=re.M,
    )[0]
    return re.sub(r"^On .{0,200}?wrote:\s*$|^\s*>.*$", ". ", own, flags=re.M)


def closing_words(body: str | None) -> str | None:
    """What a mail says about the vote: "result" (it passed, or the result follows),
    "cancel", "failed" (weaker words than a cancel), "closed" (no outcome given),
    "mistake" (sent to the wrong list, or names the wrong version), or None."""
    own = " ".join(own_text(body).split())
    closed = False
    for sentence in re.split(r"(?<=[.!?])\s+", own):
        if UNSURE.search(sentence):
            continue
        if NOT_PASSED.search(sentence):
            return "failed"
        if RULES.search(re.sub(r"^\W*after\b[^,]*,", "", sentence, flags=re.I)) and not DECIDED.search(sentence):
            continue
        if re.search(
            r"\bwrong (?:channel|version number|(?:mailing )?list)\b|\bdisregard this (?:e?mail )?(?:thread|vote)\b",
            sentence,
            re.I,
        ):
            return "mistake"
        if CALLED_OFF.search(sentence):
            return "cancel"
        if FAILED.search(sentence):
            return "failed"
        if re.search(r"(?:\bwill|'ll)\b[^.!?]{0,30}\b(?:pass|clos|call)", sentence, re.I):
            continue
        if PASSED.search(sentence):
            return "result"
        closed = closed or bool(CLOSED.search(sentence))
    return ("failed" if NEXT_TRY.search(own) else "closed") if closed else None


# --- Who voted (pure functions) ---

ALIKE = 0.93  # one letter in fifteen

# Not the choices in a call for votes, "[ ] +1 approve", or a count, "3 +1 votes". "- 1 typo" is a list item.
SIGN = re.compile(
    r"(?:^|(?<=[\s*_(:,.\"'`]))(?<!\] )(?<!\d )(?<!\dx )(?<!x )(\+ ?|-)1(?:00+)?(?![\d.]*\d|s\b|'s\b)", re.M
)
# A ticked choice: "[x] +1 approve", or the grade that Struts votes on.
TICKED = re.compile(r"\[ ?[xX] ?\]\s*(?:([+-]) ?1\b|(?:General Availability|GA)\b)")
KEPT = re.compile(r"\[([+-])1\]")  # one choice left of several: "[+1] approve"
OWN_VOTE = re.compile(
    r"\bmy (?:own |binding |vote:? |\()*\+ ?1|\+ ?1 (?:\(?binding\)? )?(?:from (?:me|myself)|by me|myself)\b", re.I
)
SAYS_BINDING = re.compile(
    r"\+ ?1\W{0,5}(?:vote\W{1,3}|(?:from|by) (?:me|my side)\W{1,3})?(?<!non-)(?<!non )binding\b"
    r"|(?<!non-)(?<!non )\bbinding:? \+ ?1\b",
    re.I,
)
LETTERS = str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ı": "i", "ß": "ss", "æ": "ae"})


def cast(body: str | None, closing: bool) -> str | None:
    """The vote in a mail: "+1", "-1" or None. ``closing``: the mail opens or closes the
    vote, so a +1 in it counts only if the sender calls it their own."""
    own = own_text(body)
    if closing:
        return "+1" if OWN_VOTE.search(" ".join(own.split())) else None
    signs = list(SIGN.finditer(own))
    if len({m[1][0] for m in signs}) > 1:  # "Was -1, fixed now: +1", or "+1 (binding)" and a remark on -1
        first = [m for m in signs if not own[: m.start()].rpartition("\n")[2].strip(" *_")]
        signs = [m for m in signs if re.match(r"\W{0,3}binding", own[m.end() :], re.I)] or first or signs
    if signs:
        return f"{signs[-1][1][0]}1"
    if m := TICKED.search(own):
        return f"{m[1] or '+'}1"
    kept = set(KEPT.findall(own))
    return f"{kept.pop()}1" if len(kept) == 1 else None


def words(name: str) -> list[str]:
    """A name in plain small letters: "José Ñu-Lee" is jose, nu, lee."""
    plain = unicodedata.normalize("NFKD", name.lower().translate(LETTERS))
    return re.findall(r"[a-z0-9]+", "".join(c for c in plain if not unicodedata.combining(c)))


def spellings(name: str) -> list[list[str]]:
    """Jörg is also written Joerg."""
    german = unicodedata.normalize("NFC", name.lower()).translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"}))
    return [words(name), words(german)]


def alike(a: list[str], b: list[str]) -> int:
    """How sure it is that two names are one person's. 3: the same words. 2: Kim J. Lee, K. Lee, Kim L or
    Kimberly Lee for Kim Lee, and long names that differ by one letter. 1: it could be, such as
    Andy and Andrew Lee, or Wei Li and Li Wei Zhang. 0: no."""
    if "".join(a) == "".join(b) or sorted(a) == sorted(b):
        return 3 if a else 0
    if min(len(a), len(b)) < 2:
        return 0
    if {a[0], a[-1]} == {b[0], b[-1]}:
        return 2
    first, last = (sorted(pair, key=len) for pair in ((a[0], b[0]), (a[-1], b[-1])))
    if a[-1] == b[-1] and first[1].startswith(first[0]):
        return 2
    if a[:-1] == b[:-1] and last[0] == last[1][0]:
        return 2
    if a[0] == b[0] and difflib.SequenceMatcher(None, "".join(a), "".join(b)).ratio() > ALIKE:
        return 2
    return int(set(a) <= set(b) or set(b) <= set(a) or (a[-1] == b[-1] and first[0][:2] == first[1][:2]))


def names(m: dict) -> list[str]:
    """LDAP and committee-info can have different names for one member."""
    return [m["name"], *([m["also"]] if m.get("also") else [])]


def member(sender: str, roster: dict) -> tuple[str | None, bool]:
    """The id of the PMC member with this name, or None. Then also: could it still be one of them?"""
    name = sender.lower().removesuffix(".apache.org")  # some mail has only an id, "kim.apache.org"
    if (pid := "".join(words(name))) in roster:
        return pid, True
    sure = {
        i: max(alike(a, b) for a in spellings(name) for n in names(m) for b in spellings(n)) for i, m in roster.items()
    }
    best = max(sure.values(), default=0)
    found = [i for i, n in sure.items() if n == best]
    return found[0] if best > 1 and len(found) == 1 else None, best > 0


# What the names on a line, or in the lines under it, did.
FOR = r"\+ ?1s?\b|(?<!non-)(?<!non )(?<!nonbinding)\bbinding\b|\bin favou?r\b|\bvotes? (?:from|by)\b|\bapproved by\b"
NOT_FOR = r"(?<![\w.])- ?1\b|(?<![\w.])[+-]?0\b|\bnon-? ?binding\b"
NONE_OF = re.compile(r"\b(?:no|zero|0|without(?: any)?)\s+(?:[\w()]+\s+)?(?:[+-] ?[01]\b|non-?binding)[^.,;:]*", re.I)
STANCE = re.compile(f"(?P<no>{NOT_FOR})|(?P<yes>{FOR})", re.I)


def in_favour(body: str | None) -> list[str]:
    """The parts of a result that name people who voted +1: on a line with +1, or in a list under one."""
    out, state = [], False
    for raw in own_text(body).splitlines():
        line = NONE_OF.sub("", raw)
        marks = list(STANCE.finditer(line))
        if re.search(r"\b(?:thanks?|thank you|regards|cheers)\b", line, re.I) and not marks:
            state = False
        elif not marks:
            out += [line] if state else []
        else:
            # "Non-binding +1: Ann" is not binding, whichever comes first. Other marks split the line.
            if re.search(r"non-? ?binding", line, re.I) and len({m.lastgroup for m in marks}) == 2:
                parts = re.split(r"(?=\bnon-? ?binding)", line, maxsplit=1, flags=re.I)
                kept = "" if re.search(r"\+ ?1\W*$", parts[0]) else parts[0]
                out.append(kept)
                state = False
                continue
            start = 0
            for m, after in zip(marks, [*marks[1:], None], strict=True):
                state = m.lastgroup == "yes"
                stop = after.start() if after else len(line)
                out += [line[start:stop]] if state else []
                start = stop
    return out


def named_in(body: str | None, roster: dict, signers: set) -> list[str]:
    """The PMC members that a result counts as +1. The names of the ``signers`` at the end are signatures."""
    last = [" ".join(words(line)) for line in own_text(body).splitlines() if words(line)][-3:]
    parts = in_favour(body)
    # A line of nothing but ids: "kim ann bobr"
    listed = {i for p in parts if (ids := p.lower().split()) and all(i in roster for i in ids) for i in ids}
    found = []
    for pid, m in roster.items():
        mine = [p for p in parts if pid not in signers or "+" in p or " ".join(words(p)) not in last]
        text = " \n ".join(" ".join(words(p)) for p in mine)
        # An id can be a common word, so it counts only where it is all that an item says.
        items = {
            re.sub(r"^\W*(?:from |by )?|\W*$", "", i.lower())
            for p in mine
            for i in re.split(r"[,;:()|]|\s-\s|\+ ?1\b", p)
        }
        forms = []
        for n in (w for name in names(m) for w in spellings(name)):
            if len(n) > 1:  # with or without a middle name
                forms += [rf"{n[0]}(?: \w+){{0,2}} {n[-1]}", " ".join(reversed(n))]
        if pid.lower() in items | listed or any(re.search(rf"(?<!\w)(?:{f})(?!\w)", text) for f in forms):
            found.append(pid)
    return found


def voter(m: dict, roster: dict) -> str | None:
    """The PMC member who sent a mail: by Apache id if the mail was opened and has one, or else by name."""
    if m.get("asf_id"):
        return m["asf_id"] if m["asf_id"] in roster else None
    return member(m["sender"], roster)[0]


def closes(m: dict, v: dict) -> bool:
    """Whether a mail sums up the vote: it is marked, or the caller says how the vote ended. "+1, the release
    passed my tests" by anyone else does not."""
    return m["marked"] or (bool(m["says"]) and m["sender"].lower() == v["mail"]["sender"].lower())


def vote_of(m: dict, v: dict) -> str | None:
    return m["own_vote"] if m is v["mail"] or closes(m, v) else m["vote"]


def to_open(v: dict, roster: dict) -> list[dict]:
    """The mails to read in full before a vote is said to be short, the likeliest to help first."""
    end = v["closed"] and v["closed"][1]
    mails = [m for m in (*([end] if end else []), v["mail"], *v["replies"]) if "named" not in m]
    unique = {id(m): m for m in mails}.values()

    def rank(m: dict) -> int:
        known = voter(m, roster)
        if m is end or closes(m, v):
            return 0
        if m["vote"]:
            return 1 if m["asf"] and not known else 9  # a plain vote by a known name needs no look
        return 2 if known or m["asf"] else 3

    return [m for m in sorted(unique, key=rank) if rank(m) < 9]


def count_votes(v: dict, row: dict, roster: dict) -> dict:
    """Who voted +1 on a release, and which of them were on the PMC when the vote ended.
    Votes that came after that are kept apart, in ``late``. ``caller`` is the PMC member who
    called the vote, if they never wrote +1: some results count them."""
    if v["closed"]:
        end = v["closed"][1]["at"]
    else:  # no mail closed it
        end = max(row["published"] or "", (day(v["at"]) + timedelta(days=OPEN_DAYS)).isoformat()) + "T23:59"
    # Not twice: the mail that closed the vote is often a reply too.
    mails = list({id(m): m for m in (v["mail"], *v["replies"], *([v["closed"][1]] if v["closed"] else []))}.values())
    last = {}
    for m in sorted(mails, key=lambda m: m["at"]):
        if vote_of(m, v):
            last[voter(m, roster)] = vote_of(m, v)
    against = {pid for pid, vote in last.items() if vote == "-1"}

    def plus(some: list[dict], until: str) -> tuple[set, dict]:
        last = {voter(m, roster) or " ".join(words(m["sender"])) or m["sender"]: m for m in some if vote_of(m, v)}
        # A result can count votes that were sent elsewhere, or in words not known here.
        named = {
            i
            for m in some
            if closes(m, v) or (v["closed"] and m is v["closed"][1])
            for i in m.get("named") or []
            # A caller can write -1 on one part of a release, or about someone else's.
            # Their own result is their last word.
            if i in roster and (i not in against or i == voter(m, roster))
        }
        ids, others = named, {}
        for m in last.values():
            if vote_of(m, v) == "+1":
                pid = voter(m, roster)
                ids |= {pid} if pid else set()
                if not pid or roster[pid]["date"] > until:
                    others[m["sender"]] = (
                        roster[pid]["date"] if pid else None,
                        m["binding"],
                        not pid and not m.get("asf_id") and member(m["sender"], roster)[1],
                    )
        return {i for i in ids if roster[i]["date"] <= until}, others

    members, others = plus([m for m in mails if m["at"] <= end], end[:10])
    late, _ = plus([m for m in mails if m["at"] > end], "9999")
    caller = voter(v["mail"], roster)
    silent = caller and caller not in members | late | against and roster[caller]["date"] <= end[:10]
    return {
        "members": sorted(roster[i]["name"] for i in members),
        "caller": roster[caller]["name"] if silent else None,
        "late": sorted(roster[i]["name"] for i in late - members),
        "others": [
            {"name": n, "joined": d, "says_binding": b, "maybe": may} for n, (d, b, may) in sorted(others.items())
        ],
    }


def digest(email: dict) -> dict | None:
    """What the cache keeps of one mail, or None if it is not vote mail.
    Never the text or an address."""
    name = re.match(r"<?([\w-]+)", email.get("list_raw") or "")
    subject = " ".join((email.get("subject") or "").split())[:300]
    if email.get("private") or not name or TOOL_LIST.search(name[1]) or not (p := parse_subject(subject)):
        return None
    sender = re.sub(r"\s*<.*|\s+via [\w.-]+(?=\"|\s*<|$)", "", email.get("from") or "").strip("\"' ")
    if "@" in sender or not sender:  # no name. Keep people apart without their address
        sender = f"(no name {hashlib.sha256((email.get('from') or '').encode()).hexdigest()[:4]})"
    return {
        "at": datetime.fromtimestamp(email["epoch"], UTC).isoformat(timespec="minutes")[:16],
        "subject": subject,
        "list": name[1],
        "sender": sender,
        "id": email.get("mid") or email.get("id") or "",
        "message": email.get("message-id") or "",
        "parent": (email.get("in-reply-to") or "").strip(),
        "marked": p["kind"] != "start",
        "asf": (email.get("from") or "").rstrip("> ").endswith("@apache.org"),
        **findings(email.get("body")),
    }


def findings(body: str | None) -> dict:
    """What the text of a mail says. ``own_vote`` is for mail that opens or closes a vote: see cast()."""
    return {
        "says": closing_words(body),
        "binding": bool(SAYS_BINDING.search(own_text(body))),
        "vote": cast(body, closing=False),
        "own_vote": cast(body, closing=True),
    }


# --- Following votes ---


def day(text: str) -> date:
    return date.fromisoformat(text[:10])


def thread_url(mail: dict) -> str:
    return f"{ARCHIVE}thread/{urllib.parse.quote(mail['id'])}"


def same_release(vote: dict, p: dict) -> int:
    """How well a subject fits a vote: 0 no, 1 loosely, 2 same names. A subject
    without a candidate number fits every candidate."""
    if p["rc"] is not None and vote["rc"] is not None and p["rc"] != vote["rc"]:
        return 0
    a, b = set(vote["names"]), set(p["names"])
    if not set(vote["versions"]) & set(p["versions"]) and (vote["versions"] or p["versions"]):
        return int(not p["versions"] and p["rc"] is not None and p["rc"] == vote["rc"] and bool(a) and a == b)
    if a == b:
        return 2
    # "HttpCore" is "HttpComponents Core"
    alike = all(any(w in z or z in w for z in y) for x, y in ((a, b), (b, a)) for w in x)
    return 1 if a <= b or b <= a or alike else 0


def same_component(component: str, vote: dict) -> bool:
    """False if a catalog entry and a vote name different things ("flume-jms", "Flume Kafka")."""
    a, b = (
        {w.rstrip("s") for w in words} - vote["own"]
        for words in (re.findall(r"[a-z][a-z0-9]*", component.lower()), vote["names"])
    )
    return not a or not b or any(x in y or y in x for x in a for y in b)


def same_text(vote: dict, p: dict) -> bool:
    return vote["text"].lower() == p["text"].lower()


def called_again(votes: list[dict], m: dict, p: dict) -> dict | None:
    """The vote that this mail calls a second time. A closed vote starts again, except
    that nobody votes twice on a candidate that has a result."""
    for v in votes:
        recent = (day(m["at"]) - day(v["at"])).days <= OPEN_DAYS
        if same_text(v, p) and recent and (not v["closed"] or (v["closed"][0] == "result" and p["rc"] is not None)):
            return v
    return None


def says_about(vote: dict | None, m: dict, p: dict) -> str | None:
    """What a mail says about the vote whose thread it is in, or about any vote if its subject has a mark."""
    if p["kind"] != "start":
        return p["kind"]
    if not vote:
        return None
    # The person who called the vote closes it. Others count only when the
    # whole mail was read, and it says that the vote passed or closed.
    theirs = m["sender"].lower() == vote["mail"]["sender"].lower()
    return m["says"] if theirs or (m.get("full") and m["says"] in ("result", "closed")) else None


def best_match(votes: list[dict], p: dict) -> dict | None:
    """The newest vote that fits a subject outside its thread."""
    if p["reply"] or not (p["release"] or p["rc"] is not None):
        return None
    fits = [(same_release(v, p), v["at"], i) for i, v in enumerate(votes)]
    best = max((f for f in fits if f[0]), default=None)
    return votes[best[2]] if best else None


def close(vote: dict, kind: str, m: dict, marked: bool) -> None:
    """Note how a vote ended. ``marked``: the subject says so, which counts more than words in a reply."""
    if vote["closed"] and (not marked or vote["closed"][2]):
        return
    if kind == "result" and m["says"] in ("cancel", "failed"):  # "[RESULT] x: the vote has failed"
        kind = "failed"
    vote["closed"] = (kind, m, marked)


def follow(mails: list[dict], pid: str) -> list[dict]:
    """Every release vote started in ``mails``, with its replies and the mail that closed it."""
    votes, thread, seen = [], {}, set()
    own = {w.rstrip("s") for w in re.findall(r"[a-z][a-z0-9]*", pid.lower())}
    for m in sorted(mails, key=lambda m: m["at"]):
        p = parse_subject(m["subject"])
        if not p or (m["message"] and m["message"] in seen):  # the same mail on a second list
            continue
        seen.add(m["message"])
        p["names"] = [n for n in p["names"] if n not in own]
        vote = thread.get(m["parent"] or None)  # some mails have no message id
        if not vote and p["reply"]:  # a reply whose thread is broken
            vote = next((v for v in reversed(votes) if same_text(v, p)), None)
        starts = p["kind"] == "start" and not p["reply"] and p["release"]
        if starts:
            vote = called_again(votes, m, p)
            if not vote:
                vote = {**p, "own": own, "at": m["at"], "mail": m, "replies": [], "closed": None}
                votes.append(vote)
        elif vote:
            vote["replies"].append(m)
        if vote and m["message"]:
            thread[m["message"]] = vote
        if starts:
            continue
        # If the best match is closed already, this is a repeat, not mail for an older vote.
        if (kind := says_about(vote, m, p)) and (vote := vote or best_match(votes, p)):
            close(vote, kind, m, marked=p["kind"] != "start")
    return [v for v in votes if not v["closed"] or v["closed"][0] != "mistake"]


def find_votes(
    mails: list[dict],
    pid: str,
    released: list[tuple],
    today: date,
    catalog_date: date | None,
    roster: dict | None = None,
) -> list[dict]:
    """Every release vote started in ``mails``, newest first, and how it ended.
    ``released`` is what atr_index() has for the project."""
    votes = follow(mails, pid)
    out = []
    for v in reversed(votes):
        row = finish(v, votes, released, today, catalog_date)
        plus = count_votes(v, row, roster) if roster and countable(v, row, roster) else None
        if plus and roster and len(plus["members"]) < NEEDED_VOTES and to_open(v, roster):
            plus = None  # a mail that could hold a vote was not read
        out.append({**row, "plus_ones": plus})
    return out


def countable(v: dict, row: dict, roster: dict) -> bool:
    """Only the last vote on a version, held when the project had this PMC, that passed or led to a
    release. The catalogue lacks many releases, so one that passed counts without an entry there, if
    a mail says that it passed."""
    passed = (
        row["state"] == "result" and v["closed"] and v["closed"][0] == "result" and v["closed"][1]["says"] == "result"
    )
    return bool(
        (row["published"] or passed)
        and not row["retried"]
        and v["at"][:10] >= min((m["date"] for m in roster.values() if m["date"]), default="")
    )


def finish(v: dict, votes: list[dict], released: list[tuple], today: date, catalog_date: date | None) -> dict:
    """One vote as other modules see it."""
    started = day(v["at"])
    # Votes on the same component. The next try may add a word: "Drill MCP", "Drill MCP Server".
    a = set(v["names"])
    later = [
        w for w in votes if w["at"] > v["at"] and (a == (b := set(w["names"])) or (a and b and (a <= b or b <= a)))
    ]
    next_try = next((w for w in later if set(w["versions"]) & set(v["versions"])), None)
    # An older catalog cannot show whether a newer vote led to a release.
    known_to = min(today, catalog_date or started)
    young = (known_to - started).days <= OPEN_DAYS
    # Files can carry a date from shortly before the vote. For a young vote that proves nothing.
    published = min(
        (
            d
            for component, version, d, *_ in released
            if plain_version(version) in v["versions"]
            and same_component(component, v)
            and (0 if young else -7) <= (day(d) - started).days <= PUBLISH_DAYS
        ),
        default=None,
    )
    said = v["closed"] and v["closed"][0]
    source = thread_url(v["mail"])
    end = v["closed"] and (v["closed"][1]["at"][:10], thread_url(v["closed"][1]))
    # ATR's own record of this very vote is worth more than words in mail.
    in_atr = next((resolved for _, _, _, resolved, thread in released if resolved and thread == source), None)
    if in_atr:
        state, end = "result", end if said == "result" else (in_atr, source)
    elif said == "cancel" or (said == "failed" and (next_try or not published)):
        state = "cancelled"
    elif said == "result" or (said == "closed" and not next_try):
        state = "result"
    elif next_try:
        state = "replaced"
    elif published:
        state = "published"
    else:
        state = "open" if young else "no-result"
    return {
        "subject": v["text"],
        "versions": v["versions"],
        "candidate": v["rc"],
        "state": state,
        "started": v["at"][:10],
        "ended": end and end[0],
        "hours": round(
            (datetime.fromisoformat(v["closed"][1]["at"]) - datetime.fromisoformat(v["at"])).total_seconds() / 3600
        )
        if v["closed"]
        else None,
        "published": published if state in ("result", "published") else None,
        "followed": bool(later or published),
        "retried": bool(next_try),
        "list": v["mail"]["list"],
        "source": source,
        "end_source": end and end[1],
    }


# --- The download area ---

LISTED = re.compile(r"^-.* (\d{4}-\d\d-\d\d) \d\d:\d\d UTC \./(?:incubator/)?([^/]+)/(.+)$")
# Signatures, checksums, and the pages of documentation that some projects keep there.
NOT_PACKAGE = re.compile(r"\.(?:asc|sig|md5|mds|sha\d*|html?|css|js|png|svg|gif|jpe?g|woff2?|ttf|map|rd)$", re.I)


def listed_files(packed: bytes, since: str) -> dict[str, list]:
    """{folder: [[date, path]]} from the download area's own list. A folder is there even if all in it is older."""
    out: dict[str, list] = {}
    with gzip.open(io.BytesIO(packed), "rt", encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if m := LISTED.match(line.rstrip("\n")):
                files = out.setdefault(m[2], [])
                if m[1] >= since and m[2] != "tmp" and not NOT_PACKAGE.search(m[3]):
                    files.append([m[1], m[3]])
    if not out:
        raise ValueError("the list of the download area changed its format")
    return out


def find_download(row: dict, files: list) -> str | None:
    """A file with the version of a vote, from about its time or later."""
    first = (day(row["started"]) - timedelta(days=STAGED_DAYS)).isoformat()
    numbers = [re.escape(re.sub(r"(?:\.0)+$", "", v)) for v in row["versions"]]
    version = re.compile(rf"(?<![\d.])(?:{'|'.join(numbers)})(?:\.0)*(?!\.?\d)")
    return next((path for at, path in files if at >= first and version.search(plain_version(path))), None)


class Downloads:
    """The download area's list of its files, read when a vote first needs it, and kept for the day."""

    def __init__(self, get, data_dir: Path, today: date):
        self.get, self.path, self.today = get, data_dir / "_cache" / "_downloads.json", today
        self.files, self.problem = None, None

    def of(self, pid: str) -> list:
        """The files of one project. Raises OSError if they are not known."""
        if self.files is None and not self.problem:
            self._load()
        if self.files is None:
            raise OSError(self.problem)
        if pid not in self.files:
            raise OSError(f"the download area has no folder {pid}")
        return self.files[pid]

    def _load(self) -> None:
        kept = read_json(self.path)
        if kept and kept.get("read") == self.today.isoformat():
            self.files = kept["files"]
            return
        since = (self.today - timedelta(days=VOTE_DAYS + STAGED_DAYS)).isoformat()
        try:
            self.files = listed_files(self.get(DOWNLOADS), since)
        except (OSError, ValueError, EOFError) as e:
            self.problem = f"the list of the download area could not be read ({e})"
            print(f"  {self.problem}", file=sys.stderr)
            return
        write_json(self.path, {"read": self.today.isoformat(), "files": self.files})


def look_for_downloads(rows: list[dict], pid: str, downloads: Downloads, today: date) -> str | None:
    """Add "download" to each vote that passed, if neither the catalog nor a later vote followed: a file with
    its version, or None. Returns why they could not be looked for, if so, and then adds nothing."""
    try:
        for row in rows:
            ended = day(row["ended"] or row["started"])
            if row["state"] == "result" and not row["followed"] and (today - ended).days > DOWNLOAD_DAYS:
                row["download"] = find_download(row, downloads.of(pid))
    except OSError as e:
        return str(e)
    return None


# --- Dates and files ---


def cadence(dates: list[str], today: date) -> dict:
    """The usual number of days between releases of any component."""
    days = sorted({day(d) for d in dates})
    recent, last = [], None
    for d in (d for d in days if (today - d).days <= GAP_YEARS * 365.25):
        if last is None or (d - last).days > SAME_RELEASE_DAYS:
            recent.append(d)
        last = d
    gaps = [(b - a).days for a, b in pairwise(recent)]
    return {
        "from": (today - timedelta(days=round(GAP_YEARS * 365.25))).isoformat(),
        "releases": len(recent),
        "usual_gap_days": round(statistics.median(gaps)) if len(gaps) >= MIN_GAPS else None,
        "longest_gap_days": max(gaps, default=None),
        "last": days[-1].isoformat() if days else None,
    }


def check_release(doc: dict) -> dict:
    """Which packages of one release lack a signature or a checksum."""
    problems = {"no_signature": [], "no_checksum": [], "old_checksum": []}
    packages = [a for a in doc["artifacts"] if not a["artifact_path"].endswith(".pom")]  # describes a package
    for a in packages:
        if not {"artifact_path", "signature_path", "checksum_path"} <= a.keys():
            raise ValueError("the release catalog changed its format")
        name, signature, checksum = a["artifact_path"], a["signature_path"], a["checksum_path"]
        if not (signature or "").lower().endswith(".asc"):
            problems["no_signature"].append(name)
        if not checksum:
            problems["no_checksum"].append(name)
        elif not re.search(r"\.(?:sha256|sha512|mds)$", checksum, re.I):
            problems["old_checksum"].append(name)
    return {
        "current": doc["status"] == "released",
        "released": (doc.get("released") or "")[:10] or None,
        "packages": len(packages),
        "problems": problems,
    }


# --- Network ---


def votes_url(domain: str, first: date, last: date, word: str) -> str:
    # The bar between the dates matters: with a space the server ignores them.
    return f"{ARCHIVE}api/stats.lua?" + urllib.parse.urlencode(
        {"list": "*", "domain": domain, "d": f"dfr={first}|dto={last}", "header_subject": word}
    )


def fetch_votes(fetch, domain: str, first: date, last: date) -> list[dict]:
    kept = {}
    for word in ("vote", "result"):
        doc = fetch(votes_url(domain, first, last, word))
        emails = doc.get("emails")
        if emails == {}:  # an empty Lua table
            emails = []
        if not isinstance(emails, list) or len(emails) < (doc.get("hits") or 0):
            raise ValueError(f"{domain}: incomplete answer from the list archive")
        kept.update({m["id"]: m for m in map(digest, emails) if m})
    return list(kept.values())


# --- One project ---


def read_in_full(
    mails: list[dict], pid: str, released: list[tuple], today: date, catalog_date: date | None, fetch
) -> None:
    """The archive's lists give the first 200 characters of a mail. Before a vote
    is called unfinished, read the whole of the caller's last mails and the last two
    by anyone. Each mail is read once: the finding stays in the cache."""
    votes = follow(mails, pid)
    for v in votes:
        if finish(v, votes, released, today, catalog_date)["state"] != "no-result":
            continue
        caller = v["mail"]["sender"].lower()
        last = [m for m in v["replies"] if m["sender"].lower() == caller][-FULL_MAILS:] + v["replies"][-2:]
        for m in last:
            if not m.get("full"):
                open_mail(m, v, None, fetch)


def open_mail(m: dict, v: dict, roster: dict | None, fetch) -> None:
    """Read one mail in full and keep what it says. Notes the sender's Apache id, which lists of mail do not show."""
    doc = fetch(f"{ARCHIVE}api/email.lua?id={urllib.parse.quote(m['id'])}")
    if found := re.search(r"([\w.-]+)@apache\.org>?\s*$", doc.get("from_raw") or ""):
        m["asf_id"] = found[1].lower()
    body = doc.get("body") or ""
    new = findings(body)
    m |= {**new, "vote": new["vote"] or m["vote"], "own_vote": new["own_vote"] or m["own_vote"], "full": True}
    if roster is not None:
        m["named"] = named_in(body, roster, {voter(v["mail"], roster), voter(m, roster)} - {None})


def read_votes_in_full(
    mails: list[dict], pid: str, released: list[tuple], today: date, catalog_date: date | None, roster: dict, fetch
) -> str | None:
    """Before a release is said to have too few votes, read its result, its call and every reply that
    could hold a vote. Each mail is read once. Returns why a mail could not be read, if one could not:
    the votes that need it stay unknown."""
    problem = None
    for v in follow(mails, pid):
        # A result that does not say how it went in its first words is read before anything is decided.
        if v["closed"] and v["closed"][0] == "result" and not v["closed"][1]["says"] and "named" not in v["closed"][1]:
            problem = attempt_open(v["closed"][1], v, roster, fetch) or problem
    votes = follow(mails, pid)
    for v in votes:
        row = finish(v, votes, released, today, catalog_date)
        if not countable(v, row, roster):
            continue
        for m in to_open(v, roster):
            if len(count_votes(v, row, roster)["members"]) >= NEEDED_VOTES:
                break
            if why := attempt_open(m, v, roster, fetch):
                problem = why
                break  # this vote stays unknown, whatever the others say
    return problem


def attempt_open(m: dict, v: dict, roster: dict, fetch) -> str | None:
    try:
        open_mail(m, v, roster, fetch)
    except (OSError, ValueError) as e:
        return str(e) or type(e).__name__
    return None


def votes_part(
    cache: dict,
    pid: str,
    released: list[tuple],
    catalog_date: date | None,
    fetch,
    today: date,
    roster: dict | None = None,
    downloads: Downloads | None = None,
) -> dict:
    old, status, detail = cache.get("votes"), "ok", None
    start = today - timedelta(days=VOTE_DAYS)
    try:
        since = max(start, day(old["checked"]) - timedelta(days=OVERLAP_DAYS)) if old else start
        new = fetch_votes(fetch, f"{DOMAIN_FOR_ID.get(pid, pid)}.apache.org", since, today + timedelta(days=1))
        kept = {m["id"]: m for m in (old["mails"] if old else []) if day(m["at"]) >= start}
        mails = [*kept.values(), *(m for m in new if m["id"] not in kept)]
        old = cache["votes"] = {"checked": today.isoformat(), "mails": mails}
        read_in_full(mails, pid, released, today, catalog_date, fetch)
        if roster and (why := read_votes_in_full(mails, pid, released, today, catalog_date, roster, fetch)):
            raise OSError(why)
    except (OSError, ValueError) as e:
        print(f"  {pid} votes: {e}", file=sys.stderr)
        status, detail = "degraded", f"not all vote mail could be read ({e})"
    if not old:
        return {"status": "missing", "detail": "the list archive could not be read"}
    rows = find_votes(old["mails"], pid, released, today, catalog_date, roster)
    return {
        "status": status,
        "detail": detail,
        "checked": old["checked"],
        "from": start.isoformat(),
        "to": old["checked"],
        "no_downloads": look_for_downloads(rows, pid, downloads, today) if downloads else "it was not looked at",
        "list": rows,
    }


def settled(old: dict | None, today: date, recheck: int | None) -> bool:
    """True if the files of a release need no new look. They do not change once they are complete.
    If something was missing, or only the catalog says that the release is archived, look again
    after ``recheck`` days, or never if that is None."""
    if not old:
        return False
    if (old["current"] and not any(old["problems"].values())) or recheck is None:
        return True
    return (today - day(old["read"])).days < recheck


def read_catalogs(components: set[str], pid: str, fetch) -> dict[str, dict]:
    """Component -> version -> what ATR's catalog has. One answer has every version of a component."""
    catalogs = {}
    for component in sorted(components):
        try:
            doc = fetch(f"{ATR}api/catalog/project/{urllib.parse.quote(component)}")
            catalogs[component] = {v["version"]: v for v in doc["versions"]}
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"  {pid} {component}: {e}", file=sys.stderr)
            if getattr(e, "code", None) == 404:  # ATR has no catalog for it
                catalogs[component] = {}
    return catalogs


def check_listed(
    known: dict, pid: str, listed: list[tuple], fetch, today: date, recheck: int | None
) -> tuple[dict, int, int]:
    """(checked releases by name, how many were never read, how many could not be read now)."""
    checked, unread, failed = {}, 0, 0
    catalogs = read_catalogs({c for c, v in listed if not settled(known.get(f"{c}/{v}"), today, recheck)}, pid, fetch)
    for component, version in listed:
        key = f"{component}/{version}"
        old = known.get(key)
        done = settled(old, today, recheck)
        # An answer has all versions of a component, so it also says which older ones are archived now.
        found = catalogs.get(component, {}).get(version)
        if done and old and not found:
            checked[key] = old
        elif component not in catalogs:
            failed += 1
            unread += not old
            if old:
                checked[key] = old
        elif found:
            try:
                checked[key] = {**check_release(found), "read": today.isoformat()}
            except (ValueError, KeyError) as e:
                print(f"  {pid} {key}: {e}", file=sys.stderr)
                failed, unread = failed + 1, unread + (not old)
                if old:
                    checked[key] = old
        else:
            unread += 1  # listed, but without a list of files
    return checked, unread, failed


def files_part(cache: dict, pid: str, listed: list[tuple] | None, fetch, today: date, recheck: int | None) -> dict:
    """The files of every current release. ``listed`` is [(component, version)] from
    ATR's list of releases, or None if that could not be read."""
    if listed is None:
        if old := cache.get("files"):
            why = "the release catalog could not be read"
            return {**old, "status": "degraded", "detail": why} if old["packages"] else old
        return {"status": "missing", "detail": "the release catalog could not be read"}
    checked, unread, failed = check_listed(cache.get("releases", {}), pid, listed, fetch, today, recheck)
    cache["releases"] = checked
    current = {k: c for k, c in checked.items() if c["current"]}
    packages = sum(c["packages"] for c in current.values())
    part = {
        "status": "degraded" if failed else "ok",
        "detail": f"the files of {failed} release{'' if failed == 1 else 's'} could not be read" if failed else None,
        "checked": today.isoformat(),
        "releases": len(current),
        "unread": unread,
        "packages": packages,
        "source": f"{CATALOG}{pid}/",
    }
    if not packages:
        part |= {
            "status": "missing",
            "packages": None,
            "detail": "the files could not be read" if unread else "the release catalog lists no current release files",
        }
    for problem in ("no_signature", "no_checksum", "old_checksum"):
        part[problem] = [
            {
                "release": k.replace("/", " "),
                "released": c["released"],
                "checked": c["read"],
                "count": len(c["problems"][problem]),
                "files": c["problems"][problem][:FILES_NAMED],
                "source": f"{CATALOG}{urllib.parse.quote(k)}/",
            }
            for k, c in current.items()
            if c["problems"][problem]
        ]
    cache["files"] = part
    return part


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


def update_project(
    pid: str,
    name: str,
    releases,
    data_dir: Path,
    fetch,
    today: date,
    catalog_date: date | None,
    roster: dict | None = None,
    recheck: int | None = RECHECK_DAYS,
    downloads: Downloads | None = None,
) -> dict:
    """Refresh one project and write its file. ``releases`` is what atr_index() has for
    it, or None if ATR could not be read. ``catalog_date`` is how new that list is.
    For ``recheck``, see settled()."""
    released = None if releases is None else releases["released"]
    head: dict = {"schema": SCHEMA, "module": "release-checks", "project": pid, "name": name}
    if pid in NO_RELEASES:
        doc = {
            **head,
            "status": "missing",
            "detail": "this committee makes no releases of its own",
            "checked": today.isoformat(),
        }
        write_json(data_dir / f"{pid}.json", doc)
        return doc
    cache_path = data_dir / "_cache" / f"{pid}.json"
    cache: dict = read_json(cache_path) or {}
    if cache.get("parser") != PARSER:
        cache.clear()
        cache["parser"] = PARSER
    if released is not None:
        cache["released"] = {
            "checked": today.isoformat(),
            "list": [list(r) for r in released],
            "newest": (catalog_date or today).isoformat(),
        }
    dated = cache.get("released")
    files = files_part(cache, pid, releases and releases["current"], fetch, today, recheck)
    # Files written before 2026-12-27 have no votes from ATR.
    rows = [tuple([*r, None, None][:5]) for r in dated["list"]] if dated else []
    votes = votes_part(cache, pid, rows, day(dated["newest"]) if dated else None, fetch, today, roster, downloads)
    gap = (
        {"status": "missing", "detail": "the release catalog could not be read"}
        if not dated
        else {
            "status": "ok" if released is not None else "degraded",
            "detail": None if released is not None else "the release catalog could not be read",
            "checked": dated["checked"],
            "components": len({r[0] for r in rows}),
            "source": f"{CATALOG}{pid}/",
            **cadence([r[2] for r in rows], today),
        }
    )
    if dated and not dated["list"]:
        gap |= {"status": "missing", "detail": "the release catalog lists no dated release"}
    parts = {"votes": votes, "files": files, "cadence": gap}
    write_json(cache_path, cache)
    states = [p["status"] for p in parts.values()]
    # No current files to check is a fact about the project, not a failure.
    reasons = [
        p["detail"]
        for p in parts.values()
        if p["status"] == "degraded" or (p["status"] == "missing" and "could not be read" in p["detail"])
    ]
    doc = {
        **head,
        "status": "missing" if set(states) == {"missing"} else "degraded" if reasons else "ok",
        "detail": "; ".join(dict.fromkeys(reasons)) or None,
        "checked": today.isoformat(),
        "covers": {"from": (today - timedelta(days=VOTE_DAYS)).isoformat(), "to": today.isoformat()},
        **parts,
    }
    if doc["status"] == "missing":
        doc["failed"] = bool(reasons)
    write_json(data_dir / f"{pid}.json", doc)
    return doc


def atr_rows(page: dict, owner: dict) -> dict[tuple, list]:
    """What we keep of a page of ATR's list, by (component, version)."""
    return {
        (r["project_key"], r["version"]): [
            owner[r["project_key"]],
            r["project_key"],
            r["version"],
            (r["released"] or "")[:10],
            bool(r["is_archived"]),
            (r["vote_resolved"] or "")[:10] or None,
            r["vote_thread_url"],
        ]
        for r in page["data"]
    }


def atr_index(fetch, data_dir: Path, today: date, whole_days: int = WHOLE_DAYS) -> dict[str, dict]:
    """Every release that ATR knows, old ones included, by committee:

        {committee: {"released": [(component, version, date, vote resolved, vote thread)],
                     "current": [(component, version)]}}

    A copy is kept, and used for the rest of the day. On a later day, the first page is enough: it has the
    newest releases, and the number of all. If that number does not fit, or the last reading of all pages is
    ``whole_days`` old, all are read again, which takes about 30 requests."""
    path = data_dir / "_cache" / "_atr.json"
    kept = read_json(path)
    whole = kept.get("whole", kept["read"]) if kept else None  # older copies were always whole
    fresh = bool(whole) and (today - day(whole)).days < whole_days
    if not kept or not fresh or kept.get("read") != today.isoformat():
        owner = {p["key"]: p["committee_key"] for p in fetch(f"{ATR}api/projects/list")["projects"]}
        page = fetch(f"{ATR}api/releases/list?phase=release&limit={ATR_ROWS}&offset=0")
        total, start, found = page["count"], len(page["data"]), atr_rows(page, owner)
        if kept and fresh:
            # A component can move to another committee, such as when a podling graduates.
            old = {(r[1], r[2]): [owner.get(r[1], r[0]), *r[1:]] for r in kept["rows"]}
            merged = found | {k: r for k, r in old.items() if k not in found}
        else:
            merged = {}
        if len(merged) == total:
            found = merged
        else:
            whole = today.isoformat()
            while page["data"] and start < total:
                page = fetch(f"{ATR}api/releases/list?phase=release&limit={ATR_ROWS}&offset={start}")
                start += len(page["data"])
                # A release that is published meanwhile moves the others down, so some come twice.
                found |= atr_rows(page, owner)
            if len(found) < total:
                raise ValueError(f"incomplete answer: {len(found)} of {total} releases")
        kept = {"read": today.isoformat(), "whole": whole, "rows": list(found.values())}
        write_json(path, kept)
    out = {}
    for committee, component, version, released, archived, resolved, thread in kept["rows"]:
        mine = out.setdefault(committee, {"released": [], "current": []})
        if released:
            mine["released"].append((component, version, released, resolved, thread))
        if not archived:
            mine["current"].append((component, version))
    return out


def rosters(fetch) -> dict[str, dict]:
    """The PMC of each project: {id: {"name": ..., "also": another name, "date": day of joining}}.
    LDAP says who is on the PMC and what they are called. It has no join dates, so those,
    and a second spelling of the name, come from committee-info."""
    projects, people, info = fetch(LDAP)["projects"], fetch(PEOPLE)["people"], fetch(COMMITTEE_INFO)["committees"]
    out = {}
    for pid, project in projects.items():
        joined = info.get(pid, {}).get("roster", {})
        out[pid] = {
            i: {
                "name": (people.get(i) or joined.get(i) or {"name": i})["name"],
                "also": joined.get(i, {}).get("name"),
                "date": joined.get(i, {}).get("date") or "",
            }
            for i in project["owners"]
        }
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    choice = ap.add_mutually_exclusive_group()
    choice.add_argument("--project", action="append", help="only this committee id (repeatable)")
    add_due_option(choice)
    choice.add_argument(
        "--group", type=int, choices=(1, 2, 3), help="only projects on this reporting cycle: 1 is Jan, Apr, Jul, Oct"
    )
    ap.add_argument(
        "--recheck", action="store_true", help="look again at release files that lacked something, however new that is"
    )
    add_cache_option(ap)
    add_robots_option(ap)
    args = ap.parse_args(argv)
    data_dir = cache_folder("release-checks", args.cache_dir)
    # It reads robots.txt first, and waits between requests.
    access = Access(USER_AGENT, DELAYS, timeout=120, respect_disallow=args.respect_disallow)
    fetch = access.json
    today = datetime.now(UTC).date()
    downloads = Downloads(lambda url: access.open(url).body, data_dir, today)
    committees = {c["id"]: c for c in fetch(COMMITTEES)}
    try:
        releases = atr_index(fetch, data_dir, today, WHOLE_DAYS_ONE if args.project else WHOLE_DAYS)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"Apache Trusted Releases: {e}", file=sys.stderr)
        releases = None
    try:
        pmcs = rosters(fetch)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"PMC rosters: {e}", file=sys.stderr)
        pmcs = {}
    # ATR's older records are copies, so take the date of the newest release by anyone.
    dates = [r[2] for c in (releases or {}).values() for r in c["released"] if r[2] <= today.isoformat()]
    catalog_date = day(max(dates)) if dates else None
    wanted = args.project or (
        due_projects(fetch, committees)
        if args.due
        else [i for i, c in sorted(committees.items()) if not args.group or c.get("reporting") == args.group]
    )
    unknown = [p for p in wanted if p not in committees]
    if unknown:
        print(f"not in the committee list: {', '.join(unknown)}", file=sys.stderr)
    wanted, failed = [p for p in wanted if p in committees], 0
    recheck = 0 if args.recheck else None if args.project else RECHECK_DAYS
    for n, pid in enumerate(wanted, 1):
        doc = update_project(
            pid,
            committees[pid].get("name", pid),
            None if releases is None else releases.get(pid, {"released": [], "current": []}),
            data_dir,
            fetch,
            today,
            catalog_date,
            pmcs.get(pid),
            recheck,
            downloads=downloads,
        )
        failed += doc["status"] == "degraded" or bool(doc.get("failed"))
        print(f"{n}/{len(wanted)} {pid}: {doc['status']}", flush=True)
    print(f"{len(wanted)} projects, {failed} incomplete")
    return 1 if failed or unknown else 0


if __name__ == "__main__":
    raise SystemExit(main())
