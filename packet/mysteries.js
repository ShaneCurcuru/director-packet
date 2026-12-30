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
 * What the packet read but could not make sense of, and what it could not read, from all sources.
 * A module may list odd data under `mysteries` in its data file: [{ what, text, did, date, source }].
 * Only `what` is required. Nothing here is a finding about the project.
 */
import { SOURCE_NAMES } from "./header.js";
import { card, el, sourceLinks } from "./view.js";

/**
 * A source that failed, or is incomplete for a known reason: { what, why }. Data that was never
 * collected is not a failure, as far as the page can tell: a first run that fails leaves no file.
 */
function trouble([key, { status, failed, detail, doc }]) {
  const why = detail ?? doc?.detail;
  const words = status === "degraded" && why ? "incomplete" : failed ? "could not be read" : null;
  if (!words || !(key in SOURCE_NAMES)) return [];
  const [name] = SOURCE_NAMES[key];
  return { what: `${name[0].toUpperCase()}${name.slice(1)}: ${words}`, why: why?.replace(/\.$/, "") };
}

/** The odd data of every source, newest first, and then the sources that had trouble. */
export const mysteries = (evidence) => [
  ...Object.values(evidence).flatMap((source) => source?.doc?.mysteries ?? [])
    .sort((a, b) => (b.date ?? "").localeCompare(a.date ?? "")),
  ...Object.entries(evidence).flatMap(trouble),
];

/** The last card on the page. Nothing when there are no entries. */
export function mysteriesCard(evidence) {
  const list = mysteries(evidence);
  return list.length ? card("Parsing Mysteries",
    el("p", { class: "small soft" }, "What the packet could not make sense of, or could not read. Odd data is mostly a typing mistake, in the source or in how we read it. These are not findings about the project."),
    el("ul", { class: "plain" }, list.map((m) => el("li", {},
      el("strong", {}, `${m.what}.`),
      m.text ? ` "${m.text}"` : null,
      m.did ? ` ${m.did}` : null,
      m.why ? ` ${m.why}.` : null,
      m.source ? sourceLinks([m.source]) : null)))) : null;
}
