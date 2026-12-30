"""The chapters of a KJNovels novel that anyone can read.

A chapter page carries the whole list in its React payload, but as JSON inside a JSON string, and YAML
reads JSON only once.

The list also calls every chapter free. Only a chapter's own page says that it is for patrons, so the
newest ones are opened until one is free. A free notice such as 5.1 can stand above locked chapters,
so only a chapter with a whole number ends the search.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

from hooks.shared.next_flight import PIECE

ROWS = re.compile(r'"allChapters":(?=\[)')
FREE = re.compile(r'"isAccessibleForFree":\s*(true|false)')

#: The site locks about ten.
MOST_OPENED = 40


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    stream = "".join(json.loads(piece) for piece in PIECE.findall(document.text))
    found = ROWS.search(stream)
    if not found:
        raise ValueError("the chapter page carries no chapter list")
    chapters, _ = json.JSONDecoder().raw_decode(stream, found.end())
    rows = [
        {"title": full_title(chapter), "url": urljoin(document.url, chapter["slug"])}
        for chapter in chapters
    ]

    locked = set()
    newest = list(zip(chapters, rows, strict=True))[-MOST_OPENED:]
    for chapter, row in reversed(newest):
        if not is_free(row["url"], ctx):
            locked.add(row["url"])
        elif chapter["number"] % 1 == 0:
            break
    else:
        if len(rows) > MOST_OPENED:
            raise ValueError(f"none of the newest {MOST_OPENED} chapters is a free one")
    return [row for row in rows if row["url"] not in locked]


def full_title(chapter: dict[str, Any]) -> str:
    label = f"Chapter {chapter['number']}"
    title = (chapter["title"] or "").strip()
    return f"{label}: {title}" if title and title != label else label


def is_free(url: str, ctx: Any) -> bool:
    # An error page has no mark, and must not pass for a free chapter.
    marks = FREE.findall(ctx.session.fetch("GET", url).text)
    if not marks:
        raise ValueError(f"{url} does not say whether it is free")
    return "false" not in marks
