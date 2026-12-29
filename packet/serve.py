#!/usr/bin/env -S uv run --script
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
    /cache/metrics/. It asks for each file once every time it is started.

Only this computer can reach the pages. Standard library only.
"""

import argparse
import json
import os
import re
import sys
import threading
from email.utils import formatdate, parsedate_to_datetime
from functools import partial
from http.client import HTTPException
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

from asf_access import Access, add_robots_option
from cache_folder import TOP, add_cache_option, cache_folder

METRICS = "https://projects.apache.org/metrics/data/"
FILES = re.compile(r"_cache/(?:committees|releases)\.json|[a-z0-9-]+(?:_git)?\.json")
FIRST = ("_cache/committees.json", "_cache/releases.json")  # every page needs these
USER_AGENT = "asf-director-packet/0.1"


class Metrics:
    """Copies of the comdev-metrics files, each asked for once in the life of this object."""

    def __init__(self, folder: Path, access: Access):
        self.folder, self.access = folder, access
        self.asked = {}  # file name -> None, or why there is no new copy
        self.turn = threading.Lock()  # Access takes one request at a time

    def refresh(self, name: str) -> str | None:
        """Bring the copy up to date. Returns why that failed. An older copy then stays in use."""
        with self.turn:
            if name not in self.asked:
                try:
                    self._download(name)
                    self.asked[name] = None
                except (OSError, ValueError, HTTPException) as e:
                    self.asked[name] = f"HTTP {e.code}" if isinstance(e, HTTPError) else str(e)
                    if self.asked[name] != "HTTP 404":  # normal for a project without repositories
                        print(f"{METRICS}{name}: {self.asked[name]}", file=sys.stderr)
            return self.asked[name]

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
        super().__init__(*args, directory=str(TOP), **kwargs)

    def translate_path(self, path):
        inside = Path(super().translate_path(path)).relative_to(TOP).parts  # without any ".."
        return str(self.root.joinpath(*inside[1:]) if inside[:1] == ("cache",) else TOP.joinpath(*inside))

    def send_head(self):
        name = self.path.split("?")[0].split("#")[0].removeprefix("/cache/metrics/")
        if name != self.path and FILES.fullmatch(name):
            why = self.metrics.refresh(name)
            if why and not (self.metrics.folder / name).exists():
                self.send_error(404 if why == "HTTP 404" else 502, re.sub(r"[^ -~]", " ", why)[:200])
                return None
        return super().send_head()

    def list_directory(self, path):
        self.send_error(404)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")  # a reload shows newly collected data
        self.send_header("X-Director-Packet", "1")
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
