---
name: add-source
description: Add a website to lncrawl/sources that has no file yet in specs/ or disabled/. Use when asked to add or support a site. If it has a file, use fix-source.
---

# Adding a site

Do the steps in order. You need the address of **one novel**, best one with a few dozen chapters. If you only have
the front page, ask for a novel. `<host>` is the domain in lowercase, without `www.`.

## 1. Let the tool try

```bash
uv run poe draft <novel-url>
```

Act on its **last line**:

| Last line                   | Do                                                                                        |
| --------------------------- | ----------------------------------------------------------------------------------------- |
| `drafted:` or `built:`      | There is a spec. Check every `look:` line it printed, then go to step 4                   |
| `partly:`                   | A base found the chapters, but not their text. Do step 2 for `chapter.body` only          |
| `unread`                    | No spec. Go to step 2. The links it lists may be the chapters                             |
| `known`                     | The file exists. Use the `fix-source` skill                                               |
| `disabled`, `back`, `fixed` | The file was in `disabled/`. Use step 4 of the `fix-source` skill                         |
| `unreachable`               | **Stop.** Ask the user to run `uv run poe draft --headed <novel-url>` on their own computer, and to answer the check in the window |
| `gone`                      | The address of the novel is wrong. Ask for another                                        |

## 2. Look at the two pages

```bash
uv run poe explain <novel-url>    # find the chapter rows
uv run poe text <chapter-url>     # find the element with the text, and what to strip from it
```

| `explain` shows                                      | Do                                                                |
| ---------------------------------------------------- | ----------------------------------------------------------------- |
| Rows that link to chapters, as many as the novel has | Use that selector for `toc.items`                                 |
| Fewer rows, and the novel has volumes                | Use the selector. It often matches all volumes                    |
| Fewer rows, and links to more pages of the list      | Read "The list is paged" in `docs/patterns.md`                    |
| No chapter rows, and a script that holds JSON        | Read "The page is an app shell" there                             |
| No chapter rows, and no such script                  | Read "The chapter list is not on the novel page" there            |
| A page of a few kilobytes                            | Not the real page. Try `--render` once. Still small? Stop and tell the user |

## 3. Write the smallest spec that could work

Save this as `specs/<host>.yaml`, and change the address and the selectors. Title, rows and body are enough: other
fields come from the metadata of the page.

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

- Use only keys and steps that are in `docs/reference.md`.
- Avoid class names that look generated, such as `css-1x2y3z`. Prefer an `id`, a plain class, or
  `a[href*='/chapter/']`.
- To remove things from the body without a base:
  `pipe: [{ strip_css: [...] }, { unwrap: [a, span] }, paragraphs]`.

If the spec **extends a base**, write only what differs:

- Keys merge. If the base has `url: { css: a, attr: href }` and your row is the link itself, write `css: null`.
- A `pipe` or a `require` replaces that of the base. Add to the body with
  `pipe: [{ strip_css: [...] }, clean_body]`.
- `uv run poe resolve specs/<host>.yaml` shows what really runs.

## 4. Run it and read the result

```bash
uv run sourcelib spec check specs/<host>.yaml
uv run poe try specs/<host>.yaml <novel-url> --pages pages-<host>.gz
uv run poe read specs/<host>.yaml <novel-url> --pages pages-<host>.gz
```

**Check every line.** `PASSED` proves none of them.

- [ ] The title is the name of the novel, not of the site, with nothing added.
- [ ] Every field that says `none` is really missing from the page.
- [ ] The number of chapters is what the site says. If you cannot tell, ask the user.
- [ ] The first and last rows are the first and last chapters, in order, with no menu links among them.
- [ ] A chapter starts and ends with the story: no adverts, share buttons, "next chapter" or comments.
- [ ] No chapter is empty or much shorter than the others.

| What is wrong                     | Fix                                                                            |
| --------------------------------- | ------------------------------------------------------------------------------ |
| Too many rows                     | A narrower selector, or a `regex` in the `url` pipe that only chapters match   |
| Too few, or short by one page     | Paging. Open the second page of the site, and see what number its address has  |
| Newest first                      | `reverse: true`                                                                |
| Locked or paid chapters           | A mark in the row: `li a:not(:has(.lock-icon))`. Words in the title: `reject`, with `require: [title]` |
| `none` for a field the page shows | Add it. A label beside its value: `css: "dt:-soup-contains('Author') + dd"`    |
| Extra text in a chapter           | `strip_css`. If only its words give it away, `strip_matching`                  |
| An error message                  | Find it in `docs/troubleshooting.md`                                           |

Change one thing, then run the three commands again. Delete the `--pages` file only after you changed a request.

## 5. Finish

1. **A second novel** of the site, with another `--pages` file: `uv run poe read ...`.
2. `uv run poe try specs/<host>.yaml <novel-url> --sample 10`.
3. `uv run poe find-search specs/<host>.yaml <second novel-url>`. If the search is missing or finds nothing, run it
   again with `--save`, and read the titles it prints. If it finds no way and the site has a search box, read "The
   site has a search" in `docs/patterns.md`.
4. `uv run poe record specs/<host>.yaml <novel-url>`, on the short novel. Skip it when the spec uses `render` and
   the list is long.
5. `uv run poe layout`, then `uv run poe fixtures <host>`. Also `uv run poe compat`, if the spec uses a key or a
   step that no other spec has.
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

If the site needs an `if`, arithmetic or decryption, read the `write-hook` skill before you write Python.
