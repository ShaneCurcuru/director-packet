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

/** The "scanning questions" page. Its text comes from the rules in questions.js. */
import { RULES, textOf, THRESHOLDS } from "../questions/questions.js";
import { codeHref, codeParts, linesOf } from "./code.js";
import { statusLabel } from "./evidence/evidence.js";
import { limitsCard, settingsNotes } from "./settings-card.js";
import { loadSettings } from "./sources.js";
import { card, el, fill } from "./view.js";

const settings = await loadSettings();
const limits = { ...THRESHOLDS, ...settings.limits };
const files = {};
/** The text of a code file, or null. Without it a link still opens the file, only without the lines. */
const read = (file) => (files[file] ??= fetch(new URL(`../${file}`, import.meta.url)).then((r) => (r.ok ? r.text() : null)).catch(() => null));

async function codeLink(part) {
  const text = part.rule || part.name ? await read(part.file) : null;
  const what = part.rule ? "The check" : part.name;
  const file = part.file.split("/").at(-1);
  return el("li", {}, el("a", { href: codeHref(part.file, text && linesOf(text, part)) }, what ? `${what}, in ${file}` : file));
}

const describe = async (rule) => el("section", { class: "check", id: rule.id },
  rule.asks.map((q) => el("h3", {}, q)),
  el("p", {}, rule.about),
  el("p", {}, el("strong", {}, "How it is checked: "), rule.how(limits)),
  el("p", { class: "small soft" }, "Shown as met when: ", textOf(rule.expects, limits), "."),
  el("ul", { class: "links", ariaLabel: "Code for this check" }, el("li", {}, "Code:"), await Promise.all(codeParts(rule).map(codeLink))));

const LABELS = [
  ["met", "The public record shows what the check looks for."],
  ["not-met", "The public record shows something else, so the question is raised."],
  ["unknown", "The data is missing, or does not say. This is never read as good or bad news."],
  ["person", "Public data cannot settle it, so the question is raised for someone to ask or judge."],
];

const areas = [...new Set(RULES.map((r) => r.area))];
const cards = await Promise.all(areas.map(async (area) =>
  card(area, ...await Promise.all(RULES.filter((r) => r.area === area).map(describe)))));

fill(document.getElementById("main"),
  el("h1", {}, "Scanning questions"),
  el("p", {}, `For each project, the packet runs ${RULES.length} checks on public data. A check that finds something raises a question, and the facts behind it are shown with it. The questions are prompts for a Director, not findings, and there is no score.`),
  el("p", {}, "The texts below show the limits in use, such as a number of years. You can ", el("a", { href: "#limits" }, "set your own"), "."),
  ...settingsNotes(settings),
  ...cards,
  limitsCard(settings),
  card("What the labels mean", el("ul", { class: "plain" }, LABELS.map(([status, text]) => el("li", {}, statusLabel(status), ` ${text}`)))));

// The page is built after the browser looked for the part of the address after "#".
document.getElementById(location.hash.slice(1))?.scrollIntoView();
