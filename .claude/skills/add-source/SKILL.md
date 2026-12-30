---
name: add-source
description: Add a website that has no source definition yet. Covers the draft tool, reading a page with explain when no base fits, the smallest spec that works, checking it against the live site, and recording a fixture. Use when asked to add or support a site, or when creating a file in specs/. For a file that exists in specs/ or disabled/, use fix-source.
---

# Adding a site

Do the steps in order. Each says when to stop. You need the address of **one novel**, best one with a few
dozen chapters. If you only have a front page, ask for a novel. `<host>` is the domain, lowercase, without `www.`.

## 1. Let the tool try

```bash
uv run poe draft <novel-url>
```

It looks for an existing file, tries every base, and otherwise builds a spec from the pages by rules. Then it
tries the search, and adds one where the spec has none. Act on its **last line**:

| Last line                       | Do                                                                                  |
| ------------------------------- | ----------------------------------------------------------------------------------- |
| `drafted: specs/<host>.yaml`    | A base reads it. Go to step 4, and check every `look:` line it printed              |
| `built: specs/<host>.yaml`      | Built by rules. Go to step 4, and check every `look:` line it printed               |
| `partly: specs/<host>.yaml`     | A base found the chapters and could not read them. Go to step 2 for `chapter.body` only |
| `unread`                        | No spec. It lists links that may be the chapters. Go to step 2                      |
| `known`                         | The file exists. Use the `fix-source` skill                                         |
| `disabled`, `back`, `fixed`     | The file was in `disabled/`, and the tool tried it again. Use the `fix-source` skill, step 4 |
| `unreachable`                   | A challenge, a `403` or no answer. **Stop** and tell the user to run `uv run poe draft --headed <novel-url>` on their own computer, and answer the check in the window |
| `gone`                          | The novel's address is wrong or deleted. Ask for another                            |

## 2. Read the two pages

```bash
uv run poe explain <novel-url>    # find the chapter rows
uv run poe text <chapter-url>     # find the element that holds the text, and what to strip from it
```

| `explain` shows                                      | Do                                                                   |
| ---------------------------------------------------- | -------------------------------------------------------------------- |
| Rows that link to chapters, as many as the novel has | Use that selector for `toc.items`                                    |
| Fewer rows, and the novel has volumes                | It counts one volume. Use the selector: it often matches all of them |
| Fewer rows, and links to more pages of the list      | "The list is paged" in `docs/patterns.md`                            |
| No chapter rows, and a script that holds JSON        | "The page is an app shell" there                                     |
| No chapter rows, and no such script                  | "The chapter list is not on the novel page" there                    |
| A page of a few kilobytes                            | A challenge or an error page, not the site. Stop and tell the user   |

`--render` on either command runs the page's scripts first. Try it once when the page looks empty.

## 3. Write the smallest spec that could work

Only the title, the rows and the body are needed. Fields you leave out come from the page's metadata.

```yaml
spec: 1
base_url: https://example.com/

novel:
  title: { css: h1.entry-title }

toc:
  request: { page: novel }
  items:
    css: ul.chapter-list li a # the row is the link itself
    fields:
      title: {}
      url: { attr: href }

chapter:
  body: { css: "#chapter-content" }
```

Save it as `specs/<host>.yaml`. Use only keys and steps from `docs/reference.md`.

- Avoid class names that look generated, such as `css-1x2y3z` or `List_row__yAf4E`. They change with the next
  update of the site. Prefer an `id`, a plain class, or an attribute: `a[href*='/chapter/']`.
- Without a base there is no `clean_body`. When such a spec needs a body `pipe`, end it with the default steps:
  `pipe: [{ strip_css: [...] }, { unwrap: [a, span] }, paragraphs]`.

When you extend a base instead, write only what differs:

- Keys merge. If the base has `url: { css: a, attr: href }` and your row is the link, write `css: null`.
- A `pipe` or `require` replaces the base's own. Add to the body with `pipe: [{ strip_css: [...] }, clean_body]`.
- `uv run poe resolve specs/<host>.yaml` shows what really runs.

## 4. Run it and read the result

```bash
uv run sourcelib spec check specs/<host>.yaml
uv run poe try specs/<host>.yaml <novel-url> --pages pages-<host>.gz
uv run poe read specs/<host>.yaml <novel-url> --pages pages-<host>.gz
```

**Check every line below.** `PASSED` proves none of them.

- [ ] The title is the novel's name, not the site's, with nothing added.
- [ ] Every field that says `none` is really missing from the page.
- [ ] The number of chapters is what the site says. If you cannot tell, ask the user.
- [ ] The first and last rows are the first and last chapters, in order, with no menu links among them.
- [ ] A chapter starts and ends with the story: no adverts, share buttons, "next chapter" or comments.
- [ ] No chapter is empty or much shorter than the others.

| What is wrong                       | Fix                                                                          |
| ----------------------------------- | ---------------------------------------------------------------------------- |
| Too many rows                       | A narrower selector, or a `regex` in the `url` pipe that only chapters match |
| Too few, or short by one page       | Paging. Open the site's second page and see what number it has               |
| Newest first                        | `reverse: true`                                                              |
| Locked or paid chapters in the list | By a mark in the row: `li a:not(:has(.lock-icon))`. By words in the title: `reject`, with `require: [title]` |
| `none` for a field the page shows   | Add it. A label beside its value: `css: "dt:-soup-contains('Author') + dd"`  |
| Extra text in a chapter             | `strip_css`. If only its words give it away, `strip_matching`                |
| An error message                    | Its row in the table of `docs/troubleshooting.md`                            |

Change one thing at a time and run the three commands again. Delete the `--pages` file only when you changed a
request, since everything else is answered from it.

## 5. Finish

1. `uv run poe read` on **a second novel** of the site, with another `--pages` file. Nothing in the spec may
   name one novel: no title, no author, no chapter words that only this novel uses.
2. `uv run poe try specs/<host>.yaml <novel-url> --sample 10`, since odd chapters come in groups.
3. `uv run poe find-search specs/<host>.yaml <second novel-url>`. It says whether the search finds that novel.
   Where there is no search, or it finds nothing, it works a stage out: run it again with `--save` to keep that,
   and read the titles it printed. If it finds no way and the site has a search box, write the stage by hand:
   "The site has a search" in `docs/patterns.md`.
4. `uv run poe record specs/<host>.yaml <novel-url>`, on the short novel. Skip it when the spec uses `render`
   and the list is long.
5. `uv run poe layout` and `uv run poe fixtures <host>`. Add `uv run poe compat` when the spec uses a key or a
   step that no other spec has. CI runs the rest.
6. Delete the `--pages` files, report as below, and wait. Do not commit.

```text
Spec: specs/<host>.yaml (extends <base>, or standalone)
Novels tested: <url 1>, <url 2>
Chapters: <n> found, <n> on the site. First "<title>", last "<title>"
Fields with none: <list>
Search: finds the novel / the site has none / could not be worked out, and why
Could not check: <what, and why>
<the output of `poe try`>
```

If the site needs an `if`, arithmetic or decryption, read the `write-hook` skill before writing Python.
