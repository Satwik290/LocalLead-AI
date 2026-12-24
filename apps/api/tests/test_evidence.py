import uuid

import pytest

from app.modules.research.evidence import (
    EvidenceDraft,
    PageView,
    Rejected,
    ReportView,
    accept,
)
from app.modules.research.page import Link

HOME = "https://example.in/"
ROOMS = "https://example.in/rooms"
BASIS = uuid.uuid4()


def view(*pages, confirmed=(BASIS,)):
    return ReportView(HOME, list(pages), set(confirmed))


def home(text="Call us to reserve your room", links=()):
    return PageView(HOME, text, True, [Link(u, label) for u, label in links])


ROOMS_LINK = [(ROOMS, "Our rooms")]


def report_with(text):
    return view(home(text))


def obs(excerpt, claim="Bookings are taken by phone", page=HOME, topic="online_booking"):
    return EvidenceDraft(
        kind="observation", topic=topic, claim=claim, page_url=page, excerpt=excerpt
    )


def absence(topic):
    return EvidenceDraft(kind="absence", topic=topic, claim="none")


def inference(based_on):
    return EvidenceDraft(kind="inference", topic="other", claim="Likely busy", based_on=based_on)


def test_real_excerpt_is_confirmed():
    e = accept(obs("Call us to reserve your room"), report_with("Call us to reserve your room."))
    assert (e.classification, e.confidence, e.source_url) == ("confirmed", 100, HOME)


def test_invented_excerpt_is_rejected():
    with pytest.raises(Rejected, match="excerpt_not_found"):
        accept(obs("Book online now"), report_with("Call us to reserve your room"))


@pytest.mark.parametrize(
    "page,quote",
    [
        ("ଆମ ହୋଟେଲକୁ ସ୍ୱାଗତ", "ଆମ ହୋଟେଲକୁ  ସ୍ୱାଗତ"),
        ("होटल में आपका स्वागत है", "होटल में आपका स्वागत"),
        ("India\u2019s best stay", "India's best stay"),
        ("Rooms \u2013 with sea view", "rooms - WITH sea view"),
    ],
)
def test_languages_spacing_and_quotes(page, quote):
    assert accept(obs(quote), report_with(page)).classification == "confirmed"


@pytest.mark.parametrize(
    "draft,reason",
    [
        (obs("Call us", page=HOME), "bad_excerpt"),
        (obs("x" * 301), "bad_excerpt"),
        (obs(None), "bad_excerpt"),
        (obs("Call us to reserve", page="https://example.in/never"), "unknown_page"),
        (obs("Call us to reserve", claim="No online booking"), "use_absence"),
    ],
)
def test_rejected_observations(draft, reason):
    with pytest.raises(Rejected, match=reason):
        accept(draft, report_with("Call us to reserve your room"))


def test_a_page_that_says_no_may_be_quoted_as_no():
    text = "We do not take bookings online."
    e = accept(obs(text, claim="Does not take online bookings"), report_with(text))
    assert e.classification == "confirmed"


def test_absence_is_an_inference_listing_pages():
    report = view(home(links=ROOMS_LINK), PageView(ROOMS, "Ten rooms", True, []))
    e = accept(absence("online_booking"), report)
    assert (e.classification, e.confidence, e.pages_read) == ("inference", 70, ["/", "/rooms"])
    assert e.claim == "Online booking not seen on the pages read"
    assert e.excerpt is None


def test_absence_becomes_missing_if_relevant_page_was_not_read():
    e = accept(absence("online_booking"), view(home(links=ROOMS_LINK)))
    assert (e.classification, e.confidence) == ("missing", 0)
    assert "not seen" not in e.claim


def test_absence_becomes_missing_if_relevant_page_could_not_be_read():
    report = view(home(links=ROOMS_LINK), PageView(ROOMS, "", False, []))
    assert accept(absence("online_booking"), report).classification == "missing"


def test_absence_on_unreadable_home_is_missing():
    report = view(PageView(HOME, "", False, []))
    assert accept(absence("online_booking"), report).classification == "missing"


def test_absence_with_no_relevant_link_needs_only_the_home_page():
    assert accept(absence("online_store"), view(home())).classification == "inference"


def test_only_features_can_be_absent():
    with pytest.raises(Rejected, match="not_a_feature"):
        accept(absence("business_size"), view(home()))


def test_inference_needs_confirmed_basis():
    with pytest.raises(Rejected, match="no_confirmed_basis"):
        accept(inference([]), view(home()))
    with pytest.raises(Rejected, match="no_confirmed_basis"):
        accept(inference([uuid.uuid4()]), view(home()))
    e = accept(inference([BASIS]), view(home()))
    assert (e.classification, e.confidence, e.based_on) == ("inference", 40, [BASIS])


def test_same_item_has_the_same_key():
    report = report_with("Call us to reserve your room")
    a = accept(obs("Call us to reserve"), report)
    b = accept(obs("call us  to reserve", claim="Phone bookings"), report)
    assert a.dedupe_key == b.dedupe_key
