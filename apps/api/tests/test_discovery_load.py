import uuid
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.database import workspace_session
from app.models import Place
from app.modules.discovery.osm import load

FIXTURE = Path(__file__).parent / "fixtures" / "puri.osm"


def loaded(owner_engine):
    with Session(owner_engine) as s, s.begin():
        return load(s, FIXTURE, "IN")


def test_load_keeps_named_wanted_places_in_known_cities(owner_engine):
    assert loaded(owner_engine) == {
        ("Puri", "hotel"): 2,
        ("Puri", "restaurant"): 1,
        ("Puri", "retail"): 1,
    }


def test_bad_phone_is_dropped_not_the_business(owner_engine):
    loaded(owner_engine)
    with Session(owner_engine) as s:
        phones = dict(s.execute(select(Place.name, Place.phone)).all())
    assert phones["Cafe Lata"] == "+91 98765 43210"
    assert phones["Puri Cloth House"] == ""


def test_loading_twice_replaces(owner_engine):
    loaded(owner_engine)
    loaded(owner_engine)
    with Session(owner_engine) as s:
        assert s.scalar(select(func.count()).select_from(Place)) == 4


def test_unknown_country_is_refused(owner_engine):
    with pytest.raises(ValueError, match="places.json"), Session(owner_engine) as s:
        load(s, FIXTURE, "ZZ")


def test_app_role_can_read_places_but_not_write(owner_engine):
    loaded(owner_engine)
    with workspace_session(uuid.uuid4()) as s:
        assert s.scalar(select(func.count()).select_from(Place)) == 4
    with pytest.raises(ProgrammingError), workspace_session(uuid.uuid4()) as s:
        s.add(Place(osm_id="node/99", country="IN", city="Puri", category="hotel", name="X"))


def osm_file(tmp_path, *nodes):
    body = "".join(
        f'<node id="{n}" lat="19.80" lon="85.83">'
        + "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items())
        + "</node>"
        for n, tags in enumerate(nodes, start=1)
    )
    path = tmp_path / "x.osm"
    path.write_text(f'<?xml version="1.0"?><osm version="0.6">{body}</osm>', encoding="utf-8")
    return path


def test_a_file_with_nothing_keeps_what_was_loaded(owner_engine, tmp_path):
    loaded(owner_engine)
    with pytest.raises(ValueError, match="Kept"), Session(owner_engine) as s, s.begin():
        load(s, osm_file(tmp_path, {"amenity": "bench"}), "IN")
    with Session(owner_engine) as s:
        assert s.scalar(select(func.count()).select_from(Place)) == 4


@pytest.mark.parametrize(
    "tags",
    [
        {"phone": "12;+91 98765 43210"},
        {"phone": "+91 98765 43210/43211"},
        {"phone": "+91 98765 43210, 98765 43211"},
        {"phone": "call us", "contact:mobile": "+91 98765 43210"},
    ],
)
def test_first_good_number_is_kept(owner_engine, tmp_path, tags):
    with Session(owner_engine) as s, s.begin():
        load(s, osm_file(tmp_path, {"tourism": "hotel", "name": "A"} | tags), "IN")
        assert s.scalars(select(Place.phone)).one() == "+91 98765 43210"


def test_first_of_two_websites(owner_engine, tmp_path):
    tags = {"tourism": "hotel", "name": "A", "website": "https://a.example;https://b.example"}
    with Session(owner_engine) as s, s.begin():
        load(s, osm_file(tmp_path, tags), "IN")
        assert s.scalars(select(Place.website)).one() == "https://a.example"


def test_closed_shops_are_not_businesses(owner_engine, tmp_path):
    path = osm_file(
        tmp_path,
        {"shop": "vacant", "name": "Old Shop"},
        {"shop": "no", "name": "Was A Shop"},
        {"shop": "books", "name": "Books"},
    )
    with Session(owner_engine) as s, s.begin():
        assert load(s, path, "IN") == {("Puri", "retail"): 1}
