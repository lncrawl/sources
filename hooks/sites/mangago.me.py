"""The pages of a chapter on Mangago, which the reader page carries encrypted.

The reader page names every picture of a chapter in one script variable, `imgsrcs`, and that value
is AES-CBC encrypted and base64 encoded. The site's own reader decrypts it in the browser. The
format has no cipher and should not grow one for one site's scheme, so the spec reads the
ciphertext and this turns it into the pictures.

The key and the IV are constants. They were read from the reader's script,
`https://pic1.mangapicgallery.com/js/chapter.js`, which is packed with sojson.v4: the numbers
between the letters of its one long string are character codes. Unpacked, it passes both to
`CryptoJS.enc.Hex.parse` and pads with zeros. They are the same for every chapter and every
visitor, so nothing is fetched here. If every chapter starts failing with "not a list of pictures",
read them from that script again.

The same script computes a reordering of the decrypted characters and then throws the result away,
so the decrypted text is the list as it stands. It also drops a `z` at the seventh character of a
picture's file name, and that is done here.

**Some pages cannot be read at all.** A picture whose address has `cspiclink` in it is served cut
into a nine by nine grid of shuffled tiles, and the reader redraws it on a canvas from a table in
the script. A hook returns addresses and cannot redraw a picture, so a chapter with any such page
is refused rather than stored with scrambled pages in it. They are mostly older chapters of long
running series: 16 of 128 chapters sampled had at least one.
"""

from __future__ import annotations

import base64
from html import escape
from typing import Any

#: Both as the reader's script gives them to `CryptoJS.enc.Hex.parse`.
KEY = bytes.fromhex("e11adc3949ba59abbe56e057f20f883e")
IV = bytes.fromhex("1234567890abcdef1234567890abcdef")

#: The path of a picture that is served as shuffled tiles.
SHUFFLED = "cspiclink"


def chapter_body(value: Any, document: Any, ctx: Any) -> str:
    blob = value.strip() if isinstance(value, str) else ""
    if not blob:
        raise ValueError(f"no picture list on {getattr(document, 'url', 'the reader page')}")
    # After the pictures the list may carry a flag or a name, which is not an address.
    pages = [_named(page) for page in _decrypt(blob).split(",") if page.startswith("http")]
    if not pages:
        raise ValueError("the chapter's data did not decrypt to a list of pictures")
    shuffled = sum(SHUFFLED in page for page in pages)
    if shuffled:
        raise ValueError(
            f"mangago.me serves {shuffled} of the {len(pages)} pages of this chapter as shuffled "
            "tiles, which cannot be put back together here"
        )
    return "".join(f'<img src="{escape(page)}"/>' for page in pages)


def _decrypt(blob: str) -> str:
    try:
        from Crypto.Cipher import AES  # type: ignore[import-not-found]
    except ImportError as error:  # pragma: no cover - depends on the host environment
        raise RuntimeError(
            "mangago sends the pages of a chapter encrypted and needs pycryptodome to read them"
        ) from error
    try:
        data = AES.new(KEY, AES.MODE_CBC, iv=IV).decrypt(base64.b64decode(blob))
    except ValueError as error:
        raise ValueError("the chapter's data is not the encrypted shape") from error
    # Zero padding: the last block is filled out with null bytes.
    return data.rstrip(b"\x00").decode("utf-8", errors="replace")


def _named(page: str) -> str:
    """The reader drops a `z` it finds at the seventh character of a file name."""
    folder, _, name = page.rpartition("/")
    if len(name) > 6 and name[6] == "z":
        name = name[:6] + name[7:]
    return f"{folder}/{name}"
