#!/usr/bin/env python3
"""Find out whether the search of a spec works, and work a `search` stage out where it does not.

A broken search answers like one that found nothing: a renamed field or a dropped class still gives
`200` and an empty page. So a search is only believed when it finds a novel the site is known to
have, and not when it is asked for a word that no novel has.

Where there is none, or it finds nothing, the site itself says how to ask it:

1. Its search box, the address it gives to search engines, or the ones every WordPress site has.
2. The title of the novel is searched for, and then the word that no novel has. A link to the novel
   that is only in the first answer is a result, and not a box with popular novels.
3. The rows are that link and those like it. A broader search shows them with other novels.

What was worked out is run as a spec before it is believed. It is still a guess, so what looks
doubtful is said in words for the person who reviews it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit

from bs4 import BeautifulSoup, Tag
from build_spec import dumped, selector_for, shape, urljoin_safe
from find_text import text_of
from repair_spec import _child, _plain, rewrite
from scraper.browser import RenderError
from scraper.exceptions import ScraperError
from scraper.failure import status_code
from sourcelib import Interpreter, Repository
from sourcelib.models import SearchResult
from sourcelib.net.protocol import Fetched, Fetcher
from sourcelib.net.scraper import ScraperFetcher, describe_failure
from sourcelib.repository import normalise_host
from sourcelib.spec.inherit import resolve_document
from sourcelib.spec.model import SourceSpec
from sourcelib.spec.parse import parse_yaml
from sourcelib.tools.draft import SharingFetcher
from sourcelib.tools.fixtures import KeptFetcher
from sourcelib.tools.trial import run_trial

ROOT = Path(__file__).resolve().parents[2]

#: No novel has this word, so what is found for it is found for anything.
NOWHERE = "zqxvjkw"
#: Ways of asking that are tried. Each one asks the site up to five times.
TRIES = 8
#: Seconds after which no other way is tried. A slow site would use up the time for the rest.
TIME_LIMIT = 240
#: The verdicts that say that somebody has to look at the search.
BROKEN = ("nothing", "others")

#: What may go from a website into a spec: the name of a field, its value, and a path.
NAME = re.compile(r"[A-Za-z_][\w.\[\]-]{0,40}", re.ASCII)
VALUE = re.compile(r"[\w .,:/+-]{1,60}")
PATH = re.compile(r"[\w/.~%+-]*", re.ASCII)
#: Fields that ask who somebody is.
PERSONAL = re.compile(r"mail|user|login|pass|phone|captcha|coupon", re.IGNORECASE)
SEARCHES = re.compile(r"^(?:q|s|k|wd|kw)$|search|query|key", re.IGNORECASE)
#: A value that is made for each visit, so that a spec has to read it from the form every time.
FRESH = re.compile(r"token|csrf|nonce", re.IGNORECASE)
#: Folders that hold novels, whatever the novel is called.
FOLDER = re.compile(
    r"(?:web-?|light-?)?novels?|series|stor(?:y|ies)|books?|fictions?|projects?|manga|titles?|info",
    re.IGNORECASE,
)


# --- Whether it works -----------------------------------------------------------------------------


@dataclass
class Known:
    """A novel the site has: its title, and the addresses it is known to be at."""

    title: str
    urls: list[str]

    def is_at(self, url: str) -> bool:
        return any(_leads_to(url, mine) for mine in self.urls)

    def matches(self, result: SearchResult) -> bool:
        """By its address, or by its name where the site has more than one address for a novel."""
        return self.is_at(result.url) or _like(result.title, self.title) >= 2


def _leads_to(url: str, novel: str) -> bool:
    one, other = urlsplit(url), urlsplit(novel)
    wanted = set(parse_qsl(other.query))
    if not (other.path.strip("/") or wanted):
        return False  # A front page is no novel.
    places = [unquote(parts.path).rstrip("/").lower() for parts in (one, other)]
    same = normalise_host(url) == normalise_host(novel) and places[0] == places[1]
    return same and wanted <= set(parse_qsl(one.query))


def _like(text: str, title: str) -> int:
    """3 where *text* is the title, 2 where only signs differ, 1 where one holds the other, else 0."""
    one, other = sorted((_plain(text), _plain(title)), key=len)
    if not one or one not in other:
        return 0
    if one == other:
        return 2 + (text.split() == title.split())
    return int(len(one) > 0.5 * len(other))


@dataclass
class Answer:
    """What came of a search.

    - `found`: the novel is among the results, so the search works.
    - `others`: there are results, and the novel is not one of them.
    - `nothing`: there are no results, or the site has no such page.
    - `refused`: the site or the network refused, which says nothing about the spec.
    - `none`: the spec has no search, and `off` where it says so itself.
    """

    verdict: str
    query: str = ""
    count: int = 0
    titles: list[str] = field(default_factory=list)
    detail: str = ""

    def describe(self) -> str:
        asked = f" for {self.query!r}" if self.query else ""
        shown = "".join(f"\n      {title[:80]}" for title in self.titles)
        detail = f"\n      {self.detail}" if self.detail else ""
        return f"search {self.verdict}{asked}, {self.count} results{shown}{detail}"


def queries(title: str) -> list[str]:
    """The title, then a shorter piece of it.

    A site that matches a whole phrase answers the first. One that matches word by word, or that has
    renamed the novel slightly since, answers a later one.
    """
    words = [word for word in re.split(r"\W+", title) if len(word) > 3]
    out = [title.strip()]
    if len(words) >= 2:
        out.append(" ".join(words[:2]))
    if words:
        out.append(max(words, key=len))
    return [q for q in dict.fromkeys(out) if q]


def refused(error: Exception) -> bool:
    """Whether the site or the network refused, and not the spec that asked for the wrong thing."""
    if (code := status_code(error)) is not None:
        return code in (401, 403, 429) or code >= 500
    # A browser that waited in vain for what the spec names did reach the page.
    return isinstance(error, (ScraperError, OSError)) and not isinstance(error, RenderError)


def ask(spec: SourceSpec, novel: Known, fetcher: Fetcher) -> Answer:
    """Search with *spec* for a novel the site has."""
    if spec.can_search is False:
        return Answer("off")
    if spec.search is None and not any(point.startswith("search.") for point in spec.hooks):
        return Answer("none")
    best = Answer("nothing")
    for query in queries(novel.title):
        try:
            results = Interpreter.load(spec, fetcher, root=ROOT).search(query)
        except Exception as error:
            why = " ".join(describe_failure(error))[:300]
            if refused(error):
                return Answer("refused", query, detail=why)
            best.detail = best.detail or f"{type(error).__name__}: {why}"
            continue
        titles = [result.title for result in results[:3]]
        if any(novel.matches(result) for result in results):
            return Answer("found", query, len(results), titles)
        if results and best.verdict == "nothing":
            best = Answer("others", query, len(results), titles)
    return best


# --- How the site is asked ------------------------------------------------------------------------


def forms(page: Fetched, place: str) -> Iterator[dict[str, Any]]:
    """The requests that the search boxes of a page make, the likeliest first.

    *place* is the address a spec can read the form from again.
    """
    soup = BeautifulSoup(page.text, "lxml")

    def likely(form: Tag) -> bool:
        said = " ".join(str(form.get(name)) for name in ("role", "action", "class", "id"))
        return "search" not in said.lower() and not form.select_one("input[type='search']")

    for form in sorted(soup.select("form"), key=likely):
        if request := _request(form, page.url, place):
            yield request


def nameless(page: Fetched) -> bool:
    """Whether a page has a search box that only a script knows how to use."""
    soup = BeautifulSoup(page.text, "lxml")
    return any(
        not (box.get("name") and (form := box.find_parent("form")) and form.get("action"))
        and "search" in f"{box.attrs} {box.parent.attrs}".lower()
        for box in soup.select("input")
    )


def _request(form: Tag, base: str, place: str) -> dict[str, Any] | None:
    if form.select_one("input[type='password'], input[type='email'], input[type='file'], textarea"):
        return None
    boxes = [
        str(box["name"])
        for box in form.select("input[name]")
        if str(box.get("type") or "text").lower() in ("text", "search")
    ]
    boxes = [name for name in boxes if NAME.fullmatch(name) and not PERSONAL.search(name)]
    if len(boxes) > 1:  # Such as a box for the title and one for the author.
        boxes = [name for name in boxes if SEARCHES.search(name)]
    where = _address(urljoin_safe(base, form.get("action") or base), base)
    if not boxes or where is None or (where != place and where == _address(base, base)):
        return None  # Without an address of its own a script reads it, and this page is a novel's.
    box, others = boxes[0], _others(form)
    if any(FRESH.search(name) or re.fullmatch(r"[\w+/=-]{20,}", v) for name, v in others.items()):
        return {"get": place, "form": selector_for(form), "payload": {box: "{query}"}}
    others = {n: v for n, v in others.items() if NAME.fullmatch(n) and VALUE.fullmatch(v)}
    if str(form.get("method")).lower() == "post":
        return {"post": where, "payload": {box: "{query}", **others}}
    rest = f"&{urlencode(others)}" if others else ""
    return {"get": f"{where}?{quote(box, safe='')}={{query|urlencode_plus}}{rest}"}


def _others(form: Tag) -> dict[str, str]:
    """What the form sends besides the words: hidden fields, and choices as they are set."""
    found = {}
    for node in form.select("input[type='hidden'][name], input[checked][name], select[name]"):
        if node.name == "select":
            node = node.select_one("option[selected]") or node.select_one("option") or node
            name = str(node.find_parent("select")["name"]) if node.name == "option" else ""
        else:
            name = str(node["name"])
        if name and (value := str(node.get("value") or "").strip()):
            found[name] = value
    return found


def _address(url: str, base: str) -> str | None:
    """*url* without its query, as a spec writes it, or None where it is not the site's own."""
    host, own, path = normalise_host(url), normalise_host(base), quote(urlsplit(url).path, "/%~+")
    if not url or not PATH.fullmatch(path):
        return None
    if host == own:
        return f"{{origin}}{path or '/'}"
    return f"https://{host}{path or '/'}" if host.endswith(f".{own}") else None


def announced(page: Fetched) -> Iterator[dict[str, Any]]:
    """The address a site gives to search engines, as a `SearchAction`."""
    soup = BeautifulSoup(page.text, "lxml")
    for script in soup.select("script[type='application/ld+json']"):
        try:
            data = json.loads(script.get_text())
        except ValueError:
            continue
        for target in _targets(data):
            before, *after = re.split(r"\{[^{}]*\}", target)
            where = _address(before.partition("?")[0], page.url)
            if len(after) != 1 or where is None:
                continue
            asked, end = before.partition("?")[2], after[0]
            if re.fullmatch(r"[\w=&.%+-]*", asked + end, re.ASCII):
                filled = "?" + asked + "{query|urlencode_plus}" if asked else "{query|urlencode}"
                yield {"get": f"{where}{filled}{end}"}


def _targets(data: Any) -> Iterator[str]:
    if isinstance(data, list):
        for item in data:
            yield from _targets(item)
    elif isinstance(data, dict):
        if data.get("@type") == "SearchAction":
            target = data.get("target")
            target = target[0] if isinstance(target, list) and target else target
            target = target.get("urlTemplate") if isinstance(target, dict) else target
            if isinstance(target, str):
                yield target
        for value in data.values():
            yield from _targets(value)


def wordpress(page: Fetched) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """How every WordPress site can be asked: requests for a page, and whole stages for its API."""
    link = BeautifulSoup(page.text, "lxml").select_one("link[rel='https://api.w.org/']")
    api = _address(urljoin_safe(page.url, link.get("href")), page.url) if link else None
    if api is None or not api.endswith("/wp-json/"):
        return [], []
    found = {
        "request": {
            "get": f"{api}wp/v2/search?search={{query|urlencode}}&per_page=20&_fields=title,url,subtype"
        },
        "json": "$",
        "fields": {
            "title": {"json": "title", "pipe": ["parse_html", "text", "trim"]},
            "url": {"json": "url"},
            "info": {"json": "subtype"},
        },
    }
    # A blog often has no page for a novel, only a category or a tag with its chapters.
    lists = [
        resolve_document({"extends": f"base/{name}.yaml"}, ROOT)["search"]
        for name in ("wpcategory", "wptag")
    ]
    return [{"get": "{origin}/?s={query|urlencode_plus}"}], [found, *lists]


def search_page(page: Fetched) -> str | None:
    """The page a site has for its search, where the box is not on every page."""
    for anchor in BeautifulSoup(page.text, "lxml").select("a[href]"):
        url = urljoin_safe(page.url, anchor["href"])
        parts = urlsplit(url)
        own = normalise_host(url) == normalise_host(page.url)
        if own and not parts.query and re.search(r"/[a-z-]*search[a-z-]*(?:\.\w+)?/?$", parts.path):
            return url
    return None


# --- What it answers ------------------------------------------------------------------------------


@dataclass
class Rows:
    """The results on a page: what picks a row, and what picks the link inside it."""

    css: str
    title: dict[str, Any]
    #: Nothing where the row is the link.
    link: str = ""
    count: int = 0
    strays: int = 0
    repeats: int = 0
    likeness: int = 0

    def read(self, page: BeautifulSoup, base: str) -> list[tuple[Tag, str]]:
        found = []
        for row in page.select(self.css):
            anchor = row.select_one(self.link) if self.link else row
            if anchor and (url := urljoin_safe(base, anchor.get("href") or "")):
                found.append((row, url))
        return found

    def stage(self, request: dict[str, Any]) -> dict[str, Any]:
        url = {"css": self.link, "attr": "href"} if self.link else {"attr": "href"}
        return {
            "request": request,
            "css": self.css,
            "fields": {"title": self.title, "url": url},
        }

    @property
    def order(self) -> tuple[Any, ...]:
        rough = (self.repeats > 0, self.strays > 0, -self.likeness, bool(self.link))
        # A heading or a name such as `novel-title` outlives a design. A picture's text may be cut.
        says = re.search(r"\bh[1-6]\b|title|name", self.css) is not None
        named = re.search(r"[#.]", self.css) is not None
        return (*rough, -self.count, "attr" in self.title, not says, not named, len(self.css))


def results_in(pages: list[Fetched], nowhere: Fetched | None, novel: Known) -> Rows | None:
    """The rows of *pages* that are results.

    The first page is the answer to the novel's title, and *nowhere* the one to a word that no novel
    has.
    """
    soups = [(BeautifulSoup(page.text, "lxml"), page.url) for page in pages]
    empty = (BeautifulSoup(nowhere.text, "lxml"), nowhere.url) if nowhere else None
    first, base = soups[0]
    anchors = [a for a in first.select("a[href]") if novel.is_at(urljoin_safe(base, a["href"]))]
    slugs = [slug for url in novel.urls if len(slug := urlsplit(url).path.strip("/")) > 5]
    slugs = [slug.rsplit("/", 1)[-1].lower() for slug in slugs]
    found = []
    for rows in _candidates(anchors, novel):
        # One spec serves every novel, so neither a number nor the name of this one may be in it.
        if re.search(r"\d{3}|#[\w-]*\d", rows.css) or any(s in rows.css.lower() for s in slugs):
            continue
        if "#" in rows.css.rpartition(" ")[2]:
            continue  # An `id` is one element, and there is a row for each result.
        if weighed := _weigh(rows, soups, empty, novel):
            found.append(weighed)
    return min(found, key=lambda rows: rows.order, default=None)


def _candidates(anchors: list[Tag], novel: Known) -> Iterator[Rows]:
    seen = set()
    for anchor in anchors[:6]:
        for row in [anchor, *_around(anchor, novel)]:
            title = title_in(row, novel.title)
            if title is None:
                continue
            link = "" if row is anchor else "a[href]"
            for css in _selectors(row):
                if (css, link) not in seen:
                    seen.add((css, link))
                    yield Rows(css, title[0], link, likeness=title[1])


def _around(anchor: Tag, novel: Known) -> list[Tag]:
    """The boxes around a link that hold nothing else, for a title that stands beside its link."""
    found = []
    for parent in list(anchor.parents)[:5]:
        links = [str(a["href"]) for a in parent.select("a[href]")]
        first = str(anchor["href"])
        if parent.name in ("body", "html", "[document]") or links[0] != first:
            break
        if any(link != first and shape(link) == shape(first) for link in links):
            break  # It holds other novels as well.
        found.append(parent)
    return found


def _selectors(row: Tag) -> Iterator[str]:
    own = selector_for(row)
    end = "[href]" if row.name == "a" else ""
    names = list(dict.fromkeys([own, row.name])) if row.name == "a" else [own]
    plain = "" if row.select_one("img") or not end else ":not(:has(img))"
    for name in names:
        for extra in dict.fromkeys(["", plain]):
            if "." in name:
                yield f"{name}{end}{extra}"
            for parent in list(row.parents)[:7]:
                if parent.name in ("body", "html", "[document]"):
                    break
                yield f"{selector_for(parent)} {name}{end}{extra}"


def title_in(row: Tag, title: str) -> tuple[dict[str, Any], int] | None:
    """Where in a row the title is, and how alike it is."""
    places: list[tuple[int, dict[str, Any]]] = [
        (_like(text_of(row), title), {}),
        (_like(str(row.get("title") or ""), title), {"attr": "title"}),
    ]
    for child in row.find_all(True):
        css = selector_for(child)
        if css != "*" and row.select_one(css) is child:
            places.append((_like(text_of(child), title), {"css": css}))
            for attr in ("title", "alt"):
                if child.get(attr):
                    places.append((_like(str(child[attr]), title), {"css": css, "attr": attr}))
    alike, place = max(places, key=lambda found: found[0])
    return (place, alike) if alike else None


def _weigh(
    rows: Rows,
    soups: list[tuple[BeautifulSoup, str]],
    empty: tuple[BeautifulSoup, str] | None,
    novel: Known,
) -> Rows | None:
    """*rows* with how good they are, or nothing where they are no results."""
    for narrow in range(2):
        found = [[url for _, url in rows.read(*soup)] for soup in soups]
        mine = [url for url in found[0] if novel.is_at(url)]
        always = {url for _, url in rows.read(*empty)} if empty else set()
        if not mine or always & {url for urls in found for url in urls}:
            return None  # A box with popular novels has some of them whatever is asked.
        distinct = {url.split("#")[0].rstrip("/") for urls in found for url in urls}
        alike = {url for url in distinct if _same_kind(url, mine[0])}
        rows.count, rows.strays = len(distinct), len(distinct) - len(alike)
        rows.repeats = max(len(urls) - len(set(urls)) for urls in found)
        only = _only(mine[0], alike, distinct - alike)
        if not rows.strays or narrow or not only:
            break
        # Chapters, authors or tags are among them, and the address tells them apart.
        if rows.link:
            rows.link = f"a{only}"
        else:
            rows.css = rows.css.replace("[href]", only)
    if rows.link and rows.count == 1:
        return None  # With one result, nothing shows that this is a row and not the whole list.
    return rows if rows.strays <= rows.count / 4 else None


def _same_kind(url: str, novel: str) -> bool:
    if shape(url) == shape(novel):
        return True
    folders = [urlsplit(u).path.rstrip("/").rpartition("/")[0] for u in (url, novel)]
    return folders[0] == folders[1] and not re.search(r"ch(?:ap(?:ter)?)?[-_/]?\d|chapter", url)


def _only(novel: str, alike: set[str], strays: set[str]) -> str:
    """What a selector has to ask of an address, so that it is a novel's."""
    folders = urlsplit(novel).path.strip("/").split("/")[:-1]
    named = [f for f in folders if FOLDER.fullmatch(f)]
    if len(alike) > 1:  # With one novel alone, the folder may be its own.
        named += [f for f in folders if re.fullmatch(r"[a-z-]{2,}", f)]
    for folder in named:
        if not any(f"/{folder}/" in url for url in strays):
            return f"[href*='/{folder}/']"
    if strays and all("chapter" in url for url in strays) and "chapter" not in "".join(alike):
        return "[href]:not([href*='chapter'])"
    return ""


# --- Working it out -------------------------------------------------------------------------------


class Keeping:
    """Remembers the last page, which is the one the rows are read from."""

    def __init__(self, inner: Fetcher) -> None:
        self.inner = inner
        self.last: Fetched | None = None

    def fetch(self, method: str, url: str, **options: Any) -> Fetched:
        self.last = self.inner.fetch(method, url, **options)
        return self.last

    def render(self, url: str, *, wait_for: str | None = None) -> Fetched:
        self.last = self.inner.render(url, wait_for=wait_for)
        return self.last


@dataclass
class Looked:
    """The spec as it is now, how its search did, and what to tell the reviewer."""

    text: str
    answer: Answer
    #: What was done to the spec, in our own words, and what to look at. The log may quote the site.
    changes: list[str] = field(default_factory=list)
    doubts: list[str] = field(default_factory=list)
    log: list[str] = field(default_factory=list)


class Finder:
    """One spec, one novel of its site, and what the site answers."""

    def __init__(self, path: Path, url: str, fetcher: Fetcher, text: str, title: str = "") -> None:
        self.path, self.text = path, text
        self.fetcher = SharingFetcher(fetcher)  # The same search is asked for more than once here.
        self.fetcher.may_render = True
        self.own = parse_yaml(text)
        self.whole = Repository(ROOT).raw(path, text)
        self.novel = Known(title, [url])
        self.doubts: list[str] = []
        self.log: list[str] = []
        #: How far the stage worked out last is from one to be sure of. 0 is one without a fault.
        self.faults = 0
        #: The site was asked, and refused.
        self.refused = ""

    def read_novel(self) -> None:
        """The title as the spec reads it, and the other addresses its page gives itself."""
        [url] = self.novel.urls
        if not self.novel.title:
            options = {"root": ROOT, "text": self.text, "sample": 0, "toc_pages": 1}
            trial = run_trial(self.path, url, self.fetcher, **options)
            self.novel.title = str(trial.summary.get("title") or "")
        if page := self.page(url):
            soup = BeautifulSoup(page.text, "lxml")
            named = [
                soup.select_one("link[rel='canonical']"),
                soup.select_one("[property='og:url']"),
            ]
            links = [str(node.get("href") or node.get("content") or "") for node in named if node]
            self.novel.urls += [page.url, *(urljoin_safe(page.url, link) for link in links if link)]

    def page(self, url: str) -> Fetched | None:
        try:
            return self.fetcher.fetch("GET", url)
        except Exception as error:
            self.log.append(f"could not open {url}: {describe_failure(error)[0]}")
            return None

    def ask(self, text: str) -> Answer:
        return ask(Repository(ROOT).read(self.path, text), self.novel, self.fetcher)

    def run(self, stage: dict[str, Any], query: str) -> tuple[list[SearchResult], Fetched | None]:
        """Search with *stage* and nothing of the spec's own search."""
        hooks = {k: v for k, v in (self.whole.get("hooks") or {}).items() if k[:7] != "search."}
        text = dumped({**self.whole, "hooks": hooks, "search": stage})
        kept = Keeping(self.fetcher)
        spec = Repository(ROOT).read(self.path, text)
        return Interpreter.load(spec, kept, root=ROOT).search(query), kept.last

    def ways(self) -> Iterator[dict[str, Any]]:
        """Stages to try. One that has no rows yet asks for a page, and they are looked for there."""
        [origin] = re.findall(r"^https?://[^/]+", str(self.whole["base_url"]))
        first = self.page(self.novel.urls[0])
        pages = [first] if first else []
        front = "{origin}/"
        boxes = [{"request": request} for page in pages for request in forms(page, front)]
        yield from boxes
        if not boxes:
            linked = search_page(first) if first else None
            for url in filter(None, (linked, f"{origin}/")):
                if page := self.page(url):
                    pages.append(page)
                    place = _address(page.url, f"{origin}/") or front
                    yield from ({"request": request} for request in forms(page, place))
        for page in pages:
            yield from ({"request": request} for request in announced(page))
        for page in pages[:1]:
            requests, stages = wordpress(page)
            yield from ({"request": request} for request in requests)
            yield from stages
        if not boxes and any(nameless(page) for page in pages):
            for name in ("keyword", "q"):  # What the sites here that have such a box answer to.
                yield {"request": {"get": f"{{origin}}/search?{name}={{query|urlencode_plus}}"}}

    def work_out(self) -> dict[str, Any] | None:
        """A stage that finds the novel, or None. The first one without a fault is taken."""
        tried: list[Any] = []
        found: list[tuple[int, dict[str, Any], list[str]]] = []
        began = time.monotonic()
        for way in self.ways():
            if way in tried:
                continue
            if len(tried) == TRIES or time.monotonic() - began > TIME_LIMIT:
                self.log.append("stopped here, though there are other ways to try")
                break
            tried.append(way)
            asked = str(way["request"].get("get") or way["request"].get("post"))
            self.log.append(f"tried  {asked}")
            try:
                stage = self.api(way) if "fields" in way else self.rows(way["request"])
            except Exception as error:
                self.log.append(f"       {' '.join(describe_failure(error))[:300]}")
                if refused(error):
                    self.refused = asked
                    break  # Each try makes such a site trust this address a little less.
                continue
            if stage:
                found.append((self.faults, stage, self.doubts))
                if not self.faults:
                    break
        if not tried:
            self.log.append("no search box found")
        _, stage, self.doubts = min(found, key=lambda way: way[0], default=(0, None, []))
        return stage

    def rows(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """The stage for a request that answers with a page."""
        probe = {
            "request": request,
            "css": "a[href]",
            "fields": {"title": {}, "url": {"attr": "href"}},
        }
        asked = queries(self.novel.title)
        for at, query in enumerate(asked):
            links, page = self.run(probe, query)
            if page is None or self.novel.is_at(page.url):
                continue  # The only result is opened at once, and that page is no list.
            if not links:
                self.log.append("       answers without links, so a script may build the page")
                return None
            if not any(self.novel.is_at(link.url) for link in links):
                continue
            broader = [self.maybe(probe, other) for other in asked[at + 1 :][-1:]]
            pages = [page, *(p for p in broader if p and not self.novel.is_at(p.url))]
            nowhere = self.maybe(probe, NOWHERE)
            found = results_in(pages, nowhere, self.novel)
            if found is None:
                self.log.append("       links to the novel, but not in a list of results")
                return None
            self.log.append(f"       {found.count} results  {found.css}")
            self.doubt(found)
            if nowhere is None:
                self.faults += 2
                self.doubts.append("The results may be a box that is there whatever is asked")
            return found.stage(request)
        self.log.append("       the novel is not in the answer")
        return None

    def maybe(self, stage: dict[str, Any], query: str) -> Fetched | None:
        """The answer to one more search.

        Some sites say `404` where nothing is found, on a page that is otherwise like the others.
        """
        try:
            return self.run(stage, query)[1]
        except Exception as error:
            if refused(error):
                raise
            said = getattr(getattr(error, "response", None), "text", "")
            return Fetched(self.novel.urls[0], said, {}, 404) if said else None

    def doubt(self, found: Rows) -> None:
        self.faults = 4 * bool(found.repeats) + 2 * bool(found.strays) + (found.count == 1)
        self.doubts = []
        if found.count == 1:
            self.doubts.append("The search only ever found this novel, so try it with another")
        if found.strays:
            self.doubts.append(f"{found.strays} of the search results may not be novels")
        if found.repeats:
            self.doubts.append("The search may give a novel more than once")
        if found.likeness < 2:
            self.doubts.append("The titles of the search results may have something added to them")

    def api(self, stage: dict[str, Any]) -> dict[str, Any] | None:
        """The stage for a WordPress API, which answers with rows that are known."""
        for query in queries(self.novel.title):
            results, _ = self.run(stage, query)
            mine = next((r for r in results if self.novel.is_at(r.url)), None)
            if mine is None:
                continue
            self.doubts, self.faults = [], 0
            if "wp/v2/search" not in stage["request"]["get"]:
                return stage
            # The kind of page a novel is. Chapters are nearly always posts, so where the novel is
            # one as well, nothing tells them apart.
            if mine.info == "post" or not re.fullmatch(r"[\w-]+", mine.info, re.ASCII):
                break
            if mine.info == "page":
                self.doubts.append("The search finds other pages of the site as well as novels")
                self.faults = 2
            where = stage["request"]["get"].replace(",subtype", f"&subtype={mine.info}")
            fields = {key: how for key, how in stage["fields"].items() if key != "info"}
            return {"request": {"get": where}, "json": "$", "fields": fields}
        self.log.append("       the novel is not in the answer")
        return None

    def look(self, add: bool = True) -> Looked:
        """Try the search, and work one out where it finds nothing or, with *add*, is missing."""
        self.read_novel()
        if not self.novel.title:
            return Looked(self.text, Answer(""), log=["the title was not read, so nothing to find"])
        answer = self.ask(self.text)
        self.log.append(answer.describe())
        if answer.verdict in BROKEN or (add and answer.verdict == "none"):
            hooks = [k for k in self.whole.get("hooks") or {} if k.startswith("search.")]
            if hooks:
                self.log.append("Python reads this search, so nothing else was tried")
            elif stage := self.work_out():
                text = with_search(self.text, self.own, stage, ROOT)
                after = self.ask(text)
                self.log.append(after.describe())
                if after.verdict == "found":
                    had = answer.verdict != "none"
                    change = "Searches the site in another way" if had else "Adds a search"
                    look = "The search was worked out by rules, so try it with another title"
                    return Looked(text, after, [change], [look, *self.doubts], self.log)
        return Looked(self.text, answer, doubts=self.doubts_about(answer), log=self.log)

    def doubts_about(self, answer: Answer) -> list[str]:
        refusing = "The site refused the search from here, so it is not known to work"
        if answer.verdict == "refused":
            return [refusing]
        if answer.verdict == "none":
            if self.refused:
                return ["The site refused the search from here, so none was added"]
            if any(line.startswith("tried") for line in self.log):
                return ["The site seems to have a search, and this source has none"]
            return []
        return {
            "nothing": ["The search finds nothing. Repair it, or set can_search to false"],
            "others": ["The search gives results, but not this novel"],
        }.get(answer.verdict, [])


def with_search(text: str, own: dict[str, Any], stage: dict[str, Any], root: Path) -> str:
    """*text* with *stage* as its search, so that nothing is left of the one in its base."""
    base = resolve_document({k: v for k, v in own.items() if k == "extends"}, root)
    said = _child(base.get("search"), stage)
    # The format has no way to take a field out of a row, but an empty one reads nothing.
    for name, how in (said.get("fields") or {}).items():
        said["fields"][name] = "" if how is None else how
    if not said:  # The base has it already.
        return rewrite(text, own, {key: value for key, value in own.items() if key != "search"})
    if "search" in own:
        return rewrite(text, own, own | {"search": said})
    # Before the stages, as people write it, and with the comment above the first one left there.
    lines = text.rstrip("\n").splitlines(keepends=True)
    lines[-1] = lines[-1].rstrip("\n") + "\n"
    at = next(
        (i for i, line in enumerate(lines) if re.match(r"(?:novel|toc|chapter):", line)), len(lines)
    )
    while 0 < at < len(lines) and lines[at - 1].startswith("#"):
        at -= 1
    airy = any(not line.strip() for line in lines)
    block = dumped({"search": said})
    if airy:
        block = f"{block}\n" if at < len(lines) else f"\n{block}"
    after = "".join([*lines[:at], block, *lines[at:]])
    return after if parse_yaml(after) == own | {"search": said} else dumped(own | {"search": said})


def look_for_search(
    path: Path, url: str, fetcher: Fetcher, text: str, *, add: bool = True, title: str = ""
) -> Looked:
    """What to do about the search of a spec. It never costs the rest of a draft or a fix."""
    try:
        return Finder(path, url, fetcher, text, title).look(add)
    except Exception as error:
        print(f"the search could not be looked at: {error!r}", file=sys.stderr)
        return Looked(text, Answer(""), log=[f"the search could not be looked at: {error}"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("spec", type=Path, help="specs/<host>.yaml")
    parser.add_argument("url", help="A novel on that host")
    parser.add_argument("--title", default="", help="Its title. Read from its page without this")
    parser.add_argument("--check", action="store_true", help="Only say whether the search works")
    parser.add_argument("--save", action="store_true", help="Write what was worked out to the spec")
    parser.add_argument("--json", action="store_true", help="With --check: print JSON")
    parser.add_argument("--pages", type=Path, metavar="FILE", help="The file `try --pages` keeps")
    options = parser.parse_args()

    path = options.spec.resolve()
    text = path.read_text(encoding="utf-8")
    pace = Repository(ROOT).pace(path)
    with ScraperFetcher(origin=pace.origin, rate_limit=pace.rate_limit) as live:
        fetcher = KeptFetcher(live, options.pages) if options.pages else live
        finder = Finder(path, options.url, fetcher, text, options.title)
        try:
            if options.check:
                if not options.title:
                    finder.read_novel()
                answer = finder.ask(text) if finder.novel.title else Answer("")
                print(json.dumps(asdict(answer)) if options.json else answer.describe())
                return int(answer.verdict in BROKEN)
            looked = finder.look()
        finally:
            if options.pages:
                fetcher.save()

    print("\n".join(looked.log))
    for doubt in looked.doubts:
        print(f"look: {doubt}")
    if looked.text != text:
        if options.save:
            path.write_text(looked.text, encoding="utf-8")
            print(f"\nsaved: {options.spec}")
        else:
            print(f"\n{dumped({'search': parse_yaml(looked.text)['search']})}")
            print("Run this again with --save to write it to the spec")
    return int(looked.answer.verdict != "found")


if __name__ == "__main__":
    raise SystemExit(main())
