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

import { dueFor, upcomingMonths, usualMeeting } from "./due.js";
import { loadCommittees, loadReleases, loadReportIndex, readReleases, readRoster } from "./sources.js";
import { REASONS, card, el, fill, link, localToday, monthName } from "./view.js";

const main = document.getElementById("main");
const select = document.getElementById("month");
const today = localToday();
const months = upcomingMonths(today);
const wanted = new URLSearchParams(location.search).get("month");
select.append(...months.map((m) => el("option", { value: m }, monthName(m))));
if (months.includes(wanted)) select.value = wanted;

/** Some PMCs write a paragraph here. The project page has all of it. */
const short = (s, max = 80) => (s?.length > max ? `${s.slice(0, s.lastIndexOf(" ", max))}…` : s);
const none = () => el("span", { class: "soft" }, "Not known");
const dated = (x) => (x?.date ? [x.date, " ", el("span", { class: "soft small" }, x.name ?? "")] : none());

function row({ id, reasons }, committee, history, releases) {
  const roster = readRoster(committee);
  const release = releases ? readReleases(releases, id) : null;
  const last = history?.last_meeting;
  return el("tr", {},
    el("th", { scope: "row" }, el("a", { href: `project.html?id=${encodeURIComponent(id)}` }, committee.name.replace(/^Apache /, ""))),
    el("td", {}, reasons.map((r) => REASONS[r]).join(". ")),
    el("td", { class: "date" }, last ? (last.kind === "missing" ? `None on ${last.date}` : last.date) : none()),
    el("td", {}, short(history?.state?.words) ?? none()),
    el("td", { class: "date" }, release?.status === "missing" ? "Makes none" : release?.last ? dated(release.last) : release ? "None listed" : none()),
    el("td", { class: "date" }, dated(roster.last)),
    el("td", { class: "date" }, dated(history?.last_committer_addition)));
}

try {
  const [committees, reports, releases] = await Promise.all([
    loadCommittees(), loadReportIndex(), loadReleases().catch(() => null)]);
  const byId = new Map(committees.map((c) => [c.id, c]));

  const render = () => {
    const month = select.value;
    const due = dueFor(month, committees, reports.doc)
      .sort((a, b) => byId.get(a.id).name.localeCompare(byId.get(b.id).name));
    document.getElementById("when").textContent =
      `Usually the third Wednesday, ${usualMeeting(month)}. Check the Board calendar.`;
    fill(main, card(`${due.length} ${due.length === 1 ? "project" : "projects"} expected`,
      reports.doc
        ? el("p", { class: "small soft" }, `Reports come from published minutes, which run to ${reports.doc.latest_meeting}. A report marked missing there may have been filed since.`)
        : el("p", { class: "note" }, `Report history is not available (${reports.detail}). Run report-history first. Missed reports are not in this list.`),
      releases ? null : el("p", { class: "note" }, "Release dates are not available."),
      el("div", { class: "scroll", tabIndex: 0, role: "region", ariaLabel: "Projects expected" }, el("table", {},
        el("thead", {}, el("tr", {}, ["Project", "Why it is listed", "Last report", "State it declared", "Latest release", "Newest PMC member", "Newest committer, per report"]
          .map((h) => el("th", { scope: "col" }, h)))),
        el("tbody", {}, due.map((d) => row(d, byId.get(d.id), reports.doc?.projects?.[d.id], releases))))),
      el("p", { class: "small soft" }, "This list is worked out from each committee's reporting cycle. The ",
        link("Board's own calendar", "https://www.apache.org/foundation/board/calendar.html"), " and agenda decide who actually reports.")));
  };
  select.addEventListener("change", () => {
    history.replaceState(null, "", `?month=${select.value}`);
    render();
  });
  render();
} catch (e) {
  fill(main, el("p", { class: "note" }, `The committee list could not be loaded (${e.message}), so there is no list to show.`));
}
