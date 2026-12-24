import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import engine, workspace_session
from app.models import Business, Lead, ServiceProfile

LOGIN_TABLES = {"workspace_members"}  # has workspace_id, but is read before a workspace is chosen


@pytest.fixture
def lead_in_a(ws_a):
    with workspace_session(ws_a) as s:
        b = Business(
            workspace_id=ws_a, name="Hotel", normalized_name="hotel", city="Puri", country="IN"
        )
        s.add(b)
        s.flush()
        lead = Lead(workspace_id=ws_a, business_id=b.id)
        s.add(lead)
        s.flush()
        return lead.id


def test_other_workspace_rows_are_invisible(ws_a, ws_b, lead_in_a):
    with workspace_session(ws_b) as s:
        assert s.get(Lead, lead_in_a) is None
    with workspace_session(ws_a) as s:
        assert s.get(Lead, lead_in_a) is not None


def test_no_workspace_set_returns_nothing(lead_in_a):
    with engine().connect() as c:
        assert c.execute(text("select count(*) from leads")).scalar() == 0


def test_cannot_insert_for_other_workspace(ws_a, ws_b):
    with pytest.raises(DBAPIError), workspace_session(ws_b) as s:
        s.add(ServiceProfile(workspace_id=ws_a, name="x", description="x"))
        s.flush()


def test_row_cannot_point_into_another_workspace(ws_a, ws_b, lead_in_a):
    with workspace_session(ws_a) as s:
        business_id = s.get(Lead, lead_in_a).business_id
    with pytest.raises(DBAPIError), workspace_session(ws_b) as s:
        s.add(Lead(workspace_id=ws_b, business_id=business_id))
        s.flush()


def test_every_workspace_table_has_forced_policy(owner_connection):
    with_column = set(
        owner_connection.execute(
            text(
                "select table_name from information_schema.columns "
                "where table_schema = 'public' and column_name = 'workspace_id'"
            )
        ).scalars()
    )
    forced = set(
        owner_connection.execute(
            text(
                "select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace "
                "where n.nspname = 'public' and c.relrowsecurity and c.relforcerowsecurity"
            )
        ).scalars()
    )
    assert with_column - LOGIN_TABLES == forced
    assert {"leads", "businesses", "evidence", "lead_scores", "jobs", "ai_calls"} <= forced


def test_application_roles_cannot_bypass_policies(owner_connection):
    rows = owner_connection.execute(
        text(
            "select rolname, rolbypassrls or rolsuper from pg_roles "
            "where rolname in ('ll_app', 'll_worker', 'll_owner')"
        )
    ).all()
    assert len(rows) == 3 and not any(flag for _, flag in rows)
