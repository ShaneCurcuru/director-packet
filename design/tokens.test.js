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
import { css, designDoc, flatten, readTokens } from "./build.js";

const tokens = readTokens();
const values = new Map(flatten(tokens).map((t) => [t.path, t.value]));

test("both themes have the same roles", () => {
  const roles = (theme) => [...values.keys()].filter((p) => p.startsWith(`colors.${theme}.`)).map((p) => p.split(".").slice(2).join("."));
  assert.deepEqual(roles("light"), roles("dark"));
});

test("DESIGN.md repeats the current values", () => {
  const doc = readFileSync(new URL("DESIGN.md", import.meta.url), "utf8");
  assert.equal(doc, designDoc(tokens, doc), "run: node design/build.js packet/tokens.css");
});

test("a dark value reaches the CSS", () => {
  assert.match(css(tokens), /--dp-source-link: light-dark\(#7c297d, #d9a0da\);/);
});

const luminance = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a, b) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

test("contrast meets WCAG AA", () => {
  const surfaces = ["surface.page", "surface.card", "surface.inset"];
  const pairs = [
    ...["text.default", "text.muted", "primary", "link", "source-link"].flatMap((f) => surfaces.map((s) => [f, s, 4.5])),
    ...["ok", "partial", "missing"].map((s) => [`source.${s}-text`, `source.${s}-surface`, 4.5]),
    ["masthead.text", "masthead.surface", 4.5],
    ...["focus", "border.control"].flatMap((f) => surfaces.map((s) => [f, s, 3])),
    ["masthead.rule", "masthead.surface", 3],
  ];
  for (const theme of ["light", "dark"]) {
    for (const [front, back, least] of pairs) {
      const got = contrast(values.get(`colors.${theme}.${front}`).hex, values.get(`colors.${theme}.${back}`).hex);
      assert.ok(got >= least, `${theme}: ${front} on ${back} is ${got.toFixed(2)}, needs ${least}`);
    }
  }
});
