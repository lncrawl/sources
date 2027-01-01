"""CinderTL's sign-in, for the premium chapters.

The site keeps its token in the local storage of its pages and sends it to its API in a header,
which YAML cannot build from a login. The list does not say which premium chapters the reader may
open. The account does: a premium one opens all of them, and another can be given one novel. That
is the `toc.request` point, which marks the chapters that the account opens as `opened`.

A premium chapter that the reader may not open comes with its first lines and `locked`, and fails
instead of being saved as those. The spec asks for a chapter as a visitor, because its address
needs the chapter's id, which a `chapter.request` hook is not told. So the `chapter.body` point asks
again with the token when the answer is locked.
"""

from __future__ import annotations

import json
from typing import Any

from sourcelib.core.document import Document
from sourcelib.extract import extract

API = "https://www.cindertl.com/api"

BROWSER_LOGIN = {
    "url": "https://www.cindertl.com/login",
    "storage_key": "cinder_jwt_token",
    "username": "token",
}
LOGIN_FORM = {
    "password": "Access token",
    "help": "Sign in to the site in your browser and open its developer tools. The token is in the "
    "local storage of the site, under 'cinder_jwt_token'.",
    "usernames": {"token": "Your account"},
}

#: The lowest of the site's tiers that opens every premium chapter, as its own script has it.
PREMIUM_TIER = 4


def login(ctx: Any) -> None:
    """Refuse a login that is not a token. The token itself is read by `_headers`."""
    _headers(ctx)


def check_login(ctx: Any) -> None:
    """Refuse a login that the site does not take."""
    _account(ctx)


def toc_request(target: Any, ctx: Any) -> Document:
    novel = ctx.vars["novel_id"]
    page = _ask(ctx, f"{API}/chapters/published/{novel}")
    if not _headers(ctx) or not _opens(_account(ctx), novel):
        return page
    payload = json.loads(page.text)
    for chapter in payload["chapters"]:
        chapter["opened"] = "yes"
    return Document.from_json(payload, url=page.url, headers=page.headers)


def chapter_body(value: Any, document: Any, ctx: Any) -> Any:
    if not _is_locked(document):
        return value
    headers = _headers(ctx)
    if not headers:
        raise ValueError("this chapter is for premium members, and no login was given")
    page = _ask(ctx, str(document.url), headers)
    if _is_locked(page):
        raise ValueError(
            "this chapter is for premium members. Your account does not open it, or your login has "
            "expired"
        )
    return extract(ctx.spec.chapter.body, page, pipes=ctx.spec.pipes)


def _account(ctx: Any) -> dict[str, Any]:
    try:
        page = _ask(ctx, f"{API}/auth/me", _headers(ctx))
    except Exception as error:
        if "HTTP 401" not in str(error):
            raise
        raise ValueError(
            "the site did not accept the token, which may be wrong or have expired"
        ) from error
    return json.loads(page.text)["user"]


def _opens(account: dict[str, Any], novel: Any) -> bool:
    if account.get("is_premium") == 1 or (account.get("tier_id") or 0) >= PREMIUM_TIER:
        return True
    return str(account.get("allowed_novel_id")) == str(novel)


def _is_locked(document: Any) -> bool:
    return bool((document.parsed or {}).get("locked"))


def _ask(ctx: Any, url: str, headers: dict[str, str] | None = None) -> Document:
    if headers and not url.startswith(f"{API}/"):
        raise ValueError(f"the token is for {API} alone, not for {url}")
    response = ctx.session.fetch("GET", url, headers=headers or {})
    return Document(url=response.url, text=response.text, headers=response.headers)


def _headers(ctx: Any) -> dict[str, str]:
    credentials = ctx.state.get("credentials")
    if not credentials:
        return {}
    if credentials["username"].strip().lower() != "token":
        raise ValueError(
            "This source signs in with a token, not with a name and a password. Give the site's "
            "'cinder_jwt_token' as the password, with 'token' as the username."
        )
    token = credentials["password"].strip().strip('"').removeprefix("Bearer ").strip()
    if not token or any(mark in token for mark in "; \t\r\n"):
        raise ValueError("The password is not a token. Give the value of 'cinder_jwt_token'.")
    return {"authorization": f"Bearer {token}"}
