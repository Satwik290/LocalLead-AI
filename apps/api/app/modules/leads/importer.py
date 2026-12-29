"""CSV reading and the one path by which a business becomes a lead."""

import csv
import io
import uuid
from dataclasses import asdict, dataclass

from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    Activity,
    Approval,
    Business,
    Campaign,
    CampaignLead,
    Draft,
    DuplicateFlag,
    Evidence,
    Job,
    Lead,
    LeadScore,
    LeadSource,
    Note,
    ResearchReport,
    RunEvent,
    Workspace,
)
from app.modules.leads.dedupe import Identity, match
from app.modules.leads.normalise import normalise_name, normalise_phone, normalise_website
from app.modules.leads.stages import later

MAX_ROWS = 500
FIELDS = ("name", "city", "website", "phone", "email", "category", "address", "size")
MAX_LENGTH = {"name": 200, "city": 100, "website": 500, "phone": 40, "email": 254,
              "category": 100, "address": 500, "size": 100}  # fmt: skip
SYNONYMS = {
    "name": {"name", "business name", "business", "company", "company name"},
    "city": {"city", "town"},
    "website": {"website", "url", "web", "website url", "site"},
    "phone": {"phone", "mobile", "phone number", "contact number", "telephone"},
    "email": {"email", "e-mail", "email address", "mail"},
    "category": {"category", "industry", "type"},
    "address": {"address"},
    "size": {"size", "business size"},
}


@dataclass
class LeadRow:
    name: str = ""
    city: str = ""
    website: str = ""
    phone: str = ""
    email: str = ""
    category: str = ""
    address: str = ""
    size: str = ""


@dataclass(frozen=True)
class AddResult:
    lead_id: uuid.UUID
    outcome: str  # created | merged | flagged


class BadFile(ValueError):
    pass


def read_csv(raw: bytes) -> tuple[list[str], list[dict[str, str]]]:
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("cp1252", errors="replace")  # "CSV" as older Excel saves it
    header = content.split("\n", 1)[0]
    delimiter = max(",;\t", key=header.count)
    try:
        reader = csv.DictReader(io.StringIO(content, newline=""), delimiter=delimiter)
        columns = [c for c in (reader.fieldnames or []) if c is not None]
        rows = []
        for record in reader:
            rows.append({k: (v or "").strip() for k, v in record.items() if k is not None})
            if len(rows) > MAX_ROWS:
                raise BadFile(f"Maximum {MAX_ROWS} rows")
    except csv.Error:
        raise BadFile("This does not look like a CSV file") from None
    return columns, rows


def suggest_mapping(columns: list[str]) -> dict[str, str]:
    mapping = {}
    for field, names in SYNONYMS.items():
        found = next((c for c in columns if c.strip().casefold() in names), None)
        if found is not None:
            mapping[field] = found
    return mapping


def check_row(row: LeadRow, country: str) -> tuple[str, str] | None:
    """The first problem with a row, as (field, message)."""
    for field in ("name", "city"):
        if not getattr(row, field).strip():
            return field, f"{field.title()} is required"
    for field, limit in MAX_LENGTH.items():
        if len(getattr(row, field)) > limit:
            return field, f"{field.title()} is longer than {limit} characters"
    if row.phone and normalise_phone(row.phone, country) is None:
        return "phone", "Phone number is not valid (a spreadsheet may have changed it)"
    if row.email and "@" not in row.email:
        return "email", "Email address is not valid"
    return None


def _fill(target, **values) -> None:
    for field, value in values.items():
        if value and not getattr(target, field):
            setattr(target, field, value)


def _adopt_website(business: Business, lead: Lead, url, domain, kind: str) -> None:
    """A business's own site beats a directory page, and either beats nothing."""
    if kind == "own" and lead.website_kind != "own":
        business.website, business.normalized_domain, lead.website_kind = url, domain, kind
        lead.no_website_confirmed_at = lead.no_website_confirmed_by = None
    elif lead.website_kind == "none" and url:
        business.website, lead.website_kind = url, kind


def add_to_campaign(session: Session, workspace_id, campaign_id, lead_id) -> None:
    session.execute(
        insert(CampaignLead)
        .values(workspace_id=workspace_id, campaign_id=campaign_id, lead_id=lead_id)
        .on_conflict_do_nothing(index_elements=["campaign_id", "lead_id"])
    )


def _not_the_same_place(session: Session, incoming: Identity, other: Business, verdict: str) -> str:
    """Two map entries with only a name in common may be two businesses: ask, do not merge."""
    if verdict != "merge" or incoming.phone or incoming.domain or other.phone:
        return verdict
    if other.normalized_domain:
        return verdict
    mapped = session.scalars(
        select(LeadSource.id)
        .join(Lead, Lead.id == LeadSource.lead_id)
        .where(Lead.business_id == other.id, LeadSource.source.startswith("openstreetmap:"))
    ).first()
    return "flag" if mapped else verdict


def add_lead(session: Session, campaign_id: uuid.UUID, row: LeadRow, source: str) -> AddResult:
    """Create the lead, or merge it into one that is clearly the same business.

    The session must be a workspace session; the row must already pass check_row.
    """
    campaign = session.get(Campaign, campaign_id)
    workspace_id = campaign.workspace_id
    # Held until commit, so two imports at once cannot both create the same business.
    session.execute(text("select pg_advisory_xact_lock(hashtext(:w))"), {"w": str(workspace_id)})
    country = session.get(Workspace, workspace_id).country
    site = normalise_website(row.website)
    phone = normalise_phone(row.phone, country) if row.phone else None
    incoming = Identity(row.name, row.city, phone, site.domain)

    # ponytail: compares against every business in the city; index by name when lists get large.
    conditions = [func.lower(Business.city) == row.city.strip().lower()]
    if phone:
        conditions.append(Business.phone == phone)
    if site.domain:
        conditions.append(Business.normalized_domain == site.domain)
    candidates = session.scalars(
        select(Business)
        .where(Business.workspace_id == workspace_id, or_(*conditions))
        .order_by(Business.created_at, Business.id)
    ).all()
    verdicts = [
        (b, match(incoming, Identity(b.name, b.city, b.phone, b.normalized_domain)))
        for b in candidates
    ]
    if source.startswith("openstreetmap:"):
        verdicts = [(b, _not_the_same_place(session, incoming, b, v)) for b, v in verdicts]
    same = next((b for b, verdict in verdicts if verdict == "merge"), None)

    extra = dict(email=row.email, category=row.category, address=row.address, size=row.size)
    if same is not None:
        lead = session.scalars(select(Lead).where(Lead.business_id == same.id)).one()
        _fill(same, phone=phone)
        _fill(lead, **extra)
        _adopt_website(same, lead, site.url, site.domain, site.kind)
        outcome = "merged"
    else:
        business = Business(
            workspace_id=workspace_id,
            name=row.name.strip(),
            normalized_name=normalise_name(row.name),
            website=site.url,
            normalized_domain=site.domain,
            phone=phone,
            city=row.city.strip(),
            country=country,
        )
        session.add(business)
        session.flush()
        lead = Lead(
            workspace_id=workspace_id,
            business_id=business.id,
            website_kind=site.kind,
            **{k: v or None for k, v in extra.items()},
        )
        session.add(lead)
        session.flush()
        outcome = "created"
        for other, verdict in verdicts:
            if verdict == "flag":
                other_lead = session.scalars(select(Lead).where(Lead.business_id == other.id)).one()
                session.add(
                    DuplicateFlag(
                        workspace_id=workspace_id, lead_id=lead.id, other_lead_id=other_lead.id
                    )
                )
                outcome = "flagged"

    session.add(
        LeadSource(workspace_id=workspace_id, lead_id=lead.id, source=source, raw=asdict(row))
    )
    session.flush()
    add_to_campaign(session, workspace_id, campaign_id, lead.id)
    return AddResult(lead.id, outcome)


class ResearchRunning(ValueError):
    pass


def _move_research(session: Session, keep: Lead, drop: Lead) -> None:
    """Give `keep` the research of `drop`, except from runs that already researched `keep`."""
    taken = set(session.scalars(select(Job.execution_id).where(Job.lead_id == keep.id)))
    taken |= set(
        session.scalars(
            select(ResearchReport.execution_id).where(ResearchReport.lead_id == keep.id)
        )
    )
    reports = []
    for report in session.scalars(select(ResearchReport).where(ResearchReport.lead_id == drop.id)):
        if report.execution_id not in taken:
            report.lead_id = keep.id
            reports.append(report.id)
    for model in (Evidence, LeadScore):
        for row in session.scalars(select(model).where(model.report_id.in_(reports))):
            row.lead_id = keep.id
    for job in session.scalars(select(Job).where(Job.lead_id == drop.id)):
        if job.execution_id not in taken:
            job.lead_id = keep.id
    for event in session.scalars(select(RunEvent).where(RunEvent.lead_id == drop.id)):
        if event.execution_id not in taken:
            event.lead_id = keep.id


def _move_outreach(session: Session, keep: Lead, drop: Lead) -> None:
    """Drafts keep their history, but nothing approved before a merge stays approved."""
    both = select(Draft.id).where(Draft.lead_id.in_([keep.id, drop.id]))
    for approval in session.scalars(select(Approval).where(Approval.draft_id.in_(both))):
        approval.content_hash = ""
    for row in session.scalars(
        select(Draft).where(Draft.lead_id == drop.id).order_by(Draft.version)
    ):
        newest = session.scalar(
            select(func.max(Draft.version)).where(
                Draft.lead_id == keep.id, Draft.channel == row.channel
            )
        )
        row.lead_id, row.version = keep.id, (newest + 1 if newest else row.version)
        session.flush()
    for model in (Activity, Note):
        for row in session.scalars(select(model).where(model.lead_id == drop.id)):
            row.lead_id = keep.id
    keep.status = later(keep.status, drop.status)


def merge_leads(session: Session, keep: Lead, drop: Lead) -> None:
    """Fold `drop` into `keep`. Every source row is kept."""
    # Both leads first, always in the same order, so nothing is written to one half way.
    session.scalars(
        select(Lead)
        .where(Lead.id.in_([keep.id, drop.id]))
        .order_by(Lead.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    waiting = session.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.lead_id.in_([keep.id, drop.id]), Job.status.in_(("QUEUED", "RUNNING")))
    )
    if waiting:
        raise ResearchRunning("Research on one of these is not finished. Merge them afterwards")
    keep_business = session.get(Business, keep.business_id)
    drop_business = session.get(Business, drop.business_id)
    _fill(keep_business, phone=drop_business.phone)
    _fill(keep, email=drop.email, category=drop.category, address=drop.address, size=drop.size)
    _adopt_website(
        keep_business, keep,
        drop_business.website, drop_business.normalized_domain, drop.website_kind,
    )  # fmt: skip
    if keep.website_kind != "own" and not keep.no_website_confirmed_at:
        keep.no_website_confirmed_at = drop.no_website_confirmed_at
        keep.no_website_confirmed_by = drop.no_website_confirmed_by
    _move_research(session, keep, drop)
    _move_outreach(session, keep, drop)
    for row in session.scalars(select(LeadSource).where(LeadSource.lead_id == drop.id)):
        row.lead_id = keep.id
    for row in session.scalars(select(CampaignLead).where(CampaignLead.lead_id == drop.id)):
        add_to_campaign(session, keep.workspace_id, row.campaign_id, keep.id)
    session.flush()
    newest = session.scalars(
        select(LeadScore.status)
        .where(LeadScore.lead_id == keep.id)
        .order_by(LeadScore.created_at.desc(), LeadScore.revision.desc())
        .limit(1)
    ).first()
    keep.qualification = newest or keep.qualification
    session.delete(drop)
    session.flush()
    session.delete(drop_business)
