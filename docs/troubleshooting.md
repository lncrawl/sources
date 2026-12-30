# Troubleshooting

What a failure means, and where to look next. A failed run is rarely a dead end: most of the messages below
have one usual cause.

## Reading `try` output

- `ok` means that something was found, not that it is right. A title of `Home` is `ok`.
- `none` on a cover, author, tag list or synopsis is a warning. Many pages have none.
- `FAIL` names the field and the line of the spec it came from.
- `uv run poe read` shows the chapter list and the ends of the chapters, which `try` does not.
- `uv run poe resolve specs/<host>.yaml` shows the spec with its bases merged in.

## Messages

| Message                                                          | Meaning                                                                                      |
| ---------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| `matched no chapters`                                            | `toc.items` found nothing. Check the page first: the list is often [not on it](patterns.md#the-chapter-list-is-not-on-the-novel-page) |
| `no alternative in from produced a document`                     | Every alternative failed, and the message says how. If all did, a `var` is probably empty     |
| `{vars.x} has no value in this context`                          | The var found nothing. Check its `on:`. `on: novel` reads what the novel stage fetched, which may be JSON |
| `page: 'novel' has not been fetched yet`                         | Stages run in the order search, novel, toc, chapter. A stage can reuse an earlier page, never its own |
| `expected a node, got str`                                       | A step for markup comes after `text` or `paragraphs`. Move it before them                    |
| `only one of while, last, next may be set`                       | The base sets another one. Delete it with `null`: see [Overriding a base](patterns.md#overriding-a-base) |
| `a css selector needs a parsed document`                         | The answer is not HTML. Use `json:` for JSON                                                 |
| `produced nothing, and a novel needs a title`                    | The selector missed, and the page has no metadata. It may be a challenge or a parked domain  |
| `Chapter() got multiple values for keyword argument 'id'`        | A row field is named `id`, `body`, `images`, `success` or `crawler_version`. Call it `chapter_id` |
| `schema/source.v1.json is out of date`                           | `uv.lock` was upgraded without generating the schema again. The message has the command      |
| `lncrawl-sourcelib X refuses N of M served specs`                | A spec uses a key that the oldest supported app does not know. Leave the key out             |
| `lncrawl-sourcelib X resolves N of M served specs differently`   | Usually a `null` for a key that two bases set. Older apps delete only the nearer one. Give the key a value of its own, or extend the base above |

## The site asks for a person

The command prints nothing for about 90 seconds, and then names a challenge or a `403`. **This says nothing about
the spec, or about whether the site works.** The tool opens a hidden browser, which often cannot pass, and then
waits for somebody to answer.

Run it on a computer with a screen, on a home network, and answer the check in the window that opens. The
setting `SOURCELIB_BROWSER=headed` makes the window visible, for every command that reads a site:

```bash
# bash, and the terminal of macOS and Linux
SOURCELIB_BROWSER=headed uv run poe try specs/<host>.yaml <novel-url>
```

```powershell
# PowerShell on Windows
$env:SOURCELIB_BROWSER = "headed"
uv run poe try specs/<host>.yaml <novel-url>
```

- For a request the bot could not open, `uv run poe draft --headed "<novel-url>"` does the bot's work on your
  computer. For a report, `uv run poe fix --headed "<novel-url>"` does. `--headed` opens the window in any shell.
- Try it up to three times. Eleven sites that were written off as blocked worked this way, two of them only
  on the third try.
- Then stop for a while. Every try makes a site like this answer a little worse.
- `curl` proves nothing here. The tool passes for a real browser where `curl` does not.

## The site is gone, or looks gone

Check the size of the page and the address you end up on. `uv run poe explain` prints both first.

| What you see                                                 | What it is                                    |
| ------------------------------------------------------------ | --------------------------------------------- |
| a few kilobytes where you expect hundreds                    | a challenge or an error page, not the site    |
| about 475 bytes, `window.location.replace` and `js=eyJ`      | a live site behind a check for bots           |
| `ww1.`, `ww19.` and the like, or `/lander`                   | a parked domain. The site is gone             |
| about 4.6 KB titled `Redirecting...`, with `parklogic.com`   | a parked domain                               |
| a page from your internet provider                           | a block on your network, not a dead site      |

Check from a second network before anyone moves a spec to `disabled/`. A site that is wrongly turned off is
worse than one left alone, because the next person believes the reason in the file.

## It passes, and it is wrong

- **One page of chapters is missing.** The site numbers its pages from another number than `{page}` does. See
  [patterns.md](patterns.md#say-what-the-site-numbers-its-pages-from).
- **The text is mostly adverts, or has a menu in it.** `poe read` shows it. `poe fixtures` looks for it in the
  recorded chapters. If something it reports belongs there, such as a translator's own notes, name the host in
  [`body-expected.json`](../.github/body-expected.json) with the reason.
- **Every novel field is `ok`, and the body is empty.** The page's metadata fills in the title, authors and
  synopsis when a selector misses. Break a selector on purpose: if the value stays the same, the metadata is
  answering.
- **The title is the site's name.** The same thing: the selector missed.
- **The list ends in empty chapters.** Sites that sell early access list each tier like a chapter, such as
  `Chapter 2210 - 2230 Gold`. Drop them with
  [`reject` and `require`](patterns.md#the-list-has-rows-that-are-not-chapters).

## The recording passes, and the site fails

A recording tests the spec, never the site. If `poe try` fails and `poe fixtures` passes, the site changed. Fix
the spec, then record it again.
