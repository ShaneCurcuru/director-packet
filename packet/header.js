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

/** The top of a project page: name, description and links on the left, and which sources could be read on the right. */
import { SOURCES } from "./sources.js";
import { el, fill, link } from "./view.js";

/** Every kind of evidence that sources.js loads: its name in a sentence, and its short name in the header. */
export const SOURCE_NAMES = {
  reports: ["published minutes", "Minutes"],
  roster: ["PMC roster", "Roster"],
  releases: ["release catalog", "Releases"],
  lists: ["mailing list metrics", "List stats"],
  code: ["code metrics", "Code stats"],
  activity: ["list mail", "Mail"],
  reviews: ["code reviews", "Reviews"],
  people: ["chair and roster log", "Chair log"],
  website: ["website links", "Web links"],
  releaseChecks: ["release checks", "Votes, files"],
};

const STATES = {
  ok: ["✓", "read"],
  degraded: ["?", "incomplete"],
  missing: ["✗", "not read"],
  loading: ["?", "still being read"],
};
const upper = (s) => s[0].toUpperCase() + s.slice(1);

/**
 * Which data could be read. This is about our sources, never about the project.
 * `set(key, evidence)` changes one source when it has arrived.
 */
export function sourceList() {
  const items = Object.fromEntries(Object.keys(SOURCE_NAMES).map((key) => [key, el("li", {})]));
  const set = (key, found) => {
    const status = !found ? "loading" : found.status in STATES ? found.status : "degraded";
    const [icon, words] = STATES[status];
    const [name, short] = SOURCE_NAMES[key];
    items[key].title = `${upper(name)}: ${words}${found?.asOf ? `, as of ${found.asOf}` : ""}${status === "missing" && found.detail ? ` (${found.detail})` : ""}`;
    fill(items[key], el("span", { class: `state ${status}`, ariaHidden: "true" }, icon), short, el("span", { class: "unseen" }, `: ${words}`));
  };
  Object.keys(items).forEach((key) => set(key));
  return { node: el("ul", { class: "states", ariaLabel: "Data sources" }, Object.values(items)), set };
}

/** `minutes` is the address of the project's page of Board minutes, once it is known. */
export const projectHeader = (committee, sources, minutes) => el("header", { class: "project" },
  el("h1", {}, committee.name),
  el("div", {},
    committee.shortdesc ? el("p", {}, committee.shortdesc) : null,
    el("ul", { class: "links", ariaLabel: "Links" }, [
      ["Website", committee.homepage?.replace(/^http:/, "https:")],
      ["Roster", SOURCES.committeePage + committee.id],
      ["Metrics", SOURCES.metricsPage + committee.id],
      ["Minutes", minutes],
    ].map(([name, href]) => el("li", {}, link(name, href))))),
  sources.node);
