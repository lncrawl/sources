"""Answers the editor's questions about definitions, one JSON document per line.

Started once by the extension with the repository's own interpreter, so that what the editor
reports is what `poe check` would. It stays running because importing the interpreter takes longer
than checking a document does.

    request:   {"id": 1, "method": "check", "path": "specs/x.yaml", "text": "..."}
    response:  {"id": 1, "result": [{"line": 3, "field": "novel.title", "message": "..."}]}
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def main(root: str) -> int:
    # The pipes are bytes to the editor, whatever this console thinks.
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    try:
        import sourcelib
        from sourcelib.repository import Repository
    except ImportError as error:
        _send({"ready": False, "error": f"sourcelib is not installed here: {error}"})
        return 1

    repository = Repository(Path(root))
    _send({"ready": True, "version": getattr(sourcelib, "__version__", "")})

    for line in sys.stdin:
        if not line.strip():
            continue
        request: dict[str, Any] = {}
        try:
            request = json.loads(line)
            result = _answer(repository, request)
            _send({"id": request.get("id"), "result": result})
        except Exception as error:  # the editor shows it, and the next request still works
            _send({"id": request.get("id"), "error": f"{type(error).__name__}: {error}"})
    return 0


def _answer(repository: Any, request: dict[str, Any]) -> Any:
    method = request.get("method")
    if method == "check":
        path = repository.root / request["path"]
        found = repository.problems(path, request.get("text"))
        return [{"line": p.line, "field": p.field, "message": p.message} for p in found]
    raise ValueError(f"unknown method {method!r}")


def _send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
