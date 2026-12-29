import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings

# Point every URL at the _test database before anything connects.
_base = get_settings()
for name in ("database_url", "worker_database_url", "migration_database_url"):
    url = getattr(_base, name)
    os.environ[name.upper()] = url if url.endswith("_test") else url + "_test"
# A developer's own keys in .env must never trace a test.
os.environ["LANGFUSE_PUBLIC_KEY"] = os.environ["LANGFUSE_SECRET_KEY"] = ""
get_settings.cache_clear()

ORIGIN = get_settings().web_origin


@pytest.fixture
def client():
    from app.main import create_app

    with TestClient(create_app(), headers={"Origin": ORIGIN}) as c:
        yield c


@pytest.fixture(scope="session")
def migrated():
    from alembic import command
    from alembic.config import Config

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(root, "alembic.ini"))
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
def owner_engine(migrated):
    url = get_settings().migration_database_url
    assert url.endswith("_test"), "tests empty the database; refusing to run elsewhere"
    e = create_engine(url)
    yield e
    e.dispose()


@pytest.fixture(autouse=True)
def clean_database(owner_engine):
    with owner_engine.begin() as c:
        names = c.execute(
            text(
                "select string_agg(format('%I', tablename), ',') from pg_tables "
                "where schemaname = 'public' and tablename <> 'alembic_version'"
            )
        ).scalar()
        c.execute(text(f"truncate {names} restart identity cascade"))


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch):
    from app.workers import worker

    monkeypatch.setattr(worker, "RETRY_SECONDS", (0, 0), raising=False)


@pytest.fixture
def owner_connection(owner_engine):
    with owner_engine.connect() as c:
        yield c


def make_workspace(name="W") -> uuid.UUID:
    from app.core.database import system_session
    from app.models import Workspace

    with system_session() as s:
        w = Workspace(name=name, country="IN")
        s.add(w)
        s.flush()
        return w.id


@pytest.fixture
def ws_a():
    return make_workspace("A")


@pytest.fixture
def ws_b():
    return make_workspace("B")


PASSWORD = "correct horse battery"


def register(client, email="a@example.com", password=PASSWORD, country="IN"):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "country": country},
    )


@pytest.fixture
def logged_in(client):
    r = register(client)
    assert r.status_code == 201, r.text
    client.workspace_id = uuid.UUID(r.json()["workspace"]["id"])
    client.user_id = uuid.UUID(r.json()["user"]["id"])
    return client


SERVICE = {
    "name": "Booking websites",
    "description": "Websites with online booking for hotels and restaurants",
    "target_industries": ["hotel", "restaurant"],
    "coverage": ["Puri", "Bhubaneswar"],
    "problems_solved": ["bookings only by phone"],
}


def post_campaign(client, service_profile_id, **extra):
    body = {
        "name": "Puri hotels",
        "city": "Puri",
        "categories": ["hotel"],
        "service_profile_id": str(service_profile_id),
    }
    return client.post("/api/v1/campaigns", json=body | extra)


@pytest.fixture
def service(logged_in):
    r = logged_in.post("/api/v1/service-profiles", json=SERVICE)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def campaign(logged_in, service):
    r = post_campaign(logged_in, service["id"])
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def foreign_service(ws_b):
    from app.core.database import workspace_session
    from app.models import ServiceProfile

    with workspace_session(ws_b) as s:
        row = ServiceProfile(workspace_id=ws_b, name="Theirs", description="Theirs")
        s.add(row)
        s.flush()
        return row.id


def make_run(ws, budget="2.00", leads=1, websites=None, **lead_fields):
    """A campaign run with one queued job per lead, built directly in the database."""
    from decimal import Decimal
    from types import SimpleNamespace

    from app.core.database import workspace_session
    from app.models import Campaign, Execution, Job, ServiceProfile
    from app.modules.leads.importer import LeadRow, add_lead

    with workspace_session(ws) as s:
        service = ServiceProfile(
            workspace_id=ws,
            name="Booking websites",
            description="Websites with online booking for hotels",
            target_industries=["hotel"],
            coverage=["Puri"],
            problems_solved=["bookings only by phone"],
        )
        s.add(service)
        s.flush()
        campaign = Campaign(
            workspace_id=ws,
            name="Puri hotels",
            city="Puri",
            categories=["hotel"],
            service_profile_id=service.id,
            budget_usd=Decimal(budget),
        )
        s.add(campaign)
        s.flush()
        execution = Execution(
            workspace_id=ws,
            campaign_id=campaign.id,
            status="RUNNING",
            budget_usd=Decimal(budget),
            total=leads,
        )
        s.add(execution)
        s.flush()
        lead_ids, job_ids = [], []
        for n in range(leads):
            own = {"website": websites[n]} if websites else {}
            row = LeadRow(
                **({"name": f"Hotel {'ABCDEFGHIJ'[n] * 6}", "city": "Puri"} | lead_fields | own)
            )
            lead_ids.append(add_lead(s, campaign.id, row, "csv").lead_id)
            job = Job(workspace_id=ws, execution_id=execution.id, lead_id=lead_ids[-1])
            s.add(job)
            s.flush()
            job_ids.append(job.id)
        return SimpleNamespace(
            workspace_id=ws,
            service_id=service.id,
            campaign_id=campaign.id,
            execution_id=execution.id,
            lead_id=lead_ids[0],
            lead_ids=lead_ids,
            job_id=job_ids[0],
            job_ids=job_ids,
        )
