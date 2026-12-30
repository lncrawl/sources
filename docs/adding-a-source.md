# Adding a source

This guide takes you from the link of a novel to a pull request. You do not need to know Python, and you do
not need the app. If you can find an element with your browser's "Inspect" tool, you know enough.

There are two shortcuts, and both are fine:

- **You only have a link.** Open a [request](https://github.com/lncrawl/sources/issues/new?template=new-source.yml).
  A bot runs step 2 of this guide for you, and opens the pull request itself when that is enough.
- **You use an AI tool.** The [README](../README.md#with-an-ai-tool) has a prompt for it. Come back to step 5,
  because the result still needs your eyes.

## A few words first

You will meet these words on every page of the guides:

| Word         | What it means                                                                               |
| ------------ | ------------------------------------------------------------------------------------------- |
| **source**   | One website the app can read. Also called a *spec*, after the file that describes it         |
| **spec**     | The YAML file of one source, such as `specs/example.com.yaml`                                |
| **base**     | A template in `base/` for a platform that many sites run on. A spec can *extend* one         |
| **novel URL** | The address of one novel's own page. Not the front page of the site, and not a chapter      |
| **toc**      | Short for "table of contents": the list of chapters                                         |
| **fixture**  | A recording of the pages a spec read. It lets the checks run again later without the site   |
| **hook**     | A small Python function, for the rare site that YAML cannot describe                         |

A spec answers three questions: where is the **title**, where are the **chapter links**, and where is the
**text** of a chapter. Everything else is optional.

## 1. Get ready

The quickest way is to open the repository in [Codespaces](https://codespaces.new/lncrawl/sources), where the
tools are already installed. Keep in mind that many sites block machines in the cloud, so a site may answer
at home and refuse you there.

On your own computer, install [uv](https://docs.astral.sh/uv/) and run:

```bash
git clone https://github.com/lncrawl/sources
cd sources
uv sync
```

Every command in this guide works the same way in bash, in PowerShell and in the VS Code terminal.

Then pick a novel on the site to test with. A short one, with a few dozen chapters, makes every test quick.
Open it in your browser and note three things: how many chapters it has, what the first one is called, and
what the last one is called. You will compare against them later.

## 2. Let the tool try

```bash
uv run poe draft https://example.com/novel/some-title
```

This first checks whether the site already has a file. Then it tries every template in `base/` on your novel.
If none of them fits, it looks at the pages and tries to work a spec out by itself. It can take a few minutes.

The last line it prints tells you where you stand:

| Last line                     | What happened                                    | What to do                       |
| ----------------------------- | ------------------------------------------------ | -------------------------------- |
| `drafted: specs/<host>.yaml`  | A template reads the site. The spec is three lines long | Go to step 5              |
| `built: specs/<host>.yaml`    | No template fits, and the tool wrote a full spec | Go to step 5, and read every line that starts with `look:` |
| `partly: specs/<host>.yaml`   | A template finds the chapters, but not their text | Go to step 3 for the chapter text |
| `unread`                      | The tool could not work it out                   | Go to step 3                     |
| `known`                       | The site already has a spec                      | See [Fixing a source](fixing-a-source.md) |
| `disabled`                    | The site was turned off, and the reason is printed | See [Fixing a source](fixing-a-source.md#bringing-a-site-back) |
| `unreachable`                 | The site refused the tool                        | See [The site asks for a person](troubleshooting.md#the-site-asks-for-a-person) |

## 3. Look at the pages

Two commands describe a page for you, so that you do not have to read its HTML:

```bash
uv run poe explain https://example.com/novel/some-title
uv run poe text https://example.com/novel/some-title/chapter-1
```

`explain` reads the novel's page. It prints how big the page is, what repeats on it and how often, and which
scripts hold data. The chapter list is usually the thing that repeats about as many times as the novel has
chapters, and `explain` prints a selector for it.

`text` reads one chapter. It finds the element that holds the story, prints a selector for it, and shows how
the text starts and ends. It also lists what else sits inside that element, such as adverts or share buttons,
which you may want to strip.

Sometimes `explain` finds nothing that repeats:

```text
No repeated structure found. The chapter list may be built by scripts,
in which case try `render: true`, or it may live behind another request.
```

That means the list is not in the page as it arrives. It is loaded afterwards, or kept as data inside a
script. [Patterns](patterns.md) starts with a table of these cases, and each one has an example to copy.

## 4. Write the spec

Create `specs/<host>.yaml`. The filename is the host of the site: lowercase, without `https://`, without
`www.`, and without a slash at the end. For `https://www.Example.com/` that is `specs/example.com.yaml`.

Here is a complete spec. Replace the three selectors with the ones you found:

```yaml
spec: 1
base_url: https://example.com/
language: en

novel:
  title: { css: h1.entry-title }

toc:
  request: { page: novel } # the chapter list is on the novel's page
  items:
    css: ul.chapter-list li a # one match for each chapter
    fields:
      title: {} # the text of the link
      url: { attr: href } # where the link goes

chapter:
  body: { css: "#chapter-content" }
```

Some things that are good to know while you write:

- **Only the title, the chapter rows and the body are needed.** The cover, authors, tags and synopsis are read
  from the page's own metadata when you leave them out. Add one only when the result is missing or wrong.
- **Each entry in `fields` reads inside its own row.** In the example a row is the link itself, so `{}` is the
  link's text and `{ attr: href }` is its address. If your rows are `li` elements instead, write
  `title: { css: a }` and `url: { css: a, attr: href }`.
- **Do not write a `pipe` unless the site needs one.** Every field already has sensible cleaning steps, and a
  `pipe` of your own replaces them.
- **Prefer selectors that will last.** An `id` or a plain class name is good. A class such as `css-1x2y3z` was
  generated by a tool and will change the next time the site is updated.
- **If the site runs on a known platform,** start from its template and write only what differs:

  ```yaml
  spec: 1
  extends: base/wordpress.yaml
  base_url: https://example.com/
  ```

  [Patterns](patterns.md#identifying-the-shape) lists the templates and how to recognise each.

[Reference](reference.md) lists every key and step. If you use VS Code, the
[extension in this repository](../.vscode/extensions/lncrawl-sources/README.md) suggests keys as you type and
underlines mistakes.

## 5. Run it and read the result

This is the step that matters most, and it applies just as much when the tool wrote the spec.

```bash
uv run poe try specs/example.com.yaml https://example.com/novel/some-title --pages pages.gz
uv run poe read specs/example.com.yaml https://example.com/novel/some-title --pages pages.gz
```

`try` runs the spec on the live site and reports on each field:

```text
  ok    novel.title (example.com.yaml:6)
          The Name of the Novel
  ok    novel.cover (example.com.yaml:2)
          https://example.com/covers/some-title.jpg
  none  novel.authors (example.com.yaml:2)
  ok    toc.items  48 chapters (example.com.yaml:10)
          Prologue | Chapter 1 | Chapter 2
  ok    chapter.body  chapter 1: 10796 characters (example.com.yaml:17)
          <p>The first words of the story...

  48 chapters in 1 volume(s)
  warning: novel.authors produced nothing

  PASSED
```

`ok` means that something was found, `none` means that nothing was, and `FAIL` names the field and the line of
your spec that caused it.

`read` prints the title, the first and last chapters of the list, and how three chapters start and end.

`--pages pages.gz` keeps the pages in a file, so the next run answers from the file and does not ask the
site again. That makes each try quick, and it is kind to the site. Delete the file when you are done, or when
you want fresh pages.

**`PASSED` only says that something was found. It does not say that it is right.** Go through this list with
the site open in your browser:

- The title is the novel's name. It is not the name of the site, and nothing is added to it.
- The number of chapters matches the site.
- The first and last titles are the ones you noted in step 1, and the order is right.
- No row is a menu link, a "latest chapters" box, or a locked chapter.
- A chapter starts and ends with the story. There are no adverts, share buttons, comments, or "next chapter"
  links in it.
- No chapter is empty, or much shorter than the others.
- A field that says `none` is really missing from the page.

When something is off, these are the usual answers:

| What you see                         | What to try                                                                 |
| ------------------------------------ | --------------------------------------------------------------------------- |
| Too many chapters                    | A narrower selector for the rows                                            |
| Too few, or exactly one page of them | The list is spread over pages. See [The list is paged](patterns.md#the-list-is-paged) |
| The newest chapter comes first       | Add `reverse: true` under `items`                                           |
| Locked chapters in the list          | See [The list has rows that are not chapters](patterns.md#the-list-has-rows-that-are-not-chapters) |
| Adverts or notes in the text         | See [A body with junk in it](patterns.md#a-body-with-junk-in-it)            |
| An error message                     | Look it up in [Troubleshooting](troubleshooting.md#messages)                |

Change one thing at a time, and run both commands again.

A few more options help while you work:

- `try --toc-pages 4` reads only the start of a long, paged list.
- `try --sample 10` reads ten chapters, where it normally reads only a few. Do this once at the end, because odd
  chapters tend to come in groups.
- `read --chapter 12` prints chapter 12 in full, for when one chapter looks suspicious.

Then two last checks:

1. **Try a second novel.** One spec serves every novel on the site, so nothing in it may depend on the one
   you tested with.
2. **Try the search.** The commands above never run it, and a broken search looks just like one that found
   nothing. This asks it for a novel you know the site has:

   ```bash
   uv run poe find-search specs/example.com.yaml https://example.com/novel/some-title
   ```

   If the spec has no search yet, or the search does not find the novel, the command looks for the search box
   of the site and works the `search` section out. Run it again with `--save` to write that to your spec. If it
   finds no way, see [The site has a search](patterns.md#the-site-has-a-search).

## 6. Record it

```bash
uv run poe record specs/example.com.yaml https://example.com/novel/some-title
```

This saves the pages your spec read into `fixtures/example.com/`. From then on, the checks replay them on
every pull request and notice when a later change breaks your spec. Record the short novel, since the file
goes into the repository. The `draft` tool records by itself, so record again only if you changed the spec
afterwards.

You can run the checks on your own computer too. The first two take seconds. The last one runs everything and
takes a few minutes, so it is optional: the pull request runs the same checks for you.

```bash
uv run sourcelib spec check specs/example.com.yaml
uv run poe fixtures example.com
uv run poe all
```

## 7. Open the pull request

Put one site in each pull request, and paste the output of `try` into the description. Add a link to the
novel you tested as well.

A few minutes later, a comment appears on the pull request with your spec run on the live site. Some sites
block the machine that does this, so a failure in that comment does not always mean that your spec is wrong.

Merging does not reach the apps by itself. A maintainer publishes a release from time to time, and installed
apps pick the new source up from there.

## When the site will not cooperate

- **It asks whether you are human.** See [The site asks for a person](troubleshooting.md#the-site-asks-for-a-person).
- **The chapters need a login or a payment.** Leave those chapters out of the list. A spec never works around
  a paywall.
- **It cannot be described in YAML.** The text may be encrypted, or the next page may depend on a calculation.
  Such a site needs a hook. See [Writing a hook](writing-a-hook.md), which starts with a list of things that
  look as if they need code and do not.
- **You are stuck.** Open the pull request anyway and say what you saw. A half-finished spec with a clear
  description is a good start for somebody else.
