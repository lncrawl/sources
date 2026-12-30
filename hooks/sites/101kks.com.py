"""101kks.com's chapter list, the chapters it paints or does not have, and its hidden authors.

The site gives some rows of its chapter list the address of another chapter, and puts some out of
order. A row has its number, which sorts them, and a wrong address is always one that two rows
share. The links between the chapters are right, so `toc.items` asks the page next to such a row.
YAML can sort the rows and drop one that comes twice, but it cannot look up the lost address.

A copy of a chapter may have one of its lines painted on a canvas, and no text of it. The copy
stays in the site's cache for an hour, and an address with a query gets another one, where the line
is most often plain text. So `chapter.request` asks again when a line is painted, and the chapter
fails when every copy has one, instead of being saved without the line. It also fails when the site
has only a notice in the place of the text.

The page of a novel calls most authors anonymous, and the script of a chapter names them. That is
`novel.authors`, since a var cannot make a request to an address that another var holds.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from sourcelib.core.document import Document

#: Copies of a chapter to ask for. About one in five has a painted line.
COPIES = 6

#: "When the text is updated, please reload the page", all that some chapters have after their name.
NOTICE = "內容更新後，請重新刷新頁面"

ANONYMOUS = "佚名"


def novel_authors(value: Any, document: Any, ctx: Any) -> Any:
    newest = document.node.select_one("meta[property='og:novel:latest_chapter_url']")
    if value or newest is None:
        return value
    try:
        page = _get(ctx, newest["content"])
    except Exception:
        # The newest chapter may be gone, and a novel can do without its author.
        return value
    found = re.search(r"\bauthor: '([^']+)'", page.text)
    return [found[1]] if found and found[1] != ANONYMOUS else value


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, str]]:
    rows = []
    for item in document.node.select("li[data-num]"):
        link = item.select_one("a[href*='/txt/']")
        if link is not None:
            title = link.get_text(strip=True)
            rows.append((int(item["data-num"]), {"title": title, "url": link["href"].strip()}))
    chapters = [chapter for _, chapter in sorted(rows, key=lambda row: row[0])]
    _repair(chapters, ctx)
    return chapters


def chapter_request(target: Any, ctx: Any) -> Document:
    for copy in range(COPIES):
        page = _get(ctx, f"{target}?copy={copy}" if copy else target)
        body = page.node.select_one("#txtcontent")
        if body is None:
            return page
        text = body.get_text(strip=True)
        if NOTICE in text and len(text) < 300:
            raise ValueError("the site does not have the text of this chapter")
        if body.select_one("[data-c]") is None:
            return page
    raise ValueError(f"the site painted a line of this chapter in each of {COPIES} copies")


def _repair(chapters: list[dict[str, str]], ctx: Any) -> None:
    """Give each row that shares its address the one that the chapter beside it links to."""
    shared = [url for url, rows in Counter(row["url"] for row in chapters).items() if rows > 1]
    unsure = [row["url"] in shared for row in chapters]
    if not any(unsure):
        return
    if all(unsure):
        raise ValueError("every address in the chapter list belongs to two chapters")
    # The rows before the first certain one are settled from it backwards, the others forwards.
    first = unsure.index(False)
    for index in reversed(range(first)):
        chapters[index]["url"] = _beside(chapters[index + 1]["url"], "preview_page", ctx)
    for index in range(first + 1, len(chapters)):
        if unsure[index]:
            chapters[index]["url"] = _beside(chapters[index - 1]["url"], "next_page", ctx)
    if len({row["url"] for row in chapters}) < len(chapters):
        raise ValueError("two chapters still have the same address, so the list is not right")


def _beside(url: str, name: str, ctx: Any) -> str:
    """The address that the script of the chapter at *url* has for the one before or after it."""
    found = re.search(rf"{name}: *[\"']([^\"']*/txt/[^\"']+)", _get(ctx, url).text)
    if found is None:
        raise ValueError(f"no {name} in {url}")
    return found[1]


def _get(ctx: Any, url: str) -> Document:
    response = ctx.session.fetch("GET", url)
    return Document.from_html(response.text, url=response.url, headers=response.headers)
