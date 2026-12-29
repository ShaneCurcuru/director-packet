/*
 * Licensed to the Apache Software Foundation (ASF) under one
 * or more contributor license agreements.  See the NOTICE file
 * distributed with this work for additional information
 * regarding copyright ownership.  The ASF licenses this file
 * to you under the Apache License, Version 2.0 (the
 * "License"); you may not use this file except in compliance
 * with the License.  You may obtain a copy of the License at
 *
 *   http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing,
 * software distributed under the License is distributed on an
 * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
 * KIND, either express or implied.  See the License for the
 * specific language governing permissions and limitations
 * under the License.
 */

/** Who chairs the PMC and since when, and who joined or left. Reads the data of roster-changes/. */
import { howNote } from "./evidence/evidence.js";
import { card, el, sourceLink } from "./view.js";

const DAY = 86400000;
/** Log entries shown before the rest are left to the data file. */
const SHOWN = 25;
const KINDS = {
  chair: "New chair", "pmc-joined": "Joined the PMC", "pmc-left": "Left the PMC",
  "committer-joined": "New committer", "committer-left": "No longer a committer", "board-decision": "Board decision",
};
const BASIS = { minutes: "Board minutes", roster: "Public roster", reports: "PMC report", snapshot: "Compared rosters" };

const HOW = [
  "Chair: the Board appoints every chair, so the date is that of the Board's decision in the published minutes. The name is compared with the public roster.",
  "Joined: dates come from the public PMC roster and from what each PMC wrote in its reports. There is no public list of the dates when people became committers.",
  "Left: no public source records this. This tool compares each roster with the one it saw before, so it only knows about people who left after it began.",
];

const ago = (d, today) => {
  const months = Math.floor((Date.parse(today) - Date.parse(d)) / DAY / 30.44);
  if (months < 1) return "less than a month ago";
  const [n, unit] = months < 24 ? [months, "month"] : [Math.floor(months / 12), "year"];
  return `${n} ${unit}${n === 1 ? "" : "s"} ago`;
};
const table = (label, head, rows) => el("div", { class: "scroll", tabIndex: 0, role: "region", ariaLabel: label }, el("table", {},
  el("thead", {}, el("tr", {}, head.map((h) => el("th", { scope: "col" }, h)))),
  el("tbody", {}, rows)));

function chairLines(doc, today) {
  const c = doc.chair;
  const roster = c.roster.names.join(" and ");
  if (c.answer === "unknown") {
    return [el("p", {}, `When the chair last changed is not known. ${c.why}${roster ? ` The public roster names ${roster}.` : ""}`)];
  }
  const day = sourceLink(c.since, c.source);
  return [
    el("p", {}, ...(c.answer === "never"
      ? ["The chair has never changed. ", el("strong", {}, c.name), " has been chair since the project was established on ", day, `, ${ago(c.since, today)}.`]
      : ["The chair last changed on ", day, `, ${ago(c.since, today)}: `, el("strong", {}, c.name), c.previous ? ` took over from ${c.previous.name}.` : " was appointed."])),
    c.minutes ? null : el("p", { class: "small soft" }, "The Board approved this, but the minutes are not published yet."),
    c.roster.result === "differ" ? el("p", {}, `The public roster of ${c.roster.date} names ${roster}. The minutes may be behind.`) : null,
    c.roster.result === "not-checked" ? el("p", { class: "small soft" }, "Not compared with the public roster, which could not be read.") : null,
    c.terms.length < 2 ? null : el("details", {}, el("summary", {}, `All ${c.terms.length} chairs in the minutes`),
      table("Chairs", ["Chair", "Appointed", "Appointed again"], c.terms.map((t) => el("tr", {},
        el("th", { scope: "row" }, t.name), el("td", { class: "date" }, sourceLink(t.since, t.source)),
        el("td", { class: "date" }, t.again.map((a) => a.date).join(", ")))))),
  ];
}

/** `people` is what sources.js read: { status, doc, detail }. */
export function peopleCard(people, today) {
  const title = "Chair and roster changes";
  if (people.status === "missing") return card(title, el("p", { class: "soft" }, `Not available: ${people.detail}.`));
  const doc = people.doc;
  const last = (e, none) => (e ? [`${e.name}, `, sourceLink(e.date, e.source), `, ${ago(e.date, today)}.`] : [none]);
  const gone = doc.departures;
  const drop = gone.size_drops[0];
  return card(title,
    ...howNote(HOW),
    el("h3", {}, "When was the PMC chair last changed?"),
    ...chairLines(doc, today),
    el("h3", {}, "Who joined and who left?"),
    el("ul", {},
      el("li", {}, "Newest PMC member: ", ...last(doc.last_pmc_addition, "not known.")),
      el("li", {}, "Newest committer: ", ...last(doc.last_committer_addition, "no report gives a date in the usual wording.")),
      el("li", {}, gone.found === null ? "Left: not known, because the public roster was not read."
        : gone.found.length ? `Left since ${gone.watching_since}: ${gone.found.map((x) => `${x.name} (${x.kind === "pmc-left" ? "PMC" : "committer"}, between ${x.after} and ${x.date})`).join(", ")}.`
          : `Left: nobody since ${gone.watching_since}, when this tool began to compare rosters.`),
      drop ? el("li", {}, "The last time a report gave lower numbers than the one before: ", sourceLink(drop.to, drop.source),
        `, PMC ${drop.pmc[0]} to ${drop.pmc[1]}, committers ${drop.committers[0]} to ${drop.committers[1]}.`) : null),
    doc.log.length > 1 ? el("details", {}, el("summary", {}, doc.log.length > SHOWN ? `The newest ${SHOWN} of ${doc.log.length} changes` : `All ${doc.log.length} changes`),
      table("Changes", ["Date", "What", "Who", "From"], doc.log.slice(0, SHOWN).map((x) => el("tr", {},
        el("td", { class: "date" }, x.date), el("td", {}, KINDS[x.kind] ?? x.kind), el("th", { scope: "row" }, x.name),
        el("td", {}, sourceLink(BASIS[x.basis], x.source)))))) : null,
    doc.status === "degraded" ? el("p", { class: "small soft" }, "Some sources could not be read, so this may be incomplete.") : null);
}
