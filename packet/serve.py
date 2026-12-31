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
"""Shows the packet's pages on this computer: python3 packet/serve.py

A plain web server would do, except for two things:

  - The cache can be anywhere (see cache_folder.py). Pages always find it at /cache/.
  - Pages use live files of comdev-metrics from projects.apache.org. A browser would ask for
    several at once, without the wait that every apache.org host is due. So this server
    asks for them, one at a time through asf_access.py, and keeps them in the cache as
    /cache/metrics/. A page that uses a file makes the server ask for it, but not again until
    12 hours later, or some minutes after a download that failed. X-Not-Refreshed tells the
    pages that a copy is old.

When the server starts, it also asks in the background for the metrics of the projects that are due
at the next Board meeting, so that their pages open without a wait. Who is due comes from Whimsy's
public committee-info.json, kept beside the metrics. A page that waits for a file goes first.

The Refresh buttons of a project page can start four collectors, for that project: see Refresh.

Only the packet's own pages on this computer get an answer. A website that is open in the same
browser does not, whatever name it uses for this computer. Of the disk, only the folders that
the pages use can be read: see PAGES and CACHED. Standard library only.
"""

import argparse
import http.server
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from email.utils import formatdate, parsedate_to_datetime
from functools import partial
from http.client import HTTPException
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

from asf_access import Access, add_robots_option
from cache_folder import TOP, add_cache_option, cache_folder
from due_projects import COMMITTEE_INFO, due_at_next

METRICS = "https://projects.apache.org/metrics/data/"
INFO = "committee-info.json"  # the only file in the metrics folder that comes from Whimsy
FILES = re.compile(r"_cache/(?:committees|releases)\.json|[a-z0-9-]+(?:_git)?\.json")
RETRY = 300  # seconds before a failed download is tried again
TRIES = 5  # times that files are asked for again in the background when a host does not answer
CURRENT = 12 * 3600  # seconds that a copy counts as current
FIRST = ("_cache/committees.json", "_cache/releases.json", INFO)  # the list of projects needs these
USER_AGENT = "asf-director-packet/0.1"
COLLECTED = {
    "report-history",
    "roster-changes",
    "list-activity",
    "release-checks",
    "release-channels",
    "site-links",
    "code-reviews",
}
PAGES = {"packet", "questions", "settings", *COLLECTED}  # folders of the packet: the pages also show code
CACHED = {"metrics", *COLLECTED}  # folders of the cache
HOSTS = {"localhost", "127.0.0.1"}
REFRESHED = {  # what a page can start, and nothing else
    "report-history": "report_history.py",
    "roster-changes": "roster_changes.py",
    "list-activity": "list_activity.py",
    "release-checks": "release_checks.py",
}
PROJECT = re.compile(r"[a-z0-9][a-z0-9-]*")
STOP = 5  # seconds that a collector, or a request, gets to end when the server stops


def address(name: str) -> str:
    return COMMITTEE_INFO if name == INFO else METRICS + name


def host_of(name: str) -> str:
    return urlsplit(address(name)).netloc


class ThreadingHTTPServer(http.server.ThreadingHTTPServer):
    """With room for all files of a page at once: export.js asks for about ten, and Python lets only five wait."""

    request_queue_size = 64


class Metrics:
    """Copies of the comdev-metrics files, and of committee-info.json. Each is asked for again when it is
    needed after CURRENT."""

    def __init__(self, folder: Path, access: Access, clock=time.time, sleep=time.sleep):
        self.folder, self.access, self.clock = folder, access, clock  # a clock that goes on while the computer sleeps
        self.asked = {}  # file name -> (when, None or why there is no such file)
        self.failed = {}  # file name, or host for all its files -> (why, when to try again)
        # One request at a time for each host, so that trouble at one does not hold up files of the other.
        self.turns = {host_of(name): threading.Lock() for name in FIRST}
        self.sleep = sleep
        self.count = threading.Lock()  # for the next line
        self.pages = dict.fromkeys(self.turns, 0)  # how many pages wait for a file of each host now
        self.ahead = None  # when load_ahead() last started
        self.tries = 0  # how often it may still try again when a host does not answer

    def refresh(self, name: str) -> str | None:
        """Bring the copy up to date, for a page. Returns why that failed. An older copy then stays in use."""
        if name == FIRST[0] and self.ahead is not None and self.clock() - self.ahead >= CURRENT:
            self.start_ahead()  # the server has run for a long time, and is used again
        if self._current(name):
            return self.asked[name][1]
        why, again = self._failure(name)
        if self.clock() < again:
            return why
        if why and (self.folder / name).exists():  # do not let the page wait for another failure
            threading.Thread(target=self._try, args=(name,), daemon=True).start()
            return why
        with self.count:
            self.pages[host_of(name)] += 1
        try:
            return self._try(name)
        finally:
            with self.count:
                self.pages[host_of(name)] -= 1

    def start_ahead(self) -> None:
        self.ahead = self.clock()
        threading.Thread(target=self.load_ahead, daemon=True).start()

    def load_ahead(self) -> None:
        """Ask for what the pages of the next meeting need, before anyone opens them."""
        self.tries = TRIES
        for name in FIRST:
            self._quietly(name)
        try:
            due = due_at_next(json.loads((self.folder / INFO).read_bytes()))
            known = {c["id"] for c in json.loads((self.folder / FIRST[0]).read_bytes())}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"Metrics are not loaded ahead: {e!r}", file=sys.stderr)
            return
        for project in due:
            if project in known:
                self._quietly(f"{project}.json")
                self._quietly(f"{project}_git.json")

    def _quietly(self, name: str) -> None:
        """Ask for a file when no page waits for one. The host's wait is spent here and not in _try(), so that
        a page that comes meanwhile does not have to wait for this request as well."""
        host = host_of(name)
        while not self._current(name) and name not in self.failed:
            wait = self.access.ready.get(host, 0.0) - self.access.clock()
            if failure := self.failed.get(host):
                if self.tries < 1 or (name == INFO and (self.folder / INFO).exists()):  # an older copy will do
                    return
                wait = max(wait, failure[1] - self.clock())
            if self.pages[host] or wait > 0:
                self.sleep(min(max(wait, 0.1), 1.0))
                continue
            self._try(name)
            self.tries -= host in self.failed

    def stop(self) -> None:
        """Let a request end, so that it is written down when the host may be asked again. No other one starts."""
        end = time.monotonic() + STOP
        for turn in self.turns.values():
            turn.acquire(timeout=max(0, end - time.monotonic()))

    def _current(self, name: str) -> bool:
        return name in self.asked and self.clock() - self.asked[name][0] < CURRENT

    def _failure(self, name: str) -> tuple[str | None, float]:
        """Why the last download failed, of this file or of any if the host did not answer, and when to try again."""
        never = (None, float("-inf"))
        host = self.failed.get(host_of(name), never)
        return max(self.failed.get(name, never), host, key=lambda failure: failure[1])

    def _try(self, name: str) -> str | None:
        with self.turns[host_of(name)]:
            why, again = self._failure(name)
            if self._current(name):  # another request was first
                return self.asked[name][1]
            if self.clock() < again:
                return why
            host = host_of(name)
            self._forget_failures(host)
            try:
                self._download(name)
            except (OSError, ValueError, HTTPException) as e:
                why = f"HTTP {e.code}" if isinstance(e, HTTPError) else str(e)
                if why == "HTTP 404" and name.endswith("_git.json"):  # normal for a project without repositories
                    self.asked[name] = (self.clock(), why)
                    return why
                print(f"{address(name)}: {why}", file=sys.stderr)
                busy = self.access.ready.get(host, 0.0) - self.access.clock()  # as long as the host asked for
                one_file = isinstance(e, (HTTPError, ValueError))
                self.failed[name if one_file else host] = (why, self.clock() + max(RETRY, busy))
                return why
            self.failed.pop(host, None)
            self.failed.pop(name, None)
            self.asked[name] = (self.clock(), None)
            return None

    def _forget_failures(self, host: str) -> None:
        """Access gives up on a host for one run of a collector, but this server can run for days.
        It still waits as long as the host asked."""
        self.access.away.pop(host, None)
        if isinstance(self.access.robots.get(host), str):  # robots.txt could not be read
            del self.access.robots[host]

    def _download(self, name: str) -> None:
        path = self.folder / name
        headers = {}
        if path.exists():
            headers["If-Modified-Since"] = formatdate(path.stat().st_mtime, usegmt=True)
        try:
            answer = self.access.open(address(name), headers)
        except HTTPError as e:
            if e.code == 304:
                return
            raise
        json.loads(answer.body)  # an error page must not replace good data
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_bytes(answer.body)
        # The pages show this date as the age of the data.
        if changed := answer.headers.get("last-modified"):
            when = parsedate_to_datetime(changed).timestamp()
            os.utime(tmp, (when, when))
        os.replace(tmp, path)


class Refresh:
    """Runs a collector for one project, with the same command that a person would type. One at a time:
    two would write to the same files. The collector itself keeps the waits, and old data if it fails."""

    def __init__(self, cache: Path, options: tuple[str, ...] = (), top: Path = TOP):
        self.cache, self.options, self.top = cache, options, top
        self.lock = threading.Lock()
        self.running = None  # {module, project, started}
        self.ended = {}  # "module/project" -> {started, why}: its last run, and why that was not complete, or None
        self.process = None

    def knows(self, module: str, project: str) -> bool:
        """Whether this is one of the four modules, and a project in the committee list."""
        if module not in REFRESHED or not PROJECT.fullmatch(project):
            return False
        try:
            committees = json.loads((self.cache / "metrics/_cache/committees.json").read_bytes())
            return any(c["id"] == project for c in committees)
        except OSError, ValueError, KeyError, TypeError:
            return False

    def start(self, module: str, project: str) -> bool:
        """Start a run. False if another one has not ended."""
        command = [sys.executable, str(self.top / module / REFRESHED[module]), f"--project={project}"]
        with self.lock:
            if self.running:
                return False
            self.process = subprocess.Popen(
                [*command, f"--cache-dir={self.cache}", *self.options],
                cwd=self.top,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                start_new_session=True,  # so that only stop() ends it, also when the terminal is closed
            )
            self.running = {"module": module, "project": project, "started": round(time.time() * 1000)}
        self._log(f"Refreshing {module} for {project}")
        threading.Thread(target=self._follow, args=(self.process, f"{module}/{project}"), daemon=True).start()
        return True

    def _follow(self, process: subprocess.Popen, name: str) -> None:
        said = process.communicate()[1].decode("utf-8", "replace").split("\n")
        last = next((line.strip() for line in reversed(said) if line.strip()), "")
        with self.lock:
            why = last[:300] or f"the collector ended with code {process.returncode}"
            if self.running:
                self.ended[name] = {"started": self.running["started"], "why": why if process.returncode else None}
            self.running = None
        module, project = name.split("/")
        self._log(f"{'Not complete' if process.returncode else 'Done'}: {module} for {project}")

    def _log(self, words: str) -> None:
        print(f"{time.strftime('%H:%M')} {words}", flush=True)

    def status(self) -> dict:
        with self.lock:
            return {"running": self.running, "ended": dict(self.ended)}

    def stop(self) -> None:
        """End a run together with the server. An interrupt lets it write down when each host may be asked again."""
        if not self.process or self.process.poll() is not None:
            return
        self.process.send_signal(signal.SIGTERM if os.name == "nt" else signal.SIGINT)
        try:
            self.process.wait(STOP)
        except subprocess.TimeoutExpired:
            self.process.kill()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, root: Path, metrics: Metrics, refresh: Refresh, **kwargs):
        self.root, self.metrics, self.refresh = root, metrics, refresh
        self.old = None  # for a metrics file: why its copy is an old one, or ""
        super().__init__(*args, directory=str(TOP), **kwargs)

    def inside(self, path) -> tuple[str, ...]:
        """The parts of a path below the packet's top folder, without any ".."."""
        return Path(super().translate_path(path)).relative_to(TOP).parts

    def translate_path(self, path):
        inside = self.inside(path)
        return str(self.root.joinpath(*inside[1:]) if inside[:1] == ("cache",) else TOP.joinpath(*inside))

    def is_local(self) -> bool:
        """A website can give its own name the address of this computer. Its requests then have that name."""
        return (self.headers.get("Host") or "").split(":")[0].lower() in HOSTS

    def may_start(self) -> bool:
        """Whether a button on one of our own pages sent this. is_ours() is not enough, because it lets other
        websites link to our pages. Browsers name the page's address in Origin with every POST."""
        site = self.headers.get("Sec-Fetch-Site", "same-origin")  # not all browsers send it
        return (
            self.is_local() and self.headers.get("Origin") == f"http://{self.headers['Host']}" and site == "same-origin"
        )

    def do_POST(self):
        """/refresh/<module>/<project> starts a collector."""
        if not self.may_start():
            return self.send_error(403)
        _, folder, module, project = [*self.path.split("/", 3), "", "", ""][:4]
        if folder != "refresh" or not self.refresh.knows(module, project):
            return self.send_error(404)
        try:
            started = self.refresh.start(module, project)
        except OSError as e:
            print(f"{module}: {e}", file=sys.stderr)
            return self.send_error(500)
        return self.send_status(202 if started else 409)

    def do_GET(self):
        if self.path != "/refresh/":
            return super().do_GET()
        return self.send_status(200) if self.is_ours("refresh") else self.send_error(403)

    def send_status(self, code: int) -> None:
        body = json.dumps(self.refresh.status()).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def is_ours(self, folder: str) -> bool:
        """Whether a request comes from our own pages, or from a person who opens one of them."""
        if not self.is_local():
            return False
        if self.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none"):  # programs do not send it
            return True
        return folder == "packet" and self.headers.get("Sec-Fetch-Dest") == "document"  # a link to a page

    def send_head(self):
        folder, *rest = self.inside(self.path) or ("",)
        if not self.is_ours(folder):
            self.send_error(403)
            return None
        if folder not in PAGES and not (folder == "cache" and rest and rest[0] in CACHED):
            self.send_error(404)
            return None
        name = self.path.split("?")[0].split("#")[0].removeprefix("/cache/metrics/")
        if name != self.path and FILES.fullmatch(name):
            why = re.sub(r"[^ -~]", " ", self.metrics.refresh(name) or "")[:200]
            if why and not (self.metrics.folder / name).exists():
                self.send_error(404 if why == "HTTP 404" else 502, why)
                return None
            self.old = why
        return super().send_head()

    def list_directory(self, path):
        self.send_error(404)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")  # a reload shows newly collected data
        self.send_header("X-Director-Packet", "1")
        if self.old is not None:  # also when empty, or a browser would keep the one it has
            self.send_header("X-Not-Refreshed", self.old)
        super().end_headers()

    def log_request(self, code="-", size="-"):
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    ap.add_argument("--port", type=int, default=8000)
    add_cache_option(ap)
    add_robots_option(ap)
    args = ap.parse_args(argv)
    folder = cache_folder("metrics", args.cache_dir)
    metrics = Metrics(folder, Access(USER_AGENT, respect_disallow=args.respect_disallow))
    refresh = Refresh(folder.parent, ("--respect-disallow",) if args.respect_disallow else ())
    server = ThreadingHTTPServer(
        ("127.0.0.1", args.port), partial(Handler, root=folder.parent, metrics=metrics, refresh=refresh)
    )
    server.daemon_threads = True
    print(
        f"Open http://localhost:{server.server_port}/packet/ and press Ctrl+C here to stop.\n"
        f"Collected data: {folder.parent}",
        flush=True,
    )
    # Being told to stop, and a closed terminal, end a run like Ctrl+C. A script that starts this server in the
    # background makes it ignore SIGINT. A collector would do the same, and could not note its waits.
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.default_int_handler)
    metrics.start_ahead()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        refresh.stop()
        metrics.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
