"""The chapters of euricette.com that are out and not in the site's own list yet.

The list is a page that the translator edits by hand, and it falls behind: one novel's ended at
chapter 666 when 719 was out. The chapters are numbered without a gap, so the ones after the last
are asked for by the names their addresses would have. That takes arithmetic, and YAML can neither
do it nor join two lists. The hook only adds links to the page. The spec reads the list from it.

WordPress is asked for pages alone, because the site publishes new chapters as pages. Some older
ones are posts, and those are all in the list.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from sourcelib.core.document import Document

#: The name of a chapter's page and its number, from its address.
CHAPTER = re.compile(r"euricette\.com/([\w-]+-chapter-)(\d+)/?$")
#: The most rows that WordPress gives at once.
BATCH = 100


def toc_request(target: Any, ctx: Any) -> Document:
    page = ctx.session.fetch("GET", str(target))
    soup = BeautifulSoup(page.text, "lxml")
    box = soup.select_one(".entry-content")
    links = box.select("a[href]") if box else []
    numbered = [found for link in links if (found := CHAPTER.search(str(link["href"])))]
    if numbered:
        newest = max(numbered, key=lambda found: int(found[2]))
        for number, url in _after(ctx, page.url, newest[1], int(newest[2])):
            link = soup.new_tag("a", href=url)
            link.string = f"Chapter {number}"
            box.append(link)
    return Document(url=page.url, node=soup, text=str(soup), headers=page.headers)


def _after(ctx: Any, base: str, name: str, last: int) -> list[tuple[int, str]]:
    """The chapters after *last*, in order, until a batch of numbers has none."""
    found: list[tuple[int, str]] = []
    while True:
        names = ",".join(f"{name}{last + step}" for step in range(1, BATCH + 1))
        api = f"/wp-json/wp/v2/pages?slug={names}&per_page={BATCH}&_fields=slug,link"
        rows = json.loads(ctx.session.fetch("GET", urljoin(base, api)).text)
        if not rows:
            return found
        found += sorted((int(row["slug"].rpartition("-")[2]), row["link"]) for row in rows)
        last += BATCH
