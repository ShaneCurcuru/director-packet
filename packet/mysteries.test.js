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
import { mysteriesCard } from "./mysteries.js";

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
