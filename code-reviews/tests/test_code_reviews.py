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
# In a test, a result that is None is a failure like any other.
# pyright: reportOptionalSubscript=false

import json
import sys
import tempfile
import unittest
from datetime import date
from http.client import IncompleteRead
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import code_reviews as C

TODAY = date(2026, 12, 26)
NO_MERGES = {"mergers": {}, "self_merged": 0, "self_unreviewed": 0}


def pull(author, *reviewers, by=None):
    def who(login):
        return {"login": login, "__typename": "Bot" if login.startswith("dep") else "User"}

    return {
        "author": who(author),
        "mergedBy": by and who(by),
        "reviews": {"nodes": [{"author": who(r) if r else None} for r in reviewers]},
    }


class Digest(unittest.TestCase):
    def test_people_count_once_and_never_on_their_own(self):
        got = C.digest(
            [
                pull("kim", "ann", "ann", "kim"),
                pull("ann", "ann"),
                pull("bo", "dependabot", "copilot-reviewer", None),
                pull("bo", "ann", "kim"),
            ]
        )
        self.assertEqual(
            got,
            {
                "merged_read": 4,
                "reviewed": 2,
                "by_people": 4,
                "by_people_reviewed": 2,
                "reviewers": {"ann": 2, "kim": 1},
                **NO_MERGES,
            },
        )

    def test_merges(self):
        got = C.digest(
            [
                pull("kim", "ann", by="kim"),  # their own, but reviewed
                pull("kim", "dependabot", by="kim"),  # their own, and only a bot looked
                pull("bo", by="ann"),
                pull("dependabot", by="kim"),
                pull("bo", by="dep-merger"),
                pull("bo"),  # the account is gone
            ]
        )
        self.assertEqual((got["mergers"], got["self_merged"], got["self_unreviewed"]), ({"kim": 2, "ann": 1}, 2, 1))
        self.assertEqual((got["by_people"], got["by_people_reviewed"]), (5, 1))

    def test_people_for_half(self):
        for counts, want in [
            ({}, 0),
            ({"a": 1}, 1),
            ({"a": 2, "b": 2}, 2),
            ({"a": 3, "b": 2}, 1),
            ({"a": 2, "b": 2, "c": 2}, 2),
        ]:
            self.assertEqual(C.people_for_half(C.Counter(counts)), want, counts)

    def test_months(self):
        self.assertEqual(C.full_months(date(2026, 2, 3)), ["2025-11", "2025-12", "2026-01"])


class Update(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.asked = []
        self.metrics = {
            "vcs": "github",
            "org": "apache",
            "active_repos": [{"repo_name": "foo-site", "commits": 1}, {"repo_name": "foo", "commits": 9}],
        }

    def run_with(self, pages):
        def ask(q, after):
            self.asked.append((q, after))
            if isinstance(pages, Exception):
                raise pages
            nodes = pages if "apache/foo " in q and "2026-11" in q else []
            return {"issueCount": len(nodes), "nodes": nodes, "pageInfo": {"hasNextPage": False, "endCursor": None}}

        return C.update_project("foo", self.dir, lambda url: self.metrics, ask, TODAY)

    def test_output(self):
        doc = self.run_with([pull("kim", "ann", by="ann"), pull("bo", "ann", "kim", by="bo"), pull("bo", by="bo")])
        self.assertEqual((doc["merged"], doc["reviewed"], doc["reviewers"], doc["busiest_share"]), (3, 2, 2, 1.0))
        self.assertEqual(
            doc["merges"], {"by_people": 3, "mergers": 2, "mergers_for_half": 1, "own": 2, "own_unreviewed": 1}
        )
        self.assertEqual(doc["repos"], ["foo", "foo-site"])
        self.assertEqual(doc["status"], "ok")
        self.assertNotIn("ann", str(doc))  # the published file has numbers, not names
        self.assertIn("merged:2026-09-01..2026-09-30", self.asked[0][0])

    def test_finished_months_are_asked_for_once(self):
        self.run_with([pull("kim", "ann")])
        self.asked.clear()
        self.run_with([])
        self.assertEqual(self.asked, [])

    def test_a_month_cut_off_at_a_lower_limit_is_read_again(self):
        self.addCleanup(setattr, C, "MAX_PULLS", C.MAX_PULLS)
        C.MAX_PULLS = 1
        path = self.dir / "_cache/foo.json"
        self.run_with([pull("kim", "ann")] * 3)
        cache = json.loads(path.read_text())
        cache["months"]["foo|2026-11"]["merged_read"] = 1
        path.write_text(json.dumps(cache))
        self.asked.clear()
        self.run_with([])
        self.assertEqual(self.asked, [])
        C.MAX_PULLS = 1000
        self.assertEqual(self.run_with([pull("kim", "ann")] * 3)["read"], 3)
        self.assertEqual(len(self.asked), 1)

    def test_failure(self):
        self.assertIsNone(self.run_with(OSError("no token")))
        self.assertFalse((self.dir / "foo.json").exists())

    def test_a_failed_refresh_says_why(self):
        self.assertIsNone(self.run_with([pull("kim", "ann")])["detail"])
        cache = json.loads((self.dir / "_cache/foo.json").read_text())
        del cache["months"]["foo|2026-11"]
        (self.dir / "_cache/foo.json").write_text(json.dumps(cache))
        doc = self.run_with(OSError("no token"))
        self.assertEqual((doc["status"], doc["detail"]), ("degraded", "not all reviews could be read (no token)"))
        cache["months"]["foo|2026-10"] |= {"merged": 1}
        (self.dir / "_cache/foo.json").write_text(json.dumps(cache))
        for problem, words in (
            (OSError("no token"), "no token"),
            (C.subprocess.TimeoutExpired(["gh", "query"], 90), "no answer from GitHub in 90 seconds"),
        ):
            self.assertEqual(
                self.run_with(problem)["detail"],
                f"not all reviews could be read ({words}); read 0 of 1 merged pull requests",
            )

    def test_an_unexpected_answer_keeps_the_old_data(self):
        self.run_with([pull("kim", "ann")])
        cache = json.loads((self.dir / "_cache/foo.json").read_text())
        for problem in (KeyError("search"), IndexError("no rows"), IncompleteRead(b"{")):
            del cache["months"]["foo|2026-11"]
            cache["months"]["foo|2026-10"] = {"merged": 1, **C.digest([pull("kim", "ann")])}
            (self.dir / "_cache/foo.json").write_text(json.dumps(cache))
            with self.subTest(problem=problem):
                doc = self.run_with(problem)
                self.assertEqual((doc["status"], doc["reviewed"]), ("degraded", 1))
                self.assertIn("unexpected answer", doc["detail"])
            cache["months"]["foo|2026-11"] = {}

    def test_odd_data_stops_only_its_own_project(self):
        good = dict(self.metrics)
        for bad in ([], {**good, "active_repos": ["foo"]}):
            self.metrics = bad
            self.assertIsNone(self.run_with([]))
        self.metrics = good
        self.assertIsNone(self.run_with([{**pull("kim", "ann"), "author": "kim"}]))
        page = {"issueCount": None, "nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}
        self.assertIsNone(C.update_project("foo", self.dir, lambda url: good, lambda q, after: page, TODAY))
        self.assertEqual(self.run_with([pull("kim", "ann")])["merged"], 1)

    def test_projects_without_github_are_missing_not_zero(self):
        self.metrics = {"vcs": "svn"}
        doc = self.run_with([])
        self.assertEqual(doc["status"], "missing")
        self.assertNotIn("reviewers", doc or {"reviewers": 0})

    def test_reading_stops_at_the_cap(self):
        def ask(q, after):
            return {
                "issueCount": 999,
                "nodes": [pull("kim", "ann")] * 50,
                "pageInfo": {"hasNextPage": True, "endCursor": "x"},
            }

        got = C.fetch_month(ask, "apache", "foo", "2026-11")
        self.assertEqual((got["merged"], got["merged_read"]), (999, C.MAX_PULLS))


if __name__ == "__main__":
    unittest.main()
