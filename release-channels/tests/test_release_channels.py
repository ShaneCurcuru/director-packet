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
import json
import sys
import tempfile
import unittest
from datetime import date
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).parents[1]))
import release_channels as C

TODAY = date(2026, 12, 30)
FEED = """<rss><channel>%s</channel></rss>"""
ITEM = "<item><title>%s</title><author>%s</author><description>%s</description><pubDate>%s</pubDate></item>"


def gone(url):
    raise HTTPError(url, 404, "Not Found", Message(), None)


def release(tag, day="2026-07-14", draft=False, pre=False):
    return {"tagName": tag, "publishedAt": f"{day}T10:00:00Z", "isDraft": draft, "isPrerelease": pre}


class Reading(unittest.TestCase):
    def test_versions_in_tags(self):
        for tag, want in {
            "ozone-0.3.0": "0.3.0",
            "v1.12.2": "1.12.2",
            "release-2.0.0-beta1": None,
            "1.0.0-incubating": "1.0.0",
            "3.4.0b1": None,
            "1.0.0-next.3": None,
            "release-candidate-1.2.0": None,
            "rel/9.2.3": "9.2.3",
            "0.12.0rc2": None,
            "3.9.3-rc3": None,
            "1.0.0.dev20260101": None,
            "2.0-SNAPSHOT": None,
            "nightly-2026.01.02": None,
            "latest": None,
        }.items():
            self.assertEqual(C.plain_version(tag), want, tag)

    def test_only_the_past_year_and_the_first_day(self):
        found = [
            ("v1.1", "2026-05-02T1"),
            ("1.1", "2026-05-01T1"),
            ("1.0", "2024-01-01T1"),
            ("1.2-rc1", "2026-06-01T1"),
        ]
        self.assertEqual(C.versions(found, TODAY), [{"version": "1.1", "date": "2026-05-01"}])

    def test_drafts_and_prereleases_are_left_out(self):
        nodes = [
            release("1.0"),
            release("1.1", draft=True),
            release("1.2", pre=True),
            {**release("1.3"), "publishedAt": None},
        ]
        self.assertEqual([t for t, _ in C.from_github({"releases": {"nodes": nodes}})], ["1.0"])
        self.assertEqual(C.from_github(None), [])

    def test_packages_of_others_are_not_ours(self):
        times = {"created": "x", "modified": "x", "1.0.0": "2026-01-01"}
        ours = {"repository": {"url": "git+https://github.com/apache/echarts.git"}, "time": times}
        self.assertEqual(C.from_npm(ours), [("1.0.0", "2026-01-01")])
        self.assertIsNone(C.from_npm({"repository": {"url": "https://github.com/kim/hop"}, "time": times}))
        self.assertIsNotNone(C.from_npm({"repository": "github:apache/echarts", "time": times}))
        self.assertIsNotNone(C.from_npm({"homepage": "https://foo.apache.org/", "time": times}))
        theirs = {"repository": {"url": "https://github.com/kim/kafka-ui"}, "homepage": "https://kafka.apache.org"}
        self.assertIsNone(C.from_npm({**theirs, "time": times}))
        crate = {"versions": [{"num": "1.0", "created_at": "d"}, {"num": "1.1", "created_at": "d", "yanked": True}]}
        self.assertEqual(
            C.from_crates({"crate": {"repository": "https://github.com/apache/avro-rs"}, **crate}), [("1.0", "d")]
        )
        self.assertIsNone(C.from_crates({"crate": {"repository": None}, **crate}))
        when = "Mon, 17 Aug 2026 10:00:00 GMT"
        feed = (FEED % ITEM % ("1.12.2", "dev@avro.apache.org", "Avro", when)).encode()
        self.assertEqual(C.from_pypi(feed), [("1.12.2", "2026-08-17T10:00:00+00:00")])
        self.assertIsNone(
            C.from_pypi(
                (FEED % ITEM % ("1.0", "kim@example.org", "Pure Python client for Apache Kafka", when)).encode()
            )
        )


class Project(unittest.TestCase):
    def run_once(self, folder, github, npm=gone):
        class Metrics:
            def json(self, url):
                rows = [{"repo_name": "foo-site", "commits": 9}, {"repo_name": "foo", "commits": 5}]
                return {"org": "apache", "active_repos": rows}

        get = {"PyPI": gone, "npm": npm, "crates.io": gone}
        return C.update_project("foo", Path(folder), Metrics(), get, github, TODAY)  # type: ignore[arg-type]

    def test_a_failed_site_keeps_its_old_versions(self):
        asked = []

        def github(query):
            asked.append(query)
            return {"r0": {"releases": {"nodes": [release("v1.0")]}}}

        def broken(query):
            raise OSError("no network")

        with tempfile.TemporaryDirectory() as folder:
            first = self.run_once(folder, github)
            self.assertEqual((first["status"], [p["name"] for p in first["packages"]]), ("ok", ["apache/foo"]))
            self.assertNotIn("foo-site", asked[0])
            second = self.run_once(folder, broken)
            self.assertEqual((second["status"], second["detail"]), ("degraded", "GitHub: no network"))
            self.assertEqual(second["packages"], first["packages"])
            self.assertEqual(json.loads((Path(folder) / "foo.json").read_text()), second)

    def test_unknown_repositories_do_not_wipe_what_was_found(self):
        class Broken:
            def json(self, url):
                raise OSError("HTTP 503")

        row = {"channel": "GitHub", "name": "apache/foo", "source": "s"}
        old = [{"version": "9.9.9", "date": "2026-05-01"}, {"version": "9.9.8", "date": "2025-01-01"}]
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "foo.json").write_text(json.dumps({"packages": [{**row, "versions": old}]}))
            get = {"PyPI": gone, "npm": gone, "crates.io": gone}
            doc = C.update_project("foo", Path(folder), Broken(), get, lambda q: {}, TODAY)  # type: ignore[arg-type]
        self.assertEqual((doc["status"], doc["detail"]), ("degraded", "repositories: HTTP 503"))
        self.assertEqual(doc["packages"], [{**row, "versions": old[:1]}])

    def test_versions_from_npm(self):
        page = json.dumps({"homepage": "https://foo.apache.org", "time": {"2.0.0": "2026-03-01T00:00:00Z"}}).encode()
        with tempfile.TemporaryDirectory() as folder:
            doc = self.run_once(folder, lambda q: {}, lambda url: page if url.endswith("/foo") else gone(url))
        self.assertEqual(
            [(p["channel"], p["name"], p["versions"][0]["version"]) for p in doc["packages"]], [("npm", "foo", "2.0.0")]
        )


if __name__ == "__main__":
    unittest.main()
