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

import assert from "node:assert/strict";
import test from "node:test";
import { ask, RULES, THRESHOLDS } from "../questions/questions.js";
import { all, textOf } from "./fake-page.js";
import { releaseCard } from "./release-card.js";

const today = "2026-12-26";
const vote = (state, started, over = {}) => ({ subject: `Foo ${started}`, versions: ["1.0"], candidate: 1, state, started,
  ended: null, published: null, followed: false, list: "dev", source: `https://l/${started}`, end_source: null, ...over });
const file = (name, released = "2025-01-01") => ({ release: "foo 1.0", released, count: 7, files: [name], source: "https://c/foo/1.0/" });
const evidence = ({ votes = {}, files = {}, cadence = {} } = {}) => ({ today, releaseChecks: { status: "ok", asOf: today, doc: {
  covers: { from: "2025-12-26", to: today },
  votes: { status: "ok", from: "2025-12-26", to: today, list: [], ...votes },
  files: { status: "ok", checked: "2026-12-25", releases: 2, unread: 0, packages: 4, source: "https://c/foo/", no_signature: [], no_checksum: [], old_checksum: [], ...files },
  cadence: { status: "ok", components: 1, from: "2021-12-26", releases: 20, usual_gap_days: 30, longest_gap_days: 90, last: "2026-12-01", source: "https://c/foo/", ...cadence } } } });
const row = (id, over) => ask(evidence(over)).evidence.find((r) => r.id === id);
const gone = { status: "missing", detail: "the list archive could not be read" };

test("votes that ended, or were followed by another, raise nothing", () => {
  const list = [vote("result", "2026-12-01"), vote("replaced", "2026-11-01"), vote("published", "2026-10-01"),
    vote("open", "2026-12-20"), vote("cancelled", "2026-05-01", { followed: true }), vote("cancelled", "2026-12-10")];
  assert.equal(row("unfinished-votes", { votes: { list } }).status, "met");
});

test("an unfinished vote that a later vote or release followed raises no question", () => {
  const got = row("unfinished-votes", { votes: { list: [vote("no-result", "2026-08-01", { followed: true })] } });
  assert.equal(got.found.includes("none was left unfinished with nothing after it"), true);
});

test("a vote without a result, or a cancelled one with nothing after it, needs a person", () => {
  const got = row("unfinished-votes", { votes: { list: [vote("no-result", "2026-08-01"), vote("cancelled", "2026-07-01")] } });
  assert.equal(got.status, "person");
  assert.match(got.found, /Foo 2026-08-01.*no result.*Foo 2026-07-01.*cancelled/s);
  assert.deepEqual(got.sources, ["https://l/2026-08-01", "https://l/2026-07-01"]);
});

test("no votes, or unread lists, are unknown", () => {
  assert.equal(row("unfinished-votes").status, "unknown");
  assert.match(row("unfinished-votes", { votes: gone }).found, /could not be read/);
});

test("a release with votes from fewer than three PMC members needs a person", () => {
  const cast = (members, others = [], late = []) => ({ published: "2026-09-01", hours: 26, plus_ones: { members, late, others } });
  const enough = vote("result", "2026-08-01", cast(["Ann", "Bob", "Kim"]));
  assert.equal(row("few-votes", { votes: { list: [enough] } }).status, "met");
  const got = row("few-votes", { votes: { list: [enough, vote("result", "2026-08-26", cast(["Ann"], [{ name: "Hui", joined: "2026-10-20" }, { name: "Zed", joined: null }]))] } });
  assert.equal(got.status, "person");
  assert.match(got.found, /"Foo 2026-08-26".* from 1 PMC member, Ann\. Also \+1, but not matched to the PMC as it is today: Hui \(joined the PMC on 2026-10-20\), Zed\. They may have left since, or use another name\. It closed after 26 hours\.$/);
  assert.deepEqual(got.sources, ["https://l/2026-08-26"]);
});

test("a release that got its votes after the vote ended is named, not asked about", () => {
  const list = [vote("result", "2026-08-26", { published: "2026-08-27", hours: 26, plus_ones: { members: ["Ann"], late: ["Bob", "Kim"], others: [] } })];
  const got = row("few-votes", { votes: { list } });
  assert.equal(got.status, "met");
  assert.match(got.found, /only with votes after the end.*: "Foo 2026-08-26"/);
  assert.deepEqual(got.sources, ["https://l/2026-08-26"]);
});

test("a vote called binding by someone the roster does not name leaves the answer unknown", () => {
  const voted = (others) => [vote("result", "2026-08-26", { published: "2026-08-27", hours: 80, plus_ones: { members: ["Ann", "Bob"], late: [], others } })];
  const got = row("few-votes", { votes: { list: voted([{ name: "Zed", joined: null, says_binding: true }]) } });
  assert.equal(got.status, "unknown");
  assert.match(got.found, /Zed on "Foo 2026-08-26"/);
  assert.equal(row("few-votes", { votes: { list: voted([{ name: "Zed", joined: null, says_binding: false, maybe: true }]) } }).status, "unknown");
  assert.equal(row("few-votes", { votes: { list: voted([{ name: "Hui", joined: "2026-10-20", says_binding: true }]) } }).status, "person");
});

test("the PMC member who called the vote can be the third", () => {
  const voted = (members) => [vote("result", "2026-08-07", { published: "2026-08-11", hours: 97, plus_ones: { members, late: [], caller: "Ryan", others: [] } })];
  const got = row("few-votes", { votes: { list: voted(["Ann", "Bob"]) } });
  assert.equal(got.status, "met");
  assert.match(got.found, /called the vote and did not write \+1: "Foo 2026-08-07"/);
  assert.match(row("few-votes", { votes: { list: voted(["Ann"]) } }).found, /Ryan called the vote and did not write \+1/);
});

test("votes that were not counted are unknown", () => {
  assert.equal(row("few-votes", { votes: { list: [vote("result", "2026-08-01", { plus_ones: null })] } }).status, "unknown");
  assert.equal(row("few-votes", { votes: { list: [vote("result", "2026-08-01")] } }).status, "unknown"); // collected before votes were counted
  assert.match(row("few-votes", { votes: gone }).found, /could not be read/);
});

test("release files", () => {
  assert.equal(row("release-files").status, "met");
  assert.equal(row("release-files", { files: { no_signature: [file("a.zip")] } }).status, "person");
  assert.equal(row("release-files", { files: { old_checksum: [file("a.zip", "2015-01-01")] } }).status, "met");
  assert.match(row("release-files", { files: { old_checksum: [file("a.zip", "2015-01-01")] } }).found, /MD5 or SHA-1/);
  assert.equal(row("release-files", { files: { old_checksum: [file("a.zip", "2023-01-01")] } }).status, "person");
  assert.equal(row("release-files", { files: { ...gone, packages: null } }).status, "unknown");
  assert.equal(row("release-files", { files: { status: "degraded", unread: 1 } }).status, "unknown");
});

test("a gap is only long against the project's own habit", () => {
  assert.equal(row("release-gap").status, "met");
  assert.equal(row("release-gap", { cadence: { last: "2026-05-01" } }).status, "not-met");
  assert.equal(row("release-gap", { cadence: { usual_gap_days: 10, last: "2026-09-01" } }).status, "met");
  assert.equal(row("release-gap", { cadence: { usual_gap_days: null } }).status, "unknown");
  // no-release asks about these
  assert.equal(row("release-gap", { cadence: { last: "2023-01-01" } }), undefined);
});

test("an explanation follows its limits", () => {
  for (const [id, limit] of [["unfinished-votes", "cancelledVoteDays"], ["release-files", "newChecksumsSince"], ["release-gap", "gapTimes"], ["release-gap", "gapMinDays"]]) {
    const rule = RULES.find((r) => r.id === id);
    assert.notEqual(rule.how(THRESHOLDS), rule.how({ ...THRESHOLDS, [limit]: "other" }), limit);
  }
});

test("the card shows unsettled votes first and folds the rest away", () => {
  const card = releaseCard(evidence({ votes: { list: [vote("result", "2026-12-01"), vote("no-result", "2026-08-01")] },
    files: { no_signature: [file("a.zip")] } }), today);
  const tables = all(card, "table");
  assert.match(textOf(tables[0]), /Foo 2026-08-01.*No result found/);
  assert.doesNotMatch(textOf(tables[0]), /Foo 2026-12-01/);
  assert.match(textOf(all(card, "details")[0]), /Foo 2026-12-01/);
  assert.match(textOf(card), /7 packages in 1 release.*a\.zip and 6 more/);
  assert.match(textOf(card), /30 days/);
});

test("files that were not looked at again say when they were", () => {
  const text = (checked) => textOf(releaseCard(evidence({ files: { no_signature: [{ ...file("a.zip"), checked }, file("b.zip")] } }), today));
  assert.match(text("2026-12-01"), /last looked at on 2026-12-01/);
  assert.doesNotMatch(text("2026-12-25"), /last looked at/);
  const because = (checked) => row("release-files", { files: { no_signature: [{ ...file("a.zip"), checked }] } }).found;
  assert.match(because("2026-12-01"), /last looked at on 2026-12-01/);
  assert.doesNotMatch(because("2026-12-25"), /last looked at/);
});

test("a vote that something followed is folded away, and says so", () => {
  const card = releaseCard(evidence({ votes: { list: [vote("no-result", "2026-08-01"), vote("no-result", "2026-07-01", { followed: true }), vote("cancelled", "2026-06-01", { followed: true })] } }), today);
  assert.doesNotMatch(textOf(all(card, "table")[0]), /2026-07-01|2026-06-01/);
  const folded = textOf(all(card, "details")[0]);
  assert.match(folded, /2 other votes/);
  assert.match(folded, /2026-07-01.*No result found.*a later vote or release followed/);
});

test("missing parts say so, and nothing reads as zero", () => {
  assert.match(textOf(releaseCard({ releaseChecks: { status: "missing", detail: "HTTP 404" } }, today)), /Not available: HTTP 404/);
  const text = textOf(releaseCard(evidence({ votes: gone, files: gone, cadence: gone }), today));
  assert.equal(text.match(/Not available/g).length, 3);
  assert.doesNotMatch(text, /\b0\b|undefined|null|NaN/);
});
