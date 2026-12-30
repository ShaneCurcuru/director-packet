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
import { all, textOf } from "./fake-page.js";
import { mysteries, mysteriesCard } from "./mysteries.js";
import { loadEvidence } from "./sources.js";

const odd = (date, more) => ({ what: "A release date that does not exist", text: "1.0 was released on 2026-06-31.", did: "This date is not used.", date, source: `https://www.apache.org/x/board_minutes_${date.replaceAll("-", "_")}.html`, ...more });
const source = (...list) => ({ status: "ok", doc: { mysteries: list } });

test("no card when there is nothing odd", () => {
  assert.equal(mysteriesCard({ today: "2026-12-24", reports: source(), people: { status: "ok", doc: {} }, code: { status: "missing", detail: "x" } }), null);
});

test("entries of all sources are together, newest first, with the words and their source", () => {
  const card = mysteriesCard({ today: "2026-12-24", reports: source(odd("2026-07-15")), website: source(odd("2026-10-21", { text: "<b>2.0</b>" })) });
  const entries = all(card, "li").filter((li) => li.children.some((c) => c.tag === "strong"));
  assert.equal(entries.length, 2);
  assert.match(textOf(card), /Parsing Mysteries.*not findings about the project/);
  assert.match(textOf(entries[0]), /"<b>2\.0<\/b>".*not used.*Minutes 2026-10-21/);
  assert.match(textOf(entries[1]), /does not exist.*2026-06-31.*Minutes 2026-07-15/);
});

test("an entry needs only its first part", () => {
  const text = textOf(mysteriesCard({ website: source({ what: "Something odd" }) }));
  assert.match(text, /Something odd/);
  assert.doesNotMatch(text, /undefined|null/);
});

test("a source that failed or is incomplete is named, with the reason", () => {
  const list = mysteries({
    today: "2026-12-24", website: { status: "ok", doc: {} },
    roster: { status: "missing", failed: true, detail: "HTTP 502" },
    activity: { status: "missing", detail: "list mail has not been collected for this project" },
    reviews: { status: "degraded", doc: { detail: "read 5 of 9 merged pull requests." } },
    code: { status: "degraded" }, // no reason, so nothing to tell: the top of the page shows it
    other: { status: "missing", failed: true, detail: "x" },
    reports: source(odd("2026-07-15")),
  });
  assert.deepEqual(list.map((m) => [m.what, m.why]), [
    ["A release date that does not exist", undefined],
    ["PMC roster: could not be read", "HTTP 502"],
    ["Code reviews: incomplete", "read 5 of 9 merged pull requests"],
  ]);
  assert.match(textOf(mysteriesCard({ reviews: { status: "degraded", doc: { detail: "read 5 of 9" } } })), /Code reviews: incomplete\. +read 5 of 9\./);
});

/** What the section says when each address that fits a pattern gives this answer: a document, or an HTTP status. */
async function heard(t, answers, load = loadEvidence) {
  t.mock.method(globalThis, "fetch", async (url) => {
    const [, answer = 404, why = ""] = answers.find(([pattern]) => pattern.test(url)) ?? [];
    const status = typeof answer === "number" ? answer : 200;
    return { ok: status === 200, status, statusText: "", headers: new Headers({ "x-director-packet": "1", "x-not-refreshed": why }), json: async () => answer };
  });
  return mysteries(await load("foo", "2026-12-24")).map((m) => `${m.what}. ${m.why}`);
}
const shared = [/_cache\/(committees|releases)/, { foo: {}, find: () => ({ id: "foo", roster: { kim: { name: "Kim", date: "2020-01-01" } } }) }];

test("data that was never collected, or that a project does not have, is not a failure", async (t) => {
  assert.deepEqual(await heard(t, [shared, [/metrics\/foo\.json/, { source_status: { status: "n/a" } }],
    [/code-reviews/, { schema: 1, status: "missing", detail: "no GitHub repositories in the metrics" }]]), []);
});

test("a source that answers with an error, or marks its data as incomplete, is named", async (t) => {
  assert.deepEqual(await heard(t, [shared, [/foo_git/, 503], [/list-activity/, 500], [/metrics\/foo\.json/, { source_status: { status: "degraded" } }],
    [/site-links/, { schema: 1, status: "missing", detail: "Whimsy could not read the site", failed: true }]]), [
    "Mailing list metrics: incomplete. comdev-metrics marks it as degraded",
    "Code metrics: could not be read. HTTP 503",
    "List mail: could not be read. HTTP 500",
    "Website links: could not be read. Whimsy could not read the site",
  ]);
});

test("an old copy of the metrics is named, because no new one could be downloaded", async (t) => {
  const old = (pattern, doc) => [pattern, doc, "no route"];
  const { loadEvidence: load } = await import("./sources.js?again"); // sources.js reads the shared files only once
  assert.deepEqual(await heard(t, [old(...shared), old(/foo_git/, { source_status: { status: "degraded" } }),
    old(/metrics\/foo\.json/, { source_status: { status: "n/a" } })], load), [
    "PMC roster: incomplete. the newest copy could not be downloaded (no route)",
    "Release catalog: incomplete. the newest copy could not be downloaded (no route)",
    "Mailing list metrics: incomplete. the newest copy could not be downloaded (no route)",
    "Code metrics: incomplete. comdev-metrics marks it as degraded; the newest copy could not be downloaded (no route)",
  ]);
});

test("an old copy without data on the project stays missing", async (t) => {
  assert.deepEqual(await heard(t, [shared, [/foo_git/, { source_status: { status: "n/a" } }, "no route"], [/metrics\/foo\.json/, { source_status: { status: "ok" } }]]), []);
});
