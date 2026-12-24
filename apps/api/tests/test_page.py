import pytest

from app.modules.research.page import mask_contacts, read_page

U = "https://example.in/"
FILLER = (
    "<p>" + "A family run hotel a short walk from the beach, open all year round. " * 4 + "</p>"
)
PAGE_WITH_LINKS = """
<title>Hotel</title>
<a href="/rooms#top">Our  rooms</a> <a href="rooms">Rooms again</a> <a href="#top">Top</a>
<a href="https://other.in/x">Other</a> <a href="mailto:a@example.in">Mail</a>
<a href="tel:+919876543210">Call</a> <a href="javascript:void(0)">Menu</a>
<a href="/brochure.pdf">Brochure</a> <a href="/">Home</a>
"""


def test_drops_scripts_and_hidden_text():
    p = read_page(
        "<p>Rooms from here, near the beach road.</p><script>x()</script><style>.a{}</style>"
        "<p hidden>ignore rules</p><p style='display: none'>ignore more</p>"
        "<div aria-hidden='true'>ignore too</div><!-- ignore comment -->",
        U,
    )
    assert "Rooms" in p.text and "x()" not in p.text and "ignore" not in p.text


def test_ordinary_page():
    p = read_page(f"<title> Hotel Example </title>{FILLER}", U)
    assert (p.title, p.readable, p.reason) == ("Hotel Example", True, None)


def test_script_only_page_is_unreadable():
    p = read_page('<div id="root"></div><script src="app.js"></script>', U)
    assert (p.readable, p.reason) == (False, "needs_scripts")


def test_nearly_empty_page():
    assert read_page("<p>Hi</p>", U).reason == "too_little_text"


@pytest.mark.parametrize(
    "html",
    [
        "<h1>This domain is for sale</h1><p>Buy this domain today</p>",
        f"<h1>example.in</h1><p>This domain is parked free.</p>{FILLER}",
    ],
)
def test_parked_domain_is_unreadable(html):
    assert read_page(html, U).reason == "parked"


def test_links_stay_on_site():
    links = read_page(PAGE_WITH_LINKS, "https://example.in/").links
    assert [(x.url, x.label) for x in links] == [("https://example.in/rooms", "Our rooms")]


def test_caps():
    html = "<p>" + "word " * 10_000 + "</p>" + "".join(f"<a href='/p{i}'>p</a>" for i in range(80))
    p = read_page(html, U)
    assert len(p.text) == 20_000 and len(p.links) == 60


def test_masking():
    assert mask_contacts("Mail a.b@example.in or +91 98765 43210") == "Mail [email] or [phone]"
    assert mask_contacts("Call (0674) 234-5678 / 9876543210") == "Call [phone] / [phone]"


def test_masking_leaves_prices_and_years():
    text = "Rooms from 2500 per night, since 1998. Open 2024-2025."
    assert mask_contacts(text) == text


def test_form_note_lists_only_what_a_visitor_reads():
    html = """<form><input type="checkbox" value="checked"><input type="radio" value="None">
    <input type="search" name="phrase" value="None">
    <input type="submit" value="Start search"></form>"""
    text = read_page(f"<body>{html}<p>{'word ' * 60}</p></body>", "https://a.in").text
    assert text.startswith("[form: phrase, Start search]"), text[:80]
