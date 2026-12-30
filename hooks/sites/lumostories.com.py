"""The chapters of a Lumo Stories book that a visitor may open, and the two requests each one takes.

The site's API lists every chapter of a book, the paid and the scheduled ones too, and marks none
of them. Which ones open without an account follows from the book's `paywall` and the chapter's
number, which takes arithmetic and an `if`. That is the `toc.items` point. The rule here is what
the API answered on 2026-12-30, on one to three books of each kind:

- A chapter dated in the future is refused, whatever the book.
- The first three chapters of every book open.
- `free` and `preview`: every released chapter opens.
- `premium` and `wtu`, which is wait to unlock: the first `first_n_chapters` open.
- `freemium`: all but the last `last_n_chapters` open.
- `pwyw`, which is pay what you want: only the first three open.

A chapter left out is one the site sells or keeps for its members, and nothing here signs in or
pays. A chapter that is listed and refused all the same fails with the site's own 401.

The chapters of the older books are EPUB files in place of pages of text. They are left out too.

A chapter's text is at no address a list can name. The API answers with a signed address that
lasts a few minutes, and the text is there. Only that answer knows the address, which is the
`chapter.request` point.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sourcelib.core.document import Document

SITE = "https://lumostories.com"

#: Every book opens its first three chapters, whatever its paywall says.
ALWAYS_OPEN = 3


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    book = json.loads(document.text)
    chapters = sorted(book.get("chapters") or [], key=lambda chapter: chapter["number"])
    paywall = book.get("paywall") or {}
    # A recording of a book with scheduled chapters stops matching once their day comes.
    now = datetime.now(UTC)
    in_parts = len({chapter.get("part") for chapter in chapters}) > 1

    rows: list[dict[str, Any]] = []
    readable = 0
    for chapter in chapters:
        if (chapter.get("content_blob") or {}).get("mime_type") != "text/html":
            continue
        readable += 1
        if not _released(chapter, now) or not _open(paywall, chapter["number"], len(chapters)):
            continue
        row: dict[str, Any] = {
            "title": chapter.get("title") or "",
            "url": f"{SITE}/en/story/{book['id']}/read/{chapter['id']}/",
            "chapter_id": str(chapter["id"]),
        }
        if in_parts:
            row["volume"] = chapter["part"]
        rows.append(row)

    if chapters and not readable:
        raise ValueError("the chapters of this book are EPUB files, which this source cannot read")
    if readable and not rows:
        raise ValueError("no chapter of this book opens without an account on the site")
    return rows


def chapter_request(target: Any, ctx: Any) -> Document:
    answer = ctx.session.fetch("GET", str(target))
    address = json.loads(answer.text)
    if not isinstance(address, str) or not address.startswith("https://"):
        raise ValueError("the site gave no address for the text of this chapter")
    # The text is served with no charset, and is UTF-8.
    page = ctx.session.fetch("GET", address, encoding="utf-8")
    return Document.from_html(page.text, url=str(target), headers=page.headers)


def _released(chapter: dict[str, Any], now: datetime) -> bool:
    date = chapter.get("release_date")
    if not date:
        return False
    moment = datetime.fromisoformat(date)
    if moment.tzinfo is None:  # the API writes UTC and leaves the zone out
        moment = moment.replace(tzinfo=UTC)
    return moment <= now


def _open(paywall: dict[str, Any], number: int, total: int) -> bool:
    if number <= ALWAYS_OPEN:
        return True
    strategy = paywall.get("strategy")
    if strategy in ("premium", "wtu"):
        return number <= (paywall.get("first_n_chapters") or 0)
    if strategy == "freemium":
        return number <= total - (paywall.get("last_n_chapters") or 0)
    # A kind not seen yet is listed, and the site answers for itself.
    return strategy != "pwyw"
