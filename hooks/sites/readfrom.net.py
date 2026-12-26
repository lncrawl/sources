"""The pages of a book on Read From Net, as its chapters.

A book is one text cut into numbered pages, and the page says how many there are in a line of plain
numbers, "1 2 3 ... 33", that a script turns into links when a reader opens it. Only the next and
the previous page are linked in the markup. The format reads a row from an element, and has no way
to count from one to a number it read.

The alternative was to follow the "next" link through every page to list them, which reads the
whole book once for its list and once more for its text.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

PAGES = ".splitnewsnavigation2 .coll-hidden"


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    numbers = [
        int(number)
        for line in document.node.select(PAGES)
        for number in re.findall(r"\d+", line.get_text(" "))
    ]
    # A book short enough for one page has no line of numbers at all.
    last = max(numbers, default=1)
    book = urljoin(str(document.url), f"/{ctx.vars['author']}/")
    return [
        {"title": f"Page {page}", "url": f"{book}page,{page},{ctx.vars['book']}.html"}
        for page in range(1, last + 1)
    ]


def novel_synopsis(value: Any, document: Any, ctx: Any) -> str:
    # A book's page has no description of the book. Its metadata has the opening lines of the
    # text under that name, which is what a spec without the field would be given.
    return ""
