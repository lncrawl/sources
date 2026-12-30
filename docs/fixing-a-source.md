# Fixing a source

A source that worked yesterday can stop working today, because websites change. This guide helps you find out
what changed, and repair the spec without breaking what still works.

If you only want to tell us about it, open a
[report](https://github.com/lncrawl/sources/issues/new?template=broken-source.yml) with a link to a novel that
shows the problem. A bot reads the novel and often repairs the spec by itself.

New here? [Adding a source](adding-a-source.md) explains the setup and the words used below.

## 1. See the problem yourself

Start with the tool that the bot uses:

```bash
uv run poe fix https://example.com/novel/some-title
```

It reads the novel with the current spec, says what is wrong, and repairs the spec when the pages show how.
If it changed something, look at the change with `git diff` and check it as carefully as your own work. The
tool can pick a list that is only close to the right one.

Then look at the result yourself:

```bash
uv run poe try specs/example.com.yaml https://example.com/novel/some-title --pages pages.gz
uv run poe read specs/example.com.yaml https://example.com/novel/some-title --pages pages.gz
```

If everything looks right, try another novel. A problem that shows on one novel only is usually a second
page layout that the site uses for some of its books. If the second novel is fine too, the fix may already be
merged and waiting for a release, or the site was refusing visitors for a while.

## 2. Find out what kind of problem it is

Most broken sources fall into one of five groups. `uv run poe explain <novel-url>` helps to tell them apart,
because the first thing it prints is the size of the page and the address it ended up on.

| What you see                                                  | What it is        | Go to                                       |
| ------------------------------------------------------------- | ----------------- | ------------------------------------------- |
| The address leads to another domain with the same novels      | The site moved    | [The site moved](#the-site-moved)           |
| A check for robots, a `403`, no answer, or a tiny page        | Blocked or gone   | [The site does not answer](#the-site-does-not-answer) |
| The real page, but a field finds nothing                      | A redesign        | [The site was redesigned](#the-site-was-redesigned) |
| It passes, but the result is wrong                            | A loose selector  | [It passes, and the result is wrong](#it-passes-and-the-result-is-wrong) |
| Only the search is wrong                                      | The search        | [Only the search is broken](#only-the-search-is-broken) |

One more test tells you whether the site changed or this repository did:

```bash
uv run poe fixtures example.com
```

This replays the pages that were recorded when the spec last worked. If it passes, the spec still reads the old
pages, so the site changed. If it fails, something changed on our side: the spec, its base, or its hook.

## The site moved

Rename the spec and its recording, and change `base_url` to the new address:

```bash
git mv specs/old.example.yaml specs/new.example.yaml
git mv fixtures/old.example fixtures/new.example
git grep -l "specs/old.example" -- specs
```

The last command lists specs that extend the one you renamed. Each of them needs the new name in its
`extends:` line.

Two things to check before you call it a move:

- **Does the old domain still work?** Then it is a mirror, not a move. Keep its file, and give the new domain
  a file of its own that extends it. See [A site that is one of many names](patterns.md#a-site-that-is-one-of-many-names).
- **Does the new domain have the same novels?** If it shows different ones, somebody else bought the name. That
  is a site that is gone, not a move.

## The site does not answer

Please do not turn a source off because it failed on your computer. A site that refuses one network, or a
browser without a person in front of it, often works fine for readers at home.

1. Try up to three times, a few minutes apart. More than that only makes the site more suspicious.
2. Open the site in your own browser. If it works there, run the tool with a visible window and answer the
   check yourself. See [The site asks for a person](troubleshooting.md#the-site-asks-for-a-person).
3. Try a second network, such as the mobile data of your phone.
4. Compare what you see with the table in [The site is gone, or looks gone](troubleshooting.md#the-site-is-gone-or-looks-gone).

Only when the site is really gone, move its spec to `disabled/` and add a line that says what you saw, in
words that a reader of the app understands:

```bash
git mv specs/example.com.yaml disabled/example.com.yaml
```

```yaml
disabled: "The domain is parked. Every address redirects to an advertising page."
```

Never delete a spec. If the site returns, the spec returns with it.

### Bringing a site back

A file in `disabled/` says why the site was turned off. If the site works again, move the file back and
delete the `disabled:` line:

```bash
git mv disabled/example.com.yaml specs/example.com.yaml
```

Then test it as in [Prove the fix](#prove-the-fix). The site has probably changed in the meantime, so expect
to repair a selector or two.

## The site was redesigned

First find out how far the damage goes:

1. **Is it the template?** If the spec has an `extends:` line, other sites share its template. List them and
   try two:

   ```bash
   git grep -l "extends: base/wordpress.yaml" -- specs
   ```

   If they broke in the same way, the template needs the fix, and that deserves extra care because it reaches
   every site in the list. If they work, fix only your site, in its own file.
2. **Did the site switch to another platform?** This tries every template without saving anything:

   ```bash
   uv run poe new --dry-run https://example.com/novel/some-title
   ```

   If another template reads the site, change the `extends:` line and delete the overrides that belonged to
   the old one.
3. **Otherwise, repair only the field that broke.** `uv run poe explain` and `uv run poe text` show the new
   selector. Put it first, and keep the old one as a `fallback`:

   ```yaml
   title:
     css: h1.new-title
     fallback:
       - { css: h1.old-title }
   ```

   Sites often roll a redesign out slowly, so both layouts can be live at the same time. With a `fallback`
   both keep working.

Resist the temptation to loosen a selector until something matches. `div p` always matches, and it is almost
never the right answer.

## It passes, and the result is wrong

| What is wrong                         | Where to look                                                               |
| ------------------------------------- | --------------------------------------------------------------------------- |
| Too many chapters                     | A "latest chapters" box or a menu is counted too. Narrow the row selector   |
| Short by one page of chapters         | Paging. See [Say what the site numbers its pages from](patterns.md#say-what-the-site-numbers-its-pages-from) |
| Empty chapters at the end             | Locked chapters. See [The list has rows that are not chapters](patterns.md#the-list-has-rows-that-are-not-chapters) |
| The order is wrong                    | `reverse: true`, or `sort_by` with a number from the row                    |
| The title is the name of the site     | The title selector missed, and the page's metadata answered                 |
| Adverts, credits or links in the text | See [A body with junk in it](patterns.md#a-body-with-junk-in-it)            |
| The middle of a chapter is missing    | The chapter has several pages. Add `paginate` to `chapter.request`          |
| The same text in every chapter        | A notice about a login or a password. Those chapters are left out           |

If the spec extends a template and your change seems to do nothing, read
[Overriding a base](patterns.md#overriding-a-base). The short version: keys merge with the template, but a
`pipe` or a `require` of your own replaces the template's.

## Only the search is broken

```bash
uv run poe find-search specs/example.com.yaml https://example.com/novel/some-title
```

This asks the search for a novel you know the site has. If the search does not find it, the command works
another one out from the search box of the site. Run it again with `--save` to write that to the spec. If it
finds no way, see [The site has a search](patterns.md#the-site-has-a-search).

Try the search on the site itself as well. If it fails there too, set `can_search: false` in the spec and
leave the rest alone. Keep the `search` section in the file, so that it can be turned on again later.

## Prove the fix

1. Run `try` and `read` on the novel from the report, and on one more. A fix that works for a single novel
   may depend on something only that novel has.
2. Run `try` once with `--sample 10`, to read more chapters.
3. Compare with how it was before. The titles should be the same, and there should be at least as many
   chapters. If there are fewer, find out which ones are missing and why.
4. Record the pages again, so that the checks test the new layout from now on:

   ```bash
   uv run poe record specs/example.com.yaml https://example.com/novel/some-title
   ```

5. Open a pull request with this one site in it. Say what changed on the site, and paste the output of `try`.
