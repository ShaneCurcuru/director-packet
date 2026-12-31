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

/** Small DOM helpers. Text only: nothing from a data file is ever parsed as HTML. */

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null) continue;
    if (k === "class") node.className = v;
    else if (k in node) node[k] = v;
    else node.setAttribute(k, v);
  }
  return fill(node, ...children);
}

/** Replace the contents of a node. Empty and null parts are left out. */
export function fill(node, ...children) {
  node.replaceChildren(...children.flat().filter((c) => c !== null && c !== undefined && c !== ""));
  return node;
}

/** A link, if the address is https and well formed. Otherwise the plain text. */
export const link = (text, href) =>
  /^https:\/\//.test(href ?? "") && URL.canParse(href) ? el("a", { href }, text) : document.createTextNode(text);

/** A titled box. In `div.columns` for short topics, or below it at full width for long ones. */
export const card = (title, ...children) =>
  el("section", { class: "card" }, title ? el("h2", {}, title) : null, ...children);

/** A part of a page. If it cannot be built, it says so in its own place, and the other parts still show. */
export function part(title, build) {
  try {
    return build();
  } catch (e) {
    console.error(e);
    return card(title, el("p", { class: "note" }, `This part could not be shown (${e.message}).`));
  }
}

/** The site of an address, or the address itself when it is not well formed. */
export const siteName = (address) => (URL.canParse(address) ? new URL(address).hostname : address);

/** A link to the public source of a fact. The style marks it, so do not write "Source:" as well. */
export const sourceLink = (text, href) => {
  const a = link(text, href);
  if (a.nodeType === Node.ELEMENT_NODE) a.className = "source";
  return a;
};

/** The sources of one fact: Board minutes by date, other pages by site. */
export function sourceLinks(urls) {
  const name = (u) => {
    const d = u.match(/board_minutes_(\d{4})_(\d\d)_(\d\d)/);
    return d ? `Minutes ${d[1]}-${d[2]}-${d[3]}` : siteName(u);
  };
  return el("ul", { class: "sources", ariaLabel: "Sources" }, urls.map((u) => el("li", {}, sourceLink(name(u), u))));
}

export const localToday = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

export const monthName = (ym) =>
  new Date(`${ym}-01T00:00:00Z`).toLocaleDateString("en", { month: "long", year: "numeric", timeZone: "UTC" });

export const REASONS = {
  quarterly: "Quarterly report",
  monthly: "Reports every month",
  new: "New project, reports monthly at first",
  missed: "No report at the latest published meeting",
  asked: "Asked to report at this meeting",
};
