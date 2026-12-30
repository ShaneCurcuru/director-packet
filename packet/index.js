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

import { dueFor, nextMeeting, upcomingMonths, usualMeeting } from "./due.js";
import { loadCommitteeInfo, loadCommittees, loadReleases, loadReportIndex, oldCopy, readReleases, readRoster } from "./sources.js";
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

function row({ id, reasons, missed }, committee, history, releases) {
  const roster = readRoster(committee);
  const release = releases ? readReleases(releases, id) : null;
  const last = history?.last_meeting;
  return el("tr", {},
    el("th", { scope: "row" }, el("a", { href: `project.html?id=${encodeURIComponent(id)}` }, committee.name.replace(/^Apache /, ""))),
    el("td", {}, reasons.map((r) => (r === "missed" && missed ? `No report in ${missed}` : REASONS[r])).join(". ")),
    el("td", { class: "date" }, last ? (last.kind === "missing" ? `None on ${last.date}` : last.date) : none()),
    el("td", {}, short(history?.state?.words) ?? none()),
    el("td", { class: "date" }, release?.status === "missing" ? "Makes none" : release?.last ? dated(release.last) : release ? "None listed" : none()),
    el("td", { class: "date" }, dated(roster.last)),
    el("td", { class: "date" }, dated(history?.last_committer_addition)));
}

try {
  const [committees, reports, releases] = await Promise.all([
    loadCommittees(), loadReportIndex(), loadReleases().catch(() => null)]);
  let info; // undefined until Whimsy's list is there, and null if it could not be read
  const old = oldCopy("_cache/committees.json") ?? oldCopy("_cache/releases.json");
  const byId = new Map(committees.map((c) => [c.id, c]));

  const render = () => {
    const month = select.value;
    const meeting = info?.committees && nextMeeting(info)?.startsWith(month) ? nextMeeting(info) : null; // Whimsy knows only the next one
    const due = dueFor(month, committees, reports.doc, info)
      .sort((a, b) => byId.get(a.id).name.localeCompare(byId.get(b.id).name));
    document.getElementById("when").textContent =
      meeting ? `The meeting is on ${meeting}.` : `Usually the third Wednesday, ${usualMeeting(month)}. Check the Board calendar.`;
    fill(main, card(`${due.length} ${due.length === 1 ? "project" : "projects"} expected`,
      reports.doc
        ? el("p", { class: "small soft" }, `Reports come from published minutes, which run to ${reports.doc.latest_meeting}. A report marked missing there may have been filed since.`)
        : el("p", { class: "note" }, `Report history is not available (${reports.detail}). Run report-history first.${meeting ? "" : " Missed reports are not in this list."}`),
      releases ? null : el("p", { class: "note" }, "Release dates are not available."),
      old ? el("p", { class: "note" }, `Rosters or release dates can be out of date: ${old}.`) : null,
      el("div", { class: "scroll", tabIndex: 0, role: "region", ariaLabel: "Projects expected" }, el("table", {},
        el("thead", {}, el("tr", {}, ["Project", "Why it is listed", "Last report", "State it declared", "Latest release", "Newest PMC member", "Newest committer, per report"]
          .map((h) => el("th", { scope: "col" }, h)))),
        el("tbody", {}, due.map((d) => row(d, byId.get(d.id), reports.doc?.projects?.[d.id], releases))))),
      el("p", { class: "small soft" }, meeting
        ? `Who is expected comes from Whimsy's public committee list of ${info.last_updated?.slice(0, 10)}${oldCopy("committee-info.json") ? ", because a newer one could not be downloaded" : ""}. The `
        : `${info === undefined ? "Whimsy's list of who is late or new is still being read. Until then, this" : "This"} list is worked out from each committee's reporting cycle, without late reports that are not in published minutes yet. The `,
        link("Board's own calendar", "https://www.apache.org/foundation/board/calendar.html"), " and agenda decide who actually reports.")));
  };
  select.addEventListener("change", () => {
    history.replaceState(null, "", `?month=${select.value}`);
    render();
  });
  render();
  info = await loadCommitteeInfo();
  render();
} catch (e) {
  fill(main, el("p", { class: "note" }, `The committee list could not be loaded (${e.message}), so there is no list to show.`));
}
