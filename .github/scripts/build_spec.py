"""Write a first spec for a site that no base reads, from the pages themselves.

Every step is a rule, and every rule can be wrong, so nothing here is taken on trust. The spec is
run before it is returned, and what looks doubtful is said in words for the person who reviews it.

1. Links are grouped by the element around them. The chapters are the group whose links share one
   kind of address and carry numbers. A menu, a list of tags or a "Start reading" button does not.
2. Three chapters are opened, and the element that holds the most text in all of them is the body.
3. The spec is written, run on the same pages, and its chapters are searched for menus and labels.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlsplit

import yaml
from bs4 import BeautifulSoup, Tag
from check_recordings import look
from find_text import PLAIN, best_element, is_prose, readable, selector_for, text_of
from sourcelib import Interpreter, Repository
from sourcelib.core.urls import normalise_host, origin_of
from sourcelib.net.protocol import Fetcher
from sourcelib.net.scraper import describe_failure
from sourcelib.tools.trial import Trial, run_trial

#: Lists whose chapters are opened. Each one asks the site for up to three pages.
TRIES = 3
#: The least a list has to look like chapters before its links are opened. Menus stay under it.
LIKELY = 1.5
#: Lists named in the report when nothing works.
SHOWN = 4
#: Shorter than this is a notice or a locked chapter.
READABLE = 400

#: Text a reader never sees. Some sites mix it into the story to spoil a copy.
HIDDEN = ["[style*='font-size:0']", "[style*='font-size: 0']", "[style*='display:none']"]
HIDDEN += ["[style*='display: none']"]
#: What a site calls a chapter only some readers may open.
LOCKED = re.compile(
    r"(?:^|[-_.])(?:un)?(?:lock(?:ed)?|premium|coins?|vip|paid)(?:$|[-_.])", re.IGNORECASE
)
#: How a page says how many chapters there are.
STATED = re.compile(
    r"(\d[\d,.]*)\s*(?:chapters?\b|chapitres?\b|cap[ií]tulos?\b|bölüm|глав|章)", re.IGNORECASE
)
#: Headings that name a part of the page, not the novel.
PARTS = re.compile(r"(?:table of )?contents?|chapters?|目录|目錄", re.IGNORECASE)
#: Addresses that lead to other lists, never to a chapter.
ELSEWHERE = re.compile(
    r"/(?:tags?|genres?|category|categories|authors?|users?|profile|search|login|register"
    r"|rankings?|download|comments?|page)(?:/|$)",
    re.IGNORECASE,
)
DATED = re.compile(
    r"\d{4}[-/.年]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\bago\b|前$"
    r"|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}\b",
    re.IGNORECASE,
)


@dataclass
class Links:
    """One group of links on the novel's page."""

    selector: str
    rows: list[tuple[str, str]]
    #: Links to a chapter that is in the list already.
    repeats: int = 0
    #: Links that share the commonest kind of address, and how much like chapters they look.
    alike: int = 0
    score: float = 0.0
    numbers: list[int] = field(default_factory=list)
    #: Rows left out because the site marks them as locked.
    locked: int = 0
    titled: bool = False

    @property
    def newest_first(self) -> bool:
        pairs = list(zip(self.numbers, self.numbers[1:], strict=False))
        return sum(b < a for a, b in pairs) > len(pairs) / 2

    def describe(self) -> str:
        first, last = self.rows[0][0], self.rows[-1][0]
        return f"{len(self.rows)} links  {self.selector}\n      {first[:60]!r} to {last[:60]!r}"


@dataclass
class Built:
    """What came of it. `text` is the spec, and is empty when no list led to chapters."""

    text: str = ""
    trial: Trial | None = None
    #: For the reviewer, in our own words: nothing here repeats what the site wrote.
    doubts: list[str] = field(default_factory=list)
    lists: list[Links] = field(default_factory=list)
    #: What happened, for the log. This may quote the site.
    log: list[str] = field(default_factory=list)
    #: Chapter pages that could not be opened, and that were.
    failed: int = 0
    opened: int = 0

    @property
    def ok(self) -> bool:
        return bool(self.text and self.trial and self.trial.ok)


def build(url: str, fetcher: Fetcher, root: Path) -> Built:
    page = fetcher.fetch("GET", url)
    soup = BeautifulSoup(page.text, "lxml")
    result = Built(lists=chapter_lists(soup, page.url))
    for links in result.lists[:TRIES]:
        if links.score < LIKELY:
            break
        result.log.append(f"tried  {links.describe()}")
        body = chapter_body(links, fetcher, result)
        if body is None:
            result.log.append("      no chapter text found behind these links")
            continue
        origin = origin_of(page.url) or origin_of(url)
        text = write(origin, soup, links, *body)
        path = Repository(root).spec_path(normalise_host(origin))
        trial = run_trial(path, url, fetcher, root=root, text=text)
        if not trial.ok:
            result.log.append(f"      the spec failed: {trial.error or 'a field found nothing'}")
            continue
        result.text, result.trial = text, trial
        result.doubts = doubts(soup, page.url, links)
        result.doubts += chapter_doubts(path, url, fetcher, root, text, trial, result)
        break
    return result


# --- The chapter list ---------------------------------------------------------------------------


def chapter_lists(
    soup: BeautifulSoup, base: str, kinds: frozenset[str] = frozenset()
) -> list[Links]:
    """Groups of links that could be the chapters, the likeliest first.

    *kinds* are the kinds of address the chapters of this site are known to have. Where a group has
    one of them, the groups that do not are left out.
    """
    home = normalise_host(base)
    groups: dict[str, dict[str, str]] = {}
    for anchor in soup.select("a[href]"):
        url = _address(anchor, base)
        if not url:
            continue
        title = text_of(anchor)
        names = {"a", own := selector_for(anchor)}
        if "." in own:
            groups.setdefault(f"{own}[href]", {}).setdefault(url, title)
        for parent in list(anchor.parents)[:7]:
            if parent.name in ("body", "html", "[document]"):
                break
            for name in names:
                if "#" not in name:
                    group = groups.setdefault(f"{selector_for(parent)} {name}[href]", {})
                    group.setdefault(url, title)

    if any(kind(url, base) in kinds for group in groups.values() for url in group):
        groups = {s: g for s, g in groups.items() if _mostly(kinds, g, base)}

    alike: dict[frozenset[str], list[Links]] = {}
    for selector, group in groups.items():
        # The groups that hold the same chapters are one list, with more or fewer other links.
        common = Counter(shape(url) for url in group).most_common(1)[0][0]
        key = frozenset(url for url in group if shape(url) == common)
        # A blog that moved may still link to its old address, so a known kind counts as well.
        first = next(iter(key))
        if len(key) > 1 and (normalise_host(first) == home or kind(first, base) in kinds):
            links = Links(selector, [(title, url) for url, title in group.items()])
            alike.setdefault(key, []).append(weigh(links, base))

    # Grouping went by the nearest elements. The selector itself may find more, so ask it.
    found = []
    lists = sorted(alike.values(), key=lambda same: -max(links.score for links in same))
    for same in lists[: TRIES + SHOWN]:
        asked = [_ask(soup, links, base) for links in sorted(same, key=_tidiness)[:3]]
        if best := min((links for links in asked if links), key=_tidiness, default=None):
            best = _only(soup, best, base, kinds)
            found.append(_open_to_all(soup, best, base))
    return sorted(found, key=lambda links: -links.score)


def _ask(soup: BeautifulSoup, links: Links, base: str) -> Links | None:
    rows = _rows(soup, links.selector, base)
    selector, repeats = _once_each(soup, links.selector, rows, base)
    rows = _rows(soup, selector, base)
    if len(rows) < 2:
        return None
    return weigh(Links(selector, rows, repeats), base)


def _mostly(kinds: frozenset[str], group: dict[str, str], base: str) -> bool:
    return sum(kind(url, base) in kinds for url in group) > len(group) / 2


def _only(soup: BeautifulSoup, links: Links, base: str, kinds: frozenset[str]) -> Links:
    """*links* without a button that leads nowhere, and without what is known to be no chapter."""
    selector = links.selector
    hrefs = [str(anchor["href"]).strip().lower() for anchor in soup.select(selector)]
    for start in ("#", "javascript:"):
        if any(href.startswith(start) for href in hrefs):
            selector += f":not([href^='{start}'])"
    known = {url for _, url in links.rows if kind(url, base) in kinds}
    if known and len(known) < len(links.rows):
        # What only the chapters have in their address: a folder such as `/chapter/`, or the site
        # itself. A folder with the name of this novel would find nothing for the next one.
        mine = urlsplit(base).path.split("/")
        folders = urlsplit(next(iter(known))).path.split("/")[:-1]
        parts = [f"/{f}/" for f in folders if re.fullmatch(r"[a-z-]{2,}", f) and f not in mine]
        for part in (*parts, f"//{urlsplit(base).netloc}/"):
            narrower = f"{selector}[href*='{part}']"
            left = {url for _, url in _rows(soup, narrower, base)}
            if known <= left and len(left) < len(links.rows):
                selector = narrower
                break
    if selector == links.selector:
        return links
    return weigh(Links(selector, _rows(soup, selector, base), links.repeats), base)


def _address(anchor: Tag, base: str) -> str:
    """Where a link leads, or nothing when that is this page or no page."""
    url = urljoin_safe(base, anchor["href"]).split("#")[0]
    return "" if url.rstrip("/") == base.rstrip("/") else url


def _once_each(
    soup: BeautifulSoup, selector: str, rows: list[tuple[str, str]], base: str
) -> tuple[str, int]:
    """*selector*, narrowed until it finds each chapter once. A row often links to it twice."""
    repeats = _count(soup, selector, base) - len(rows)
    if not repeats:
        return selector, 0
    around, _, own = selector.rpartition(" ")
    if not around:
        return selector, repeats
    wanted = {url for _, url in rows}
    for narrower in (
        f"{around} td:first-of-type {own}",
        f"{around} li {own}:first-of-type",
        f"{around} {own}:first-of-type",
    ):
        found = _rows(soup, narrower, base)
        if {url for _, url in found} == wanted and _count(soup, narrower, base) == len(found):
            return narrower, 0
    return selector, repeats


def _open_to_all(soup: BeautifulSoup, links: Links, base: str) -> Links:
    """*links* without the rows the site marks as locked.

    A mark that every row has says nothing: it is a part of the page that is the same for all.
    """
    rows = soup.select(links.selector)
    marks: Counter[str] = Counter()
    for row in rows:
        names = {f".{c}" for c in row.get("class") or [] if LOCKED.search(c)}
        for child in row.find_all(True):
            names |= {f":has(.{c})" for c in child.get("class") or [] if LOCKED.search(c)}
            if re.fullmatch(r"locked|premium", alt := str(child.get("alt")), re.IGNORECASE):
                names.add(f":has([alt='{alt}'])")
        marks.update(names)
    for mark, count in marks.most_common():
        name = re.sub(r"^:has\((?:\.|\[alt=')|^\.|(?:'\])?\)$", "", mark)
        if count < len(rows) - 1 and PLAIN.fullmatch(f"a.{name}"):
            selector = f"{links.selector}:not({mark})"
            left = _rows(soup, selector, base)
            if len(left) > 1:
                return weigh(Links(selector, left, links.repeats, locked=count), base)
    return links


def _count(soup: BeautifulSoup, selector: str, base: str) -> int:
    return sum(bool(_address(anchor, base)) for anchor in soup.select(selector))


def _tidiness(links: Links) -> tuple[int, bool, bool, int]:
    named = re.search(r"[#.]", re.sub(r"\[[^]]*\]", "", links.selector)) is not None
    return (
        len(links.rows) + links.repeats,
        not named,
        "#" not in links.selector,
        len(links.selector),
    )


def _rows(soup: BeautifulSoup, selector: str, base: str) -> list[tuple[str, str]]:
    rows: dict[str, str] = {}
    for anchor in soup.select(selector):
        if url := _address(anchor, base):
            rows.setdefault(url, text_of(anchor))
    return [(title, url) for url, title in rows.items()]


def urljoin_safe(base: str, link: object) -> str:
    try:
        joined = urljoin(base, str(link).strip())
        return joined if urlsplit(joined).scheme in ("http", "https") else ""
    except ValueError:
        return ""


def shape(url: str) -> str:
    """The kind of address: `/book/12/chapter-7-the-end` and `/book/12/chapter-8` are one kind."""
    parts = urlsplit(url)
    folders = [re.sub(r"\d+", "9", part) for part in parts.path.strip("/").split("/")]
    # What follows the number is the name of the chapter, and is different for each.
    folders = [re.sub(r"^([^9]*9).*", r"\1", part) for part in folders]
    if folders and "9" not in folders[-1]:
        folders[-1] = "*"
    query = "&".join(sorted(name for name, _ in parse_qsl(parts.query)))
    return "/".join(folders) + (f"?{query}" if query else "")


def kind(url: str, novel: str) -> str:
    """The shape of a chapter's address, with nothing in it that names the novel."""
    names = {part for part in urlsplit(novel).path.split("/") if part}
    parts = urlsplit(url)
    path = "/".join("@" if part in names else part for part in parts.path.split("/"))
    return shape(parts._replace(path=path).geturl())


def _numbers(rows: list[tuple[str, str]]) -> tuple[list[int], bool]:
    """The numbers of the chapters, and whether their titles gave them. If not, the addresses did."""
    titles = [
        [int(n) for n in re.findall(r"\d+", DATED.sub(" ", t)) if len(n) < 6] for t, _ in rows
    ]
    # `Volume 1 Chapter 10` has two, and the one that changes from row to row is the chapter's.
    places = [[found[place] for found in titles if len(found) > place] for place in (0, 1)]
    best = max(places, key=lambda numbers: len(set(numbers)))
    if len(best) >= 0.6 * len(rows):
        return best, True
    ends = [re.search(r"\d+(?=\D*$)", urlsplit(url).path) for _, url in rows]
    return [int(found.group()) for found in ends if found], False


def weigh(links: Links, base: str) -> Links:
    kinds = Counter(shape(url) for _, url in links.rows)
    # A chapter without a number in its address, such as a prologue, is not another kind of page.
    folder = Counter(urlsplit(url).path.rsplit("/", 1)[0] for _, url in links.rows)
    links.alike = max(kinds.most_common(1)[0][1], folder.most_common(1)[0][1])
    links.numbers, links.titled = _numbers(links.rows)
    count = len(links.rows)

    pairs = list(zip(links.numbers, links.numbers[1:], strict=False))
    steps = sum(abs(b - a) <= 1 for a, b in pairs) / len(pairs) if pairs else 0.0
    numbered = len(links.numbers) / count * steps
    path = urlsplit(base).path.rstrip("/")
    below = sum(urlsplit(url).path.startswith(f"{path}/") for _, url in links.rows) / count
    elsewhere = sum(bool(ELSEWHERE.search(urlsplit(url).path)) for _, url in links.rows) / count
    novels = sum(shape(url) == shape(base) for _, url in links.rows) / count

    named = len({title for title, _ in links.rows}) / count

    like = (0.15 + numbered + 0.6 * below - 0.8 * elsewhere) * named
    if novels > 0.5 and numbered < 0.5:
        like -= 0.6
    links.score = max(like, 0.0) * math.log2(1 + links.alike) * (links.alike / count) ** 4
    return links


# --- The text of a chapter ------------------------------------------------------------------------


def chapter_body(links: Links, fetcher: Fetcher, result: Built) -> tuple[str, list[str]] | None:
    """The selector of the element that holds the text, and of what is in it and not text."""
    rows = links.rows
    pages = []
    for index in sorted({0, len(rows) // 2, (len(rows) - 1) // 2, len(rows) - 1}):
        if len(pages) == 3:
            break
        try:
            page = fetcher.fetch("GET", rows[index][1])
        except Exception as error:
            result.failed += 1
            why = describe_failure(error, rows[index][1])
            result.log.append(f"      could not open {rows[index][1]}: {why[0]}")
            continue
        result.opened += 1
        pages.append(readable(page.text))

    votes: Counter[str] = Counter()
    for soup in pages:
        node = best_element(soup, READABLE)
        if node is not None and (selector := unique(soup, node)):
            votes[selector] += 1
    for selector, _ in votes.most_common():
        nodes = [node for soup in pages if (node := soup.select_one(selector))]
        nodes = [node for node in nodes if len(text_of(node)) >= READABLE]
        texts = {text_of(node) for node in nodes}
        # The same text at every address is a notice or the novel's description.
        if (
            len(nodes) > len(pages) / 2
            and len(texts) == len(nodes)
            and (len(nodes) > 1 or len(rows) == 1)
        ):
            hidden = [s for s in HIDDEN if any(node.select(s) for node in nodes)]
            return selector, hidden + extras(nodes)
    return None


def unique(soup: BeautifulSoup, node: Tag) -> str | None:
    """A selector that finds *node* first, using the elements around it where its own is not enough."""
    selector = selector_for(node)
    if not (re.search(r"[#.]", selector) and soup.select_one(selector) is node):
        # Page builders give an element many names, and often only one of them is its own.
        for name in node.get("class") or []:
            own = f"{node.name}.{name}"
            usable = PLAIN.fullmatch(own) and not re.search(r"\d{3}|[-_][0-9a-f]{6,}", name)
            if usable and len(soup.select(own)) == 1:
                return own
        outer = node.parent
        if outer is not None and outer.name not in ("body", "html", "[document]"):
            around = unique(soup, outer) if re.search(r"[#.]", selector_for(outer)) else None
            if around and soup.select_one(f"{around} > {selector}") is node:
                return f"{around} > {selector}"
    for parent in [None, *node.parents]:
        if parent is not None:
            if parent.name in ("html", "[document]"):
                break
            name = selector_for(parent)
            if not re.search(r"[#.]", name):
                continue
            selector = f"{name} {selector_for(node)}"
        if re.search(r"[#.]", selector) and soup.select_one(selector) is node:
            return selector
    return None


def extras(nodes: list[Tag]) -> list[str]:
    """Blocks inside the text that hold controls, are mostly links, or say the same every time."""
    seen: dict[str, list[Tag]] = {}
    for node in nodes:
        for child in node.find_all(True):
            if re.search(r"[#.]", selector := selector_for(child)):
                seen.setdefault(selector, []).append(child)

    strip = []
    for selector, children in seen.items():
        verdicts = {_verdict(child) for child in children}
        texts = {text_of(child) for child in children}
        repeated = (
            len(nodes) > 1 and len(children) >= len(nodes) and len(texts) == 1 and texts != {""}
        )
        if "text" not in verdicts and ("junk" in verdicts or repeated):
            strip.append(selector)
    return strip[:12]


def _verdict(child: Tag) -> str:
    """Whether *child* is `text`, `junk`, or `unsure` until it is compared with other chapters."""
    text = text_of(child)
    linked = sum(len(text_of(a)) for a in child.find_all("a"))
    if child.name in ("form", "nav", "select", "button", "iframe", "ins") or child.find(
        ["form", "nav", "select", "button", "textarea", "iframe", "ins"]
    ):
        return "junk" if len(text) < READABLE else "text"
    if text and linked > 0.6 * len(text):
        return "junk"
    return (
        "text"
        if len(text) > 200 or (is_prose(child) and child.name in ("p", "span", "em"))
        else "unsure"
    )


# --- The spec ---------------------------------------------------------------------------------------


def write(origin: str, soup: BeautifulSoup, links: Links, body: str, strip: list[str]) -> str:
    title: dict[str, object] = {}
    if dated := dates_in(soup, links.selector):
        title = {"pipe": [{"strip_css": dated}, "text", "trim"]}
    toc: dict[str, object] = {"request": {"page": "novel"}}
    items: dict[str, object] = {
        "css": links.selector,
        "fields": {"title": title, "url": {"attr": "href"}},
    }
    if links.newest_first:
        items["reverse"] = True
    toc["items"] = items
    text: dict[str, object] = {"css": body}
    if strip:
        text["pipe"] = [{"strip_css": strip}, {"unwrap": ["a", "span"]}, "paragraphs"]
    spec: dict[str, object] = {"spec": 1, "base_url": f"{origin}/"}
    if heading := novel_heading(soup):
        spec["novel"] = {"title": {"css": heading}}
    spec |= {"toc": toc, "chapter": {"body": text}}
    return dumped(spec)


def dumped(spec: dict[str, Any]) -> str:
    """A spec as text, with short lists and mappings on one line."""
    text = yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, default_flow_style=None)
    node = yaml.compose(text)
    _spread(node)
    node.flow_style = False
    return yaml.serialize(node, Dumper=_Dumper, allow_unicode=True, width=10_000)


class _Dumper(yaml.SafeDumper):
    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        """Set the items of a list in below its name, as every spec here does."""
        super().increase_indent(flow, False)


def _spread(node: yaml.Node) -> int:
    """Give what is too long for one line a line for each part. Returns the length of *node*."""
    if isinstance(node, yaml.ScalarNode):
        return len(node.value) + 2
    parts = [part for pair in node.value for part in pair] if node.id == "mapping" else node.value
    length = sum([_spread(part) for part in parts])
    if length > 80:
        node.flow_style = False
    return length


def novel_heading(soup: BeautifulSoup) -> str | None:
    """The heading with the novel's name: the longest one the page's title also has."""
    page = text_of(soup.title) if soup.title else ""
    site = soup.select_one("meta[property='og:site_name']")
    known = {"", str(site.get("content")).strip().lower() if site else ""}
    named = [
        heading
        for heading in soup.select("h1, h2, h3")
        if text_of(heading) in page and text_of(heading).lower() not in known
        if not PARTS.fullmatch(text_of(heading))
        # The name of the site links to its front page.
        if not any(urlsplit(str(a.get("href"))).path in ("", "/") for a in _links_around(heading))
    ]
    best = max(named, key=lambda heading: len(text_of(heading)), default=None)
    if best is None or len(text_of(best)) < 0.25 * len(page):
        return None
    return unique(soup, best) or ("h1" if soup.h1 is best else None)


def _links_around(heading: Tag) -> list[Tag]:
    return [*heading.find_all("a", href=True), *heading.find_parents("a", href=True)]


def dates_in(soup: BeautifulSoup, selector: str) -> list[str]:
    """Parts of a row that hold the day it was published."""
    rows = soup.select(selector)
    found: Counter[str] = Counter()
    for row in rows:
        for child in row.find_all(True):
            text = text_of(child)
            if text and len(DATED.sub("", text)) < 0.6 * len(text) and len(text) < 40:
                found[selector_for(child)] += 1
    named = [s for s, n in found.items() if n > len(rows) / 2]
    return [s for s in named if re.search(r"[#.]", s) or s in ("time", "small")]


# --- What a reviewer should look at --------------------------------------------------------------


def doubts(soup: BeautifulSoup, base: str, links: Links) -> list[str]:
    found = []
    path = urlsplit(base).path.rstrip("/")
    mine = {url for _, url in links.rows}
    more = [
        url
        for anchor in soup.select("a[href]")
        if (url := urljoin_safe(base, anchor["href"]).split("#")[0]) and url not in mine
        if urlsplit(url).path.startswith(path)
        and re.search(r"[?&/](?:page|p|trang)[=/_-]?\d+", url[len(origin_of(base) or "") :])
    ]
    if more:
        found.append("The list seems to have more pages, and only the first is read")
    if len(links.rows) < 5:
        found.append(f"Only {len(links.rows)} chapters were found")
    others = len(links.rows) - links.alike
    if others:
        found.append(f"{others} of the links may not be chapters")
    stated = {int(re.sub(r"\D", "", n)) for n in STATED.findall(text_of(soup))}
    stated -= set(range(1990, 2100))  # "12 Aug 2026 Chapter 4"
    count = len(links.rows) + links.locked
    if stated and not any(abs(n - count) <= 0.02 * count for n in stated):
        larger = [n for n in stated if count < n < 20_000]
        if larger:
            found.append(f"The page says {min(larger)} chapters, but the list has {count}")
    if novel_heading(soup) is None:
        found.append("No heading holds the novel's name, so the title may be wrong")
    anchors = soup.select(links.selector) if links.selector else []
    if sum(" ".join(a.get_text().split()) != text_of(a) for a in anchors) > len(anchors) / 2:
        found.append("The chapter titles may have a number or a label stuck to them")
    if links.repeats:
        found.append(f"{links.repeats} chapters are in the list twice")
    if (low := _lowest(links)) > 2:
        found.append(f"The lowest chapter number is {low}, so earlier chapters may be missing")
    if links.titled:
        low, high = min(links.numbers), max(links.numbers)
        if high - low + 1 - links.locked > 1.3 * len(links.rows) + 3:
            found.append(f"The numbers go up to {high}, but there are {len(links.rows)} chapters")
    return found


def _lowest(links: Links) -> int:
    """The lowest number of a chapter, by the titles or by addresses such as `/chapter-101`."""
    lowest = min(links.numbers) if links.titled else 0
    found = [re.search(r"/ch(?:ap(?:ter)?)?[-_/]?(\d{1,5})(?!\d)", url) for _, url in links.rows]
    numbers = {int(match[1]) for match in found if match}
    # A run without gaps. Other numbers in an address only tell the pages of a site apart.
    if len(numbers) > 0.8 * len(links.rows) and max(numbers) - min(numbers) < 1.2 * len(numbers):
        lowest = max(lowest, min(numbers))
    return lowest


def chapter_doubts(
    path: Path, url: str, fetcher: Fetcher, root: Path, text: str, trial: Trial, result: Built
) -> list[str]:
    found = []
    short = sum(s.get("characters", 0) < READABLE for s in trial.sampled)
    if short:
        found.append(f"{short} of {len(trial.sampled)} chapters read are empty or very short")
    interpreter = Interpreter.load(Repository(root).read(path, text), fetcher, root=root)
    novel = interpreter.read_novel(url)
    wanted = {s["id"] for s in trial.sampled if s.get("ok")}
    bodies = [
        interpreter.download_chapter(novel, chapter).body or ""
        for chapter in novel.chapters
        if chapter.id in wanted
    ]
    if junk := look(bodies):
        found.append("A chapter has text that is not part of the story, such as a menu or a notice")
        result.log += [f"a chapter {line}" for line in junk]
    return found
