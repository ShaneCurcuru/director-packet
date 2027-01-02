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

import contextlib
import gzip
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from datetime import UTC, date, datetime, timedelta
from email.message import Message
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))
import release_checks as R

TODAY = date(2026, 12, 26)


def mail(day, subject, mid=None, parent=None, sender="Kim Lee <ki...@x.org>", body="Hello", lst="dev"):
    at = datetime.fromisoformat(day if "T" in day else f"{day}T12:00").replace(tzinfo=UTC)
    mid = mid or f"{day} {subject}"
    return {
        "epoch": int(at.timestamp()),
        "subject": subject,
        "mid": mid,
        "message-id": f"<{mid}>",
        "in-reply-to": f"<{parent}>" if parent else None,
        "from": sender,
        "body": body,
        "list_raw": f"<{lst}.foo.apache.org>",
        "private": False,
    }


def votes(mails, released=(), pid="foo", catalog=TODAY):
    kept = [m for m in (R.digest(x) for x in mails) if m]
    return R.find_votes(kept, pid, [(*r, None, None)[:5] for r in released], TODAY, catalog)


def states(mails, **kw):
    return [(v["subject"], v["state"]) for v in reversed(votes(mails, **kw))]


class Subjects(unittest.TestCase):
    """Subjects seen on real lists, December 2025 to December 2026."""

    def test_the_subject_keeps_its_brackets(self):
        text = R.parse_subject("[VOTE] Release Apache AsterixDB 1.0.0 (RC0)")["text"]
        self.assertEqual(text, "Release Apache AsterixDB 1.0.0 (RC0)")

    def test_release_votes(self):
        for subject, versions, rc in [
            ("[VOTE] 3.9.3 RC3", {"3.9.3"}, 3),
            ("Subject: [VOTE] 4.3.1 RC0", {"4.3.1"}, 0),
            ("[VOTE] 4.3.1 rc2", {"4.3.1"}, 2),
            ("[VOTE] Release Apache Log4j `2.25.5`", {"2.25.5"}, None),
            ("[VOTE] Release Apache Log4cxx 1.8.0-RC2", {"1.8.0"}, 2),
            ("[VOTE] Release Flume RPC 2.0.0 (RC3)", {"2.0.0"}, 3),
            ("Please vote for release candidate 1 for Lucene 10.5.1", {"10.5.1"}, 1),
            ("[LAZY][VOTE] Release Apache Commons Parent 109 based on RC1", {"109"}, 1),
            ("[VOTE][24 hours] Release Apache Commons Parent 104 based on RC1", {"104"}, 1),
            ("[VOTE] Release Maven Shared Resources 7", {"7"}, None),
            ("[VOTE] Release Maven Archiver 4.0.0-beta-7", {"4.0.0-beta-7"}, None),
            ("[VOTE] Release 2.79.0, release candidate #2", {"2.79.0"}, 2),
            ("[VOTE] Release httpd-2.4.72-rc1 as httpd-2.4.72", {"2.4.72"}, 1),
            ("[VOTE] Release Airflow 3.4.1 from 3.4.1rc2 & Task SDK 1.4.1 from 1.4.1rc2", {"3.4.1", "1.4.1"}, 2),
            ("[VOTE] Airflow Providers, release preparation date 2026-12-20", {"2026-12-20"}, None),
            ("[VOTE] Base 6.0.4, Jetty12 2.0.10, Jetty12 1.2.10", {"6.0.4", "2.0.10", "1.2.10"}, None),
            ("[VOTE] Apache Toree 0.6.0-incubating RC7", {"0.6.0"}, 7),
            ("[VOTE] Apache Camel Karavan version 4.22.3", {"4.22.3"}, None),
            ("[VOTE] Release Apache Fory v1.7.0-rc1", {"1.7.0"}, 1),
            ("[VOTE] Release Apache Struts IntelliJ IDEA plugin v252.18978.1", {"252.18978.1"}, None),
            ("[VOTE] Apache ActiveMQ v6.3.2 release (rc1)", {"6.3.2"}, 1),
            ("Call for vote: Apache James 3.9.1", {"3.9.1"}, None),
            ("[VOTE] Release Apache Druid 37.0.0 [RC2]", {"37.0.0"}, 2),
            ("[VOTE] Turbine Parent v15 Release Candidate", {"15"}, None),
            ("[VOTE] Xalan-J xslt3.0 alpha2 rc2", {"3.0-alpha-2"}, 2),
            ("[VOTE] Release parent pom and spi-fly", set(), None),
            ("[VOTE] Apache Tomcat migration tool for Jakarta EE 1.0.13", {"1.0.13"}, None),
            ("[VOTE] Release Maven Changelog Plugin 3.0.0-M2", {"3.0.0-m-2"}, None),
            ("[VOTE] Release Apache Maven Compiler Plugin version 4.0.0 beta-4", {"4.0.0-beta-4"}, None),
        ]:
            p = R.parse_subject(subject)
            self.assertEqual(
                (p["kind"], p["release"], set(p["versions"]), p["rc"]), ("start", True, versions, rc), subject
            )

    def test_other_votes_are_not_release_votes(self):
        for subject in [
            "[VOTE] KIP-1422: Remove Vagrant files",
            "[VOTE]: KIP-1306 Extend ConsumerRebalanceListener",
            "[VOTE] Tightening time-based releases",
            "[VOTE] Retire Log4j Scala API",
            "[VOTE] Adopt Logforth as an Apache Logging Services subproject",
            "[VOTE] move httpd/dev-tools to git?",
            "[VOTE] add cmake and tests to 2.4.x RTC exceptions",
            "[VOTE] 2.4.x backports with passing/explained CI need 1 less vote",
            "[VOTE] AIP-130: Run Dag parsing through executors",
            "[VOTE] December 2026 Rookie PR of the Month",
            "[VOTE][IP CLEARANCE] Camel-Kit",
            "[VOTE] Release process for 4.0",
            "[VOTE] Drop Java 11.0 support",
            "[VOTE] Use versions to release forward-incompatible changes",
            "[VOTE] EOL 3.2.x Apache Dubbo",
            "[VOTE] Extending Spark 3.5 LTS Period with Security Fixes",
            "[VOTE] Resume Apache Celeborn 0.7.1 release preparation",
        ]:
            p = R.parse_subject(subject)
            self.assertFalse(p and p["release"], subject)

    def test_mail_that_is_not_a_vote(self):
        for subject in [
            "[jira] [Created] (KAFKA-21566) Break server assignor vote ties 1.0.0",
            "[DISCUSS][VOTE] Release Apache Log4j `2.25.5`",
            "My failure statistics for TC 11 (from vote mails)",
            "Providers release 2026-12-18: vote expected to start tomorrow",
            "[ANNOUNCE] Release Foo 1.0.0",
            "Vote failover fixed in 1.2.3",
        ]:
            self.assertIsNone(R.parse_subject(subject), subject)

    def test_closing_mail(self):
        for subject, kind in [
            ("[RESULTS] [VOTE] Release Kafka version 4.3.1", "result"),
            ("[RESULT[VOTE] Release Apache Commons JEXL 3.7.1 based on RC1", "result"),
            ("RESULT][VOTE] Release Fluss 0.8.0", "result"),
            ("[VOTE][RESULT] Release Apache Tomcat 11.0.30", "result"),
            ("[RESULT] Re: [VOTE] Release Foo 1.0.0", "result"),
            ("[RESULT] (was Re: [VOTE] Release Foo 1.0.0)", "result"),
            ("[RESULT] [VOTE] Release Flume RPC 2.0.0 CANCELLED", "cancel"),
            ("[Cance][VOTE] Release Apache Commons JEXL 3.6.3 based on RC1", "cancel"),
            ("[VOTE][CANCELLED] Release Apache Tomcat 11.0.28", "cancel"),
            ("[SUCCESS] [VOTE] Tapestry 5.10.0-rc-1", "result"),
            ("[CANCEL] [VOTE] Release Flume RPC 2.0.0 (RC2)", "cancel"),
            ("[RESULT][VOTE] Release Foo 1.0.0 FAILED", "cancel"),
            ("Called off; Re: [VOTE] Release HttpClient 5.7-alpha1 based on RC1", "cancel"),
        ]:
            self.assertEqual(R.parse_subject(subject)["kind"], kind, subject)

    def test_replies_do_not_start_votes(self):
        for subject in [
            "Re: [VOTE] 3.9.3 RC3",
            "WG: [VOTE] 3.9.3 RC3",
            "AW: Re: [VOTE] 3.9.3 RC3",
            "Re: Subject: [VOTE] 3.9.3 RC3",
        ]:
            self.assertTrue(R.parse_subject(subject)["reply"], subject)

    def test_preview_of_the_openers_reply(self):
        for text, want in [
            ("The VOTE passes with 5 binding +1.\n> +1", "result"),
            ("This vote is now closed.", "closed"),
            ("I'm cancelling this vote, RC2 soon.", "cancel"),
            ("RC1 has failed.", "failed"),
            ("If the vote passes I will publish it.", None),
            ("Once the vote has passed, we publish.", None),
            ("+1\n> The vote has passed", None),
            ("+1 (binding)", None),
            ("Tests passed for me on this release.", None),
            # From real threads
            ("The votes passes with the following result", "result"),
            ("we're closing this voting", "closed"),
            ("This vote thread passes with the following +1 binding votes", "result"),
            ("This vote has PASSED", "result"),
            ("Calling this a few hours early with many +1 binding votes", "result"),
            ("calling it a little early with the following binding PMC member votes", "result"),
            ("Calling this a passing vote at ~62 hours", "result"),
            ("I'd close this vote and proceed with the release process", "closed"),
            ("I will just cancel this vote", "cancel"),
            ("Release vote called off due to an error", "cancel"),
            ("+1, first release tested on macOS FAILED modules/http2/x", None),
            ("I will close this vote on Friday", None),
            ("Thanks all, so this vote passes and I will release the artifacts soon", "result"),
            ("On Tue, 24 Mar 2026 at 10:00, Kim <k@x> wrote:\n> text\nI'm closing this vote with my own +1.", "closed"),
            ("We have 3 +1 binding(s)", "result"),
            ("There are 4 binding, 2 non-binding.", "result"),
            ("We have 2 +1 binding", None),
            ("We still need 3 binding votes", None),
            ("I am cancelling this as the source tar building commands fails.", "cancel"),
            ("I'm closing this vote as *failed*.", "failed"),
            ("I sent this to the wrong channel by mistake.", "mistake"),
            ("Apologies, got the wrong version number 3.4.5 vs 3.5.4.", "mistake"),
            ("Given that a new issue needs to be addressed, I'm closing this vote as *failed*.", "failed"),
            ("We need one more fix, so I'm cancelling this vote.", "cancel"),
            ("after more than 72 hours, the vote for Syncope 4.1.5 [1] *passes* with 4 PMC votes.", "result"),
            ("[VOTE RESULT] This vote is hereby closed with 3 (+1) Binding votes", "closed"),
            ("The vote for Foo 1.2.3 is cancelled.", "cancel"),
            (
                "Vote for releasing Apache FreeMarker 2.3.35 did NOT pass and was cancelled by the release manager",
                "failed",
            ),
            ("Thanks.\n\n---- Replied Message ----\n| From | Ann |\nI ran the tests on this RC and they passed", None),
            ("Closing this vote - v0.1.14-rc3 supersedes rc2. rc3 carries 30 commits", "closed"),
            ("Given that a new issue needs to be addressed, I’m closing this vote as *failed*.", "failed"),
            ("The vote has failed as CASSANALYTICS-166 needs to be included", "failed"),
            ("The vote did NOT PASS", "failed"),
            ("RC1 vote is now closed and did not pass.", "failed"),
            ("The vote has not passed", "failed"),
            ("RC refused.", "failed"),
            ("I think we can declare rc3 a non-starter.", "failed"),
            ("I'm changing my vote to -1 and will respin", "failed"),
            ("I am closing this Vote. I'll create another RC with the fix", "failed"),
            ("I will create a RC2. We can close this vote.", "failed"),
            ("lets close the vote. with -1 and redo it", "failed"),
            ("I am cancelling this vote due to XCom display issue", "cancel"),
            ("This vote email has been called off", "cancel"),
            ("Cancelling the vote due to the pypi document issue", "cancel"),
            ("we've got 3 +1 bindings and 1 +1 non-binding", "result"),
            (
                "This vote is closed. The vote passes with 4 votes. I will start on the next release candidate.",
                "result",
            ),
            ("Here's a final voting result:\n\n+1 Ann (PMC)", "result"),
            ("since we've found more issues we would like to fix before release, vote is cancelled.", "cancel"),
            ("There is a typo. Please disregard this email thread.", "mistake"),
            ("The vote is cancelled if nobody else votes.", None),
            ("I'll post the final voting result soon.", None),
            ("The vote passes after 72 hours with 3 votes.", None),
            ("I checked release 4.1.5 and all tests passed.", None),
            ("I'm closing this vote tomorrow if nobody objects.", None),
            ("If nobody objects I will cancel this vote", None),
            ("The vote has not passed yet.", None),
            ("We miss another binding vote to be able to close the vote.", None),
        ]:
            self.assertEqual(R.closing_words(text), want, text)


class Votes(unittest.TestCase):
    def test_result_cancelled_replaced_open(self):
        self.assertEqual(
            states(
                [
                    mail("2026-09-22", "[VOTE] Release Foo Lang 3.21.0 based on RC1"),
                    mail("2026-09-25T09:00", "[CANCEL][VOTE] Release Foo Lang 3.21.0 based on RC1"),
                    mail("2026-09-25T10:00", "[VOTE] Release Foo Lang 3.21.0 based on RC2"),
                    mail("2026-09-29", "[RESULT][VOTE] Release Foo Lang 3.21.0 based on RC2"),
                    mail("2026-10-08", "[VOTE] 4.3.2 RC1"),
                    mail("2026-10-11", "[VOTE] 4.3.2 RC3"),
                    mail("2026-12-24", "[VOTE] 4.4.1 RC1"),
                ]
            ),
            [
                ("Release Foo Lang 3.21.0 based on RC1", "cancelled"),
                ("Release Foo Lang 3.21.0 based on RC2", "result"),
                ("4.3.2 RC1", "replaced"),
                ("4.3.2 RC3", "no-result"),
                ("4.4.1 RC1", "open"),
            ],
        )

    def test_result_without_a_candidate_number_or_with_the_project_name(self):
        self.assertEqual(
            states(
                [
                    mail("2026-06-16", "[VOTE] 4.3.1 rc1"),
                    mail("2026-06-17", "[VOTE] 4.3.1 rc2"),
                    mail("2026-06-23", "[RESULTS] [VOTE] Release Foo version 4.3.1"),
                ]
            ),
            [("4.3.1 rc1", "replaced"), ("4.3.1 rc2", "result")],
        )

    def test_a_result_for_another_component_does_not_close_a_vote(self):
        got = states(
            [
                mail("2026-10-01T01:00", "[VOTE] Release Flume JMS 2.0.0"),
                mail("2026-10-01T02:00", "[VOTE] Release Flume RPC 2.0.0"),
                mail("2026-10-04", "[RESULT] [VOTE] Release Flume RPC 2.0.0 PASSED"),
            ]
        )
        self.assertEqual([s for _, s in got], ["no-result", "result"])

    def test_same_subject_again_after_a_cancel_is_a_new_vote(self):
        self.assertEqual(
            [
                s
                for _, s in states(
                    [
                        mail("2026-09-01", "[VOTE] Release Foo 1.0.0"),
                        mail("2026-09-02", "[RESULT] [VOTE] Release Foo 1.0.0 CANCELLED", "c"),
                        mail("2026-09-03", "[VOTE] Release Foo 1.0.0", "again"),
                        mail("2026-09-07", "[RESULT] [VOTE] Release Foo 1.0.0 PASSED"),
                    ]
                )
            ],
            ["cancelled", "result"],
        )

    def test_small_spelling_changes_between_vote_and_result(self):
        self.assertEqual(
            [
                s
                for _, s in states(
                    [
                        mail("2026-10-06", "[VOTE] Util 1.11.10"),
                        mail("2026-10-13", "[RESULT] [VOTE] Utils 1.11.10"),
                        mail("2026-10-20", "[VOTE] Foo Providers, release preparation date 2026-10-20"),
                        mail("2026-10-23", "[RESULT][VOTE] Foo Providers - release preparation date 2026-10-20"),
                    ]
                )
            ],
            ["result", "result"],
        )

    def test_closing_words_count_only_from_the_opener(self):
        start = mail("2026-06-05", "[VOTE] Release foo-2.4.68-rc1 as foo-2.4.68", "a")
        other = mail(
            "2026-06-06",
            "Re: [VOTE] Release foo-2.4.68-rc1 as foo-2.4.68",
            "b",
            "a",
            "Ann <a@x>",
            "The vote has passed",
        )
        own = mail("2026-06-09", "Re: [VOTE] Release foo-2.4.68-rc1 as foo-2.4.68", "c", "b", body="The vote passes.")
        self.assertEqual(states([start, other])[0][1], "no-result")
        self.assertEqual(states([start, other, own])[0][1], "result")

    def test_published_without_a_result_mail(self):
        v = votes([mail("2026-10-11", "[VOTE] 4.3.2 RC3")], released=[("foo", "4.3.2", "2026-10-20")])[0]
        self.assertEqual((v["state"], v["published"]), ("published", "2026-10-20"))
        older = votes([mail("2026-10-11", "[VOTE] 4.3.2 RC3")], released=[("bar", "4.3.2", "2024-10-20")])[0]
        self.assertEqual(older["state"], "no-result")

    def test_a_published_version_wins_over_words_that_look_like_a_cancel(self):
        v = votes(
            [
                mail("2026-12-06", "[VOTE] Release foo-2.4.72-rc1 as foo-2.4.72", "a"),
                mail(
                    "2026-12-07", "Re: [VOTE] Release foo-2.4.72-rc1 as foo-2.4.72", "b", "a", body="This vote failed"
                ),
            ],
            released=[("foo", "2.4.72", "2026-12-09")],
        )[0]
        self.assertEqual((v["state"], v["followed"]), ("published", True))

    def test_a_result_without_a_candidate_belongs_to_the_newest_vote(self):
        self.assertEqual(
            [
                s
                for _, s in states(
                    [
                        mail("2026-03-30", "[VOTE] Release Apache Log4cxx 1.7.0"),
                        mail("2026-04-01", "[VOTE] Release Apache Log4cxx 1.7.0-RC2"),
                        mail("2026-04-04", "[RESULT][VOTE] Release Apache Log4cxx 1.7.0"),
                    ]
                )
            ],
            ["replaced", "result"],
        )

    def test_a_rerun_is_a_new_vote(self):
        self.assertEqual(
            [
                s
                for _, s in states(
                    [
                        mail("2026-06-26", "[VOTE] Foo Providers, release preparation date 2026-06-26"),
                        mail("2026-06-29", "[VOTE] Foo Providers, release preparation date 2026-06-26 (rerun)"),
                        mail("2026-07-03", "[RESULT][VOTE] Foo Providers - release preparation date 2026-06-26"),
                    ]
                )
            ],
            ["replaced", "result"],
        )

    def test_joined_names(self):
        self.assertEqual(
            states(
                [
                    mail("2026-06-02", "[VOTE] Release Apache HttpComponents Core 5.5-beta1 based on RC1"),
                    mail("2026-06-05", "[VOTE][RESULT] Release HttpCore 5.5-beta1 based on RC1"),
                ],
                pid="httpcomponents",
            )[0][1],
            "result",
        )

    def test_the_callers_reply_counts_even_when_the_thread_is_broken(self):
        self.assertEqual(
            states(
                [
                    mail("2026-05-21", "[VOTE] Release Foo 2.15.1 based on RC2", "a"),
                    mail(
                        "2026-05-26", "Re: [VOTE] Release Foo 2.15.1 based on RC2", "z", "lost", body="This vote passes"
                    ),
                ]
            )[0][1],
            "result",
        )

    def test_a_vote_sent_to_the_wrong_list_is_dropped(self):
        self.assertEqual(
            votes(
                [
                    mail("2026-05-20", "[VOTE] Release Apache Bar 0.2.0 (RC1)", "a"),
                    mail(
                        "2026-05-20T13:00",
                        "Re: [VOTE] Release Apache Bar 0.2.0 (RC1)",
                        "b",
                        "a",
                        body="Sorry, wrong list.",
                    ),
                ]
            ),
            [],
        )

    def test_the_caller_may_write_the_name_differently(self):
        self.assertEqual(
            states(
                [
                    mail("2026-05-20", "[VOTE] Foo 0.2.0 RC1", "a", sender="kim lee <k@x>"),
                    mail("2026-05-24", "Re: [VOTE] Foo 0.2.0 RC1", "b", "a", body="The vote has passed."),
                ]
            )[0][1],
            "result",
        )

    def test_a_vote_without_a_version(self):
        self.assertEqual(
            states(
                [
                    mail("2026-09-01", "[VOTE] Release parent pom and spi-fly"),
                    mail("2026-09-05", "[RESULT][VOTE] Release parent pom and spi-fly"),
                ]
            )[0][1],
            "result",
        )

    def test_a_vote_is_never_a_release(self):
        v = votes([mail("2026-10-11", "[VOTE] 4.3.2 RC3"), mail("2026-10-15", "[RESULT][VOTE] 4.3.2 RC3")])[0]
        self.assertIsNone(v["published"])

    def test_no_result_waits_for_the_catalog(self):
        self.assertEqual(states([mail("2026-12-09", "[VOTE] 3.9.3 RC1")], catalog=date(2026, 12, 17))[0][1], "open")

    def test_mails_without_a_message_id_are_not_one_thread(self):
        first, second = (
            mail("2026-05-01", "[VOTE] Release Foo 4.2.0 (RC1)"),
            mail("2026-05-02", "[VOTE] Release Foo Swift Client 0.8.0 (RC1)"),
        )
        first["message-id"] = second["message-id"] = None
        self.assertEqual(
            states(
                [
                    first,
                    second,
                    mail("2026-05-04", "[VOTE][RESULT] SPIP: External Lookup Join"),
                    mail("2026-05-05", "[VOTE][RESULT] Release Foo 4.2.0 (RC1)"),
                ]
            ),
            [("Release Foo 4.2.0 (RC1)", "result"), ("Release Foo Swift Client 0.8.0 (RC1)", "no-result")],
        )

    def test_a_result_mail_that_says_the_vote_failed(self):
        failed = [
            mail("2026-07-10", "[VOTE] Release Foo 5.0.9"),
            mail("2026-07-14", "[RESULT][VOTE] Release Foo 5.0.9", body="The vote has failed."),
        ]
        self.assertEqual(states(failed)[0][1], "cancelled")
        self.assertEqual(states(failed, released=[("foo", "5.0.9", "2026-07-15")])[0][1], "published")

    def test_a_marked_mail_counts_more_than_words_in_a_reply(self):
        start = "[VOTE] [RELEASE] Foo 24.09.06 - Second attempt"
        self.assertEqual(
            states(
                [
                    mail("2026-05-10", start, "a"),
                    mail("2026-05-13T01:00", "Re: " + start, "b", "a", body="Let's cancel the vote."),
                    mail("2026-05-13T02:00", "[CANCEL] " + start),
                    mail("2026-05-14", "[VOTE] [RELEASE] Foo 24.09.06 - Third attempt"),
                    mail("2026-05-18", "[RESULT] [VOTE] [RELEASE] Foo 24.09.06 - Third attempt"),
                ],
                released=[("foo", "24.09.06", "2026-05-18")],
            ),
            [("Foo 24.09.06 - Second attempt", "cancelled"), ("Foo 24.09.06 - Third attempt", "result")],
        )

    def test_copies_from_a_github_issue_are_one_vote(self):
        self.assertEqual(
            states(
                [
                    mail("2026-02-01", "[VOTE] Release Foo FFI v0.1.9-rc2 [foo-ffi]"),
                    mail("2026-02-01T13:00", "[VOTE] Release Foo FFI v0.1.9-rc2 (Issue #473)"),
                    mail("2026-02-05", "[RESULT][VOTE] Release Foo FFI v0.1.9-rc2 (Issue #473)"),
                    mail("2026-02-06", "[VOTE] Release Foo FFI v0.1.9-rc2 (Issue #473)", "late"),
                ]
            ),
            [("Release Foo FFI v0.1.9-rc2", "result")],
        )

    def test_a_reminder_is_not_a_vote(self):
        self.assertEqual(states([mail("2026-02-01", "[VOTE REMINDER] Release Foo 0.59.2-rc.1 on ATR")]), [])

    def test_a_result_without_the_version(self):
        self.assertEqual(
            states(
                [
                    mail("2026-02-01", "[VOTE] Apache Foo Extras 1.0.0 RC1"),
                    mail("2026-02-02", "[VOTE] Apache Foo Tools 1.0.0 RC1"),
                    mail("2026-02-05", "[RESULT] [VOTE] Apache Foo Extras  RC1"),
                ]
            ),
            [("Apache Foo Extras 1.0.0 RC1", "result"), ("Apache Foo Tools 1.0.0 RC1", "no-result")],
        )

    def test_a_vote_that_was_closed_without_an_outcome(self):
        first = [
            mail("2026-05-01", "[VOTE] 4.3.0 RC0", "a"),
            mail("2026-05-02", "Re: [VOTE] 4.3.0 RC0", "b", "a", body="Let's move on, this vote is now closed."),
        ]
        self.assertEqual(states(first)[0][1], "result")
        self.assertEqual(states([*first, mail("2026-05-03", "[VOTE] 4.3.0 RC1")])[0][1], "replaced")

    def test_a_clear_cancel_wins_over_a_release_date(self):
        self.assertEqual(
            states(
                [
                    mail("2026-05-26", "[VOTE] Release Foo 3.2.2 from 3.2.2rc2", "a"),
                    mail(
                        "2026-05-27",
                        "Re: [VOTE] Release Foo 3.2.2 from 3.2.2rc2",
                        "b",
                        "a",
                        body="I am cancelling this vote due to a display issue.",
                    ),
                ],
                released=[("foo", "3.2.2", "2026-06-05")],
            )[0][1],
            "cancelled",
        )

    def test_a_second_result_mail_does_not_close_an_older_vote(self):
        self.assertEqual(
            states(
                [
                    mail("2026-02-01", "[VOTE] Foo 1.2.0 RC8"),
                    mail("2026-02-10", "[VOTE] Foo 1.2.0 RC11"),
                    mail("2026-02-14", "[RESULT][VOTE] Foo 1.2.0"),
                    mail("2026-02-15", "[RESULT][VOTE] Foo 1.2.0"),
                ]
            ),
            [("Foo 1.2.0 RC8", "replaced"), ("Foo 1.2.0 RC11", "result")],
        )

    def test_the_release_date_must_be_of_the_same_component(self):
        start = [mail("2026-12-24", "[VOTE] Release Foo Kafka 2.0.0 (RC1)")]
        self.assertEqual(states(start, released=[("foo-kafka", "2.0.0", "2026-12-20")])[0][1], "open")
        self.assertEqual(states(start, released=[("foo-kafka", "2.0.0", "2026-12-25")])[0][1], "published")
        self.assertEqual(states(start, released=[("foo-jms", "2.0.0", "2026-12-25")])[0][1], "open")

    def test_the_next_candidate_may_add_a_word_to_the_name(self):
        self.assertEqual(
            states(
                [
                    mail("2026-10-06", "[VOTE] Release Apache Foo MCP 0.1.0 RC1"),
                    mail("2026-12-08", "[VOTE] Release Apache Foo MCP Server 0.1.0 (RC2)"),
                ]
            ),
            [
                ("Release Apache Foo MCP 0.1.0 RC1", "replaced"),
                ("Release Apache Foo MCP Server 0.1.0 (RC2)", "no-result"),
            ],
        )
        main = votes(
            [
                mail("2026-08-01", "[VOTE] Release Apache Foo 5.0.10"),
                mail("2026-09-01", "[VOTE] Release Apache Foo Analytics 0.5.0"),
            ]
        )[-1]
        self.assertEqual((main["state"], main["followed"]), ("no-result", False))

    def test_followed(self):
        v = votes(
            [
                mail("2026-08-01", "[VOTE] Release Foo Bar 1.0.0"),
                mail("2026-08-02", "[CANCEL][VOTE] Release Foo Bar 1.0.0"),
                mail("2026-09-01", "[VOTE] Release Foo Bar 1.0.1"),
                mail("2026-09-05", "[RESULT][VOTE] Release Foo Bar 1.0.1"),
            ]
        )
        self.assertEqual([(x["state"], x["followed"]) for x in v], [("result", False), ("cancelled", True)])

    def test_same_vote_on_two_lists_is_one(self):
        a = mail("2026-12-20", "[VOTE] Release Foo 1.0.0", "x")
        b = {**mail("2026-12-20T12:05", "[VOTE] Release Foo 1.0.0", "y", lst="users"), "message-id": "<x>"}
        self.assertEqual(len(votes([a, b])), 1)

    def test_tool_lists_and_private_mail_are_left_out(self):
        self.assertIsNone(R.digest(mail("2026-12-20", "[VOTE] Release Foo 1.0.0", lst="jira")))
        self.assertIsNone(R.digest({**mail("2026-12-20", "[VOTE] Release Foo 1.0.0"), "private": True}))
        self.assertNotIn("body", R.digest(mail("2026-12-20", "[VOTE] Release Foo 1.0.0")) or {"body": ""})


PMC = {
    "kim": {"name": "Kim Lee", "date": "2020-01-01"},
    "ann": {"name": "Ann B. Ó Neill", "date": "2020-01-01"},
    "bobr": {"name": "Robin Ray", "date": "2020-01-01"},
    "hui": {"name": "Hui Fei", "date": "2026-10-20"},
    "joe": {"name": "Joseph Kessselman", "date": "2020-01-01"},
    "pal": {"name": "Peter Moss", "also": "Gazda", "date": "2020-01-01"},
}


class Counting(unittest.TestCase):
    CALL = "[VOTE] Release Foo 1.0.0 RC1"

    def count(self, *mails, whole=None, raw=None):
        """The votes found when the list shows ``mails``, and opening one gives ``whole`` text."""
        kept = [m for m in map(R.digest, [mail("2026-08-26", self.CALL, "call"), *mails]) if m]
        opened = []

        def fetch(url):
            opened.append(url.partition("id=")[2])
            return {"body": (whole or {}).get(opened[-1], ""), "from_raw": (raw or {}).get(opened[-1])}

        released = [("foo", "1.0.0", "2026-08-30", None, None)]
        R.read_votes_in_full(kept, "foo", released, TODAY, TODAY, PMC, fetch)
        got = R.find_votes(kept, "foo", released, TODAY, TODAY, PMC)[0]
        return got["plus_ones"], got["hours"], opened

    def reply(self, sender, body="+1", mid=None):
        return mail("2026-08-27", f"Re: {self.CALL}", mid or sender, "call", f"{sender} <a...@x.org>", body)

    def test_words_of_a_vote(self):
        for body, want in [
            ("+1", "+1"),
            ("+1 (binding)", "+1"),
            ("\uff0b 1", "+1"),  # typed with a Chinese keyboard
            ("*+1* from me", "+1"),
            ("> I call a vote\n\n+1\n\n- checked", "+1"),
            ("Checked all. My vote: +1.", "+1"),
            ("-1, the build fails", "-1"),
            ("+0", None),
            ("> +1", None),
            ("We have 3 +1 votes", None),
            ("[ ] +1 approve", None),
            ("[x] +1 approve\n[ ] -1 reject", "+1"),
            ("[ ] +1 approve\n[X] -1 reject", "-1"),
            ("[ ] Beta\n[x] General Availability (GA)", "+1"),
            ("[x] Beta\n[ ] General Availability (GA)", None),
            ("Java 1.8+11 works", None),
            ("- 1 typo, not a blocker\n\n+1 (binding)", "+1"),
            ("- 1 more thing: thanks for the docs", None),
            ("Was -1, fixed now: +1", "+1"),
            ("+1\n\nIt would be -1 without the fix", "+1"),
            ("[+1] approve", "+1"),
            ("[+1] approve\n[-1] reject", None),
            ('"+1"', "+1"),
            ("+1000", "+1"),
        ]:
            self.assertEqual(R.cast(body, closing=False), want, body)
        for body, want in [
            ("Passed with +1 Ann, +1 Bob", None),
            ("Closing with my own +1.", "+1"),
            ("+1 from me too", "+1"),
        ]:
            self.assertEqual(R.cast(body, closing=True), want, body)

    def test_names(self):
        for sender, want in [
            ("Kim Lee", "kim"),
            ("Lee, Kim", "kim"),
            ("K. Lee", "kim"),
            ("kim", "kim"),
            ("Ann O\u0301 Neill", "ann"),
            ("Rob Ray", "bobr"),
            ("Kim L", "kim"),
            ("kim.apache.org", "kim"),
            ("Joseph Kesselman", "joe"),
            ("Peter Moss", "pal"),
            ("Gazda", "pal"),
            ("Kim Leeds", None),
            ("Tom Lee", None),
            ("Lee", None),
        ]:
            self.assertEqual(R.member(sender, PMC)[0], want, sender)
        two = {**PMC, "kim2": {"name": "Kimberly Lee", "date": "2020-01-01"}}
        self.assertEqual(R.member("K. Lee", two), (None, True))  # one of them, but which?
        self.assertEqual([R.member(n, two)[0] for n in ("Kim Lee", "Kimberly Lee", "Lee Kim")], ["kim", "kim2", "kim"])

    def test_names_that_are_only_alike(self):
        for a, b, want in [
            ("Xiaoming Li", "Xiaohong Li", 1),
            ("Wei Li", "Li Wei Zhang", 1),
            ("Andy Lee", "Andrew Lee", 1),
            ("Marco Rossi", "Maria Rossi", 1),
            ("Ann Li", "Bo Li", 0),
            ("José García", "Jose Garcia", 3),
            ("Dan Smith", "Daniel Smith", 2),
        ]:
            self.assertEqual(R.alike(R.words(a), R.words(b)), want, (a, b))
        german = {"js": {"name": "Jörg Schmidt", "date": "2020-01-01"}}
        self.assertEqual(R.member("Joerg Schmidt", german)[0], "js")
        got, _, _ = self.count(self.reply("Robert Ray"))
        self.assertEqual((got["members"], got["others"][0]["maybe"]), ([], True))

    def test_only_people_on_the_pmc_by_the_end_of_the_vote_count(self):
        result = mail("2026-08-27T14:00", f"[RESULT]{self.CALL}", "end", body="Passed with 3 +1: Ann, Hui Fei, Zed Moe")
        got, hours, _ = self.count(
            self.reply("Ann O'Neill"), self.reply("Hui Fei"), self.reply("Zed Moe", "+1 (binding)"), result
        )
        self.assertEqual(got["members"], ["Ann B. Ó Neill"])
        self.assertEqual(
            got["others"],
            [
                {"name": "Hui Fei", "joined": "2026-10-20", "says_binding": False, "maybe": False},
                {"name": "Zed Moe", "joined": None, "says_binding": True, "maybe": False},
            ],
        )
        self.assertEqual(hours, 26)

    def test_a_result_can_name_people_whose_mail_was_not_found(self):
        result = mail("2026-08-30", f"[RESULT]{self.CALL}", "end", body="The vote passes")
        text = "The vote passes.\n+1 Ann P. Neill\n+1 bobr\n+1 Kim Lee\n\nThanks to all,\nto everyone\nKim Lee"
        got, _, opened = self.count(result, whole={"end": text})
        self.assertEqual(got["members"], ["Ann B. Ó Neill", "Kim Lee", "Robin Ray"])
        self.assertEqual(opened, ["end"])
        signed = "The vote passes.\n+1 Ann Neill\n+1 bobr\n\nThanks to all,\nto everyone\nKim Lee"
        self.assertEqual(self.count(result, whole={"end": signed})[0]["members"], ["Ann B. Ó Neill", "Robin Ray"])

    def test_a_vote_far_down_in_a_mail_is_read_in_full(self):
        got, _, opened = self.count(self.reply("Ann Neill", "I checked"), whole={"Ann%20Neill": "I checked\n+1"})
        self.assertEqual(got["members"], ["Ann B. Ó Neill"])
        self.assertIn("Ann%20Neill", opened)

    def test_nothing_is_opened_when_three_votes_are_plain(self):
        got, _, opened = self.count(*map(self.reply, ("Ann Neill", "Robin Ray", "Kim Lee")))
        self.assertEqual((len(got["members"]), opened), (3, []))

    def test_votes_after_the_end_are_kept_apart(self):
        result = mail("2026-08-28", f"[RESULT]{self.CALL}", "end", body="Passed")
        later = [
            mail("2026-11-11", f"Re: {self.CALL}", f"late {n}", "call", f"{n} <a@x>", "+1")
            for n in ("Robin Ray", "Hui Fei")
        ]
        got, _, _ = self.count(self.reply("Ann Neill"), self.reply("Hui Fei"), result, *later)
        self.assertEqual((got["members"], got["late"]), (["Ann B. Ó Neill"], ["Hui Fei", "Robin Ray"]))
        self.assertEqual(
            got["others"], [{"name": "Hui Fei", "joined": "2026-10-20", "says_binding": False, "maybe": False}]
        )

    def test_an_apache_address_gives_the_id_when_the_name_does_not(self):
        nick = mail("2026-08-27", f"Re: {self.CALL}", "n", "call", "rainbow <bo...@apache.org>", "+1")
        got, _, _ = self.count(nick, raw={"n": "rainbow <bobr@apache.org>"})
        self.assertEqual((got["members"], got["others"]), (["Robin Ray"], []))
        got, _, _ = self.count(nick, raw={"n": "rainbow <boris@apache.org>"})
        self.assertEqual(
            (got["members"], got["others"]),
            ([], [{"name": "rainbow", "joined": None, "says_binding": False, "maybe": False}]),
        )

    def test_a_vote_not_seen_yet_from_an_apache_address_no_name_fits(self):
        got, _, opened = self.count(
            mail("2026-08-27", f"Re: {self.CALL}", "m", "call", "Mick <bo...@apache.org>", "> a long quote"),
            whole={"m": "> a long quote\n\n+1\n\nChecked"},
            raw={"m": "Mick <bobr@apache.org>"},
        )
        self.assertIn("m", opened)
        self.assertEqual((got["members"], got["others"]), ([PMC["bobr"]["name"]], []))

    def test_a_changed_vote_counts_once(self):
        later = mail("2026-08-28", f"Re: {self.CALL}", "b", "call", "Robin Ray <a@x>", "-1, it is broken")
        self.assertEqual(self.count(self.reply("Robin Ray"), later)[0]["members"], [])

    def test_ldap_says_who_is_on_the_pmc(self):
        answers = {
            R.LDAP: {"projects": {"foo": {"owners": ["pal", "new"], "members": ["pal", "new", "gone"]}}},
            R.PEOPLE: {"people": {"pal": {"name": "Peter Moss"}, "new": {"name": "New One"}}},
            R.COMMITTEE_INFO: {
                "committees": {
                    "foo": {
                        "roster": {
                            "pal": {"name": "Gazda", "date": "2020-01-01"},
                            "gone": {"name": "Gone Two", "date": "2019-01-01"},
                        }
                    }
                }
            },
        }
        self.assertEqual(
            R.rosters(answers.__getitem__)["foo"],
            {
                "pal": {"name": "Peter Moss", "also": "Gazda", "date": "2020-01-01"},
                "new": {"name": "New One", "also": None, "date": ""},
            },
        )

    def test_the_caller_is_named_unless_they_voted(self):
        got, _, _ = self.count(self.reply("Ann Neill"))
        self.assertEqual((got["members"], got["caller"]), (["Ann B. Ó Neill"], "Kim Lee"))
        got, _, _ = self.count(self.reply("Ann Neill"), self.reply("Kim Lee"))
        self.assertIsNone(got["caller"])

    def test_who_calls_a_vote_binding(self):
        for body, want in [
            ("+1 (binding)", True),
            ("+1 binding", True),
            ("+1 (non-binding)", False),
            ("+1", False),
            ("+1 from me (binding)", True),
            ("Binding +1", True),
            ("Non-binding +1", False),
        ]:
            self.assertEqual(R.digest(self.reply("Zed", body))["binding"], want, body)

    def test_a_vote_that_says_the_candidate_passed_tests(self):
        texts = (
            "+1 (binding)\n\nThe release candidate passed all my tests.",
            "+1. RC1 passes our tests",
            "+1 The release was successful",
        )
        got, _, _ = self.count(*map(self.reply, ("Ann Neill", "Robin Ray", "Peter Moss"), texts))
        self.assertEqual(len(got["members"]), 3)

    def test_a_result_counts_only_those_it_lists_in_favour(self):
        roster = {**PMC, "will": {"name": "William Stone", "date": "2020-01-01"}}
        for text, want in [
            ("Passed.\n+1 Ann Neill\n+1 Robin Ray\n-1 William Stone", ["ann", "bobr"]),
            ("Passed. We will announce soon.\nThanks to Ann Neill and Robin Ray", []),
            ("Binding +1:\n - Ann Neill\n - bobr\n\nNon-binding +1:\n - Peter Moss", ["ann", "bobr"]),
            ("3 +1 and no -1 votes:\n* Ann Neill\n* Robin Ray\n* will", ["ann", "bobr", "will"]),
            ("Ann Neill +1 (binding)\nPeter Moss +1 (non-binding)\nWilliam Stone +1", ["ann", "will"]),
            ("Passed with 3 +1s.\nVotes (Apache IDs)\nann\nbobr", ["ann", "bobr"]),  # Pekko
            ("3 +1 bindings\nann will bobr\nwill Peter do it?", ["ann", "bobr", "will"]),  # Doris
            ("Votes from Ann Neill, Robin Ray and Peter Moss", ["ann", "bobr", "pal"]),
            ("+1 votes: Ann Neill, will\n0 votes: Peter Moss\n\nCheers\nRobin Ray", ["ann", "will"]),
        ]:
            self.assertEqual(sorted(R.named_in(text, roster, set())), want, text)

    def test_a_result_does_not_undo_a_vote_against(self):
        result = mail("2026-08-30", f"[RESULT]{self.CALL}", "end", body="The vote passes")
        whole = {"end": "The vote passes\n+1 Ann Neill\n+1 Robin Ray", "Robin%20Ray": "-1, broken"}
        got, _, _ = self.count(self.reply("Robin Ray", "-1, broken"), result, whole=whole)
        self.assertEqual(got["members"], ["Ann B. Ó Neill"])

    def test_a_callers_own_result_is_their_last_word(self):  # as in Airflow, where a -1 was for one provider
        result = mail("2026-08-30", f"[RESULT]{self.CALL}", "end", body="The vote passes")
        whole = {"end": "The vote passes\n+1 Ann Neill\n+1 Kim Lee", "Kim%20Lee": "-1 (binding) for foo-extras"}
        got, _, _ = self.count(self.reply("Kim Lee", "-1 (binding) for foo-extras"), result, whole=whole)
        self.assertEqual(got["members"], ["Ann B. Ó Neill", "Kim Lee"])

    def test_a_mail_that_cannot_be_read_leaves_the_vote_unknown(self):
        mails = (mail("2026-08-26", self.CALL, "call"), self.reply("Ann Neill", "I checked"))
        kept = [m for m in map(R.digest, mails) if m]
        released = [("foo", "1.0.0", "2026-08-30", None, None)]

        def broken(url):
            raise OSError("timeout")

        self.assertEqual(R.read_votes_in_full(kept, "foo", released, TODAY, TODAY, PMC, broken), "timeout")
        self.assertIsNone(R.find_votes(kept, "foo", released, TODAY, TODAY, PMC)[0]["plus_ones"])

    def test_no_address_is_kept(self):
        for sender in ("zed@example.com", "<zed@example.com>", '"zed@example.com" <zed@example.com>'):
            kept = R.digest(mail("2026-08-27", self.CALL, sender=sender))
            self.assertNotIn("example", json.dumps(kept))
            self.assertRegex(kept["sender"], r"^\(no name \w{4}\)$")

    def test_a_caller_who_votes_against_is_not_counted(self):
        got, _, _ = self.count(self.reply("Kim Lee", "-1, I found a bug"))
        self.assertIsNone(got["caller"])

    def test_only_the_last_candidate_is_counted(self):
        mails = [mail("2026-08-20", "[VOTE] Release Foo 1.0.0 RC0"), mail("2026-08-26", self.CALL)]
        kept = [m for m in map(R.digest, mails) if m]
        released = [("foo", "1.0.0", "2026-08-30", None, None)]
        R.read_votes_in_full(kept, "foo", released, TODAY, TODAY, PMC, lambda url: {"body": ""})
        got = R.find_votes(kept, "foo", released, TODAY, TODAY, PMC)
        self.assertEqual([v["plus_ones"] is None for v in got], [False, True])

    def test_votes_that_led_to_no_release_are_not_counted(self):
        self.assertIsNone(votes([mail("2026-08-26", self.CALL)])[0]["plus_ones"])

    def test_a_vote_that_passed_counts_without_a_catalogue_entry(self):
        def counted(end, whole=None, subject="[RESULT] "):
            mails = [
                mail("2026-08-20", self.CALL, "call"),
                mail("2026-08-24", subject + self.CALL, "end", "call", body=end),
            ]
            kept = [m for m in map(R.digest, mails) if m]
            R.read_votes_in_full(kept, "foo", [], TODAY, TODAY, PMC, lambda url: {"body": whole or end})
            return R.find_votes(kept, "foo", [], TODAY, TODAY, PMC)[0]["plus_ones"]

        self.assertEqual(counted("The vote passes.")["members"], [])
        self.assertEqual(
            counted("Hello all", "Hello all\nThe vote passes.\n+1 Ann Neill")["members"], ["Ann B. Ó Neill"]
        )
        # Nothing says that these led to a release.
        self.assertIsNone(counted("Not enough votes were cast, so we will not release this."))
        self.assertIsNone(counted("I am closing this vote.", subject="Re: "))


class Gaps(unittest.TestCase):
    def test_usual_gap(self):
        c = R.cadence(
            ["2026-01-01", "2026-01-03", "2026-02-01", "2026-03-01", "2026-04-01", "2026-05-01", "2026-05-01"], TODAY
        )
        self.assertEqual((c["releases"], c["usual_gap_days"], c["last"]), (5, 30, "2026-05-01"))

    def test_too_few(self):
        c = R.cadence(["2026-01-01", "2010-01-01"], TODAY)
        self.assertEqual((c["releases"], c["usual_gap_days"], c["last"]), (1, None, "2026-01-01"))
        self.assertIsNone(R.cadence([], TODAY)["last"])


class Files(unittest.TestCase):
    def test_companions(self):
        doc = {
            "status": "released",
            "released": "2023-01-13T00:00:00Z",
            "artifacts": [
                {"artifact_path": "a.tgz", "signature_path": "a.tgz.asc", "checksum_path": "a.tgz.sha512"},
                {"artifact_path": "b.tgz", "signature_path": None, "checksum_path": "b.tgz.md5"},
                {"artifact_path": "c.tgz", "signature_path": "c.tgz.sig", "checksum_path": None},
                {"artifact_path": "d.tgz", "signature_path": "d.tgz.asc", "checksum_path": "d.tgz.mds"},
            ],
        }
        got = R.check_release(doc)
        self.assertEqual(got["packages"], 4)
        self.assertEqual(
            got["problems"], {"no_signature": ["b.tgz", "c.tgz"], "no_checksum": ["c.tgz"], "old_checksum": ["b.tgz"]}
        )

    def test_pom_files_are_not_packages(self):
        self.assertEqual(
            R.check_release(
                {
                    "status": "released",
                    "artifacts": [{"artifact_path": "a.pom", "signature_path": None, "checksum_path": None}],
                }
            )["packages"],
            0,
        )

    def test_an_unexpected_file_is_an_error(self):
        with self.assertRaises(ValueError):
            R.check_release({"status": "released", "artifacts": [{"artifact_path": "a.tgz"}]})


def listed(releases):
    return {"released": [(*r, None, None) for r in releases], "current": [r[:2] for r in releases]}


class Web:
    """Stands in for the public sites. Unknown addresses fail, as when a site is down."""

    def __init__(self, mails=(), releases=(("foo", "1.0.0", "2026-10-20"),), down=()):
        self.mails, self.releases, self.down, self.asked = list(mails), releases, down, []
        self.bodies, self.archived = {}, set()
        self.files = {"artifact_path": "a.tgz", "signature_path": None, "checksum_path": "a.tgz.sha512"}

    def __call__(self, url):
        self.asked.append(url)
        if any(d in url for d in self.down):
            raise OSError("down")
        if "email.lua" in url:
            return {"body": self.bodies[url.split("id=")[1]]}
        if "stats.lua" in url:
            word = url.split("header_subject=")[1]
            hit = [m for m in self.mails if word in m["subject"].lower()]
            return {"emails": hit or {}, "hits": len(hit)}
        if "/api/catalog/project/" in url:
            return {
                "versions": [
                    {
                        "version": v,
                        "status": "archived" if v in self.archived else "released",
                        "released": f"{d}T00:00:00Z",
                        "artifacts": [self.files],
                    }
                    for p, v, d in self.releases
                    if url.endswith(f"/{p}") and v != "gone"
                ]
            }
        raise AssertionError(url)


class Projects(unittest.TestCase):
    def run_one(self, web, data_dir, today=TODAY, **options):
        return R.update_project("foo", "Foo", listed(web.releases), data_dir, web, today, today, **options)

    def test_good_run(self):
        with tempfile.TemporaryDirectory() as d:
            web = Web([mail("2026-10-11", "[VOTE] 1.0.0 RC1")])
            doc = self.run_one(web, Path(d))
            self.assertEqual(json.loads((Path(d) / "foo.json").read_text()), doc)
        self.assertEqual((doc["schema"], doc["status"]), (1, "ok"))
        self.assertEqual(doc["votes"]["list"][0]["state"], "published")
        self.assertEqual(
            doc["files"]["no_signature"],
            [
                {
                    "release": "foo 1.0.0",
                    "released": "2026-10-20",
                    "checked": "2026-12-26",
                    "count": 1,
                    "files": ["a.tgz"],
                    "source": "https://release-catalog.apache.org/foo/1.0.0/",
                }
            ],
        )
        self.assertEqual(doc["cadence"]["last"], "2026-10-20")

    def test_no_current_release_is_not_a_clean_check(self):
        with tempfile.TemporaryDirectory() as d:
            doc = self.run_one(Web(releases=()), Path(d))
        self.assertEqual((doc["files"]["status"], doc["files"]["packages"]), ("missing", None))

    def test_a_release_without_a_file_list_is_counted_but_is_not_a_failure(self):
        web = Web(releases=(("foo", "1.0.0", "2026-10-20"), ("foo", "gone", "2026-10-21")))

        with tempfile.TemporaryDirectory() as d:
            doc = self.run_one(web, Path(d))
        self.assertEqual((doc["status"], doc["files"]["unread"], doc["files"]["releases"]), ("ok", 1, 1))

    def test_no_dated_release_gives_no_gap(self):
        with tempfile.TemporaryDirectory() as d:
            doc = self.run_one(Web(releases=()), Path(d))
        self.assertEqual((doc["status"], doc["cadence"]["status"]), ("ok", "missing"))

    def test_a_site_that_was_never_read_is_missing_not_zero(self):
        with tempfile.TemporaryDirectory() as d:
            doc = self.run_one(Web(down=["lists.apache.org"]), Path(d))
        self.assertEqual((doc["status"], doc["votes"]["status"]), ("degraded", "missing"))
        self.assertEqual(doc["detail"], "the list archive could not be read")
        with tempfile.TemporaryDirectory() as d:
            doc = self.run_one(Web(releases=(), down=["lists.apache.org"]), Path(d))
        self.assertEqual(
            (doc["status"], doc["failed"], doc["detail"]), ("missing", True, "the list archive could not be read")
        )
        self.assertNotIn("list", doc["votes"])

    def test_a_committee_that_is_not_in_the_catalog(self):
        def web(url):
            if "stats.lua" in url:
                return {"emails": {}, "hits": 0}
            raise urllib.error.HTTPError(url, 404, "Not Found", Message(), None)

        with tempfile.TemporaryDirectory() as d:
            doc = R.update_project("foo", "Foo", listed([]), Path(d), web, TODAY, TODAY)
        self.assertEqual((doc["status"], doc["files"]["status"], doc["detail"]), ("ok", "missing", None))

    def test_a_failed_refresh_keeps_old_data(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_one(Web([mail("2026-10-11", "[VOTE] 1.0.0 RC1")]), Path(d), date(2026, 12, 20))
            doc = self.run_one(Web(down=["lists.apache.org"]), Path(d))
        self.assertEqual(
            (doc["votes"]["status"], doc["votes"]["checked"], len(doc["votes"]["list"])), ("degraded", "2026-12-20", 1)
        )
        self.assertIn("not all vote mail could be read (", doc["detail"])

    def test_later_runs_ask_only_for_new_mail(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_one(Web(), Path(d), date(2026, 12, 20))
            web = Web()
            self.run_one(web, Path(d))
        self.assertIn("dfr%3D2026-12-15%7Cdto%3D2026-12-27", next(u for u in web.asked if "stats.lua" in u))

    def test_before_no_result_the_last_mails_are_read_in_full_once(self):
        web = Web(
            [
                mail("2026-10-11", "[VOTE] 9.0.0 RC1", "a"),
                mail("2026-10-15", "Re: [VOTE] 9.0.0 RC1", "b", "a", body="Hello all"),
                mail("2026-10-16", "Re: [VOTE] 9.0.0 RC1", "c", "a", sender="Ann <a@x>", body="Thanks"),
            ]
        )
        web.bodies = {"b": "Hello all\n\nThe vote has passed.", "c": "Thanks"}
        with tempfile.TemporaryDirectory() as d:
            first = self.run_one(web, Path(d))
            web.asked.clear()
            second = self.run_one(web, Path(d))
        self.assertEqual([x["votes"]["list"][0]["state"] for x in (first, second)], ["result", "result"])
        self.assertFalse([u for u in web.asked if "email.lua" in u])

    def test_a_vote_whose_mails_could_not_be_read_marks_the_part(self):
        web = Web(
            [mail("2026-10-11", "[VOTE] 9.0.0 RC1", "a"), mail("2026-10-15", "Re: [VOTE] 9.0.0 RC1", "b", "a")],
            down=["email.lua"],
        )
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_one(web, Path(d))["votes"]["status"], "degraded")

    def test_cut_off_answers_are_errors(self):
        web = Web()
        with self.assertRaises(ValueError):
            R.fetch_votes(lambda u: {"emails": [], "hits": 3}, "foo.apache.org", TODAY, TODAY)
        self.assertEqual(web.asked, [])

    def reads(self, *runs, **files):
        """How often each run, (today, recheck), asks for the files of one release."""
        with tempfile.TemporaryDirectory() as d:
            counts = []
            for today, recheck in runs:
                web = Web()
                web.files |= files
                self.run_one(web, Path(d), today, recheck=recheck)
                counts.append(sum("/api/catalog/" in u for u in web.asked))
        return counts

    def test_files_with_a_problem_are_read_again_after_some_weeks(self):
        first, days = date(2026, 12, 1), R.RECHECK_DAYS
        later = [(first + timedelta(days=n), days) for n in (0, days - 1, days, days + 1)]
        self.assertEqual(self.reads(*later), [1, 0, 1, 0])

    def test_a_refresh_of_one_project_leaves_known_problems_unless_told(self):
        first, later = date(2026, 1, 1), date(2026, 12, 1)
        self.assertEqual(self.reads((first, None), (later, None), (later, 0), (later, 0)), [1, 0, 1, 1])

    def test_complete_files_are_never_read_again(self):
        first, later = date(2025, 1, 1), date(2026, 12, 1)
        self.assertEqual(self.reads((first, 20), (later, 20), (later, 1), signature_path="a.tgz.asc"), [1, 0, 0])

    def test_a_release_that_only_the_catalog_calls_archived_is_looked_at_again(self):
        with tempfile.TemporaryDirectory() as d:
            for today, reads in ((date(2026, 11, 1), 1), (date(2026, 12, 1), 1), (date(2026, 12, 2), 0)):
                web = Web()
                web.files["signature_path"] = "a.tgz.asc"
                web.archived = {"1.0.0"} if today.month == 11 else set()
                doc = self.run_one(web, Path(d), today)
                self.assertEqual(sum("/api/catalog/" in u for u in web.asked), reads)
        self.assertEqual(doc["files"]["releases"], 1)

    def test_a_broken_answer_keeps_old_findings(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_one(Web(), Path(d), date(2026, 12, 20))
            web = Web()
            del web.files["checksum_path"]
            doc = self.run_one(web, Path(d), recheck=0)
        self.assertEqual((doc["files"]["status"], len(doc["files"]["no_signature"])), ("degraded", 1))

    def test_a_new_release_shows_which_older_ones_are_archived(self):
        with tempfile.TemporaryDirectory() as d:
            first = self.run_one(Web(), Path(d), date(2026, 12, 20), recheck=None)
            web = Web(releases=(("foo", "1.0.0", "2026-10-20"), ("foo", "1.1.0", "2026-12-25")))
            web.archived = {"1.0.0"}
            doc = self.run_one(web, Path(d), recheck=None)
        self.assertEqual([f["release"] for f in first["files"]["no_signature"]], ["foo 1.0.0"])
        self.assertEqual(
            [(f["release"], f["checked"]) for f in doc["files"]["no_signature"]], [("foo 1.1.0", "2026-12-26")]
        )

    def test_a_catalog_that_cannot_be_read_keeps_old_findings(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_one(Web(), Path(d), date(2026, 12, 20))
            doc = self.run_one(Web(down=["/api/catalog/"]), Path(d), recheck=1)
        self.assertEqual(
            (doc["files"]["status"], doc["files"]["unread"], len(doc["files"]["no_signature"])), ("degraded", 0, 1)
        )
        self.assertEqual(doc["detail"], "the files of 1 release could not be read")

    def test_no_answer_from_atr_keeps_old_data(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_one(Web(), Path(d), date(2026, 12, 20))
            doc = R.update_project("foo", "Foo", None, Path(d), Web(), TODAY, None)
        self.assertEqual([doc[p]["status"] for p in ("files", "cadence")], ["degraded", "degraded"])
        self.assertEqual(doc["detail"], "the release catalog could not be read")  # once, not for each part
        self.assertEqual(doc["cadence"]["checked"], "2026-12-20")

    def test_a_cache_from_before_atr_still_works(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_one(Web(), Path(d), date(2026, 12, 20))
            path = Path(d) / "_cache/foo.json"
            cache = json.loads(path.read_text())
            cache["released"]["list"] = [["foo", "1.0.0", "2026-10-20"]]
            path.write_text(json.dumps(cache))
            doc = R.update_project(
                "foo", "Foo", None, Path(d), Web([mail("2026-10-11", "[VOTE] 1.0.0 RC1")]), TODAY, None
            )
        self.assertEqual(doc["votes"]["list"][0]["state"], "published")


class AtrIndex(unittest.TestCase):
    """Rows as releases.apache.org gave them on 2026-12-27, cut down to the fields that are used."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.asked = Path(tmp.name), []
        self.addCleanup(setattr, R, "ATR_ROWS", R.ATR_ROWS)
        R.ATR_ROWS = 2

        def row(p, v, d, archived=False, resolved=None, thread=None):
            return {
                "key": f"{p}-{v}",
                "project_key": p,
                "version": v,
                "released": f"{d}T00:00:00Z",
                "is_archived": archived,
                "vote_resolved": resolved,
                "vote_thread_url": thread,
            }

        self.thread = "https://lists.apache.org/thread/g2p7trpwxc5sf0m4fqbzv6j4yyolq0gm"
        self.rows = [
            row("logging-flume-http", "2.0.0", "2026-12-25", False, "2026-12-25T21:17:49.395612Z", self.thread),
            row("samza", "1.8.0", "2023-01-13"),
            row("samza", "1.5.1", "2020-08-28", True),
        ]
        self.owners = {"samza": "samza", "logging-flume-http": "logging"}

    def fetch(self, url):
        self.asked.append(url)
        if url.endswith("/api/projects/list"):
            return {"projects": [{"key": k, "committee_key": c} for k, c in self.owners.items()]}
        start = int(url.split("offset=")[1])
        return {"count": len(self.rows), "data": self.rows[start : start + 2]}

    def test_all_pages_are_read_and_kept_for_the_day(self):
        got = R.atr_index(self.fetch, self.dir, TODAY)
        self.assertEqual(
            got["samza"],
            {
                "released": [
                    ("samza", "1.8.0", "2023-01-13", None, None),
                    ("samza", "1.5.1", "2020-08-28", None, None),
                ],
                "current": [("samza", "1.8.0")],
            },
        )
        self.assertEqual(
            got["logging"]["released"], [("logging-flume-http", "2.0.0", "2026-12-25", "2026-12-25", self.thread)]
        )
        self.assertEqual(len(self.asked), 3)
        self.assertEqual(R.atr_index(self.fetch, self.dir, TODAY), got)
        self.assertEqual(len(self.asked), 3)

    def test_an_answer_that_is_cut_off_is_an_error(self):
        whole = self.fetch
        with self.assertRaisesRegex(ValueError, "2 of 3"):
            R.atr_index(lambda u: {"count": 3, "data": []} if "offset=2" in u else whole(u), self.dir, TODAY)
        self.assertFalse((self.dir / "_cache/_atr.json").exists())

    def later(self, days=1, **options):
        """What a later day's run asks for, and what it finds."""
        self.asked.clear()
        got = R.atr_index(self.fetch, self.dir, TODAY + timedelta(days=days), **options)
        return got, sum("/releases/list" in u for u in self.asked)

    def test_a_later_day_reads_only_the_newest_releases(self):
        R.atr_index(self.fetch, self.dir, TODAY)
        self.rows.insert(
            0, {**self.rows[1], "key": "samza-1.9.0", "version": "1.9.0", "released": "2026-12-27T00:00:00Z"}
        )
        got, pages = self.later()
        self.assertEqual(pages, 1)
        self.assertEqual([r[1] for r in got["samza"]["released"]], ["1.9.0", "1.8.0", "1.5.1"])
        self.assertEqual(got["samza"]["current"], [("samza", "1.9.0"), ("samza", "1.8.0")])

    def test_all_pages_are_read_when_the_number_does_not_fit(self):
        R.atr_index(self.fetch, self.dir, TODAY)
        removed = self.rows.pop()
        got, pages = self.later()
        self.assertEqual((pages, len(got["samza"]["released"])), (1, 1))
        self.rows += [removed, {**removed, "key": "samza-1.5.0", "version": "1.5.0"}]
        self.assertEqual(self.later(2)[1], 2)

    def test_all_pages_are_read_now_and_then(self):
        R.atr_index(self.fetch, self.dir, TODAY)
        self.assertEqual([self.later(n)[1] for n in (R.WHOLE_DAYS - 1, R.WHOLE_DAYS, R.WHOLE_DAYS + 1)], [1, 2, 1])
        self.assertEqual(self.later(2 * R.WHOLE_DAYS + 1, whole_days=R.WHOLE_DAYS_ONE)[1], 1)

    def test_a_copy_from_before_this_was_whole(self):
        R.atr_index(self.fetch, self.dir, TODAY)
        path = self.dir / "_cache/_atr.json"
        kept = json.loads(path.read_text())
        del kept["whole"]
        path.write_text(json.dumps(kept))
        self.assertEqual(self.later()[1], 1)

    def test_a_refresh_on_the_same_day_does_not_put_off_reading_all(self):
        R.atr_index(self.fetch, self.dir, TODAY)
        days = R.WHOLE_DAYS + 5
        self.assertEqual(self.later(days, whole_days=R.WHOLE_DAYS_ONE)[1], 1)
        self.assertEqual([self.later(days)[1], self.later(days)[1]], [2, 0])

    def test_a_new_release_that_was_archived_is_not_current(self):
        R.atr_index(self.fetch, self.dir, TODAY)
        self.rows[1]["is_archived"] = True
        self.assertEqual(self.later()[0]["samza"]["current"], [])

    def test_a_component_can_move_to_another_committee(self):
        self.owners["samza"] = "incubator"
        R.atr_index(self.fetch, self.dir, TODAY)
        self.owners["samza"] = "samza"
        self.assertEqual(len(self.later()[0]["samza"]["released"]), 2)

    def test_a_vote_that_ended_in_atr_has_a_result(self):
        m = mail("2026-12-01", "[VOTE] Release Foo 3.0 RC1", "abc")
        source = R.thread_url(R.digest(m) or {})
        plain = votes([m], [("foo", "3.0", "2026-12-05", None, None)])[0]
        self.assertEqual(plain["state"], "published")
        got = votes([m], [("foo", "3.0", "2026-12-05", "2026-12-04", source)])[0]
        self.assertEqual((got["state"], got["ended"], got["end_source"]), ("result", "2026-12-04", source))


class DownloadArea(unittest.TestCase):
    LINES = (
        "drwxr-xr-x 2 www-data www-data 4096 2026-11-05 10:00 UTC ./foo/js-0.3.0",
        "-rw-r--r-- 1 www-data www-data 99 2026-11-01 10:00 UTC ./foo/js/foo-js-0.3.0-RC1-src.tgz",
        "-rw-r--r-- 1 www-data www-data 99 2026-11-01 10:00 UTC ./foo/js/foo-js-0.4.0-src.tgz.asc",
        "-rw-r--r-- 1 www-data www-data 99 2020-11-01 10:00 UTC ./foo/old/foo-9.9.0.tgz",
        "-rw-r--r-- 1 www-data www-data 99 2026-11-01 10:00 UTC ./incubator/bar/bar-1.0.0-M1.tgz",
    )

    def files(self):
        return R.listed_files(gzip.compress("\n".join(self.LINES).encode()), "2025-11-26")

    def find(self, version, started="2026-11-03", pid="foo"):
        return R.find_download({"versions": [version], "started": started}, self.files()[pid])

    def test_reading_the_list(self):
        found = {"foo": [["2026-11-01", "js/foo-js-0.3.0-RC1-src.tgz"]], "bar": [["2026-11-01", "bar-1.0.0-M1.tgz"]]}
        self.assertEqual(self.files(), found)
        with self.assertRaises(ValueError):
            R.listed_files(gzip.compress(b"<html>"), "2025-11-26")

    def test_finding_a_version(self):
        self.assertTrue(self.find("0.3.0"))
        self.assertTrue(self.find("0.3"))
        self.assertTrue(self.find(R.plain_version("1.0.0-M1"), pid="bar"))
        for other in ("0.3.1", "3.0", "0.3.0.1", "0", "0.4.0"):
            self.assertIsNone(self.find(other), other)
        self.assertTrue(self.find("0.3.0", "2026-12-01"))  # it was in the dev area for a month
        self.assertIsNone(self.find("0.3.0", "2026-12-02"))  # another component, earlier

    def run_one(self, mails, get, folder):
        downloads = R.Downloads(get, Path(folder), TODAY)
        doc = R.update_project("foo", "Foo", listed([]), Path(folder), Web(mails), TODAY, TODAY, downloads=downloads)
        return doc["votes"]["no_downloads"], [v.get("download", "-") for v in doc["votes"]["list"]]

    def test_only_the_last_vote_that_passed_is_looked_for(self):
        def voted(version, day):
            start = mail(day, f"[VOTE] Release Foo JS {version}")
            return start, mail(day, f"[RESULT] [VOTE] Release Foo JS {version}", parent=start["mid"])

        packed = gzip.compress("\n".join(self.LINES).encode())
        get = mock.Mock(return_value=packed)
        older, lost, found = voted("0.2.0", "2026-10-01"), voted("0.5.0", "2026-11-03"), voted("0.3.0", "2026-11-03")
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_one([*older, *lost], get, d), (None, [None, "-"]))
            self.assertEqual(self.run_one(found, get, d + "/b")[1], ["js/foo-js-0.3.0-RC1-src.tgz"])
            self.assertEqual(self.run_one(found, get, d + "/b")[1], ["js/foo-js-0.3.0-RC1-src.tgz"])
            self.assertEqual(get.call_count, 2)  # kept for the day
            self.assertEqual(self.run_one(voted("0.5.0", "2026-12-20"), get, d + "/c"), (None, ["-"]))  # too new
            self.assertEqual(get.call_count, 2)  # not read if no vote needs it

    def test_a_list_that_cannot_be_read_is_not_a_missing_release(self):
        start = mail("2026-11-03", "[VOTE] Release Foo JS 0.5.0")
        mails = [start, mail("2026-11-05", "[RESULT] [VOTE] Release Foo JS 0.5.0", parent=start["mid"])]
        for get in (
            mock.Mock(side_effect=OSError("down")),
            mock.Mock(return_value=gzip.compress(b"x")),
            lambda _: b"x",
        ):
            with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()):
                why, looked = self.run_one(mails, get, d)
            self.assertIn("could not be read", why)
            self.assertEqual(looked, ["-"])


class Run(unittest.TestCase):
    def test_what_each_command_reads_again(self):
        index = mock.Mock(return_value={})
        for options, whole_days, recheck in (
            (["--project", "foo"], R.WHOLE_DAYS_ONE, None),
            (["--project", "foo", "--recheck"], R.WHOLE_DAYS_ONE, 0),
            (["--group", "1"], R.WHOLE_DAYS, R.RECHECK_DAYS),
        ):
            answer = [{"id": "foo", "name": "Apache Foo", "reporting": 1}]
            with (
                tempfile.TemporaryDirectory() as folder,
                mock.patch.object(R, "Access", return_value=mock.Mock(json=lambda url, a=answer: a)),
                mock.patch.object(R, "atr_index", index),
                mock.patch.object(R, "update_project", return_value={"status": "ok"}) as update,
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                R.main([*options, "--cache-dir", folder])
            self.assertEqual((index.call_args.args[-1], update.call_args.args[-1]), (whole_days, recheck), options)

    def test_a_first_run_that_reads_nothing_ends_with_an_error_code(self):
        def answer(url):
            if url == R.COMMITTEES:
                return [{"id": "foo", "name": "Apache Foo"}]
            raise OSError("no route")

        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(R, "Access", return_value=mock.Mock(json=answer)),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(R.main(["--project", "foo", "--cache-dir", folder]), 1)


if __name__ == "__main__":
    unittest.main()
