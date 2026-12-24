"""The only code that requests other people's websites.

Every address is checked and then connected to directly, so a name that later resolves
somewhere else (DNS rebinding) cannot move the request onto a private network.
"""

import ipaddress
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpcore
from protego import Protego

from app.modules.leads.normalise import registered_domain

USER_AGENT = "Mozilla/5.0 (compatible; business-research-bot/1.0)"
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 5
TOTAL_SECONDS = 10.0
_TLS = httpcore.default_ssl_context()  # loading certificates is slow; do it once
CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
# Ranges Python calls global that can still reach an internal IPv4 address.
_TUNNELS = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("2002::/16"))


class FetchError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


@dataclass(frozen=True)
class FetchResult:
    final_url: str
    status: int
    html: str


class Fetcher(Protocol):
    def fetch(self, url: str, *, site: str) -> FetchResult: ...


def resolve(host: str, port: int) -> list[str]:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise FetchError("unreachable", "name does not resolve") from None
    return [info[4][0] for info in found]


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6:
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif any(ip in net for net in _TUNNELS):
            return False
    return ip.is_global and not ip.is_multicast


class _TimedStream(httpcore.NetworkStream):
    """Caps every read and write by the time left for the whole fetch."""

    def __init__(self, stream: httpcore.NetworkStream, backend: "_PinnedBackend"):
        self._stream, self._backend = stream, backend

    def read(self, max_bytes, timeout=None):
        data = self._stream.read(max_bytes, self._backend.remaining())
        self._backend.remaining()  # raises if that read used up the time
        return data

    def write(self, buffer, timeout=None):
        self._stream.write(buffer, self._backend.remaining())

    def close(self):
        self._stream.close()

    def start_tls(self, ssl_context: ssl.SSLContext, server_hostname=None, timeout=None):
        stream = self._stream.start_tls(ssl_context, server_hostname, self._backend.remaining())
        return _TimedStream(stream, self._backend)

    def get_extra_info(self, info):
        return self._stream.get_extra_info(info)


class _PinnedBackend(httpcore.NetworkBackend):
    """Connects only to addresses that were checked, never by resolving a name itself."""

    def __init__(self, inner: httpcore.NetworkBackend):
        self._inner = inner
        self.pins: dict[str, str] = {}
        self.deadline = 0.0

    def remaining(self) -> float:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise FetchError("timeout")
        return left

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        address = self.pins.get(host)
        if address is None:
            raise FetchError("blocked_address", "unchecked host")
        stream = self._inner.connect_tcp(address, port, timeout=self.remaining())
        return _TimedStream(stream, self)


class SafeFetcher:
    def __init__(
        self,
        resolver: Callable[[str, int], list[str]] = resolve,
        backend: httpcore.NetworkBackend | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._resolver = resolver
        self._backend = _PinnedBackend(backend or httpcore.SyncBackend())
        self._sleep = sleep
        self._robots: dict[str, Protego] = {}
        self._last_request: dict[str, float] = {}
        self.total_seconds = TOTAL_SECONDS

    def fetch(self, url: str, *, site: str) -> FetchResult:
        self._backend.deadline = time.monotonic() + self.total_seconds
        checked: dict[str, str] = {}
        return self._follow(url, site, checked, robots=True)

    def _follow(self, url: str, site: str, checked: dict, robots: bool) -> FetchResult:
        for _ in range(MAX_REDIRECTS + 1):
            scheme, host, port, target = self._check(url, site, checked)
            if robots and not self._allowed(scheme, host, port, url, site, checked):
                raise FetchError("robots")
            status, headers, body = self._request(scheme, host, port, target, strict=robots)
            if status in (301, 302, 303, 307, 308) and "location" in headers:
                url = urljoin(url, headers["location"])
                continue
            if status >= 400:
                raise FetchError("http_error", str(status))
            return FetchResult(url, status, _decode(body, headers.get("content-type", "")))
        raise FetchError("http_error", "too many redirects")

    def _check(self, url: str, site: str, checked: dict) -> tuple[str, str, int, str]:
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").rstrip(".")
            port = parts.port
            ascii_host = host.encode("idna").decode() if ":" not in host else host
        except (ValueError, UnicodeError):
            raise FetchError("blocked_scheme", "not a valid address") from None
        scheme = parts.scheme.lower()
        if scheme not in ("http", "https") or not host or "@" in parts.netloc:
            raise FetchError("blocked_scheme", scheme)
        port = port or (443 if scheme == "https" else 80)
        if port not in (80, 443):
            raise FetchError("blocked_address", f"port {port}")
        if ascii_host not in checked:
            try:
                addresses = [str(ipaddress.ip_address(ascii_host))]
            except ValueError:
                addresses = self._resolver(ascii_host, port)
            if not addresses or not all(is_public(a) for a in addresses):
                raise FetchError("blocked_address", ascii_host)
            checked[ascii_host] = addresses[0]
        self._backend.pins[ascii_host] = checked[ascii_host]
        if registered_domain(host) != site:
            raise FetchError("off_site", host)
        target = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
        if parts.query:
            target += "?" + quote(parts.query, safe="/%:@!$&'()*+,;=-._~?")
        return scheme, ascii_host, port, target

    def _allowed(self, scheme, host, port, url, site, checked) -> bool:
        origin = f"{scheme}://{host}:{port}"
        if origin not in self._robots:
            rules = ""
            try:
                netloc = f"[{host}]" if ":" in host else host
                result = self._follow(f"{scheme}://{netloc}/robots.txt", site, checked, False)
                rules = result.html
            except FetchError as e:
                if e.code == "http_error" and str(e).split()[-1].startswith("4"):
                    pass  # no robots.txt: fetching is allowed
                elif e.code in ("http_error", "timeout", "too_large"):
                    return False
                else:
                    raise
            self._robots[origin] = Protego.parse(rules)
            self._check(url, site, checked)  # robots.txt may have redirected to another host
        return self._robots[origin].can_fetch(url, USER_AGENT)

    def _request(self, scheme, host, port, target, strict: bool):
        wait = 1.0 - (time.monotonic() - self._last_request.get(host, 0.0))
        if wait > 0:
            self._sleep(wait)
        self._last_request[host] = time.monotonic()
        left = self._backend.remaining()
        default_port = port == (443 if scheme == "https" else 80)
        host_header = f"[{host}]" if ":" in host else host
        try:
            # One connection per request and no environment proxies.
            with httpcore.ConnectionPool(ssl_context=_TLS, network_backend=self._backend) as pool:
                with pool.stream(
                    "GET",
                    httpcore.URL(scheme=scheme, host=host, port=port, target=target),
                    headers=[
                        ("Host", host_header if default_port else f"{host_header}:{port}"),
                        ("User-Agent", USER_AGENT),
                        ("Accept", ", ".join(CONTENT_TYPES)),
                        ("Accept-Encoding", "identity"),
                    ],
                    extensions={"timeout": dict.fromkeys(("connect", "read", "write"), left)},
                ) as response:
                    headers = {
                        k.decode("latin-1").lower(): v.decode("latin-1")
                        for k, v in response.headers
                    }
                    if not 200 <= response.status < 300:
                        return response.status, headers, b""
                    if headers.get("content-encoding", "identity").lower() != "identity":
                        raise FetchError("wrong_type", "compressed")
                    kind = headers.get("content-type", "").split(";")[0].strip().lower()
                    if strict and kind not in CONTENT_TYPES:
                        raise FetchError("wrong_type", kind)
                    body = bytearray()
                    for chunk in response.iter_stream():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            raise FetchError("too_large")
                    return response.status, headers, bytes(body)
        except httpcore.TimeoutException:
            raise FetchError("timeout") from None
        except (httpcore.NetworkError, httpcore.ProtocolError, ssl.SSLError, OSError) as e:
            raise FetchError("unreachable", type(e).__name__) from None


def _decode(body: bytes, content_type: str) -> str:
    charset = "utf-8"
    for part in content_type.split(";")[1:]:
        name, _, value = part.strip().partition("=")
        if name.lower() == "charset" and value:
            charset = value.strip("\"'")
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


class FixtureFetcher:
    """Reads fictional websites from disk: <root>/<domain>/<path>.html."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def fetch(self, url: str, *, site: str) -> FetchResult:
        parts = urlsplit(url)
        host = (parts.hostname or "").removeprefix("www.")
        if parts.scheme not in ("http", "https"):
            raise FetchError("blocked_scheme", parts.scheme)
        if registered_domain(host) != site:
            raise FetchError("off_site", host)
        name = unquote(parts.path).strip("/") or "index"
        file = (self.root / host / f"{name}.html").resolve()
        if not file.is_relative_to(self.root / host) or not file.is_file():
            raise FetchError("http_error", "404")
        return FetchResult(url, 200, file.read_text("utf-8"))
