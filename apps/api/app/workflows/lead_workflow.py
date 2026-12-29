"""One lead's research, as a LangGraph thread that can be resumed after a crash.

Every node may run again, so every write is keyed to make a second run change nothing.
The graph state holds ids and small counters; documents stay in the database.
"""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Literal, TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.core.database import workspace_session
from app.integrations.llm import budget
from app.integrations.llm.base import LLM, LeadTokenLimit
from app.models import (
    Business,
    Campaign,
    Evidence,
    Execution,
    Job,
    Lead,
    LeadScore,
    LeadSource,
    Page,
    ResearchReport,
    ServiceProfile,
)
from app.modules.qualification import scoring
from app.modules.qualification.rubric import RUBRIC_VERSION, RubricAnswers
from app.modules.research import evidence as rules
from app.modules.research.fetcher import Fetcher, FetchError
from app.modules.research.page import Link, mask_contacts, read_page
from app.workers.events import emit
from app.workflows import prompts

MAX_STEPS = 10
MAX_PAGES = 6
MAX_SECONDS = 120
RESEARCH_TOKENS = 50_000  # leaves room to score inside the 60,000 a lead may use


class AgentStep(BaseModel):
    action: Literal["fetch_page", "record_evidence", "finish"]
    url: str | None = None
    items: list[rules.EvidenceDraft] = []


class LeadState(TypedDict, total=False):
    job_id: str
    workspace_id: str
    report_id: str
    website_status: str
    home_url: str | None
    step: int
    spent: float
    finished: bool
    notes: list[str]


class Stopped(Exception):
    """The run was paused or cancelled; the last finished step is already saved."""


@dataclass
class Deps:
    llm: LLM
    fetcher: Fetcher
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    after_node: Callable[[str], None] = lambda name: None
    should_stop: Callable[[], bool] = lambda: False


@dataclass
class _Case:
    job: Job
    execution: Execution
    campaign: Campaign
    service: ServiceProfile
    lead: Lead
    business: Business
    imported_from: str


def _case(session, job_id: str) -> _Case:
    job = session.get(Job, uuid.UUID(job_id))
    execution = session.get(Execution, job.execution_id)
    campaign = session.get(Campaign, execution.campaign_id)
    lead = session.get(Lead, job.lead_id)
    sources = session.scalars(select(LeadSource.source).where(LeadSource.lead_id == lead.id)).all()
    osm_only = bool(sources) and all(s.startswith("openstreetmap:") for s in sources)
    return _Case(
        job,
        execution,
        campaign,
        session.get(ServiceProfile, campaign.service_profile_id),
        lead,
        session.get(Business, lead.business_id),
        rules.IMPORTED_SOURCES[osm_only],
    )


def _ai(state: LeadState, deps: Deps, execution_id, max_tokens) -> budget.RunContext:
    return budget.RunContext(
        uuid.UUID(state["workspace_id"]),
        execution_id,
        uuid.UUID(state["job_id"]),
        deps.llm,
        sleep=deps.sleep,
        max_lead_tokens=max_tokens,
    )


def _pages(session, report_id) -> list[Page]:
    return list(
        session.scalars(
            select(Page).where(Page.report_id == report_id).order_by(Page.created_at, Page.id)
        )
    )


def _evidence(session, report_id) -> list[Evidence]:
    return list(
        session.scalars(
            select(Evidence)
            .where(Evidence.report_id == report_id, Evidence.superseded_by.is_(None))
            .order_by(Evidence.created_at, Evidence.dedupe_key)
        )
    )


def _view(state: LeadState, pages: list[Page], evidence: list[Evidence]) -> rules.ReportView:
    return rules.ReportView(
        state.get("home_url"),
        [
            rules.PageView(p.url, p.text, p.readable, [Link(**link) for link in p.links])
            for p in pages
        ],
        {e.id for e in evidence if e.classification == "confirmed"},
    )


def _save(session, workspace_id, report_id, lead_id, key: str, **values) -> None:
    session.execute(
        insert(Evidence)
        .values(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            report_id=report_id,
            lead_id=lead_id,
            dedupe_key=key,
            **values,
        )
        .on_conflict_do_nothing(index_elements=["report_id", "dedupe_key"])
    )


def _provided(topic: str, claim: str, excerpt: str | None = None, classification="confirmed"):
    return dict(
        kind="observation",
        topic=topic,
        classification=classification,
        claim=claim,
        source="provided by user",
        excerpt=excerpt,
        confidence=100 if classification == "confirmed" else 0,
    )


def _imported(case: _Case) -> dict[str, dict]:
    """The facts the user typed or imported, or OpenStreetMap listed, as evidence."""
    lead, business = case.lead, case.business
    items = {"city": _provided("other", f"Located in {business.city}", business.city)}
    if lead.category:
        items["category"] = _provided("offering", f"Category: {lead.category}", lead.category)
    if lead.size:
        items["size"] = _provided("business_size", f"Size: {lead.size}", lead.size)
    if lead.address:
        items["address"] = _provided("other", "An address is listed", mask_contacts(lead.address))
    if business.phone:
        items["phone"] = _provided("other", "A phone number is listed")
    if lead.email:
        items["email"] = _provided("other", "An email address is listed")
    if lead.no_website_confirmed_at:
        items["website"] = _provided("website_presence", "No website (confirmed by you)")
    elif lead.website_kind != "own":
        claim = (
            "Only a page on another site is listed"
            if lead.website_kind == "shared"
            else "No website is listed"
        )
        items["website"] = _provided("website_presence", claim, classification="missing")
    for key, values in items.items():
        # "No website (confirmed by you)" stays the user's own word.
        if not (key == "website" and lead.no_website_confirmed_at):
            values["source"] = case.imported_from
    return items


def _read_and_store(deps: Deps, workspace_id, report_id, site: str, url: str) -> Page:
    """Fetch a page and keep the text the AI will see (contacts masked)."""
    found = deps.fetcher.fetch(url, site=site)
    content = read_page(found.html, found.final_url)
    page = dict(
        url=found.final_url,
        title=mask_contacts(content.title),
        text=mask_contacts(content.text),
        readable=content.readable,
        reason=content.reason,
        links=[{"url": x.url, "label": mask_contacts(x.label)} for x in content.links],
    )
    _store_page(workspace_id, report_id, page)
    return Page(**page)


def _store_page(workspace_id, report_id, page: dict) -> None:
    with workspace_session(workspace_id) as s:
        s.execute(
            insert(Page)
            .values(id=uuid.uuid4(), workspace_id=workspace_id, report_id=report_id, **page)
            .on_conflict_do_nothing(index_elements=["report_id", "url"])
        )


# --- nodes -------------------------------------------------------------------


def start(state: LeadState, deps: Deps) -> LeadState:
    workspace_id = uuid.UUID(state["workspace_id"])
    with workspace_session(workspace_id) as s:
        case = _case(s, state["job_id"])
        s.execute(
            insert(ResearchReport)
            .values(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                execution_id=case.execution.id,
                lead_id=case.lead.id,
            )
            .on_conflict_do_nothing(index_elements=["execution_id", "lead_id"])
        )
        report = s.scalars(
            select(ResearchReport).where(
                ResearchReport.execution_id == case.execution.id,
                ResearchReport.lead_id == case.lead.id,
            )
        ).one()
        for key, values in _imported(case).items():
            _save(s, workspace_id, report.id, case.lead.id, f"import:{key}", **values)
        emit(s, workspace_id, case.execution.id, case.lead.id, "lead_started",
             key=f"{case.lead.id}:started", name=case.business.name)  # fmt: skip
        stored = _pages(s, report.id)
        report_id, lead_id = report.id, case.lead.id
        url, site = case.business.website, case.business.normalized_domain
        if case.lead.no_website_confirmed_at:
            status = "confirmed_none"
        elif case.lead.website_kind != "own":
            status = "none_listed"
        else:
            status = "read"

    home_url = None
    if status == "read":
        if stored:
            page = stored[0]
        else:
            try:
                page = _read_and_store(deps, workspace_id, report_id, site, url)
            except FetchError as e:
                page = Page(url=url, readable=False, reason=e.code)
                _store_page(
                    workspace_id, report_id,
                    dict(url=url, title="", text="", readable=False, reason=e.code, links=[]),
                )  # fmt: skip
        home_url = page.url
        if not page.readable:
            status = "unreadable"

    with workspace_session(workspace_id) as s:
        s.get(ResearchReport, report_id).website_status = status
        if status == "unreadable":
            reason = (page.reason or "").replace("_", " ")
            _save(
                s, workspace_id, report_id, lead_id, "website:unreadable",
                kind="observation", topic="other", classification="missing",
                claim=f"The website could not be read ({reason})", source="website",
                source_url=url, confidence=0,
            )  # fmt: skip
    return {
        "report_id": str(report_id),
        "website_status": status,
        "home_url": home_url,
        "step": 0,
        "finished": status != "read",
        "notes": [],
    }


def _next_step(state: LeadState, deps: Deps) -> AgentStep:
    """Ask the AI what to do. Asking again for the same step returns the saved answer."""
    workspace_id = uuid.UUID(state["workspace_id"])
    with workspace_session(workspace_id) as s:
        case = _case(s, state["job_id"])
        report_id = uuid.UUID(state["report_id"])
        pages = [p for p in _pages(s, report_id)]
        prompt = prompts.research_prompt(
            prompts.business_block(case.business, case.lead, case.campaign)
            + "\n\n"
            + prompts.service_block(case.service),
            pages,
            _evidence(s, report_id),
            state["notes"],
            MAX_STEPS - state["step"],
            max(min(case.campaign.max_pages, MAX_PAGES) - len(pages), 0),
        )
        execution_id = case.execution.id
    return budget.run_ai(
        _ai(state, deps, execution_id, RESEARCH_TOKENS),
        step_key=f"decide:{state['step']}",
        prompt_version=prompts.PROMPT_VERSION,
        system=prompts.RESEARCH_SYSTEM,
        prompt=prompt,
        schema=AgentStep,
    )


def decide(state: LeadState, deps: Deps) -> LeadState:
    if state["spent"] > MAX_SECONDS:
        return {"finished": True}
    try:
        _next_step(state, deps)
    except LeadTokenLimit:
        return {"finished": True}
    return {}


def act(state: LeadState, deps: Deps) -> LeadState:
    step = _next_step(state, deps)
    workspace_id = uuid.UUID(state["workspace_id"])
    report_id = uuid.UUID(state["report_id"])
    notes = list(state["notes"])
    with workspace_session(workspace_id) as s:
        case = _case(s, state["job_id"])
        lead_id, execution_id = case.lead.id, case.execution.id
        site = case.business.normalized_domain
        max_pages = min(case.campaign.max_pages, MAX_PAGES)

    if step.action == "fetch_page":
        url = (step.url or "").strip()
        with workspace_session(workspace_id) as s:
            read = [p.url.rstrip("/") for p in _pages(s, report_id)]
        if url.rstrip("/") in read:
            notes.append(f"already read: {url[:200]}")
        elif len(read) >= max_pages:
            notes.append("page limit reached: record evidence or finish")
        else:
            try:
                page = _read_and_store(deps, workspace_id, report_id, site, url)
                if not page.readable:
                    notes.append(f"could not read {url[:200]}: {page.reason}")
                with workspace_session(workspace_id) as s:
                    emit(
                        s,
                        workspace_id,
                        execution_id,
                        lead_id,
                        "page_read",
                        key=f"{lead_id}:page:{state['step']}",
                        url=page.url,
                    )
            except FetchError as e:
                notes.append(f"could not read {url[:200]}: {e.code}")

    elif step.action == "record_evidence":
        with workspace_session(workspace_id) as s:
            view = _view(state, _pages(s, report_id), _evidence(s, report_id))
            for index, draft in enumerate(step.items[:20]):
                try:
                    accepted = rules.accept(draft, view)
                except rules.Rejected as e:
                    notes.append(f"rejected ({e}): {draft.claim[:80]}")
                    emit(s, workspace_id, execution_id, lead_id, "evidence_rejected",
                         key=f"{lead_id}:rejected:{state['step']}:{index}",
                         reason=str(e), claim=draft.claim[:200])  # fmt: skip
                    continue
                _save_accepted(s, workspace_id, report_id, lead_id, accepted)

    return {"step": state["step"] + 1, "finished": step.action == "finish", "notes": notes}


def _save_accepted(session, workspace_id, report_id, lead_id, item: rules.Evidence) -> None:
    values = dict(
        kind=item.kind,
        topic=item.topic,
        classification=item.classification,
        claim=mask_contacts(item.claim),
        source=item.source,
        source_url=item.source_url,
        excerpt=item.excerpt,
        confidence=item.confidence,
        pages_read=item.pages_read,
        based_on=[str(i) for i in item.based_on],
    )
    _save(session, workspace_id, report_id, lead_id, item.dedupe_key, **values)


def _recheck_absences(session, state: LeadState, report_id) -> None:
    """Judge each absence against every page finally read, not only those read at the time."""
    rows = _evidence(session, report_id)
    view = _view(state, _pages(session, report_id), rows)
    for row in rows:
        if row.kind == "absence":
            fresh = rules.accept(
                rules.EvidenceDraft(kind="absence", topic=row.topic, claim=row.claim), view
            )
            row.classification, row.claim = fresh.classification, fresh.claim
            row.confidence, row.pages_read = fresh.confidence, fresh.pages_read


def _judge(state: LeadState, deps: Deps) -> RubricAnswers:
    workspace_id = uuid.UUID(state["workspace_id"])
    with workspace_session(workspace_id) as s:
        case = _case(s, state["job_id"])
        prompt = prompts.qualify_prompt(
            prompts.business_block(case.business, case.lead, case.campaign)
            + "\n\n"
            + prompts.service_block(case.service),
            state["website_status"],
            _evidence(s, uuid.UUID(state["report_id"])),
        )
        execution_id = case.execution.id
    return budget.run_ai(
        # Scoring is the point of the research, so the per-lead token share does not block it.
        _ai(state, deps, execution_id, 10**9),
        step_key="qualify",
        prompt_version=f"{prompts.PROMPT_VERSION}/{RUBRIC_VERSION}",
        system=prompts.QUALIFY_SYSTEM,
        prompt=prompt,
        schema=RubricAnswers,
    )


def qualify(state: LeadState, deps: Deps) -> LeadState:
    with workspace_session(uuid.UUID(state["workspace_id"])) as s:
        _recheck_absences(s, state, uuid.UUID(state["report_id"]))
    _judge(state, deps)
    return {}


def _items(rows: list[Evidence]) -> list[scoring.Item]:
    return [scoring.Item(e.id, e.kind, e.topic, e.classification, e.source) for e in rows]


def _add_score(session, workspace_id, result: scoring.ScoreResult, **keys) -> None:
    session.execute(
        insert(LeadScore)
        .values(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            fit=result.fit,
            opportunity=result.opportunity,
            relevance=result.relevance,
            confidence=result.confidence,
            total=result.total,
            status=result.status,
            website_status=result.snapshot["website_status"],
            rubric_version=RUBRIC_VERSION,
            snapshot=result.snapshot,
            **keys,
        )
        .on_conflict_do_nothing(index_elements=["execution_id", "lead_id", "revision"])
    )


def score(state: LeadState, deps: Deps) -> LeadState:
    answers = _judge(state, deps)
    workspace_id = uuid.UUID(state["workspace_id"])
    report_id = uuid.UUID(state["report_id"])
    with workspace_session(workspace_id) as s:
        case = _case(s, state["job_id"])
        rows = _evidence(s, report_id)
        known = {e.id for e in rows}
        for _, answer in answers:  # an id the AI made up supports nothing
            answer.evidence_ids = [i for i in answer.evidence_ids if i in known]
        coverage = [c.strip().casefold() for c in case.service.coverage]
        city = case.business.city.strip().casefold()
        result = scoring.score(
            answers,
            _items(rows),
            state["website_status"],
            scoring.DEFAULT_WEIGHTS,
            case.campaign.min_score,
            location_covered=city in coverage if coverage
            else city == case.campaign.city.strip().casefold(),
        )  # fmt: skip
        _add_score(
            s, workspace_id, result,
            lead_id=case.lead.id, execution_id=case.execution.id,
            report_id=report_id, campaign_id=case.campaign.id, revision=1,
        )  # fmt: skip
        case.lead.qualification = result.status
        emit(s, workspace_id, case.execution.id, case.lead.id, "lead_scored",
             key=f"{case.lead.id}:scored", name=case.business.name,
             total=str(result.total), status=result.status)  # fmt: skip
    return {}


# --- graph -------------------------------------------------------------------


def _node(fn):
    def node(state: LeadState, runtime: Runtime[Deps]):
        if runtime.context.should_stop():
            raise Stopped()
        began = runtime.context.clock()
        update = fn(state, runtime.context)
        if fn in (start, decide, act):
            # Only time inside a node counts, so a pause or a crash uses none of the allowance.
            update["spent"] = state.get("spent", 0.0) + runtime.context.clock() - began
        runtime.context.after_node(fn.__name__)
        return update

    return node


def build_graph(checkpointer):
    graph = StateGraph(LeadState, context_schema=Deps)
    for fn in (start, decide, act, qualify, score):
        graph.add_node(fn.__name__, _node(fn))
    graph.add_edge(START, "start")
    graph.add_conditional_edges(
        "start", lambda s: "qualify" if s["finished"] else "decide", ["qualify", "decide"]
    )
    graph.add_conditional_edges(
        "decide", lambda s: "qualify" if s.get("finished") else "act", ["qualify", "act"]
    )
    graph.add_conditional_edges(
        "act",
        lambda s: "qualify" if s["finished"] or s["step"] >= MAX_STEPS else "decide",
        ["qualify", "decide"],
    )
    graph.add_edge("qualify", "score")
    graph.add_edge("score", END)
    return graph.compile(checkpointer=checkpointer)


@lru_cache
def default_checkpointer() -> PostgresSaver:
    """Checkpoints live in their own schema, which only the worker role can read."""
    pool = ConnectionPool(
        get_settings().worker_database_url.replace("+psycopg", ""),
        min_size=1,
        max_size=4,
        open=True,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": "-c search_path=checkpoints",
        },
    )
    saver = PostgresSaver(pool)
    saver.setup()
    return saver


def run_lead(job_id: uuid.UUID, workspace_id: uuid.UUID, deps: Deps) -> None:
    """Run a lead's research, or carry on from where a stopped worker left it."""
    graph = build_graph(default_checkpointer())
    config = {"configurable": {"thread_id": str(job_id)}, "recursion_limit": 50}
    with workspace_session(workspace_id) as s:
        execution_id = s.get(Job, job_id).execution_id
    budget.release_abandoned(budget.RunContext(workspace_id, execution_id, job_id, deps.llm))

    saved = graph.get_state(config)
    if saved.values and not saved.next:
        return  # already finished
    first = None if saved.next else {"job_id": str(job_id), "workspace_id": str(workspace_id)}
    graph.invoke(first, config, context=deps, durability="sync")


def confirm_no_website(
    lead_id: uuid.UUID, user_id: uuid.UUID | None, workspace_id: uuid.UUID
) -> scoring.ScoreResult | None:
    """The user says there really is no website: rescore from the saved answers, with no AI.

    Returns None if it was already confirmed or the lead has not been scored yet.
    """
    result = None
    with workspace_session(workspace_id) as s:
        lead = s.get(Lead, lead_id, with_for_update=True)
        if lead.website_kind == "own":
            raise ValueError("A website is listed for this business")
        if lead.no_website_confirmed_at:
            return None
        lead.no_website_confirmed_by = user_id
        lead.no_website_confirmed_at = datetime.now(UTC)

        latest = {}
        for row in s.scalars(
            select(LeadScore)
            .where(LeadScore.lead_id == lead_id)
            .order_by(LeadScore.created_at, LeadScore.revision)
        ):
            latest[row.campaign_id] = row

        for old in latest.values():
            _save(
                s, workspace_id, old.report_id, lead_id, "confirmed:website",
                **_provided("website_presence", "No website (confirmed by you)"),
            )  # fmt: skip
            new = s.scalars(
                select(Evidence).where(
                    Evidence.report_id == old.report_id,
                    Evidence.dedupe_key == "confirmed:website",
                )
            ).one()
            replaced = set()
            for item in _evidence(s, old.report_id):
                if item.topic == "website_presence" and item.id != new.id:
                    item.superseded_by = new.id
                    replaced.add(item.id)
            s.flush()

            answers = RubricAnswers.model_validate(old.snapshot["answers"])
            rows = _evidence(s, old.report_id)
            for _, answer in answers:
                answer.evidence_ids = [new.id if i in replaced else i for i in answer.evidence_ids]
            result = scoring.score(
                answers,
                _items(rows),
                "confirmed_none",
                {k: scoring.Decimal(v) for k, v in old.snapshot["weights"].items()},
                old.snapshot["min_score"],
                location_covered=old.snapshot["location_covered"],
            )
            s.get(ResearchReport, old.report_id).website_status = "confirmed_none"
            _add_score(
                s, workspace_id, result,
                lead_id=lead_id, execution_id=old.execution_id,
                report_id=old.report_id, campaign_id=old.campaign_id,
                revision=old.revision + 1,
            )  # fmt: skip
            lead.qualification = result.status
    return result
