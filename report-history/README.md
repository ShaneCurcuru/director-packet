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

# Report history

Reads each project's page of the
[published Board minutes](https://www.apache.org/foundation/board/minutes/), and records the
reports of the last 36 months.

## Run it

From the packet's top folder, with Python 3.14 or later and no packages:

    python3 report-history/report_history.py --project samza   # one project
    python3 report-history/report_history.py --due             # all that are due at the next meeting
    python3 report-history/report_history.py                   # every project, about 20 minutes

Run it once a month, after the Board publishes minutes. Later runs take about as long: an
unchanged page is not sent again, but the wait of 4.8 seconds between pages stays.

The first run, also for one project, reads the past year's minutes as well. That takes about a minute.
The [Board calendar](https://www.apache.org/foundation/board/calendar.html) says which there are.

## Output

`cache/report-history/<project>.json`:

| Field | Meaning |
| --- | --- |
| `schema` | Format version. Readers must refuse a version they do not know |
| `status` | `ok`, or `degraded` when a download failed and older data was kept. `detail` says why |
| `checked`, `covers` | The day of the last good read, and the first and last meeting dates included |
| `meetings` | Newest first. `kind` is `report` or `missing` |
| `meetings[].state` | The state in the PMC's words, plus a `key` where it is recognised |
| `meetings[].text` | The report |
| `meetings[].last_pmc_addition`, `last_committer_addition` | The newest addition the report names |
| `meetings[].actions` | Follow-ups the Board recorded |
| `meetings[].similar` | How much the text matches the report before it, 0 to 1 |
| `meetings[].late` | On a report that came one or two months after it was due: `{due, months}` |
| `meetings[].filed` | On a missed meeting: when that report arrived, if it did |
| `meetings[].board_issue` | What the PMC wrote under "Issues for the Board". `raised` is false if it says there is nothing. Null if there is no such heading |
| `meetings[].themes` | Concerns found by the phrases in `phrases.toml`, each with the sentence that matched |
| `meetings[].stated_release` | The newest release the report names with a date |
| `recurring` | Themes found in two or more of the four newest reports |
| `promised` | Versions that the newest report still plans to release, if an earlier one of the six newest did too. Each has the sentence from every report. It does not say whether the version came out |
| `changes` | Sentences in the newest report that are not in the one before it |
| `follow_ups` | What a Director agreed to follow up, from the "outstanding action items" in the minutes of the past year: `owner`, `text`, `report` (the meeting whose report led to it), `status` in the Director's words (often empty), and the newest `minutes` that list it, with their `source`. Null if no minutes could be read |
| `mysteries` | Dates in the four newest reports that cannot be right, for the page's "Parsing Mysteries": `what` is odd, the `text`, what we `did` about it, the `date` of the report and its `source`. Often empty |
| `decisions`, `appointments` | Resolutions about the project, of any age |

`cache/report-history/index.json` has one summary row per project. Its `checked` is the day that
project was last read, because a run can cover one project only.

## Rules

[RULES.md](RULES.md) says in plain words what is looked for, and `phrases.toml` holds the
phrases. After a change there, apply it to the stored reports, without the network:

    python3 report-history/report_history.py --rebuild

## Cache

`cache/report-history/_cache/` keeps every meeting already read, and what the server said about each page. If
the text of an old meeting changes, the new text is used and the entry is marked `revised`.

## Limits

Reports are free text. A state, or the date of the last new committer, is found only if the
PMC used the usual wording. When it is not found, the field is empty.

Tests: `python3 -m unittest discover report-history/tests`
