"""Fill an empty database with the public demo: python -m app.demo

Twelve made-up businesses go through the real API and the real research pipeline, reading the
made-up websites in ./sites. The AI's answers are scripted (DemoLLM), so no AI call is made.
Then the database user the API runs as loses its write rights.
"""

import secrets
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from app.api.v1.auth import DEMO_EMAIL
from app.api.v1.drafts import get_llm
from app.core.config import get_settings
from app.core.database import system_session
from app.integrations.llm.demo import DemoLLM
from app.main import create_app
from app.models import User
from app.modules.research.fetcher import FixtureFetcher
from app.workers.worker import run_once
from app.workflows.lead_workflow import Deps

SITES = Path(__file__).parent / "sites"
# (name, city, category, website folder or "")
BUSINESSES = [
    ("Seaview Lodge", "Puri", "hotel", "seaview-example.in"),
    ("Lotus Courtyard Inn", "Puri", "hotel", "lotuscourtyard-example.in"),
    ("Temple Road Residency", "Puri", "hotel", "templeroad-example.in"),
    ("Marina Grand Hotel", "Puri", "hotel", "marinagrand-example.in"),
    ("Silver Sands Retreat", "Puri", "hotel", "silversands-example.in"),
    ("Konark Gate Guest House", "Puri", "hotel", "konarkgate-example.in"),
    ("Spice Garden Kitchen", "Puri", "restaurant", "spicegarden-example.in"),
    ("Banyan Table", "Bhubaneswar", "restaurant", "banyantable-example.in"),
    ("River Stone Cafe", "Cuttack", "cafe", "riverstone-example.in"),
    ("Old Harbour Stay", "Puri", "hotel", "oldharbour-example.in"),
    ("Blue Kite Homestay", "Puri", "hotel", ""),
    ("Green Field Dhaba", "Rourkela", "restaurant", ""),
]


def lock_writes(connection) -> None:
    """A second barrier behind DEMO_MODE: the API's database user can only read."""
    connection.execute(
        text("revoke insert, update, delete, truncate on all tables in schema public from ll_app")
    )


def _ok(response):
    if response.status_code >= 300:
        raise RuntimeError(f"{response.request.url.path}: {response.status_code} {response.text}")
    return response.json() if response.content else None


def _fill(client: TestClient) -> None:
    password = secrets.token_urlsafe(24)  # never used again: guests come in by /auth/demo
    _ok(client.post("/api/v1/auth/register", json={
        "email": DEMO_EMAIL, "password": password, "country": "IN",
        "workspace_name": "Demo (fictional businesses)"}))  # fmt: skip
    service = _ok(client.post("/api/v1/service-profiles", json={
        "name": "Booking websites",
        "description": "Websites with online booking for hotels and restaurants",
        "target_industries": ["hotel", "restaurant"],
        "coverage": ["Puri", "Bhubaneswar", "Cuttack"],
        "problems_solved": ["bookings only by phone"]}))  # fmt: skip
    campaign = _ok(client.post("/api/v1/campaigns", json={
        "name": "Demo: hotels and restaurants (fictional)", "city": "Puri",
        "categories": ["hotel", "restaurant", "cafe"],
        "service_profile_id": service["id"]}))  # fmt: skip
    for name, city, category, site in BUSINESSES:
        _ok(client.post("/api/v1/leads", json={
            "campaign_id": campaign["id"], "name": name, "city": city, "category": category,
            "website": f"https://{site}" if site else ""}))  # fmt: skip

    _ok(client.post(f"/api/v1/campaigns/{campaign['id']}/execute"))
    deps = Deps(llm=DemoLLM(), fetcher=FixtureFetcher(SITES))
    while run_once(deps, "demo-seed"):
        pass

    leads = _ok(client.get("/api/v1/leads"))
    best = [x for x in leads if x["qualification"] == "QUALIFIED"][:3]
    for number, lead in enumerate(best):
        draft = _ok(client.post(f"/api/v1/leads/{lead['id']}/drafts", json={"channel": "email"}))
        # Editing makes a new version; that is the one to approve.
        draft = _ok(client.put(f"/api/v1/drafts/{draft['id']}", json={
            "subject": draft["subject"], "body": draft["body"],
            "recipient": "owner@example.com"}))  # fmt: skip
        stage = "DRAFTED"
        if number == 0:  # one sent (simulated), one approved, one waiting
            _ok(client.post(f"/api/v1/drafts/{draft['id']}/approve"))
            _ok(client.post(f"/api/v1/drafts/{draft['id']}/send"))
            stage = "CONTACTED"
            _ok(client.post(f"/api/v1/leads/{lead['id']}/notes",
                            json={"body": "Fictional note: follow up next week."}))  # fmt: skip
        elif number == 1:
            _ok(client.post(f"/api/v1/drafts/{draft['id']}/approve"))
            stage = "APPROVED"
        _ok(client.put(f"/api/v1/leads/{lead['id']}/stage", json={"stage": stage}))


def seed() -> None:
    with system_session() as s:
        if s.scalars(select(User).where(User.email == DEMO_EMAIL)).first():
            return
    app = create_app()
    app.dependency_overrides[get_llm] = DemoLLM
    # https, so the login cookie is sent back when it is marked Secure.
    origin = get_settings().web_origin
    with TestClient(app, base_url="https://testserver", headers={"Origin": origin}) as client:
        _fill(client)


def main() -> None:
    seed()
    engine = create_engine(get_settings().migration_database_url)
    with engine.begin() as c:
        lock_writes(c)
    engine.dispose()
    print("Demo ready")
