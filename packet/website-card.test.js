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
import { all, textOf } from "./fake-page.js";
import { mailCard, websiteCard } from "./cards.js";
import { link, part, siteName, sourceLinks } from "./view.js";

const row = (label, state, href = null, required = true) => ({ id: label, label, required, state, href, expected: "https://www.apache.org/x" });
const evidence = (links, status = "ok", detail = null) => ({ website: { status, doc: { status, detail, checked: "2026-12-26", source: "https://whimsy.example/foo", site: "https://foo.apache.org/", policy: "https://policy.example/", links } } });

test("the card shows the date of the scan and one row for each link", () => {
  const card = websiteCard(evidence([row("License", "found", "https://www.apache.org/licenses/"), row("Privacy", "not_found"), row("Security", "other", "https://x.org/s"), row("Thanks", "unknown")]));
  const text = textOf(card);
  assert.match(text, /2026-12-26/);
  assert.equal(all(card, "tr").length, 5);
  for (const words of [/Found/, /Not found/, /Goes elsewhere/, /Could not be checked/]) assert.match(text, words);
});

test("required and recommended links are told apart", () => {
  assert.match(textOf(websiteCard(evidence([row("Events", "not_found", null, false)]))), /Recommended/);
});

test("a site that was not scanned says so and claims no missing link", () => {
  const text = textOf(websiteCard({ website: { status: "missing", detail: "Whimsy could not read the site" } }));
  assert.match(text, /Not available: Whimsy could not read the site/);
  assert.doesNotMatch(text, /Not found/);
});

test("the reason is shown when some links could not be checked", () => {
  assert.match(textOf(websiteCard(evidence([row("License", "unknown")], "degraded", "A script builds this homepage."))), /A script builds this homepage\./);
});

test("an address that is not well formed is shown as text, and the card still shows", () => {
  const bad = "https://www.apache.org:foo/";
  const card = websiteCard(evidence([row("License", "other", bad), row("Privacy", "found")]));
  assert.match(textOf(card), /Goes elsewhere.*www\.apache\.org:foo/);
  assert.equal(all(card, "tr").length, 3);
  assert.equal(link("x", bad).nodeType, 3);
  assert.equal(siteName("https://foo.apache.org/a"), "foo.apache.org");
  assert.match(textOf(sourceLinks([bad])), /www\.apache\.org:foo/);
});

test("only https addresses become links", () => {
  assert.equal(link("x", "https://foo.apache.org/").href, "https://foo.apache.org/");
  for (const href of ["javascript:alert(1)", "http://x.org/", "data:text/html,x", " https://x.org/", null, undefined]) assert.equal(link("x", href).nodeType, 3, href);
});

test("a part that fails says so in its own place", (t) => {
  t.mock.method(console, "error", () => {});
  const text = textOf(part("Mail", () => { throw new Error("no such thing"); }));
  assert.match(text, /Mail.*could not be shown \(no such thing\)/);
  assert.equal(part("Mail", () => "fine"), "fine");
});

test("mail that was not collected is not shown as zero", () => {
  const doc = { checked: "2026-12-26", by_month: { "2026-11": { total: 7, people: 7, automated: 0, tools: {} } }, last_person: null, pmc_seen: null, lists: [] };
  const show = (today) => textOf(mailCard({ activity: { status: "ok", doc } }, today));
  assert.doesNotMatch(show("2026-12-29"), /Not collected/);
  assert.match(show("2027-04-10"), /Not collected.*collected on 2026-12-26/);
});
