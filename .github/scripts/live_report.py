"""Run every spec a pull request changes against its live site.

Runs the pull request's own code, hooks included, so the job has no permission to write anything.
`post_report.py` turns the result into a comment, from the main branch.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from sourcelib.repository import Repository, normalise_host

ROOT = Path(__file__).resolve().parents[2]

#: A change to a base or a hook reaches every spec below it. A few show whether it works.
MAX_SPECS = 5

#: Seconds for one spec, and for its search.
TIME_LIMIT = 300
SEARCH_LIMIT = 150


def changed(base: str) -> list[str]:
    listed = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=AMR", f"{base}...HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return listed.stdout.splitlines()


def affected(names: list[str]) -> list[Path]:
    """The specs that changed, or, where only shared files did, some of those using them."""
    specs = [ROOT / n for n in names if n.startswith("specs/") and n.endswith(".yaml")]
    if specs:
        return specs
    shared = [n for n in names if n.startswith(("base/", "hooks/"))]
    return [
        path
        for path in sorted((ROOT / "specs").glob("*.yaml"))
        if any(name in path.read_text(encoding="utf-8") for name in shared)
        and novel_url(path.stem, "")
    ]


def novel_url(host: str, text: str) -> str | None:
    """A novel on *host*: one the pull request names, or the one that was recorded."""
    for url in re.findall(r"https?://[^\s<>\"'()\[\]`]+", text):
        if normalise_host(url) == host and len(urlsplit(url).path) > 1:
            return url
    try:
        from sourcelib.tools.fixtures import load

        return load(ROOT, host).url
    except Exception:
        return None


def trial(path: Path, url: str) -> tuple[bool, str]:
    command = [sys.executable, "-m", "sourcelib", "run", "try", str(path), url]
    try:
        done = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, timeout=TIME_LIMIT, check=False
        )
    except subprocess.TimeoutExpired:
        return False, f"Gave up after {TIME_LIMIT // 60} minutes"
    return done.returncode == 0, (done.stdout + done.stderr).strip()


def search(path: Path, url: str) -> str:
    """Whether the search finds the novel, in the one word that `find_search.py` has for it."""
    script = Path(__file__).with_name("find_search.py")
    command = [sys.executable, str(script), "--check", "--json", str(path), url]
    try:
        done = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, timeout=SEARCH_LIMIT, check=False
        )
        return str(json.loads(done.stdout)["verdict"])
    except (subprocess.TimeoutExpired, ValueError, KeyError):
        return ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--pull-request", type=int, required=True)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()

    text = os.environ.get("PR_BODY") or ""
    specs = affected(changed(args.base))
    results = []
    for path in specs[:MAX_SPECS]:
        host = path.stem
        url = novel_url(host, text)
        if url is None:
            results.append({"host": host, "ok": None, "report": ""})
            continue
        # Reading it here first gives a bad document its own message rather than a stack trace.
        problems = Repository(ROOT).problems(path)
        ok, report = (False, "\n".join(map(str, problems))) if problems else trial(path, url)
        # Nothing above runs the search, and one that is broken looks like one that found nothing.
        found = search(path, url) if ok else ""
        results.append({"host": host, "ok": ok, "report": report, "search": found})
        print(report, f"search: {found or 'not tried'}", sep="\n", end="\n\n")
    data = {
        "pull_request": args.pull_request,
        "results": results,
        "skipped": len(specs) - len(results),
    }
    args.output.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
