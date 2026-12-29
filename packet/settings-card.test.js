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
import { LIMITS } from "../questions/questions.js";
import { readSettings } from "../settings/settings.js";
import { all, textOf } from "./fake-page.js";
import { limitsCard, settingsNotes } from "./settings-card.js";

const settings = (limits) => readSettings({ limits }, LIMITS);

test("the list shows every limit, with its default and the value in use", () => {
  const card = limitsCard(settings({ yearsSameChair: 8 }));
  const rows = all(card, "tr").map(textOf);
  assert.equal(rows.length, Object.keys(LIMITS).length + 1);
  assert.match(rows.find((r) => r.includes("yearsSameChair")), /same chair.*8 \(yours\).* 5 +1 to 20/);
  assert.match(rows.find((r) => r.includes("yearsWithoutPmc")), / 3 +3 +1 to 20/);
});

test("a project page says when your own limits are in use, and names them", () => {
  assert.deepEqual(settingsNotes(settings({})), []);
  assert.match(settingsNotes(settings({ yearsSameChair: 8 })).map(textOf).join(), /your own limit.*yearsSameChair 8/i);
});

test("a problem in the settings file is shown in words", () => {
  const text = settingsNotes(settings({ yearsSameChair: "8" })).map(textOf).join();
  assert.match(text, /yearsSameChair must be a whole number/);
});

test("the pages use the settings, never the defaults alone", () => {
  const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");
  for (const page of ["project.js", "scanning.js"]) {
    assert.match(read(page), /loadSettings\(\)/, page);
    assert.doesNotMatch(read(page), /\bask\(e\)|, rule\.expects|\(THRESHOLDS\)/, page);
  }
});
