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
"""Which projects are due to report at the Board's next meeting: the --due option.

Whimsy's public committee-info.json has the date of the next meeting, and says when each
committee reports. "report" is a list with months ("January"), "Every month", or a line for
the next meeting only, such as "Next month: missing in November, December" or
"Next month: new, monthly through March". So it also has the late, new and monthly
reporters, which a reporting group (--group) does not. Standard library only.

THIS FILE HAS COPIES, for the same reason as asf_access.py. Change
access/due_projects.py, then run

    python3 access/copy_to_modules.py
"""

import sys
from datetime import date

COMMITTEE_INFO = "https://whimsy.apache.org/public/committee-info.json"


def add_due_option(parser) -> None:
    parser.add_argument(
        "--due",
        action="store_true",
        help="only projects due at the next Board meeting, with late, new and monthly reporters",
    )


def next_meeting(info: dict) -> date:
    return date.fromisoformat(info["nextBoardMeetings"]["Next"]["iso8601"][:10])


def is_due(report: list[str], month: str) -> bool:
    """Whether a committee reports at the next meeting, in ``month``. One without any line, such as
    the Incubator, reports every month."""
    return not report or any(r in (month, "Every month") or r.startswith("Next month") for r in report)


def due_at_next(info: dict) -> list[str]:
    """The ids of all committees that report at the next meeting. Some are not PMCs."""
    month = f"{next_meeting(info):%B}"
    return sorted(i for i, c in info["committees"].items() if is_due(c["report"], month))


def due_projects(fetch, known) -> list[str]:
    """Those of the ``known`` project ids that are due. ``fetch`` reads the JSON at an address."""
    try:
        info = fetch(COMMITTEE_INFO)
        due, when = due_at_next(info), next_meeting(info)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise SystemExit(f"{COMMITTEE_INFO} could not be read ({e!r}). Use --project, or leave out --due.") from e
    if unknown := [i for i in due if i not in known and info["committees"][i].get("pmc")]:
        print(f"due, but not known here: {', '.join(unknown)}", file=sys.stderr)
    due = [i for i in due if i in known]
    print(f"{len(due)} projects are due at the meeting of {when}", flush=True)
    return due
