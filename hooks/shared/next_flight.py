"""The chapter text of a Next.js site that sends it only inside its script payload.

The page ships its data as pieces of one long stream, each piece a JSON string passed to
`self.__next_f.push`. A long text is written there as `<id>:T<length>,<text>`, with the length in
hexadecimal and counted in bytes, and it can be cut anywhere by the edge of a piece. Putting the
stream back together and counting bytes is more than a selector or a pattern can say.

The chapter is the longest such text that holds markup. The others are the synopsis and notices.
"""

from __future__ import annotations

import json
import re
from typing import Any

PIECE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', re.DOTALL)
ROW = re.compile(rb"(?:^|(?<=[\n\]}\"]))[0-9a-f]+:T([0-9a-f]+),")
BREAKS = re.compile(r"(?:<br\s*/?>\s*)+", re.IGNORECASE)
MARKUP = re.compile(rb"<(?:p|br|span|div)\b", re.IGNORECASE)


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    stream = "".join(json.loads(piece) for piece in PIECE.findall(document.text)).encode()
    texts = []
    for row in ROW.finditer(stream):
        text = stream[row.end() : row.end() + int(row.group(1), 16)]
        if MARKUP.search(text):
            texts.append(text)
    if not texts:
        return ""
    text = max(texts, key=len).decode(errors="ignore")
    if "<p" in text:
        return text
    return "".join(f"<p>{line}</p>" for line in BREAKS.split(text) if line.strip())
