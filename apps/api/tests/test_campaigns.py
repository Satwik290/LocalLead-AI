import pytest

from tests.conftest import SERVICE, post_campaign


def test_campaigns_need_login(client):
    assert client.get("/api/v1/campaigns").status_code == 401
    assert client.get("/api/v1/service-profiles").status_code == 401


def test_service_profile_can_be_read_changed_and_deleted(logged_in, service):
    url = f"/api/v1/service-profiles/{service['id']}"
    assert logged_in.get(url).json()["coverage"] == SERVICE["coverage"]
    assert logged_in.patch(url, json={"name": "New"}).json()["name"] == "New"
    assert logged_in.get(url).json()["description"] == SERVICE["description"]
    assert [p["id"] for p in logged_in.get("/api/v1/service-profiles").json()] == [service["id"]]
    assert logged_in.delete(url).status_code == 204
    assert logged_in.get(url).status_code == 404


def test_campaign_defaults(logged_in, campaign):
    c = logged_in.get(f"/api/v1/campaigns/{campaign['id']}").json()
    assert (c["target_count"], c["min_score"], c["budget_usd"]) == (25, 70, "2.00")
    assert c["max_pages"] == 6


@pytest.mark.parametrize(
    "bad",
    [
        {"target_count": 101},
        {"min_score": 101},
        {"max_pages": 7},
        {"budget_usd": "10.01"},
        {"budget_usd": "0.09"},
        {"categories": []},
        {"name": ""},
    ],
)
def test_campaign_limits(logged_in, service, bad):
    assert post_campaign(logged_in, service["id"], **bad).status_code == 422


def test_campaign_can_be_changed(logged_in, campaign):
    url = f"/api/v1/campaigns/{campaign['id']}"
    r = logged_in.patch(url, json={"min_score": 60})
    assert r.status_code == 200 and (r.json()["min_score"], r.json()["city"]) == (60, "Puri")


def test_other_workspace_service_is_not_found(logged_in, campaign, foreign_service):
    assert post_campaign(logged_in, foreign_service).status_code == 404
    url = f"/api/v1/campaigns/{campaign['id']}"
    body = {"service_profile_id": str(foreign_service)}
    assert logged_in.patch(url, json=body).status_code == 404
    assert logged_in.get(f"/api/v1/service-profiles/{foreign_service}").status_code == 404
    assert logged_in.delete(f"/api/v1/service-profiles/{foreign_service}").status_code == 404


def test_service_used_by_campaign_cannot_be_deleted(logged_in, campaign):
    url = f"/api/v1/service-profiles/{campaign['service_profile_id']}"
    assert logged_in.delete(url).status_code == 409
