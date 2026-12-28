"""Opportunities, drafts, approval and the simulated send."""

import uuid
from datetime import datetime
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_owned
from app.core.database import workspace_session
from app.core.security import Context, current_context
from app.integrations.llm.base import (
    LLM,
    BudgetReached,
    InvalidOutput,
    QuotaExhausted,
    RateLimited,
)
from app.integrations.llm.factory import make_llm
from app.models import Business, Campaign, Draft, Lead, ServiceProfile, Workspace
from app.modules.leads.normalise import normalise_phone
from app.modules.outreach import approval
from app.modules.outreach.draft import (
    MESSAGE_CHARS,
    BadDraft,
    NotResearched,
    current,
    generate,
)
from app.modules.outreach.opportunity import opportunity

router = APIRouter()

STOPS = {
    BudgetReached: "That would pass the campaign's AI budget",
    QuotaExhausted: "The AI provider's free daily quota is used up. Try again after it resets",
    RateLimited: "The AI provider is refusing requests for now. Try again later",
}


class NewDraft(BaseModel):
    channel: Literal["email", "message"]


class DraftEdit(BaseModel):
    subject: str | None = Field(None, max_length=200)
    body: str = Field(min_length=1, max_length=3000)
    recipient: str | None = Field(None, max_length=254)


class DraftOut(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID
    lead_name: str
    channel: str
    version: int
    recipient: str | None
    subject: str | None
    body: str
    evidence_ids: list[str]
    service_name: str
    created_at: datetime
    approved: bool
    sent: bool


class OpportunityOut(BaseModel):
    service: str
    observed: list[str]
    inferred: list[str]


class LeadDraftsOut(BaseModel):
    opportunity: OpportunityOut | None
    drafts: list[DraftOut]


@lru_cache
def _provider() -> LLM:
    return make_llm()


def get_llm() -> LLM:
    try:
        return _provider()
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None


def _out(s: Session, draft: Draft) -> DraftOut:
    return DraftOut(
        **{
            name: getattr(draft, name)
            for name in DraftOut.model_fields
            if name not in ("lead_name", "approved", "sent")
        },
        lead_name=s.get(Business, s.get(Lead, draft.lead_id).business_id).name,
        approved=approval.approval_of(s, draft) is not None,
        sent=approval.was_sent(s, draft),
    )


def _latest(s: Session, *where) -> list[Draft]:
    """The newest version of each lead's draft in each channel."""
    query = (
        select(Draft)
        .where(*where)
        .distinct(Draft.lead_id, Draft.channel)
        .order_by(Draft.lead_id, Draft.channel, Draft.version.desc())
    )
    return sorted(s.scalars(query), key=lambda d: d.created_at, reverse=True)


@router.get("/leads/{lead_id}/drafts")
def read_for_lead(lead_id: uuid.UUID, context: Context = Depends(current_context)) -> LeadDraftsOut:
    with workspace_session(context.workspace_id) as s:
        get_owned(s, Lead, lead_id, context.workspace_id)
        score, evidence = current(s, lead_id)
        found = None
        if score:
            campaign = s.get(Campaign, score.campaign_id)
            service = s.get(ServiceProfile, campaign.service_profile_id)
            found = OpportunityOut(**vars(opportunity(service.name, score.snapshot, evidence)))
        return LeadDraftsOut(
            opportunity=found, drafts=[_out(s, d) for d in _latest(s, Draft.lead_id == lead_id)]
        )


@router.get("/drafts")
def read_all(context: Context = Depends(current_context)) -> list[DraftOut]:
    with workspace_session(context.workspace_id) as s:
        return [_out(s, d) for d in _latest(s, Draft.workspace_id == context.workspace_id)]


@router.post("/leads/{lead_id}/drafts", status_code=201)
def create(
    lead_id: uuid.UUID,
    body: NewDraft,
    context: Context = Depends(current_context),
    llm: LLM = Depends(get_llm),
) -> DraftOut:
    with workspace_session(context.workspace_id) as s:
        get_owned(s, Lead, lead_id, context.workspace_id)
    try:
        draft_id = generate(context.workspace_id, lead_id, body.channel, llm)
    except NotResearched:
        raise HTTPException(409, "Research this lead first") from None
    except (BudgetReached, QuotaExhausted, RateLimited) as e:
        raise HTTPException(409, STOPS[type(e)]) from None
    except BadDraft as e:
        raise HTTPException(502, str(e)) from None
    except InvalidOutput:
        raise HTTPException(502, "The AI's answer could not be read. Try again") from None
    with workspace_session(context.workspace_id) as s:
        return _out(s, s.get(Draft, draft_id))


def _act(context: Context, draft_id: uuid.UUID, action) -> DraftOut:
    with workspace_session(context.workspace_id) as s:
        draft = get_owned(s, Draft, draft_id, context.workspace_id)
        try:
            return _out(s, action(s, draft) or draft)
        except approval.Refused as e:
            raise HTTPException(409, str(e)) from None


@router.put("/drafts/{draft_id}")
def update(
    draft_id: uuid.UUID, body: DraftEdit, context: Context = Depends(current_context)
) -> DraftOut:
    def change(s: Session, draft: Draft) -> Draft:
        recipient = (body.recipient or "").strip() or None
        if recipient and draft.channel == "email" and "@" not in recipient:
            raise HTTPException(422, "That is not an email address")
        if recipient and draft.channel == "message":
            country = s.get(Workspace, context.workspace_id).country
            if normalise_phone(recipient, country) is None:
                raise HTTPException(422, "That is not a phone number")
        if not body.body.strip():
            raise HTTPException(422, "The message is empty")
        if draft.channel == "message" and len(body.body) > MESSAGE_CHARS:
            raise HTTPException(422, f"A phone message is at most {MESSAGE_CHARS} characters")
        return approval.edit(s, draft, body.subject, body.body, recipient)

    return _act(context, draft_id, change)


@router.post("/drafts/{draft_id}/approve")
def approve(draft_id: uuid.UUID, context: Context = Depends(current_context)) -> DraftOut:
    return _act(context, draft_id, lambda s, d: approval.approve(s, d, context.user_id))


@router.post("/drafts/{draft_id}/send")
def send(draft_id: uuid.UUID, context: Context = Depends(current_context)) -> DraftOut:
    """Records a send. Nothing is delivered to anyone."""
    return _act(context, draft_id, approval.send)
