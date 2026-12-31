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

/** Who is due to report, from public data only. Pure functions. */

const pad = (n) => String(n).padStart(2, "0");
const index = (ym) => Number(ym.slice(0, 4)) * 12 + Number(ym.slice(5, 7)) - 1;
const fromIndex = (i) => `${Math.floor(i / 12)}-${pad((i % 12) + 1)}`;

/** The third Wednesday, when the Board usually meets. */
export function usualMeeting(month) {
  const first = new Date(`${month}-01T00:00:00Z`).getUTCDay();
  return `${month}-${pad(1 + ((3 - first + 7) % 7) + 14)}`;
}

/** The next `n` meeting months, starting with this month if its meeting is still to come. */
export function upcomingMonths(today, n = 3) {
  const start = index(today) + (today > usualMeeting(today.slice(0, 7)) ? 1 : 0);
  return Array.from({ length: n }, (_, i) => fromIndex(start + i));
}

/**
 * The newest published meeting when a project was last read. One project can be refreshed
 * alone, so a newer meeting in its row says nothing about projects that were read before.
 */
function newestMeeting({ projects }, id) {
  const read = (row) => row.checked ?? ""; // rows from before 2026-12-29 have no date
  return Object.values(projects).filter((row) => row.last_meeting && read(row) <= read(projects[id]))
    .map((row) => row.last_meeting.date).sort().at(-1);
}

/** The day of the next meeting, in Whimsy's committee-info.json, or null. */
export const nextMeeting = (info) => info?.nextBoardMeetings?.Next?.iso8601?.slice(0, 10) ?? null;

/**
 * Why a committee reports at the next meeting, from its "report" lines in committee-info.json: months,
 * "Every month", or a line for that meeting only, such as "Next month: missing in November, December".
 * access/due_projects.py reads the same lines for the collectors.
 */
function reasonsNext(report, month) {
  const lines = report.filter((r) => r.startsWith("Next month"));
  const late = lines.map((r) => r.match(/missing in (.+)/)?.[1]).find(Boolean);
  const fresh = lines.some((r) => /^Next month: new\b/.test(r));
  const reasons = [];
  if (!report.length || report.includes("Every month")) reasons.push("monthly");
  if (report.includes(month)) reasons.push("quarterly");
  if (fresh) reasons.push("new");
  if (late) reasons.push("missed");
  if (lines.length && !fresh && !late) reasons.push("asked");
  return { reasons, ...(late ? { missed: late } : {}) };
}

/** The projects that Whimsy expects at the next meeting. */
function dueNext(committees, info) {
  const month = new Date(`${nextMeeting(info)}T00:00:00Z`).toLocaleDateString("en", { month: "long", timeZone: "UTC" });
  return committees.filter((c) => Array.isArray(info.committees[c.id]?.report))
    .map((c) => ({ id: c.id, ...reasonsNext(info.committees[c.id].report, month) }))
    .filter((d) => d.reasons.length);
}

/**
 * Projects expected at a meeting, each with its reasons. For the next meeting they come from Whimsy, if
 * `info` (committee-info.json) is there, with the months that were `missed`. For a later one, or without it,
 * they are worked out:
 *   quarterly  the committee's reporting cycle (1 = Jan, Apr, Jul, Oct ...)
 *   monthly    no cycle in the data, such as the Incubator
 *   new        established in the past three months, so reports monthly
 *   missed     had no report at the newest published meeting when it was last read
 * "missed" is a lead, not a fact: minutes are published a month late, so a
 * later report may already be in.
 */
export function dueFor(month, committees, reportIndex, info = null) {
  if (info?.committees && nextMeeting(info)?.startsWith(month)) return dueNext(committees, info);
  const out = [];
  for (const c of committees) {
    const reasons = [];
    const age = c.established ? index(month) - index(c.established) : null;
    if (age !== null && age <= 0) continue;
    if (!c.reporting) reasons.push("monthly");
    else if ((index(month) % 3) + 1 === c.reporting) reasons.push("quarterly");
    if (age !== null && age <= 3) reasons.push("new");
    const last = reportIndex?.projects?.[c.id]?.last_meeting;
    if (last?.kind === "missing" && last.date === newestMeeting(reportIndex, c.id)) reasons.push("missed");
    if (reasons.length) out.push({ id: c.id, reasons });
  }
  return out;
}
