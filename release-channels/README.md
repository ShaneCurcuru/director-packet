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

# Release channels

Lists the versions that each project published in the past year on GitHub, PyPI, npm and
crates.io, so that they can be compared with release votes.

## Run it

From the packet's top folder, with Python 3.14 or later and no packages:

    python3 release-channels/release_channels.py --project avro   # one project
    python3 release-channels/release_channels.py --due            # all that are due at the next meeting
    python3 release-channels/release_channels.py --group 1        # all that report in Jan, Apr, Jul, Oct
    python3 release-channels/release_channels.py                  # every project

GitHub is asked through the `gh` command line tool, or with the token in `GITHUB_TOKEN`. The
token needs no scopes.

## How it finds packages

It takes the names of the six busiest repositories from comdev-metrics, leaves out those of
websites, and looks for packages called `<name>` and `apache-<name>`. A package counts only if it
is ours: on npm and crates.io, its repository must be Apache's, or its homepage if it names no
repository. PyPI's feed gives neither, so there an author must have an apache.org address.

## Output

`cache/release-channels/<project>.json`:

| Field | Meaning |
| --- | --- |
| `schema` | Format version. Readers must refuse a version they do not know |
| `status`, `detail` | `ok`, or `degraded` when a site could not be read, and why. Older data for that site is kept |
| `checked`, `covers` | The day of the run, and the year that it covers |
| `packages` | One row for each with a version in that year: `channel`, `name`, `source` and `versions`, newest first, with the `date` of each |

Release candidates, betas, test builds, drafts and yanked versions are left out.

## Limits

- Packages with other names, such as npm scopes, are not found. So "nothing found" proves nothing.
- Docker Hub and Maven Central are not read. Docker tags are often moved or rebuilt, and Maven
  Central has no list that starts from a project's name.
- PyPI's feed has the 40 newest versions only.

Tests: `python3 -m unittest discover release-channels/tests`
