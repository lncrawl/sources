// @ts-check
'use strict';

/**
 * Helps with the definitions of this repository: reports what the interpreter finds wrong while
 * a document is edited, runs it on a novel, and follows what it extends.
 *
 * Plain JavaScript on purpose. VS Code loads the folder as it is, so there is nothing to build
 * and nothing generated to commit.
 */

const { spawn, execFile } = require('child_process');
const fs = require('fs');
const path = require('path');
const vscode = require('vscode');

const { complete, describeWord } = require('./lib/complete');
const repo = require('./lib/repo');
const { TOKEN_TYPES, tokenize } = require('./lib/tokens');

const SELECTOR = { language: 'yaml', pattern: '**/{specs,disabled,base}/*.yaml' };
const CHECK_DELAY_MS = 400;
const SOURCE = 'sourcelib';

/**
 * The folder of the workspace that holds the definitions.
 * @returns {string | null}
 */
function findRoot() {
  for (const folder of vscode.workspace.workspaceFolders || []) {
    const root = folder.uri.fsPath;
    const has = (/** @type {string} */ name) => fs.existsSync(path.join(root, name));
    if (has('specs') && has('base')) return root;
  }
  return null;
}

// ------------------------------------------------------------------ //
// The checker
// ------------------------------------------------------------------ //

/** A Python process that stays running and answers one request per line. */
class Bridge {
  /**
   * @param {string} root
   * @param {string} script
   * @param {vscode.OutputChannel} log
   */
  constructor(root, script, log) {
    this.root = root;
    this.script = script;
    this.log = log;
    /** @type {import('child_process').ChildProcessWithoutNullStreams | null} */
    this.process = null;
    /** @type {Map<number, { resolve: (value: any) => void, reject: (error: Error) => void }>} */
    this.waiting = new Map();
    this.nextId = 1;
    this.buffer = '';
    /** Why it cannot run, once that is known. Said once and not on every keystroke. */
    this.broken = '';
  }

  python() {
    const configured = vscode.workspace.getConfiguration('lncrawlSources').get('python', '');
    if (configured) return configured;
    const inVenv =
      process.platform === 'win32'
        ? path.join(this.root, '.venv', 'Scripts', 'python.exe')
        : path.join(this.root, '.venv', 'bin', 'python');
    return fs.existsSync(inVenv) ? inVenv : '';
  }

  start() {
    if (this.process || this.broken) return;
    const python = this.python();
    if (!python) {
      this.fail('No .venv in this repository. Run `uv sync`, then "Sources: Restart the Checker".');
      return;
    }
    this.log.appendLine(`Starting the checker with ${python}`);
    const child = spawn(python, ['-u', this.script, this.root], { cwd: this.root });
    this.process = child;
    child.stdout.setEncoding('utf8');
    child.stderr.setEncoding('utf8');
    child.stdout.on('data', (chunk) => this.read(chunk));
    child.stderr.on('data', (chunk) => this.log.append(chunk));
    child.on('error', (error) => this.fail(`The checker could not start: ${error.message}`));
    child.on('exit', (code) => {
      if (this.process === child) this.process = null;
      this.log.appendLine(`The checker stopped (${code})`);
      for (const { reject } of this.waiting.values()) reject(new Error('The checker stopped'));
      this.waiting.clear();
    });
  }

  /** @param {string} chunk */
  read(chunk) {
    this.buffer += chunk;
    let end = this.buffer.indexOf('\n');
    while (end >= 0) {
      const line = this.buffer.slice(0, end).trim();
      this.buffer = this.buffer.slice(end + 1);
      end = this.buffer.indexOf('\n');
      if (!line) continue;
      let message;
      try {
        message = JSON.parse(line);
      } catch {
        this.log.appendLine(line);
        continue;
      }
      if ('ready' in message) {
        if (message.ready) this.log.appendLine(`sourcelib ${message.version} is ready`);
        else this.fail(message.error);
        continue;
      }
      const waiting = this.waiting.get(message.id);
      if (!waiting) continue;
      this.waiting.delete(message.id);
      if ('error' in message) waiting.reject(new Error(message.error));
      else waiting.resolve(message.result);
    }
  }

  /** @param {string} reason */
  fail(reason) {
    this.broken = reason;
    this.log.appendLine(reason);
    vscode.window.showWarningMessage(`Sources: ${reason}`);
  }

  /**
   * @param {string} method
   * @param {Record<string, unknown>} params
   * @returns {Promise<any>}
   */
  request(method, params) {
    this.start();
    const child = this.process;
    if (!child) return Promise.reject(new Error(this.broken || 'The checker is not running'));
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.waiting.set(id, { resolve, reject });
      child.stdin.write(JSON.stringify({ id, method, ...params }) + '\n');
    });
  }

  restart() {
    this.dispose();
    this.broken = '';
    this.start();
  }

  dispose() {
    const child = this.process;
    this.process = null;
    if (child) child.kill();
  }
}

/**
 * @param {string} text The document the problem is in
 * @param {{ line: number | null, field: string, message: string }} problem
 * @returns {vscode.Diagnostic}
 */
function toDiagnostic(text, problem) {
  const lines = text.split(/\r?\n/);
  // Without a line it is about something a base declares, which the `extends` line stands for.
  let row = problem.line ? problem.line - 1 : -1;
  if (row < 0) row = lines.findIndex((line) => line.startsWith('extends:'));
  row = Math.min(Math.max(row, 0), lines.length - 1);
  const start = lines[row].length - lines[row].trimStart().length;
  const range = new vscode.Range(
    row,
    start,
    row,
    Math.max(lines[row].trimEnd().length, start + 1)
  );
  const message = problem.field ? `${problem.field}: ${problem.message}` : problem.message;
  const diagnostic = new vscode.Diagnostic(range, message, vscode.DiagnosticSeverity.Error);
  diagnostic.source = SOURCE;
  return diagnostic;
}

// ------------------------------------------------------------------ //
// Activation
// ------------------------------------------------------------------ //

/** @param {vscode.ExtensionContext} context */
function activate(context) {
  const found = findRoot();
  if (!found) return;
  const root = found;

  const log = vscode.window.createOutputChannel('Sources');
  const bridge = new Bridge(root, path.join(context.extensionPath, 'bridge.py'), log);
  const diagnostics = vscode.languages.createDiagnosticCollection(SOURCE);
  context.subscriptions.push(log, diagnostics, { dispose: () => bridge.dispose() });

  /** @param {vscode.TextDocument} document */
  const isDefinition = (document) =>
    document.uri.scheme === 'file' && repo.folderOf(root, document.uri.fsPath) !== null;
  /** @param {string} file */
  const relative = (file) => path.relative(root, file).split(path.sep).join('/');

  // ---- problems, while editing ----

  /** @type {Map<string, NodeJS.Timeout>} */
  const timers = new Map();

  /** @param {vscode.TextDocument} document */
  async function check(document) {
    if (!isDefinition(document)) return;
    const version = document.version;
    const text = document.getText();
    try {
      const problems = await bridge.request('check', {
        path: relative(document.uri.fsPath),
        text,
      });
      // An answer about a text that has changed since would mark the wrong lines.
      if (document.version !== version) return;
      diagnostics.set(
        document.uri,
        problems.map((/** @type {any} */ problem) => toDiagnostic(text, problem))
      );
    } catch (error) {
      log.appendLine(`check ${relative(document.uri.fsPath)}: ${error}`);
    }
  }

  /** @param {vscode.TextDocument} document */
  function checkSoon(document) {
    if (!isDefinition(document)) return;
    const key = document.uri.toString();
    clearTimeout(timers.get(key));
    timers.set(
      key,
      setTimeout(() => {
        timers.delete(key);
        check(document);
      }, CHECK_DELAY_MS)
    );
  }

  /**
   * After a base is saved: the sites that extend it and no longer read.
   * @param {vscode.TextDocument} document
   */
  async function checkUsers(document) {
    if (repo.folderOf(root, document.uri.fsPath) !== 'base') return;
    const users = repo.usersOf(root, document.uri.fsPath);
    let broken = 0;
    for (const file of users) {
      const uri = vscode.Uri.file(file);
      const open = vscode.workspace.textDocuments.find((doc) => doc.uri.fsPath === file);
      try {
        // Read from the disk, so that a hundred sites are not opened as documents.
        const text = open ? open.getText() : fs.readFileSync(file, 'utf8');
        const problems = await bridge.request('check', { path: relative(file), text });
        diagnostics.set(
          uri,
          problems.map((/** @type {any} */ problem) => toDiagnostic(text, problem))
        );
        if (problems.length) broken += 1;
      } catch (error) {
        log.appendLine(`check ${relative(file)}: ${error}`);
      }
    }
    if (broken) {
      const name = path.basename(document.uri.fsPath);
      const choice = await vscode.window.showWarningMessage(
        `${broken} of the ${users.length} sites that extend ${name} have problems now.`,
        'Show Problems'
      );
      if (choice) vscode.commands.executeCommand('workbench.actions.view.problems');
    }
  }

  context.subscriptions.push(
    vscode.workspace.onDidOpenTextDocument(check),
    vscode.workspace.onDidSaveTextDocument((document) => {
      check(document).then(() => checkUsers(document));
    }),
    vscode.workspace.onDidChangeTextDocument(({ document }) => {
      const typing = vscode.workspace.getConfiguration('lncrawlSources').get('checkWhileTyping');
      if (typing) checkSoon(document);
    }),
    vscode.workspace.onDidCloseTextDocument((document) => {
      clearTimeout(timers.get(document.uri.toString()));
    }),
    vscode.workspace.onDidDeleteFiles(({ files }) => files.forEach((uri) => diagnostics.delete(uri)))
  );
  vscode.workspace.textDocuments.forEach(check);

  // ---- running sourcelib ----

  /**
   * Runs sourcelib in the terminal panel, where its report is readable and can be stopped.
   * @param {string} label
   * @param {string[]} args
   */
  function run(label, args) {
    const runner = vscode.workspace
      .getConfiguration('lncrawlSources')
      .get('runner', ['uv', 'run', 'sourcelib']);
    const [command, ...first] = runner;
    const task = new vscode.Task(
      { type: 'process' },
      vscode.TaskScope.Workspace,
      label,
      'Sources',
      // Not a shell: a link holds characters that every shell reads differently.
      new vscode.ProcessExecution(command, [...first, ...args], { cwd: root })
    );
    task.presentationOptions = { reveal: vscode.TaskRevealKind.Always, clear: true };
    return vscode.tasks.executeTask(task);
  }

  /**
   * The definition a command is about: the one given, or the one being edited.
   * @param {vscode.Uri} [uri]
   * @returns {Promise<string | null>}
   */
  async function currentFile(uri) {
    const file = uri ? uri.fsPath : vscode.window.activeTextEditor?.document.uri.fsPath;
    if (!file || repo.folderOf(root, file) === null) {
      vscode.window.showInformationMessage('Open a definition from specs, disabled or base first.');
      return null;
    }
    const document = vscode.workspace.textDocuments.find((doc) => doc.uri.fsPath === file);
    // What runs is the file, so what is on screen has to be in it.
    if (document?.isDirty && !(await document.save())) return null;
    return file;
  }

  /**
   * A base reads no site, so one of the sites that extend it is run in its place.
   * @param {string} file
   * @returns {Promise<string | null>}
   */
  async function siteFor(file) {
    if (repo.folderOf(root, file) !== 'base') return file;
    const users = repo.usersOf(root, file);
    if (!users.length) {
      vscode.window.showInformationMessage(
        `No site extends ${path.basename(file)} yet, so there is nothing to run it on.`
      );
      return null;
    }
    const picked = await vscode.window.showQuickPick(
      users.map((user) => ({ label: path.basename(user, '.yaml'), file: user })),
      { title: `Sites that extend ${path.basename(file)}`, placeHolder: 'Which site to run' }
    );
    return picked ? picked.file : null;
  }

  /**
   * Asks for what a run needs, and offers what was given for this file the last time.
   * @param {string} file
   * @param {string} kind
   * @param {vscode.InputBoxOptions} options
   */
  async function ask(file, kind, options) {
    const key = `${kind}:${relative(file)}`;
    const value = await vscode.window.showInputBox({
      ignoreFocusOut: true,
      value: context.workspaceState.get(key, ''),
      ...options,
    });
    if (value) await context.workspaceState.update(key, value.trim());
    return value ? value.trim() : null;
  }

  /** @param {string} value */
  const isLink = (value) => (/^https?:\/\/\S+$/.test(value.trim()) ? null : 'Enter a link');

  /**
   * @param {string} id
   * @param {(...args: any[]) => any} handler
   */
  const command = (id, handler) =>
    context.subscriptions.push(vscode.commands.registerCommand(`lncrawlSources.${id}`, handler));

  command('try', async (/** @type {vscode.Uri | undefined} */ uri) => {
    const file = await currentFile(uri);
    const site = file && (await siteFor(file));
    if (!site) return;
    const host = path.basename(site, '.yaml');
    const url = await ask(site, 'try', {
      title: `Run ${host} on a novel`,
      prompt: 'The link of a novel on the site',
      placeHolder: `https://${host}/novel/example`,
      validateInput: isLink,
    });
    if (url) run(`try ${host}`, ['run', 'try', relative(site), url]);
  });

  command('search', async (/** @type {vscode.Uri | undefined} */ uri) => {
    const file = await currentFile(uri);
    const site = file && (await siteFor(file));
    if (!site) return;
    const host = path.basename(site, '.yaml');
    const query = await ask(site, 'search', {
      title: `Search ${host}`,
      prompt: 'What to search for',
    });
    if (query) run(`search ${host}`, ['run', 'search', relative(site), query]);
  });

  command('record', async (/** @type {vscode.Uri | undefined} */ uri) => {
    const file = await currentFile(uri);
    if (!file) return;
    if (repo.folderOf(root, file) === 'base') {
      vscode.window.showInformationMessage('A fixture is recorded for a site, not for a base.');
      return;
    }
    const host = path.basename(file, '.yaml');
    const url = await ask(file, 'try', {
      title: `Record a fixture for ${host}`,
      prompt: 'The link of a novel on the site',
      validateInput: isLink,
    });
    if (url) run(`record ${host}`, ['run', 'record', relative(file), url]);
  });

  command('replay', async (/** @type {vscode.Uri | undefined} */ uri) => {
    const file = await currentFile(uri);
    if (!file) return;
    if (repo.folderOf(root, file) !== 'base') {
      run(`replay ${path.basename(file, '.yaml')}`, ['run', 'replay', relative(file)]);
      return;
    }
    // Every site of a base that has a recording says whether the base still reads it.
    const recorded = repo
      .usersOf(root, file)
      .filter((user) => fs.existsSync(path.join(root, 'fixtures', path.basename(user, '.yaml'))));
    if (!recorded.length) {
      vscode.window.showInformationMessage('No site that extends this base has a fixture.');
      return;
    }
    run(`replay ${path.basename(file, '.yaml')}`, ['run', 'replay', ...recorded.map(relative)]);
  });

  command('resolve', async (/** @type {vscode.Uri | undefined} */ uri) => {
    const file = await currentFile(uri);
    const python = bridge.python();
    if (!file || !python) return;
    const args = ['-m', 'sourcelib', 'spec', 'resolve', relative(file)];
    execFile(python, args, { cwd: root, maxBuffer: 8 << 20 }, async (error, stdout, stderr) => {
      if (error) {
        vscode.window.showErrorMessage(`Sources: ${(stderr || error.message).trim()}`);
        return;
      }
      const merged = await vscode.workspace.openTextDocument({ language: 'yaml', content: stdout });
      vscode.window.showTextDocument(merged, vscode.ViewColumn.Beside);
    });
  });

  command('users', async (/** @type {vscode.Uri | undefined} */ uri) => {
    const file = uri ? uri.fsPath : vscode.window.activeTextEditor?.document.uri.fsPath;
    if (!file || repo.folderOf(root, file) !== 'base') {
      vscode.window.showInformationMessage('Open a base first.');
      return;
    }
    const users = repo.usersOf(root, file);
    const picked = await vscode.window.showQuickPick(
      users.map((user) => ({ label: path.basename(user, '.yaml'), file: user })),
      {
        title: `${users.length} sites extend ${path.basename(file)}`,
        placeHolder: 'Open a site',
      }
    );
    if (picked) vscode.window.showTextDocument(vscode.Uri.file(picked.file));
  });

  command('newSource', async () => {
    const url = await vscode.window.showInputBox({
      ignoreFocusOut: true,
      title: 'New source',
      prompt: 'The link of a novel on the site. Every base is tried on it, which takes a while.',
      placeHolder: 'https://example.com/novel/some-title/',
      validateInput: isLink,
    });
    if (url) run('new source', ['new', url.trim()]);
  });

  command('newBase', async () => {
    const name = await vscode.window.showInputBox({
      ignoreFocusOut: true,
      title: 'New base',
      prompt: 'Its name, which becomes the file name: lowercase letters, digits and dashes',
      placeHolder: 'theme-name',
      validateInput: (value) =>
        /^[a-z0-9][a-z0-9-]*$/.test(value) ? null : 'Use lowercase letters, digits and dashes only',
    });
    if (!name) return;
    const file = path.join(root, 'base', `${name}.yaml`);
    if (!fs.existsSync(file)) fs.writeFileSync(file, repo.NEW_BASE_TEXT, 'utf8');
    vscode.window.showTextDocument(vscode.Uri.file(file));
  });

  command('explain', async () => {
    const url = await vscode.window.showInputBox({
      ignoreFocusOut: true,
      title: 'Explain a page',
      prompt: 'The link of a page to describe, for writing a definition against it',
      validateInput: isLink,
    });
    if (url) run('explain', ['explain', url.trim()]);
  });

  command('checkAll', () => run('check', ['spec', 'check', ...repo.FOLDERS, '--strict']));

  command('restart', () => {
    bridge.restart();
    vscode.workspace.textDocuments.forEach(check);
  });

  // ---- finding one's way ----

  context.subscriptions.push(
    vscode.languages.registerDocumentLinkProvider(SELECTOR, {
      provideDocumentLinks(document) {
        /** @type {vscode.DocumentLink[]} */
        const links = [];
        const pattern = /(?:^extends:\s*["']?|\s["']?)((?:base|specs|hooks)\/[\w./-]+\.(?:yaml|py))/;
        for (let row = 0; row < document.lineCount; row++) {
          const text = document.lineAt(row).text;
          if (text.trimStart().startsWith('#')) continue;
          const found = pattern.exec(text);
          if (!found) continue;
          const target = path.join(root, found[1]);
          if (!fs.existsSync(target)) continue;
          const start = found.index + found[0].length - found[1].length;
          const range = new vscode.Range(row, start, row, start + found[1].length);
          links.push(new vscode.DocumentLink(range, vscode.Uri.file(target)));
        }
        return links;
      },
    }),

    vscode.languages.registerDefinitionProvider(SELECTOR, {
      provideDefinition(document, position) {
        const range = document.getWordRangeAtPosition(position, /[A-Za-z_][\w-]*/);
        if (!range) return null;
        const word = document.getText(range);
        const line = document.lineAt(position.line).text;
        const before = line.slice(0, range.start.character);

        /** @type {'pipes' | 'vars'} */
        let section = 'pipes';
        if (/\{vars\.$/.test(before)) {
          section = 'vars';
        } else {
          // A pipe is named where steps go: after `pipe:`, or as an entry of a list under `pipes`.
          const lines = document.getText().split(/\r?\n/);
          const isStep = /pipe:\s*\[?[^\]]*$/.test(before) || /^\s*-\s*$/.test(before);
          if (!isStep && repo.sectionAt(lines, position.line) !== 'pipes') return null;
        }

        const found = repo.findDeclaration(
          root,
          document.uri.fsPath,
          document.getText(),
          section,
          word
        );
        // A step that is no pipe is one the interpreter has built in, and leads nowhere.
        if (!found || (found.file === document.uri.fsPath && found.line === position.line)) {
          return null;
        }
        return new vscode.Location(vscode.Uri.file(found.file), new vscode.Position(found.line, 0));
      },
    }),

    vscode.languages.registerCodeLensProvider(SELECTOR, {
      provideCodeLenses(document) {
        const lines = document.getText().split(/\r?\n/);
        const row = Math.max(
          lines.findIndex((line) => /^spec:/.test(line)),
          0
        );
        const range = new vscode.Range(row, 0, row, 0);
        const uri = document.uri;
        const lens = (/** @type {string} */ title, /** @type {string} */ id) =>
          new vscode.CodeLens(range, { title, command: `lncrawlSources.${id}`, arguments: [uri] });

        const folder = repo.folderOf(root, uri.fsPath);
        if (folder === 'base') {
          const count = repo.usersOf(root, uri.fsPath).length;
          return [
            lens(`${count} ${count === 1 ? 'site extends' : 'sites extend'} this`, 'users'),
            lens('Run on a novel', 'try'),
            lens('Replay fixtures', 'replay'),
            lens('Merged', 'resolve'),
          ];
        }
        return [
          lens('Run on a novel', 'try'),
          lens('Search', 'search'),
          lens('Record', 'record'),
          lens('Replay', 'replay'),
          lens('Merged', 'resolve'),
        ];
      },
    })
  );

  // ---- suggestions and what a word means ----

  const schemaFile = path.join(root, 'schema', 'source.v1.json');
  /** @type {{ stamp: number, schema: import('./lib/schema').SchemaNode | null }} */
  const loaded = { stamp: -1, schema: null };

  /** The schema of this checkout, read again when the file changes. */
  function schema() {
    try {
      const stamp = fs.statSync(schemaFile).mtimeMs;
      if (stamp !== loaded.stamp) {
        loaded.schema = JSON.parse(fs.readFileSync(schemaFile, 'utf8'));
        loaded.stamp = stamp;
      }
    } catch (error) {
      if (loaded.stamp !== 0) log.appendLine(`schema/source.v1.json: ${error}`);
      loaded.schema = null;
      loaded.stamp = 0;
    }
    return loaded.schema;
  }

  const KINDS = {
    property: vscode.CompletionItemKind.Property,
    value: vscode.CompletionItemKind.Value,
    function: vscode.CompletionItemKind.Function,
    variable: vscode.CompletionItemKind.Variable,
    reference: vscode.CompletionItemKind.Reference,
  };

  context.subscriptions.push(
    vscode.languages.registerCompletionItemProvider(
      SELECTOR,
      {
        provideCompletionItems(document, position, _token, request) {
          const root_ = schema();
          if (!root_) return null;
          const text = document.getText();
          const found = complete(
            root_,
            repo.inherited(root, text),
            text.split(/\r?\n/),
            position.line,
            position.character,
            request.triggerCharacter
          );
          if (!found) return null;
          const range = new vscode.Range(position.line, found.start, position.line, position.character);
          return found.items.map((suggestion, index) => {
            const item = new vscode.CompletionItem(suggestion.label, KINDS[suggestion.kind]);
            item.range = range;
            item.insertText = suggestion.snippet
              ? new vscode.SnippetString(suggestion.insert)
              : suggestion.insert;
            item.filterText = suggestion.filter;
            item.detail = suggestion.detail;
            if (suggestion.documentation) {
              item.documentation = new vscode.MarkdownString(suggestion.documentation);
            }
            // Above what other extensions offer for YAML, and in the order of the schema
            item.sortText = `!${String(index).padStart(4, '0')}`;
            if (suggestion.again) {
              item.command = { command: 'editor.action.triggerSuggest', title: 'Suggest' };
            }
            return item;
          });
        },
      },
      ' ',
      '{',
      ',',
      '[',
      '.',
      '|'
    ),

    vscode.languages.registerHoverProvider(SELECTOR, {
      provideHover(document, position) {
        const root_ = schema();
        const range = document.getWordRangeAtPosition(position, /[A-Za-z_][\w-]*/);
        if (!root_ || !range) return null;
        const text = describeWord(
          root_,
          document.getText().split(/\r?\n/),
          position.line,
          range.start.character,
          document.getText(range)
        );
        return text ? new vscode.Hover(new vscode.MarkdownString(text), range) : null;
      },
    })
  );

  // ---- colours ----

  const legend = new vscode.SemanticTokensLegend(TOKEN_TYPES, []);
  context.subscriptions.push(
    vscode.languages.registerDocumentSemanticTokensProvider(
      SELECTOR,
      {
        provideDocumentSemanticTokens(document) {
          const builder = new vscode.SemanticTokensBuilder(legend);
          for (const token of tokenize(document.getText())) {
            builder.push(token.line, token.start, token.length, TOKEN_TYPES.indexOf(token.type), 0);
          }
          return builder.build();
        },
      },
      legend
    )
  );
}

function deactivate() {}

module.exports = { activate, deactivate };
