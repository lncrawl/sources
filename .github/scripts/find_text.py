#!/usr/bin/env python3
"""Find the element that holds the text of a chapter, for `chapter.body`.

`explain` describes what repeats on a page, and the text of a chapter is what does not. This looks
for the element with the most text directly inside it, and shows how it starts and ends, what
surrounds it, and what else is in it that may have to be removed.
"""

from __future__ import annotations

import argparse
import re
import sys

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from sourcelib.net.scraper import ScraperFetcher, describe_failure
from sourcelib.tools.explain import selector_for as shortest

NOT_TEXT = ["script", "style", "noscript", "template", "head"]
BLOCKS = ["address", "article", "aside", "blockquote", "div", "dl", "figure", "footer", "form"]
BLOCKS += ["h1", "h2", "h3", "h4", "h5", "h6", "header", "iframe", "main", "nav", "ol", "p"]
BLOCKS += ["section", "table", "ul"]

#: A selector made of plain names. They come from a website and end up in a file, so nothing else is
#: taken. It also leaves out names such as `md:flex`, which a selector would have to escape.
PLAIN = re.compile(r"[a-z][\w-]*(?:[.#][A-Za-z_][\w-]*)*", re.ASCII)


def text_of(node: Tag | NavigableString) -> str:
    return " ".join((node.get_text(" ") if isinstance(node, Tag) else str(node)).split())


def is_prose(child: Tag | NavigableString) -> bool:
    """Whether *child* is a line of text: bare text, a paragraph, or a block with none inside."""
    return not isinstance(child, Tag) or child.name == "p" or not child.find(BLOCKS)


def unlinked(node: Tag | NavigableString) -> int:
    """How much text there is, without what is in links. A list of chapters is all links."""
    links = node.find_all("a") if isinstance(node, Tag) else []
    return len(text_of(node)) - sum(len(text_of(link)) for link in links)


def score(node: Tag) -> int:
    if node.name == "a" or node.find_parent("a"):
        return 0
    return sum(unlinked(child) for child in node.children if is_prose(child))


def snip(text: str, most: int = 90) -> str:
    return text if len(text) <= most else f"{text[: most - 1]}…"


def selector_for(node: Tag) -> str:
    """The shortest selector for *node*, leaving out names a selector would have to escape."""
    if not PLAIN.fullmatch(node.name):
        return "*"  # Broken markup, such as `<liclass="row">`.
    selector = shortest(node)
    if PLAIN.fullmatch(selector) and selector != node.name:
        return selector
    names = [c for c in node.get("class") or [] if PLAIN.fullmatch(f"{node.name}.{c}")]
    names = [c for c in names if len(c) <= 40 and not re.search(r"\d{3}|[-_][0-9a-f]{5,}$", c)]
    return ".".join([node.name, *names[:2]])


def describe(soup: BeautifulSoup, node: Tag) -> str:
    selector = selector_for(node)
    matches = len(soup.select(selector))
    return f"{selector}  ({len(text_of(node))} characters, matches {matches} on the page)"


def readable(markup: str) -> BeautifulSoup:
    """The page without its scripts, styles and comments."""
    soup = BeautifulSoup(markup, "lxml")
    for node in soup(NOT_TEXT):
        node.decompose()
    for note in soup.find_all(string=lambda text: isinstance(text, Comment)):
        note.extract()
    return soup


def best_element(soup: BeautifulSoup, least: int = 400) -> Tag | None:
    """The element with the most text directly inside it, or None below *least* characters."""
    best = max(soup.find_all(True), key=score, default=None)
    return best if best is not None and score(best) >= least else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("url", help="A chapter's own page")
    parser.add_argument("--render", action="store_true", help="Run the page's scripts first")
    options = parser.parse_args()

    try:
        with ScraperFetcher(origin=options.url) as fetcher:
            fetch = fetcher.render if options.render else lambda url: fetcher.fetch("GET", url)
            page = fetch(options.url)
    except Exception as error:
        print(f"could not fetch {options.url}", file=sys.stderr)
        for line in describe_failure(error, options.url):
            print(f"  {line}", file=sys.stderr)
        return 1

    soup = readable(page.text)
    best = best_element(soup)
    if best is None:
        print("no element here holds much text. Scripts may build it: try --render.")
        print("Or the chapter is pictures: look for repeated images with `poe explain`.")
        return 1

    lines = [text for child in best.children if is_prose(child) and (text := text_of(child))]
    print(f"most text   {describe(soup, best)}")
    print(f"  starts    {snip(lines[0])}")
    print(f"  ends      {snip(lines[-1])}")

    others = [c for c in best.children if isinstance(c, Tag) and c.name not in ("p", "br", "hr")]
    if others:
        print("  also in it, and perhaps not part of the story:")
        for selector, child in list({selector_for(c): c for c in others}.items())[:10]:
            print(f"    {selector}  {snip(text_of(child), 60) or '(no text)'}")

    print("around it")
    for parent in list(best.parents)[:4]:
        if parent.name not in ("body", "html", "[document]"):
            print(f"  {describe(soup, parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
