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

/** The line in a card with the age of its data, and a button that starts the module's collector through serve.py. */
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

const clock = (ms) => new Date(ms).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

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

/**
 * One line for each module that has a button: { "list-activity": node, ... }.
 * `dates` has the day each one was collected, where that is known.
 */
export function refreshLines(project, dates, wait = (ms) => new Promise((done) => setTimeout(done, ms))) {
  const lines = {};
  const resume = [];
  for (const [module, { name, note }] of Object.entries(MODULES)) {
    const text = el("span", { role: "status" });
    const button = el("button", { type: "button" }, "Refresh", el("span", { class: "unseen" }, ` ${name}`));
    const reload = el("button", { type: "button", hidden: true, onclick: () => location.reload() },
      "Show new data", el("span", { class: "unseen" }, ` of ${name}`));
    const idle = [dates[module] ? `Collected ${dates[module]}.` : null, note].filter(Boolean).join(" ");
    const say = (words) => fill(text, words);
    const mine = (state) => state.running?.module === module && state.running.project === project;
    const last = (state) => state.ended[`${module}/${project}`];
    let pressed = false;

    /** Until the run has ended. */
    const follow = async (first) => {
      let state = first, started;
      button.hidden = true;
      while (mine(state)) {
        started = state.running.started;
        say([`Refreshing since ${clock(state.running.started)}. You can go on reading.`, note].filter(Boolean).join(" "));
        await wait(POLL);
        state = await ask();
      }
      button.hidden = false;
      reload.hidden = false;
      const end = last(state);
      // A server that was started again knows nothing of the run.
      say(end?.started !== started ? "The refresh was cut off, or another one followed, so its result is not known."
        : end.why ? `Not everything could be refreshed (${end.why}).` : "Refreshed.");
    };
    const failed = (e) => {
      button.hidden = false;
      say(e.message);
    };

    button.onclick = async () => {
      pressed = true;
      button.disabled = true;
      reload.hidden = true;
      try {
        const state = await ask(`${ADDRESS}${module}/${project}`, { method: "POST" });
        if (state.refused && !mine(state)) {
          const other = state.running;
          say(other ? `Only one refresh can run at a time. Now: ${MODULES[other.module]?.name ?? other.module}, for ${other.project}.` : "Another refresh has just ended. Try again.");
        } else await follow(state);
      } catch (e) {
        failed(e);
      } finally {
        button.disabled = false;
      }
    };
    say(idle);
    lines[module] = el("p", { class: "refresh small soft" }, text, button, reload);
    resume.push(async (state) => {
      if (pressed) return; // this answer is older than the click
      if (mine(state)) await follow(state).catch(failed);
      else if (last(state)?.why) say(`${idle} The last refresh was not complete (${last(state).why}).`.trim());
    });
  }
  // A run can have been started before this page was opened. Without an answer the buttons still say why, on a click.
  ask().then((state) => Promise.all(resume.map((show) => show(state))), () => {});
  return lines;
}
