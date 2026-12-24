import time

import httpcore
import pytest

from app.modules.research.fetcher import FetchError, FixtureFetcher, SafeFetcher

PUBLIC = "93.184.216.34"
HTML = "text/html; charset=utf-8"


def response(status=200, body=b"<p>hello</p>", headers=None):
    headers = {"Content-Type": HTML, "Content-Length": str(len(body)), **(headers or {})}
    head = f"HTTP/1.1 {status} X\r\nConnection: close\r\n"
    head += "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    return head.encode() + b"\r\n" + body


class Stream(httpcore.NetworkStream):
    def __init__(self, backend):
        self.backend, self.sent, self.data = backend, b"", None

    def write(self, buffer, timeout=None):
        self.sent += buffer

    def read(self, max_bytes, timeout=None):
        if self.data is None:
            request = self.sent.decode()
            path = request.split(" ")[1]
            host = request.split("Host: ")[1].split("\r\n")[0]
            self.backend.requests.append((host, path, request))
            self.data = self.backend.route(host, path)
        chunk, self.data = self.data[:max_bytes], self.data[max_bytes:]
        return chunk

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        self.backend.tls_names.append(server_hostname)
        return self

    def close(self):
        pass


class Backend(httpcore.NetworkBackend):
    def __init__(self, pages=None, robots=None):
        self.pages = pages or {}
        self.robots = robots or response(404, b"")
        self.connected, self.requests, self.tls_names = [], [], []
        self.lookups = 0

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        self.connected.append(host)
        return Stream(self)

    def route(self, host, path):
        if path == "/robots.txt":
            return self.robots
        return self.pages.get((host, path), response())


def fetcher(backend, *addresses):
    def resolve(host, port):
        backend.lookups += 1
        return list(addresses or [PUBLIC])

    return SafeFetcher(resolver=resolve, backend=backend, sleep=lambda s: None)


def code(url="https://example.in/", backend=None, addresses=()):
    with pytest.raises(FetchError) as e:
        fetcher(backend or Backend(), *addresses).fetch(url, site="example.in")
    return e.value.code


def redirect(to):
    return Backend({("example.in", "/"): response(302, b"", {"Location": to})})


def test_fetches_a_page():
    backend = Backend()
    r = fetcher(backend).fetch("https://example.in/", site="example.in")
    assert (r.status, r.html, r.final_url) == (200, "<p>hello</p>", "https://example.in/")
    sent = backend.requests[-1][2]
    assert "User-Agent: Mozilla/5.0 (compatible; business-research-bot/1.0)" in sent
    assert "Accept-Encoding: identity" in sent


@pytest.mark.parametrize(
    "ip",
    ["127.0.0.1", "10.0.0.5", "169.254.169.254", "100.64.0.1", "0.0.0.0", "::1", "fd00::1",
     "::ffff:127.0.0.1", "64:ff9b::a9fe:a9fe", "2002:a9fe:a9fe::1", "224.0.0.1", "fe80::1%3"],
)  # fmt: skip
def test_blocks_non_public_addresses(ip):
    backend = Backend()
    assert code(backend=backend, addresses=[ip]) == "blocked_address"
    assert backend.connected == []


def test_ip_literal_is_checked_without_the_resolver():
    assert code("http://127.0.0.1/") == "blocked_address"
    assert code("http://[::1]/") == "blocked_address"


def test_blocked_if_any_resolved_address_is_private():
    assert code(addresses=[PUBLIC, "10.0.0.5"]) == "blocked_address"


def test_connects_to_the_address_it_checked():
    backend = Backend()
    fetcher(backend).fetch("https://example.in/", site="example.in")
    assert set(backend.connected) == {PUBLIC} and backend.lookups == 1
    assert set(backend.tls_names) == {"example.in"}  # certificate still checked by name


def test_redirect_within_the_site_is_followed():
    backend = redirect("https://www.example.in/home")
    r = fetcher(backend).fetch("https://example.in/", site="example.in")
    assert r.final_url == "https://www.example.in/home"


def test_redirect_is_checked_again():
    assert code(backend=redirect("http://169.254.169.254/")) == "blocked_address"


def test_redirect_off_site():
    assert code(backend=redirect("https://other.in/")) == "off_site"


def test_redirect_loop():
    assert code(backend=redirect("https://example.in/")) == "http_error"


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "ftp://example.in/", "gopher://example.in/", "https://u:p@example.in/"],
)
def test_scheme(url):
    assert code(url) == "blocked_scheme"


def test_other_ports_are_blocked():
    assert code("http://example.in:8080/") == "blocked_address"


def page(**kw):
    return Backend({("example.in", "/"): response(**kw)})


def test_size():
    assert code(backend=page(body=b"x" * 2_000_001)) == "too_large"


def test_type():
    assert code(backend=page(headers={"Content-Type": "application/pdf"})) == "wrong_type"


def test_compressed_answers_are_refused():
    assert code(backend=page(headers={"Content-Encoding": "gzip"})) == "wrong_type"


def test_http_error():
    assert code(backend=page(status=500)) == "http_error"


def test_robots():
    backend = Backend(robots=response(body=b"User-agent: *\nDisallow: /", headers={}))
    assert code(backend=backend) == "robots"
    assert [path for _, path, _ in backend.requests] == ["/robots.txt"]


def test_robots_server_error_refuses():
    assert code(backend=Backend(robots=response(503, b""))) == "robots"


def test_slow_site_times_out():
    class Slow(Backend):
        def route(self, host, path):
            time.sleep(0.05)
            return super().route(host, path)

    slow = fetcher(Slow())
    slow.total_seconds = 0.01
    with pytest.raises(FetchError) as e:
        slow.fetch("https://example.in/", site="example.in")
    assert e.value.code in ("timeout", "robots")


def test_one_request_per_second_per_site():
    backend, waits = Backend(), []
    f = SafeFetcher(resolver=lambda h, p: [PUBLIC], backend=backend, sleep=waits.append)
    f.fetch("https://example.in/", site="example.in")
    assert waits and 0.5 < waits[-1] <= 1.0


def test_fixture_fetcher(tmp_path):
    (tmp_path / "hotel-example.in").mkdir()
    (tmp_path / "hotel-example.in" / "index.html").write_text("<p>home</p>", "utf-8")
    (tmp_path / "hotel-example.in" / "rooms.html").write_text("<p>rooms</p>", "utf-8")
    f = FixtureFetcher(tmp_path)
    assert f.fetch("https://www.hotel-example.in/", site="hotel-example.in").html == "<p>home</p>"
    r = f.fetch("https://hotel-example.in/rooms", site="hotel-example.in")
    assert r.html == "<p>rooms</p>"
    for url, expected in [
        ("https://evil.in/", "off_site"),
        ("https://hotel-example.in/../secret", "http_error"),
        ("https://hotel-example.in/none", "http_error"),
    ]:
        with pytest.raises(FetchError) as e:
            f.fetch(url, site="hotel-example.in")
        assert e.value.code == expected, url
