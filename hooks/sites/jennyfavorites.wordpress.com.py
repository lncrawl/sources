"""The chapters of one novel on Jenny's Favorites, a blog that sorts its posts by nothing but the title.

Every post is in the same category and none has a tag. Most titles start with the initials of their
novel. The others are told apart by how they write the number: `Ch. 114 ...` is ROTFK, and
`Chapter 12: ...` is TMLVF. Read this way the numbers of all three novels run without a gap, but for two
chapters the blog never had. A pattern in a definition cannot depend on the novel that is asked for.
"""

from __future__ import annotations

import json
import re
from html import unescape
from typing import Any

POSTS = (
    "https://public-api.wordpress.com/wp/v2/sites/jennyfavorites.wordpress.com/posts"
    "?per_page=100&orderby=date&order=asc&_fields=link,title&page={page}"
)
STYLES = {
    "DMF": re.compile(r"DMF\b", re.IGNORECASE),
    "ROTFK": re.compile(r"ROTFK\b|Ch\. *\d", re.IGNORECASE),
    "TMLVF": re.compile(r"TMLVF\b|Chapter \d+:", re.IGNORECASE),
}


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    novel = str(ctx.vars["slug"]).upper()
    if novel not in STYLES:
        raise ValueError(f"no novel {novel!r} on this blog, only {', '.join(STYLES)}")
    rows: list[dict[str, Any]] = []
    page = last = 1
    while page <= last:
        answer = ctx.session.fetch("GET", POSTS.format(page=page))
        last = int(answer.headers["x-wp-totalpages"])
        for post in json.loads(answer.text):
            title = " ".join(unescape(post["title"]["rendered"]).split())
            if STYLES[novel].match(title):
                rows.append({"title": title, "url": post["link"]})
        page += 1
    return rows
