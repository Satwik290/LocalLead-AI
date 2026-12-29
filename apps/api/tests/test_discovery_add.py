import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import workspace_session
from app.integrations.llm.fake import FakeLLM
from app.models import Evidence, Execution, Job, Lead, Place
from app.modules.research.fetcher import FixtureFetcher
from app.workflows.lead_workflow import Deps, run_lead
from tests.conftest import post_campaign
from tests.test_workflow import SITES, rubric


def seed(owner_engine, *places):
    with Session(owner_engine) as s, s.begin():
        for n, extra in enumerate(places):
            values = {"country": "IN", "city": "Puri", "category": "hotel"} | extra
            s.add(Place(osm_id=f"node/{n}", **values))


def find(client, campaign_id, status=200):
    r = client.post(f"/api/v1/campaigns/{campaign_id}/discover")
    assert r.status_code == status, r.text
    return r.json()


def names(client, campaign_id):
    return {x["name"] for x in client.get(f"/api/v1/leads?campaign_id={campaign_id}").json()}


def counts(found=0, added=0, merged=0, flagged=0):
    return {"found": found, "added": added, "merged": merged, "flagged": flagged}


def test_discover_adds_matching_places_only(logged_in, service, owner_engine):
    campaign = post_campaign(logged_in, service["id"], city="puri", categories=["Hotels"]).json()
    seed(
        owner_engine,
        {"name": "Hotel Sagar"},
        {"name": "Cafe Lata", "category": "restaurant"},
        {"name": "Cuttack Inn", "city": "Cuttack"},
    )
    assert find(logged_in, campaign["id"]) == counts(found=1, added=1)
    assert names(logged_in, campaign["id"]) == {"Hotel Sagar"}


def test_second_run_adds_nothing(logged_in, campaign, owner_engine):
    seed(owner_engine, {"name": "Hotel Sagar"}, {"name": "Sea View Lodge"})
    assert find(logged_in, campaign["id"]) == counts(found=2, added=2)
    assert find(logged_in, campaign["id"]) == counts(found=2)


def test_csv_business_is_not_doubled(logged_in, campaign, owner_engine):
    lead = {"campaign_id": campaign["id"], "name": "Hotel Sagar", "city": "Puri"}
    logged_in.post("/api/v1/leads", json=lead | {"phone": "+91 98765 43210"})
    seed(owner_engine, {"name": "Hotel Sagar", "phone": "+91 98765 43210"})
    assert find(logged_in, campaign["id"]) == counts(found=1, merged=1)
    assert len(names(logged_in, campaign["id"])) == 1


def test_stops_at_target_count_websites_first(logged_in, service, owner_engine):
    campaign = post_campaign(logged_in, service["id"], target_count=2).json()
    seed(
        owner_engine,
        {"name": "Alpha"},
        {"name": "Zulu", "website": "https://zulu.example"},
        {"name": "Mike", "phone": "+91 98765 43210"},
    )
    assert find(logged_in, campaign["id"]) == counts(found=3, added=2)
    assert names(logged_in, campaign["id"]) == {"Zulu", "Mike"}


def test_nothing_for_this_city(logged_in, campaign):
    assert find(logged_in, campaign["id"]) == counts()


def test_other_workspaces_campaign_is_404(logged_in, ws_b):
    from tests.conftest import make_run

    find(logged_in, make_run(ws_b).campaign_id, status=404)


def test_evidence_says_openstreetmap(logged_in, campaign, owner_engine):
    seed(owner_engine, {"name": "Hotel Sagar"})
    find(logged_in, campaign["id"])
    ws = logged_in.workspace_id
    with workspace_session(ws) as s:
        lead_id = s.scalars(select(Lead.id)).one()
        execution = Execution(
            workspace_id=ws,
            campaign_id=uuid.UUID(campaign["id"]),
            status="RUNNING",
            budget_usd=2,
            total=1,
        )
        s.add(execution)
        s.flush()
        job = Job(workspace_id=ws, execution_id=execution.id, lead_id=lead_id)
        s.add(job)
        s.flush()
        job_id = job.id
    llm = FakeLLM({"RubricAnswers": [rubric]})
    run_lead(job_id, ws, Deps(llm=llm, fetcher=FixtureFetcher(SITES)))
    with workspace_session(ws) as s:
        assert set(s.scalars(select(Evidence.source))) == {"from OpenStreetMap"}
        assert s.scalar(select(func.count()).select_from(Evidence)) > 0
