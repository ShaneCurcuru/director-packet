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

const read = (name) => readFileSync(new URL(name, import.meta.url), "utf8");

test("every --dp- property the pages use is in tokens.css", () => {
  const known = new Set(read("tokens.css").match(/--dp-[\w-]+(?=:)/g));
  const unknown = read("style.css").match(/--dp-[\w-]+/g).filter((name) => !known.has(name));
  assert.deepEqual(unknown, []);
});

test("the evidence styles use known properties, and match their labels", () => {
  const css = read("evidence/evidence.css");
  const known = new Set(read("tokens.css").match(/--dp-[\w-]+(?=:)/g));
  assert.deepEqual(css.match(/--dp-[\w-]+/g).filter((name) => !known.has(name)), []);
  const own = new Set(css.match(/--ev-[\w-]+(?=:)/g));
  assert.deepEqual(css.match(/(?<=var\()--ev-[\w-]+/g).filter((name) => !own.has(name)), []);
  for (const status of ["met", "not-met", "unknown", "person"]) assert.match(css, new RegExp(`\\.ev-label\\.${status} `));
});

test("evidence.css has the label colors of tokens.json, muted and readable", () => {
  const css = read("evidence/evidence.css");
  const { label } = JSON.parse(read("evidence/tokens.json"));
  const channels = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const luminance = (hex) => channels(hex).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
  const contrast = (a, b) => {
    const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };
  for (const status of ["met", "person", "not-met"]) {
    const hex = (part, theme) => label[status][part][theme].$value.hex;
    for (const part of ["surface", "text", "edge"]) {
      assert.ok(css.includes(`--ev-${status}-${part}: light-dark(${hex(part, "light")}, ${hex(part, "dark")});`), `${status} ${part}`);
    }
    for (const [theme, page] of [["light", "#ffffff"], ["dark", "#1f242b"]]) {
      assert.ok(contrast(hex("text", theme), hex("surface", theme)) >= 4.5, `${theme} ${status} text`);
      assert.ok(contrast(hex("edge", theme), page) >= 3, `${theme} ${status} outline`);
      const surface = channels(hex("surface", theme));
      assert.ok(Math.max(...surface) - Math.min(...surface) < 0.1, `${theme} ${status} is not muted`);
    }
  }
});
