---
name: fix-source
description: Repair a source definition that already exists — reproducing the report, telling a changed site from a moved, blocked or dead one, deciding whether the fault is in the spec or its base, fixing it without losing what worked, re-recording the fixture, and moving specs into or out of disabled/. Use when a source is broken, reads the wrong chapters, has junk in the text, moved to a new domain, or came back to life.
---

# Fixing a source

A broken source has already been right once. Find out what changed before changing the spec: most bad
repairs are a new selector written against a page that was never the site's.

[docs/troubleshooting.md](../../../docs/troubleshooting.md) says what each message means. This file is
the order to work in.

## 1. Reproduce it, on a novel that used to work

```bash
uv run poe try specs/<host>.yaml <novel-url>
```

Use the address from the report. Without one, the recording has one that was good on the day it was
made:

```bash
python -c "import gzip,json,sys; print(json.load(gzip.open(sys.argv[1]))['url'])" \
  fixtures/<host>/recording.json.gz
```

If it passes, read the output before closing the report. Every failure in the second half of this file
passes. Try the reported novel and one other: a fault on a single novel is usually a different layout
the site also uses, not a redesign.

## 2. Decide what kind of broken it is

| What you see                                             | It is                                   | Go to |
| -------------------------------------------------------- | --------------------------------------- | ----- |
| the address lands on another domain that has the novels   | moved                                   | 3     |
| a page of a few kilobytes, a challenge, `ww1.`, `/lander` | blocked, parked or dead                 | 4     |
| the real page, and a field finds nothing                  | redesigned                              | 5     |
| `try` passes and the result is wrong                      | a selector that matches too much or too little | 6 |
| only search is wrong                                      | the search stage, which `try` never runs | 7    |

`poe explain <url>` prints the byte count first, and that one number settles most of this. `poe
fixtures` settles the rest: if the recording still replays and the live site fails, the site changed. If
the recording fails too, something changed here, in the spec, its base, a hook, or the interpreter.

## 3. The site moved

The filename is the host, so a move is a rename, and the history goes with it:

```bash
git mv specs/old.example.yaml specs/new.example.yaml
git mv fixtures/old.example fixtures/new.example
```

Change `base_url`, try it, and record it again. Check that nothing extends the old file:
`grep -rl "specs/old.example" specs`. If the old domain still serves the novels itself, it is a mirror
and keeps its own file.

Two things go wrong after a move. The lists may still link to the old domain, which `replace` in the
`url` pipe repairs. And a redirect to a domain with *different* novels is not a move, it is someone else
who bought the name.

## 4. The site does not answer

One failure is not evidence. Before turning a source off:

- Try three times, some minutes apart. Then stop, since repeated tries make a challenged host answer
  worse.
- Check from a second network. Some networks answer a blocked domain with a page of their own.
- If it is a challenge, watch it once with `SOURCELIB_BROWSER=headed`. Unattended, every challenge looks
  like a host that cannot be read.

A host that is only blocking you is not dead. Leave its spec alone and say so.

When it is dead, move it and say what you saw, not what you concluded:

```bash
git mv specs/<host>.yaml disabled/
# then add:  disabled: "Parked. Redirects to /lander on every path."
```

Its recording can stay: it is what proves the spec if the site returns. If other specs extend the file,
the build fails on purpose, so decide about those first.

**Bringing one back** is the reverse: `git mv` it to `specs/`, delete the `disabled:` line, then treat it
as redesigned. The reason written there is a claim from that day. Many were wrong.

## 5. The site was redesigned

**First ask whose fault it is.** `poe resolve specs/<host>.yaml` shows what runs, and
`grep -l "extends: base/<name>.yaml" specs/*.yaml` shows who shares it. Try two siblings. If they broke the
same way the theme changed, and the fix belongs in the base: read the `add-base` skill. If they work, this
host changed alone, and the fix belongs in its own file.

**Then ask whether it changed platform.** Sites move from one theme to another more often than they
redesign one. This tries every base without saving anything:

```bash
uv run poe new --dry-run <novel-url>
```

If another base reads it, changing `extends` and deleting the overrides is the whole repair. Overrides
written for the old base are wrong under the new one.

**Otherwise change the one field that broke.** Keep the old selector as a `fallback` while the site might
still serve both layouts. Do not widen a selector until something matches: `div p` always matches.

## 6. It passes and it is wrong

| Symptom                                   | Look at                                                             |
| ----------------------------------------- | ------------------------------------------------------------------- |
| too many chapters                         | a "latest chapters" panel or a menu; narrow the `url` field          |
| short by a round number, or by one page   | paging: `first`, `step`, and whether the theme's page size changed   |
| ends in empty chapters                    | locked or sold rows; `reject` in a field that `require` names        |
| wrong order                               | `sort_by` a number in the row, before trying `reverse`               |
| the title is the site's name              | the selector missed and the page's metadata answered                 |
| adverts, credits or links in the text     | `strip_css`, then `strip_matching` for what only its wording shows   |
| the text is missing its middle            | the chapter is split over pages; `paginate` on `chapter.request`     |
| the same text in every chapter            | a login or password notice, which is a chapter the site will not give |

Three traps when overriding a base:

- A declared `pipe` replaces the base's. Add to it by name: `pipe: [{ strip_css: [...] }, clean_body]`.
- A declared `require` replaces the base's too. Repeat what the base named, or locked chapters come back.
- Mappings merge. Delete what must go with `null`, and check with `poe resolve`.

Raise `--sample` to 25 before believing that a body is clean. Layouts come in runs, and three samples
miss them.

Chapters behind a login, a password or a payment are left out, never worked around.

## 7. Only search is broken

```bash
uv run poe search specs/<host>.yaml "<a title the host carries>"
```

Run it with a title from the site's own front page. If the site's search box fails in a browser as well,
turn the stage off with `can_search: false` and leave the rest of the source working.

## 8. Prove it, then record it

1. `poe try` on the reported novel **and** the recorded one. A repair that fixes one and breaks the other
   is a second layout, and needs `fallback` rather than a replacement.
2. **Compare before overwriting the recording.** It holds the last result known to be good. Titles should
   be the same and the count the same or higher. A lower count is a regression until you can name the
   chapters that went and why.
3. `poe record specs/<host>.yaml <novel-url>`, with the recorded novel if it still exists.
4. `poe all`.

If the repair was in a base, step 1 covers every child that can be reached, not only the reported host.

Say in the pull request what changed on the site. One host per pull request, with the `try` output, unless
the change is in a base.
