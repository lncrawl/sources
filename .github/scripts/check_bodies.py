#!/usr/bin/env python3
"""Look for a site's own text in the recorded chapters.

A recording keeps how long each chapter was and not what it said. So a body that brought the
reader's menus or a login form along was recorded as correct, and passed every gate from then on:
that is how the freewebnovel family came to print its font list in every chapter.

This reads the recorded chapters again, offline, and looks for three things a story does not have:

- a form control or a menu, whatever the language;
- a line that is only a link or a label, such as `Next Chapter`, `Share this:` or `Password`;
- many lines that are the same in every chapter, which is what a footer, a comment form or a list
  of other novels looks like. A few are normal: translators sign their chapters.

A recording holds three chapters, so what a site adds to only some of them can still be missed.
Where a finding is right to be there, name the host in `body-expected.json` and say why.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from bs4 import BeautifulSoup
from sourcelib import Interpreter, Repository
from sourcelib.tools.fixtures import hosts, load

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = ROOT / ".github" / "body-expected.json"

CONTROLS = re.compile(r"<(select|option|textarea|input|form|button|nav|iframe)\b", re.IGNORECASE)
PARAGRAPH = re.compile(r"<p\b[^>]*>(.*?)</p>", re.IGNORECASE | re.DOTALL)

#: The whole line is words a link to another chapter is made of. Quotes, `!` and `?` rule a line
#: out, so that somebody saying "Next!" is not taken for one.
NAVIGATION = re.compile(
    r"(?=.*\b(?:prev(?:ious)?|next|toc|table of contents?|chapter list)\b)"
    r"(?:[^\w\"“”‘’'!?]|_|(?:prev(?:ious)?|next|toc|table of contents?|index|home|main|page|list"
    r"|all|back|last|chapters?|ch|post)\b)+",
    re.IGNORECASE,
)
LABEL = re.compile(
    r"(?:share this:?|like this:?|like loading\W*|share on (?:x|twitter|facebook)\b.*|related(?: posts)?:?"
    r"|e-?mail address:?|username\b.{0,20}|password\W*|remember me|(?:lost|forgot) your password\W*"
    r"|leave a (?:reply|comment)\b.*|post comment|your e-?mail address will not be published\b.*"
    r"|log ?in|log ?in ?(?:/|\||or) ?(?:register|sign ?up)|.{0,20}log ?in to (?:buy|read|unlock)\b.*"
    r"|premium (?:chapter|content)|advertisements?|report(?: (?:chapter|error))?\W*|chapter end"
    r"|if you find any errors\b.*|join [\d,.]+ other subscribers)",
    re.IGNORECASE,
)

#: How many lines may be the same in every chapter. Credits and notes stay under it.
REPEATED = 6


def lines(body: str) -> list[str]:
    """The text of each paragraph, in order."""
    found = PARAGRAPH.findall(body)
    texts = (BeautifulSoup(p, "html.parser").get_text(" ") for p in found)
    return [line for text in texts if (line := " ".join(text.split()))]


def look(bodies: list[str]) -> list[str]:
    """What does not belong, in words."""
    found = []
    controls = sorted({name.lower() for body in bodies for name in CONTROLS.findall(body)})
    if controls:
        found.append(f"holds {', '.join(f'<{name}>' for name in controls)}")

    chapters = [lines(body) for body in bodies]
    seen = dict.fromkeys(line for chapter in chapters for line in chapter)
    labels = [line for line in seen if NAVIGATION.fullmatch(line) or LABEL.fullmatch(line)]
    if labels:
        found.append(f"has {_quoted(labels)}")

    if len(chapters) >= 3:
        same = set.intersection(*(set(chapter) for chapter in chapters))
        same = [line for line in seen if line in same and len(re.findall(r"\w", line)) >= 4]
        if len(same) > REPEATED:
            found.append(f"repeats {len(same)} lines in every chapter: {_quoted(same)}")
    return found


def _quoted(texts: list[str], most: int = 4) -> str:
    shown = ", ".join(repr(text if len(text) <= 50 else f"{text[:49]}…") for text in texts[:most])
    return shown if len(texts) <= most else f"{shown} and {len(texts) - most} more"


def check(host: str) -> tuple[str, list[str], str]:
    """One host: what was found, or why it could not be read."""
    repository = Repository(ROOT)
    recording = load(ROOT, host)
    try:
        spec = repository.read(repository.spec_path(host))
        interpreter = Interpreter.load(spec, recording.fetcher(), root=ROOT)
        novel = interpreter.read_novel(recording.url)
        wanted = {body["id"] for body in recording.expected.get("bodies") or []}
        bodies = [
            interpreter.download_chapter(novel, chapter).body
            for chapter in novel.chapters
            if chapter.id in wanted
        ]
    except Exception as error:
        # A recording that no longer replays is what `poe fixtures` reports.
        return host, [], f"{type(error).__name__}: {error}"
    return host, look(bodies), ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("hosts", nargs="*", help="Hosts to read. Every recorded one by default")
    options = parser.parse_args()

    expected = json.loads(EXPECTED.read_text(encoding="utf-8")) if EXPECTED.exists() else {}
    recorded = hosts(ROOT)
    unknown = sorted(set(options.hosts) - set(recorded))
    if unknown:
        print(f"no recording for {', '.join(unknown)}", file=sys.stderr)
        return 1

    with ProcessPoolExecutor() as pool:
        results = list(pool.map(check, options.hosts or recorded, chunksize=4))

    problems = {host: found for host, found, _ in results if found and host not in expected}
    skipped = {host: why for host, _, why in results if why}
    # An entry nothing needs any more would hide the next problem at that host.
    stale = sorted(host for host, found, why in results if host in expected and not (found or why))
    stale += sorted(set(expected) - set(recorded))

    for host, found in problems.items():
        for line in found:
            print(f"{host}: {line}")
    for host in stale:
        print(f"{host}: named in {EXPECTED.name}, and nothing is wrong with it")
    for host, why in skipped.items():
        print(f"{host}: not read, {why}", file=sys.stderr)

    if problems or stale:
        print(f"\n{len(problems) + len(stale)} of {len(results)} recorded hosts need a look")
        return 1
    print(f"ok: {len(results) - len(skipped)} recorded hosts, {len(expected)} expected")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
