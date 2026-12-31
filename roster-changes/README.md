<!--
Copyright 2026 Shane Curcuru

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
-->

# Roster changes

Answers "When was the PMC chair last changed?", and keeps a dated log of who joined and
left each PMC. Public data only.

## Run it

From the packet's top folder, with Python 3.14 or later and no packages:

    python3 roster-changes/roster_changes.py --project samza   # one project
    python3 roster-changes/roster_changes.py --due             # all that are due at the next meeting
    python3 roster-changes/roster_changes.py                   # every project, about 20 minutes

Run it once a month, after the Board publishes minutes, or more often to date departures
better. Most of the time is the wait of 4.8 seconds between pages of www.apache.org.

If the machine cannot reach whimsy.apache.org, copy `committee-info.json`,
`public_ldap_projects.json` and `public_ldap_people.json` from
<https://whimsy.apache.org/public/> to a folder, and add `--roster-dir FOLDER`. With
`--rebuild`, it uses the stored minutes and needs no network.

## Output

`cache/roster-changes/<project>.json`, and `cache/roster-changes/index.json` with one row for each project:

| Field | Meaning |
| --- | --- |
| `schema` | Format version. Readers must refuse a version they do not know |
| `status` | `ok`; `degraded` when a source failed and older or partial data is shown; `missing` when there is nothing. `detail` says why |
| `failed` | `true` when the status is `missing` because something went wrong. The page then says so under "Parsing Mysteries" |
| `covers` | Dates of the oldest change in the log, the newest report read, and the roster |
| `chair.answer` | `changed`; `never`, when the first chair still serves; or `unknown`, with `why` |
| `chair.since`, `source` | The day the Board appointed this chair, and where that is recorded |
| `chair.minutes` | `false` while the minutes of that decision are not published |
| `chair.previous` | The chair before. `basis` is `reports` when the minutes page lists no appointment for them |
| `chair.terms` | Every chair found, newest first. `again` lists reappointments |
| `chair.roster` | The chair in the public roster. `result` is `agree`, `differ`, `only-roster` or `not-checked` |
| `last_pmc_addition`, `last_committer_addition` | The newest entries of that kind in `log` |
| `departures` | `found` since `watching_since`, without those who came back; `null` when no roster was ever read. `size_drops` lists reports that gave lower numbers than the one before |
| `size` | People in the roster now, in the newest report, and in the report of about a year ago |
| `log` | All changes, newest first. `basis` says where each comes from |

## How the chair question is answered

1. Read the Appointments table on the project's page of the published minutes. Only the
   Board appoints chairs, so each appointment has a date.
2. Read the Decisions table too. Changes approved since the last published minutes are only
   there, as "New chair, Kim Lee".
3. Put the names in order of date. Appointing the same person again is not a change.
   Spellings such as "Matt Benson" and "Matthew Jason Benson" count as one.
4. If there is only one appointment, and it came with the decision to establish the project,
   the chair has never changed.
5. Compare the name with the chair in the public roster, and say when they differ.

The minutes pages say that a program reads them, and that they can be incomplete. Where one
appointment is missing, the name comes from the next report.

## Where the log comes from

| `basis` | Source | Dates |
| --- | --- | --- |
| `minutes` | Board decisions | Exact |
| `roster` | Join dates of current PMC members | Exact |
| `reports` | Additions that the PMC named in its reports | As the PMC wrote them |
| `snapshot` | This roster compared with the one from the previous run | Between `after` and `date` |

**Departures: needs private data for the past.** `committee-info.txt` records them, but it is
not public. This module sees only those after its first run.

## Cache

`cache/roster-changes/_cache/` keeps the facts read from each page, the newest roster, and the log of changes
found by comparing rosters. **That log cannot be made again, so do not delete the folder.** A
roster that suddenly loses 60% of its people or more is believed only when a later one lacks the
same people. A cache file that cannot be read stops the run.

Tests: `python3 -m unittest discover roster-changes/tests`
