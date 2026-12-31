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

# What we look for in Board reports

These rules find leads for a person to read. A match means "these words are
here", not "this project has a problem". No match means only that the usual
words were not found.

The phrases are in [phrases.toml](phrases.toml), each with real examples of what
must and must not match. Edit that file, run the tests, then run
`python3 report-history/report_history.py --rebuild` from the packet's top folder.

## Issues raised for the Board

We read the text under a heading such as "Issues for the Board" or "Issues
requiring Board attention", up to the next heading. The heading can also run on
from the project status, or just say "Issues". It counts as raised unless
it says there is nothing, for example "None", "N/A", "Not at this time" or "There
are no issues requiring Board attention".

- "None. We graduated in August." counts as nothing raised.
- "None, but why were we asked for this?" counts as raised.
- "No help needed at this time" counts as nothing raised, but only when the PMC says nothing else.
- With no such heading, the answer is unknown, not "none".

## Concerns that come back

Each sentence the PMC wrote is checked for these themes. Headings, questions, and
the description and membership sections are left out.

| Theme | What it looks for | Phrases, for example |
| --- | --- | --- |
| Too few active people | A shortage of committers, PMC members, reviewers or volunteers | "lack of active committers", "small number of maintainers", "need more reviewers", "struggle with committer bandwidth" |
| Reliance on one company | The PMC saying that most of its people or work come from one company, or that it needs people from more | "developed mostly by two developers of the same company", "contributors are coming from the same company", "improve organizational diversity" |
| Change of chair | The chair leaving, or the PMC choosing a new one | "new PMC chair", "chair has stepped down", "chair has not been active" |
| Release held up | A release that is late, blocked or has nobody to manage it | "release has been delayed", "blocking the release", "need a release manager" |
| Security reports waiting or piling up | Open or unpublished security issues, and the load from AI-written reports | "outstanding security issues", "CVEs were not published yet", "AI-generated reports" |
| Trademark problem | A trademark issue that is not described as resolved | "trademark issue", "misuse of the trademark" |
| Future of the project | The Attic, ending the project, or joining another PMC | "Attic", "retiring the project", "the project is winding down" |
| Trouble with Board reports | The PMC saying that a report was late or missed | "missed the last Board report", "delays in Board reporting" |

A match is dropped if "no", "any", "without" or a similar word comes just before
it, as in "no known trademark issues".

A theme is **recurring** when it is in at least two of the four newest reports. A
Director can raise that number in `settings/`.
The same sentence copied from one report to the next counts, because it is still
unresolved.

Themes are not looked for in reports of the Incubator and the Attic, since those
describe other projects.

## Late reports

The minutes name each expected report that did not arrive. If the PMC files one
or two months later, that report is **late**. After three months the next regular
report is due, so the first one is **missed**.

## Dates that cannot be right

A report can say that a release came out on 2026-06-31, or on a day after the report itself.
We do not use such a date for a release, a new committer or a new PMC member. The project page
quotes the sentence under "Parsing Mysteries", from the four newest reports.

- "5.19.7 was released on 2026-06-31" is quoted, because June has 30 days.
- "Foo 2.0 will be released on 2027-01-01" is not, because it is a plan.
- We do not suggest the right date. The mistake can be in the day, the month or the year.

## Known limits

- The first version was tuned on the 2,487 reports published from December 2023 to
  November 2026. It has not been reviewed by PMC chairs or Directors.
- A match does not know whether the matter was settled. "The Board approved a new
  chair" still counts under "Change of chair".
- Expect to miss unusual wording, and to add phrases.
