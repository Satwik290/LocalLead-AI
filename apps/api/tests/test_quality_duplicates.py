"""Spec section 8: under 2% of duplicates left, on a fixed set of made-up businesses."""

from app.modules.leads.dedupe import Identity, match

NAMES = [
    "Sunrise Bakery", "Green Leaf Clinic", "Harbour View Hotel", "Maple Street Dental",
    "Blue Lantern Restaurant", "Northside Motors", "Cedar Grove School", "Riverside Pharmacy",
    "Golden Spoon Cafe", "Summit Legal Advisers", "Willow Tree Salon", "Iron Gate Fitness",
    "Silver Oak Realty", "Coral Bay Resort", "Bright Path Tutors", "Old Mill Furniture",
]  # fmt: skip
VARIANTS = [str.upper, lambda n: f"{n} Pvt Ltd", lambda n: f"The {n}", lambda n: f"{n}."]


def business(name, city="Leeds", phone=None, domain=None):
    return Identity(name, city, phone, domain)


def true_pairs():
    for i, name in enumerate(NAMES):
        for variant in VARIANTS:
            yield business(name), business(variant(name))
        site = f"business{i}.example"
        yield business(name, domain=site), business(f"{name} Ltd", domain=site)


def false_pairs():
    for i, name in enumerate(NAMES):
        other = NAMES[(i + 1) % len(NAMES)]
        yield business(name), business(other)
        yield business(name, "Leeds"), business(name, "York")
        yield business(name, domain="a.example"), business(other, domain="a.example")


def test_under_two_percent_of_duplicates_are_left():
    pairs = list(true_pairs())
    left = [(a.name, b.name) for a, b in pairs if match(a, b) == "different"]
    assert len(pairs) >= 60 and len(left) / len(pairs) < 0.02, left


def test_no_different_businesses_are_merged_without_asking():
    merged = [(a.name, b.name) for a, b in false_pairs() if match(a, b) == "merge"]
    assert not merged
