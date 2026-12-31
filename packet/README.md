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

# Packet

The web pages, with no build step and no packages. Start them with `python3 packet/serve.py`.

| Page | Shows |
| --- | --- |
| `index.html` | The projects expected at a meeting |
| `project.html?id=samza` | One project: questions, facts, all checks and past reports |
| `scanning.html` | Every check: what it asks, why, how it works, and its code |
| `code.html` | One source file of the packet, for the links to code |

## The scripts

- `serve.py` shows the pages to this computer only. It puts the cache at `/cache/`, wherever it
  is on the disk, and fetches the live files of comdev-metrics into `/cache/metrics/`, one at a
  time with the wait that projects.apache.org asks for. It loads those of the next meeting ahead. Another web server cannot replace it.
  It starts the collector of a Refresh button, for one project and one at a time: see `Refresh` there.
  It answers only these pages, not other websites, and shows only the folders that they use.
  A new module's folder must be added to `COLLECTED` there.
- `asf_access.py`, `cache_folder.py` and `due_projects.py` are copies. Change the ones in `../access/`.
- `sources.js` loads all data, and knows where it lives. Each source loads on its own, so
  one failure leaves the rest of the page working.
  In the same way, `part()` in `view.js` keeps one card that fails from taking the page with it.
- `due.js` works out who is expected. For the next meeting it takes this from Whimsy's
  `committee-info.json`, which `serve.py` keeps beside the metrics. For later meetings, or without that
  file, it uses the reporting cycle in the public committee list. New projects then report monthly for
  three months, and a project with no report at the latest published meeting is added, though it may
  have reported since.
- `project.js`, `index.js`, `scanning.js` and `codeview.js` each build one page.
- `header.js` builds the top of a project page, and has the names of all sources.
- `passages.js` finds the lines of a report that a "See the report" link opens.
- `cards.js`, `people-card.js`, `release-card.js`, `settings-card.js` and `sections.js`
  build parts of those pages.
- `refresh.js` builds the line with a card's collection date and Refresh button. It takes the time from
  the data file, so a module must not rewrite files that did not change. For a button on
  another card, add the module there and to `REFRESHED` in `serve.py`. Its collector must take `--project`,
  `--cache-dir` and `--respect-disallow`, and end with an error code when something is missing.
- `mysteries.js` builds "Parsing Mysteries", the last card: data that cannot be right, what we did
  about it, and each source that failed or is incomplete. If a module fails the first time it runs, it
  leaves no file, so the page says "not collected". To add to it, a module lists entries under `mysteries` in its data file, as
  [report-history/](../report-history/README.md) does.
- `changes.js` works out what is new since the last report. Its `HOW` text explains that
  on the page, so change both together.
- `code.js` knows which code is behind each check. When the packet has a repository, set
  `REPOSITORY` at the top, and the links go there instead of to `code.html`.
- `view.js` has the small helpers that the pages share. It writes text only: no data is ever
  treated as HTML.
- `fake-page.js` is for the tests only.

The text on `scanning.html` comes from the rules in `../questions/questions.js`, so edit it there.

## JSON for other programs

`export.js` prints one project's questions and evidence as JSON, for a script or an AI agent. It needs
Node.js, and `packet/serve.py` running:

    node packet/export.js samza
    node packet/export.js samza http://localhost:8001/   # another port

| Field | Meaning |
| --- | --- |
| `schema` | Format version. Readers must refuse a version they do not know |
| `project`, `name`, `generated` | The project, and the day of this output |
| `notes` | How to read the rest. An agent should follow these |
| `sources` | For each source: `status` (`ok`, `degraded` or `missing`), `asOf` and `detail` |
| `limitsChanged`, `problems` | Limits that a Director set, and settings that could not be used |
| `reports` | The four newest published reports, newest first: `date`, `source` and the full `text`. Null if none were collected. It never holds a report for a coming meeting |
| `questions` | Each question, with `because`, `sources`, `status`, `asOf` and `partial` |
| `evidence` | One row for each check, also those that raised nothing. For the labels, see [questions/](../questions/README.md) |
| `mysteries` | Data that cannot be right, such as a date that does not exist, and sources that failed or are incomplete. Not findings about the project |

The [board-review](../.claude/skills/board-review/SKILL.md) skill tells an AI agent how to judge this output.

## The look

- `style.css` holds the layout. Its colors, sizes and fonts come from `tokens.css`, which is
  generated: change `../design/tokens.json` instead. See [DESIGN.md](../design/DESIGN.md).
- `evidence/` holds the labels, dates and notes about evidence. See
  [its own DESIGN.md](evidence/DESIGN.md).
- `fonts/` holds the heading font and its license.

## Limits of the live data

- Mailing list counts include automated mail, unless `list-activity` has data for the project.
- The packet's release dates come from the release catalog through comdev-metrics. An older
  date can be the day the files were moved to the archive.
- Monthly participant counts are not shown. On 24 December 2026 the live data had lost most
  months before October 2026. A fix is proposed: see [upstream/](../upstream/README.md).
