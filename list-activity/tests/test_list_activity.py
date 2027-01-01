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
from datetime import UTC, date, datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))
import list_activity as L
from mail_source import MailSettings

TODAY = date(2026, 12, 26)
ROSTER = {
    "id": "foo",
    "name": "Apache Foo",
    "roster": {
        "kim": {"name": "Kim Lee", "date": "2020-01-01"},
        "rene": {"name": "René Ørsted", "date": "2020-01-01"},
        "ann": {"name": "Ann B. Cole", "date": "2020-01-01"},
    },
}
ARCHIVE = {"foo.apache.org": {"dev": 9, "commits": 9}}


def mail(sender, subject="Hello", epoch=1796000000, mid="m1"):  # 2026-11-30
    return {"from": sender, "subject": subject, "epoch": epoch, "mid": mid, "body": "secret"}


class Senders(unittest.TestCase):
    def test_classify(self):
        for sender, subject, want in [
            ("Kim Lee <ki...@x.org>", "Re: Plans", "person"),
            ('"Kim Lee via dev" <de...@foo.apache.org>', "Plans", "person"),
            ('"Kim Lee (Jira)" <ji...@apache.org>', "[jira] [Created] (FOO-1) x", "issues"),
            ('"kim (via GitHub) via dev" <de...@foo.apache.org>', "[PR] Fix [foo]", "github"),
            ("GitBox <gi...@apache.org>", "x", "github"),
            ('"kim.apache.org via dev" <de...@foo.apache.org>', "(foo) branch main updated: Fix", "commits"),
            ("Kim Lee <ki...@x.org>", "Re: (foo) branch main updated: Fix", "person"),
            ("Kim Lee <ki...@x.org>", "Re: svn commit: r1 - /foo", "person"),
            ("Apache Jenkins Server <je...@builds.apache.org>", "Build failed", "builds"),
            ('"bugzilla.apache.org via dev" <de...@foo.apache.org>', "[Bug 1] New: x", "issues"),
            ("Abbot Root-Mailer <a@x>", "x", "other"),
            ("Kim Lee <ki...@x.org>", "Failed to parse GitHub settings in .asf.yaml in foo.git!", "other"),
            ("Kim Lee <ki...@x.org>", "Re: WARN: project in Attic", "person"),
            ("<bu...@apache.org>", "Buildbot retry in on foo-1.x", "builds"),
            ("<fr...@apache.org>", "[Automation] PR Triage Summary", "other"),
            ("<ro...@foo-vm.apache.org>", "Logwatch", "other"),
            ("Bill Abbot <ab...@x.org>", "Hi", "person"),
        ]:
            self.assertEqual(L.classify(sender, subject), want, (sender, subject))

    def test_roster_match(self):
        roster = {i: p["name"] for i, p in ROSTER["roster"].items()}
        for name, want in [
            ("Kim Lee", "kim"),
            ("LEE Kim", "kim"),
            ("Rene Orsted", "rene"),
            ("Ann Cole", "ann"),
            ("kim.apache.org", "kim"),
            ("Kim", "kim"),
            ("Lee", None),
            ("Kim Leeson", None),
        ]:
            self.assertEqual(L.match_roster(name, roster), want, name)

    def test_two_people_with_one_name_match_nobody(self):
        self.assertIsNone(L.match_roster("Jo Li", {"a": "Jo Li", "b": "Jo Li"}))


class Topics(unittest.TestCase):
    def test_examples(self):
        for t in L.topics():
            for s in t["example"]:
                name = "Apache Samza" if "Samza" in s else "Apache Foo"
                self.assertEqual(L.topic_of(s, name), t["id"], s)
            for s in t["not"]:
                self.assertIsNone(L.topic_of(s, "Apache Foo"), s)

    def test_the_attic_itself_is_left_out(self):
        self.assertIsNone(L.topic_of("Moving Foo to the Attic", "Apache Attic"))

    def test_thread_groups_votes_and_replies(self):
        def m(at, name, subject):
            return {"at": at, "name": name, "subject": subject, "id": at, "list": "dev"}

        [t] = L.find_threads(
            [
                m("2026-05-02T10:00", "B", "Re: [VOTE] Retire Apache Foo"),
                m("2026-05-01T10:00", "A", "[VOTE] Retire Apache Foo"),
                m("2026-05-09T10:00", "A", "[RESULT] [VOTE] Retire Apache Foo"),
                m("2026-05-09T10:00", "A", "Lunch"),
            ],
            "Apache Foo",
        )
        self.assertEqual(
            (t["topic"], t["messages"], t["people"], t["first"], t["last"]), ("attic", 3, 2, "2026-05-01", "2026-05-09")
        )
        self.assertTrue(t["source"].endswith("/thread/2026-05-01T10%3A00"))


class UserThreads(unittest.TestCase):
    def test_who_got_an_answer(self):
        def m(at, name, subject, lst="users"):
            return {"at": f"{at}T10:00", "name": name, "subject": subject, "id": at, "list": lst}

        got = L.user_threads(
            [
                m("2026-10-30", "Kim Lee", "How do I start?"),
                m("2026-11-02", "Ann Ray", "Re: How do I start?"),  # a month later
                m("2026-10-05", "Kim Lee", "It broke"),
                m("2026-10-06", "Lee, Kim", "RE: It broke"),  # only the same person
                m("2026-10-07", "Zed Moe", "Re: Something from September"),
                m("2026-10-08", "Zed Moe", "Question for developers", "dev"),
                *(
                    m(f"2026-10-1{i}", "Ann Ray", s)
                    for i, s in enumerate(
                        [
                            "[ANNOUNCE] Apache Foo 1.0 released",
                            "[ANN] Foo 1.1",
                            "CVE-2026-1234: Apache Foo: a hole",
                            "[VOTE] Release Foo 1.2 RC1",
                            "Apache Foo 1.3.0 released",
                            "[SECURITY][CVE-2026-1] Foo",
                        ]
                    )
                ),
            ]
        )
        self.assertEqual(got, {"2026-10": {"threads": 2, "unanswered": 1, "notices": 6}})

    def test_questions_that_look_like_notices(self):
        for subject in ["When is 2.0 released?", "Security of the REST API", "Vote of thanks", "Results differ in 2.1"]:
            self.assertFalse(L.NOTICE.search(subject), subject)


class Cached(unittest.TestCase):
    def test_new_rules_move_old_mail(self):
        def mail(name, subject):
            return {"at": "2026-12-01T10:00", "name": name, "subject": subject, "id": "x", "list": "dev"}

        cache = {
            "domain": "foo.apache.org",
            "checked": "2026-12-26",
            "months": {
                "dev|2026-12": {
                    "tools": {"builds": 1},
                    "acting": [],
                    "people": [
                        mail("Kim Lee", "Plans"),
                        mail("Projects", "WARN: x"),
                        mail("bu...@apache.org", "Buildbot retry x"),
                    ],
                }
            },
        }
        doc = L.build_output("foo", {"roster": {}}, cache, "ok", date(2026, 12, 26))
        self.assertEqual(
            doc["by_month"]["2026-12"], {"people": 1, "automated": 3, "total": 4, "tools": {"builds": 2, "other": 1}}
        )


class Lists(unittest.TestCase):
    def test_lists_for_tools_are_left_out(self):
        for name in ("robots", "bots", "commits", "issues", "builds"):
            self.assertTrue(L.NOT_DISCUSSION.search(name), name)
        for name in ("dev", "users", "general", "robotics"):
            self.assertFalse(L.NOT_DISCUSSION.search(name), name)


class Update(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.asked = []

    def run_with(self, months, today=TODAY):
        def fetch(url):
            if isinstance(months, Exception):
                raise months
            self.asked.append(url)
            mails = months.get(url.split("d=")[1], [])
            return {"emails": mails or {}, "hits": len(mails), "active_months": {m: len(v) for m, v in months.items()}}

        return L.update_project("foo", ROSTER, ARCHIVE, self.dir, L.MailSource(fetch), today)

    def test_counts_and_people(self):
        doc = self.run_with(
            {
                "2026-11": [
                    mail("Kim Lee <k>"),
                    mail('"René Ørsted (Jira)" <j>', "[jira] x"),
                    mail("GitBox <g>"),
                    mail("Stranger X <s>"),
                ]
            }
        )
        self.assertEqual(
            {k: doc["by_month"]["2026-11"][k] for k in ("total", "people", "automated")},
            {"total": 4, "people": 2, "automated": 2},
        )
        self.assertEqual(doc["by_month"]["2026-11"]["tools"], {"issues": 1, "github": 1})
        self.assertEqual(doc["pmc_seen"]["wrote"], ["Kim Lee"])
        self.assertEqual(doc["pmc_seen"]["tools_only"], ["René Ørsted"])
        self.assertEqual(doc["last_person"]["date"], "2026-11-30")
        self.assertEqual(len(doc["by_month"]), 13)
        self.assertFalse(any("commits" in u for u in self.asked))

    def test_only_active_months_are_read_and_finished_ones_once(self):
        data = {"2026-11": [mail("Kim Lee <k>")], "2020-01": [mail("Old <o>")]}
        self.run_with(data)
        self.assertEqual(len(self.asked), 2)  # this month, and November
        self.asked.clear()
        self.run_with(data)
        self.assertEqual(len(self.asked), 1)  # this month again

    def test_a_month_just_over_is_read_again(self):
        data = {"2026-11": [mail("Kim Lee <k>")]}
        self.run_with(data, date(2026, 12, 1))
        self.asked.clear()
        self.run_with(data, date(2026, 12, 2))
        self.assertEqual(len(self.asked), 2)

    def test_cache_keeps_no_bodies_or_addresses(self):
        self.run_with({"2026-11": [mail("Kim Lee <ki...@x.org>")]})
        text = (self.dir / "_cache/foo.json").read_text()
        self.assertNotIn("secret", text)
        self.assertNotIn("x.org", text)

    def test_failure_keeps_old_data(self):
        self.run_with({"2026-11": [mail("Kim Lee <k>")]})
        doc = self.run_with(OSError("down"))
        self.assertEqual((doc["status"], doc["by_month"]["2026-11"]["people"]), ("degraded", 1))
        self.assertEqual(doc["detail"], "not all list mail could be read (down)")
        L.rebuild(self.dir, {"foo": {"roster": {}}}, TODAY)
        again = json.loads((self.dir / "foo.json").read_text())
        self.assertEqual((again["status"], again["detail"]), ("degraded", doc["detail"]))

    def test_first_failure_publishes_nothing(self):
        self.assertIsNone(self.run_with(OSError("down")))
        self.assertFalse((self.dir / "foo.json").exists())

    def test_a_finished_month_comes_from_a_local_folder(self):
        folder = self.dir / "mail/dev@foo.apache.org/cur"
        folder.mkdir(parents=True)
        (folder / "1").write_text(
            "From: Kim Lee <kim@x.org>\nSubject: Hi\nDate: Mon, 30 Nov 2026 10:00:00 +0000\n"
            "Message-ID: <a@x>\nList-Id: <dev.foo.apache.org>\n\nsecret\n"
        )
        asked = []

        def fetch(url):
            asked.append(url)
            return {"emails": {}, "active_months": {"2026-11": 1}}

        answer = {"lists": ARCHIVE}
        committee = [{"id": "foo", "name": "Apache Foo", "roster": {}}]
        with (
            mock.patch.object(L, "mail_settings", return_value=MailSettings(archive=self.dir / "mail")),
            mock.patch.object(L, "Access") as access,
            mock.patch.object(L, "datetime", wraps=L.datetime) as clock,
        ):
            clock.now.return_value = datetime(2026, 12, 26, tzinfo=UTC)
            access.return_value.json = lambda url: (
                committee if url == L.COMMITTEES else answer if "preferences" in url else fetch(url)
            )
            self.assertEqual(L.main(["--project", "foo", "--cache-dir", str(self.dir)]), 0)
        doc = json.loads((self.dir / "list-activity/foo.json").read_text())
        self.assertEqual(len(asked), 1)  # this month
        self.assertEqual((doc["by_month"]["2026-11"]["people"], doc["last_person"]["date"]), (1, "2026-11-30"))
        self.assertEqual(
            doc["last_person"]["source"], "https://lists.apache.org/thread/%3Ca%40x%3E?%3Cdev.foo.apache.org%3E"
        )
        text = (self.dir / "list-activity/_cache/foo.json").read_text()
        self.assertNotRegex(text, "secret|kim@x")

    def test_no_dev_mail_at_all(self):
        doc = self.run_with({})
        self.assertIsNone(doc["last_person"])
        self.assertEqual(doc["pmc_seen"]["wrote"], [])


if __name__ == "__main__":
    unittest.main()
