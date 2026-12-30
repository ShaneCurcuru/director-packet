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

# Questions

`ask(evidence, limits)` in `questions.js` compares what a PMC reported with the public
record. It returns questions, each with the facts and sources behind it, and a label for
every check. It uses no network, files or imports.

## Evidence labels

| Label | On the page | Meaning |
| --- | --- | --- |
| `met` | Met | The public record shows what the rule `expects` |
| `not-met` | Not met | It shows something else, so a question is raised |
| `unknown` | Unknown | The data is missing, or does not say |
| `person` | Needs a person | Public data cannot settle it, so a question is raised for someone to ask or judge |

Labels are not a score. Do not add them up. `asOf` is the date of the oldest source the
rule used, and `partial` means that some of the data is incomplete.

## Limits

`LIMITS` holds every number that a Director can change, with its default, its range and
what it means. The defaults are first guesses. Directors set their own in
[settings/](../settings/README.md), not here.

## What a rule has

| Field | Meaning |
| --- | --- |
| `id`, `area` | A fixed name, and the heading it goes under |
| `housekeeping` | Optional. `true` if the PMC can settle it without the Board. The page then shows its questions under "Housekeeping" |
| `needs` | The evidence it reads. An inner list means any one of them. If it is missing, the rule is skipped and listed in `skipped`, so missing data never reads as quiet |
| `expects` | What "met" stands for |
| `asks` | The questions it can raise |
| `answeredBy` | Optional. What the newest report can say about it. With `dormant`, a project that calls itself dormant is not asked; the check stays in `evidence`. With `themes` from `report-history/phrases.toml`, the PMC's sentence is quoted next to the question. Neither counts if a report was missed since |
| `about` | Why a Director might ask |
| `how` | What is checked, with the limits in use |
| `check` | The code. Its possible results are listed above `RULES` |

The "Scanning questions" page shows `asks`, `about`, `how` and `expects`. The tests fail if
a rule lacks them, or if `asks` differs from the code. They cannot tell whether `how` is
still true, so read it again when you change `check`.

`packet/sources.js` builds the evidence: `{ today, reports, roster, releases, lists, code,
activity, reviews, people, website, releaseChecks }`. All but `today` have a `status` and
`asOf`, the date of the data.

## Add a rule

1. Add it to `RULES` in `questions.js`, with every field above.
2. If it reads a new kind of evidence, load it in `packet/sources.js`, name it in
   `SOURCE_NAMES` in `packet/header.js`, and add its reader to `READERS` in
   `packet/code.js`.
3. If it needs a new number, add it to `LIMITS`, and use it in `how`. If `expects` names
   the number, make it a function of the limits.
4. Run `node --test questions/*.test.js packet/*.test.js`.

## The release comparison

The newest dated release in the report is compared with the release catalog, as it stood
two weeks before the meeting. With the default limits:

- If the catalog has one more than 60 days newer, the report may be out of date. This is not
  raised if the report mentions the newer version anywhere.
- If the catalog has neither that version nor any release within 31 days of its date, the
  release may not have gone through the ASF release process, or the catalog is behind.
