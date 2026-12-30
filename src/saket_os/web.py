"""Reads public pages chosen by feeds and models, so every address and page is untrusted."""

import ipaddress
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
import trafilatura
from pydantic import BaseModel

from saket_os.http import trusted_certificates

MAX_BYTES = 8_000_000
MAX_REDIRECTS = 5
TRACKING = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ref_src", "igshid")
SAME_HOST = {
    "m.youtube.com": "youtube.com",
    "twitter.com": "x.com",
    "mobile.twitter.com": "x.com",
}
USER_AGENT = "Mozilla/5.0 (compatible; saket-os feed reader)"


class PageError(Exception):
    """A page couldn't be read. The message says why, and never quotes the page."""


@dataclass(frozen=True)
class Page:
    url: str
    content: bytes


class Link(BaseModel):
    words: str  # what the page calls it
    url: str


class Web(Protocol):
    def get(self, url: str) -> Page: ...


def public_addresses(host: str) -> list[str]:
    """The host's addresses, or an error if any of them is inside a private network."""
    try:
        found = {str(item[4][0]) for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except OSError:
        raise PageError("its address wasn't found") from None
    if not found or not all(ipaddress.ip_address(address).is_global for address in found):
        raise PageError("its address isn't public")
    return sorted(found, key=lambda address: ":" in address)


@dataclass
class PublicWeb:
    """Https only. Connects to the very address it checked, on every redirect."""

    client: httpx.Client
    resolve: Callable[[str], list[str]] = public_addresses

    def get(self, url: str) -> Page:
        for _ in range(MAX_REDIRECTS + 1):
            try:
                answer = self._get_once(httpx.URL(url))
            except (httpx.InvalidURL, UnicodeError):
                raise PageError("its address isn't valid") from None
            if isinstance(answer, Page):
                return answer
            url = answer
        raise PageError("it redirects too many times")

    def _get_once(self, url: httpx.URL) -> Page | str:
        if url.scheme != "https" or not url.host or url.port not in (None, 443):
            raise PageError("only https addresses are read")
        address = self.resolve(url.host)[0]
        try:
            with self.client.stream(
                "GET",
                url.copy_with(host=address),
                headers={"Host": url.host, "User-Agent": USER_AGENT},
                extensions={"sni_hostname": url.host},
                follow_redirects=False,
            ) as response:
                if response.is_redirect:
                    return str(url.join(response.headers["Location"]))
                if not response.is_success:
                    raise PageError(f"it answered with HTTP {response.status_code}")
                return Page(str(url), self._body(response))
        except httpx.HTTPError:
            raise PageError("it didn't answer") from None

    def _body(self, response: httpx.Response) -> bytes:
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > MAX_BYTES:
                raise PageError("it is too large")
        return bytes(body)


def public_web() -> PublicWeb:
    # trust_env off: a proxy setting would bypass the address check.
    timeout = httpx.Timeout(20, connect=10)
    # No kept connections: two sites can share an address, and each needs its own certificate check.
    limits = httpx.Limits(max_keepalive_connections=0)
    client = httpx.Client(
        verify=trusted_certificates(), timeout=timeout, limits=limits, trust_env=False
    )
    return PublicWeb(client)


def canonical_url(url: str) -> str:
    """One address for one page, so that the same story from two feeds is recognized.

    Empty if it isn't an address.
    """
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").removeprefix("www.")
    except ValueError:
        return ""  # not an address at all, such as https://[x
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith(TRACKING)]
    if host == "youtu.be":
        host, path, query = "youtube.com", "/watch", [("v", parts.path.strip("/"))]
    elif host in ("youtube.com", "m.youtube.com") and parts.path.startswith("/shorts/"):
        host, path, query = "youtube.com", "/watch", [("v", parts.path.split("/")[2])]
    else:
        host = SAME_HOST.get(host, host)
        path = parts.path.rstrip("/")
    return urlunsplit(("https", host, path, urlencode(sorted(query)), ""))


def readable_text(page: Page, limit: int) -> str:
    """The article's own words, without menus and adverts."""
    text = trafilatura.extract(
        page.content, url=page.url, include_comments=False, include_tables=True
    )
    return (text or "").strip()[:limit]


LINK = re.compile(r"\[([^\[\]]*)\]\((https?://[^)\s]+)\)")
PICTURE = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".mp4")


def links_in(page: Page) -> list[Link]:
    """The links to other sites inside the article itself, without menus and adverts."""
    text = trafilatura.extract(
        page.content, url=page.url, include_comments=False, include_links=True
    )
    own = (urlsplit(page.url).hostname or "").removeprefix("www.")
    found: dict[str, Link] = {}
    for words, url in LINK.findall(text or ""):
        address = canonical_url(url)
        host = urlsplit(address).hostname or ""
        if not host or host == own or host.endswith(f".{own}") or own.endswith(f".{host}"):
            continue
        if not urlsplit(address).path.lower().endswith(PICTURE):
            found.setdefault(address, Link(words=words.strip()[:200], url=address))
    return list(found.values())


def page_facts(page: Page) -> tuple[str, date | None]:
    """The page's title and day, if it says them."""
    tree = trafilatura.load_html(page.content)
    known = trafilatura.extract_metadata(tree, default_url=page.url) if tree is not None else None
    try:
        day = date.fromisoformat(known.date) if known and known.date else None
    except ValueError:
        day = None
    return (known.title or "" if known else ""), day
