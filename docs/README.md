# Guides

Everything you need to add a website to Lightnovel Crawler, or to repair one that stopped working.

## Step by step

| Guide                                    | Read it when                                                      |
| ---------------------------------------- | ----------------------------------------------------------------- |
| [Adding a source](adding-a-source.md)    | A site is missing. Start here if you are new, it explains the words |
| [Fixing a source](fixing-a-source.md)    | A site is broken, moved, turned off, or reads the wrong thing     |
| [Writing a hook](writing-a-hook.md)      | A site cannot be described in YAML and needs a little Python      |

## To look things up

| Page                                     | What is in it                                                     |
| ---------------------------------------- | ----------------------------------------------------------------- |
| [Patterns](patterns.md)                  | The shapes real sites come in, with an example to copy for each   |
| [Reference](reference.md)                | Every key, placeholder, step and command, in short                |
| [Troubleshooting](troubleshooting.md)    | What an error message means, and what to do when a site refuses you |

The rules for a pull request are in [CONTRIBUTING.md](../CONTRIBUTING.md).

## Where the exact rules are

These pages are short on purpose. The complete definition is the
[Source Definition Format](https://github.com/lncrawl/sourcelib/blob/main/docs/format.md), which lives with
[sourcelib](https://github.com/lncrawl/sourcelib), the program that reads the files. It describes every field,
every default and the order in which things happen. If a page here disagrees with it, the page is wrong, and
we would like to hear about it.

## For AI tools

An AI tool that works in this repository reads [AGENTS.md](../AGENTS.md) and the step lists in
`.claude/skills/`. Those say the same as the guides above, in a shorter form that is written for a model.
The [README](../README.md#with-an-ai-tool) has prompts you can paste.
