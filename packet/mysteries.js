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
 * What the packet read but could not make sense of, from all sources. A module may list such
 * things under `mysteries` in its data file: [{ what, text, did, date, source }]. Only `what`
 * is required. Nothing here is a finding about the project.
 */
import { card, el, sourceLinks } from "./view.js";

/** The entries of every source, newest first. */
export const mysteries = (evidence) => Object.values(evidence)
  .flatMap((source) => source?.doc?.mysteries ?? [])
  .sort((a, b) => (b.date ?? "").localeCompare(a.date ?? ""));

/** The last card on the page. Nothing when there are no entries. */
export function mysteriesCard(evidence) {
  const list = mysteries(evidence);
  return list.length ? card("Parsing Mysteries",
    el("p", { class: "small soft" }, "Things the packet read but could not make sense of. Most are typing mistakes, in the source or in how we read it. They are not findings about the project."),
    el("ul", { class: "plain" }, list.map((m) => el("li", {},
      el("strong", {}, `${m.what}.`),
      m.text ? ` "${m.text}"` : null,
      m.did ? ` ${m.did}` : null,
      m.source ? sourceLinks([m.source]) : null)))) : null;
}
