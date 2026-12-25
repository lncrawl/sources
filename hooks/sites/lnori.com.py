"""Chapters of Lnori, which puts a whole volume on one page.

The list of chapters is spread over the volumes, each of which names its own chapters and points at
the section where one starts. The format reads a list from one request and its pages, and has no way
to open every row of one list and read another from it.

A chapter then runs from its own section up to the one the next chapter starts at. Which section that
is depends on the chapter's address, and a selector takes no values.

The library page holds every series, so a search is a match against the titles and authors on it.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup

VOLUMES = ".vol-grid article.card h3 a[href]"
CHAPTERS = "nav#toc-list a[href^='#']"


def toc_volumes(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    return [{"title": link.get_text(" ", strip=True)} for link in document.node.select(VOLUMES)]


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    rows = []
    for number, volume in enumerate(document.node.select(VOLUMES), start=1):
        address = urljoin(str(document.url), str(volume["href"]))
        page = BeautifulSoup(ctx.session.fetch("GET", address).text, "lxml")
        rows += [
            {
                "title": link.get_text(" ", strip=True),
                "url": address + str(link["href"]),
                "volume": number,
            }
            for link in page.select(CHAPTERS)
        ]
    return rows


def search_items(value: Any, document: Any, ctx: Any) -> list[Any]:
    query = parse_qs(urlsplit(str(document.url)).query).get("q", [""])[0]
    words = query.casefold().split()
    return [
        row
        for row in value
        if all(word in f"{row['title']} {row['info']}".casefold() for word in words)
    ]


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    wanted = urldefrag(str(document.url)).fragment
    starts = {str(link["href"])[1:] for link in document.node.select(CHAPTERS)}
    section = document.node.find("section", id=wanted) if wanted else None
    parts = []
    while section is not None and (not parts or section.get("id") not in starts):
        for heading in section.select("h2.chapter-title"):
            heading.decompose()
        # The parser puts the picture inside the first of its sources.
        for wrapper in section.select("picture, picture source"):
            wrapper.unwrap()
        parts.append(section.decode_contents())
        section = section.find_next_sibling("section")
    return "".join(parts)
