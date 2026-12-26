"""The chapter list for Royal Road, where a chapter names its volume by an id.

Each row of the table carries the id of its volume, and the titles are in a list the page assigns in a
script. The format can read both, but it counts volumes from 1 and has no way to look an id up in
another list.

Authors leave chapters out of every volume. Between two others it is mostly a notice, so it goes with
the chapter before it, as the format does with headings. After the last volume it is a chapter not
filed yet, so those get a volume without a title. A novel with no volumes gets no numbers from here,
and is grouped by `chapters_per_volume`.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

# Each row links the chapter twice, once by title and once by its release date.
CHAPTERS = "table#chapters tbody tr td:first-child a[href]"
VOLUMES = re.compile(r"window\.volumes\s*=\s*")


def toc_volumes(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    return [{"title": volume.get("title") or ""} for volume in _volumes(document)]


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    links = document.node.select(CHAPTERS)
    rows = [
        {
            "title": " ".join(link.get_text().split()),
            "url": urljoin(str(document.url), str(link["href"])),
        }
        for link in links
    ]

    volumes = _volumes(document)
    if not volumes:
        return rows

    numbers = {str(volume["id"]): number for number, volume in enumerate(volumes, start=1)}
    filed = [numbers.get(_volume_id(link)) for link in links]
    last = max(index for index, number in enumerate(filed) if number)
    current = next(number for number in filed if number)
    for index, row in enumerate(rows):
        current = len(volumes) + 1 if index > last else filed[index] or current
        row["volume"] = current
    return rows


def _volumes(document: Any) -> list[dict[str, Any]]:
    """The volumes that have a chapter, in the site's order."""
    found = VOLUMES.search(document.text)
    if not found:
        return []
    volumes, _ = json.JSONDecoder().raw_decode(document.text, found.end())
    used = {_volume_id(link) for link in document.node.select(CHAPTERS)}
    return [volume for volume in volumes or [] if str(volume["id"]) in used]


def _volume_id(link: Any) -> str:
    return str(link.find_parent("tr").get("data-volume-id") or "")
