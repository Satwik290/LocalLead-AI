from fastapi.testclient import TestClient

from tests.conftest import ORIGIN, register
from tests.test_worker import ScoringLLM, drain, queued


def lead_id(client, execution):
    return client.get(f"/api/v1/leads?campaign_id={execution.campaign_id}").json()[0]["id"]


def test_research_shows_score_reasons_and_evidence(logged_in):
    ids = queued(logged_in.workspace_id)
    drain(ScoringLLM())
    found = logged_in.get(f"/api/v1/leads/{lead_id(logged_in, ids)}/research").json()
    known = {e["id"] for e in found["evidence"]}
    reasons = found["score"]["reasons"]
    assert known and reasons
    assert all(set(r["evidence_ids"]) <= known for r in reasons)
    assert "business size" in found["score"]["missing"]


def test_unresearched_lead_has_no_score(logged_in):
    ids = queued(logged_in.workspace_id)
    found = logged_in.get(f"/api/v1/leads/{lead_id(logged_in, ids)}/research").json()
    assert found == {"score": None, "evidence": []}


def test_confirm_no_website_rescores_once(logged_in):
    ids = queued(logged_in.workspace_id)
    drain(ScoringLLM())
    url = f"/api/v1/leads/{lead_id(logged_in, ids)}"
    before = logged_in.get(f"{url}/research").json()["score"]
    assert logged_in.post(f"{url}/confirm-no-website").status_code == 200
    after = logged_in.get(f"{url}/research").json()["score"]
    assert (after["revision"], after["website_status"]) == (
        before["revision"] + 1,
        "confirmed_none",
    )
    assert after["total"] != before["total"]
    logged_in.post(f"{url}/confirm-no-website")
    assert logged_in.get(f"{url}/research").json()["score"]["revision"] == after["revision"]


def test_cannot_confirm_when_a_website_is_listed(logged_in):
    ids = queued(logged_in.workspace_id, website="hotel-example.in")
    url = f"/api/v1/leads/{lead_id(logged_in, ids)}/confirm-no-website"
    assert logged_in.post(url).status_code == 409


def test_other_workspace_sees_nothing(logged_in):
    ids = queued(logged_in.workspace_id)
    url = f"/api/v1/leads/{lead_id(logged_in, ids)}"
    with TestClient(logged_in.app, headers={"Origin": ORIGIN}) as other:
        register(other, email="other@example.com")
        assert other.get(f"{url}/research").status_code == 404
        assert other.post(f"{url}/confirm-no-website").status_code == 404
        assert other.get("/api/v1/dashboard").json()["leads"] == 0


def test_dashboard_totals(logged_in):
    queued(logged_in.workspace_id, leads=2)
    drain(ScoringLLM())
    d = logged_in.get("/api/v1/dashboard").json()
    assert (d["leads"], d["researched"]) == (2, 2)
    assert sum(d["by_status"].values()) == 2
    assert d["average_score"] > 0 and float(d["ai_cost_usd"]) > 0
    assert len(d["campaigns"]) == 1


def test_run_history_shows_steps_retries_and_cost(logged_in):
    ids = queued(logged_in.workspace_id, leads=2)
    drain(ScoringLLM(failing="Hotel BBBBBB"))
    url = f"/api/v1/executions/{ids.execution_id}/history"
    r = logged_in.get(url)
    assert r.status_code == 200, r.text
    good, bad = sorted(r.json(), key=lambda lead: lead["name"])  # queue order is by random id
    assert good["status"] == "DONE" and good["input_tokens"] > 0 and float(good["cost_usd"]) > 0
    assert "lead_scored" in [s["type"] for s in good["steps"]]
    assert (bad["status"], bad["attempts"], bad["error"]) == ("FAILED", 3, "RuntimeError")
    assert [s["detail"] for s in bad["steps"] if s["type"] == "lead_retry"] == ["RuntimeError"] * 2
    assert bad["ai_failures"] == 3
    assert '"answer"' not in r.text and '"claim"' not in r.text
    with TestClient(logged_in.app, headers={"Origin": ORIGIN}) as other:
        register(other, email="other@example.com")
        assert other.get(url).status_code == 404
