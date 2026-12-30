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
 * The line in a card with the age of its data, and a button that starts the module's collector through
 * serve.py. The notice at the bottom of the page tells when a run is done, wherever the reader is.
 */
import { el, fill } from "./view.js";

const ADDRESS = "/refresh/";
const POLL = 3000; // milliseconds between two questions about a run

/** What each button refreshes, and what to know before a click. */
const MODULES = {
  "list-activity": { name: "list mail" },
  "release-checks": { name: "release votes and files", note: "The first refresh of a day takes about 5 minutes." },
  "roster-changes": { name: "the chair and roster log" },
  "report-history": { name: "Board reports" },
};

const MARK = "refresh-"; // starts the id of each line

/** Local date and time, such as 2026-12-30 14:02. */
const local = (ms) => new Date(ms - new Date(ms).getTimezoneOffset() * 60000).toISOString().slice(0, 16).replace("T", " ");
const clock = (ms) => local(ms).slice(11);

/**
 * When a module's data was collected. The data has only the day. The file has the time, which
 * is right only if the file was last written by a complete run, on that same day (in UTC).
 */
export function collected({ status, doc, saved }) {
  if (!doc?.checked) return null;
  return status === "ok" && saved && new Date(saved).toISOString().startsWith(doc.checked) ? local(saved) : doc.checked;
}

/**
 * What serve.py says about runs: { running: { module, project, started } | null, ended: { "module/project": { started, why } } }.
 * `why` is null when the last run got everything.
 */
async function ask(address = ADDRESS, options = {}) {
  let r;
  try {
    r = await fetch(address, options);
  } catch {
    throw new Error("packet/serve.py does not answer. Is it still running?");
  }
  if (!r.ok && r.status !== 409) throw new Error(`packet/serve.py answered HTTP ${r.status}.`);
  return { ...await r.json(), refused: r.status === 409 };
}

/** Open the page of a run's project, at the section that was refreshed. */
function openSection({ project, module }) {
  const mark = `#${MARK}${module}`;
  if (new URLSearchParams(location.search).get("id") !== project) {
    location.assign(`project.html?id=${encodeURIComponent(project)}${mark}`);
    return;
  }
  history.scrollRestoration = "manual"; // or the browser goes back to where the reader was
  location.hash = mark;
  location.reload();
}

/** Once the page is built, go to the section that "Show new data" was about. */
export function backToSection() {
  const line = location.hash.startsWith(`#${MARK}`) && document.getElementById(location.hash.slice(1));
  if (!line) return;
  history.replaceState(null, "", location.pathname + location.search); // a later reload stays where it is
  const folded = line.closest("details");
  if (folded) folded.open = true;
  line.closest(".card").scrollIntoView();
}

const wait = (ms) => new Promise((done) => setTimeout(done, ms));

/**
 * `lines` has one line for each module with a button: { "list-activity": node, ... }. `notice` stays in
 * view at the bottom of the page. `dates` says when each module's data was collected, where that is known.
 */
export function refreshLines(project, dates, { pause = wait, open = openSection } = {}) {
  const parts = {};
  const notice = el("div", { class: "notice", role: "status", hidden: true });
  let asking = false, following = false;

  const button = (words, more, onclick) => el("button", { type: "button", onclick }, words, el("span", { class: "unseen" }, more));
  const tell = (words, run) => {
    fill(notice, el("span", {}, words), run ? button("Show new data", ` of ${MODULES[run.module].name}`, () => open(run)) : null,
      run ? button("Close", " this message", () => { notice.hidden = true; }) : null);
    notice.hidden = false;
  };
  const ours = (run) => (run.project === project ? parts[run.module] : null);
  const about = (run) => `${MODULES[run.module].name}${run.project === project ? "" : ` for ${run.project}`}`;

  /** No button can be pressed during a run, because only one can run at a time. */
  const lock = (run) => {
    for (const { start } of Object.values(parts)) {
      start.disabled = Boolean(run);
      start.hidden = false;
      start.title = run ? `Wait until the refresh of ${about(run)} is done` : "";
    }
  };
  const busy = (run) => {
    lock(run);
    const since = `since ${clock(run.started)}. You will be notified when done.`;
    const line = ours(run);
    if (!line) {
      tell(`Refreshing ${about(run)} ${since}`);
      return;
    }
    line.start.hidden = true;
    line.reload.hidden = true;
    fill(line.text, [`Refreshing ${since}`, MODULES[run.module].note].filter(Boolean).join(" "));
  };
  const done = (run, end) => {
    // A server that was started again knows nothing of the run.
    const result = end?.started !== run.started ? "The refresh was cut off, or another one followed, so its result is not known."
      : end.why ? `Not everything could be refreshed (${end.why}).` : "Refreshed.";
    const line = ours(run);
    if (line) {
      fill(line.text, result);
      line.reload.hidden = false;
    }
    const name = about(run);
    tell(`${name[0].toUpperCase()}${name.slice(1)}: ${result}`, run);
  };

  /** Until no run is left, also one that another page started. */
  const follow = async (state) => {
    if (following || !state.running) return;
    following = true;
    let run = state.running;
    try {
      while (run) {
        busy(run);
        await pause(POLL);
        const { running, ended } = await ask();
        if (running?.started !== run.started) {
          lock(running);
          done(run, ended[`${run.module}/${run.project}`]);
        }
        run = running;
      }
    } catch (e) {
      lock(null);
      const line = ours(run);
      if (line) fill(line.text, e.message);
      tell(e.message);
    } finally {
      following = false;
    }
  };

  const press = async (module) => {
    const { text, start, reload } = parts[module];
    asking = true;
    notice.hidden = true;
    start.disabled = true;
    reload.hidden = true;
    let state;
    try {
      state = await ask(`${ADDRESS}${module}/${project}`, { method: "POST" });
      if (!state.running) fill(text, "Another refresh has just ended. Try again.");
    } catch (e) {
      fill(text, e.message);
    }
    start.disabled = false;
    asking = false;
    if (state) await follow(state);
  };

  for (const [module, { name, note }] of Object.entries(MODULES)) {
    const idle = [dates[module] ? `Collected ${dates[module]}.` : null, note].filter(Boolean).join(" ");
    const text = el("span", { role: "status" }, idle);
    const start = button("Refresh", ` ${name}`, () => press(module));
    const reload = button("Show new data", ` of ${name}`, () => open({ module, project }));
    reload.hidden = true;
    parts[module] = { idle, text, start, reload, line: el("p", { class: "refresh", id: MARK + module }, text, start, reload) };
  }

  /** A run can have been started before this page was opened, or from another one. */
  const look = async () => {
    if (asking || following) return null;
    const state = await ask().catch(() => null); // a click says what is wrong
    if (!state || asking || following) return null; // the answer is older than a click
    follow(state);
    return state;
  };
  look().then((state) => {
    for (const [module, { idle, text }] of Object.entries(parts)) {
      const why = state?.ended[`${module}/${project}`]?.why;
      if (why && !(state.running?.module === module && state.running.project === project)) {
        fill(text, `${idle} The last refresh was not complete (${why}).`.trim());
      }
    }
  });
  return { lines: Object.fromEntries(Object.entries(parts).map(([module, { line }]) => [module, line])), notice, look };
}
