"""The chapter list, the chapter text and the synopsis for RanobeLib.

A novel here can have several translations, and each row of the list names the ones that hold that
chapter. A reader follows one of them, so the list keeps to the translation with the most chapters
and falls back to another where it has a gap. That is a count and a comparison, which no selector
makes.

The text and the synopsis come in one of two shapes: markup, or the site editor's own tree of nodes,
in which a paragraph can stand at any depth.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from html import escape
from typing import Any
from urllib.parse import urlencode


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    chapters = json.loads(document.text)["data"]
    seen = Counter(branch.get("branch_id") for row in chapters for branch in _open(row))
    api = str(document.url).split("?")[0].rstrip("/").removesuffix("/chapters")

    rows = []
    for row in chapters:
        branches = [branch.get("branch_id") for branch in _open(row)]
        if not branches:
            continue
        where = {"volume": row["volume"], "number": row["number"]}
        best = max(branches, key=lambda branch: seen[branch])
        if best is not None:
            where["branch_id"] = best
        name = str(row.get("name") or "").strip()
        rows.append(
            {
                "title": f"Глава {row['number']}" + (f". {name}" if name else ""),
                "url": f"{api}/chapter?{urlencode(where)}",
            }
        )
    return rows


def novel_synopsis(value: Any, document: Any, ctx: Any) -> str:
    return _markup(json.loads(document.text)["data"].get("summary"))


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    return _markup(json.loads(document.text)["data"].get("content"))


def _markup(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "".join(f"<p>{text}</p>" for text in _paragraphs(content) if text.strip())


def _open(row: Any) -> list[Any]:
    """The translations of a row that a visitor may read. One under review answers with nothing."""
    return [branch for branch in row.get("branches") or [] if "moderation" not in branch]


def _paragraphs(node: Any) -> Iterator[str]:
    if isinstance(node, list):
        for child in node:
            yield from _paragraphs(child)
    elif isinstance(node, dict):
        if node.get("type") == "paragraph":
            yield "".join(
                escape(str(child.get("text") or "")) for child in node.get("content") or []
            )
        else:
            yield from _paragraphs(node.get("content"))
