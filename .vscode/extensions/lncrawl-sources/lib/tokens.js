// @ts-check
'use strict';

/**
 * Colours for a source definition. It is YAML, but what a value means depends on its key: a
 * selector, a pattern, a list of steps or a text with placeholders, and a YAML grammar colours
 * all of those as one kind of string.
 *
 * Nothing here needs VS Code, so it runs under plain node for its test.
 */

/** Keys whose value is a CSS selector. */
const CSS_KEYS = 'css|strip_css|wait_for';
/** Keys whose value is a regular expression. */
const REGEX_KEYS = 'regex|pattern|reject|matches|strip_matching';
/** Keys that say how a value is read. */
const EXTRACTOR_KEYS = 'json|script|header|const|attr|all|fallback|default|on|renew';
/** Keys that say how a page is fetched. */
const REQUEST_KEYS = 'request|get|post|payload|form|headers|encoding|render|page|from|paginate';

/** Followed by a colon that ends a key. */
const COLON = '(\\s*)(:)(?=\\s|$)';
const NAME = '[A-Za-z_][\\w.-]*';

/**
 * A rule is `[pattern, type, action]`. The type is a name, or one per group of the pattern when
 * its groups cover the whole match. An empty name colours nothing. The action is a state to
 * enter, `@pop` to leave this one, `=state` to replace it, or `@rematch` to leave it and read the
 * same text again.
 *
 * @typedef {[RegExp, string | string[], string?]} Rule
 */

/** @param {string} names */
const key = (names) => new RegExp(`(${names})${COLON}`);

/**
 * What a selector is made of. `quote` is the character that would end it.
 * @param {'"' | "'" | ''} quote
 * @returns {Rule[]}
 */
function selectorRules(quote) {
  const other = quote === '"' ? "'" : '"';
  const inner = quote ? `[^\\]${quote}\\n]` : '[^\\]\\n]';
  /** @type {Rule[]} */
  const rules = [
    [/\\./, 'escape'],
    [new RegExp(`\\[${inner}*\\]`), 'cssAttribute'],
    [/#[\w-]+/, 'cssId'],
    [/\.[\w-]+/, 'cssClass'],
    [/::?-?[\w-]+/, 'cssPseudo'],
    [/[>+~,]/, 'cssOperator'],
    [/[()]/, ''],
    [/\*|[A-Za-z][\w-]*/, 'cssTag'],
    [/[ \t]+/, ''],
  ];
  if (quote) {
    rules.push([new RegExp(`${other}[^${other}\\n]*${other}`), '']);
  } else {
    rules.push([/"[^"\n]*"|'[^'\n]*'/, '']);
  }
  return rules;
}

/**
 * What a pattern is made of. `quote` is the character that would end it.
 * @param {'"' | "'"} quote
 * @returns {Rule[]}
 */
function patternRules(quote) {
  return [
    [/\\./, 'regexEscape'],
    [new RegExp(`\\[(?:\\\\.|[^\\]\\\\${quote}\\n])*\\]`), 'regexClass'],
    [/\(\?[a-zA-Z]+\)|\(\?<?[:=!]|\(\?<\w+>/, 'regexOperator'],
    [/[()|]/, 'regexOperator'],
    [/[*+?]|\{\d+(?:,\d*)?\}/, 'regexOperator'],
    [/[\^$.]/, 'regexOperator'],
    [new RegExp(`[^\\\\()|*+?{\\[^$.${quote}\\n]+`), 'regex'],
    [/[{[]/, 'regex'],
  ];
}

/**
 * How a value that is not in quotes ends: with its line, or inside braces with a comma.
 * @param {'block' | 'flow'} context
 * @returns {Rule[]}
 */
function plainEnd(context) {
  /** @type {Rule[]} */
  const rules = [
    [/[ \t]+#[^\n]*/, ''],
    [/\n/, '', '@pop'],
  ];
  if (context === 'flow') rules.push([/[,}\]]/, '', '@rematch']);
  return rules;
}

/**
 * Where the value of a key starts. Its quotes decide which state reads it.
 * @param {'css' | 'regex'} kind
 * @param {'block' | 'flow'} context
 * @returns {Rule[]}
 */
function valueStart(kind, context) {
  return [
    [/[ \t]+/, ''],
    [/"/, '', `=${kind}Double`],
    [/'/, '', `=${kind}Single`],
    [/\[/, '', `=${kind}List`],
    [/\{/, '', '=flow'],
    [/#[^\n]*/, ''],
    [/\n/, '', '@pop'],
    [/(?=\S)/, '', `=${kind}Plain_${context}`],
  ];
}

/**
 * A list of selectors or patterns in brackets.
 * @param {'css' | 'regex'} kind
 * @param {string} plain
 * @returns {Rule[]}
 */
function listOf(kind, plain) {
  return [
    [/\s+/, ''],
    [/"/, '', `${kind}Double`],
    [/'/, '', `${kind}Single`],
    [/,/, ''],
    [/\]/, '', '@pop'],
    [/[^\s,\]"']+/, plain],
  ];
}

/**
 * The rules of a document, in a block or between braces.
 * @param {'block' | 'flow'} context
 * @returns {Rule[]}
 */
function documentRules(context) {
  return [
    [/#[^\n]*/, ''],
    [/\s+/, ''],

    [key(CSS_KEYS), ['extractorKey', '', ''], `cssValue_${context}`],
    [key(REGEX_KEYS), ['extractorKey', '', ''], `regexValue_${context}`],
    [key('pipe'), ['extractorKey', '', ''], 'pipeValue'],
    [key(EXTRACTOR_KEYS), ['extractorKey', '', '']],
    [key(REQUEST_KEYS), ['requestKey', '', '']],
    [key(NAME), ['', '', '']],

    [/"/, '', 'double'],
    [/'/, '', 'single'],
    [/[{[]/, '', 'flow'],
    context === 'flow' ? [/[}\]]/, '', '@pop'] : [/[}\]]/, ''],
    [/,/, ''],

    [/[^\s,{}[\]"'#][^\s,{}[\]]*/, ''],
    [/./, ''],
  ];
}

/** @type {Record<string, Rule[]>} */
const STATES = {
  root: [
    [new RegExp(`^(${NAME})${COLON}`), ['stageKey', '', '']],

    // An entry of a list is a step of a pipe, unless it is a request.
    [new RegExp(`(-)([ \\t]+)(${REQUEST_KEYS})${COLON}`), ['', '', 'requestKey', '', '']],
    [new RegExp(`(-)([ \\t]+)(${CSS_KEYS})${COLON}`), ['', '', 'step', '', ''], 'cssValue_block'],
    [
      new RegExp(`(-)([ \\t]+)(${REGEX_KEYS}|split)${COLON}`),
      ['', '', 'step', '', ''],
      'regexValue_block',
    ],
    [new RegExp(`(-)([ \\t]+)(${NAME})${COLON}`), ['', '', 'step', '', '']],
    [/(-)([ \t]+)([a-z_]\w*)(?=[ \t]*(?:#[^\n]*)?(?:\n|$))/, ['', '', 'step']],
    [/-(?=\s)/, ''],

    ...documentRules('block'),
  ],

  flow: documentRules('flow'),

  cssValue_block: valueStart('css', 'block'),
  cssValue_flow: valueStart('css', 'flow'),
  cssPlain_block: [...plainEnd('block'), ...selectorRules('')],
  cssPlain_flow: [...plainEnd('flow'), ...selectorRules('')],
  cssDouble: [[/"/, '', '@pop'], ...selectorRules('"'), [/[^"]/, '']],
  cssSingle: [[/''/, 'escape'], [/'/, '', '@pop'], ...selectorRules("'"), [/[^']/, '']],
  cssList: listOf('css', 'cssTag'),

  regexValue_block: valueStart('regex', 'block'),
  regexValue_flow: valueStart('regex', 'flow'),
  regexPlain_block: [...plainEnd('block'), [/[^\s#]+|[ \t]+|#/, 'regex']],
  regexPlain_flow: [...plainEnd('flow'), [/[^\s,}\]#]+|[ \t]+|#/, 'regex']],
  regexDouble: [[/"/, '', '@pop'], ...patternRules('"'), [/[^"]/, 'regex']],
  regexSingle: [
    [/''/, 'regexEscape'],
    [/'/, '', '@pop'],
    ...patternRules("'"),
    [/[^']/, 'regex'],
  ],
  regexList: listOf('regex', 'regex'),

  // `pipe: [text, trim]` or `pipe: [{ strip_tags: [span] }, text]`
  pipeValue: [
    [/[ \t]+/, ''],
    [/\[/, '', '=pipeList'],
    [/[A-Za-z_]\w*/, 'step', '@pop'],
    [/(?=[\s\S])/, '', '@pop'],
  ],
  pipeList: [
    [/\s+/, ''],
    [/#[^\n]*/, ''],
    [/,/, ''],
    [/\]/, '', '@pop'],
    [/\{/, '', 'pipeStep'],
    [/[A-Za-z_]\w*/, 'step'],
    [/[^\s,\]{]+/, ''],
  ],
  pipeStep: [
    [key(CSS_KEYS), ['step', '', ''], 'cssValue_flow'],
    [key(`${REGEX_KEYS}|split`), ['step', '', ''], 'regexValue_flow'],
    [key(NAME), ['step', '', '']],
    ...documentRules('flow'),
  ],

  double: [
    [/\\./, 'escape'],
    [/\{(?=[\w.|-]+\})/, 'placeholderMark', 'template'],
    [/"/, '', '@pop'],
    [/[^"\\{]+|\{/, ''],
  ],
  single: [
    [/''/, 'escape'],
    [/\{(?=[\w.|-]+\})/, 'placeholderMark', 'template'],
    [/'/, '', '@pop'],
    [/[^'{]+|\{/, ''],
  ],
  // `{vars.novel_id}` or `{query|lower|plus}`
  template: [
    [/(\|)([\w-]+)/, ['placeholderMark', 'filter']],
    [/[A-Za-z_][\w-]*/, 'placeholder'],
    [/\./, ''],
    [/\}/, 'placeholderMark', '@pop'],
    [/[\s\S]/, '', '@rematch'],
  ],
};

/** Every name a token can have, in the order the editor is told about them. */
const TOKEN_TYPES = [
  'stageKey',
  'extractorKey',
  'requestKey',
  'step',
  'placeholder',
  'placeholderMark',
  'filter',
  'escape',
  'cssTag',
  'cssClass',
  'cssId',
  'cssPseudo',
  'cssAttribute',
  'cssOperator',
  'regex',
  'regexEscape',
  'regexClass',
  'regexOperator',
];

/** @type {Record<string, { bol: boolean, re: RegExp, types: string | string[], action?: string }[]>} */
const COMPILED = Object.fromEntries(
  Object.entries(STATES).map(([name, rules]) => [
    name,
    rules.map(([pattern, types, action]) => {
      const bol = pattern.source.startsWith('^');
      const source = bol ? pattern.source.slice(1) : pattern.source;
      return { bol, re: new RegExp(source, 'y'), types, action };
    }),
  ])
);

/**
 * @typedef {{ line: number, start: number, length: number, type: string }} Token
 */

/**
 * The tokens of a document that get a colour of their own.
 * @param {string} text
 * @returns {Token[]}
 */
function tokenize(text) {
  /** @type {Token[]} */
  const tokens = [];
  const stack = ['root'];
  const lines = text.split(/\r?\n/);

  for (let row = 0; row < lines.length; row++) {
    // A value without quotes ends with its line, which the rules have to see.
    const line = lines[row] + '\n';
    let position = 0;
    // Stops a rule that neither reads anything nor leaves its state.
    let idle = 0;

    while (position < line.length) {
      const rules = COMPILED[stack[stack.length - 1]];
      let matched = false;

      for (const rule of rules) {
        if (rule.bol && position !== 0) continue;
        rule.re.lastIndex = position;
        const found = rule.re.exec(line);
        if (!found) continue;
        if (!found[0].length && (!rule.action || ++idle > 8)) continue;
        matched = true;

        if (rule.action === '@rematch') {
          stack.pop();
          break;
        }

        if (Array.isArray(rule.types)) {
          let start = position;
          rule.types.forEach((type, index) => {
            const length = (found[index + 1] || '').length;
            if (type && length) tokens.push({ line: row, start, length, type });
            start += length;
          });
        } else if (rule.types && found[0].length) {
          const length = found[0].endsWith('\n') ? found[0].length - 1 : found[0].length;
          if (length) tokens.push({ line: row, start: position, length, type: rule.types });
        }

        if (found[0].length) idle = 0;
        position += found[0].length;
        if (rule.action === '@pop') {
          if (stack.length > 1) stack.pop();
        } else if (rule.action && rule.action.startsWith('=')) {
          stack[stack.length - 1] = rule.action.slice(1);
        } else if (rule.action) {
          stack.push(rule.action);
        }
        break;
      }

      if (!matched) position += 1;
      if (!stack.length) stack.push('root');
    }
  }
  return tokens;
}

module.exports = { TOKEN_TYPES, tokenize };
