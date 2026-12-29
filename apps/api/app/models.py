"""All tables. Workspace-owned tables carry workspace_id and a Row-Level Security policy.

Foreign keys between workspace tables include workspace_id, so a row can never point
into another workspace.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        str: Text,
        dict: JSONB,
        list: JSONB,
    }


class Id:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class Created:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Owned(Id):
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )


def owned_fk(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["workspace_id", column],
        [f"{table}.workspace_id", f"{table}.id"],
        ondelete="CASCADE" if column != "service_profile_id" else None,
    )


def referable(*extra):
    """Table args for a table other workspace tables point at."""
    return (UniqueConstraint("workspace_id", "id"), *extra)


# --- login tables (no workspace policy) ------------------------------------


class User(Id, Created, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]


class Workspace(Id, Created, Base):
    __tablename__ = "workspaces"
    name: Mapped[str]
    country: Mapped[str] = mapped_column(String(2))


class WorkspaceMember(Id, Created, Base):
    __tablename__ = "workspace_members"
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str]
    __table_args__ = (UniqueConstraint("workspace_id", "user_id"),)


class RefreshToken(Id, Created, Base):
    __tablename__ = "refresh_tokens"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class LoginAttempt(Id, Created, Base):
    __tablename__ = "login_attempts"
    email: Mapped[str] = mapped_column(index=True)


# --- workspace tables ------------------------------------------------------


class ServiceProfile(Owned, Created, Base):
    __tablename__ = "service_profiles"
    name: Mapped[str]
    description: Mapped[str]
    target_industries: Mapped[list] = mapped_column(default=list)
    ideal_customer: Mapped[str] = mapped_column(default="")
    coverage: Mapped[list] = mapped_column(default=list)
    problems_solved: Mapped[list] = mapped_column(default=list)
    preferred_size: Mapped[str] = mapped_column(default="")
    excluded_industries: Mapped[list] = mapped_column(default=list)
    pricing_range: Mapped[str | None]
    __table_args__ = referable()


class Campaign(Owned, Created, Base):
    __tablename__ = "campaigns"
    name: Mapped[str]
    objective: Mapped[str] = mapped_column(default="")
    city: Mapped[str]
    categories: Mapped[list] = mapped_column(default=list)
    service_profile_id: Mapped[uuid.UUID]
    target_count: Mapped[int] = mapped_column(default=25)
    min_score: Mapped[int] = mapped_column(default=70)
    max_pages: Mapped[int] = mapped_column(default=6)
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("2.00"))
    __table_args__ = referable(owned_fk("service_profile_id", "service_profiles"))


class Business(Owned, Created, Base):
    __tablename__ = "businesses"
    name: Mapped[str]
    normalized_name: Mapped[str]
    website: Mapped[str | None]
    normalized_domain: Mapped[str | None]
    phone: Mapped[str | None]
    city: Mapped[str]
    country: Mapped[str] = mapped_column(String(2))
    __table_args__ = referable(
        Index("ix_businesses_domain", "workspace_id", "normalized_domain"),
        Index("ix_businesses_phone", "workspace_id", "phone"),
    )


class Lead(Owned, Created, Base):
    __tablename__ = "leads"
    business_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(default="NEW", server_default="NEW")
    qualification: Mapped[str] = mapped_column(default="PENDING", server_default="PENDING")
    email: Mapped[str | None]
    category: Mapped[str | None]
    address: Mapped[str | None]
    size: Mapped[str | None]
    website_kind: Mapped[str] = mapped_column(default="none", server_default="none")
    no_website_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    no_website_confirmed_at: Mapped[datetime | None]
    __table_args__ = referable(
        UniqueConstraint("workspace_id", "business_id"),
        owned_fk("business_id", "businesses"),
    )


class LeadSource(Owned, Created, Base):
    __tablename__ = "lead_sources"
    lead_id: Mapped[uuid.UUID] = mapped_column(index=True)
    source: Mapped[str]
    raw: Mapped[dict]
    __table_args__ = (owned_fk("lead_id", "leads"),)


class CampaignLead(Owned, Created, Base):
    __tablename__ = "campaign_leads"
    campaign_id: Mapped[uuid.UUID]
    lead_id: Mapped[uuid.UUID]
    __table_args__ = (
        UniqueConstraint("campaign_id", "lead_id"),
        owned_fk("campaign_id", "campaigns"),
        owned_fk("lead_id", "leads"),
    )


class DuplicateFlag(Owned, Created, Base):
    __tablename__ = "duplicate_flags"
    lead_id: Mapped[uuid.UUID]
    other_lead_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(default="open", server_default="open")
    __table_args__ = (
        UniqueConstraint("lead_id", "other_lead_id"),
        owned_fk("lead_id", "leads"),
        owned_fk("other_lead_id", "leads"),
    )


class Execution(Owned, Created, Base):
    __tablename__ = "executions"
    campaign_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(default="QUEUED", server_default="QUEUED")
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    spent_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    reserved_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    total: Mapped[int] = mapped_column(Integer, default=0)
    pause_reason: Mapped[str | None]
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    __table_args__ = referable(
        owned_fk("campaign_id", "campaigns"),
        Index(
            "uq_one_active_run_per_campaign",
            "campaign_id",
            unique=True,
            postgresql_where=text("status in ('QUEUED', 'RUNNING', 'PAUSED')"),
        ),
    )


class Job(Owned, Created, Base):
    __tablename__ = "jobs"
    execution_id: Mapped[uuid.UUID]
    lead_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(default="QUEUED", server_default="QUEUED")
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    lease_owner: Mapped[str | None]
    lease_expires_at: Mapped[datetime | None]
    error: Mapped[str | None]
    run_after: Mapped[datetime | None]
    __table_args__ = referable(
        UniqueConstraint("execution_id", "lead_id"),
        owned_fk("execution_id", "executions"),
        owned_fk("lead_id", "leads"),
    )


class RunEvent(Owned, Created, Base):
    __tablename__ = "run_events"
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    execution_id: Mapped[uuid.UUID]
    lead_id: Mapped[uuid.UUID | None]
    type: Mapped[str]
    data: Mapped[dict] = mapped_column(default=dict)
    key: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("execution_id", "key"),
        Index("ix_run_events_execution_seq", "execution_id", "seq"),
        owned_fk("execution_id", "executions"),
    )


class ResearchReport(Owned, Created, Base):
    __tablename__ = "research_reports"
    execution_id: Mapped[uuid.UUID]
    lead_id: Mapped[uuid.UUID] = mapped_column(index=True)
    website_status: Mapped[str] = mapped_column(default="none_listed")
    __table_args__ = referable(
        UniqueConstraint("execution_id", "lead_id"),
        owned_fk("execution_id", "executions"),
        owned_fk("lead_id", "leads"),
    )


class Page(Owned, Created, Base):
    __tablename__ = "pages"
    report_id: Mapped[uuid.UUID]
    url: Mapped[str]
    title: Mapped[str] = mapped_column(default="")
    text: Mapped[str] = mapped_column(Text, default="")
    readable: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str | None]
    links: Mapped[list] = mapped_column(default=list)
    __table_args__ = (
        UniqueConstraint("report_id", "url"),
        owned_fk("report_id", "research_reports"),
    )


class Evidence(Owned, Created, Base):
    __tablename__ = "evidence"
    report_id: Mapped[uuid.UUID]
    lead_id: Mapped[uuid.UUID] = mapped_column(index=True)
    topic: Mapped[str]
    kind: Mapped[str]
    classification: Mapped[str]
    claim: Mapped[str]
    source: Mapped[str]
    source_url: Mapped[str | None]
    excerpt: Mapped[str | None]
    confidence: Mapped[int]
    pages_read: Mapped[list] = mapped_column(default=list)
    based_on: Mapped[list] = mapped_column(default=list)
    dedupe_key: Mapped[str]
    superseded_by: Mapped[uuid.UUID | None]
    __table_args__ = (
        UniqueConstraint("report_id", "dedupe_key"),
        owned_fk("report_id", "research_reports"),
        owned_fk("lead_id", "leads"),
    )


class LeadScore(Owned, Created, Base):
    __tablename__ = "lead_scores"
    lead_id: Mapped[uuid.UUID] = mapped_column(index=True)
    execution_id: Mapped[uuid.UUID]
    report_id: Mapped[uuid.UUID]
    campaign_id: Mapped[uuid.UUID]
    revision: Mapped[int] = mapped_column(default=1)
    fit: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    opportunity: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    relevance: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    status: Mapped[str]
    website_status: Mapped[str]
    rubric_version: Mapped[str]
    snapshot: Mapped[dict]
    __table_args__ = (
        UniqueConstraint("execution_id", "lead_id", "revision"),
        owned_fk("lead_id", "leads"),
        owned_fk("execution_id", "executions"),
        owned_fk("report_id", "research_reports"),
        owned_fk("campaign_id", "campaigns"),
    )


class AiCall(Owned, Created, Base):
    __tablename__ = "ai_calls"
    execution_id: Mapped[uuid.UUID] = mapped_column(index=True)
    job_id: Mapped[uuid.UUID]
    step_key: Mapped[str]
    prompt_version: Mapped[str]
    model: Mapped[str] = mapped_column(default="")
    status: Mapped[str]  # reserved | ok | invalid | failed
    max_cost: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    cost: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    latency_ms: Mapped[int] = mapped_column(default=0)
    answer: Mapped[dict | None]
    __table_args__ = (
        Index("ix_ai_calls_job_step", "job_id", "step_key"),
        owned_fk("execution_id", "executions"),
        owned_fk("job_id", "jobs"),
    )


LOGIN_ONLY_TABLES = ("users", "refresh_tokens", "login_attempts", "workspace_members")
UNPOLICED_TABLES = (*LOGIN_ONLY_TABLES, "workspaces")


def workspace_table_names() -> list[str]:
    return sorted(t for t in Base.metadata.tables if t not in UNPOLICED_TABLES)


class Draft(Owned, Created, Base):
    __tablename__ = "drafts"
    lead_id: Mapped[uuid.UUID]
    execution_id: Mapped[uuid.UUID]
    channel: Mapped[str]  # email | message
    version: Mapped[int]
    recipient: Mapped[str | None]
    subject: Mapped[str | None]
    body: Mapped[str]
    evidence_ids: Mapped[list]
    service_name: Mapped[str]
    __table_args__ = referable(
        UniqueConstraint("workspace_id", "lead_id", "channel", "version"),
        owned_fk("lead_id", "leads"),
        owned_fk("execution_id", "executions"),
    )


class Approval(Owned, Created, Base):
    __tablename__ = "approvals"
    draft_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    content_hash: Mapped[str]
    approved_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    __table_args__ = referable(owned_fk("draft_id", "drafts"))


class Activity(Owned, Created, Base):
    __tablename__ = "activities"
    lead_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    approval_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)
    detail: Mapped[str | None]
    __table_args__ = (
        owned_fk("lead_id", "leads"),
        owned_fk("approval_id", "approvals"),
    )


class Note(Owned, Created, Base):
    __tablename__ = "notes"
    lead_id: Mapped[uuid.UUID]
    body: Mapped[str]
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (owned_fk("lead_id", "leads"),)


class Place(Base):
    """A business from OpenStreetMap: public, not owned by any workspace."""

    __tablename__ = "places"
    osm_id: Mapped[str] = mapped_column(primary_key=True)
    country: Mapped[str] = mapped_column(String(2))
    city: Mapped[str]
    category: Mapped[str]
    name: Mapped[str]
    website: Mapped[str] = mapped_column(default="")
    phone: Mapped[str] = mapped_column(default="")
    email: Mapped[str] = mapped_column(default="")
    address: Mapped[str] = mapped_column(default="")
    __table_args__ = (Index("ix_places_country_city_category", "country", "city", "category"),)
