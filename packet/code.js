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

/**
 * Where the code behind each check is, and how to link to it. Pure functions.
 *
 * REPOSITORY is null while the packet is not in a repository: links then open
 * code.html, which shows the local file. When it has a home, put its address
 * here, such as "https://github.com/apache/NAME/blob/main/". The line numbers
 * come from the local copy, so publish the same version in both places.
 */
export const REPOSITORY = null;

const HISTORY = "report-history/report_history.py";
const ROSTERS = "roster-changes/roster_changes.py";
const MAIL = "list-activity/list_activity.py";
const CHECKS = "release-checks/release_checks.py";

/** The code that reads each kind of evidence. */
const READERS = {
  reports: [{ file: HISTORY, name: "parse_project" }],
  roster: [{ file: "packet/sources.js", name: "readRoster" }],
  releases: [{ file: "packet/sources.js", name: "readReleases" }],
  lists: [{ file: "packet/sources.js", name: "readLists" }],
  code: [{ file: "packet/sources.js", name: "readCode" }],
  activity: [{ file: MAIL, name: "build_output" }],
  releaseChecks: [{ file: CHECKS, name: "update_project" }],
  channels: [{ file: "release-channels/release_channels.py", name: "find_packages" }],
  reviews: [{ file: "code-reviews/code_reviews.py", name: "digest" }],
  people: [{ file: ROSTERS, name: "build_output" }],
  website: [{ file: "site-links/site_links.py", name: "judge" }],
};

/** Code that matters to one check only, by the id of its rule. */
const DETAILS = {
  "late-reports": [{ file: HISTORY, name: "mark_late" }],
  "state-changed": [{ file: HISTORY, name: "declared_state" }],
  "dormant-oversight": [{ file: HISTORY, name: "declared_state" }],
  "repeated-text": [{ file: HISTORY, name: "similarity" }],
  "board-issue": [{ file: HISTORY, name: "board_issue" }, { file: "report-history/RULES.md" }],
  "repeated-promise": [{ file: HISTORY, name: "promised_releases" }],
  "recurring-issue": [{ file: HISTORY, name: "recurring" }, { file: "report-history/phrases.toml" }, { file: "report-history/RULES.md" }],
  "no-new-committer": [{ file: HISTORY, name: "_last_addition" }],
  "chair-changed": [{ file: ROSTERS, name: "chair_history" }, { file: ROSTERS, name: "compare_chair" }],
  "pmc-shrank": [{ file: ROSTERS, name: "size_year_ago" }, { file: ROSTERS, name: "snapshot_changes" }],
  "few-pmc-seen": [{ file: MAIL, name: "match_roster" }],
  "stated-release": [{ file: "questions/questions.js", name: "compareRelease" }, { file: HISTORY, name: "stated_release" }],
  "few-votes": [{ file: CHECKS, name: "count_votes" }, { file: CHECKS, name: "cast" }, { file: CHECKS, name: "member" }, { file: CHECKS, name: "read_votes_in_full" }],
  "unfinished-votes": [{ file: CHECKS, name: "find_votes" }, { file: CHECKS, name: "parse_subject" }, { file: CHECKS, name: "closing_words" }, { file: CHECKS, name: "read_in_full" }],
  "release-files": [{ file: CHECKS, name: "files_part" }, { file: CHECKS, name: "check_release" }],
  "missing-download": [{ file: CHECKS, name: "look_for_downloads" }, { file: CHECKS, name: "find_download" }],
  "release-gap": [{ file: CHECKS, name: "cadence" }],
  "quiet-dev-list": [{ file: MAIL, name: "classify" }],
  "mail-drop": [{ file: MAIL, name: "classify" }],
  "future-threads": [{ file: MAIL, name: "find_threads" }, { file: "list-activity/topics.toml" }],
  "unanswered-users": [{ file: MAIL, name: "user_threads" }],
  "website-links": [{ file: "site-links/links.toml" }],
};

/** Every piece of code behind a rule: the rule itself, then what it relies on. */
export const codeParts = (rule) => [
  { file: "questions/questions.js", rule: rule.id },
  ...(DETAILS[rule.id] ?? []),
  ...rule.needs.flat().flatMap((k) => READERS[k] ?? []),
];

/**
 * The first and last line of a rule or a function, counted from 1.
 * It relies on how our files are laid out: a rule ends at "  }," and a
 * function ends before the next line that is not indented.
 */
export function linesOf(text, { rule, name }) {
  const lines = text.split("\n");
  if (rule) {
    const at = lines.findIndex((l) => l.startsWith(`    id: "${rule}",`));
    return at < 0 ? null : [at, lines.indexOf("  },", at) + 1];
  }
  const start = lines.findIndex((l) => new RegExp(`^(?:def|(?:export )?(?:async )?(?:function|const)) ${name}\\b`).test(l));
  if (start < 0) return null;
  let end = start + 1;
  while (end < lines.length && /^(\s|[)}\]]|$)/.test(lines[end])) end += 1;
  while (lines[end - 1].trim() === "") end -= 1;
  return [start + 1, end];
}

/** A source file inside this folder, and nothing else. */
export const isCodeFile = (file) => /^[\w-]+(?:\/[\w-]+)*\/[\w-]+\.(?:js|py|toml|md)$/.test(file ?? "");

export function codeHref(file, lines, repository = REPOSITORY) {
  const place = repository ? repository + file : `code.html?file=${encodeURIComponent(file)}`;
  return place + (lines ? `#L${lines[0]}-L${lines[1]}` : "");
}
