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
 * A Director's own settings. Self-contained: it is told which numbers exist, and
 * the one thing it reads is the settings file. A value it cannot use is
 * reported and the default applies, so a mistake never changes a check in silence.
 *
 * `limits` maps each name to { value, min, max, part?, means }. A number is
 * whole unless `part` is set.
 */
const FILE = "settings/my-settings.json";
/** cacheDir says where collected data is kept. Only the Python side needs it: see access/cache_folder.py. */
const KEYS = ["limits", "cacheDir"];
const isObject = (x) => typeof x === "object" && x !== null && !Array.isArray(x);
const defaults = (limits) => Object.fromEntries(Object.entries(limits).map(([name, l]) => [name, l.value]));

/** The values a limit can take, in words. */
const range = (l) => `${l.part ? "number" : "whole number"} from ${l.min} to ${l.max}`;
const fits = (x, l) => typeof x === "number" && x >= l.min && x <= l.max && (l.part || Number.isInteger(x));

/** @returns {{limits: object, changed: string[], problems: string[]}} */
export function readSettings(doc, limits) {
  const got = { limits: defaults(limits), changed: [], problems: [] };
  if (!isObject(doc) || ("limits" in doc && !isObject(doc.limits))) {
    got.problems.push(`${FILE} does not have the layout of the example, so every limit is at its default.`);
    return got;
  }
  for (const key of Object.keys(doc)) {
    if (!KEYS.includes(key)) got.problems.push(`"${key}" is not a known part of ${FILE}, so it has no effect.`);
  }
  for (const [name, value] of Object.entries(doc.limits ?? {})) {
    if (!Object.hasOwn(limits, name)) {
      got.problems.push(`"${name}" is not the name of a limit, so it has no effect.`);
    } else if (!fits(value, limits[name])) {
      got.problems.push(`${name} must be a ${range(limits[name])}, not ${JSON.stringify(value)}. The default, ${limits[name].value}, is used.`);
    } else if (value !== limits[name].value) {
      got.limits[name] = value;
      got.changed.push(name);
    }
  }
  return got;
}

/** Read the file at `url`. No file means the defaults. Anything else that goes wrong is a problem to show. */
export async function loadSettings(url, limits, get = fetch) {
  const none = readSettings({}, limits);
  const failed = (why) => ({ ...none, problems: [`${FILE} could not be read (${why}), so every limit is at its default.`] });
  try {
    const r = await get(url, { cache: "no-store" });
    if (r.status === 404) return none;
    if (!r.ok) return failed(`HTTP ${r.status}`);
    return readSettings(await r.json(), limits);
  } catch (e) {
    return failed(e.message);
  }
}
