"""Open the pull request for a draft, and answer the issue that asked for it.

The draft comes from a job that read a website, so nothing in it is trusted: only the two files a
draft can have are taken, and its text is only ever printed inside a code block.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

from reporting import code_block

ROOT = Path(__file__).resolve().parents[2]
REPO = os.environ["GITHUB_REPOSITORY"]
GUIDE = f"https://github.com/{REPO}/blob/main/docs/adding-a-source.md"

ANSWERS = {
    "no-link": "I could not find a link here. Edit the request to include the link of a novel, then "
    "remove the `new source` label and add it again.",
    "known": "**{host}** is supported already. If it does not work, "
    "[report it](https://github.com/{repo}/issues/new?template=broken-source.yml) with the link of "
    "a novel that shows the problem.",
    "disabled": "**{host}** was supported and has been turned off:\n\n{report}\n\nIf the site works "
    "again, its definition is in `disabled/` and can be moved back to `specs/`.",
    "unread": "None of the known site templates reads **{host}**, or the site blocks automated "
    "visitors, so this one needs somebody to write it. [How to]({guide})\n\n{report}",
}


def call(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=check)


def answer(issue: str, text: str) -> None:
    print(text)
    if issue:
        call("gh", "issue", "comment", issue, "--repo", REPO, "--body", text)


def open_pull_request(result: dict[str, str], files: Path, issue: str) -> str:
    """Returns what to tell whoever asked."""
    host = result["host"]
    names = [f"specs/{host}.yaml", f"fixtures/{host}/recording.json.gz"]
    if not (files / names[0]).is_file():
        raise SystemExit("the draft has no spec")
    branch = f"draft/{host}"
    if call("git", "ls-remote", "--heads", "origin", branch).stdout:
        return f"A draft for **{host}** is already waiting in the branch `{branch}`."

    call("git", "switch", "-c", branch)
    for name in names:
        if (files / name).is_file():
            target = ROOT / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((files / name).read_bytes())
            call("git", "add", "--", name)
    call("git", "commit", "-m", f"Add {host}")
    call("git", "push", "origin", branch)
    # A push made with a workflow's own token starts no other workflow. Asking for one does.
    call("gh", "workflow", "run", "validate.yml", "--repo", REPO, "--ref", branch, check=False)

    body = [
        "Drafted from the link of a novel. Before merging, read the chapter titles and one chapter: "
        "a wrong list looks fine as a number.",
        code_block(result["report"]),
    ]
    if result["status"] == "partly":
        body.insert(0, "**Some fields could not be read. This needs work before it is merged.**")
    if issue:
        body.append(f"Closes #{issue}")
    title = f"Add {host}"
    created = call(
        *("gh", "pr", "create", "--repo", REPO, "--base", "main", "--head", branch),
        *("--title", title, "--body", "\n\n".join(body)),
        check=False,
    )
    if created.returncode == 0:
        return f"I drafted a definition for **{host}**: {created.stdout.strip()}"
    # A repository setting decides whether a workflow may open pull requests.
    print(created.stderr)
    link = f"https://github.com/{REPO}/compare/main...{branch}?expand=1"
    return f"I drafted a definition for **{host}**. [Open the pull request]({link})"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", type=Path)
    parser.add_argument("--issue", default="")
    args = parser.parse_args()

    result = json.loads((args.draft / "result.json").read_text(encoding="utf-8"))
    host = result.get("host", "")
    if host and not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host):
        raise SystemExit(f"not a host: {host!r}")
    if args.issue and not args.issue.isdigit():
        raise SystemExit("not an issue number")

    if result["status"] in ("drafted", "partly"):
        answer(args.issue, open_pull_request(result, args.draft / "files", args.issue))
        return
    report = code_block(result["report"]) if result.get("report") else ""
    text = ANSWERS[result["status"]]
    answer(args.issue, text.format(host=host, report=report, repo=REPO, guide=GUIDE))


if __name__ == "__main__":
    main()
