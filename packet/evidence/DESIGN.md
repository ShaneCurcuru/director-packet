---
version: alpha
name: Evidence metadata
description: How the packet shows what it knows about a fact, as opposed to the fact itself.
colors:
  light:
    text: "#5a6270"
    edge: "#7b8493"
    note: "#ffffff"
    met:
      surface: "#edf3ec"
      text: "#4d6650"
      edge: "#7f9a80"
    person:
      surface: "#f7f2e2"
      text: "#6b5c33"
      edge: "#a08d55"
    not-met:
      surface: "#f6eceb"
      text: "#7b4f4b"
      edge: "#b0817c"
  dark:
    text: "#a3abb8"
    edge: "#7b8493"
    note: "#1f242b"
    met:
      surface: "#26302a"
      text: "#a9c0aa"
      edge: "#6f8a71"
    person:
      surface: "#322e22"
      text: "#cbbd92"
      edge: "#8f8052"
    not-met:
      surface: "#352828"
      text: "#d0aaa6"
      edge: "#97706c"
typography:
  label:
    fontFamily: system-ui, Helvetica, Arial, sans-serif
    fontSize: 0.8125rem
    fontWeight: 600
    lineHeight: 1.4
  detail:
    fontFamily: system-ui, Helvetica, Arial, sans-serif
    fontSize: 0.8125rem
    fontWeight: 400
    lineHeight: 1.5
rounded:
  label: 2px
spacing:
  gap: 0.5rem
  note-width: 32rem
components:
  label-met:
    backgroundColor: "{colors.light.met.surface}"
    textColor: "{colors.light.met.text}"
    typography: "{typography.label}"
    rounded: "{rounded.label}"
  label-person:
    backgroundColor: "{colors.light.person.surface}"
    textColor: "{colors.light.person.text}"
    typography: "{typography.label}"
    rounded: "{rounded.label}"
  label-not-met:
    backgroundColor: "{colors.light.not-met.surface}"
    textColor: "{colors.light.not-met.text}"
    typography: "{typography.label}"
    rounded: "{rounded.label}"
  label-unknown:
    textColor: "{colors.light.text}"
    typography: "{typography.label}"
    rounded: "{rounded.label}"
  detail:
    textColor: "{colors.light.text}"
    typography: "{typography.detail}"
  note:
    backgroundColor: "{colors.light.note}"
    typography: "{typography.detail}"
    width: "{spacing.note-width}"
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

# Evidence metadata design

## Overview

The packet shows two kinds of text. **Data** is what a project did or wrote: a date, a count, a quote. **Evidence metadata** is what we know about that data: whether it settles the point, how old it is, and how it was worked out.

This file covers the second kind only. It is separate from the main `DESIGN.md` so that you can restyle all metadata in one place, without touching any data, and the other way round.

- Values: `tokens.json` in this folder. `evidence.css` repeats them by hand, so change both.
- Styles: `evidence.css`. Every property starts with `--ev-`. Where the main design has a matching role, the property uses it and falls back to the value here.
- Markup: `evidence.js`. Pages call `evidenceLine`, `statusLabel`, `evidenceDate` and `howNote`, and never write evidence markup themselves.

## The four labels

| Label | Meaning |
| --- | --- |
| Met | The public record shows what the check looks for |
| Not met | The public record shows something else. A question is raised |
| Unknown | The data is missing, or does not say |
| Needs a person | Public data cannot settle it. Someone has to ask or judge |

A label describes one check on one date. It is not a grade. Do not count labels, add them up, sort by them, or compare projects by them.

## Colors

A little color helps the eye along a column of labels:

| Label | Color |
| --- | --- |
| Met | Muted green |
| Needs a person | Muted yellow |
| Not met | Muted red |
| Unknown | None. It has the gray text and outline of all other metadata, because missing data is neither good nor bad |

Keep these colors dull. A program worked the labels out, and nobody has judged them, so they must never look like an alarm or a grade. They are duller than the source colors of the main design, which say whether a source could be read. Use them inside the label only, never for a row, a question or a project.

Label text meets WCAG 2 level AA (4.5:1) on its own background, and outlines meet 3:1 on a card. The tests check this.

## Typography

One size below the page's small text, so that metadata stays quieter than data. Label words are semibold. Dates use tabular figures.

## Shapes

The outline tells the labels apart without color: solid, double, dashed, dotted. Corners are nearly square. Fully round chips belong to source status in the main design.

## Components

- **Evidence line**: a label, "as of" and a date, and "Some of the data is incomplete" when that is so. It goes directly under the fact it describes.
- **How note**: a button that says "How this is worked out" and opens a short note. Use the browser's own popover, so that Esc closes it and the keyboard works. Say which data was used and which was not. In print, the note is printed in place and the button is left out.

## Do's and don'ts

- Do show a date whenever the source has one.
- Do write the label in words, always the same words.
- Don't make the label colors brighter, or use them for anything else.
- Don't put data inside an evidence line.
- Don't use evidence styles for anything else.
