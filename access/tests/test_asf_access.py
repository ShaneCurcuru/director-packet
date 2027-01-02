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
import io
import re
import socket
import sys
import tempfile
import threading
import time
import tomllib
import unittest
import urllib.error
import urllib.request
from datetime import UTC, datetime
from email.message import Message
from itertools import pairwise
from pathlib import Path
from unittest import mock

ACCESS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ACCESS))
import asf_access as A
from copy_to_modules import COLLECTORS, FILES, MODULES

# Real files, read on 2026-12-27.
CLOSED = """# Bot operators will need to contact root@apache.org in order to be explicitly allowed.
User-agent: Googlebot
Disallow:
User-agent: Nutch
Disallow:
# Default action: don't allow. Global crawl-delay is set to two seconds.
User-agent: *
Disallow: /
Crawl-delay: 2
"""
WHIMSY = "User-agent: *\nDisallow /board/draft-minutes/\nDisallow /members/\nDisallow /roster/\n"
WWW = "User-agent: *\nDisallow: /websrc\nCrawl-Delay: 4\n"
AGENT = "asf-test/0.1"


def allowed(text, path, agent=AGENT):
    return A.is_allowed(A.parse_robots(text, agent)["rules"], f"https://x.apache.org{path}")


class Robots(unittest.TestCase):
    def test_unlisted_robots_are_shut_out(self):
        self.assertFalse(allowed(CLOSED, "/metrics/data/samza.json"))
        self.assertEqual(A.parse_robots(CLOSED, AGENT)["delay"], 2)

    def test_a_listed_robot_gets_its_own_group(self):
        self.assertTrue(allowed(CLOSED, "/a", "Nutch/1.0"))
        self.assertTrue(allowed(CLOSED + "User-agent: asf-test\nDisallow:\n", "/a"))

    def test_lines_without_a_colon_count(self):
        self.assertTrue(allowed(WHIMSY, "/public/committee-info.json"))
        self.assertFalse(allowed(WHIMSY, "/roster/committee/samza"))

    def test_longest_rule_wins(self):
        text = "User-agent: *\nDisallow: /a\nAllow: /a/b\nDisallow: /*.zip$\n"
        self.assertFalse(allowed(text, "/a/c"))
        self.assertTrue(allowed(text, "/a/b/c"))
        self.assertFalse(allowed(text, "/x/y.zip"))
        self.assertTrue(allowed(text, "/x/y.zip.asc"))
        self.assertTrue(allowed("User-agent: *\nDisallow: /a\nAllow: /a\n", "/a"))

    def test_query_and_escapes(self):
        self.assertFalse(allowed("User-agent: *\nDisallow: /*?list=\n", "/api?list=dev"))
        self.assertFalse(allowed("User-agent: *\nDisallow: /~a\n", "/%7Ea"))

    def test_several_names_share_a_group(self):
        text = "User-agent: other\nUser-agent: ASF-Test\nCrawl-delay: 7\nDisallow: /p\nUser-agent: *\nDisallow: /\n"
        self.assertEqual(A.parse_robots(text, AGENT), {"rules": [(False, "/p")], "delay": 7})

    def test_a_web_page_is_not_a_rule(self):
        self.assertTrue(allowed("<html><p>\nAllow users to\nDisallow nothing\n</p></html>", "/a"))

    def test_retry_after(self):
        now = datetime(2026, 12, 27, 14, 0, tzinfo=UTC)
        self.assertEqual(A.seconds("10"), 10)
        self.assertEqual(A.seconds("Sun, 27 Dec 2026 14:01:00 GMT", now), 60)
        self.assertIsNone(A.seconds("soon"))
        self.assertIsNone(A.seconds(None))


class Server:
    """A fake network with a clock. ``pages`` is {address: body, (code, headers) or a list of those}."""

    def __init__(self, pages):
        self.pages, self.now, self.asked = pages, 1000.0, []

    def send(self, url, headers, timeout):
        self.asked.append((url, self.now))
        page = self.pages.get(url, (404, {}))
        if isinstance(page, list):
            page = page.pop(0)
        if isinstance(page, Exception):
            raise page
        if isinstance(page, tuple):
            m = Message()
            for k, v in page[1].items():
                m[k] = v
            raise urllib.error.HTTPError(url, page[0], "", m, io.BytesIO())
        return A.Answer(url, 200, {}, page.encode())

    def sleep(self, s):
        self.now += s

    def access(self, **more):
        return A.Access(AGENT, send=self.send, clock=lambda: self.now, sleep=self.sleep, **{"shared": None, **more})

    @property
    def urls(self):
        return [u for u, _ in self.asked]

    @property
    def gaps(self):
        return [round(b - a, 3) for (_, a), (_, b) in zip(self.asked, self.asked[1:])]


W, L = "https://www.apache.org", "https://lists.apache.org"


class Requests(unittest.TestCase):
    def test_robots_first_and_once(self):
        s = Server({f"{W}/robots.txt": WWW, f"{W}/a": "a", f"{W}/b": "b"})
        a = s.access()
        self.assertEqual([a.open(f"{W}/a").body, a.open(f"{W}/b").body], [b"a", b"b"])
        self.assertEqual(s.urls, [f"{W}/robots.txt", f"{W}/a", f"{W}/b"])

    def test_waits_20_percent_longer_than_crawl_delay(self):
        s = Server({f"{W}/robots.txt": WWW, f"{W}/a": "a", f"{W}/b": "b"})
        a = s.access()
        a.open(f"{W}/a")
        a.open(f"{W}/b")
        self.assertEqual(s.gaps, [4.8, 4.8])

    def test_no_robots_file_means_no_rules(self):
        s = Server({f"{L}/a": "a"})
        self.assertEqual(s.access().open(f"{L}/a").body, b"a")
        self.assertEqual(s.gaps, [2.4])  # no timer means 2 seconds, and 20% more

    def test_documented_limit(self):
        s = Server({f"{L}/a": "a", f"{L}/b": "b"})
        a = s.access(delays={"lists.apache.org": 7.2})
        a.open(f"{L}/a")
        a.open(f"{L}/b")
        self.assertEqual(s.gaps, [8.64, 8.64])

    def test_excluded_host_gets_no_other_request(self):
        s = Server({f"{W}/robots.txt": CLOSED, f"{W}/a": "a"})
        a = s.access()
        for _ in range(2):
            with self.assertRaisesRegex(A.NotAllowedError, "does not allow asf-test"):
                a.open(f"{W}/a")
        self.assertEqual(s.urls, [f"{W}/robots.txt"])

    def test_a_timer_is_assumed_on_apache_hosts_only(self):
        for host, gap in (
            ("https://foo.apache.org", 2.4),
            ("https://apache.org", 2.4),
            ("https://foo.example", 1),
            ("https://notapache.org", 1),
        ):
            for robots in ("User-agent: *\nDisallow: /x\n", (404, {}), (500, {})):
                s = Server({f"{host}/robots.txt": robots, f"{host}/a.json": "{}", f"{host}/b.json": "{}"})
                a = s.access(respect_disallow=False)
                try:
                    a.open(f"{host}/a.json")
                    a.open(f"{host}/b.json")
                except A.NotAllowedError:
                    self.assertEqual((gap, robots), (1, (500, {})))  # elsewhere, unknown rules mean no
                self.assertEqual(set(s.gaps), set() if len(s.asked) == 1 else {gap}, host)

    def test_a_timer_of_the_host_counts_also_when_it_is_shorter(self):
        s = Server({f"{W}/robots.txt": "User-agent: *\nCrawl-delay: 1\n", f"{W}/a": "a"})
        s.access().open(f"{W}/a")
        self.assertEqual(s.gaps, [1.2])

    def test_a_person_may_read_what_is_disallowed_but_waits(self):
        s = Server({f"{W}/robots.txt": CLOSED, f"{W}/a": "a", f"{W}/b": "b"})
        a = s.access(respect_disallow=False)
        a.open(f"{W}/a")
        a.open(f"{W}/b")
        self.assertEqual((s.urls[0], s.gaps), (f"{W}/robots.txt", [2.4, 2.4]))

    def test_a_person_does_not_change_the_rules_of_other_hosts(self):
        s = Server({"https://foo.example/robots.txt": CLOSED})
        for path in ("a", "a.json", "api/a"):
            with self.assertRaises(A.NotAllowedError):
                s.access(respect_disallow=False).open(f"https://foo.example/{path}")

    def test_a_busy_host_is_left_alone_also_for_a_person(self):
        s = Server({f"{W}/robots.txt": (503, {"Retry-After": "7200"}), f"{W}/a.json": "{}"})
        with self.assertRaisesRegex(A.NotAllowedError, "left alone"):
            s.access(respect_disallow=False).open(f"{W}/a.json")
        self.assertEqual(s.urls, [f"{W}/robots.txt"])

    def test_data_for_programs_is_allowed_but_still_slow(self):
        host = "https://projects.apache.org"
        s = Server(
            {f"{host}/robots.txt": CLOSED, f"{host}/a.json": "{}", f"{host}/b.json": "{}", f"{host}/c.html": "c"}
        )
        a = s.access()
        a.open(f"{host}/a.json")
        a.open(f"{host}/b.json")
        self.assertEqual((s.urls[0], s.gaps), (f"{host}/robots.txt", [2.4, 2.4]))
        for url in (f"{host}/c.html", f"{host}/c.html?x=a.json"):
            with self.assertRaises(A.NotAllowedError):
                a.open(url)
        s = Server({f"{L}/robots.txt": CLOSED, f"{L}/api/stats.lua?list=dev": "{}"})
        self.assertEqual(s.access().json(f"{L}/api/stats.lua?list=dev"), {})
        self.assertFalse(A.is_data("https://foo.apache.org/docs/api/x"))

    def test_unreadable_robots_means_stay_away(self):
        for problem in ((500, {}), (403, {}), OSError("no route")):
            s = Server({f"{W}/robots.txt": problem, f"{W}/a": "a"})
            with self.assertRaisesRegex(A.NotAllowedError, "rules are not known"):
                s.access().open(f"{W}/a")
            self.assertEqual(s.urls, [f"{W}/robots.txt"])

    def test_redirect_to_another_host_reads_its_robots_first(self):
        s = Server({f"{L}/a": (302, {"Location": f"{W}/b"}), f"{W}/robots.txt": CLOSED, f"{W}/b": "b"})
        with self.assertRaises(A.NotAllowedError):
            s.access().open(f"{L}/a")
        self.assertEqual(s.urls, [f"{L}/robots.txt", f"{L}/a", f"{W}/robots.txt"])

    def test_redirect_that_is_allowed(self):
        s = Server({f"{L}/a": (301, {"Location": "/b#part"}), f"{L}/b": "b"})
        self.assertEqual(s.access().open(f"{L}/a").url, f"{L}/b")

    def test_robots_redirect(self):
        s = Server(
            {f"{L}/robots.txt": (301, {"Location": f"{W}/robots.txt"}), f"{W}/robots.txt": CLOSED, f"{L}/a": "a"}
        )
        with self.assertRaises(A.NotAllowedError):
            s.access().open(f"{L}/a")
        s = Server({f"{L}/robots.txt": (302, {"Location": f"{W}/home"}), f"{W}/home": "x"})
        with self.assertRaisesRegex(A.NotAllowedError, "rules are not known"):
            s.access().open(f"{L}/a")
        self.assertNotIn(f"{W}/home", s.urls)

    def test_endless_redirects(self):
        with self.assertRaisesRegex(OSError, "too many"):
            Server({f"{L}/a": (302, {"Location": "/a"})}).access().open(f"{L}/a")

    def test_retry_after_is_20_percent_longer(self):
        s = Server({f"{L}/a": [(429, {"Retry-After": "10"}), "a"]})
        self.assertEqual(s.access().open(f"{L}/a").body, b"a")
        self.assertEqual(s.gaps[-1], 12)

    def test_busy_without_a_time(self):
        s = Server({f"{L}/a": [(503, {}), "a"]})
        s.access().open(f"{L}/a")
        self.assertEqual(s.gaps[-1], A.RETRY_AFTER * 1.2)

    def test_a_busy_host_is_left_alone(self):
        for page in ((429, {"Retry-After": "5"}), (429, {"Retry-After": "7200"})):
            s = Server({f"{L}/a": page})
            a = s.access()
            for _ in range(2):
                with self.assertRaisesRegex(A.NotAllowedError, "left alone"):
                    a.open(f"{L}/a")
            self.assertEqual(s.urls.count(f"{L}/a"), 3 if page[1]["Retry-After"] == "5" else 1)

    def test_other_errors_pass_through(self):
        for code in (304, 404, 500):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                Server({f"{L}/a": (code, {})}).access().open(f"{L}/a")
            self.assertEqual(caught.exception.code, code)

    def test_collectors_share_their_waits(self):
        with tempfile.TemporaryDirectory() as d:
            s = Server({f"{W}/robots.txt": WWW, f"{W}/a": "a"})
            for _ in range(2):
                s.access(shared=Path(d)).open(f"{W}/a")
        self.assertEqual(s.gaps, [4.8, 4.8, 4.8])

    def test_a_long_pause_also_holds_for_the_next_collector(self):
        with tempfile.TemporaryDirectory() as d:
            s = Server({f"{L}/a": [(429, {"Retry-After": "7200"}), "a"]})
            with self.assertRaises(A.NotAllowedError):
                s.access(shared=Path(d)).open(f"{L}/a")
            with self.assertRaisesRegex(A.NotAllowedError, "pause of another 144 minutes"):
                s.access(shared=Path(d)).open(f"{L}/a")
            self.assertEqual(len(s.asked), 2)
            s.now += 7200 * 1.2
            self.assertEqual(s.access(shared=Path(d)).open(f"{L}/a").body, b"a")

    def test_collectors_that_run_at_the_same_time_take_turns(self):
        times = []

        def send(url, headers, timeout):
            start = time.time()
            time.sleep(0.05)
            times.append((start, time.time()))
            return A.Answer(url, 200, {}, b"")

        for name, value in (("DELAY", 0.1), ("APACHE_DELAY", 0.1 / 1.2)):
            self.addCleanup(setattr, A, name, getattr(A, name))
            setattr(A, name, value)
        with tempfile.TemporaryDirectory() as d:
            runs = [
                threading.Thread(target=A.Access(AGENT, send=send, shared=Path(d)).open, args=(f"{L}/a",))
                for _ in range(3)
            ]
            for t in runs:
                t.start()
            for t in runs:
                t.join()
        times.sort()
        self.assertEqual(len(times), 6)
        self.assertGreaterEqual(min(b[0] - a[1] for a, b in pairwise(times)), 0.095)


class Copies(unittest.TestCase):
    def test_every_module_has_the_same_copy(self):
        for file in FILES:
            for module in MODULES:
                self.assertEqual(
                    (ACCESS.parent / module / file).read_bytes(),
                    (ACCESS / file).read_bytes(),
                    f"{module}: run copy_to_modules.py",
                )

    def test_every_collector_starts_with_uv(self):
        """uv reads the block that names the Python version. It must be there once, and well formed."""
        for module in COLLECTORS:
            text = (ACCESS.parent / module / f"{module.replace('-', '_')}.py").read_text(encoding="utf-8")
            blocks = re.findall(r"(?m)^# /// (?P<type>[a-zA-Z0-9-]+)$\s(?P<content>(^#(| .*)$\s)+)^# ///$", text)
            self.assertEqual(text.count("# /// script"), 1, module)
            self.assertEqual(len(blocks), 1, module)
            tomllib.loads("".join(line[2:] for line in blocks[0][1].splitlines(keepends=True)))

    def test_nothing_else_opens_addresses(self):
        for module in MODULES:
            for path in (ACCESS.parent / module).glob("*.py"):
                if path.name in FILES:
                    continue
                text = path.read_text(encoding="utf-8")
                opened = re.findall(r"urlopen\([^)]*", text)
                # GitHub's API, with its own sign-in, is the only other way out.
                self.assertTrue(all("GRAPHQL" in call for call in opened), f"{path}: {opened}")
                if path.name == "release_checks.py":
                    # One list of all files, at most once a day: the release catalog lacks some releases.
                    text = text.replace("https://downloads.apache.org/zzz/find-ls2.txt.gz", "", 1)
                self.assertNotRegex(text, r"https?://(?:dist|downloads|archive)\.apache\.org", path)


class RealRequests(unittest.TestCase):
    """_send() against a server on this computer."""

    def ask(self, answer: bytes):
        with socket.create_server(("127.0.0.1", 0)) as server:

            def serve():
                with server.accept()[0] as peer:
                    peer.recv(65536)
                    peer.sendall(answer)

            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            direct = urllib.request.build_opener(urllib.request.ProxyHandler({}), A._NoRedirect)
            try:
                with mock.patch.object(A, "_opener", direct):
                    return A._send(f"http://127.0.0.1:{server.getsockname()[1]}/a.json", {}, 10)
            finally:
                thread.join(10)

    def test_a_whole_answer(self):
        self.assertEqual(self.ask(b"HTTP/1.0 200 OK\r\nContent-Length: 2\r\n\r\n{}").body, b"{}")

    def test_a_broken_answer_is_an_ordinary_failure(self):
        for answer in (
            b"HTTP/1.0 200 OK\r\nContent-Length: 100\r\n\r\n{",
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nff\r\n{",
            b"not a web server\r\n",
        ):
            with self.subTest(answer=answer), self.assertRaisesRegex(OSError, "cut off or broken"):
                self.ask(answer)


if __name__ == "__main__":
    unittest.main()
