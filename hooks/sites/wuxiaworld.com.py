"""Wuxiaworld's gRPC-Web service: the chapter list, chapter bodies, sign-in and unlocking.

Without a login only the free chapters are listed. The password of a login is an access token, and
the username says what may be done with it:

    Bearer          read the chapters the account can open, and never spend anything
    Bearer key      also unlock chapters, with Cultivation Keys
    Bearer karma    also unlock chapters, with karma

Unlocking has no limit, and a login saved in the app is used for every user's downloads. Advance
chapters are listed as far as an active sponsorship opens them, and are never unlocked.

A locked chapter fails instead of being saved as the page's teaser, which is also what an expired
token leads to.

Only the message fields used here are named, by the numbers in the site's protobuf definitions.
"""

from __future__ import annotations

import json
import re
import struct
import threading
from collections.abc import Iterator
from typing import Any

from sourcelib.core.document import Document
from sourcelib.extract import extract
from sourcelib.spec.model import Extractor

API = "https://api2.wuxiaworld.com/wuxiaworld.api.v2"

SLUG = re.compile(r"/novel/([^/?#]+)")
CHAPTER_URL = re.compile(r"/novel/([^/?#]+)/([^/?#]+)")
PAGE_STATE = re.compile(r"__REACT_QUERY_STATE__\s*=\s*")
#: The word a token is often copied with, which is not part of it.
BEARER = re.compile(r"^Bearer(\s+|$)")

#: What a username asks for, as the number of the service's unlock method. Zero never unlocks.
UNLOCK = {"bearer": 0, "bearer karma": 1, "bearer key": 5}

VARINT, FIXED64, BYTES, FIXED32 = 0, 1, 2, 5


def login(ctx: Any) -> None:
    """Refuse a login that is not a token. The token itself is read by `_login`."""
    _login(ctx)


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    found = SLUG.search(str(document.url))
    if found is None:
        raise ValueError(f"no novel in this address: {document.url}")
    slug = found.group(1)
    _, unlock = _login(ctx)
    novel_id = _novel_id(ctx, slug)
    # Asked for every novel, because only this call refuses a token that expired. The list would
    # answer as if to a visitor, and the chapters the account owns would be missing without a word.
    _advance_allowed(ctx, novel_id)

    rows: list[dict[str, Any]] = []
    volumes: list[dict[str, str]] = []
    for group in _chapter_groups(ctx, _field(1, novel_id)):
        volume = len(volumes) + 1
        before = len(rows)
        for raw in group.get(6, []):
            chapter = _parse(raw)
            if not chapter.get(7, [0])[0]:  # not visible
                continue
            readable = _is_free(chapter) or _can_read(ctx, novel_id, chapter)
            if not readable and not _can_unlock(chapter, unlock):
                continue

            title = _text(chapter, 2)
            if chapter.get(10, [0])[0]:  # the title is a spoiler
                title = f"Chapter {_chapter_number(chapter) or len(rows) + 1}"
            rows.append(
                {
                    "title": title,
                    "url": f"https://www.wuxiaworld.com/novel/{slug}/{_text(chapter, 3)}",
                    "volume": volume,
                }
            )
        if len(rows) > before:
            volumes.append({"title": _text(group, 2)})

    ctx.state["wuxiaworld/volumes"] = volumes
    return rows


def toc_volumes(value: Any, document: Any, ctx: Any) -> list[dict[str, str]]:
    return ctx.state.get("wuxiaworld/volumes", [])


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    """The page's text, unless the account can read more of the chapter than the page shows."""
    token, unlock = _login(ctx)
    found = CHAPTER_URL.search(str(document.url))
    if found is None:
        raise ValueError(f"no chapter in this address: {document.url}")
    novel, slug = found.group(1), found.group(2)

    page = _on_page(document, slug)
    free = (page.get("pricingInfo") or {}).get("isFree")
    if free or (free is None and not token):
        return value
    if not token:
        raise ValueError("this chapter is locked, and no login was given")

    # The chapter list says what is locked. Asking it, unlike GetChapter, reads no chapter.
    novel_id = page.get("novelId") or _novel_id(ctx, novel)
    chapter = _listed(ctx, novel_id, slug)
    if _is_free(chapter):
        return value
    if _can_read(ctx, novel_id, chapter):
        return _signed_in_body(ctx, novel, slug)
    if not _can_unlock(chapter, unlock):
        raise ValueError("this chapter is locked for the given token, which may have expired")

    # One unlock at a time across every crawl in this process. Kept on `threading` because
    # this file is loaded again for each crawl.
    lock = vars(threading).setdefault("_wuxiaworld_unlock", threading.Lock())
    with lock:
        chapter = _listed(ctx, novel_id, slug)
        if _can_read(ctx, novel_id, chapter):
            return _signed_in_body(ctx, novel, slug)
        failure = None
        try:
            item = _field(2, chapter.get(1, [0])[0])  # UnlockedItem.chapterId. 3 is a whole novel.
            _call(ctx, "Unlocks/UnlockItem", _field(1, unlock) + _field(2, item))
        except Exception as error:
            # A resent request can fail although the first one went through.
            failure = error
        try:
            return _signed_in_body(ctx, novel, slug)
        except ValueError as error:
            raise ValueError(f"{error} (unlock: {failure or 'accepted'})") from failure


def _login(ctx: Any) -> tuple[str, int]:
    """The access token, and the method to unlock chapters with."""
    credentials = ctx.state.get("credentials")
    if not credentials:
        return "", 0
    username = " ".join(credentials["username"].split()).lower()
    if username not in UNLOCK:
        raise ValueError(
            "This source signs in with a token. Use the access token as the password, and 'Bearer' "
            "as the username. 'Bearer key' and 'Bearer karma' also spend those to unlock chapters."
        )
    token = BEARER.sub("", credentials["password"].strip())
    if not token:
        # Without one the account's chapters would be listed, and each would then fail to download.
        raise ValueError("The password is empty. This source needs the access token there.")
    return token, UNLOCK[username]


def _on_page(document: Any, slug: str) -> dict[str, Any]:
    """What the page's own data says about its chapter, or nothing where it has none."""
    found = PAGE_STATE.search(document.text)
    if found is None:
        return {}
    try:
        state, _ = json.JSONDecoder().raw_decode(document.text, found.end())
    except ValueError:
        return {}
    for query in state.get("queries") or []:
        data = (query.get("state") or {}).get("data")
        item = data.get("item") if isinstance(data, dict) else None
        if isinstance(item, dict) and item.get("slug") == slug and item.get("pricingInfo"):
            return item
    return {}


def _signed_in_body(ctx: Any, novel: str, slug: str) -> str:
    slugs = _field(1, novel.encode()) + _field(2, slug.encode())
    request = _field(1, _field(2, slugs))
    chapter = _parse(_message(_call(ctx, "Chapters/GetChapter", request), 1))
    if chapter.get(8, [0])[0]:
        raise ValueError("the chapter is still locked")

    body = _clean(_wrapped(chapter, 5))
    if not body:
        raise ValueError("the service sent no chapter content")
    thoughts = _clean(_wrapped(chapter, 19))
    if thoughts:
        body += f"<hr/><blockquote><b>Translator's Thoughts</b>{thoughts}</blockquote>"
    return body


def _clean(markup: str) -> str:
    """The cleaning the spec gives the page."""
    if not markup:
        return ""
    page = Document.from_html(f'<div id="body">{markup}</div>')
    spec = Extractor.model_validate(
        {"css": "#body", "pipe": [{"strip_tags": ["button", "script"]}, "paragraphs"]}
    )
    return extract(spec, page) or ""


def _novel_id(ctx: Any, slug: str) -> int:
    item = _message(_call(ctx, "Novels/GetNovel", _field(2, slug.encode())), 1)
    novel_id = _number(item, 1)
    if not novel_id:
        raise ValueError(f"the service knows no novel called {slug}")
    return novel_id


def _chapter_groups(ctx: Any, request: bytes) -> list[dict[int, list[Any]]]:
    answer = _call(ctx, "Chapters/GetChapterList", request)
    groups = [_parse(raw) for number, raw in _fields(answer) if number == 1]
    return sorted(groups, key=lambda group: group.get(3, [0])[0])


def _listed(ctx: Any, novel_id: int, slug: str) -> dict[int, list[Any]]:
    """The chapter as the chapter list has it.

    The list is asked to start at this chapter and to stop after one. A whole list can be close to
    a megabyte, and the app starts a crawl for each chapter.
    """
    start = _field(3, _field(2, slug.encode()))  # FilterChapters.baseChapter.slug
    request = _field(1, novel_id) + _field(2, start) + _field(3, _field(1, 1))
    for group in _chapter_groups(ctx, request):
        for raw in group.get(6, []):
            chapter = _parse(raw)
            if _text(chapter, 3) == slug:
                return chapter
    raise ValueError(f"the chapter list has no {slug}")


def _advance_allowed(ctx: Any, novel_id: int) -> int:
    """How many advance chapters the account's sponsorship of this novel opens."""
    if not _login(ctx)[0]:
        return 0
    key = f"wuxiaworld/advance/{novel_id}"
    if key in ctx.state:
        return ctx.state[key]
    allowed = 0
    answer = _call(ctx, "Subscriptions/GetSubscriptions", _field(2, novel_id))
    for number, raw in _fields(answer):
        # A sponsorship that ended is still an item, and opens nothing. 2 is SubscriptionItem.active.
        if number != 1 or not _number(raw, 2):
            continue
        sponsor = _message(_message(raw, 3), 2)  # plan.sponsor
        allowed = max(allowed, _number(sponsor, 6))
    ctx.state[key] = allowed
    return allowed


def _is_free(chapter: dict[int, list[Any]]) -> bool:
    return bool(_number(chapter.get(20, [b""])[0], 1))


def _is_owned(chapter: dict[int, list[Any]]) -> bool:
    user = chapter.get(16, [b""])[0]
    # isChapterUnlocked, isNovelUnlocked, isNovelOwned and isChapterOwned, each a BoolValue.
    return any(_number(_message(user, field), 1) for field in (1, 2, 4, 5))


def _advance(chapter: dict[int, list[Any]]) -> tuple[bool, int]:
    sponsor = chapter.get(15, [b""])[0]
    return bool(_number(sponsor, 1)), _number(_message(sponsor, 2), 1)


def _can_read(ctx: Any, novel_id: int, chapter: dict[int, list[Any]]) -> bool:
    if _is_owned(chapter):
        return True
    advance, number = _advance(chapter)
    return advance and 0 < number <= _advance_allowed(ctx, novel_id)


def _can_unlock(chapter: dict[int, list[Any]], unlock: int) -> bool:
    # Sponsorship is what opens an advance chapter, so karma and keys are not offered for one.
    return bool(unlock) and not _advance(chapter)[0]


def _chapter_number(chapter: dict[int, list[Any]]) -> str:
    """The chapter's own number, a DecimalValue of units and billionths."""
    if 4 not in chapter:
        return ""
    decimal = _parse(chapter[4][0])
    units = decimal.get(1, [0])[0]
    # The billionths come as an sfixed32, four bytes, which `_parse` leaves undecoded.
    nanos = int.from_bytes(decimal.get(2, [b""])[0], "little", signed=True)
    return f"{units}.{nanos:09d}".rstrip("0").rstrip(".")


def _text(message: dict[int, list[Any]], number: int) -> str:
    return message.get(number, [b""])[0].decode()


def _wrapped(message: dict[int, list[Any]], number: int) -> str:
    """The string inside a StringValue field."""
    return _message(message.get(number, [b""])[0], 1).decode() if number in message else ""


def _call(ctx: Any, method: str, message: bytes) -> bytes:
    headers = {
        "content-type": "application/grpc-web+proto",
        "x-grpc-web": "1",
        "origin": "https://www.wuxiaworld.com",
        "referer": "https://www.wuxiaworld.com/",
    }
    token = _login(ctx)[0]
    if token:
        headers["authorization"] = f"Bearer {token}"
    response = ctx.session.fetch(
        "POST",
        f"{API}.{method}",
        data=b"\0" + struct.pack(">I", len(message)) + message,
        headers=headers,
        # One character for each byte.
        encoding="latin-1",
    )
    body: bytes = response.text.encode("latin-1")
    # A frame is one flag byte, a length and the message. The high bit of the flag marks the
    # trailers, which carry the status and no data.
    if len(body) < 5 or body[0] & 0x80:
        if response.headers.get("grpc-status") == "16":  # not signed in
            raise ValueError("the site refused the access token, which may have expired")
        status = response.headers.get("grpc-message") or body[5:].decode("latin-1")
        raise ValueError(f"{method} answered without a message: {status.strip()}")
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
