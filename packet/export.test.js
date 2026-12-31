/*
 * Copyright 2026 Justin Mclean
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
import { RULES } from "../questions/questions.js";
import { build, fromServer, SCHEMA } from "./export.js";
import { SOURCES } from "./sources.js";

const settings = { limits: {}, changed: [], problems: [] };
const kim = { id: "foo", name: "Foo" };

test("missing data stays unknown, and says why", () => {
  const doc = build(kim, { today: "2026-12-24", lists: { status: "missing", detail: "HTTP 502" } }, settings);
  assert.deepEqual([doc.schema, doc.project, doc.name, doc.generated], [SCHEMA, "foo", "Foo", "2026-12-24"]);
  assert.deepEqual(doc.sources, { lists: { status: "missing", asOf: null, detail: "HTTP 502" } });
  assert.deepEqual(doc.questions, []);
  assert.equal(doc.evidence.length, RULES.length);
  assert.ok(doc.evidence.every((r) => r.status === "unknown"));
});

test("a question comes with its facts, label, date and sources", () => {
  const code = { status: "ok", asOf: "2026-12-20", commits: 50, committers: 2, absenceFactor: 1, source: "https://x/" };
  const doc = JSON.parse(JSON.stringify(build(kim, { today: "2026-12-24", code }, settings)));
  const [q] = doc.questions;
  assert.deepEqual([q.id, q.status, q.asOf, q.sources], ["few-hands", "not-met", "2026-12-20", ["https://x/"]]);
  assert.match(q.because, /One person/);
  assert.equal(doc.sources.code.commits, undefined);
});

test("mysteries are listed, and none is an empty list", () => {
  const odd = { what: "A release date that does not exist", text: "1.0 was released on 2026-06-31.", did: "This date is not used.", date: "2026-07-15", source: "https://x/" };
  const list = (doc) => build(kim, { today: "2026-12-24", other: { status: "ok", doc } }, settings).mysteries;
  assert.deepEqual(list({}), []);
  assert.deepEqual(list({ mysteries: [odd] }), [odd]);
  const down = build(kim, { today: "2026-12-24", lists: { status: "missing", failed: true, detail: "HTTP 502" } }, settings);
  assert.deepEqual(down.mysteries, [{ what: "Mailing list metrics: could not be read", why: "HTTP 502" }]);
});

test("the four newest reports come in full, newest first", () => {
  const meeting = (date, kind = "report") => ({ date, kind, actions: [], text: `Text of ${date}`, source: `https://x/${date}`, themes: [] });
  const doc = { decisions: [], meetings: [meeting("2026-12-16", "missing"), meeting("2026-09-16"), meeting("2026-06-17"), meeting("2026-03-18"), meeting("2025-12-17"), meeting("2025-09-17")] };
  const got = build(kim, { today: "2026-12-24", reports: { status: "ok", doc } }, settings).reports;
  assert.deepEqual(got.map((r) => r.date), ["2026-09-16", "2026-06-17", "2026-03-18", "2025-12-17"]);
  assert.deepEqual(got[0], { date: "2026-09-16", source: "https://x/2026-09-16", text: "Text of 2026-09-16" });
  assert.equal(build(kim, { today: "2026-12-24", reports: { status: "missing", detail: "x" } }, settings).reports, null);
});

test("files are asked for at the server, and nothing else is", async () => {
  const asked = [];
  const get = fromServer("http://localhost:9000/", (url) => asked.push(url.href));
  get(`${SOURCES.metrics}foo.json`);
  get(SOURCES.settings);
  assert.deepEqual(asked, ["http://localhost:9000/cache/metrics/foo.json", "http://localhost:9000/settings/my-settings.json"]);
  assert.throws(() => get("https://example.org/"), /not a file of the packet/);
});
