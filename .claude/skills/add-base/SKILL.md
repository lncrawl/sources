---
name: add-base
description: Write or change a template in base/ that many hosts extend. Covers finding the sites a change reaches, replaying their fixtures, what a base holds and what stays in a host's file, and proving it on a live host before anything depends on it. Use when working in base/, or when the same fault shows on several sites that share a theme.
---

# Writing or changing a base

A mistake in a base reaches every site that extends it, dozens for some. Work on one at a time, and check it on
a live site before the next.

## Changing a base that sites already extend

1. List its sites: `git grep -l "extends: base/<name>.yaml" -- specs`.
2. Make the change, then run `uv run poe fixtures`. It replays every recorded site offline and names the ones
   whose result changed.
3. If you changed a *request*, the recordings hold the old answer and cannot judge it. Run `poe try` on those
   sites and record them again, but only after comparing: the same titles, and at least as many chapters.
4. A site you cannot reach proves nothing. Copy the old request into its spec, with a comment that says why.
5. A new entry in the base's `require` does not reach sites that declare their own:
   `git grep -l "require:" -- specs`.
6. Run `uv run poe compat`. A key the oldest app does not know removes every one of these sites from it.

## Writing a new one

1. Find two or more sites that share the theme. For a single site, write a spec instead.
2. Leave `base_url` out. That is what makes it a base.
3. Put in what the family shares, its quirks included. What one site does differently goes in that site's file.
4. Name the body steps `clean_body` under `pipes`, so that a site can add a step without copying them.
5. Start the file with a comment that says which theme it is and how to recognise it.
6. Write a spec of three lines that extends it, then finish that spec with steps 4 and 5 of the `add-source`
   skill. `poe draft` and `poe new` try the new base from then on.
7. If no site of the family answers, say so in the comment at the top and **add no spec that extends it**. It
   would look finished, and is not. `base/novelpub.yaml` is an example.

## Choices that have cost chapters before

- **Put `page: novel` first** in `toc.request.from`. It costs no request, and newer versions of several themes have
  the list in the page, while the old address answers `404`.
- **Set `first` from the site's second page.** Wrong by one, it loses a page of chapters and still passes.
- **Prefer `last` to `while` and `next`.** An empty page cannot cut the list short, and the pages load in parallel:
  one site went from 120 seconds to 52.
- To replace an inherited key, set the old one to `null`. Mappings merge.
