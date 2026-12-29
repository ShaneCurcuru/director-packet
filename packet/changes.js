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

/**
 * What is new since the last report. Pure functions.
 *
 * Two kinds of change, kept apart because they rest on different evidence:
 *   said      a comparison of the two newest published reports, nothing else
 *   happened  public records dated after the newest report
 */

/** What the note beside this section says. Keep it in step with the code. */
export const HOW = [
  "\"In the report\" compares the text of the two newest published reports and nothing else. A sentence is new if no sentence in the older report shares three quarters of its words. Numbers are ignored, so a line with only new counts is not listed. The description and membership sections are left out.",
  "The project state, issues for the Board and newest release are read from those same two reports.",
  "\"Since the report\" uses public records dated after the newest report: the PMC roster and the release catalog. It does not use list mail or commits.",
  "Data from earlier quarters is not used in this section. Concerns that come back over several reports are under the questions.",
];

const words = (x) => x?.words ?? null;

/** Facts in the newest report that differ from the report before it. */
export function said(doc) {
  const [now, before] = doc.meetings.filter((m) => m.kind === "report");
  if (!now || !before || !doc.changes) return null;
  const facts = [];
  if (words(now.state) !== words(before.state) && (now.state || before.state)) {
    facts.push(`Project state: "${words(now.state) ?? "not found"}". It was "${words(before.state) ?? "not found"}".`);
  }
  const raised = (m) => (m.board_issue?.raised ? m.board_issue.words : null);
  if (raised(now) !== raised(before)) {
    facts.push(raised(now) ? `Raised for the Board: "${raised(now)}"` : "The issue raised for the Board last time is no longer listed.");
  }
  const release = now.stated_release;
  if (release && release.date > before.date) facts.push(`Release named: ${release.name}, ${release.date}.`);
  return { from: before.date, to: now.date, facts, sentences: doc.changes.sentences, of: doc.changes.of, sources: [now.source, before.source] };
}

/** Public records dated after `date`. A missing source is named, never counted as nothing. */
export function happened(date, e) {
  const out = { since: date, joined: null, releases: null };
  if (e.roster?.status !== "missing") out.joined = e.roster.recent.filter((p) => p.date > date);
  if (e.releases?.status !== "missing") {
    out.releases = e.releases.all.filter((r) => r.date > date).sort((a, b) => b.date.localeCompare(a.date));
  }
  return out;
}
