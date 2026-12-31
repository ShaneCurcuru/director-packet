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
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))
import report_history as R

REPORT = """## Description:
Same words every time.
## Project Status:
Current project status: {state}
Issues for the board: none
## Membership Data:
- No new PMC members. Last addition was Ann B. on 2020-02-13.
- {committer}
## Project Activity:
{activity}"""
QUIET = "No new committers. Last addition was Cy D on 2024-04-21."


def page(*meetings, decisions=""):
    out = '<h2 id="decisions">x</h2><table>' + decisions + '</table><h2 id="reports">Reports</h2>'
    for day, body in meetings:
        out += (
            f'<h3 id="{day}"><a href="2026/m.html#section-7">{day}</a> &mdash; Pat Q'
            f'<a class="headerlink" href="#x">&para;</a></h3>\n<pre>{body}</pre>'
        )
    return out + "<footer>"


def report(state="Dormant", committer=QUIET, activity="Little happened."):
    return REPORT.format(state=state, committer=committer, activity=activity)


ENTRY = {"name": "Foo", "href": "Foo.html"}
TODAY = date(2026, 12, 24)


class FollowUps(unittest.TestCase):
    MINUTES = """<pre> 1. Call to order
10. Review Outstanding Action Items

    * Kim Lee: Follow up with the Foo PMC. The 2.0 vote
               had two binding +1s.
          [ Foo 2026-09-16 (created by Ann Neill) ]
          Status: Completed. email sent /
                  PMC responded
                  * https://lists.apache.org/thread/x

    * Jos&eacute; Ray: pursue roll call
          [ HTTP Server 2026-04-15 ]
          Status:

11. Unfinished Business
</pre>"""

    def test_a_file_whose_follow_ups_did_not_change_is_left_alone(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            minutes = {"2026-11-18": {"source": "https://x.org/m", "items": []}}
            (folder / "foo.json").write_text('{"project": "foo"}')
            R.add_follow_ups(folder, minutes, date(2026, 12, 30))
            self.assertEqual(json.loads((folder / "foo.json").read_text())["follow_ups"], [])
            with mock.patch.object(R, "write_json") as write:
                R.add_follow_ups(folder, minutes, date(2026, 12, 30))
                write.assert_not_called()
                R.add_follow_ups(folder, None, date(2026, 12, 30))
                write.assert_called_once()

    def test_follow_ups_in_the_minutes(self):
        got = R.parse_follow_ups(self.MINUTES)
        self.assertEqual(
            [(f["project"], f["owner"], f["report"]) for f in got],
            [("foo", "Kim Lee", "2026-09-16"), ("httpd", "José Ray", "2026-04-15")],
        )
        self.assertEqual(got[0]["text"], "Follow up with the Foo PMC. The 2.0 vote had two binding +1s.")
        self.assertEqual(got[0]["status"], "Completed. email sent / PMC responded * https://lists.apache.org/thread/x")
        self.assertEqual(got[1]["status"], "")
        self.assertEqual(R.parse_follow_ups("<pre>nothing</pre>"), [])

    def test_the_newest_minutes_give_the_status(self):
        item = {"project": "foo", "owner": "Kim", "text": "roll call", "report": "2026-08-19"}
        minutes = {
            "2026-10-21": {"source": "oct", "items": [{**item, "status": "Done"}]},
            "2026-09-16": {
                "source": "sep",
                "items": [{**item, "status": ""}, {**item, "project": "bar", "status": ""}],
            },
        }
        got = R.follow_ups("foo", minutes, "2026-01-01")
        self.assertEqual([(f["status"], f["minutes"], f["source"]) for f in got], [("Done", "2026-10-21", "oct")])

    def test_minutes_are_read_once_and_a_failure_is_not_an_empty_list(self):
        asked = []

        def fetch(url):
            if url == R.CALENDAR:
                return 200, calendar, None
            asked.append(url)
            if "2026_10" in url:
                raise OSError("busy")
            return 200, self.MINUTES, None

        # No project was collected for these months, and the oldest meeting is more than a year ago.
        days = ("2026_10_21", "2026_09_16", "2024_01_17")
        calendar = "".join(f'<a href="../records/minutes/{d[:4]}/board_minutes_{d}.txt">x</a>' for d in days)
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            for _ in range(2):
                minutes, complete = R.read_minutes(data, fetch, date(2026, 12, 30))
                self.assertEqual((list(minutes or {}), complete), (["2026-09-16"], False))
                self.assertEqual((minutes or {})["2026-09-16"]["source"], f"{R.BASE}2026/board_minutes_2026_09_16.html")
            september, october = (f"{R.BASE}2026/board_minutes_2026_{d}.html" for d in ("09_16", "10_21"))
            self.assertEqual(asked, [september, october, october])
            calendar = "a new layout"
            minutes, complete = R.read_minutes(data, fetch, date(2026, 12, 30))
            self.assertEqual((list(minutes or {}), complete), (["2026-09-16"], False))


class Parsing(unittest.TestCase):
    def test_missing_and_filed(self):
        m = R.parse_project(page(("2026-10-21", "No report was submitted."), ("2026-09-16", report())))["meetings"]
        self.assertEqual(m["2026-10-21"]["kind"], "missing")
        self.assertNotIn("state", m["2026-10-21"])
        filed = m["2026-09-16"]
        self.assertEqual(filed["state"]["key"], "dormant")
        self.assertEqual(filed["reporter"], "Pat Q")
        self.assertEqual(filed["last_pmc_addition"], {"name": "Ann B.", "date": "2020-02-13"})
        self.assertEqual(filed["last_committer_addition"]["date"], "2024-04-21")
        self.assertTrue(filed["source"].endswith("2026/m.html#section-7"))

    def test_last_addition_stays_in_its_sentence(self):
        later = "\n\n## Project Activity:\nRecent releases:\n- 2.31 was released on 2026-07-30.\n"
        for words, want in [
            ("on 2019-08-17.", {"name": "Name not given", "date": "2019-08-17"}),
            ("made on 2019-08-17.", {"name": "Name not given", "date": "2019-08-17"}),
            ("Kim Lee in Feb 2023.", None),
            ("Kim Lee in Feb 2023.\n- No new PMC members. Last addition was Bo Ek on 2024-04-21.", None),
            ("Bo van Ek - Lee on 2024-04-21.", {"name": "Bo van Ek - Lee", "date": "2024-04-21"}),
            ("Ann B. Cole-Diaz\n  on 2024-04-21.", {"name": "Ann B. Cole-Diaz", "date": "2024-04-21"}),
        ]:
            text = f"- No new committers. Last addition was {words}{later}"
            self.assertEqual(R._last_addition(text, "committer", "2026-11-18"), want, words)

    def test_additions_in_other_words(self):
        for kind, text, want in [
            ("pmc", "- No new PMC members. The last addition was Kim Lee on 2024-12-31.", ("Kim Lee", "2024-12-31")),
            ("pmc", "Kim Lee was added as a PMC member on 11th December 2025.", ("Kim Lee", "2025-12-11")),
            (
                "committer",
                "Kim Lee was added to the PMC on 2025-12-02\nBo B. Ek was added as committer on 2025-12-01",
                ("Bo B. Ek", "2025-12-01"),
            ),
            ("pmc", "- Kim Lee was added as committer and PMC member on 2024-08-07", ("Kim Lee", "2024-08-07")),
            ("committer", "- Kim Lee was added as committer and PMC member on 2024-08-07", ("Kim Lee", "2024-08-07")),
            ("pmc", "- In the past quarter, Kim Lee was added to the PMC on 2026-06-26", ("Kim Lee", "2026-06-26")),
            ("pmc", "- the initial PMC at founding was added to the PMC on 2026-08-19", None),
            ("pmc", "- Last PMC members added 2026-09-22 (Kim Lee, Bo Ek)", ("Name not given", "2026-09-22")),
            ("pmc", "The most recent new PMC member is Kim Lee, added 22nd January 2024.", ("Kim Lee", "2024-01-22")),
            ("committer", "- The latest committer was added on Feb 9, 2026", ("Name not given", "2026-02-09")),
            (
                "pmc",
                "- Last PMC addition Kim Lee on July 23rd, 2025\n- Last PMC removal Bo Ek on January 26, 2026",
                ("Kim Lee", "2025-07-23"),
            ),
            ("pmc", "- Last PMC removal Bo Ek on January 26, 2026", None),
            ("pmc", "- The last PMC meeting was on 2026-01-26", None),
            ("committer", "### When were the last committers or PPMC members elected?\n2026-03-31", None),
            ("pmc", "- The last PMC addition. - Kim Lee joined as a committer on 2026-07-12", None),
            ("committer", "- Newest committer Kim Lee (added 2024-05-15)", ("Kim Lee", "2024-05-15")),
            ("committer", "Last committers: Kim Lee elected on 2025-06-08", ("Kim Lee", "2025-06-08")),
            ("committer", "- Last committer added was Kim Lee Thursday, November 7, 2024", ("Kim Lee", "2024-11-07")),
            ("committer", "One of three people, Kim\nLee was added as committer on 2026-07-20", None),
            ("pmc", "- Newest PMC member Kim Lee added 2027-04-08", None),
        ]:
            got = R._last_addition(text, kind, "2026-11-18")
            self.assertEqual(got, want and {"name": want[0], "date": want[1]}, text)

    def test_a_template_left_as_it_was_gives_no_state(self):
        for words in ("None", "[Insert your own data here]", "N/A"):
            self.assertIsNone(R.declared_state(f"Current project status: {words}\nIssues for the board: none"), words)
        self.assertEqual(R.declared_state("Current project status: None of us left, dormant")["key"], "dormant")

    def test_a_release_with_a_note_in_brackets(self):
        got = R.stated_release(
            "- 2.0.1 (JakartaEE) was released on 2025-08-11.\n- 1.9.6 was released on 2022-04-12.", "2026-08-19"
        )
        self.assertEqual(got, {"name": "2.0.1", "date": "2025-08-11"})

    def test_state_words(self):
        for words, key, level in [
            ("Ongoing, with low activity; trending towards Dormant.", "ongoing", "low"),
            ("[Ongoing]", "ongoing", None),
            ("At risk", "at-risk", None),
            ("Ongoing (high)", "ongoing", "high"),
            ("Superb", None, None),
        ]:
            got = R.declared_state(f"Current project status: {words}\nIssues for the board: none")
            self.assertEqual((got["key"], got["level"]), (key, level), words)
        self.assertNotIn("Issues", got["words"])
        self.assertIsNone(R.declared_state("nothing here"))

    def test_other_ways_to_lay_out_a_state(self):
        for text, key in [
            ("## Project Status:\n- Current project status: Ongoing with high activity.\n- Issues: None", "ongoing"),
            ("**Project state:** Ongoing, with high activity.", "ongoing"),
            ("## Project state: Dormant\n\n## Health report:", "dormant"),
            ("## Project Status\n\n### Project State\n\nOngoing", "ongoing"),
            ("- Project status\n\n  Status: Ongoing / Growth phase", "ongoing"),
            ("## Project Status\n\nCurrent Status: dormant - when things need to be done", "dormant"),
            ("## Project Status:\nThe project is ongoing with moderate activity.", "ongoing"),
            ("## Project Status:\nThe Tomcat project is ongoing with", "ongoing"),
            ("## Project Status:\nCurrent project status:\nAt risk", "at-risk"),
            ("## Project Status:\n\nNew.\n", "new"),
        ]:
            got = R.declared_state(text)
            self.assertEqual(got and got["key"], key, text)

    def test_text_that_does_not_open_with_a_state_is_not_one(self):
        for text in [
            "## Project Status:\nThere are no issues requiring board attention.",
            '## Project Status:\n- Chainsaw is officially "dormant".',
            "## Project Status:\nCurrent project status:\n* No new releases since the last Board Report",
            "## Project Status:\nNew committers were added.",
            "## Project Status:\nWe have an active community.",
            "The project status: see below\nis not a heading, and the dormant branch is gone",
        ]:
            got = R.declared_state(text)
            self.assertIsNone(got, text)

    def test_state_stops_at_the_next_heading_on_the_same_line(self):
        got = R.declared_state("Current project status: Active Issues for the board: vote on\na new chair")
        self.assertEqual((got["words"], got["key"]), ("Active", "ongoing"))
        self.assertIsNone(R.declared_state("Current project status: Issues for the board: none"))

    def test_new_committer(self):
        r = report(committer="Eve F was added as committer on 2026-08-01")
        self.assertEqual(R._last_addition(r, "committer", "2026-12-16"), {"name": "Eve F", "date": "2026-08-01"})

    def test_an_added_name_can_hold_a_hyphen(self):
        text = "- Kim Lee was added to the PMC on 2026-07-01\n- Anne-Marie Roe was added to the PMC on 2026-08-01"
        self.assertEqual(R._last_addition(text, "pmc", "2026-12-16"), {"name": "Anne-Marie Roe", "date": "2026-08-01"})
        text = "- No new PMC members.\n- Kim Lee-Roe was added as committer on 2026-08-01"
        self.assertEqual(
            R._last_addition(text, "committer", "2026-12-16"), {"name": "Kim Lee-Roe", "date": "2026-08-01"}
        )

    def test_additions_in_other_wording(self):
        kim = {"name": "Kim Lee", "date": "2026-08-01"}
        for text, kinds in [
            ("* Kim Lee was added as committer on 2026-08-01.", ["committer"]),
            ("- Kim Lee was added as a committer on 2026-08-01", ["committer"]),
            ("- Kim Lee was added to the PMC and as a committer on 2026-08-01", ["committer", "pmc"]),
            ("- Pat Roe was added to the PMC on 2026-08-32\n- Kim Lee was added to the PMC on 2026-08-01", ["pmc"]),
        ]:
            for kind in ("committer", "pmc"):
                self.assertEqual(
                    R._last_addition(text, kind, "2026-12-16"), kim if kind in kinds else None, (text, kind)
                )

    def test_action_on_a_missed_report(self):
        m = R.parse_project(page(("2025-07-16", "No report was submitted.\n\n@Kim: follow up about\nthe Attic")))
        self.assertEqual(m["meetings"]["2025-07-16"]["actions"], ["@Kim: follow up about the Attic"])

    def test_decisions(self):
        row = (
            '<tr><td>2025-07-16</td><td><a href="2025/x.html#7B">Terminate</a></td>'
            "<td>special order</td><td>tabled</td></tr>"
        )
        d = R.parse_project(page(decisions=row))["decisions"]
        self.assertEqual((d[0]["decision"], d[0]["outcome"]), ("Terminate", "tabled"))

    def test_unrecognised_page_is_an_error(self):
        with self.assertRaises(ValueError):
            R.parse_project("<html>maintenance</html>")

    def test_index(self):
        idx = (
            '<h2 id="committees"></h2><a href="HTTP_Server.html">HTTP Server</a>'
            '<a href="Lucene_Net.html">Lucene.Net</a>'
            '<a href="X.html">Sponsor Relations</a><h2 id="podlings">'
        )
        self.assertEqual(sorted(R.parse_index(idx)), ["httpd", "lucenenet"])

    def test_similarity_ignores_generated_parts(self):
        long = " ".join(f"word{i}" for i in range(60))
        self.assertEqual(R.similarity(report(activity=long), report(activity=long, committer="x")), 1.0)
        low = R.similarity(report(activity=long), report(activity=long[::-1]))
        assert low is not None
        self.assertLess(low, 0.5)
        self.assertIsNone(R.similarity(report(), report()))


class Rules(unittest.TestCase):
    def test_every_theme_is_explained_in_the_rules_document(self):
        text = (Path(R.__file__).parent / "RULES.md").read_text(encoding="utf-8")
        for theme in R.phrases()["themes"]:
            self.assertIn(f"| {theme['label']} |", text)

    """phrases.toml, tested with its own examples."""

    def test_examples(self):
        for theme in R.phrases()["themes"]:
            for s in theme["example"]:
                self.assertTrue(R.theme_match(theme, s), f"{theme['id']} should match: {s}")
            for s in theme["not"]:
                self.assertFalse(R.theme_match(theme, s), f"{theme['id']} should not match: {s}")
            self.assertTrue(theme["looks_for"] and theme["label"])

    def test_themes_are_quoted_and_generated_parts_ignored(self):
        text = report(
            activity="We see a lack of\nactive committers. All else is fine.\n- Is there a lack of reviewers?"
        )
        self.assertEqual(
            R.find_themes("foo", text), [{"id": "few-people", "quote": "We see a lack of active committers."}]
        )
        self.assertEqual(R.find_themes("incubator", text), [])
        self.assertEqual(R.find_themes("foo", "## Description:\nHome for a lack of committers."), [])

    def test_board_issue_stops_at_a_section_with_text_on_its_line(self):  # as Apache Doris wrote it
        got = R.board_issue("Issues for the board: No\n\nMembership Data: Foo was founded 2022-06-15")
        self.assertEqual(got, {"raised": False, "words": "No"})

    def test_board_issue(self):
        def words(s):
            return R.board_issue(f"Current project status: Ongoing\n{s}\n\n## Membership Data:\nx")

        for s in (
            "Issues for the board: none",
            "Issues for the board:\n\nThere are no issues requiring board attention.",
            "## Issues for the board\nN/A",
            "Issues for the board: Not at this time",
            "Issues for the board: No critical Board-level issues at this time.",
            "Issues for the board: None. We graduated in August.",
            "Issues for the board:",
        ):
            self.assertFalse(words(s)["raised"], s)
        got = words("Issues for the board: Our chair stepped down.\nWe need advice.")
        self.assertEqual(got, {"raised": True, "words": "Our chair stepped down. We need advice."})
        self.assertTrue(words("Issues for the board: none, but why were we asked?")["raised"])
        self.assertIsNone(R.board_issue("Issues and pull requests are answered quickly."))

    def test_board_issue_in_other_layouts(self):
        for text, want in [
            (
                "Current project status: Active Issues for the board: We need\na new chair.\n\n## Membership Data:\nx",
                "We need a new chair.",
            ),
            ("## Issues:\nFeedback is hard to get.\n\n## Membership Data:\nx", "Feedback is hard to get."),
            ("# Issues\nFeedback is hard to get.\n\n# Releases\nx", "Feedback is hard to get."),
            ("- Issues for the Board\nWe need help.\n- Community health\nGood.", "We need help."),
            ("## Issues:\nMany bugs.\n\n## Issues for the Board:\nWe need help.", "We need help."),
        ]:
            self.assertEqual(R.board_issue(text), {"raised": True, "words": want}, text)
        for text in (
            "Current project status: Ongoing Issues for the board: None",
            "## Issues:\nNone\n",
            "Issues: none",
        ):
            self.assertFalse(R.board_issue(text)["raised"], text)
        for text in (
            "There are no issues for the board: all is well.",
            "### Issues\n12 opened, 9 closed",
            "Open issues: 12",
        ):
            self.assertIsNone(R.board_issue(text), text)

    def test_no_help_needed_is_not_an_issue(self):
        for words, raised in [
            ("No help needed at this time", False),
            ("No further assistance is required from the Board.", False),
            ("No specific Board action is requested at this time.", False),
            ("No help from the board is needed right now.", False),
            ("We don't need any help from the Board at the moment.", False),
            ("The PMC does not currently require Board action.", False),
            ("Board action is not required.", False),
            ("No Board action is requested at this time. Security follow-up has taken longer than it should.", True),
            ("No help needed, but our chair is stepping down.", True),
            ("We do not have enough active PMC members.", True),
            ("No action from the board on our last request.", True),
            ("No support for our build machines.", True),
            ("We need help.", True),
        ]:
            got = R.board_issue(f"## Issues for the board:\n{words}\n\n## Membership Data:\nx")
            self.assertEqual(got["raised"], raised, words)

    def test_board_issue_stops_at_an_underlined_heading(self):
        got = R.board_issue("Issues For The Board\n====\nA trademark question.\n\nActivity\n====\nMuch.")
        self.assertEqual(got["words"], "A trademark question.")

    def test_releases_planned_again(self):
        def m(day, *lines):
            return {"date": day, "source": day, "text": "## Activity:\n" + "\n\n".join(lines)}

        got = R.promised_releases(
            [
                m(
                    "3",
                    "Work is going for the next release 0.19.0.",
                    "We plan to release 2.0 soon.",
                    "1.5 was released on 2026-05-01.",
                ),
                m("2", "Foo 0.19.0 was released in May, and we will fix bugs."),
                m(
                    "1",
                    "We hope to release 0.19.0 next month.",
                    "Version 1.5 should be out soon.",
                    "We plan to release 3.1.",
                ),
            ]
        )
        self.assertEqual([(p["version"], [r["date"] for r in p["reports"]]) for p in got], [("0.19.0", ["3", "1"])])
        self.assertEqual(R.promised_releases([]), [])
        for line in (
            "The next release will require Java 17.0 and drop Spring 5.3.",
            "We plan to support Scala 2.13 in the next release.",
            "3.2.1 shipped in May and the team continues to work on the next release.",
        ):
            self.assertEqual(R.promised_releases([m("2", line), m("1", line)]), [], line)
        for line in (
            "We are preparing 1.8.0 release.",
            "Work towards the next release, 1.8.0.",
            "A possible Foo 1.8.0 release is planned.",
        ):
            self.assertEqual([p["version"] for p in R.promised_releases([m("2", line), m("1", line)])], ["1.8.0"], line)

    def test_recurring_needs_two_of_the_newest_four(self):
        def m(day, *ids):
            return {"date": day, "source": day, "themes": [{"id": i, "quote": i} for i in ids]}

        got = R.recurring("foo", [m("5", "chair"), m("4"), m("3", "chair", "future"), m("2"), m("1", "future")])
        self.assertEqual(
            [(r["id"], [x["date"] for x in r["reports"]], r["of"]) for r in got], [("chair", ["5", "3"], 4)]
        )


class Facts(unittest.TestCase):
    def test_stated_release(self):
        for text, want in [
            (
                "Recent releases:\n- Foo 1.2.0 was released on 2026-05-01.\n- Foo 1.1 was released on 2026-01-01.",
                ("Foo 1.2.0", "2026-05-01"),
            ),
            ("Last Foo release was 1.4.0 on Nov 4, 2024", ("1.4.0", "2024-11-04")),
            ("- Foo 6.1 (2026-06-15) [1]", ("Foo 6.1", "2026-06-15")),
            ("We released Foo 2.0 on 3 March 2026.", ("Foo 2.0", "2026-03-03")),
            ("Foo 9.0 is planned for 2027-01-01. 1.0 was released on 2027-01-01", None),
            ("Kim was added as committer on 2026-05-01", None),
            ("- Foo 1.3 was released on 2026-06-31.\n- Foo 1.2 was released on 2026-05-31.", ("Foo 1.2", "2026-05-31")),
        ]:
            got = R.stated_release(text, "2026-10-21")
            self.assertEqual(got and (got["name"], got["date"]), want, text)

    def test_long_words_do_not_slow_the_release_reader(self):
        want = {"name": "Foo 1.2", "date": "2026-05-01"}
        start = time.perf_counter()
        for words in ("1" * 1500, " ".join(["1" * 190] * 20), " ".join(["1." * 95] * 5)):
            got = R.stated_release(f"Foo 1.2 was released on 2026-05-01 with {words}", "2026-10-21")
            self.assertEqual(got, want)
        self.assertLess(time.perf_counter() - start, 2)
        self.assertEqual(R.stated_release(f"{'x' * 300} Foo 1.2 was released on 2026-05-01", "2026-10-21"), want)

    def test_a_wrong_date_is_not_the_last_addition(self):
        for day in ("2026-06-31", "2027-06-30"):
            added = f"- Kim Lee was added to the PMC on {day}\n- Pat Roe was added to the PMC on 2026-06-30"
            self.assertEqual((R._last_addition(added, "pmc", "2026-07-15") or {}).get("name"), "Pat Roe", day)
            last = f"No new PMC members. Last addition was Kim Lee on {day}."
            self.assertIsNone(R._last_addition(last, "pmc", "2026-07-15"), day)

    def test_odd_dates_are_noted(self):
        for text, want in [
            ("- 5.19.7 was released on 2026-06-31.", "A release date that does not exist"),  # ActiveMQ, July 2026
            ("- 2.25.0 released on 2020-23-01", "A release date that does not exist"),  # Camel, March 2020
            ("We released 1.25 on 2020-11-40.", "A release date that does not exist"),  # Tika, January 2021
            ("Foo 1.0 was released on June 31, 2026.", "A release date that does not exist"),
            ("Foo 1.3.9 was released on 2026-07-16.", "A release date later than the report"),  # as Tomcat wrote it
            ("- Kim was added to the PMC on 2026-06-31", "A joining date that does not exist"),
            ("- Kim was added as committer on 2062-01-03", "A joining date later than the report"),
            ("Last addition was Kim Lee on 2026-06-31.", "A joining date that does not exist"),
            ("FOO 1.0 WAS RELEASED ON SEPT 31, 2025.", "A release date that does not exist"),
            ("Tomcat Native 1.2.17 was released on Wed Jul 22 2026", "A release date later than the report"),
            ("Foo 1.0 was released on 2026-07-15.", None),
            ("FOO 1.0 WAS RELEASED ON SEPT 5, 2025.", None),
            ("Foo 1.0 was released and 2.0 is planned for 2027-01-01.", None),
            ("Foo 2.0 was released with support until 2028-12-31.", None),
            ("Foo 2.0 will be released on 2026-09-31.", None),
            ("Last addition was Kim Lee; we plan a vote on 2026-08-01.", None),
            ("Foo 2.0 is planned for 2026-09-31, or 2027-01-01.", None),
            ("Foo 2.0 will be released on 2027-01-01.", None),
            ("4.18.0.0 was released on 20th March 2023 -- EOL 1st Oct 2027.", None),
            ("Traffic: Dec 2012, 7 Feb 2012, 98 Jan 2012, 27", None),
        ]:
            got = R.odd_dates("## Membership Data:\n" + text, "2026-07-15", "https://x/")
            self.assertEqual([m["what"] for m in got], [want] if want else [], text)
        [m] = R.odd_dates("- 5.19.7 was\n  released on 2026-06-31.\n- 5.19.6 was fine.", "2026-07-15", "https://x/")
        self.assertEqual(
            m,
            {
                "what": "A release date that does not exist",
                "text": "5.19.7 was released on 2026-06-31.",
                "did": "This date is not used.",
                "date": "2026-07-15",
                "source": "https://x/",
            },
        )

    def test_a_long_quote_still_shows_the_date(self):
        text = "- " + "word " * 100 + "Foo 1.0 was released on 2026-06-31" + " word" * 100
        [m] = R.odd_dates(f"{text}\n{text}", "2026-07-15", None)  # said twice, noted once
        self.assertIn("Foo 1.0 was released on 2026-06-31", m["text"])
        self.assertLessEqual(len(m["text"]), 310)
        self.assertTrue(m["text"].startswith("...") and m["text"].endswith("..."))

    def test_the_newest_reports_give_the_mysteries(self):
        days = ["2025-10-15", "2026-01-21", "2026-04-15", "2026-07-15", "2026-10-21"]
        meetings = R.parse_project(page(*[(d, report(activity="Foo 1.0 was released on 2025-06-31.")) for d in days]))
        doc = R.build_output("foo", "Foo", "u", meetings, "ok", TODAY)
        self.assertEqual([m["date"] for m in doc["mysteries"]], days[:0:-1])

    def test_new_date_rules_reach_stored_reports(self):
        text = "No new {}. Last addition was Cy D on 2026-06-31.\n"
        cached = R.parse_project(page(("2026-07-15", text.format("committers") + text.format("PMC members"))))
        for kind in ("committer", "pmc"):
            cached["meetings"]["2026-07-15"][f"last_{kind}_addition"] = {"name": "Cy D", "date": "2026-06-31"}
        doc = R.build_output("foo", "Foo", "u", cached, "ok", TODAY)
        self.assertIsNone(doc["meetings"][0]["last_committer_addition"])
        self.assertIsNone(doc["meetings"][0]["last_pmc_addition"])

    def test_late_reports(self):
        def kinds(**days):
            return [{"date": d.replace("d", "").replace("_", "-"), "kind": k} for d, k in days.items()]

        got = R.mark_late(kinds(d2026_01_21="missing", d2026_02_18="missing", d2026_03_18="report"))
        self.assertEqual(got["2026-03-18"], {"late": {"due": "2026-01-21", "months": 2}})
        self.assertEqual(got["2026-01-21"], {"filed": "2026-03-18"})
        # Three months on, the next report is due: the first was missed, not late.
        got = R.mark_late(kinds(d2026_01_21="missing", d2026_04_15="report"))
        self.assertEqual(got, {"2026-01-21": {}})
        self.assertEqual(R.mark_late(kinds(d2026_01_21="report", d2026_02_18="report")), {})

    def test_new_sentences_ignore_numbers_and_rewording(self):
        old = "## Activity:\nWe closed 12 issues this quarter. The docs moved to a new home."
        new = "## Activity:\nWe closed 48 issues this quarter. A summit is planned for the spring."
        self.assertEqual(R.new_sentences(new, old), ["A summit is planned for the spring."])

    def test_output_has_the_new_fields(self):
        cache = {
            **R.parse_project(
                page(("2026-09-16", report(activity="A summit is planned for spring.")), ("2026-06-17", report()))
            ),
            "checked": "x",
        }
        doc = R.build_output("foo", "Foo", "u", cache, "ok", TODAY)
        self.assertEqual((doc["changes"]["from"], doc["changes"]["to"]), ("2026-06-17", "2026-09-16"))
        self.assertEqual(doc["changes"]["sentences"], ["A summit is planned for spring."])
        self.assertFalse(doc["meetings"][0]["board_issue"]["raised"])
        self.assertEqual(doc["recurring"], [])


class Cache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.sent: str | None = None
        self.addCleanup(self.tmp.cleanup)

    def run_with(self, reply):
        def fetch(url, etag=None):
            self.sent = etag
            if isinstance(reply, Exception):
                raise reply
            return reply

        return R.update_project("foo", ENTRY, self.dir, fetch, TODAY)

    def test_unchanged_page_is_not_parsed_again(self):
        self.run_with((200, page(("2026-09-16", report())), "tag1"))
        doc = self.run_with((304, "", "tag1"))
        self.assertEqual(self.sent, "tag1")
        self.assertEqual((doc["status"], doc["detail"], len(doc["meetings"])), ("ok", None, 1))

    def test_failure_keeps_old_data_and_says_so(self):
        self.run_with((200, page(("2026-09-16", report())), "t"))
        for bad in (OSError("down"), (200, "<html>maintenance</html>", "t2"), (200, '<h2 id="reports">', "t3")):
            doc = self.run_with(bad)
            self.assertEqual((doc["status"], len(doc["meetings"])), ("degraded", 1))
            self.assertIn("could not be read (", doc["detail"])
        R.write_json(self.dir / "index.json", {"projects": {"foo": {}}})
        R.rebuild(self.dir, TODAY)
        self.assertEqual(json.loads((self.dir / "foo.json").read_text())["detail"], doc["detail"])
        self.assertEqual(json.loads((self.dir / "_cache/foo.json").read_text())["etag"], "t")

    def test_a_full_disk_is_not_blamed_on_the_minutes(self):
        write = R.write_json

        def fail(path, data):
            if path.parent.name == "_cache":
                raise OSError("disk full")
            write(path, data)

        self.addCleanup(setattr, R, "write_json", write)
        R.write_json = fail
        with self.assertRaisesRegex(OSError, "disk full"):
            self.run_with((200, page(("2026-09-16", report())), "t"))

    def test_first_failure_writes_nothing(self):
        self.assertIsNone(self.run_with(OSError("down")))
        self.assertFalse((self.dir / "foo.json").exists())

    def test_unchanged_without_a_copy_is_a_failure(self):
        self.assertIsNone(self.run_with((304, "", None)))
        self.assertFalse((self.dir / "_cache/foo.json").exists())

    def test_published_meetings_stay_and_corrections_are_marked(self):
        self.run_with((200, page(("2026-09-16", report()), ("2026-06-17", report())), "a"))
        doc = self.run_with((200, page(("2026-09-16", report(state="Ongoing"))), "b"))
        self.assertEqual([m["date"] for m in doc["meetings"]], ["2026-09-16", "2026-06-17"])
        self.assertTrue(doc["meetings"][0]["revised"])
        self.assertNotIn("revised", doc["meetings"][1])
        doc = self.run_with((200, page(("2026-09-16", report(state="Ongoing"))), "c"))
        self.assertTrue(doc["meetings"][0]["revised"], "the mark stays")

    def test_new_rules_do_not_mark_a_meeting_as_revised(self):
        published = page(("2026-09-16", report()))
        with mock.patch.multiple(R, declared_state=lambda text: None, _last_addition=lambda *a: None):
            self.run_with((200, published, "a"))
        doc = self.run_with((200, published, "b"))
        self.assertIsNotNone(doc["meetings"][0]["state"])
        self.assertNotIn("revised", doc["meetings"][0])

    def test_old_meetings_are_left_out_but_cached(self):
        doc = self.run_with((200, page(("2026-09-16", report()), ("2019-01-16", report())), "a"))
        self.assertEqual(len(doc["meetings"]), 1)
        self.assertEqual(len(json.loads((self.dir / "_cache/foo.json").read_text())["meetings"]), 2)


class Summary(unittest.TestCase):
    def test_a_row_says_when_the_project_was_last_read(self):
        def fetch(url, etag=None):
            if self.offline:
                raise OSError("no route")
            return 200, page(("2026-11-18", "No report was submitted.")), "x"

        with tempfile.TemporaryDirectory() as d:
            for self.offline, today in ((False, TODAY), (True, date(2027, 1, 24))):
                doc = R.update_project("foo", ENTRY, Path(d), fetch, today)
                assert doc
                self.assertEqual(R.summary_row(doc)["checked"], "2026-12-24")


if __name__ == "__main__":
    unittest.main()
