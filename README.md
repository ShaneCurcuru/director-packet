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

# Director packet

Web pages that help ASF Directors prepare for a Board meeting. For each project due
to report, a page puts what the PMC told the Board next to the public record, and
suggests questions you might ask. It gives no score: judging a community is the
Director's job.

**This is an alpha tool, for individual Directors to use on their own computers.** Expect
rough edges, and check a source before you rely on it. It is not an official ASF service, and
no ASF team has adopted it. If ASF teams want to incorporate parts of this work, the plan is
to write a proposal with them.

## Try it

You need Python 3.14 or later and a current web browser. Run every command in this
file from this folder.

    python3 packet/serve.py

Then open <http://localhost:8000/packet/>, choose a meeting, and pick a project. The
"Scanning questions" page explains every check and links to its code.

`serve.py` reads rosters, releases, and mailing list and code metrics from
projects.apache.org, and again after 12 hours. When it starts, it loads those of the projects due at
the next meeting in the background, which takes some minutes, because it waits between requests. A page
that you open meanwhile goes first, and takes some seconds. It tries a failed download again after five
minutes, and marks an older copy as incomplete. The rest comes from the collectors below.
The top of each project page shows which sources could be read (✓), are incomplete or still
being read (?), or could not be read (✗). A check without its data says "Unknown".

## Collect or refresh the data

Start with `report-history`, which feeds more checks than any other source. The others are optional.

| Command | Covers | Time |
| --- | --- | --- |
| `python3 report-history/report_history.py` | All projects | About 20 minutes |
| `python3 roster-changes/roster_changes.py` | All projects | About 20 minutes |
| `python3 site-links/site_links.py` | All projects | A few minutes |
| `python3 list-activity/list_activity.py --due` | Projects due at the next meeting | An hour or more the first time |
| `python3 release-checks/release_checks.py --due` | Projects due at the next meeting | An hour or more the first time |
| `python3 release-channels/release_channels.py --due` | Projects due at the next meeting. Needs a GitHub sign-in | About 20 minutes |
| `python3 code-reviews/code_reviews.py --due` | Projects due at the next meeting. Needs a GitHub sign-in | Depends on the number of pull requests |

- `--due` works with all seven. It reads who is due from Whimsy's public `committee-info.json`: the
  projects whose quarter it is, and those that are late, new or report every month. It is about the
  next meeting only, and Whimsy's file can take some days to change after a meeting.
- The last four also take `--group`, for one quarterly cycle without the others. Group 1 reports in
  January, April, July and October. Group 2 starts in February, and group 3 in March.
- Without `--due` or `--group`, a collector reads every project.
- Four sections of a project page have a **Refresh** button, which runs the collector for that project:
  list mail, release votes and files, chair and roster, and Board reports. Do not press one
  while the same collector runs in a terminal or from a second `serve.py`, because both would write to
  the same files.
- To refresh one project without the page, use `--project samza` with any of them.
- Most of the time is spent waiting, because the collectors go slower than each site asks.
- Run them once a month, after the Board publishes minutes.

You can also start a collector with [uv](https://docs.astral.sh/uv/), which finds a suitable
Python itself: `uv run report-history/report_history.py`.

Collectors can read public lists from a mail archive on your computer, which
[`mail-archive/`](mail-archive/README.md) can make for you. This is optional.

Collectors need only Python's standard library. If a download fails, the old data stays
and is marked as incomplete. Each folder's README describes its output and limits.

## Private mail stays on your computer

Anything from a private mailing list stays on your computer. It never goes to a cloud provider, or to an
AI agent whose model runs somewhere else. The packet does not open a local mail folder unless its rules
say that the list is public. [mail-archive/README.md](mail-archive/README.md) has the rules, and how to change
them for a list.

The packet cannot stop another program from reading your mail folders. So do not let an AI agent into a folder
that holds private mail.

## Where collected data is kept

Everything that is downloaded goes in one folder, `cache/`, with a folder in it for each
module. It is not part of the packet and must not be checked in: it holds names of people
who wrote to lists or reviewed code. Git ignores it, wherever it is.

To keep it somewhere else, do one of these:

- **For good:** put `"cacheDir": "~/asf-cache"` in `settings/my-settings.json`. See
  [settings/README.md](settings/README.md).
- **For one run:** add `--cache-dir ~/asf-cache` to the command. Use the same folder for the
  collectors and for `packet/serve.py`.

If you change the place, move the folder there yourself. Its `roster-changes/` part cannot be
collected again.

## Set your own limits

The checks use limits, such as five years with the same chair. To use your own, copy
`settings/example-settings.json` to `settings/my-settings.json` and change it. See
[settings/README.md](settings/README.md).

## Where the data comes from

| What | Source | Read by |
| --- | --- | --- |
| Reports, Board decisions, chair appointments | [Published Board minutes](https://www.apache.org/foundation/board/minutes/) | `report-history/`, `roster-changes/` |
| Rosters, release dates, mailing list and code totals | [comdev-metrics](https://projects.apache.org/metrics/), which takes release dates from the [release catalog](https://release-catalog.apache.org/) | `packet/serve.py` |
| Who joined or left a PMC | [Whimsy's public files](https://whimsy.apache.org/public/) | `roster-changes/` |
| Who reports at the next meeting | Whimsy's `committee-info.json` | `packet/serve.py`, and collectors with `--due` |
| Mail by people and by tools, PMC members seen, threads about the project's future | [Public list archives](https://lists.apache.org/) | `list-activity/` |
| Release votes, signatures and checksums, usual gap between releases | [Apache Trusted Releases](https://releases.apache.org/) (ATR), and the list archives for votes | `release-checks/` |
| Links on project websites | Whimsy's daily scan, and the homepages | `site-links/` |
| How many people review code | GitHub | `code-reviews/` |
| Versions published outside apache.org | GitHub, PyPI, npm and crates.io | `release-channels/` |

## Limits

- **The report for the coming meeting is not shown.** Published minutes run about a month behind.
- **Text is matched by rules.** Unusual wording is missed, and a match can be wrong. Open
  the source before you raise a question.
- **Some facts are not public,** so the packet leaves them out: Director comments, Director and
  PMC notes, private lists, and past departures from a PMC, which are in `committee-info.txt`.
  The Board agenda tool, `apache/tooling-agenda`, has much of this.

Keep private data out of these folders, because they are meant to be publishable.

## How the packet reads apache.org

All requests to apache.org go through `access/asf_access.py`, by these rules:

1. **Always wait between requests.** Before anything else, read the host's robots.txt to learn
   its timer (Crawl-delay). If there is none, assume 2 seconds.
2. **Wait at least 20% longer** than the timer, a Retry-After header or the host's
   documentation asks. So www.apache.org, which asks for 4 seconds, gets 4.8, and a host
   without a timer gets 2.4. A host that stays busy is left alone for the rest of the run.
3. **Respect what robots.txt disallows while developing new work.** `.json` files and API
   addresses (`/api/`) are meant for programs, so those may always be read, with the wait.
4. **When a person runs a tool, disallow does not stop it.** robots.txt is written for general
   web agents, and a Director who runs the packet is a person doing ASF work. The waits
   still apply.
5. **For releases, ask ATR** before any other source.

You are a person running the tool, so rule 4 is the default. Add `--respect-disallow` to a
collector or to `packet/serve.py` when you develop, or when a schedule or an AI agent starts it.

These are rules for the ASF's own hosts. For a project website on another domain, robots.txt is
always obeyed in full. The waits are shared by everything that runs on one computer, so two
collectors at once do not send requests faster.

`access/due_projects.py` finds the projects for `--due`, and has copies in the same way.

To change a rule, edit `access/asf_access.py` and run `python3 access/copy_to_modules.py`,
because each module has its own copy. A new collector must use its `Access` class; the
tests look for ones that do not.

## The folders

Each folder can be tested, moved or replaced on its own, so that a team could take over just
one. They share data files, not code. The exceptions are that `packet/` imports `questions.js`
and `settings.js`, and that modules have copies of files in `access/`.

| Folder | What it does |
| --- | --- |
| [`packet/`](packet/README.md) | The web pages |
| [`questions/`](questions/README.md) | Turns evidence into questions |
| [`settings/`](settings/README.md) | Your own limits |
| [`report-history/`](report-history/README.md) | Reads published Board minutes |
| [`roster-changes/`](roster-changes/README.md) | Dates each change of chair, and logs who joined or left. **Do not delete `cache/roster-changes/`**: departures cannot be found again |
| [`list-activity/`](list-activity/README.md) | Reads the public list archives |
| [`mail-archive/`](mail-archive/README.md) | Optional: keeps a copy of public lists that you name on your computer |
| [`release-checks/`](release-checks/README.md) | Follows release votes and checks release files |
| [`site-links/`](site-links/README.md) | Checks the website links that ASF policy asks for |
| [`code-reviews/`](code-reviews/README.md) | Counts code reviewers on GitHub |
| [`release-channels/`](release-channels/README.md) | Lists versions published on GitHub, PyPI, npm and crates.io |
| `access/` | The rules above, the place of the cache, who is due, and the mail service, as code |
| [`design/`](design/DESIGN.md) | Colors, type and layout. Evidence labels have [their own design](packet/evidence/DESIGN.md) |
| [`upstream/`](upstream/README.md) | Fixes proposed to other ASF projects |

[DIRECTOR-PACKET-2.0.md](DIRECTOR-PACKET-2.0.md) lists ideas for later. None of them is built.

## Change the packet

[AGENTS.md](AGENTS.md) has the working rules, for people and for AI agents. They follow the ASF Tooling
team's [example](https://github.com/apache/tooling-asf-example) and
[devkit](https://github.com/apache/tooling-devkit). You need [uv](https://docs.astral.sh/uv/) 0.12.2 or later,
and Node.js for the tests of the pages (tried with version 22). In each new clone, run this once:

    uv run prek install

Git then checks each commit, and runs all tests before a push. To run the checks yourself:

    uv run prek run --all-files
    uv run pyright
    uv run pytest
    node --test design/*.test.js questions/*.test.js settings/*.test.js packet/*.test.js

No test needs the network. One module's tests also run with Python alone:
`python3 -m unittest discover report-history/tests`.

### Extra review by a fresh agent

An AI agent that did not write the code tries to break it. This costs time and tokens, so it is not
done for every change.

- **When:** before the packet is published, and for a risky change. That is one to `access/`, to
  `packet/serve.py`, to what a collector writes to or removes from `cache/`, or to how the pages show
  text from mail and reports. Whoever makes the change starts the review.
- **What runs:** one new agent, without the author's reasoning, gets the diff and
  [the devkit's review prompt](https://github.com/apache/tooling-devkit/blob/e7a056e/.claude/commands/adversarial.md).
  Leave out its parts on containers and databases, which the packet does not have. The agent changes
  nothing and makes no request to apache.org.
- **Afterwards:** check each finding before acting on it. The commit message says that the review ran
  and what came of it.

### To be reviewed: containers

The collectors share their waits through the computer's temporary folder. If we move to containers, we
should re-evaluate how waits work, because each container would keep its own.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). The ASF does not own this work
now. It is kept so that it could become ASF code later: only material under the Apache License, or
under licenses that the ASF puts in [Category A](https://www.apache.org/legal/resolved.html#category-a),
may go in. The heading font, Roboto 2.0, has the Apache License too; see
[packet/fonts/](packet/fonts/README.md).
