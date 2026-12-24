import uuid
from decimal import Decimal

import pytest

from app.modules.qualification.rubric import RubricAnswers
from app.modules.qualification.scoring import (
    DEFAULT_WEIGHTS,
    Item,
    rescore,
    round_score,
    score,
    status,
    total,
)

CONFIRMED = Item(uuid.uuid4(), "observation", "online_booking", "confirmed", "website")
ABSENCE = Item(uuid.uuid4(), "absence", "online_booking", "inference", "website")
GUESS = Item(uuid.uuid4(), "inference", "other", "inference", "website")
NO_SITE = Item(uuid.uuid4(), "observation", "website_presence", "missing", "provided by user")
CATEGORY = Item(uuid.uuid4(), "observation", "offering", "confirmed", "provided by user")
EV = [CONFIRMED, ABSENCE, GUESS, NO_SITE, CATEGORY]
W = DEFAULT_WEIGHTS


def answers(cite=CONFIRMED, **choices):
    picked = {
        "industry_match": "target",
        "size_match": "match",
        "need_visible": "strong",
        "current_solution": "none_seen",
        "service_match": "direct",
        "problem_match": "direct",
    } | choices
    return RubricAnswers(
        **{k: {"choice": v, "evidence_ids": [cite.id], "reason": "r"} for k, v in picked.items()}
    )


def run(a, site="read", ev=EV, covered=True):
    return score(a, ev, site, W, 70, location_covered=covered)


def test_prd_example():
    assert total(90, 85, 95, 80) == Decimal("87.75")


def test_rounds_half_up():
    assert round_score(Decimal("70.125")) == Decimal("70.13")


@pytest.mark.parametrize(
    "value,conf,site,expected",
    [
        (90, 39, "read", "NEEDS_REVIEW"),
        (90, 80, "none_listed", "NEEDS_REVIEW"),
        (90, 80, "unreadable", "NEEDS_REVIEW"),
        (70, 80, "read", "QUALIFIED"),
        (69.99, 80, "read", "POTENTIAL"),
        (55, 80, "read", "POTENTIAL"),
        (54.99, 80, "read", "NOT_QUALIFIED"),
        (90, 80, "confirmed_none", "QUALIFIED"),
    ],
)
def test_status(value, conf, site, expected):
    assert status(value, conf, site, min_score=70) == expected


def test_points_and_weights():
    r = run(answers(industry_match="related", problem_match="partial"), covered=False)
    assert r.fit == Decimal("60.00")  # 60*.5 + 20*.25 + 100*.25
    assert r.opportunity == Decimal("100.00")
    assert r.relevance == Decimal("84.00")  # 100*.6 + 60*.4
    assert r.confidence == Decimal("100.00") and r.status == "QUALIFIED"


@pytest.mark.parametrize("cite", [ABSENCE, GUESS])
def test_confidence_comes_from_the_backing(cite):
    # six cited questions at the item's backing plus location, which the imported city backs
    r = run(answers(cite=cite))
    backing = {ABSENCE: 70, GUESS: 40}[cite]
    assert r.confidence == round_score(Decimal(backing * 6 + 100) / 7)


def test_unclear_and_uncited_answers_count_for_nothing():
    a = answers(need_visible="unclear")
    a.industry_match.evidence_ids = []
    r = run(a)
    assert r.fit == Decimal("70.00")  # industry falls back to unclear (40)
    assert r.confidence == round_score(Decimal(500) / 7)


def test_unlisted_website_keeps_strong_opportunity():
    r = run(answers(cite=NO_SITE, current_solution="strong"), site="none_listed")
    assert r.opportunity >= 80 and r.status == "NEEDS_REVIEW"


def test_unreadable_site_cannot_claim_anything_about_the_solution():
    r = run(answers(), site="unreadable")
    assert r.opportunity == Decimal("76.00")  # 100*.6 + unclear 40*.4
    assert r.status == "NEEDS_REVIEW"


def test_snapshot_reproduces_score():
    r = run(answers())
    assert rescore(r.snapshot) == r


def test_unknown_evidence_id_is_refused():
    a = answers()
    a.need_visible.evidence_ids = [uuid.uuid4()]
    with pytest.raises(ValueError):
        run(a)
