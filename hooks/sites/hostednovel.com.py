"""Hosted Novel's sign-in, and refusing the first lines of a chapter in place of the whole.

The site lists every chapter, and gives a visitor about 2,000 characters of each until a check in
the browser has passed. It tells readers to sign in to a free account instead. The login is the
cookie that "Remember me" leaves, and YAML cannot build a request from a login.

A chapter that is cut off looks like any other, and only a mark beside the text tells. YAML has no
`if` to refuse it by, which is the `chapter.body` point.
"""

from __future__ import annotations

import json
from typing import Any

from sourcelib.core.document import Document

from hooks.lib import cookie_login

#: Laravel's own name for it. The site's other cookie, `hnsess1`, is given to visitors too.
COOKIE = "remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d"

BROWSER_LOGIN = cookie_login.browser_login("https://hostednovel.com/login", COOKIE)
LOGIN_FORM = cookie_login.login_form(
    COOKIE,
    "A free account is enough. Tick 'Remember me' when you sign in, or there is no such cookie.",
)


def login(ctx: Any) -> None:
    value = cookie_login.cookie_value(ctx, COOKIE)
    if value:
        cookie_login.send(ctx, "hostednovel.com", {COOKIE: value})


def check_login(ctx: Any) -> None:
    """Refuse a login that the site does not take. Opens no chapter."""
    login(ctx)
    page = Document.from_html(ctx.session.fetch("GET", "https://hostednovel.com/novels").text)
    data = page.node.select_one("script[data-page]")
    if data is None:
        raise ValueError("the site's pages have changed, so this login could not be tested")
    if not json.loads(data.get_text())["props"]["auth"]["user"]:
        raise ValueError("the site did not accept the cookie, which may be wrong or have expired")


def chapter_body(value: Any, document: Any, ctx: Any) -> Any:
    chapter = json.loads(document.text)["chapter"]
    if not chapter["is_readable"]:
        raise ValueError("this chapter is for paying members of the site")
    if not chapter["content_truncated"]:
        return value
    if ctx.state.get("credentials"):
        raise ValueError(
            "the site gave only the first lines of this chapter. Your login may have expired"
        )
    raise ValueError(
        "the site shows a visitor only the first lines of a chapter. Sign in with a free account"
    )
