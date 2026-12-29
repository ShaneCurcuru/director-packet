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
import { RULES } from "../questions/questions.js";
import { codeHref, codeParts, isCodeFile, linesOf } from "./code.js";

const root = new URL("../", import.meta.url);
const read = (file) => readFileSync(new URL(file, root), "utf8");
const cut = (text, [from, to]) => text.split("\n").slice(from - 1, to);

test("finds one rule in questions.js, from its first brace to its last", () => {
  const text = 'const RULES = [\n  {\n    id: "a", x: 1,\n    check() {\n      return { y: 1 };\n    },\n  },\n  {\n    id: "b",\n  },\n];';
  assert.deepEqual(linesOf(text, { rule: "a" }), [2, 7]);
  assert.deepEqual(linesOf(text, { rule: "b" }), [8, 10]);
  assert.equal(linesOf(text, { rule: "c" }), null);
});

test("finds a function in JavaScript and in Python", () => {
  const js = "export const one = (a) => ({\n  a,\n});\n\nexport function two(b) {\n  return b;\n}\n";
  assert.deepEqual(linesOf(js, { name: "one" }), [1, 3]);
  assert.deepEqual(linesOf(js, { name: "two" }), [5, 7]);
  const py = "def one(a: str,\n        b: int) -> int:\n    x = 1\n\n    return x\n\n\n# --- Next ---\n\ndef one_more():\n    pass\n";
  assert.deepEqual(linesOf(py, { name: "one" }), [1, 5]);
  assert.equal(linesOf(py, { name: "gone" }), null);
});

test("every check links to its own code, and every link leads to something", () => {
  for (const rule of RULES) {
    const parts = codeParts(rule);
    assert.ok(parts.length >= 2, `${rule.id} needs its rule and the code that reads its data`);
    assert.deepEqual(parts[0], { file: "questions/questions.js", rule: rule.id });
    for (const p of parts) {
      assert.ok(isCodeFile(p.file), p.file);
      assert.ok(existsSync(new URL(p.file, root)), `${rule.id}: no file ${p.file}`);
      if (p.rule || p.name) assert.ok(linesOf(read(p.file), p), `${rule.id}: ${p.rule ?? p.name} is not in ${p.file}`);
    }
    const own = cut(read(parts[0].file), linesOf(read(parts[0].file), parts[0])).join("\n");
    assert.equal(own.match(/^    id: "/gm).length, 1, `${rule.id}: the range covers one rule`);
    assert.match(own, /check\(/);
  }
});

test("addresses work from the local server now, and from a repository later", () => {
  assert.equal(codeHref("questions/questions.js", [3, 9], null), "code.html?file=questions%2Fquestions.js#L3-L9");
  assert.equal(codeHref("report-history/RULES.md", null, null), "code.html?file=report-history%2FRULES.md");
  assert.equal(codeHref("questions/questions.js", [3, 9], "https://github.com/apache/x/blob/main/"),
    "https://github.com/apache/x/blob/main/questions/questions.js#L3-L9");
});

test("the code page opens only source files inside this folder", () => {
  for (const ok of ["questions/questions.js", "list-activity/topics.toml", "report-history/RULES.md"]) assert.ok(isCodeFile(ok), ok);
  for (const no of ["", "../secret.js", "a/../../b.js", "/etc/x.py", "https://x.org/a.js", "//x.org/a.js", "data/x.json", "a\\b.js", "a/%2e%2e/b.js"]) assert.ok(!isCodeFile(no), no);
});
