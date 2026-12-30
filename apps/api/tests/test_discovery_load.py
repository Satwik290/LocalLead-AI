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


def test_app_role_can_read_places_but_not_write(owner_engine):
    loaded(owner_engine)
    with workspace_session(uuid.uuid4()) as s:
        assert s.scalar(select(func.count()).select_from(Place)) == 4
    with pytest.raises(ProgrammingError), workspace_session(uuid.uuid4()) as s:
        s.add(Place(osm_id="node/99", country="IN", city="Puri", category="hotel", name="X"))


PURI = (19.80, 85.83, {"place": "city", "name": "Puri"})


def osm_at(tmp_path, *nodes):
    """nodes: (lat, lon, tags)."""
    body = "".join(
        f'<node id="{n}" lat="{lat}" lon="{lon}">'
        + "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items())
        + "</node>"
        for n, (lat, lon, tags) in enumerate(nodes, start=1)
    )
    path = tmp_path / "x.osm"
    path.write_text(f'<?xml version="1.0"?><osm version="0.6">{body}</osm>', encoding="utf-8")
    return path


def osm_file(tmp_path, *businesses):
    return osm_at(tmp_path, *((19.80, 85.83, tags) for tags in businesses), PURI)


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


def hotel(lat, lon, name):
    return (lat, lon, {"tourism": "hotel", "name": name})


def cities(owner_engine, path):
    with Session(owner_engine) as s, s.begin():
        load(s, path, "IN")
        return dict(s.execute(select(Place.name, Place.city)).all())


def test_nearest_centre_weighted_by_reach(owner_engine, tmp_path):
    # 0.09 degrees of latitude is about 10 km.
    path = osm_at(
        tmp_path,
        (20.00, 85.00, {"place": "city", "name": "Bigton"}),
        (20.09, 85.00, {"place": "town", "name": "Smallby"}),
        hotel(20.08, 85.00, "By The Town"),
        hotel(20.05, 85.00, "Halfway"),  # 5.6 km / 20 beats 4.4 km / 8
        hotel(19.85, 85.00, "Edge Of City"),  # 17 km
        hotel(19.70, 85.00, "Far Away"),  # 33 km
    )
    assert cities(owner_engine, path) == {
        "By The Town": "Smallby",
        "Halfway": "Bigton",
        "Edge Of City": "Bigton",
    }


@pytest.mark.parametrize(
    "names,expected",
    [
        ({"name": "Bhubaneswar", "name:en": "Bhubaneshwar"}, "Bhubaneswar"),
        ({"name": "S\u00e3o Paulo", "name:en": "Sao Paulo"}, "S\u00e3o Paulo"),
        ({"name": "\u0b2a\u0b41\u0b30\u0b40", "name:en": "Puri"}, "Puri"),
        ({"name": "\u0b2a\u0b41\u0b30\u0b40"}, "\u0b2a\u0b41\u0b30\u0b40"),
    ],
)
def test_city_name_is_the_local_one_when_in_latin_letters(owner_engine, tmp_path, names, expected):
    path = osm_at(
        tmp_path,
        (20.00, 85.00, {"place": "town"}),  # no name: ignored
        (20.05, 85.00, {"place": "city"} | names),
        hotel(20.00, 85.00, "A"),
    )
    assert cities(owner_engine, path) == {"A": expected}


def test_a_file_with_no_cities_keeps_what_was_loaded(owner_engine, tmp_path):
    loaded(owner_engine)
    with pytest.raises(ValueError, match="Kept"), Session(owner_engine) as s, s.begin():
        load(s, osm_at(tmp_path, hotel(19.80, 85.83, "A")), "IN")
    with Session(owner_engine) as s:
        assert s.scalar(select(func.count()).select_from(Place)) == 4
