"""The chapter list for Sky Demon Order, which arrives through Livewire updates.

The novel page holds an empty component and a signed snapshot of it. The browser sends the snapshot
back with the page's token and gets the first twenty rows as markup inside a JSON answer, with a new
snapshot that the next request has to carry. The address of that request is named in the page too. No
single request can be declared from it, and the format has no way to hand one answer to the next.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

ENDPOINT = re.compile(r"(livewire-[0-9a-f]+)")
MOST_PAGES = 500


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    page = document.node
    token = page.select_one('meta[name="csrf-token"]')
    script = page.select_one('script[src*="livewire"]')
    holder = page.find(attrs={"wire:name": "project.chapter-list"})
    endpoint = ENDPOINT.search(str(script.get("src"))) if script else None
    if not (token and endpoint and holder):
        raise ValueError("the novel page has no chapter list component")

    address = urljoin(str(document.url), f"/{endpoint.group(1)}/update")
    headers = {"X-CSRF-TOKEN": str(token.get("content")), "X-Livewire": ""}
    snapshot, calls = holder.get("wire:snapshot"), []
    rows: list[dict[str, Any]] = []
    for _ in range(MOST_PAGES):
        component = {"snapshot": snapshot, "updates": {}, "calls": calls}
        answer = ctx.session.fetch(
            "POST", address, headers=headers, json={"components": [component]}
        )
        answered = json.loads(answer.text)["components"][0]
        markup = BeautifulSoup(answered["effects"]["html"], "lxml")
        found = markup.select('a[data-test="chapter-row"][href]')
        rows += [
            {
                "title": row.select_one("span").get_text(" ", strip=True),
                "url": urljoin(str(document.url), str(row["href"])),
            }
            for row in found
        ]
        if not found or markup.select_one('a[aria-label="Next page"]') is None:
            return rows
        snapshot = answered["snapshot"]
        calls = [{"path": "", "method": "nextPage", "params": []}]
    raise ValueError("the chapter list never ended")
