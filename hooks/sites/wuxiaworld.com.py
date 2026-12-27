"""Wuxiaworld's gRPC-Web service: the chapter list, chapter bodies, sign-in and unlocking.

Without a token only the free chapters are listed. To sign in, use `--user Bearer --pass <token>`,
or write wuxiaworld_config.json in the working directory:

    {"use this config file": true, "download only owned chapter": true,
     "download advance chapter": false,
     "auto unlock chapter": false, "auto unlock method": "Cultivation Key",
     "auth": {"email": "Bearer", "password": "<token>"}}

A locked chapter fails instead of being saved as the page's teaser, which is also what an expired
token leads to. Set "download only owned chapter" to false to list locked chapters and keep teasers.

Unlocking spends your own karma or keys. It needs "auto unlock chapter" true and "download only owned
chapter" false. On a shared server, anyone who can start a download can then spend them. While
unlocking is off, a locked chapter is never read through the service.
Advance chapters are left out unless "download advance chapter" is true, and are never unlocked.

Only the message fields used here are named, by the numbers in the site's protobuf definitions.
"""

from __future__ import annotations

import json
import re
import struct
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sourcelib.core.document import Document
from sourcelib.extract import extract
from sourcelib.spec.model import Extractor

API = "https://api2.wuxiaworld.com/wuxiaworld.api.v2"

SLUG = re.compile(r"/novel/([^/?#]+)")
CHAPTER_URL = re.compile(r"/novel/([^/?#]+)/([^/?#]+)")
PAGE_STATE = re.compile(r"__REACT_QUERY_STATE__\s*=\s*")
CONFIG_FILE = Path("wuxiaworld_config.json")
UNLOCK_METHODS = {"karma": 1, "Cultivation Key": 5}

VARINT, FIXED64, BYTES, FIXED32 = 0, 1, 2, 5


def login(ctx: Any) -> None:
    """Refuse a login that is not a token. The token itself is read by `_settings`."""
    _settings(ctx)


def toc_items(value: Any, document: Any, ctx: Any) -> list[dict[str, Any]]:
    found = SLUG.search(str(document.url))
    if found is None:
        raise ValueError(f"no novel in this address: {document.url}")
    slug = found.group(1)
    settings = _settings(ctx)

    item = _message(_call(ctx, "Novels/GetNovel", _field(2, slug.encode())), 1)
    novel_id = _number(item, 1)
    if not novel_id:
        raise ValueError(f"the service knows no novel called {slug}")

    allowed = _advance_allowed(ctx, novel_id)
    groups = _chapter_groups(ctx, novel_id)

    rows: list[dict[str, Any]] = []
    volumes: list[dict[str, str]] = []
    for group in groups:
        volume = len(volumes) + 1
        before = len(rows)
        for raw in group.get(6, []):
            chapter = _parse(raw)
            if not chapter.get(7, [0])[0]:  # not visible
                continue
            if not _is_free(chapter) and _advance(chapter)[0] and not settings["advance"]:
                continue
            if not _is_free(chapter) and not _is_owned(chapter):
                if not settings["token"]:
                    continue
                advance, number = _advance(chapter)
                if advance:
                    if number > allowed:
                        continue
                elif settings["owned_only"]:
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
    settings = _settings(ctx)
    found = CHAPTER_URL.search(str(document.url))
    if found is None:
        raise ValueError(f"no chapter in this address: {document.url}")
    novel, slug = found.group(1), found.group(2)

    # Asked first because the chapter list is large, and the app starts a crawl for each chapter.
    free = _free_on_page(document, slug)
    if free or (free is None and not settings["token"]):
        return value
    if not settings["token"]:
        return _teaser(value, settings)

    # The chapter list says what is locked. Asking it, unlike GetChapter, reads no chapter.
    novel_id, chapter = _listed(ctx, novel, slug)
    if _is_free(chapter):
        return value
    advance = _advance(chapter)[0]
    if advance and not settings["advance"]:
        return _teaser(value, settings)
    if _can_read(ctx, novel_id, chapter):
        return _signed_in_body(ctx, novel, slug)
    # Sponsorship is what opens an advance chapter, so karma and keys are not offered for one.
    if advance or settings["owned_only"] or not settings["auto_unlock"]:
        return _teaser(value, settings)

    # One unlock at a time across every crawl in this process. Kept on `threading` because
    # this file is loaded again for each crawl.
    lock = vars(threading).setdefault("_wuxiaworld_unlock", threading.Lock())
    with lock:
        novel_id, chapter = _listed(ctx, novel, slug, fresh=True)
        if _can_read(ctx, novel_id, chapter):
            return _signed_in_body(ctx, novel, slug)
        failure = None
        try:
            item = _field(2, chapter.get(1, [0])[0])  # UnlockedItem.chapterId
            request = _field(1, settings["method"]) + _field(2, item)
            _call(ctx, "Unlocks/UnlockItem", request)
        except Exception as error:
            # A resent request can fail although the first one went through.
            failure = error
        try:
            return _signed_in_body(ctx, novel, slug)
        except ValueError as error:
            raise ValueError(f"{error} (unlock: {failure or 'accepted'})") from failure


def _free_on_page(document: Any, slug: str) -> bool | None:
    """Whether the page calls its chapter free, or None where it does not say."""
    found = PAGE_STATE.search(document.text)
    if found is None:
        return None
    try:
        state, _ = json.JSONDecoder().raw_decode(document.text, found.end())
    except ValueError:
        return None
    for query in state.get("queries") or []:
        data = (query.get("state") or {}).get("data")
        item = data.get("item") if isinstance(data, dict) else None
        if isinstance(item, dict) and item.get("slug") == slug and item.get("pricingInfo"):
            return bool(item["pricingInfo"].get("isFree"))
    return None


def _teaser(value: str, settings: dict[str, Any]) -> str:
    """The start of a locked chapter, only for those who asked for teasers.

    The service answers a token it does not know as it answers a visitor. Without this, a token
    that expired would leave teasers saved as though they were whole chapters.
    """
    if not settings["owned_only"]:
        return value
    if settings["token"]:
        raise ValueError("this chapter is locked for the given token, which may have expired")
    raise ValueError("this chapter is locked, and no token was given")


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


def _chapter_groups(ctx: Any, novel_id: int) -> list[dict[int, list[Any]]]:
    answer = _call(ctx, "Chapters/GetChapterList", _field(1, novel_id))
    groups = [_parse(raw) for number, raw in _fields(answer) if number == 1]
    return sorted(groups, key=lambda group: group.get(3, [0])[0])


def _listed(
    ctx: Any, novel: str, slug: str, fresh: bool = False
) -> tuple[int, dict[int, list[Any]]]:
    """The novel's id, and the chapter as the chapter list has it."""
    key = f"wuxiaworld/list/{novel}"
    if fresh or key not in ctx.state:
        item = _message(_call(ctx, "Novels/GetNovel", _field(2, novel.encode())), 1)
        novel_id = _number(item, 1)
        chapters = {}
        for group in _chapter_groups(ctx, novel_id):
            for raw in group.get(6, []):
                chapter = _parse(raw)
                chapters[_text(chapter, 3)] = chapter
        ctx.state[key] = (novel_id, chapters)
    novel_id, chapters = ctx.state[key]
    if slug not in chapters:
        raise ValueError(f"the chapter list has no {slug}")
    return novel_id, chapters[slug]


def _settings(ctx: Any) -> dict[str, Any]:
    cached = ctx.state.get("wuxiaworld/config")
    if cached is None:
        cached = ctx.state.setdefault("wuxiaworld/config", _load_config())
    settings = dict(cached)

    # A login given to the app wins over the config file.
    credentials = ctx.state.get("credentials")
    if credentials:
        if credentials["username"] != "Bearer":
            raise ValueError(
                "This source signs in with a token. "
                "Use 'Bearer' as the username and the access token as the password."
            )
        settings["token"] = credentials["password"]
    settings["token"] = (settings["token"] or "").strip().removeprefix("Bearer ")
    return settings


def _load_config() -> dict[str, Any]:
    settings = {
        "token": "",
        "owned_only": True,
        "advance": False,
        "auto_unlock": False,
        "method": 5,
    }
    if not CONFIG_FILE.exists():
        return settings
    try:
        config = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        if config.get("use this config file") is not True:
            return settings
        auth = config.get("auth", {})
        email, token = auth.get("email", "Bearer"), auth.get("password", "")
    except (ValueError, AttributeError) as error:
        raise ValueError(f"cannot read {CONFIG_FILE.resolve()}: {error}") from error

    if email != "Bearer":
        raise ValueError(f"{CONFIG_FILE}: auth.email must be 'Bearer', with the token as password")
    if token is not None and not isinstance(token, str):
        raise ValueError(f"{CONFIG_FILE}: auth.password must be the token, in quotes")
    method = config.get("auto unlock method", "Cultivation Key")
    if method not in UNLOCK_METHODS:
        raise ValueError(f"{CONFIG_FILE}: unknown auto unlock method {method!r}")
    settings["token"] = token
    settings["owned_only"] = config.get("download only owned chapter", True) is not False
    settings["advance"] = config.get("download advance chapter") is True
    settings["auto_unlock"] = config.get("auto unlock chapter") is True
    settings["method"] = UNLOCK_METHODS[method]
    return settings


def _advance_allowed(ctx: Any, novel_id: int) -> int:
    """How many advance chapters the account's sponsorship of this novel opens."""
    if not _settings(ctx)["token"]:
        return 0
    key = f"wuxiaworld/advance/{novel_id}"
    if key in ctx.state:
        return ctx.state[key]
    allowed = 0
    answer = _call(ctx, "Subscriptions/GetSubscriptions", _field(2, novel_id))
    for number, raw in _fields(answer):
        if number == 1:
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
    return advance and number <= _advance_allowed(ctx, novel_id)


def _chapter_number(chapter: dict[int, list[Any]]) -> str:
    """The chapter's own number, a DecimalValue of units and billionths."""
    if 4 not in chapter:
        return ""
    decimal = _parse(chapter[4][0])
    units = decimal.get(1, [0])[0]
    nanos = decimal.get(2, [0])[0]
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
    token = _settings(ctx)["token"]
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
