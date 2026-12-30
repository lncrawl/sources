"""The chapter list of a work on Wikisource, or the work itself where it is all on one page.

YAML can pick the links below a work, but not say "only when there are none, the page is the
chapter". A second row for the page itself would also be added to every work that has chapters. It
cannot leave out a link that comes twice either: the header of a work links its first chapter as
"next", so that chapter was listed two times.

A page without chapters is often no work at all, but a list of its editions or of works with the
same name. Such a page has links and no text of its own, which is what tells the two apart.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

HEADER = ".ws-header, #headerContainer, .headertemplate"

#: Pages below a work that repeat all of its chapters on one page.
WHOLE_TEXT = ("/Весь_текст", "/Texte_entier", "/Whole_text")

#: What stands on a page beside the text of the work.
NOT_TEXT = f"{HEADER}, .ws-noexport, .noprint, .licenseContainer, style, script, table, ul, ol"

#: Fewer characters than this are a note on a list of editions. Those seen have up to 200.
SHORTEST_TEXT = 500


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, str]]:
    page = document.node
    content = page.select_one("#mw-content-text")
    canonical = page.select_one("link[rel='canonical']")
    if content is None or canonical is None:
        raise ValueError("this is not a page of Wikisource")

    work = _path(canonical["href"])
    in_header = {id(link) for link in content.select(f":is({HEADER}) a")}

    rows: dict[str, dict[str, str]] = {}
    # The header comes first and may hold the only link to an introduction, so it gives a chapter
    # its place. The list below it has the better title, and replaces the header's once.
    to_name: set[str] = set()
    for link in content.select("a[href*='/wiki/']"):
        address = urlsplit(link["href"])
        path = _path(link["href"])
        if address.query or address.fragment or path.endswith(WHOLE_TEXT):
            continue
        if not path.startswith(f"{work}/"):
            continue
        title = " ".join(link.get_text().split())
        if path not in rows:
            rows[path] = {"title": title, "url": urljoin(document.url, link["href"])}
            if not title or id(link) in in_header:
                to_name.add(path)
        elif path in to_name and title and id(link) not in in_header:
            rows[path]["title"] = title
            to_name.discard(path)
    if rows:
        return list(rows.values())

    if not _has_text(page, content):
        raise ValueError(
            "this page has no text of its own, only links. Open the edition or the work you want"
            " to read, and use its address"
        )
    heading = page.select_one("#firstHeading")
    title = " ".join(heading.get_text().split()) if heading else ""
    return [{"title": title, "url": urljoin(document.url, canonical["href"])}]


def _path(address: str) -> str:
    return unquote(urlsplit(address).path)


def _has_text(page: Any, content: Any) -> bool:
    # Pages of authors, portals and scans are in namespaces of their own.
    if page.select_one("body.ns-0") is None:
        return False
    if content.select_one(".prp-pages-output"):
        return True  # taken from a scanned book
    beside = {id(part) for part in content.select(NOT_TEXT)}
    length = 0
    for text in content.strings:
        if not any(id(parent) in beside for parent in text.parents):
            length += len(text.strip())
    return length >= SHORTEST_TEXT
