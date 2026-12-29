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
