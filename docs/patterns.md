# Patterns

The shapes real sites come in, each with an example to copy. Find your case in the table and read that
section. You do not need the whole page.

| The site                                                | Section                                                                             |
| ------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| might run a known theme                                 | [Identifying the shape](#identifying-the-shape)                                     |
| loads its chapter list with a second request            | [The chapter list is not on the novel page](#the-chapter-list-is-not-on-the-novel-page) |
| spreads its list or a chapter over pages                | [The list is paged](#the-list-is-paged)                                             |
| shows an empty page to `explain`                        | [The page is an app shell](#the-page-is-an-app-shell)                               |
| answers with JSON                                       | [The data is JSON, not HTML](#the-data-is-json-not-html)                            |
| needs an id or a token first                            | [The request needs a value from somewhere else](#the-request-needs-a-value-from-somewhere-else) |
| has volumes                                             | [Volumes](#volumes)                                                                 |
| shows pictures instead of text                          | [Comics](#comics)                                                                   |
| puts adverts, notes or links in the text                | [A body with junk in it](#a-body-with-junk-in-it)                                   |
| answers a challenge                                     | [The host answers a challenge](#the-host-answers-a-challenge)                       |
| lists locked chapters or adverts                        | [The list has rows that are not chapters](#the-list-has-rows-that-are-not-chapters) |
| is a copy of another site                               | [A site that is one of many names](#a-site-that-is-one-of-many-names)               |
| has a search box                                        | [The site has a search](#the-site-has-a-search)                                     |
| has a broken search                                     | [The search is broken but the rest works](#the-search-is-broken-but-the-rest-works) |
| extends a base, and an override does nothing            | [Overriding a base](#overriding-a-base)                                             |

[reference.md](reference.md) lists every key and step used here.

## Identifying the shape

`uv run poe new --dry-run <novel-url>` tries every base and says which one reads the site, so start there. When
it finds nothing, `poe explain` shows which one is nearest:

| `explain` shows                              | Start from                                                |
| -------------------------------------------- | --------------------------------------------------------- |
| repeated `li.wp-manga-chapter`               | `base/wordpress.yaml`, the Madara theme. `base/madara.yaml` is a thin layer over it |
| the same, and the chapters are pictures      | `base/wordpress-manga.yaml`                               |
| `eplister`, `listupd`, `bixbox`              | `base/mangastream.yaml`                                   |
| `fictioneer` in class names or files         | `base/fictioneer.yaml`                                    |
| `/category/<slug>/` in the novel URL         | `base/wpcategory.yaml`, or `wpcom-category.yaml` on `*.wordpress.com` |
| `/tag/<slug>/` in the novel URL              | `base/wptag.yaml`, or `wpcom-tag.yaml` on `*.wordpress.com` |
| a WordPress page that lists its own chapters | `base/wp-blog.yaml`                                       |
| `/search/label/<name>` in the novel URL      | `base/blogger.yaml`                                       |
| a XenForo forum with threadmarks             | `base/xenforo.yaml`                                       |
| a Wikisource work with pages below it        | `base/wikisource.yaml`                                    |
| no repeated rows, and a script with data     | `json:` instead of selectors                              |

`base/` also has templates for families of sites that copy each other: `novelfull.yaml` and
`novelfull-paged.yaml`, `novelmtl.yaml`, `freewebnovel.yaml`, `novellive.yaml`, `novelpub.yaml`, `piaotia.yaml`,
`banxia.yaml` and `mvlempyr.yaml`. Each file starts with a comment that says which sites it is for.

## The chapter list is not on the novel page

Give `toc.request` a list of alternatives. The first one that gives rows is used:

```yaml
toc:
  request:
    from:
      - page: novel # costs no request, so it goes first
      - post: "{novel_url}/ajax/chapters/"
      - post: "{origin}/wp-admin/admin-ajax.php"
        payload:
          action: manga_get_chapters
          manga: "{vars.manga_id}"
```

An alternative that answers `200` with no rows loses to the next one.

To find the request, open the novel in a browser, press F12, choose the Network tab, and click whatever shows
the list. A list that loads on a click does not appear when you only load the page.

## The list is paged

**Say how it ends**, with the first of these that the site offers:

```yaml
paginate: # 1. the site says how many pages there are
  last: { css: ".pagination a", all: true, attr: href, pipe: [{ regex: { pattern: "page-(\\d+)" } }, max] }
  url: "{novel_url}/page-{page}"
```

```yaml
paginate: # 2. there is only a link to the next page
  next: { css: "a.next", attr: href }
```

```yaml
paginate: # 3. nothing says, so walk until a page has no rows
  while: has_items
  url: "{novel_url}?page={page}"
```

`last` is the safest and the fastest. With `while`, one page that comes back empty cuts the novel short, and
nothing says so.

**Check that the pager shows the real last page.** Some show only the pages nearby: one showed `11` where the
novel had 107. If there is a "last" link, read the number from its address, as `base/novelmtl.yaml` does.

Other ways to say how many pages there are:

- a response header: `last: { header: X-WP-TotalPages }`
- one `<option>` for each page, all with the same value: `last: { css: "#indexselect option", all: true, pipe: [count] }`

### Say what the site numbers its pages from

`first` is the number the site gives the page you already have. It is normally 1. If the site's *second* page
is `page=1`, set `first: 0`. **Get this wrong and one page of chapters is missing while everything passes**, so
open the second page and look.

### The site counts items, not pages

When the address holds the index of the first row, set `step` to the page size:

```yaml
paginate:
  first: 1
  step: 25
  while: has_items
  url: "{origin}/feeds/posts/summary?alt=atom&max-results=25&start-index={page}"
```

Use a size the site returns in full. If it sends fewer rows than asked, the difference is skipped without a
word. Blogger does this at 100 and not at 25.

### Page a POST or an API

Put `{page}` in the request itself and leave `paginate.url` out. [novelfull-paged.yaml](../base/novelfull-paged.yaml)
does it with a GET. Use `last` where the answer has a total: some sites answer a page past the end with the last
page again, and `while` then never stops.

A chapter split over several pages takes the same `paginate`, in `chapter.request`.

## The page is an app shell

`explain` shows an empty page. Look for the data in this order, and use `render: true` only when all of them
fail, because it opens a browser for every chapter:

1. **In the page.** Next.js and Nuxt sites put it in a script such as `script#__NEXT_DATA__`. Read it with
   `css` and `json`, as `specs/wuxia.click.yaml` does. `script` does the same for rows.
2. **In a script, after an assignment** such as `window.__DATA__ = {...};`. Add a `regex` that matches up to the
   `=`, and `json` for the path, as `specs/ranobes.com.yaml` does.
3. **From an API.** Watch the network panel while the page loads. `specs/comizy.io.yaml` reads one.
4. **From an API that needs a token** the page holds. Read the token with a `var` and send it in a `payload`.

Then check two things. An API may mark chapters as locked: one answered with empty text for 47 of 48. And if it
gives a total, compare your number of rows with it.

## The data is JSON, not HTML

Use `json` with a dotted path. `$` is the whole answer, and `*` is every entry:

```yaml
toc:
  request:
    get: "{origin}/api/book/{vars.book_id}/chapters"
  items:
    json: "$"
    fields:
      title: { json: "title.rendered", pipe: [parse_html, text, trim] }
      url: { json: link }
```

`parse_html` and `text` also decode entities such as `&#8211;`. When a value in the JSON is itself HTML, give
`json` and `css` together: the path picks the value, and the selector runs inside it.

When the rows hold only ids, build the address from them. A field may be a plain template, and `{item.<name>}`
is a field declared above it:

```yaml
fields:
  title: { json: name }
  chapter_id: { json: id }
  url: "{origin}/novel/{vars.slug}/{item.chapter_id}"
```

## The request needs a value from somewhere else

A `var` reads a value once, for use as `{vars.<name>}`:

```yaml
vars:
  slug: { on: url, regex: "/category/([^/?#]+)" } # from the address of the novel
  manga_id: { on: novel, css: "#manga-chapters-holder[data-id]", attr: data-id } # from its page
  token: # from a page of its own, fetched once
    on: { get: "{origin}/search" }
    css: 'input[name="__LNRequestVerifyToken"]'
    attr: value
```

## Volumes

Select the headings apart from the chapters. Each chapter goes to the heading before it:

```yaml
toc:
  items:
    css: "li.chapter"
    fields:
      title: { css: a }
      url: { css: a, attr: href }
  volumes:
    css: "li.volume-heading"
    fields:
      title: {}
```

Without `volumes`, chapters are grouped by `chapters_per_volume`.

## Comics

```yaml
has_manga: true

chapter:
  body:
    css: div.reading-content
    pipe:
      - unlazy_images # takes the address from data-src or data-lazy-src
      - keep_attrs: [src, alt]
```

`has_manga: true` makes the app list the title under comics. If the address is in another attribute, rewrite
the tag as `specs/webtoons.com.yaml` does. If the page lists the pictures in JSON, build the tags as
`specs/comizy.io.yaml` does.

## A body with junk in it

Use the narrowest step that removes it:

```yaml
chapter:
  body:
    css: "#content"
    pipe:
      - strip_css: [".ads", ".share-buttons"] # by selector, whenever there is one
      - strip_matching: { pattern: '^\s*(Translator|Editor):' } # by what it says
      - drop_leading: { matches: '(?i)^\s*chapter\s+\d+', within: 5 } # a repeated title
      - paragraphs
```

- **`strip_matching` looks only at elements with none inside them**, unless `tags` names some. Do not name a
  tag that could be the whole body, or the chapter is deleted.
- **Loose text with no element of its own** can only be removed after `paragraphs`, with `replace`.
- **`drop_leading` does nothing** when the heading is bare text, or when empty blocks come before it. For the
  second, put `drop_empty_nodes` first. If the heading is a real `h2`, `strip_tags: [h1, h2, h3]` is simpler.

## The host answers a challenge

First try both ways, and let the cheap one win when it works:

```yaml
novel:
  request:
    from:
      - get: "{novel_url}"
      - get: "{novel_url}"
        render: true
        wait_for: ".wp-manga-chapter"
```

Use a plain `render: true` only when every page is challenged every time.

**`wait_for` must name the content, not the box around it.** Themes write the empty box first and fill it a
moment later. Name the paragraphs, the rows or the pictures. When `toc` uses `page: novel`, the *novel* request
is the one that has to wait for the chapter rows.

`render` is slow, and a rendered site with a long list cannot be recorded. If the challenge asks for a person,
see [troubleshooting](troubleshooting.md#the-site-asks-for-a-person).

## The list has rows that are not chapters

`regex` and `reject` leave a field empty, and a row is dropped when a field it needs is empty. For a chapter that
is `url`, plus whatever `require` names:

```yaml
items:
  css: ".chapters li"
  require: [title]
  fields:
    title: { css: a, pipe: [trim, { reject: { pattern: "(?i)locked|premium" } }] }
    url: { css: a, attr: href, pipe: [{ regex: { pattern: '.*/chapter/\d+.*' } }] }
```

`require` may only name fields that are declared.

## A site that is one of many names

A mirror is its own file, and extends the original:

```yaml
spec: 1
extends: specs/69shuba.com.yaml
base_url: https://69shu.com/
```

A mistake in the original then breaks every mirror, which is usually the right trade.

## The site has a search

`uv run poe find-search specs/<host>.yaml <novel-url>` works the stage out from the search box, so try it first.
It cannot follow a box that only a script knows how to use. For that, search on the site in a browser, and see
which address it asks.

A page of results:

```yaml
search:
  request: { get: "{origin}/search?q={query|urlencode_plus}" }
  css: ".result h3 a"
  fields:
    title: {}
    url: { attr: href }
```

An address that answers with JSON:

```yaml
search:
  request: { get: "{origin}/api/search?q={query|urlencode}" }
  json: data.items
  fields:
    title: { json: title }
    slug: { json: slug }
    url: "{origin}/novel/{item.slug}"
```

- A box that sends its words with `post` needs `post:` and `payload: { q: "{query}" }`. When it also sends a
  token that changes with each visit, name the form, and the token is read from it: `form: "form.search"`.
- Leave out rows that are chapters or authors. Ask for the folder of the novels in the selector,
  `a[href*='/novel/']`.
- Search for nonsense as well. If novels come back, the selector matches a box with popular novels, or the site
  ignores what is asked.

## The search is broken but the rest works

```yaml
can_search: false
```

Keep the `search` stage, so that it can come back. You can turn search off, but not claim one that is not there.

## Overriding a base

Mappings **merge** with the base, and lists **replace** it, except `fallback`, which is added before the base's
own. `uv run poe resolve specs/<host>.yaml` shows the
result. Look there first when an override does nothing.

- **One key too many.** The base has `url: { css: a, attr: href }`, and your row is the link itself. Writing
  `{ attr: href }` keeps the `css`, nothing matches, and you get no chapters. Write `{ css: null, attr: href }`.
- **Another way to end the list.** Delete the base's own, or both stay and the check fails with `only one of
  while, last, next may be set`:

  ```yaml
  paginate:
    next: null
    last: { css: ".pager a:last-child" }
    url: "{novel_url}?page={page}"
  ```

- **One more step for the body.** Name the base's steps instead of copying them: `pipe: [{ strip_css: [".ads"] },
  clean_body]`. Do not declare `pipes.clean_body` for this: it would refer to itself.
