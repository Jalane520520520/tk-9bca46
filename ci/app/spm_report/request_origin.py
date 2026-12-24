"""Whether a request was sent by a page of this app, read from the browser's own headers.

A foreign page can make the browser POST a form here (login CSRF, ticket 83): an attacker
with valid credentials would log the victim's browser into the attacker's account. The
browser names the page that sent the request in `Origin` and `Sec-Fetch-Site`, and a page
cannot change either. A request with neither header is let through, because a script has
no page to forge from. An old browser (IE11, Firefox before 70) sends neither on a form
POST, so a foreign page can still log it in; the app's own window (WebView2, Chromium)
and every current browser send both.
"""

from __future__ import annotations

import urllib.parse
from typing import Optional, Protocol

# Sec-Fetch-Site values a browser sends for a request a page of this app made, or the
# person typed into the address bar.
_OWN_SITE = frozenset({"same-origin", "none"})


class Headers(Protocol):
    """A request's headers: the server's `email.message.Message`, or a dict in a test."""

    def get(self, name: str, /) -> Optional[str]: ...


class ForeignPage(Exception):
    """The request came from a page that is not this app."""


def check_sent_by_this_app(headers: Headers) -> None:
    """Raise ForeignPage when the browser says a page of another site sent the request.

    `headers` are the request's headers; `Host` is the address the browser sent it to.
    """
    site = (headers.get("Sec-Fetch-Site") or "").strip().lower()
    if site and site not in _OWN_SITE:
        raise ForeignPage(f"Sec-Fetch-Site: {site}")
    origin = (headers.get("Origin") or "").strip()
    if not origin:
        return
    # "null" is what a sandboxed frame or a file:// page sends; no page of this app does.
    sender = urllib.parse.urlsplit(origin)
    host = (headers.get("Host") or "").strip().lower()
    if sender.scheme not in ("http", "https") or sender.netloc.lower() != host:
        raise ForeignPage(f"Origin: {origin}")
