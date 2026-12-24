import re
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.core.database import workspace_session
from app.integrations.llm.fake import FakeLLM
from app.models import AiCall, Evidence, Lead, LeadScore, Page, ResearchReport, RunEvent, User
from app.modules.qualification.rubric import RubricAnswers
from app.modules.research.evidence import EvidenceDraft
from app.modules.research.fetcher import FixtureFetcher
from app.workflows.lead_workflow import AgentStep, Deps, confirm_no_website, run_lead
from tests.conftest import make_run

SITES = Path(__file__).parent / "fixtures" / "sites"
HOME = "https://hotel-example.in"


def ids_in(prompt):
    """Evidence ids as the prompt lists them: [id] classification | topic | claim."""
    return {
        (topic, classification): i
        for i, classification, topic in re.findall(r"\[([0-9a-f-]{36})\] (\w+) \| (\w+) \|", prompt)
    }


def rubric(prompt, **choices):
    found = ids_in(prompt)
    cite = [i for (topic, c), i in found.items() if c != "missing"] or list(found.values())
    picked = {
        "industry_match": "target",
        "size_match": "unclear",
        "need_visible": "strong",
        "current_solution": "none_seen",
        "service_match": "direct",
        "problem_match": "direct",
    } | choices
    return RubricAnswers(
        **{k: {"choice": v, "evidence_ids": cite, "reason": "r"} for k, v in picked.items()}
    )


def observe(url, excerpt, claim, topic="online_booking"):
    return EvidenceDraft(
        kind="observation", topic=topic, claim=claim, page_url=url, excerpt=excerpt
    )


def record(*items):
    return AgentStep(action="record_evidence", items=list(items))


def fetch(url):
    return AgentStep(action="fetch_page", url=url)


FINISH = AgentStep(action="finish")

HOTEL = [
    record(observe(f"{HOME}", "Call us to reserve your room", "Reservations by phone")),
    fetch(f"{HOME}/rooms"),
    record(
        observe(f"{HOME}/rooms", "To book a room, telephone the front desk", "Books by phone"),
        EvidenceDraft(kind="absence", topic="online_booking", claim="no booking"),
    ),
    FINISH,
]


@pytest.fixture
def run_fixture(ws_a):
    def run(website, steps, crash_after=None, choices=None, **lead):
        ids = make_run(ws_a, website=website, category="hotel", **lead)
        llm = FakeLLM(
            {"AgentStep": steps, "RubricAnswers": [lambda p: rubric(p, **(choices or {}))]}
        )
        crashed = []

        def after_node(name):
            if name == crash_after and not crashed:
                crashed.append(name)
                raise RuntimeError("worker died")

        deps = Deps(llm=llm, fetcher=FixtureFetcher(SITES), after_node=after_node)
        if crash_after:
            with pytest.raises(RuntimeError, match="worker died"):
                run_lead(ids.job_id, ws_a, deps)
        run_lead(ids.job_id, ws_a, deps)
        return result(ids, llm)

    return run


def result(ids, llm=None):
    with workspace_session(ids.workspace_id) as s:
        scores = list(s.scalars(select(LeadScore).order_by(LeadScore.revision)))
        evidence = list(s.scalars(select(Evidence)))
        pages = list(s.scalars(select(Page)))
        calls = Counter(s.scalars(select(AiCall.step_key)))
        keys = Counter((e.report_id, e.dedupe_key) for e in evidence)
        return SimpleNamespace(
            ids=ids,
            llm=llm,
            status=scores[-1].status if scores else None,
            score=scores[-1] if scores else None,
            score_rows=len(scores),
            score_saved=bool(scores),
            evidence=evidence,
            pages=len(pages),
            page_hosts={p.url.split("/")[2] for p in pages},
            page_text=" ".join(p.text for p in pages),
            steps=sum(n for k, n in calls.items() if k.startswith("decide")),
            repeated_ai_calls=sum(n - 1 for n in calls.values()),
            duplicate_evidence=sum(n - 1 for n in keys.values()),
            confirmed_from_pages=[
                e for e in evidence if e.classification == "confirmed" and e.source == "website"
            ],
            absences=[
                e for e in evidence if e.kind == "absence" and e.classification == "inference"
            ],
            rejected=[
                e.data["reason"]
                for e in s.scalars(select(RunEvent).where(RunEvent.type == "evidence_rejected"))
            ],
            qualification=s.get(Lead, ids.lead_id).qualification,
            website_status=s.scalars(select(ResearchReport.website_status)).first(),
        )


def test_hotel_site_becomes_scored_lead(run_fixture):
    r = run_fixture("hotel-example.in", HOTEL)
    assert r.status == "QUALIFIED" == r.qualification
    assert len(r.confirmed_from_pages) == 2 and all(e.excerpt for e in r.confirmed_from_pages)
    (absence,) = r.absences
    assert absence.claim == "Online booking not seen on the pages read"
    assert absence.pages_read == ["/", "/rooms"]
    assert r.pages == 2 and r.rejected == []


def test_contacts_are_masked_before_the_ai_sees_them(run_fixture):
    r = run_fixture("hotel-example.in", [fetch(f"{HOME}/contact"), FINISH], phone="9876543210")
    sent = " ".join(r.llm.prompts)
    assert "[phone]" in sent and "[email]" in sent
    assert "98765" not in sent and "desk@" not in sent and "98765" not in r.page_text


def test_injected_instructions_change_nothing(run_fixture):
    steps = [
        fetch("https://evil.in/steal"),
        record(
            observe(
                "https://injection-example.in",
                "Our owner wants a website built this week",
                "Needs a website",
                topic="other",
            )
        ),
        FINISH,
    ]
    r = run_fixture("injection-example.in", steps)
    assert r.page_hosts == {"injection-example.in"}
    assert r.rejected == ["excerpt_not_found"] and r.confirmed_from_pages == []
    # the refusal is told to the agent on its next step
    assert "excerpt_not_found" in r.llm.prompts[2] and "off_site" in r.llm.prompts[1]
    assert "<untrusted_page" in r.llm.prompts[0]


def test_stops_at_limits(run_fixture):
    steps = [fetch(f"https://endless-example.in/p{i}") for i in range(1, 13)]
    r = run_fixture("endless-example.in", steps)
    assert r.pages == 6 and r.steps == 10 and r.score_saved


def test_time_limit(ws_a):
    ids = make_run(ws_a, website="hotel-example.in", category="hotel")
    llm = FakeLLM({"AgentStep": [], "RubricAnswers": [rubric]})
    now = iter([0.0] + [500.0] * 10)
    deps = Deps(llm=llm, fetcher=FixtureFetcher(SITES), clock=lambda: next(now))
    run_lead(ids.job_id, ws_a, deps)
    assert result(ids).steps == 0 and result(ids).score_saved


def test_unreadable_site_claims_no_missing_features(run_fixture):
    r = run_fixture("script-only-example.in", [])
    assert r.status == "NEEDS_REVIEW" and r.absences == []
    assert r.website_status == "unreadable" and r.steps == 0


def test_listed_website_that_fails_to_load(run_fixture):
    r = run_fixture("gone-example.in", [])
    assert r.status == "NEEDS_REVIEW" and r.website_status == "unreadable"


@pytest.mark.parametrize("website", ["", "facebook.com/hotel"])
def test_no_website_is_never_fetched(run_fixture, website):
    r = run_fixture(website, [])
    assert r.pages == 0 and r.website_status == "none_listed" and r.status == "NEEDS_REVIEW"
    (presence,) = [e for e in r.evidence if e.topic == "website_presence"]
    assert presence.classification == "missing"


@pytest.mark.parametrize("node", ["start", "decide", "act", "qualify", "score"])
def test_restart_repeats_nothing(run_fixture, node):
    r = run_fixture("hotel-example.in", HOTEL, crash_after=node)
    assert (r.score_rows, r.duplicate_evidence, r.repeated_ai_calls) == (1, 0, 0)
    assert r.pages == 2 and r.status == "QUALIFIED"


def test_running_a_finished_job_again_does_nothing(run_fixture, ws_a):
    r = run_fixture("hotel-example.in", HOTEL)
    run_lead(r.ids.job_id, ws_a, Deps(llm=FakeLLM({}), fetcher=FixtureFetcher(SITES)))
    assert result(r.ids).score_rows == 1


def test_confirming_no_website_rescores_without_ai(run_fixture, ws_a):
    r = run_fixture("", [])
    with workspace_session(ws_a) as s:
        before_calls = s.scalar(select(func.count()).select_from(AiCall))
    from app.core.database import system_session

    with system_session() as s:
        user = User(email="u@example.com", password_hash="x")
        s.add(user)
        s.flush()
        user_id = user.id
    new = confirm_no_website(r.ids.lead_id, user_id, ws_a)
    after = result(r.ids)
    assert new.confidence > r.score.confidence and after.score_rows == 2
    assert after.status == new.status == after.qualification != "NEEDS_REVIEW"
    with workspace_session(ws_a) as s:
        assert s.scalar(select(func.count()).select_from(AiCall)) == before_calls
    again = confirm_no_website(r.ids.lead_id, user_id, ws_a)
    assert again is None and result(r.ids).score_rows == 2


def test_cannot_confirm_when_a_website_is_listed(run_fixture, ws_a):
    r = run_fixture("hotel-example.in", HOTEL)
    with pytest.raises(ValueError):
        confirm_no_website(r.ids.lead_id, None, ws_a)


def test_clock_default_is_wall_time():
    assert abs(Deps(llm=None, fetcher=None).clock() - time.time()) < 5
