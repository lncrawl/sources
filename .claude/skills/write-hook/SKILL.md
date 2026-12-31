---
name: write-hook
description: Write the Python for a site that YAML cannot describe. Covers when a hook is justified, the hook points and their signatures, the context object, where the file goes, the imports CI allows, and login hooks. Use when working in hooks/, or when a spec needs an if, arithmetic, decryption, a signed request or a protocol the format does not model.
---

# Writing a hook

A hook is Python in a repository of data, so it is the last resort and gets a closer review. This page has
the contract. Section 9 of the [format](https://github.com/lncrawl/sourcelib/blob/main/docs/format.md) is the
full text, for a case this page leaves open.

## 1. Make sure you need it

| You want to                              | YAML does it with                                                          |
| ---------------------------------------- | -------------------------------------------------------------------------- |
| find a list that is not on the page      | `toc.request.from`, which tries several requests                           |
| read JSON, or HTML inside JSON           | `json`, or `json` with `css`                                               |
| read data a script assigns               | `regex` up to the `=`, and `json` for the path                             |
| read every entry of a list               | `*` in the path: `genres.*.name`                                           |
| find an element by its text              | `:-soup-contains("...")`                                                   |
| use an id or a token from another page   | `vars`, with a request of its own if needed                                |
| post a form with hidden inputs           | `form` to collect them, `payload` for your own values                      |
| build an address out of ids              | a template: `url: "{origin}/novel/{vars.dir}/{item.chapter_id}"`           |
| page from zero, or by the first row      | `first: 0`, or `step` set to a page size the site returns in full          |
| read a page count from a header          | `last: { header: X-WP-TotalPages }`                                        |
| read a chapter that has several pages    | `paginate` in `chapter.request`                                            |

A hook is right for decryption, for a value that needs an `if` or arithmetic, for paging by a start and an end, or
where only the answer knows the next address, and for a step that needs a `{vars}` or `{query}` value in its arguments.

Look in `hooks/shared/` first. If five or more sites need the same thing, the format is missing a feature: say so
instead of writing another copy.

## 2. Put it in the right place

| It serves      | Path                     |
| -------------- | ------------------------ |
| one host       | `hooks/sites/<host>.py`, all of that host's hooks in the one file |
| several hosts  | `hooks/shared/<name>.py` |
| other hooks    | `hooks/lib/<name>.py`. Never named by a spec |

- **A hook must not import from `hooks/sites/`.** The loader refuses it, and so does CI.
- **A hook imports only what `HOOK_IMPORTS` in `.github/scripts/check_layout.py` lists**: text, codecs, parsing,
  `bs4`, the ciphers of `cryptography`, parts of `sourcelib`, the errors of the scraper, and other hooks. A
  module the list lacks is added to it in the same pull request.
- Every installed app runs a hook, so it never opens a file, starts a program or makes a client of its own: a
  request goes through `ctx.session`. `poe layout` also refuses `eval`, `exec`, `open` and dunder attributes.
- If a base needs the hook, put it in `hooks/shared/` and bind it in the base.

## 3. Write it

The function's name is the point it serves, with an underscore for the dot: `toc.items` is `toc_items`.

| Point                                                              | Function              | Is given                               | Returns                               |
| ------------------------------------------------------------------ | --------------------- | -------------------------------------- | ------------------------------------- |
| `search.request`, `novel.request`, `toc.request`, `chapter.request` | `(target, ctx)`       | The stage's address, or the query      | A document                            |
| `novel.<field>`, `chapter.url`, `chapter.body`                     | `(value, doc, ctx)`   | What the spec produced, maybe empty    | The value to use                      |
| `search.items`                                                     | `(value, doc, ctx)`   | The rows the spec produced             | Rows, as mappings                     |
| `toc.items`                                                        | `(value, doc, ctx)`   | An empty list                          | Rows, as mappings, in final order     |
| `toc.volumes`                                                      | `(value, doc, ctx)`   | An empty list                          | Mappings with a `title`, volume 1 first |
| `login`                                                            | `(ctx)`               |                                        | Nothing                               |
| `check_response`                                                   | `(response, ctx)`     | Every response of the crawl            | A reason, or nothing for a real page  |

- `doc` is the stage's document. For `chapter.url` it is the chapter list. `chapter.body` runs once for each
  page of a chapter. `toc.items` replaces the declared list, its sorting and its paging.
- `ctx.session.fetch(method, url)` makes a request. It takes `headers`, one of `form`, `json` or `data`, and
  `encoding`, and returns a response with `url`, `text`, `headers` and `status`.
- `ctx.spec` is the resolved spec. Do not change it. `ctx.vars` holds the vars.
- `ctx.state` lasts for one crawl. Use `ctx.key(name)` for a key in it, so that two hooks cannot collide. A
  chapter must not depend on what another chapter put there: chapters run in parallel.
- **Never keep anything about a crawl in the module.** It is loaded once and shared by all of them.
- When a page of the site says that it was asked too much, raise `Blocked(Layer.BEHAVIOURAL, reason, url)` from
  `scraper.exceptions` and `scraper.layers`, as `hooks/sites/wtr-lab.com.py` does. The app then waits, as after an
  HTTP 429, which needs nothing from a hook.
- Type the parameters as `Any`.
- The docstring says what YAML could not do, and what you tried. `hooks/shared/blogger_feed.py` is a good example.

Then bind it in the spec:

```yaml
hooks: hooks/sites/example.com.py # every point the file defines
```

Finish with steps 4 and 5 of the `add-source` skill, and `uv run poe lint-fix`.

## 4. When the hook is a login

Read this section only for a `login` hook.

- The app makes a crawl for every chapter, and `login` runs in each. A `login` that posts a password posts it once
  for each chapter, so leave signing in to `check_login` where chapters do not need it, as
  `hooks/sites/lnmtl.com.py` does.
- Write a `check_login(ctx)` in the same file, which the app calls when the reader tests a login. It asks the site,
  returns nothing when the site takes the login, and raises a `ValueError` with the reason when it does not. It must
  spend nothing. It is not a point of the format, so do not bind it in the spec.
- When the login is a cookie of the site, add a `BROWSER_LOGIN` dictionary with a `url`, a `cookie` and a
  `username` to the file, as `hooks/sites/uaa.com.py` does. The app then opens a browser there for the reader,
  and gives the hook that username with the cookie's value as the password.
- `hooks/lib/cookie_login.py` writes both dictionaries for such a site, checks what the reader gave, and sends the
  cookie with every page of the crawl. For a WordPress site use `hooks/lib/wordpress_login.py` as well, which says
  how to find the cookie's name. `hooks/sites/eternalune.com.py` uses both.
- Some sites keep a token in local storage instead. Give `storage`, how its key starts, and `field`, its name in
  the JSON kept there, in place of `cookie`, as `hooks/sites/wuxiaworld.com.py` does. The `url` must be on the
  subdomain that keeps it.
- When the username or the password is not a name and a password, say so in a `LOGIN_FORM` dictionary beside
  the hook: `password` (what it is), `help` (where to find it), `note` (what to know before using the login,
  such as what it spends), and `usernames` (the only ones the hook takes, each with a few words on what it
  does). A reader can keep a login for each of them and choose the one to use. See
  `hooks/sites/wuxiaworld.com.py`.
