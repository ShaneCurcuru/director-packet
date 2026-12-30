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
import { mailCard } from "./cards.js";
import { all, textOf } from "./fake-page.js";
import { peopleCard } from "./people-card.js";
import { releaseCard } from "./release-card.js";
import { housekeeping, LATEST_REPORT, questionsHeading, reportsCard, seeReport } from "./sections.js";
import { el } from "./view.js";

const meeting = (date, more) => ({ date, kind: "report", actions: [], source: `https://x.org/${date}`, reporter: "Kim", text: `Text of ${date}`, ...more });
const evidence = (meetings) => ({ reports: { status: "ok", doc: { checked: "2026-12-24", covers: { to: "2026-11-18" }, meetings } } });
const three = evidence([{ date: "2026-11-18", kind: "missing", actions: [], source: "https://x.org/m" }, meeting("2026-10-21"), meeting("2026-07-15")]);

test("the heading of the questions always links to the scanning questions page", () => {
  const heading = questionsHeading();
  const [a] = all(heading, "a");
  assert.equal(textOf(a), "scanning questions");
  assert.equal(a.href, "scanning.html");
  assert.match(textOf(heading), /Questions you might ask/);
});

test("the whole reports section is one closed disclosure", () => {
  const card = reportsCard(three);
  assert.deepEqual(card.children.map((c) => [c.tag, c.open]), [["details", false]]);
  assert.match(textOf(card.children[0].children[0]), /Reports to the Board/);
});

test("inside, the current report comes first, closed, and then the table", () => {
  const [, first, ...rest] = reportsCard(three).children[0].children;
  assert.equal(first.tag, "details");
  assert.equal(first.open, false);
  assert.equal(first.id, LATEST_REPORT);
  assert.match(textOf(first), /2026-10-21/);
  assert.match(textOf(first), /Text of 2026-10-21/);
  assert.doesNotMatch(textOf(first), /Text of 2026-07-15/);
  const table = rest.find((n) => all(n, "table").length);
  assert.equal(all(table, "tr").length, 4);
});

test("a project with no published report, and one with no data, both say so", () => {
  const none = reportsCard(evidence([{ date: "2026-11-18", kind: "missing", actions: [], source: null }]));
  assert.match(textOf(none), /No published report/);
  assert.match(textOf(reportsCard({ reports: { status: "missing", detail: "HTTP 404" } })), /Not available: HTTP 404/);
});

test("'See the report' opens the newest report at the lines about its topic", () => {
  const report = meeting("2026-10-21", { text: "Intro.\n\nFoo 1 was released.\n\ndev@ is quiet." });
  const card = reportsCard(evidence([report]));
  const section = card.children[0], [, box] = section.children;
  const find = (n, id) => (n.id === id ? n : (n.children ?? []).map((c) => find(c, id)).find(Boolean) ?? null);
  box.parentElement = section;
  const went = [];
  document.getElementById = (id) => {
    const node = find(card, id);
    return node && Object.assign(node, { scrollIntoView: () => went.push(textOf(node)), focus() {} });
  };
  const click = (topic) => {
    const [a] = all({ children: [seeReport(report, topic)] }, "a");
    a.onclick({ preventDefault() {} });
    return a;
  };
  for (const [topic, words] of [["releases", "Foo 1 was released.\n"], ["lists", "dev@ is quiet."], ["releases", "Foo 1 was released.\n"]]) {
    section.open = box.open = false;
    assert.equal(textOf(click(topic)), "See the report");
    assert.deepEqual([section.open, box.open, went.pop()], [true, true, words]);
    assert.equal(all(box, "mark").length, 1);
  }
  // Nothing about it: the page says so, and opens the report at its start, with nothing marked.
  assert.match(textOf(seeReport(report, "reviews")), /Nothing found about this/);
  click("reviews");
  assert.equal(all(box, "mark").length, 0);
  assert.match(went.pop(), /Most current report/);
});

test("housekeeping has a heading of its own, and only when there is some", () => {
  assert.deepEqual(housekeeping([]), []);
  const [heading, , card] = housekeeping(["a card"]);
  assert.equal(textOf(heading), "Housekeeping");
  assert.equal(card, "a card");
});

test("a card that can be refreshed shows its line, also when it has no data", () => {
  const line = el("p", {}, "Refresh me");
  const gone = { status: "missing", detail: "HTTP 404" };
  const e = { reports: gone, activity: gone, releaseChecks: gone };
  for (const card of [reportsCard(e, line), reportsCard(three, line), mailCard(e, "2026-12-30", line), releaseCard(e, "2026-12-30", line), peopleCard(gone, "2026-12-30", line)]) {
    assert.match(textOf(card), /Refresh me/);
  }
});
