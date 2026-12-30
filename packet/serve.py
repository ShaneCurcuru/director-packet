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

Only the packet's own pages on this computer get an answer. A website that is open in the same
browser does not, whatever name it uses for this computer. Of the disk, only the folders that
the pages use can be read: see PAGES and CACHED. Standard library only.
"""

import argparse
import json
import os
import re
import sys
import threading
import time
from email.utils import formatdate, parsedate_to_datetime
from functools import partial
from http.client import HTTPException
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

from asf_access import Access, add_robots_option
from cache_folder import TOP, add_cache_option, cache_folder

METRICS = "https://projects.apache.org/metrics/data/"
HOST = urlsplit(METRICS).netloc
FILES = re.compile(r"_cache/(?:committees|releases)\.json|[a-z0-9-]+(?:_git)?\.json")
RETRY = 300  # seconds before a failed download is tried again
CURRENT = 12 * 3600  # seconds that a copy counts as current
FIRST = ("_cache/committees.json", "_cache/releases.json")  # every page needs these
USER_AGENT = "asf-director-packet/0.1"
COLLECTED = {"report-history", "roster-changes", "list-activity", "release-checks", "site-links", "code-reviews"}
PAGES = {"packet", "questions", "settings", *COLLECTED}  # folders of the packet: the pages also show code
CACHED = {"metrics", *COLLECTED}  # folders of the cache
HOSTS = {"localhost", "127.0.0.1"}


class Metrics:
    """Copies of the comdev-metrics files. Each is asked for again when it is needed after CURRENT."""

    def __init__(self, folder: Path, access: Access, clock=time.time):
        self.folder, self.access, self.clock = folder, access, clock  # a clock that goes on while the computer sleeps
        self.asked = {}  # file name -> (when, None or why there is no such file)
        self.failed = {}  # file name, or HOST for all files -> (why, when to try again)
        self.turn = threading.Lock()  # Access takes one request at a time

    def refresh(self, name: str) -> str | None:
        """Bring the copy up to date. Returns why that failed. An older copy then stays in use."""
        if self._current(name):
            return self.asked[name][1]
        why, again = self._failure(name)
        if self.clock() < again:
            return why
        if why and (self.folder / name).exists():  # do not let the page wait for another failure
            threading.Thread(target=self._try, args=(name,), daemon=True).start()
            return why
        return self._try(name)

    def _current(self, name: str) -> bool:
        return name in self.asked and self.clock() - self.asked[name][0] < CURRENT

    def _failure(self, name: str) -> tuple[str | None, float]:
        """Why the last download failed, of this file or of any if the host did not answer, and when to try again."""
        never = (None, float("-inf"))
        return max(self.failed.get(name, never), self.failed.get(HOST, never), key=lambda failure: failure[1])

    def _try(self, name: str) -> str | None:
        with self.turn:
            why, again = self._failure(name)
            if self._current(name):  # another request was first
                return self.asked[name][1]
            if self.clock() < again:
                return why
            self._forget_failures()
            try:
                self._download(name)
            except (OSError, ValueError, HTTPException) as e:
                why = f"HTTP {e.code}" if isinstance(e, HTTPError) else str(e)
                if why == "HTTP 404" and name.endswith("_git.json"):  # normal for a project without repositories
                    self.asked[name] = (self.clock(), why)
                    return why
                print(f"{METRICS}{name}: {why}", file=sys.stderr)
                busy = self.access.ready.get(HOST, 0.0) - self.access.clock()  # as long as the host asked for
                one_file = isinstance(e, (HTTPError, ValueError))
                self.failed[name if one_file else HOST] = (why, self.clock() + max(RETRY, busy))
                return why
            self.failed.pop(HOST, None)
            self.failed.pop(name, None)
            self.asked[name] = (self.clock(), None)
            return None

    def _forget_failures(self) -> None:
        """Access gives up on a host for one run of a collector, but this server can run for days.
        It still waits as long as the host asked."""
        self.access.away.pop(HOST, None)
        if isinstance(self.access.robots.get(HOST), str):  # robots.txt could not be read
            del self.access.robots[HOST]

    def _download(self, name: str) -> None:
        path = self.folder / name
        headers = {}
        if path.exists():
            headers["If-Modified-Since"] = formatdate(path.stat().st_mtime, usegmt=True)
        try:
            answer = self.access.open(METRICS + name, headers)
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


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, root: Path, metrics: Metrics, **kwargs):
        self.root, self.metrics = root, metrics
        self.old = None  # for a metrics file: why its copy is an old one, or ""
        super().__init__(*args, directory=str(TOP), **kwargs)

    def inside(self, path) -> tuple[str, ...]:
        """The parts of a path below the packet's top folder, without any ".."."""
        return Path(super().translate_path(path)).relative_to(TOP).parts

    def translate_path(self, path):
        inside = self.inside(path)
        return str(self.root.joinpath(*inside[1:]) if inside[:1] == ("cache",) else TOP.joinpath(*inside))

    def is_ours(self, folder: str) -> bool:
        """Whether a request comes from our own pages, or from a person who opens one of them."""
        # A website can give its own name the address of this computer. Its requests then have that name.
        if (self.headers.get("Host") or "").split(":")[0].lower() not in HOSTS:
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
    server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, root=folder.parent, metrics=metrics))
    server.daemon_threads = True
    print(
        f"Open http://localhost:{server.server_port}/packet/ and press Ctrl+C here to stop.\n"
        f"Collected data: {folder.parent}",
        flush=True,
    )
    threading.Thread(target=lambda: [metrics.refresh(name) for name in FIRST], daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
