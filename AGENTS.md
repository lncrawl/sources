# AGENTS.md

Source definitions for [Lightnovel Crawler](https://github.com/lncrawl/lightnovel-crawler): one YAML file per
website, saying where the title, the chapter list and the chapter text are. This repository is data. The only
Python in it is hooks and CI scripts.

## Start here

Read the one guide that fits the task and follow its steps in order. Read nothing else up front.

| Task                                                  | Guide                                |
| ----------------------------------------------------- | ------------------------------------ |
| Add a site that has no file in `specs/`               | `.claude/skills/add-source/SKILL.md` |
| Fix a site that is broken, wrong, moved or turned off | `.claude/skills/fix-source/SKILL.md` |
| Write or change a template in `base/`                 | `.claude/skills/add-base/SKILL.md`   |
| Write Python for a site YAML cannot describe          | `.claude/skills/write-hook/SKILL.md` |

Look these up only when a step needs them, one section at a time:

| Question                                        | Where                                                                        |
| ----------------------------------------------- | ---------------------------------------------------------------------------- |
| Which keys, placeholders and pipe steps exist   | `docs/reference.md`                                                          |
| How a list, a pager, JSON or comics are written | `docs/patterns.md`. Its first table is the index                             |
| What an error message means                     | `docs/troubleshooting.md`                                                    |
| The exact rule, when the reference is not enough | [the format](https://github.com/lncrawl/sourcelib/blob/main/docs/format.md) |

The other pages in `docs/`, `README.md` and `CONTRIBUTING.md` say the same things at length for people. Skip them.

## Rules

1. **Do not guess.** Selectors come from a page you fetched, steps from the reference, and results from a
   command you ran. When you could not check something, say so.
2. **`PASSED` does not mean correct.** Read the chapter titles, and the start and end of a chapter. A menu
   among the chapters, a list one page short, and adverts in the text all pass.
3. **Never turn a site off yourself.** A challenge, a `403`, a timeout or a small page often means only that
   the site refuses *your* network or an unattended browser. Report what you saw and stop. The user decides,
   after trying a visible browser and a second network.
4. **Never commit or push unless the user asks in that moment.** Earlier approval does not carry over.
5. **Chapters behind a login, a password or a payment are left out**, never worked around.
6. **One host per pull request**, with the `try` output pasted in.
7. **Do not change a base to fix one host.** Override it in that host's file.
8. **One spec serves every novel on its site.** Nothing in it may name one novel. Test it on two.
9. **Go easy on the site.** Never download a whole novel to check it. `--sample 10` is enough.
10. **Stop after three changes in a row that do not help**, and say what you tried and what you saw.

## Spend little

Each of these saves most of what the wrong choice costs, in tokens and in requests to the site.

- **Never open raw HTML.** `poe explain` and `poe text` say the same in a hundredth of the length.
- **Keep the pages.** Give `try` and `read` the same `--pages pages-<host>.gz` on every run. Git ignores it.
  Delete it when the host is done.
- **Work on a short novel**, a few dozen chapters. Run a long one once at the end. On a long paged list,
  `try --toc-pages 2` while you iterate.
- **Check one file, not all.** `uv run sourcelib spec check specs/<host>.yaml` takes a second. `poe all` takes
  minutes, and CI runs it on every pull request. Do not run it to iterate.
- **Read one section.** `grep -n "^## " docs/patterns.md`, then read that range. The same for the format.
- **Copy from a spec that works.** `git grep -l "<key>:" -- specs` finds one that uses a key. Read one, not five.
- **Never open** `fixtures/`, `manifest.json`, `uv.lock` or `schema/source.v1.json`. `docs/reference.md` has
  what the schema has.
- **Several hosts:** one agent per host, in parallel. See the next section.

## Several hosts at once

Fix or add them in parallel whenever you can. One agent with three hosts took 43 minutes. Agents with one host
each took 3 to 6.

1. **Sort them first**, with one script that asks all hosts at the same time: works, moved, redesigned, only the
   search is broken, blocked, or dead. A host that does not answer gets no agent.
2. **One agent per host.** Two hosts that are one site, because one redirects to the other or extends it, go to
   the same agent. Start each agent as soon as its host is clear, and do not wait for the rest.
3. **Tell each agent** what is known already, which guide to follow, and which files it may touch. It gets its
   own `--pages` file and its own `SCRAPER_DATA_DIR`, and `SOURCELIB_BROWSER=headless` so that no window opens.
4. **Agents share one checkout.** They do not commit, push, stash, switch branches or run `git add`. They report
   a host that should be turned off, and do not do it themselves.
5. **One host per solver at a time.** The solver service runs one browser by default. Requests that overlap end in
   "No browser was free", which looks like a site that refuses. To go faster, start more of them, as many as the
   free memory allows: each takes about half a gigabyte. Give each a name and a port of its own on `127.0.0.1`,
   set `SOLVER_WINDOW=0`, and remove them at the end. Leave a solver that was running before alone.
6. **Check together at the end:** `uv run poe layout` and `uv run poe compat`, once for all hosts.

## Commands

Setup is `uv sync`, with [uv](https://docs.astral.sh/uv/). They work the same in bash and PowerShell.

```bash
uv run poe draft <novel-url>                        # a new site: try every base, else build a spec by rules, and record it
uv run poe fix <novel-url>                          # a reported site: find the fault, repair the spec if the pages show how
uv run poe new --dry-run <novel-url>                # which base reads this site. Saves nothing
uv run poe explain <novel-url>                      # describe a page: size, what repeats, which scripts hold data
uv run poe text <chapter-url>                       # the element that holds a chapter's text, and what else is in it
uv run sourcelib spec check specs/<host>.yaml       # validate one file
uv run poe try specs/<host>.yaml <novel-url>        # run on the live site, field by field
uv run poe read specs/<host>.yaml <novel-url>       # the chapter list, and how three chapters start and end
uv run poe find-search specs/<host>.yaml <novel-url>  # does its search find this novel? If not, work a stage out
uv run poe search specs/<host>.yaml "<a title>"     # run its search with words of your own
uv run poe resolve specs/<host>.yaml                # the spec with its base merged in
uv run poe record specs/<host>.yaml <novel-url>     # save the pages as an offline test
uv run poe fixtures <host>                          # replay that recording, and look for menus in the text
uv run poe layout                                   # filenames, `extends`, hook imports
uv run poe compat                                   # the oldest supported app reads every spec, and the same way
```

| Flag                           | On                    | Does                                                      |
| ------------------------------ | --------------------- | --------------------------------------------------------- |
| `--pages FILE`                 | `try`, `read`         | Keeps the pages, and answers from them on the next run    |
| `--sample N`                   | `try`                 | Reads N chapters, spread over the list                    |
| `--toc-pages N`                | `try`                 | Walks only N pages of the list. The count is then short   |
| `--chapter N`                  | `read`                | Prints chapter N whole                                    |
| `--render`                     | `explain`, `text`     | Runs the page's scripts first, for a page that is empty   |
| `--headed`                     | `draft`, `fix`        | Shows the browser, so that a person can answer a check    |
| `--check`, `--save`            | `find-search`         | Only says whether it works, or writes the stage to the spec |

A novel URL is one novel's own page, never the site's front page.

**Give a command that reads a site three minutes before you stop it.** When a site asks for a person, the
command prints nothing for about 90 seconds and then says so. See "The site asks for a person" in
`docs/troubleshooting.md`.

## Layout

| Path                    | What it holds                                                                 |
| ----------------------- | ----------------------------------------------------------------------------- |
| `specs/<host>.yaml`     | One live source for each host                                                 |
| `base/<name>.yaml`      | Templates that specs extend. They have no `base_url`                          |
| `disabled/<host>.yaml`  | Sources that are turned off, each with a `disabled:` reason users see         |
| `hooks/`                | Python helpers: `sites/` for one host, `shared/` for many, `lib/` for imports |
| `fixtures/<host>/`      | Recorded pages, replayed offline in CI                                        |
| `schema/source.v1.json` | Generated from the interpreter, and the only generated file that is committed |

## What breaks silently

- **The filename is the host**: lowercase, without scheme, `www.` or port. `base_url` must agree.
- **Mappings merge.** To replace an inherited key, set the old one to `null`. `poe resolve` shows the result.
- **Lists replace**, except `fallback`. A `pipe` or `require` in a child drops the base's own. `require` is what
  keeps locked chapters out, so repeat what the base named.
- **Installed apps have an older interpreter** and lose a whole site over one key they do not know. In a base
  that is every site below it. `poe compat` checks for it. Never raise its version to make a spec pass.
- **In those apps a `null` deletes a key only from the nearest base that sets it**, and the value of the base
  above comes back. `poe compat` names the host and the keys. `poe resolve` shows only the newer result.
- **Disabling is a `git mv` to `disabled/`** with a reason that says what was seen, in words a reader
  understands. Never delete a spec. A dead site nobody wrote a spec for gets `base_url`, `disabled` and
  `novel: {}`. `extends` may not point into `disabled/`.
- **Turning a site off also turns it off in old apps.** Version 4.14 and older read no spec, but they refuse every
  host in `disabled/`, through an index that lightnovel-crawler builds from it. When their own Python crawler can
  still read the site, the host belongs in `READ_BY_OLD_CRAWLERS` in that repository's `scripts/index_gen.py`.
- **What a site publishes is never a reason to turn it off**, adult stories and comics included. Comics need
  `has_manga: true`.
- **A fixture passes long after the site changed.** Only `try` tests the site.
- **A broken search looks like one that found nothing.** `try`, `record` and the fixtures never run it. Only
  `find-search` tells the two apart, because it asks for a novel the site has.

## Conventions

- A comment in a spec records why something is odd: the site's behaviour, not what the selector says.
- Commit subjects are imperative, with no type prefix and **no AI attribution trailers**.
- Text that people read (docs, `disabled:` reasons, pull requests) is plain and short, with no em-dashes, no
  curly quotes and no symbols a keyboard lacks.
- Python is formatted by `uv run poe lint-fix`.
- Merging reaches nobody by itself. A maintainer runs the **Release** workflow, which runs every
  check on `main` again, and tags and publishes it only when they pass.
- To test an unreleased interpreter, run `uv run poe link ../sourcelib`, then call the `sourcelib` program in
  `.venv` directly (`.venv/bin/` or `.venv\Scripts\`). `uv run` and `poe` put the locked version back.
