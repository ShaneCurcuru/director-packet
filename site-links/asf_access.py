# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
"""How this packet reads apache.org and project websites.

The rules for every *.apache.org address, however it is read:

  1. Waiting is a MUST. Read a host's robots.txt before anything else there, to learn how
     long to wait between requests. If no source gives a time, assume 2 seconds.
  2. Wait at least 20% longer than that. The same goes for Retry-After, and for a rate
     limit in a host's documentation.
  3. What robots.txt disallows is left alone while developing new work: Access does so
     unless told otherwise. Data meant for programs may always be read, with the wait:
     .json files and addresses under /api/. See is_data().
  4. robots.txt is written for general web agents. When a person runs a tool to do ASF
     work, the tool may read what is disallowed there, but still waits. So the collectors
     pass respect_disallow=False, unless they are started with --respect-disallow.
  5. For releases, ask the Apache Trusted Releases API before any other source.
     (Rule 5 is up to the collector: see release-checks/.)

These are rules for the ASF's own hosts. On any other host, such as a project website
elsewhere, robots.txt is always obeyed in full.

The rules hold for each step of a redirect. Standard library only.

THIS FILE HAS COPIES. Each module keeps its own, so that it can be moved or
owned on its own. Change access/asf_access.py, then run

    python3 access/copy_to_modules.py

A test fails while the copies differ.
"""

import json
import re
import tempfile
import time
import urllib.error
import urllib.request
from collections import namedtuple
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit

try:
    import fcntl
except ImportError:  # Windows: collectors still share their waits, but must not run at the same time
    fcntl = None

LONGER = 1.2  # wait this many times what a host asks for
APACHE_DELAY = 2.0  # what an apache.org host is taken to ask for when nothing says how long
DELAY = 1.0  # the shortest wait between two requests to any host
RETRY_AFTER = 60.0  # assumed when a busy host does not say how long to wait
RETRIES = 2  # for one request to a busy host
LONGEST_WAIT = 900.0  # a host that asks for more is left alone for the rest of the run
REDIRECTS = 5

# When each host may be asked again. All collectors on this computer share it, so that
# one started right after another, or beside it, does not shorten a wait.
SHARED = Path(tempfile.gettempdir()) / "asf-access"

Answer = namedtuple("Answer", "url status headers body")


class NotAllowedError(OSError):
    """robots.txt excludes us, or its rules are not known, or the host asked us to stay away."""


def add_robots_option(parser) -> None:
    parser.add_argument(
        "--respect-disallow",
        action="store_true",
        help="leave out what robots.txt disallows on apache.org. "
        "Use it when no person started this run, and while developing",
    )


# --- Which rules apply (pure functions) ---


def is_apache(url: str) -> bool:
    host = (urlsplit(url).hostname or "").rstrip(".")
    return host == "apache.org" or host.endswith(".apache.org")


def is_data(url: str) -> bool:
    """Whether this is ASF data meant for programs: a .json file, or an address of an API."""
    path = urlsplit(url).path
    return is_apache(url) and (path.endswith(".json") or path.startswith("/api/"))


# --- robots.txt (pure functions) ---

LINE = re.compile(r"\s*(user-agent|allow|disallow|crawl-delay)(?:\s*:\s*|\s+)(.*)$", re.I)


def parse_robots(text: str, agent: str) -> dict:
    """{"rules": [(allow, path)], "delay": seconds or None} for ``agent``, following RFC 9309.

    A group that names us counts before the one for "*". A line without its
    colon counts too: whimsy.apache.org has those, and what it means is clear."""
    groups, names, open_group = [], [], False
    for raw in text.lstrip("\ufeff").splitlines():
        m = LINE.match(raw.split("#", 1)[0].rstrip())
        if not m:
            continue
        field, value = m[1].lower(), m[2].strip()
        if field == "user-agent":
            if not open_group:
                names, open_group = [], True
                groups.append((names, []))
            names.append(value.split("/")[0].strip().lower())
        elif groups:
            open_group = False
            groups[-1][1].append((field, value))
    ours = [lines for names, lines in groups if agent.split("/")[0].lower() in names]
    ours = ours or [lines for names, lines in groups if "*" in names]
    lines = [line for group in ours for line in group]
    delays = [float(v) for f, v in lines if f == "crawl-delay" and re.fullmatch(r"\d+(?:\.\d+)?", v)]
    return {
        "rules": [(f == "allow", v) for f, v in lines if f in ("allow", "disallow") and v[:1] in ("/", "*") and v],
        "delay": max(delays, default=None),
    }


def plain_path(path: str) -> str:
    """One spelling for each path, so that "/%7Ea" and "/~a" are the same."""
    return quote(unquote(path), safe="/?&=*$:@!',;+()~")


def is_allowed(rules: list[tuple], url: str) -> bool:
    """The longest rule that fits decides. If two are as long, "allow" does."""
    parts = urlsplit(url)
    path = plain_path((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
    best = (-1, True)
    for allow, rule in rules:
        rule = plain_path(rule)
        pattern = ".*".join(map(re.escape, rule.removesuffix("$").split("*"))) + ("$" if rule.endswith("$") else "")
        if re.match(pattern, path):
            best = max(best, (len(rule), allow))
    return best[1]


def seconds(value: str | None, now: datetime | None = None) -> float | None:
    """What a Retry-After header asks for: a number of seconds, or a date."""
    value = (value or "").strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return float(value)
    try:
        return max(0.0, (parsedate_to_datetime(value) - (now or datetime.now(UTC))).total_seconds())
    except TypeError, ValueError:
        return None


# --- Requests ---


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _send(url: str, headers: dict, timeout: float) -> Answer:
    """One request. Raises HTTPError for anything but 2xx, redirects included."""
    with _opener.open(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return Answer(url, r.status, {k.lower(): v for k, v in r.headers.items()}, r.read())


class Access:
    """One request at a time, within the rules of each host.

    ``delays`` has the seconds that a host's documentation asks for, {host: seconds}.
    Do not add the 20% there: it is added here.

    ``respect_disallow`` may be False only when a person runs the tool. See rule 4."""

    def __init__(
        self,
        agent: str,
        delays: dict | None = None,
        timeout: float = 90,
        respect_disallow: bool = True,
        send=_send,
        clock=time.time,
        sleep=time.sleep,
        shared: Path | None = SHARED,
    ):
        self.agent, self.delays, self.timeout = agent, delays or {}, timeout
        self.send, self.clock, self.sleep = send, clock, sleep
        self.respect_disallow = respect_disallow
        self.robots = {}  # host -> what parse_robots() found, or why its rules are not known
        self.away = {}  # host -> why it is left alone for the rest of the run
        self.ready = {}  # host -> when the next request may start
        self.shared = shared  # folder with the same for all collectors, one file for each host
        self.held = {}  # host -> its open file, locked during a request

    def open(self, url: str, headers: dict | None = None) -> Answer:
        """Ask for ``url``. Raises NotAllowedError, HTTPError (also for 304) or another OSError."""
        for _ in range(REDIRECTS + 1):
            self.check(url)
            try:
                return self._ask(url, headers or {})
            except urllib.error.HTTPError as e:
                target = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
                if not target:
                    raise
                url = self._next(url, target)
        raise OSError(f"too many redirects, the last to {url}")

    def json(self, url: str):
        return json.loads(self.open(url).body)

    def check(self, url: str) -> None:
        """Read the host's robots.txt if that was not done yet. Raise NotAllowedError if we may not ask for ``url``."""
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise NotAllowedError(f"not a web address: {url}")
        if parts.netloc not in self.robots:
            self.robots[parts.netloc] = self._read_robots(parts.scheme, parts.netloc)
        if parts.netloc in self.away:
            raise NotAllowedError(self.away[parts.netloc])
        if is_data(url) or (is_apache(url) and not self.respect_disallow):
            return
        found = self.robots[parts.netloc]
        if isinstance(found, str):
            raise NotAllowedError(found)
        if not is_allowed(found["rules"], url):
            raise NotAllowedError(
                f"{parts.netloc}/robots.txt does not allow {self.agent.split('/')[0]} to read {parts.path or '/'}"
            )

    def pause(self, host: str) -> None:
        """Wait until the host may be asked again. Always call done() after it."""
        if self.shared and host not in self.held:
            self.shared.mkdir(parents=True, exist_ok=True)
            file = self.held[host] = (self.shared / re.sub(r"[^\w.-]", "_", host)).open("a+", encoding="utf-8")
            if fcntl:
                fcntl.flock(file, fcntl.LOCK_EX)  # another collector's request ends first
            file.seek(0)
            try:
                self.ready[host] = max(self.ready.get(host, 0.0), float(file.read() or 0))
            except ValueError:
                pass
        wait = self.ready.get(host, 0.0) - self.clock()
        if wait > LONGEST_WAIT * LONGER:
            self._release(host)
            self.away[host] = f"{host} asked for a pause of another {wait / 60:.0f} minutes"
            raise NotAllowedError(self.away[host])
        if wait > 0:
            self.sleep(wait)

    def done(self, host: str, longer: float = 0.0) -> None:
        """Note that a request to the host has just ended."""
        found = self.robots.get(host)
        times = [
            t for t in (found["delay"] if isinstance(found, dict) else None, self.delays.get(host)) if t is not None
        ]
        asked = max(times, default=APACHE_DELAY if is_apache(f"//{host}") else 0.0)
        self.ready[host] = self.clock() + max(DELAY, asked * LONGER, longer * LONGER)
        self._release(host)

    def _release(self, host: str) -> None:
        """Tell the other collectors when the host may be asked again."""
        if file := self.held.pop(host, None):
            file.seek(0)
            file.truncate()
            file.write(str(self.ready.get(host, 0.0)))
            file.close()  # also unlocks it

    def _next(self, url: str, target: str) -> str:
        return urljoin(url, target).split("#")[0]

    def _read_robots(self, scheme: str, host: str):
        """Rules, or a text that says why they are not known."""
        url = f"{scheme}://{host}/robots.txt"
        for _ in range(REDIRECTS + 1):
            try:
                answer = self._ask(url, {})
                return parse_robots(answer.body.decode("utf-8", "replace"), self.agent)
            except NotAllowedError as e:
                return str(e)
            except urllib.error.HTTPError as e:
                if target := e.headers.get("Location") if 300 <= e.code < 400 else None:
                    url = self._next(url, target)
                    there = urlsplit(url)
                    # Anything else on another host is a page, and needs that host's rules first.
                    if there.netloc == host or there.path == "/robots.txt":
                        continue
                    return f"{host}/robots.txt leads to {url}, so its rules are not known"
                # No such file means no rules. Being refused, or an error, does not.
                if 400 <= e.code < 500 and e.code not in (401, 403, 429):
                    return {"rules": [], "delay": None}
                return f"{host}/robots.txt could not be read (HTTP {e.code}), so its rules are not known"
            except OSError as e:
                return f"{host}/robots.txt could not be read ({e}), so its rules are not known"
        return f"{host}/robots.txt has too many redirects"

    def _ask(self, url: str, headers: dict) -> Answer:
        """One address, without redirects. Waits and tries again when the host is busy."""
        host = urlsplit(url).netloc
        for left in range(RETRIES, -1, -1):
            self.pause(host)
            wait = 0.0
            try:
                answer = self.send(url, {**headers, "User-Agent": self.agent}, self.timeout)
                if urlsplit(url).path == "/robots.txt":  # now, so that the next request waits as long as it asks
                    self.robots[host] = parse_robots(answer.body.decode("utf-8", "replace"), self.agent)
                if answer.headers.get("ratelimit-remaining") == "0":
                    wait = seconds(answer.headers.get("ratelimit-reset")) or 0.0
                return answer
            except urllib.error.HTTPError as e:
                if e.code not in (429, 503):
                    raise
                asked = seconds(e.headers.get("Retry-After"))
                wait = RETRY_AFTER if asked is None else asked
                if left and wait * LONGER <= LONGEST_WAIT:
                    continue
                self.away[host] = (
                    f"{host} is busy (HTTP {e.code}) and asked for a pause, so it is left alone for this run"
                )
                raise NotAllowedError(self.away[host]) from e
            finally:
                self.done(host, wait)
        raise AssertionError("the last try returns or raises")
