/*
 * Copyright 2026 Shane Curcuru
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

/** The heading of the questions, and the section with a project's Board reports. */
import { cut, passages } from "./passages.js";
import { card, el, fill, sourceLink, sourceLinks } from "./view.js";

/** The heading and its link always go together, also when there are no questions. */
export const questionsHeading = () => el("div", { class: "heading" },
  el("h2", {}, "Questions you might ask"),
  el("a", { class: "small", href: "scanning.html" }, "scanning questions"));

/** Questions that seldom need time at a Board meeting, below the others. Nothing when there are none. */
export const housekeeping = (cards) => (cards.length ? [
  el("div", { class: "heading" }, el("h2", {}, "Housekeeping")),
  el("p", { class: "small soft" }, "The PMC can usually settle these without the Board."),
  ...cards] : []);

/** The id of the newest report, for links to it from elsewhere on the page. */
export const LATEST_REPORT = "latest-report";
const TEXT = `${LATEST_REPORT}-text`;
const PASSAGE = `${LATEST_REPORT}-passage`;

/** Opens the newest report, which is folded away inside a folded section, at what it says about a topic. */
function show(report, topic) {
  const box = document.getElementById(LATEST_REPORT);
  if (!box) return;
  const parts = cut(report.text, topic ? passages(report.text, topic) : []);
  let first = true;
  fill(document.getElementById(TEXT), parts.map((p) => {
    if (!p.marked) return p.text;
    const mark = el("mark", { class: "passage", ...(first ? { id: PASSAGE, tabIndex: -1 } : {}) }, p.text);
    first = false;
    return mark;
  }));
  box.open = true;
  box.parentElement.open = true;
  const goal = document.getElementById(PASSAGE) ?? box;
  goal.scrollIntoView({ block: goal === box ? "start" : "center" });
  goal.focus({ preventScroll: true });
}

/** A link to what the newest report says about a topic, or to its start with a word that nothing was found. */
export function seeReport(report, topic) {
  const found = passages(report.text, topic).length > 0;
  const onclick = (event) => {
    event.preventDefault();
    show(report, found ? topic : null);
  };
  const link = (text) => el("a", { href: `#${LATEST_REPORT}`, onclick }, text);
  return found ? link("See the report")
    : el("span", {}, el("span", { class: "soft" }, "Nothing found about this in the report. "), link("Read all of it"));
}

/** Whether a report was missed or late. Nothing when it came on time. */
function arrival(m) {
  if (m.kind === "missing") return m.filed ? `No report. It came late, on ${m.filed}` : "No report";
  return m.late ? `Late, due ${m.late.due}. ` : null;
}

const pastReports = (meetings) => el("div", { class: "scroll", tabIndex: 0, role: "region", ariaLabel: "Report history" }, el("table", {},
  el("thead", {}, el("tr", {}, ["Meeting", "State declared", "Reported by", "Board actions"].map((h) => el("th", { scope: "col" }, h)))),
  el("tbody", {}, meetings.map((m) => el("tr", {},
    el("td", { class: "date" }, sourceLink(m.date, m.source)),
    el("td", {}, arrival(m), m.kind === "missing" ? null : m.state?.words ?? "Reported"),
    el("td", {}, m.reporter ?? ""),
    el("td", {}, m.actions.join(" ")))))));

function reports(e) {
  const doc = e.reports.doc;
  if (!doc) return [el("p", { class: "soft" }, `Not available: ${e.reports.detail}`)];
  const last = doc.meetings.find((m) => m.kind === "report");
  return [
    last
      ? el("details", { id: LATEST_REPORT, class: "report", tabIndex: -1 }, el("summary", {}, `Most current report: ${last.date}`),
        el("pre", { id: TEXT }, last.text), sourceLinks([last.source].filter(Boolean)))
      : el("p", {}, "No published report was found."),
    doc.meetings.length ? el("h3", {}, "Past reports") : null,
    el("p", { class: "small soft" }, `From published minutes, checked ${doc.checked}. Latest meeting found: ${doc.covers.to}. The newest report may not be published yet.`),
    doc.meetings.length ? pastReports(doc.meetings.slice(0, 12)) : null,
  ];
}

/** Closed until the reader opens it. The newest report comes first, closed too. */
export const reportsCard = (e) => card(null,
  el("details", { class: "section" }, el("summary", {}, el("h2", {}, "Reports to the Board")), ...reports(e)));
