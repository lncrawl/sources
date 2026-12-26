"""The chapter text of sakuranovel.id, which the page carries encoded.

The reader is served empty. The text is in its `data-content` attribute as base64 of the UTF-8
markup, and a script on the page decodes it into the element once the document has loaded. The
REST route for the post answers with an empty `content`, so the attribute is the only place the
text is. The format has no step that decodes base64, and the alternative is a browser for every
chapter.

The spec reads the attribute and this turns it into the markup the reader would have shown. Every
chapter ends with the site's name between dashes as a paragraph of its own, and since a hook's
answer is final, no step of the spec can remove it afterwards. It goes here.
"""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any

DASH = r"(?:&#821[12];|&[mn]dash;|[-\u2013\u2014\s])"
WATERMARK = re.compile(rf"<p>{DASH}*sakuranovel\.id{DASH}*</p>", re.IGNORECASE)


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        markup = base64.b64decode(value.strip()).decode("utf-8", errors="ignore")
    except (binascii.Error, ValueError):
        return ""
    return WATERMARK.sub("", markup).strip()
