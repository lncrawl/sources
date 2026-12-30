<div align="center">

<img src="https://raw.githubusercontent.com/lncrawl/lightnovel-crawler/dev/res/lncrawl-icon.png" width="112" alt="Lightnovel Crawler" />

# Lightnovel Crawler Sources

**One small file for each website tells [Lightnovel Crawler](https://github.com/lncrawl/lightnovel-crawler) how to read it.**

[![Checks](https://img.shields.io/github/actions/workflow/status/lncrawl/sources/validate.yml?branch=main&label=checks&logo=github&logoColor=white)](https://github.com/lncrawl/sources/actions/workflows/validate.yml?query=branch%3Amain)
[![Release](https://img.shields.io/github/v/release/lncrawl/sources?label=release)](https://github.com/lncrawl/sources/releases/latest)
[![sourcelib](https://img.shields.io/pypi/v/lncrawl-sourcelib?label=sourcelib&logo=pypi&logoColor=white)](https://pypi.org/project/lncrawl-sourcelib/)
[![License](https://img.shields.io/github/license/lncrawl/sources)](LICENSE)

[**Supported sites**](https://lncrawl.github.io/sources/) |
[**Request a site**](https://github.com/lncrawl/sources/issues/new?template=new-source.yml) |
[**Report a broken site**](https://github.com/lncrawl/sources/issues/new?template=broken-source.yml) |
[**Add or fix a source**](#add-or-fix-a-source) |
[**Guides**](docs/README.md)

</div>

---

A source is a YAML file that says where things are on one website. This one is complete:

```yaml
spec: 1
base_url: https://example.com/
language: en

novel:
  title: { css: h1.entry-title }

toc: # the chapter list
  request: { page: novel }
  items:
    css: ul.chapter-list li a
    fields:
      title: {}
      url: { attr: href }

chapter:
  body: { css: "#chapter-content" }
```

Many sites run on the same platform, and then a template does the work:

```yaml
spec: 1
extends: base/wordpress.yaml
base_url: https://example.com/
```

You do not need to know Python to write or fix one, and a fix does not have to wait for a new version of the app.

## Using the sources

**To read novels, you do not need anything from here.** The app downloads these files by itself.

- **Is my site supported?** Look it up in the [list of sites](https://lncrawl.github.io/sources/). A site that is
  switched off says why.
- **It is missing.** [Request it](https://github.com/lncrawl/sources/issues/new?template=new-source.yml) with a link to
  one novel. Sites with novels and sites with comics are both welcome.
- **It stopped working.** [Report it](https://github.com/lncrawl/sources/issues/new?template=broken-source.yml) with a
  link to a novel that shows the problem.

A bot reads every request and report. It opens a pull request with a source or a fix, or says why it could not.

## Add or fix a source

Open this repository in [Codespaces](https://codespaces.new/lncrawl/sources), or in VS Code with Docker, and the
tools come installed. On your own computer you need [uv](https://docs.astral.sh/uv/), but not the app:

```bash
git clone https://github.com/lncrawl/sources && cd sources
uv sync
```

**1. Let the tool try.** Give it the page of one novel, not the front page of the site.

```bash
# A new site: try every template, and work a source out from the pages if none fits
uv run poe draft https://example.com/novel/some-book

# A broken site: find the fault, and repair the source if the pages show how
uv run poe fix https://example.com/novel/some-book
```

**2. If that is not enough, edit the file yourself.** These show what is on the pages, with selectors to use:

```bash
# The novel and its chapter list
uv run poe explain https://example.com/novel/some-book

# The text of a chapter
uv run poe text https://example.com/novel/some-book/chapter-1
```

**3. Test it on the live site,** also when the tool wrote it.

```bash
# What each field reads
uv run poe try specs/example.com.yaml https://example.com/novel/some-book

# The chapter list, and how chapters start and end
uv run poe read specs/example.com.yaml https://example.com/novel/some-book
```

> [!IMPORTANT]
> A wrong source can pass every test. Compare the result with the site in your browser. Look for missing chapters,
> menu links among the chapters, and adverts in the text.

**4. Open a pull request** with one site in it. A comment on it will show what the source read from the live site.

[Adding a source](docs/adding-a-source.md) and [Fixing a source](docs/fixing-a-source.md) are the full walkthroughs,
[Troubleshooting](docs/troubleshooting.md) explains what a failure means, and [CONTRIBUTING.md](CONTRIBUTING.md) has
the rules.

From version 4.15.0 of the app, an admin of a server can also write a source in the web editor, test it, and send it
here as a pull request.

### With an AI tool

Claude Code, Codex, Cursor and similar tools can do most of this work. Use one that can run commands inside a clone
of this repository. A chat window that cannot run anything only guesses at selectors.

- **Run it on your own computer.** Many sites block cloud machines, and then a source that is fine looks broken.
- **Give it one novel,** best one with a few dozen chapters, and say what your browser shows: how many chapters there
  are, and what the first and last are called.
- **Do one site at a time,** in a new conversation, and check the result yourself as in step 3.

<details>
<summary><b>Prompt to add a site</b></summary>

```text
Read AGENTS.md, then follow .claude/skills/add-source/SKILL.md step by step.

Add a source for this novel: https://example.com/novel/some-book
In my browser it has 48 chapters, from "Prologue" to "Epilogue".

Show me the output of `poe try` and `poe read` when you are done. If something does not
work, tell me what you saw instead of guessing. Do not commit.
```

</details>

<details>
<summary><b>Prompt to fix a site</b></summary>

```text
Read AGENTS.md, then follow .claude/skills/fix-source/SKILL.md step by step.

Fix the source for example.com. This novel shows the problem:
https://example.com/novel/some-book
It finds 20 chapters, but the site has 312.

Tell me the cause before you change anything, and show me the output of `poe try` and
`poe read` when you are done. If something does not work, tell me what you saw instead of
guessing. Do not commit.
```

</details>

If the site asks whether you are human, the tool cannot answer for you.
[Run the test in a visible browser](docs/troubleshooting.md#the-site-asks-for-a-person) and answer it yourself.

## How a change reaches users

```mermaid
flowchart LR
    A[Pull request] --> B[Checks] --> C[Merge] --> D[Release] --> E[Apps]
```

Merging alone reaches nobody. A maintainer runs the **Release** workflow, which checks everything again and publishes
the files to <https://lncrawl.github.io/sources/>. Installed apps download them from there.

<details>
<summary><b>Older versions of the app</b></summary>

- The app uses these files from version 4.15.0 on. CI checks that the oldest version still supported can read every
  source.
- Versions before that have Python crawlers of their own, and take only the list of disabled sites from here.
- A Python crawler that somebody added to their own app is used only for a site with no file here, in `specs/` or in
  `disabled/`.

</details>

## What is in this repository

| Path                   | Contents                                                                  |
| ---------------------- | ------------------------------------------------------------------------- |
| `specs/<host>.yaml`    | One source for each supported site                                        |
| `disabled/<host>.yaml` | Sites that are switched off. The `disabled:` line says why                |
| `base/<name>.yaml`     | Templates that sources can extend                                         |
| `hooks/`               | Python helpers for the few sites that YAML cannot describe                |
| `fixtures/<host>/`     | Recorded pages, used to test a source offline                             |
| `schema/`              | The JSON Schema that editors use for autocomplete                         |
| `docs/`                | [Guides](docs/README.md) for writing and fixing sources, with examples    |

[sourcelib](https://github.com/lncrawl/sourcelib) reads these files, in the app and in the commands above. Its
[Source Definition Format](https://github.com/lncrawl/sourcelib/blob/main/docs/format.md) describes every field and
rule.

## License

[Apache-2.0](LICENSE). The crawler itself is GPL-3.0-or-later, and [NOTICE](NOTICE) explains why these sources are
independent of its code.
