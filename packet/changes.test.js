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

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { happened, said } from "./changes.js";

const report = (date, more = {}) => ({ date, kind: "report", source: `r/${date}`, state: { words: "Ongoing" }, ...more });
const doc = (...meetings) => ({ meetings, changes: { sentences: ["New."], of: 3 } });

test("only what differs between the two newest reports", () => {
  const got = said(doc({ date: "2026-11-18", kind: "missing" },
    report("2026-10-21", { state: { words: "Dormant" }, board_issue: { raised: true, words: "Help" }, stated_release: { name: "2.0", date: "2026-09-01" } }),
    report("2026-07-15", { stated_release: { name: "1.0", date: "2026-06-01" } }), report("2026-04-15")));
  assert.deepEqual([got.from, got.to], ["2026-07-15", "2026-10-21"]);
  assert.deepEqual(got.facts, ["Project state: \"Dormant\". It was \"Ongoing\".", "Raised for the Board: \"Help\"", "Release named: 2.0, 2026-09-01."]);
});

test("nothing differs", () => assert.deepEqual(said(doc(report("2026-10-21"), report("2026-07-15"))).facts, []));
test("one report is not enough", () => assert.equal(said(doc(report("2026-10-21"))), null));

test("records after the report, and missing sources stay missing", () => {
  const roster = { status: "ok", recent: [{ name: "Kim", date: "2026-11-01" }, { name: "Bo", date: "2026-10-21" }] };
  const got = happened("2026-10-21", { roster, releases: { status: "missing" } });
  assert.deepEqual(got.joined.map((p) => p.name), ["Kim"]);
  assert.equal(got.releases, null);
});

test("evidence.css holds the values in its tokens.json", () => {
  const read = (f) => readFileSync(new URL(`./evidence/${f}`, import.meta.url), "utf8");
  const css = read("evidence.css"), t = JSON.parse(read("tokens.json"));
  const dim = ({ $value: { value, unit } }) => `${String(value).replace(/^0\./, ".")}${unit}`;
  for (const k of ["text", "edge", "note"]) {
    assert.match(css, new RegExp(`--ev-${k}: .*light-dark\\(${t[k].light.$value.hex}, ${t[k].dark.$value.hex}\\)`), k);
  }
  for (const k of ["font-size", "gap", "label-radius", "note-width"]) assert.ok(css.includes(`--ev-${k}: ${dim(t[k])};`), k);
  for (const [k, v] of Object.entries(t.line)) if (!k.startsWith("$")) assert.ok(css.includes(`--ev-line-${k}: ${v.$value};`), k);
});
