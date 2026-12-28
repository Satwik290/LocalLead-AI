"""The fixed set of made-up businesses that duplicate matching is measured on."""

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


def left_over() -> list[tuple[str, str]]:
    """True duplicates the matcher would let through."""
    return [(a.name, b.name) for a, b in true_pairs() if match(a, b) == "different"]


def duplicates_left() -> float:
    return len(left_over()) / len(list(true_pairs()))
