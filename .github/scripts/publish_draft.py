"""Open the pull request for a draft or a fix, and answer the issue that asked for it.

What to publish comes from a job that read a website, so nothing in it is trusted: only the files a
source can have are taken, and its text is only ever printed inside a code block.

An issue is closed only when something else covers it: the site is supported, or an older issue asks
for the same thing. A site that is turned off, did not open or could not be read stays open, and so
does a report about a site that works from here.

What the issue alone settles is answered before anybody reads the site, which can take minutes. That
is what this does when it is started without a result.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from reporting import code_block, folded, plain

ROOT = Path(__file__).resolve().parents[2]
REPO = os.environ["GITHUB_REPOSITORY"]
HOME = f"https://github.com/{REPO}"
RUN = f"{HOME}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
LINK = re.compile(r"https?://[^\s<>\"'()\[\]]+")

ANSWERS = {
    "no-link": "### 🔗 I need a link\n\nEdit your issue and add the link of one novel, not the "
    "front page of the site. {again}",
    "known": "### ✅ {host} is already supported\n\nI am closing this, because there is nothing to "
    f"add. If the site does not work for you, [report it]({HOME}/issues/new?template="
    "broken-source.yml) with the link of a novel that shows the problem.",
    "disabled": "### 💤 {host} is turned off\n\nI tried it again, and it does not work from here. "
    "**It may at home**, because many sites refuse GitHub's machines. This turns it on again if it "
    "does:\n\n{command}\n\n{log}",
    "duplicate": "### 🔁 Already in #{older}\n\nI am closing this, so that **{host}** is followed "
    "in one place. Comment here if that is wrong.",
    "unread": "### ✍️ {host} needs somebody to write it\n\nNo template fits, and I could not work "
    "it out from the pages. "
    f"[How to write one]({HOME}/blob/main/docs/adding-a-source.md), also "
    f"[with an AI tool]({HOME}#with-an-ai-tool).\n\n{{log}}",
    "unreachable": "### 🌐 GitHub could not open {host}\n\n**The site may be fine.** Many sites "
    "refuse GitHub's machines and work at home. On your own computer, this does the same job:"
    "\n\n{command}\n\n{again}\n\n{log}",
    "drafted": "### ✅ I drafted {host}\n\n{link}\n\nIt is added once somebody has checked it.",
    "partly": "### 🟡 I drafted a part of {host}\n\n{link}\n\nA template reads it, but some fields "
    "are missing. Somebody has to finish it.",
    "built": "### 🟡 I worked out a draft for {host}\n\n{link}\n\nNo template fits this site, so "
    "somebody has to check it with care.",
    "waiting": "### ⏳ A change for {host} is waiting already\n\n{link}",
    # For a report.
    "fixed": "### 🔧 I worked out a fix for {host}\n\n{link}\n\nIt reaches the app with the next "
    "release, once somebody has checked it.",
    "moved": "### 🚚 {was} moved to {host}\n\n{link}\n\nThe source works at the new address. It "
    "reaches the app with the next release, once somebody has checked it.",
    "back": "### ✅ {host} works again\n\n{link}\n\nIt was turned off. It comes back with the next "
    "release, once somebody has checked it.",
    "works": "### 🔍 {host} works from here\n\nI read **{chapters} chapters** of this novel, and "
    "the ones I opened have text.{notes}\n\n{refused}"
    "Update the app and try again. If it is still wrong, edit your issue and add **the link of a "
    "chapter that is wrong** and what you see there. {again}\n\n{log}",
    "moved-known": "### 🚚 {host} moved to {now}\n\nThe new address is supported already. Use the "
    "novel's link from there.\n\n{log}",
    "no-novel": "### 🔗 Is this the page of a novel?\n\nAnother novel on **{host}** works. Edit "
    "your issue and give the link of the novel itself, not of a chapter. {again}\n\n{log}",
    "gone": "### 🔗 This page is not there\n\n**{host}** answers, but not for this link. Edit your "
    "issue and give a link that opens in your browser. {again}\n\n{log}",
    "unfixed": "### ✍️ {host} needs somebody to fix it\n\nYou are right: {problem}.{notes} I could not "
    f"work out a change that helps. [How to fix it]({HOME}/blob/main/docs/troubleshooting.md), also "
    f"[with an AI tool]({HOME}#with-an-ai-tool).\n\n{{log}}",
    "crashed": "### ⚠️ I could not finish\n\nSomething went wrong on my side, not on yours. Somebody "
    f"has to look at it: [what happened]({RUN}).",
}

BODIES = {
    "drafted": "A template reads this site. Before merging, read the chapter titles and one "
    "chapter: a wrong list looks fine as a number.",
    "partly": "**Some fields could not be read. This needs work before it is merged.**",
    "built": "**No template fits this site, so the selectors were worked out by rules.** Check the "
    "chapter list and one chapter before merging.",
    "fixed": "**This change was worked out by rules.** Check the chapter list "
    "and one chapter before merging. If other sites of the same base broke as well, fix the base "
    "and not this one.",
    "moved": "**The site answers at another address, and the source reads it there.** Check that it "
    "has the same novels: somebody else may have bought the name.",
    "back": "**This site was turned off, and reads now.** Check the chapter list and one chapter "
    "before merging.",
}
SUBJECTS = {
    "fixed": "Fix {host}",
    "moved": "Follow {was} to {host}",
    "back": "Turn {host} on again",
}
#: What a reader sees when a stage finds nothing.
PROBLEMS = {
    "title": "the title of the novel is not found",
    "list": "the chapters are not found",
    "text": "the chapters are there, but some of their text is not found",
    "request": "the site does not answer the way this source asks",
}
#: How the search of the source did, in the pull request and in an issue. Not every answer matters in
#: an issue, and nothing is said where the search was not looked at.
SEARCHES = {
    "found": "It finds this novel.",
    "others": "It gives results, but not this novel. Somebody has to look at it.",
    "nothing": "It finds nothing. Somebody has to look at it.",
    "refused": "The site refused it from here, so it is not tested.",
    "none": "There is none. Add one if the site has a search box.",
    "off": "It is turned off.",
}
SEARCH_NOTES = {
    "found": " Its search finds this novel too.",
    "others": " **Search does not find this novel here either**, so that needs somebody to fix it.",
    "nothing": " **Search finds nothing here either**, so that needs somebody to fix it.",
    "refused": " The site refused the search from here, so I could not test that.",
    "none": " **This source has no search**, and I could not work one out.",
    "off": " Its search is turned off, because the one of the site did not work.",
}
#: The words that tell one problem of a report from another.
SYMPTOM = re.compile(r"### What goes wrong\s+([^\n]+)")
#: What shows a reviewer the result, each given the spec and the link of the novel.
TASKS = ("read", "find-search --check")
#: For how long another issue about the same site would only get the same answer again.
FRESH = timedelta(days=7)
HOST = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")


def call(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=check)


def comment(
    status: str, result: dict[str, Any], label: str, *, asked: bool = True, **values: str
) -> str:
    """What to tell whoever asked. Short, with everything long behind a click."""
    report = str(result.get("report") or "")
    link = result.get("url")
    command = ""
    if isinstance(link, str) and LINK.fullmatch(link):
        task = "draft" if label == "new source" and status != "disabled" else "fix"
        command = code_block(f"uv run poe {task} --headed {quoted(link)}")
    notes = []
    if left_out := number(result, "left_out"):
        notes.append(f" It leaves out {left_out} more, which usually are locked.")
    search = str(result.get("search"))
    if result.get("symptom") == "search" or search in ("nothing", "others"):
        notes.append(SEARCH_NOTES.get(search, ""))
    if status == "unfixed" and named(result, "now"):
        notes.append(" Its address leads to **{now}** now.".format(now=named(result, "now")))
    if result.get("unreleased") is True:
        notes.append(
            " **A newer version of this source waits for the next release**, and may help."
        )
    seen = [plain(doubt) for doubt in result.get("doubts") or []][:2]
    if status == "works" and result.get("symptom") in ("low", "high", "title", "junk") and seen:
        notes.append("\n\n**This may be what you mean:** " + ". ".join(seen) + ".")
    # That can explain a site that gives nothing, but not a wrong title.
    empty = result.get("symptom") in ("", "empty", None)
    again = "I look again as soon as you do." if asked else "Then start this again."
    if status == "unreachable":  # There is nothing to edit, and only a maintainer can set a label.
        again = "To try again from here, start this again."
        if asked:
            again = f"A maintainer can try again from here: remove the `{label}` label and add it."
    refused = "The site may have refused your app for a while. " if empty else ""
    text = ANSWERS[status].format(
        refused=refused,
        host=result.get("host", ""),
        was=named(result, "was"),
        now=named(result, "now"),
        chapters=number(result, "chapters"),
        problem=PROBLEMS.get(str(result.get("stuck")), "it is not read the way it should be"),
        notes="".join(notes),
        again=again,
        command=command,
        log=folded("What I tried", report) if report else "",
        **values,
    )
    return text.strip()


def quoted(link: str) -> str:
    """*link* in double quotes, the only ones that bash, PowerShell and Command Prompt share.

    Anybody can write the link, so what a shell acts on between them is encoded. A site reads that
    as the same link.
    """
    link = re.sub(r"%(?![0-9A-Fa-f]{2})", "%25", quote(link, safe=":/?#&=%+,;@"))
    # Command Prompt puts the value of a variable in for `%DATABASE_URL%`, and `%DA` is an escape.
    # With the next letter encoded as well, no name is left between the two signs.
    link = re.sub(r"(?<=%[A-Fa-f][0-9A-Fa-f])\w", lambda found: f"%{ord(found[0]):02X}", link)
    return f'"{link}"'


def number(result: dict[str, Any], name: str) -> int:
    value = result.get(name)
    return value if isinstance(value, int) else 0


def named(result: dict[str, Any], name: str) -> str:
    """A second host in the result, where it is one."""
    value = str(result.get(name) or "")
    return value if HOST.fullmatch(value) else ""


def describe(result: dict[str, Any], issues: list[str]) -> str:
    """The body of the pull request."""
    parts = [BODIES[result["status"]]]
    if said := SEARCHES.get(str(result.get("search"))):
        parts.append(f"**Search:** {said}")
    if changes := [plain(change) for change in result.get("changes") or []][:10]:
        parts.append("**What changed**\n\n" + "\n".join(f"- {c}" for c in changes))
    if doubts := [plain(doubt) for doubt in result.get("doubts") or []][:10]:
        parts.append("**Look at these first**\n\n" + "\n".join(f"- [ ] {d}" for d in doubts))
    host, link = result["host"], str(result.get("url"))
    if result["status"] != "drafted" and LINK.fullmatch(link):
        commands = [f"uv run poe {task} specs/{host}.yaml {quoted(link)}" for task in TASKS]
        shown = code_block("\n".join(commands))
        parts.append(f"To see the list and the text, and to try the search:\n\n{shown}")
    parts.append(folded("What it read", result.get("report") or ""))
    parts += [f"Closes #{issue}" for issue in issues]
    return "\n\n".join(parts)


def read_issue(number: str) -> dict[str, Any]:
    shown = call("gh", "issue", "view", number, "--repo", REPO, "--json", "title,body")
    return json.loads(shown.stdout)


def link_in(text: str) -> str:
    """The first link to a page. A home page is often given with a novel, and is none."""
    return next((link for link in LINK.findall(text) if urlsplit(link).path.strip("/")), "")


def host_of(text: str) -> str:
    """The host of that link, where it is written the way the files here are named."""
    host = (urlsplit(link_in(text)).hostname or "").removeprefix("www.")
    return host if HOST.fullmatch(host) else ""


def age(issue: dict[str, Any]) -> timedelta:
    return datetime.now(UTC) - datetime.fromisoformat(issue["createdAt"])


def same_site(host: str, number: str, label: str, body: str) -> list[dict[str, Any]]:
    """Older open issues that ask for the same, the oldest first.

    Two reports about a site may be about two faults, so they also have to name the same one.
    """
    listed = call(
        *("gh", "issue", "list", "--repo", REPO, "--state", "open", "--label", label),
        *("--limit", "500", "--json", "number,title,body,createdAt"),
    )
    symptom = SYMPTOM.findall(body)[:1]
    if label == "broken source" and (not symptom or "Something else" in symptom[0]):
        return []
    found = []
    for other in json.loads(listed.stdout):
        text = other["body"] or ""
        same = label == "new source" or SYMPTOM.findall(text)[:1] == symptom
        if host_of(text) == host and same and other["number"] < int(number):
            found.append(other)
    return sorted(found, key=lambda other: other["number"])


def better_title(title: str, host: str) -> str | None:
    """A title that names the site, where somebody left the one the form begins with."""
    for path in (ROOT / ".github" / "ISSUE_TEMPLATE").glob("*.yml"):
        placeholder = re.search(r'^title: "(.+)"$', path.read_text(encoding="utf-8"), re.M)
        if placeholder and title.strip() == placeholder[1]:
            return f"{'Fix' if 'broken' in path.stem else 'Add'} {host}"
    return None


def waiting(host: str) -> str | None:
    """The open pull request of an earlier run for *host*, or its branch."""
    listed = call(
        *("gh", "pr", "list", "--repo", REPO, "--state", "open", "--limit", "500"),
        *("--json", "url,headRefName"),
    )
    for pull in json.loads(listed.stdout):
        if re.fullmatch(rf"(draft|fix)/{re.escape(host)}(-\d+)?", pull["headRefName"]):
            return str(pull["url"])
    return None


def open_pull_request(result: dict[str, Any], files: Path, issues: list[str]) -> tuple[str, str]:
    """The answer to give, and the link that goes with it."""
    host, status = result["host"], result["status"]
    if not (files / "specs" / f"{host}.yaml").is_file():
        raise SystemExit("the draft has no spec")
    if link := waiting(host):
        return "waiting", link
    # A site can break more than once, and the branch of the last time may still be there.
    branch = (
        f"fix/{host}-{issues[-1] if issues else '0'}" if status in SUBJECTS else f"draft/{host}"
    )
    compare = f"[Open the pull request]({HOME}/compare/main...{branch}?expand=1)"
    if call("git", "ls-remote", "--heads", "origin", branch).stdout:
        return "waiting", compare

    call("git", "switch", "-c", branch)
    take_out(str(result.get("replaces") or ""), host)
    for name in (f"specs/{host}.yaml", f"fixtures/{host}/recording.json.gz"):
        if (files / name).is_file():
            target = ROOT / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((files / name).read_bytes())
            call("git", "add", "--", name)
    subject = SUBJECTS.get(status, "Add {host}").format(host=host, was=named(result, "was"))
    call("git", "commit", "-m", subject)
    call("git", "push", "origin", branch)
    # A push made with a workflow's own token starts no other workflow. Asking for one does.
    call("gh", "workflow", "run", "validate.yml", "--repo", REPO, "--ref", branch, check=False)

    created = call(
        *("gh", "pr", "create", "--repo", REPO, "--base", "main", "--head", branch),
        *("--title", subject, "--body", describe(result, issues)),
        # What a template reads is ready for a look. The rest is not ready to merge by accident.
        *(() if status == "drafted" else ("--draft",)),
        check=False,
    )
    if created.returncode == 0:
        return status, created.stdout.strip()
    # A repository setting decides whether a workflow may open pull requests.
    print(created.stderr)
    return status, compare


def take_out(name: str, host: str) -> None:
    """Remove the definition that the new one replaces, at another address or in `disabled/`."""
    old = re.fullmatch(rf"(specs|disabled)/({HOST.pattern})\.yaml", name)
    if not old or name == f"specs/{host}.yaml" or not (ROOT / name).is_file():
        return
    call("git", "rm", "-q", "--", name)
    if old[2] != host and (ROOT / "fixtures" / old[2]).is_dir():
        call("git", "rm", "-q", "-r", "--", f"fixtures/{old[2]}")


def at_first_sight(issue: dict[str, Any], label: str, older: list[dict[str, Any]]) -> str:
    """The answer that needs no look at the site, or nothing where the site has to be read."""
    host = host_of(issue["body"] or "")
    if not link_in(issue["body"] or ""):
        return "no-link"
    if host and label == "new source" and (ROOT / "specs" / f"{host}.yaml").is_file():
        return "known"
    return "duplicate" if older else ""


def asks(text: str) -> tuple[list[str], list[str]]:
    """What the bot goes by in an issue: the links, and the problem of a report."""
    return LINK.findall(text), SYMPTOM.findall(text)[:1]


def tell(answered: bool, read: bool) -> None:
    """Tell the next jobs of the workflow what is left to do."""
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"answered={'yes' if answered else ''}\nread={'yes' if read else 'no'}\n")


def look_first(issue: dict[str, Any], number: str, label: str) -> None:
    """Answer at once what the issue alone settles, and say whether the site is still to be read."""
    before = os.environ.get("BEFORE")
    if before and asks(before) == asks(issue["body"] or ""):
        print("The edit changed neither a link nor the problem")  # A box was ticked, for example.
        tell(answered=False, read=False)
        return
    host = host_of(issue["body"] or "")
    older = same_site(host, number, label, issue["body"] or "") if host else []
    status = at_first_sight(issue, label, older)
    if status:
        answer(status, {"host": host}, issue, number, label, older)
    # The site may have changed since an old issue, so a new one is a reason to read it again.
    stale = status == "duplicate" and all(age(other) > FRESH for other in older)
    tell(answered=bool(status), read=stale or not status)


def answer(
    status: str,
    result: dict[str, Any],
    issue: dict[str, Any],
    number: str,
    label: str,
    older: list[dict[str, Any]],
    link: str = "",
) -> None:
    """Say it in the issue, and close the issue where something else covers it."""
    first = str(older[0]["number"]) if older else ""
    text = comment(status, result, label, asked=bool(number), link=link, older=first)
    print(text)
    if not number:
        return
    host = named(result, "was") or named(result, "host")
    if host and (title := better_title(issue["title"], host)):
        call("gh", "issue", "edit", number, "--repo", REPO, "--title", title)
    call("gh", "issue", "comment", number, "--repo", REPO, "--body", text)
    if status in ("known", "duplicate"):
        call("gh", "issue", "close", number, "--repo", REPO, "--reason", "not planned")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "draft",
        type=Path,
        nargs="?",
        help="What the job that read the site left. Without it, only the issue is looked at",
    )
    parser.add_argument("--issue", default="")
    parser.add_argument("--label", default="new source", choices=["new source", "broken source"])
    parser.add_argument(
        "--answered", action="store_true", help="The issue is closed already, as a duplicate"
    )
    args = parser.parse_args()
    if args.issue and not args.issue.isdigit():
        raise SystemExit("not an issue number")
    issue = read_issue(args.issue) if args.issue else {}
    if args.draft is None:
        look_first(issue, args.issue, args.label)
        return

    left = args.draft / "result.json"
    # Reading the site may have failed or taken too long, and then it left nothing.
    result = json.loads(left.read_text("utf-8")) if left.is_file() else {"status": "crashed"}
    host, status = result.get("host", ""), result["status"]
    if host and not HOST.fullmatch(host):
        raise SystemExit(f"not a host: {host!r}")

    older = same_site(host, args.issue, args.label, issue["body"] or "") if host and issue else []
    link, number = "", args.issue
    if status in BODIES:
        issues = [str(other["number"]) for other in older] + [number] * bool(number)
        status, link = open_pull_request(result, args.draft / "files", issues)
        if args.answered and older:
            # What was found belongs where the site is followed.
            number, issue = issues[0], older[0]
    elif args.answered:
        print(f"{status}, and the issue was closed as a duplicate already")
        return
    elif older and status != "known":
        status = "duplicate"
    answer(status, result, issue, number, args.label, older, link)


if __name__ == "__main__":
    main()
