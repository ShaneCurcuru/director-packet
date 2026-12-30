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
import { collected, refreshLines } from "./refresh.js";

const MAIL = "list-activity", VOTES = "release-checks";
const running = (module = MAIL, project = "samza", started = 7) => ({ running: { module, project, started }, ended: {} });
const idle = (ended = {}) => ({ running: null, ended });
const ended = (why = null, project = "samza", started = 7) => idle({ [`${MAIL}/${project}`]: { started, why } });
const settle = () => new Promise((done) => setImmediate(done));

/** The lines of samza, with the answers that serve.py gives one after the other: a state, or [HTTP status, state]. */
async function page(t, answers) {
  const asked = [], ticks = [], opened = [];
  t.mock.method(globalThis, "fetch", async (address, { method = "GET" } = {}) => {
    asked.push(`${method} ${address}`);
    const next = await answers.shift();
    if (!next) throw new TypeError("fetch failed");
    const [status, state] = Array.isArray(next) ? next : [200, next];
    return { status, ok: status < 300, json: async () => state };
  });
  const { lines, notice, look } = refreshLines("samza", { [MAIL]: "2026-12-26 14:02" },
    { pause: () => new Promise((done) => ticks.push(done)), open: (run) => opened.push(run) });
  const part = (module) => {
    const [start, reload] = all(lines[module], "button");
    return { start, reload, says: () => textOf(all(lines[module], "span")[0]) };
  };
  await settle();
  return { ...part(MAIL), lines, notice, look, part, asked, opened,
    click: async () => { part(MAIL).start.onclick(); await settle(); },
    tick: async () => { ticks.shift()(); await settle(); },
    disabled: () => Object.keys(lines).filter((module) => part(module).start.disabled) };
}

test("each line has the date and time, where known, and a button that names its data", async (t) => {
  const { lines, says, notice } = await page(t, [idle()]);
  assert.deepEqual(Object.keys(lines), [MAIL, VOTES, "roster-changes", "report-history"]);
  assert.equal(says(), "Collected 2026-12-26 14:02.");
  assert.match(textOf(lines[VOTES]), /about 5 minutes.*Refresh\s+release votes/);
  for (const line of Object.values(lines)) assert.doesNotMatch(textOf(line), /undefined|null/);
  assert.equal(notice.hidden, true);
});

test("the time is shown only when the file was written by that day's complete run", () => {
  const saved = Date.parse("2026-12-30T12:34:56Z"), doc = { checked: "2026-12-30" };
  const there = new Date(saved), two = (n) => String(n).padStart(2, "0");
  assert.equal(collected({ status: "ok", doc, saved }), `2026-12-${two(there.getDate())} ${two(there.getHours())}:${two(there.getMinutes())}`);
  assert.equal(collected({ status: "degraded", doc, saved }), "2026-12-30");
  assert.equal(collected({ status: "ok", doc: { checked: "2026-12-26" }, saved }), "2026-12-26");
  assert.equal(collected({ status: "ok", doc, saved: null }), "2026-12-30");
  assert.equal(collected({ status: "missing" }), null);
});

test("a click starts a run, follows it, and offers the new data", async (t) => {
  const { click, tick, start, reload, says, asked, notice, opened } = await page(t, [idle(), [202, running()], running(), ended()]);
  await click();
  assert.match(says(), /Refreshing since \d\d:\d\d\. You will be notified when done\./);
  assert.equal(start.hidden, true);
  await tick();
  assert.match(says(), /Refreshing/);
  assert.equal(notice.hidden, true);
  await tick();
  assert.equal(says(), "Refreshed.");
  assert.deepEqual([start.hidden, start.disabled, reload.hidden, notice.hidden], [false, false, false, false]);
  assert.match(textOf(notice), /List mail: Refreshed\. Show new data/);
  assert.deepEqual(asked, ["GET /refresh/", "POST /refresh/list-activity/samza", "GET /refresh/", "GET /refresh/"]);
  reload.onclick();
  all(notice, "button")[0].onclick();
  assert.deepEqual(opened.map((run) => [run.project, run.module]), [["samza", MAIL], ["samza", MAIL]]);
  all(notice, "button")[1].onclick();
  assert.equal(notice.hidden, true);
});

test("no other button can be pressed during a run", async (t) => {
  const { click, tick, disabled, part } = await page(t, [idle(), [202, running()], ended()]);
  assert.deepEqual(disabled(), []);
  await click();
  assert.deepEqual(disabled(), [MAIL, VOTES, "roster-changes", "report-history"]);
  assert.match(part(VOTES).start.title, /Wait until the refresh of list mail is done/);
  await tick();
  assert.deepEqual(disabled(), []);
  assert.equal(part(VOTES).start.title, "");
});

test("a run for another project is told in the notice, and its end leads there", async (t) => {
  const { look, tick, disabled, notice, says, opened } = await page(t, [idle(), running(MAIL, "kafka"), ended(null, "kafka")]);
  await look();
  await settle();
  assert.equal(disabled().length, 4);
  assert.match(textOf(notice), /Refreshing list mail for kafka/);
  await tick();
  assert.match(textOf(notice), /List mail for kafka: Refreshed\. Show new data/);
  assert.equal(says(), "Collected 2026-12-26 14:02.");
  all(notice, "button")[0].onclick();
  assert.equal(opened[0].project, "kafka");
});

test("a click that comes too late follows the run that was first", async (t) => {
  const { click, tick, disabled, notice } = await page(t, [idle(), [409, running(VOTES, "kafka")], idle()]);
  await click();
  assert.equal(disabled().length, 4);
  assert.match(textOf(notice), /release votes and files for kafka/);
  await tick();
  assert.deepEqual(disabled(), []);
  const late = await page(t, [idle(), [409, idle()]]);
  await late.click();
  assert.match(late.says(), /Try again/);
  assert.deepEqual(late.disabled(), []);
});

test("one run after the other keeps the buttons disabled", async (t) => {
  const { click, tick, disabled, says } = await page(t, [idle(), [202, running()], { ...running(VOTES, "samza", 8), ended: ended().ended }, idle()]);
  await click();
  await tick();
  assert.equal(says(), "Refreshed.");
  assert.equal(disabled().length, 4);
  await tick();
  assert.deepEqual(disabled(), []);
});

test("a failure gives the reason", async (t) => {
  const { click, tick, says, notice } = await page(t, [idle(), [202, running()], ended("no route")]);
  await click();
  await tick();
  assert.equal(says(), "Not everything could be refreshed (no route).");
  assert.match(textOf(notice), /no route/);
});

test("a page that is opened during a run follows it", async (t) => {
  const { tick, start, says } = await page(t, [running(), ended()]);
  assert.match(says(), /Refreshing/);
  assert.equal(start.hidden, true);
  await tick();
  assert.equal(says(), "Refreshed.");
});

test("a page that is opened after a failure says so, but not for another project", async (t) => {
  assert.equal((await page(t, [ended("no route")])).says(), "Collected 2026-12-26 14:02. The last refresh was not complete (no route).");
  assert.equal((await page(t, [ended("no route", "kafka")])).says(), "Collected 2026-12-26 14:02.");
});

test("a server that stopped, or refuses, is told apart from a failed run", async (t) => {
  const { click, says, disabled } = await page(t, []);
  assert.equal(says(), "Collected 2026-12-26 14:02.");
  await click();
  assert.match(says(), /does not answer/);
  assert.deepEqual(disabled(), []);
  const refused = await page(t, [idle(), [403, null]]);
  await refused.click();
  assert.match(refused.says(), /HTTP 403/);
});

test("a run that the server lost is not called complete", async (t) => {
  for (const answer of [idle(), ended(null, "samza", 6)]) {
    const { says, tick } = await page(t, [running(), answer]);
    await tick();
    assert.match(says(), /not known/);
  }
});

test("the buttons come back when the server is gone in the middle of a run", async (t) => {
  const { start, says, tick, disabled } = await page(t, [running()]);
  await tick();
  assert.match(says(), /does not answer/);
  assert.equal(start.hidden, false);
  assert.deepEqual(disabled(), []);
});

test("a slow first answer does not replace what a click brought", async (t) => {
  let first;
  const { click, says } = await page(t, [new Promise((done) => { first = done; }), [202, running()]]);
  await click();
  first(ended("no route"));
  await settle();
  assert.match(says(), /Refreshing since/);
});
