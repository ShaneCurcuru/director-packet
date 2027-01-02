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
import { ask, compareRelease, fullMonths, LIMITS, monthsBefore, RULES, THRESHOLDS } from "./questions.js";

const today = "2026-12-24";
const filed = (date, words, key, more = {}) => ({
  date, kind: "report", state: { words, key }, actions: [], text: "Quiet.", source: `r/${date}`, ...more,
});
const missed = (date, actions = []) => ({ date, kind: "missing", actions, source: `r/${date}` });

function healthy(over = {}) {
  return {
    today,
    reports: { status: "ok", doc: { decisions: [], meetings: [
      filed("2026-10-21", "Ongoing", "ongoing", { last_committer_addition: { date: "2026-08-01" } }),
      filed("2026-07-15", "Ongoing", "ongoing")] } },
    roster: { status: "ok", size: 12, last: { date: "2026-02-01" } },
    releases: { status: "ok", last: { name: "Foo 2", date: "2026-05-01" } },
    lists: { status: "ok", lists: [{ list_name: "dev", active_months: { "2026-09": 40, "2026-10": 30 } }] },
    code: { status: "ok", commits: 300, committers: 14, absenceFactor: 4 },
    ...over,
  };
}
const ids = (e) => ask(e).questions.map((q) => q.id);

test("a healthy project raises nothing", () => assert.deepEqual(ids(healthy()), []));

test("months cross the year", () => {
  assert.equal(monthsBefore("2026-01-10", 1), "2025-12");
  assert.deepEqual(fullMonths("2026-02-10"), ["2025-11", "2025-12", "2026-01"]);
  assert.deepEqual(fullMonths("2026-12-24", 3, 3), ["2026-06", "2026-07", "2026-08"]);
});

test("a project like Samza", () => {
  const e = healthy({
    reports: { status: "ok", doc: {
      decisions: [{ date: "2025-07-16", decision: "Terminate", outcome: "tabled" }],
      meetings: [missed("2026-11-18"), missed("2026-10-21", ["@Kim: call the PMC"]),
        filed("2026-09-16", "Dormant", "dormant", { last_committer_addition: { date: "2024-04-21" } }),
        filed("2026-04-15", "Ongoing", "ongoing")] } },
    roster: { status: "ok", size: 17, last: { date: "2020-02-14" } },
    releases: { status: "ok", last: { name: "Samza 1.8.0", date: "2023-01-13" } },
    lists: { status: "ok", lists: [{ list_name: "dev", active_months: { "2026-12": 9 } }] },
    code: { status: "ok", commits: 1, committers: 1, absenceFactor: 1 },
  });
  assert.deepEqual(ids(e), ["missed-reports", "state-changed", "dormant-oversight", "board-action",
    "open-decision", "no-new-pmc", "no-new-committer", "no-release", "quiet-dev-list"]);
});

test("a PMC addition that the report missed", () => {
  const people = (...dates) => dates.map((date, i) => ({ name: `Person ${i}`, date }));
  const row = (said, recent, text = "", name = "Kim") => ask(healthy({ roster: { status: "ok", size: 9, last: recent[0], recent },
    reports: { status: "ok", doc: { decisions: [], meetings: [filed("2026-10-21", "Ongoing", "ongoing", { text, last_pmc_addition: said && { name, date: said } })] } },
  })).evidence.find((r) => r.id === "stated-addition");
  assert.equal(row("2025-01-10", people("2026-03-02", "2025-01-10", "2020-01-01")).status, "not-met");
  assert.match(row("2025-01-10", people("2026-03-02", "2020-01-01")).found, /Person 0 joined on 2026-03-02/);
  assert.equal(row("2025-01-10", people("2026-10-15", "2020-01-01")).status, "met"); // after the report was written
  assert.equal(row("2025-01-10", people("2025-01-20", "2020-01-01")).status, "met"); // the same person, added days later
  assert.equal(row("2024-12-18", people("2026-01-21", "2026-01-21")).status, "met"); // the PMC was set up that day
  assert.equal(row("2025-01-10", people("2026-03-02", "2020-01-01"), "We welcomed Pérson\n0 to the PMC.").status, "met");
  assert.match(row("2025-01-10", people("2020-01-01"), "", "Name not given").found, /gives 2025-01-10 as the date of the last PMC addition, without a name\./);
  assert.equal(row(null, people("2026-03-02")).status, "unknown");
  assert.equal(row("2026-02-31x", people("2026-03-02")).status, "unknown");
});

test("a dormant project that names its three PMC members", () => {
  const e = healthy();
  e.reports.doc.meetings = [filed("2026-10-21", "Dormant", "dormant",
    { text: "At least three PMC members remain available." })];
  assert.ok(!ids(e).includes("dormant-oversight"));
});

test("a release planned again and again, unless it came out", () => {
  const plan = (n) => ({ version: "1.8.0", of: 6, reports: Array.from({ length: n }, (_, i) => ({ date: `2026-0${9 - i}-16`, quote: `We are preparing 1.8.0 (${i}).`, source: `r/${i}` })) });
  const e = (promised, names = ["Foo 1.7.0"]) => {
    const h = healthy();
    h.reports.doc.promised = promised;
    h.releases.all = names.map((name) => ({ name, date: "2026-05-01" }));
    return h;
  };
  const row = (x) => ask(x).evidence.find((r) => r.id === "repeated-promise");
  assert.equal(row(e([plan(3)])).status, "not-met");
  assert.match(row(e([plan(3)])).found, /1\.8\.0 is planned in 3 of the 6 newest/);
  assert.equal(row(e([plan(2)])).status, "met");
  assert.equal(row(e([plan(3)], ["Foo 1.8"])).status, "met");
  assert.equal(row(e(undefined)).status, "unknown");
});

test("missing evidence skips a rule and never reads as zero", () => {
  const gone = { status: "missing" };
  const { questions, skipped } = ask({ today, reports: gone, roster: gone, releases: gone, lists: gone, code: gone });
  assert.deepEqual(questions, []);
  assert.equal(skipped.length, RULES.length);
  assert.deepEqual(ask({ today }).questions, []);
});

test("the numbers that the report template fills in do not name three PMC members", () => {
  const e = healthy();
  const text = `## Project Status:
Current project status: Dormant

## Membership Data:
Apache Foo was founded 2023-07-16 (3 years ago)
There are currently 54 committers and 22 PMC members in this project.
The Committer-to-PMC ratio is roughly 7:3.

## Community Health:
`;
  e.reports.doc.meetings = [filed("2026-10-21", "Dormant", "dormant", { text })];
  assert.ok(ids(e).includes("dormant-oversight"));
  e.reports.doc.meetings[0].text += "At least three PMC members remain available.";
  assert.ok(!ids(e).includes("dormant-oversight"));
});

test("Board follow-ups are open until their status says otherwise", () => {
  const row = (follow_ups, actions = []) => ask(healthy({ reports: { status: "ok", doc: { decisions: [], follow_ups,
    meetings: [filed("2026-09-16", "Ongoing", "ongoing", { actions })] } } })).evidence.find((r) => r.id === "board-action");
  const item = (status, report = "2026-09-16") => ({ owner: "Kim Lee", text: "pursue roll call", report, status, minutes: "2026-10-21", source: "m" });
  assert.equal(row([]).status, "met");
  const done = row([item("Completed. email sent / PMC responded")]);
  assert.equal(done.status, "met");
  assert.match(done.found, /^Finished: 2026-09-16: Kim Lee: pursue roll call\. Status in the 2026-10-21 minutes: Completed/);
  assert.match(row([item("")]).found, /No status in the 2026-10-21 minutes/);
  assert.equal(row([item("email sent, no answer yet")]).status, "person");
  assert.equal(row([item("Done.")], ["@Kim: pursue roll call"]).status, "met"); // the same item, listed twice
  assert.equal(row(undefined, ["@Kim: pursue roll call"]).status, "person"); // collected before follow-ups were read
  assert.equal(row([item("", "2025-01-15")]).status, "met"); // too old
});

test("degraded evidence is marked", () => {
  const e = healthy({ releases: { status: "degraded", last: null } });
  assert.deepEqual(ask(e).questions.map((q) => [q.id, q.partial]), [["no-release", true]]);
});

test("a published version without a vote", () => {
  const row = (versions, { released = [], votes = [] } = {}) => ask(healthy({
    channels: { status: "ok", doc: { packages: [{ channel: "GitHub", name: "apache/foo", source: "g", versions }] } },
    releases: { status: "ok", source: "c", all: released.map((name) => ({ name, date: "2026-05-01" })), last: { name: "Foo 9.9", date: "2026-05-01" } },
    releaseChecks: { status: "ok", doc: { files: { status: "missing" }, cadence: { status: "missing" }, votes: { status: "ok", from: "2025-12-30", list: votes } } },
  })).evidence.find((r) => r.id === "unvoted-versions");
  const v = [{ version: "0.3.0", date: "2026-07-14" }];
  const vote = (state) => ({ state, versions: ["0.3.0"], subject: "Release Foo 0.3.0", started: "2026-07-01", ended: "2026-07-05", source: "s" });
  assert.equal(row(v).status, "not-met");
  assert.match(row(v).found, /apache\/foo 0\.3\.0 on GitHub, 2026-07-14/);
  assert.equal(row(v, { released: ["Foo 0.3"] }).status, "met");
  assert.equal(row(v, { votes: [vote("result")] }).status, "met");
  assert.match(row(v, { votes: [vote("cancelled")] }).found, /its vote was cancelled/);
  for (const state of ["open", "no-result", "replaced"]) assert.equal(row(v, { votes: [vote(state)] }).status, "met", state);
  assert.equal(row([{ version: "0.3.0", date: "2026-01-10" }]).status, "unknown"); // its vote may be older than the mail read
  assert.equal(row([]).status, "unknown");
});

test("a version that passed a vote but is not in the download area", () => {
  const vote = { state: "result", versions: ["0.3.0"], subject: "Release Foo JS 0.3.0", started: "2026-07-01", ended: "2026-07-05", published: null, source: "s" };
  const row = (more, votes = { no_downloads: null }) => ask(healthy({
    releaseChecks: { status: "ok", doc: { files: { status: "missing" }, cadence: { status: "missing" }, votes: { status: "ok", from: "2025-12-20", list: [{ ...vote, ...more }], ...votes } } },
  })).evidence.find((r) => r.id === "missing-download");
  assert.equal(row({ download: null }).status, "person");
  assert.match(row({ download: null }).found, /"Release Foo JS 0\.3\.0", ended 2026-07-05/);
  assert.equal(row({ download: "js/foo-js-0.3.0.tgz" }).status, "met");
  assert.equal(row({ published: "2026-07-06" }).status, "met");
  assert.equal(row({}).status, "unknown"); // a later vote followed, or it is too new
  assert.match(row({}, { no_downloads: "no list" }).found, /could not be checked: no list/);
  assert.match(row({}, {}).found, /collected before this check existed/);
});

test("user threads need enough of them to count", () => {
  const users = (threads, unanswered, more = {}) => healthy({ activity: { status: "ok", doc: { checked: "2026-12-20", source: "https://x/l", threads: [], pmc_seen: null,
    by_month: { "2026-11": { people: 50, automated: 0 } }, user_threads: { "2026-11": { threads, unanswered, notices: 40 } }, ...more } } });
  const label = (e) => ask(e).evidence.find((r) => r.id === "unanswered-users").status;
  assert.equal(label(users(9, 9)), "unknown");
  assert.equal(label(users(10, 4)), "met");
  assert.equal(label(users(10, 5)), "not-met");
  assert.equal(label(users(10, 5, { user_threads: undefined })), "unknown");
  assert.equal(label(users(10, 5, { checked: "2026-11-20" })), "unknown");
  assert.equal(label(healthy()), "unknown"); // the metrics count announcements too
});

test("every question has a reason, and no rule repeats an id", () => {
  assert.equal(new Set(RULES.map((r) => r.id)).size, RULES.length);
  const e = healthy({ code: { status: "ok", commits: 50, committers: 2, absenceFactor: 1 } });
  const [q] = ask(e).questions;
  assert.match(q.because, /2 people committed/);
});

test("reports with no meetings do not crash", () => {
  assert.deepEqual(ids(healthy({ reports: { status: "ok", doc: { meetings: [], decisions: [] } } })), []);
});

test("a committee without dev@ is judged by its other discussion lists", () => {
  const lists = (n) => ({ status: "ok", source: "https://x/", lists: [
    { list_name: "general", active_months: { "2026-11": n } },
    { list_name: "commits", active_months: { "2026-11": 900 } }] });
  const ids = (n) => ask({ today: "2026-12-24", lists: lists(n) }).questions.map((q) => q.id);
  assert.deepEqual(ids(90), []);
  assert.deepEqual(ids(1), ["quiet-dev-list"]);
});

const label = (e, id) => ask(e).evidence.find((r) => r.id === id)?.status;
const activity = (over = {}) => ({ status: "ok", asOf: "2026-12-25", doc: {
  source: "https://l/", threads: [], last_person: { date: "2026-11-02", source: "https://l/t" },
  checked: today, by_month: { "2026-11": { people: 9, automated: 90 } },
  pmc_seen: { from: "2026-06", to: "2026-12", roster: 12, wrote: ["A", "B", "C"], tools_only: [] }, ...over } });

test("every rule that applies has one label, and missing data is always unknown", () => {
  const { evidence } = ask({ today });
  assert.equal(evidence.length, RULES.length);
  assert.ok(evidence.every((r) => r.status === "unknown" && r.asOf === null));
  for (const r of ask(healthy({ activity: activity() })).evidence) {
    assert.ok(["met", "not-met", "unknown", "person"].includes(r.status), r.id);
    assert.ok(r.found && r.expects, r.id);
  }
});

test("a fact the report does not give is unknown, not met", () => {
  const e = healthy();
  delete e.reports.doc.meetings[0].last_committer_addition;
  assert.equal(label(e, "no-new-committer"), "unknown");
  assert.equal(label(e, "stated-release"), "unknown");
  assert.equal(label(e, "board-issue"), "unknown");
});

/** List mail with `usual` messages in each of nine months, then `now` in each of three. */
const mailLevels = (usual, now) => Object.fromEntries([...fullMonths(today, 9, 3).map((m) => [m, usual]), ...fullMonths(today).map((m) => [m, now])]);
const byPeople = (months) => activity({ by_month: Object.fromEntries(Object.entries(months).map(([m, n]) => [m, { people: n, automated: 500 }])) });

test("a list that loses most of its mail raises a question before it is quiet", () => {
  const raised = (usual, now) => ids(healthy({ activity: byPeople(mailLevels(usual, now)) }));
  assert.deepEqual(raised(67, 7), ["mail-drop"]);
  assert.deepEqual(raised(100, 30), ["mail-drop"]);
  assert.deepEqual(raised(100, 31), []);
  assert.deepEqual(raised(7, 100), []);
});

test("a drop is not judged on little mail, and leaves a quiet list to its own question", () => {
  assert.equal(label(healthy({ activity: byPeople(mailLevels(9, 2)) }), "mail-drop"), "unknown");
  const quiet = healthy({ activity: byPeople(mailLevels(100, 1)) });
  assert.deepEqual(ids(quiet), ["quiet-dev-list"]);
  assert.equal(label(quiet, "mail-drop"), undefined);
});

test("a drop needs the last three months to be collected", () => {
  const e = healthy({ activity: byPeople(mailLevels(100, 0)) });
  e.activity.doc.checked = "2026-11-20";
  assert.equal(label(e, "mail-drop"), "unknown");
});

test("a drop is not judged by the metrics, which count tools too", () => {
  const e = healthy({ lists: { status: "ok", source: "https://x/", lists: [{ list_name: "dev", active_months: mailLevels(67, 7) }] } });
  assert.deepEqual(ids(e), []);
  assert.equal(label(e, "mail-drop"), "unknown");
});

test("the date is that of the oldest source used", () => {
  const e = healthy();
  e.reports.asOf = "2026-10-21";
  e.releases = { ...e.releases, asOf: "2026-12-20", all: [] };
  assert.equal(ask(e).evidence.find((r) => r.id === "stated-release").asOf, "2026-10-21");
});

test("what only people can settle needs a person", () => {
  const e = healthy({ activity: activity({ pmc_seen: { from: "a", to: "b", roster: 12, wrote: ["A"], tools_only: ["B"] },
    threads: [{ label: "Roll call", subject: "Who is here?", last: "2026-11-01", messages: 2, people: 1, source: "https://l/1" }] }) });
  e.reports.doc.meetings[0].board_issue = { raised: true, words: "We need a chair" };
  const got = ask(e).questions.filter((q) => q.status === "person").map((q) => q.id);
  assert.deepEqual(got, ["board-issue", "few-pmc-seen", "future-threads"]);
});

test("PMC members seen through Jira or GitHub count towards three", () => {
  const seen = { from: "a", to: "b", roster: 12, wrote: ["A"], tools_only: ["B", "C"] };
  assert.equal(label(healthy({ activity: activity({ pmc_seen: seen }) }), "few-pmc-seen"), "met");
  assert.equal(label(healthy({ activity: activity({ pmc_seen: null }) }), "few-pmc-seen"), "unknown");
});

test("mail by tools does not make a quiet list look busy", () => {
  const e = healthy({ activity: activity({ by_month: { "2026-11": { people: 2, automated: 900 } } }) });
  const q = ask(e).questions.find((x) => x.id === "quiet-dev-list");
  assert.match(q.because, /2 messages written by people .* and 900 sent by tools/);
  assert.match(q.because, /2026-11-02/);
  // Without list-activity the rule falls back to the metrics, which count all mail.
  assert.equal(label(healthy({ activity: { status: "missing" } }), "quiet-dev-list"), "met");
});

test("the stated release against the catalog", () => {
  const all = [{ name: "Foo 2.0.1", date: "2025-08-11" }, { name: "Foo 1.9.6", date: "2022-04-13" }];
  const kind = (name, date, text = "") => compareRelease({ date: "2026-08-19", text, stated_release: name && { name, date } }, { all }).kind;
  assert.equal(kind("Foo 2.0.1", "2025-08-20"), "agree");
  assert.equal(kind("Foo 1.9.6", "2022-04-12"), "older");
  assert.equal(kind("Foo 1.9.6", "2022-04-12", "We also shipped 2.0.1."), "named");
  assert.equal(kind("Foo 2.0.1", "2025-01-11", "Foo 2.0.1 is out."), "agree"); // only the dates differ
  assert.equal(kind("Foo 3.0", "2026-08-01"), "unlisted");
  assert.equal(kind("Foo Plugin 7.1", "2025-08-20"), "near"); // another release, days apart
  assert.equal(kind(null), "none");
  // A release after the report was written does not make the report wrong.
  assert.equal(compareRelease({ date: "2025-08-20", text: "", stated_release: { name: "1.9.6", date: "2022-04-12" } }, { all }).kind, "agree");
});

test("late and recurring", () => {
  const e = healthy();
  const late = (date) => filed(date, "Ongoing", "ongoing", { late: { due: "2026-01-01", months: 1 } });
  e.reports.doc.meetings.push(late("2026-02-18"), late("2025-11-19"), late("2025-08-20"));
  e.reports.doc.recurring = [{ id: "chair", label: "Change of chair", of: 4, reports: [
    { date: "2026-10-21", quote: "New chair wanted.", source: "r/a" }, { date: "2026-07-15", quote: "x", source: "r/b" }] }];
  assert.deepEqual(ids(e), ["late-reports", "recurring-issue"]);
});

test("one reviewer", () => {
  const reviews = (merged, reviewers) => ({ status: "ok", doc: { merged, read: merged, reviewed: merged, reviewers, covers: { from: "a", to: "b" }, source: "https://g/" } });
  assert.equal(label(healthy({ reviews: reviews(12, 1) }), "few-reviewers"), "not-met");
  assert.equal(label(healthy({ reviews: reviews(12, 4) }), "few-reviewers"), "met");
  assert.equal(label(healthy({ reviews: reviews(3, 1) }), "few-reviewers"), "unknown");
  const bots = reviews(15, 1);
  Object.assign(bots.doc, { by_people: 4, by_people_reviewed: 4 }); // as in Helix: the other 11 are Dependabot's
  assert.equal(label(healthy({ reviews: bots }), "few-reviewers"), "unknown");
});

test("who merges, and whether anyone else looked", () => {
  const merged = (merges) => healthy({ reviews: { status: "ok", doc: { merged: 40, read: 40, reviewed: 9, reviewers: 4, covers: { from: "a", to: "b" }, source: "https://g/", merges } } });
  const label = (e, id) => ask(e).evidence.find((r) => r.id === id).status;
  const one = merged({ by_people: 20, mergers: 3, mergers_for_half: 1, own: 15, own_unreviewed: 10 });
  assert.equal(label(one, "few-mergers"), "not-met");
  assert.equal(label(one, "unreviewed-merges"), "not-met");
  const many = merged({ by_people: 20, mergers: 6, mergers_for_half: 2, own: 15, own_unreviewed: 9 });
  assert.equal(label(many, "few-mergers"), "met");
  assert.equal(label(many, "unreviewed-merges"), "met");
  for (const e of [merged(undefined), merged({ by_people: 9, mergers: 1, mergers_for_half: 1, own: 9, own_unreviewed: 9 })])
    for (const id of ["few-mergers", "unreviewed-merges"]) assert.equal(label(e, id), "unknown");
});

// --- The "scanning questions" page shows these texts, so they must keep up with the code. ---

test("a dormant project is not asked, and a phrase is quoted next to the question", () => {
  const e = (more, declared = ["Ongoing", "ongoing"], since = []) => healthy({ code: { status: "ok", commits: 50, committers: 2, absenceFactor: 1 },
    reports: { status: "ok", doc: { decisions: [], meetings: [...since, filed("2026-10-21", ...declared, { last_committer_addition: { date: "2026-08-01" }, text: "Three PMC members are available.", ...more }), filed("2026-07-15", ...declared)] } } });
  const row = (x) => ask(x).evidence.find((r) => r.id === "few-hands");
  assert.deepEqual(ids(e({})), ["few-hands"]);
  const admitted = e({ themes: [{ id: "few-people", quote: "We need more committers." }] });
  assert.deepEqual(ids(admitted), ["few-hands"]); // a loose match must not hide anything
  assert.match(ask(admitted).questions[0].because, /One person.* The 2026-10-21 report says: "We need more committers\."$/);
  assert.equal(row(admitted).status, "not-met");
  assert.deepEqual(ids(e({ themes: [{ id: "trademark", quote: "x" }] })), ["few-hands"]);
  assert.equal(ids(e({}, ["Dormant", "dormant"])).includes("few-hands"), false);
  assert.match(row(e({}, ["Dormant", "dormant"])).found, /One person.*"Dormant", so this is not asked/);
  assert.equal(ids(e({}, ["Dormant", "dormant"], [missed("2026-11-18")])).includes("few-hands"), true);
});

test("a rule names only themes that exist", async () => {
  const { readFile } = await import("node:fs/promises");
  const toml = await readFile(new URL("../report-history/phrases.toml", import.meta.url), "utf8");
  for (const id of RULES.flatMap((r) => r.answeredBy?.themes ?? [])) assert.ok(toml.includes(`id = "${id}"`), id);
});

test("every rule explains itself", () => {
  for (const r of RULES) {
    assert.ok(r.asks?.length, `${r.id} needs asks: the questions it can raise`);
    assert.ok(r.about?.length > 30, `${r.id} needs about: why a Director might ask`);
    assert.ok(typeof r.how === "function" && r.how(THRESHOLDS).length > 30, `${r.id} needs how: what is checked`);
    assert.doesNotMatch(r.how(THRESHOLDS), /undefined|NaN|\$\{/, r.id);
  }
});

test("only questions the PMC can settle itself are housekeeping", () => {
  assert.deepEqual(RULES.filter((r) => r.housekeeping).map((r) => r.id), ["release-files", "website-links"]);
  const links = [{ label: "Security", required: true, state: "not_found" }];
  const e = healthy({ code: { status: "ok", commits: 50, committers: 2, absenceFactor: 1 }, website: { status: "ok", doc: { links, site: "https://x/" } } });
  assert.deepEqual(ask(e).questions.map((q) => [q.id, q.housekeeping]), [["few-hands", false], ["website-links", true]]);
});

test("asks lists exactly the questions the code of each rule can raise", () => {
  for (const r of RULES) {
    const inCode = [...r.check.toString().matchAll(/"([^"\n]*\?)"/g)].map((m) => m[1]);
    assert.deepEqual([...new Set(inCode)].sort(), [...r.asks].sort(), r.id);
  }
});

test("every limit a director can set explains itself and has a sound default", () => {
  for (const [name, l] of Object.entries(LIMITS)) {
    assert.ok(l.means?.length > 15, `${name} needs means: what the number is`);
    assert.ok(l.min <= l.value && l.value <= l.max, `${name}: the default is outside its own range`);
    assert.equal(THRESHOLDS[name], l.value);
  }
});

test("every limit shows up in an explanation, at any value it can take", () => {
  for (const [name, l] of Object.entries(LIMITS)) {
    const other = l.value === l.max ? l.min : l.max;
    assert.ok(RULES.some((r) => r.how(THRESHOLDS) !== r.how({ ...THRESHOLDS, [name]: other })), `no explanation mentions ${name}`);
    for (const value of [l.min, l.max]) {
      for (const r of RULES) assert.doesNotMatch(r.how({ ...THRESHOLDS, [name]: value }), /\b1 (years|months|days|times|commits|threads)\b|undefined|NaN/, `${r.id}, ${name} ${value}`);
    }
  }
});

test("what a check looks for follows the limit too", () => {
  const looksFor = (id, more) => ask({ today }, { ...THRESHOLDS, ...more }).evidence.find((r) => r.id === id).expects;
  for (const [id, limit] of [["chair-changed", "yearsSameChair"], ["no-new-pmc", "yearsWithoutPmc"], ["no-new-committer", "yearsWithoutCommitter"], ["no-release", "yearsWithoutRelease"]]) {
    assert.match(looksFor(id, { [limit]: 8 }), /past 8 years$/, id);
    assert.match(looksFor(id, { [limit]: 1 }), /past year$/, id);
  }
});

test("the chair question follows the number of years you set", () => {
  const e = { today, people: { status: "ok", doc: { project: "foo", size: { pmc: 5, year_ago: null }, chair: chair({ since: "2020-06-01" }) } } };
  const label = (years) => ask(e, { ...THRESHOLDS, yearsSameChair: years }).evidence.find((r) => r.id === "chair-changed").status;
  assert.equal(label(5), "not-met");
  assert.equal(label(8), "met");
});

// --- Chair and roster log: rules from the roster-changes module ---

const chair = (over) => ({ answer: "changed", name: "Kim Lee", since: "2024-02-21", source: "https://x/m", minutes: true,
  previous: { name: "Bo Ek" }, roster: { result: "agree", names: ["Kim Lee"], date: today }, ...over });
const run = (id, doc) => {
  const rule = RULES.find((r) => r.id === id);
  const got = rule.check({ today, people: { status: "ok", doc: { project: "foo", ...doc } } }, THRESHOLDS);
  if (got.question) assert.ok(rule.asks.includes(got.question));
  return got;
};

test("a recent change answers the question without raising it", () => {
  assert.equal(run("chair-changed", { chair: chair() }).met, "On 2024-02-21, 2 years ago: Kim Lee took over from Bo Ek.");
});
test("a chair of five years or more raises it", () => {
  assert.match(run("chair-changed", { chair: chair({ since: "2016-02-21" }) }).because, /10 years ago/);
});
test("a first chair is never, not unknown", () => {
  const c = chair({ answer: "never", previous: null, since: "2014-02-19" });
  assert.match(run("chair-changed", { chair: c }).because, /^Never\. Kim Lee has been chair since the Board established/);
});
test("a decision without minutes says so", () => {
  assert.match(run("chair-changed", { chair: chair({ since: "2026-12-14", minutes: false }) }).met, /not published yet/);
});
test("a different name in the roster needs a person", () => {
  const got = run("chair-changed", { chair: chair({ roster: { result: "differ", names: ["Al Fa"], date: today } }) });
  assert.equal(got.person, true);
  assert.match(got.because, /Al Fa/);
});
test("unknown stays unknown", () => {
  assert.equal(run("chair-changed", { chair: { answer: "unknown", why: "No list." } }).unknown, "No list.");
});

const people = (pmc, then) => ({ covers: { roster: today }, size: { pmc, source: "https://x/r", year_ago: then && { date: "2025-12-17", pmc: then, source: "https://x/a" } },
  departures: { watching_since: "2026-12-01", found: [{ kind: "pmc-left", name: "Al Fa" }] } });
test("a smaller PMC", () => {
  assert.match(run("pmc-shrank", people(7, 9)).because, /7 members.*said 9\. Left since 2026-12-01: Al Fa\./);
  assert.ok(run("pmc-shrank", people(8, 9)).met);
  assert.ok(run("pmc-shrank", people(null, 9)).unknown);
  assert.ok(run("pmc-shrank", people(8, null)).unknown);
});

// --- Website links: from the site-links module ---

const websiteLink = (id, state, more = {}) => ({ id, label: id, required: true, state, href: state === "other" ? `https://x.org/${id}` : null, ...more });
const website = (...links) => healthy({ website: { status: "ok", asOf: "2026-12-26", doc: { source: "https://whimsy.example/foo", site: "https://foo.apache.org/", policy: "https://policy.example/", links } } });
const websiteRow = (e) => ask(e).evidence.find((r) => r.id === "website-links");

test("a missing required website link raises a question and names the link", () => {
  const e = website(websiteLink("license", "found"), websiteLink("privacy", "not_found"), websiteLink("events", "not_found", { required: false }));
  const q = ask(e).questions.find((x) => x.id === "website-links");
  assert.equal(q.question, "Could the PMC add the missing links to its website?");
  assert.match(q.because, /privacy/);
  assert.doesNotMatch(q.because, /events/);
});

test("a required link that goes elsewhere raises its own question", () => {
  const q = ask(website(websiteLink("license", "found"), websiteLink("privacy", "other"))).questions.find((x) => x.id === "website-links");
  assert.equal(q.question, "Should these links go to the pages that ASF policy names?");
  assert.match(q.because, /https:\/\/x\.org\/privacy/);
});

test("a website that could not be read is unknown, and a missing recommended link is not a gap", () => {
  assert.equal(websiteRow(website(websiteLink("license", "found"), websiteLink("privacy", "unknown"))).status, "unknown");
  assert.equal(websiteRow(healthy({ website: { status: "missing", detail: "not in the scan" } })).status, "unknown");
  assert.equal(websiteRow(website(websiteLink("license", "found"), websiteLink("events", "not_found", { required: false }))).status, "met");
});

// --- Data that was collected too long ago ---

const mail = (checked) => ({ status: "ok", doc: { checked, source: "https://x/l", last_person: { date: "2026-11-30", source: "https://x/m" },
  threads: [], pmc_seen: null, by_month: { "2026-09": { people: 9, automated: 1 }, "2026-10": { people: 9, automated: 1 }, "2026-11": { people: 9, automated: 1 } } } });
const labelOn = (id, day, more) => ask(healthy({ today: day, ...more })).evidence.find((r) => r.id === id).status;

test("months that were not collected are unknown, not quiet", () => {
  assert.equal(labelOn("quiet-dev-list", "2026-12-24", { activity: mail("2026-12-01") }), "met");
  assert.equal(labelOn("quiet-dev-list", "2026-12-24", { activity: mail("2026-11-30") }), "unknown");
  assert.equal(labelOn("quiet-dev-list", "2027-04-10", { activity: mail("2026-12-26") }), "unknown");
  assert.equal(labelOn("quiet-dev-list", "2027-04-10", { activity: mail("2027-04-01") }), "not-met");
});

test("a release gap counts as long only if it was long when the dates were collected", () => {
  const checks = (checked) => ({ releaseChecks: { status: "ok", doc: { votes: { status: "missing" }, files: { status: "missing" },
    cadence: { status: "ok", checked, last: "2026-12-20", usual_gap_days: 30, longest_gap_days: 50, releases: 40, source: "https://x/r" } } } });
  assert.equal(labelOn("release-gap", "2026-12-29", checks("2026-12-26")), "met");
  assert.equal(labelOn("release-gap", "2027-07-01", checks("2026-12-26")), "unknown");
  assert.equal(labelOn("release-gap", "2027-07-01", checks("2027-07-01")), "not-met");
});

test("a number in a project's name is not taken for the version", () => {
  const compare = (name, date, all) => compareRelease(
    { date: "2026-10-21", text: `${name} was released`, stated_release: { name, date } }, { all }).kind;
  for (const n of ["Log4j", "PLC4X", "Axis2", "DataSketches Java17"]) {
    const all = [{ name: `${n} 2.25.0`, date: "2025-06-01" }, { name: `${n} 2.26.0`, date: "2026-08-01" }];
    assert.equal(compare(`${n} 2.25.0`, "2025-06-01", all), "older", n);
    assert.equal(compare(`${n} 9.9.9`, "2026-10-01", all), "unlisted", n);
    assert.equal(compare(`${n} 2.26.0`, "2026-07-20", all), "agree", n);
  }
});

test("versions are read with a v, without dots, and next to the name", () => {
  const listed = (stated, catalog) => compareRelease(
    { date: "2026-10-21", text: "", stated_release: { name: stated, date: "2026-09-01" } },
    { all: [{ name: catalog, date: "2026-07-15" }] }).kind;
  assert.equal(listed("Solr Operator 0.10.0", "Solr Operator v0.10.0"), "agree");
  assert.equal(listed("Shared Resources 7", "Maven Shared Resources 7"), "agree");
  assert.equal(listed("xslt3.0", "XSLT 3.0"), "agree");
  assert.equal(listed("Cayenne 5.0.M3", "Cayenne 5.0-M3"), "agree");
  assert.equal(listed("tvm v0.26", "TVM v0.26.0"), "agree");
  assert.equal(listed("Foo 10", "Foo 1"), "unlisted");
  assert.equal(listed("Solr Operator 0.10.0", "Solr Operator v0.9.0"), "unlisted");
});

test("a longer version in the report does not count as the newer release", () => {
  const all = [{ name: "Foo 1.1.0", date: "2025-06-01" }, { name: "Foo 1.2", date: "2026-08-01" }];
  const kind = (text) => compareRelease({ date: "2026-10-21", text, stated_release: { name: "Foo 1.1.0", date: "2025-06-01" } }, { all }).kind;
  assert.equal(kind("It needs Java 11.2."), "older");
  assert.equal(kind("We plan 1.2.3."), "older");
  assert.equal(kind("We also shipped Foo v1.2."), "named");
});
