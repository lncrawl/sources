// @ts-check
'use strict';

/**
 * What to offer at the cursor, and what to say about a word: the keys and values of the schema,
 * the names a `{placeholder}` can hold, and the pipes a document or its base declares.
 *
 * Nothing here needs VS Code, so it runs under plain node for its test.
 */

const { ITEM, describe, keysAt, keysOf, locate, valuesAt } = require('./schema');

/** @typedef {import('./schema').SchemaNode} SchemaNode */

/**
 * Names a definition gets from what it extends.
 * @typedef {{ pipes: string[], vars: string[], bases?: string[] }} Inherited
 * `bases` are the documents it could extend.
 */

/**
 * @typedef {{
 *   label: string,
 *   kind: 'property' | 'value' | 'function' | 'variable' | 'reference',
 *   insert: string,
 *   snippet?: boolean,     whether `insert` holds tab stops
 *   filter?: string,       what is matched against the typed word, if not the label
 *   detail?: string,
 *   documentation?: string,
 *   again?: boolean,       whether to ask again right after it is inserted
 * }} Suggestion
 */

/** Fields every chapter has, besides those the definition reads itself. */
const CHAPTER_FIELDS = ['id', 'url', 'title', 'volume'];

/** Keys whose text is a selector, a pattern or a file, where a brace means something else. */
const NOT_TEMPLATES = ['css', 'json', 'regex', 'attr', 'pipe', 'pipes', 'hooks'];

/**
 * Names under `pipes` or `vars`, of the document itself and of its base.
 * @param {Inherited} inherited
 * @param {string[]} lines
 * @param {'pipes' | 'vars'} key
 */
function namesIn(inherited, lines, key) {
  return [...new Set([...keysOf(lines, [key]), ...inherited[key]])];
}

/**
 * What a placeholder being typed at a position can name, or null outside of one.
 * @param {SchemaNode} root
 * @param {Inherited} inherited
 * @param {string[]} lines
 * @param {number} row
 * @param {number} column
 * @returns {{ options: string[], start: number } | null}
 */
function placeholderAt(root, inherited, lines, row, column) {
  const templates = root['x-templates'];
  const before = lines[row].slice(0, column);
  const open = /\{([\w.-]*)((?:\|\w*)*)$/.exec(before);
  if (!templates || !open) return null;

  // Outside of a text, a brace opens a mapping
  const found = locate(lines, row, open.index);
  if (!found || found.expects !== 'value') return null;
  if (!found.quoted && found.start >= open.index) return null;
  const { path } = found;
  if (path.some((key) => NOT_TEMPLATES.includes(key))) return null;

  const [, name, filters] = open;
  if (filters) return { options: templates.filters, start: before.lastIndexOf('|') + 1 };

  const dot = name.indexOf('.');
  const start = open.index + 1 + dot + 1;
  if (dot >= 0) {
    const fields = path.indexOf('fields') + 1;
    /** @type {Record<string, () => string[]>} */
    const names = {
      vars: () => namesIn(inherited, lines, 'vars'),
      chapter: () => [...CHAPTER_FIELDS, ...keysOf(lines, ['toc', 'items', 'fields'])],
      item: () => (fields ? keysOf(lines, path.slice(0, fields), row) : []),
    };
    const options = names[name.slice(0, dot)]?.() ?? [];
    return { options: [...new Set(options)], start };
  }

  const stage = templates.stages[path[0]] ? path[0] : 'var';
  const roots = new Set(templates.stages[stage]);
  if (path.includes('paginate')) {
    templates.paginate.forEach((root) => roots.add(root));
  } else if (lines.some((line) => /\bpaginate:/.test(line))) {
    roots.add('page');
  }
  if (path.includes('fields')) templates.fields.forEach((root) => roots.add(root));
  if (path[0] === 'vars') roots.delete('vars');
  const options = [...roots].map((root) =>
    ['vars', 'chapter', 'item'].includes(root) ? `${root}.` : root
  );
  return { options, start };
}

/**
 * Whether a path leads to an entry of a pipe.
 * @param {string[]} path
 */
function isStep(path) {
  if (path[path.length - 1] !== ITEM) return false;
  return path[path.length - 2] === 'pipe' || (path[0] === 'pipes' && path.length === 3);
}

/**
 * Pipes that have a name, where one of them can go.
 * @param {Inherited} inherited
 * @param {string[]} lines
 * @param {string[]} path
 */
function pipesAt(inherited, lines, path) {
  if (!isStep(path) && path[path.length - 1] !== 'pipe') return [];
  const own = path[0] === 'pipes' ? path[1] : undefined;
  return namesIn(inherited, lines, 'pipes').filter((name) => name !== own);
}

/**
 * @param {import('./schema').KeyOption} option
 * @param {boolean} flow
 * @param {boolean} step
 */
function insertText({ key, shape }, flow, step) {
  // Most steps take a pattern, where double quotes would need every \ twice
  if (step) return `${key}: '$1'`;
  if (flow || shape === 'scalar') return `${key}: `;
  if (shape === 'extractor') return `${key}: { css: "$1" }`;
  return `${key}:\n  $0`;
}

/**
 * What can be written at a position, and the column the word being replaced starts at.
 * @param {SchemaNode} schema
 * @param {Inherited} inherited
 * @param {string[]} lines
 * @param {number} row
 * @param {number} column
 * @param {string} [trigger] The character that asked, if one did
 * @returns {{ start: number, items: Suggestion[] } | null}
 */
function complete(schema, inherited, lines, row, column, trigger) {
  const template = placeholderAt(schema, inherited, lines, row, column);
  if (template) {
    const end = lines[row][column] === '}' ? '' : '}';
    return {
      start: template.start,
      items: template.options.map((name) => ({
        label: name,
        kind: 'variable',
        insert: name.endsWith('.') ? name : name + end,
        again: name.endsWith('.'),
      })),
    };
  }

  const found = locate(lines, row, column);
  if (!found || found.quoted) return null;
  const { path, expects, start, flow, used } = found;
  const isItem = !flow && /-\s+$/.test(lines[row].slice(0, start));
  // Indenting a line is not a question about what can go there
  if (trigger === ' ' && expects === 'key' && !flow && !isItem) return null;

  const step = isStep(path);
  /** @type {Suggestion[]} */
  const items = [];
  if (expects === 'value' && path.length === 1 && path[0] === 'extends') {
    for (const base of inherited.bases || []) {
      items.push({ label: base, kind: 'reference', detail: 'base', insert: base });
    }
    return { start, items };
  }
  if (expects === 'value' || isItem) {
    for (const name of pipesAt(inherited, lines, path)) {
      items.push({ label: name, kind: 'reference', detail: 'named pipe', insert: name });
    }
    for (const { value, description } of valuesAt(schema, path)) {
      items.push({
        label: value,
        kind: step ? 'function' : 'value',
        documentation: description,
        insert: value,
      });
    }
  }
  if (expects === 'key' || step) {
    for (const option of keysAt(schema, path)) {
      if (used.includes(option.key)) continue;
      const text = insertText(option, flow, step);
      items.push({
        // A step can be offered on its own as well
        label: step ? `${option.key}: ...` : option.key,
        filter: option.key,
        kind: step ? 'function' : 'property',
        documentation: option.description,
        insert: expects === 'value' ? `{ ${text} }` : text,
        snippet: true,
        again: !step,
      });
    }
  }
  return { start, items };
}

/**
 * What the schema says about the word at a position.
 * @param {SchemaNode} schema
 * @param {string[]} lines
 * @param {number} row
 * @param {number} column Where the word starts
 * @param {string} word
 * @returns {string | undefined}
 */
function describeWord(schema, lines, row, column, word) {
  const found = locate(lines, row, column);
  if (!found) return undefined;
  const { path, expects } = found;
  if (expects === 'key') {
    const text = describe(schema, [...path, word]);
    if (text || !isStep(path)) return text;
  }
  if (!isStep(path)) return undefined;
  return valuesAt(schema, path).find(({ value }) => value === word)?.description;
}

module.exports = { complete, describeWord };
