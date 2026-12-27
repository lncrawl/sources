"""Wuxiaworld's gRPC-Web service: the chapter list, chapter bodies, sign-in and unlocking.

Without a token only the free chapters are listed. To sign in, use `--user Bearer --pass <token>`,
or set "use this config file" in wuxiaworld_config.json (made in the working directory).
Unlocking spends your own karma or keys, and is off unless the config file turns it on.

Only the message fields used here are named, by the numbers in the site's protobuf definitions.
"""

from __future__ import annotations

import json
import re
import struct
import threading
from contextlib from suppress
from collections.abc import Iterator
from pathlib import Path
from typing import Any

API = "https://api2.wuxiaworld.com/wuxiaworld.api.v2"

SLUG = re.compile(r"/novel/([^/?#]+)")
CHAPTER_URL = re.compile(r"/novel/([^/?#]+)/([^/?#]+)")
COLOR = re.compile(r"(?<![\w-])(?:background-)?color\s*:\s*[^;\"']+;?", re.I)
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
    answer = _call(ctx, "Chapters/GetChapterList", _field(1, novel_id))
    groups = [_parse(raw) for number, raw in _fields(answer) if number == 1]
    groups.sort(key=lambda group: group.get(3, [0])[0])

    rows: list[dict[str, Any]] = []
    volumes: list[dict[str, str]] = []
    for group in groups:
        volume = len(volumes) + 1
        before = len(rows)
        for raw in group.get(6, []):
            chapter = _parse(raw)
            if not chapter.get(7, [0])[0]:  # not visible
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
                title = f"Chapter {len(rows) + 1}"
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
    found = CHAPTER_URL.search(str(document.url))
    if found is None:
        raise ValueError(f"no chapter in this address: {document.url}")
    slugs = _field(1, found.group(1).encode()) + _field(2, found.group(2).encode())
    request = _field(1, _field(2, slugs))

    def fetch() -> dict[int, list[Any]]:
        return _parse(_message(_call(ctx, "Chapters/GetChapter", request), 1))

    chapter = fetch()
    if not _readable(ctx, chapter):
        settings = _settings(ctx)
        if not (settings["token"] and settings["auto_unlock"]):
            raise ValueError("this chapter is locked for your account")
        # One unlock at a time, and a fresh look first, so nothing is paid for twice.
        with ctx.state.setdefault("wuxiaworld/unlock", threading.Lock()):
            chapter = fetch()
            if not _readable(ctx, chapter):
                unlocked = _field(2, chapter[1][0])  # UnlockedItem.chapterId
                _call(
                    ctx,
                    "Unlocks/UnlockItem",
                    _field(1, settings["method"]) + _field(2, unlocked),
                )
                chapter = fetch()
                if not _readable(ctx, chapter):
                    raise ValueError("the chapter is still locked after the unlock request")

    body = _wrapped(chapter, 5)
    if not body:
        raise ValueError("the service sent no chapter content")
    thoughts = _wrapped(chapter, 19)
    if thoughts:
        body += f"<hr/><blockquote><b>Translator's Thoughts</b>{thoughts}</blockquote>"
    body = re.sub(r"<(script|button)\b.*?</\1>", "", body, flags=re.S | re.I)
    return COLOR.sub("", body)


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
    settings = {"token": "", "owned_only": True, "auto_unlock": False, "method": 5}
    if not CONFIG_FILE.exists():
        template = {
            "use this config file": False,
            "download only owned chapter": True,
            "auto unlock chapter": False,
            "auto unlock method": "Cultivation Key",
            "unlock method list": list(UNLOCK_METHODS),
            "auth": {"email": "Bearer", "password": ""},
        }
        with suppress(OSError):
            CONFIG_FILE.write_text(json.dumps(template, indent=4), encoding="utf-8")
        return settings

    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
    if config.get("use this config file") is True:
        settings["token"] = config.get("auth", {}).get("password", "")
        settings["owned_only"] = config.get("download only owned chapter", True) is not False
        settings["auto_unlock"] = config.get("auto unlock chapter") is True
        method = config.get("auto unlock method", "Cultivation Key")
        if method not in UNLOCK_METHODS:
            raise ValueError(f"unknown auto unlock method: {method}")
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
    try:
        answer = _call(ctx, "Subscriptions/GetSubscriptions", _field(2, novel_id))
        for number, raw in _fields(answer):
            if number == 1:
                sponsor = _message(_message(raw, 3), 2)  # plan.sponsor
                allowed = max(allowed, _number(sponsor, 6))
    except ValueError:
        return 0
    ctx.state[key] = allowed
    return allowed


def _is_free(chapter: dict[int, list[Any]]) -> bool:
    return bool(_number(chapter.get(20, [b""])[0], 1))


def _is_owned(chapter: dict[int, list[Any]]) -> bool:
    user = chapter.get(16, [b""])[0]
    # isChapterUnlocked and isChapterOwned, each a BoolValue.
    return any(_number(_message(user, field), 1) for field in (1, 5))


def _advance(chapter: dict[int, list[Any]]) -> tuple[bool, int]:
    sponsor = chapter.get(15, [b""])[0]
    return bool(_number(sponsor, 1)), _number(_message(sponsor, 2), 1)


def _readable(ctx: Any, chapter: dict[int, list[Any]]) -> bool:
    if chapter.get(8, [0])[0]:  # only a teaser was sent
        return False
    if _is_free(chapter) or _is_owned(chapter):
        return True
    advance, number = _advance(chapter)
    return advance and number <= _advance_allowed(ctx, chapter.get(6, [0])[0])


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
