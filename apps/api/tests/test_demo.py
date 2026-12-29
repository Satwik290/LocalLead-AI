"""Milestone 5: the public demo is seeded by the real pipeline and refuses every change."""

import pytest
from sqlalchemy import text

from app.core.config import get_settings


@pytest.fixture
def demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


def test_outside_demo_mode_there_is_no_guest_login(client):
    assert client.get("/api/v1/demo").json() == {"demo": False}
    assert client.post("/api/v1/auth/demo").status_code == 404


def test_seed_then_a_guest_can_look_but_not_change(client, owner_engine, monkeypatch):
    from app.demo.seed import seed

    seed()
    seed()  # a restart must not add anything
    monkeypatch.setenv("DEMO_MODE", "true")
    get_settings.cache_clear()
    try:
        assert client.post("/api/v1/auth/demo").status_code == 200
        leads = client.get("/api/v1/leads").json()
        assert len(leads) == 12
        statuses = {lead["qualification"] for lead in leads}
        assert statuses >= {"QUALIFIED", "POTENTIAL", "NOT_QUALIFIED", "NEEDS_REVIEW"}
        drafts = client.get("/api/v1/drafts").json()
        assert any(d["sent"] for d in drafts) and any(not d["approved"] for d in drafts)
        for method, path in (
            ("post", "/api/v1/auth/register"),
            ("post", "/api/v1/auth/login"),
            ("put", f"/api/v1/leads/{leads[0]['id']}/stage"),
            ("post", f"/api/v1/drafts/{drafts[0]['id']}/send"),
        ):
            r = getattr(client, method)(path, json={})
            assert r.status_code == 403, path
            assert "read-only demo" in r.json()["detail"]
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_the_database_user_loses_its_write_rights(owner_engine):
    from app.demo.seed import lock_writes

    with owner_engine.connect() as c:
        lock_writes(c)
        may = text("select has_table_privilege('ll_app', 'leads', :p)")
        assert c.execute(may, {"p": "SELECT"}).scalar() is True
        for right in ("INSERT", "UPDATE", "DELETE"):
            assert c.execute(may, {"p": right}).scalar() is False
        c.rollback()
