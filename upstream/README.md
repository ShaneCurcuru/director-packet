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

# Fixes proposed to other ASF projects

Problems found in tools that the packet relies on. On 24 December 2026, the fixes were
opened as draft pull requests. Those are the current versions; the patches here are the
first drafts, kept for reference.

| Pull request | Problem | Patch here |
| --- | --- | --- |
| [comdev-metrics #37](https://github.com/apache/comdev-metrics/pull/37) | The daily refresh overwrites older months of mailing list data | `comdev-metrics-list-history.diff` |
| [comdev-metrics #38](https://github.com/apache/comdev-metrics/pull/38) | Mailing lists created after a project was first cached are never found | The same file |
| [comdev #84](https://github.com/apache/comdev/pull/84) | The PonyMail MCP tool describes date ranges wrongly | `comdev-ponymail-timespan.diff` |

#37 and #38 change the same function, so the second one to be merged needs a rebase.

## Lost mailing list history (#37)

The reply to a refresh has two months of mail but names every month, so participant counts
for older months become 0, and 12-month totals become two-month ones. On 24 December 2026,
535 of 753 lists on the live site had no participants before October. This is why the packet
does not show monthly participant counts.

## Date ranges in PonyMail (#84)

The tool says to write a date range with a space between the two dates. The server needs a
vertical bar, and otherwise searches the last 30 days without an error. The packet's own
collectors use the bar.
