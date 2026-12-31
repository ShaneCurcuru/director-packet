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

# Site links

Checks whether each project's homepage has the links that
[ASF policy](https://www.apache.org/foundation/marks/pmcs#navigation) asks for.

## Run it

From the packet's top folder, with Python 3.14 or later and no packages:

    python3 site-links/site_links.py                   # every project, a few minutes
    python3 site-links/site_links.py --project samza   # one project
    python3 site-links/site_links.py --due             # all that are due at the next meeting
    python3 site-links/site_links.py --browser "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

Use `--browser` with the path of Chrome or Chromium when you can. A few homepages are built
by a script, and without a browser their links are `unknown`.

The browser gets every file through this module, one at a time and with the wait that each
apache.org host is due. So a page with many scripts can take a minute or more.

## Which links

| Link | ASF policy |
| --- | --- |
| ASF homepage, License, Sponsorship or Donate, Sponsors or Thanks, Security, Privacy | Required ("must feature") |
| Current ASF event | Recommended ("asked to") |

`links.toml` lists them, with the addresses that count. The same policy requires a trademark
notice. That is text, not a link, so it is not checked here.

## How it decides

1. It downloads [Whimsy's daily scan](https://whimsy.apache.org/site/) of all homepages.
2. Whimsy matches most links by their text, so it misses "License ↗". Where the scan lacks a
   link, or has it going somewhere unexpected, this module reads that one homepage and
   looks for the address.
3. A link is `not_found` only when both came up empty.

## Output

`cache/site-links/<project>.json`:

| Field | Meaning |
| --- | --- |
| `schema` | Format version. Readers must refuse a version they do not know |
| `status` | `ok`; `degraded` when the scan is old or part of the homepage could not be read; `missing` when Whimsy did not scan the site or could not read it |
| `detail` | Why the status is not `ok` |
| `failed` | `true` when the status is `missing` because something went wrong. The page then says so under "Parsing Mysteries" |
| `checked`, `covers` | The date of the scan |
| `homepage_read` | The day this module read the homepage, or `null` if it had no need to or could not |
| `site`, `source`, `policy` | The homepage, Whimsy's page about it, and the policy |
| `links` | One row for each link, with its `state`, its `href`, the `expected` address, and who saw it: `scan` or `homepage` |

| `state` | Meaning |
| --- | --- |
| `found` | It goes to an address that the policy names |
| `other` | It has the right name but goes to another address |
| `not_found` | Neither the scan nor the homepage has it |
| `unknown` | The homepage could not be read, so this is not a gap |

## Cache

`cache/site-links/_cache/` keeps the last scan, which is used if a download fails, and the links on each
homepage it read, for seven days.

## Limits

- Only the homepage is read. The policy covers all top level pages.
- A project's own security page counts as a link. Whether it explains how to report a
  vulnerability is not checked.
- Without `--browser`, a page that a script fills in only partly can lead to a wrong
  `not_found`.

Tests: `python3 -m unittest discover site-links/tests`
