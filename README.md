# lncrawl sources

Source definitions for [Lightnovel Crawler](https://github.com/lncrawl/lightnovel-crawler).

A source tells the crawler how to read one website: where the title is, how to find the
chapter list, which element holds the chapter text. Here a source is **data, not code**. One
YAML file per host, validated against a published schema, interpreted at runtime by
`sourcelib` (on PyPI as `lncrawl-sourcelib`).

That means a broken site can be fixed by editing a few selectors, in an editor with
autocomplete, without writing Python and without waiting for an app release.

If you only read novels, there is nothing to do here. The app downloads these definitions by itself.

## Add or fix a source

A site that stopped working is worth a
[report](https://github.com/lncrawl/sources/issues/new?template=broken-source.yml), with the link of a novel
that shows it. For a new one there are four ways in, and only the last needs anything installed:

- **Ask for it.** Open a [request](https://github.com/lncrawl/sources/issues/new?template=new-source.yml)
  with the link of one novel. Every base here is tried on it, and where one reads it, the definition is
  drafted for you.
- **Use the app.** From version 4.14.1, an admin of a Lightnovel Crawler server can write a source in the web
  editor, try it there, and send it here as a pull request.
- **Open a dev container**, in [Codespaces](https://codespaces.new/lncrawl/sources), or in VS Code if you have
  Docker. The tools are installed and the editor completes field names.
- **Work on your own computer**, with [uv](https://docs.astral.sh/uv/). You do not need the application or
  its repository.

The last two use the same commands:

```bash
git clone https://github.com/lncrawl/sources && cd sources   # already done in a dev container
uv sync

uv run poe new https://example.com/novel/some-book           # enough for a site on a known platform

# otherwise, by hand
uv run poe explain https://example.com/novel/some-book       # what the page looks like
$EDITOR specs/example.com.yaml
uv run poe try specs/example.com.yaml https://example.com/novel/some-book
```

`new` tries every base on the novel and saves a spec for the one that reads it. It saves nothing
when none does.

`explain` prints a short structural summary of a page, including candidate selectors and how
many elements each one matches, which is usually enough to write the spec. `try` runs it and
reports what each field produced, or which field matched nothing and where.

Then open a pull request, with one host in each. It gets a comment showing what the spec read from the
live site. [CONTRIBUTING.md](CONTRIBUTING.md) has the rest, and
[docs/adding-a-source.md](docs/adding-a-source.md) is the walkthrough.

## When a change reaches users

Merging publishes nothing. A maintainer runs the **Release** workflow, which publishes every live spec, base
and hook at <https://lncrawl.github.io/sources/>, and installed apps pick it up from there.

While the app still ships a Python crawler for a host, it uses that one, unless its owner turned on the
setting that prefers these definitions.

## Layout

| Path                   | What lives there                                                                       |
| ---------------------- | -------------------------------------------------------------------------------------- |
| `specs/<host>.yaml`    | One live source per host. The filename is the host.                                    |
| `disabled/<host>.yaml` | Hosts that are down, blocking, protected or unfinished. Each says why in `disabled:`.  |
| `base/<name>.yaml`     | Shared definitions other specs extend. No `base_url`, so never registered as a source. |
| `hooks/`               | Python for the rare site that cannot be described as data: `sites/` for one host, `shared/` for several, `lib/` for helpers. |
| `fixtures/<host>/`     | Recorded pages, so a spec can be tested offline.                                       |
| `schema/`              | The JSON Schema that editors read.                                                     |
| `docs/`                | Guides: adding a source, a catalogue of patterns, and troubleshooting.                 |

Finding a source is always the same rule: `specs/` plus the host, lowercased, without
`www.` or a scheme.

`schema/source.v1.json` is the one generated file kept here, because editors read it from the working
tree. It records the `sourcelib` version that produced it in `x-generator`, and CI installs exactly that
version to regenerate and compare, so a format change shows up as a change to this file.

## The format

The [Source Definition Format](https://github.com/lncrawl/sourcelib/blob/main/docs/format.md) is the normative
definition: every field, the evaluation rules, the transform steps, and the hook contract. It
lives with the interpreter, because a grammar version covers the model, the step registry and
the hook points together and all three are implemented there.

Read it when the answer has to be exact. For getting a source written, [docs/](docs/) is
shorter and worked through examples.

A minimal source is two meaningful lines, because it inherits everything else:

```yaml
spec: 1
extends: base/wordpress.yaml
base_url: https://example.com/
```

## Licence

Apache-2.0, matching the `scraper` package. See [NOTICE](NOTICE) for why the definitions here
are independent of the crawler's own GPL-3.0-or-later code.
