"""The chapter list, which novelping.com keeps inside a `<template>` tag for a script to use.

A selector looks inside one on some versions of the CSS library and not on others, so the rows are
found by name.
"""

from __future__ import annotations

from typing import Any


def toc_items(value: Any, document: Any, ctx: Any) -> list:
    rows = []
    for row in document.node.find_all("li", attrs={"data-chapter-item": True}):
        link = row.find("a", href=True)
        # A chapter with a price badge opens on a preview.
        if link and not row.find(class_="chapter-tier-badge"):
            rows.append({"title": " ".join(link.get("title", "").split()), "url": link["href"]})
    return rows
