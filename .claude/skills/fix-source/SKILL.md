---
name: fix-source
description: Repair a source definition that already exists in specs/ or disabled/. Covers reproducing the report, telling a redesigned site from a moved, blocked or dead one, deciding whether the fault is in the spec or its base, keeping what worked, recording the fixture again, and moving a spec into or out of disabled/. Use when a source is broken, finds too few or too many chapters, has junk in the text, moved to a new domain, or came back to life.
---

# Fixing a site

The spec worked once. Find out what changed before you change it: most bad repairs are a selector written
against a page that was never the site's.

## 1. Reproduce it

```bash
uv run poe fix <novel-url>
```

It reads the novel, says what is wrong, and changes the spec if the pages show how. Its last line names the
result. Read `git diff` and check a change like your own work: it can pick a list that is only close to the
right one. Then look yourself:

```bash
uv run poe try specs/<host>.yaml <novel-url> --pages pages-<host>.gz
uv run poe read specs/<host>.yaml <novel-url> --pages pages-<host>.gz
```

Use the address from the report. Without one, take the recorded address:

```bash
uv run python -c "import gzip,json,sys; print(json.load(gzip.open(sys.argv[1]))['url'])" fixtures/<host>/recording.json.gz
```

If everything looks right, try one more novel. A fault on a single novel is usually a second layout. If that is
right too, tell the user: the fix may only be waiting for a release, or the site refused the reporter for a while.

## 2. Decide what kind of fault it is

| What you see                                                  | It is             | Go to |
| ------------------------------------------------------------- | ----------------- | ----- |
| The address lands on another domain that has the same novels  | Moved             | 3     |
| A challenge, a `403`, no answer, or a page of a few kilobytes | Blocked or dead   | 4     |
| The real page, and a field finds nothing                      | Redesigned        | 5     |
| It passes, and the result is wrong                            | A loose selector  | 6     |
| Only search is wrong                                          | The search stage  | 7     |

`uv run poe explain <novel-url>` prints the size of the page and where it landed, which often settles it. To
see whether the site or this repository changed, replay the recording: `uv run poe fixtures <host>`. If it still
passes, the site changed. If it fails, look at the spec, its base, its hook or the interpreter.

## 3. The site moved

```bash
git mv specs/old.example.yaml specs/new.example.yaml
git mv fixtures/old.example fixtures/new.example
git grep -l "specs/old.example" -- specs   # these extend it, and need the new name
```

Change `base_url`, then go to step 8. If the old domain still serves the novels, it is a mirror and keeps its
file. If the new domain has *different* novels, somebody else bought the name, and it is not a move. When the
lists still link to the old domain, use `replace` in the `url` pipe.

## 4. The site does not answer, or is turned off

**Do not move a spec to `disabled/` yourself.** A site that refuses this network or an unattended browser
often works for people at home.

1. Try three times, a few minutes apart, and no more. Repeated tries make a site answer worse.
2. Tell the user what you saw, and ask them to run `uv run poe fix --headed <novel-url>` on their own
   computer and answer the check in the window.
3. If only this network is refused, leave the spec alone.

When the user confirms that the site is dead, `git mv` the spec to `disabled/` and add what was seen:
`disabled: "Parked. Redirects to /lander on every path."` Delete its recording with `git rm -r fixtures/<host>`,
since the checks fail for a site that is turned off and still has one. If other specs extend it, the checks
fail on purpose, so decide about those first.

**To bring a site back**, `git mv` it to `specs/`, delete the `disabled:` line, and go to step 5. The reason
written there may never have been right.

## 5. The site was redesigned

1. **Is it the base?** `git grep -l "extends: base/<name>.yaml" -- specs` lists its other sites. Try two. If
   they broke the same way, fix the base with the `add-base` skill. If they work, fix only this host.
2. **Did the site change its platform?** `uv run poe new --dry-run <novel-url>` tries every base and saves
   nothing. If another base reads it, change `extends` and delete the old overrides.
3. **Otherwise change only the field that broke.** `poe explain` and `poe text` give the new selector. Put it
   first and keep the old one:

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
| The title is the site's name          | The selector missed, or matched the site's own heading                   |
| Adverts, credits or links in the text | `strip_css`, then `strip_matching` for what only its words give away     |
| The middle of a chapter is missing    | The chapter has several pages. `paginate` in `chapter.request`           |
| The same text in every chapter        | A notice about a login or a password. Leave those chapters out           |

Three traps when the spec extends a base:

- A `pipe` replaces the base's own. Add to it by name: `pipe: [{ strip_css: [...] }, clean_body]`.
- A `require` replaces it too. Repeat what the base named, or locked chapters come back.
- Mappings merge. Delete a key with `null`, and check with `uv run poe resolve specs/<host>.yaml`.

`docs/reference.md` lists every key and step. Do not use one that is not there.

## 7. Only search is broken

```bash
uv run poe find-search specs/<host>.yaml <novel-url>
```

It asks the search for that novel. When it does not find it, it works another stage out from the site's search
box. Run it again with `--save` to keep that, then with a second novel. If it finds no way, look at what the
site's own search box asks for, and write it by hand: "The site has a search" in `docs/patterns.md`.

If the site's own search fails in a browser too, set `can_search: false` and leave the rest alone. A site that
refuses the search from this network proves nothing.

## 8. Prove it

1. Run `try` and `read` on the reported novel **and** on the recorded one. If one works and the other
   breaks, the site has two layouts: use `fallback`. If they are the same novel, take another one from the site.
   One spec serves every novel, so nothing in it may name this one.
2. Run `try` with `--sample 10`, since odd chapters come in groups, and
   `uv run sourcelib spec check specs/<host>.yaml`.
3. **Compare with the recording before you replace it.** The titles should be the same, and the number of
   chapters the same or higher. If it is lower, name the missing chapters and say why.
4. `uv run poe record specs/<host>.yaml <novel-url>`, with the recorded novel if it still exists.
5. `uv run poe find-search --check specs/<host>.yaml <novel-url>`. A new design often breaks the search as well,
   and nothing else here runs it.
6. `uv run poe layout` and `uv run poe fixtures <host>`. If you changed a base, run `uv run poe fixtures`
   for every site and `uv run poe compat`, and `try` its other sites that answer. CI runs the rest.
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
