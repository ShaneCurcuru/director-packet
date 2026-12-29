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
 * Turns tokens.json into the two things that repeat its values:
 *
 * - a CSS file of --dp- properties, for each module that has pages
 * - the block of values at the top of DESIGN.md
 *
 *     node design/build.js packet/tokens.css [more.css ...]
 *
 * No packages needed. Self-contained: this folder reads nothing outside it.
 */

import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const file = (name) => new URL(name, import.meta.url);
export const readTokens = () => JSON.parse(readFileSync(file("tokens.json"), "utf8"));

/** Every token as {path, type, value}, with references replaced by values. */
export function flatten(tokens) {
  const raw = new Map();
  (function walk(node, path, type) {
    type = node.$type ?? type;
    if ("$value" in node) return raw.set(path.join("."), { type, value: node.$value });
    for (const [k, v] of Object.entries(node)) if (!k.startsWith("$")) walk(v, [...path, k], type);
  })(tokens, []);

  const resolve = (v, seen = []) => {
    if (typeof v === "string" && v.startsWith("{")) {
      const path = v.slice(1, -1);
      if (!raw.has(path) || seen.includes(path)) throw new Error(`Bad reference: ${v}`);
      return resolve(raw.get(path).value, [...seen, path]);
    }
    if (v && typeof v === "object" && !Array.isArray(v)) {
      return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, resolve(x, seen)]));
    }
    return v;
  };
  return [...raw].map(([path, { type, value }]) => ({ path, type, value: resolve(value) }));
}

const size = (d) => (d.value === 0 ? "0" : `${d.value}${d.unit}`);
const color = (c) => ("alpha" in c ? `rgb(${c.components.map((n) => Math.round(n * 255)).join(" ")} / ${c.alpha})` : c.hex);
const family = (f) => [f].flat().map((n) => (/\s/.test(n) ? `"${n}"` : n)).join(", ");
const CSS = {
  color, dimension: size, fontFamily: family, fontWeight: String,
  typography: (t) => `${t.fontWeight} ${size(t.fontSize)}/${t.lineHeight} ${family(t.fontFamily)}`,
};

/** One property for each token. A role that has a light and a dark value becomes a single property. */
export function css(tokens) {
  const all = flatten(tokens).filter((t) => !t.path.startsWith("palette."));
  const byPath = new Map(all.map((t) => [t.path, t.value]));
  const lines = [];
  for (const { path, type, value } of all) {
    if (/^(colors|shadow)\.dark\./.test(path)) continue;
    const other = byPath.get(path.replace(".light.", ".dark."));
    const name = `--dp-${path.replace(/^colors\.light\./, "").replace("shadow.light", "shadow").replaceAll(".", "-")}`;
    const text = type === "color" ? `light-dark(${color(value)}, ${color(other)})`
      // Both themes share the shadow's shape. Only its color differs.
      : type === "shadow" ? `${["offsetX", "offsetY", "blur", "spread"].map((k) => size(value[k])).join(" ")} light-dark(${color(value.color)}, ${color(other.color)})`
        : CSS[type](value);
    lines.push(`  ${name}: ${text};`);
  }
  return `/* Copyright 2026 Shane Curcuru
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
 *
 * Generated from design/tokens.json by design/build.js. Do not edit. */
:root {
  color-scheme: light dark;
${lines.join("\n")}
}
`;
}

/** DESIGN.md with the values in its top block replaced. The components list there is written by hand. */
export function designDoc(tokens, doc) {
  const values = new Map(flatten(tokens).map((t) => [t.path, t.value]));
  const out = [];
  const group = (node, path) => {
    for (const [k, v] of Object.entries(node)) {
      if (k.startsWith("$")) continue;
      const here = [...path, k];
      const pad = "  ".repeat(path.length);
      if (!("$value" in v)) {
        out.push(`${pad}${k}:`);
        group(v, here);
        continue;
      }
      const x = values.get(here.join("."));
      if (x.fontFamily) {
        out.push(`${pad}${k}:`, `${pad}  fontFamily: ${x.fontFamily.join(", ")}`, `${pad}  fontSize: ${size(x.fontSize)}`,
          `${pad}  fontWeight: ${x.fontWeight}`, `${pad}  lineHeight: ${x.lineHeight}`);
      } else out.push(`${pad}${k}: ${x.hex ? `"${x.hex}"` : size(x)}`);
    }
  };
  for (const name of ["colors", "typography", "rounded", "spacing"]) {
    out.push(`${name}:`);
    group(tokens[name], [name]);
  }
  return doc.replace(/^colors:\n[\s\S]*?^(?=components:)/m, () => `${out.join("\n")}\n`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const tokens = readTokens();
  for (const target of process.argv.slice(2)) writeFileSync(target, css(tokens));
  writeFileSync(file("DESIGN.md"), designDoc(tokens, readFileSync(file("DESIGN.md"), "utf8")));
}
