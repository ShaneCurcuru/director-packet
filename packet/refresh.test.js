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
import { refreshLines } from "./refresh.js";

const MAIL = "list-activity";
const running = (module = MAIL, project = "samza") => ({ running: { module, project, started: 7 }, ended: {} });
const idle = (ended = {}) => ({ running: null, ended });
const ended = (why = null, project = "samza", started = 7) => idle({ [`${MAIL}/${project}`]: { started, why } });
const settle = () => new Promise((done) => setImmediate(done));

/** Lines for samza, with the answers that serve.py gives one after the other: a state, or [HTTP status, state]. */
function lines(t, answers) {
  const asked = [], ticks = [];
  t.mock.method(globalThis, "fetch", async (address, { method = "GET" } = {}) => {
    asked.push(`${method} ${address}`);
    const next = answers.shift();
    if (!next) throw new TypeError("fetch failed");
    const [status, state] = Array.isArray(next) ? next : [200, next];
    return { status, ok: status < 300, json: async () => state };
  });
  const got = refreshLines("samza", { [MAIL]: "2026-12-26" }, () => new Promise((done) => ticks.push(done)));
  const [button, reload] = all(got[MAIL], "button");
  return { got, asked, button, reload, says: () => textOf(all(got[MAIL], "span")[0]), tick: async () => { ticks.shift()(); await settle(); } };
}

test("each line has the date, where known, and a button that names its data", async (t) => {
  const { got, says } = lines(t, [idle()]);
  await settle();
  assert.deepEqual(Object.keys(got), ["list-activity", "release-checks", "roster-changes", "report-history"]);
  assert.equal(says(), "Collected 2026-12-26.");
  assert.match(textOf(got["release-checks"]), /about 5 minutes.*Refresh\s+release votes/);
  for (const line of Object.values(got)) assert.doesNotMatch(textOf(line), /undefined|null/);
});

test("a click starts a run, follows it, and offers the new data", async (t) => {
  const { button, reload, says, asked, tick } = lines(t, [idle(), [202, running()], running(), ended()]);
  await settle();
  button.onclick();
  await settle();
  assert.match(says(), /Refreshing since \d\d:\d\d/);
  assert.equal(button.hidden, true);
  await tick();
  assert.match(says(), /Refreshing/);
  await tick();
  assert.equal(says(), "Refreshed.");
  assert.deepEqual([button.hidden, button.disabled, reload.hidden], [false, false, false]);
  assert.deepEqual(asked, ["GET /refresh/", "POST /refresh/list-activity/samza", "GET /refresh/", "GET /refresh/"]);
});

test("a failure gives the reason", async (t) => {
  const { button, says, tick } = lines(t, [idle(), [202, running()], ended("no route")]);
  await settle();
  button.onclick();
  await settle();
  await tick();
  assert.equal(says(), "Not everything could be refreshed (no route).");
});

test("another run is named, and not followed", async (t) => {
  const { button, reload, says } = lines(t, [idle(), [409, running("release-checks", "kafka")]]);
  await settle();
  await button.onclick();
  assert.match(says(), /one refresh.*release votes and files, for kafka/);
  assert.deepEqual([button.disabled, reload.hidden], [false, true]);
});

test("a page that is opened during a run follows it", async (t) => {
  const { button, says, tick } = lines(t, [running(), ended()]);
  await settle();
  assert.match(says(), /Refreshing/);
  assert.equal(button.hidden, true);
  await tick();
  assert.equal(says(), "Refreshed.");
});

test("a page that is opened after a failure says so, but not for another project", async (t) => {
  const { says } = lines(t, [ended("no route")]);
  await settle();
  assert.equal(says(), "Collected 2026-12-26. The last refresh was not complete (no route).");
  const other = lines(t, [ended("no route", "kafka")]);
  await settle();
  assert.equal(other.says(), "Collected 2026-12-26.");
});

test("a server that stopped, or refuses, is told apart from a failed run", async (t) => {
  const { button, says } = lines(t, []);
  await settle();
  assert.equal(says(), "Collected 2026-12-26.");
  await button.onclick();
  assert.match(says(), /does not answer/);
  assert.equal(button.disabled, false);
  const refused = lines(t, [idle(), [403, null]]);
  await settle();
  await refused.button.onclick();
  assert.match(refused.says(), /HTTP 403/);
});

test("a run that the server lost is not called complete", async (t) => {
  for (const answer of [idle(), ended(null, "samza", 6)]) {
    const { says, tick } = lines(t, [running(), answer]);
    await settle();
    await tick();
    assert.match(says(), /not known/);
  }
});

test("the button comes back when the server is gone in the middle of a run", async (t) => {
  const { button, says, tick } = lines(t, [running()]);
  await settle();
  await tick();
  assert.match(says(), /does not answer/);
  assert.equal(button.hidden, false);
});

test("a slow first answer does not replace what a click brought", async (t) => {
  let first;
  const answers = [new Promise((done) => { first = done; }), { status: 202, ok: true, json: async () => running() }];
  t.mock.method(globalThis, "fetch", async () => answers.shift());
  const line = refreshLines("samza", {}, () => new Promise(() => {}))[MAIL];
  all(line, "button")[0].onclick();
  await settle();
  first({ status: 200, ok: true, json: async () => ended("no route") });
  await settle();
  assert.match(textOf(line), /Refreshing since/);
});
