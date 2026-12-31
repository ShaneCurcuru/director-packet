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

import { ask, fullMonths, sumMonths, yearsSince } from "../questions/questions.js";
import { changesCard, checksCard, mailCard, websiteCard } from "./cards.js";
import { evidenceLine } from "./evidence/evidence.js";
import { projectHeader, SOURCE_NAMES, sourceList } from "./header.js";
import { mysteriesCard } from "./mysteries.js";
import { peopleCard } from "./people-card.js";
import { housekeeping, questionsHeading, reportsCard, seeReport } from "./sections.js";
import { settingsNotes } from "./settings-card.js";
import { loadCommittees, loadEvidence, loadSettings } from "./sources.js";
import { backToSection, collected, refreshLines } from "./refresh.js";
import { releaseCard } from "./release-card.js";
import { card, el, fill, localToday, part, sourceLinks } from "./view.js";

const main = document.getElementById("main");
const today = localToday();
const id = new URLSearchParams(location.search).get("id") ?? "";

const count = (n) => n.toLocaleString("en");
const counted = (n, one, many) => `${count(n)} ${n === 1 ? one : many}`;
const ago = (date) => {
  const y = yearsSince(date, today);
  if (y >= 2) return `${Math.floor(y)} years ago`;
  const m = Math.floor(y * 12);
  return m < 1 ? "in the past month" : m === 1 ? "1 month ago" : `${m} months ago`;
};
const entry = (x) => (x ? `${x.name}, ${x.date} (${ago(x.date)})` : "None found");
const gone = (e) => el("span", { class: "soft" }, `Not available: ${e.detail}`);

/** Longer explanations than this go below the columns, at full width. */
const LONG_TEXT = 300;

const questionCard = (q) => el("section", { class: "card question" },
  el("span", { class: "small soft" }, q.area),
  el("h3", {}, q.question),
  el("p", {}, q.because),
  evidenceLine(q),
  q.sources.length ? sourceLinks(q.sources) : null);

/** Said once above the questions, when there are none or when some checks could not run. */
function questionNotes({ questions, skipped }) {
  const lost = [...new Set(skipped.flatMap((s) => s.missing))].map((k) => SOURCE_NAMES[k][0]);
  return [
    questions.length ? null : el("p", {}, "None of the checks that ran raised a question. That is not a sign of health on its own."),
    skipped.length ? el("p", { class: "note small" }, `${skipped.length} of the checks could not run, for lack of: ${lost.join(", ")}.`) : null,
  ];
}

function devFacts(e) {
  if (e.activity.status !== "missing") return "See people and mail above";
  if (e.lists.status === "missing") return gone(e.lists);
  const dev = e.lists.lists.filter((l) => l.list_name === "dev");
  if (!dev.length) return `No dev@ list with mail in the past 12 months. Lists with mail: ${e.lists.lists.map((l) => l.list_name).join(", ") || "none"}.`;
  const now = fullMonths(today), before = fullMonths(today, 3, 3);
  const sum = (months) => dev.reduce((a, l) => a + sumMonths(l.active_months, months), 0);
  return `dev@ had ${count(sum(now))} messages from ${now[0]} to ${now.at(-1)}, and ${count(sum(before))} in the three months before. Automated mail is counted.`;
}

function codeFacts(e) {
  const c = e.code;
  if (c.status === "missing") return gone(c);
  const prs = c.prsOpened === undefined ? "" : ` ${count(c.prsOpened)} pull requests opened, ${count(c.prsMerged)} merged.`;
  return `${counted(c.commits, "commit", "commits")} by ${counted(c.committers, "person", "people")} in the past 12 months${c.botCommits ? `, plus ${count(c.botCommits)} by bots` : ""}.${prs}${c.status === "degraded" ? " These numbers may be incomplete." : ""}`;
}

function reviewFacts(e) {
  if (e.reviews.status === "missing") return gone(e.reviews);
  const r = e.reviews.doc;
  if (!r.merged) return `No pull requests merged from ${r.covers.from} to ${r.covers.to}.`;
  const sample = r.read < r.merged ? ` ${count(r.merged)} were merged in all.` : "";
  return `${counted(r.reviewers, "person", "people")} reviewed someone else's pull request from ${r.covers.from} to ${r.covers.to}, ${count(r.reviewers_of_two)} of them more than once. `
    + `${count(r.reviewed)} of the ${count(r.read)} merged pull requests we read had such a review.${sample}`
    + (r.merges?.by_people ? ` ${counted(r.merges.mergers, "person", "people")} merged ${count(r.merges.by_people)} pull requests written by people, and ${count(r.merges.own_unreviewed)} of those were merged by their own author without a review by anyone else.` : "");
}

function goodNews(e) {
  const year = `${Number(today.slice(0, 4)) - 1}${today.slice(4)}`;
  const out = [];
  if (e.roster.status !== "missing") {
    const joined = e.roster.recent.filter((p) => p.date >= year);
    if (joined.length) out.push(`${joined.length} joined the PMC: ${joined.slice(0, 6).map((p) => p.name).join(", ")}${joined.length > 6 ? " and others" : ""}.`);
  }
  if (e.releases.status !== "missing") {
    const n = e.releases.all.filter((r) => r.date >= year).length;
    if (n) out.push(`${n} release${n === 1 ? "" : "s"}, most recently ${e.releases.last.name}.`);
  }
  if (e.code.status !== "missing") {
    const months = fullMonths(today);
    const n = sumMonths(e.code.newPeople, months);
    if (n) out.push(`First-time contributors to the code arrived from ${months[0]} to ${months.at(-1)}: ${n} (each counted in the month they first appeared).`);
  }
  return out;
}

function render(committee, sources, e, settings) {
  const doc = e.reports.doc;
  const reports = doc?.meetings.filter((m) => m.kind === "report") ?? [];
  const last = reports[0];
  document.title = `${committee.name}: Board packet`;
  const said = (x) => (last ? x ?? el("span", { class: "soft" }, "Not found in the report's usual place, or not a possible value") : el("span", { class: "soft" }, "No report found"));
  const inReport = (topic) => (last ? seeReport(last, topic) : said());
  const facts = [
    ["State", said(last?.state?.words), "Your judgment"],
    ["PMC", said(last?.last_pmc_addition && entry(last.last_pmc_addition)),
      e.roster.status === "missing" ? gone(e.roster) : `${e.roster.size} members. Newest: ${entry(e.roster.last)}`],
    ["Committers", said(last?.last_committer_addition && entry(last.last_committer_addition)), el("span", { class: "soft" }, "No public dates for this")],
    ["Releases", inReport("releases"), e.releases.status === "missing" ? gone(e.releases) : `Latest: ${entry(e.releases.last)}`],
    ["Mailing lists", inReport("lists"), devFacts(e)],
    ["Code", inReport("code"), codeFacts(e)],
    ["Code review", inReport("reviews"), reviewFacts(e)],
  ];
  const good = goodNews(e);
  const asked = ask(e, settings.limits);
  const long = (q) => q.because.length > LONG_TEXT;
  const { lines: refresh, notice, look } = refreshLines(committee.id, {
    "list-activity": collected(e.activity), "release-checks": collected(e.releaseChecks),
    "roster-changes": collected(e.people), "report-history": collected(e.reports),
  });
  document.addEventListener("visibilitychange", () => (document.hidden ? null : look()));
  const forBoard = asked.questions.filter((q) => !q.housekeeping);

  fill(main,
    projectHeader(committee, sources, doc?.source),

    questionsHeading(),
    ...questionNotes(asked),
    ...settingsNotes(settings),

    // Short topics, in two columns.
    el("div", { class: "columns" },
      forBoard.filter((q) => !long(q)).map(questionCard),
      part("What changed since the last report", () => changesCard(e)),
      part("Chair and roster changes", () => peopleCard(e.people, today, refresh["roster-changes"])),
      part("People and mail on the public lists", () => mailCard(e, today, refresh["list-activity"])),
      part("Release votes and files", () => releaseCard(e, today, refresh["release-checks"])),
      part("Links on the project website", () => websiteCard(e)),
      good.length ? card("New in the past 12 months", el("ul", {}, good.map((g) => el("li", {}, g)))) : null),

    // Anything long, at full width.
    forBoard.filter(long).map(questionCard),
    housekeeping(asked.questions.filter((q) => q.housekeeping).map(questionCard)),
    card("What the PMC reported, next to the public data", factsTable(facts, last)),
    part("All checks", () => checksCard(asked.evidence)),
    part("Reports to the Board", () => reportsCard(e, refresh["report-history"])),
    card("What this page leaves out",
      el("p", {}, "Needs private data: the report for the coming meeting, Director comments, PMC and Director notes, and private lists. Use the Board agenda tool for those.")),
    part("Parsing Mysteries", () => mysteriesCard(e)),
    notice);
  backToSection();
}

const factsTable = (facts, last) => el("div", { class: "scroll", tabIndex: 0, role: "region", ariaLabel: "Reported and public data" }, el("table", {},
  el("thead", {}, el("tr", {}, ["Topic", last ? `Report of ${last.date}` : "Last report", "Public data now"].map((h) => el("th", { scope: "col" }, h)))),
  el("tbody", {}, facts.map(([k, a, b]) => el("tr", {}, el("th", { scope: "row" }, k), el("td", {}, a), el("td", {}, b))))));

if (!/^[a-z0-9-]+$/.test(id)) {
  fill(main, el("p", { class: "note" }, "No project was named. Pick one from the list."));
} else {
  const sources = sourceList();
  const evidence = loadEvidence(id, today, sources.set);
  const wait = el("p", { class: "soft" }, "Reading the sources. The first page of the day takes the longest, because projects.apache.org asks for a pause between requests.");
  fill(main, projectHeader({ id, name: id }, sources), wait);
  const committee = await loadCommittees().then((all) => all.find((c) => c.id === id), () => null)
    ?? { id, name: id };
  fill(main, projectHeader(committee, sources), wait);
  try {
    render(committee, sources, ...await Promise.all([evidence, loadSettings()]));
  } catch (e) {
    console.error(e);
    fill(main, projectHeader(committee, sources), el("p", { class: "note" }, `This page could not be built (${e.message}).`));
  }
}
