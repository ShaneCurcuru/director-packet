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
"""Tests for due_projects.py, and for the --due option of each collector."""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ACCESS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ACCESS))
import due_projects as D
from asf_access import Answer
from copy_to_modules import COLLECTORS

QUARTER = ["January", "April", "July", "October"]
# Lines as Whimsy had them on 2026-12-29.
REPORT = {
    "samza": QUARTER,
    "airflow": ["Next month: missing in December", "March", "June", "September", "December"],
    "age": ["Next month: missing in November, December", "February", "May", "August", "November"],
    "fesod": ["Next month: new, monthly through February", "February", "May", "August", "November"],
    "tooling": ["Every month"],
    "incubator": [],
    "kafka": ["February", "May", "August", "November"],
}


def info(next_meeting="2027-01-20", report=REPORT):
    return {
        "nextBoardMeetings": {"Next": {"iso8601": f"{next_meeting}T22:00:00Z"}},
        "committees": {i: {"report": r, "pmc": i != "tooling"} for i, r in report.items()},
    }


class Due(unittest.TestCase):
    def ask(self, answer, known=tuple(REPORT)):
        """What a collector gets, and what it says on the screen."""
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            return D.due_projects(lambda url: answer, known), out.getvalue()

    def test_late_new_and_monthly_reporters_come_with_the_group(self):
        got, said = self.ask(info())
        self.assertEqual(got, ["age", "airflow", "fesod", "incubator", "samza", "tooling"])
        self.assertIn("6 projects are due at the meeting of 2027-01-20", said)

    def test_only_projects_that_the_collector_knows(self):
        got, said = self.ask(info(), known={"samza": {}, "airflow": {}})
        self.assertEqual(got, ["airflow", "samza"])
        self.assertIn("due, but not known here: age, fesod, incubator\n", said)  # tooling is not a PMC

    def test_the_month_is_that_of_the_next_meeting(self):
        self.assertIn("kafka", self.ask(info("2027-02-17"))[0])
        self.assertNotIn("samza", self.ask(info("2027-02-17"))[0])

    def test_no_answer_stops_the_run(self):
        """Going on with all projects, or with none, would not be what was asked for."""
        for answer in ({}, {**info(), "committees": {"samza": {}}}, info("soon")):
            with self.assertRaisesRegex(SystemExit, "could not be read"):
                self.ask(answer)
        with self.assertRaisesRegex(SystemExit, "no route"):
            D.due_projects(mock.Mock(side_effect=OSError("no route")), {})


class ChosenError(Exception):
    pass


class Collectors(unittest.TestCase):
    def load(self, module):
        path = ACCESS.parent / module / f"{module.replace('-', '_')}.py"
        spec = importlib.util.spec_from_file_location(f"due_{path.stem}", path)
        assert spec and spec.loader
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        return loaded

    def test_every_collector_takes_due(self):
        committees = [{"id": "samza", "name": "Apache Samza", "reporting": 1}]
        access = mock.Mock(open=lambda url, *a: Answer(url, 200, {}, json.dumps(committees).encode()))
        access.json = lambda url: json.loads(access.open(url).body)
        for name in COLLECTORS:
            module: Any = self.load(name)
            if hasattr(module, "parse_index"):
                module.parse_index = lambda text: {"samza": {}}
            module.Access = lambda *a, **k: access
            module.due_projects = mock.Mock(side_effect=ChosenError)
            with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(ChosenError, msg=name):
                    module.main(["--due", "--cache-dir", d])
                with self.assertRaises(SystemExit, msg=name):
                    module.main(["--due", "--project", "samza", "--cache-dir", d])
            self.assertEqual(list(module.due_projects.call_args.args[1]), ["samza"], name)


if __name__ == "__main__":
    unittest.main()
