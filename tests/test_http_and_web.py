import httpx
import pytest

from saket_os.errors import ServiceError, UncertainError
from saket_os.web import (
    MAX_BYTES,
    Page,
    PageError,
    PublicWeb,
    canonical_url,
    public_addresses,
    readable_text,
)
from tests.test_providers import Service

BUSY = httpx.Response(503, headers={"Retry-After": "7"})


def test_a_busy_service_is_asked_again_after_the_time_it_names() -> None:
    service = Service(BUSY, httpx.ConnectError("down"), httpx.Response(200, json={"ok": 1}))
    assert service.http.json("GET", "https://service.test") == {"ok": 1}
    assert service.waits == [7, 4]


@pytest.mark.parametrize("answer", [BUSY, httpx.ReadTimeout("slow")])
def test_a_request_that_must_not_happen_twice_is_sent_once(
    answer: httpx.Response | Exception,
) -> None:
    service = Service(answer, answer)
    with pytest.raises(UncertainError):
        service.http.send("POST", "https://service.test", repeatable=False)
    assert len(service.requests) == 1


def test_a_refusal_does_not_quote_the_answer() -> None:
    service = Service(httpx.Response(403, text="private details"))
    with pytest.raises(ServiceError, match="HTTP 403") as error:
        service.http.send("GET", "https://service.test")
    assert "private" not in str(error.value)


def test_an_answer_that_is_not_json_is_an_error() -> None:
    service = Service(*[httpx.Response(200, text="<html>")] * 2)
    with pytest.raises(ServiceError, match="isn't a JSON object"):
        service.http.json("GET", "https://service.test")
    with pytest.raises(UncertainError):  # it answered, so it may have done what was asked
        service.http.json("POST", "https://service.test", repeatable=False)


def web(service: Service, addresses: dict[str, list[str]] | None = None) -> PublicWeb:
    known = addresses or {}
    client = httpx.Client(transport=httpx.MockTransport(service))
    return PublicWeb(client, resolve=lambda host: known.get(host, ["93.184.215.14"]))


def test_a_page_is_read_from_the_address_that_was_checked() -> None:
    service = Service(httpx.Response(200, text="hello"))
    page = web(service).get("https://news.test/story")
    assert page == Page("https://news.test/story", b"hello")
    assert service.requests[0].url.host == "93.184.215.14"
    assert service.requests[0].headers["Host"] == "news.test"
    assert service.requests[0].extensions["sni_hostname"] == "news.test"


@pytest.mark.parametrize(
    "url", ["http://news.test", "file:///etc/passwd", "https://news.test:8080", "https:///x"]
)
def test_only_public_https_addresses_are_read(url: str) -> None:
    with pytest.raises(PageError, match="only https"):
        web(Service()).get(url)


def test_a_redirect_to_an_unsafe_address_is_refused() -> None:
    service = Service(httpx.Response(302, headers={"Location": "http://169.254.169.254/keys"}))
    with pytest.raises(PageError, match="only https"):
        web(service).get("https://news.test")


@pytest.mark.parametrize("host", ["127.0.0.1", "10.0.0.8", "169.254.169.254", "::1"])
def test_private_network_addresses_are_refused(host: str) -> None:
    with pytest.raises(PageError, match="isn't public"):
        public_addresses(host)


def test_endless_redirects_and_huge_pages_are_refused() -> None:
    again = [httpx.Response(302, headers={"Location": "/again"}) for _ in range(9)]
    with pytest.raises(PageError, match="too many times"):
        web(Service(*again)).get("https://news.test")
    with pytest.raises(PageError, match="too large"):
        web(Service(httpx.Response(200, content=b"x" * (MAX_BYTES + 1)))).get("https://news.test")


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("https://www.news.test/a/?utm_source=x&id=2", "http://news.test/a?id=2#top"),
        ("https://youtu.be/abc?t=9", "https://www.youtube.com/watch?v=abc"),
        ("https://www.youtube.com/shorts/abc", "https://m.youtube.com/watch?v=abc"),
        ("https://twitter.com/a/status/1", "https://x.com/a/status/1/"),
    ],
)
def test_two_addresses_of_one_page_are_the_same(one: str, other: str) -> None:
    assert canonical_url(one) == canonical_url(other)


def test_an_article_is_read_without_its_menu() -> None:
    article = "<p>" + "The made-up tool reads invoices and lists the totals. " * 8 + "</p>"
    html = f"<html><body><nav>Home Shop</nav><article>{article}</article></body></html>"
    text = readable_text(Page("https://news.test", html.encode()), limit=100)
    assert text.startswith("The made-up tool")
    assert len(text) == 100
