# AGENTS.md

Source definitions ("specs") for [Lightnovel Crawler](https://github.com/lncrawl/lightnovel-crawler): one YAML
file per website, which says where the title, the chapter list and the chapter text are.

## Start here

Open the **one** guide that fits the task, and follow its steps in order. Read nothing else first.

| Task                                                  | Guide                                  |
| ----------------------------------------------------- | -------------------------------------- |
| Add a site that has no file in `specs/`               | `.claude/skills/add-source/SKILL.md`   |
| Fix a site that is broken, wrong, moved or turned off | `.claude/skills/fix-source/SKILL.md`   |
| Write or change a template in `base/`                 | `.claude/skills/add-base/SKILL.md`     |
| Write Python for a site YAML cannot describe          | `.claude/skills/write-hook/SKILL.md`   |
| Add or fix several sites at once                      | `.claude/skills/many-sources/SKILL.md` |

When a step sends you to one of these pages, read only the section you need:

| Question                                        | Where                                                |
| ----------------------------------------------- | ---------------------------------------------------- |
| Which keys, placeholders and pipe steps exist   | `docs/reference.md`                                  |
| How a list, a pager, JSON or comics are written | `docs/patterns.md`. Its first table is the index     |
| What an error message means                     | `docs/troubleshooting.md`                            |

`README.md`, `CONTRIBUTING.md` and the other pages in `docs/` say the same at length, for people. Skip them.

## Rules

1. **Do not guess.** Selectors come from a page you fetched, keys and steps from `docs/reference.md`, results
   from a command you ran. Say what you could not check.
2. **`PASSED` does not mean correct.** Read the chapter titles, and the start and end of a chapter.
3. **Never turn a site off yourself.** A challenge, a `403`, a timeout or a tiny page often means only that the
   site refuses *your* network. Report what you saw and stop. The user decides.
4. **Never commit or push** unless the user asks for it in that moment.
5. **Leave out chapters behind a login, a password or a payment.** Never work around them.
6. **One site per pull request**, with the output of `poe try` in it.
7. **Do not change a file in `base/` to fix one site.** Override it in the file of that site.
8. **A spec serves every novel of its site.** Nothing in it may name one novel. Test it on two.
9. **Go easy on the site.** Never download a whole novel.
10. **Stop after three changes in a row that do not help.** Say what you tried and what you saw.

## Save tokens

- **Never open raw HTML.** `poe explain` and `poe text` describe a page in a few lines.
- **Never open** `fixtures/`, `manifest.json`, `uv.lock` or `schema/source.v1.json`.
- **Use the same `--pages pages-<host>.gz`** on every `try` and `read`. It keeps the pages. Delete it at the end.
- **Test on a short novel**, with a few dozen chapters.
- **Check one file, not all.** Do not run `poe all`: it takes minutes, and CI runs it.
- **Find a section first**: `git grep -n "^## " docs/patterns.md`. Then read only its lines.
- **Need an example of a key?** `git grep -l "<key>:" -- specs`, and open one file.

## Commands

Run `uv sync` once. All of these work in bash and in PowerShell. `<novel-url>` is the page of one novel, never the
front page of the site. `<host>` is the domain in lowercase, without `www.`.

```bash
uv run poe draft <novel-url>                          # new site: find a base, or build a spec
uv run poe fix <novel-url>                            # broken site: find the fault, repair it if possible
uv run poe new --dry-run <novel-url>                  # which base reads this site? Saves nothing
uv run poe explain <novel-url>                        # describe a page: what repeats, which scripts hold data
uv run poe text <chapter-url>                         # which element holds the text of a chapter
uv run sourcelib spec check specs/<host>.yaml         # is the file valid?
uv run poe try specs/<host>.yaml <novel-url>          # run it on the live site, field by field
uv run poe read specs/<host>.yaml <novel-url>         # the chapter list, and how three chapters start and end
uv run poe find-search specs/<host>.yaml <novel-url>  # does the search find this novel? --save writes a new one
uv run poe resolve specs/<host>.yaml                  # the spec with its base merged in
uv run poe record specs/<host>.yaml <novel-url>       # save the pages as an offline test
uv run poe fixtures <host>                            # replay that test
uv run poe layout                                     # file names, `extends`, hook imports
uv run poe compat                                     # can the oldest supported app read every spec?
```

Flags: `try --sample 10` reads ten chapters. `try --toc-pages 2` reads two pages of a long list. `read --chapter 5`
prints chapter 5 whole. `explain --render` and `text --render` run the scripts of a page that looks empty.
`draft --headed` and `fix --headed` show the browser, so that a person can answer a check.

**Give a command that reads a site three minutes.** When a site asks for a person, it prints nothing for about 90
seconds.

## Folders

| Path                   | What it holds                                                                  |
| ---------------------- | ------------------------------------------------------------------------------ |
| `specs/<host>.yaml`    | One site. The name of the file is the host, and `base_url` must agree          |
| `base/<name>.yaml`     | Templates that specs extend                                                    |
| `disabled/<host>.yaml` | Sites that are turned off, each with a reason that users see                   |
| `hooks/`               | Python: `sites/` for one host, `shared/` for several, `lib/` for other hooks   |
| `fixtures/<host>/`     | Recorded pages                                                                 |

## What breaks without an error

- **A `pipe`, a `require` or any other list replaces that of the base.** Repeat what the base had, or locked
  chapters come back. Only `fallback` is added to.
- **Other keys merge with the base.** Set a key to `null` to remove it. `poe resolve` shows the result.
- **Installed apps are older than your tools** and lose a whole site over a key they do not know. `poe compat`
  finds this. Leave the key out. If it names a `null`, give that key a value, or extend the base above instead. Never
  raise the version in that check.
- **A fixture passes long after the site changed.** Only `poe try` tests the site.
- **A broken search looks like one that found nothing.** Only `poe find-search` tells them apart.
- **What a site publishes is never a reason to turn it off**, adult stories and comics included. Comics need
  `has_manga: true`.

## Writing

- A comment in a spec says why something is odd. Nothing else needs one.
- Docs, reasons and pull requests are plain and short, without em-dashes or curly quotes.
- A commit subject is imperative, such as "Add example.com", without a type prefix or AI attribution.
- `uv run poe lint-fix` formats Python.

For maintainers: a merge reaches nobody until the **Release** workflow runs. To test an unreleased interpreter, run
`uv run poe link ../sourcelib`, then the `sourcelib` program in `.venv` directly, since `uv run` and `poe` put the
locked version back.
