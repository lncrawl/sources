"""The novel details for WNTL, which has no address for one novel.

`/api/novels` answers with every novel on the site, and the page's own script picks out the one whose
`id` is in the address. That is a comparison against a var, and a `json` path takes literals only.
"""

from __future__ import annotations

import json
from typing import Any


def _novel(document: Any, ctx: Any) -> dict[str, Any]:
    slug = ctx.vars["slug"]
    for novel in json.loads(document.text)["novels"]:
        if novel["id"] == slug:
            return novel
    raise ValueError(f"no novel called {slug}")


def novel_title(value: Any, document: Any, ctx: Any) -> str:
    return _novel(document, ctx)["title"]


def novel_cover(value: Any, document: Any, ctx: Any) -> str:
    cover = _novel(document, ctx).get("cover") or ""
    return f"https://wntl.net{cover}" if cover.startswith("/") else cover


def novel_authors(value: Any, document: Any, ctx: Any) -> list[str]:
    author = _novel(document, ctx).get("author") or ""
    return [author.replace("\xa0", " ")] if author else []


def novel_tags(value: Any, document: Any, ctx: Any) -> list[str]:
    return _novel(document, ctx).get("genre") or []


def novel_synopsis(value: Any, document: Any, ctx: Any) -> str:
    lines = (_novel(document, ctx).get("description") or "").splitlines()
    return "".join(f"<p>{line}</p>" for line in lines if line.strip())
