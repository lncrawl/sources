"""The chapter text of dreame.com, which its API sends encoded.

The reader asks `wap-api.dreame.com/novel/getChapter` for a chapter and gets the text in `content`
as base64 of UTF-8. A free chapter is plain text with a blank line between paragraphs. The format
has no step that decodes base64, and the alternative is a browser for every chapter.

The spec reads the field and this turns it into paragraphs. A hook's answer is final, so the
paragraphs are made here rather than by a step after it.
"""

from __future__ import annotations

import base64
import binascii
import html
from typing import Any


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        text = base64.b64decode(value.strip()).decode("utf-8", errors="ignore")
    except (binascii.Error, ValueError):
        return ""
    lines = (line.strip() for line in text.replace("\r", "\n").split("\n"))
    return "".join(f"<p>{html.escape(line, quote=False)}</p>" for line in lines if line)
