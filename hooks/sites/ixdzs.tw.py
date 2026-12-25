"""The chapter list for ixdzs, which the novel page never prints.

The page links the newest chapter alone, at `<novel>/p<number>.html`, and the chapters before it are
numbered from 1 without a gap. A list made by counting needs a loop, and an item list only reads the
rows a page has.

A chapter's own title is on its page, so a row here is named by its number.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

NEWEST = re.compile(r"^(.*/p)(\d+)(\.html)", re.IGNORECASE)


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    links = document.node.select("ul.u-chapter a[href]")
    found = [match for link in links if (match := NEWEST.match(str(link["href"])))]
    if not found:
        raise ValueError(f"no newest chapter on {document.url}")
    newest = max(found, key=lambda match: int(match.group(2)))
    start, last, end = (
        urljoin(str(document.url), newest.group(1)),
        int(newest.group(2)),
        newest.group(3),
    )
    return [{"title": f"第{n}章", "url": f"{start}{n}{end}"} for n in range(1, last + 1)]
