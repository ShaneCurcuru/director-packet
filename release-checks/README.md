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

# Release checks

Four things about each project's releases: how its release votes ended, how many PMC members
voted, whether its current files have signatures and checksums, and how long it usually goes
between releases. Public
sources only.

## Run it

From the packet's top folder, with Python 3.14 or later and no packages:

    python3 release-checks/release_checks.py --project samza   # one project
    python3 release-checks/release_checks.py --due             # all that are due at the next meeting
    python3 release-checks/release_checks.py --group 1         # all that report in Jan, Apr, Jul, Oct
    python3 release-checks/release_checks.py                   # every project

It is slow, because Apache Trusted Releases (ATR) allows 500 requests an hour, so this sends
one every 8.64 seconds:

- The very first run reads ATR's whole list of releases, which takes about five minutes. After
  that, the first run of a day reads only the newest ones. The whole list is read again when the
  number of releases does not fit, or after 30 days (90 with `--project`). Until then, a release that
  is not among the newest 1,000 and was archived meanwhile can still count as current.
- Then it reads the files of each component that has a new release. Files that were complete are
  not read again. Files that lacked something are read again after 20 days, but not with
  `--project`, so that a Refresh button is quick. To look at those of one project now, for
  instance before you ask its PMC about them, use `--project samza --recheck`.
- A first run for one group can take an hour or more.

## Sources

| What | Where |
| --- | --- |
| Release dates and files, and votes held in ATR | The [ATR API](https://releases.apache.org/docs/reference-api-cli#api-endpoints): `/api/projects/list`, `/api/releases/list`, `/api/catalog/project/<component>` |
| All other release votes | Public list archives, <https://lists.apache.org/>. ATR has no record of votes held only by mail, or that never led to a release |
| Members of each PMC, and their names | LDAP, as [Whimsy](https://whimsy.apache.org/public/) publishes it: `public_ldap_projects.json` and `public_ldap_people.json` |
| When they joined | Whimsy's `committee-info.json`. LDAP has no join dates |
| List of committees | comdev-metrics, <https://projects.apache.org/metrics/> |

ATR has old releases too, so nothing else is needed for dates and files. Links go to the
[release catalog](https://release-catalog.apache.org/), which shows the same data as pages;
"the catalog" below means that data.

The catalog lacks some releases, such as the first ones of a new component. So when a version that
passed a vote is not in it, and no later vote on the component followed, this looks in the
[list of all files](https://downloads.apache.org/zzz/) that are in the download area now. That list
is one file of 14 MB, read once a day at most, and only if a vote needs it. With
`--respect-disallow` it is left out.

## Output

`cache/release-checks/<project>.json` has `schema`, `status`, `checked`, `covers` and three parts. Each part
has its own `status`: `ok`, `degraded` (a download failed; older data was kept) or `missing`,
with the reason in `detail`. Missing is never zero. The `detail` at the top joins the reasons of
what could not be read. If all parts are missing, `failed` says whether a failed download was a cause.

**`votes.list`**, newest first: `subject`, `versions`, `candidate`, `list`, `started`, `ended`,
`published`, `source`, `end_source`, `followed` (a later vote on the same component, or a
published release), `retried` (a later vote on the same version), `hours` (from the call to the mail that closed it), `plus_ones` and `state`:

| State | Meaning |
| --- | --- |
| `result` | A result was posted, ATR recorded one for this vote, or the vote was closed and no newer candidate followed. It does not always mean that the vote passed: open the mail |
| `cancelled` | A mail says that the vote was cancelled or failed, and the version was not published without another vote |
| `replaced` | No clear outcome, but a newer candidate for the same version followed |
| `published` | No closing mail was recognised, but the version is in the catalog with a date from 7 days before the vote to 90 days after its start. Most of these votes did pass; the wording was unusual |
| `open` | None of these, and it is 14 days old or less, or newer than the catalog |
| `no-result` | None of these after 14 days |

`plus_ones` is null unless this was the last vote on a version, and a mail says that it passed or the version was published, and the roster
could be read. `members` are
the PMC members who voted +1 or are named in the result, `late` those who did so after the vote
ended, `caller` the member who called the vote if they never wrote +1, `others` everyone else
who voted +1. Someone who joined the PMC after the vote is in
`others`, with `joined`. `says_binding` means that the person called the vote binding, and `maybe` that the name is close to
a member's, but not close enough to say so. It is null too if there are fewer than three `members` and a mail that
could hold a vote could not be read.

`download` is there if a vote with a `result` ended more than 14 days ago and was not `followed`. It is a file in
the download area with that version, or null if there is none. `votes.no_downloads` says why the
download area could not be looked at, and is null if it could, or did not have to be.

**`files`**: `releases` and `packages` counted, `unread` releases (without a file list, or not
readable), and one entry for each release with packages that lack a signature
(`no_signature`), a checksum (`no_checksum`), or a checksum newer than MD5 and SHA-1
(`old_checksum`). Its `checked` says when they were last looked at. Maven `.pom` files are not counted as packages.

**`cadence`**: `usual_gap_days` (the median over five years; null with fewer than five
releases), `longest_gap_days`, `releases`, `components` and `last`. Releases within a week of
each other count as one.

## How it reads votes

- **Which votes.** The subject has a vote mark such as `[VOTE]`, and a version with the word
  "release", a candidate number, or little else. Votes on proposals (KIP, FLIP and so on),
  people or code moves are left out.
- **How they ended.** By marks such as `[RESULT]` or `[CANCEL]`, matched by thread or by
  component, version and candidate. If there is none, by a reply from the person who started
  the vote that says that it passed, closed or was cancelled, or that gives a count of three
  or more binding votes.
- A vote is never counted as a release. Only the catalog says what was published.

The subjects and phrases in `tests/` are real ones, so add new forms there first.

## Limits

- If one version had several candidates, a mail with a wrong number, or with none, can put a
  result on the wrong candidate.
- The archive gives the first 200 characters of each mail. The last few mails are read in
  full only when a vote would otherwise be `no-result`, or would have fewer than three votes by
  PMC members. A result in unusual words can still be missed.
- Lists of mail in the archive shorten addresses, so voters are matched to the PMC by name. Where
  that fails, a mail from an apache.org address is opened, which gives the Apache ID. A vote is
  missed if the person writes from another address under another name, has left the PMC since,
  or voted on a private list. The caller's own vote is in
  `members` only if they say so.
- The catalog can miss a signature or checksum whose name differs in upper and lower case,
  such as `.MD5`. It can also lag by some days.
- A version is looked for in the download area by its number, so another component's recent file
  with the same number hides that it is missing. A version replaced by a newer vote is not looked for.
- Files are not downloaded and signatures are not verified. KEYS is not checked.

## Cache

`cache/release-checks/_cache/_atr.json` is ATR's list of releases, brought up to date once a day, and
`_downloads.json` the download area's list of files from the past 13 months. The other files in
`cache/release-checks/_cache/` keep the subject, time, list, sender's name and ids of vote mail, never the
text or an address (a sender without a name gets a short code), and what was found for each release.

Tests: `python3 -m unittest discover release-checks/tests`
