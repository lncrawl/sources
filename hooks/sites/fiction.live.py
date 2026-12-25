"""The chapters of a Fiction.live story, which are stretches of time.

A story names the moments its chapters start at, and a chapter is every post from its own moment up to
the next one. The format can read a value from a row, and has no way to read one from the row after it.
"""

from __future__ import annotations

import json
from typing import Any

# The site asks for this moment when it wants everything up to now.
END_OF_TIME = 9999999999999998
# An author's notes and character sheets are marked too, and are no part of the story's order.
ASIDE = "#special"


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    story = json.loads(document.text)
    marks = [mark for mark in story.get("bm") or [] if not mark["title"].startswith(ASIDE)]
    marks.sort(key=lambda mark: mark["ct"])
    if not marks:
        marks = [{"title": story["t"], "ct": story["ct"], "id": story["_id"]}]
    ends = [mark["ct"] - 1 for mark in marks[1:]] + [END_OF_TIME]
    address = f"https://fiction.live/stories/story/{story['_id']}"
    return [
        {
            "title": mark["title"],
            "url": f"{address}/chapter/{mark['id']}",
            "start": str(mark["ct"]),
            "end": str(end),
        }
        for mark, end in zip(marks, ends, strict=True)
    ]
