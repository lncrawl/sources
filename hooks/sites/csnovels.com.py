"""The chapter list for csnovels.com, which the site states only as numbers.

A book's own answer gives the first and the last chapter number, and the numbers between them that
were never posted, as text: `"594, 595"`, or the word `None`. A chapter is addressed by its number,
and the book page links the first fourteen alone. So the rows are counted out and the missing ones
skipped, which is a loop and an `if`, and the format has neither.

A book marked `paid` serves no chapter without a subscription, the first one included, so it gets
no rows and a reason instead.

A chapter's own title is in its text, so a row here is named by its number.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, str]]:
    book = (document.parsed or {}).get("book")
    if not book:
        raise ValueError(f"no book in the answer of {document.url}")
    if book.get("paid"):
        raise ValueError("the site keeps this book for subscribers, its first chapter included")
    first, last = int(book.get("start_chapter") or 1), int(book.get("end_chapter") or 0)
    missing = {int(number) for number in re.findall(r"\d+", str(book.get("missing_index") or ""))}
    start = urljoin(str(document.url), f"/chapter/{book['slug']}/")
    return [
        {"title": f"Chapter {number}", "url": f"{start}{number}"}
        for number in range(first, last + 1)
        if number not in missing
    ]
