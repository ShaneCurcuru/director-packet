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
import json
import os
import signal
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from email.message import Message
from functools import partial
from http.server import BaseHTTPRequestHandler
from itertools import pairwise
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve as S
from asf_access import Access, Answer

DATE = "Mon, 28 Dec 2026 10:00:00 GMT"


class Local(unittest.TestCase):
    """A server on this computer, with a made-up projects.apache.org."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "elsewhere"
        self.files = {"foo.json": b'{"a": 1}', "_cache/committees.json": b"[]"}
        self.asked, self.waits, self.problem, self.now = [], [], None, 0.0

        def send(url, headers, timeout):
            if self.slow and "robots" not in url:
                self.slow.wait(10)
            self.asked.append((url.removeprefix(S.METRICS), headers))
            name = self.asked[-1][0]
            if self.problem and ("robots" not in url or self.offline):
                raise self.problem
            if name not in self.files or headers.get("If-Modified-Since") == DATE:
                raise HTTPError(url, 304 if name in self.files else 404, "", Message(), io.BytesIO())
            return Answer(url, 200, {"last-modified": DATE}, self.files[name])

        self.send, self.offline, self.slow = send, False, None
        self.start()

    def start(self):
        access = Access("asf-test", send=self.send, clock=lambda: self.now, sleep=self.waits.append, shared=None)
        metrics = S.Metrics(self.root / "metrics", access, clock=lambda: self.now)
        self.refresh = S.Refresh(self.root, ("--respect-disallow",), top=self.root.parent)
        handler = partial(S.Handler, root=self.root, metrics=metrics, refresh=self.refresh)
        server = S.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(self.refresh.stop)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"

    def get(self, path, timeout=20, **headers):
        request = urllib.request.Request(self.base + path, headers={k.replace("_", "-"): v for k, v in headers.items()})
        with contextlib.redirect_stderr(io.StringIO()):
            return urllib.request.urlopen(request, timeout=timeout)

    def code(self, path, **headers):
        with self.assertRaises(HTTPError) as e:
            self.get(path, **headers)
        return e.exception.code


class Serve(Local):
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

    def test_a_server_that_runs_for_days_asks_again(self):
        self.get("/cache/metrics/foo.json")
        self.files["foo.json"] = b'{"a": 2}'
        self.now = S.CURRENT - 1
        self.assertEqual(self.get("/cache/metrics/foo.json").read(), b'{"a": 1}')
        self.now = S.CURRENT + 1
        with mock.patch(f"{__name__}.DATE", "Wed, 30 Dec 2026 10:00:00 GMT"):
            self.assertEqual(self.get("/cache/metrics/foo.json").read(), b'{"a": 2}')

    def test_a_failure_that_is_over_does_not_mark_a_later_copy(self):
        self.files["foo.json"] = b"<html>"
        self.assertEqual(self.code("/cache/metrics/foo.json"), 502)
        self.files["foo.json"], self.now = b'{"a": 1}', S.RETRY + 1
        self.get("/cache/metrics/foo.json")
        self.now += S.CURRENT + 1
        self.assertEqual(self.get("/cache/metrics/foo.json").headers["X-Not-Refreshed"], "")

    def test_a_failure_keeps_the_old_copy(self):
        self.get("/cache/metrics/foo.json")
        self.start()
        self.problem = OSError("no route")
        self.assertEqual(self.get("/cache/metrics/foo.json").read(), b'{"a": 1}')
        self.assertEqual(self.code("/cache/metrics/new.json"), 502)

    def test_an_old_copy_is_marked_until_a_new_one_arrives(self):
        self.assertEqual(self.get("/cache/metrics/foo.json").headers["X-Not-Refreshed"], "")
        self.start()
        self.problem = OSError("no route \u2013 at all\r\nX-Bad: 1")
        r = self.get("/cache/metrics/foo.json", If_Modified_Since="Mon, 28 Dec 2020 10:00:00 GMT")
        self.assertEqual((r.headers["X-Not-Refreshed"], r.headers["X-Bad"]), ("no route   at all  X-Bad: 1", None))
        self.problem, self.now = None, S.RETRY + 1
        self.wait_for_a_new_copy("/cache/metrics/foo.json")
        # The browser asks whether its own copy is still good, and must not keep the old mark.
        with self.assertRaises(HTTPError) as e:
            self.get("/cache/metrics/foo.json", If_Modified_Since=DATE)
        self.assertEqual((e.exception.code, e.exception.headers["X-Not-Refreshed"]), (304, ""))
        self.assertIsNone(self.get("/packet/index.html").headers["X-Not-Refreshed"])

    def wait_for_a_new_copy(self, path):
        """A page gets the old copy at once, and a later one gets the new copy."""
        end = time.monotonic() + 10
        while self.get(path).headers["X-Not-Refreshed"] and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(self.get(path).headers["X-Not-Refreshed"], "")

    def test_one_failure_of_the_host_counts_for_all_files(self):
        names = ["foo.json", "_cache/committees.json"]
        for name in names:
            self.get(f"/cache/metrics/{name}")
        self.start()
        self.problem = OSError("no route")
        self.asked.clear()
        for name in [*names, *names]:
            self.assertEqual(self.get(f"/cache/metrics/{name}").headers["X-Not-Refreshed"], "no route")
        self.assertEqual([a for a, _ in self.asked if "robots" not in a], ["foo.json"])

    def test_a_page_does_not_wait_for_a_second_try(self):
        self.get("/cache/metrics/foo.json")
        self.start()
        self.problem = OSError("no route")
        self.get("/cache/metrics/foo.json")
        self.problem, self.now, self.slow = None, S.RETRY + 1, threading.Event()
        self.addCleanup(self.slow.set)
        for _ in range(2):
            self.assertEqual(self.get("/cache/metrics/foo.json", timeout=5).headers["X-Not-Refreshed"], "no route")
        self.slow.set()
        self.wait_for_a_new_copy("/cache/metrics/foo.json")

    def test_one_broken_file_does_not_hold_up_the_others(self):
        self.files["foo.json"] = b"<html>"
        self.assertEqual(self.code("/cache/metrics/foo.json"), 502)
        self.assertEqual(self.get("/cache/metrics/_cache/committees.json").status, 200)

    def test_a_shared_file_that_was_missing_is_asked_for_again(self):
        committees = self.files.pop("_cache/committees.json")
        self.assertEqual(self.code("/cache/metrics/_cache/committees.json"), 404)
        self.files["_cache/committees.json"], self.now = committees, S.RETRY + 1
        self.assertEqual(self.get("/cache/metrics/_cache/committees.json").status, 200)

    def test_a_failed_download_is_tried_again_after_a_while(self):
        self.problem, self.offline = OSError("no route"), True
        self.assertEqual(self.code("/cache/metrics/foo.json"), 502)
        self.problem = None
        self.asked.clear()
        self.now = S.RETRY - 1
        self.assertEqual(self.code("/cache/metrics/foo.json"), 502)
        self.assertEqual(self.asked, [])
        self.now = S.RETRY + 1
        self.assertEqual(self.get("/cache/metrics/foo.json").read(), b'{"a": 1}')
        # robots.txt could not be read before, so it comes first.
        self.assertEqual([a for a, _ in self.asked], ["https://projects.apache.org/robots.txt", "foo.json"])

    def test_a_missing_file_is_not_asked_for_again(self):
        self.assertEqual(self.code("/cache/metrics/bar_git.json"), 404)
        self.asked.clear()
        self.now = 100 * S.RETRY
        self.assertEqual(self.code("/cache/metrics/bar_git.json"), 404)
        self.assertEqual(self.asked, [])

    def test_a_busy_host_is_left_alone_for_as_long_as_it_asks(self):
        busy = Message()
        busy["Retry-After"] = "3000"
        self.problem = HTTPError(S.METRICS, 503, "", busy, io.BytesIO())
        self.assertEqual(self.code("/cache/metrics/foo.json"), 502)
        self.problem = None
        self.asked.clear()
        for self.now in (S.RETRY + 1, 3599):
            self.assertEqual(self.code("/cache/metrics/foo.json"), 502)
        self.assertEqual(self.code("/cache/metrics/_cache/committees.json"), 502)
        self.assertEqual(self.asked, [])
        self.now = 3601
        self.assertEqual(self.get("/cache/metrics/foo.json").status, 200)

    def test_only_known_names_are_passed_on(self):
        for path in ("/cache/metrics/x.html", "/cache/metrics/_cache/other.json", "/cache/metrics/a/b.json"):
            self.assertEqual(self.code(path), 404)
        self.assertEqual(self.asked, [])


class Ahead(Local):
    """Files that the server asks for before a page needs them."""

    def setUp(self):
        super().setUp()
        quarter = ["January", "April", "July", "October"]
        committees = {
            "samza": quarter,
            "age": ["Next month: missing in December", "February"],
            "kafka": ["February"],
            "tooling": ["Every month"],  # not in the metrics
        }
        info = {
            "nextBoardMeetings": {"Next": {"iso8601": "2027-01-20T22:00:00Z"}},
            "committees": {i: {"report": r} for i, r in committees.items()},
        }
        self.files = {
            "_cache/committees.json": json.dumps([{"id": i} for i in ("age", "kafka", "samza")]).encode(),
            "_cache/releases.json": b"{}",
            S.COMMITTEE_INFO: json.dumps(info).encode(),
            **{name: b"{}" for name in ("samza.json", "samza_git.json", "age.json", "kafka.json")},
        }
        self.metrics = self.new_metrics()

    def new_metrics(self, during=lambda: None):
        def sleep(seconds):
            during()
            self.now += seconds

        access = Access("asf-test", send=self.send, clock=lambda: self.now, sleep=sleep, shared=None)
        return S.Metrics(self.root / "metrics", access, clock=lambda: self.now, sleep=sleep)

    def names(self):
        return [name for name, _ in self.asked if "robots" not in name]

    def test_the_projects_due_at_the_next_meeting(self):
        self.metrics.load_ahead()
        due = ["age.json", "age_git.json", "samza.json", "samza_git.json"]
        self.assertEqual(self.names(), [*S.FIRST[:2], S.COMMITTEE_INFO, *due])
        self.assertTrue((self.root / "metrics/committee-info.json").exists())
        self.asked.clear()
        for name in due:
            self.metrics.refresh(name)
        self.assertEqual(self.asked, [])

    def test_the_waits_stay(self):
        times, send = [], self.send

        def timed(url, *args):
            if url.startswith(S.METRICS):
                times.append(self.now)
            return send(url, *args)

        self.send = timed
        self.new_metrics().load_ahead()
        self.assertEqual(len(times), 6)
        self.assertGreaterEqual(min(b - a for a, b in pairwise(times)), 2.39)

    def test_a_page_goes_first(self):
        def during():
            if self.names()[-1:] == ["age.json"] and not any(self.metrics.pages.values()):
                self.metrics.refresh("kafka.json")

        self.metrics = self.new_metrics(during)
        self.metrics.load_ahead()
        self.assertEqual(self.names()[3:6], ["age.json", "kafka.json", "age_git.json"])

    def test_nothing_is_asked_for_while_a_page_waits(self):
        self.metrics.load_ahead()
        self.asked.clear()
        seen, host = [], "projects.apache.org"
        self.metrics.pages[host] = 1

        def sleep(seconds):
            seen.append(self.names())
            self.now += seconds
            self.metrics.pages[host] = int(len(seen) < 50)

        self.now += S.CURRENT
        self.metrics.sleep = sleep
        self.metrics._quietly("samza.json")
        self.assertEqual((seen, self.names()), ([[]] * 50, ["samza.json"]))

    def test_without_the_list_of_who_is_due_nothing_else_is_loaded(self):
        for answer in (None, b"[]", b'{"nextBoardMeetings": {}}'):
            self.files.pop(S.COMMITTEE_INFO, None)
            if answer:
                self.files[S.COMMITTEE_INFO] = answer
            self.asked.clear()
            self.now += S.CURRENT
            with contextlib.redirect_stderr(io.StringIO()) as said:
                self.new_metrics().load_ahead()
            self.assertEqual(self.names(), [*S.FIRST[:2], S.COMMITTEE_INFO], answer)
            self.assertIn("not loaded ahead", said.getvalue())

    def test_a_host_that_does_not_answer_is_left_alone(self):
        self.metrics.load_ahead()
        self.metrics, self.problem, start = self.new_metrics(), OSError("no route"), self.now
        self.asked.clear()
        with contextlib.redirect_stderr(io.StringIO()):
            self.metrics.load_ahead()
        # Again after a pause, some times. Whimsy only once, because there is a copy of its file.
        asked = self.names()
        self.assertEqual((asked.count(S.COMMITTEE_INFO), len(asked)), (1, S.TRIES + 1))
        self.assertGreaterEqual(self.now - start, (S.TRIES - 1) * S.RETRY)

    def test_loading_goes_on_after_a_failure(self):
        send = self.send

        def once(url, *args):
            if url.endswith("/age.json") and self.now < 100:
                raise OSError("timed out")
            return send(url, *args)

        self.send = once
        with contextlib.redirect_stderr(io.StringIO()):
            self.new_metrics().load_ahead()
        self.assertEqual(self.names()[3:], ["age.json", "age_git.json", "samza.json", "samza_git.json"])

    def test_trouble_at_whimsy_does_not_hold_up_the_metrics(self):
        with self.metrics.turns["whimsy.apache.org"]:
            page = threading.Thread(target=self.metrics.refresh, args=("samza.json",), daemon=True)
            page.start()
            page.join(10)
            self.assertFalse(page.is_alive())
        self.problem = OSError("no route")
        with contextlib.redirect_stderr(io.StringIO()):
            self.metrics.refresh(S.INFO)
        self.problem = None
        self.assertIsNone(self.metrics.refresh("age.json"))

    def test_a_server_in_use_the_next_day_loads_them_again(self):
        self.metrics.refresh(S.FIRST[0])
        with mock.patch.object(self.metrics, "start_ahead", wraps=self.metrics.start_ahead) as load:
            self.metrics.load_ahead = lambda: None
            self.now += S.CURRENT + 1
            self.metrics.refresh(S.FIRST[0])
            self.assertEqual(load.call_count, 0)  # only main() starts it
            self.metrics.start_ahead()
            self.metrics.refresh(S.FIRST[0])
            self.now += S.CURRENT + 1
            for _ in range(2):
                self.metrics.refresh(S.FIRST[0])
            self.assertEqual(load.call_count, 2)

    def test_a_request_ends_before_the_server_does(self):
        self.slow = threading.Event()
        page = threading.Thread(target=self.metrics.refresh, args=("samza.json",))
        page.start()
        while not self.metrics.turns["projects.apache.org"].locked():
            time.sleep(0.01)
        threading.Timer(0.2, self.slow.set).start()
        self.metrics.stop()
        self.assertEqual(self.names(), ["samza.json"])
        self.assertGreater(self.metrics.access.ready["projects.apache.org"], 0)


# Stands in for a collector: writes down its options, and ends when the test says so.
COLLECTOR = """
import json, pathlib, sys, time
here = pathlib.Path(__file__).parent
(here / "options").write_text(json.dumps(sys.argv[1:]))
try:
    while not (here / "end").exists():
        time.sleep(0.01)
except KeyboardInterrupt:
    (here / "interrupted").touch()
why = (here / "end").read_text() if (here / "end").exists() else ""
print("1 projects, 1 failed")
sys.exit(f"  samza: first\\n{why}\\n" if why else 0)
"""


class Buttons(Local):
    """What a Refresh button can start, and who can press it."""

    def setUp(self):
        super().setUp()
        # main() does this too. The tests can run in the background, where SIGINT is ignored.
        self.addCleanup(signal.signal, signal.SIGINT, signal.signal(signal.SIGINT, signal.default_int_handler))
        self.top = self.root.parent
        for module, script in S.REFRESHED.items():
            (self.top / module).mkdir()
            (self.top / module / script).write_text(COLLECTOR)
        (self.root / "metrics/_cache").mkdir(parents=True)
        committees = [{"id": i} for i in ("samza", "kafka", "--rebuild", "../x")]
        (self.root / "metrics/_cache/committees.json").write_text(json.dumps(committees))

    def post(self, path, **headers):
        """The answer to a press of a button, by default from our own page. None leaves a header out."""
        sent = {"Origin": self.base, "Sec_Fetch_Site": "same-origin", **headers}
        sent = {k.replace("_", "-"): v for k, v in sent.items() if v}
        request = urllib.request.Request(self.base + path, method="POST", headers=sent)
        try:
            with contextlib.redirect_stderr(io.StringIO()), urllib.request.urlopen(request, timeout=20) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read()) if e.code == 409 else {}

    def status(self):
        return json.loads(self.get("/refresh/", Sec_Fetch_Site="same-origin").read())

    def end(self, module, why=""):
        (self.top / module / "end").write_text(why)
        end = time.monotonic() + 10
        while self.status()["running"] and time.monotonic() < end:
            time.sleep(0.01)
        return self.status()

    def started(self, module):
        """The options that a collector got, once it runs."""
        file, end = self.top / module / "options", time.monotonic() + 10
        while not (file.exists() and file.read_text()) and time.monotonic() < end:
            time.sleep(0.01)
        return json.loads(file.read_text())

    def test_each_button_starts_its_collector_for_one_project(self):
        for module in S.REFRESHED:
            code, state = self.post(f"/refresh/{module}/samza")
            self.assertEqual((code, state["running"]["module"], state["running"]["project"]), (202, module, "samza"))
            options = ["--project=samza", f"--cache-dir={self.root}", "--respect-disallow"]
            self.assertEqual(self.started(module), options)
            last = {"started": state["running"]["started"], "why": None}
            state = self.end(module)
            self.assertEqual((state["running"], state["ended"][f"{module}/samza"]), (None, last))

    def test_the_collectors_exist_and_take_these_options(self):
        for module, script in S.REFRESHED.items():
            code = (S.TOP / module / script).read_text()
            for option in ('"--project"', "add_cache_option(ap)", "add_robots_option(ap)"):
                self.assertIn(option, code, script)

    def test_other_websites_cannot_start_anything(self):
        path, evil = "/refresh/list-activity/samza", "https://evil.example"
        port = self.base.rsplit(":", 1)[1]
        for headers in (
            {"Origin": evil, "Sec_Fetch_Site": "cross-site", "Sec_Fetch_Dest": "document"},  # a form
            {"Origin": evil, "Sec_Fetch_Site": None},
            {"Origin": "null", "Sec_Fetch_Site": None},
            {"Origin": None, "Sec_Fetch_Site": None},
            {"Origin": None},
            {"Origin": "http://localhost:3000", "Sec_Fetch_Site": "same-site"},
            {"Origin": f"http://evil.example:{port}", "Host": f"evil.example:{port}"},  # its name leads here
            {"Sec_Fetch_Site": "none"},
            {"Sec_Fetch_Site": "same-site"},
        ):
            self.assertEqual(self.post(path, **headers)[0], 403, headers)
        self.assertEqual(self.code("/refresh/", Sec_Fetch_Site="cross-site", Sec_Fetch_Dest="document"), 403)
        self.assertEqual(self.status()["running"], None)
        self.assertEqual(self.code(path), 404)  # a link does not start it either

    def test_a_browser_that_sends_only_the_origin_can_start_it(self):
        self.assertEqual(self.post("/refresh/list-activity/samza", Sec_Fetch_Site=None)[0], 202)

    def test_only_the_four_collectors_and_known_projects(self):
        for path in (
            "/refresh/site-links/samza",
            "/refresh/packet/samza",
            "/refresh/list-activity/other",
            "/refresh/list-activity/--rebuild",
            "/refresh/list-activity/../x",
            "/refresh/list-activity/samza/x",
            "/refresh/list-activity/",
            "/refresh/",
            "/packet/list-activity/samza",
        ):
            self.assertEqual(self.post(path)[0], 404, path)
        (self.root / "metrics/_cache/committees.json").write_text("not ready")
        self.assertEqual(self.post("/refresh/list-activity/samza")[0], 404)
        self.assertIsNone(self.status()["running"])

    def test_one_run_at_a_time(self):
        self.post("/refresh/list-activity/samza")
        for path in ("/refresh/list-activity/samza", "/refresh/release-checks/kafka"):
            code, state = self.post(path)
            self.assertEqual((code, state["running"]["module"]), (409, "list-activity"))
        self.end("list-activity")
        self.assertEqual(self.post("/refresh/release-checks/kafka")[0], 202)

    def test_many_clicks_at_once_start_one_run(self):
        slow, popen = threading.Event(), S.subprocess.Popen

        def start(*args, **kwargs):
            slow.wait(0.2)  # time for the other clicks
            return popen(*args, **kwargs)

        with mock.patch.object(S.subprocess, "Popen", side_effect=start) as started:
            clicks = [threading.Thread(target=self.refresh.start, args=("list-activity", "samza")) for _ in range(5)]
            for c in clicks:
                c.start()
            for c in clicks:
                c.join()
        self.assertEqual(started.call_count, 1)

    def test_the_reason_of_a_failure_is_kept(self):
        self.post("/refresh/list-activity/samza")
        self.assertEqual(self.end("list-activity", "no route")["ended"]["list-activity/samza"]["why"], "no route")

    def test_the_console_says_what_was_refreshed(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            for why in ("", "no route"):
                self.post("/refresh/list-activity/samza")
                self.end("list-activity", why)
                (self.top / "list-activity/end").unlink()
        end, lines = time.monotonic() + 10, []
        while len(lines) < 4 and time.monotonic() < end:
            lines = [line.partition(" ")[2] for line in out.getvalue().splitlines()]
        start, of = "Refreshing list-activity for samza", ": list-activity for samza"
        self.assertEqual(lines, [start, f"Done{of}", start, f"Not complete{of}"])

    def test_a_run_ends_with_the_server(self):
        self.post("/refresh/list-activity/samza")
        self.started("list-activity")
        self.refresh.stop()
        self.assertIsNotNone(self.refresh.process and self.refresh.process.returncode)
        self.assertTrue((self.top / "list-activity/interrupted").exists())  # so it could note its waits
        self.refresh.stop()


class Queue(unittest.TestCase):
    def test_many_requests_at_once_can_wait(self):
        with S.ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:  # it accepts nothing yet
            for _ in range(30):
                waiting = socket.create_connection(("127.0.0.1", server.server_port), timeout=2)
                self.addCleanup(waiting.close)


class Start(unittest.TestCase):
    def setUp(self):
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            if hasattr(signal, name):
                self.addCleanup(signal.signal, getattr(signal, name), signal.getsignal(getattr(signal, name)))

    def test_only_this_computer_can_reach_the_server(self):
        server = mock.MagicMock()
        server.return_value.serve_forever.side_effect = KeyboardInterrupt
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(S, "ThreadingHTTPServer", server),
            mock.patch.object(S, "Metrics") as metrics,  # no network
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(S.main(["--port", "8123", "--cache-dir", folder]), 0)
        self.assertEqual(server.call_args.args[0], ("127.0.0.1", 8123))
        metrics.return_value.start_ahead.assert_called_once_with()
        metrics.return_value.stop.assert_called_once_with()

    def test_every_way_to_stop_the_server_ends_a_run(self):
        names = [n for n in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, n)]
        for name in names:

            def told_to_stop(name=name):
                os.kill(os.getpid(), getattr(signal, name))
                time.sleep(5)

            server = mock.MagicMock()
            server.return_value.serve_forever.side_effect = told_to_stop
            with (
                tempfile.TemporaryDirectory() as folder,
                mock.patch.object(S, "ThreadingHTTPServer", server),
                mock.patch.object(S, "Metrics"),
                mock.patch.object(S, "Refresh") as refresh,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(S.main(["--cache-dir", folder]), 0, name)
            refresh.return_value.stop.assert_called_once_with()

    def test_a_server_in_the_background_can_still_interrupt_a_run(self):
        """A script starts it with SIGINT ignored, and every collector would inherit that."""
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        seen = []

        def serve():
            seen.append(signal.getsignal(signal.SIGINT))
            raise KeyboardInterrupt

        server = mock.MagicMock()
        server.return_value.serve_forever.side_effect = serve
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(S, "ThreadingHTTPServer", server),
            mock.patch.object(S, "Metrics"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            S.main(["--cache-dir", folder])
        self.assertEqual(seen, [signal.default_int_handler])


if __name__ == "__main__":
    unittest.main()
