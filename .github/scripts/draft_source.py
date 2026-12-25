"""Draft a definition from a link somebody sent, for the workflow that opens a pull request with it.

Runs without any permission to write to the repository. What it leaves in the output folder is read
by `publish_draft.py`, in a job that never touches the site.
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

import yaml
from sourcelib.repository import normalise_host

ROOT = Path(__file__).resolve().parents[2]

#: Seconds. A site that takes longer is one to look at by hand.
TIME_LIMIT = 900


def link_in(text: str) -> str | None:
    """The first link to a page. A home page is often given with it, and is not a novel."""
    links = re.findall(r"https?://[^\s<>\"'()\[\]]+", text)
    return next((link for link in links if urlsplit(link).path.strip("/")), None)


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


def saved() -> Path | None:
    """The spec that did not exist before. The site may have moved, so the link does not name it."""
    listed = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "specs"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    names = listed.stdout.split()
    return ROOT / names[0] if names else None


def draft(url: str) -> dict[str, str]:
    host = normalise_host(url)
    if (ROOT / "specs" / f"{host}.yaml").exists():
        return {"status": "known", "host": host}
    disabled = ROOT / "disabled" / f"{host}.yaml"
    if disabled.exists():
        reason = yaml.safe_load(disabled.read_text(encoding="utf-8")).get("disabled")
        return {"status": "disabled", "host": host, "report": str(reason)}

    works, report = run("new", "--", url)
    path = saved()
    if path is None:
        return {"status": "unread", "host": host, "report": report}
    if works:
        # A recording replays offline on every later pull request. Without one the spec still works.
        run("run", "record", str(path), url)
    status = "drafted" if works else "partly"
    return {"status": status, "host": path.stem, "report": report}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path, required=True)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)

    url = link_in(os.environ["REQUEST"])
    result = draft(url) if url else {"status": "no-link"}
    host = result.get("host")
    for name in (f"specs/{host}.yaml", f"fixtures/{host}/recording.json.gz"):
        source = ROOT / name
        if result["status"] in ("drafted", "partly") and source.exists():
            target = output / "files" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
    text = json.dumps({**result, "url": url}, ensure_ascii=False, indent=2)
    (output / "result.json").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
