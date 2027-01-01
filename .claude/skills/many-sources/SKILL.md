---
name: many-sources
description: Add or fix several sites at once in lncrawl/sources, with one agent for each site. Use when a task names two or more hosts.
---

# Several sites at once

Work on them in parallel. One agent with three sites took 43 minutes, agents with one site each took 3 to 6.

1. **Sort the sites first**, with one script that asks all of them at the same time: works, moved, redesigned, only
   the search is broken, blocked, or dead. A site that does not answer gets no agent.
2. **Start one agent for each site**, as soon as that site is clear. Two hosts that are one site, because one
   redirects to the other or extends it, go to the same agent.
3. **Tell each agent**:
   - what is known already, and which guide to follow (`add-source` or `fix-source`)
   - which files it may touch
   - its own `--pages` file, and its own folder in `SCRAPER_DATA_DIR`
   - to set `SOURCELIB_BROWSER=headless`, so that no window opens
   - not to commit, push, stash, switch branches or run `git add`, since all agents share one checkout
   - to report a site that should be turned off, and not to do it
4. **One site per solver at a time.** The solver service runs one browser. Requests that overlap end in "No browser
   was free", which looks like a site that refuses. To go faster, start more solvers, each about half a gigabyte of
   memory: a name and a port of its own on `127.0.0.1`, with `SOLVER_WINDOW=0`. Remove yours at the end, and leave one
   that was running before alone.
5. **Check once at the end**, for all sites: `uv run poe layout` and `uv run poe compat`.
