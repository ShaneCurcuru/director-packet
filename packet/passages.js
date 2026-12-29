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
 * Finds the part of a report that is about one topic. Pure functions.
 *
 * Reports are free text, usually with the headings of the ASF reporting tool. A heading that
 * names the topic is the best sign, so its whole section counts. Without one, the lines
 * that use the topic's words count. The description and the membership data are the
 * same in every report, and are left out.
 */
const TOPICS = {
  releases: {
    heading: /\breleases?\b/i,
    words: /\breleas(?:e|es|ed|ing)\b/i,
  },
  lists: {
    heading: /\bmailing lists?\b|\bemail\b/i,
    words: /\bmailing[- ]lists?\b|\b(?:dev|user|users|issues|commits|general|private)@|\b(?:dev|developer|development|users?|private)(?:\/\w+)? (?:mailing )?lists?\b|\be?mails\b|\bsubscribers?\b/i,
  },
  code: {
    heading: /\b(?:commit|github|git|jira|code|pull request|PR)\b.*\bactivity\b|\bcommits\b|\bcode repository\b|\b(?:software )?development(?: activity)?$/i,
    words: /\bcommits?\b(?! to\b)|\bcode contributors?\b|\bpull requests?\b|\bPRs?\b|\bmerged\b|\bcodebase\b/i,
  },
  reviews: {
    heading: /\b(?:code|PR|pull request) reviews?\b/i,
    words: /\bcode reviews?\b|\breviewers?\b|\breview(?:s|ed|ing)?\b(?=.*\b(?:PRs?|pull requests?|patch(?:es)?|changes?|contributions?|code)\b)|\b(?:PRs?|pull requests?|patch(?:es)?|contributions?|code)\b.*\breview(?:s|ed|ing)?\b/i,
  },
};
export const PASSAGE_TOPICS = Object.keys(TOPICS);

const HEADING = /^\s*#{1,6}\s+(.*?)[\s#:]*$/;
/** "Releases:" is a heading. "In the past quarter we released:" is a sentence that a list follows. */
const PLAIN_HEADING = /^([A-Z][\w/&-]*(?: [\w/&-]+){0,3}):\s*$/;
const LEFT_OUT = /^(?:description|membership data|project description)$/i;
/** Issues for the Board are here, and often use the same words. Read only when nothing else is found. */
const LAST = /^project status$/i;

const ITEM = /^\s*(?:[-*+•]|\d+[.)])\s/;

/** Blocks of lines that belong together: a heading, a list item, or a paragraph. */
function blocks(text) {
  const out = [];
  let section = null, open = null;
  text.split("\n").forEach((line, i) => {
    const mark = line.match(HEADING);
    const title = (mark ?? line.match(PLAIN_HEADING))?.[1].trim();
    if (title !== undefined) {
      const level = mark ? line.trim().match(/^#+/)[0].length : 9;
      section = { title, level, left: LEFT_OUT.test(title) || (level > (section?.level ?? 9) && section.left) };
      out.push({ from: i, to: i + 1, section, heading: true, text: line });
      open = null;
    } else if (!line.trim()) open = null;
    else if (!open || ITEM.test(line)) out.push(open = { from: i, to: i + 1, section, text: line });
    else {
      open.to = i + 1;
      open.text += ` ${line.trim()}`;
    }
  });
  return out;
}

/** Everything under a heading, with its smaller headings. */
function wholeSection(all, at) {
  let end = at + 1;
  while (end < all.length && !(all[end].heading && all[end].section.level <= all[at].section.level)) end += 1;
  return end > at + 1 ? [{ from: all[at].from, to: all[end - 1].to }] : [];
}

/**
 * The lines of `text` about `topic`, as [{from, to}], counted from 0 and without `to`.
 * Empty when the report does not use any of the usual words.
 */
export function passages(text, topic) {
  const { heading, words } = TOPICS[topic];
  const all = blocks(text);
  const sections = all.flatMap((b, i) => (b.heading && !b.section.left && heading.test(b.section.title) ? wholeSection(all, i) : []));
  if (sections.length) return sections.filter((s, i) => !sections.slice(0, i).some((o) => s.from < o.to));
  let listed = false;
  const hits = all.filter((b, i) => {
    if (b.heading || b.section?.left) return listed = false;
    // A list belongs to the sentence before it, if that one ends with a colon.
    listed = ITEM.test(b.text) ? listed : words.test(b.text) && /:\s*$/.test(b.text) && ITEM.test(all[i + 1]?.text);
    return listed || words.test(b.text);
  });
  const usual = hits.filter((b) => !LAST.test(b.section?.title));
  return (usual.length ? usual : hits).map(({ from, to }) => ({ from, to }));
}

/** `text` cut into [{text, marked}], for a page that shows the passages. */
export function cut(text, found) {
  const lines = text.split("\n");
  const out = [];
  let at = 0;
  const add = (to, marked) => {
    if (to > at) out.push({ text: lines.slice(at, to).join("\n") + (to < lines.length ? "\n" : ""), marked });
    at = to;
  };
  for (const { from, to } of found) {
    add(from, false);
    add(to, true);
  }
  add(lines.length, false);
  return out;
}
