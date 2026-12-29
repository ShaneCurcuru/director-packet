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

/** What the pages say about a Director's own settings. */
import { LIMITS } from "../questions/questions.js";
import { codeHref } from "./code.js";
import { card, el } from "./view.js";

const help = (text) => el("a", { href: codeHref("settings/README.md", null) }, text);

/** A line about your own limits, and a note if something in the file has no effect. Nothing without a settings file. */
export function settingsNotes({ limits, changed, problems }) {
  return [
    problems.length ? el("div", { class: "note small" },
      el("p", {}, "Part of your settings file has no effect. See ", help("how to set limits"), "."),
      el("ul", {}, problems.map((p) => el("li", {}, p)))) : null,
    changed.length ? el("p", { class: "small soft" }, `This page uses your own limits: ${changed.map((n) => `${n} ${limits[n]}`).join(", ")}. `,
      el("a", { href: "scanning.html#limits" }, "All limits")) : null,
  ].filter(Boolean);
}

/** Every limit, for the "scanning questions" page. */
export const limitsCard = ({ limits, changed }) => el("div", { id: "limits" }, card("The limits, and how to set your own",
  el("p", {}, "The defaults are first guesses. To use other numbers, copy ", el("code", {}, "settings/example-settings.json"), " to ",
    el("code", {}, "settings/my-settings.json"), ", put the name and your number in it, and reload the page. A new version of the packet does not touch that file. ",
    help("More about settings")),
  el("div", { class: "scroll", tabIndex: 0, role: "region", ariaLabel: "Limits" }, el("table", {},
    el("thead", {}, el("tr", {}, ["What it means", "In use", "Default", "Can be", "Name in the file"].map((h) => el("th", { scope: "col" }, h)))),
    el("tbody", {}, Object.entries(LIMITS).map(([name, l]) => el("tr", {},
      el("th", { scope: "row" }, l.means),
      el("td", {}, changed.includes(name) ? el("strong", {}, `${limits[name]} (yours)`) : String(limits[name])),
      el("td", {}, String(l.value)),
      el("td", {}, `${l.min} to ${l.max}`),
      el("td", {}, el("code", {}, name))))))),
  el("p", { class: "small soft" }, "Whole numbers only, except for the two that are shares. Two numbers are fixed because they come from ASF policy: three active PMC members, and the date from which an MD5 or SHA-1 checksum alone is not enough.")));
