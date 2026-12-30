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

/** Release votes, release files and the usual gap between releases. Reads the data of release-checks/. */
import { card, el, sourceLink } from "./view.js";

const count = (n) => n.toLocaleString("en");
const counted = (n, one, many = `${one}s`) => `${count(n)} ${n === 1 ? one : many}`;
const gone = (part) => el("p", { class: "soft" }, `Not available: ${part.detail}.`);

const STATES = {
  "no-result": "No result found", cancelled: "Cancelled or failed", open: "No result yet", replaced: "Replaced by a newer candidate",
  published: "Released", result: "Result posted",
};
const ended = (v) => ["result", "published", "replaced"].includes(v.state);
/** The same votes that raise no question: they ended, or a later vote or release followed. */
const settled = (v) => ended(v) || Boolean(v.followed);

const voteTable = (label, votes) => el("div", { class: "scroll", tabIndex: 0, role: "region", ariaLabel: label }, el("table", {},
  el("thead", {}, el("tr", {}, ["Vote", "Started", "What happened"].map((h) => el("th", { scope: "col" }, h)))),
  el("tbody", {}, votes.map((v) => el("tr", {},
    el("th", { scope: "row" }, sourceLink(v.subject, v.source)),
    el("td", { class: "date" }, v.started),
    el("td", {}, STATES[v.state] ?? v.state, v.end_source ? [", ", sourceLink(v.ended, v.end_source)] : null,
      v.published ? `${v.state === "published" ? ", in" : ". In"} the catalog with the date ${v.published}` : null,
      v.followed && !ended(v) ? ", but a later vote or release followed" : null))))));

function votesPart(votes) {
  if (votes.status === "missing") return [gone(votes)];
  if (!votes.list.length) return [el("p", {}, `No release vote was found on the public lists since ${votes.from}.`)];
  const waiting = votes.list.filter((v) => !settled(v)), done = votes.list.filter(settled);
  return [
    el("p", {}, `${counted(votes.list.length, "release vote")} started since ${votes.from}.${waiting.length ? "" : " All of them ended, or a later vote or release followed."}`),
    waiting.length ? voteTable("Votes that are open, or were cancelled or have no result with nothing after them", waiting) : null,
    done.length ? el("details", {}, el("summary", {}, `${counted(done.length, "other vote")}`), el("p", { class: "small soft" }, "A posted result does not always mean that the vote passed. Open the mail to see."), voteTable("Other release votes", done)) : null,
    votes.status === "degraded" ? el("p", { class: "small soft" }, `The lists could not be read this time. This is from ${votes.checked}.`) : null,
  ];
}

const PROBLEMS = [["no_signature", "Without a signature"], ["no_checksum", "Without a checksum"], ["old_checksum", "With only an MD5 or SHA-1 checksum"]];

function filesPart(files) {
  if (files.status === "missing") return [gone(files)];
  const found = PROBLEMS.filter(([k]) => files[k].length);
  const lastLook = found.flatMap(([k]) => files[k].map((f) => f.checked ?? files.checked)).sort()[0];
  return [
    el("p", {}, `${counted(files.packages, "package")} in ${counted(files.releases, "current release")}, according to the `,
      sourceLink("release catalog", files.source), ` of ${files.checked}. `, found.length ? null : "Each has a signature and a checksum."),
    ...found.map(([k, label]) => el("details", {}, el("summary", {}, `${label}: ${counted(files[k].reduce((a, r) => a + r.count, 0), "package")} in ${counted(files[k].length, "release")}`),
      el("ul", {}, files[k].map((f) => el("li", {}, sourceLink(f.release, f.source), `${f.released ? ` (${f.released})` : ""}: ${f.files.join(", ")}${f.count > f.files.length ? ` and ${f.count - f.files.length} more` : ""}`))))),
    found.length && lastLook < files.checked ? el("p", { class: "small soft" }, `Some of these were last looked at on ${lastLook}. A refresh reads only new releases.`) : null,
    files.unread ? el("p", { class: "small soft" }, `${counted(files.unread, "release")} could not be read, or has no file list in the catalog.`) : null,
  ];
}

function gapPart(c, today) {
  if (c.status === "missing") return [gone(c)];
  const since = Math.max(0, Math.round((Date.parse(today) - Date.parse(c.last)) / 864e5));
  return [el("p", {}, c.usual_gap_days === null ? "Too few releases in the past five years to say what is usual. "
    : `Usually ${counted(c.usual_gap_days, "day")} between releases${c.components > 1 ? ` of any of its ${count(c.components)} components` : ""}, over the past five years. The longest gap was ${counted(c.longest_gap_days, "day")}. `,
    "The latest was on ", sourceLink(c.last, c.source), `, ${counted(since, "day")} ago.`)];
}

export function releaseCard(e, today, refresh) {
  const title = "Release votes and files";
  if (e.releaseChecks.status === "missing") return card(title, refresh, gone(e.releaseChecks));
  const { votes, files, cadence } = e.releaseChecks.doc;
  return card(title, refresh,
    el("h3", {}, "Time between releases"), ...gapPart(cadence, today),
    el("h3", {}, "Release votes"), ...votesPart(votes),
    el("h3", {}, "Signatures and checksums"), ...filesPart(files));
}
