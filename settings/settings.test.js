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
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { LIMITS } from "../questions/questions.js";
import { loadSettings, readSettings } from "./settings.js";

const limits = {
  years: { value: 5, min: 1, max: 20, means: "years" },
  share: { value: 0.5, min: 0, max: 1, part: true, means: "a share" },
};
const answer = (body, status = 200) => async () => ({ ok: status === 200, status, json: async () => JSON.parse(body) });

test("your own number replaces the default, and the rest stay", () => {
  assert.deepEqual(readSettings({ limits: { years: 8 } }, limits), { limits: { years: 8, share: 0.5 }, changed: ["years"], problems: [] });
});

test("a number equal to the default is not a change", () => {
  assert.deepEqual(readSettings({ limits: { years: 5 } }, limits).changed, []);
});

test("a value that cannot be used is reported, and the default is used", () => {
  for (const bad of ["8", 0, 21, 2.5, null, true, [8]]) {
    const got = readSettings({ limits: { years: bad, share: 0.7 } }, limits);
    assert.deepEqual(got.limits, { years: 5, share: 0.7 }, JSON.stringify(bad));
    assert.equal(got.problems.length, 1);
    assert.match(got.problems[0], /years.*whole number from 1 to 20.*default, 5/);
  }
  assert.match(readSettings({ limits: { share: 50 } }, limits).problems[0], /share.*number from 0 to 1/);
});

test("an unknown name is reported, so a typing mistake does not go unseen", () => {
  assert.match(readSettings({ limits: { yaers: 8 } }, limits).problems[0], /"yaers"/);
  assert.match(readSettings({ limits: { toString: 8 } }, limits).problems[0], /"toString"/);
  assert.match(readSettings({ limit: { years: 8 } }, limits).problems[0], /"limit"/);
});

test("a file of the wrong shape changes nothing and says so", () => {
  for (const doc of [null, [], 5, "x", { limits: [] }, { limits: null }]) {
    const got = readSettings(doc, limits);
    assert.deepEqual(got.limits, { years: 5, share: 0.5 }, JSON.stringify(doc));
    assert.equal(got.problems.length, 1, JSON.stringify(doc));
  }
});

test("without a settings file the defaults apply, and that is not a problem", async () => {
  assert.deepEqual(await loadSettings("x", limits, answer("", 404)), { limits: { years: 5, share: 0.5 }, changed: [], problems: [] });
});

test("a settings file that cannot be read is a problem, never silence", async () => {
  for (const get of [answer("{ limits"), answer("", 500), async () => { throw new Error("offline"); }]) {
    const got = await loadSettings("x", limits, get);
    assert.deepEqual(got.limits, { years: 5, share: 0.5 });
    assert.equal(got.problems.length, 1);
    assert.match(got.problems[0], /my-settings\.json/);
  }
});

test("the browser is told not to keep an old copy", async () => {
  let asked;
  await loadSettings("x", limits, async (url, options) => { asked = options; return { ok: false, status: 404 }; });
  assert.equal(asked.cache, "no-store");
});

test("the example can be used as it is, and your own file is not in the packet", () => {
  const doc = JSON.parse(readFileSync(new URL("example-settings.json", import.meta.url), "utf8"));
  const got = readSettings(doc, LIMITS);
  assert.deepEqual(got.problems, []);
  assert.deepEqual(got.changed, ["yearsSameChair"]);
  assert.ok(existsSync(new URL("README.md", import.meta.url)));
  assert.match(readFileSync(new URL("../.gitignore", import.meta.url), "utf8"), /^settings\/my-settings\.json$/m);
});

test("the place of the cache is a known setting, for the Python side", () => {
  assert.deepEqual(readSettings({ cacheDir: "~/asf-cache" }, LIMITS).problems, []);
});
