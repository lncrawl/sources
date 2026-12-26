// @ts-check
'use strict';

/**
 * What the layout of the repository says, read straight from its files: which folder a document
 * is in, what it extends, and where a name is declared.
 *
 * Nothing here needs VS Code, so it runs under plain node for its test.
 */

const fs = require('fs');
const path = require('path');

/** Folders that hold definitions. A document in `base` serves no site itself. */
const FOLDERS = ['specs', 'disabled', 'base'];
const EXTENDS = /^extends:\s*["']?([^\s"'#]+)/m;
/** The interpreter gives up beyond this, so there is no point in reading further. */
const MAX_DEPTH = 8;

/**
 * The folder of the repository a definition is in, or null for any other file.
 * @param {string} root
 * @param {string} file
 * @returns {string | null}
 */
function folderOf(root, file) {
  const parts = path.relative(root, file).split(path.sep);
  if (parts.length !== 2 || !parts[1].endsWith('.yaml')) return null;
  return FOLDERS.includes(parts[0]) ? parts[0] : null;
}

/**
 * The document a text extends, as it is written there.
 * @param {string} text
 * @returns {string | null}
 */
function extendsOf(text) {
  const found = EXTENDS.exec(text);
  return found ? found[1] : null;
}

/**
 * @param {string} file
 * @returns {string | null}
 */
function read(file) {
  try {
    return fs.readFileSync(file, 'utf8');
  } catch {
    return null;
  }
}

/**
 * The files a text extends, nearest first.
 * @param {string} root
 * @param {string} text
 * @returns {string[]}
 */
function ancestors(root, text) {
  /** @type {string[]} */
  const found = [];
  let reference = extendsOf(text);
  while (reference && found.length < MAX_DEPTH) {
    const file = path.resolve(root, reference);
    // A definition must not reach outside of the repository.
    if (path.relative(root, file).startsWith('..') || found.includes(file)) break;
    const parent = read(file);
    if (parent === null) break;
    found.push(file);
    reference = extendsOf(parent);
  }
  return found;
}

/**
 * The definitions of the sites that extend a base, however far up.
 * @param {string} root
 * @param {string} baseFile
 * @returns {string[]}
 */
function usersOf(root, baseFile) {
  const wanted = path.resolve(baseFile);
  /** @type {string[]} */
  const users = [];
  let names;
  try {
    names = fs.readdirSync(path.join(root, 'specs'));
  } catch {
    return users;
  }
  for (const name of names.sort()) {
    if (!name.endsWith('.yaml')) continue;
    const file = path.join(root, 'specs', name);
    const text = read(file);
    if (text !== null && ancestors(root, text).includes(wanted)) users.push(file);
  }
  return users;
}

/**
 * The line a name is declared on under a top-level key such as `pipes`, or -1.
 * @param {string} text
 * @param {string} section
 * @param {string} name
 * @returns {number}
 */
function declarationLine(text, section, name) {
  const lines = text.split(/\r?\n/);
  let inside = false;
  let indent = -1;
  for (let row = 0; row < lines.length; row++) {
    const line = lines[row];
    if (/^\S/.test(line)) {
      inside = line.startsWith(`${section}:`);
      indent = -1;
      continue;
    }
    if (!inside) continue;
    const found = /^(\s+)([A-Za-z_][\w.-]*)\s*:/.exec(line);
    if (!found) continue;
    // Only the names directly under the section, not what they hold.
    if (indent < 0) indent = found[1].length;
    if (found[1].length === indent && found[2] === name) return row;
  }
  return -1;
}

/**
 * The names declared directly under a top-level key such as `pipes`.
 * @param {string} text
 * @param {string} section
 * @returns {string[]}
 */
function namesUnder(text, section) {
  /** @type {string[]} */
  const names = [];
  let inside = false;
  let indent = -1;
  for (const line of text.split(/\r?\n/)) {
    if (/^\S/.test(line)) {
      inside = line.startsWith(`${section}:`);
      indent = -1;
      continue;
    }
    if (!inside) continue;
    const found = /^(\s+)([A-Za-z_][\w.-]*)\s*:/.exec(line);
    if (!found) continue;
    if (indent < 0) indent = found[1].length;
    if (found[1].length === indent) names.push(found[2]);
  }
  return names;
}

/**
 * The pipes and vars a text gets from what it extends, and the bases it could extend.
 * @param {string} root
 * @param {string} text
 * @returns {{ pipes: string[], vars: string[], bases: string[] }}
 */
function inherited(root, text) {
  /** @type {Set<string>} */
  const pipes = new Set();
  /** @type {Set<string>} */
  const vars = new Set();
  for (const parent of ancestors(root, text)) {
    const content = read(parent) || '';
    namesUnder(content, 'pipes').forEach((name) => pipes.add(name));
    namesUnder(content, 'vars').forEach((name) => vars.add(name));
  }
  /** @type {string[]} */
  let bases = [];
  try {
    bases = fs
      .readdirSync(path.join(root, 'base'))
      .filter((name) => name.endsWith('.yaml'))
      .sort()
      .map((name) => `base/${name}`);
  } catch {
    // No bases to offer
  }
  return { pipes: [...pipes], vars: [...vars], bases };
}

/**
 * Where a pipe or a var is declared: in the text itself, or in what it extends.
 * @param {string} root
 * @param {string} file
 * @param {string} text
 * @param {'pipes' | 'vars'} section
 * @param {string} name
 * @returns {{ file: string, line: number } | null}
 */
function findDeclaration(root, file, text, section, name) {
  const own = declarationLine(text, section, name);
  if (own >= 0) return { file, line: own };
  for (const parent of ancestors(root, text)) {
    const line = declarationLine(read(parent) || '', section, name);
    if (line >= 0) return { file: parent, line };
  }
  return null;
}

/**
 * The top-level key a line belongs to.
 * @param {string[]} lines
 * @param {number} row
 * @returns {string | null}
 */
function sectionAt(lines, row) {
  for (let index = row; index >= 0; index--) {
    const found = /^([A-Za-z_][\w.-]*)\s*:/.exec(lines[index]);
    if (found) return found[1];
  }
  return null;
}

/** What a new base starts as. It passes the checks, and reads nothing useful until it is filled in. */
const NEW_BASE_TEXT = `# Which theme or engine this describes, and how to recognise a site that uses it.
spec: 1

novel:
  title: { css: "h1" }
  cover: { css: ".cover img", attr: [data-src, src] }
  authors: { css: ".author a", all: true }
  synopsis: { css: ".summary" }

toc:
  # The chapter list is on the novel page. Name another address if it is not.
  request:
    from:
      - page: novel
  items:
    css: ".chapter-list a"
    fields:
      title: {}
      url: { attr: href }

chapter:
  body:
    css: ".chapter-content"
`;

module.exports = {
  FOLDERS,
  NEW_BASE_TEXT,
  ancestors,
  declarationLine,
  extendsOf,
  findDeclaration,
  folderOf,
  inherited,
  namesUnder,
  sectionAt,
  usersOf,
};
