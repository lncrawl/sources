---
name: add-source
description: Write a source definition for a host nobody has yet — letting `poe new` find the base, reading a page with explain when none fits, the fields that are actually required, verifying against the live site, and recording a fixture. Use when adding a host or writing in specs/. For a spec that exists and misbehaves, use fix-source.
---

# Writing one host's spec

Read [docs/adding-a-source.md](../../../docs/adding-a-source.md) for the walkthrough and
[docs/patterns.md](../../../docs/patterns.md) for the shape catalogue. This file is what those do not
say: how to work efficiently and where the time goes. If the host already has a spec, read the
`fix-source` skill instead.

## Order of operations

1. **Check `disabled/` and `specs/` first.** A file in `disabled/` says why it was turned off. If the
   site is back, `git mv` it and delete the `disabled:` line. Writing a fresh spec throws away the
   reason someone recorded.
2. **`poe new <novel-url>`.** It tries every base and saves the spec if one fits. Then read the titles
   and a body, and skip to `poe record`. It saves nothing when none fits, and then carry on here.
   Give it a novel's address: a front page works only when its links have one of the usual shapes. It
   stops at a page that asks for a person, and that is about the host's protection, not its theme.
3. **`poe explain <novel-url>`.** Never open the raw HTML first: it is hundreds of kilobytes and the
   digest is a few. What it tells you that matters most is whether the chapter list is in the page at
   all, and whether the site is a JSON shell.
4. **Extend the nearest base before writing anything from nothing.** `poe new` prints how many chapters
   each one found, and one that nearly fits often needs a single field overridden.
5. **`poe try`, and read the field lines.**
6. **`poe record`** once it passes, then **`poe all`**.

## The digest tells you the shape

| The digest says                          | Reach for                     |
| ---------------------------------------- | ----------------------------- |
| repeated `li.wp-manga-chapter`           | `base/wordpress.yaml`         |
| the same, body is images                 | `base/wordpress-manga.yaml`   |
| `/category/<slug>/` in the novel URL     | `base/wpcategory.yaml`        |
| `/tag/<slug>/` in the novel URL          | `base/wptag.yaml`             |
| the same two on `*.wordpress.com`        | `base/wpcom-category.yaml`, `base/wpcom-tag.yaml` |
| a WordPress page listing its own chapters | `base/wp-blog.yaml`          |
| `/search/label/<name>` in the novel URL  | `base/blogger.yaml`           |
| `fictioneer` in class names or assets    | `base/fictioneer.yaml`        |
| `eplister`, `listupd`, `bixbox`          | `base/mangastream.yaml`       |
| a data script, no repeated structure     | `json:`, not selectors        |
| "the chapter list may be built by scripts" | `toc.request.from`          |

## Write less than you think

Only `novel.title`, `toc.items` and `chapter.body` are required. Leave a field out and the interpreter
reads the page's own metadata: OpenGraph, then JSON-LD, then the document title. A missing cover,
author, tag list or synopsis is a warning, not a failure.

Declare `pipe:` only when the site is unusual. Every field kind has a default, and **a declared pipe
replaces the default rather than extending it**, so a needless one silently drops the deduplication or
paragraph handling you were relying on.

**An override of one key merges with the base's rest.** Writing `url: { attr: href }` under a base that
declared `url: { css: a, attr: href }` keeps the `css`, so the extractor still looks *inside* the row.
Where the row is the anchor, nothing matches and every row drops. Delete the inherited key with
`css: null`, and run `poe resolve` whenever an override does not seem to take.

To add one step to a base's body pipe, reference the base's own by name rather than respelling it:
`pipe: [{strip_css: [...]}, clean_body]`. Do not redeclare `pipes.clean_body` in the child to do it,
because a mapping merges by key and the name would then refer to itself.

## Reading the result honestly

The exit code is the least useful part of the output.

- `ok` with a wrong-looking sample is the failure that matters. A title of `Home`, a synopsis that is
  the site's marketing blurb, a body of advertising: all `ok`.
- A chapter **count** is not a chapter **list**. Read the titles, and check the first and last are the
  first and last.
- If the count is short by a suspiciously round number, suspect pagination. `first` defaults to 1, so
  a site numbering from zero loses a page and still passes until the spec says `first: 0`. A feed
  addressed by item index sets `step` to the page size, and that size must be one the host serves in
  full.
- **A green trial says nothing about search.** A trial takes a novel URL, a fixture records a novel
  crawl, and `check` validates structure, so a search stage that answers nothing looks exactly like a
  host with no results. One base's search had never returned a row and every gate was green.

`poe resolve specs/<host>.yaml` is the answer to "but the base sets that".

Two flags while iterating. `--toc-pages 4` stops the chapter-list walk early, which is where a trial
spends its time, and the report says the count was truncated. `--sample 25` reads more bodies before
you believe it: samples are spread evenly across the list, and a theme's oddities come in runs, so the
last bug found this way showed up in exactly one of three sampled chapters.

**Iterate on a short novel.** Every change to a selector is another run against the site, and a novel
of a thousand chapters makes each one fetch a page of half a megabyte. Pick one with a few dozen
chapters to write the spec and to record, then run the long one once at the end, for the count and for
pagination.

**Keep the pages between runs.** `sourcelib run try specs/<host>.yaml <url> --pages <file>` saves
every page it fetches in the file and answers from it on the next run, so rewriting a selector does
not ask the site again. Put the file outside the repository, and delete it once the site may have
changed. `sourcelib run replay <host>` replays one recording instead of all of them.

`poe search specs/<host>.yaml "a title the host carries"` runs the search stage. It takes no novel
URL, and it is the only thing that reaches search at all.

## When it will not cooperate

A site that needs an `if`, arithmetic, decryption, or a protocol the format does not model gets a
hook. Read the `write-hook` skill first, and check `hooks/shared/` before writing one: a hook shared
by five hosts beats five copies, and copy-per-source is exactly what the Python corpus accumulated.

Before concluding a host is dead: a parked domain, a Cloudflare challenge and an ISP block page all
answer `200`. Check the byte count and the redirect target, and check from a second network.

**A challenge is not a verdict until you have watched one.** The solver runs hidden first and opens a
window only later, and that window waits for a *person*. Unattended it fails and says so, which is
indistinguishable from a host that cannot be cleared. Run `SOURCELIB_BROWSER=headed` and sit with it,
and retry three times: eleven hosts recorded as permanently blocked all served real markup once
someone watched, two of them only on the third attempt. Then stop — repeated tries degrade what a
challenged host will give you, and a host answering worse than it did is not evidence about the host.

The signatures worth knowing, all measured on this corpus: a ~4.6 KB page titled `Redirecting...`
whose script names `router.parklogic.com` is a parked domain, and its size varies with the domain's
length because the name is interpolated. A ~475 byte body doing `window.location.replace` with a
`js=eyJ...` JWT is a live site behind a bot check. A 114 byte body redirecting to `/lander` is
parked. Nearly half the template-covered hosts turned out to be one of these.
