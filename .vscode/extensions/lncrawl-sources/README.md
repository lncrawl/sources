# Lightnovel Crawler Sources

A VS Code extension for editing the definitions of this repository. It lives in the repository
and is not published anywhere.

## Installing

1. Run `uv sync` in the repository, so that `.venv` has sourcelib.
2. Open the repository folder in VS Code 1.89 or newer, and trust it.
3. Open the Extensions view. Under **Workspace Recommendations**, choose **Install Workspace
   Extension** on this one.

It updates with the repository: pull, then run **Developer: Reload Window**.

## What it does

Everything applies to the files in `specs/`, `disabled/` and `base/`.

- **Problems while you type.** The same checks as `poe check`, underlined in the document, for
  what is on screen and not yet saved. After a base is saved, the sites that extend it are checked
  too, and the ones that no longer read appear in the Problems panel.
- **Runs.** The line above `spec:` and the command palette (under **Sources**) offer:

  | Command | What it runs |
  | --- | --- |
  | Run on a Novel | `sourcelib run try <file> <link>` |
  | Run a Search | `sourcelib run search <file> <query>` |
  | Record a Fixture | `sourcelib run record <file> <link>` |
  | Replay the Fixture | `sourcelib run replay <file>` |
  | Show with Bases Merged | `sourcelib spec resolve <file>`, in a new tab |
  | New Source from a Novel Link | `sourcelib new <link>` |
  | New Base | creates `base/<name>.yaml` from a small template |
  | Explain a Page | `sourcelib explain <link>` |
  | Check Every Definition | `sourcelib spec check specs disabled base --strict` |

  A base reads no site, so running one asks which of the sites that extend it to run. The link or
  query given for a file is offered again the next time. A file with unsaved changes is saved
  before it runs.
- **Finding your way.** `extends:` and hook paths are links. Go to Definition on the name of a pipe
  or on `{vars.name}` leads to where it is declared, in the document or in a base. A base shows how
  many sites extend it, and lists them.
- **Colours.** Selectors, patterns, `{placeholders}` and the steps of a pipe are coloured by what
  they are. A plain YAML grammar shows all of them as one kind of string.

- **Suggestions.** Read from `schema/source.v1.json` of this checkout, so they follow the format:
  the keys that fit where the cursor is (without the ones already there), the steps of a pipe and
  the pipes that have a name (the ones of a base too), the bases after `extends:`, and inside a
  `{placeholder}` the names that stage has, the vars after `{vars.`, and the filters after `|`.
  Ctrl+Space asks anywhere. Hovering a key or a step shows what the schema says about it.

The Red Hat YAML extension, if installed, offers keys from the same schema as well, so a key can
appear twice in the list. The ones from this extension come first.

## Settings

| Setting | Default | For |
| --- | --- | --- |
| `lncrawlSources.python` | the `.venv` of the repository | The Python that checks documents |
| `lncrawlSources.runner` | `["uv", "run", "sourcelib"]` | The command that starts a run |
| `lncrawlSources.checkWhileTyping` | `true` | Checking before a document is saved |

`uv run` syncs first, which undoes `poe link`. To run against a linked sourcelib checkout, set the
runner to the `sourcelib` program inside `.venv`.

## Working on it

It is plain JavaScript with no build step, because VS Code loads the folder as it is.

- `extension.js` wires everything to the editor.
- `lib/tokens.js` decides the colours, `lib/repo.js` reads the layout of the repository,
  `lib/schema.js` finds where the cursor is and what the schema allows there, and `lib/complete.js`
  turns that into suggestions. None of them needs VS Code. `node test/run.js` checks them, against
  every definition here.
- `bridge.py` is a Python process the extension keeps running. It answers checks with sourcelib,
  one JSON document per line.

To try a change, press F5 with this folder open, or run **Developer: Reload Window** in a window
that has the extension installed. The **Sources** output channel shows what the checker says.

A key whose value is a selector or a pattern is listed at the top of `lib/tokens.js`. A new one
added to the format has to be added there, or its value is coloured as ordinary text.
