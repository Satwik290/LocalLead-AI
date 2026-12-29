"""Read a downloaded OpenStreetMap extract into the places table."""

import json
import re
from collections import Counter
from pathlib import Path

import osmium
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import Place
from app.modules.leads.importer import MAX_LENGTH, LeadRow, check_row
from app.modules.leads.normalise import normalise_phone

CITIES = Path(__file__).with_name("places.json")
# First match wins, so named shop kinds come before "any shop".
CATEGORIES = (
    ("hotel", "tourism", {"hotel", "guest_house", "motel"}),
    ("restaurant", "amenity", {"restaurant", "cafe", "fast_food"}),
    ("clinic", "amenity", {"clinic", "hospital", "dentist", "doctors"}),
    ("education", "amenity", {"school", "college"}),
    ("education", "office", {"educational_institution"}),
    ("salon", "shop", {"beauty", "hairdresser"}),
    ("retail", "shop", None),
    (
        "professional services",
        "office",
        {"company", "lawyer", "accountant", "architect", "estate_agent", "consulting", "it"},
    ),
)


def category_of(tags: dict[str, str]) -> str | None:
    for category, key, values in CATEGORIES:
        if key not in tags or tags[key] in {"no", "vacant"}:
            continue
        if values is None or tags[key] in values:
            return category
    return None


def _first(tags: dict[str, str], *keys: str) -> str:
    return next((tags[k].strip() for k in keys if tags.get(k, "").strip()), "")


def _phone(tags: dict[str, str], country: str) -> str:
    """The first number that reads as one, from tags that may hold several."""
    for key in ("phone", "contact:phone", "contact:mobile"):
        for part in re.split(r"[;,/]", tags.get(key, "")):
            part = part.strip()
            if len(part) <= MAX_LENGTH["phone"] and normalise_phone(part, country):
                return part
    return ""


def _row(tags: dict[str, str], city: str, category: str, country: str) -> LeadRow:
    street = (tags.get(f"addr:{k}") for k in ("housenumber", "street", "suburb", "postcode"))
    row = LeadRow(
        name=_first(tags, "name:en", "name"),
        city=city,
        category=category,
        website=_first(tags, "website", "contact:website", "url").split(";")[0].strip(),
        phone=_phone(tags, country),
        email=_first(tags, "email", "contact:email").split(";")[0].strip(),
        address=_first(tags, "addr:full") or ", ".join(filter(None, street)),
    )
    row.name = row.name[: MAX_LENGTH["name"]].strip()
    # A bad value costs that value, not the business.
    while problem := check_row(row, country):
        setattr(row, problem[0], "")
    return row


def _point(element) -> tuple[float, float] | None:
    if element.is_node():
        return element.lat, element.lon
    # ponytail: relations are skipped, and a way counts as the mean of its nodes.
    if not element.is_way():
        return None
    found = [(n.lat, n.lon) for n in element.nodes if n.location.valid()]
    if not found:
        return None
    return sum(p[0] for p in found) / len(found), sum(p[1] for p in found) / len(found)


def _city(boxes: dict, point: tuple[float, float]) -> str | None:
    lat, lon = point
    return next((c for c, (s, w, n, e) in boxes.items() if s <= lat <= n and w <= lon <= e), None)


def load(session: Session, path: Path, country: str) -> Counter[tuple[str, str]]:
    """Replace the country's places with what the file holds; return counts by city and category."""
    boxes = json.loads(CITIES.read_text(encoding="utf-8")).get(country)
    if not boxes:
        raise ValueError(f"No cities for {country} in places.json")
    session.execute(delete(Place).where(Place.country == country))
    counts: Counter[tuple[str, str]] = Counter()
    wanted = osmium.filter.KeyFilter("tourism", "amenity", "shop", "office")
    for element in osmium.FileProcessor(str(path)).with_locations().with_filter(wanted):
        tags = dict(element.tags)
        category = category_of(tags)
        if not category or not _first(tags, "name:en", "name"):
            continue
        point = _point(element)
        city = point and _city(boxes, point)
        if not city:
            continue
        row = _row(tags, city, category, country)
        kind = {"n": "node", "w": "way"}[element.type_str()]
        session.add(
            Place(
                osm_id=f"{kind}/{element.id}",
                country=country,
                city=row.city,
                category=row.category,
                name=row.name,
                website=row.website,
                phone=row.phone,
                email=row.email,
                address=row.address,
            )
        )
        counts[city, category] += 1
    if not counts:
        # Raising undoes the delete: a wrong file must not empty what was loaded.
        raise ValueError("Nothing found: is this the right region's file? Kept what was loaded")
    session.flush()
    return counts
