"""The chapter text and the search of PurrFiction, the site that was neovel.io.

Two things the format has no way to say.

The API sends a chapter's text AES-encrypted, to every visitor, and the site's own reader decrypts
it in the browser with a word its script carries in the clear, used as the key and as the IV. The
format has no cipher and should not grow one for one site's scheme. The plain text is markup pasted
from word processors, so it is rebuilt as paragraphs here: the body pipe runs before a hook, on the
ciphertext, and cannot do it.

The search endpoint wants the words base64-encoded and answers 400 to anything else, and a template
has no filter for that. The spec's own search request is one the site ignores, carrying the words in
`q=`, which is the only place a `search.items` hook can read them from.

Both were read from the site's script: `decryptBy` for the cipher, `getStringParams` for the search.
"""

from __future__ import annotations

import base64
import json
import re
from html import escape
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString

#: The word the reader's script names, as the key and again as the IV.
KEY = b"Plz__contact__us"

AUTOCOMPLETE = "https://purrfiction.io/V2/books/search/autocomplete"

BLOCKS = frozenset(
    [
        "address",
        "article",
        "aside",
        "blockquote",
        "center",
        "dd",
        "div",
        "dl",
        "dt",
        "figure",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "li",
        "main",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tbody",
        "td",
        "th",
        "thead",
        "tr",
        "ul",
    ]
)
KEPT = frozenset(["b", "em", "i", "s", "strong", "sub", "sup", "u"])
DROPPED = frozenset(["script", "style", "head", "title", "meta", "link"])
SPACES = re.compile(r"[\s\u00a0\u200b\ufeff]+")


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    blob = value if isinstance(value, str) else str(value or "")
    if not blob.strip():
        # A chapter the site sells answers without text.
        return ""
    markup = _decrypt(blob.strip())
    paragraphs: list[str] = []
    line: list[str] = []
    _walk(BeautifulSoup(markup, "html.parser"), paragraphs, line)
    _end(paragraphs, line)
    return "".join(paragraphs)


def search_items(value: Any, document: Any, ctx: Any) -> list[dict[str, str]]:
    address = urlsplit(str(getattr(document, "url", "") or ""))
    words = parse_qs(address.query).get("q", [""])[0].strip()
    if not words:
        return []
    name = base64.b64encode(words.encode("utf-8")).decode("ascii")
    rows = []
    for language in ("EN", "FR", "ES"):
        url = f"{AUTOCOMPLETE}?name={quote(name)}&language={language}&fullBookData=true"
        answer = json.loads(ctx.session.fetch("GET", url).text)
        for book in answer if isinstance(answer, list) else []:
            if language not in (book.get("languages") or []):
                continue
            rows.append(
                {
                    "title": str(book.get("name") or ""),
                    "url": f"https://purrfiction.io/book/{book['id']}/{language}",
                    "info": ", ".join(book.get("authors") or []),
                }
            )
    return rows


def _decrypt(blob: str) -> str:
    try:
        from Crypto.Cipher import AES  # type: ignore[import-not-found]
    except ImportError as error:  # pragma: no cover - depends on the host environment
        raise RuntimeError(
            "purrfiction sends its chapters encrypted and needs pycryptodome to read them"
        ) from error
    data = AES.new(KEY, AES.MODE_CBC, iv=KEY).decrypt(base64.b64decode(blob))
    # PKCS#7: the last byte says how many bytes of padding there are.
    return data[: -data[-1]].decode("utf-8")


def _walk(node: Any, paragraphs: list[str], line: list[str]) -> None:
    """Every block and every line break ends a paragraph. Authors here use both."""
    for child in node.children:
        if isinstance(child, Comment):
            continue
        if isinstance(child, NavigableString):
            line.append(escape(str(child), quote=False))
        elif child.name in DROPPED:
            continue
        elif child.name == "br" or child.name in BLOCKS:
            _end(paragraphs, line)
            _walk(child, paragraphs, line)
            _end(paragraphs, line)
        elif child.name == "img":
            if child.get("src"):
                line.append(f'<img src="{escape(str(child["src"]))}">')
        elif child.name in KEPT and not child.find(BLOCKS | {"br"}):
            inner: list[str] = []
            _walk(child, paragraphs, inner)
            if "".join(inner).strip():
                line.append(f"<{child.name}>{''.join(inner)}</{child.name}>")
        else:
            _walk(child, paragraphs, line)


def _end(paragraphs: list[str], line: list[str]) -> None:
    text = SPACES.sub(" ", "".join(line)).strip()
    line.clear()
    if text:
        paragraphs.append(f"<p>{text}</p>")
