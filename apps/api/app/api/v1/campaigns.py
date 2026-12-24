import uuid
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from app.api.common import get_owned
from app.core.database import workspace_session
from app.core.security import Context, current_context
from app.models import Campaign, ServiceProfile

router = APIRouter(prefix="/campaigns")

Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    objective: str = Field(default="", max_length=2000)
    city: str = Field(min_length=1, max_length=100)
    categories: list[Category] = Field(min_length=1, max_length=20)
    service_profile_id: uuid.UUID
    target_count: int = Field(default=25, ge=1, le=100)
    min_score: int = Field(default=70, ge=0, le=100)
    max_pages: int = Field(default=6, ge=1, le=6)
    budget_usd: Decimal = Field(default=Decimal("2.00"), ge=Decimal("0.10"), le=Decimal("10.00"))


class CampaignChange(CampaignIn):
    name: str = Field(default=None, min_length=1, max_length=200)
    city: str = Field(default=None, min_length=1, max_length=100)
    categories: list[Category] = Field(default=None, min_length=1, max_length=20)
    service_profile_id: uuid.UUID = None


class CampaignOut(CampaignIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


@router.post("", status_code=201)
def create(body: CampaignIn, context: Context = Depends(current_context)) -> CampaignOut:
    with workspace_session(context.workspace_id) as s:
        get_owned(s, ServiceProfile, body.service_profile_id, context.workspace_id)
        row = Campaign(workspace_id=context.workspace_id, **body.model_dump())
        s.add(row)
        s.flush()
        s.refresh(row)
        return CampaignOut.model_validate(row)


@router.get("")
def read_all(context: Context = Depends(current_context)) -> list[CampaignOut]:
    with workspace_session(context.workspace_id) as s:
        rows = s.scalars(
            select(Campaign)
            .where(Campaign.workspace_id == context.workspace_id)
            .order_by(Campaign.created_at.desc())
        )
        return [CampaignOut.model_validate(r) for r in rows]


@router.get("/{campaign_id}")
def read(campaign_id: uuid.UUID, context: Context = Depends(current_context)) -> CampaignOut:
    with workspace_session(context.workspace_id) as s:
        return CampaignOut.model_validate(get_owned(s, Campaign, campaign_id, context.workspace_id))


@router.patch("/{campaign_id}")
def change(
    campaign_id: uuid.UUID, body: CampaignChange, context: Context = Depends(current_context)
) -> CampaignOut:
    with workspace_session(context.workspace_id) as s:
        row = get_owned(s, Campaign, campaign_id, context.workspace_id)
        changes = body.model_dump(exclude_unset=True)
        if "service_profile_id" in changes:
            get_owned(s, ServiceProfile, changes["service_profile_id"], context.workspace_id)
        for field, value in changes.items():
            setattr(row, field, value)
        s.flush()
        s.refresh(row)
        return CampaignOut.model_validate(row)
