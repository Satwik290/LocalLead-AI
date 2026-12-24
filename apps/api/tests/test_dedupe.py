import pytest

from app.modules.leads.dedupe import Identity, match
from app.modules.leads.normalise import normalise_name, normalise_phone, normalise_website

P = "+919876543210"


def ident(name, city="Puri", phone=None, domain=None):
    return Identity(name=name, city=city, phone=phone, domain=domain)


@pytest.mark.parametrize(
    "url,kind,domain",
    [
        ("WWW.Example.co.in/rooms", "own", "example.co.in"),
        ("https://hotel-example.wixsite.com/home", "own", "hotel-example.wixsite.com"),
        ("https://facebook.com/hotelexample", "shared", None),
        ("instagram.com/hotelexample", "shared", None),
        ("https://www.justdial.com/x", "shared", None),
        ("https://sites.google.com/view/x", "shared", None),
        ("  ", "none", None),
        ("N/A", "none", None),
        (None, "none", None),
        ("not a website", "none", None),
        ("ftp://example.in", "none", None),
    ],
)
def test_website(url, kind, domain):
    w = normalise_website(url)
    assert (w.kind, w.domain) == (kind, domain)


def test_website_keeps_a_fetchable_url():
    assert normalise_website("example.in").url == "https://example.in"
    assert normalise_website("HTTP://Example.in/Rooms").url == "http://example.in/Rooms"


def test_phone():
    assert normalise_phone("098765 43210", "IN") == P
    assert normalise_phone("+91-98765-43210", "IN") == P


@pytest.mark.parametrize("bad", ["", "abc", "12345", "9.19876E+11"])
def test_damaged_phone(bad):
    assert normalise_phone(bad, "IN") is None


def test_name():
    assert normalise_name("  Hotel Example Pvt. Ltd. ") == "hotel example"
    assert normalise_name("ହୋଟେଲ୍ ନୀଳାଚଳ") == "ହୋଟେଲ୍ ନୀଳାଚଳ"


@pytest.mark.parametrize(
    "a,b,expected",
    [
        (ident("Hotel Example", phone=P), ident("Example Hotel Pvt Ltd", phone=P), "merge"),
        (ident("Hotel Example", phone=P), ident("City Dental Clinic", phone=P), "flag"),
        (ident("Hotel Example"), ident("Hotel Exampel"), "flag"),
        (ident("Hotel Example"), ident("Hotel Example", city="Cuttack"), "different"),
        (
            ident("Hotel Example", domain="example.in"),
            ident("Hotel Example", city="Cuttack", domain="example.in"),
            "flag",
        ),
        (
            ident("Hotel Example", domain="example.in"),
            ident("Hotel Example", city=" puri ", domain="example.in"),
            "merge",
        ),
        (ident("Sagar Bakery"), ident("Lotus Clinic"), "different"),
    ],
)
def test_match(a, b, expected):
    assert match(a, b) == expected


def test_identical_records_without_contacts_are_one_business():
    assert match(ident("Hotel Example"), ident("hotel  example Pvt Ltd")) == "merge"
    assert match(ident("Hotel Example", phone=P), ident("Hotel Example")) == "flag"
