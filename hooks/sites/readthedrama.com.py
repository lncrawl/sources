"""The chapter text of readthedrama.com, which the page carries scrambled.

The server sends the text as one base64 string inside the page's script payload, as the
`encodedContent` of the reader. The reader's own script undoes it in three steps: every byte is
XORed with a xorshift32 stream, the result is inflated with zlib, and the paragraphs are split on
blank lines. The stream starts from an FNV-1a hash of a fixed word, the novel's slug and the chapter's
number, so each chapter has its own. A hash, a bit generator and an inflate are arithmetic the format
has none of, and the alternative is a browser for every chapter.

The payload arrives as pieces of one stream, each a JSON string passed to `self.__next_f.push`, and
a long text is written there as `<id>:T<length>,<text>` with the length in hexadecimal bytes. The
scrambled chapter is the longest such text.
"""

from __future__ import annotations

import base64
import binascii
import html
import json
import re
import zlib
from typing import Any

# The reader's script falls back to this when its build names no other.
WORD = "rtd-ch-9f3a71c4d8e25b06"
PIECE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', re.DOTALL)
ROW = re.compile(rb"(?:^|(?<=[\n\]}\"]))[0-9a-f]+:T([0-9a-f]+),")
ADDRESS = re.compile(r"/novels/([^/?#]+)/chapters/([^/?#]+)")
SPACES = re.compile("[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000\ufeff]")


def _unscramble(data: bytes, slug: str, number: str) -> bytes:
    state = 0x811C9DC5
    for letter in f"{WORD}:{slug}:{number}":
        state = ((state ^ ord(letter)) * 0x1000193) & 0xFFFFFFFF
    state = state or 0x9E3779B9
    out = bytearray(len(data))
    for index, byte in enumerate(data):
        state ^= (state << 13) & 0xFFFFFFFF
        state ^= state >> 17
        state ^= (state << 5) & 0xFFFFFFFF
        out[index] = byte ^ (state & 0xFF)
    return bytes(out)


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    address = ADDRESS.search(document.url)
    if not address:
        return ""
    stream = "".join(json.loads(piece) for piece in PIECE.findall(document.text)).encode()
    texts = [stream[row.end() : row.end() + int(row.group(1), 16)] for row in ROW.finditer(stream)]
    for text in sorted(texts, key=len, reverse=True):
        try:
            plain = zlib.decompress(_unscramble(base64.b64decode(text), *address.groups()))
        except (binascii.Error, ValueError, zlib.error):
            continue
        parts = SPACES.sub(" ", plain.decode(errors="ignore")).split("\n\n")
        return "".join(
            f"<p>{html.escape(part.strip(), quote=False)}</p>" for part in parts if part.strip()
        )
    return ""
