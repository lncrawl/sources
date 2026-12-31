#!/usr/bin/env python3
"""Check the repository's own layout rules.

Spec *content* is validated by sourcelib against the published schema. This script
checks the things that are policy about this repo rather than about the format:
where a file lives, whether its name matches what it claims, whether every
cross-file reference resolves, and what a hook may use.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[2]
SPECS, DISABLED, BASE, HOOKS = "specs", "disabled", "base", "hooks"
HOOK_DIRS = ("shared", "sites")

#: What a hook may import, with every module under each: text, codecs, parsing and the errors of
#: the scraper. Nothing that reaches the disk, another program or the network, since a request goes
#: through `ctx.session`, which paces it and keeps it off private addresses. A hook that needs
#: another module adds it here in the same pull request, where review sees it. The packaged app
#: holds only the modules that the app itself uses, so one that is missing there, as
#: `cryptography`'s `ciphers.aead` is, fails for whoever installed that.
HOOK_IMPORTS = frozenset(
    {"__future__", "base64", "binascii", "bisect", "collections", "dataclasses", "datetime"}
    | {"decimal", "enum", "functools", "hashlib", "hmac", "heapq", "html", "itertools", "json"}
    | {"math", "operator", "re", "string", "struct", "textwrap", "threading", "time", "typing"}
    | {"unicodedata", "urllib.parse", "uuid", "zlib"}
    | {"bs4", "cryptography.exceptions", "cryptography.hazmat.primitives.ciphers"}
    | {"sourcelib.core", "sourcelib.extract", "sourcelib.models", "sourcelib.spec"}
    | {"scraper.exceptions", "scraper.layers"}
    | {"hooks.lib", "hooks.shared"}
)
#: Builtins that run text as code, read a file, stop for a person, or hand out the namespace.
HOOK_CALLS = frozenset(
    {"eval", "exec", "compile", "__import__", "open", "breakpoint", "input", "globals", "locals"}
)
ATTRIBUTE_CALLS = frozenset({"getattr", "setattr", "delattr", "hasattr"})

errors: list[str] = []
hooks_seen: set[Path] = set()


def fail(path: Path, message: str) -> None:
    errors.append(f"{path.relative_to(ROOT)}: {message}")


def normalize_host(url: str) -> str:
    host = urlsplit(url if "//" in url else f"//{url}").netloc.lower()
    host = host.rsplit("@", 1)[-1].split(":", 1)[0]
    if host.startswith("www."):
        host = host[4:]
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def load(path: Path) -> dict | None:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        fail(path, f"not valid YAML: {e}")
        return None
    if not isinstance(doc, dict):
        fail(path, "top level must be a mapping")
        return None
    return doc


def check_references(path: Path, doc: dict) -> None:
    extends = doc.get("extends")
    if extends is not None:
        if not isinstance(extends, str):
            fail(path, "extends must be a path string")
        else:
            target = ROOT / extends
            if not target.is_file():
                fail(path, f"extends points at a missing file: {extends}")
            elif extends.split("/", 1)[0] not in (SPECS, BASE):
                # Extending a disabled spec would leave dependents orphaned the moment
                # the parent is turned off, with nothing to signal it.
                fail(path, f"extends may only point into {SPECS}/ or {BASE}/: {extends}")

    hooks = doc.get("hooks") or {}
    if not isinstance(hooks, dict):
        fail(path, "hooks must be a mapping of hook point to path")
        return
    for point, ref in hooks.items():
        if not isinstance(ref, str):
            fail(path, f"hook {point} must be a path string")
            continue
        target = ROOT / ref
        if not target.is_file():
            fail(path, f"hook {point} points at a missing file: {ref}")
        elif ref.split("/")[:2] not in [[HOOKS, d] for d in HOOK_DIRS]:
            fail(path, f"hook {point} must live under {HOOKS}/shared/ or {HOOKS}/sites/: {ref}")
        else:
            hooks_seen.add(target.resolve())


def check_concrete(folder: str) -> set[str]:
    hosts: dict[str, Path] = {}
    for path in sorted((ROOT / folder).glob("*.yaml")):
        doc = load(path)
        if doc is None:
            continue

        if not isinstance(doc.get("spec"), int):
            fail(path, "spec must be present and an integer")

        base_url = doc.get("base_url")
        if not isinstance(base_url, str) or not base_url.strip():
            fail(path, f"{folder}/ requires a base_url")
        else:
            host = normalize_host(base_url)
            if host != path.stem:
                fail(path, f"filename must equal the normalized host, which is {host!r}")
            if host in hosts:
                fail(path, f"host already claimed by {hosts[host].name}")
            hosts[host] = path

        reason = doc.get("disabled")
        if folder == DISABLED and not (isinstance(reason, str) and reason.strip()):
            fail(path, "disabled/ requires a non-empty disabled reason")
        if folder == SPECS and reason is not None:
            fail(path, "a disabled reason means the file belongs in disabled/")

        check_references(path, doc)
    return set(hosts)


def check_base() -> None:
    for path in sorted((ROOT / BASE).glob("*.yaml")):
        doc = load(path)
        if doc is None:
            continue
        if not isinstance(doc.get("spec"), int):
            fail(path, "spec must be present and an integer")
        if doc.get("base_url") is not None:
            fail(path, f"{BASE}/ specs are abstract and must not declare a base_url")
        check_references(path, doc)


def check_orphan_hooks() -> None:
    """Flag hook files nothing reaches.

    lib/ is exempt by design: those modules exist to be imported. shared/ and sites/ hold
    hook functions, so one nobody references is either dead or a spec forgot it.
    """
    referenced_text = "\n".join(p.read_text(encoding="utf-8") for p in hooks_seen if p.is_file())
    for folder in HOOK_DIRS:
        for path in sorted((ROOT / HOOKS / folder).glob("*.py")):
            if path.resolve() in hooks_seen:
                continue
            # A shared hook may be reached by import rather than by a spec reference.
            if (
                f"import {path.stem}" in referenced_text
                or f"{folder}.{path.stem}" in referenced_text
            ):
                continue
            fail(path, "hook is neither referenced by a spec nor imported by one that is")


def check_hook_code() -> None:
    """Hold every hook to the modules and builtins a hook has a use for.

    A hook is Python that every installed app runs. This is a tripwire for review, not a sandbox:
    an allowed module can still reach the rest of Python. What it catches is the plain way to run
    a program, read a file or open a socket, and the walk through dunder attributes that leads to
    the same, so that such a pull request fails where somebody sees it.
    """
    for path in sorted((ROOT / HOOKS).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as e:
            fail(path, f"does not parse: {e}")
            continue
        for node in ast.walk(tree):
            for problem in hook_problems(node):
                fail(path, f"line {getattr(node, 'lineno', '?')}: {problem}")


def hook_problems(node: ast.AST) -> list[str]:
    """What is wrong with one node of a hook, if anything."""
    if isinstance(node, ast.Import):
        return [_refused(alias.name) for alias in node.names if not _importable(alias.name)]
    if isinstance(node, ast.ImportFrom):
        if node.level:
            return ["a relative import, but a hook is loaded by its path"]
        module = node.module or ""
        return [
            _refused(f"{module}.{alias.name}")
            for alias in node.names
            if not (_importable(module) or _importable(f"{module}.{alias.name}"))
        ]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        name, args = node.func.id, node.args
        if name in HOOK_CALLS:
            return [f"calls {name}(), which a hook has no use for"]
        if name in ATTRIBUTE_CALLS and len(args) > 1:
            attribute = args[1]
            if not (isinstance(attribute, ast.Constant) and isinstance(attribute.value, str)):
                return [f"{name}() with a name it works out, which review cannot read"]
            if _dunder(attribute.value):
                return [f"{name}() reaches {attribute.value}"]
    if isinstance(node, ast.Attribute) and _dunder(node.attr):
        return [f"reaches {node.attr}"]
    if isinstance(node, ast.Name) and _dunder(node.id):
        return [f"uses {node.id}"]
    return []


def _importable(name: str) -> bool:
    return any(name == allowed or name.startswith(f"{allowed}.") for allowed in HOOK_IMPORTS)


def _refused(name: str) -> str:
    if name == "hooks.sites" or name.startswith("hooks.sites."):
        return f"imports {name}: behaviour worth sharing belongs in hooks/lib/ or hooks/shared/"
    return f"imports {name}, which is not in HOOK_IMPORTS in {Path(__file__).name}"


def _dunder(name: str) -> bool:
    return len(name) > 4 and name.startswith("__") and name.endswith("__")


def main() -> int:
    live = check_concrete(SPECS)
    dead = check_concrete(DISABLED)
    check_base()
    check_orphan_hooks()
    check_hook_code()

    for host in sorted(live & dead):
        errors.append(f"{host}: present in both {SPECS}/ and {DISABLED}/")

    if errors:
        print(f"{len(errors)} problem(s):\n")
        for line in errors:
            print(f"  {line}")
        return 1

    print(f"ok: {len(live)} live, {len(dead)} disabled, {len(hooks_seen)} hooks referenced")
    return 0


if __name__ == "__main__":
    sys.exit(main())
