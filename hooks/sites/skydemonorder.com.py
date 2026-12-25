"""The chapter list for Sky Demon Order, which arrives through a Livewire update.

The novel page holds an empty component and a signed snapshot of it. The browser sends the snapshot
back with the page's token and gets the list as an attribute of a fragment of markup, inside a JSON
answer, written as a string for JavaScript. The address of that request is named in the page too. No
single request can be declared from it, and nothing in the format unwraps three layers of quoting.

The answer names free and paid chapters apart. The free ones are read.
"""

from __future__ import annotations

import json
import re
from html import unescape
from typing import Any
from urllib.parse import urljoin

ENDPOINT = re.compile(r"(livewire-[0-9a-f]+)")
FREE = re.compile(r"freeChapters:\s*JSON\.parse\('(.*?)(?<!\\)'\)", re.DOTALL)
SLUG = re.compile(r"projectSlug:\s*'([^']+)'")


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    page = document.node
    token = page.select_one('meta[name="csrf-token"]')
    script = page.select_one('script[src*="livewire"]')
    holder = page.find(attrs={"wire:name": "project.chapter-list"})
    endpoint = ENDPOINT.search(str(script.get("src"))) if script else None
    if not (token and endpoint and holder):
        raise ValueError("the novel page has no chapter list component")

    component = {"snapshot": holder.get("wire:snapshot"), "updates": {}, "calls": []}
    answer = ctx.session.fetch(
        "POST",
        urljoin(str(document.url), f"/{endpoint.group(1)}/update"),
        headers={"X-CSRF-TOKEN": str(token.get("content")), "X-Livewire": ""},
        json={"components": [component]},
    )
    markup = unescape(json.loads(answer.text)["components"][0]["effects"]["html"])

    free, slug = FREE.search(markup), SLUG.search(markup)
    if free is None or slug is None:
        raise ValueError("the chapter list answered without its free chapters")
    # A string written for JavaScript holds the same escapes as one of JSON, but for the quote.
    text = json.loads('"' + free.group(1).replace("\\'", "'").replace('"', '\\"') + '"')
    rows = [
        {
            "title": item["title"],
            "url": urljoin(str(document.url), f"/projects/{slug.group(1)}/{item['slug']}"),
        }
        for item in json.loads(text)
    ]
    # Newest first.
    rows.reverse()
    return rows
