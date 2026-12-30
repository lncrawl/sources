# Writing a hook

Almost every site can be described in YAML. A few cannot: the chapter text is encrypted, a request has to be
signed, or the address of the next page depends on a calculation. For those, a spec can call a small Python
function, which is called a hook.

A hook is real code that runs inside every installed app. For that reason it is the last resort, it is kept
small, and it gets a closer review than a spec does.

## First, make sure you need one

Most things that look as if they need code do not. Please check this table before you write Python:

| You want to                                       | YAML does it with                                              |
| ------------------------------------------------- | -------------------------------------------------------------- |
| Read data out of a `<script>`                     | `css` to select the script, and `json` to read inside it       |
| Read data that a script assigns to a variable     | `regex` up to the `=`, and `json` for the path                 |
| Find an element that has no class, by its text    | `:-soup-contains("...")` in the selector                       |
| Read markup that arrives inside a JSON value      | `json` and `css` together, or the `parse_html` step            |
| Drop rows you do not want                         | `reject`, with `require` naming the field                      |
| Learn the number of pages from a pager            | `all: true`, a `regex`, then `max`                             |
| Read the number of pages from a response header   | `header`                                                       |
| Post a form full of hidden inputs or a token      | `form` to collect them, `payload` for your own values          |
| Use an id or a token in every request             | a `vars` entry, with a request of its own if needed            |
| Build an address out of ids                       | a template such as `"{origin}/novel/{vars.slug}/{item.chapter_id}"` |
| Read a chapter that is split over pages           | `paginate` on the chapter request                              |

[Patterns](patterns.md) has an example for each of these.

A hook is the right tool when the site needs decryption or decoding, a decision (`if`), arithmetic, or a
request whose address only the previous answer knows.

Before you write a new one, look in `hooks/shared/`. Somebody may have solved the same problem already. And
if you find that several sites need the same hook, please say so in your pull request. A gap that many sites
share should be closed in the format, not in many hooks.

## Where the file goes

| Path                     | For                                                                  |
| ------------------------ | -------------------------------------------------------------------- |
| `hooks/sites/<host>.py`  | The hooks of one site. All of that site's hooks go in this one file  |
| `hooks/shared/<name>.py` | A hook that several sites use, or a whole family of them             |
| `hooks/lib/<name>.py`    | Helper code that hooks import. A spec never names these              |

## What a hook looks like

This is the hook of dreame.com, with its opening comment shortened. The site sends the text of a chapter encoded as Base64, and the
format has no step that decodes it:

```python
"""The chapter text of dreame.com, which its API sends encoded.

The format has no step that decodes base64, and the alternative is a browser for every chapter.
"""

from __future__ import annotations

import base64
import binascii
import html
from typing import Any


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        text = base64.b64decode(value.strip()).decode("utf-8", errors="ignore")
    except (binascii.Error, ValueError):
        return ""
    lines = (line.strip() for line in text.replace("\r", "\n").split("\n"))
    return "".join(f"<p>{html.escape(line, quote=False)}</p>" for line in lines if line)
```

The spec reads the encoded field as usual, and names the file that finishes the job:

```yaml
hooks:
  chapter.body: hooks/sites/dreame.com.py
```

You can also write `hooks: hooks/sites/dreame.com.py` on one line. That connects every hook the file defines.

Here is what the example shows:

- **The name of the function says where it is used.** A hook for `chapter.body` is called `chapter_body`,
  with an underscore where the dot was. The places a hook can serve are the requests of each stage
  (`novel.request`, `toc.request` and so on), the row lists (`toc.items`, `toc.volumes`, `search.items`), each
  field of the novel (`novel.title`, `novel.cover` and so on), `chapter.url`, `chapter.body`, `login`, and
  `check_response`.
- **It receives three things.** `value` is what the spec read by itself, `document` is the page, and `ctx` is
  the context described below. It returns the value to use.
- **The docstring says why YAML was not enough.** A reviewer reads this first.

The request hooks, `login` and `check_response` take different arguments. Section 9 of the
[format](https://github.com/lncrawl/sourcelib/blob/main/docs/format.md) lists them all.

## The context

`ctx` is how a hook reaches the outside world:

| Attribute     | What it is                                                                        |
| ------------- | --------------------------------------------------------------------------------- |
| `ctx.session` | Makes requests: `ctx.session.fetch("GET", url)` returns a response with `text`, `url`, `headers` and `status` |
| `ctx.vars`    | The `vars` of the spec                                                            |
| `ctx.spec`    | The spec itself, with its base merged in. Read it, but do not change it           |
| `ctx.state`   | A dictionary of your own that lasts for one download                              |
| `ctx.key(n)`  | A name for a key in `ctx.state` that no other hook file will use                  |

## The rules

The checks enforce most of these, and `uv run poe layout` runs them on your computer:

- **Keep nothing in module-level variables.** The file is loaded once and shared by every download that runs
  at the same time. Whatever must be remembered goes in `ctx.state`.
- **Make requests only through `ctx.session`.** It keeps to the speed the site allows.
- **Import only what the list allows.** That is text handling, codecs, parsing, `bs4`, `Crypto`, the errors
  of the scraper and other hooks. The list is `HOOK_IMPORTS` in `.github/scripts/check_layout.py`. If you need
  another module, add it there in the same pull request, so that the review sees it.
- **Do not open files or start programs,** and do not use `eval` or `exec`.
- **Import from `hooks/lib/` and `hooks/shared/` only.** A hook may not import from another site's file.

Some sites say that you asked too much in an ordinary page, with no HTTP 429. Raise the error that the scraper
raises for a 429, `Blocked(Layer.BEHAVIOURAL, reason, url)`, as `hooks/sites/wtr-lab.com.py` does. The app then
leaves the site alone for a while instead of failing every chapter that is left.

Format the file with `uv run poe lint-fix`, and then test the spec as usual, from
[step 5 of Adding a source](adding-a-source.md#5-run-it-and-read-the-result).

## Hooks that sign in

Some sites show more chapters to a reader who is signed in. A `login` hook handles that. The details depend
a lot on the site, so the best start is an existing hook that is close to what you need:

| The site signs in with                       | Look at                                                             |
| -------------------------------------------- | ------------------------------------------------------------------- |
| A name and a password                        | `hooks/sites/lnmtl.com.py`                                          |
| A cookie that the reader's browser holds     | `hooks/sites/uaa.com.py`, and the helper `hooks/lib/cookie_login.py` |
| A WordPress account                          | `hooks/sites/eternalune.com.py`                                     |
| A token kept in the browser's local storage  | `hooks/sites/wuxiaworld.com.py`                                     |

A login gives a reader access to what their own account can read. It is never a way around a payment.
