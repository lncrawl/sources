---
name: write-hook
description: Write Python in hooks/ of lncrawl/sources, for a site that YAML cannot describe. Use when a spec needs an if, arithmetic, decryption, a signed request or a login.
---

# Writing a hook

A hook is the last resort, and gets a closer review than a spec. For a case this page leaves open, see section 9 of the
[format](https://github.com/lncrawl/sourcelib/blob/main/docs/format.md).

## 1. Make sure you need it

| You want to                            | YAML does it with                                                |
| -------------------------------------- | ---------------------------------------------------------------- |
| find a list that is not on the page    | `toc.request.from`, which tries several requests                 |
| read JSON, or HTML inside JSON         | `json`, or `json` with `css`                                     |
| read data a script assigns             | `regex` up to the `=`, and `json` for the path                   |
| read every entry of a list             | `*` in the path: `genres.*.name`                                 |
| find an element by its text            | `:-soup-contains("...")`                                         |
| use an id or a token from another page | `vars`, with a request of its own if needed                      |
| post a form with hidden inputs         | `form` to collect them, `payload` for your own values            |
| build an address out of ids            | a template: `url: "{origin}/novel/{vars.dir}/{item.chapter_id}"` |
| page from zero, or by the first row    | `first: 0`, or `step` set to a page size the site returns in full |
| read a page count from a header        | `last: { header: X-WP-TotalPages }`                              |
| read a chapter that has several pages  | `paginate` in `chapter.request`                                  |

A hook is right for decryption, for an `if` or arithmetic, for paging by a start and an end or where only the answer
knows the next address, and for a step that needs a `{vars}` or `{query}` value.

Look in `hooks/shared/` first. If five or more sites need the same thing, say so instead of writing another copy: the
format is missing a feature.

## 2. Put it in the right place

| It serves     | Path                                                     |
| ------------- | -------------------------------------------------------- |
| one host      | `hooks/sites/<host>.py`, all its hooks in this one file  |
| several hosts | `hooks/shared/<name>.py`, also when a base needs it      |
| other hooks   | `hooks/lib/<name>.py`. Never named by a spec             |

`poe layout` checks these:

- Never import from `hooks/sites/`.
- Import only what `HOOK_IMPORTS` in `.github/scripts/check_layout.py` lists. Add a missing module in the same pull
  request.
- Never open a file, start a program or make a client. Requests go through `ctx.session`. No `eval`, `exec`, `open` or
  dunder attributes.

## 3. Write it

The name of the function is the point it serves, with `_` for the dot: `toc.items` is `toc_items`.

| Point                                                               | Arguments           | Is given                            | Returns                                 |
| ------------------------------------------------------------------- | ------------------- | ----------------------------------- | --------------------------------------- |
| `search.request`, `novel.request`, `toc.request`, `chapter.request` | `(target, ctx)`     | The address of the stage, or the query | A document                           |
| `novel.<field>`, `chapter.url`, `chapter.body`                      | `(value, doc, ctx)` | What the spec found, maybe nothing  | The value to use                        |
| `search.items`                                                      | `(value, doc, ctx)` | The rows the spec found             | Rows, as mappings                       |
| `toc.items`                                                         | `(value, doc, ctx)` | An empty list                       | Rows, as mappings, in final order       |
| `toc.volumes`                                                       | `(value, doc, ctx)` | An empty list                       | Mappings with a `title`, volume 1 first |
| `login`                                                             | `(ctx)`             |                                     | Nothing                                 |
| `check_response`                                                    | `(response, ctx)`   | Every response of the crawl         | A reason, or nothing for a real page    |

- `doc` is the document of the stage. For `chapter.url` it is the chapter list. `chapter.body` runs once for each page
  of a chapter. `toc.items` replaces the list of the spec, with its sorting and its paging.
- `ctx.session.fetch(method, url)` makes a request. It takes `headers`, one of `form`, `json` or `data`, and `encoding`.
  The response has `url`, `text`, `headers` and `status`.
- `ctx.spec` is the merged spec. Do not change it. `ctx.vars` holds the vars.
- `ctx.state` lasts for one crawl. Use `ctx.key(name)` for a key in it. A chapter must not depend on what another
  chapter put there, since chapters run in parallel.
- **Never keep anything about a crawl in a global.** All crawls share the module.
- When a page says that the site was asked too much, raise `Blocked(Layer.BEHAVIOURAL, reason, url)`, as
  `hooks/sites/wtr-lab.com.py` does. An HTTP 429 needs no hook.
- Type the parameters as `Any`.
- The docstring says what YAML could not do, and what you tried. `hooks/shared/blogger_feed.py` is a good example.

Name it in the spec:

```yaml
hooks: hooks/sites/example.com.py # every point the file defines
```

Finish with steps 4 and 5 of the `add-source` skill, and `uv run poe lint-fix`.

**For a `login` hook, read [login.md](login.md) in this folder too.**
