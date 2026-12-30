"""Ask every searchable host to find the novel this repository already recorded from it.

Only this and the report on a pull request test a `search` stage. `try` skips it and a recording does
not hold it, so a search that finds nothing looks exactly like a search nobody has used. Sites do not
report the failure either: send a renamed form field or select a class the theme dropped and the
answer is `200` with the empty results page.

That is not hypothetical. On 2026-08-09 seven hosts were returning nothing: a search field renamed
from `searchkey` to `keyword` on one deployment of a family whose siblings still want the old name,
a heading that lost the class the selector matched on, an endpoint moved under `/novel-list/`, a
theme replaced wholesale. Every one of them passed every other gate.

**The query comes from the host's own fixture.** A recording stores the title of the novel it was
made from, so each host is asked for a book it demonstrably carries, and the check needs no list of
search terms to maintain and no guess about what language the site is in. A host with no fixture is
not checked, which is one more reason to record one.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
from collections import Counter
from typing import Any

from parts import add_part
from reporting import plain
from sourcelib import Repository
from sourcelib.tools.fixtures import hosts, load

ROOT = pathlib.Path(__file__).resolve().parents[2]

#: What the summary says about a host. The other verdicts need nobody to do anything: a refusal is
#: `health.yml`'s subject, and a spec cannot fix one.
WORDS = {
    "nothing": "finds nothing",
    "others": "gives results, but not the recorded novel",
    "timeout": "took too long",
}


def searchable(host: str) -> bool:
    """Whether this spec resolves to a search stage it claims to support.

    A spec that cannot be read stops the run. This once asked the command line, which had changed,
    and took its silence for a site without a search: for weeks the run passed and tested nothing.
    """
    repository = Repository(ROOT)
    spec = repository.read(repository.spec_path(host))
    return spec.search is not None and spec.can_search is not False


def ask(host: str, url: str, title: str, timeout: int) -> dict[str, Any]:
    """What `find_search.py` says, in a process of its own so that a browser that hangs can end."""
    script = pathlib.Path(__file__).with_name("find_search.py")
    command = [sys.executable, str(script), "--check", "--json", f"--title={title}"]
    try:
        done = subprocess.run(
            [*command, f"specs/{host}.yaml", url],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=ROOT,
        )
    except subprocess.TimeoutExpired:
        return {"verdict": "timeout", "detail": f"no answer in {timeout} seconds"}
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise SystemExit(f"{host}: the check itself failed\n{done.stderr}") from None


def summarise(rows: list[dict[str, Any]], tally: Counter[str], without: int) -> str:
    """The hosts somebody should look at, for the page of the run."""
    lines = [f"### {tally['found']} of {len(rows)} searches find the recorded novel\n"]
    if wrong := [row for row in rows if row["verdict"] in WORDS]:
        lines += ["| Host | Its search | Detail |", "|---|---|---|"]
        lines += [
            f"| {row['host']} | {WORDS[row['verdict']]} | {plain(row.get('detail', ''))} |"
            for row in wrong
        ]
    if tally["refused"]:
        lines.append(
            f"\n{tally['refused']} sites refused this machine, which says nothing about them."
        )
    if without:
        lines.append(
            f"\n{without} recorded sources have no search. `poe find-search` looks for one."
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hosts", nargs="*", help="Hosts to check. Empty means every fixture.")
    parser.add_argument("-o", "--output", default="search-health.json")
    parser.add_argument("--timeout", type=int, default=240)
    add_part(parser)
    args = parser.parse_args()

    rows: list[dict[str, Any]] = []
    # Shared out after the hosts without a search are gone, so that every part gets as many.
    wanted = [
        host for host in args.hosts or hosts(ROOT) if (ROOT / "specs" / f"{host}.yaml").exists()
    ]
    able = [host for host in wanted if searchable(host)]
    for host in able[args.part]:
        recording = load(ROOT, host)
        title = str(recording.expected.get("title") or "")
        if not title:
            rows.append({"host": host, "verdict": "no-title"})
            continue
        answer = ask(host, recording.url, title, args.timeout)
        rows.append({"host": host, "title": title, **answer})
        shown = answer.get("query") or str(answer.get("detail", ""))[:60]
        print(f"{host:34} {answer['verdict']:10} {answer.get('count', 0):>4}  {shown}", flush=True)

    tally = Counter(row["verdict"] for row in rows)
    report = {"tally": tally, "rows": rows}
    pathlib.Path(args.output).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as page:
            page.write(summarise(rows, tally, len(wanted) - len(able)))
    print("\n" + ", ".join(f"{count} {name}" for name, count in sorted(tally.items())))
    # Only this fails: the stage ran, the host answered, and nothing came back. Results without the
    # recorded novel may mean that the site does not have it any more.
    return 1 if tally["nothing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
