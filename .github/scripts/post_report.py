"""Comment on a pull request with how its specs did on their live sites.

The report was written by code from that pull request, so it is only data here: it goes into a code
block, and it is posted only to the pull request whose newest commit the workflow ran on.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from reporting import code_block

REPO = os.environ["GITHUB_REPOSITORY"]
MARKER = "<!-- live-report -->"
VERDICTS = {
    True: "✅ **{host}** works",
    False: "❌ **{host}** does not work from here",
    None: "❔ **{host}** was not tried. Add the link of a novel on it to the description.",
}

#: How the search did. Any other word is not shown.
SEARCHES = {
    "found": "Its search finds the novel.",
    "others": "⚠️ Its search gives results, but not this novel.",
    "nothing": "⚠️ Its search finds nothing.",
    "refused": "The site refused the search from here.",
    "none": "It has no search. Add one if the site has a search box.",
}


def api(*args: str) -> Any:
    done = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=True)
    return json.loads(done.stdout) if done.stdout.strip() else None


def render(data: dict[str, Any]) -> str:
    parts = [MARKER, "### Tried on the live site"]
    results = data["results"][:5]
    for result in results:
        host = "".join(c for c in str(result["host"]) if c.isalnum() or c in ".-")[:100]
        ok = result["ok"] if isinstance(result["ok"], bool) else None
        verdict = VERDICTS[ok].format(host=host)
        if said := SEARCHES.get(str(result.get("search"))):
            verdict += f". {said}"
        if ok is None:
            parts.append(verdict)
            continue
        report = code_block(str(result["report"])[: 50_000 // len(results)])
        parts.append(
            f"{verdict}\n\n<details><summary>What it read</summary>\n\n{report}\n</details>"
        )
    if data.get("skipped"):
        parts.append(f"{int(data['skipped'])} more specs are affected and were not tried.")
    parts.append(
        "Read the chapter titles and the text before believing the count. Some sites block the "
        "machine this runs on, and then a spec that is fine fails here."
    )
    return "\n\n".join(parts)


def main() -> None:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    number = int(data["pull_request"])
    if api(f"repos/{REPO}/pulls/{number}")["head"]["sha"] != os.environ["HEAD_SHA"]:
        print("The pull request has changed since, or this is not its report")
        return
    if not data["results"]:
        return

    comments = api(f"repos/{REPO}/issues/{number}/comments?per_page=100")
    mine = [
        c["id"]
        for c in comments
        if c["user"]["login"] == "github-actions[bot]" and c["body"].startswith(MARKER)
    ]
    body = f"body={render(data)}"
    if mine:
        api("-X", "PATCH", f"repos/{REPO}/issues/comments/{mine[0]}", "-f", body)
    else:
        api("-X", "POST", f"repos/{REPO}/issues/{number}/comments", "-f", body)


if __name__ == "__main__":
    main()
