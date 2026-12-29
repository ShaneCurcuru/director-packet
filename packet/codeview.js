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

/** Shows one source file of the packet with line numbers. Used while the packet has no repository. */
import { isCodeFile } from "./code.js";
import { el, fill } from "./view.js";

const main = document.getElementById("main");
const file = new URLSearchParams(location.search).get("file");

function mark() {
  const [, from, to] = location.hash.match(/^#L(\d+)(?:-L(\d+))?$/) ?? [];
  const lines = [...main.querySelectorAll(".code li")];
  lines.forEach((li, i) => li.classList.toggle("marked", i + 1 >= Number(from) && i + 1 <= Number(to ?? from)));
  lines[Number(from) - 1]?.scrollIntoView();
}

async function show() {
  if (!isCodeFile(file)) return fill(main, el("p", { class: "note" }, "This page shows only source files of the packet."));
  const url = new URL(`../${file}`, import.meta.url).href;
  const text = await fetch(url).then((r) => (r.ok ? r.text() : Promise.reject(new Error(`HTTP ${r.status}`))));
  document.title = `${file}: Director packet`;
  fill(main,
    el("h1", {}, file.split("/").at(-1)),
    el("p", { class: "small" }, `${file} · `, el("a", { href: url }, "Plain file")),
    el("ol", { class: "code" }, text.replace(/\n$/, "").split("\n").map((l) => el("li", {}, l || " "))));
  mark();
  window.addEventListener("hashchange", mark);
}

show().catch((e) => fill(main, el("p", { class: "note" }, `Not available: ${e.message}`)));
