from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz

from app.modules.leads.normalise import normalise_name

SAME_CONTACT_SCORE = 85  # names this close, with a shared phone or domain, are one business
SAME_CITY_SCORE = 90  # names this close in one city are worth asking about


@dataclass(frozen=True)
class Identity:
    name: str
    city: str
    phone: str | None
    domain: str | None


def match(a: Identity, b: Identity) -> Literal["merge", "flag", "different"]:
    score = fuzz.token_set_ratio(normalise_name(a.name), normalise_name(b.name))
    same_city = a.city.strip().casefold() == b.city.strip().casefold()
    shares_contact = bool(a.phone and a.phone == b.phone) or bool(a.domain and a.domain == b.domain)
    identical = normalise_name(a.name) == normalise_name(b.name) and (a.phone, a.domain) == (
        b.phone,
        b.domain,
    )
    if identical and same_city:
        return "merge"  # the same record again, for example a file imported twice
    if shares_contact:
        # Across cities it may be two branches of a chain, so the user decides.
        return "merge" if same_city and score >= SAME_CONTACT_SCORE else "flag"
    return "flag" if same_city and score >= SAME_CITY_SCORE else "different"
