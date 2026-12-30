---
version: alpha
name: Director packet
description: Calm reading pages for ASF Directors, in the spirit of projects.apache.org.
colors:
  light:
    primary: "#b84600"
    link: "#1f5fa8"
    source-link: "#7c297d"
    focus: "#1f5fa8"
    surface:
      page: "#f7f8fa"
      card: "#ffffff"
      inset: "#f7f8fa"
    text:
      default: "#1d2129"
      muted: "#5a6270"
    border:
      default: "#d9dde3"
      control: "#7b8493"
    masthead:
      surface: "#242930"
      text: "#ffffff"
      rule: "#e8762c"
    source:
      ok-surface: "#e3f3e6"
      ok-text: "#24602d"
      partial-surface: "#fdf1cf"
      partial-text: "#735000"
      missing-surface: "#eceff3"
      missing-text: "#5a6270"
  dark:
    primary: "#f0a36b"
    link: "#8dbcf0"
    source-link: "#d9a0da"
    focus: "#8dbcf0"
    surface:
      page: "#16191e"
      card: "#1f242b"
      inset: "#16191e"
    text:
      default: "#e4e6ea"
      muted: "#a3abb8"
    border:
      default: "#383e48"
      control: "#7b8493"
    masthead:
      surface: "#242930"
      text: "#ffffff"
      rule: "#e8762c"
    source:
      ok-surface: "#1b3522"
      ok-text: "#9ad3a5"
      partial-surface: "#3a2f14"
      partial-text: "#ecc979"
      missing-surface: "#383e48"
      missing-text: "#a3abb8"
typography:
  page-title:
    fontFamily: Roboto, Helvetica, Arial, sans-serif
    fontSize: 1.75rem
    fontWeight: 500
    lineHeight: 1.2
  section-title:
    fontFamily: Roboto, Helvetica, Arial, sans-serif
    fontSize: 1.25rem
    fontWeight: 500
    lineHeight: 1.3
  masthead:
    fontFamily: Roboto, Helvetica, Arial, sans-serif
    fontSize: 1.125rem
    fontWeight: 500
    lineHeight: 1.2
  question:
    fontFamily: system-ui, Helvetica, Arial, sans-serif
    fontSize: 1rem
    fontWeight: 600
    lineHeight: 1.4
  body:
    fontFamily: system-ui, Helvetica, Arial, sans-serif
    fontSize: 1rem
    fontWeight: 400
    lineHeight: 1.5
  body-strong:
    fontFamily: system-ui, Helvetica, Arial, sans-serif
    fontSize: 1rem
    fontWeight: 600
    lineHeight: 1.5
  label:
    fontFamily: system-ui, Helvetica, Arial, sans-serif
    fontSize: 0.875rem
    fontWeight: 600
    lineHeight: 1.4
  small:
    fontFamily: system-ui, Helvetica, Arial, sans-serif
    fontSize: 0.875rem
    fontWeight: 400
    lineHeight: 1.5
  report:
    fontFamily: ui-monospace, Menlo, Consolas, monospace
    fontSize: 0.875rem
    fontWeight: 400
    lineHeight: 1.5
rounded:
  sm: 4px
  md: 8px
  full: 999px
spacing:
  xs: 0.25rem
  sm: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  2xl: 2.25rem
  layout:
    page: 72rem
    column: 26rem
    evidence: 52rem
    prose: 46rem
components:
  masthead:
    backgroundColor: "{colors.light.masthead.surface}"
    textColor: "{colors.light.masthead.text}"
    typography: "{typography.masthead}"
    padding: "{spacing.lg}"
  card:
    backgroundColor: "{colors.light.surface.card}"
    textColor: "{colors.light.text.default}"
    rounded: "{rounded.md}"
    padding: "{spacing.xl}"
  card-dark:
    backgroundColor: "{colors.dark.surface.card}"
    textColor: "{colors.dark.text.default}"
  section-title:
    textColor: "{colors.light.primary}"
    typography: "{typography.section-title}"
  question:
    textColor: "{colors.light.text.default}"
    typography: "{typography.question}"
    backgroundColor: "{colors.light.surface.card}"
    rounded: "{rounded.md}"
  table-heading:
    textColor: "{colors.light.text.muted}"
    typography: "{typography.label}"
  link:
    textColor: "{colors.light.link}"
  source-link:
    textColor: "{colors.light.source-link}"
    typography: "{typography.small}"
  note:
    backgroundColor: "{colors.light.surface.inset}"
    textColor: "{colors.light.text.default}"
    rounded: "{rounded.sm}"
    padding: "{spacing.lg}"
  report:
    backgroundColor: "{colors.light.surface.inset}"
    textColor: "{colors.light.text.default}"
    typography: "{typography.report}"
    rounded: "{rounded.sm}"
    padding: "{spacing.lg}"
  source-ok:
    backgroundColor: "{colors.light.source.ok-surface}"
    textColor: "{colors.light.source.ok-text}"
    typography: "{typography.small}"
    rounded: "{rounded.full}"
    padding: "{spacing.xs}"
  source-partial:
    backgroundColor: "{colors.light.source.partial-surface}"
    textColor: "{colors.light.source.partial-text}"
    typography: "{typography.small}"
    rounded: "{rounded.full}"
    padding: "{spacing.xs}"
  source-missing:
    backgroundColor: "{colors.light.source.missing-surface}"
    textColor: "{colors.light.source.missing-text}"
    typography: "{typography.small}"
    rounded: "{rounded.full}"
    padding: "{spacing.xs}"
  select:
    backgroundColor: "{colors.light.surface.card}"
    textColor: "{colors.light.text.default}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "{spacing.sm}"
omitted:
  - section: motion
    reason: Nothing in the packet moves.
---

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

# Director packet design

## Overview

Directors read these pages before a Board meeting, often dozens of projects in one sitting. The design should feel like a sibling of [projects.apache.org](https://projects.apache.org/): a dark bar across the top, burnt-orange headings, white cards on pale gray. It should also be calmer than that site, because the job here is careful reading.

One rule shapes the rest: **the packet gives no score, and the design must not imply one.** No color, icon or position says that a project is doing well or badly. The labels of evidence have a little color, for what a check found in the public record; see `packet/evidence/DESIGN.md`.

This is our own design. It borrows the look of projects.apache.org, not its code. Do not link to that site's stylesheets, scripts, fonts or images.

### Where values live

- `@tokens.json` holds every value, in the Design Tokens format 2025.10. If this file and that one differ, `tokens.json` is right. The block at the top of this file repeats the values so that coding agents can read them.
- Token paths are the same in both files. Only `tokens.json` has `palette`, `font`, `stroke` and `shadow`.
- Pages use roles such as `colors.light.text.muted`, never `palette` colors.
- `node design/build.js packet/tokens.css` writes the CSS properties and refreshes the values at the top of this file. Run it after every change to `tokens.json`. The tests fail if you forget.
- In CSS, each token is a custom property that starts with `--dp-`. Color and shadow roles drop the group and theme names, and one property covers both themes: `colors.light.text.muted` and `colors.dark.text.muted` become `--dp-text-muted`.

### Sharing the design between teams

Different ASF teams may own different modules. A module that has pages keeps its own generated `tokens.css` and works without this folder. Add its path to the command above. Token names are the contract between modules. Changing a value is safe. Renaming or removing a token breaks other modules, so add the new name first, mark the old one `$deprecated`, and remove it later. A module that needs something extra defines it locally, with its own prefix. The labels for how well a question is supported by evidence work this way: see `packet/evidence/DESIGN.md`.

## Colors

- **Burnt orange (`primary`)** is the identity color, for section headings. It is darker than the orange on projects.apache.org, so that small text stays readable on white.
- **Blue (`link`, `focus`)** marks links and keyboard focus.
- **ASF Purple (`source-link`)** marks one kind of link: the public source of a fact. It is `#7C297D`, the primary color in the [ASF Brand Guidelines](https://www.apache.org/foundation/press/kit/). The dark theme uses a lighter tint of our own, because the brand color is too dark to read there.
- **Dark gray (`masthead`)** is the bar at the top. A brighter orange line runs under it, where projects.apache.org has a blue one.
- **Grays (`surface`, `text`, `border`)** do most of the work.
- **Green, amber and gray (`source`)** say whether a data source was read in full, in part, or not at all. They describe our data, never the project. Always give the status in words too.

There is no red here. The evidence labels have a muted one of their own. Pages follow the reader's system setting for light or dark.

Every text and background pair listed here meets WCAG 2 level AA (4.5:1). Control edges and focus outlines meet 3:1. Check both themes again when you change a color.

## Typography

- **Roboto Medium** is for the page title, section headings and the top bar only.
- **The system typeface** is for everything else, including questions. Questions are content, so they should read like text.
- **Monospace** is for report text only, because PMCs often align it by hand.

Use version 2.0 of the font, which is under the Apache License 2.0, and serve it from the module's own folder with its license. Roboto 3 uses the SIL Open Font License, so do not upgrade. If the font is missing, the fallbacks are fine, so do not delay text while it loads.

Use tabular figures (`font-variant-numeric: tabular-nums`) for dates and for numbers in columns.

## Layout

The page is at most `spacing.layout.page` wide. Down the project page, it has three zones:

1. **Top:** the project's name, then two columns with what matters less. On the left, the description and the links "Website", "Roster", "Metrics" and "Minutes". On the right, which sources could be read. On a phone, these come one after the other. Keep this zone short, so that the questions show without scrolling.
2. **Middle, two columns:** short topics, each in its own card. Questions come first, because they are why a Director opened the page. Two columns let a Director see more of them without scrolling.
3. **Below, full width:** anything long, such as tables, report history and the full text of a report.

A topic belongs in the columns if it takes a few lines. An explanation of more than 300 characters goes below. Cards fill the first column from top to bottom, then the second, and never split between them. When there is no room for two columns of `spacing.layout.column`, there is one.

The other pages have no columns: the meeting page is a single wide table, and "Scanning questions" is text to read from top to bottom.

Use `lg` for page margins and for the gaps between cards and columns. Inside a card, use `lg` at the top and bottom and `xl` at the sides. Rows in a table get `sm` above and below. Wide tables scroll sideways inside their card; the page itself never does.

For print, drop the bar, card backgrounds, shadows and controls, use the light theme, and keep the two columns.

## Elevation & Depth

Two levels only: the page, and cards on it. Cards use `shadow.light.card` or `shadow.dark.card`. Insets inside a card are flat. Do not put a card inside a card.

## Shapes

Cards use `rounded.md`. Controls and insets use `rounded.sm`. Only the marks for source status are fully round, so that shape always means data status.

## Voice & Content Strategy

These follow the writing rules in the Community Development site's `STYLESHEET.md`, plus a few of our own.

- **Case:** Sentence case for every heading, label and button.
- **Language:** US English, active voice, present tense. Speak to the reader as "you". Avoid idioms, because many readers do not have English as a first language.
- **Names:** Write "the ASF" and "the Board". Spell out other abbreviations on first use on a page, except PMC, which every Director knows.
- **Judgment:** State facts and ask questions. Never write "healthy", "at risk", "declining" or "failing" about a project, unless you quote its own report.
- **Missing data:** Say what is missing and why: "Not available: HTTP 404". Never show zero or a blank for something we could not read.
- **Dates:** `YYYY-MM-DD` in tables and sources. Add "3 months ago" where age matters.
- **Images:** Give every image and chart alternative text.

## Components

- **Top bar** (`masthead`): the tool's name, and links to the project list and the "Scanning questions" page. No ASF logo while the tool is an unofficial draft; ask the ASF brand team before adding one.
- **Card** (`card`): one section of a page, with its heading inside.
- **Question** (`question`): a card with a muted area label, the question, the facts behind it, its evidence label and date, then its source links. Do not number, rank or color questions.
- **Source link** (`source-link`, CSS class `source`): a small link icon, then the link text in italic ASF Purple. Use it for every link to the public source of a fact, and for no other link. Never write "Source:" in front; the style says it. Name a set of Board minutes by its date, and any other page by its site. The icon is decoration, so screen readers skip it; a list of source links is labeled "Sources" for them.
- **Table** (`table-heading`): muted sentence-case column headings, thin rules between rows, no stripes. Align text and numbers left.
- **Note** (`note`): an inset for limits of the data. It is not an alert.
- **Source status** (`source-ok`, `source-partial`, `source-missing`): a small round mark and a short name, such as "✓ Roster". ✓ means read, ? incomplete or still being read, and ✗ not read. The full name, the status in words and the reason are in the tooltip, and screen readers get the status in words.
- **Menu** (`select`): the browser's own control, with our font, edge and radius, and a visible label.
- **Refresh line:** under the heading of a card that can be refreshed. The date and time of collection, muted, in the size of the evidence labels, then a small outlined `button`. While a run lasts, words take the place of its button and all others are disabled. A notice in the bottom corner says when it is done. The page never reloads by itself: "Show new data" does that, and goes back to the section.
- **Report text** (`report`): an inset inside a closed disclosure. "See the report" opens it at the lines about the topic of the link, which get a white background and a bar on the left. If no lines are found, the page says so and links to the whole report.
- **Folded section:** the section with the Board reports is one closed disclosure, with its section heading as the label. The newest report comes first, closed too, then the table of past reports. A link elsewhere on the page that points into it must open it.
- **Heading link:** "Questions you might ask" always has the small link "scanning questions" beside it, also when there are no questions.
- **Limits:** a text that names a limit shows the value in use, never the default in its place. A page that uses a Director's own limits says so below the questions heading.
- **Focus:** a `stroke.focus` outline in the `focus` color, 2px clear of the element, on everything that takes the keyboard.

Statistic tiles, tabs and charts are on the metrics pages but not in the packet, so they have no tokens yet. Add them when a page needs them.

## Do's and Don'ts

- Do link every fact to its public source, with a source link.
- Do check each page in light, dark, print and at phone width.
- Do add a role to `tokens.json` when no existing one fits, before you use it.
- Don't write a color, font or size directly in a page's CSS.
- Don't use red, traffic lights, arrows or emoji to describe a project. The muted evidence labels describe one check, not the project.
- Don't use `source` colors for anything except data status.
- Don't use orange for links, or purple for anything except source links.
- Don't add gradients, celebratory badges or animation.
