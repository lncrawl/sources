"""The chapter list for Wuxiaworld, which only its gRPC service gives out.

The novel and chapter pages are served whole, but the list on the novel page is empty until the
browser asks `api2.wuxiaworld.com` for it. That call is gRPC-Web: the request and the answer are
protocol buffers behind a five-byte frame, neither markup nor JSON, so no declared request can send
one or read the other.

Only the few message fields used here are named, by the numbers the site's own client uses. A field
this file does not know is skipped, so an addition on the site's side changes nothing.

Without an account a novel opens its first fifty chapters. The service answers the rest with a teaser
of a few paragraphs, and says which is which, so the locked ones are left out rather than saved as
though they were whole.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterator
from typing import Any

API = "https://api2.wuxiaworld.com/wuxiaworld.api.v2"

SLUG = re.compile(r"/novel/([^/?#]+)")

VARINT, FIXED64, BYTES, FIXED32 = 0, 1, 2, 5

NOVEL_ID = 1
GROUP_TITLE, GROUP_ORDER, GROUP_CHAPTERS = 2, 3, 6
CHAPTER_NAME, CHAPTER_SLUG, CHAPTER_VISIBLE, CHAPTER_PRICING = 2, 3, 7, 20
PRICING_FREE = 1


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    found = SLUG.search(str(document.url))
    if found is None:
        raise ValueError(f"no novel in this address: {document.url}")
    slug = found.group(1)

    item = _message(_call(ctx, "Novels/GetNovel", _field(2, slug.encode())), 1)
    novel_id = _number(item, NOVEL_ID)
    if not novel_id:
        raise ValueError(f"the service knows no novel called {slug}")

    answer = _call(ctx, "Chapters/GetChapterList", _field(1, novel_id))
    groups = [_parse(raw) for number, raw in _fields(answer) if number == 1]
    groups.sort(key=lambda group: group.get(GROUP_ORDER, [0])[0])

    rows: list[dict[str, Any]] = []
    for group in groups:
        for raw in group.get(GROUP_CHAPTERS, []):
            chapter = _parse(raw)
            pricing = _parse(chapter.get(CHAPTER_PRICING, [b""])[0])
            if not chapter.get(CHAPTER_VISIBLE, [0])[0] or not pricing.get(PRICING_FREE, [0])[0]:
                continue
            path = chapter[CHAPTER_SLUG][0].decode()
            rows.append(
                {
                    "title": chapter[CHAPTER_NAME][0].decode(),
                    "url": f"https://www.wuxiaworld.com/novel/{slug}/{path}",
                    "volume": group.get(GROUP_TITLE, [b""])[0].decode(),
                }
            )
    return rows


def _call(ctx: Any, method: str, message: bytes) -> bytes:
    response = ctx.session.fetch(
        "POST",
        f"{API}.{method}",
        data=b"\0" + struct.pack(">I", len(message)) + message,
        headers={
            "content-type": "application/grpc-web+proto",
            "x-grpc-web": "1",
            "origin": "https://www.wuxiaworld.com",
            "referer": "https://www.wuxiaworld.com/",
        },
        # One character for each byte.
        encoding="latin-1",
    )
    body: bytes = response.text.encode("latin-1")
    # A frame is one flag byte, a length and the message. The high bit of the flag marks the
    # trailers, which carry the status and no data.
    if len(body) < 5 or body[0] & 0x80:
        raise ValueError(f"{method} answered without a message")
    return body[5 : 5 + struct.unpack(">I", body[1:5])[0]]


def _varint(number: int) -> bytes:
    out = bytearray()
    while number > 0x7F:
        out.append(number & 0x7F | 0x80)
        number >>= 7
    out.append(number)
    return bytes(out)


def _field(number: int, value: int | bytes) -> bytes:
    if isinstance(value, int):
        return _varint(number << 3 | VARINT) + _varint(value)
    return _varint(number << 3 | BYTES) + _varint(len(value)) + value


def _fields(data: bytes) -> Iterator[tuple[int, Any]]:
    at = 0

    def varint() -> int:
        nonlocal at
        shift = result = 0
        while True:
            byte = data[at]
            at += 1
            result |= (byte & 0x7F) << shift
            if byte < 0x80:
                return result
            shift += 7

    while at < len(data):
        key = varint()
        kind = key & 7
        if kind == VARINT:
            yield key >> 3, varint()
            continue
        if kind == BYTES:
            size = varint()
        elif kind == FIXED64:
            size = 8
        elif kind == FIXED32:
            size = 4
        else:
            raise ValueError(f"an unknown wire type: {kind}")
        yield key >> 3, data[at : at + size]
        at += size


def _parse(data: bytes) -> dict[int, list[Any]]:
    out: dict[int, list[Any]] = {}
    for number, value in _fields(data):
        out.setdefault(number, []).append(value)
    return out


def _message(data: bytes, number: int) -> bytes:
    return _parse(data).get(number, [b""])[0]


def _number(data: bytes, number: int) -> int:
    return _parse(data).get(number, [0])[0]
