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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import roster_changes as R

TODAY = date(2026, 12, 26)
URL = "https://www.apache.org/foundation/board/minutes/Foo.html"


def appointed(day, name):
    return {"date": day, "action": f"Appointed {name}", "source": f"m/{day}"}


def decision(day, text, outcome="approved", source: str | None = "m/x"):
    return {"date": day, "decision": text, "outcome": outcome, "source": source}


def report(day, by, additions=(), size=None):
    return {"date": day, "by": by, "source": f"r/{day}", "additions": list(additions), "size": size}


def minutes(appointments=(), decisions=(), reports=()):
    return {"appointments": list(appointments), "decisions": list(decisions), "reports": list(reports)}


ESTABLISHED = decision("2015-01-21", "Establish the Apache Foo Project")


class Names(unittest.TestCase):
    def test_same_person(self):
        for a, b, want in [
            ("Matt Benson", "Matthew Jason Benson", True),
            ("J Pai", "Jaikiran Pai", True),
            ("Hervé Boutemy", "Herve Boutemy", True),
            ("Lei Wang", "Wang Lei", True),
            ("William Rowe Jr", "William A. Rowe Jr.", True),
            ("Gary Gregory", "Gary D. Gregory", True),
            ("Robert Munteanu", "Alexandru-Robert Munteanu", True),
            ("Milamber", "Bruno (Milamber) Demion", True),
            ("Andrew Grove", "Andrew Lamb", False),
            ("William Hyun", "Dongjoon Hyun", False),
            ("Dave Fisher", "Daniel Fisher", False),
            ("Kim Lee", "", False),
        ]:
            self.assertEqual(R.same_person(a, b), want, (a, b))

    def test_clean_name(self):
        for words, want in [
            ("2. Kim Lee", "Kim Lee"),
            ("Community changes, past quarter: Kim Lee", "Kim Lee"),
            ("Ann B. Cole", "Ann B. Cole"),
            ("No new PMC members. Last addition was Bo Ek on 2021-05-07. Kim Lee", "Kim Lee"),
            ("In the last quarter, Kim Lee", "Kim Lee"),
            ("Kim Lee (previously a branch committer)", "Kim Lee"),
            ("We welcomed Kim Lee, who", "Kim Lee"),
            ("on 2019-08-17. ## Project Activity: 2.26 was released", None),
            ("Tak-Lon (Stephen) Wu(tak)", "Tak-Lon (Stephen) Wu"),
            ("### Elected? Kim Lee", "Kim Lee"),
            ("J. Kim Lee", "J. Kim Lee"),
            ("Alima777", "Alima777"),
        ]:
            self.assertEqual(R.clean_name(words), want, words)


class Chair(unittest.TestCase):
    def ask(self, *args, **kw):
        return R.chair_history(minutes(*args, **kw), URL)

    def test_changed(self):
        h = self.ask(
            [appointed("2023-08-16", "Kim Lee"), appointed("2023-08-16", "Kim Lee"), appointed("2015-01-21", "Bo Ek")],
            [ESTABLISHED],
        )
        self.assertEqual((h["answer"], h["name"], h["since"]), ("changed", "Kim Lee", "2023-08-16"))
        self.assertEqual(h["previous"], {"name": "Bo Ek", "basis": "minutes"})
        self.assertEqual(h["terms"][0]["again"], [])

    def test_never_changed(self):
        h = self.ask([appointed("2015-01-21", "Bo Ek")], [ESTABLISHED])
        self.assertEqual((h["answer"], h["since"], h["previous"]), ("never", "2015-01-21", None))

    def test_reappointment_is_not_a_change(self):
        h = self.ask(
            [
                appointed("2026-11-18", "Kim A. Lee"),
                appointed("2026-07-15", "Kim Lee"),
                appointed("2015-01-21", "Bo Ek"),
            ]
        )
        self.assertEqual((h["since"], [a["date"] for a in h["terms"][0]["again"]]), ("2026-07-15", ["2026-11-18"]))

    def test_same_person_back_after_someone_else(self):
        h = self.ask(
            [
                appointed("2026-04-15", "Liang Chen"),
                appointed("2025-02-19", "Jacky Li"),
                appointed("2017-04-19", "Liang Chen"),
            ]
        )
        self.assertEqual((h["since"], len(h["terms"])), ("2026-04-15", 3))

    def test_newest_change_waits_for_minutes(self):
        h = self.ask(
            [appointed("2016-10-19", "Bo Ek")],
            [decision("2026-12-14", "New chair, Kim Lee", "approved, minutes pending approval", None)],
        )
        self.assertEqual((h["answer"], h["name"], h["minutes"], h["source"]), ("changed", "Kim Lee", False, URL))

    def test_new_project_waits_for_minutes(self):
        h = self.ask(
            [], [decision("2026-12-16", "Established, Kim Lee as VP", "approved, minutes pending approval", None)]
        )
        self.assertEqual((h["answer"], h["name"], h["since"]), ("never", "Kim Lee", "2026-12-16"))

    def test_tabled_change_does_not_count(self):
        h = self.ask(
            [appointed("2015-01-21", "Bo Ek")], [ESTABLISHED, decision("2020-01-15", "New chair, Kim Lee", "tabled")]
        )
        self.assertEqual((h["answer"], h["name"]), ("never", "Bo Ek"))

    def test_chair_before_the_first_listed_appointment(self):
        h = self.ask(
            [appointed("2018-06-20", "Kim Lee")],
            [ESTABLISHED],
            [report("2016-01-20", "Al Fa"), report("2018-03-21", "Bo Ek")],
        )
        self.assertEqual((h["answer"], h["previous"]), ("changed", {"name": "Bo Ek", "basis": "reports"}))

    def test_late_first_appointment_without_reports(self):
        h = self.ask([appointed("2018-06-20", "Kim Lee")], [ESTABLISHED])
        self.assertEqual((h["answer"], h["previous"]), ("changed", None))

    def test_change_that_names_nobody_takes_the_name_from_the_next_report(self):
        h = self.ask(
            [appointed("2008-06-25", "Cy Orr"), appointed("2006-01-18", "Al Fa")],
            [decision("2007-04-25", "Change the Apache Foo Project Chair")],
            [report("2007-06-20", "Bo Ek")],
        )
        self.assertEqual(
            [(t["name"], t["since"]) for t in h["terms"]],
            [("Cy Orr", "2008-06-25"), ("Bo Ek", "2007-04-25"), ("Al Fa", "2006-01-18")],
        )

    def test_unknown(self):
        self.assertEqual(self.ask()["answer"], "unknown")
        self.assertEqual(self.ask([appointed("2018-06-20", "Kim Lee")])["answer"], "unknown")

    def test_compare_with_roster(self):
        h = self.ask([appointed("2015-01-21", "Bo Ek")], [ESTABLISHED])
        for names, want in [(["Bo Ek"], "agree"), (["Kim Lee"], "differ"), (None, "not-checked"), ([], "not-checked")]:
            self.assertEqual(R.compare_chair(h, names)["result"], want)


PAGE = """<h2 id="appointments">A</h2><table>
<tr><td>2015-01-21</td><td><a href="2015/m.html#s">Appointed Bo Ek</a></td><td>board</td></tr></table>
<h2 id="decisions">D</h2><table>
<tr><td>2015-01-21</td><td><a href="2015/m.html#s">Establish the Apache Foo Project</a></td>
<td>x</td><td>approved</td></tr></table>
<h2 id="reports">R</h2>
<h3 id="2026-11-18"><a href="2026/b.html#a">2026-11-18</a> &mdash; Bo Ek<a class="headerlink"></a></h3>
<pre>There are currently 9 committers and 5 PMC
members in this project.
- Jean-Baptiste Li was added to the PMC on
  2026-10-01
- Oscar van Holthe - Kind was added as committer on 2024-08-27
- No new committers. Last addition was Ann B. Cole on 2024-04-21.</pre>
<h3 id="2014-10-15"><a href="2014/b.html#a">2014-10-15</a>
 &mdash; in the Incubator's report<a class="headerlink"></a></h3>
<pre>podling</pre>"""


class Pages(unittest.TestCase):
    def test_page(self):
        got = R.parse_page(PAGE)
        self.assertEqual(got["appointments"][0]["source"], R.MINUTES + "2015/m.html#s")
        self.assertEqual(len(got["reports"]), 1)
        r = got["reports"][0]
        self.assertEqual((r["by"], r["size"]), ("Bo Ek", {"committers": 9, "pmc": 5}))
        self.assertEqual(
            r["additions"],
            [
                {"kind": "pmc", "name": "Jean-Baptiste Li", "date": "2026-10-01"},
                {"kind": "committer", "name": "Oscar van Holthe - Kind", "date": "2024-08-27"},
                {"kind": "committer", "name": "Ann B. Cole", "date": "2024-04-21"},
            ],
        )

    def test_other_page_is_an_error(self):
        with self.assertRaises(ValueError):
            R.parse_page("<html>sorry</html>")


def snapshot(day, pmc=("bo", "kim"), committers=("ann", "bo", "kim"), chair="bo"):
    return {
        "date": day,
        "chairs": {chair: chair.title()},
        "committers": sorted(committers),
        "pmc": {i: {"name": i.title(), "date": "2020-01-01"} for i in pmc},
    }


class People(unittest.TestCase):
    def test_roster_and_report_date_one_addition_once(self):
        m = minutes(
            reports=[
                report(
                    "2026-01-21",
                    "x",
                    [
                        {"kind": "pmc", "name": "Kim", "date": "2020-01-03"},
                        {"kind": "pmc", "name": "Gone Person", "date": "2019-05-01"},
                    ],
                )
            ]
        )
        got = R.joined(m, snapshot("2026-12-01"))
        self.assertEqual(
            sorted((e["name"], e["basis"]) for e in got),
            [("Bo", "roster"), ("Gone Person", "reports"), ("Kim", "roster")],
        )

    def test_date_after_the_report_is_a_typing_error(self):
        m = minutes(reports=[report("2026-01-21", "x", [{"kind": "pmc", "name": "Kim Lee", "date": "2062-01-03"}])])
        self.assertEqual(R.joined(m, None), [])

    def test_impossible_date_is_left_out(self):
        text = "- Kim Lee was added to the PMC on 2026-06-31\n- Pat Roe was added to the PMC on 2026-06-30"
        self.assertEqual([a["name"] for a in R.parse_additions(text)], ["Pat Roe"])

    def test_departures(self):
        got = R.snapshot_changes(
            snapshot("2026-12-01"),
            snapshot("2026-12-26", pmc=["bo"], committers=["bo", "kim", "zed"], chair="kim"),
            {"zed": "Zed Z"},
        )
        self.assertEqual(
            [(e["kind"], e["id"]) for e in got],
            [("pmc-left", "kim"), ("committer-left", "ann"), ("committer-joined", "zed"), ("chair", "kim")],
        )
        self.assertEqual((got[0]["after"], got[0]["date"], got[2]["name"]), ("2026-12-01", "2026-12-26", "Zed Z"))

    def test_missing_committer_list_is_not_a_mass_departure(self):
        self.assertEqual(
            R.snapshot_changes(snapshot("2026-12-01"), {**snapshot("2026-12-26"), "committers": None}, {}), []
        )

    def test_size_drops(self):
        m = minutes(
            reports=[
                report("2026-01-21", "x", size={"pmc": 9, "committers": 20}),
                report("2026-04-21", "x"),
                report("2026-07-21", "x", size={"pmc": 7, "committers": 21}),
            ]
        )
        self.assertEqual(
            [(d["from"], d["to"], d["pmc"]) for d in R.size_drops(m)], [("2026-01-21", "2026-07-21", [9, 7])]
        )


def info(pmc):
    return {
        "last_updated": "2026-12-26 13:14:31 UTC",
        "committees": {
            "foo": {
                "chair": {"bo": {"name": "Bo Ek"}},
                "roster": {i: {"name": i.title(), "date": "2020-01-01"} for i in pmc},
            }
        },
    }


class Runs(unittest.TestCase):
    """One project, over several runs, without the network."""

    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.pmc, self.page, self.broken = ["bo", "kim", "ann", "zed"], PAGE, set()
        self.etag = "v1"
        self.committers, self.others = None, ["x1"]  # None: the same people as the PMC

    def fetch(self, url, etag=None):
        if url in self.broken:
            raise OSError("no route")
        if url == R.COMMITTEE_INFO:
            return 200, json.dumps(info(self.pmc)), None
        if url == R.LDAP_PROJECTS:
            members = self.pmc if self.committers is None else self.committers
            return 200, json.dumps({"projects": {"foo": {"members": members}, "other": {"members": self.others}}}), None
        if url == R.LDAP_PEOPLE:
            return 200, json.dumps({"people": {"bo": {"name": "Bo Ek"}}}), None
        return (304, "", etag) if etag == self.etag else (200, self.page, self.etag)

    def go(self, day=TODAY):
        rosters, names, problems = R.fetch_rosters(self.fetch, day)
        for r in rosters.values():
            r["date"] = day.isoformat()
        return R.update_project(
            "foo", {"name": "Foo", "href": "Foo.html"}, rosters, names, problems, self.dir, self.fetch, day
        )

    def test_first_run_knows_no_departures_and_says_since_when(self):
        doc = self.go()
        self.assertEqual(
            (doc["status"], doc["chair"]["answer"], doc["chair"]["roster"]["result"]), ("ok", "never", "agree")
        )
        self.assertEqual((doc["departures"]["watching_since"], doc["departures"]["found"]), ("2026-12-26", []))

    def test_departure_stays_in_the_log(self):
        self.go(date(2026, 12, 1))
        self.pmc = ["bo", "kim", "ann"]
        self.go(date(2026, 12, 20))
        doc = self.go(date(2026, 12, 26))
        self.assertEqual(
            [(e["kind"], e["date"], e["after"]) for e in doc["departures"]["found"]],
            [("pmc-left", "2026-12-20", "2026-12-01"), ("committer-left", "2026-12-20", "2026-12-01")],
        )

    def test_new_minutes_do_not_touch_the_log(self):
        self.go(date(2026, 12, 1))
        self.pmc = ["bo", "kim", "ann"]
        self.go(date(2026, 12, 20))
        self.page, self.etag = PAGE.replace("9 committers", "8 committers"), "v2"
        doc = self.go()
        self.assertEqual(doc["departures"]["watching_since"], "2026-12-01")
        self.assertEqual([e["date"] for e in doc["departures"]["found"]], ["2026-12-20", "2026-12-20"])
        cache = json.loads((self.dir / "_cache/foo.json").read_text(encoding="utf-8"))
        self.assertEqual((cache["etag"], cache["minutes"]["reports"][0]["size"]["committers"]), ("v2", 8))

    def test_minutes_that_lost_their_reports_are_not_believed(self):
        self.go(date(2026, 12, 1))
        path = self.dir / "_cache/foo.json"
        before = json.loads(path.read_text(encoding="utf-8"))["minutes"]
        self.page, self.etag = PAGE.split('<h3 id="2026')[0], "v2"
        self.assertEqual(self.go()["status"], "degraded")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["minutes"], before)

    def test_no_roster_is_degraded_and_departures_are_unknown(self):
        self.broken = {R.COMMITTEE_INFO}
        doc = self.go()
        self.assertEqual((doc["status"], doc["chair"]["roster"]["result"]), ("degraded", "not-checked"))
        self.assertIsNone(doc["departures"]["found"])
        self.assertIsNone(doc["size"]["pmc"])

    def test_failed_roster_keeps_the_last_one(self):
        self.go(date(2026, 12, 1))
        self.broken = {R.COMMITTEE_INFO}
        doc = self.go()
        self.assertEqual(
            (doc["status"], doc["covers"]["roster"], doc["departures"]["found"]), ("degraded", "2026-12-01", [])
        )

    def test_people_who_come_back_have_not_left(self):
        self.go(date(2026, 12, 1))
        self.pmc = ["bo", "kim"]
        self.go(date(2026, 12, 10))
        self.pmc = ["bo", "kim", "ann"]
        doc = self.go(date(2026, 12, 20))
        self.assertEqual(
            [(e["kind"], e["id"]) for e in doc["departures"]["found"]], [("pmc-left", "zed"), ("committer-left", "zed")]
        )
        self.assertIn(("pmc-left", "ann"), [(e["kind"], e.get("id")) for e in doc["log"]])

    def test_a_drop_of_60_percent_is_doubted(self):
        for before, now, doubted in (
            (10, 5, False),
            (10, 4, True),
            (100, 41, False),
            (5, 2, True),
            (4, 2, False),
            (4, 1, True),
            (3, 0, False),
        ):
            old, new = ({"pmc": dict.fromkeys(range(n)), "committers": None} for n in (before, now))
            self.assertEqual(bool(R.collapsed(old, new)), doubted, (before, now))

    def test_collapsed_roster_is_believed_once_a_later_one_is_the_same(self):
        self.go(date(2026, 12, 1))
        self.pmc = ["bo"]
        for _ in range(2):  # the same file again proves nothing
            doc = self.go(date(2026, 12, 10))
            self.assertEqual((doc["status"], doc["size"]["pmc"], doc["departures"]["found"]), ("degraded", 4, []))
        self.others = ["x1", "x2"]
        doc = self.go(date(2026, 12, 11))
        self.assertEqual((doc["status"], doc["size"]["pmc"], len(doc["departures"]["found"])), ("ok", 1, 6))
        self.assertEqual({(e["after"], e["date"]) for e in doc["departures"]["found"]}, {("2026-12-01", "2026-12-11")})

    def test_two_different_collapsed_rosters_are_not_believed(self):
        self.go(date(2026, 12, 1))
        self.pmc = ["bo"]
        self.go(date(2026, 12, 10))
        self.pmc, self.others = ["kim"], ["x1", "x2"]
        self.assertEqual(self.go(date(2026, 12, 11))["size"]["pmc"], 4)
        self.others = ["x1", "x2", "x3"]
        self.assertEqual(self.go(date(2026, 12, 12))["size"]["pmc"], 1)

    def test_committers_from_a_file_that_did_not_change_are_not_believed(self):
        # The date comes from another file, so it says nothing about this one.
        self.committers = [f"c{n}" for n in range(10)]
        self.go(date(2026, 12, 1))
        self.committers = ["c0", "c1"]
        for day in (10, 11, 12):
            doc = self.go(date(2026, 12, day))
            self.assertEqual((doc["size"]["committers"], doc["departures"]["found"]), (10, []), day)
        self.others = ["x1", "x2"]
        self.assertEqual(self.go(date(2026, 12, 13))["size"]["committers"], 2)

    def test_newcomers_do_not_keep_a_real_drop_from_being_believed(self):
        everyone = [f"p{n}" for n in range(10)]
        self.pmc, self.committers = everyone, [*everyone, "c0"]
        self.go(date(2026, 12, 1))
        self.pmc = everyone[:3]
        self.go(date(2026, 12, 10))
        self.pmc, self.committers = [*everyone[:3], "new"], [*everyone, "c0", "new"]
        self.assertEqual(self.go(date(2026, 12, 11))["size"]["pmc"], 4)

    def test_a_drop_that_goes_on_is_doubted_again(self):
        old, half, less = (
            {"date": f"2026-12-0{n}", "pmc": dict.fromkeys(range(size)), "committers": None}
            for n, size in ((1, 40), (2, 15), (3, 2))
        )
        self.assertFalse(R.confirms(old, half, less))
        self.assertTrue(R.confirms(old, half, {**less, "pmc": dict.fromkeys(range(14))}))

    def test_a_drop_in_one_list_does_not_confirm_one_in_the_other(self):
        self.committers = [f"c{n}" for n in range(10)]
        self.go(date(2026, 12, 1))
        self.pmc, self.committers = ["bo"], ["c0", "c1", "c2", "c3", "c4"]
        self.go(date(2026, 12, 10))
        self.committers, self.others = ["c0", "c1", "c2"], ["x1", "x2"]
        doc = self.go(date(2026, 12, 11))
        self.assertEqual((doc["size"]["pmc"], doc["size"]["committers"], doc["departures"]["found"]), (4, 10, []))

    def test_an_older_file_does_not_make_a_doubt_look_older(self):
        self.go(date(2026, 12, 1))
        self.pmc = ["bo"]
        for day, others in ((10, "a"), (5, "b"), (10, "a")):
            self.others = [others]
            self.assertEqual(self.go(date(2026, 12, day))["size"]["pmc"], 4, day)

    def test_who_left_twice_is_named_once(self):
        everyone = self.pmc
        for day, pmc in ((1, everyone), (2, everyone[:3]), (3, everyone), (4, everyone[:3])):
            self.pmc = pmc
            doc = self.go(date(2026, 12, day))
        self.assertEqual(
            [(e["kind"], e["id"], e["date"]) for e in doc["departures"]["found"]],
            [("pmc-left", "zed", "2026-12-04"), ("committer-left", "zed", "2026-12-04")],
        )

    def test_a_good_roster_ends_the_doubt(self):
        self.go(date(2026, 12, 1))
        everyone = self.pmc
        for day, pmc in ((10, ["bo"]), (11, everyone), (12, ["bo"])):
            self.pmc, self.others = pmc, [f"x{day}"]
            doc = self.go(date(2026, 12, day))
        self.assertEqual((doc["status"], doc["size"]["pmc"], doc["departures"]["found"]), ("degraded", 4, []))

    def test_an_older_roster_is_not_used(self):
        self.go(date(2026, 12, 20))
        self.pmc = ["bo", "kim", "ann"]
        doc = self.go(date(2026, 12, 1))
        self.assertEqual((doc["covers"]["roster"], doc["size"]["pmc"]), ("2026-12-20", 4))
        self.assertIn("older than the one kept", doc["detail"])

    def test_a_missing_committer_list_keeps_the_last_one(self):
        self.go(date(2026, 12, 1))
        self.broken = {R.LDAP_PROJECTS}
        self.assertEqual(self.go(date(2026, 12, 10))["size"]["committers"], 4)
        self.broken = set()
        self.pmc = ["bo", "kim", "ann"]
        found = self.go(date(2026, 12, 20))["departures"]["found"]
        self.assertIn(("committer-left", "zed"), [(e["kind"], e["id"]) for e in found])

    def test_nothing_at_all_is_missing(self):
        self.broken = {R.COMMITTEE_INFO, R.MINUTES + "Foo.html"}
        doc = self.go()
        self.assertEqual((doc["status"], doc["failed"], "chair" in doc), ("missing", True, False))
        self.assertFalse(R.build_output("foo", "Foo", None, {}, [])["failed"])
        self.assertFalse((self.dir / "_cache" / "foo.json").exists())

    def test_damaged_cache_is_never_overwritten(self):
        self.go()
        (self.dir / "_cache" / "foo.json").write_text("{", encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.go()

    def test_roster_files_from_a_folder(self):
        for name, doc in [
            ("committee-info", info(["bo"])),
            ("public_ldap_projects", {"projects": {"foo": {"members": ["bo"]}}}),
            ("public_ldap_people", {"people": {"bo": {"name": "Bo Ek"}}}),
        ]:
            (self.dir / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")
        rosters, _, problems = R.fetch_rosters(None, date(2027, 1, 5), self.dir)
        self.assertEqual((rosters["foo"]["date"], problems), ("2026-12-26", []))


if __name__ == "__main__":
    unittest.main()
