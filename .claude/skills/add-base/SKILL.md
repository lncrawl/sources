---
name: add-base
description: Write or change a template in base/ of lncrawl/sources. Use when the same fault shows on several sites that share a theme, or when two or more new sites do.
---

# Writing or changing a base

A mistake in a base reaches every site that extends it. Work on one at a time, and check it on a live site before
the next.

## Change a base

1. List its sites: `git grep -l "extends: base/<name>.yaml" -- specs`.
2. Make the change, then run `uv run poe fixtures`. It replays every recorded site, and names those whose result
   changed.
3. Did you change a *request*? Then the recordings hold the old answer. Run `poe try` on those sites. Record them
   again only when the titles are the same and there are at least as many chapters.
4. Can you not reach a site? Then copy the old request into its spec, with a comment that says why.
5. Did you add to `require`? It does not reach sites that have a `require` of their own. Find them with
   `git grep -l "require:" -- specs`.
6. Run `uv run poe compat`.

## Write a new base

1. You need two or more sites with the same theme. For one site, write a spec.
2. Start the file with a comment: which theme it is, and how to recognise it.
3. Leave `base_url` out. Put in what the sites share. What only one site does goes in the file of that site.
4. Name the steps for the body `clean_body` under `pipes`, so that a site can add a step to them.
5. Write a spec of three lines that extends it, and finish it with steps 4 and 5 of the `add-source` skill.
6. If no site with this theme answers, say so in the comment at the top, and add **no** spec that extends it.
   `base/novelpub.yaml` is an example.

## Mistakes that lost chapters before

- **Put `page: novel` first** in `toc.request.from`. It costs no request, and newer themes have the list there.
- **Take `first` from the address of the site's second page.** Wrong by one loses a page, and still passes.
- **Prefer `last` to `while` and `next`.** An empty page cannot cut the list short, and pages load in parallel.
