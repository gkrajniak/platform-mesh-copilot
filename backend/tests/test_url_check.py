from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

import httpx2
import pytest

from pm_copilot.url_check import (
    MAX_BODY_BYTES,
    MAX_REDIRECTS,
    PageReport,
    Resolver,
    UrlInspector,
    UrlRejectedError,
    format_page_report,
)

pytestmark = pytest.mark.anyio

PUBLIC_IP = "93.184.215.14"
LUIGI_PAGE = '<html><script src="/vendor/luigi-client/luigi-client.js"></script></html>'


def resolver(addresses: dict[str, Sequence[str]]) -> Resolver:
    async def resolve(host: str, port: int) -> Sequence[str]:
        return addresses.get(host, [PUBLIC_IP])

    return resolve


def inspector(
    handler: Callable[[httpx2.Request], httpx2.Response],
    addresses: dict[str, Sequence[str]] | None = None,
    *,
    allow_local: bool = False,
) -> UrlInspector:
    return UrlInspector(
        allow_local=allow_local,
        resolver=resolver(addresses or {}),
        transport=httpx2.MockTransport(handler),
    )


def html(text: str, **headers: str) -> httpx2.Response:
    return httpx2.Response(200, text=text, headers={"content-type": "text/html", **headers})


PAGE = PageReport(
    url="https://app.example/",
    final_url="https://app.example/",
    status=200,
    content_type="text/html",
    x_frame_options=None,
    frame_ancestors=None,
    luigi_client=False,
    truncated=False,
)


def report(**changes: Any) -> PageReport:
    return replace(PAGE, **changes)


async def test_connects_to_the_checked_address_with_the_original_host() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return html("<html></html>")

    await inspector(handler).inspect("https://app.example:8443/page#part")

    [request] = requests
    assert str(request.url) == f"https://{PUBLIC_IP}:8443/page"
    assert request.headers["host"] == "app.example:8443"
    assert request.extensions["sni_hostname"] == "app.example"


async def test_reports_the_frame_headers() -> None:
    page = html(
        "<html></html>",
        **{
            "x-frame-options": "DENY",
            "content-security-policy": "default-src 'self'; frame-ancestors https://portal.example",
        },
    )

    result = await inspector(lambda request: page).inspect("https://app.example/")

    assert result.x_frame_options == "DENY"
    assert result.frame_ancestors == "https://portal.example"


async def test_finds_luigi_client_loaded_by_a_script() -> None:
    result = await inspector(lambda request: html(LUIGI_PAGE)).inspect("https://app.example/")

    assert result.luigi_client


@pytest.mark.parametrize(
    "page",
    [
        "<html><p>Install luigi-client with npm.</p></html>",
        '<script type="application/json">{"readme": "luigi-client"}</script>',
    ],
)
async def test_ignores_luigi_client_outside_javascript(page: str) -> None:
    result = await inspector(lambda request: html(page)).inspect("https://app.example/")

    assert not result.luigi_client


async def test_finds_luigi_client_imported_by_an_inline_module() -> None:
    page = '<script type="module">import "@luigi-project/client";</script>'

    result = await inspector(lambda request: html(page)).inspect("https://app.example/")

    assert result.luigi_client


async def test_reads_only_the_start_of_a_large_page() -> None:
    page = "x" * MAX_BODY_BYTES + LUIGI_PAGE

    result = await inspector(lambda request: html(page)).inspect("https://app.example/")

    assert result.truncated
    assert not result.luigi_client


async def test_follows_redirects_and_checks_each_hop() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.headers["host"] == "app.example":
            return httpx2.Response(302, headers={"location": "https://www.app.example/home"})
        return html(LUIGI_PAGE)

    result = await inspector(handler).inspect("https://app.example/")

    assert result.final_url == "https://www.app.example/home"
    assert result.luigi_client


async def test_rejects_a_redirect_to_a_private_address() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(302, headers={"location": "https://internal.example/"})

    with pytest.raises(UrlRejectedError, match="private or local address"):
        await inspector(handler, {"internal.example": ["10.0.0.5"]}).inspect("https://app.example/")


async def test_stops_after_too_many_redirects() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(302, headers={"location": "/again"})

    with pytest.raises(UrlRejectedError, match=f"more than {MAX_REDIRECTS} times"):
        await inspector(handler).inspect("https://app.example/")


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://app.example/", "Only https URLs"),
        ("file:///etc/passwd", "Only https URLs"),
        ("https://user:secret@app.example/", "user name or password"),
        ("https://[::1", "not a valid URL"),
    ],
)
async def test_rejects_urls_it_does_not_check(url: str, message: str) -> None:
    with pytest.raises(UrlRejectedError, match=message):
        await inspector(lambda request: html("")).inspect(url)


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.1.2.3", "169.254.169.254", "::1", "::ffff:127.0.0.1", "64:ff9b::a00:1"],
)
async def test_rejects_hosts_with_a_private_or_local_address(address: str) -> None:
    with pytest.raises(UrlRejectedError, match="private or local address"):
        await inspector(lambda request: html(""), {"app.example": [PUBLIC_IP, address]}).inspect(
            "https://app.example/"
        )


async def test_checks_local_pages_when_allowed() -> None:
    result = await inspector(
        lambda request: html(LUIGI_PAGE), {"localhost": ["127.0.0.1"]}, allow_local=True
    ).inspect("http://localhost:4200/")

    assert result.luigi_client


async def test_reports_a_host_that_does_not_resolve() -> None:
    with pytest.raises(UrlRejectedError, match="could not be resolved"):
        await inspector(lambda request: html(""), {"app.example": []}).inspect(
            "https://app.example/"
        )


@pytest.mark.parametrize(
    ("changes", "verdict"),
    [
        ({}, "The headers do not stop browsers"),
        ({"x_frame_options": "DENY"}, "refuse to show this page in an iframe (X-Frame-Options"),
        ({"x_frame_options": "SAMEORIGIN"}, "only on pages of its own origin"),
        ({"frame_ancestors": "'none'"}, "refuse to show this page in an iframe (frame-ancestors"),
        (
            {"frame_ancestors": "https://portal.example", "x_frame_options": "DENY"},
            "only on these origins: https://portal.example",
        ),
    ],
)
def test_explains_whether_the_portal_can_show_the_page(
    changes: dict[str, Any], verdict: str
) -> None:
    assert verdict in format_page_report(report(**changes))


@pytest.mark.parametrize(
    ("changes", "verdict"),
    [
        ({"luigi_client": True}, "a script of the HTML loads it"),
        ({}, "a Luigi Client bundled into them is not visible"),
        ({"content_type": "application/json"}, "not checked, the response is not HTML"),
        ({"truncated": True}, "Only the first 512 KiB"),
    ],
)
def test_explains_whether_the_page_uses_luigi_client(changes: dict[str, Any], verdict: str) -> None:
    assert verdict in format_page_report(report(**changes))


def test_warns_that_a_site_may_block_automated_checks() -> None:
    assert "a browser may get a different answer" in format_page_report(report(status=403))
