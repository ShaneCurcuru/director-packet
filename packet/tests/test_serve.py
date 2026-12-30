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
"""Tests for serve.py. No network."""

import contextlib
import io
import sys
import tempfile
import threading
import unittest
import urllib.request
from email.message import Message
from functools import partial
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve as S
from asf_access import Access, Answer

DATE = "Mon, 28 Dec 2026 10:00:00 GMT"


class Serve(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "elsewhere"
        self.files = {"foo.json": b'{"a": 1}', "_cache/committees.json": b"[]"}
        self.asked, self.waits, self.problem = [], [], None

        def send(url, headers, timeout):
            self.asked.append((url.removeprefix(S.METRICS), headers))
            name = self.asked[-1][0]
            if self.problem and "robots" not in url:
                raise self.problem
            if name not in self.files or headers.get("If-Modified-Since") == DATE:
                raise HTTPError(url, 304 if name in self.files else 404, "", Message(), io.BytesIO())
            return Answer(url, 200, {"last-modified": DATE}, self.files[name])

        self.send = send
        self.start()

    def start(self):
        access = Access("asf-test", send=self.send, sleep=self.waits.append, shared=None)
        server = S.ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(S.Handler, root=self.root, metrics=S.Metrics(self.root / "metrics", access))
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"

    def get(self, path, **headers):
        request = urllib.request.Request(self.base + path, headers={k.replace("_", "-"): v for k, v in headers.items()})
        with contextlib.redirect_stderr(io.StringIO()):
            return urllib.request.urlopen(request)

    def code(self, path, **headers):
        with self.assertRaises(HTTPError) as e:
            self.get(path, **headers)
        return e.exception.code

    def test_pages_and_the_cache_wherever_it_is(self):
        self.assertIn(b"Director packet", self.get("/packet/index.html").read())
        (self.root / "report-history").mkdir(parents=True)
        (self.root / "report-history/foo.json").write_text("{}")
        self.assertEqual(self.get("/cache/report-history/foo.json").read(), b"{}")

    def test_nothing_outside_is_shown(self):
        (self.root.parent / "secret").write_text("x")
        self.root.mkdir()
        for path in (
            "/cache/../secret",
            "/cache/%2e%2e/secret",
            "/../secret",
            "/cache/../../secret",
            "/cache/",
            "/settings/",
        ):
            self.assertEqual(self.code(path), 404, path)

    def test_only_folders_that_the_pages_use_are_shown(self):
        for folder in ("report-history", "photos"):
            (self.root / folder).mkdir(parents=True)
            (self.root / folder / "foo.json").write_text("{}")
        (self.root / "foo.json").write_text("{}")
        for path in ("/packet/", "/questions/questions.js", "/site-links/links.toml", "/cache/report-history/foo.json"):
            self.assertEqual(self.get(path).status, 200, path)
        for path in (
            "/.git/HEAD",
            "/README.md",
            "/packet/../.git/HEAD",
            "/cache/photos/foo.json",
            "/cache/foo.json",
            "/",
        ):
            self.assertEqual(self.code(path), 404, path)

    def test_other_websites_get_no_answer(self):
        page, data = "/packet/index.html", "/cache/metrics/foo.json"
        for host in ("evil.example", "evil.example:8000", "localhost.evil.example", "127.0.0.1.evil.example:8000"):
            self.assertEqual(self.code(page, Host=host), 403, host)
        for site in ("cross-site", "same-site"):
            self.assertEqual(self.code(data, Sec_Fetch_Site=site), 403)
            self.assertEqual(self.code(data, Sec_Fetch_Site=site, Sec_Fetch_Dest="document"), 403)
            self.assertEqual(self.code(page, Sec_Fetch_Site=site, Sec_Fetch_Dest="iframe"), 403)
        self.assertEqual(self.asked, [])

    def test_our_pages_and_links_to_them_get_an_answer(self):
        page, data = "/packet/index.html", "/cache/metrics/foo.json"
        for host in ("localhost:8000", "LOCALHOST", "127.0.0.1:8000"):
            self.assertEqual(self.get(page, Host=host).status, 200, host)
        for site in ("same-origin", "none"):
            self.assertEqual(self.get(data, Sec_Fetch_Site=site).status, 200)
        self.assertEqual(self.get(page, Sec_Fetch_Site="cross-site", Sec_Fetch_Dest="document").status, 200)

    def test_metrics_are_asked_for_once_with_a_wait_and_keep_their_date(self):
        for _ in range(2):
            r = self.get("/cache/metrics/foo.json")
            self.assertEqual((r.read(), r.headers["last-modified"]), (b'{"a": 1}', DATE))
        self.get("/cache/metrics/_cache/committees.json")
        self.assertEqual(self.code("/cache/metrics/bar_git.json"), 404)
        self.assertEqual(
            [a for a, _ in self.asked],
            ["https://projects.apache.org/robots.txt", "foo.json", "_cache/committees.json", "bar_git.json"],
        )
        self.assertEqual(len(self.waits), 3)
        self.assertGreater(min(self.waits), 2.3)

    def test_a_new_start_asks_only_for_what_changed(self):
        self.get("/cache/metrics/foo.json")
        self.start()
        self.assertEqual(self.get("/cache/metrics/foo.json").read(), b'{"a": 1}')
        self.assertEqual(self.asked[-1][1]["If-Modified-Since"], DATE)

    def test_a_failure_keeps_the_old_copy(self):
        self.get("/cache/metrics/foo.json")
        self.start()
        self.problem = OSError("no route")
        self.assertEqual(self.get("/cache/metrics/foo.json").read(), b'{"a": 1}')
        self.assertEqual(self.code("/cache/metrics/new.json"), 502)

    def test_only_known_names_are_passed_on(self):
        for path in ("/cache/metrics/x.html", "/cache/metrics/_cache/other.json", "/cache/metrics/a/b.json"):
            self.assertEqual(self.code(path), 404)
        self.assertEqual(self.asked, [])


class Start(unittest.TestCase):
    def test_only_this_computer_can_reach_the_server(self):
        server = mock.MagicMock()
        server.return_value.serve_forever.side_effect = KeyboardInterrupt
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(S, "ThreadingHTTPServer", server),
            mock.patch.object(S, "Metrics"),  # no network
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(S.main(["--port", "8123", "--cache-dir", folder]), 0)
        self.assertEqual(server.call_args.args[0], ("127.0.0.1", 8123))


if __name__ == "__main__":
    unittest.main()
