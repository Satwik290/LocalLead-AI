"""Spec section 8: under 2% of duplicates left, on a fixed set of made-up businesses."""

from app.modules.leads.dedupe import match
from app.modules.quality.pairs import duplicates_left, false_pairs, left_over, true_pairs


def test_under_two_percent_of_duplicates_are_left():
    assert len(list(true_pairs())) >= 60 and duplicates_left() < 0.02, left_over()


def test_no_different_businesses_are_merged_without_asking():
    merged = [(a.name, b.name) for a, b in false_pairs() if match(a, b) == "merge"]
    assert not merged
