# Contributing

Thank you for helping. This page has the rules. The guides show the work step by step:

- [Adding a source](docs/adding-a-source.md)
- [Fixing a source](docs/fixing-a-source.md)
- [Writing a hook](docs/writing-a-hook.md)

## Setup

Install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync
uv run poe            # lists every task, with what it does
```

Nothing else is needed: no app, no server, no database.

## One site in each pull request

Each spec covers one site, and so does each pull request. If something goes wrong later, a revert then touches
one file. A mirror of a site is its own file and its own pull request. A change to a template in `base/` is
the exception, because it belongs to many sites at once.

## Before you open the pull request

```bash
uv run poe try specs/<host>.yaml <novel-url>       # paste this output into the pull request
uv run poe read specs/<host>.yaml <novel-url>      # the chapter list, and how chapters start and end
uv run poe find-search specs/<host>.yaml <novel-url>  # the search finds this novel, or how to add one
uv run poe record specs/<host>.yaml <novel-url>    # save the pages as an offline test
```

A wrong source can pass every test, so please look at the result yourself:

- **Read the titles before you believe the count.** 400 chapters may include a menu or a "latest chapters"
  box. 12 chapters of a long novel is usually one page of the list.
- **Read one chapter.** Empty chapters pass, and so do chapters full of adverts.

`uv run poe all` runs every check the pull request will run. It takes a few minutes, and you may skip it,
because the pull request runs the same checks for you.

The pull request also gets a comment that shows the changed specs run on their live sites, and whether their
search finds the novel. It uses the first link to that site in your description, or the recorded novel. Some
sites block the machine it runs on, so a failure there does not prove that the spec is wrong.

If you used an AI tool, you are still the one who checked the result.

## Naming

The filename is the host of the site: lowercase, without scheme, `www.`, port or a slash at the end. The
`base_url` in the file must agree with it, and the checks compare the two. Do not add separate files for
`http://` or `www.`. A mirror on another domain gets its own file.

## When a site changes its markup

Put the new selector first and keep the old one as a `fallback`:

```yaml
title:
  css: h1.new-title
  fallback:
    - { css: h1.old-title }
```

Both layouts then work, and a wrong guess does less harm.

## When a site dies

Check from a second network, and in a visible browser. A site that blocks one network is not dead. When it is
really gone, move the spec to `disabled/` and say what you saw, in words a reader of the app understands:

```yaml
disabled: "Domain expired"
```

Do not delete the file. If the site comes back, so does the spec. A site that was only redesigned needs a new
selector, not this.

What a site publishes is never a reason to turn it off. Sites with adult stories and sites with comics are
as welcome as any other.

## Chapters behind a login or a payment

Leave them out of the chapter list. A source may let a reader sign in with their own account, but it never
works around a paywall.

## Python

A spec is data and is reviewed as data. A hook is code, runs in every installed app, and is reviewed as code.
[Writing a hook](docs/writing-a-hook.md) starts with a list of things that look as if they need code and do
not. Please read it first.

## Older apps

An installed app may be older than the tools you run here. An app loses a whole site when its spec uses a key
that the app does not know yet. `uv run poe compat` checks that the oldest supported app can still read every
spec, and the pull request runs it too. If it complains, leave the new key out.

It also fails when that app would merge a spec with its bases another way, and names the site and the keys. The
usual cause is a `null` for a key that two bases set: an older app deletes only the nearer one. Give the key a
value of its own, or extend the base above.

## Style

- A comment in a spec says why something is odd, or what the obvious selector would break. Nothing else needs
  a comment.
- Use the simplest thing that works. Leave out a `pipe` that is not needed.
- Commit subjects say what the commit does, such as "Add example.com" or "Fix the chapter list of example.com".

## If you also work on the interpreter

The file `uv.lock` says which version of [sourcelib](https://github.com/lncrawl/sourcelib) runs the checks,
for you and for the pull request. A fix in sourcelib has to be released, and `uv.lock` upgraded, before a
spec here can rely on it.

To try an unreleased copy, run `uv run poe link <path to sourcelib>`. Then call the `sourcelib` program inside
`.venv` directly, because `uv run` and `poe` put the locked version back.
