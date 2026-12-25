"""The free chapters of a Genesis Studio novel.

The page lists every chapter as a plain link and says nowhere in its markup which of them have to be
bought. That is only in the data the page's scripts read, which arrives as pieces of one stream, each
piece a JSON string. The pieces have to be joined before the list in them can be read.
"""

from __future__ import annotations

import json
from typing import Any

from hooks.shared.next_flight import PIECE

MARK = '"initialChapters":'


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    stream = "".join(json.loads(piece) for piece in PIECE.findall(document.text))
    start = stream.find(MARK)
    if start < 0:
        raise ValueError("the novel page has no chapter list in its data")
    chapters, _ = json.JSONDecoder().raw_decode(stream, start + len(MARK))
    novel = str(document.url).split("?")[0].split("#")[0].rstrip("/")
    return [
        {
            "title": chapter["chapter_title"],
            "url": f"{novel}/chapter-{chapter['chapter_number']}",
        }
        for chapter in chapters
        if chapter["isUnlocked"]
    ]
