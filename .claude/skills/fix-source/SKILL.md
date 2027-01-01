---
name: fix-source
description: Repair a site of lncrawl/sources that has a file in specs/ or disabled/. Use when it is broken, finds too few or too many chapters, has junk in the text, moved to a new domain, or works again.
---

# Fixing a site

The spec worked once. Find out what changed before you change it.

## 1. Reproduce it

```bash
uv run poe fix <novel-url>
```

It says what is wrong, and repairs the spec if the pages show how. Read `git diff` and check that change like your own.
Then look yourself:

```bash
uv run poe try specs/<host>.yaml <novel-url> --pages pages-<host>.gz
uv run poe read specs/<host>.yaml <novel-url> --pages pages-<host>.gz
```

Use the address from the report. If there is none, take the recorded one:

```bash
uv run python -c "import gzip,json,sys; print(json.load(gzip.open(sys.argv[1]))['url'])" fixtures/<host>/recording.json.gz
```

If everything looks right, try one more novel. If that is right too, tell the user: the fix may only be waiting for a
release.

## 2. Decide what kind of fault it is

| What you see                                                  | It is            | Go to |
| ------------------------------------------------------------- | ---------------- | ----- |
| The address lands on another domain that has the same novels  | Moved            | 3     |
| A challenge, a `403`, no answer, or a page of a few kilobytes | Blocked or dead  | 4     |
| The file is in `disabled/`                                    | Turned off       | 4     |
| The real page, and a field finds nothing                      | Redesigned       | 5     |
| It passes, and the result is wrong                            | A loose selector | 6     |
| Only the search is wrong                                      | The search       | 7     |

Not sure? `uv run poe explain <novel-url>` prints the size of the page and where it landed. And
`uv run poe fixtures <host>` replays the old recording: if it still passes, the site changed. If it fails, the spec,
its base or its hook did.

## 3. The site moved

```bash
git mv specs/old.example.yaml specs/new.example.yaml
git mv fixtures/old.example fixtures/new.example
git grep -l "specs/old.example" -- specs   # these extend it, and need the new name
```

Change `base_url`, then go to step 8.

- The old domain still serves the novels? Then the new one is a mirror. Keep the old file, and give the mirror its own.
- The new domain has *different* novels? Then somebody else bought the name, and the site did not move.
- The lists still link to the old domain? Use `replace` in the `url` pipe.

## 4. The site does not answer, or is turned off

**Do not move a spec to `disabled/` yourself.** A site that refuses this network often works for people at home.

1. Try three times, a few minutes apart, and no more.
2. Tell the user what you saw. Ask them to run `uv run poe fix --headed <novel-url>` on their own computer, and to
   answer the check in the window.
3. If only this network is refused, leave the spec alone.

**Only when the user confirms that the site is dead:**

1. `git mv specs/<host>.yaml disabled/<host>.yaml`. Never delete it.
2. Add what was seen, in words a reader understands: `disabled: "The domain is for sale."`
3. `git rm -r fixtures/<host>`, or the checks fail.
4. Other specs extend it? Then ask the user about those first.

This also turns the site off in version 4.14 and older of the app. If their own crawler still reads it, tell the user:
it then belongs in `READ_BY_OLD_CRAWLERS` in `scripts/index_gen.py` of lightnovel-crawler.

**To bring a site back:** `git mv` it to `specs/`, delete the `disabled:` line, and go to step 5.

## 5. The site was redesigned

1. **Is it the base?** `git grep -l "extends: base/<name>.yaml" -- specs` lists the other sites. Try two of them. If
   they broke the same way, fix the base with the `add-base` skill. If they work, fix only this site.
2. **Does another base fit now?** Run `uv run poe new --dry-run <novel-url>`. If one reads it, change `extends` and
   delete the old overrides.
3. **Otherwise change only the field that broke.** `poe explain` and `poe text` give the new selector. Put it first,
   and keep the old one:

   ```yaml
   title:
     css: h1.new-title
     fallback:
       - { css: h1.old-title }
   ```

Do not widen a selector until something matches. `div p` always matches.

## 6. It passes, and the result is wrong

| What is wrong                         | Look at                                                                  |
| ------------------------------------- | ------------------------------------------------------------------------ |
| Too many chapters                     | A "latest chapters" box or a menu. Narrow the `url` field with a `regex` |
| Short by a round number or by a page  | Paging: `first`, `step`, and how many rows a page has now                |
| Empty chapters at the end             | Locked chapters or adverts. `reject` in a field that `require` names     |
| Wrong order                           | `sort_by` a number in the row, or `reverse`                              |
| The title is the name of the site     | The selector missed, or matched the heading of the site                  |
| Adverts, credits or links in the text | `strip_css`, then `strip_matching` for what only its words give away     |
| The middle of a chapter is missing    | The chapter has several pages. `paginate` in `chapter.request`           |
| The same text in every chapter        | A notice about a login or a password. Leave those chapters out           |

Does the spec extend a base? Then:

- A `pipe` replaces that of the base. Add to it: `pipe: [{ strip_css: [...] }, clean_body]`.
- A `require` replaces it too. Repeat what the base had, or locked chapters come back.
- Other keys merge. Remove one with `null`. `uv run poe resolve specs/<host>.yaml` shows the result.

Use only keys and steps that are in `docs/reference.md`.

## 7. Only the search is broken

```bash
uv run poe find-search specs/<host>.yaml <novel-url>
```

If it does not find the novel, run it again with `--save`, then with a second novel. If it finds no way, read "The site
has a search" in `docs/patterns.md`. If the search of the site fails in a browser too, set `can_search: false` and leave
the rest alone.

## 8. Prove it

1. `try` and `read` on the reported novel **and** on the recorded one. If they are the same, take another one. If one
   works and the other breaks, the site has two layouts: use `fallback`.
2. `uv run poe try specs/<host>.yaml <novel-url> --sample 10`, then `uv run sourcelib spec check specs/<host>.yaml`.
3. **Compare with the recording before you replace it.** The titles should be the same, with at least as many chapters.
   If there are fewer, name the missing ones and say why.
4. `uv run poe record specs/<host>.yaml <novel-url>`, with the recorded novel if it still exists.
5. `uv run poe find-search --check specs/<host>.yaml <novel-url>`. A new design often breaks the search too.
6. `uv run poe layout`, then `uv run poe fixtures <host>`. Did you change a base? Then `uv run poe fixtures` for all,
   `uv run poe compat`, and `try` on its other sites.
7. Delete the `--pages` files, report as below, and wait. Do not commit.

```text
Cause: <what changed on the site, or what was wrong in the spec>
Changed: <file>: <field>, old -> new
Novels tested: <reported url>, <recorded url>
Chapters: <n> before, <n> now, <n> on the site
Search: finds the novel / the site has none / broken, and why
Could not check: <what, and why>
<the output of `poe try` for both>
```
