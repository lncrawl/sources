"""Draft a definition from a link somebody sent.

`poe draft <url>` does this on your own computer, and the "Draft or fix a source" workflow does it for a
request. The workflow runs this without any permission to write to the repository. What it leaves in
the output folder is read by `publish_draft.py`, in a job that never touches the site.

A site is only called unreadable when its pages were read. Many sites refuse the machines GitHub
runs this on and work at home, so a page that did not open is its own result.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from bs4 import BeautifulSoup
from build_spec import SHOWN, Built, build
from find_search import look_for_search
from find_text import text_of
from requests import RequestException
from scraper.exceptions import Blocked
from scraper.failure import status_code
from sourcelib.net.protocol import Fetched, Fetcher
from sourcelib.net.scraper import ScraperFetcher, describe_failure
from sourcelib.repository import normalise_host
from sourcelib.tools.draft import SharingFetcher
from sourcelib.tools.render import format_trial

ROOT = Path(__file__).resolve().parents[2]

#: Seconds. A site that takes longer is one to look at by hand.
TIME_LIMIT = 900
#: Seconds to wait before asking again, for a failure that may pass by itself.
WAITS = (15, 60)
#: How many pages are asked for again. A site that is down would use up the time for the rest.
PATIENCE = 5
#: The results that come with a definition.
MADE = ("drafted", "partly", "built", "fixed", "moved", "back")
BUSY = {429, 500, 502, 503, 504}
#: The page is not there, whoever asks.
GONE = {404, 410}
#: How the title and the heading of such a page start, where the site answers as if all was well.
MISSING = re.compile(
    r"\W*(?:(?:error|oops|sorry|whoops)\W+)*(?:404\W+(?:error|not found|page)|404$|(?:not|nothing) found"
    r"|(?:th(?:e|is|at)\W+)?(?:page|novel|story|series|book|post|content)\b.{0,25}?"
    r"(?:not found|not exist|n.t exist|n.t be found|no longer|not available|n.t available))",
    re.IGNORECASE,
)


def may_pass(error: Exception) -> bool:
    """Whether the network or the site only stumbled, so that asking again can help."""
    if (code := status_code(error)) is not None:
        return code in BUSY
    if isinstance(error, Blocked):
        return error.layer is None  # Nothing refused: there was no answer at all.
    return isinstance(error, (RequestException, OSError))


class PatientFetcher:
    """Asks again when the network or the site stumbled.

    A challenge or a refusal is not asked again: the answer would be the same, and each try makes
    such a site trust this address a little less.
    """

    def __init__(self, inner: ScraperFetcher) -> None:
        self.inner = inner
        self.left = PATIENCE

    def fetch(self, method: str, url: str, **options: Any) -> Fetched:
        for number, wait in enumerate(WAITS):
            try:
                return self.inner.fetch(method, url, **options)
            except Exception as error:
                if not may_pass(error) or self.left <= 0:
                    raise
                self.left -= number == 0
                print(f"{url} did not answer, trying again in {wait} seconds", file=sys.stderr)
                time.sleep(wait)
        return self.inner.fetch(method, url, **options)

    def render(self, url: str, *, wait_for: str | None = None) -> Fetched:
        return self.inner.render(url, wait_for=wait_for)


def links_in(text: str) -> list[str]:
    """Every link to a page. A home page is often given with a novel, and is none."""
    links = re.findall(r"https?://[^\s<>\"'()\[\]]+", text)
    return [link for link in links if urlsplit(link).path.strip("/")]


def link_in(text: str) -> str | None:
    return next(iter(links_in(text)), None)


def run(*args: str) -> tuple[bool, str]:
    """Run one `sourcelib` command. A list, so nothing in a link reaches a shell."""
    command = [sys.executable, "-m", "sourcelib", *args]
    try:
        done = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, timeout=TIME_LIMIT, check=False
        )
    except subprocess.TimeoutExpired:
        return False, f"Gave up after {TIME_LIMIT // 60} minutes"
    return done.returncode == 0, (done.stdout + done.stderr).strip()


def missing(page: Fetched, url: str) -> bool:
    """Whether the site says that there is no such page, though it answers as if all was well."""
    if normalise_host(page.url) == normalise_host(url) and urlsplit(page.url).path in ("", "/"):
        return urlsplit(url).path.strip("/") != ""  # Sent to the front page.
    soup = BeautifulSoup(page.text, "lxml")
    if soup.title is None or not MISSING.match(text_of(soup.title)):
        return False
    # The first heading is often the name of the site.
    headings = [text_of(node) for node in soup.select("h1, h2")]
    return not headings or any(MISSING.match(text) for text in headings)


def saved(before: set[Path]) -> Path | None:
    """The spec that did not exist before. The site may have moved, so the link does not name it."""
    return next(iter(set((ROOT / "specs").glob("*.yaml")) - before), None)


def known(host: str) -> dict[str, Any] | None:
    if (ROOT / "specs" / f"{host}.yaml").exists():
        return {"status": "known", "host": host}
    disabled = ROOT / "disabled" / f"{host}.yaml"
    if disabled.exists():
        reason = yaml.safe_load(disabled.read_text(encoding="utf-8")).get("disabled")
        return {"status": "disabled", "host": host, "report": str(reason)}
    return None


def draft(url: str) -> dict[str, Any]:
    host = normalise_host(url)
    if answer := known(host):
        return answer
    with ScraperFetcher(origin=url) as live:
        fetcher = SharingFetcher(PatientFetcher(live))
        try:
            page = fetcher.fetch("GET", url)
        except Exception as error:
            report = "\n".join(describe_failure(error, url))
            status = "gone" if status_code(error) in GONE else "unreachable"
            return {"status": status, "host": host, "report": report}
        if missing(page, url):
            return {"status": "gone", "host": host, "report": f"{url} leads to {page.url}"}
        # The site may have moved to an address that is known already.
        host = normalise_host(page.url)
        if answer := known(host):
            return answer

        before = set((ROOT / "specs").glob("*.yaml"))
        works, report = run("new", "--", url)
        if path := saved(before):
            if works:
                # A recording replays offline on every later pull request. Without one the spec
                # still works.
                run("run", "record", str(path), url)
            status = "drafted" if works else "partly"
            return search_too({"status": status, "host": path.stem, "report": report}, url, fetcher)
        result = from_rules(url, host, build(url, fetcher, ROOT), report)
        return search_too(result, url, fetcher) if result["status"] in MADE else result


def search_too(result: dict[str, Any], url: str, fetcher: Fetcher) -> dict[str, Any]:
    """Try the search of a new spec, and add one where it has none. Its base may be wrong about it."""
    path = ROOT / "specs" / f"{result['host']}.yaml"
    looked = look_for_search(path, url, fetcher, path.read_text(encoding="utf-8"))
    if looked.changes:
        path.write_text(looked.text, encoding="utf-8")
    found = {
        "search": looked.answer.verdict,
        "report": "\n".join([result["report"], "", *looked.log]),
        "doubts": [*result.get("doubts", []), *looked.doubts],
    }
    return result | found


def from_rules(url: str, host: str, built: Built, report: str) -> dict[str, Any]:
    """The result when no template fits and the spec had to be worked out."""
    log = "\n".join(built.log)
    if built.ok and built.trial:
        path = ROOT / "specs" / f"{host}.yaml"
        path.write_text(built.text, encoding="utf-8")
        run("run", "record", str(path), url)
        report = f"{format_trial(built.trial)}\n\n{log}"
        return {"status": "built", "host": host, "report": report, "doubts": built.doubts}
    if built.failed and not built.opened:
        report = f"The page of the novel opened, but none of its chapters did.\n\n{log}"
        return {"status": "unreachable", "host": host, "report": report}
    lists = "\n".join(f"  {links.describe()}" for links in built.lists[:SHOWN])
    found = f"Links that may be the chapters:\n{lists}" if lists else "No list of chapters found."
    return {"status": "unread", "host": host, "report": f"{report}\n\n{found}\n\n{log}"}


def finish(result: dict[str, Any], url: str | None, output: Path | None) -> None:
    """Print the result, or leave it with its files in *output* for the job that publishes it."""
    host = result.get("host")
    made = result["status"] in MADE
    if output is None:
        print(result.get("report", ""))
        for change in result.get("changes", []):
            print(f"changed: {change}")
        for doubt in result.get("doubts", []):
            print(f"look: {doubt}")
        print(f"\n{result['status']}{f': specs/{host}.yaml' if made else ''}")
        raise SystemExit(not made and result["status"] != "works")

    output.mkdir(parents=True, exist_ok=True)
    for name in (f"specs/{host}.yaml", f"fixtures/{host}/recording.json.gz"):
        source = ROOT / name
        if made and source.exists():
            target = output / "files" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
    text = json.dumps({**result, "url": url}, ensure_ascii=False, indent=2)
    (output / "result.json").write_text(text, encoding="utf-8")
    print(text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("url", nargs="?", help="A novel on the site. Else the text in $REQUEST")
    parser.add_argument(
        "-o", "--output", type=Path, help="Where to leave the result for a workflow"
    )
    parser.add_argument(
        "--headed", action="store_true", help="Show the browser, to answer a check in it"
    )
    options = parser.parse_args()
    if options.headed:
        os.environ["SOURCELIB_BROWSER"] = "headed"  # A flag is the same in every shell.

    url = link_in(options.url or os.environ.get("REQUEST", ""))
    result = draft(url) if url else {"status": "no-link"}
    if url and result["status"] == "disabled":
        from fix_source import fix  # That module builds on this one.

        result = fix(url)  # A site that was turned off may work again.
    finish(result, url, options.output)


if __name__ == "__main__":
    main()
