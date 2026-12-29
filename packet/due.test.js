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
import { dueFor, upcomingMonths, usualMeeting } from "./due.js";

test("third Wednesday", () => {
  // Dates taken from published minutes.
  for (const d of ["2026-11-18", "2026-10-21", "2026-09-16", "2026-08-19", "2026-07-15", "2026-04-15"]) {
    assert.equal(usualMeeting(d.slice(0, 7)), d);
  }
});

test("upcoming months", () => {
  assert.deepEqual(upcomingMonths("2026-12-24"), ["2027-01", "2027-02", "2027-03"]);
  assert.deepEqual(upcomingMonths("2026-12-16", 1), ["2026-12"]);
});

test("reasons", () => {
  const committees = [
    { id: "samza", reporting: 1, established: "2015-01" },
    { id: "iotdb", reporting: 3, established: "2020-09" },
    { id: "fesod", reporting: 2, established: "2026-11" },
    { id: "later", reporting: 2, established: "2010-01" },
    { id: "incubator", established: "2002-10" },
    { id: "future", reporting: 1, established: "2027-01" },
  ];
  const idx = { latest_meeting: "2026-11-18", projects: {
    samza: { last_meeting: { date: "2026-11-18", kind: "missing" } },
    later: { last_meeting: { date: "2026-11-18", kind: "missing" } },
    iotdb: { last_meeting: { date: "2026-09-16", kind: "missing" } } } };
  assert.deepEqual(dueFor("2027-01", committees, idx), [
    { id: "samza", reasons: ["quarterly", "missed"] },
    { id: "fesod", reasons: ["new"] },
    { id: "later", reasons: ["missed"] },
    { id: "incubator", reasons: ["monthly"] },
  ]);
  assert.deepEqual(dueFor("2027-03", committees, null).map((d) => d.id), ["iotdb", "incubator", "future"]);
});

test("refreshing one project keeps the missed reports of the others", () => {
  const committees = ["kafka", "samza", "tika"].map((id) => ({ id, reporting: 2, established: "2010-01" }));
  const row = (date, kind, checked) => ({ last_meeting: { date, kind }, ...(checked ? { checked } : {}) });
  const missed = (projects) => dueFor("2027-01", committees, { projects }).filter((d) => d.reasons.includes("missed")).map((d) => d.id);
  for (const before of ["2026-12-24", undefined]) { // undefined: written before rows had a date
    const samza = row("2026-11-18", "missing", before), tika = row("2026-09-16", "missing", before);
    assert.deepEqual(missed({ kafka: row("2026-11-18", "report", before), samza, tika }), ["samza"]);
    assert.deepEqual(missed({ kafka: row("2026-12-16", "report", "2027-01-05"), samza, tika }), ["samza"]);
  }
  assert.deepEqual(missed({ kafka: row("2026-12-16", "report", "2027-01-05"), samza: row("2026-11-18", "missing", "2027-01-05") }), []);
});
