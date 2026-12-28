"""Milestone 4a: opportunity, drafts that cite evidence, approval and a simulated send."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.v1.drafts import get_llm
from app.core.database import workspace_session
from app.integrations.llm.base import LLMResponse, QuotaExhausted
from app.integrations.llm.demo import DemoLLM
from app.models import Activity, Campaign, Draft, Evidence, Execution, Lead
from app.modules.leads.importer import merge_leads
from app.modules.outreach.draft import DraftText
from tests.conftest import ORIGIN, register
from tests.test_worker import drain, queued


class Writes(DemoLLM):
    """A draft writer that can be told what to cite, or to fail."""

    def __init__(self, cite=None, error=None, body="Hello"):
        self.cite, self.error, self.body, self.prompts = cite, error, body, []

    def generate(self, *, system, prompt, schema, max_output_tokens):
        if schema is not DraftText:
            return super().generate(
                system=system, prompt=prompt, schema=schema, max_output_tokens=max_output_tokens
            )
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        real = super().generate(
            system=system, prompt=prompt, schema=schema, max_output_tokens=max_output_tokens
        )
        ids = self.cite if self.cite is not None else real.value.evidence_ids
        value = DraftText(subject="Online booking", body=self.body, evidence_ids=ids)
        return LLMResponse(value, 10, 10, "fake")


def use(client, llm):
    client.app.dependency_overrides[get_llm] = lambda: llm
    return llm


def researched(client, leads=1, **kw):
    sites = ["hotel-example.in", "endless-example.in"][:leads]
    ids = queued(client.workspace_id, leads=leads, websites=sites, **kw)
    drain(DemoLLM())
    use(client, Writes())
    return ids, f"/api/v1/leads/{ids.lead_id}"


def make(client, url, channel="email"):
    return client.post(f"{url}/drafts", json={"channel": channel})


def post(client, draft, action):
    return client.post(f"/api/v1/drafts/{draft['id']}/{action}")


def edit(client, draft, **change):
    body = {k: draft[k] for k in ("subject", "body", "recipient")} | change
    return client.put(f"/api/v1/drafts/{draft['id']}", json=body)


def saved(client, model):
    with workspace_session(client.workspace_id) as s:
        return s.scalars(select(model)).all()


def test_a_draft_cites_evidence_and_takes_the_imported_recipient(logged_in):
    _, url = researched(logged_in, email="owner@hotel-example.in")
    draft = make(logged_in, url).json()
    assert draft["recipient"] == "owner@hotel-example.in" and draft["version"] == 1
    known = {str(e.id) for e in saved(logged_in, Evidence) if e.classification != "missing"}
    assert draft["evidence_ids"] and set(draft["evidence_ids"]) <= known
    found = logged_in.get(f"{url}/drafts").json()["opportunity"]
    assert found["service"] == "Booking websites" and found["observed"]


def test_website_text_reaches_the_writer_only_as_untrusted_data(logged_in):
    _, url = researched(logged_in)
    llm = use(logged_in, Writes())
    make(logged_in, url)
    inside = llm.prompts[0].split("<untrusted_page", 1)[1].split("</untrusted_page>")[0]
    assert "telephone" in inside or "Call us" in inside


@pytest.mark.parametrize(
    "llm", [Writes(cite=[uuid.uuid4()]), Writes(cite=[]), Writes(body="x" * 501)]
)
def test_a_bad_draft_is_not_saved(logged_in, llm):
    _, url = researched(logged_in)
    use(logged_in, llm)
    assert make(logged_in, url, "message").status_code == 502
    assert saved(logged_in, Draft) == []
    use(logged_in, Writes())
    assert make(logged_in, url, "message").status_code == 201


def test_quota_and_budget_stops_say_why_and_save_nothing(logged_in):
    ids, url = researched(logged_in)
    use(logged_in, Writes(error=QuotaExhausted()))
    answer = make(logged_in, url)
    assert answer.status_code == 409 and "quota" in answer.json()["detail"]
    use(logged_in, Writes())
    with workspace_session(logged_in.workspace_id) as s:
        run = s.get(Execution, ids.execution_id)
        run.budget_usd = run.spent_usd
        s.get(Campaign, ids.campaign_id).budget_usd = 0
    answer = make(logged_in, url)
    assert answer.status_code == 409 and "budget" in answer.json()["detail"]
    assert saved(logged_in, Draft) == []


def test_an_unresearched_lead_cannot_be_drafted(logged_in):
    ids = queued(logged_in.workspace_id)
    use(logged_in, Writes())
    assert make(logged_in, f"/api/v1/leads/{ids.lead_id}").status_code == 409


def test_no_recipient_means_no_approval(logged_in):
    _, url = researched(logged_in)
    draft = make(logged_in, url).json()
    assert draft["recipient"] is None and post(logged_in, draft, "approve").status_code == 409


def test_send_needs_approval_and_happens_once(logged_in):
    _, url = researched(logged_in, email="owner@hotel-example.in")
    draft = make(logged_in, url).json()
    assert post(logged_in, draft, "send").status_code == 409
    assert post(logged_in, draft, "approve").status_code == 200
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(lambda _: post(logged_in, draft, "send").status_code, range(2)))
    assert codes == [200, 409] and len(saved(logged_in, Activity)) == 1
    with pytest.raises(IntegrityError), workspace_session(logged_in.workspace_id) as s:
        first = s.scalars(select(Activity)).one()
        s.add(
            Activity(
                workspace_id=first.workspace_id,
                lead_id=first.lead_id,
                kind=first.kind,
                approval_id=first.approval_id,
            )
        )


def test_an_edit_cancels_approval(logged_in):
    _, url = researched(logged_in, email="owner@hotel-example.in")
    draft = make(logged_in, url).json()
    post(logged_in, draft, "approve")
    newer = edit(logged_in, draft, body="Changed").json()
    assert (newer["version"], newer["approved"]) == (2, False)
    assert post(logged_in, draft, "send").status_code == 409
    assert post(logged_in, newer, "send").status_code == 409
    assert edit(logged_in, draft, body="Old").status_code == 409
    assert edit(logged_in, newer, recipient="not an address").status_code == 422


def test_changed_research_cancels_approval(logged_in):
    _, url = researched(logged_in, email="owner@hotel-example.in")
    draft = make(logged_in, url).json()
    post(logged_in, draft, "approve")
    with workspace_session(logged_in.workspace_id) as s:
        row = s.get(Evidence, uuid.UUID(draft["evidence_ids"][0]))
        row.superseded_by = uuid.uuid4()
    assert post(logged_in, draft, "send").status_code == 409
    assert saved(logged_in, Activity) == []


def test_merging_keeps_drafts_and_cancels_their_approval(logged_in):
    ids, url = researched(logged_in, leads=2, email="owner@hotel-example.in")
    other = f"/api/v1/leads/{ids.lead_ids[1]}"
    make(logged_in, url)
    post(logged_in, make(logged_in, other).json(), "approve")
    with workspace_session(logged_in.workspace_id) as s:
        merge_leads(s, s.get(Lead, ids.lead_id), s.get(Lead, ids.lead_ids[1]))
    rows = saved(logged_in, Draft)
    assert {d.lead_id for d in rows} == {ids.lead_id}
    assert sorted(d.version for d in rows) == [1, 2]
    latest = logged_in.get(f"{url}/drafts").json()["drafts"][0]
    assert latest["version"] == 2 and not latest["approved"]


def test_another_workspace_gets_nothing(logged_in):
    _, url = researched(logged_in)
    draft = make(logged_in, url).json()
    with TestClient(logged_in.app, headers={"Origin": ORIGIN}) as other:
        register(other, email="other@example.com")
        assert other.get(f"{url}/drafts").status_code == 404
        assert make(other, url).status_code == 404
        assert post(other, draft, "send").status_code == 404
        assert edit(other, draft).status_code == 404
        assert other.get("/api/v1/drafts").json() == []


def approved(client, url):
    draft = make(client, url).json()
    assert post(client, draft, "approve").status_code == 200
    return draft


@pytest.mark.parametrize("merged_away", [0, 1])
def test_a_merge_cancels_approval_even_without_a_clash(logged_in, merged_away):
    ids, _ = researched(logged_in, leads=2, email="owner@hotel-example.in")
    draft = approved(logged_in, f"/api/v1/leads/{ids.lead_ids[1]}")
    keep, drop = ids.lead_ids[merged_away], ids.lead_ids[1 - merged_away]
    with workspace_session(logged_in.workspace_id) as s:
        merge_leads(s, s.get(Lead, keep), s.get(Lead, drop))
    assert post(logged_in, draft, "send").status_code == 409


def test_a_rescore_cancels_approval(logged_in):
    ids = queued(logged_in.workspace_id, email="owner@hotel-example.in")
    drain(DemoLLM())
    use(logged_in, Writes())
    url = f"/api/v1/leads/{ids.lead_id}"
    draft = approved(logged_in, url)
    assert logged_in.post(f"{url}/confirm-no-website").status_code == 200
    assert post(logged_in, draft, "send").status_code == 409


def test_a_raised_campaign_budget_applies_to_drafts(logged_in):
    ids, url = researched(logged_in)
    with workspace_session(logged_in.workspace_id) as s:
        run = s.get(Execution, ids.execution_id)
        run.budget_usd = run.spent_usd
    assert make(logged_in, url).status_code == 201


@pytest.mark.parametrize(
    "body", ["See http://evil.example", "Visit www.evil.example", "Call +91 98765 43210 today"]
)
def test_the_ai_cannot_put_links_or_contacts_in_a_draft(logged_in, body):
    _, url = researched(logged_in)
    use(logged_in, Writes(body=body))
    assert make(logged_in, url).status_code == 502


def test_a_sent_draft_stays_sent_after_a_merge(logged_in):
    ids, url = researched(logged_in, leads=2, email="owner@hotel-example.in")
    make(logged_in, url)
    assert post(
        logged_in, approved(logged_in, f"/api/v1/leads/{ids.lead_ids[1]}"), "send"
    ).is_success
    with workspace_session(logged_in.workspace_id) as s:
        merge_leads(s, s.get(Lead, ids.lead_id), s.get(Lead, ids.lead_ids[1]))
    latest = logged_in.get(f"{url}/drafts").json()["drafts"][0]
    assert latest["sent"] and not latest["approved"]


def test_imported_facts_are_not_called_observed_on_the_website(logged_in):
    _, url = researched(logged_in, email="owner@hotel-example.in")
    observed = logged_in.get(f"{url}/drafts").json()["opportunity"]["observed"]
    typed = {str(e.id) for e in saved(logged_in, Evidence) if e.source == "provided by user"}
    assert observed and not set(observed) & typed


def test_edits_keep_the_message_limits(logged_in):
    _, url = researched(logged_in)
    draft = make(logged_in, url, "message").json()
    assert edit(logged_in, draft, body="x" * 501).status_code == 422
    assert edit(logged_in, draft, body="   ").status_code == 422


@pytest.mark.parametrize(
    "junk",
    [
        "Best regards\n\nEvidence used: [03c16625-b58a-43e1-90db-2ae28276e225]",
        'Best regards"}Subject: Simple website',
        "Best regards {",
    ],
)
def test_an_answer_with_machine_leftovers_is_rejected(junk):
    with pytest.raises(ValueError):
        DraftText(body=f"Hi there,\n\n{junk}", evidence_ids=[])


def test_ordinary_writing_is_accepted():
    DraftText(body='Hi,\n\nI saw your "specials" page (nice work).', evidence_ids=[])
