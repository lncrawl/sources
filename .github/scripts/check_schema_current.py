"""Check that the committed schema says what the installed interpreter generates.

The content is compared and not the text, because editors reformat the file. `x-generator` is left
out because sourcelib 0.5.7 and older add it, naming their own version. Once uv.lock has a newer one,
`sourcelib spec schema -o schema/source.v1.json --check` does all of this.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from sourcelib.spec.schema import render

SCHEMA = Path("schema/source.v1.json")


def content(text: str) -> dict:
    schema = json.loads(text)
    schema.pop("x-generator", None)
    return schema


def main() -> int:
    if content(SCHEMA.read_text(encoding="utf-8")) == content(render()):
        print(f"ok: {SCHEMA.as_posix()} is what the interpreter generates")
        return 0
    print(
        f"{SCHEMA.as_posix()} is out of date. Run "
        f"`uv run sourcelib spec schema -o {SCHEMA.as_posix()}`",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
