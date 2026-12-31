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

import { LIMITS } from "../questions/questions.js";
import { loadSettings as readFile } from "../settings/settings.js";

/** The folder of a module in the cache. packet/serve.py puts it at this address, wherever it is on the disk. */
const cached = (module) => new URL(`../cache/${module}/`, import.meta.url).href;

/**
 * The only file that knows where other modules publish their data. To move or
 * replace a module, change its address or its reader here.
 */
export const SOURCES = {
  settings: new URL("../settings/my-settings.json", import.meta.url).href,
  reportHistory: cached("report-history"),
  listActivity: cached("list-activity"),
  releaseChecks: cached("release-checks"),
  codeReviews: cached("code-reviews"),
  channels: cached("release-channels"),
  rosterChanges: cached("roster-changes"),
  siteLinks: cached("site-links"),
  metrics: cached("metrics"),
  metricsPage: "https://projects.apache.org/metrics/project.html?id=",
  committeePage: "https://projects.apache.org/committee.html?",
  releaseCatalog: "https://release-catalog.apache.org/",
};
const REPORT_HISTORY_SCHEMA = 1;
const LIST_ACTIVITY_SCHEMA = 1;
const CODE_REVIEWS_SCHEMA = 1;
const CHANNELS_SCHEMA = 1;
const RELEASE_CHECKS_SCHEMA = 1;
const ROSTER_CHANGES_SCHEMA = 1;
const SITE_LINKS_SCHEMA = 1;
/** Committees that do not make releases of their own. */
const NO_RELEASES = ["incubator", "attic"];

const missing = (detail) => ({ status: "missing", detail });
/** Missing because something went wrong, not because there is nothing to have. */
const failed = (detail) => ({ ...missing(detail), failed: true });

/** When the server last changed a file, for sources that carry no date of their own. */
const changed = {};
/** The same with the time, in milliseconds. */
const saved = {};
/** Why the server has only an old copy of a file. */
const notRefreshed = {};

async function json(url) {
  const r = await fetch(url);
  // Another web server does not know where the cache is, and cannot get the live data.
  if (!r.headers.get("x-director-packet")) throw new Error("start the pages with python3 packet/serve.py");
  if (!r.ok) throw new Error(r.status === 502 && r.statusText ? r.statusText : `HTTP ${r.status}`);
  const day = new Date(r.headers.get("last-modified") ?? NaN);
  changed[url] = Number.isNaN(day.getTime()) ? null : day.toISOString().slice(0, 10);
  saved[url] = day.getTime() || null;
  notRefreshed[url] = r.headers.get("x-not-refreshed");
  return r.json();
}

/** A file from one of our own modules. Those files carry a format version. */
async function moduleFile(url, schema, notCollected) {
  let doc;
  try {
    doc = await json(url);
  } catch (e) {
    return e.message === "HTTP 404" && notCollected ? missing(notCollected) : failed(e.message);
  }
  if (doc.schema !== schema) throw new Error(`unknown schema ${doc.schema}`);
  return doc.status === "missing" ? (doc.failed ? failed : missing)(doc.detail) : { status: doc.status, doc, asOf: doc.checked, saved: saved[url] };
}

/** Run a reader. Any failure becomes status "missing", with the reason. */
async function attempt(read) {
  try {
    return await read();
  } catch (e) {
    return failed(e.message);
  }
}

const once = {};
const metricsFile = (name) => (once[name] ??= json(`${SOURCES.metrics}_cache/${name}.json`));

export const loadCommittees = () => metricsFile("committees");
export const loadReleases = () => metricsFile("releases");
/** Whimsy's list of who reports when, or null. The server keeps it beside the metrics. */
export const loadCommitteeInfo = () => json(`${SOURCES.metrics}committee-info.json`).catch(() => null);

/** A Director's own limits, or the defaults. */
export const loadSettings = () => readFile(SOURCES.settings, LIMITS);

export const loadReportIndex = () => attempt(async () => {
  const doc = await json(`${SOURCES.reportHistory}index.json`);
  if (doc.schema !== REPORT_HISTORY_SCHEMA) throw new Error(`unknown schema ${doc.schema}`);
  return { status: doc.status, doc };
});

const newest = (entries) => entries.reduce((a, b) => (!a || b.date > a.date ? b : a), null);

export function readRoster(committee) {
  const people = Object.values(committee.roster ?? {}).filter((p) => p.date);
  if (!people.length) return missing("no roster dates");
  return { status: "ok", size: Object.keys(committee.roster).length, last: newest(people),
    recent: people.sort((a, b) => b.date.localeCompare(a.date)),
    source: SOURCES.committeePage + committee.id };
}

export function readReleases(all, id) {
  if (NO_RELEASES.includes(id)) return missing("this committee makes no releases of its own");
  const entries = Object.entries(all[id] ?? {}).map(([name, date]) => ({ name, date }));
  return { status: "ok", last: newest(entries), all: entries, source: SOURCES.releaseCatalog };
}

/** comdev-metrics uses "n/a" when there is nothing to collect, and older files have no status. */
const metricsStatus = (doc) => (doc.source_status?.status === "ok" ? "ok" : "degraded");
const metricsDetail = ({ source_status: s }) => (["ok", "n/a", undefined].includes(s?.status) ? null : `comdev-metrics marks it as ${s.status}`);

export const readLists = (doc, id) => ({
  status: metricsStatus(doc), detail: metricsDetail(doc), lists: doc.active_lists ?? [], domain: doc.domain,
  source: SOURCES.metricsPage + id,
});

export function readCode(doc, id) {
  if (doc.source_status?.status === "n/a") return missing("no repositories in the metrics");
  const c = doc.community?.contributors;
  return {
    status: metricsStatus(doc), detail: metricsDetail(doc), vcs: doc.vcs,
    commits: (doc.totals?.commits ?? 0) - (doc.totals?.bot_commits ?? 0),
    botCommits: doc.totals?.bot_commits ?? 0, committers: doc.totals?.committers ?? 0,
    prsOpened: doc.totals?.prs_opened, prsMerged: doc.totals?.prs_merged,
    absenceFactor: c?.absence_factor ?? null, active: c?.active ?? {}, newPeople: c?.new ?? {},
    source: SOURCES.metricsPage + id,
  };
}

const metricsDate = (name) => changed[`${SOURCES.metrics}${name}`] ?? null;

/** Why a metrics file is an old copy, or null. */
export function oldCopy(name) {
  const why = notRefreshed[`${SOURCES.metrics}${name}`];
  return why ? `the newest copy could not be downloaded (${why})` : null;
}

/** What was read from a metrics file, with its date. An old copy is incomplete. */
function fromMetrics(name, found) {
  const old = oldCopy(name);
  const dated = { ...found, asOf: metricsDate(name) };
  return old && found.status !== "missing" ? { ...dated, status: "degraded", detail: [found.detail, old].filter(Boolean).join("; ") } : dated;
}

const readers = (id) => ({
  async reports() {
    const got = await moduleFile(`${SOURCES.reportHistory}${id}.json`, REPORT_HISTORY_SCHEMA, "Board reports have not been collected for this project");
    // The minutes are only as new as the last meeting in them.
    return got.doc ? { ...got, asOf: got.doc.covers.to } : got;
  },
  async roster() {
    const c = (await loadCommittees()).find((x) => x.id === id);
    return c ? fromMetrics("_cache/committees.json", readRoster(c)) : missing("not in the committee list");
  },
  releases: async () => fromMetrics("_cache/releases.json", readReleases(await loadReleases(), id)),
  lists: async () => fromMetrics(`${id}.json`, readLists(await json(`${SOURCES.metrics}${id}.json`), id)),
  async code() {
    try {
      return fromMetrics(`${id}_git.json`, readCode(await json(`${SOURCES.metrics}${id}_git.json`), id));
    } catch (e) {
      if (e.message !== "HTTP 404") throw e;
      return missing("no repositories in the metrics"); // normal for a project without them
    }
  },
  activity: () => moduleFile(`${SOURCES.listActivity}${id}.json`, LIST_ACTIVITY_SCHEMA, "list mail has not been collected for this project"),
  reviews: () => moduleFile(`${SOURCES.codeReviews}${id}.json`, CODE_REVIEWS_SCHEMA, "reviews have not been collected for this project"),
  channels: () => moduleFile(`${SOURCES.channels}${id}.json`, CHANNELS_SCHEMA, "published versions have not been collected for this project"),
  people: () => moduleFile(`${SOURCES.rosterChanges}${id}.json`, ROSTER_CHANGES_SCHEMA, "chair and roster changes have not been collected for this project"),
  website: () => moduleFile(`${SOURCES.siteLinks}${id}.json`, SITE_LINKS_SCHEMA, "website links have not been collected for this project"),
  releaseChecks: () => moduleFile(`${SOURCES.releaseChecks}${id}.json`, RELEASE_CHECKS_SCHEMA, "release checks have not been collected for this project"),
});

/**
 * All public evidence about one project, in the shape questions.js reads.
 * `arrived(key, evidence)` is called for each source as soon as it is there.
 */
export async function loadEvidence(id, today, arrived = () => {}) {
  const all = await Promise.all(Object.entries(readers(id)).map(async ([key, read]) => {
    const got = await attempt(read);
    arrived(key, got);
    return [key, got];
  }));
  return { today, ...Object.fromEntries(all) };
}
