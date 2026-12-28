"""One test for each serious finding of the milestone 1 review."""

import pytest
from sqlalchemy import select

from app.core.database import workspace_session
from app.models import Lead, LeadScore
from app.modules.leads.normalise import normalise_website
from app.modules.research import evidence as rules
from app.modules.research.fetcher import FixtureFetcher
from app.modules.research.page import read_page
from app.workflows.lead_workflow import Deps, run_lead
from tests.conftest import make_run
from tests.test_worker import ScoringLLM, drain
from tests.test_workflow import FINISH, SITES, FakeLLM, fetch, result, rubric


def add(client, campaign_id, name, **more):
    body = {"campaign_id": campaign_id, "name": name, "city": "Puri"} | more
    r = client.post("/api/v1/leads", json=body)
    assert r.status_code == 201, r.text
    return r.json()["lead_id"]


def run(client, campaign_id):
    r = client.post(f"/api/v1/campaigns/{campaign_id}/execute")
    assert r.status_code < 300, r.text
    return r.json()["id"]


def merge(client):
    flag = client.get("/api/v1/duplicates").json()[0]
    return client.post(f"/api/v1/duplicates/{flag['id']}/resolve", json={"action": "merge"})


def research(client, lead_id):
    return client.get(f"/api/v1/leads/{lead_id}/research").json()


def test_no_merge_while_research_is_waiting(logged_in, campaign):
    add(logged_in, campaign["id"], "Hotel Example")
    add(logged_in, campaign["id"], "Hotel Exampel")
    execution = run(logged_in, campaign["id"])
    r = merge(logged_in)
    assert r.status_code == 409 and "research" in r.json()["detail"].lower()
    drain(ScoringLLM())
    assert logged_in.get(f"/api/v1/executions/{execution}").json()["status"] == "COMPLETED"
    assert merge(logged_in).status_code == 204


def test_merge_keeps_research_and_confirmation(logged_in, campaign):
    keep = add(logged_in, campaign["id"], "Hotel Example")
    drop = add(logged_in, campaign["id"], "Hotel Exampel")
    second = logged_in.post("/api/v1/campaigns", json={**campaign_body(campaign), "name": "B"})
    add(logged_in, second.json()["id"], "Hotel Exampel")
    run(logged_in, second.json()["id"])
    drain(ScoringLLM())
    assert logged_in.post(f"/api/v1/leads/{drop}/confirm-no-website").status_code == 200
    before = research(logged_in, drop)["score"]
    assert merge(logged_in).status_code == 204
    after = research(logged_in, keep)
    assert after["score"]["total"] == before["total"] and after["evidence"]
    with workspace_session(logged_in.workspace_id) as s:
        lead = s.get(Lead, keep)
        assert lead.no_website_confirmed_at and lead.qualification == before["status"]
        assert len(s.scalars(select(LeadScore)).all()) == 2


def campaign_body(campaign):
    keys = ("name", "city", "categories", "service_profile_id")
    return {k: campaign[k] for k in keys}


@pytest.mark.parametrize("first", ["", "facebook.com/hotelx"])
def test_own_website_replaces_a_lesser_one_and_ends_the_confirmation(logged_in, campaign, first):
    phone = "9437012345"
    lead_id = add(logged_in, campaign["id"], "Hotel X", website=first, phone=phone)
    run(logged_in, campaign["id"])
    drain(ScoringLLM())
    logged_in.post(f"/api/v1/leads/{lead_id}/confirm-no-website")
    add(logged_in, campaign["id"], "Hotel X", website="hotelx.in", phone=phone)
    lead = logged_in.get(f"/api/v1/leads/{lead_id}").json()
    assert (lead["website"], lead["website_kind"]) == ("https://hotelx.in", "own")
    with workspace_session(logged_in.workspace_id) as s:
        assert s.get(Lead, lead_id).no_website_confirmed_at is None


def test_waiting_between_attempts_does_not_use_up_research_time(ws_a):
    ids = make_run(ws_a, website="hotel-example.in", category="hotel")
    steps = [fetch("https://hotel-example.in/rooms"), FINISH]
    llm = FakeLLM({"AgentStep": steps, "RubricAnswers": [rubric]})
    now, crashed = [0.0], []

    def after_node(name):
        if name == "decide" and not crashed:
            crashed.append(name)
            raise RuntimeError("worker died")

    deps = Deps(llm=llm, fetcher=FixtureFetcher(SITES), clock=lambda: now[0], after_node=after_node)
    with pytest.raises(RuntimeError):
        run_lead(ids.job_id, ws_a, deps)
    now[0] = 86_400.0  # resumed the next day
    run_lead(ids.job_id, ws_a, deps)
    assert result(ids).pages == 2


@pytest.mark.parametrize(
    ("topic", "claim"),
    [
        ("other", "The hotel has no online booking"),
        ("online_booking", "It doesn\u2019t offer online booking"),
    ],
)
def test_an_absence_is_never_stored_as_confirmed(topic, claim):
    page = rules.PageView("https://a.in", "Call us to reserve your room", True, [])
    draft = rules.EvidenceDraft(
        kind="observation", topic=topic, claim=claim, page_url="https://a.in",
        excerpt="Call us to reserve your room",
    )  # fmt: skip
    with pytest.raises(rules.Rejected, match="use_absence"):
        rules.accept(draft, rules.ReportView("https://a.in", [page], set()))


PARAGRAPH = "<p>" + "A small family hotel by the sea with eight rooms. " * 6 + "</p>"


def test_forms_widgets_and_outside_links_are_visible_to_the_ai():
    html = f"""<html><head><script src="https://embed.tawk.to/x.js"></script></head><body>
    {PARAGRAPH}
    <form><input placeholder="Your email"><button>Send enquiry</button></form>
    <iframe src="https://docs.google.com/forms/d/e/1"></iframe>
    <a href="https://booking.example.com/h">Book now</a></body></html>"""
    text = read_page(html, "https://a.in").text
    for seen in ("Your email", "Send enquiry", "docs.google.com", "tawk.to", "Book now"):
        assert seen in text[:2000], seen


def test_a_cut_off_page_cannot_prove_something_is_missing():
    content = read_page("<body><p>" + "word " * 9000 + "</p></body>", "https://a.in")
    page = rules.PageView("https://a.in", content.text, True, [])
    draft = rules.EvidenceDraft(kind="absence", topic="customer_chat", claim="")
    found = rules.accept(draft, rules.ReportView("https://a.in", [page], set()))
    assert found.classification == "missing"


def test_each_campaign_shows_its_own_score(logged_in, campaign):
    lead_id = add(logged_in, campaign["id"], "Hotel Example")
    run(logged_in, campaign["id"])
    drain(ScoringLLM())
    other = logged_in.post("/api/v1/campaigns", json={**campaign_body(campaign), "name": "B"})
    add(logged_in, other.json()["id"], "Hotel Example")
    shown = logged_in.get(f"/api/v1/leads?campaign_id={other.json()['id']}").json()[0]
    assert (shown["score"], shown["qualification"]) == (None, "UNREVIEWED")
    first = logged_in.get(f"/api/v1/leads?campaign_id={campaign['id']}").json()[0]
    assert first["score"] is not None
    assert research(logged_in, lead_id)["score"]["campaign_name"] == campaign["name"]


@pytest.mark.parametrize(
    "site", ["maps.app.goo.gl/x", "goo.gl/x", "bit.ly/x", "fb.me/x", "x.business.site",
             "oyorooms.com/h/1", "agoda.com/h", "goibibo.com/h", "sulekha.com/h", "t.me/x"]
)  # fmt: skip
def test_directory_and_short_links_are_not_a_website(site):
    assert normalise_website(site).kind == "shared"


def test_merge_keeps_the_run_history(logged_in, campaign):
    add(logged_in, campaign["id"], "Hotel Example")
    run(logged_in, campaign["id"])
    drain(ScoringLLM())
    add(logged_in, campaign["id"], "Hotel Exampel")
    second = run(logged_in, campaign["id"])  # researches only the new one
    drain(ScoringLLM())
    assert merge(logged_in).status_code == 204
    found = logged_in.get(f"/api/v1/executions/{second}/history").json()
    assert "lead_scored" in [s["type"] for s in found[0]["steps"]]
