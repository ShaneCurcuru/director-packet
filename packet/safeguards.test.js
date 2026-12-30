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
import { globSync, readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { all, textOf } from "./fake-page.js";
import { card, el, fill } from "./view.js";

const top = fileURLToPath(new URL("..", import.meta.url));

test("text from data stays text", () => {
  const text = '<img src="x" onerror="alert(1)">';
  assert.deepEqual(el("p", {}, text).children, [text]);
  assert.deepEqual(fill(el("p"), text).children, [text]);
  const shown = card(text, el("p", {}, text));
  assert.equal(textOf(shown), `${text} ${text}`);
  assert.deepEqual(all(shown, "img"), []);
});

test("no page uses a way to turn text into HTML or code", () => {
  const files = globSync("{packet,questions,settings,design}/**/*.{js,html}", { cwd: top }).filter((f) => !f.endsWith(".test.js"));
  assert.ok(files.length > 20, `only ${files.length} files found`);
  const risky = /innerHTML|outerHTML|insertAdjacentHTML|createContextualFragment|parseFromString|setHTML|srcdoc|document\.write|\beval\(|\bFunction\(|setAttribute\(["']on/;
  assert.deepEqual(files.filter((f) => risky.test(readFileSync(`${top}/${f}`, "utf8"))), []);
});
