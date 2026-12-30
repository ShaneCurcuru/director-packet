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
/** The sections of a project page that come from comparing reports, list mail and the checks. */
import { fullMonths, holds } from "../questions/questions.js";
import { happened, HOW, said } from "./changes.js";
import { evidenceDate, howNote, statusLabel } from "./evidence/evidence.js";
import { card, el, monthName, siteName, sourceLink, sourceLinks } from "./view.js";

const count = (n) => n.toLocaleString("en");
const counted = (n, one, many = `${one}s`) => `${count(n)} ${n === 1 ? one : many}`;
const names = (list, max = 8) => list.slice(0, max).join(", ") + (list.length > max ? ` and ${list.length - max} more` : "");
const items = (list) => el("ul", {}, list.map((x) => el("li", {}, x)));
const table = (label, head, rows) => el("div", { class: "scroll", tabIndex: 0, role: "region", ariaLabel: label }, el("table", {},
  el("thead", {}, el("tr", {}, head.map((h) => el("th", { scope: "col" }, h)))),
  el("tbody", {}, rows)));

/** New sentences shown before the rest are folded away. */
const SHOWN = 4;

/** What changed since the last report, with a note on how it is worked out. */
export function changesCard(e) {
  const doc = e.reports.doc;
  const latest = doc?.meetings.find((m) => m.kind === "report");
  if (!latest) return null;
  const report = said(doc);
  const since = happened(latest.date, e);
  const records = [
    since.joined === null ? `PMC roster not available: ${e.roster.detail}.`
      : since.joined.length ? `Joined the PMC: ${names(since.joined.map((p) => `${p.name} (${p.date})`), 6)}.` : "Nobody joined the PMC.",
    since.releases === null ? `Releases not available: ${e.releases.detail}.`
      : since.releases.length ? `${counted(since.releases.length, "release")}: ${names(since.releases.map((r) => `${r.name} (${r.date})`), 4)}.` : "No release in the catalog.",
  ];
  const sentence = (list) => items(list.map((s) => `"${s}"`));
  return card("What changed since the last report",
    ...howNote(HOW),
    el("h3", {}, report ? `In the report of ${report.to}, compared with ${report.from}` : "In the report"),
    ...(report ? [
      report.facts.length ? items(report.facts) : null,
      el("p", {}, report.sentences.length ? `New text, ${report.sentences.length} of ${counted(report.of, "sentence")}:` : "No new sentences."),
      report.sentences.length ? sentence(report.sentences.slice(0, SHOWN)) : null,
      report.sentences.length > SHOWN
        ? el("details", {}, el("summary", {}, `${report.sentences.length - SHOWN} more`), sentence(report.sentences.slice(SHOWN))) : null,
      sourceLinks(report.sources),
    ] : [el("p", {}, "There is no earlier report to compare with.")]),
    el("h3", {}, `Since the report of ${since.since}`),
    items(records));
}

const TOOLS = { github: "GitHub", issues: "issue trackers", commits: "commits", builds: "builds", other: "other tools" };

/** Mail by people and by tools, and which PMC members were seen. */
export function mailCard(e, today, refresh) {
  const title = "People and mail on the public lists";
  if (e.activity.status === "missing") return card(title, refresh, el("p", { class: "soft" }, `Not available: ${e.activity.detail}.`));
  const doc = e.activity.doc;
  const now = fullMonths(today), before = fullMonths(today, 3, 3);
  const add = (months, k) => months.reduce((a, m) => a + (doc.by_month[m]?.[k] ?? 0), 0);
  const tools = {};
  for (const m of now) for (const [k, n] of Object.entries(doc.by_month[m]?.tools ?? {})) tools[k] = (tools[k] ?? 0) + n;
  const kinds = Object.entries(tools).sort((a, b) => b[1] - a[1]);
  const row = (name, k) => el("tr", {}, el("th", { scope: "row" }, name), ...[before, now].map((months) => el("td", {}, holds(doc.checked, months) ? count(add(months, k)) : "Not collected")));
  const span = (months) => `${monthName(months[0]).split(" ")[0]} to ${monthName(months.at(-1))}`;
  const last = doc.last_person;
  const quiet = last && Math.max(0, Math.round((Date.parse(today) - Date.parse(last.date)) / 864e5));
  const seen = doc.pmc_seen;
  return card(title, refresh,
    table("Messages by people and by tools", ["Messages", span(before), span(now)],
      [row("Total", "total"), row("By people", "people"), row("By tools", "automated")]),
    holds(doc.checked, now) ? null : el("p", { class: "note small" }, `List mail was collected on ${doc.checked}, so newer mail is missing here. Refresh it.`),
    kinds.length && holds(doc.checked, now) ? el("p", { class: "small" }, `By tools, ${span(now)}: ${kinds.map(([k, n]) => `${TOOLS[k] ?? k} ${count(n)}`).join(", ")}.`) : null,
    el("p", {}, last ? ["Last message by a person: ", sourceLink(last.date, last.source), `, on ${last.list}@. `, quiet === 0 ? "That is today." : `That is ${counted(quiet, "day")} ago.`] : "No message by a person in the past 12 months."),
    seen ? el("p", {}, `${seen.wrote.length} of ${counted(seen.roster, "PMC member")} wrote to a public list from ${seen.from} to ${seen.to}`
      + `${seen.wrote.length ? `: ${names(seen.wrote, 12)}` : ""}.`
      + (seen.tools_only.length ? ` Seen only in GitHub or issue notices: ${names(seen.tools_only, 12)}.` : "")
      + " Some may write under another name.") : null,
    doc.lists.length < 2 ? null : el("details", {}, el("summary", {}, "Each list, past 12 months"),
      table("Messages on each list", ["List", "Total", "By people", "By tools"],
        doc.lists.map((l) => el("tr", {}, el("th", { scope: "row" }, `${l.list}@`), ...[l.total, l.people, l.automated].map((n) => el("td", {}, count(n))))))),
    doc.status === "degraded" ? el("p", { class: "small soft" }, `Some lists could not be read. Counts are from ${doc.checked}.`) : null);
}

/** Every check that applies to the project, whatever it found. */
export const checksCard = (evidence) => card("All checks",
  el("p", { class: "small soft" }, "A label says what the public record shows on one point. It is not a grade."),
  table("All checks", ["Looks for", "Evidence", "Found", "As of"], evidence.map((r) => el("tr", {},
    el("th", { scope: "row" }, r.expects),
    el("td", {}, statusLabel(r.status)),
    el("td", {}, r.found, r.partial ? " Some of the data is incomplete." : "", r.sources.length ? sourceLinks([...new Set(r.sources)]) : null),
    el("td", { class: "date" }, evidenceDate(r.asOf))))));

const LINK_STATES = { found: "Found", other: "Goes elsewhere", not_found: "Not found", unknown: "Could not be checked" };

/** The links that ASF policy asks for on a project's homepage. */
export function websiteCard(e) {
  const title = "Links on the project website";
  if (e.website.status === "missing") return card(title, el("p", { class: "soft" }, `Not available: ${e.website.detail}.`));
  const doc = e.website.doc;
  return card(title,
    table("Links on the project website", ["Link", "ASF policy", "On the homepage"], doc.links.map((x) => el("tr", {},
      el("th", { scope: "row" }, x.label),
      el("td", {}, x.required ? "Required" : "Recommended"),
      el("td", {}, LINK_STATES[x.state] ?? x.state, x.state === "other" ? [": ", sourceLink(siteName(x.href), x.href)] : null)))),
    el("p", { class: "small soft" }, `From the Whimsy scan of ${doc.checked}. Only the homepage is read.`, doc.detail ? ` ${doc.detail}` : ""),
    sourceLinks([doc.site, doc.source, doc.policy]));
}
