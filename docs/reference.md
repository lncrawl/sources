# Reference

Every key, placeholder, pipe step, hook point and command, in short. If something is not listed here, it does not exist. The
[Source Definition Format](https://github.com/lncrawl/sourcelib/blob/main/docs/format.md) has the exact
rules, and `schema/source.v1.json` is what the checks use.

## A spec

```yaml
spec: 1
extends: base/wordpress.yaml # optional: one base, or one spec
base_url: https://example.com/
language: en

novel: # one extractor for each field
  title: { css: h1 }

toc: # the chapter list
  request: { page: novel }
  items:
    css: ul.chapters li
    fields:
      title: { css: a }
      url: { css: a, attr: href }

chapter:
  body: { css: "#content" }
```

- **Top level:** `spec`, `extends`, `base_url`, `language`, `disabled`, `has_manga`, `has_mtl`, `can_search`,
  `can_login`, `rate_limit` (requests a second), `headers`, `encoding`, `parser`, `chapters_per_volume`,
  `vars`, `pipes`, `hooks`, `search`, `novel`, `toc`, `chapter`.
- **`novel`:** `request`, `title`, `cover`, `authors`, `translators`, `tags`, `synopsis`, `status`,
  `alt_titles`, `language`. A field left out is read from the page's own metadata, where there is any.
- **`toc`:** `request`, `items`, `volumes`.
- **`chapter`:** `request`, `url`, `body`, `join`.
- **`search`:** `request` and the row keys below, with the fields `title`, `url` and `info`.

## Extractor: reads one value

| Key        | Meaning                                                                                       |
| ---------- | --------------------------------------------------------------------------------------------- |
| `css`      | A selector. `:has()`, `:is()`, `:not()` and `:-soup-contains("text")` work                      |
| `attr`     | `text` (the default), `html`, `outer_html`, or an attribute. A list is tried in order          |
| `all`      | `true` takes every match instead of the first. Use it for authors and tags                     |
| `json`     | A dotted path. `$` is the whole body, `0` an index, `*` every entry: `genres.*.name`           |
| `regex`    | Matches the raw text, or the text of what `css` found. With `json`, marks where the JSON starts |
| `header`   | A response header                                                                             |
| `const`    | A fixed value, which may hold placeholders                                                    |
| `pipe`     | Steps that clean the value. **Replaces** the field's default steps                             |
| `fallback` | A list of whole extractors, tried when the first finds nothing                                |
| `default`  | Used when everything else found nothing                                                       |

## Rows: `toc.items`, `toc.volumes` and `search`

`css`, `json` or `regex` picks the rows, and `script` names a script element that holds them as JSON. Each
extractor in `fields` then reads **inside its row**, so `{}` is the row's own text and `{ attr: href }` its own
link. A chapter without a `url` is dropped. `require: [title]` drops rows where that field is empty too. `reverse:
true` flips the order, and `sort_by: <field>` orders by a number.

A field may also be a plain template instead of an extractor: `url: "{origin}/novel/{item.slug}"`.

Do not name a field `id`, `body`, `images`, `success` or `crawler_version`: the app uses those names.

## Request

`get`, `post` (with `payload`), or `page: novel` to reuse a page already fetched. Also `from` (a list of
requests, tried until one gives rows), `form`, `headers`, `encoding`, `name`, `render: true` (use a browser,
which is slow), `wait_for` (a selector to wait for, always set with `render`) and `paginate`.

**`paginate`** needs one of `last` (a number, or an extractor for it), `next` (an extractor for the link) or
`while: has_items`. Also `url`, `first` (the number of the site's first page, normally 1), `step` and
`concurrent`.

## Placeholders

| Placeholder        | Where it works        |     | Placeholder         | Where it works                     |
| ------------------ | --------------------- | --- | ------------------- | ---------------------------------- |
| `{origin}`         | everywhere            |     | `{page}`            | a request with `paginate`          |
| `{vars.<name>}`    | everywhere            |     | `{request_url}`     | `paginate.url`                     |
| `{novel_url}`      | novel, toc, chapter   |     | `{chapter.<field>}` | the chapter stage                  |
| `{query}`          | search                |     | `{item.<field>}`    | a row field, from one above it     |

Filters: `{query|urlencode}`, `urlencode_plus`, `plus`, `lower`, `slug`. There is no arithmetic and no `if`.

A **var** is an extractor plus `on`: `url`, `novel` (the default), `chapter`, or a request of its own. `renew: true`
reads it again when a request that uses it is refused.

The app downloads a chapter without reading the novel again, so a chapter cannot use an `on: novel` var. Save the
value with each row instead, as `manga: { const: "{vars.manga_id}" }`, and use `{chapter.manga}`.

## Pipe steps

Steps that work on markup come first. `paragraphs` and `text` end that part, so a text step after a markup step
needs `text` between them: `[{ strip_tags: [small] }, text, trim]`.

| On markup                                                | Does                                                 |
| -------------------------------------------------------- | ---------------------------------------------------- |
| `strip_css: [".ads", "form"]`                            | Removes what matches, with its content               |
| `strip_tags: [h1, h2]`                                   | Removes these tags, with their content               |
| `strip_matching: { pattern: "^Translator:", tags: [p] }` | Removes elements by what they say                    |
| `drop_leading: { matches: "^Chapter", within: 5 }`       | Removes a repeated heading at the top                |
| `unwrap: [a, span]`                                      | Removes these tags and keeps their content           |
| `keep_attrs: [src, alt]`                                 | Removes every other attribute                        |
| `drop_empty_nodes`, `unwrap_all`                         | Removes empty elements, or every tag                 |
| `unlazy_images`                                          | Puts the lazy address of a picture in `src`          |
| `paragraphs`                                             | Rebuilds the text as paragraphs. Most chapters end so |
| `inner_html`, `text`                                     | Turns the element into markup, or into text          |

| On text                                    | Does                                                   |
| ------------------------------------------ | ------------------------------------------------------ |
| `trim`, `collapse_spaces`                  | Tidies white space                                     |
| `regex: { pattern: 'page-(\d+)' }`         | Keeps the first group. **Empty when nothing matches**  |
| `reject: { pattern: "^Locked" }`           | **Empty when it matches**, otherwise unchanged         |
| `replace: { pattern: "\\s+$", with: "" }`  | Replaces every match                                   |
| `strip_prefix: "Read "`, `strip_suffix`    | Removes fixed text from an end                         |
| `lower`, `title_case`, `normalize_unicode` | Changes the letters                                    |
| `parse_html`                               | Turns text into markup, as for HTML inside a JSON value |

| On lists                     | Does                                       |
| ---------------------------- | ------------------------------------------ |
| `split: ","`, `join: " \| "` | Splits text into a list, or joins a list   |
| `drop_empty`, `unique`       | Removes empty or repeated entries          |
| `max`, `min`, `count`        | One number out of the list                 |
| `lines_to_html: { tag: p }`  | Wraps each entry in a tag                  |

The default for `body` and `synopsis` unwraps inline tags and then runs `paragraphs`. Tags are trimmed and
made unique, and everything else is trimmed. Every base with body steps names them `clean_body`, so add to
them like this:

```yaml
chapter:
  body:
    pipe: [{ strip_css: [".ads"] }, clean_body]
```

A spec can name steps of its own under `pipes`, and use the name as a step.

## Hooks

`hooks: hooks/sites/<host>.py` binds every point the file defines. A mapping binds one point to a file:
`hooks: { chapter.body: hooks/shared/<name>.py }`. The function has the point's name, with `_` for the dot.

| Point                                                               | Replaces or changes                 |
| ------------------------------------------------------------------- | ----------------------------------- |
| `search.request`, `novel.request`, `toc.request`, `chapter.request` | How the stage's page is fetched     |
| `search.items`, `toc.items`, `toc.volumes`                          | The rows of the stage               |
| `novel.<field>`, `chapter.url`, `chapter.body`                      | One field                           |
| `login`                                                             | Signing in                          |
| `check_response`                                                    | Telling a real page from a refusal  |

[Writing a hook](writing-a-hook.md) has the rest.

## Commands

Each starts with `uv run poe`. `uv run poe` alone lists them all.

| Command                              | Does                                                                    |
| ------------------------------------ | ----------------------------------------------------------------------- |
| `draft <novel-url>`                  | For a new site: tries every base, else works a spec out, and records it. `--headed` shows the browser |
| `fix <novel-url>`                    | For a broken site: finds the fault, and repairs the spec if the pages show how. `--headed` as above |
| `new <novel-url>`                    | Tries every base and saves a spec if one fits. `--dry-run` saves nothing |
| `explain <url>`                      | Describes a page: its size, what repeats, which scripts hold data. `--render` runs its scripts first |
| `text <chapter-url>`                 | Finds the element that holds a chapter's text. `--render` as above      |
| `try <spec> <novel-url>`             | Runs a spec on the live site, field by field. `--pages FILE` keeps the pages, `--sample N` reads N chapters, `--toc-pages N` walks only N pages of the list |
| `read <spec> <novel-url>`            | Prints the chapter list, and how three chapters start and end. `--pages FILE`, and `--chapter N` for one chapter in full |
| `search <spec> "<words>"`            | Runs the search of a spec                                               |
| `find-search <spec> <novel-url>`     | Says whether the search finds that novel, and works a `search` stage out where it does not. `--check` only says it, and `--save` writes the stage to the spec |
| `resolve <spec>`                     | Prints a spec with its base merged in                                   |
| `record <spec> <novel-url>`          | Saves the pages as an offline test in `fixtures/`                       |
| `fixtures [host ...]`                | Replays recordings offline, and looks for menus and forms in the text   |
| `check`, `layout`, `schema`, `compat` | The single checks. `all` runs every one, as a pull request does        |
| `lint-fix`                           | Formats the Python in `hooks/`                                          |

`uv run sourcelib spec check specs/<host>.yaml` checks one file in a second.
