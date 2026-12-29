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

# Director Packet 2.0: possible future features

A list of ideas, not a plan. Nothing here is built or scheduled. Add an idea at
the end, with who asked for it and whether it needs private data.

| # | Idea | Data | Asked for by |
| --- | --- | --- | --- |
| 1 | Private notes, and setting questions aside for a year | **Needs private data** | Shane Curcuru, 2026-12-26 |
| 2 | Follow-up tracking | **Needs private data**, in part | From the first plan for the packet, 2026-12-24 |
| 3 | Share of work by PMC members and by other committers | Public | Shane Curcuru, 2026-12-26 |

## 1. Private notes, and setting questions aside

A private store of a Director's notes. A Director who knows that a project is fine on
some points can say so: "ignore questions P and Q on project X for one year". Those
questions then stay off that project's page until the year is over.

What is ready for it:

- Every question has a fixed id, such as `chair-changed`, that a note can name.
- `settings/my-settings.json` shows how a Director's own file can stay out of the packet.

To decide first:

- **Overlap.** The Board agenda tool, `apache/tooling-agenda`, already has much of the
  notes functionality. Should the store be there, with the packet reading it?
- **Who sees a note:** one Director, or all of them?
- **What the page shows:** nothing, or a line such as "2 questions set aside until
  2027-12-26"? With a line, nobody takes the gap for a clean result.
- **New facts.** Should a question come back early if its facts change, for example
  if a new chair is appointed?
- **Where it is kept.** It must stay out of the packet's folders, because they are meant
  to be publishable.

## 2. Follow-up tracking

Matches a concern to a next step, such as a PMC roll call, ComDev mentoring or an Attic
discussion, and tracks whether it happened, with a dated log for each project.

The packet already lists the follow-ups in published minutes. Newer ones are only in the
agenda tool, which is private.

## 3. Share of work by PMC members and by other committers

How much of the commits and list mail comes from PMC members, and how much from committers
who are not on the PMC. `list-activity/` already matches names on list mail with the PMC
roster, and `roster-changes/` already reads the public list of each project's committers.
