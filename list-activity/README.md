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

# List activity

Reads the public archives at <https://lists.apache.org/> and reports who is on each
project's discussion lists: people or tools, and which PMC members. It never reads
private lists.

If you keep a public list in a [local folder](../settings/README.md#mailing-lists-on-your-computer), a finished month
comes from there when it has exactly as many mails as the archive counts. The current month, and any month
that differs, still comes from the archive.

## Run it

From the packet's top folder, with Python 3.14 or later and no packages:

    python3 list-activity/list_activity.py --project samza   # one project
    python3 list-activity/list_activity.py --due             # all that are due at the next meeting
    python3 list-activity/list_activity.py --group 1         # all that report in Jan, Apr, Jul, Oct
    python3 list-activity/list_activity.py                   # every project

The first run for one group takes an hour or more, with 2.4 seconds between requests to
the archive. Later runs read only the current month, and the one before it until it is final.

## Output

`cache/list-activity/<project>.json`:

| Field | Meaning |
| --- | --- |
| `schema` | Format version. Readers must refuse a version they do not know |
| `status` | `ok`, or `degraded` when a download failed and older data was kept. `detail` says why |
| `checked`, `covers` | The day of the last good run, and the months included |
| `by_month` | For the past 12 months and this one: `total`, `people`, `automated`, and `tools` by kind |
| `lists` | The same totals for each discussion list |
| `last_person` | Date, list and thread of the newest message written by a person |
| `pmc_seen` | PMC members seen in the past six full months and this one. `wrote`: wrote to a list. `tools_only`: named only in a Jira or GitHub notice |
| `threads` | Threads about the Attic, a roll call or the state of the project |
| `user_threads` | For each month, `threads` that people started on user lists, and those `unanswered` by anyone else so far. `notices`, such as announcements, votes and security advisories, are in neither |

## How it decides

- **Which lists.** Discussion lists only, such as dev@ and users@. Lists for commits,
  issues, builds and announcements are left out.
- **People or tools.** By sender and subject. GitHub, Jira, Bugzilla, Jenkins and commit
  notices count as automated, even when they carry a person's name. A person's reply to one
  of them counts as mail by a person.
- **PMC members.** By committer id or full name, ignoring accents, word order and middle
  initials. Someone who writes under another name is not recognised, so read the number as
  "at least".
- **Threads.** By subject line, with the phrases in `topics.toml`.

After a change to `topics.toml`, or to the rules for tool mail in the code, apply it to the
stored mail with `python3 list-activity/list_activity.py --rebuild`. That downloads only the
public PMC rosters.

## Cache

`cache/list-activity/_cache/` keeps each finished month. For mail by people it holds the sender's name,
subject, time and id, never the text or a full address.

## Limits

- Mail sent to many projects at once, such as event news, counts as mail by a person.
- The archive sends at most 15,000 mails for one request, and its count of them (`hits`) stops there too.
  So if a list had more in one month, the rest would be missing without a warning. That is
  unlikely: in the data of one reporting group, the largest month had 3,871 mails. It matters if a request
  ever covers more than a month. Not reported to PonyMail yet.
- Slack, GitHub Discussions and private lists are not counted.

Tests: `python3 -m unittest discover list-activity/tests`
