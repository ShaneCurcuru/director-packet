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
 * Evidence metadata: how sure a fact is, how old, and how it was worked out.
 * The only place that writes this markup. See DESIGN.md in this folder.
 */
import { el } from "../view.js";

export const LABELS = { met: "Met", "not-met": "Not met", unknown: "Unknown", person: "Needs a person" };

export const statusLabel = (status) => el("span", { class: `ev-label ${status}` }, LABELS[status]);

/** The label, the date of the data, and whether it is complete. */
export const evidenceLine = ({ status, asOf, partial }) => el("p", { class: "ev-line" },
  statusLabel(status),
  asOf ? el("span", {}, `as of ${asOf}`) : null,
  partial ? el("span", {}, "Some of the data is incomplete") : null);

let notes = 0;

/** A button that opens a short note. `lines` are plain sentences, one per paragraph. */
export function howNote(lines, label = "How this is worked out") {
  const id = `ev-note-${notes += 1}`;
  const button = el("button", { class: "ev-how", type: "button" }, label);
  button.setAttribute("popovertarget", id);
  const note = el("div", { class: "ev-note", id }, lines.map((t) => el("p", {}, t)));
  note.setAttribute("popover", "auto");
  return [button, note];
}

/** The date of the data on its own, for a table cell. */
export const evidenceDate = (asOf) => el("span", { class: "ev-date" }, asOf ?? "");
