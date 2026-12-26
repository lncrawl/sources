// @ts-check
'use strict';

/**
 * Checks the parts that need no editor: `node test/run.js` from the folder of the extension.
 * It reads the definitions of this repository, so it also says when one of them gets a colour
 * it should not.
 */

const assert = require('assert');
const fs = require('fs');
const path = require('path');

const { complete, describeWord } = require('../lib/complete');
const repo = require('../lib/repo');
const { TOKEN_TYPES, tokenize } = require('../lib/tokens');

const root = path.resolve(__dirname, '..', '..', '..', '..');

/**
 * The coloured pieces of one line, as `text=type`.
 * @param {string} text
 * @param {number} [row]
 */
function colours(text, row = 0) {
  const lines = text.split('\n');
  return tokenize(text)
    .filter((token) => token.line === row)
    .map((token) => `${lines[row].slice(token.start, token.start + token.length)}=${token.type}`);
}

// ---- colours ----

assert.deepStrictEqual(colours('novel:'), ['novel=stageKey']);
assert.deepStrictEqual(colours('  title: { css: ".post-title h1", attr: href }'), [
  'css=extractorKey',
  '.post-title=cssClass',
  'h1=cssTag',
  'attr=extractorKey',
]);
assert.deepStrictEqual(colours('    css: "#rating[data-novel-id] > a:not(.x)"'), [
  'css=extractorKey',
  '#rating=cssId',
  '[data-novel-id]=cssAttribute',
  '>=cssOperator',
  'a=cssTag',
  ':not=cssPseudo',
  '.x=cssClass',
]);
// Without quotes a selector ends with the line, or inside braces with the brace.
assert.deepStrictEqual(colours('    css: div.reading-content'), [
  'css=extractorKey',
  'div=cssTag',
  '.reading-content=cssClass',
]);
assert.deepStrictEqual(colours('  synopsis: { css: .desc-text }'), [
  'css=extractorKey',
  '.desc-text=cssClass',
]);
assert.deepStrictEqual(colours('    get: "{origin}/s?q={query|lower|plus}"'), [
  'get=requestKey',
  '{=placeholderMark',
  'origin=placeholder',
  '}=placeholderMark',
  '{=placeholderMark',
  'query=placeholder',
  '|=placeholderMark',
  'lower=filter',
  '|=placeholderMark',
  'plus=filter',
  '}=placeholderMark',
]);
assert.deepStrictEqual(colours('  title: { pipe: [{ strip_tags: [span] }, text, trim] }'), [
  'pipe=extractorKey',
  'strip_tags=step',
  'text=step',
  'trim=step',
]);
assert.deepStrictEqual(colours("pipes:\n  clean:\n    - reject: '(?i)^\\s*x+$'\n    - trim", 2), [
  'reject=step',
  '(?i)=regexOperator',
  '^=regexOperator',
  '\\s=regexEscape',
  '*=regexOperator',
  'x=regex',
  '+=regexOperator',
  '$=regexOperator',
]);
assert.deepStrictEqual(colours('pipes:\n  clean:\n    - trim', 2), ['trim=step']);
assert.deepStrictEqual(colours('      - post: "{novel_url}/ajax/"'), [
  'post=requestKey',
  '{=placeholderMark',
  'novel_url=placeholder',
  '}=placeholderMark',
]);
// A comment and a plain value are left to the YAML grammar.
assert.deepStrictEqual(colours('  # css: "a.b"'), []);
assert.deepStrictEqual(colours('  on: novel'), ['on=extractorKey']);
// A brace that opens no placeholder is text.
assert.deepStrictEqual(colours('  x: "a {b c} d"'), []);

// Every definition of the repository: tokens stay inside their line, in order, with known names.
let documents = 0;
let coloured = 0;
for (const folder of repo.FOLDERS) {
  for (const name of fs.readdirSync(path.join(root, folder))) {
    if (!name.endsWith('.yaml')) continue;
    const text = fs.readFileSync(path.join(root, folder, name), 'utf8');
    const lines = text.split(/\r?\n/);
    let last = { line: -1, end: 0 };
    for (const token of tokenize(text)) {
      const where = `${folder}/${name}:${token.line + 1}`;
      assert.ok(TOKEN_TYPES.includes(token.type), `${where} has the unknown type ${token.type}`);
      assert.ok(token.length > 0, `${where} has an empty token`);
      assert.ok(token.start + token.length <= lines[token.line].length, `${where} leaves its line`);
      assert.ok(
        token.line > last.line || token.start >= last.end,
        `${where} overlaps the token before it`
      );
      last = { line: token.line, end: token.start + token.length };
      coloured += 1;
    }
    documents += 1;
  }
}
assert.ok(documents > 100, 'the definitions were not found');

// ---- the repository ----

const madara = path.join(root, 'base', 'madara.yaml');
const wordpress = path.join(root, 'base', 'wordpress.yaml');
assert.strictEqual(repo.folderOf(root, madara), 'base');
assert.strictEqual(repo.folderOf(root, path.join(root, 'pyproject.toml')), null);
assert.strictEqual(repo.folderOf(root, path.join(root, 'hooks', 'sites', 'x.yaml')), null);
assert.strictEqual(repo.extendsOf('spec: 1\nextends: "base/madara.yaml" # why\n'), 'base/madara.yaml');
assert.strictEqual(repo.extendsOf('spec: 1\n  extends: nested\n'), null);

const madaraText = fs.readFileSync(madara, 'utf8');
assert.deepStrictEqual(repo.ancestors(root, madaraText), [wordpress]);
assert.deepStrictEqual(repo.ancestors(root, 'extends: ../outside.yaml'), []);

const onMadara = repo.usersOf(root, madara);
const onWordpress = repo.usersOf(root, wordpress);
assert.ok(onMadara.length > 0 && onMadara.length < onWordpress.length);
assert.ok(onMadara.every((file) => onWordpress.includes(file)), 'a site on madara is on wordpress');

// A pipe that madara uses and wordpress declares is found in wordpress.
const found = repo.findDeclaration(root, madara, madaraText, 'pipes', 'clean_body');
assert.ok(found && found.file === wordpress && found.line > 0);
assert.strictEqual(repo.findDeclaration(root, madara, madaraText, 'pipes', 'no_such_pipe'), null);
assert.strictEqual(repo.declarationLine('pipes:\n  a:\n    - b\n  c:\n', 'pipes', 'c'), 3);
assert.strictEqual(repo.declarationLine('vars:\n  a:\n    c: 1\n', 'vars', 'c'), -1);
assert.strictEqual(repo.sectionAt(['novel:', '  title:', '    css: a'], 2), 'novel');

assert.deepStrictEqual(repo.namesUnder('pipes:\n  a:\n    - b\n  c: [d]\nvars:\n  e: 1\n', 'pipes'), [
  'a',
  'c',
]);
const names = repo.inherited(root, madaraText);
assert.ok(names.pipes.includes('clean_body'), 'madara gets the pipes of wordpress');
assert.ok(names.bases.includes('base/madara.yaml'));

// ---- suggestions ----

const schema = JSON.parse(fs.readFileSync(path.join(root, 'schema', 'source.v1.json'), 'utf8'));

/**
 * What is offered where the broken bar stands in a text, as labels.
 * @param {string} text
 * @param {string} [trigger]
 */
function offered(text, trigger) {
  const lines = text.split('\n');
  const row = lines.findIndex((line) => line.includes('¦'));
  const column = lines[row].indexOf('¦');
  lines[row] = lines[row].replace('¦', '');
  const inherited = repo.inherited(root, lines.join('\n'));
  const found = complete(schema, inherited, lines, row, column, trigger);
  return found && { ...found, labels: found.items.map((item) => item.label) };
}
/** @param {ReturnType<typeof offered>} found */
const some = (found) => {
  assert.ok(found, 'nothing was offered');
  return found;
};

// Keys of the document, without those it has already
let found_ = some(offered('spec: 1\n¦'));
assert.ok(found_.labels.includes('novel') && found_.labels.includes('extends'));
assert.ok(!found_.labels.includes('spec'));
assert.strictEqual(found_.items.find((item) => item.label === 'novel')?.insert, 'novel:\n  $0');

// A field of the novel is one extractor
found_ = some(offered('novel:\n  ti¦'));
assert.strictEqual(found_.start, 2);
assert.strictEqual(found_.items.find((item) => item.label === 'title')?.insert, 'title: { css: "$1" }');

// Keys inside braces, without those already there
found_ = some(offered('novel:\n  title: { css: "h1", ¦ }'));
assert.ok(found_.labels.includes('attr') && !found_.labels.includes('css'));
assert.strictEqual(found_.items.find((item) => item.label === 'attr')?.insert, 'attr: ');

// Indenting a line asks nothing, and neither does the inside of a quoted text
assert.strictEqual(offered('novel:\n  ¦', ' '), null);
assert.strictEqual(offered('novel:\n  title: { css: "h1 ¦" }'), null);
assert.strictEqual(offered('novel: # a ¦'), null);

// Placeholders of the stage, then what a root holds, then filters
found_ = some(offered('search:\n  request:\n    get: "{origin}/s?q={¦"'));
assert.ok(found_.labels.includes('query') && found_.labels.includes('vars.'));
assert.strictEqual(found_.items.find((item) => item.label === 'query')?.insert, 'query}');
found_ = some(offered('vars:\n  token: { css: a }\nnovel:\n  request:\n    get: "{vars.¦}"'));
assert.deepStrictEqual(found_.labels, ['token']);
assert.strictEqual(found_.items[0].insert, 'token');
found_ = some(offered('search:\n  request:\n    get: "{query|¦"'));
assert.ok(found_.labels.includes('urlencode'));
// A selector has braces of its own
assert.strictEqual(offered('novel:\n  title: { css: "a{¦" }'), null);

// Steps of a pipe: built in ones, and the pipes with a name, the inherited ones too
found_ = some(offered('extends: base/madara.yaml\nnovel:\n  title: { css: h1, pipe: [¦] }'));
assert.ok(found_.labels.includes('trim') && found_.labels.includes('clean_body'));
found_ = some(offered('pipes:\n  mine:\n    - ¦'));
assert.ok(found_.labels.includes('trim') && !found_.labels.includes('mine'));

// What to extend
found_ = some(offered('spec: 1\nextends: ¦'));
assert.ok(found_.labels.includes('base/madara.yaml'));
found_ = some(offered('spec: 1\nextends: base/ma¦'));
assert.strictEqual(found_.start, 9);

// Values the schema lists
found_ = some(offered('has_mtl: ¦'));
assert.deepStrictEqual(found_.labels, ['true', 'false']);

// Every position of every definition can be asked about
let asked = 0;
for (const folder of repo.FOLDERS) {
  for (const name of fs.readdirSync(path.join(root, folder)).slice(0, 40)) {
    if (!name.endsWith('.yaml')) continue;
    const text = fs.readFileSync(path.join(root, folder, name), 'utf8');
    const lines = text.split(/\r?\n/);
    const inherited = repo.inherited(root, text);
    lines.forEach((line, row) => {
      for (let column = 0; column <= line.length; column += 3) {
        complete(schema, inherited, lines, row, column);
        asked += 1;
      }
    });
  }
}

// What a word means
assert.ok(describeWord(schema, ['novel:', '  title: { css: h1 }'], 1, 2, 'title'));
assert.ok(describeWord(schema, ['novel:', '  title: { css: h1 }'], 1, 11, 'css'));
assert.strictEqual(describeWord(schema, ['novel:', '  title: { css: h1 }'], 1, 16, 'h1'), undefined);

console.log(`ok: ${asked} positions asked about`);
console.log(`ok:${documents} definitions, ${coloured} coloured tokens`);
