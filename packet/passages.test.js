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
import { cut, PASSAGE_TOPICS, passages } from "./passages.js";

const REPORT = `## Description:
Software for releases of code by mailing list.

## Membership Data:
There are 3 committers. A release is a commit.

## Project Activity:
Foo 1.2 was released on 2026-10-01.
It has two fixes.

- We merged 14 pull requests.
- Nothing else.

## Community Health:
dev@ had 40 emails,
as many as before.

Reviewers are hard to find for patches.
`;
const said = (text, topic) => {
  const lines = text.split("\n");
  return passages(text, topic).map(({ from, to }) => lines.slice(from, to).join("\n"));
};

test("each topic finds its own lines, and not the parts that are the same in every report", () => {
  assert.deepEqual(said(REPORT, "releases"), ["Foo 1.2 was released on 2026-10-01.\nIt has two fixes."]);
  assert.deepEqual(said(REPORT, "code"), ["- We merged 14 pull requests."]);
  assert.deepEqual(said(REPORT, "lists"), ["dev@ had 40 emails,\nas many as before."]);
  assert.deepEqual(said(REPORT, "reviews"), ["Reviewers are hard to find for patches."]);
});

test("a heading for the topic wins, with the smaller headings below it", () => {
  const text = "## Activity\nWe plan a release.\n## Releases\n### Foo\n1.2\n### Bar\n2.0\n## Other\nNo release.";
  assert.deepEqual(said(text, "releases"), ["## Releases\n### Foo\n1.2\n### Bar\n2.0"]);
  assert.deepEqual(said("Releases:\n\n1.2 is out\n\nPlans:\nNone", "releases"), ["Releases:\n\n1.2 is out"]);
});

test("an empty section, or a report without the words, gives nothing", () => {
  for (const topic of PASSAGE_TOPICS) assert.deepEqual(passages("## Releases\n## Other\nAll quiet.", topic), []);
});

test("cutting never changes the text", () => {
  for (const topic of PASSAGE_TOPICS) {
    const parts = cut(REPORT, passages(REPORT, topic));
    assert.equal(parts.map((p) => p.text).join(""), REPORT);
    assert.equal(parts.filter((p) => p.marked).length, 1);
  }
  assert.deepEqual(cut("a\nb", []), [{ text: "a\nb", marked: false }]);
});

test("a list goes with the sentence that opens it, which is not a heading", () => {
  const text = "In the past quarter we released:\n- Foo 4.3\n- Bar 2\n\nWe have 2 releases in progress:\n- 5.0\n\nPlans\n- None";
  assert.deepEqual(said(text, "releases"), ["In the past quarter we released:", "- Foo 4.3", "- Bar 2", "We have 2 releases in progress:", "- 5.0"]);
});

test("the project status counts only when nothing else is found", () => {
  const status = "## Project Status:\nIssues for the board: paying release managers";
  assert.deepEqual(said(`${status}\n## Project Activity:\nWe released 1.2.`, "releases"), ["We released 1.2."]);
  assert.deepEqual(said(status, "releases"), ["Issues for the board: paying release managers"]);
});
