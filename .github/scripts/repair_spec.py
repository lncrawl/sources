"""Find the smallest change that makes a spec read its site again.

Running the spec names the stage that finds nothing. These are tried for it, and the first result
that is as good as it was before is kept:

- A new selector, worked out from the page.
- The base's own stage where the spec overrides it, or another base.
- A spec from nothing, which keeps only what the old one said about the site as a whole.

The recording of the site is what makes this more than guessing. It holds the addresses of a novel's
chapters and the text of three of them. A new design changes the names in a page and not the story,
so the chapters are looked for by their addresses, and the text by what it says. Where there is no
recording, or its novel is gone, the rules of `build_spec` have to do, and the bases are tried first.

What did not break stays as its author wrote it. A repair is a guess that ran, so what looks
doubtful is said in words for the person who reviews it.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import yaml
from bs4 import BeautifulSoup, Tag
from build_spec import (
    LIKELY,
    READABLE,
    TRIES,
    Built,
    Links,
    build,
    chapter_body,
    chapter_lists,
    dates_in,
    doubts,
    dumped,
    extras,
    kind,
    novel_heading,
    selector_for,
    unique,
    weigh,
)
from check_recordings import accepted, look
from find_text import readable
from sourcelib import Interpreter, Repository
from sourcelib.models import Novel
from sourcelib.net.protocol import Fetched, Fetcher
from sourcelib.spec.inherit import resolve_document
from sourcelib.spec.parse import parse_yaml
from sourcelib.tools.draft import draft
from sourcelib.tools.fixtures import load
from sourcelib.tools.trial import Trial, run_trial

#: Close enough to what was recorded to look no further.
CLOSE = 0.05
TITLES = "titles of chapters"
STAGES = ("novel", "toc", "chapter")
#: What only makes sense together with the stages it was written for.
TIED = ("extends", *STAGES, "vars", "pipes", "hooks", "encoding", "parser")
#: The keys that say where a value is. The others say what to do with it.
PLACES = ("css", "json", "regex", "attr", "all", "header", "const", "script", "fallback")
#: Where a stage reads the page of the novel, or of the chapter.
OWN_PAGE = (None, {"page": "novel"}, {"get": "{novel_url}"}, {"get": "{chapter.url}"})
#: What a selector asks of the address of a link.
FILTER = r"\[href[*^$]?=(?:'[^']*'|\"[^\"]*\")\](?![^()]*\))|:not\(\s*\[href[^()]*\]\s*\)"
#: How a site names what is not for everybody.
LOCK = re.compile(r"lock|premium|coin|vip|paid|password|future|price|star|🔒|🔐", re.IGNORECASE)
PADLOCKS = set("🔒🔐")
WORD = re.compile(r"[a-z_]+")
CLEAN = [{"unwrap": ["a", "span"]}, "paragraphs"]


class Watching:
    """Passes requests on, and remembers what each one gave."""

    def __init__(self, inner: Fetcher) -> None:
        self.inner = inner
        self.pages: list[Fetched] = []
        self.seen: dict[str, Fetched] = {}
        self.failed: dict[str, Exception] = {}

    def fetch(self, method: str, url: str, **options: Any) -> Fetched:
        return self._note(url, lambda: self.inner.fetch(method, url, **options))

    def render(self, url: str, *, wait_for: str | None = None) -> Fetched:
        return self._note(url, lambda: self.inner.render(url, wait_for=wait_for))

    def _note(self, url: str, ask: Any) -> Fetched:
        try:
            page = ask()
        except Exception as error:
            self.failed[url] = error
            raise
        self.pages.append(page)
        self.seen[url] = page
        return page


@dataclass
class Memory:
    """What the spec read when its site was recorded."""

    url: str
    #: Each chapter's address and title, and the text of the few that were recorded.
    chapters: dict[str, str]
    bodies: dict[str, str]
    #: What the spec's `vars` were, such as the number a site gives the novel.
    values: dict[str, str] = field(default_factory=dict)
    #: What the novel had that a spec may do without, such as a cover.
    had: list[str] = field(default_factory=list)

    @property
    def kinds(self) -> frozenset[str]:
        """The kinds of address its chapters have. A rare one is a link that is no chapter."""
        counted = Counter(kind(url, self.url) for url in self.chapters)
        return frozenset(k for k, n in counted.items() if n >= 0.1 * len(self.chapters))


def remember(path: Path, text: str, root: Path) -> Memory | None:
    """Read the recording with the spec as it was, which needs no site."""
    try:
        recording = load(root, path.stem)
        spec = Repository(root).read(path, text)
        reader = Interpreter.load(spec, recording.fetcher(), root=root)
        novel = reader.read_novel(recording.url)
    except Exception:
        return None  # There is none, or the spec was changed since.
    bodies = {}
    for body in recording.expected.get("bodies", []):
        chapter = next((c for c in novel.chapters if c.id == body.get("id")), None)
        if chapter and chapter.url:
            try:
                bodies[chapter.url] = reader.download_chapter(novel, chapter).body or ""
            except Exception:
                continue
    values = {}
    for name in spec.vars:
        try:
            values[name] = str(reader.crawl.vars[name] or "")
        except Exception:
            continue
    chapters = {c.url: c.title for c in novel.chapters if c.url}
    return Memory(recording.url, chapters, bodies, values, extra_parts(novel))


def extra_parts(novel: Novel) -> list[str]:
    """The parts of *novel* that a run does not fail for, so that nobody hears when they go."""
    own = sum(not re.fullmatch(r"(?:Chapter \d+)?", c.title or "") for c in novel.chapters)
    parts = {
        TITLES: own > len(novel.chapters) / 2,
        "cover": novel.cover_url,
        "authors": novel.authors,
        "synopsis": novel.synopsis,
        "tags": novel.tags,
        "volumes": len(novel.volumes) > 1,
    }
    return [name for name, found in parts.items() if found]


@dataclass
class Repaired:
    """The spec as it is now, and what was done to it."""

    text: str
    trial: Trial
    #: What was changed and what to look at, in our own words.
    changes: list[str] = field(default_factory=list)
    doubts: list[str] = field(default_factory=list)
    #: The stage that nothing helped, and what was tried. The log may quote the site.
    stuck: str = ""
    log: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.trial.ok


def reached(trial: Trial) -> int:
    """How far a run got: 0 nowhere, 1 the novel, 2 its chapters, 3 the text of some, 4 of all."""
    if trial.ok:
        return 4
    if any(s.get("ok") for s in trial.sampled):
        return 3
    if trial.chapters:
        return 2
    return int(any(f.field == "novel.title" and f.ok for f in trial.findings) or _listless(trial))


def _listless(trial: Trial) -> bool:
    """The list failed, and it is only asked for once the novel was read."""
    return any(f.field.startswith("toc") for f in trial.findings)


def broken(trial: Trial) -> str:
    """The stage that found nothing, or `request` where the spec did not get to a page at all."""
    missing = next((f.field for f in trial.findings if f.required and not f.ok), "")
    if missing.startswith("novel.title"):
        return "title"
    return {"toc": "list", "chapter": "text"}.get(missing.split(".")[0], "request")


class Repairer:
    """One spec, one novel and one set of answers from the site."""

    def __init__(
        self, path: Path, url: str, fetcher: Fetcher, root: Path, memory: Memory | None = None
    ) -> None:
        self.path, self.url, self.fetcher, self.root = path, url, fetcher, root
        self.kinds = memory.kinds if memory else frozenset()
        #: The chapters and their text, where this is the novel that was recorded.
        self.memory = memory if memory and _same(memory.url, url) else None
        #: Another novel of the site may well have no tags or volumes.
        common = [part for part in memory.had if part not in ("tags", "volumes")] if memory else []
        self.had = self.memory.had if self.memory else common
        self.built: Built | None = None
        #: Somebody decided that what looks out of place in the text of this site belongs there.
        self.accepted = path.stem in accepted()
        #: Chapters somebody named in a report. They are read as well, whatever a trial picks.
        self.named: list[str] = []
        #: How many chapters to read.
        self.sample = 3

    def run(self, text: str, fetcher: Fetcher | None = None, **options: Any) -> Trial:
        through = fetcher or self.fetcher
        options = {"sample": self.sample} | options
        trial = run_trial(self.path, self.url, through, root=self.root, text=text, **options)
        read = {s.get("url") for s in trial.sampled}
        if trial.chapters and trial.sampled and any(url not in read for url in self.named):
            self._read_named(text, trial)
        return trial

    def _read_named(self, text: str, trial: Trial) -> None:
        reader, novel = self._reader(text)
        for chapter in novel.chapters:
            if not any(_same(chapter.url, url) for url in self.named):
                continue
            try:
                size = len(reader.download_chapter(novel, chapter).body or "")
            except Exception:
                size = 0
            found = {"id": chapter.id, "ok": size > 0, "url": chapter.url, "characters": size}
            trial.sampled.append(found)
            trial.add(field="chapter.body", ok=size > 0, detail=f"named chapter: {size} characters")
            trial.ok = trial.ok and size > 0

    def _reader(self, text: str) -> tuple[Interpreter, Novel]:
        spec = Repository(self.root).read(self.path, text)
        reader = Interpreter.load(spec, self.fetcher, root=self.root)
        return reader, reader.read_novel(self.url)

    def page(self) -> BeautifulSoup:
        """The page of the novel, or an empty one: a site may answer only by its API."""
        try:
            return BeautifulSoup(self.fetcher.fetch("GET", self.url).text, "lxml")
        except Exception:
            return BeautifulSoup("", "lxml")

    def novel(self, text: str) -> Novel:
        return self._reader(text)[1]

    def repair(self, text: str) -> Repaired:
        done = Repaired(text, self.run(text))
        for _ in range(4):
            if done.ok:
                break
            stage, so_far = broken(done.trial), reached(done.trial)
            done.log.append(f"the {stage} is not found")
            best: tuple[float, str, Trial, str] | None = None
            for candidate, change in self.candidates(done, stage):
                trial = self.run(candidate)
                done.log.append(f"  {change}: {_outcome(trial)}")
                if reached(trial) <= so_far:
                    continue
                off = self.off(candidate, trial)
                if off < (best[0] if best else math.inf):
                    best = (off, candidate, trial, change)
                if off < CLOSE:
                    break
            if best is None:
                done.stuck = stage
                break
            _, done.text, done.trial, change = best
            done.changes.append(change)
        if done.ok and done.changes:
            better = self.improve(done.text, done.trial)
            done.text, done.trial, done.doubts = better.text, better.trial, better.doubts
            done.changes += better.changes
            done.log += better.log
        return done

    def lost(self, text: str) -> list[str]:
        """What the site gave when it was recorded, and does not give any more."""
        parts = extra_parts(self.novel(text)) if self.had else []
        return [part for part in self.had if part not in parts]

    def keeps(self, before: str, after: str) -> bool:
        """Whether *after* reads this novel just as *before* did: the same list, and the text."""
        old, new = self.run(before), self.run(after)
        if not (old.ok and new.ok):
            return new.ok
        lists = [
            [(c.url, c.title, c.volume) for c in self.novel(text).chapters]
            for text in (before, after)
        ]
        return lists[0] == lists[1] and self.off(after, new) <= self.off(before, old)

    def improve(self, text: str, trial: Trial, symptom: str = "") -> Repaired:
        """Change a spec that passes, where the page itself shows that the result is wrong.

        A report alone is not enough: a site may leave chapters out on purpose, and an app may be
        older than the spec.
        """
        done = Repaired(text, trial)
        own = parse_yaml(text)
        whole = resolve_document(own, self.root)
        read = list(self.bodies(text, trial).values())
        have = {c.url for c in self.novel(text).chapters}
        off = self.off(text, trial)
        steps: list[tuple[Any, Any]] = []
        if TITLES in self.lost(text):
            steps.append((self.lists, lambda new: self._with_titles(have, new[0])))
        if self.junk(read):
            steps.append((self.cleaner, lambda new: self._cleaner_than(read, *new)))
        if symptom in ("low", "high"):
            steps.append((self.lists, lambda new: self._better_list(have, symptom, *new)))
        if symptom == "title" and self._named_after_site(trial):
            steps.append((self.titles, lambda new: not self._named_after_site(new[1])))
        for step, better in steps:
            for wanted, change in step(done, whole):
                candidate = self.written(done.text, own, whole, wanted)
                tried = self.run(candidate)
                done.log.append(f"  {change}: {_outcome(tried)}")
                if (
                    tried.ok
                    and better((candidate, tried))
                    and self.off(candidate, tried) <= off + CLOSE
                ):
                    done.text, done.trial = candidate, tried
                    done.changes.append(change)
                    own, whole = parse_yaml(candidate), wanted
                    break
        done.doubts = self.look_again(done)
        return done

    def junk(self, bodies: list[str]) -> list[str]:
        """What does not belong in the text, unless somebody has decided that it does."""
        return [] if self.accepted else look(bodies)

    def cleaner(self, done: Repaired, whole: dict[str, Any]) -> Iterator[tuple[dict, str]]:
        body = whole.get("chapter", {}).get("body") or {}
        if not isinstance(body.get("css"), str):
            return
        urls = list(self.bodies(done.text, done.trial))
        pages = [self.fetcher.fetch("GET", url) for url in urls]
        nodes = [BeautifulSoup(page.text, "lxml").select_one(body["css"]) for page in pages]
        pipe = body.get("pipe") or CLEAN
        found = extras([node for node in nodes if node])
        if strip := self.not_yet(found, pipe, whole.get("pipes") or {}, urls):
            wanted = deepcopy(whole)
            wanted["chapter"]["body"] = body | {"pipe": _stripping(pipe, strip)}
            yield wanted, "Leaves menus and notices out of the text"

    def _with_titles(self, have: set[str], text: str) -> bool:
        same = {c.url for c in self.novel(text).chapters} == have
        return same and TITLES not in self.lost(text)

    def _cleaner_than(self, before: list[str], text: str, trial: Trial) -> bool:
        after = list(self.bodies(text, trial).values())
        kept = sum(map(len, after)) > 0.6 * sum(map(len, before))
        return kept and not self.junk(after)

    def _better_list(self, have: set[str], symptom: str, text: str, _: Trial) -> bool:
        """Every chapter there was and more, or the same without what is no chapter."""
        listed = [c.url for c in self.novel(text).chapters]
        found = set(listed)
        if len(found) < len(listed):
            return False  # A link such as "Start reading" lists a chapter twice.
        usual = Counter(kind(url, self.url) for url in have & found).most_common(1)
        if not usual:
            return False
        if symptom == "low":
            return have < found and all(kind(url, self.url) == usual[0][0] for url in found - have)
        return found < have and all(kind(url, self.url) != usual[0][0] for url in have - found)

    def _named_after_site(self, trial: Trial) -> bool:
        page = self.page()
        site = page.select_one("meta[property='og:site_name']")
        names = {_plain(str(site.get("content")))} if site else set()
        host = (urlsplit(self.url).hostname or "").removeprefix("www.")
        names |= {_plain(host), _plain(host.rsplit(".", 1)[0])}
        return _plain(trial.summary.get("title", "")) in names

    def off(self, text: str, trial: Trial) -> float:
        """How far what a spec read is from what was recorded, where 0 is the same.

        Without a recording of this novel there is nothing to compare, and the first spec that
        reads it without the menus of the site is taken.
        """
        if not trial.chapters:
            return 0.0
        if not self.memory:
            if any("earlier chapters" in doubt for doubt in self._doubts(text)):
                return math.inf  # The newest ones only, which many sites show on every page.
            return 0.5 if self.junk([*self.bodies(text, trial).values()]) else 0.0
        novel = self.novel(text)
        found = {c.url: c for c in novel.chapters}
        known = self.memory.chapters
        missing = sum(url not in found for url in known) / max(len(known), 1)
        if missing > 0.5:  # New addresses for the same chapters.
            titles = {_plain(c.title) for c in novel.chapters}
            missing = sum(_plain(t) not in titles for t in known.values()) / max(len(known), 1)
            if missing > 0.5:
                return math.inf  # Another list.
        else:
            both = [(_plain(known[url]), _plain(found[url].title)) for url in known if url in found]
            renamed = sum(0 if old == new else 0.3 if old in new else 1 for old, new in both)
            missing += renamed / max(len(both), 1)
        others = sum(kind(url, self.url) not in self.kinds for url in found) / max(len(found), 1)
        # A chapter of pictures has no text to compare.
        texts = {url: _plain(body) for url, body in self.memory.bodies.items()}
        apart = [
            _apart(_plain(body), texts[url])
            for url, body in self.bodies(text, trial).items()
            if len(texts.get(url, "")) >= 100
        ]
        away = sum(apart) / len(apart) if apart else 0.0
        return math.inf if away > 1 else missing + others + away

    def parent(self, own: dict[str, Any]) -> dict[str, Any]:
        return resolve_document({k: v for k, v in own.items() if k == "extends"}, self.root)

    def written(self, text: str, own: dict, whole: dict, wanted: dict) -> str:
        """*text* changed so that, with its base, it comes to *wanted* and not to *whole*."""
        parent = self.parent(own)
        changed = {
            key: _child(parent.get(key), wanted.get(key))
            for key in [*whole, *(k for k in wanted if k not in whole)]
            if wanted.get(key) != whole.get(key)
        }
        after = {**own, **changed}
        return rewrite(text, own, {key: value for key, value in after.items() if value != {}})

    # --- What to try --------------------------------------------------------------------------

    def candidates(self, done: Repaired, stage: str) -> Iterator[tuple[str, str]]:
        own = parse_yaml(done.text)
        ways = [self.templates(done, stage, own), self.selectors(done, stage, own)]
        # The recording can tell a right selector from a wrong one, and then the smallest change is
        # the best. Without one, what is known to work elsewhere is the safer guess.
        for way in reversed(ways) if self.memory else ways:
            yield from way
        if not any("from nothing" in change for change in done.changes):
            try:
                self.built = self.built or build(self.url, self.fetcher, self.root)
            except Exception as error:
                self.built = Built(log=[f"could not start from nothing: {error}"])
            done.log += [f"  {line}" for line in self.built.log]
            if self.built.ok:
                kept = {k: v for k, v in own.items() if k not in TIED}
                fresh = {k: v for k, v in parse_yaml(self.built.text).items() if k in STAGES}
                yield (
                    dumped(kept | fresh),
                    "Reads the novel, its chapters and their text from nothing",
                )

    def selectors(self, done: Repaired, stage: str, own: dict) -> Iterator[tuple[str, str]]:
        whole = resolve_document(own, self.root)
        steps = {
            "title": self.titles,
            "list": self.lists,
            "text": self.texts,
            "request": self.values,
        }
        for wanted, change in steps[stage](done, whole):
            yield self.written(done.text, own, whole, wanted), change

    def templates(self, done: Repaired, stage: str, own: dict) -> Iterator[tuple[str, str]]:
        if not done.changes and (base := self.other_base(own)):
            kept = {key: value for key, value in own.items() if key not in TIED and key != "search"}
            text = dumped({"spec": 1, "extends": base} | kept)
            yield text, f"Uses {base.removesuffix('.yaml')}, which reads the site as it is now"
        key = {"title": "novel", "list": "toc", "text": "chapter"}.get(stage)
        if key in own and key in self.parent(own):
            text = rewrite(done.text, own, {k: v for k, v in own.items() if k != key})
            yield text, f"Drops its own {key} stage, and uses the one of its base"

    def other_base(self, own: dict[str, Any]) -> str | None:
        try:
            found = draft(self.url, self.fetcher, self.root)
        except Exception:
            return None
        name = f"base/{found.base}.yaml"
        return name if found.base and name != own.get("extends") else None

    def values(self, done: Repaired, whole: dict[str, Any]) -> Iterator[tuple[dict, str]]:
        """A var that finds nothing, looked for by the value it had, or else by its attribute."""
        page = self.page()
        for name, var in (whole.get("vars") or {}).items():
            value = self.memory.values.get(name, "") if self.memory else ""
            was = var.get("attr") if isinstance(var, dict) else None
            if not isinstance(was, str) or "css" not in var:
                continue
            if len(value) > 2:
                nodes = page.find_all(lambda tag, v=value: v in tag.attrs.values())
            else:
                nodes = page.find_all(attrs={was: True}) if was.startswith("data-") else []
            for node in nodes:
                attr = next((key for key, found in node.attrs.items() if found == value), was)
                wanted = deepcopy(whole)
                css = f"{node.name}[{attr}]"
                if page.select_one(css) is not node:
                    css = unique(page, node) or css
                wanted["vars"][name] = {**var, "css": css, "attr": attr}
                yield wanted, "Finds the number of the novel in a new place"
                break

    def titles(self, done: Repaired, whole: dict[str, Any]) -> Iterator[tuple[dict, str]]:
        old = whole.get("novel", {}).get("title")
        if heading := novel_heading(self.page()):
            wanted = deepcopy(whole)
            wanted.setdefault("novel", {})["title"] = {"css": heading} | (
                {"fallback": [old]} if old else {}
            )
            yield wanted, "Reads the title from another heading"
        if old:
            wanted = deepcopy(whole)
            del wanted["novel"]["title"]
            yield wanted, "Reads the title from the page's own metadata"

    def lists(self, done: Repaired, whole: dict[str, Any]) -> Iterator[tuple[dict, str]]:
        watching = Watching(self.fetcher)
        self.run(done.text, watching, sample=0)
        toc = whole.get("toc", {})
        items = toc.get("items", {})
        request = toc.get("request")
        usual = request in OWN_PAGE or "{novel_url}" in str(request.get("from"))
        # The page the list came from is the likelier one, and then the request can stay.
        for page in reversed(_different(watching.pages)):
            soup = BeautifulSoup(page.text, "lxml")
            novels = _same(page.url, self.url)
            found = chapter_lists(soup, page.url, self.kinds)[:TRIES]
            for links in [kept for one in found for kept in (self.filtered(soup, one, items), one)]:
                if links is None or (links.score < LIKELY and not self.familiar(links)):
                    continue
                done.log.append(f"  tried  {links.describe()}")
                if "css" in items and "css" not in (items.get("fields") or {}).get("url", {}):
                    wanted = deepcopy(whole)
                    wanted["toc"]["items"]["css"] = links.selector
                    if (usual or not novels) and _titled(soup.select(links.selector), items):
                        yield wanted, "Finds the chapter list with a new selector"
                wanted = deepcopy(whole)
                wanted["toc"] = {"items": self.items(soup, links)}
                if not novels or usual:
                    if "request" in toc:
                        wanted["toc"]["request"] = toc["request"]
                    yield wanted, "Finds the chapters and their titles with new selectors"
                else:
                    wanted["toc"]["request"] = {"page": "novel"}
                    yield wanted, "Reads the chapter list from the page of the novel"

    def familiar(self, links: Links) -> bool:
        return any(kind(url, self.url) in self.kinds for _, url in links.rows)

    def items(self, soup: BeautifulSoup, links: Links) -> dict[str, Any]:
        dated = dates_in(soup, links.selector)
        title: dict[str, Any] = {"pipe": [{"strip_css": dated}, "text", "trim"]} if dated else {}
        # A row often has a number and a date beside the title. The recorded titles tell them apart.
        places: Counter[str] = Counter()
        for row in soup.select(links.selector):
            known = _plain((self.memory.chapters if self.memory else {}).get(self.link(row), ""))
            if known and _plain(row.get_text()) != known:
                inner = [c for c in row.find_all(True) if _plain(c.get_text()) == known]
                places.update({selector_for(child) for child in inner[-1:]})
        if places:
            title = {"css": places.most_common(1)[0][0]}
        items = {"css": links.selector, "fields": {"title": title, "url": {"attr": "href"}}}
        return items | ({"reverse": True} if links.newest_first else {})

    def link(self, row: Tag) -> str:
        return urljoin(self.url, str(row.get("href") or ""))

    def filtered(self, soup: BeautifulSoup, links: Links, items: dict[str, Any]) -> Links | None:
        """*links* with what the old selector asked of an address, which a new design keeps."""
        asked = re.findall(FILTER, str(items.get("css") or ""))
        if not asked or "," in re.sub(r"\([^()]*\)", "", items["css"]):
            return None
        plainest = re.split(r"(?<=\[href\])", links.selector)[0]
        locks = re.findall(r":not\((?!\[href)(?:[^()]|\([^()]*\))*\)", links.selector)
        selector = plainest + "".join([*dict.fromkeys(asked), *locks])
        page = self.url
        rows = [(a.get_text(), urljoin(page, a["href"])) for a in soup.select(selector)]
        rows = [(title, url) for title, url in rows if url.split("#")[0] != page]
        return weigh(Links(selector, rows), page) if len(rows) > 1 else None

    def texts(self, done: Repaired, whole: dict[str, Any]) -> Iterator[tuple[dict, str]]:
        novel = self.novel(done.text)
        failed = {s["id"] for s in done.trial.sampled if not s.get("ok")}
        some = len(failed) < len(done.trial.sampled)
        if some and (barred := list(self.barred(done, whole, novel, failed))):
            yield from barred
            return  # What such a page says instead of a chapter is no text.
        rows = [(c.title, c.url) for c in novel.chapters if not some or c.id in failed]
        found = self.remembered(rows)
        if found is None:
            seen = Built()
            found = chapter_body(Links("", rows), self.fetcher, seen)
            done.log += [f"  {line.strip()}" for line in seen.log]
        if found is None:
            return
        css, strip = found
        if self.accepted and not self.memory:
            strip = []  # Nothing tells what of it is there on purpose.
        chapter = whole.get("chapter", {})
        old = chapter.get("body") or {}
        how = {key: value for key, value in old.items() if key not in PLACES}
        bodies = [{"css": css} | how]
        pipe = how.get("pipe") or CLEAN
        some_urls = [url for _, url in rows[:: max(len(rows) // 3, 1)][:4]]
        if strip := self.not_yet(strip, pipe, whole.get("pipes") or {}, some_urls):
            bodies.append({"css": css} | how | {"pipe": _stripping(pipe, strip)})
        if not self.memory:
            bodies.reverse()  # Nothing tells which is right, and a menu in the text is worse.
        for body in bodies:
            wanted = deepcopy(whole)
            if some:
                wanted["chapter"]["body"] = old | {"fallback": [body, *old.get("fallback", [])]}
                yield wanted, "Finds the text of the chapters that were empty in a second place"
                continue
            wanted["chapter"] = {**chapter, "body": body}
            yield wanted, "Finds the text of a chapter with a new selector"
            if chapter.get("request") not in OWN_PAGE:
                wanted = deepcopy(wanted)
                del wanted["chapter"]["request"]
                yield wanted, "Reads the text of a chapter from the chapter's own page"

    def barred(
        self, done: Repaired, whole: dict[str, Any], novel: Novel, failed: set[int]
    ) -> Iterator[tuple[dict, str]]:
        """The list without the rows whose chapters have no text, where a mark tells them apart.

        A site marks what needs an account or money, or lists a link that is no chapter.
        """
        css = whole.get("toc", {}).get("items", {}).get("css")
        if not isinstance(css, str):
            return
        watching = Watching(self.fetcher)
        self.run(done.text, watching, sample=0)
        read = {s["id"] for s in done.trial.sampled} - failed
        number = {c.url: c.id for c in novel.chapters}
        rows: list[tuple[int, Tag, set[str]]] = []
        for page in _different(watching.pages):
            for node in BeautifulSoup(page.text, "lxml").select(css):
                anchor = node if node.name == "a" else node.select_one("a[href]")
                url = urljoin(page.url, str(anchor.get("href") or "")) if anchor else ""
                if (known := number.get(url) or number.get(url.split("#")[0])) is not None:
                    rows.append((known, node, _marks(node, url)))
        shut = [marks for known, _, marks in rows if known in failed]
        open_ = [marks for known, _, marks in rows if known in read]
        if not shut or not open_:
            return
        told = set.intersection(*shut) - set.union(*open_)
        for mark in sorted(told, key=lambda m: (not LOCK.search(m), len(m), m))[:TRIES]:
            behind = {known for known, _, marks in rows if mark in marks}
            if len(behind) == 1 and not (LOCK.search(mark) or mark.startswith("[href")):
                continue  # One row may look different for any reason.
            if self._as_told(done.text, behind, set(number.values()) - behind):
                wanted = deepcopy(whole)
                whole_css = f":is({css})" if "," in re.sub(r"\([^()]*\)", "", css) else css
                wanted["toc"]["items"]["css"] = f"{whole_css}:not({mark})"
                yield wanted, f"Leaves out {len(behind)} rows {_called(mark)}, which have no text"

    def _as_told(self, text: str, behind: set[int], others: set[int]) -> bool:
        """Read two more chapters on each side of a mark, to see that it is no accident."""
        reader, novel = self._reader(text)
        for side, empty in ((behind, True), (others, False)):
            asked = [c for c in novel.chapters if c.id in side]
            for chapter in asked[:: max(len(asked) - 1, 1)][:2]:
                try:
                    self.fetcher.fetch("GET", chapter.url)
                except Exception:
                    continue  # It says nothing about the mark.
                try:
                    found = bool(reader.download_chapter(novel, chapter).body)
                except Exception:
                    found = False
                if found is empty:
                    return False
        return True

    def not_yet(
        self, strip: list[str], pipe: list, pipes: dict[str, Any], urls: list[str]
    ) -> list[str]:
        """What of *strip* is not taken out already, by the pipe or by another name in *strip*."""
        steps = []
        for step in pipe:  # A name stands for a pipe that the spec or its base defines.
            steps += pipes.get(step, []) if isinstance(step, str) else [step]
        taken = [css for s in steps if isinstance(s, dict) for css in s.get("strip_css") or []]
        left = set()
        for url in urls:
            try:
                soup = readable(self.fetcher.fetch("GET", url).text)
            except Exception:
                continue
            gone = {id(node) for css in taken for node in soup.select(css)}
            for css in strip:
                nodes = soup.select(css)
                if any(_shows(node, gone) for node in nodes):
                    left.add(css)
                    gone |= {id(node) for node in nodes}
        return [css for css in strip if css in left]

    def remembered(self, rows: list[tuple[str, str]]) -> tuple[str, list[str]] | None:
        """The element that holds the text a chapter is known to have, and what else is in it."""
        listed = {url for _, url in rows}
        pages: list[tuple[BeautifulSoup, str]] = []
        places: dict[str, None] = {}
        for url, body in (self.memory.bodies if self.memory else {}).items():
            if url not in listed or len(_plain(body)) < 100:
                continue
            try:
                soup = readable(self.fetcher.fetch("GET", url).text)
            except Exception:
                continue
            pages.append((soup, _plain(body)))
            node = holding(soup, body)
            # In one chapter the text may be alone in a box that the others do not have.
            for near in [node, *list(node.parents)[:6]] if node else ():
                if near.name not in ("body", "html", "[document]") and (css := unique(soup, near)):
                    places[css] = None

        def off(css: str) -> float:
            found = [(soup.select_one(css), body) for soup, body in pages]
            return sum(
                _apart(_plain(node.get_text()) if node else "", body) for node, body in found
            )

        best = min(places, key=off, default=None)
        if best is None:
            return None
        extra: dict[str, bool] = {}
        for soup, body in pages:
            node = soup.select_one(best)
            for child in node.find_all(True) if node else ():
                name = selector_for(child)
                if re.search(r"[#.]", name) and (text := _plain(child.get_text())):
                    extra[name] = extra.get(name, True) and text not in body
        return best, [name for name, other in extra.items() if other][:12]

    def bodies(self, text: str, trial: Trial) -> dict[str, str]:
        """The chapters a trial read, by address."""
        reader, novel = self._reader(text)
        read = {s["id"] for s in trial.sampled if s.get("ok")}
        chapters = [c for c in novel.chapters if c.id in read]
        return {c.url: reader.download_chapter(novel, c).body or "" for c in chapters}

    # --- What a reviewer should look at -------------------------------------------------------

    def _doubts(self, text: str) -> list[str]:
        """What the page of the novel says against the list that was read."""
        if not (page := self.page()).find(True):
            return []
        links = Links("", [(c.title, c.url or str(c.id)) for c in self.novel(text).chapters])
        return doubts(page, self.url, weigh(links, self.url))

    def look_again(self, done: Repaired) -> list[str]:
        """What may be wrong with a spec that passes."""
        found = self._doubts(done.text)
        if lost := self.lost(done.text):
            found.insert(0, f"It had these before, and does not find them now: {', '.join(lost)}")
        short = sum(s.get("characters", 0) < READABLE for s in done.trial.sampled)
        if short:
            found.append(f"{short} of {len(done.trial.sampled)} chapters read are very short")
        if junk := self.junk([*self.bodies(done.text, done.trial).values()]):
            found.append("A chapter has text that is not part of the story, such as a menu")
            done.log += [f"a chapter {line}" for line in junk]
        return found


def _plain(text: str) -> str:
    """The letters and digits of *text*, without its markup."""
    return re.sub(r"\W+", "", re.sub(r"<[^>]+>", " ", unescape(text or ""))).lower()


def _marks(node: Tag, url: str) -> set[str]:
    """What sets a row apart, each as a selector for *node* or for something around it."""
    row, inside = node, False
    while row.parent is not None and row.name not in ("li", "tr"):
        links = {a.get("href") for a in row.parent.select("a[href]")}
        if len(links) > 1 or row.parent.name in ("ul", "ol", "tbody", "table", "body"):
            break
        row, inside = row.parent, True
    around = f"{row.name}{{}} *" if inside else "{}"
    marks = {around.format(f".{name}") for name in _names(row)}
    for child in row.find_all(True):
        marks |= {around.format(f":has(.{name})") for name in _names(child)}
    if row is not node:
        marks |= {f".{name}" for name in _names(node)}
    for sign in PADLOCKS & set(row.get_text()):
        marks.add(around.format(f":-soup-contains('{sign}')"))
    return marks | {f"[href*='//{urlsplit(url).netloc}/']"}


def _names(node: Tag) -> list[str]:
    """The classes that stand for something, without utilities (`w-1/2`) and numbers of one row."""
    names = node.get("class") or []
    return [n for n in names if re.fullmatch(r"[A-Za-z_-][\w-]*", n) and not re.search(r"\d{3}", n)]


def _called(mark: str) -> str:
    """A mark in words."""
    if PADLOCKS & set(mark):
        return "with a padlock"
    if host := re.search(r"//([^/]+)/", mark):
        return f"that lead to {host[1]}"
    return "marked " + re.findall(r"\.([\w-]+)", mark)[-1]


def _stripping(pipe: list, strip: list[str]) -> list:
    """*pipe* that also takes *strip* out, in its own first step where that does such a thing."""
    first = pipe[0] if pipe else None
    if isinstance(first, dict) and isinstance(first.get("strip_css"), list):
        return [{"strip_css": [*first["strip_css"], *strip]}, *pipe[1:]]
    return [{"strip_css": strip}, *pipe]


def _shows(node: Tag, gone: set[int]) -> bool:
    """Whether anything of *node* is left once the elements in *gone* are taken out."""
    if gone & {id(near) for near in [node, *node.parents]}:
        return False
    texts = [text for text in node.find_all(string=True) if text.strip()]
    return not texts or any(not gone & {id(near) for near in text.parents} for text in texts)


def _titled(rows: list[Tag], items: dict[str, Any]) -> bool:
    """Whether the place of a chapter's title is there in the new rows."""
    title = (items.get("fields") or {}).get("title") or {}
    css = title.get("css")
    if not isinstance(css, str) or title.get("fallback"):
        return True
    return any(row.select_one(css) for row in rows)


def _apart(one: str, other: str) -> float:
    """How different two texts are in length: 0 is the same, and 0.7 is twice as long."""
    return abs(math.log((len(one) + 1) / (len(other) + 1)))


def holding(soup: BeautifulSoup, body: str) -> Tag | None:
    """The smallest element that holds nearly all the lines of *body*."""
    lines = [plain for line in re.split(r"</p>|<br", body) if len(plain := _plain(line)) > 15]
    node, held = soup.body, None
    while node is not None and lines:
        text = _plain(node.get_text(" "))
        if sum(line in text for line in lines) < 0.9 * len(lines):
            break
        held = node
        # The only child that can hold them all is the one with the most text.
        children = node.find_all(True, recursive=False)
        node = max(children, key=lambda child: len(child.get_text()), default=None)
    return held


def _outcome(trial: Trial) -> str:
    read = sum(bool(s.get("ok")) for s in trial.sampled)
    return f"{trial.chapters} chapters, {read} of {len(trial.sampled)} read"


def _same(one: str, other: str) -> bool:
    return one.split("#")[0].rstrip("/") == other.split("#")[0].rstrip("/")


def _different(pages: list[Fetched]) -> list[Fetched]:
    """The pages with links in them, each address once, the first page of a long list only."""
    found = {page.url: page for page in reversed(pages) if "<a" in page.text}
    return list(reversed(found.values()))[:3]


# --- Writing the change ---------------------------------------------------------------------------


def _child(parent: Any, wanted: Any, inside: str = "") -> Any:
    """What a spec has to say so that, merged over *parent*, it comes to *wanted*.

    *inside* is the key that holds them. A field that only the rows of *parent* have stays, empty.
    """
    if not (isinstance(parent, dict) and isinstance(wanted, dict)):
        return wanted
    out: dict[str, Any] = {key: _gone(key, inside) for key in parent if key not in wanted}
    for key, value in wanted.items():
        old = parent.get(key)
        if key == "fallback" and isinstance(old, list) and value[-len(old) :] == old:
            value = value[: -len(old)]  # A parent's fallbacks follow the child's by themselves.
        elif key in parent and old == value:
            continue
        out[key] = _child(old, value, key)
    return out


def _gone(key: str, inside: str) -> Any:
    """What takes an inherited *key* out of the mapping that *inside* names."""
    if inside == "fields":
        return ""  # The schema has no null for a field of a row, but an empty one reads nothing.
    if key == "require":
        # Null takes it out of the nearest base only. Where that one extends another with a `require`
        # of its own, that would come back, name a field that is empty now, and drop every row.
        return []
    return None


def rewrite(text: str, before: dict[str, Any], after: dict[str, Any]) -> str:
    """*text* changed from saying *before* to saying *after*.

    Only the lines that differ are written again, so the comments and the layout of the others stay.
    """
    changed = _edit(text, before, after, ())
    if parse_yaml(changed) == after:
        return changed
    return dumped(after)


def _edit(text: str, before: dict[str, Any], after: dict[str, Any], path: tuple) -> str:
    # What goes is taken out last, so that a mapping is never empty in between.
    for key in [*after, *(k for k in before if k not in after)]:
        old, new = before.get(key), after.get(key)
        if key in before and key in after and old == new:
            continue
        here = _node(text, (*path, key)) if key in before else None
        inside = _node(text, path)
        both = here is not None and key in after and type(old) is type(new)
        if both and new and isinstance(new, dict) and not here.flow_style:
            text = _edit(text, old, new, (*path, key))
        elif both and new and old and isinstance(new, list):
            text = _edit_list(text, old, new, (*path, key))
        elif here is not None and key in after and (inside.flow_style or _short(old, new, here)):
            text = _put(text, here, _flow(new, key))
        elif inside.flow_style:
            return _put(text, inside, _flow(after))
        else:
            text = _swap(text, inside, key, {key: new} if key in after else None)
    return text


def _edit_list(text: str, old: list, new: list, path: tuple) -> str:
    """Change only the steps of a list that differ, so the comments between them stay."""
    node = _node(text, path)
    if node.flow_style:
        if new[: len(old)] != old:
            return _put(text, node, _flow(new, path[-1]))
        end = node.value[-1].end_mark.index
        more = "".join(f", {_flow(item, path[-1])}" for item in new[len(old) :])
        return text[:end] + more + text[end:]
    names = [[_named(item) for item in items] for items in (old, new)]
    # From the end, so that the places of what comes before stay the same.
    for what, a, b, c, d in reversed(SequenceMatcher(None, *names, autojunk=False).get_opcodes()):
        if what != "equal":
            text = _swap_items(text, _node(text, path), a, b, new[c:d])
            continue
        for at, (one, other) in enumerate(zip(old[a:b], new[c:d], strict=True), a):
            if one == other:
                continue
            [(key, was)], [(_, now)] = one.items(), other.items()
            if was and now and isinstance(was, list) and isinstance(now, list):
                text = _edit_list(text, was, now, (*path, at, key))
            elif was and now and isinstance(was, dict) and isinstance(now, dict):
                text = _edit(text, was, now, (*path, at, key))
            else:
                text = _swap_items(text, _node(text, path), at, at + 1, [other])
    return text


def _named(item: Any) -> str:
    """What makes two items of a list the same one, though its value changed."""
    if isinstance(item, dict) and len(item) == 1:
        return "one " + next(iter(item))
    return json.dumps(item, sort_keys=True, default=str)


def _swap_items(text: str, node: Any, start: int, end: int, items: list) -> str:
    """*text* with the items from *start* to *end* of a list replaced by *items*."""
    lines = text.rstrip("\n").splitlines(keepends=True)
    lines[-1] = lines[-1].rstrip("\n") + "\n"
    margin = " " * node.start_mark.column
    block = [margin + line for line in dumped(items).splitlines(keepends=True)] if items else []
    starts = [item.start_mark.line for item in node.value]
    after = max(min(node.end_mark.line, len(lines)), starts[-1] + 1)

    def top(at: int) -> int:
        """The first line of an item, with the comment above it, which is about that item."""
        line = starts[at] if at < len(starts) else after
        while line > (starts[at - 1] + 1 if at else 0) and _idle(lines[line - 1]):
            line -= 1
        return line

    first = starts[start] if start < end else top(start)
    return "".join([*lines[:first], *block, *lines[top(end) if start < end else first :]])


def _idle(line: str) -> bool:
    return line.lstrip()[:1] in ("", "#")


def _put(text: str, node: Any, value: str) -> str:
    end = "\n" if getattr(node, "style", None) in ("|", ">") else ""
    return text[: node.start_mark.index] + value + end + text[node.end_mark.index :]


def _node(text: str, path: tuple) -> Any:
    node: Any = yaml.compose(text)
    for name in path:
        if isinstance(name, int):
            node = node.value[name]
        else:
            node = next(value for key, value in node.value if key.value == str(name))
    return node


def _short(old: Any, new: Any, node: Any) -> bool:
    """Whether the new value goes where the old one stood, on its one line."""
    single = node.start_mark.line == node.end_mark.line or getattr(node, "style", None) in tuple(
        "|>\"'"
    )
    return single and not isinstance(new, list) and (isinstance(new, str) or isinstance(old, dict))


def _flow(value: Any, key: Any = None) -> str:
    """*value* on one line. *key* is what it belongs to: the steps of a pipe go without quotes."""
    if isinstance(value, dict):
        parts = [f"{_flow(k, 'pipe')}: {_flow(v, k)}" for k, v in value.items()]
        return "{ " + ", ".join(parts) + " }" if parts else "{}"
    if isinstance(value, list):
        return "[" + ", ".join(_flow(item, key) for item in value) + "]"
    if not isinstance(value, str):
        return json.dumps(value)
    if key == "pipe" and WORD.fullmatch(value) and yaml.safe_load(value) == value:
        return value
    return yaml.safe_dump(value, default_style='"', allow_unicode=True, width=10_000).strip()


def _swap(text: str, mapping: Any, key: str, value: dict[str, Any] | None) -> str:
    """*text* with *key* of a mapping written again, added or taken out."""
    lines = text.rstrip("\n").splitlines(keepends=True)
    lines[-1] = lines[-1].rstrip("\n") + "\n"
    margin = " " * mapping.start_mark.column
    block = ""
    if value is not None:
        block = "".join(margin + line for line in dumped(value).splitlines(keepends=True))
    starts = [(k.start_mark.line, k.value) for k, _ in mapping.value]
    last = min(mapping.end_mark.line, len(lines)) if margin else len(lines)
    ends = [line for line, _ in starts[1:]] + [max(last, starts[-1][0] + 1)]
    for (start, name), end in zip(starts, ends, strict=True):
        if name != str(key):
            continue
        # A comment above the next key is about that key.
        while end > start + 1 and _idle(lines[end - 1]):
            end -= 1
        return "".join([*lines[:start], block, *lines[end:]])
    if key == "css":  # What a stage reads comes before what it does with it.
        return "".join([*lines[: starts[0][0]], block, *lines[starts[0][0] :]])
    end = ends[-1]
    while end > starts[-1][0] + 1 and _idle(lines[end - 1]):
        end -= 1
    return "".join([*lines[:end], "" if margin else "\n", block, *lines[end:]])
