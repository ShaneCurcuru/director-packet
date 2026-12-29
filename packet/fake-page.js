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

/** Just enough of a page for tests to build sections and read them back. Tests only. */
class Node {
  static ELEMENT_NODE = 1;
}
class Element extends Node {
  nodeType = 1;
  className = "";
  id = "";
  open = false;
  href = "";
  title = "";
  onclick = null;
  children = [];
  attributes = {};
  constructor(tag) { super(); this.tag = tag; }
  replaceChildren(...c) { this.children = c; }
  setAttribute(k, v) { this.attributes[k] = v; }
}
globalThis.Node = Node;
globalThis.document = {
  createElement: (tag) => new Element(tag),
  createTextNode: (text) => ({ nodeType: 3, text }),
};

export const textOf = (n) => (n.children ? n.children.map(textOf).join(" ") : n.text ?? String(n));
export const all = (n, tag) => (n.children ?? []).flatMap((c) => [...(c.tag === tag ? [c] : []), ...all(c, tag)]);
