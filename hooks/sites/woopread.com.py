"""The chapter list for woopread.com, which prints one group of a hundred and keeps the rest in script.

The page renders the newest group and builds the others when a reader opens them, with no address or
request of their own to ask for. Every row is already in the page's React payload, but as JSON escaped
inside a JavaScript string, which `json` cannot reach.
"""

from __future__ import annotations

import json
import re
from typing import Any

#: One pushed piece of the payload. A row can straddle two, so they are joined before reading.
PIECE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', re.S)
ROWS = re.compile(r'"chapters":(?=\[\{"id":)')


def toc_items(value: Any, document: Any, ctx: Any) -> list:
    payload = "".join(json.loads(piece) for piece in PIECE.findall(document.text))
    found = ROWS.search(payload)
    if not found:
        raise ValueError("the page carries no chapter list")
    rows, _ = json.JSONDecoder().raw_decode(payload[found.end() :])
    novel = document.url.split("?")[0].rstrip("/")
    rows.sort(key=lambda row: row["number"])
    return [{"title": row["title"], "url": f"{novel}/{row['slug']}"} for row in rows]
