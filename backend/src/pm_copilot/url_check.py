import ipaddress
import re
import socket
import ssl
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

import anyio
import httpx2
from pydantic import BaseModel, Field

from pm_copilot.config import Settings

MAX_BODY_BYTES = 512 * 1024
TIMEOUT_SECONDS = 10.0
MAX_REDIRECTS = 5
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
DEFAULT_PORTS = {"https": 443, "http": 80}
NAT64_NETWORK = ipaddress.IPv6Network("64:ff9b::/96")
LUIGI_CLIENT_PATTERN = re.compile(r"luigi-client|@luigi-project/client", re.IGNORECASE)
JAVASCRIPT_TYPES = frozenset(
    {"text/javascript", "application/javascript", "text/ecmascript", "application/ecmascript"}
)
BLOCKING_STATUSES = frozenset({401, 403, 429})
USER_AGENT = "pm-copilot-url-check"

type IpAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
type Resolver = Callable[[str, int], Awaitable[Sequence[str]]]


class InspectUrlInput(BaseModel):
    url: str = Field(min_length=1, description="https URL of the page to check")


class UrlRejectedError(Exception):
    pass


@dataclass(frozen=True)
class PageReport:
    url: str
    final_url: str
    status: int
    content_type: str | None
    x_frame_options: str | None
    frame_ancestors: str | None
    luigi_client: bool
    truncated: bool

    @property
    def is_html(self) -> bool:
        return self.content_type is not None and "html" in self.content_type.lower()


async def resolve_host(host: str, port: int) -> list[str]:
    infos = await anyio.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def url_check_tls(ca_file: Path | None) -> ssl.SSLContext:
    context = ssl.create_default_context()
    if ca_file is not None:
        context.load_verify_locations(cafile=ca_file)
    return context


def embedded_ipv4(address: IpAddress) -> ipaddress.IPv4Address | None:
    if not isinstance(address, ipaddress.IPv6Address):
        return None
    if address in NAT64_NETWORK:
        return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    return address.ipv4_mapped or address.sixtofour


def is_public(address: IpAddress) -> bool:
    inner = embedded_ipv4(address)
    return address.is_global and (inner is None or inner.is_global)


def frame_ancestors_of(policies: Sequence[str]) -> str | None:
    sources = [
        directive.strip()[len("frame-ancestors") :].strip()
        for policy in policies
        for directive in policy.split(";")
        if directive.strip().lower().startswith("frame-ancestors")
    ]
    return "; ".join(sources) if sources else None


def embedding_verdict(report: PageReport) -> str:
    if report.frame_ancestors is not None:
        if "'none'" in report.frame_ancestors.lower():
            return "Browsers refuse to show this page in an iframe (frame-ancestors 'none')."
        return (
            "Browsers show this page in an iframe only on these origins: "
            f"{report.frame_ancestors}. The portal's origin must match one of them; 'self' "
            "means the page's own origin. frame-ancestors overrides X-Frame-Options."
        )
    if report.x_frame_options is None:
        return "The headers do not stop browsers from showing this page in an iframe."
    value = report.x_frame_options.strip().upper()
    if value == "DENY":
        return "Browsers refuse to show this page in an iframe (X-Frame-Options DENY)."
    if value == "SAMEORIGIN":
        return (
            "Browsers show this page in an iframe only on pages of its own origin "
            "(X-Frame-Options SAMEORIGIN), so not in a portal on another origin."
        )
    return (
        f"X-Frame-Options {report.x_frame_options!r} is not DENY or SAMEORIGIN; browsers ignore it."
    )


def luigi_client_verdict(report: PageReport) -> str:
    if not report.is_html:
        return "Luigi Client: not checked, the response is not HTML."
    if report.luigi_client:
        verdict = "Luigi Client: a script of the HTML loads it."
    else:
        verdict = (
            "Luigi Client: not in the HTML. The check reads only the HTML, not the page's "
            "JavaScript files, so a Luigi Client bundled into them is not visible."
        )
    if report.truncated:
        verdict += f" Only the first {MAX_BODY_BYTES // 1024} KiB of the page was read."
    return verdict


def status_line(status: int) -> str:
    if status in BLOCKING_STATUSES:
        return (
            f"HTTP status: {status}. Sites often send this to automated checks, so a browser "
            "may get a different answer."
        )
    return f"HTTP status: {status}"


def format_page_report(report: PageReport) -> str:
    lines = [f"Checked {report.url}"]
    if report.final_url != report.url:
        lines.append(f"Redirected to {report.final_url}")
    lines += [
        status_line(report.status),
        f"Content-Type: {report.content_type or 'not set'}",
        f"X-Frame-Options: {report.x_frame_options or 'not set'}",
        f"Content-Security-Policy frame-ancestors: {report.frame_ancestors or 'not set'}",
        embedding_verdict(report),
        luigi_client_verdict(report),
    ]
    return "\n".join(lines)


def is_javascript(script_type: str | None) -> bool:
    if script_type is None or not script_type.strip():
        return True
    normalized = script_type.split(";")[0].strip().lower()
    return normalized == "module" or normalized in JAVASCRIPT_TYPES


class ScriptCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.scripts: list[str] = []
        self._in_script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "script":
            return
        attributes = dict(attrs)
        self._in_script = is_javascript(attributes.get("type"))
        source = attributes.get("src")
        if self._in_script and source:
            self.scripts.append(source)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_script = False

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self.scripts.append(data)


def loads_luigi_client(html: str) -> bool:
    collector = ScriptCollector()
    collector.feed(html)
    collector.close()
    return any(LUIGI_CLIENT_PATTERN.search(script) for script in collector.scripts)


async def read_page(response: httpx2.Response) -> tuple[str, bool]:
    body = bytearray()
    truncated = False
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            del body[MAX_BODY_BYTES:]
            truncated = True
            break
    return body.decode(response.encoding or "utf-8", "replace"), truncated


class UrlInspector:
    def __init__(
        self,
        *,
        allow_local: bool = False,
        verify: ssl.SSLContext | bool = True,
        resolver: Resolver = resolve_host,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._allow_local = allow_local
        self._verify = verify
        self._resolver = resolver
        self._transport = transport

    async def inspect(self, url: str) -> PageReport:
        try:
            target = self._checked_url(httpx2.URL(url))
        except httpx2.InvalidURL as error:
            raise UrlRejectedError(f"{url!r} is not a valid URL") from error
        async with httpx2.AsyncClient(
            verify=self._verify,
            transport=self._transport,
            trust_env=False,
            timeout=TIMEOUT_SECONDS,
            follow_redirects=False,
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                pinned_url, headers, extensions = await self._pinned(target)
                async with client.stream(
                    "GET", pinned_url, headers=headers, extensions=extensions
                ) as response:
                    location = response.headers.get("location")
                    if response.status_code in REDIRECT_STATUSES and location:
                        target = self._checked_url(target.join(location))
                        continue
                    page, truncated = await read_page(response)
                    return PageReport(
                        url=url,
                        final_url=str(target),
                        status=response.status_code,
                        content_type=response.headers.get("content-type"),
                        x_frame_options=response.headers.get("x-frame-options"),
                        frame_ancestors=frame_ancestors_of(
                            response.headers.get_list("content-security-policy")
                        ),
                        luigi_client=loads_luigi_client(page),
                        truncated=truncated,
                    )
        raise UrlRejectedError(f"The page redirects more than {MAX_REDIRECTS} times")

    def _checked_url(self, url: httpx2.URL) -> httpx2.URL:
        allowed = ("https", "http") if self._allow_local else ("https",)
        if url.scheme not in allowed:
            raise UrlRejectedError(f"Only {' and '.join(allowed)} URLs can be checked")
        if url.userinfo:
            raise UrlRejectedError("URLs with a user name or password are not checked")
        if not url.host:
            raise UrlRejectedError("The URL has no host")
        return url.copy_with(fragment=None)

    async def _pinned(
        self, target: httpx2.URL
    ) -> tuple[httpx2.URL, dict[str, str], dict[str, str]]:
        host = target.raw_host.decode("ascii")
        port = target.port or DEFAULT_PORTS[target.scheme]
        try:
            addresses = [
                ipaddress.ip_address(address.split("%")[0])
                for address in await self._resolver(host, port)
            ]
        except OSError as error:
            raise UrlRejectedError(f"The host {host} could not be resolved") from error
        if not addresses:
            raise UrlRejectedError(f"The host {host} could not be resolved")
        if not self._allow_local and not all(is_public(address) for address in addresses):
            raise UrlRejectedError(
                f"The host {host} points to a private or local address, which is not checked"
            )
        headers = {"Host": target.netloc.decode("ascii"), "User-Agent": USER_AGENT}
        extensions = {"sni_hostname": host} if target.scheme == "https" else {}
        return target.copy_with(host=str(addresses[0])), headers, extensions


def create_url_inspector(settings: Settings) -> UrlInspector:
    if not settings.url_check_allow_local:
        return UrlInspector(verify=url_check_tls(None))
    return UrlInspector(allow_local=True, verify=url_check_tls(settings.gateway_ca_file))
