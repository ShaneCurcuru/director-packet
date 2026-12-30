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
"""Tests for site_links.py. No network: pages and scans are written out here."""

import io
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from datetime import date
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import site_links as s
from asf_access import Answer

TODAY = date(2026, 12, 26)
GOOD = {
    "uri": "https://good.apache.org/",
    "errors": [],
    "nonpmc": False,
    "foundation": "The Apache Software Foundation",
    "license": "https://www.apache.org/licenses/",
    "sponsorship": "https://www.apache.org/foundation/sponsorship.html",
    "thanks": "http://www.apache.org/foundation/thanks.html",
    "security": "https://good.apache.org/security_report.html",
    "privacy": "https://www.apache.org/foundation/policies/privacy.html",
    "events": "https://www.apachecon.com/event-images/snippet.js",
}
FILLER = "".join(f'<a href="/p{i}">Page {i}</a>' for i in range(20))


def site(**changes):
    return {**GOOD, **changes}


def states(links):
    return {x["id"]: x["state"] for x in links}


class Targets(unittest.TestCase):
    def ok(self, link_id, href, home="https://good.apache.org/"):
        return s.goes_to_expected(s.policy_link(link_id), href, home)

    def test_accepts_http_https_and_no_www(self):
        for href in (
            "https://www.apache.org/licenses/",
            "http://www.apache.org/licenses",
            "https://apache.org/licenses/",
        ):
            self.assertTrue(self.ok("license", href), href)

    def test_license_text_page_is_not_the_licenses_page(self):
        self.assertFalse(self.ok("license", "https://www.apache.org/licenses/LICENSE-2.0"))

    def test_lookalike_host_is_refused(self):
        self.assertFalse(self.ok("license", "https://notapache.org/licenses/"))
        self.assertFalse(self.ok("security", "https://evilapache.org/security/"))

    def test_security_may_be_the_projects_own_page(self):
        self.assertTrue(self.ok("security", "https://good.apache.org/security_report.html"))
        self.assertTrue(self.ok("security", "https://good-lang.org/security.html", "https://good-lang.org/"))

    def test_security_page_on_a_domain_the_policy_approves(self):
        self.assertTrue(self.ok("security", "https://groovy-lang.org/security.html", "https://groovy.apache.org/"))

    def test_security_pdf_elsewhere_is_refused(self):
        self.assertFalse(
            self.ok("security", "http://specs.xmlsoap.org/ws/2005/07/securitypolicy/ws-securitypolicy.pdf")
        )

    def test_both_privacy_addresses_count(self):
        self.assertTrue(self.ok("privacy", "https://privacy.apache.org/policies/privacy-policy-public.html"))
        self.assertTrue(self.ok("privacy", "https://apache.org/foundation/policies/privacy.html"))
        self.assertFalse(self.ok("privacy", "https://good.apache.org/privacy-policy.html"))

    def test_sponsors_page_is_thanks_and_not_sponsorship(self):
        self.assertTrue(self.ok("thanks", "https://www.apache.org/foundation/sponsors"))
        self.assertFalse(self.ok("sponsorship", "https://www.apache.org/foundation/sponsors"))
        self.assertFalse(self.ok("thanks", "https://www.apache.org/foundation/sponsorship.html"))


class Policy(unittest.TestCase):
    def test_required_and_recommended(self):
        self.assertEqual(
            [x["id"] for x in s.policy() if x["required"]],
            ["foundation", "license", "sponsorship", "thanks", "security", "privacy"],
        )
        self.assertEqual([x["id"] for x in s.policy() if not x["required"]], ["events"])


class Judging(unittest.TestCase):
    def test_a_complete_scan_needs_no_second_look(self):
        links = s.judge(GOOD, None)
        self.assertEqual(set(states(links).values()), {"found"})
        self.assertFalse(s.needs_look(GOOD))

    def test_a_missing_recommended_link_gets_a_second_look_too(self):
        self.assertTrue(s.needs_look(site(events=None)))

    def test_foundation_holds_text_so_even_blank_text_is_a_link(self):
        self.assertEqual(states(s.judge(site(foundation=""), None))["foundation"], "found")

    def test_null_without_a_second_look_is_unknown_never_not_found(self):
        self.assertEqual(states(s.judge(site(license=None), None))["license"], "unknown")

    def test_null_and_absent_from_the_homepage_is_not_found(self):
        page = {"url": "https://good.apache.org/", "links": s.read_links(FILLER, "https://good.apache.org/")}
        self.assertEqual(states(s.judge(site(license=None), page))["license"], "not_found")

    def test_a_link_to_the_license_text_goes_elsewhere_but_is_there(self):  # as on Airavata
        for text in ("License", "Apache License 2.0", "Apache License, Version 2.0", "The Apache Software License"):
            html = FILLER + f'<a href="https://www.apache.org/licenses/LICENSE-2.0">{text}</a>'
            page = {"url": "https://good.apache.org/", "links": s.read_links(html, "https://good.apache.org/")}
            self.assertEqual(states(s.judge(site(license=None), page))["license"], "other", text)

    def test_unusual_link_text_is_found_by_address(self):
        # Whimsy misses this one: SkyWalking writes "License www.apache.org".
        html = FILLER + '<a href="http://www.apache.org/licenses/">License <i>www.apache.org</i></a>'
        page = {"url": "https://good.apache.org/", "links": s.read_links(html, "https://good.apache.org/")}
        link = next(x for x in s.judge(site(license=None), page) if x["id"] == "license")
        self.assertEqual(
            (link["state"], link["href"], link["seen_by"]), ("found", "http://www.apache.org/licenses/", "homepage")
        )

    def test_page_built_by_a_script_is_unknown(self):
        page = {
            "url": "https://good.apache.org/",
            "links": s.read_links('<a href="/">Home</a><div id="app"></div>', "https://good.apache.org/"),
        }
        self.assertEqual(states(s.judge(site(license=None), page))["license"], "unknown")

    def test_a_rendered_page_can_be_short_and_still_count(self):
        page = {"url": "https://good.apache.org/", "rendered": True, "links": [["Home", "https://good.apache.org/"]]}
        self.assertEqual(states(s.judge(site(license=None), page))["license"], "not_found")

    def test_named_link_to_another_page_is_other(self):
        link = next(x for x in s.judge(site(privacy="https://good.apache.org/privacy"), None) if x["id"] == "privacy")
        self.assertEqual((link["state"], link["href"]), ("other", "https://good.apache.org/privacy"))

    def test_second_look_corrects_a_wrong_match_in_the_scan(self):
        # Whimsy keeps the last link whose text fits, which may be unrelated.
        html = FILLER + '<a href="https://www.apache.org/security/">Security</a>'
        page = {"url": "https://good.apache.org/", "links": s.read_links(html, "https://good.apache.org/")}
        self.assertEqual(
            states(s.judge(site(security="http://specs.example/securitypolicy.pdf"), page))["security"], "found"
        )

    def test_named_link_the_scan_left_out_is_other(self):
        html = FILLER + '<a href="/LICENSE.txt">License</a><a href="/eyes">License checks and fixes for your code</a>'
        page = {"url": "https://good.apache.org/", "links": s.read_links(html, "https://good.apache.org/")}
        link = next(x for x in s.judge(site(license=None), page) if x["id"] == "license")
        self.assertEqual((link["state"], link["href"]), ("other", "https://good.apache.org/LICENSE.txt"))


class ReadingPages(unittest.TestCase):
    def test_relative_protocol_relative_and_image_links(self):
        got = s.read_links(
            '<a href="//www.apache.org/"><img alt="ASF logo"></a> <a href=" /x ">A\n  b</a><a name="q">no</a>',
            "https://p.apache.org/y/",
        )
        self.assertEqual(got, [["ASF logo", "https://www.apache.org/"], ["A b", "https://p.apache.org/x"]])

    def test_commented_out_links_and_bad_addresses_are_ignored(self):
        self.assertEqual(
            s.read_links(
                '<!-- <a href="https://www.apache.org/">x</a> --><a href="http://[bad">y</a>', "https://p.apache.org/"
            ),
            [],
        )


class Run(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.asked = []
        self.scan = {
            "good": GOOD,
            "bare": site(uri="https://bare.apache.org/", license=None),
            "broken": site(uri="https://broken.apache.org/", license=None, errors=["error code 503"]),
            "legal": site(nonpmc=True),
        }
        self.modified = "Sat, 26 Dec 2026 16:10:05 GMT"
        self.names = {"good": "Good", "bare": "Bare", "broken": "Broken", "new": "New"}
        self.down = set()

    def fetch(self, url, etag=None):
        self.asked.append(url)
        if url in self.down:
            raise OSError("no route")
        if url == s.SCAN:
            if etag == "e1":
                return None
            return s.Page(url, json.dumps(self.scan), {"last-modified": self.modified, "etag": "e1"})
        return s.Page(url, FILLER, {})

    def go(self, today=TODAY):
        s.update(self.names, self.dir, self.fetch, today)
        return {p.stem: json.loads(p.read_text()) for p in self.dir.glob("*.json")}

    def test_statuses(self):
        docs = self.go()
        self.assertEqual(
            {k: d["status"] for k, d in docs.items()},
            {"good": "ok", "bare": "ok", "broken": "missing", "new": "missing"},
        )
        self.assertIn("error code 503", docs["broken"]["detail"])
        self.assertEqual((docs["broken"].get("failed"), docs["new"].get("failed")), (True, None))
        self.assertNotIn("links", docs["broken"])
        self.assertIn("not in the scan", docs["new"]["detail"])

    def test_document(self):
        d = self.go()["bare"]
        self.assertEqual((d["schema"], d["module"], d["project"], d["name"]), (1, "site-links", "bare", "Bare"))
        self.assertEqual(d["checked"], "2026-12-26")
        self.assertEqual(d["covers"], {"from": "2026-12-26", "to": "2026-12-26"})
        self.assertEqual(states(d["links"])["license"], "not_found")

    def test_only_homepages_with_a_gap_are_read(self):
        self.go()
        self.assertEqual(self.asked, [s.SCAN, "https://bare.apache.org/"])

    def test_a_second_run_reuses_both_caches(self):
        first = self.go()
        self.asked.clear()
        self.assertEqual(self.go(), first)
        self.assertEqual(self.asked, [s.SCAN])

    def test_failed_scan_keeps_older_data_as_degraded(self):
        self.go()
        self.down = {s.SCAN}
        docs = self.go(date(2026, 12, 28))
        self.assertEqual(docs["good"]["status"], "degraded")
        self.assertEqual(docs["good"]["checked"], "2026-12-26")
        self.assertIn("could not be downloaded", docs["good"]["detail"])

    def test_no_scan_at_all_writes_nothing(self):
        self.down = {s.SCAN}
        with self.assertRaises(OSError):
            self.go()
        self.assertEqual(list(self.dir.glob("*.json")), [])

    def test_unreadable_homepage_leaves_unknown_and_degraded(self):
        self.down = {"https://bare.apache.org/"}
        d = self.go()["bare"]
        self.assertEqual((d["status"], states(d["links"])["license"]), ("degraded", "unknown"))

    def test_a_run_that_stops_halfway_keeps_the_homepages_it_read(self):
        self.names["odd"], self.scan["odd"] = "Odd", site(uri="https://odd.apache.org/", license=None)
        fetch = self.fetch

        def stops(url, etag=None):
            if "odd" in url:
                raise KeyboardInterrupt
            return fetch(url, etag)

        self.fetch = stops
        with self.assertRaises(KeyboardInterrupt):
            self.go()
        self.assertEqual(list(json.loads((self.dir / "_cache/pages.json").read_text())), ["bare"])

    def test_a_small_page_with_every_required_link_is_ok(self):
        self.scan["bare"] = site(uri="https://bare.apache.org/", events=None)
        fetch = self.fetch
        self.fetch = lambda url, etag=None: (
            fetch(url, etag) if url == s.SCAN else s.Page(url, "<a href='/'>Home</a>", {})
        )
        d = self.go()["bare"]
        self.assertEqual((d["status"], states(d["links"])["events"]), ("ok", "unknown"))

    def test_with_a_browser_a_page_built_by_a_script_can_be_read(self):
        shown = '<a href="https://www.apache.org/licenses/">License</a>'
        self.go()  # a plain look is cached first, and must not be reused
        s.update(self.names, self.dir, self.fetch, TODAY, render=lambda url: s.Page(url, shown, {}))
        d = json.loads((self.dir / "bare.json").read_text())
        self.assertEqual((d["status"], states(d["links"])["license"]), ("ok", "found"))

    def test_a_browser_does_not_hide_an_error_page(self):
        # A browser shows an error page like any other, so ask the server first.
        self.down = {"https://bare.apache.org/"}
        s.update(self.names, self.dir, self.fetch, TODAY, render=lambda url: s.Page(url, FILLER, {}))
        d = json.loads((self.dir / "bare.json").read_text())
        self.assertEqual((d["status"], states(d["links"])["license"]), ("degraded", "unknown"))

    def test_an_old_scan_is_degraded(self):
        self.modified = "Tue, 01 Dec 2026 00:00:00 GMT"
        d = self.go()["good"]
        self.assertEqual((d["status"], d["checked"]), ("degraded", "2026-12-01"))

    def test_a_scan_in_a_new_format_is_refused(self):
        self.scan = {"good": {"uri": "https://good.apache.org/", "errors": []}}
        with self.assertRaises(ValueError):
            self.go()


SITE = "https://foo.apache.org"


class Browser(unittest.TestCase):
    """The browser must reach a site only through Access."""

    def setUp(self):
        self.asked = []
        pages = {
            "/": f'<div id=a></div><script src="{SITE}/app.js"></script>'
            "<link rel=stylesheet href=/x.css><img src=/x.png>",
            "/app.js": f'document.getElementById("a").innerHTML = '
            f'"<a href={SITE}/security>Security</a><a href=/b>B</a>"',
        }

        def send(url, headers, timeout):
            self.asked.append(url)
            path = url.removeprefix(SITE)
            if path not in pages:
                raise HTTPError(url, 404, "", Message(), io.BytesIO())
            return Answer(
                url,
                200,
                {"content-type": "text/javascript" if path.endswith("js") else "text/html"},
                pages[path].encode(),
            )

        self.waits = []
        self.access = s.Access("asf-test", send=send, sleep=self.waits.append, shared=None)

    def test_the_relay_asks_robots_first_waits_and_skips_pictures(self):
        server, here = s.relay(SITE, self.access)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        body = urllib.request.urlopen(f"{here}/").read().decode()
        self.assertIn(f"{here}/app.js", body)
        self.assertEqual(urllib.request.urlopen(f"{here}/x.css").read(), b"")
        for path in ("/x.png", "/none"):
            with self.assertRaises(HTTPError) as e:
                urllib.request.urlopen(here + path)
            self.assertEqual(e.exception.code, 404)
        self.assertEqual(self.asked, [f"{SITE}/robots.txt", f"{SITE}/", f"{SITE}/none"])
        self.assertTrue(all(w > 2.3 for w in self.waits) and len(self.waits) == 2, self.waits)

    @unittest.skipUnless(os.environ.get("CHROME"), "set CHROME to the path of a browser")
    def test_a_page_that_a_script_builds(self):
        page = s.browser(os.environ["CHROME"], self.access)(f"{SITE}/")
        self.assertEqual([x[1] for x in s.read_links(page.text, page.url)], [f"{SITE}/security", f"{SITE}/b"])
        self.assertLessEqual(
            set(self.asked), {f"{SITE}/robots.txt", f"{SITE}/", f"{SITE}/app.js", f"{SITE}/favicon.ico"}
        )


if __name__ == "__main__":
    unittest.main()
