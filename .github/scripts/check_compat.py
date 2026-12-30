"""Check that the oldest supported app can read every served spec, and reads it the same way.

An installed app reads what is published here with the interpreter it was built with. That one
refuses a whole spec over a key or step it does not know, so the site disappears from the app at its
next sync. In a base, one new key does that to every spec extending it.

It can also accept a spec and merge it with its bases by older rules. Every other check here runs the
interpreter in uv.lock, so they would pass while the app reads the site another way.

One environment holds one version of the interpreter. So this runs in the one of uv.lock, and starts
itself again in another that has the older one.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

from sourcelib import Repository

ROOT = Path(__file__).resolve().parents[2]

PACKAGE = "lncrawl-sourcelib"

#: Not None, because a key that is set to null is not a key that is missing.
MISSING = object()


def served() -> list[Path]:
    return sorted((ROOT / "specs").glob("*.yaml"))


def as_text(value: Any) -> str:
    # YAML has dates, and JSON does not.
    return json.dumps(value, default=str)


def read_all() -> dict[str, Any]:
    """What the interpreter running this makes of every served spec."""
    repository = Repository(ROOT)
    problems: dict[str, list[str]] = {}
    resolved: dict[str, dict] = {}
    for path in served():
        found = [str(problem) for problem in repository.problems(path)]
        if found:
            problems[path.stem] = found
        else:
            resolved[path.stem] = repository.raw(path)
    return {"version": version(PACKAGE), "problems": problems, "resolved": resolved}


def read_all_with(oldest: str) -> dict[str, Any]:
    """The same from version *oldest* of the interpreter, in a process of its own."""
    # `--isolated` keeps it out of this environment.
    command = ["uv", "run", "--isolated", "--no-project", "--with", f"{PACKAGE}=={oldest}"]
    done = subprocess.run(
        [*command, "python", str(Path(__file__).resolve()), oldest, "--read"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if done.returncode:
        raise SystemExit(f"could not read the specs with {PACKAGE} {oldest}")
    return json.loads(done.stdout)


def differences(old: Any, new: Any, where: str = "") -> list[str]:
    """The keys that *old* and *new* do not agree on, each as a dotted path."""
    if isinstance(old, dict) and isinstance(new, dict):
        return [
            found
            for key in sorted({*old, *new})
            for found in differences(
                old.get(key, MISSING), new.get(key, MISSING), f"{where}.{key}" if where else key
            )
        ]
    return [] if old == new else [where]


def show(hosts: dict[str, list[str]]) -> None:
    """Print *hosts* by reason, because one line in a base is one mistake, however many sites it hits."""
    for reason, names in sorted(hosts.items(), key=lambda item: -len(item[1])):
        more = f" and {len(names) - 3} more" if len(names) > 3 else ""
        print(f"{reason}\n    {', '.join(names[:3])}{more}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("oldest", help="version of the interpreter in the oldest supported app")
    parser.add_argument(
        "--read", action="store_true", help="print what the interpreter running this reads, as JSON"
    )
    args = parser.parse_args()
    if args.read:
        print(as_text(read_all()))
        return 0

    paths = served()
    if not paths:
        print("found no specs to check", file=sys.stderr)
        return 1

    old = read_all_with(args.oldest)
    oldest = f"{PACKAGE} {old['version']}"
    locked = version(PACKAGE)

    refused: dict[str, list[str]] = {}
    for host, problems in old["problems"].items():
        for problem in problems:
            refused.setdefault(problem, []).append(host)

    changed: dict[str, list[str]] = {}
    repository = Repository(ROOT)
    for path in paths:
        if path.stem in old["resolved"]:
            # Through JSON as well, so that both are in the same form.
            new = json.loads(as_text(repository.raw(path)))
            if keys := differences(old["resolved"][path.stem], new):
                changed.setdefault(", ".join(keys), []).append(path.stem)

    if not refused and not changed:
        print(
            f"ok: {oldest} reads all {len(paths)} served specs, and resolves them as {locked} does"
        )
        return 0

    if refused:
        show(refused)
        print(
            f"\n{oldest} refuses {len(old['problems'])} of {len(paths)} served specs, so the apps that "
            "have it would lose those sites.\nLeave out what it does not know. If those apps no longer "
            "have to work, raise the version in the `compat` task in pyproject.toml.",
            file=sys.stderr,
        )
    if changed:
        if refused:
            print(file=sys.stderr)
        show(changed)
        print(
            f"\n{oldest} resolves {sum(map(len, changed.values()))} of {len(paths)} served specs "
            f"differently from {locked}, in the keys above, so older apps would read those sites "
            "another way.\nLook for a `null`. Up to 0.6.3 it deletes a key only from the nearest base "
            "that sets it, and the value of the base above that one comes back. Give the key a value "
            "of its own, or extend the base above.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
