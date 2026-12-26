// @ts-check
'use strict';

/**
 * Where the cursor is in a definition, and what the schema allows there.
 *
 * It reads lines and does not parse YAML, because the document is broken most of the time while
 * someone types. Nothing here needs VS Code, so it runs under plain node for its test.
 */

/**
 * The part of JSON Schema that the schema of a definition uses.
 * @typedef {{
 *   $ref?: string,
 *   $defs?: Record<string, SchemaNode>,
 *   type?: string,
 *   enum?: string[],
 *   const?: string,
 *   examples?: string[],
 *   description?: string,
 *   anyOf?: SchemaNode[],
 *   items?: SchemaNode,
 *   properties?: Record<string, SchemaNode>,
 *   additionalProperties?: boolean | SchemaNode,
 *   'x-templates'?: {
 *     stages: Record<string, string[]>,
 *     paginate: string[],
 *     fields: string[],
 *     filters: string[],
 *   },
 * }} SchemaNode
 */

/**
 * @typedef {{
 *   path: string[],            keys leading to the cursor, `[]` for an item of a list
 *   expects: 'key' | 'value',  whether a key or a value goes at the cursor
 *   start: number,             zero-based column where the word being typed starts
 *   flow: boolean,             whether the cursor is inside `{ }` or `[ ]`
 *   quoted: boolean,           whether the cursor is inside a quoted text
 *   used: string[],            keys that the mapping at the cursor already has
 * }} SpecContext
 */

const ITEM = '[]';
const LINE = /^(\s*)(- +)?(?:([\w.$-]+|"[^"]*"|'[^']*')\s*:(?=\s|$))?/;

/** @param {string} text */
function unquote(text) {
  return text.trim().replace(/^(["'])(.*)\1$/, '$2');
}

/**
 * @param {string} text
 * @returns {{ dash: number | null, indent: number, key: string | null } | null}
 */
function parseLine(text) {
  if (!text.trim() || text.trimStart().startsWith('#')) return null;
  const [, space, dash, key] = /** @type {RegExpExecArray} */ (LINE.exec(text));
  return {
    dash: dash ? space.length : null,
    indent: space.length + (dash ? dash.length : 0),
    key: key ? unquote(key) : null,
  };
}

/**
 * Keys of the mappings around a line that holds something at `indent`.
 * @param {string[]} lines
 * @param {number} row
 * @param {number} indent
 * @returns {string[]}
 */
function blockPath(lines, row, indent) {
  /** @type {string[]} */
  const path = [];
  let limit = indent;
  // The dashes of a list may stand right below its key, without extra indentation.
  let inList = false;

  const enterList = (/** @type {number} */ dash) => {
    path.unshift(ITEM);
    limit = dash;
    inList = true;
  };

  const current = parseLine(lines[row]);
  if (current && current.dash !== null && current.dash < limit) enterList(current.dash);

  for (let i = row - 1; i >= 0 && (limit > 0 || inList); i--) {
    const line = parseLine(lines[i]);
    if (!line) continue;
    if (line.dash !== null) {
      if (line.key && line.indent < limit) {
        path.unshift(line.key);
        enterList(line.dash);
      } else if (line.dash < limit) {
        enterList(line.dash);
      }
    } else if (line.key && (line.indent < limit || (inList && line.indent === limit))) {
      path.unshift(line.key);
      limit = line.indent;
      inList = false;
    }
  }
  return path;
}

/**
 * Keys of the block mapping that has `row` in it at `indent`.
 * @param {string[]} lines
 * @param {number} row
 * @param {number} indent
 */
function blockSiblings(lines, row, indent) {
  /** @type {string[]} */
  const keys = [];
  for (const step of [-1, 1]) {
    for (let i = row + step; i >= 0 && i < lines.length; i += step) {
      const line = parseLine(lines[i]);
      if (!line) continue;
      if (line.indent < indent) break;
      if (step === 1 && line.dash !== null && line.dash < indent) break;
      if (line.indent === indent && line.key) keys.push(line.key);
      if (step === -1 && line.dash !== null && line.dash < indent) break;
    }
  }
  return keys;
}

/**
 * What goes at a position of a definition, or null inside a comment.
 * @param {string[]} lines
 * @param {number} row
 * @param {number} column
 * @returns {SpecContext | null}
 */
function locate(lines, row, column) {
  const before = lines[row].slice(0, column);
  if (before.trimStart().startsWith('#')) return null;

  const [prefix, space, dash = '', key] = /** @type {RegExpExecArray} */ (LINE.exec(before));
  const indent = space.length + dash.length;
  const path = blockPath(lines, row, indent);

  if (!key) {
    // A list item that is not a mapping, or the start of a key
    if (/^[\w.$-]*$/.test(before.slice(indent))) {
      const used = blockSiblings(lines, row, indent);
      return { path, expects: 'key', start: indent, flow: false, quoted: false, used };
    }
  } else {
    path.push(unquote(key));
  }

  /** @type {{ list: boolean, key: string | null, used: string[], start: number }[]} */
  const frames = [];
  let start = prefix.length;
  let quote = '';
  for (let i = prefix.length; i < before.length; i++) {
    const char = before[i];
    const frame = frames[frames.length - 1];
    if (quote) {
      if (char === '\\' && quote === '"') i++;
      else if (char === quote) quote = '';
    } else if (char === '#' && /\s/.test(before[i - 1] ?? ' ')) {
      return null;
    } else if (char === '"' || char === "'") {
      // An apostrophe in the middle of a plain text does not open a quote
      if (!before.slice(start, i).trim()) quote = char;
    } else if (char === '{' || char === '[') {
      if (before.slice(start, i).trim()) continue;
      if (frame) path.push(frame.list ? ITEM : (frame.key ?? ''));
      frames.push({ list: char === '[', key: null, used: [], start: i + 1 });
      start = i + 1;
    } else if (!frame) {
      continue;
    } else if (char === '}' || char === ']') {
      frames.pop();
      if (frames.length) path.pop();
      start = i + 1;
    } else if (char === ',') {
      frame.key = null;
      start = i + 1;
    } else if (
      char === ':' &&
      !frame.list &&
      frame.key === null &&
      /\s|^$/.test(before[i + 1] ?? '')
    ) {
      frame.key = unquote(before.slice(start, i));
      frame.used.push(frame.key);
      start = i + 1;
    }
  }
  const quoted = quote !== '';
  while (start < before.length && before[start] === ' ') start++;

  const frame = frames[frames.length - 1];
  if (!frame) return { path, expects: 'value', start, flow: false, quoted, used: [] };
  if (frame.list) path.push(ITEM);
  else if (frame.key !== null) path.push(frame.key);
  const expects = frame.list || frame.key !== null ? 'value' : 'key';
  return { path, expects, start, flow: true, quoted, used: frame.used };
}

/**
 * Keys that the document itself has in the block mapping at `path`, above line `end`.
 * @param {string[]} lines
 * @param {string[]} path
 * @param {number} [end]
 */
function keysOf(lines, path, end = lines.length) {
  /** @type {string[]} */
  const keys = [];
  const wanted = path.join('\n');
  for (let row = 0; row < end; row++) {
    const line = parseLine(lines[row]);
    if (!line || !line.key) continue;
    if (blockPath(lines, row, line.indent).join('\n') === wanted) keys.push(line.key);
  }
  return keys;
}

/**
 * The alternatives a node allows, with references followed.
 * @param {SchemaNode} root
 * @param {SchemaNode} [node]
 * @returns {SchemaNode[]}
 */
function alternatives(root, node) {
  if (!node) return [];
  if (node.$ref) return alternatives(root, root.$defs?.[node.$ref.replace('#/$defs/', '')]);
  if (node.anyOf) return node.anyOf.flatMap((option) => alternatives(root, option));
  return [node];
}

/**
 * @param {SchemaNode} node
 * @param {string} key
 * @returns {SchemaNode | undefined}
 */
function child(node, key) {
  if (key === ITEM) return node.items;
  if (node.properties?.[key]) return node.properties[key];
  return typeof node.additionalProperties === 'object' ? node.additionalProperties : undefined;
}

/**
 * The schema nodes at a path, before following references.
 * @param {SchemaNode} root
 * @param {string[]} path
 * @returns {SchemaNode[]}
 */
function nodesAt(root, path) {
  /** @type {SchemaNode[]} */
  let nodes = [root];
  for (const key of path) {
    nodes = /** @type {SchemaNode[]} */ (
      nodes
        .flatMap((node) => alternatives(root, node))
        .map((node) => child(node, key))
        .filter((node) => node !== undefined)
    );
  }
  return nodes;
}

/**
 * @typedef {{ key: string, description?: string, shape: 'scalar' | 'block' | 'extractor' }} KeyOption
 * `shape` is what its value looks like: a list or mapping of its own, or one extractor.
 */

/**
 * @param {SchemaNode} root
 * @param {string[]} path
 * @returns {KeyOption[]}
 */
function keysAt(root, path) {
  /** @type {Map<string, KeyOption>} */
  const options = new Map();
  for (const node of nodesAt(root, path)) {
    for (const { properties = {} } of alternatives(root, node)) {
      for (const [key, value] of Object.entries(properties)) {
        const kinds = alternatives(root, value).filter((kind) => kind.type !== 'null');
        const isScalar = kinds.some((kind) => kind.type !== 'object' && kind.type !== 'array');
        const isExtractor = kinds.some((kind) => kind.properties?.css && kind.properties.attr);
        options.set(key, {
          key,
          description: value.description,
          shape: isExtractor ? 'extractor' : isScalar ? 'scalar' : 'block',
        });
      }
    }
  }
  return [...options.values()];
}

/**
 * @param {SchemaNode} root
 * @param {string[]} path
 * @returns {{ value: string, description?: string }[]}
 */
function valuesAt(root, path) {
  /** @type {Map<string, { value: string, description?: string }>} */
  const values = new Map();
  const add = (/** @type {string} */ value, /** @type {string} */ description) => {
    if (!values.has(value)) values.set(value, { value, description });
  };
  for (const node of nodesAt(root, path)) {
    (node.examples || []).forEach((value) => add(value));
    for (const kind of alternatives(root, node)) {
      if (kind.const) add(kind.const, kind.description);
      (kind.enum || []).forEach((value) => add(value));
      (kind.examples || []).forEach((value) => add(value));
      if (kind.type === 'boolean') ['true', 'false'].forEach((value) => add(value));
    }
  }
  return [...values.values()];
}

/**
 * @param {SchemaNode} root
 * @param {string[]} path
 * @returns {string | undefined}
 */
function describe(root, path) {
  return nodesAt(root, path).find((node) => node.description)?.description;
}

module.exports = { ITEM, describe, keysAt, keysOf, locate, valuesAt };
