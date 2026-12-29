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

# Code reviews

Counts how many different people review each project's pull requests on GitHub.

## Run it

From the packet's top folder, with Python 3.14 or later and no packages:

    python3 code-reviews/code_reviews.py --project kafka   # one project
    python3 code-reviews/code_reviews.py --group 1         # all that report in Jan, Apr, Jul, Oct
    python3 code-reviews/code_reviews.py                   # every project

GitHub's search needs an account, though the data is public. Sign in to the `gh` command
line tool, or set `GITHUB_TOKEN` to a token with no scopes. The names of the repositories
come from comdev-metrics, on projects.apache.org.

## Output

`cache/code-reviews/<project>.json` covers the last three full months:

| Field | Meaning |
| --- | --- |
| `schema` | Format version. Readers must refuse a version they do not know |
| `status` | `ok`; `degraded` (incomplete or older data); or `missing` (no active GitHub repository). `detail` says why, when it is known |
| `checked`, `covers` | The day of the last good run, and the months included |
| `repos`, `repos_left_out` | The repositories read, and how many more there are |
| `merged`, `read` | Merged pull requests, and how many of them were read |
| `reviewed` | Of those read, how many had a review by someone other than the author |
| `reviewers` | Different people who reviewed someone else's pull request |
| `reviewers_of_two` | Those who reviewed two or more |
| `busiest_share` | Share of the reviewed pull requests that the busiest reviewer looked at |
| `by_month` | `reviewers` for each month |

## Cache

`cache/code-reviews/_cache/` keeps GitHub user names, to count each person once across months. The
published file has numbers only.

## Limits

- Bots and review tools are left out. The list is `BOTS` in the code.
- Plain comments do not count as reviews. Nor does review by mail or in Jira.
- It reads the 10 repositories with the most commits, and up to 1,000 pull requests from
  each in a month.

Tests: `python3 -m unittest discover code-reviews/tests`
