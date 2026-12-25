"""The chapters of a Fictionzone novel, from the data its page was built with.

The page is a Nuxt one. Its data is one flat list, in which every value inside an object is the position
of the real value in that same list. The format reads JSON by a path, and has no way to follow such a
position.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

DATA = re.compile(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, str]]:
    data = json.loads(DATA.search(document.text)[1])
    listed = next(entry for entry in data if isinstance(entry, dict) and "chapters" in entry)
    rows = []
    for position in data[listed["chapters"]]:
        chapter = {name: data[at] for name, at in data[position].items()}
        # The others have to be bought.
        if chapter["status"] == "unlocked":
            address = f"/novel/{ctx.vars['slug']}/{chapter['chapter_id']}"
            rows.append({"title": chapter["title"], "url": urljoin(str(document.url), address)})
    return rows
