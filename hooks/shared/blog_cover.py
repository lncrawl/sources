"""The cover of a novel on a blog, where the novel is a category, a tag or a label.

Such a novel has no page of its own to read a cover from: its address is a list of posts. The cover is
on another page, the one its chapters call "Table of Contents", and only a chapter says where that is.
So it takes a second request built from the answer to the first, which a definition cannot describe:
a stage makes one request, and a var may only fetch an address known before the crawl.

The page is looked for the way a reader would: among the posts themselves, behind the link in a chapter,
and by the novel's name. Failing that, a picture that several chapters share is the novel's
own.

No cover is better than a wrong one, so only a picture taller than it is wide is taken, and never a
button, a divider or a logo. Nothing here may stop a crawl either: a page that does not answer only
means there is no cover.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable
from functools import cache, partial
from html import unescape
from typing import Any, NamedTuple
from urllib.parse import quote, unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

#: Where a page keeps what was written on it, the closest first.
CONTENT = (".entry-content", ".post-body", ".post-content", ".page-content", "article", "main")
CONTENTS_LINK = re.compile(
    r"\b(?:toc|table of contents?|contents?|index|main page|novel page)\b", re.I
)
#: A post of a volume's pictures, which open with its cover.
ILLUSTRATIONS = re.compile(r"\b(?:illustrations?|ilustra\w+)\b", re.I)
#: `/p/name.html` is a page, `/2026/02/name.html` a post.
BLOGGER_PAGE = re.compile(r"/(?:(p)|\d{4}/\d\d)/[^/]+\.html$")
#: What a post without a number may be, other than an introduction.
ASIDE = re.compile(r"\b(?:pr[oó]log|epilog|extra|side stor|interlude)", re.I)
SOURCES = ("data-orig-file", "data-src", "data-lazy-src", "data-original", "src")

#: What a picture that is not a cover is called, or what it links to. `U2hvZWJveA` is the folder of
#: Blogger's own banner, which its metadata names for a page without a picture.
FURNITURE = re.compile(
    r"\{|^data:|\.(?:gif|svg)\b|patreon|ko-?fi|paypal|buymeacoffee|discord|donat(?:e|ion)|support[-_]?(?:me|us)\b"
    r"|button|banner|divider|separator|sparator|gravatar|emoji|announcement|novel-?updates|google-?drive"
    r"|cropped-|your_image|/img/b/U2hvZWJveA/|(?<![a-z])(?:border|logo|icons?|blank|nav(?:prev|next|all)|newchap|unsplash)(?![a-z])",
    re.I,
)

#: The sizes an address itself names: `-214x300.jpg`, `?fit=200%2C266`, `/s72-w640-h46-c/`.
SIZES = (
    re.compile(r"-(\d{2,4})x(\d{2,4})\.\w+(?:$|\?)"),
    re.compile(r"[?&](?:fit|resize)=(\d+)(?:%2C|,)(\d+)", re.I),
    re.compile(r"[/=-]w(\d+)-h(\d+)(?![-\w]*-p\b)"),
)
SMALLEST = 100

PICTURE = re.compile(r"\.(?:jpe?g|png|webp|avif)\b|googleusercontent\.com/", re.I)


def novel_cover(value: Any, document: Any, ctx: Any) -> Any:
    known = value if value and not FURNITURE.search(unquote(str(value))) else None
    on_blogger = "label" in ctx.vars
    # Blogger's own metadata names whatever picture the newest post has, so there it comes last.
    if known and not on_blogger:
        return known
    try:
        return (_on_blogger(ctx) if on_blogger else _on_wordpress(document, ctx.session)) or known
    except Exception:
        return known


class Post(NamedTuple):
    title: str
    link: str
    body: Any
    picture: str = ""  # the one a WordPress blog features


def _on_wordpress(document: Any, session: Any) -> str:
    # `…/categories?slug=…` or `…/tags?slug=…`, on the blog or on WordPress.com, as the base asked.
    api, _, kind = document.url.partition("?")[0].rpartition("/")
    term = json.loads(document.text)[0]
    name = _plain(term["name"])

    query = f"posts?{kind}={term['id']}&per_page=5&orderby=date&order=asc"
    posts = _wordpress_posts(session, f"{api}/{query}")
    found = _on_a_post(posts, name) or _on_contents_page(posts, partial(_wordpress_page, session))
    if found:
        return found

    query = f"pages?search={quote(unescape(term['name']))}&per_page=10"
    return (
        _on_a_named_page(_wordpress_posts(session, f"{api}/{query}"), posts, name)
        or _on_introduction(posts)
        or _shared([post.picture] for post in posts)
        or _in_chapters(posts)
    )


def _on_blogger(ctx: Any) -> str:
    # Only feeds are asked. Blogger refuses a page now and then, and the crawl would slow down for it.
    session, label = ctx.session, ctx.vars["label"]
    name = _plain(unquote(label))
    feeds = f"{str(ctx.spec.base_url).rstrip('/')}/feeds"
    read = cache(partial(_blogger_page, session))

    feed = f"{feeds}/posts/default/-/{label}?alt=json&max-results=5"
    newest, count = _blogger_posts(session, feed)
    if found := _on_contents_page(newest, read):
        return found
    # A label lists its newest posts first, and what introduces the novel is among the oldest.
    oldest = newest if count <= 5 else _blogger_posts(session, f"{feed}&start-index={count - 4}")[0]
    oldest.reverse()
    if found := _on_a_post(oldest, name) or _on_contents_page(oldest, read):
        return found

    pages, _ = _blogger_posts(session, f"{feeds}/pages/default?alt=json&max-results=25")
    return (
        _on_a_named_page(pages, newest + oldest, name)
        or _on_introduction(oldest)
        or _in_chapters(newest)
        or _in_chapters(oldest)
    )


def _on_a_post(posts: list[Post], name: str) -> str:
    """The cover on a contents page that is filed among the chapters."""
    chapters = {_path(post.link) for post in posts}
    for post in posts:
        # A chapter links two others at most.
        lists = len(_links(post.body) & (chapters - {_path(post.link)})) > 2
        is_novel = post.title == name or lists or ILLUSTRATIONS.search(post.title)
        if is_novel and (found := _first_cover(post.body) or post.picture):
            return found
    return ""


def _on_contents_page(posts: list[Post], read: Callable[[str], Any]) -> str:
    """The cover on the page these chapters call their table of contents."""
    named = Counter(
        link["href"].partition("#")[0]
        for post in posts
        for link in post.body.find_all("a", href=True)
        if CONTENTS_LINK.search(link.get_text(" "))
    )
    for address, _ in named.most_common(2):
        # Some call their front page or the list of posts by that name.
        path = _path(address)
        if not path or re.search(r"/(?:category|tag|label)/", f"/{path}/"):
            continue
        try:
            body = read(address)
        except Exception:  # A blog that moved leaves such links behind.
            continue
        if body and (found := _first_cover(body)):
            return found
    return ""


def _on_a_named_page(pages: list[Post], posts: list[Post], name: str) -> str:
    """The cover on a page of the novel's name, or on one that lists these chapters under a longer one."""
    chapters = {_path(post.link) for post in posts}
    pages.sort(key=lambda page: page.title != name)
    # A picture on page after page is the blog's own: one blog has an invisible one on all of them.
    uses = Counter(address for page in pages for address in set(_all_covers(page.body)))
    for page in pages:
        if page.title == name or _links(page.body) & chapters:
            covers = [address for address in _all_covers(page.body) if uses[address] <= 3]
            if found := next(iter(covers), page.picture):
                return found
    return ""


def _on_introduction(posts: list[Post]) -> str:
    """The cover on the post before the first chapter: the only one that has no number."""
    if len(posts) < 3 or ASIDE.search(posts[0].title):
        return ""
    numbered = [bool(re.search(r"\d", post.title)) for post in posts]
    return _first_cover(posts[0].body) if not numbered[0] and all(numbered[1:]) else ""


def _in_chapters(posts: list[Post]) -> str:
    return _shared(_all_covers(post.body, in_chapter=True) for post in posts)


def _wordpress_page(session: Any, address: str) -> Any:
    answer = session.fetch("GET", address)
    page = _soup(answer.text, answer.url)
    return next((found for css in CONTENT if (found := page.select_one(css))), page)


def _wordpress_posts(session: Any, address: str) -> list[Post]:
    fields = "link,title,content,jetpack_featured_media_url,_links,_embedded"
    return [
        Post(
            _plain(post["title"]["rendered"]),
            post["link"],
            _soup(post["content"]["rendered"], post["link"]),
            _featured(post),
        )
        for post in _json(session, f"{address}&_embed=wp:featuredmedia&_fields={fields}")
    ]


def _blogger_page(session: Any, address: str) -> Any:
    """What was written on one page or post, out of the feed of the blog it is on."""
    link = urlsplit(address)
    if not (kind := BLOGGER_PAGE.match(link.path)):
        return None
    # An old link may name the country the blog was read from.
    host = re.sub(r"\.blogspot\..+$", ".blogspot.com", link.netloc)
    feed = (
        f"https://{host}/feeds/{'pages' if kind[1] else 'posts'}/default?alt=json&path={link.path}"
    )
    posts, _ = _blogger_posts(session, feed)
    return posts[0].body if posts else None


def _blogger_posts(session: Any, address: str) -> tuple[list[Post], int]:
    """The posts of one answer, and how many there are in all."""
    feed, posts = _json(session, address)["feed"], []
    for post in feed.get("entry") or []:
        link = next((link["href"] for link in post["link"] if link["rel"] == "alternate"), address)
        body = _soup((post.get("content") or {}).get("$t") or "", link)
        posts.append(Post(_plain(post["title"]["$t"]), link, body))
    return posts, int((feed.get("openSearch$totalResults") or {}).get("$t") or 0)


# -- pictures ------------------------------------------------------------------------------- #


def _all_covers(body: Any, in_chapter: bool = False) -> list[str]:
    found = []
    for picture in body.find_all("img"):
        address = next((str(picture[name]) for name in SOURCES if picture.get(name)), "")
        link = picture.find_parent("a", href=True)
        if not address or FURNITURE.search(f"{address} {picture.get('alt', '')}"):
            continue
        if link and FURNITURE.search(urlsplit(link["href"]).netloc):
            continue
        # In a chapter, a picture that leads to another page is a button for it.
        if link and in_chapter and not PICTURE.search(link["href"]):
            continue
        if _is_cover_shaped(picture, address):
            found.append(_full_size(address))
    return found


def _first_cover(body: Any) -> str:
    return next(iter(_all_covers(body)), "")


def _is_cover_shaped(picture: Any, address: str) -> bool:
    """Not small, and taller than it is wide, as far as the page says."""
    sizes = [re.findall(r"\d+", picture.get("data-orig-size") or "")]
    sizes.append([picture.get("data-original-width"), picture.get("data-original-height")])
    sizes.append([picture.get("width"), picture.get("height")])
    sizes += [match.groups() for size in SIZES if (match := size.search(address))]
    for size in sizes:
        if len(size) == 2 and all(str(side or "").isdigit() for side in size):
            width, height = int(size[0]), int(size[1])
            return width >= SMALLEST and height > width
    # One side alone still tells an icon.
    return not any(str(side or "").isdigit() and int(side) < SMALLEST for side in sizes[2])


def _full_size(address: str) -> str:
    """The picture as it was uploaded, not as the page shows it."""
    host = urlsplit(address).netloc
    if host.endswith("wordpress.com"):
        return address.partition("?")[0]
    if host.endswith(("googleusercontent.com", "blogspot.com")):
        address = re.sub(r"/(?:s\d+|w\d+-h\d+)[-\w]*/(?=[^/]+$)", "/s1600/", address)
        return re.sub(r"=(?:s\d+|w\d+)[-\w]*$", "=s1600", address)
    return address


def _featured(post: Any) -> str:
    media = ((post.get("_embedded") or {}).get("wp:featuredmedia") or [{}])[0]
    size = media.get("media_details") or {}
    width, height = size.get("width") or 0, size.get("height") or 0
    address = media.get("source_url") or ""
    if not address:  # A blog may keep its media to itself, and still name the picture and its size.
        address = post.get("jetpack_featured_media_url") or ""
        width, height = next(
            (map(int, match.groups()) for named in SIZES if (match := named.search(address))),
            (0, 0),
        )
    return address if height > width >= SMALLEST and not FURNITURE.search(address) else ""


def _shared(pictures: Any) -> str:
    """The picture most of the chapters carry, by its file name: a blog may upload it every time."""
    first, count, chapters = {}, Counter(), 0
    for found in pictures:
        chapters += 1
        names = {address.rpartition("/")[2]: address for address in found if address}
        count.update(names.keys())
        for name, address in names.items():
            first.setdefault(name, address)
    name, times = next(iter(count.most_common(1)), ("", 0))
    return first[name] if times > 1 and times * 2 > chapters else ""


# -- pages ---------------------------------------------------------------------------------- #


def _json(session: Any, address: str) -> Any:
    return json.loads(session.fetch("GET", address).text)


def _soup(markup: str, base: str) -> Any:
    """The markup with every link and picture address made whole."""
    soup = BeautifulSoup(markup, "html.parser")
    for tag in soup.find_all(["a", "img"]):
        for name in ("href", *SOURCES):
            if name in tag.attrs:
                tag[name] = _whole(base, tag[name])
    return soup


def _whole(base: str, address: str) -> str:
    try:
        return urljoin(base, address.strip())
    except ValueError:  # Not an address at all, which a hand-written post does contain.
        return ""


def _links(body: Any) -> set[str]:
    return {_path(link["href"]) for link in body.find_all("a", href=True)}


def _path(address: str) -> str:
    return unquote(urlsplit(address).path).strip("/").casefold()


def _plain(title: str) -> str:
    return re.sub(r"\W+", " ", unescape(re.sub(r"<[^>]+>", "", title))).strip().casefold()
