"""Check that the oldest supported app can read every served spec.

An installed app reads what is published here with the interpreter it was built with. That one
refuses a whole spec over a key or step it does not know, so the site disappears from the app at its
next sync. In a base, one new key does that to every spec extending it.

`poe compat` runs this with that older interpreter instead of the one in uv.lock.
"""

from __future__ import annotations

import sys
from importlib.metadata import version
from pathlib import Path

from sourcelib import Repository

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    interpreter = f"lncrawl-sourcelib {version('lncrawl-sourcelib')}"
    repository = Repository(ROOT)
    paths = sorted((ROOT / "specs").glob("*.yaml"))
    if not paths:
        print("found no specs to check", file=sys.stderr)
        return 1

    # By reason, because one line in a base is one mistake, however many sites it takes down.
    hosts: dict[str, list[str]] = {}
    for path in paths:
        for problem in repository.problems(path):
            hosts.setdefault(str(problem), []).append(path.stem)
    if not hosts:
        print(f"ok: {interpreter} reads all {len(paths)} served specs")
        return 0

    for reason, names in sorted(hosts.items(), key=lambda item: -len(item[1])):
        more = f" and {len(names) - 3} more" if len(names) > 3 else ""
        print(f"{reason}\n    {', '.join(names[:3])}{more}", file=sys.stderr)

    refused = len({name for names in hosts.values() for name in names})
    print(
        f"\n{interpreter} refuses {refused} of {len(paths)} served specs, so the apps that have it "
        "would lose those sites.\nLeave out what it does not know. If those apps no longer have to "
        "work, raise the version in the `compat` task in pyproject.toml.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
