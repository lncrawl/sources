"""The chapter list for teanovel.com, which the site never publishes as a list.

A chapter is addressed by its number, `/novel/<slug>/<number>`, and the page states only the newest
one: its payload carries a `chapters` array of exactly one row. The rest of the list opens in a dialog
that a plain request does not see. So the rows are counted out from one to that number, which is
arithmetic, and the format has none.

The payload is JSON inside a JavaScript string, hence the escaped quotes in the pattern. Related novels
carry a `chapters` array too, but theirs opens with a date rather than an id.
"""

from __future__ import annotations

import re
from typing import Any

LATEST = re.compile(r'\\"chapters\\":\[\{\\"id\\":\d+,\\"order\\":(\d+)')


def toc_items(value: Any, document: Any, ctx: Any) -> list:
    found = LATEST.search(document.text)
    if not found:
        raise ValueError("the novel page states no newest chapter")
    novel = document.url.split("?")[0].rstrip("/")
    return [
        {"title": f"Chapter {number}", "url": f"{novel}/{number}"}
        for number in range(1, int(found.group(1)) + 1)
    ]
