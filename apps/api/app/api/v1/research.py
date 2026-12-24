"""What was found about a lead, and why it scored what it did."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api.common import get_owned
from app.core.database import workspace_session
from app.core.security import Context, current_context
from app.models import Campaign, Evidence, Lead, LeadScore
from app.workflows.lead_workflow import confirm_no_website

router = APIRouter()


class EvidenceOut(BaseModel):
    id: uuid.UUID
    kind: str
    topic: str
    classification: str
    claim: str
    source: str
    source_url: str | None
    excerpt: str | None
    pages_read: list[str]
    based_on: list[str]
    created_at: datetime


class ReasonOut(BaseModel):
    question: str
    choice: str
    reason: str
    evidence_ids: list[uuid.UUID]


class ScoreOut(BaseModel):
    campaign_name: str
    total: float
    fit: float
    opportunity: float
    relevance: float
    confidence: float
    status: str
    website_status: str
    revision: int
    reasons: list[ReasonOut]
    missing: list[str]


class ResearchOut(BaseModel):
    score: ScoreOut | None
    evidence: list[EvidenceOut]


def _score_out(row: LeadScore, campaign_name: str) -> ScoreOut:
    choices = row.snapshot["choices"]
    answers = row.snapshot["answers"]
    reasons, missing = [], []
    for question, choice in choices.items():
        label = question.removesuffix("_match").replace("_", " ")
        if question == "size_match":
            label = "business size"
        if choice == "unclear":
            missing.append(label)
        elif question in answers:
            answer = answers[question]
            reasons.append(
                ReasonOut(
                    question=label,
                    choice=choice.replace("_", " "),
                    reason=answer["reason"],
                    evidence_ids=answer["evidence_ids"],
                )
            )
    return ScoreOut(
        campaign_name=campaign_name,
        total=row.total,
        fit=row.fit,
        opportunity=row.opportunity,
        relevance=row.relevance,
        confidence=row.confidence,
        status=row.status,
        website_status=row.website_status,
        revision=row.revision,
        reasons=reasons,
        missing=missing,
    )


@router.get("/leads/{lead_id}/research")
def research(lead_id: uuid.UUID, context: Context = Depends(current_context)) -> ResearchOut:
    """The latest score, with the evidence it was made from."""
    with workspace_session(context.workspace_id) as s:
        get_owned(s, Lead, lead_id, context.workspace_id)
        row = s.scalars(
            select(LeadScore)
            .where(LeadScore.lead_id == lead_id)
            .order_by(LeadScore.created_at.desc(), LeadScore.revision.desc())
        ).first()
        if row is None:
            return ResearchOut(score=None, evidence=[])
        found = s.scalars(
            select(Evidence)
            .where(Evidence.report_id == row.report_id, Evidence.superseded_by.is_(None))
            .order_by(Evidence.created_at, Evidence.dedupe_key)
        ).all()
        return ResearchOut(
            score=_score_out(row, s.get(Campaign, row.campaign_id).name),
            evidence=[EvidenceOut.model_validate(e, from_attributes=True) for e in found],
        )


@router.post("/leads/{lead_id}/confirm-no-website")
def confirm(lead_id: uuid.UUID, context: Context = Depends(current_context)) -> ResearchOut:
    with workspace_session(context.workspace_id) as s:
        get_owned(s, Lead, lead_id, context.workspace_id)
    try:
        confirm_no_website(lead_id, context.user_id, context.workspace_id)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    return research(lead_id, context)
