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
import test from "node:test";
import { all, textOf } from "./fake-page.js";
import { projectHeader, SOURCE_NAMES, sourceList } from "./header.js";
import { RULES } from "../questions/questions.js";

test("every kind of evidence that a check needs has a name", () => {
  for (const key of RULES.flatMap((r) => r.needs.flat())) assert.ok(SOURCE_NAMES[key], key);
});

test("a source is a question mark until it is read, then a check mark, a question mark or an X", () => {
  const { node, set } = sourceList();
  const icons = () => all(node, "li").map((li) => textOf(li.children[0]));
  assert.deepEqual([...new Set(icons())], ["?"]);
  set("reports", { status: "ok", asOf: "2026-11-18" });
  set("roster", { status: "degraded" });
  set("releases", { status: "missing", detail: "HTTP 404" });
  set("lists", { status: "a new word" });
  assert.deepEqual(icons().slice(0, 5), ["✓", "?", "✗", "?", "?"]);
  const [minutes, roster, releases] = all(node, "li");
  assert.match(textOf(minutes), /Minutes : read/);
  assert.match(minutes.title, /^Published minutes: read, as of 2026-11-18$/);
  assert.match(roster.title, /^PMC roster: incomplete$/);
  assert.match(releases.title, /not read \(HTTP 404\)/);
});

test("the header has the name, then the description with four links, then the sources", () => {
  const header = projectHeader({ id: "foo", name: "Foo", shortdesc: "Does foo.", homepage: "http://foo.apache.org/" }, sourceList(), "https://x.org/Foo.html");
  assert.deepEqual(header.children.map((c) => c.tag), ["h1", "div", "ul"]);
  assert.deepEqual(all(header, "a").map((a) => [textOf(a), a.href]), [
    ["Website", "https://foo.apache.org/"],
    ["Roster", "https://projects.apache.org/committee.html?foo"],
    ["Metrics", "https://projects.apache.org/metrics/project.html?id=foo"],
    ["Minutes", "https://x.org/Foo.html"]]);
});
