"""Find out what is wrong with a site somebody reported, and repair its definition.

`poe fix <url>` does this on your own computer, and the "Draft or fix a source" workflow does it for a
report. As there, this part may write nothing to the repository, and `publish_draft.py` reads what
it leaves.

Most reports are about a site that refused somebody for a while, or about a fix that is not released
yet. So the first question is whether the definition reads the novel at all, and a change is only
made where the pages show that one is needed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from build_spec import shape
from check_recordings import accepted, check
from draft_source import (
    GONE,
    ROOT,
    PatientFetcher,
    draft,
    finish,
    link_in,
    links_in,
    missing,
    run,
)
from find_search import look_for_search
from repair_spec import Repaired, Repairer, Watching, _same, broken, remember, rewrite
from scraper.exceptions import Blocked
from scraper.failure import status_code
from sourcelib.net.protocol import Fetched, Fetcher
from sourcelib.net.scraper import ScraperFetcher, describe_failure
from sourcelib.repository import Repository, normalise_host
from sourcelib.spec.parse import parse_yaml
from sourcelib.tools.draft import SharingFetcher
from sourcelib.tools.render import format_trial

PUBLISHED = "https://lncrawl.github.io/sources/manifest.json"
#: The answers of the report form, by the words that tell them apart.
SYMPTOMS = {
    "count is too low": "low",
    "count is too high": "high",
    "Wrong or missing title": "title",
    "Chapters are empty": "empty",
    "contain adverts": "junk",
    "Search does not work": "search",
}


def fix(url: str, report: str = "") -> dict[str, Any]:
    host = normalise_host(url)
    path = definition(host)
    if path is None:
        # Nobody has written it yet, so what the report asks for is a new source.
        result = draft(url)
        moved = result["host"] if result["status"] in ("known", "disabled") else host
        return result if moved == host else fix(url.replace(host, moved), report)

    was = path.read_text(encoding="utf-8")
    own = parse_yaml(was)
    text = rewrite(was, own, {key: value for key, value in own.items() if key != "disabled"})
    pace = Repository(ROOT).pace(path)
    with ScraperFetcher(origin=pace.origin or url, rate_limit=pace.rate_limit) as live:
        shared = SharingFetcher(PatientFetcher(live))
        shared.may_render = True
        case = Case(url, host, path, text, Watching(shared), report)
        result = case.settle()
        if "disabled" in own:
            result = case.turned_off(result, str(own["disabled"]))
        if result["status"] in ("fixed", "moved", "back"):
            case.search(result)
            case.save(result)
    return result


def turned_away(error: Exception) -> bool:
    """Whether the site or the network refused, which says nothing about the definition."""
    code = status_code(error)
    return code in {401, 403, 429, 503} if code else isinstance(error, (Blocked, OSError))


def definition(host: str) -> Path | None:
    paths = (ROOT / folder / f"{host}.yaml" for folder in ("specs", "disabled"))
    return next((path for path in paths if path.exists()), None)


class Case:
    """One report, and what came of it."""

    def __init__(
        self, url: str, host: str, path: Path, text: str, site: Watching, report: str
    ) -> None:
        self.url, self.host, self.path, self.text, self.site = url, host, path, text, site
        self.symptom = next((name for words, name in SYMPTOMS.items() if words in report), "")
        self.named = [link for link in links_in(report) if not _same(link, url)]
        self.memory = remember(path, text, ROOT)
        self.log: list[str] = []

    def settle(self) -> dict[str, Any]:
        tool = self.repairer(self.url)
        trial = tool.run(self.text)
        self.log.append(format_trial(trial))
        page = self.site.seen.get(self.url)
        if trial.ok and not (page and missing(page, self.url)):
            return self.reads(tool, trial)

        try:
            page = self.site.fetch("GET", self.url)
        except Exception as error:
            self.log += describe_failure(error, self.url)
            return self.result("gone" if status_code(error) in GONE else "unreachable")
        if missing(page, self.url):
            self.log.append(f"{self.url} leads to {page.url}")
            return self.result("gone")
        refused = [link for link, error in self.site.failed.items() if turned_away(error)]
        if (moved := normalise_host(page.url)) != self.host:
            if not self.site_moved(moved):
                self.log.append(f"{self.url} leads to {page.url}, but the site has not moved")
                return self.result("gone")
            return self.moved(moved, page)
        if refused and (trial.error or trial.chapters):
            for link in refused[:3]:
                self.log += describe_failure(self.site.failed[link], link)
            return self.result("unreachable")
        return self.repair(trial)

    def repairer(self, url: str, path: Path | None = None) -> Repairer:
        tool = Repairer(path or self.path, url, self.site, ROOT, self.memory)
        tool.named = self.named if _same(url, self.url) else []
        if self.symptom == "empty":
            tool.sample = 10  # Usually only some are, and three may miss them.
        return tool

    def result(self, status: str, done: Repaired | None = None, **facts: Any) -> dict[str, Any]:
        log = [*self.log, *(done.log if done else [])]
        if done and done.ok:
            log = [format_trial(done.trial), *(done.log[-20:])]
        found = {"status": status, "host": self.host, "report": "\n".join(log), **facts}
        if done:
            found |= {"changes": done.changes, "doubts": done.doubts, "stuck": done.stuck}
            self.text = done.text
        return found

    # --- It reads the novel -------------------------------------------------------------------

    def reads(self, tool: Repairer, trial: Any) -> dict[str, Any]:
        done = tool.improve(self.text, trial, self.symptom)
        if done.changes:
            return self.result("fixed", done)
        facts = {
            "symptom": self.symptom,
            "chapters": trial.chapters,
            "left_out": sum(trial.skipped.values()),
            "unreleased": unreleased(self.path, self.site),
        }
        if self.symptom == "junk" and (reason := accepted().get(self.host)):
            done.doubts.insert(0, reason.partition(". ")[0].rstrip("."))
        result = self.result("works", done, **facts)
        # Nobody says so when the novel is found by its link and not by its name.
        if self.symptom in ("search", ""):
            self.search(result)
            if result["changes"]:
                result["status"] = "fixed"
        return result

    def search(self, result: dict[str, Any]) -> None:
        """Try the search, and repair it. One is only added where the report asks for it."""
        if "search" in result:
            return
        add = self.symptom == "search"
        looked = look_for_search(self.path, self.url, self.site, self.text, add=add)
        self.text = looked.text
        result["search"] = looked.answer.verdict
        result["report"] = "\n".join([result["report"], "", *looked.log])
        for name, found in (("changes", looked.changes), ("doubts", looked.doubts)):
            result[name] = [*result.get(name, []), *found]

    # --- It does not ----------------------------------------------------------------------------

    def repair(self, trial: Any) -> dict[str, Any]:
        """Repair it with the recorded novel, which is known, and then with the reported one."""
        text, known, works, first = self.text, None, False, None
        if self.memory and not _same(self.memory.url, self.url):
            known = self.repairer(self.memory.url)
            works = known.run(text).ok
            if works and self.no_novel():
                return self.result("no-novel")
            if not works and self.opens(self.memory.url):
                first = known.repair(text)
                self.log += first.log
                text = first.text if first.ok else text
            if not works and not (first and first.ok):
                known = first = None
        done = self.repairer(self.url).repair(text)
        if done.ok and known and not known.keeps(text, done.text):
            done.log.append("What reads this page does not read the recorded novel as before")
            done = Repaired(text, trial, stuck=broken(trial), log=done.log)
        if not done.ok and first:
            self.log += done.log
            first.doubts.insert(0, "The novel in the report is not read, only the recorded one")
            self.compare(first, self.memory.url)
            return self.result("fixed", first)
        if not done.ok and works and not trial.chapters:
            # The site is as it was, so a page without a list of chapters is of another kind.
            self.log += done.log
            return self.result("no-novel")
        if not done.ok:
            return self.result("unfixed", done)
        done.changes = (first.changes if first else []) + done.changes
        if not done.doubts:
            done.doubts = self.repairer(self.url).look_again(done)
        self.compare(done, self.url)
        return self.result("fixed", done)

    def no_novel(self) -> bool:
        """Whether the link is another kind of page than the novel that still works."""
        assert self.memory
        chapters = {shape(link) for link in self.memory.chapters}
        mine = shape(self.url)
        return mine != shape(self.memory.url) and (mine in chapters or self.url.count("/") > 5)

    def opens(self, url: str) -> bool:
        try:
            self.site.fetch("GET", url)
        except Exception as error:
            self.log += describe_failure(error, url)
            return False
        return True

    def compare(self, done: Repaired, url: str) -> None:
        """Say what the recorded novel lost, where it is the one that was repaired."""
        if self.memory and _same(self.memory.url, url):
            before, after = len(self.memory.chapters), done.trial.chapters
            if after < before:
                done.doubts.insert(0, f"It had {before} chapters when it was recorded, not {after}")

    def site_moved(self, host: str) -> bool:
        """Whether the site itself leads to *host*, and not only the link in the report.

        Anybody writes that link, and on a site with a page that sends readers on to other sites it
        can lead anywhere. Where the definition's own address and its recorded novel lead is up to
        the site, so a move is only believed from one of those.
        """
        own = [str(parse_yaml(self.text).get("base_url") or "")]
        if self.memory:
            own.append(self.memory.url)
        for url in filter(None, own):
            try:
                landed = self.site.fetch("GET", url)
            except Exception as error:
                self.log += describe_failure(error, url)
                continue
            if normalise_host(landed.url) == host:
                return True
        return False

    def moved(self, host: str, page: Fetched) -> dict[str, Any]:
        """The site answers at another address."""
        if definition(host):
            return self.result("moved-known", now=host)
        own = parse_yaml(self.text)
        origin = "/".join(page.url.split("/")[:3])
        text = rewrite(self.text, own, own | {"base_url": f"{origin}/"})
        path = ROOT / "specs" / f"{host}.yaml"
        self.memory = None
        done = Repairer(path, page.url, self.site, ROOT).repair(text)
        if not done.ok:
            return self.result("unfixed", done, now=host)
        used = [
            other.stem
            for other in (ROOT / "specs").glob("*.yaml")
            if f"specs/{self.host}.yaml" in other.read_text(encoding="utf-8")
        ]
        if used:
            done.doubts.insert(
                0, f"{len(used)} other sources extend this one, and need its new name"
            )
        result = self.result("moved", done, was=self.host)
        self.url, self.host, self.path = page.url, host, path
        return result | {"host": host}

    def turned_off(self, result: dict[str, Any], reason: str) -> dict[str, Any]:
        """The answer for a site in `disabled/`: turned on again if it reads, or why it is off."""
        if result["status"] in ("works", "fixed"):
            result |= {"status": "back"}
            self.path = ROOT / "specs" / self.path.name
        elif result["status"] != "moved":
            result |= {"status": "disabled"}
        result["report"] = f"Turned off because: {reason}\n\n{result['report']}"
        return result

    def save(self, result: dict[str, Any]) -> None:
        """Write the definition, and record the site as it is now."""
        old = definition(result.get("was") or self.host)
        self.path.write_text(self.text, encoding="utf-8")
        if old and old != self.path:
            old.unlink()
            result["replaces"] = str(old.relative_to(ROOT))
        novels = [self.memory.url] if self.memory else []
        if not any(run("run", "record", str(self.path), url)[0] for url in [*novels, self.url]):
            result["doubts"] = ["It could not be recorded again", *result.get("doubts", [])]
        elif self.host in accepted() and not any(check(self.host)[1:]):
            stale = "The list of what is left in on purpose names this site, and need not any more"
            result["doubts"] = [stale, *result.get("doubts", [])]


def unreleased(path: Path, fetcher: Fetcher) -> bool:
    """Whether the apps have another version of this definition than this repository."""
    try:
        published = json.loads(fetcher.fetch("GET", PUBLISHED).text)
    except Exception:
        return False
    shas = {
        entry["file"]: entry["sha"]
        for group in published.values()
        if isinstance(group, dict)
        for entry in group.values()
        if isinstance(entry, dict) and "file" in entry
    }
    names, seen = [str(path.relative_to(ROOT))], set()
    while names:
        name = names.pop()
        seen.add(name)
        names += [
            other
            for other in re.findall(
                r"(?:base|specs|hooks)/[\w./-]+\.(?:yaml|py)", (ROOT / name).read_text("utf-8")
            )
            if other not in seen and (ROOT / other).exists()
        ]
    return any(
        name in shas and shas[name] != hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in seen
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("url", nargs="?", help="The novel that shows the problem. Else $REQUEST")
    parser.add_argument(
        "-o", "--output", type=Path, help="Where to leave the result for a workflow"
    )
    parser.add_argument(
        "--headed", action="store_true", help="Show the browser, to answer a check in it"
    )
    options = parser.parse_args()
    if options.headed:
        os.environ["SOURCELIB_BROWSER"] = "headed"  # A flag is the same in every shell.
    request = options.url or os.environ.get("REQUEST", "")
    url = link_in(request)
    finish(fix(url, request) if url else {"status": "no-link"}, url, options.output)


if __name__ == "__main__":
    main()
